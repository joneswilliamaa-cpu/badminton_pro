"""
RTX 3060 compute benchmark — TASK 13.

Times each production stage separately at realistic input resolutions. Nothing is
claimed that is not measured here.

Usage
    python court_benchmark_perf.py [--fold fold_test_on_DOUBLE] [--iters 100]
"""
from __future__ import annotations

import argparse
import json
import os
import time

import cv2
import numpy as np
import torch

import court_dataset as CD
import court_model as CM
from court_model import CourtHeatmapNet

HERE = os.path.dirname(os.path.abspath(__file__))
MEAN = np.array([0.485, 0.456, 0.406], np.float32)
STD = np.array([0.229, 0.224, 0.225], np.float32)


def pct(v, q):
    return float(np.percentile(np.asarray(v) * 1000, q))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bench", default=os.path.join(HERE, "outputs", "court_benchmark"))
    ap.add_argument("--fold", default="fold_test_on_DOUBLE")
    ap.add_argument("--out", default=os.path.join(
        HERE, "outputs", "court_production_validation", "performance"))
    ap.add_argument("--iters", type=int, default=100)
    ap.add_argument("--warmup", type=int, default=15)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    ckpt = os.path.join(a.bench, a.fold, "model", "best.pt")

    t0 = time.perf_counter()
    ck = torch.load(ckpt, map_location=device, weights_only=True)
    model = CourtHeatmapNet(ck["arch"], pretrained=False).to(device)
    model.load_state_dict(ck["model"]); model.eval()
    if device.type == "cuda":
        torch.cuda.synchronize()
    load_s = time.perf_counter() - t0
    size = int(ck["size"])
    params = sum(p.numel() for p in model.parameters())

    res = {"device": torch.cuda.get_device_name(0) if device.type == "cuda" else "cpu",
           "checkpoint": os.path.relpath(ckpt, HERE), "arch": ck["arch"],
           "params_millions": round(params / 1e6, 2),
           "model_input_size": size, "heatmap_stride": CM.STRIDE,
           "decode_window": CM.DECODE_WINDOW,
           "model_load_s": round(load_s, 3), "precision": "fp16 autocast",
           "iterations": a.iters, "resolutions": {}}

    for label, (W, H) in {"720p": (1280, 720), "1080p": (1920, 1080)}.items():
        frame = (np.random.default_rng(0).random((H, W, 3)) * 255).astype(np.uint8)
        pre, inf, post, hom, geo = [], [], [], [], []
        if device.type == "cuda":
            torch.cuda.reset_peak_memory_stats()
        vram = []

        for i in range(a.warmup + a.iters):
            t = time.perf_counter()
            img = cv2.resize(frame, (size, size), interpolation=cv2.INTER_LINEAR)
            x = (img.astype(np.float32) / 255.0 - MEAN) / STD
            xt = torch.from_numpy(x.transpose(2, 0, 1)[None].copy()).to(device)
            if device.type == "cuda":
                torch.cuda.synchronize()
            t1 = time.perf_counter()

            with torch.no_grad(), torch.autocast("cuda", dtype=torch.float16,
                                                 enabled=device.type == "cuda"):
                logits = model(xt)
            if device.type == "cuda":
                torch.cuda.synchronize()
            t2 = time.perf_counter()

            coords, conf = CM.decode(torch.sigmoid(logits.float()))
            pts = coords[0] * [W / size, H / size]
            t3 = time.perf_counter()

            Hm, _ = cv2.findHomography(CD.TEMPLATE_M.astype(np.float32),
                                       pts.astype(np.float32), method=0)
            t4 = time.perf_counter()

            e = np.roll(pts, -1, axis=0) - pts
            e2 = np.roll(e, -1, axis=0)
            cr = e[:, 0] * e2[:, 1] - e[:, 1] * e2[:, 0]
            _ = bool(np.all(cr > 0) or np.all(cr < 0))
            _ = CD.order_is_canonical(pts)
            t5 = time.perf_counter()

            if i >= a.warmup:
                pre.append(t1 - t); inf.append(t2 - t1); post.append(t3 - t2)
                hom.append(t4 - t3); geo.append(t5 - t4)
                if device.type == "cuda":
                    vram.append(torch.cuda.memory_allocated() / 1024 ** 2)

        total = np.array(pre) + np.array(inf) + np.array(post) + \
            np.array(hom) + np.array(geo)
        res["resolutions"][label] = {
            "source_wh": [W, H],
            "preprocess_ms": round(float(np.mean(pre)) * 1000, 3),
            "inference_ms": round(float(np.mean(inf)) * 1000, 3),
            "postprocess_decode_ms": round(float(np.mean(post)) * 1000, 3),
            "homography_ms": round(float(np.mean(hom)) * 1000, 3),
            "geometry_validation_ms": round(float(np.mean(geo)) * 1000, 3),
            "total_ms_mean": round(float(total.mean()) * 1000, 3),
            "total_ms_p50": round(pct(total, 50), 3),
            "total_ms_p95": round(pct(total, 95), 3),
            "total_ms_p99": round(pct(total, 99), 3),
            "fps": round(1.0 / total.mean(), 1),
            "peak_vram_mb": round(torch.cuda.max_memory_allocated() / 1024 ** 2, 1)
            if device.type == "cuda" else 0.0,
            "avg_vram_mb": round(float(np.mean(vram)), 1) if vram else 0.0,
        }
        r = res["resolutions"][label]
        print(f"{label} ({W}x{H}) -> model {size}x{size}")
        print(f"   preprocess {r['preprocess_ms']:6.2f} ms   "
              f"inference {r['inference_ms']:6.2f} ms   "
              f"decode {r['postprocess_decode_ms']:6.2f} ms")
        print(f"   homography {r['homography_ms']:6.3f} ms  "
              f"geom-valid {r['geometry_validation_ms']:6.3f} ms")
        print(f"   TOTAL {r['total_ms_mean']:6.2f} ms  p95 {r['total_ms_p95']:6.2f} ms"
              f"   {r['fps']:.1f} FPS   peak VRAM {r['peak_vram_mb']:.0f} MB\n")

    # per-clip cost: the court is solved once for a static camera
    r720 = res["resolutions"]["720p"]
    for n in (1, 16, 30):
        res.setdefault("per_clip_cost", {})[f"{n}_frames"] = {
            "seconds": round(n * r720["total_ms_mean"] / 1000, 3)}
    res["note"] = ("court calibration runs once per camera position for a static "
                   "camera, not per frame; a 60 s clip sampled at 30 frames costs "
                   f"{30*r720['total_ms_mean']/1000:.2f} s")

    print(f"model load {load_s:.2f}s   params {res['params_millions']}M")
    print(res["note"])
    with open(os.path.join(a.out, "benchmark.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, indent=1)
    print(f"-> {os.path.join(a.out, 'benchmark.json')}")


if __name__ == "__main__":
    main()
