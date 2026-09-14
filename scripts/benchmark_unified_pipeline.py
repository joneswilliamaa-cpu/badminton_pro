"""
STEP 19 - per-stage benchmark at 720p and 1080p.

    python scripts/benchmark_unified_pipeline.py --seconds 8

CUDA is synchronised for this run only. In production it is off: synchronising after
every stage serialises the GPU and inflates the very numbers it is meant to measure.

Warm-up frames are processed and DISCARDED before timing starts, so the first-call
cuDNN autotune and lazy CUDA-context costs do not land in the reported percentiles.

Reported per stage: mean / p50 / p95 / p99 ms per frame, with GPU stages amortised over
the frames in their batch so every row is comparable.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import yaml                                              # noqa: E402
from player_tracking.schemas import to_jsonable          # noqa: E402
from src.unified_pipeline import UnifiedPerceptionPipeline  # noqa: E402

DESK = r"C:\Users\Welcome\Desktop"
DL = r"C:\Users\Welcome\Downloads"

TARGETS = [
    ("720p", os.path.join(DESK, "EDWIN JOY _ KERALA STATE SENIOR RANKING BADMINTON 2026.mp4"), 300.0),
    ("1080p", os.path.join(DL, "KFF Singapore Badminton Open 2026  Rankireddy_Shetty (IND) [4] vs Lee_Yang (TPE)  R16 - BWF TV (1080p, h264) - Trim.mp4"), 200.0),
]


def peak_rss_mb():
    try:
        import psutil
        return round(psutil.Process().memory_info().rss / 1e6, 1)
    except Exception:                                    # noqa: BLE001
        try:
            import resource
            return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1)
        except Exception:                                # noqa: BLE001
            return None


def run_one(label, video, start, seconds, warmup, chunk):
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    with open(os.path.join(HERE, cfg["base_config"]), encoding="utf-8") as f:
        base = yaml.safe_load(f)
    base["detector"]["min_confidence"] = cfg["detector_overrides"]["person_min_confidence"]
    cfg["benchmark"] = {"enabled": True, "cuda_sync": True, "warmup_frames": warmup}
    cfg["runtime"]["chunk"] = chunk
    cfg["output"]["annotated_video"] = False

    print(f"\n=== {label}  {os.path.basename(video)[:52]}", flush=True)
    pipe = UnifiedPerceptionPipeline(cfg, base)

    # ---- warm-up, timings discarded
    if warmup > 0:
        cfg_w = json.loads(json.dumps(cfg))
        cfg_w["video"] = {"start_sec": start, "seconds": warmup / 30.0}
        pipe.cfg = cfg_w
        pipe.run(video, on_record=lambda r: None)
        pipe.watch.t.clear(); pipe.watch.n.clear()
        pipe.watch.frames.clear(); pipe.watch.samples.clear()
        print(f"  warm-up of ~{warmup} frames discarded", flush=True)

    cfg["video"] = {"start_sec": start, "seconds": seconds}
    pipe.cfg = cfg
    t0 = time.perf_counter()
    meta = pipe.run(video, on_record=lambda r: None)
    meta["label"] = label
    meta["peak_rss_mb"] = peak_rss_mb()
    meta["wall_measured_s"] = round(time.perf_counter() - t0, 3)
    return meta


def show(meta):
    st = meta["stage_timing"]
    total = sum(v["ms_per_frame"] for v in st.values())
    print(f"  {meta['width']}x{meta['height']} @ {meta['fps']:.1f}fps  "
          f"{meta['records_written']} frames")
    print(f"  {'stage':<22}{'ms/frame':>10}{'p50':>9}{'p95':>9}{'p99':>9}")
    for k, v in sorted(st.items(), key=lambda kv: -kv[1]["ms_per_frame"]):
        print(f"  {k:<22}{v['ms_per_frame']:>10.3f}{v.get('p50_ms', 0):>9.3f}"
              f"{v.get('p95_ms', 0):>9.3f}{v.get('p99_ms', 0):>9.3f}")
    print(f"  {'TOTAL stages':<22}{total:>10.3f}")
    print(f"  end-to-end FPS {meta['fps_end_to_end']}   "
          f"peak VRAM {meta['peak_vram_mb']} MB   peak RSS {meta['peak_rss_mb']} MB")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=8.0)
    ap.add_argument("--warmup", type=int, default=16)
    ap.add_argument("--chunk", type=int, default=8)
    ap.add_argument("--out", default=os.path.join(HERE, "outputs", "benchmark",
                                                  "unified_pipeline.json"))
    a = ap.parse_args()

    results = []
    for label, video, start in TARGETS:
        if not os.path.exists(video):
            print(f"  {label}: SKIPPED, missing {video}")
            continue
        m = run_one(label, video, start, a.seconds, a.warmup, a.chunk)
        show(m)
        results.append(m)

    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(to_jsonable({"results": results}), f, indent=1)
    print(f"\nbenchmark -> {a.out}")


if __name__ == "__main__":
    main()
