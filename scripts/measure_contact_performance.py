"""
Performance of the CONTACT -> STROKE -> RALLY layers: VRAM, RAM, latency, throughput.

    .venv313/Scripts/python.exe scripts/measure_contact_performance.py

WHAT IS AND IS NOT MEASURED HERE
    The three layers this task added or consumes, over the cached perception records of the
    unseen-video window. PERCEPTION IS NOT RE-RUN and its cost is reported separately from the
    cache's own manifest, because perception dominates the total and pooling them would hide
    that the new layers are nearly free.

    Throughput is reported as frames per second of VIDEO, not samples per second, because
    that is the number that decides whether a path can keep up with a 30 fps stream.

LATENCY IS STRUCTURAL, NOT MEASURED BY A STOPWATCH
    The offline detector's anchor sits in the middle of its window, so it cannot answer about
    frame `f` until frame `f + 15` has been read. Temporal NMS then needs `nms_window` more
    frames before it can be sure it has the argmax of a run. That is a property of the design
    and no amount of faster hardware changes it, so it is computed from the configuration and
    reported next to the wall-clock cost rather than mixed into it.

MEMORY
    Peak CUDA allocation is read from `torch.cuda.max_memory_allocated`, which counts this
    process's tensors, and the process RSS from `psutil` when it is available. Both are
    reported as deltas over a baseline taken before the layer loads, because the absolute
    figure is dominated by the interpreter and the CUDA context.
"""
from __future__ import annotations

import argparse
import gc
import io
import json
import os
import statistics
import sys
import time
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import torch

VID = "YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-6-SF"
CACHE = os.path.join(ROOT, "outputs", "integration", f"{VID}_perception_cache.json")
OUT = os.path.join(ROOT, "outputs", "contact_eval", "performance.json")


def rss_mb() -> Optional[float]:
    try:
        import psutil
        return round(psutil.Process(os.getpid()).memory_info().rss / (1024 ** 2), 1)
    except Exception:
        return None


def cuda_mb(peak: bool = False) -> Optional[float]:
    if not torch.cuda.is_available():
        return None
    fn = torch.cuda.max_memory_allocated if peak else torch.cuda.memory_allocated
    return round(fn() / (1024 ** 2), 1)


def reset_cuda_peak() -> None:
    if torch.cuda.is_available():
        torch.cuda.synchronize()
        torch.cuda.reset_peak_memory_stats()


def sync() -> None:
    if torch.cuda.is_available():
        torch.cuda.synchronize()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cache", default=CACHE)
    ap.add_argument("--video-id", default=VID)
    ap.add_argument("--repeats", type=int, default=3,
                    help="timed repeats after one warm-up; the median is reported")
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--out", default=OUT)
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")

    if not os.path.exists(a.cache):
        raise SystemExit(f"no perception cache at {a.cache}")
    with io.open(a.cache, encoding="utf-8") as fh:
        doc = json.load(fh)
    records = doc["records"]
    perf_cache = doc.get("perf") or {}
    n_frames = len(records)
    print(f"cache: {n_frames} frames")

    base_rss = rss_mb()
    device = "cuda" if torch.cuda.is_available() else "cpu"
    gpu_name = torch.cuda.get_device_name(0) if torch.cuda.is_available() else None

    from src.contact import detect as CDET
    from src.rally import rally_corpus_loader as RC
    from src.rally import segmenter as SEG
    from src.rally.calibrate import load_policy
    from src.stroke.court_frame import load_court_frame
    from src.stroke.stroke_inference import StrokeClassifier

    court = load_court_frame(a.video_id)
    results: Dict[str, Any] = {}

    # ---------------------------------------------------------------- contact
    reset_cuda_peak()
    rss0, cu0 = rss_mb(), cuda_mb()
    t0 = time.perf_counter()
    ckpt = os.path.join(ROOT, "outputs", "contact_models",
                        "contact_offline_h15_tcn_E_full.pt")
    det = CDET.ContactDetector.load(ckpt, expect_mode="offline")
    load_s = time.perf_counter() - t0
    sync()
    desc = det.describe()

    poses, shuttle, valid = CDET.perception_to_evidence(records)
    lo = min(r["frame_index"] for r in records)
    hi = max(r["frame_index"] for r in records)

    # adapter cost on its own, because it is pure Python and scales with frames
    t0 = time.perf_counter()
    for _ in range(a.repeats):
        CDET.perception_to_evidence(records)
    adapter_s = (time.perf_counter() - t0) / a.repeats

    out = det.detect_video(a.video_id, court, poses, shuttle, valid, a.fps, (lo, hi))
    sync()
    times: List[float] = []
    for _ in range(a.repeats):
        t0 = time.perf_counter()
        det.detect_video(a.video_id, court, poses, shuttle, valid, a.fps, (lo, hi))
        sync()
        times.append(time.perf_counter() - t0)
    contact_s = statistics.median(times)
    contact_peak = cuda_mb(peak=True)
    contacts = [{"contact_frame": int(e["frame"]), "side": e.get("side"),
                 "player_id": e.get("player_id")} for e in out["events"]]

    # a single-window forward pass, which is the per-decision cost a live path pays
    single = None
    if out["frames_scored"]:
        import numpy as np
        from src.contact import features as CF
        builder = CF.ContactWindowBuilder(court, a.fps, det.window_mode, det.half)
        f0 = out["events"][0]["frame"] if out["events"] else (lo + det.half + 1)
        built = builder.build(f0, poses, shuttle, valid)
        if built["features"] is not None:
            x = torch.from_numpy(built["features"][None]).to(det.device)
            with torch.no_grad():
                det.net(x)
            sync()
            ts = []
            for _ in range(200):
                t0 = time.perf_counter()
                with torch.no_grad():
                    det.net(x)
                sync()
                ts.append(time.perf_counter() - t0)
            single = round(statistics.median(ts) * 1000.0, 4)

    results["contact"] = {
        "checkpoint": os.path.relpath(ckpt, ROOT).replace("\\", "/"),
        "architecture": desc["architecture"],
        "parameters": desc["parameters"],
        "window_frames": desc["window_frames"],
        "window_mode": desc["window_mode"],
        "threshold": det.threshold,
        "threshold_level": det.threshold_level,
        "model_load_seconds": round(load_s, 3),
        "frames": n_frames,
        "candidate_frames": out["candidate_frames"],
        "frames_scored": out["frames_scored"],
        "events": out["event_count"],
        "seconds_total": round(contact_s, 3),
        "video_fps_achieved": round(n_frames / contact_s, 1),
        "ms_per_video_frame": round(1000.0 * contact_s / n_frames, 4),
        "ms_per_scored_window": (round(1000.0 * contact_s / out["frames_scored"], 4)
                                 if out["frames_scored"] else None),
        "single_window_forward_ms": single,
        "evidence_adapter_seconds": round(adapter_s, 3),
        "evidence_adapter_share": round(adapter_s / contact_s, 4) if contact_s else None,
        "cuda_mb_peak": contact_peak,
        "cuda_mb_before": cu0,
        "rss_mb": rss_mb(),
        "rss_mb_delta": (None if rss0 is None or rss_mb() is None
                         else round(rss_mb() - rss0, 1)),
        # STRUCTURAL latency: the window's forward half, plus the NMS group's settling time.
        "latency_frames_structural": det.half + det.nms_window,
        "latency_ms_structural": round(1000.0 * (det.half + det.nms_window) / a.fps, 1),
        "latency_explanation": (
            f"the anchor sits at the centre of a {desc['window_frames']}-frame window, so a "
            f"verdict about frame f needs frame f+{det.half}; temporal NMS then needs "
            f"{det.nms_window} more frames to be certain it has the argmax of a run. "
            f"Independent of hardware."),
    }
    print(f"contact: {results['contact']['video_fps_achieved']} video fps, "
          f"{results['contact']['cuda_mb_peak']} MB peak CUDA, "
          f"{results['contact']['latency_frames_structural']} frames structural latency")

    # ---------------------------------------------------------------- stroke
    reset_cuda_peak()
    rss0 = rss_mb()
    t0 = time.perf_counter()
    clf = StrokeClassifier.load(
        os.path.join(ROOT, "outputs", "stroke_models", "BFMD_offline_tcn.pt"),
        confidence_threshold=0.5)
    stroke_load_s = time.perf_counter() - t0
    sync()
    clf.classify_perception_run(a.video_id, records, contacts, court, a.fps)
    sync()
    times = []
    for _ in range(a.repeats):
        t0 = time.perf_counter()
        strokes = clf.classify_perception_run(a.video_id, records, contacts, court, a.fps)
        sync()
        times.append(time.perf_counter() - t0)
    stroke_s = statistics.median(times)
    sd = clf.describe() if hasattr(clf, "describe") else {}
    results["stroke"] = {
        "checkpoint": "outputs/stroke_models/BFMD_offline_tcn.pt",
        "parameters": sd.get("parameters"),
        "window_frames": sd.get("window_frames"),
        "model_load_seconds": round(stroke_load_s, 3),
        "contacts_classified": len(contacts),
        "seconds_total": round(stroke_s, 4),
        "ms_per_contact": (round(1000.0 * stroke_s / len(contacts), 3)
                           if contacts else None),
        "cuda_mb_peak": cuda_mb(peak=True),
        "rss_mb_delta": (None if rss0 is None or rss_mb() is None
                         else round(rss_mb() - rss0, 1)),
        "note": ("cost is per CONTACT, not per frame: the classifier runs once per detected "
                 "contact, so its cost scales with rally density rather than video length"),
    }
    print(f"stroke: {results['stroke']['ms_per_contact']} ms per contact")

    # ---------------------------------------------------------------- rally
    labels = {s["contact_frame"]: {"stroke_label": s["stroke_label"],
                                   "confidence": s["confidence"]} for s in strokes}
    policy = load_policy("BFMD")
    rss0 = rss_mb()
    SEG.evidence_from_perception(records, contacts, a.fps, labels)
    times = []
    for _ in range(a.repeats):
        t0 = time.perf_counter()
        stream, _m = SEG.evidence_from_perception(records, contacts, a.fps, labels)
        seg = SEG.segment(stream, a.video_id, policy, a.fps,
                          RC.load_rally_outcomes("BFMD", a.video_id),
                          RC.load_rally_intervals("BFMD", a.video_id))
        times.append(time.perf_counter() - t0)
    rally_s = statistics.median(times)
    results["rally"] = {
        "policy": "outputs/rally/BFMD_rally_policy.json",
        "frames": n_frames,
        "rallies": seg["rally_count"],
        "seconds_total": round(rally_s, 4),
        "video_fps_achieved": round(n_frames / rally_s, 1),
        "ms_per_video_frame": round(1000.0 * rally_s / n_frames, 4),
        "cuda_mb_peak": 0.0,
        "device": "cpu",
        "rss_mb_delta": (None if rss0 is None or rss_mb() is None
                         else round(rss_mb() - rss0, 1)),
        "note": "pure-Python state machine; no tensor work and no GPU",
    }
    print(f"rally: {results['rally']['video_fps_achieved']} video fps (CPU)")

    # ---------------------------------------------------------------- totals
    added = contact_s + stroke_s + rally_s
    perception_s = perf_cache.get("seconds")
    report = {
        "what_this_measures": ("the cost of the CONTACT -> STROKE -> RALLY layers over one "
                               "cached perception run; perception itself is not re-run and "
                               "is reported separately"),
        "environment": {
            "device": device, "gpu": gpu_name,
            "torch": torch.__version__,
            "python": sys.version.split()[0],
            "process_rss_mb_at_start": base_rss,
            "cuda_total_mb": (round(torch.cuda.get_device_properties(0).total_memory
                                    / (1024 ** 2), 1) if torch.cuda.is_available()
                              else None),
        },
        "window": {"video_id": a.video_id, "frames": n_frames,
                   "frame_range": [lo, hi], "fps": a.fps,
                   "video_seconds": round(n_frames / a.fps, 1)},
        "repeats": a.repeats,
        "timing_method": "median of repeated runs after one warm-up; CUDA synchronised",
        "layers": results,
        "added_layers_total": {
            "seconds": round(added, 3),
            "video_fps_achieved": round(n_frames / added, 1),
            "ms_per_video_frame": round(1000.0 * added / n_frames, 4),
            "realtime_factor_at_30fps": round((n_frames / added) / 30.0, 2),
            "cuda_mb_peak": max(v for v in (results["contact"]["cuda_mb_peak"],
                                            results["stroke"]["cuda_mb_peak"], 0.0)
                                if v is not None),
        },
        "perception_for_comparison": {
            "seconds": perception_s,
            "frames": perf_cache.get("frames"),
            "video_fps_achieved": (round(perf_cache["frames"] / perception_s, 2)
                                   if perception_s else None),
            "share_of_total": (round(perception_s / (perception_s + added), 4)
                               if perception_s else None),
            "components": "player + racket + shuttle + court RF-DETR, tracking, pose",
            "note": ("measured once during the cached run, not re-timed here. It dominates "
                     "the total and is the binding constraint on end-to-end throughput"),
        },
        "structural_latency": {
            "contact_frames": results["contact"]["latency_frames_structural"],
            "contact_ms": results["contact"]["latency_ms_structural"],
            "stroke_frames": sd.get("window_frames"),
            "note": ("the offline models are not causal. A live path would serve the causal "
                     "contact model, which costs 0.10 frame-level F1 (see "
                     "reports/contact_model_comparison.md section 4)"),
        },
    }
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with io.open(a.out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1, ensure_ascii=False)

    print("\n" + "=" * 70)
    t = report["added_layers_total"]
    print(f"added layers total : {t['seconds']} s for {n_frames} frames "
          f"= {t['video_fps_achieved']} video fps "
          f"({t['realtime_factor_at_30fps']}x realtime)")
    if perception_s:
        print(f"perception         : {perception_s} s "
              f"= {report['perception_for_comparison']['video_fps_achieved']} video fps "
              f"({report['perception_for_comparison']['share_of_total']:.1%} of total)")
    print(f"peak CUDA (added)  : {t['cuda_mb_peak']} MB of "
          f"{report['environment']['cuda_total_mb']} MB")
    print("=" * 70)
    print(f"wrote {os.path.relpath(a.out, ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
