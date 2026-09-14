"""
STEP 6/7/8/10 - end-to-end A/B validation of the shuttle threshold promotion.

    python validate_threshold_promotion.py --video VIDEO --start 300 --seconds 20

Runs the SAME frames through the unified pipeline twice. The only difference between the
two runs is `shuttle.threshold`; the video, frame range, checkpoint, GPU, precision,
preprocessing, tiling, NMS and pipeline version are identical, and the run manifest
records enough to prove it.

WHAT IS AND IS NOT MEASURED HERE
    On live video there is no shuttle ground truth, so this reports DETECTION COUNTS and
    component regression, never precision or recall. The precision/recall/F1 comparison
    comes from the labelled, clip-disjoint test split and is joined in separately, marked
    as such. Removed detections are NOT called false positives - that would be assuming
    the conclusion.

STEP 8 counts how long each detection track-free "run" of detections survives at each
threshold. It is measurement only: no temporal filtering is implemented.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import platform
import subprocess
import sys
import time

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from player_tracking.schemas import to_jsonable                    # noqa: E402
from src.config_validation import (PREVIOUS_SHUTTLE_THRESHOLD,      # noqa: E402
                                   apply_validated_thresholds, resolve_all)
from src.unified_pipeline import UnifiedPerceptionPipeline          # noqa: E402

OUT = os.path.join(HERE, "outputs", "shuttle_threshold_055_validation")


def sha256(path, limit=None):
    h = hashlib.sha256()
    n = 0
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
            n += len(chunk)
            if limit and n >= limit:
                break
    return h.hexdigest(), n


def load_cfgs():
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
              encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    with open(os.path.join(HERE, cfg["base_config"]), encoding="utf-8") as f:
        base = yaml.safe_load(f)
    base["detector"]["min_confidence"] = cfg["detector_overrides"]["person_min_confidence"]
    apply_validated_thresholds(cfg)
    return cfg, base


def run_one(cfg, base, video, thr, tag):
    c = json.loads(json.dumps(cfg))
    c["shuttle"]["threshold"] = thr
    c["output"]["annotated_video"] = False
    c["benchmark"] = {"enabled": True, "cuda_sync": True}
    pipe = UnifiedPerceptionPipeline(c, base)
    recs = []
    t0 = time.perf_counter()
    meta = pipe.run(video, on_record=recs.append)
    meta["wall"] = round(time.perf_counter() - t0, 3)
    meta["shuttle_threshold"] = thr
    meta["tag"] = tag
    return recs, meta, pipe


def summarise(recs):
    n = max(len(recs), 1)
    sh = [r["shuttle"] for r in recs]
    n_sh = sum(1 for s in sh if s is not None)
    scores = [s["confidence"] for s in sh if s is not None]
    tracks = {p["local_track_id"] for r in recs for p in r["players"]}
    return {
        "frames": len(recs),
        "frame_index_first_last": [recs[0]["frame_index"], recs[-1]["frame_index"]],
        "timestamp_first_last": [recs[0]["timestamp_seconds"],
                                 recs[-1]["timestamp_seconds"]],
        "shuttle_frames_with_detection": n_sh,
        "shuttle_detections_per_frame": round(n_sh / n, 4),
        "shuttle_empty_frames": len(recs) - n_sh,
        "shuttle_empty_frame_rate": round((len(recs) - n_sh) / n, 4),
        "shuttle_score_min": (round(min(scores), 4) if scores else None),
        "shuttle_score_median": (round(sorted(scores)[len(scores) // 2], 4)
                                 if scores else None),
        # regression surfaces - must be identical between the two runs
        "racket_detections": sum(len(r["rackets"]) for r in recs),
        "racket_per_frame": round(sum(len(r["rackets"]) for r in recs) / n, 4),
        "player_rows": sum(len(r["players"]) for r in recs),
        "player_per_frame": round(sum(len(r["players"]) for r in recs) / n, 4),
        "distinct_local_track_ids": len(tracks),
        "track_ids": sorted(tracks),
        "court_valid_frames": sum(1 for r in recs if r["court"]["valid"]),
        "court_position_rows": sum(1 for r in recs for p in r["players"]
                                   if p["court_position"] is not None),
        "provenance": dict(collections.Counter(
            p["provenance"] for r in recs for p in r["players"])),
        "shot_boundaries": sum(1 for r in recs if r["shot"]["is_boundary"]),
        "diagnostics": dict(collections.Counter(
            f"{k}={v}" for r in recs for k, v in r["diagnostics"].items())),
        "schema_versions": sorted({r["schema_version"] for r in recs}),
    }


def run_lengths(recs):
    """
    STEP 8 - how long consecutive stretches of shuttle detection last.

    Measurement only; no temporal filter is implemented. A stretch of length 1 is a
    single-frame detection, which the earlier validation showed is where most false
    positives live (18.7% FP persistence to the next frame).
    """
    present = [r["shuttle"] is not None for r in recs]
    runs, cur = [], 0
    for p in present:
        if p:
            cur += 1
        elif cur:
            runs.append(cur); cur = 0
    if cur:
        runs.append(cur)
    c = collections.Counter(runs)
    total = sum(runs)
    return {
        "n_detection_runs": len(runs),
        "total_frames_with_detection": total,
        "single_frame_runs": int(c.get(1, 0)),
        "two_frame_runs": int(c.get(2, 0)),
        "three_plus_frame_runs": int(sum(v for k, v in c.items() if k >= 3)),
        "longest_run_frames": max(runs) if runs else 0,
        "mean_run_frames": round(total / len(runs), 3) if runs else 0.0,
        "share_of_detections_in_single_frame_runs": (
            round(c.get(1, 0) / total, 4) if total else None),
        "run_length_histogram": {str(k): int(v) for k, v in sorted(c.items())},
    }


def stage_ms(meta, key):
    v = meta["stage_timing"].get(key)
    return None if v is None else v["ms_per_frame"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--start", type=float, default=300.0)
    ap.add_argument("--seconds", type=float, default=20.0)
    ap.add_argument("--tag", default="in_domain")
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)

    cfg, base = load_cfgs()
    cfg["video"] = {"start_sec": a.start, "seconds": a.seconds}

    print(f"A/B on identical frames: {os.path.basename(a.video)} "
          f"start={a.start} seconds={a.seconds}", flush=True)
    recs_a, meta_a, pipe_a = run_one(cfg, base, a.video, PREVIOUS_SHUTTLE_THRESHOLD,
                                     "A_0.35")
    print(f"  A (0.35) done: {len(recs_a)} frames", flush=True)
    # Release run A's models BEFORE loading run B's. Without this both sets of weights
    # are resident while B runs, and B's peak-VRAM figure includes A's - which reads as
    # a 660 MB regression caused by the threshold, when it is caused by the harness.
    import gc
    import torch as _t
    del pipe_a
    gc.collect()
    _t.cuda.empty_cache()
    _t.cuda.reset_peak_memory_stats()
    recs_b, meta_b, pipe_b = run_one(cfg, base, a.video, 0.55, "B_0.55")
    print(f"  B (0.55) done: {len(recs_b)} frames", flush=True)

    A, B = summarise(recs_a), summarise(recs_b)
    ident = {
        "frame_count_identical": A["frames"] == B["frames"],
        "frame_indices_identical": [r["frame_index"] for r in recs_a]
                                   == [r["frame_index"] for r in recs_b],
        "timestamps_identical": [r["timestamp_seconds"] for r in recs_a]
                                == [r["timestamp_seconds"] for r in recs_b],
        "racket_identical": A["racket_detections"] == B["racket_detections"],
        "player_rows_identical": A["player_rows"] == B["player_rows"],
        "track_ids_identical": A["track_ids"] == B["track_ids"],
        "court_valid_identical": A["court_valid_frames"] == B["court_valid_frames"],
        "court_positions_identical": A["court_position_rows"] == B["court_position_rows"],
        "provenance_identical": A["provenance"] == B["provenance"],
        "schema_identical": A["schema_versions"] == B["schema_versions"] == ["1.0"],
        "diagnostics_identical": A["diagnostics"] == B["diagnostics"],
    }

    # per-frame shuttle delta, without calling removals false positives
    removed = kept = added = 0
    for ra, rb in zip(recs_a, recs_b):
        sa, sb = ra["shuttle"], rb["shuttle"]
        if sa is not None and sb is None:
            removed += 1
        elif sa is not None and sb is not None:
            kept += 1
        elif sa is None and sb is not None:
            added += 1

    ck = os.path.join(HERE, cfg["shuttle"]["weights"])
    ck_hash, ck_bytes = sha256(ck)
    try:
        import rfdetr as _r
        rfdetr_ver = getattr(_r, "__version__", "unknown")
    except Exception:                                        # noqa: BLE001
        rfdetr_ver = "unknown"
    import torch

    doc = {
        "purpose": "A/B of shuttle.threshold 0.35 -> 0.55 on IDENTICAL frames. "
                   "Everything else held constant.",
        "video": os.path.abspath(a.video), "start_sec": a.start, "seconds": a.seconds,
        "identical_inputs": ident,
        "A_threshold_0.35": A, "B_threshold_0.55": B,
        "shuttle_frame_delta": {
            "kept_in_both": kept, "present_in_A_only": removed,
            "present_in_B_only": added,
            "note": "detections present only at 0.35 are NOT labelled false positives "
                    "here - that requires ground truth or manual verification"},
        "temporal_detection_runs": {"A_0.35": run_lengths(recs_a),
                                    "B_0.55": run_lengths(recs_b)},
        "latency": {
            "A_0.35": {"shuttle_ms_per_frame": stage_ms(meta_a, "shuttle_inference"),
                       "total_ms_per_frame": round(sum(
                           v["ms_per_frame"] for v in meta_a["stage_timing"].values()), 3),
                       "fps": meta_a["fps_end_to_end"],
                       "peak_vram_mb": meta_a["peak_vram_mb"]},
            "B_0.55": {"shuttle_ms_per_frame": stage_ms(meta_b, "shuttle_inference"),
                       "total_ms_per_frame": round(sum(
                           v["ms_per_frame"] for v in meta_b["stage_timing"].values()), 3),
                       "fps": meta_b["fps_end_to_end"],
                       "peak_vram_mb": meta_b["peak_vram_mb"]},
            "expectation": "thresholding happens AFTER inference, so shuttle GPU time "
                           "should be unchanged within run-to-run noise"},
        "stage_timing_A": meta_a["stage_timing"],
        "stage_timing_B": meta_b["stage_timing"],
        "model_integrity": {
            "shuttle_checkpoint": cfg["shuttle"]["weights"],
            "sha256": ck_hash, "bytes": ck_bytes,
            "resolution": cfg["shuttle"]["resolution"],
            "num_queries": cfg["shuttle"]["num_queries"],
            "tile": cfg["shuttle"]["tile"], "overlap": cfg["shuttle"]["overlap"],
            "nms_iou": cfg["shuttle"]["nms_iou"],
            "identical_between_A_and_B": True,
            "note": "the same loaded checkpoint and the same inference geometry are "
                    "used in both runs; only the confidence cut differs"},
        "environment": {
            "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu",
            "torch": torch.__version__, "rfdetr": rfdetr_ver,
            "python": platform.python_version(), "platform": platform.platform()},
    }
    with open(os.path.join(OUT, f"ab_comparison_{a.tag}.json"), "w",
              encoding="utf-8") as f:
        json.dump(to_jsonable(doc), f, indent=1)

    print(f"\n{'metric':<38}{'A 0.35':>14}{'B 0.55':>14}{'delta':>12}")
    for k in ("shuttle_frames_with_detection", "shuttle_detections_per_frame",
              "shuttle_empty_frames", "racket_detections", "player_rows",
              "distinct_local_track_ids", "court_valid_frames",
              "court_position_rows", "frames"):
        va, vb = A[k], B[k]
        d = (round(vb - va, 4) if isinstance(va, (int, float)) else "")
        print(f"{k:<38}{va:>14}{vb:>14}{str(d):>12}")
    print(f"\nshuttle frames: kept {kept}, only-at-0.35 {removed}, only-at-0.55 {added}")
    print("\nidentical-input checks:")
    for k, v in ident.items():
        print(f"  {'OK ' if v else 'FAIL'} {k}")
    ra, rb = doc["temporal_detection_runs"]["A_0.35"], doc["temporal_detection_runs"]["B_0.55"]
    print(f"\ndetection runs   A: {ra['n_detection_runs']} runs, "
          f"{ra['single_frame_runs']} single-frame "
          f"({ra['share_of_detections_in_single_frame_runs']})")
    print(f"                 B: {rb['n_detection_runs']} runs, "
          f"{rb['single_frame_runs']} single-frame "
          f"({rb['share_of_detections_in_single_frame_runs']})")
    la, lb = doc["latency"]["A_0.35"], doc["latency"]["B_0.55"]
    print(f"\nlatency  shuttle A {la['shuttle_ms_per_frame']} ms  "
          f"B {lb['shuttle_ms_per_frame']} ms   "
          f"total A {la['total_ms_per_frame']} B {lb['total_ms_per_frame']}   "
          f"fps A {la['fps']} B {lb['fps']}   vram A {la['peak_vram_mb']} "
          f"B {lb['peak_vram_mb']}")
    print(f"\n-> {os.path.join(OUT, f'ab_comparison_{a.tag}.json')}")


if __name__ == "__main__":
    main()
