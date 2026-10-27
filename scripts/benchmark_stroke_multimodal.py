"""
RTX 3060 benchmark of the stroke classifier, and of the whole path it sits on.

    python scripts/benchmark_stroke_multimodal.py classifier --checkpoint <model.pt>
    python scripts/benchmark_stroke_multimodal.py end-to-end --checkpoint <model.pt> --n 5

`classifier`  per-component GPU time (batch assembly, each encoder, fusion + head), total model
              time, peak VRAM and throughput for several batch sizes, fp32 and AMP.
`end-to-end`  real events: video span -> unified perception (fresh state, the 5B/5F reference
              span contact +-55) -> perception_to_evidence -> contact-local court ->
              WindowBuilder (unchanged) -> input adapter -> classifier. Classifier-only latency is
              never reported as end-to-end latency.

Other GPU processes running at the time are recorded with the result: a contended number is
labelled as such, not presented as the uncontended figure.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import subprocess
import sys
import time

import numpy as np
import torch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.stroke_multimodal import config as C, training as TR, inference as INF  # noqa: E402
from src.stroke_multimodal.model import MODALITY_INDEX                  # noqa: E402
from src.stroke_multimodal import export as EX                          # noqa: E402

OUT = os.path.join(ROOT, "outputs", "stroke_multimodal", "benchmark")
CORPUS = os.path.join(ROOT, "outputs", "stroke_multimodal", "corpus_phase5e.npz")
META_5E = os.path.join(ROOT, "outputs", "phase5e", "unified_metadata.jsonl")


COMPUTE_WORDS = ("python", "llama", "ollama", "torch", "cuda")


def gpu_context():
    try:
        apps = subprocess.run(["nvidia-smi", "--query-compute-apps=pid,process_name,used_memory",
                               "--format=csv,noheader"], capture_output=True, text=True).stdout
        util = subprocess.run(["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,"
                               "memory.total", "--format=csv,noheader"], capture_output=True,
                              text=True).stdout.strip()
    except OSError:
        return {"available": False}
    procs = [l.strip() for l in apps.splitlines() if l.strip()]
    # on Windows (WDDM) nvidia-smi lists every desktop graphics client; keep compute workloads
    others = [p for p in procs if str(os.getpid()) != p.split(",")[0].strip()
              and any(w in p.lower() for w in COMPUTE_WORDS)]
    return {"gpu": util, "other_compute_processes": others, "contended": bool(others)}


def sync():
    if torch.cuda.is_available():
        torch.cuda.synchronize()


def timed_forward(net, b):
    """model.MultimodalStrokeModel.forward, stage by stage (verified equal to net(b) below)."""
    t, tokens, valid, ids = {}, [], [], []
    avail = b.get("modality_available")
    for name in net.modalities:
        sync()
        t0 = time.perf_counter()
        if name == "engineered":
            tk, v = net.enc[name](b["engineered_features"], b["engineered_mask"])
        elif name == "pose":
            tk, v = net.enc[name](b["pose"], b["pose_mask"])
        elif name == "trajectory":
            tk, v = net.enc[name](torch.cat([b["shuttle"], b["racket"]], -1),
                                  torch.cat([b["shuttle_mask"], b["racket_mask"]], -1))
        else:
            tk, v = net.enc[name](b["context"], b["context_mask"])
        if avail is not None:
            v = v & avail[:, MODALITY_INDEX[name]].unsqueeze(1)
        tokens.append(tk * v.unsqueeze(-1))
        valid.append(v)
        ids.append(MODALITY_INDEX[name])
        sync()
        t["encoder_" + name] = time.perf_counter() - t0
    sync()
    t0 = time.perf_counter()
    z, _ = net.fusion(tokens, valid, ids)
    logits = net.head(z)
    sync()
    t["fusion_and_head"] = time.perf_counter() - t0
    return logits, t


@torch.no_grad()
def classifier(a):
    dev = torch.device("cuda")
    clf = INF.StrokeClassifier(a.checkpoint, device="cuda", allow_experimental=True)
    net = clf.net
    corpus = TR.Corpus(CORPUS)
    host = {k: torch.as_tensor(corpus.arrays[k]) for k in TR.ARRAYS}
    host = {k: (v.bool() if k.endswith("mask") else v.float()) for k, v in host.items()}
    host["modality_available"] = torch.as_tensor(corpus.available)
    res = {"checkpoint": EX._rel(a.checkpoint), "model": clf.model_version,
           "arch": clf.config["arch"], "parameters": sum(p.numel() for p in net.parameters()),
           "model_size_mb": round(os.path.getsize(a.checkpoint) / 2 ** 20, 3),
           "gpu_context_start": gpu_context(), "runs": []}
    for amp in (False, True):
        for bs in (1, 8, 64, 256):
            idx = torch.arange(bs) % len(corpus.y)
            stages, totals, assembly = [], [], []
            torch.cuda.empty_cache()
            torch.cuda.reset_peak_memory_stats(dev)
            base = torch.cuda.memory_allocated(dev)
            for it in range(a.warmup + a.iters):
                sync()
                t0 = time.perf_counter()
                b = {k: v.index_select(0, idx).to(dev, non_blocking=True) for k, v in host.items()}
                sync()
                t1 = time.perf_counter()
                with torch.autocast("cuda", enabled=amp):
                    logits = net(b)["logits"]                  # TOTAL: plain, unstaged forward
                sync()
                t2 = time.perf_counter()
                st = {}
                if clf.config["arch"] == "multimodal":         # separate staged pass
                    with torch.autocast("cuda", enabled=amp):
                        staged, st = timed_forward(net, b)
                    if it == 0 and not torch.allclose(staged.float(), logits.float(), atol=1e-3):
                        raise RuntimeError("timed_forward diverges from model.forward")
                if it >= a.warmup:
                    assembly.append(t1 - t0)
                    totals.append(t2 - t1)
                    stages.append(st)
            ms = lambda xs: round(1000 * float(np.median(xs)), 3)        # noqa: E731
            res["runs"].append({
                "amp": amp, "batch_size": bs, "iterations": a.iters,
                "batch_assembly_ms": ms(assembly),
                "model_ms": ms(totals), "per_sample_model_ms": round(ms(totals) / bs, 4),
                "stages_ms": {k: ms([s[k] for s in stages]) for k in (stages[0] if stages[0]
                                                                       else {})},
                "throughput_windows_per_s": round(bs / float(np.median(totals)), 1),
                "peak_vram_mb_above_baseline": round(
                    (torch.cuda.max_memory_allocated(dev) - base) / 2 ** 20, 2),
                "peak_vram_mb_total_allocated": round(
                    torch.cuda.max_memory_allocated(dev) / 2 ** 20, 2)})
            print(json.dumps(res["runs"][-1]), flush=True)
    res["gpu_context_end"] = gpu_context()
    return res


def end_to_end(a):
    from run_unified_pipeline import load_configs
    from src.unified_pipeline import UnifiedPerceptionPipeline
    from src.stroke import feature_builder as FB
    from src.stroke.stroke_inference import perception_to_evidence
    from streamlit_app.services.contact_stroke_service import court_frame_for
    from src.stroke_multimodal import input_adapter as IA
    import cv2
    rows = [json.loads(l) for l in open(META_5E, encoding="utf-8")]
    rows = [r for r in rows if r["dataset"] == "BFMD"
            and r.get("existing_bfmd_split_partition") == "unseen_video_test"]
    rng = np.random.default_rng(20261003)
    pick = [rows[i] for i in rng.choice(len(rows), size=min(a.n, len(rows)), replace=False)]
    ctx0 = gpu_context()
    t0 = time.perf_counter()
    cfg, base, _, _ = load_configs(os.path.join(ROOT, "config", "unified_pipeline.yaml"))
    pipe = UnifiedPerceptionPipeline(cfg, base)
    load_pipe = time.perf_counter() - t0
    t0 = time.perf_counter()
    clf = INF.StrokeClassifier(a.checkpoint, allow_experimental=True)
    load_clf = time.perf_counter() - t0
    names = C.feature_schema()["names"]
    out = []
    for r in pick:
        video = os.path.join(ROOT, r["video_path"])
        cap = cv2.VideoCapture(video)
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        cap.release()
        c = r["contact_frame"]
        lo, hi = c - 55, c + 55
        pipe.cfg["video"]["start_sec"] = lo / fps
        pipe.cfg["video"]["seconds"] = (hi - lo + 1) / fps
        recs = []
        st = {}
        sync()
        t = time.perf_counter()
        pipe.run(video, on_record=recs.append)
        sync()
        st["perception"] = time.perf_counter() - t
        t = time.perf_counter()
        from player_tracking.schemas import to_jsonable
        records = to_jsonable(recs)
        poses, shuttle, valid = perception_to_evidence(records)
        by_f = {x["frame_index"]: x for x in records if isinstance(x.get("frame_index"), int)}
        ws, we = r["window"]
        same = sorted((by_f[f] for f in range(ws, we + 1) if f in by_f),
                      key=lambda x: abs(x["frame_index"] - c))
        court = court_frame_for(r["event_id"], same)
        X = None
        if court is not None:
            built = FB.WindowBuilder(court, fps=fps, mode=FB.MODE_OFFLINE).build(
                c, r["side"], poses, shuttle, valid)
            X = built.get("features")
        st["features"] = time.perf_counter() - t
        rec = {"event_id": r["event_id"], "span_frames": hi - lo + 1, "fps": fps,
               "span_seconds": round((hi - lo + 1) / fps, 3)}
        if X is None:
            rec.update(stages_s={k: round(v, 3) for k, v in st.items()},
                       outcome="NO_WINDOW (court or hitter not established)")
            out.append(rec)
            continue
        t = time.perf_counter()
        sample = IA.make_sample(np.asarray(X, np.float32), r,
                                by_f, names)
        st["adapter"] = time.perf_counter() - t
        t = time.perf_counter()
        pred = clf.predict(sample)
        sync()
        st["classifier"] = time.perf_counter() - t
        total = sum(st.values())
        rec.update(stages_s={k: round(v, 4) for k, v in st.items()},
                   total_s=round(total, 3),
                   realtime_factor=round(rec["span_seconds"] / total, 4),
                   classifier_share=round(st["classifier"] / total, 5),
                   prediction=pred["stroke_class"], review_state=pred["review_state"],
                   label=r["class"])
        out.append(rec)
        print(json.dumps(rec), flush=True)
    done = [x for x in out if "total_s" in x]
    agg = {k: round(float(np.median([x["stages_s"][k] for x in done])), 4)
           for k in ("perception", "features", "adapter", "classifier")} if done else {}
    return {"checkpoint": EX._rel(a.checkpoint), "model": clf.model_version,
            "events": out, "median_stage_seconds": agg,
            "median_total_seconds": round(float(np.median([x["total_s"] for x in done])), 3)
            if done else None,
            "median_realtime_factor": round(float(np.median([x["realtime_factor"]
                                                             for x in done])), 4)
            if done else None,
            "one_off_load_seconds": {"perception_models": round(load_pipe, 2),
                                     "classifier": round(load_clf, 2)},
            "span_note": "the 5B/5F reference span contact +-55 (111 frames) is perceived from "
                         "fresh state; the classifier window itself is 31 frames",
            "gpu_context_start": ctx0, "gpu_context_end": gpu_context()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["classifier", "end-to-end"])
    ap.add_argument("--checkpoint", required=True)
    ap.add_argument("--iters", type=int, default=50)
    ap.add_argument("--warmup", type=int, default=10)
    ap.add_argument("--n", type=int, default=5)
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    res = classifier(a) if a.stage == "classifier" else end_to_end(a)
    res.update(stage=a.stage, created_at=datetime.datetime.now(
        datetime.timezone.utc).isoformat(), torch=torch.__version__, cuda=torch.version.cuda)
    path = os.path.join(OUT, "%s.json" % a.stage.replace("-", "_"))
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1, default=str)
    print("wrote", path)


if __name__ == "__main__":
    main()
