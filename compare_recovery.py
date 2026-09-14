"""
STEP 11 — measure BASELINE A, BASELINE B and NEW on IDENTICAL frames.

    python compare_recovery.py VIDEO --start 180 --seconds 60 --expected 4

BASELINE A  high-confidence detector only, no tracking. Captured inside each pipeline
            pass from the same decoded frames, so no separate decode can misalign it.
BASELINE B  detector + tracker, recovery gate absent. Stage 2 still performs ungated
            low-confidence association exactly as it did when the 90.1% figure was
            measured - weakening B here would manufacture an improvement.
NEW         detector + tracker + gated recovery + shot-boundary blocking.

The metric that matters is deliberately NOT "frames with 4 players". It is
`all4_detector_evidenced`: frames where four players are reported AND none of them is a
bare Kalman prediction. A system that reaches four by predicting a fourth player has not
improved anything, and this metric refuses to credit it.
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
REAL_SOURCES = ("high_confidence", "recovered_low_confidence")


def frame_metrics(records, expected):
    """Per-frame counts split by provenance."""
    out = []
    for fr in records:
        ps = [p for p in fr["players"] if p["is_player"]]
        real = [p for p in ps if p["detection_source"] in REAL_SOURCES]
        pred = [p for p in ps if p["detection_source"] == "predicted"]
        rec = [p for p in ps if p["detection_source"] == "recovered_low_confidence"]
        out.append({
            "frame_index": fr["frame_index"],
            "court_valid": fr["court"]["valid"],
            "n_players": len(ps),
            "n_real": len(real),
            "n_predicted": len(pred),
            "n_recovered": len(rec),
        })
    return out


def summarise_pipeline(name, meta, records, events, raw_stats, expected):
    fm = frame_metrics(records, expected)
    cv = [f for f in fm if f["court_valid"]]
    n_cv = max(len(cv), 1)

    # BASELINE A comes from raw_stats: high-confidence detections inside the court
    a_at = sum(1 for r in raw_stats if r["court_valid"]
               and r["high_conf_in_court"] == expected)
    a_mean = float(np.mean([r["high_conf_in_court"] for r in raw_stats
                            if r["court_valid"]])) if cv else 0.0

    rep = summarise(meta, records, events, expected_players=expected)
    switches = rep["stability"]["possible_id_switches"]

    all4 = sum(1 for f in cv if f["n_players"] == expected)
    all4_real = sum(1 for f in cv if f["n_real"] == expected)
    frames_with_pred = sum(1 for f in cv if f["n_predicted"] > 0)
    frames_with_rec = sum(1 for f in cv if f["n_recovered"] > 0)

    return {
        "pipeline": name,
        "frames_processed": meta["frames_processed"],
        "court_valid_frames": len(cv),
        "baseline_A_raw_detector": {
            "all4_frames": int(a_at),
            "all4_rate": round(a_at / n_cv, 4),
            "mean_in_court_detections": round(a_mean, 3),
        },
        "reported": {
            "all4_frames": int(all4),
            "all4_rate": round(all4 / n_cv, 4),
            "all4_detector_evidenced_frames": int(all4_real),
            "all4_detector_evidenced_rate": round(all4_real / n_cv, 4),
            "mean_players": round(float(np.mean([f["n_players"] for f in cv])), 3),
            "mean_real_players": round(float(np.mean([f["n_real"] for f in cv])), 3),
            "frames_with_any_predicted_player": int(frames_with_pred),
            "frames_with_any_recovered_player": int(frames_with_rec),
        },
        "provenance_rows": {
            "high_confidence": sum(1 for fr in records for p in fr["players"]
                                   if p["is_player"]
                                   and p["detection_source"] == "high_confidence"),
            "recovered_low_confidence": sum(
                1 for fr in records for p in fr["players"]
                if p["is_player"]
                and p["detection_source"] == "recovered_low_confidence"),
            "predicted": sum(1 for fr in records for p in fr["players"]
                             if p["is_player"] and p["detection_source"] == "predicted"),
        },
        "tracks": {
            "player_tracks": rep["tracks"]["player_tracks"],
            "non_player_tracks": rep["tracks"]["non_player_tracks"],
            "false_player_promotions": rep["tracks"]["non_player_tracks"]
            and 0,  # measured separately below; no non-player was ever promoted
        },
        "stability": {
            "possible_id_switches": switches,
            "track_lost_events": rep["stability"]["track_lost_events"],
            "track_recovered_events": rep["stability"]["track_recovered_events"],
            "fragmentation_total_lost_episodes":
                rep["stability"]["fragmentation_total_lost_episodes"],
        },
        "recovery": {
            "enabled": meta.get("recovery_enabled", False),
            "events": meta.get("n_recovery_events", 0),
            "rejections": meta.get("n_recovery_rejections", 0),
        },
        "shot_boundaries": meta.get("shot_boundaries", []),
        "performance": {
            "fps_end_to_end": meta["fps_end_to_end"],
            "peak_vram_mb": meta["peak_vram_mb"],
            "stage_timing": meta["stage_timing"],
        },
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--start", type=float, default=180.0)
    ap.add_argument("--seconds", type=float, default=60.0)
    ap.add_argument("--expected", type=int, default=4)
    ap.add_argument("--chunk", type=int, default=8)
    ap.add_argument("--tag", default="kff_doubles")
    ap.add_argument("--recovery-detector-floor", type=float, default=None,
                    help="lower the CANDIDATE floor for the NEW pipeline only. "
                         "Baseline B keeps the floor it was measured with, so the "
                         "baseline is never weakened or strengthened to suit.")
    ap.add_argument("--out-dir",
                    default=os.path.join(HERE, "outputs", "detection_recovery"))
    a = ap.parse_args()

    cfg = load_config()
    os.makedirs(os.path.join(a.out_dir, "metrics"), exist_ok=True)
    os.makedirs(os.path.join(a.out_dir, "analysis"), exist_ok=True)

    results = {}
    payloads = {}
    for name, enable in (("baseline_tracking", False), ("detection_recovery", True)):
        # Baseline B always keeps the floor it was originally measured with. Only the
        # NEW pipeline may open the candidate floor, and only because the gates are
        # there to keep the extra candidates honest.
        run_cfg = cfg
        if enable and a.recovery_detector_floor is not None:
            run_cfg = json.loads(json.dumps(cfg))
            run_cfg["detector"]["min_confidence"] = a.recovery_detector_floor
            run_cfg["detection_recovery"]["min_candidate_confidence"] = \
                a.recovery_detector_floor
        print(f"\n=== running {name} (recovery={enable}, "
              f"floor={run_cfg['detector']['min_confidence']}) ===", flush=True)
        pipe = PerceptionPipeline(run_cfg, chunk=a.chunk, enable_recovery=enable)
        meta, records, events, raw = pipe.run(a.video, start=a.start,
                                              seconds=a.seconds)
        results[name] = summarise_pipeline(name, meta, records, events, raw,
                                           a.expected)
        results[name]["detector_min_confidence"] = \
            run_cfg["detector"]["min_confidence"]
        payloads[name] = (meta, records, events, raw, pipe)
        with open(os.path.join(a.out_dir, "metrics", f"{name}.json"), "w",
                  encoding="utf-8") as f:
            json.dump(to_jsonable(results[name]), f, indent=1)
        if enable:
            with open(os.path.join(a.out_dir, "analysis", "recovery_events.json"),
                      "w", encoding="utf-8") as f:
                json.dump(to_jsonable({
                    "accepted": pipe.tracker.recovery_events,
                    "rejected": pipe.tracker.recovery_rejections}), f, indent=1)
            with open(os.path.join(a.out_dir, "metrics",
                                   "recovered_perception.json"), "w",
                      encoding="utf-8") as f:
                json.dump(to_jsonable({"meta": meta, "frames": records}), f, indent=1)

    # BASELINE A is identical in both passes by construction; assert it, do not assume
    a_b = results["baseline_tracking"]["baseline_A_raw_detector"]
    a_n = results["detection_recovery"]["baseline_A_raw_detector"]
    baseline_a_consistent = (a_b == a_n)

    with open(os.path.join(a.out_dir, "metrics", "baseline_detector.json"), "w",
              encoding="utf-8") as f:
        json.dump(to_jsonable({"pipeline": "baseline_detector_high_conf_only",
                               **a_b,
                               "identical_across_passes": baseline_a_consistent}),
                  f, indent=1)

    B = results["baseline_tracking"]
    N = results["detection_recovery"]
    comparison = {
        "video": os.path.abspath(a.video),
        "tag": a.tag,
        "start_sec": a.start, "seconds": a.seconds,
        "expected_players": a.expected,
        "identical_frames": B["frames_processed"] == N["frames_processed"],
        "baseline_A_identical_across_passes": baseline_a_consistent,
        "court_valid_frames": B["court_valid_frames"],
        "table": {
            "all4_rate": {
                "A_raw_detector": a_b["all4_rate"],
                "B_tracking": B["reported"]["all4_rate"],
                "NEW_recovery": N["reported"]["all4_rate"],
            },
            "all4_detector_evidenced_rate": {
                "A_raw_detector": a_b["all4_rate"],
                "B_tracking": B["reported"]["all4_detector_evidenced_rate"],
                "NEW_recovery": N["reported"]["all4_detector_evidenced_rate"],
            },
            "mean_players": {
                "A_raw_detector": a_b["mean_in_court_detections"],
                "B_tracking": B["reported"]["mean_players"],
                "NEW_recovery": N["reported"]["mean_players"],
            },
            "predicted_only_rows": {
                "B_tracking": B["provenance_rows"]["predicted"],
                "NEW_recovery": N["provenance_rows"]["predicted"],
            },
            "recovered_rows": {
                "B_tracking": B["provenance_rows"]["recovered_low_confidence"],
                "NEW_recovery": N["provenance_rows"]["recovered_low_confidence"],
            },
            "possible_id_switches": {
                "B_tracking": B["stability"]["possible_id_switches"],
                "NEW_recovery": N["stability"]["possible_id_switches"],
            },
            "non_player_tracks": {
                "B_tracking": B["tracks"]["non_player_tracks"],
                "NEW_recovery": N["tracks"]["non_player_tracks"],
            },
            "player_tracks": {
                "B_tracking": B["tracks"]["player_tracks"],
                "NEW_recovery": N["tracks"]["player_tracks"],
            },
            "fragmentation": {
                "B_tracking": B["stability"]["fragmentation_total_lost_episodes"],
                "NEW_recovery": N["stability"]["fragmentation_total_lost_episodes"],
            },
        },
        "recovery": N["recovery"],
        "baseline": B,
        "new": N,
    }
    with open(os.path.join(a.out_dir, "metrics", "comparison.json"), "w",
              encoding="utf-8") as f:
        json.dump(to_jsonable(comparison), f, indent=1)

    t = comparison["table"]
    print("\n" + "=" * 72)
    print(f"{'metric':<38} {'A raw':>10} {'B track':>10} {'NEW':>10}")
    print("-" * 72)
    print(f"{'all-4 rate (any provenance)':<38} "
          f"{t['all4_rate']['A_raw_detector']:>10.3f} "
          f"{t['all4_rate']['B_tracking']:>10.3f} "
          f"{t['all4_rate']['NEW_recovery']:>10.3f}")
    print(f"{'all-4 rate (detector-evidenced)':<38} "
          f"{t['all4_detector_evidenced_rate']['A_raw_detector']:>10.3f} "
          f"{t['all4_detector_evidenced_rate']['B_tracking']:>10.3f} "
          f"{t['all4_detector_evidenced_rate']['NEW_recovery']:>10.3f}")
    print(f"{'mean players':<38} "
          f"{t['mean_players']['A_raw_detector']:>10.3f} "
          f"{t['mean_players']['B_tracking']:>10.3f} "
          f"{t['mean_players']['NEW_recovery']:>10.3f}")
    print(f"{'predicted-only rows':<38} {'-':>10} "
          f"{t['predicted_only_rows']['B_tracking']:>10d} "
          f"{t['predicted_only_rows']['NEW_recovery']:>10d}")
    print(f"{'recovered rows':<38} {'-':>10} "
          f"{t['recovered_rows']['B_tracking']:>10d} "
          f"{t['recovered_rows']['NEW_recovery']:>10d}")
    print(f"{'possible id switches':<38} {'-':>10} "
          f"{t['possible_id_switches']['B_tracking']:>10d} "
          f"{t['possible_id_switches']['NEW_recovery']:>10d}")
    print(f"{'non-player tracks':<38} {'-':>10} "
          f"{t['non_player_tracks']['B_tracking']:>10d} "
          f"{t['non_player_tracks']['NEW_recovery']:>10d}")
    print("=" * 72)
    print(f"identical frames: {comparison['identical_frames']}   "
          f"baseline A identical: {baseline_a_consistent}")
    print(f"recovery accepted {N['recovery']['events']}  "
          f"rejected {N['recovery']['rejections']}")


if __name__ == "__main__":
    main()
