"""
Run the unified perception pipeline over a video and stream JSONL.

    python scripts/run_unified_pipeline.py VIDEO
    python scripts/run_unified_pipeline.py VIDEO --start 180 --seconds 20 --render out.mp4
    python scripts/run_unified_pipeline.py VIDEO --no-shuttle --chunk 4

Streaming, not buffering: each frame is decoded, processed, serialised and released.
The whole video is never resident, which is what lets this run on an arbitrarily long
file at constant memory.

Outputs
    outputs/perception/<video_id>.jsonl        one validated record per line
    outputs/perception/<video_id>.summary.json video meta, model versions, timings,
                                               diagnostics counts, component failures
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

import cv2
import yaml

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from player_tracking.schemas import to_jsonable          # noqa: E402
from src.components import renderer                      # noqa: E402
from src.config_validation import (apply_validated_thresholds,   # noqa: E402
                                   validate_threshold)
from src.schemas import perception_schema as S           # noqa: E402
from src.unified_pipeline import UnifiedPerceptionPipeline  # noqa: E402

DEFAULT_CFG = os.path.join(HERE, "config", "unified_pipeline.yaml")


def load_configs(path):
    with open(path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    base_path = os.path.join(HERE, cfg["base_config"])
    with open(base_path, encoding="utf-8") as f:
        base = yaml.safe_load(f)
    # The one documented override: the tracker needs low-confidence boxes for
    # ByteTrack stage 2, which is what detection recovery was measured against.
    ov = cfg.get("detector_overrides", {})
    if "person_min_confidence" in ov:
        base["detector"]["min_confidence"] = validate_threshold(
            ov["person_min_confidence"], "person")
    # Resolve and VALIDATE every production threshold in one place. An invalid value
    # fails here with a clear message rather than reaching a detector, and a missing key
    # takes the documented default (shuttle 0.55) rather than silently reverting.
    resolved = apply_validated_thresholds(cfg)
    return cfg, base, base_path, resolved


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--config", default=DEFAULT_CFG)
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--start", type=float, default=None)
    ap.add_argument("--seconds", type=float, default=None)
    ap.add_argument("--stride", type=int, default=None)
    ap.add_argument("--chunk", type=int, default=None)
    ap.add_argument("--render", default=None, help="write an annotated debug video here")
    ap.add_argument("--no-racket", action="store_true")
    ap.add_argument("--no-shuttle", action="store_true")
    ap.add_argument("--no-court", action="store_true")
    ap.add_argument("--include-non-players", action="store_true")
    ap.add_argument("--emit-keypoints", action="store_true")
    ap.add_argument("--benchmark", action="store_true",
                    help="enable CUDA synchronisation so stage timings are real")
    ap.add_argument("--fail-fast", action="store_true",
                    help="re-raise component errors instead of isolating them")
    a = ap.parse_args()

    cfg, base, base_path, resolved_thresholds = load_configs(a.config)
    if a.start is not None:
        cfg["video"]["start_sec"] = a.start
    if a.seconds is not None:
        cfg["video"]["seconds"] = a.seconds
    if a.stride is not None:
        cfg["runtime"]["stride"] = a.stride
    if a.chunk is not None:
        cfg["runtime"]["chunk"] = a.chunk
    if a.no_racket:
        cfg["racket"]["enabled"] = False
    if a.no_shuttle:
        cfg["shuttle"]["enabled"] = False
    if a.no_court:
        cfg["court"]["enabled"] = False
    if a.include_non_players:
        cfg["players"]["include_non_players"] = True
    if a.emit_keypoints:
        cfg["court"]["emit_keypoints"] = True
    if a.benchmark:
        cfg["benchmark"]["enabled"] = True
        cfg["benchmark"]["cuda_sync"] = True
    if a.fail_fast:
        cfg["runtime"]["isolate_component_failures"] = False
    if a.render:
        cfg["output"]["annotated_video"] = True
        cfg["output"]["annotated_path"] = a.render

    out_dir = a.out_dir or os.path.join(HERE, cfg["output"]["dir"])
    os.makedirs(out_dir, exist_ok=True)
    video_id = os.path.splitext(os.path.basename(a.video))[0]
    safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in video_id)[:80]
    jsonl_path = os.path.join(out_dir, f"{safe}.jsonl")
    summary_path = os.path.join(out_dir, f"{safe}.summary.json")

    print(f"loading models (all resident, loaded once) ...", flush=True)
    pipe = UnifiedPerceptionPipeline(cfg, base)
    print(f"  device={pipe.device} fp16={pipe.fp16} chunk={pipe.chunk} "
          f"load={pipe.load_seconds}s", flush=True)

    writer = {"vw": None}
    n = {"count": 0, "rejected": 0}
    t0 = time.perf_counter()

    fh = open(jsonl_path, "w", encoding="utf-8") if cfg["output"]["jsonl"] else None

    def on_record(rec):
        n["count"] += 1
        if fh is not None:
            # to_jsonable is the same numpy/NaN boundary the rest of the project uses
            fh.write(json.dumps(to_jsonable(rec), separators=(",", ":")) + "\n")
        if n["count"] % 200 == 0:
            el = time.perf_counter() - t0
            print(f"  {n['count']} frames  {n['count']/max(el,1e-9):.2f} fps", flush=True)

    def on_frame(fr, rec):
        if not cfg["output"]["annotated_video"]:
            return
        if writer["vw"] is None:
            p = cfg["output"]["annotated_path"]
            os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
            h, w = fr.image.shape[:2]
            fps = max(1.0, pipe.tracker.tracker.fps)
            writer["vw"] = cv2.VideoWriter(p, cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
        writer["vw"].write(renderer.draw(fr.image, rec, cfg))

    meta = pipe.run(a.video, on_record=on_record,
                    on_frame=on_frame if cfg["output"]["annotated_video"] else None)

    if fh is not None:
        fh.close()
    if writer["vw"] is not None:
        writer["vw"].release()
        print(f"render -> {cfg['output']['annotated_path']}")

    meta["thresholds"] = resolved_thresholds
    meta["shuttle_confidence_threshold"] = resolved_thresholds["shuttle"]["threshold"]
    meta["config_file"] = os.path.abspath(a.config)
    meta["base_config_file"] = os.path.abspath(base_path)
    meta["jsonl"] = os.path.abspath(jsonl_path) if fh is not None else None
    if cfg["output"]["summary"]:
        with open(summary_path, "w", encoding="utf-8") as f:
            json.dump(to_jsonable(meta), f, indent=1)

    print(f"\nframes  {meta['records_written']}")
    print(f"fps     {meta['fps_end_to_end']}")
    print(f"vram    {meta['peak_vram_mb']} MB peak")
    st = meta["stage_timing"]
    print(f"\nper-frame cost (GPU stages amortised over their chunk)")
    print(f"{'stage':<22}{'ms/frame':>10}{'mean':>9}{'p50':>9}{'p95':>9}{'p99':>9}"
          f"{'f/call':>8}")
    for k, v in sorted(st.items(), key=lambda kv: -kv[1]["ms_per_frame"]):
        print(f"{k:<22}{v['ms_per_frame']:>10.3f}{v.get('mean_ms', 0):>9.3f}"
              f"{v.get('p50_ms', 0):>9.3f}{v.get('p95_ms', 0):>9.3f}"
              f"{v.get('p99_ms', 0):>9.3f}{v.get('frames_per_call', 1):>8.1f}")
    print(f"{'TOTAL (measured)':<22}"
          f"{sum(v['ms_per_frame'] for v in st.values()):>10.3f}")
    fails = meta["component_failures"]["failure_counts"]
    print(f"\ncomponent failures: {fails if fails else 'none'}")
    print(f"jsonl -> {jsonl_path}")
    print(f"summary -> {summary_path}")


if __name__ == "__main__":
    main()
