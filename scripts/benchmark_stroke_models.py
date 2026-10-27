"""
Latency, throughput, RAM, VRAM and size for EVERY registered stroke classifier, through the common
predict(sample) interface. Each model runs in its OWN subprocess, so its RAM / VRAM figures are
not inflated by models loaded before it.

    .venv313/Scripts/python.exe scripts/benchmark_stroke_models.py

Per model and device: single-sample latency of predict() (validation + representation + model),
model-only latency on a pre-built representation, batch-256 throughput, resident-memory increase
after loading, peak VRAM (torch models). GPU is measured only where the library has a GPU path
(torch models, XGBoost); scikit-learn models are CPU-only. Other GPU workloads at the time are
recorded - a contended figure is labelled as such.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

OUT = os.path.join(ROOT, "outputs", "stroke_alternatives", "experimental")
CORPUS = os.path.join(ROOT, "outputs", "stroke_multimodal", "corpus_phase5e.npz")
GPU_CAPABLE = {"prototype", "xgboost", "mlp", "gru", "tcn", "transformer", "multimodal"}


def one(path, device, iters):
    import psutil
    import torch
    from src.stroke_multimodal import fingerprint as FP
    from src.stroke_alternatives import dataset as DS, registry as REG, representations as R
    proc = psutil.Process()
    fp = FP.compute()
    data = DS.Data(CORPUS)
    rows = data.idx["val"][:256]
    samples = [data.sample(int(i)) for i in rows]
    if device == "cuda":
        torch.cuda.reset_peak_memory_stats()
    rss0 = proc.memory_info().rss
    t0 = time.perf_counter()
    pred = REG.load(path, allow_experimental=True, current_fingerprint=fp,
                    device=device if device in ("cpu", "cuda") else None)
    load_s = time.perf_counter() - t0
    rec = pred.record
    model_only = None
    if rec.get("family") != "neural":
        m = pred.model
        if m.model_type == "prototype":
            m.params["device"] = device
            m.net.to(torch.device(device))
        if m.model_type == "xgboost":
            m.est.set_params(device=device)
        X = R.build({k: v[rows] for k, v in data.corpus.arrays.items()}, m.representation)
        m.scores(X[:1])
        t1 = []
        for _ in range(iters):
            s = time.perf_counter()
            m.scores(X[:1])
            t1.append(time.perf_counter() - s)
        tb = []
        for _ in range(5):
            s = time.perf_counter()
            m.scores(X)
            tb.append(time.perf_counter() - s)
        model_only = {"single_ms": 1000 * float(np.median(t1)),
                      "batch256_ms": 1000 * float(np.median(tb))}
    for _ in range(5):
        pred.predict(samples[0])
    lat = []
    for i in range(iters):
        s = time.perf_counter()
        pred.predict(samples[i % len(samples)])
        if device == "cuda":
            torch.cuda.synchronize()
        lat.append(time.perf_counter() - s)
    bat = []
    for _ in range(5):
        s = time.perf_counter()
        pred.predict_batch(samples)
        if device == "cuda":
            torch.cuda.synchronize()
        bat.append(time.perf_counter() - s)
    rss1 = proc.memory_info().rss
    return {"artifact": os.path.basename(path), "model_type": rec["model_type"],
            "representation": rec["representation"], "device": device,
            "load_s": round(load_s, 3),
            "predict_single_ms_median": round(1000 * float(np.median(lat)), 3),
            "predict_single_ms_p95": round(1000 * float(np.percentile(lat, 95)), 3),
            "predict_batch256_ms_median": round(1000 * float(np.median(bat)), 2),
            "throughput_windows_per_s": round(len(samples) / float(np.median(bat)), 1),
            "model_only": model_only,
            "rss_increase_mb": round((rss1 - rss0) / 2 ** 20, 1),
            "peak_vram_mb": round(torch.cuda.max_memory_allocated() / 2 ** 20, 2)
            if device == "cuda" else None,
            "model_size_bytes": rec.get("model_size_bytes"),
            "iterations": iters}


def gpu_context():
    try:
        util = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used",
                               "--format=csv,noheader"], capture_output=True,
                              text=True).stdout.strip()
        apps = subprocess.run(["nvidia-smi", "--query-compute-apps=pid,process_name",
                               "--format=csv,noheader"], capture_output=True,
                              text=True).stdout
    except OSError:
        return {}
    procs = [l.strip() for l in apps.splitlines()
             if any(w in l.lower() for w in ("python", "llama", "ollama"))]
    return {"gpu_utilization_and_memory": util, "compute_workloads": procs,
            "contended": bool(procs)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--one")
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--iters", type=int, default=50)
    a = ap.parse_args()
    if a.one:
        print("RESULT " + json.dumps(one(a.one, a.device, a.iters)))
        return 0
    reg = [json.loads(l) for l in open(os.path.join(OUT, "registered.jsonl"), encoding="utf-8")]
    res = {"gpu_context_start": gpu_context(), "cpu": "Intel i7-13700K (as declared)",
           "runs": []}
    for r in reg:
        devices = ["cpu"] + (["cuda"] if r["model_type"] in GPU_CAPABLE else [])
        for dev in devices:
            p = subprocess.run([sys.executable, os.path.abspath(__file__), "--one",
                                os.path.join(ROOT, r["artifact"]), "--device", dev,
                                "--iters", str(a.iters)], capture_output=True, text=True,
                               cwd=ROOT, encoding="utf-8", errors="replace")
            line = [l for l in p.stdout.splitlines() if l.startswith("RESULT ")]
            if not line:
                res["runs"].append({"artifact": r["artifact"], "device": dev,
                                    "error": (p.stderr or "")[-400:]})
                print("FAILED", r["artifact"], dev, (p.stderr or "")[-300:], flush=True)
                continue
            out = json.loads(line[0][7:])
            res["runs"].append(out)
            print("%-12s %-24s %-4s single %.2f ms  batch256 %.1f ms  RSS +%.0f MB  VRAM %s" % (
                out["model_type"], out["representation"], dev, out["predict_single_ms_median"],
                out["predict_batch256_ms_median"], out["rss_increase_mb"],
                out["peak_vram_mb"]), flush=True)
    res["gpu_context_end"] = gpu_context()
    with open(os.path.join(OUT, "benchmark.json"), "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1)
    print("wrote", os.path.join(OUT, "benchmark.json"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
