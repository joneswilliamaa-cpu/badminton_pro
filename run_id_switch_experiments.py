"""
STEP 10-11 — measure each fix in isolation, on both videos, on identical frames.

Configurations
    baseline           recovery off (the pre-recovery system)
    original_recovery  staleness gate 12, ambiguity off      <- the regressing version
    ambiguity_fix      staleness gate 12, ambiguity ON       <- Step 4 alone
    final_fix          staleness bound to max_lost_frames, ambiguity ON

The corrected ID-switch heuristic is applied uniformly to every configuration, including
the baseline, because it is the measuring instrument and not part of any fix. Original
heuristic counts are carried in the report separately so the effect of correcting the
instrument is visible rather than hidden inside the fix.
"""
from __future__ import annotations

import argparse
import json
import os

import numpy as np

from player_tracking.config import load_config
from player_tracking.perception_pipeline import PerceptionPipeline
from player_tracking.schemas import to_jsonable
from player_tracking.tracking_metrics import summarise

HERE = os.path.dirname(os.path.abspath(__file__))
REAL = ("high_confidence", "recovered_low_confidence")


def variant(cfg, name, floor):
    c = json.loads(json.dumps(cfg))
    if name == "baseline":
        return c, False
    c["detector"]["min_confidence"] = floor
    c["detection_recovery"]["min_candidate_confidence"] = floor
    if name == "original_recovery":
        c["detection_recovery"]["max_frames_since_real_detection"] = 12
        c["detection_recovery"]["ambiguity_rejection"] = False
    elif name == "ambiguity_fix":
        c["detection_recovery"]["max_frames_since_real_detection"] = 12
        c["detection_recovery"]["ambiguity_rejection"] = True
    elif name == "final_fix":
        c["detection_recovery"]["max_frames_since_real_detection"] = None
        c["detection_recovery"]["ambiguity_rejection"] = True
    elif name == "staleness_only":
        # isolates fix 2: the measured root cause, with the unproven ambiguity gate off
        c["detection_recovery"]["max_frames_since_real_detection"] = None
        c["detection_recovery"]["ambiguity_rejection"] = False
    else:
        raise ValueError(name)
    return c, True


def measure(name, meta, records, events, raw, expected, pipe):
    cv = [f for f in records if f["court"]["valid"]]
    n = max(len(cv), 1)

    def prov(fr):
        ps = [p for p in fr["players"] if p["is_player"]]
        return (len(ps), sum(1 for p in ps if p["detection_source"] in REAL),
                sum(1 for p in ps if p["detection_source"] == "predicted"))

    all4 = sum(1 for f in cv if prov(f)[0] == expected)
    all4_real = sum(1 for f in cv if prov(f)[1] == expected)
    a_at = sum(1 for r in raw if r["court_valid"]
               and r["high_conf_in_court"] == expected)
    rep = summarise(meta, records, events, expected_players=expected)
    rows = {k: sum(1 for fr in records for p in fr["players"]
                   if p["is_player"] and p["detection_source"] == k)
            for k in ("high_confidence", "recovered_low_confidence", "predicted")}
    st = meta["stage_timing"]
    return {
        "config": name,
        "frames_processed": meta["frames_processed"],
        "court_valid_frames": len(cv),
        "raw_detector_all4_rate": round(a_at / n, 4),
        "all4_rate": round(all4 / n, 4),
        "all4_detector_evidenced_rate": round(all4_real / n, 4),
        "recovered_rows": rows["recovered_low_confidence"],
        "predicted_rows": rows["predicted"],
        "high_confidence_rows": rows["high_confidence"],
        "heuristic_id_switch_flags": rep["stability"]["possible_id_switches"],
        "heuristic_flag_detail": rep["stability"]["possible_id_switch_detail"],
        "player_tracks": rep["tracks"]["player_tracks"],
        "non_player_tracks": rep["tracks"]["non_player_tracks"],
        "fragmentation_lost_episodes":
            rep["stability"]["fragmentation_total_lost_episodes"],
        "recovery_accepted": meta.get("n_recovery_events", 0),
        "recovery_rejected": meta.get("n_recovery_rejections", 0),
        "recovery_ms_per_frame": st.get("detection_recovery", {}).get("ms_per_frame", 0.0),
        "tracker_ms_per_frame": st.get("tracker_update", {}).get("ms_per_frame", 0.0),
        "fps_end_to_end": meta["fps_end_to_end"],
        "peak_vram_mb": meta["peak_vram_mb"],
        "rejection_by_gate": _gate_counts(pipe),
    }


def _gate_counts(pipe):
    import collections
    return {k: int(v) for k, v in collections.Counter(
        r["failed_gate"] for r in pipe.tracker.recovery_rejections).most_common()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video1", required=True)
    ap.add_argument("--video2", required=True)
    ap.add_argument("--floor", type=float, default=0.03)
    ap.add_argument("--chunk", type=int, default=8)
    ap.add_argument("--out-dir", default=os.path.join(HERE, "outputs", "id_switch_fix"))
    a = ap.parse_args()

    cfg = load_config()
    os.makedirs(os.path.join(a.out_dir, "experiments"), exist_ok=True)
    os.makedirs(os.path.join(a.out_dir, "metrics"), exist_ok=True)

    plan = [
        ("video1", a.video1, 180.0, 60.0, 4,
         ["staleness_only"]),
        ("video2", a.video2, 300.0, 60.0, 4,
         ["staleness_only"]),
    ]

    results = {}
    for vid, path, start, secs, expected, configs in plan:
        results[vid] = {}
        for name in configs:
            c, enable = variant(cfg, name, a.floor)
            print(f"=== {vid} / {name} ===", flush=True)
            pipe = PerceptionPipeline(c, chunk=a.chunk, enable_recovery=enable)
            meta, records, events, raw = pipe.run(path, start=start, seconds=secs)
            results[vid][name] = measure(name, meta, records, events, raw,
                                         expected, pipe)
            with open(os.path.join(a.out_dir, "experiments",
                                   f"{vid}_{name}.json"), "w", encoding="utf-8") as f:
                json.dump(to_jsonable(results[vid][name]), f, indent=1)

    for vid in results:
        with open(os.path.join(a.out_dir, "metrics", f"{vid}_comparison.json"),
                  "w", encoding="utf-8") as f:
            json.dump(to_jsonable(results[vid]), f, indent=1)

    for vid, rs in results.items():
        print(f"\n{'=' * 96}\n{vid}\n{'-' * 96}")
        hdr = f"{'metric':<34}" + "".join(f"{k[:17]:>19}" for k in rs)
        print(hdr)
        for metric in ("raw_detector_all4_rate", "all4_detector_evidenced_rate",
                       "all4_rate", "recovered_rows", "predicted_rows",
                       "heuristic_id_switch_flags", "player_tracks",
                       "non_player_tracks", "recovery_accepted", "recovery_rejected",
                       "recovery_ms_per_frame", "fps_end_to_end"):
            line = f"{metric:<34}"
            for k in rs:
                v = rs[k][metric]
                line += f"{v:>19.4f}" if isinstance(v, float) else f"{v:>19}"
            print(line)


if __name__ == "__main__":
    main()
