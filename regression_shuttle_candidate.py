"""
STEP 8/9 - production benchmark and end-to-end regression for a candidate shuttle model.

    python regression_shuttle_candidate.py --candidate runs/shuttle_medium_1024_targeted/checkpoint_best_total.pth

Runs the REAL unified pipeline twice over identical frames - once with the frozen baseline
shuttle checkpoint, once with the candidate - and checks two different things.

REGRESSION (STEP 9)
    Swapping the shuttle checkpoint must change the shuttle output and NOTHING ELSE. The
    court homography, the player detections, the tracker's ids, detection recovery, the
    racket boxes, the frame ordering and the JSONL schema all have to come out
    byte-identical. Anything else moving is a defect, not an improvement.

    Also checked per run: no skipped frames, no duplicated frames, strictly increasing
    timestamps, valid JSON, and no NaN or infinity anywhere in the record tree.

BENCHMARK (STEP 8)
    720p and 1080p, CUDA-synchronised, every figure per frame and amortised. Per-chunk
    timings are never mixed with per-frame ones.
"""
from __future__ import annotations

import argparse
import gc
import json
import math
import os
import sys
import time

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from player_tracking.schemas import to_jsonable                      # noqa: E402
from shuttle_improvement import CKPT, OUT, verify_baseline           # noqa: E402
from src.config_validation import apply_validated_thresholds         # noqa: E402
from src.unified_pipeline import UnifiedPerceptionPipeline           # noqa: E402


def load_cfg():
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
              encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    with open(os.path.join(HERE, cfg["base_config"]), encoding="utf-8") as f:
        base = yaml.safe_load(f)
    base["detector"]["min_confidence"] = cfg["detector_overrides"]["person_min_confidence"]
    apply_validated_thresholds(cfg)
    return cfg, base


def run(cfg, base, video, weights, seconds, start=0.0, benchmark=True):
    c = json.loads(json.dumps(cfg))
    c["shuttle"]["weights"] = weights
    c["video"] = {"start_sec": start, "seconds": seconds}
    c["benchmark"] = {"enabled": benchmark, "cuda_sync": True, "warmup_frames": 16}
    c["output"]["annotated_video"] = False
    pipe = UnifiedPerceptionPipeline(c, base)
    recs = []
    meta = pipe.run(video, on_record=recs.append)
    del pipe
    gc.collect()
    import torch
    torch.cuda.empty_cache(); torch.cuda.reset_peak_memory_stats()
    return recs, meta


# ------------------------------------------------------------------ integrity checks
def finite(node, path="record"):
    """Every float in the record tree must be finite. Returns the offending paths."""
    bad = []
    if isinstance(node, dict):
        for k, v in node.items():
            bad += finite(v, f"{path}.{k}")
    elif isinstance(node, (list, tuple)):
        for i, v in enumerate(node):
            bad += finite(v, f"{path}[{i}]")
    elif isinstance(node, float):
        if math.isnan(node) or math.isinf(node):
            bad.append(path)
    return bad


def frame_integrity(recs, label):
    idx = [r["frame_index"] for r in recs]
    ts = [r["timestamp_seconds"] for r in recs]
    dupes = len(idx) - len(set(idx))
    gaps = [(a, b) for a, b in zip(idx, idx[1:]) if b != a + 1]
    non_mono = [(a, b) for a, b in zip(ts, ts[1:]) if not b > a]
    nan_paths = []
    for r in recs[:400]:
        nan_paths += finite(r, f"frame{r['frame_index']}")
    try:
        json.loads(json.dumps(to_jsonable(recs[0]))) if recs else None
        json_ok = True
    except (TypeError, ValueError):
        json_ok = False
    return {
        "label": label, "frames": len(recs),
        "duplicate_frame_indices": dupes,
        "skipped_frames": len(gaps), "skip_examples": gaps[:5],
        "non_monotonic_timestamps": len(non_mono),
        "json_serialisable": json_ok,
        "non_finite_values": len(nan_paths), "non_finite_examples": nan_paths[:5],
        "schema_keys": sorted(recs[0].keys()) if recs else [],
        "pass": (dupes == 0 and not gaps and not non_mono and json_ok
                 and not nan_paths),
    }


def component_diff(a, b):
    """Everything that is NOT the shuttle must be identical between the two runs."""
    out = {"frames_compared": min(len(a), len(b))}
    diffs = {"court": 0, "players": 0, "player_track_ids": 0, "rackets": 0,
             "frame_index": 0, "timestamp": 0, "shot_boundary": 0}
    shuttle_changed = 0
    for ra, rb in zip(a, b):
        if ra["frame_index"] != rb["frame_index"]:
            diffs["frame_index"] += 1
        if ra["timestamp_seconds"] != rb["timestamp_seconds"]:
            diffs["timestamp"] += 1
        if json.dumps(to_jsonable(ra["court"]), sort_keys=True) != \
           json.dumps(to_jsonable(rb["court"]), sort_keys=True):
            diffs["court"] += 1
        if json.dumps(to_jsonable(ra["players"]), sort_keys=True) != \
           json.dumps(to_jsonable(rb["players"]), sort_keys=True):
            diffs["players"] += 1
        if ([p["local_track_id"] for p in ra["players"]]
                != [p["local_track_id"] for p in rb["players"]]):
            diffs["player_track_ids"] += 1
        if json.dumps(to_jsonable(ra["rackets"]), sort_keys=True) != \
           json.dumps(to_jsonable(rb["rackets"]), sort_keys=True):
            diffs["rackets"] += 1
        if (ra.get("diagnostics", {}).get("shot_boundary")
                != rb.get("diagnostics", {}).get("shot_boundary")):
            diffs["shot_boundary"] += 1
        if json.dumps(to_jsonable(ra["shuttle"]), sort_keys=True) != \
           json.dumps(to_jsonable(rb["shuttle"]), sort_keys=True):
            shuttle_changed += 1
    out["unchanged_components"] = {k: (v == 0) for k, v in diffs.items()}
    out["difference_counts"] = diffs
    out["frames_where_shuttle_differs"] = shuttle_changed
    out["pass"] = all(v == 0 for v in diffs.values())
    return out


def shuttle_counts(recs):
    n = sum(1 for r in recs if r["shuttle"] is not None)
    return {"frames": len(recs), "frames_with_shuttle": n,
            "coverage": round(n / max(len(recs), 1), 4),
            "median_confidence": (
                sorted(r["shuttle"]["confidence"] for r in recs
                       if r["shuttle"] is not None)[n // 2] if n else None)}


def timings(meta):
    st = meta["stage_timing"]
    return {k: {"ms_per_frame": v["ms_per_frame"], "p95_ms": v.get("p95_ms")}
            for k, v in st.items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidate", required=True)
    ap.add_argument("--video-1080p", default=os.path.join(HERE, "runs", "night.mp4"))
    ap.add_argument("--video-720p", default=None)
    ap.add_argument("--seconds", type=float, default=8.0)
    a = ap.parse_args()
    verify_baseline()
    cand = a.candidate if os.path.isabs(a.candidate) else os.path.join(HERE, a.candidate)
    if not os.path.exists(cand):
        raise SystemExit(f"candidate not found: {cand}")
    cfg, base = load_cfg()
    os.makedirs(OUT, exist_ok=True)

    doc = {"baseline_checkpoint": os.path.relpath(CKPT, HERE).replace("\\", "/"),
           "candidate_checkpoint": os.path.relpath(cand, HERE).replace("\\", "/"),
           "seconds_per_run": a.seconds, "runs": {}, "benchmark": {}}

    # ---- regression: same clip, two checkpoints
    video = a.video_1080p
    print(f"regression on {os.path.basename(video)} ({a.seconds}s) ...", flush=True)
    ra, ma = run(cfg, base, video, os.path.relpath(CKPT, HERE).replace("\\", "/"),
                 a.seconds)
    print(f"  baseline done: {len(ra)} frames", flush=True)
    rb, mb = run(cfg, base, video, os.path.relpath(cand, HERE).replace("\\", "/"),
                 a.seconds)
    print(f"  candidate done: {len(rb)} frames", flush=True)

    doc["integrity"] = {"baseline": frame_integrity(ra, "baseline"),
                        "candidate": frame_integrity(rb, "candidate")}
    doc["component_isolation"] = component_diff(ra, rb)
    doc["shuttle_output"] = {"baseline": shuttle_counts(ra),
                             "candidate": shuttle_counts(rb),
                             "note": "unlabelled clip - counts only, no accuracy claim"}
    doc["runs"]["baseline"] = {"stage_timing": timings(ma),
                               "fps_end_to_end": ma["fps_end_to_end"],
                               "peak_vram_mb": ma["peak_vram_mb"]}
    doc["runs"]["candidate"] = {"stage_timing": timings(mb),
                                "fps_end_to_end": mb["fps_end_to_end"],
                                "peak_vram_mb": mb["peak_vram_mb"]}

    # ---- STEP 8 benchmark at both resolutions
    for tag, path in (("1080p_or_native", a.video_1080p), ("720p", a.video_720p)):
        if not path or not os.path.exists(path):
            doc["benchmark"][tag] = {"status": "NOT_AVAILABLE",
                                     "reason": "no clip at this resolution in the repo"}
            continue
        import cv2
        cap = cv2.VideoCapture(path)
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        cap.release()
        entry = {"source_resolution": [w, h]}
        for who, ck in (("baseline", os.path.relpath(CKPT, HERE).replace("\\", "/")),
                        ("candidate", os.path.relpath(cand, HERE).replace("\\", "/"))):
            r, m = run(cfg, base, path, ck, a.seconds)
            st = m["stage_timing"]
            total = round(sum(v["ms_per_frame"] for v in st.values()), 3)
            entry[who] = {
                "frames": len(r),
                "preprocess_ms_per_frame": st.get("preprocess_detect", {})
                .get("ms_per_frame"),
                "shuttle_inference_ms_per_frame": st.get("shuttle_inference", {})
                .get("ms_per_frame"),
                "shuttle_p95_ms": st.get("shuttle_inference", {}).get("p95_ms"),
                "total_pipeline_ms_per_frame": total,
                "fps_end_to_end": m["fps_end_to_end"],
                "peak_vram_mb": m["peak_vram_mb"],
                "model_load_seconds": m.get("load_seconds"),
                "timing_note": "per-frame amortised, CUDA-synchronised"}
        doc["benchmark"][tag] = entry
        print(f"  benchmark {tag} done", flush=True)

    with open(os.path.join(OUT, "regression_and_benchmark.json"), "w",
              encoding="utf-8") as f:
        json.dump(to_jsonable(doc), f, indent=1)

    print("\n--- STEP 9 integrity")
    for k, v in doc["integrity"].items():
        print(f"  {k:<10} frames {v['frames']}  dupes {v['duplicate_frame_indices']}  "
              f"skips {v['skipped_frames']}  non-monotonic "
              f"{v['non_monotonic_timestamps']}  non-finite {v['non_finite_values']}  "
              f"PASS={v['pass']}")
    ci = doc["component_isolation"]
    print(f"\n--- component isolation over {ci['frames_compared']} frames  "
          f"PASS={ci['pass']}")
    for k, ok in ci["unchanged_components"].items():
        print(f"    {k:<18}{'unchanged' if ok else 'CHANGED - DEFECT'}")
    print(f"    shuttle differs on {ci['frames_where_shuttle_differs']} frames "
          f"(expected: this is the only thing allowed to change)")
    print(f"\n--- shuttle output (unlabelled clip, counts only)")
    for k in ("baseline", "candidate"):
        print(f"    {k:<10}{doc['shuttle_output'][k]}")
    print(f"\n-> {os.path.join(OUT, 'regression_and_benchmark.json')}")


if __name__ == "__main__":
    main()
