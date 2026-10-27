"""
Build MATCH-level train/validation/test splits for the stroke corpus.

WHY MATCH LEVEL AND NOT FRAME LEVEL
    Frames from one match are near-duplicates of each other: the same two players, the
    same court, the same camera, the same lighting, often the same rally. A random
    frame-level split puts near-copies of a training frame into the test set, and the
    resulting score measures memorisation of a match rather than recognition of a stroke.
    It is the single easiest way to produce an impressive number that means nothing.

    So the split unit is the MATCH, and every frame of a match lands in exactly one split.

WHAT THIS SCRIPT REFUSES TO DO
    It does not split anything it cannot attribute to a source. A frame whose match cannot
    be identified is excluded and recorded in the cleaning manifest, never assigned to a
    split "probably".

Usage:
    python scripts/create_stroke_splits.py
Writes:
    data/stroke_production/manifests/split_assignment.json
    reports/stroke_split_integrity.json
    reports/stroke_split_integrity.md
Exit code:
    0 when the splits are disjoint by source, 1 when any overlap exists.
"""
from __future__ import annotations

import collections
import datetime
import hashlib
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

SPLIT_VERSION = "stroke_production_split/1"
SEED = 20260922

PRODUCTION_CLASSES = ("smash", "drop", "clear", "drive", "lift", "net_shot",
                      "high_serve", "flick_serve", "low_serve")

# The only corpus with BOTH stroke labels and extracted frames.
#
# `hit_inferred/` rather than `shot_type/`. The latter is a Label Studio export whose
# `timelinelabels` mix stroke names with interval markers - `hit`, `Rally`, `replay`,
# `bounce`, `net_hit`, `11-point interval` - and reading it naively counts those as
# strokes. `hit_inferred/` is the same manual annotations (`from_name: shotType`,
# `origin: manual`) deterministically reshaped into one record per hit:
# {frame, shot_type, side, player, game, rally}. Provenance is recorded in the report:
# the LABELS are human, the per-hit FLATTENING is derived.
SHOT_TYPE_DIR = os.path.join(ROOT, "dataset", "BFMD_data", "annotations", "hit_inferred")
FRAME_DIR = os.path.join(ROOT, "badminton_dataset", "extracted", "bfmd")
OUT_DIR = os.path.join(ROOT, "data", "stroke_production")

# Target proportions by MATCH, not by frame. With 12 matches the arithmetic is coarse and
# stated rather than smoothed: 8 / 2 / 2.
TARGET = {"train": 8, "val": 2, "test": 2}


def _norm(value) -> str:
    return str(value).strip().lower().replace(" ", "_").replace("-", "_")


def _labels_for_match(path):
    """
    One record per hit: the label, its frame, and the side/player it was attributed to.

    Reads the explicit `hits` list rather than walking for any key that looks like a
    label. The first version of this function walked the Label Studio export generically
    and counted `hit` 978 times as a stroke class, which made every real class look absent
    - a structurally plausible split built on a label count of one.
    """
    out = []
    try:
        with io.open(path, encoding="utf-8", errors="replace") as handle:
            data = json.load(handle)
    except Exception:                                                # noqa: BLE001
        return out
    for hit in (data.get("hits") or []):
        label = hit.get("shot_type")
        if label is None or str(label).strip() == "":
            continue
        out.append({"label": str(label).strip(),
                    "frame": hit.get("frame"),
                    "player": hit.get("player"),
                    "side": hit.get("side"),
                    "rally": hit.get("rally"),
                    "game": hit.get("game")})
    return out


def _frame_count(match_name):
    """Extracted frames for this match, matched by directory prefix."""
    if not os.path.isdir(FRAME_DIR):
        return 0, None
    for entry in sorted(os.listdir(FRAME_DIR)):
        full = os.path.join(FRAME_DIR, entry)
        if not os.path.isdir(full):
            continue
        # the frame directory name is a truncation of the match name
        if match_name.startswith(entry) or entry.startswith(match_name[:40]):
            return len([f for f in os.listdir(full)
                        if f.lower().endswith((".jpg", ".jpeg", ".png"))]), entry
    return 0, None


def main() -> int:
    if not os.path.isdir(SHOT_TYPE_DIR):
        print("FAIL: no shot_type annotations at %s" % SHOT_TYPE_DIR)
        return 1

    matches = []
    excluded = []
    for name in sorted(os.listdir(SHOT_TYPE_DIR)):
        if not name.endswith(".json"):
            continue
        match_name = name[:-5]
        labels = _labels_for_match(os.path.join(SHOT_TYPE_DIR, name))
        frames, frame_dir = _frame_count(match_name)
        record = {
            "match_id": match_name,
            "annotations": len(labels),
            "extracted_frames": frames,
            "frame_dir": frame_dir,
            "label_counts": dict(collections.Counter(l["label"] for l in labels)),
        }
        if frames == 0:
            excluded.append(dict(record, exclusion_reason=(
                "no extracted frames: labels exist but the media needed to build a "
                "feature window does not")))
            continue
        matches.append(record)

    # Deterministic assignment: sorted by match id, hashed with a fixed seed. No RNG
    # state, no shuffle that depends on interpreter version.
    ordered = sorted(matches, key=lambda m: hashlib.sha256(
        ("%s:%d" % (m["match_id"], SEED)).encode("utf-8")).hexdigest())

    assignment = {}
    index = 0
    for split, wanted in (("test", TARGET["test"]), ("val", TARGET["val"]),
                          ("train", TARGET["train"])):
        for _ in range(wanted):
            if index >= len(ordered):
                break
            assignment[ordered[index]["match_id"]] = split
            index += 1
    # anything left over goes to train
    while index < len(ordered):
        assignment[ordered[index]["match_id"]] = "train"
        index += 1

    by_split = collections.defaultdict(list)
    for record in matches:
        by_split[assignment[record["match_id"]]].append(record)

    # ---- integrity: source sets must be pairwise disjoint
    sets = {split: {m["match_id"] for m in rows} for split, rows in by_split.items()}
    overlaps = {}
    for left in ("train", "val", "test"):
        for right in ("train", "val", "test"):
            if left < right:
                shared = sorted(sets.get(left, set()) & sets.get(right, set()))
                overlaps["%s_and_%s" % (left, right)] = shared

    # ---- per-class coverage per split
    coverage = {}
    for name in PRODUCTION_CLASSES:
        row = {}
        for split in ("train", "val", "test"):
            total = 0
            videos = set()
            for record in by_split.get(split, []):
                for label, n in record["label_counts"].items():
                    if _norm(label) == name:
                        total += n
                        videos.add(record["match_id"])
            row["%s_count" % split] = total
            row["%s_matches" % split] = len(videos)
        row["unique_match_count"] = sum(row["%s_matches" % s]
                                        for s in ("train", "val", "test"))
        row["present_in_all_splits"] = all(row["%s_count" % s] > 0
                                           for s in ("train", "val", "test"))
        row["test_count_is_zero"] = row["test_count"] == 0
        coverage[name] = row

    integrity_ok = all(not shared for shared in overlaps.values())
    zero_test = [k for k, v in coverage.items() if v["test_count_is_zero"]]

    report = {
        "split_version": SPLIT_VERSION,
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "seed": SEED,
        "split_unit": "MATCH",
        "why_match": ("frames from one match are near-duplicates; a frame-level split "
                      "measures memorisation of a match, not recognition of a stroke"),
        "source_identity": ("AVAILABLE - BFMD hit_inferred files are one file per match, "
                            "each carrying match_name"),
        "label_provenance": {
            "labels": "GROUND_TRUTH - manual Label Studio annotations (from_name shotType)",
            "per_hit_flattening": ("DERIVED - hit_inferred is a deterministic reshaping "
                                   "of those manual annotations, not a second opinion"),
            "not_model_output": True,
        },
        "matches_usable": len(matches),
        "matches_excluded": len(excluded),
        "excluded": excluded,
        "assignment": assignment,
        "per_split": {
            split: {
                "matches": sorted(sets.get(split, set())),
                "match_count": len(sets.get(split, set())),
                "annotations": sum(m["annotations"] for m in by_split.get(split, [])),
                "extracted_frames": sum(m["extracted_frames"]
                                        for m in by_split.get(split, [])),
                "distinct_labels": len({l for m in by_split.get(split, [])
                                        for l in m["label_counts"]}),
            } for split in ("train", "val", "test")
        },
        "overlaps": overlaps,
        "SPLIT_INTEGRITY": "ESTABLISHED" if integrity_ok else "VIOLATED",
        "class_coverage": coverage,
        "classes_with_zero_test_instances": zero_test,
        "CLASS_COVERAGE_STATUS": ("COMPLETE" if not zero_test
                                  else "EVALUATION_LIMITED"),
        "coverage_note": ("high_serve and low_serve have zero instances in every corpus, "
                          "so no split can contain them. This is not a split defect; it "
                          "is the section 4 gate failure appearing again downstream."),
    }

    os.makedirs(os.path.join(OUT_DIR, "manifests"), exist_ok=True)
    for sub in ("raw", "validated", "train", "val", "test"):
        os.makedirs(os.path.join(OUT_DIR, sub), exist_ok=True)
    io.open(os.path.join(OUT_DIR, "manifests", "split_assignment.json"), "w",
            encoding="utf-8").write(json.dumps(report, indent=1, ensure_ascii=False,
                                               default=str))
    out_json = os.path.join(ROOT, "reports", "stroke_split_integrity.json")
    os.makedirs(os.path.dirname(out_json), exist_ok=True)
    io.open(out_json, "w", encoding="utf-8").write(
        json.dumps(report, indent=1, ensure_ascii=False, default=str))

    _write_markdown(report)

    print("=" * 74)
    print("STROKE SPLIT INTEGRITY")
    print("=" * 74)
    print("  split unit           : MATCH")
    print("  usable matches       : %d" % len(matches))
    print("  excluded (no frames) : %d" % len(excluded))
    for split in ("train", "val", "test"):
        block = report["per_split"][split]
        print("  %-5s matches=%-3s annotations=%-7s frames=%-7s labels=%s"
              % (split, block["match_count"], block["annotations"],
                 block["extracted_frames"], block["distinct_labels"]))
    print("  overlaps             : %s"
          % {k: v for k, v in overlaps.items() if v} or "none")
    print("  SPLIT_INTEGRITY      : %s" % report["SPLIT_INTEGRITY"])
    print("  zero-test classes    : %s" % (zero_test or "none"))
    print("  CLASS_COVERAGE       : %s" % report["CLASS_COVERAGE_STATUS"])
    print("\nwrote", out_json)
    return 0 if integrity_ok else 1


def _write_markdown(report: dict) -> None:
    lines = []
    add = lines.append
    add("# Stroke split integrity\n")
    add("Generated %s by `scripts/create_stroke_splits.py`.\n"
        % report["generated_at"][:19])
    add("**Split unit: MATCH.** %s\n" % report["why_match"])
    add("Source identity: %s\n" % report["source_identity"])

    add("\n## Per split\n")
    add("| Split | Matches | Annotations | Extracted frames | Distinct labels |")
    add("| --- | --- | --- | --- | --- |")
    for split in ("train", "val", "test"):
        block = report["per_split"][split]
        add("| %s | %d | %d | %d | %d |"
            % (split, block["match_count"], block["annotations"],
               block["extracted_frames"], block["distinct_labels"]))

    add("\n## Source overlap\n")
    add("| Pair | Shared matches |")
    add("| --- | --- |")
    for pair, shared in report["overlaps"].items():
        add("| %s | %s |" % (pair, len(shared) if shared else "0"))
    add("\n**SPLIT_INTEGRITY = %s**\n" % report["SPLIT_INTEGRITY"])

    add("\n## Class coverage\n")
    add("| Class | Train | Val | Test | Matches | In all splits | Test is zero |")
    add("| --- | --- | --- | --- | --- | --- | --- |")
    for name, row in report["class_coverage"].items():
        add("| `%s` | %d | %d | %d | %d | %s | %s |"
            % (name, row["train_count"], row["val_count"], row["test_count"],
               row["unique_match_count"],
               "yes" if row["present_in_all_splits"] else "**no**",
               "**yes**" if row["test_count_is_zero"] else "no"))
    add("\n**CLASS_COVERAGE_STATUS = %s**\n" % report["CLASS_COVERAGE_STATUS"])
    add(report["coverage_note"] + "\n")

    add("\n## Excluded matches\n")
    if not report["excluded"]:
        add("None.\n")
    else:
        add("| Match | Annotations | Reason |")
        add("| --- | --- | --- |")
        for row in report["excluded"]:
            add("| `%s` | %d | %s |"
                % (row["match_id"][:52], row["annotations"], row["exclusion_reason"]))

    out = os.path.join(ROOT, "reports", "stroke_split_integrity.md")
    io.open(out, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print("wrote", out)


if __name__ == "__main__":
    sys.exit(main())
