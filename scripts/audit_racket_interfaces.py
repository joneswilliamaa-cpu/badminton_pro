"""
STEP 1 - audit the interfaces player-racket association would consume, empirically.

    python scripts/audit_racket_interfaces.py
    python scripts/audit_racket_interfaces.py --seconds 4 --clips kff_1080p

WHY THIS RUNS THE REAL PIPELINE RATHER THAN READING THE CODE
    The questions STEP 1 asks - do racket detections duplicate, has NMS been applied, can
    several rackets appear, is the confidence calibrated - are all properties of what the
    detector EMITS on real frames, not of what the code says it does. Reading
    `RacketComponent.detect_chunk` establishes that no NMS is applied; only running it
    establishes whether that matters.

WHAT IT WRITES
    outputs/racket_association/audit/interface_audit.json
    outputs/racket_association/capture/<clip>.jsonl      (the frame records, reused later
                                                          as the association mining input)

The capture is deliberately the SAME artefact the ground-truth miner reads, so the audit
and the dataset cannot describe two different runs of the detector.
"""
from __future__ import annotations

import argparse
import collections
import copy
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import yaml                                                        # noqa: E402

from src.unified_pipeline import UnifiedPerceptionPipeline         # noqa: E402

OUT = os.path.join(HERE, "outputs", "racket_association")

# The seven distinct SOURCE videos in this project. Association ground truth has to be
# split by source, so the split's feasibility is a property of this list.
SOURCES = [
    ("video1_kff", r"C:\Users\Welcome\Downloads\KFF Singapore Badminton Open 2026  Rankireddy_Shetty (IND) [4] vs Lee_Yang (TPE)  R16 - BWF TV (1080p, h264) - Trim.mp4", 200.0, "broadcast 1080p doubles, camera cuts"),
    ("video2_edwin", r"C:\Users\Welcome\Desktop\EDWIN JOY _ KERALA STATE SENIOR RANKING BADMINTON 2026.mp4", 300.0, "720p60 doubles, court valid throughout, no cuts"),
    ("video3_usopen", r"C:\Users\Welcome\Downloads\YONEX US Open 2026  Su Li Yang (TPE) [8] vs Kidambi Srikanth (IND) [5]  F - BWF TV (1080p, h264) - Trim.mp4", 200.0, "broadcast 1080p SINGLES"),
    ("video4_allindia", r"C:\Users\Welcome\Downloads\s Ashith & Amrutha - ALL INDIA SENIOR RANKING TOURNAMENT - Trim.mp4", 40.0, "mixed doubles, few cuts"),
    ("video5_lindan", r"C:\Users\Welcome\Downloads\Lin Dan Vs. Lee Chong Wei - best rallies and highlights from Asian Championship - Trim.mp4", 0.0, "edited highlights, singles"),
    ("video21_amateur", r"C:\Users\Welcome\Downloads\21_ Video.mp4", 30.0, "amateur 1080p, mostly court-invalid"),
    ("night_portrait", r"C:\Users\Welcome\Downloads\Pixel 6 Night video test Badminton Gameplay.mp4", 0.0, "night, PORTRAIT 720x1280, mostly predicted"),
]


def load_cfg():
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
              encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    with open(os.path.join(HERE, cfg["base_config"]), encoding="utf-8") as f:
        base = yaml.safe_load(f)
    base["detector"]["min_confidence"] = cfg["detector_overrides"][
        "person_min_confidence"]
    cfg["output"]["annotated_video"] = False
    cfg["benchmark"] = {"enabled": False, "cuda_sync": False, "warmup_frames": 0}
    return cfg, base


def iou(a, b):
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    w, h = max(0.0, x2 - x1), max(0.0, y2 - y1)
    inter = w * h
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def audit_records(recs, width, height):
    """Every STEP 1 question, answered from what the pipeline actually emitted."""
    a = {
        "frames": len(recs),
        "source_wh": [width, height],
        "racket": {
            "frames_with_any": 0, "total": 0,
            "per_frame_histogram": collections.Counter(),
            "confidence": [],
            "out_of_frame_bounds": 0, "degenerate_boxes": 0, "non_finite": 0,
            "duplicate_pairs_iou_ge_0.5": 0, "duplicate_pairs_iou_ge_0.7": 0,
            "max_pair_iou_seen": 0.0,
            "area_px": [], "aspect": [],
            "confidence_sorted_descending_frames": 0,
        },
        "players": {
            "frames_with_any": 0, "total": 0,
            "per_frame_histogram": collections.Counter(),
            "provenance": collections.Counter(),
            "is_player": collections.Counter(),
            "out_of_frame_bounds": 0,
            "pose_present": 0, "pose_absent": 0,
            "pose_status": collections.Counter(),
        },
        "alignment": {"frame_index_gaps": 0, "timestamp_non_monotonic": 0,
                      "first_index": None, "last_index": None},
        "court": collections.Counter(),
        "shot": {"boundaries": 0, "dissolves": 0},
    }
    prev_i = prev_t = None
    for r in recs:
        i, t = r["frame_index"], r["timestamp_seconds"]
        if a["alignment"]["first_index"] is None:
            a["alignment"]["first_index"] = i
        a["alignment"]["last_index"] = i
        if prev_i is not None and i != prev_i + 1:
            a["alignment"]["frame_index_gaps"] += 1
        if prev_t is not None and t < prev_t:
            a["alignment"]["timestamp_non_monotonic"] += 1
        prev_i, prev_t = i, t

        a["court"][bool(r["court"]["valid"])] += 1
        if r["shot"]["is_boundary"]:
            a["shot"]["boundaries"] += 1
        if r["shot"].get("is_dissolve"):
            a["shot"]["dissolves"] += 1

        rk = r.get("rackets") or []
        a["racket"]["per_frame_histogram"][len(rk)] += 1
        a["racket"]["total"] += len(rk)
        if rk:
            a["racket"]["frames_with_any"] += 1
        confs = []
        for d in rk:
            b, c = d["bbox"], d["confidence"]
            confs.append(c)
            a["racket"]["confidence"].append(c)
            if not all(math.isfinite(float(v)) for v in b):
                a["racket"]["non_finite"] += 1
                continue
            w, h = b[2] - b[0], b[3] - b[1]
            if w <= 0 or h <= 0:
                a["racket"]["degenerate_boxes"] += 1
                continue
            a["racket"]["area_px"].append(w * h)
            a["racket"]["aspect"].append(w / h)
            if b[0] < -1 or b[1] < -1 or b[2] > width + 1 or b[3] > height + 1:
                a["racket"]["out_of_frame_bounds"] += 1
        if confs == sorted(confs, reverse=True):
            a["racket"]["confidence_sorted_descending_frames"] += 1
        for x in range(len(rk)):
            for y in range(x + 1, len(rk)):
                v = iou(rk[x]["bbox"], rk[y]["bbox"])
                a["racket"]["max_pair_iou_seen"] = max(
                    a["racket"]["max_pair_iou_seen"], v)
                if v >= 0.5:
                    a["racket"]["duplicate_pairs_iou_ge_0.5"] += 1
                if v >= 0.7:
                    a["racket"]["duplicate_pairs_iou_ge_0.7"] += 1

        pl = r.get("players") or []
        a["players"]["per_frame_histogram"][len(pl)] += 1
        a["players"]["total"] += len(pl)
        if pl:
            a["players"]["frames_with_any"] += 1
        for p in pl:
            a["players"]["provenance"][p["provenance"]] += 1
            a["players"]["is_player"][str(p.get("is_player"))] += 1
            b = p["bbox"]
            if b[0] < -1 or b[1] < -1 or b[2] > width + 1 or b[3] > height + 1:
                a["players"]["out_of_frame_bounds"] += 1
            pose = p.get("pose")
            if pose is None:
                a["players"]["pose_absent"] += 1
            elif isinstance(pose, dict):
                st = pose.get("status")
                a["players"]["pose_status"][str(st)] += 1
                if pose.get("keypoints"):
                    a["players"]["pose_present"] += 1
                else:
                    a["players"]["pose_absent"] += 1
    return a


def finalise(a):
    import statistics
    for grp, keys in (("racket", ("confidence", "area_px", "aspect")),):
        for k in keys:
            v = sorted(a[grp][k])
            a[grp][k] = ({} if not v else {
                "n": len(v), "min": round(v[0], 4),
                "p25": round(v[len(v) // 4], 4),
                "median": round(statistics.median(v), 4),
                "p75": round(v[(3 * len(v)) // 4], 4),
                "max": round(v[-1], 4), "mean": round(statistics.fmean(v), 4)})
    for grp in ("racket", "players"):
        for k, v in list(a[grp].items()):
            if isinstance(v, collections.Counter):
                a[grp][k] = {str(kk): int(vv) for kk, vv in sorted(v.items())}
    a["court"] = {str(k): int(v) for k, v in a["court"].items()}
    a["racket"]["max_pair_iou_seen"] = round(a["racket"]["max_pair_iou_seen"], 4)
    return a


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=10.0)
    ap.add_argument("--clips", default=None)
    ap.add_argument("--out-dir", default=OUT)
    a = ap.parse_args()
    cap_dir = os.path.join(a.out_dir, "capture")
    aud_dir = os.path.join(a.out_dir, "audit")
    os.makedirs(cap_dir, exist_ok=True)
    os.makedirs(aud_dir, exist_ok=True)

    cfg, base = load_cfg()
    want = None if not a.clips else set(a.clips.split(","))
    per_clip, failures = {}, []

    for name, path, start, desc in SOURCES:
        if want and name not in want:
            continue
        if not os.path.exists(path):
            failures.append({"clip": name, "reason": "source video not found",
                             "path": path})
            print(f"  {name:18s} SOURCE MISSING", flush=True)
            continue
        c = copy.deepcopy(cfg)
        c["video"] = {"start_sec": float(start), "seconds": float(a.seconds)}
        pipe = UnifiedPerceptionPipeline(c, base)
        recs = []
        meta = pipe.run(path, on_record=recs.append)
        # `meta["video"]` is the PATH; the frame size is top-level (VideoReader.meta()).
        w, h = int(meta["width"]), int(meta["height"])
        with open(os.path.join(cap_dir, f"{name}.jsonl"), "w", encoding="utf-8") as f:
            for r in recs:
                f.write(json.dumps(r, default=str) + "\n")
        aud = finalise(audit_records(recs, w, h))
        aud["description"] = desc
        aud["source"] = path
        aud["start_sec"] = start
        per_clip[name] = aud
        r = aud["racket"]
        print(f"  {name:18s} {aud['frames']:4d} frames  {w}x{h}  "
              f"rackets {r['total']:4d} in {r['frames_with_any']:4d} frames  "
              f"dup(IoU>=.5) {r['duplicate_pairs_iou_ge_0.5']:3d}  "
              f"players {aud['players']['total']:5d}", flush=True)
        del pipe

    doc = {
        "question": "What do the racket / player / pose interfaces actually emit?",
        "n_sources_available": len(per_clip),
        "sources_missing": failures,
        "per_clip": per_clip,
        "totals": {
            "frames": sum(v["frames"] for v in per_clip.values()),
            "rackets": sum(v["racket"]["total"] for v in per_clip.values()),
            "players": sum(v["players"]["total"] for v in per_clip.values()),
            "duplicate_racket_pairs_iou_ge_0.5": sum(
                v["racket"]["duplicate_pairs_iou_ge_0.5"] for v in per_clip.values()),
            "racket_boxes_out_of_frame": sum(
                v["racket"]["out_of_frame_bounds"] for v in per_clip.values()),
            "racket_boxes_non_finite": sum(
                v["racket"]["non_finite"] for v in per_clip.values()),
        },
    }
    with open(os.path.join(aud_dir, "interface_audit.json"), "w",
              encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    print(f"\n  totals: {json.dumps(doc['totals'])}")
    print(f"  wrote {os.path.join(aud_dir, 'interface_audit.json')}")


if __name__ == "__main__":
    main()
