"""
Run the identity-continuity analysis over a video and write the STEP 1-12 outputs.

    python analyze_identity_continuity.py VIDEO --tag video2 --start 300 --seconds 60
    python analyze_identity_continuity.py VIDEO --tag video2 --calibrate

--calibrate prints the measured score distributions used to set the thresholds, and
exits without classifying. Thresholds must come from those distributions, so this is run
FIRST and the config updated before any classification result is reported.

The analysis never rewrites a track id. `identity_continuity` is added to the perception
record as an ADDITIVE field, null when no event applies.
"""
from __future__ import annotations

import argparse
import json
import os

import numpy as np

from player_tracking.config import load_config
from player_tracking.identity_continuity import (TRACK_FRAGMENTATION,
                                                 summarise_events)
from player_tracking.perception_pipeline import PerceptionPipeline
from player_tracking.schemas import to_jsonable

HERE = os.path.dirname(os.path.abspath(__file__))


def variant(cfg, name, floor):
    c = json.loads(json.dumps(cfg))
    if name == "baseline":
        return c, False
    c["detector"]["min_confidence"] = floor
    c["detection_recovery"]["min_candidate_confidence"] = floor
    if name == "original_recovery":
        c["detection_recovery"]["max_frames_since_real_detection"] = 12
    elif name == "fixed_recovery":
        c["detection_recovery"]["max_frames_since_real_detection"] = None
    else:
        raise ValueError(name)
    return c, True


def attach_continuity(records, events):
    """
    STEP 15 — additive metadata. Track ids are NOT rewritten (STEP 16).

    Only continuation-type events are attached, keyed by the NEW track, because that is
    the row a consumer is looking at when it needs to know "is this id a fresh player or
    the same one again?".
    """
    by_new = {}
    for e in events:
        if e["new_track_id"] is None:
            continue
        prev = by_new.get(e["new_track_id"])
        if prev is None or e["confidence"] > prev["confidence"]:
            by_new[e["new_track_id"]] = e
    attached = 0
    for fr in records:
        for p in fr["players"]:
            e = by_new.get(p["track_id"])
            if e is None or e["old_track_id"] is None:
                p["identity_continuity"] = None
                continue
            p["identity_continuity"] = {
                "continuation_of_track": e["old_track_id"],
                "event_type": e["classification"],
                "confidence": e["confidence"],
                "temporal_gap_frames": e["evidence"].get("temporal_gap_frames"),
                "prediction_distance_px": e["evidence"].get("prediction_distance_px"),
            }
            attached += 1
    return attached


def run_one(cfg, video, start, seconds, chunk, name, floor):
    c, enable = variant(cfg, name, floor)
    pipe = PerceptionPipeline(c, chunk=chunk, enable_recovery=enable)
    meta, records, events, raw = pipe.run(video, start=start, seconds=seconds)
    analysis = pipe.continuity.analyse()
    metrics = summarise_events(analysis, meta["fps"], meta["frames_processed"])
    return pipe, meta, records, events, analysis, metrics


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--tag", required=True)
    ap.add_argument("--start", type=float, default=300.0)
    ap.add_argument("--seconds", type=float, default=60.0)
    ap.add_argument("--expected", type=int, default=4)
    ap.add_argument("--chunk", type=int, default=8)
    ap.add_argument("--floor", type=float, default=0.03)
    ap.add_argument("--configs", default="baseline,original_recovery,fixed_recovery")
    ap.add_argument("--calibrate", action="store_true")
    ap.add_argument("--out-dir",
                    default=os.path.join(HERE, "outputs", "identity_continuity"))
    a = ap.parse_args()

    cfg = load_config()
    for sub in ("events", "validation", "metrics", "benchmark"):
        os.makedirs(os.path.join(a.out_dir, sub), exist_ok=True)

    if a.calibrate:
        pipe, meta, records, events, analysis, _ = run_one(
            cfg, a.video, a.start, a.seconds, a.chunk, "fixed_recovery", a.floor)
        s = np.array([p["fragmentation_score"] for p in analysis["candidate_pairs"]])
        print(f"candidate pairs: {len(s)}")
        if len(s):
            for q in (5, 10, 25, 50, 75, 90, 95):
                print(f"   p{q:<3d} {np.percentile(s, q):.4f}")
            print(f"   min {s.min():.4f}  max {s.max():.4f}")
            print("\n   component distributions:")
            for comp in ("temporal_score", "position_score", "motion_score",
                         "scale_score", "court_score"):
                v = np.array([p[comp] for p in analysis["candidate_pairs"]
                              if comp in p])
                if len(v):
                    print(f"   {comp:<16} n={len(v):4d} median {np.median(v):.3f} "
                          f"p10 {np.percentile(v, 10):.3f} "
                          f"p90 {np.percentile(v, 90):.3f}")
            gaps = np.array([p["evidence"]["temporal_gap_frames"]
                             for p in analysis["candidate_pairs"]])
            print(f"\n   temporal gaps: median {np.median(gaps):.0f} "
                  f"p90 {np.percentile(gaps, 90):.0f} max {gaps.max()}")
        with open(os.path.join(a.out_dir, "events",
                               f"{a.tag}_calibration_pairs.json"),
                  "w", encoding="utf-8") as f:
            json.dump(to_jsonable(analysis["candidate_pairs"]), f, indent=1)
        return

    all_metrics = {}
    for name in a.configs.split(","):
        print(f"=== {a.tag} / {name} ===", flush=True)
        pipe, meta, records, events, analysis, metrics = run_one(
            cfg, a.video, a.start, a.seconds, a.chunk, name, a.floor)
        st = meta["stage_timing"]
        metrics["performance"] = {
            "identity_continuity_ms_per_frame":
                st.get("identity_continuity", {}).get("ms_per_frame", 0.0),
            "total_pipeline_ms_per_frame": round(
                1000.0 * meta["wall_seconds"] / max(meta["frames_processed"], 1), 3),
            "fps_end_to_end": meta["fps_end_to_end"],
            "peak_vram_mb": meta["peak_vram_mb"],
        }
        metrics["frames_processed"] = meta["frames_processed"]
        all_metrics[name] = metrics

        if name == "fixed_recovery":
            n = attach_continuity(records, analysis["events"])
            base = os.path.join(a.out_dir, "events")
            for fn, payload in (
                    (f"{a.tag}_lifecycle_records.json", analysis["lifecycle_records"]),
                    (f"{a.tag}_candidate_pairs.json", analysis["candidate_pairs"]),
                    (f"{a.tag}_classified_events.json",
                     {"events": analysis["events"],
                      "teleports": analysis["teleports"],
                      "shot_boundaries": analysis["shot_boundaries"],
                      "dissolves": analysis["dissolves"]})):
                with open(os.path.join(base, fn), "w", encoding="utf-8") as f:
                    json.dump(to_jsonable(payload), f, indent=1)
            with open(os.path.join(a.out_dir, "events",
                                   f"{a.tag}_perception_with_continuity.json"),
                      "w", encoding="utf-8") as f:
                json.dump(to_jsonable({"meta": meta, "frames": records}), f, indent=1)
            print(f"   attached identity_continuity to {n} player rows "
                  f"(track ids UNCHANGED)")

    with open(os.path.join(a.out_dir, "metrics", f"{a.tag}.json"),
              "w", encoding="utf-8") as f:
        json.dump(to_jsonable(all_metrics), f, indent=1)

    keys = list(all_metrics)
    print(f"\n{'metric':<44}" + "".join(f"{k[:17]:>19}" for k in keys))
    for m in ("total_player_tracks", "candidate_continuation_pairs",
              "fragmentation_events", "ambiguous_events", "true_id_switches",
              "camera_cut_resets", "graphic_wipe_transitions",
              "player_reentry_events", "fragmentation_rate_per_minute",
              "median_fragmentation_score"):
        line = f"{m:<44}"
        for k in keys:
            v = all_metrics[k][m]
            line += f"{v:>19.3f}" if isinstance(v, float) else f"{v!s:>19}"
        print(line)
    print(f"\n{'continuity ms/frame':<44}"
          + "".join(f"{all_metrics[k]['performance']['identity_continuity_ms_per_frame']:>19.4f}"
                    for k in keys))


if __name__ == "__main__":
    main()
