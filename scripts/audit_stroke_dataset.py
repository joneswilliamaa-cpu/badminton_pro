"""
Audit every available stroke-label corpus against the production 9-class taxonomy.

WHY THIS RUNS BEFORE TRAINING
    The production gate's hard stop is section 4: high_serve, low_serve and flick_serve
    must exist as INDEPENDENT ground-truth labels. That cannot be answered by reading one
    corpus, because the labels and the trainable media are in different places in this
    repository. So the audit reports, per source, both halves of the question:

        does this corpus carry the label?
        does this corpus carry the frames needed to build a feature window?

    A corpus that answers yes to the first and no to the second cannot train this model,
    and saying "the labels exist" without that second column would be true and useless.

WHAT IT DOES NOT DO
    It does not translate, merge or map any label. The Chinese ShuttleSet labels are
    reported verbatim. `發長球` is not silently recorded as `high_serve`: whether those name
    the same stroke is a domain decision, and this repository's own approval registry
    holds 0 approved mappings and 0 reviewers.

Usage:
    python scripts/audit_stroke_dataset.py
Writes:
    reports/stroke_dataset_audit.json
    reports/stroke_dataset_audit.md
Exit code:
    0 always - this is a measurement, not a gate. The gate reads its output.
"""
from __future__ import annotations

import collections
import csv
import datetime
import hashlib
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

AUDIT_VERSION = "stroke_dataset_audit/1"

PRODUCTION_CLASSES = ("smash", "drop", "clear", "drive", "lift", "net_shot",
                      "high_serve", "flick_serve", "low_serve")
SERVE_SUBTYPES = ("high_serve", "flick_serve", "low_serve")

# Keys that carry a stroke label in one of these corpora.
LABEL_KEYS = ("shot_type", "type", "stroke", "stroke_label", "ball_type", "stroke_type",
              "hit_type")

# Declared sources. Each says where its labels live and where its trainable media
# would live, so the two can be reported side by side.
SOURCES = (
    {"name": "BFMD",
     "labels": os.path.join("dataset", "BFMD_data", "annotations"),
     "media": os.path.join("badminton_dataset", "extracted", "bfmd"),
     "video": os.path.join("dataset", "BFMD_data", "videos"),
     "language": "en"},
    {"name": "ShuttleSet22",
     "labels": os.path.join("data", "shuttleset22"),
     "media": os.path.join("badminton_dataset", "extracted", "shuttleset"),
     "video": None,
     "language": "zh"},
    {"name": "S2_doubles",
     "labels": os.path.join("badminton_dataset", "raw", "s2"),
     "media": os.path.join("badminton_dataset", "extracted", "s2_doubles"),
     "video": None,
     "language": "unknown"},
    {"name": "unified_workspace",
     "labels": os.path.join("badminton_dataset", "unified", "annotations"),
     "media": os.path.join("badminton_dataset", "unified", "images"),
     "video": os.path.join("badminton_dataset", "unified", "videos"),
     "language": "mixed"},
)


def _norm(value) -> str:
    return str(value).strip().lower().replace(" ", "_").replace("-", "_")


def _sha256_of_tree(root: str, limit: int = 4000) -> str:
    """A stable hash over the label files of a corpus: names plus sizes plus contents."""
    digest = hashlib.sha256()
    if not os.path.isdir(root):
        return "ABSENT"
    seen = 0
    for folder, dirs, files in sorted(os.walk(root)):
        dirs[:] = sorted(d for d in dirs if d not in ("__pycache__", ".git"))
        for name in sorted(files):
            if not name.endswith((".json", ".jsonl", ".csv")):
                continue
            path = os.path.join(folder, name)
            digest.update(os.path.relpath(path, root).encode("utf-8"))
            try:
                digest.update(str(os.path.getsize(path)).encode("utf-8"))
                with io.open(path, "rb") as handle:
                    digest.update(handle.read(1 << 18))
            except OSError:
                digest.update(b"UNREADABLE")
            seen += 1
            if seen >= limit:
                return digest.hexdigest() + "-partial"
    return digest.hexdigest()


class Counts:
    def __init__(self):
        self.labels = collections.Counter()
        self.label_sources = collections.defaultdict(set)   # label -> source video ids
        self.label_matches = collections.defaultdict(set)   # label -> match ids
        self.annotations = 0
        self.malformed = 0
        self.unknown_label = 0
        self.missing_label = 0
        self.files = 0
        self.videos = set()
        self.matches = set()
        self.frames_seen = 0
        self.timestamps_seen = 0


def _record(counts: Counts, label, video=None, match=None, frame=None, stamp=None):
    counts.annotations += 1
    if label is None or str(label).strip() == "":
        counts.missing_label += 1
        return
    text = str(label).strip()
    counts.labels[text] += 1
    if video:
        counts.videos.add(str(video))
        counts.label_sources[text].add(str(video))
    if match:
        counts.matches.add(str(match))
        counts.label_matches[text].add(str(match))
    if frame is not None:
        counts.frames_seen += 1
    if stamp is not None:
        counts.timestamps_seen += 1
    if _norm(text) not in PRODUCTION_CLASSES:
        counts.unknown_label += 1


def _scan_json(path, counts: Counts, match_hint=None):
    try:
        with io.open(path, encoding="utf-8", errors="replace") as handle:
            data = json.load(handle)
    except Exception:                                                # noqa: BLE001
        counts.malformed += 1
        return
    counts.files += 1
    _walk(data, counts, match_hint)


def _walk(node, counts: Counts, match_hint, depth=0):
    if depth > 12:
        return
    if isinstance(node, dict):
        label = None
        for key in LABEL_KEYS:
            if key in node and isinstance(node[key], (str, int)):
                label = node[key]
                break
        if label is not None:
            _record(counts, label,
                    video=node.get("video_id") or node.get("video")
                    or node.get("match_name") or match_hint,
                    match=node.get("match_id") or node.get("match")
                    or node.get("match_name") or match_hint,
                    frame=node.get("frame") if node.get("frame") is not None
                    else node.get("frame_id"),
                    stamp=node.get("timestamp") if node.get("timestamp") is not None
                    else node.get("time"))
            return
        for value in node.values():
            _walk(value, counts, match_hint, depth + 1)
    elif isinstance(node, list):
        for item in node:
            _walk(item, counts, match_hint, depth + 1)


def _scan_csv(path, counts: Counts, match_hint=None):
    try:
        with io.open(path, encoding="utf-8", errors="replace", newline="") as handle:
            reader = csv.DictReader(handle)
            counts.files += 1
            for row in reader:
                key = next((k for k in LABEL_KEYS if k in row), None)
                if key is None:
                    continue
                _record(counts, row.get(key),
                        video=row.get("video_id") or row.get("video") or match_hint,
                        match=row.get("match_id") or row.get("match") or match_hint,
                        frame=row.get("frame") or row.get("frame_num"),
                        stamp=row.get("time") or row.get("timestamp"))
    except Exception:                                                # noqa: BLE001
        counts.malformed += 1


def audit_source(source) -> dict:
    label_root = os.path.join(ROOT, source["labels"])
    counts = Counts()
    present = os.path.isdir(label_root)
    if present:
        for folder, dirs, files in os.walk(label_root):
            dirs[:] = [d for d in dirs if d not in ("__pycache__", ".git")]
            hint = os.path.basename(folder)
            for name in sorted(files):
                path = os.path.join(folder, name)
                if name.endswith((".json", ".jsonl")):
                    _scan_json(path, counts, hint)
                elif name.endswith(".csv"):
                    _scan_csv(path, counts, name.rsplit(".", 1)[0])

    media_root = source.get("media")
    media_files = 0
    if media_root and os.path.isdir(os.path.join(ROOT, media_root)):
        for _folder, _dirs, files in os.walk(os.path.join(ROOT, media_root)):
            media_files += len([f for f in files
                                if f.lower().endswith((".jpg", ".jpeg", ".png"))])
    video_files = 0
    if source.get("video") and os.path.isdir(os.path.join(ROOT, source["video"])):
        for _folder, _dirs, files in os.walk(os.path.join(ROOT, source["video"])):
            video_files += len([f for f in files if f.lower().endswith(".mp4")])

    normalised = {_norm(k): v for k, v in counts.labels.items()}
    return {
        "source": source["name"],
        "language": source["language"],
        "label_root": source["labels"],
        "label_root_present": present,
        "label_files_read": counts.files,
        "malformed_files": counts.malformed,
        "dataset_hash": _sha256_of_tree(label_root),
        "total_annotations": counts.annotations,
        "annotations_missing_label": counts.missing_label,
        "annotations_off_taxonomy": counts.unknown_label,
        "distinct_labels": len(counts.labels),
        "labels": dict(counts.labels.most_common()),
        "source_videos": len(counts.videos),
        "source_matches": len(counts.matches),
        "annotations_with_frame_id": counts.frames_seen,
        "annotations_with_timestamp": counts.timestamps_seen,
        "media": {
            "frame_root": media_root,
            "extracted_frames": media_files,
            "video_root": source.get("video"),
            "video_files": video_files,
            "trainable": bool(media_files or video_files),
        },
        "production_class_presence": {
            name: int(normalised.get(name, 0)) for name in PRODUCTION_CLASSES
        },
        "per_label_source_counts": {
            label: {"videos": len(counts.label_sources.get(label, ())),
                    "matches": len(counts.label_matches.get(label, ()))}
            for label in counts.labels
        },
    }


def main() -> int:
    results = [audit_source(source) for source in SOURCES]

    combined = collections.Counter()
    for row in results:
        for label, n in row["labels"].items():
            combined[label] += n
    normalised = {_norm(k): v for k, v in combined.items()}

    # The gate question, per subtype: present as a label anywhere, AND present in a
    # corpus that can actually be trained on.
    subtype_verdicts = {}
    for name in SERVE_SUBTYPES:
        holders = [r["source"] for r in results
                   if r["production_class_presence"].get(name, 0) > 0]
        trainable_holders = [r["source"] for r in results
                             if r["production_class_presence"].get(name, 0) > 0
                             and r["media"]["trainable"]]
        subtype_verdicts[name] = {
            "present_as_independent_label": bool(holders),
            "instances": int(normalised.get(name, 0)),
            "sources_holding_it": holders,
            "sources_holding_it_with_trainable_media": trainable_holders,
            "trainable": bool(trainable_holders),
        }

    coverage = {}
    for name in PRODUCTION_CLASSES:
        trainable = [r["source"] for r in results
                     if r["production_class_presence"].get(name, 0) > 0
                     and r["media"]["trainable"]]
        coverage[name] = {
            "total_instances": int(normalised.get(name, 0)),
            "trainable_instances": sum(
                r["production_class_presence"].get(name, 0) for r in results
                if r["media"]["trainable"]),
            "trainable_sources": trainable,
        }

    counts_only = [v["trainable_instances"] for v in coverage.values()]
    non_zero = [c for c in counts_only if c]
    imbalance = {
        "min_class_count": min(counts_only) if counts_only else None,
        "max_class_count": max(counts_only) if counts_only else None,
        "max_over_min_ratio": (round(max(non_zero) / min(non_zero), 2)
                               if len(non_zero) == len(counts_only) and non_zero
                               else None),
        "ratio_note": ("not computable while any production class has 0 trainable "
                       "instances; a ratio against zero is not a number"),
        "median_class_count": (sorted(counts_only)[len(counts_only) // 2]
                               if counts_only else None),
        "classes_with_zero_trainable_instances": [
            k for k, v in coverage.items() if not v["trainable_instances"]],
    }

    report = {
        "audit_version": AUDIT_VERSION,
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "production_taxonomy": list(PRODUCTION_CLASSES),
        "sources": results,
        "combined_labels": dict(combined.most_common()),
        "production_class_coverage": coverage,
        "serve_subtype_verdicts": subtype_verdicts,
        "imbalance": imbalance,
        "serve_subtype_gate": {
            "all_three_present_as_labels": all(
                v["present_as_independent_label"] for v in subtype_verdicts.values()),
            "all_three_trainable": all(v["trainable"]
                                       for v in subtype_verdicts.values()),
        },
    }

    out_json = os.path.join(ROOT, "reports", "stroke_dataset_audit.json")
    os.makedirs(os.path.dirname(out_json), exist_ok=True)
    io.open(out_json, "w", encoding="utf-8").write(
        json.dumps(report, indent=1, ensure_ascii=False, default=str))

    _write_markdown(report)

    print("=" * 74)
    print("STROKE DATASET AUDIT")
    print("=" * 74)
    for row in results:
        print("  %-20s labels=%-5s annots=%-7s videos=%-4s matches=%-4s frames=%-7s "
              "trainable=%s"
              % (row["source"], row["distinct_labels"], row["total_annotations"],
                 row["source_videos"], row["source_matches"],
                 row["media"]["extracted_frames"], row["media"]["trainable"]))
    print()
    print("  production class coverage (trainable instances):")
    for name, block in coverage.items():
        print("    %-12s total=%-7s trainable=%-7s sources=%s"
              % (name, block["total_instances"], block["trainable_instances"],
                 block["trainable_sources"] or "NONE"))
    print()
    print("  serve subtype gate:")
    for name, verdict in subtype_verdicts.items():
        print("    %-12s label_exists=%-6s instances=%-6s trainable=%-6s in=%s"
              % (name, verdict["present_as_independent_label"], verdict["instances"],
                 verdict["trainable"], verdict["sources_holding_it"] or "NONE"))
    print()
    print("wrote", out_json)
    return 0


def _write_markdown(report: dict) -> None:
    lines = []
    add = lines.append
    add("# Stroke dataset audit\n")
    add("Generated %s by `scripts/audit_stroke_dataset.py`.\n"
        % report["generated_at"][:19])
    add("Audited against the production taxonomy in "
        "`config/stroke_taxonomy.production.json`. **No label was translated, merged or "
        "mapped.** Chinese labels are reported verbatim.\n")

    add("\n## Sources\n")
    add("| Source | Lang | Labels read | Annotations | Videos | Matches | "
        "Extracted frames | Video files | Trainable |")
    add("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for row in report["sources"]:
        add("| `%s` | %s | %d | %d | %d | %d | %d | %d | %s |"
            % (row["source"], row["language"], row["label_files_read"],
               row["total_annotations"], row["source_videos"], row["source_matches"],
               row["media"]["extracted_frames"], row["media"]["video_files"],
               "**yes**" if row["media"]["trainable"] else "**NO**"))

    add("\n### Dataset hashes\n")
    for row in report["sources"]:
        add("- `%s`: `%s`" % (row["source"], row["dataset_hash"]))

    add("\n## Production class coverage\n")
    add("`trainable` counts only instances in a corpus that also has frames or video. A "
        "label with no media cannot produce the 104-feature, 31-frame window this model "
        "consumes.\n")
    add("| Class | Total instances | Trainable instances | Trainable sources |")
    add("| --- | --- | --- | --- |")
    for name, block in report["production_class_coverage"].items():
        add("| `%s` | %d | %d | %s |"
            % (name, block["total_instances"], block["trainable_instances"],
               ", ".join(block["trainable_sources"]) or "**NONE**"))

    add("\n## Serve subtype gate (section 4)\n")
    add("| Subtype | Exists as an independent label | Instances | Held by | Trainable |")
    add("| --- | --- | --- | --- | --- |")
    for name, verdict in report["serve_subtype_verdicts"].items():
        add("| `%s` | %s | %d | %s | %s |"
            % (name, "yes" if verdict["present_as_independent_label"] else "**no**",
               verdict["instances"],
               ", ".join(verdict["sources_holding_it"]) or "none",
               "yes" if verdict["trainable"] else "**no**"))

    add("\n## Every distinct label found, all sources combined\n")
    add("| Label | Instances | In production taxonomy |")
    add("| --- | --- | --- |")
    for label, n in report["combined_labels"].items():
        add("| `%s` | %d | %s |"
            % (label, n,
               "yes" if _norm(label) in PRODUCTION_CLASSES else "no"))

    add("\n## Imbalance\n")
    for key, value in report["imbalance"].items():
        add("- **%s**: %s" % (key, value))

    out = os.path.join(ROOT, "reports", "stroke_dataset_audit.md")
    io.open(out, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print("wrote", out)


if __name__ == "__main__":
    sys.exit(main())
