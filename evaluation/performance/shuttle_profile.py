"""
Where the shuttle stage's time goes, and what could be changed without touching the model.

The shuttle detector is the production checkpoint, loaded the production way, on generated
frames (evaluation/synthetic/video.py). Nothing here changes a weight, a threshold, the tile
layout, the input resolution or the production configuration.

WHAT IS MEASURED
    1. The stage as configured: latency per frame (mean, median, p95), with CUDA synchronised
       around each call so GPU time is not attributed to the next line.
    2. A breakdown of one predict() call: tile cropping, the library's own pre-processing,
       the network forward pass, post-processing and cross-tile NMS.
    3. Candidates that keep the weights and the input identical:
         frames_per_batch 2      tiles of two frames per call
         traced                  the library's own optimize_for_inference(compile=True)
         fp32                    for reference: what fp16 buys
         cudnn_benchmark         cuDNN autotuner on
       For each: latency, peak GPU memory, and AGREEMENT with the configured path's outputs
       on the same frames (does it return the same boxes and scores?).

WHAT IS NOT MEASURED
    Shuttle recall or precision. No eligible labelled shuttle frames exist, so the quality
    column is "outputs identical / differ by X", never a recall number. Candidates that
    change what the network sees (fewer tiles, lower resolution, frame skipping, a region of
    interest) are listed in the report as NOT_EVALUATED: their effect on recall cannot be
    measured here, so they were not run as "optimisations".

    python evaluation/performance/shuttle_profile.py [--frames 120]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics
import sys
import tempfile
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _frames(count: int):
    import cv2
    from evaluation.synthetic import video as SV
    from src.components.rfdetr_backend import NET
    path = os.path.join(tempfile.mkdtemp(prefix="shuttle_profile_"), "generated.mp4")
    SV.render(path, seconds=max(2.0, count / 30.0 + 0.5), fps=30, frame_wh=(1280, 720),
              doubles=False, seed=20261113)
    cap = cv2.VideoCapture(path)
    out = []
    try:
        while len(out) < count:
            ok, frame = cap.read()
            if not ok:
                break
            small = cv2.resize(frame, (NET, NET), interpolation=cv2.INTER_AREA)
            out.append(cv2.cvtColor(small, cv2.COLOR_BGR2RGB))
    finally:
        cap.release()
    return out


def _sync():
    import torch
    if torch.cuda.is_available():
        torch.cuda.synchronize()


def _summary(samples_ms):
    ordered = sorted(samples_ms)
    n = len(ordered)
    return {"n": n, "mean_ms": round(statistics.fmean(ordered), 3),
            "median_ms": round(statistics.median(ordered), 3),
            "p95_ms": round(ordered[min(n - 1, int(0.95 * n))], 3) if n >= 20 else None,
            "p99_ms": round(ordered[min(n - 1, int(0.99 * n))], 3) if n >= 100 else None,
            "min_ms": round(ordered[0], 3), "max_ms": round(ordered[-1], 3)}


def _time_stage(component, frames, warmup):
    import torch
    fpb = component.frames_per_batch
    per_frame, outputs = [], []
    for start in range(0, len(frames) - fpb + 1, fpb):
        group = frames[start:start + fpb]
        _sync()
        t0 = time.perf_counter()
        result = component.detect_chunk(group, (1280, 720))
        _sync()
        elapsed = (time.perf_counter() - t0) * 1000.0 / len(group)
        if start >= warmup:
            per_frame.extend([elapsed] * len(group))
            outputs.extend(result)
    peak = torch.cuda.max_memory_allocated() / 1e6 if torch.cuda.is_available() else None
    return per_frame, outputs, peak


def _agreement(reference, candidate):
    """How alike two runs' detections are on the same frames."""
    frames = min(len(reference), len(candidate))
    same_count = max_score_diff = max_box_diff = 0.0
    compared = 0
    for a, b in zip(reference[:frames], candidate[:frames]):
        if len(a) == len(b):
            same_count += 1
            for (box_a, score_a), (box_b, score_b) in zip(
                    sorted(a, key=lambda d: -d[1]), sorted(b, key=lambda d: -d[1])):
                compared += 1
                max_score_diff = max(max_score_diff, abs(score_a - score_b))
                max_box_diff = max(max_box_diff, max(abs(p - q) for p, q in zip(box_a, box_b)))
    return {"frames_compared": frames,
            "frames_with_same_detection_count": int(same_count),
            "detections_compared": compared,
            "max_score_difference": round(max_score_diff, 5),
            "max_box_coordinate_difference_px": round(max_box_diff, 3)}


def _breakdown(component, frames, warmup):
    """Time the parts of one tiled call. The forward pass is timed by hooking the network."""
    import torch
    from src.components import rfdetr_backend as RB
    model = component.model
    inner = getattr(getattr(model, "model", None), "inference_model", None) \
        or getattr(getattr(model, "model", None), "model", None)
    forward_ms = []
    handle_pre = handle_post = None
    if inner is not None:
        state = {}

        def pre(_module, _inputs):
            _sync()
            state["t"] = time.perf_counter()

        def post(_module, _inputs, _output):
            _sync()
            forward_ms.append((time.perf_counter() - state["t"]) * 1000.0)
        handle_pre = inner.register_forward_pre_hook(pre)
        handle_post = inner.register_forward_hook(post)
    crop_ms, predict_ms, nms_ms = [], [], []
    try:
        for index, frame in enumerate(frames):
            t0 = time.perf_counter()
            crops = [frame[oy:oy + component.tile, ox:ox + component.tile]
                     for ox, oy in component.origins]
            t1 = time.perf_counter()
            _sync()
            dets = RB.as_list(model.predict(crops, threshold=component.threshold))
            _sync()
            t2 = time.perf_counter()
            boxes, scores = [], []
            for k, (ox, oy) in enumerate(component.origins):
                if k >= len(dets):
                    break
                b, s = RB.unpack(dets[k])
                for (x1, y1, x2, y2), sc in zip(b, s):
                    boxes.append([x1 + ox, y1 + oy, x2 + ox, y2 + oy])
                    scores.append(float(sc))
            RB.nms(boxes, scores, component.nms_iou)
            t3 = time.perf_counter()
            if index >= warmup:
                crop_ms.append((t1 - t0) * 1000)
                predict_ms.append((t2 - t1) * 1000)
                nms_ms.append((t3 - t2) * 1000)
    finally:
        for handle in (handle_pre, handle_post):
            if handle is not None:
                handle.remove()
    calls = len(predict_ms)
    forward_per_frame = None
    if forward_ms and calls:
        used = forward_ms[-calls * max(1, len(forward_ms) // len(frames)):]
        forward_per_frame = sum(used) / calls
    predict_mean = statistics.fmean(predict_ms)
    return {"frames": calls, "tile_crop_ms": round(statistics.fmean(crop_ms), 3),
            "predict_call_ms": round(predict_mean, 3),
            "network_forward_ms": round(forward_per_frame, 3) if forward_per_frame else None,
            "library_pre_and_post_processing_ms":
                round(predict_mean - forward_per_frame, 3) if forward_per_frame else None,
            "unpack_and_cross_tile_nms_ms": round(statistics.fmean(nms_ms), 3),
            "forward_hook_attached": inner is not None}


def main(argv=None):
    import torch
    import yaml
    from src.components import rfdetr_backend as RB
    from src.components.detectors import ShuttleComponent
    parser = argparse.ArgumentParser()
    parser.add_argument("--frames", type=int, default=120)
    parser.add_argument("--warmup", type=int, default=10)
    args = parser.parse_args(argv)
    with open(os.path.join(ROOT, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    mcfg = dict(cfg["shuttle"])
    weights = os.path.join(ROOT, mcfg["weights"])
    digest = hashlib.sha256(open(weights, "rb").read()).hexdigest()
    frames = _frames(args.frames)
    out = {"benchmark": "shuttle_profile", "label": "SYNTHETIC_ONLY (content); timing is real",
           "checkpoint": mcfg["weights"], "checkpoint_sha256": digest,
           "production_config": {k: mcfg.get(k) for k in ("resolution", "num_queries", "tile",
                                                           "overlap", "threshold",
                                                           "frames_per_batch")},
           "frames": len(frames), "warmup_frames": args.warmup,
           "device": torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu",
           "torch": torch.__version__, "candidates": {}, "errors": {}}

    def build(fp16=True, frames_per_batch=1, compile_model=False):
        local = dict(mcfg, frames_per_batch=frames_per_batch)
        if not compile_model:
            return ShuttleComponent(local, fp16=fp16, chunk=8)
        original = RB.load_rfdetr

        def traced(weights_path, resolution, num_queries, use_fp16, batch_size):
            from rfdetr import RFDETRMedium
            model = RFDETRMedium(pretrain_weights=weights_path, resolution=int(resolution),
                                 num_queries=int(num_queries), num_classes=1,
                                 trust_checkpoint=True)
            model.optimize_for_inference(compile=True, dtype=torch.float16,
                                         batch_size=int(batch_size))
            return model
        import src.components.detectors as DET
        DET.load_rfdetr = traced
        try:
            return ShuttleComponent(local, fp16=fp16, chunk=8)
        finally:
            DET.load_rfdetr = original

    reference = None
    plan = (("configured (fp16, 9 tiles, 1 frame per call)", dict()),
            ("frames_per_batch 2", dict(frames_per_batch=2)),
            ("traced (optimize_for_inference compile=True)", dict(compile_model=True)),
            ("fp32 (reference)", dict(fp16=False)),
            ("cudnn_benchmark", dict()))
    for name, kwargs in plan:
        try:
            torch.backends.cudnn.benchmark = name == "cudnn_benchmark"
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
                torch.cuda.reset_peak_memory_stats()
            t0 = time.perf_counter()
            component = build(**kwargs)
            load_s = time.perf_counter() - t0
            timings, outputs, peak = _time_stage(component, frames, args.warmup)
            row = {"load_seconds": round(load_s, 2), "latency_per_frame": _summary(timings),
                   "fps_stage_only": round(1000.0 / statistics.fmean(timings), 3),
                   "peak_gpu_memory_mb": round(peak, 1) if peak else None,
                   "tiles_per_predict_call": component.meta["tiles_per_predict_call"]}
            if reference is None:
                reference = outputs
                row["agreement_with_configured"] = "is the reference"
                out["breakdown_configured"] = _breakdown(component, frames[:60], 5)
                out["detections_on_generated_frames"] = sum(len(o) for o in outputs)
            else:
                row["agreement_with_configured"] = _agreement(reference, outputs)
            out["candidates"][name] = row
            print(name, json.dumps(row))
            del component
        except Exception as exc:                                          # noqa: BLE001
            out["errors"][name] = "%s: %s" % (type(exc).__name__, str(exc)[:300])
            print(name, "FAILED", out["errors"][name])
        finally:
            torch.backends.cudnn.benchmark = False
    out["measured_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    path = os.path.join(ROOT, "evaluation", "results", "shuttle_profile.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(out, handle, indent=1)
    print("breakdown", json.dumps(out.get("breakdown_configured")))
    return out


if __name__ == "__main__":
    main()
