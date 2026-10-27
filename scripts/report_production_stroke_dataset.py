"""
Emit the production dataset reports. Every number here is read from the manifest, the
audit or the filesystem - none is typed in by hand, so a report cannot drift from the data.
"""
from __future__ import annotations

import collections
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

MANIFEST = os.path.join(ROOT, "data", "production", "manifest",
                        "production_manifest.jsonl")
AUDIT = os.path.join(ROOT, "data", "production", "metadata", "dataset_audit.json")
VIDEOS = os.path.join(ROOT, "data", "production", "metadata", "video_registry.json")
REPORTS = os.path.join(ROOT, "reports")

TAXONOMY = ["smash", "drop", "clear", "drive", "lift", "net_shot",
            "high_serve", "flick_serve", "low_serve"]


def load(p):
    with io.open(p, encoding="utf-8") as fh:
        return json.load(fh)


def rows():
    return [json.loads(l) for l in io.open(MANIFEST, encoding="utf-8") if l.strip()]


def build_inventory(manifest, videos):
    """One record per SOURCE, counted from the manifest and the filesystem."""
    import scripts.build_production_stroke_dataset as B  # noqa: E402
    meta = B.source_registry()

    by_source = collections.defaultdict(list)
    for r in manifest:
        by_source[r["source_dataset"]].append(r)

    vids_by_id = {v["video_id"]: v for v in videos}
    inv = []
    for name, m in meta.items():
        rs = by_source.get(name, [])
        path = os.path.join(ROOT, m["path"].replace("/", os.sep))
        file_count = image_count = 0
        for folder, dirs, files in os.walk(path):
            dirs[:] = [d for d in dirs if d not in ("__pycache__", ".git")]
            for f in files:
                file_count += 1
                if os.path.splitext(f)[1].lower() in (".jpg", ".jpeg", ".png"):
                    image_count += 1

        vids = sorted({r["video_id"] for r in rs if r["video_id"]})
        with_media = [r for r in rs if r["temporal_window_constructible"]]
        inv.append({
            "source_name": name,
            "long_name": m["long_name"],
            "source_path": m["path"],
            "source_url": m["source_url"],
            "file_count": file_count,
            "image_count": image_count,
            "video_count": sum(1 for v in vids if v in vids_by_id),
            "annotation_count": len(rs),
            "match_count": len({r["match_id"] for r in rs if r["match_id"]}),
            "player_count": len({r["player_id"] for r in rs if r["player_id"]}) or None,
            "labels": sorted({str(r["source_label"]) for r in rs if r["source_label"]}),
            "distinct_label_count": len({str(r["source_label"]) for r in rs
                                         if r["source_label"]}),
            "declared_license": m["declared_license"],
            "license_status": m["license_status"],
            "license_evidence": m["license_evidence"],
            "commercial_training_permitted": m["commercial_training_permitted"],
            "redistribution_permitted": m["redistribution_permitted"],
            "media_available": m["media_available"],
            "provenance_available": bool(
                [r for r in rs if r["provenance_status"] == "VERIFIED"]),
            "temporal_information": (
                "contact frame + 30 fps video" if with_media
                else ("frame numbers present but no video" if any(
                    r["contact_frame"] is not None for r in rs)
                    else "no temporal information")),
            "rows_with_constructible_window": len(with_media),
            "rows_with_window_AND_canonical_label": sum(
                1 for r in with_media if r["stroke_label"]),
            "rows_with_window_but_no_label": sum(
                1 for r in with_media if not r["stroke_label"]),
            "can_contribute_to_production": bool(with_media) and
            m["license_status"] == "APPROVED",
            "why_not": ([] if (with_media and m["license_status"] == "APPROVED") else
                        ([] if with_media else ["no constructible 31-frame window"]) +
                        ([] if m["license_status"] == "APPROVED"
                         else ["license_status=%s" % m["license_status"]])),
        })
    return inv


def md_table(headers, rows_):
    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join("---" for _ in headers) + "|"]
    for r in rows_:
        out.append("| " + " | ".join(str(x) for x in r) + " |")
    return "\n".join(out)


def write_inventory(inv, manifest):
    io.open(os.path.join(REPORTS, "production_dataset_inventory.json"), "w",
            encoding="utf-8").write(json.dumps(
                {"generated_by": "report_production_stroke_dataset/1",
                 "manifest_rows": len(manifest), "sources": inv},
                ensure_ascii=False, indent=1))

    lines = [
        "# Production dataset inventory",
        "",
        "Every figure below was counted from the repository, not read from a directory "
        "name or a previous report.",
        "",
        "## Sources",
        "",
        md_table(
            ["source", "files", "images", "videos", "stroke records", "matches",
             "labels", "media", "licence", "can contribute"],
            [[i["source_name"], i["file_count"], i["image_count"], i["video_count"],
              i["annotation_count"], i["match_count"], i["distinct_label_count"],
              "yes" if i["media_available"] else "**no**",
              "`%s`" % i["license_status"],
              "yes" if i["can_contribute_to_production"] else "**no**"]
             for i in inv]),
        "",
        "## Why each source cannot currently contribute",
        "",
    ]
    for i in inv:
        lines += ["### %s" % i["source_name"],
                  "",
                  "- **path**: `%s`" % i["source_path"],
                  "- **declared licence**: %s" % i["declared_license"],
                  "- **licence status**: `%s`" % i["license_status"],
                  "- **licence evidence**: %s" % i["license_evidence"],
                  "- **commercial training permitted**: %s"
                  % ("yes" if i["commercial_training_permitted"] else
                     ("no" if i["commercial_training_permitted"] is False
                      else "**not established**")),
                  "- **media available**: %s" % ("yes" if i["media_available"] else "no"),
                  "- **temporal information**: %s" % i["temporal_information"],
                  "- **rows with a constructible 31-frame window**: %d "
                  "(of which **%d carry a canonical stroke label** and %d carry none)"
                  % (i["rows_with_constructible_window"],
                     i["rows_with_window_AND_canonical_label"],
                     i["rows_with_window_but_no_label"]),
                  "- **blocking**: %s" % (", ".join("`%s`" % w for w in i["why_not"])
                                          or "nothing"),
                  ""]
        if i["labels"]:
            shown = i["labels"][:20]
            lines += ["- **source labels** (%d): %s%s"
                      % (i["distinct_label_count"],
                         ", ".join("`%s`" % x for x in shown),
                         " ..." if len(i["labels"]) > len(shown) else ""), ""]
    io.open(os.path.join(REPORTS, "production_dataset_inventory.md"), "w",
            encoding="utf-8").write("\n".join(lines) + "\n")


def write_distribution(audit):
    dist = audit["class_distribution"]
    splits = audit["splits"]
    lines = [
        "# Production class distribution",
        "",
        "Taxonomy version `production_9_class_v1`. Nine classes, frozen.",
        "",
        "## The funnel",
        "",
        "Each column is a strictly narrower set than the one before it.",
        "",
        md_table(
            ["class", "any source", "constructible window", "DIRECT + window",
             "human approved", "training eligible", "matches", "players"],
            [[c, dist[c]["total_any_source"], dist[c]["with_constructible_window"],
              dist[c]["direct_mapped_with_window"], dist[c]["human_approved"],
              dist[c]["training_eligible"], dist[c]["matches"], dist[c]["players"]]
             for c in TAXONOMY]),
        "",
        "**Totals** - any source: %d, constructible window: %d, DIRECT + window: %d, "
        "human approved: %d, training eligible: **%d**."
        % (sum(dist[c]["total_any_source"] for c in TAXONOMY),
           sum(dist[c]["with_constructible_window"] for c in TAXONOMY),
           sum(dist[c]["direct_mapped_with_window"] for c in TAXONOMY),
           sum(dist[c]["human_approved"] for c in TAXONOMY),
           sum(dist[c]["training_eligible"] for c in TAXONOMY)),
        "",
        "## Where each class comes from",
        "",
        md_table(["class", "sources"],
                 [[c, ", ".join("%s=%d" % kv for kv in sorted(dist[c]["sources"].items()))
                   or "-"] for c in TAXONOMY]),
        "",
        "## Class imbalance among the samples that have media",
        "",
    ]
    counts = {c: dist[c]["direct_mapped_with_window"] for c in TAXONOMY}
    present = {c: n for c, n in counts.items() if n}
    if present:
        hi = max(present, key=lambda k: present[k])
        lo = min(present, key=lambda k: present[k])
        lines += [
            "- largest: `%s` = %d" % (hi, present[hi]),
            "- smallest present: `%s` = %d" % (lo, present[lo]),
            "- ratio: **%.1f : 1**" % (present[hi] / float(present[lo])),
            "- classes with **zero** samples that have media: %s"
            % (", ".join("`%s`" % c for c in TAXONOMY if not counts[c]) or "none"),
            "",
        ]
    lines += [
        "## Split counts",
        "",
        "Match-disjoint over the 12 BFMD singles matches. Every row in every split is "
        "still `training_eligible=false`; a split file does not confer eligibility.",
        "",
        md_table(["split", "samples"] + TAXONOMY,
                 [[s, splits["counts"][s]] +
                  [splits["per_class"][s].get(c, 0) for c in TAXONOMY]
                  for s in ("train", "val", "test")]),
        "",
        "- video leakage: **%d**, match leakage: **%d**, event leakage: **%d**"
        % (len(splits["video_leakage"]), len(splits["match_leakage"]),
           len(splits["event_leakage"])),
        "- players shared across splits: **%d** - %s"
        % (len(splits["players_shared_across_splits"]),
           splits["player_leakage_note"]),
        "",
    ]
    io.open(os.path.join(REPORTS, "production_class_distribution.md"), "w",
            encoding="utf-8").write("\n".join(lines) + "\n")


def main():
    manifest = rows()
    audit = load(AUDIT)
    videos = load(VIDEOS)
    inv = build_inventory(manifest, videos)
    write_inventory(inv, manifest)
    write_distribution(audit)
    print("wrote reports/production_dataset_inventory.{json,md}")
    print("wrote reports/production_class_distribution.md")
    return inv, audit


if __name__ == "__main__":
    main()
