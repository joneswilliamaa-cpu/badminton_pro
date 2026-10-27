"""
Read-only audit of the stroke and rally annotation corpus.

Answers, with counts rather than claims:
  - how many strokes / contacts / rallies exist, per dataset and per video
  - which source label vocabulary each dataset uses (verbatim, never unified)
  - whether stroke rally_ids join to rally rally_ids  (they do NOT - see report)
  - which strokes have a contact_frame
  - what per-frame evidence (pose, shuttle) is available around a contact frame
  - the declared video-level splits

Writes nothing except the JSON report it is asked for. Modifies no annotation file.

USAGE
    .venv313/Scripts/python.exe scripts/audit_stroke_rally_data.py
    .venv313/Scripts/python.exe scripts/audit_stroke_rally_data.py --out reports/x.json
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UNIFIED = os.path.join(ROOT, "badminton_dataset", "unified")
ANN = os.path.join(UNIFIED, "annotations")
SPLITS = os.path.join(UNIFIED, "splits")

STROKES = os.path.join(ANN, "strokes", "stroke_annotations.jsonl")
CONTACTS = os.path.join(ANN, "contacts", "contact_annotations.jsonl")
RALLIES = os.path.join(ANN, "rallies", "rally_annotations.jsonl")
OUTCOMES = os.path.join(ANN, "outcomes", "rally_outcomes.jsonl")
SHUTTLE = os.path.join(ANN, "shuttle", "shuttle_trajectories.jsonl")
POSE = os.path.join(ANN, "pose", "pose_annotations.jsonl")


def rows(path, limit=None):
    """Stream a JSONL file. Never loads 1.5 GB at once."""
    n = 0
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            yield json.loads(line)
            n += 1
            if limit and n >= limit:
                return


def load_splits():
    out = {}
    for name in ("train", "val", "test", "unseen_video_test"):
        path = os.path.join(SPLITS, f"{name}.txt")
        entries = []
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as fh:
                for line in fh:
                    line = line.rstrip("\n")
                    if not line.strip():
                        continue
                    parts = line.split("\t")
                    if len(parts) >= 2:
                        entries.append({"dataset": parts[0], "video_id": parts[1]})
        out[name] = entries
    return out


def audit_strokes():
    per_dataset = collections.defaultdict(lambda: {
        "count": 0,
        "videos": set(),
        "labels": collections.Counter(),
        "with_contact_frame": 0,
        "without_contact_frame": 0,
        "with_player_id": 0,
        "rally_id_samples": set(),
        "label_scripts": collections.Counter(),
        "mapping_status": collections.Counter(),
        "serve_types": collections.Counter(),
    })
    per_video = collections.Counter()
    for r in rows(STROKES):
        ds = r.get("dataset")
        d = per_dataset[ds]
        d["count"] += 1
        vid = r.get("video_id")
        d["videos"].add(vid)
        per_video[(ds, vid)] += 1
        d["labels"][r.get("stroke_label")] += 1
        d["label_scripts"][r.get("stroke_label_script")] += 1
        d["mapping_status"][r.get("mapping_status")] += 1
        if r.get("serve_type"):
            d["serve_types"][r.get("serve_type")] += 1
        if r.get("contact_frame") is not None:
            d["with_contact_frame"] += 1
        else:
            d["without_contact_frame"] += 1
        if r.get("player_id"):
            d["with_player_id"] += 1
        if len(d["rally_id_samples"]) < 5 and r.get("rally_id"):
            d["rally_id_samples"].add(str(r.get("rally_id")))

    out = {}
    for ds, d in per_dataset.items():
        out[ds] = {
            "strokes": d["count"],
            "videos": len(d["videos"]),
            "distinct_source_labels": len(d["labels"]),
            "source_label_counts": dict(d["labels"].most_common()),
            "label_scripts": dict(d["label_scripts"]),
            "mapping_status": dict(d["mapping_status"]),
            "serve_types": dict(d["serve_types"].most_common()),
            "with_contact_frame": d["with_contact_frame"],
            "without_contact_frame": d["without_contact_frame"],
            "with_player_id": d["with_player_id"],
            "rally_id_samples": sorted(d["rally_id_samples"]),
        }
    return out, per_video


def audit_rallies():
    per_dataset = collections.defaultdict(lambda: {
        "count": 0, "videos": set(), "with_frames": 0, "with_ms": 0,
        "derived_source": 0, "explicit_source": 0, "rally_id_samples": set(),
        "durations_ms": [],
    })
    for r in rows(RALLIES):
        ds = r.get("dataset")
        d = per_dataset[ds]
        d["count"] += 1
        d["videos"].add(r.get("video_id"))
        sf, ef = r.get("start_frame"), r.get("end_frame")
        if isinstance(sf, int) and isinstance(ef, int):
            d["with_frames"] += 1
        s_ms, e_ms = r.get("start_timestamp_ms"), r.get("end_timestamp_ms")
        if s_ms is not None and e_ms is not None:
            d["with_ms"] += 1
            d["durations_ms"].append(e_ms - s_ms)
        src = str(r.get("source") or "")
        if src.startswith("derived:"):
            d["derived_source"] += 1
        else:
            d["explicit_source"] += 1
        if len(d["rally_id_samples"]) < 5 and r.get("rally_id"):
            d["rally_id_samples"].add(str(r.get("rally_id")))

    out = {}
    for ds, d in per_dataset.items():
        dur = sorted(d["durations_ms"])
        out[ds] = {
            "rallies": d["count"],
            "videos": len(d["videos"]),
            "with_frame_boundaries": d["with_frames"],
            "with_ms_boundaries": d["with_ms"],
            "source_explicit": d["explicit_source"],
            "source_derived": d["derived_source"],
            "boundary_provenance": ("EXPLICIT_SOURCE" if d["derived_source"] == 0
                                    else "DERIVED" if d["explicit_source"] == 0
                                    else "MIXED"),
            "rally_id_samples": sorted(d["rally_id_samples"]),
            "duration_ms_min": dur[0] if dur else None,
            "duration_ms_median": dur[len(dur) // 2] if dur else None,
            "duration_ms_max": dur[-1] if dur else None,
        }
    return out


def audit_rally_id_join():
    """
    Do stroke rally_ids join to rally rally_ids? Checked per (dataset, video).

    This is the join every downstream consumer assumes works.
    """
    stroke_keys = collections.defaultdict(set)
    for r in rows(STROKES):
        if r.get("rally_id"):
            stroke_keys[(r.get("dataset"), r.get("video_id"))].add(str(r["rally_id"]))
    rally_keys = collections.defaultdict(set)
    for r in rows(RALLIES):
        if r.get("rally_id"):
            rally_keys[(r.get("dataset"), r.get("video_id"))].add(str(r["rally_id"]))

    per_dataset = collections.defaultdict(lambda: {
        "videos_compared": 0, "stroke_ids": 0, "rally_ids": 0, "intersecting_ids": 0,
        "videos_with_zero_overlap": 0, "example": None})
    for key, s_ids in stroke_keys.items():
        ds = key[0]
        r_ids = rally_keys.get(key, set())
        d = per_dataset[ds]
        d["videos_compared"] += 1
        d["stroke_ids"] += len(s_ids)
        d["rally_ids"] += len(r_ids)
        inter = s_ids & r_ids
        d["intersecting_ids"] += len(inter)
        if not inter:
            d["videos_with_zero_overlap"] += 1
            if d["example"] is None:
                d["example"] = {
                    "video_id": key[1],
                    "stroke_rally_id_sample": sorted(s_ids)[:4],
                    "rally_rally_id_sample": sorted(r_ids)[:4],
                }
    out = {}
    for ds, d in per_dataset.items():
        out[ds] = dict(d)
        out[ds]["join_works"] = d["intersecting_ids"] > 0
    return out


def audit_perframe_coverage(target_videos, window=15):
    """
    For a sample of contact frames, is there pose and shuttle evidence in the window?

    This is the question that decides whether a temporal stroke model is trainable at
    all: a label with no frames around it cannot become a window.
    """
    contacts = collections.defaultdict(list)
    for r in rows(CONTACTS):
        vid = r.get("video_id")
        if vid in target_videos and r.get("contact_frame") is not None:
            contacts[vid].append(int(r["contact_frame"]))

    shuttle_frames = collections.defaultdict(set)
    for r in rows(SHUTTLE):
        vid = r.get("video_id")
        if vid in target_videos and r.get("frame_id") is not None:
            shuttle_frames[vid].add(int(r["frame_id"]))

    pose_frames = collections.defaultdict(set)
    pose_players = collections.Counter()
    pose_named = 0
    pose_total = 0
    for r in rows(POSE):
        vid = r.get("video_id")
        pose_total += 1
        if r.get("player_id"):
            pose_named += 1
        if vid in target_videos and r.get("frame_id") is not None:
            pose_frames[vid].add(int(r["frame_id"]))
            pose_players[vid] += 1

    out = {}
    for vid in sorted(target_videos):
        cf = sorted(contacts.get(vid, []))
        sh = shuttle_frames.get(vid, set())
        po = pose_frames.get(vid, set())
        full_pose = full_shuttle = any_pose = any_shuttle = 0
        for f in cf:
            want = set(range(f - window, f + window + 1))
            n_po = len(want & po)
            n_sh = len(want & sh)
            if n_po == len(want):
                full_pose += 1
            if n_sh == len(want):
                full_shuttle += 1
            if n_po:
                any_pose += 1
            if n_sh:
                any_shuttle += 1
        out[vid] = {
            "contacts": len(cf),
            "shuttle_frames": len(sh),
            "pose_rows": pose_players[vid],
            "pose_distinct_frames": len(po),
            f"contacts_with_full_pose_window_+-{window}": full_pose,
            f"contacts_with_full_shuttle_window_+-{window}": full_shuttle,
            "contacts_with_any_pose_in_window": any_pose,
            "contacts_with_any_shuttle_in_window": any_shuttle,
        }
    return out, {"pose_rows_total": pose_total, "pose_rows_with_player_id": pose_named}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default=os.path.join(ROOT, "reports",
                                                  "stroke_rally_data_audit.json"))
    ap.add_argument("--window", type=int, default=15)
    a = ap.parse_args(argv)

    print("scanning strokes ...", file=sys.stderr)
    strokes, per_video = audit_strokes()
    print("scanning rallies ...", file=sys.stderr)
    rallies = audit_rallies()
    print("checking the stroke -> rally join ...", file=sys.stderr)
    join = audit_rally_id_join()
    splits = load_splits()

    bfmd_videos = sorted({v for (ds, v) in per_video if ds == "BFMD"})
    sample = bfmd_videos[:3] + [e["video_id"] for e in splits["unseen_video_test"]
                                if e["dataset"] == "BFMD"]
    sample = sorted(set(sample))
    print(f"scanning per-frame coverage for {len(sample)} BFMD videos "
          f"(streams 1.5 GB of pose) ...", file=sys.stderr)
    coverage, pose_totals = audit_perframe_coverage(set(sample), a.window)

    report = {
        "audit_version": "stroke_rally_data_audit/1",
        "note": "Read-only. Counts measured from the annotation corpus, nothing inferred.",
        "strokes_by_dataset": strokes,
        "rallies_by_dataset": rallies,
        "stroke_to_rally_join": join,
        "pose_totals": pose_totals,
        "per_frame_coverage_sample": coverage,
        "coverage_window_frames": a.window,
        "splits": {k: {"entries": len(v),
                       "by_dataset": dict(collections.Counter(e["dataset"] for e in v)),
                       "videos": v}
                   for k, v in splits.items()},
        "strokes_per_video_top": [
            {"dataset": ds, "video_id": v, "strokes": n}
            for (ds, v), n in per_video.most_common(20)],
    }
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1, ensure_ascii=False)
    print(json.dumps({k: report[k] for k in
                      ("strokes_by_dataset", "rallies_by_dataset",
                       "stroke_to_rally_join")},
                     indent=1, ensure_ascii=False))
    print(f"\nwrote {a.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
