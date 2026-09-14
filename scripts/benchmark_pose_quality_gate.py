"""
STEP 15 - what the pose module and its quality gate cost, at 720p and at 1080p.

    python scripts/benchmark_pose_quality_gate.py
    python scripts/benchmark_pose_quality_gate.py --clips edwin_720p --seconds 3

THREE CONFIGURATIONS, ONE FRESH PROCESS EACH
    A   pose off                        the baseline everything is attributed against
    B   pose on, quality gate off       isolates the model's cost
    C   pose on, quality gate on        the candidate; C - B is the gate's own cost

    A fresh process per configuration is not fastidiousness. Peak-VRAM figures measured
    back-to-back in ONE process were uninterpretable in an earlier benchmark - they cycled
    through the same values regardless of configuration, because the caching allocator's
    state carried across runs. A new process is the only way to get a peak that means what
    it says.

EVERY NUMBER IS MILLISECONDS PER FRAME
    GPU stages are timed once per CHUNK and CPU stages once per FRAME, so raw per-call
    durations are not comparable. `Stopwatch.add` records `dt / n_frames` and publishes
    `frames_per_call` alongside, so the amortisation stays auditable rather than implied.
    Chunk timings and frame timings are never mixed in one figure.

WARM-UP IS DISCARDED
    cuDNN autotune and the lazy CUDA context land in the first frames and would otherwise
    own p95. The warm-up pass runs on the same clip and its samples are cleared.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import numpy as np                                                 # noqa: E402
import torch                                                       # noqa: E402
import yaml                                                        # noqa: E402

from src.benchmarks.benchmark_pose import percentiles              # noqa: E402
from src.unified_pipeline import UnifiedPerceptionPipeline         # noqa: E402

OUT_DIR = os.path.join(HERE, "outputs", "pose_quality")

# One 720p clip and two 1080p clips, all in-domain badminton with players present. The
# resolution split is what the brief asks for; the third clip is kept because it is
# court-INVALID almost throughout, which is the condition under which the gate's
# court_distance is UNKNOWN and therefore the common case in production.
CLIPS = [
    ("edwin_720p",
     r"C:\Users\Welcome\Desktop\EDWIN JOY _ KERALA STATE SENIOR RANKING BADMINTON 2026.mp4",
     300.0, 4.0, "720p60, court valid throughout, 3-5 players per frame"),
    ("kff_1080p",
     r"C:\Users\Welcome\Downloads\KFF Singapore Badminton Open 2026  Rankireddy_Shetty (IND) [4] vs Lee_Yang (TPE)  R16 - BWF TV (1080p, h264) - Trim.mp4",
     200.0, 4.0, "1080p broadcast, camera cuts, mostly court-INVALID, up to 6 players"),
    ("video21_1080p",
     r"C:\Users\Welcome\Downloads\21_ Video.mp4",
     30.0, 4.0, "1080p amateur, camera cuts, almost entirely court-invalid"),
]
CONFIGS = [("A_pose_off", False, False),
           ("B_pose_on_gate_off", True, False),
           ("C_pose_on_gate_on", True, True)]


def load_cfg():
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    with open(os.path.join(HERE, cfg["base_config"]), encoding="utf-8") as f:
        base = yaml.safe_load(f)
    base["detector"]["min_confidence"] = cfg["detector_overrides"]["person_min_confidence"]
    cfg["output"]["annotated_video"] = False
    cfg["benchmark"] = {"enabled": True, "cuda_sync": True, "warmup_frames": 0}
    return cfg, base


def gpu_snapshot():
    if not torch.cuda.is_available():
        return {}
    free, total = torch.cuda.mem_get_info()
    return {"peak_allocated_mb": round(torch.cuda.max_memory_allocated() / 1e6, 1),
            "peak_reserved_mb": round(torch.cuda.max_memory_reserved() / 1e6, 1),
            "driver_used_mb": round((total - free) / 1e6, 1)}


class Collector:
    """Gate-aware per-frame facts, read from the validated records a consumer receives."""

    def __init__(self):
        self.rows = []

    def on_record(self, rec):
        ps = rec["players"]
        prov = [p["provenance"] for p in ps]
        status, kp_count = {}, 0
        for p in ps:
            po = p.get("pose")
            if po is None:
                continue
            st = po.get("status", "LEGACY_OBJECT")
            status[st] = status.get(st, 0) + 1
            if po.get("keypoints"):
                kp_count += 1
        self.rows.append({
            "n_players": len(ps),
            "n_detected": prov.count("detected"),
            "n_recovered": prov.count("recovered"),
            "n_predicted": prov.count("predicted"),
            "n_with_keypoints": kp_count,
            "status": status,
            "court_valid": bool(rec["court"]["valid"]),
        })


def run_one(label, clip, pose_on, gate_on, seconds, warmup, out_path):
    cfg, base = load_cfg()
    name, video, start, default_secs, desc = clip
    seconds = seconds or default_secs
    cfg["pose"]["enabled"] = bool(pose_on)
    cfg["pose"]["quality_gate"]["enabled"] = bool(gate_on)

    pipe = UnifiedPerceptionPipeline(cfg, base)
    if warmup > 0:
        w = copy.deepcopy(cfg)
        w["video"] = {"start_sec": start, "seconds": warmup}
        pipe.cfg = w
        pipe.run(video, on_record=lambda r: None)
        pipe.watch.t.clear(); pipe.watch.n.clear()
        pipe.watch.frames.clear(); pipe.watch.samples.clear()
        if pipe.pose is not None:
            for k in pipe.pose.counts:
                pipe.pose.counts[k] = 0
        if pipe.pose_gate is not None:
            for k in pipe.pose_gate.counts:
                pipe.pose_gate.counts[k] = 0
            pipe.pose_gate.reason_counts.clear()

    cfg["video"] = {"start_sec": start, "seconds": seconds}
    pipe.cfg = cfg
    torch.cuda.reset_peak_memory_stats()
    torch.cuda.synchronize()

    col = Collector()
    t0 = time.perf_counter()
    meta = pipe.run(video, on_record=col.on_record)
    wall = time.perf_counter() - t0
    mem = gpu_snapshot()

    n = len(col.rows)
    st = meta["stage_timing"]
    out = {
        "clip": name, "config": label, "description": desc,
        "resolution": [meta.get("width"), meta.get("height")],
        "source_fps": meta.get("fps"), "chunk": meta.get("chunk"),
        "frames": n, "seconds_of_video": seconds,
        "pose_enabled": bool(pose_on), "quality_gate_enabled": bool(gate_on),
        "total_ms_per_frame": percentiles(pipe.watch.samples.get("end_to_end_frame", [])),
        "pose_ms_per_frame": percentiles(pipe.watch.samples.get("pose", [])),
        "pose_quality_gate_ms_per_frame": percentiles(
            pipe.watch.samples.get("pose_quality_gate", [])),
        "wall_ms_per_frame": round(1000.0 * wall / max(n, 1), 4),
        "fps_end_to_end": round(n / max(wall, 1e-9), 3),
        "peak_vram_mb": mem.get("peak_allocated_mb"),
        "gpu_memory": mem,
        "stage_ms_per_frame": {k: v["ms_per_frame"] for k, v in st.items()},
        "frames_per_call": {k: v["frames_per_call"] for k, v in st.items()},
        "players": {
            "detected": sum(r["n_detected"] for r in col.rows),
            "recovered": sum(r["n_recovered"] for r in col.rows),
            "predicted": sum(r["n_predicted"] for r in col.rows),
            "with_keypoints": sum(r["n_with_keypoints"] for r in col.rows)},
        "status_counts": {k: sum(r["status"].get(k, 0) for r in col.rows)
                          for k in {x for r in col.rows for x in r["status"]}},
        "court_valid_frames": sum(1 for r in col.rows if r["court_valid"]),
        "pose_component_stats": meta.get("pose"),
        "quality_gate_stats": meta.get("pose_quality_gate"),
        "component_failures": meta.get("component_failures"),
    }
    del pipe
    torch.cuda.empty_cache()
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1, default=str)
    t = out["total_ms_per_frame"]
    p = out["pose_ms_per_frame"]
    print(f"  frames {n}  total {t['mean']:.2f} ms/f (p50 {t['p50']:.2f} "
          f"p95 {t['p95']:.2f})  pose {(p['mean'] or 0):.2f}  "
          f"fps {out['fps_end_to_end']:.2f}  vram {out['peak_vram_mb']} MB", flush=True)
    return out


def spawn(clip_name, label, pose_on, gate_on, seconds, warmup, out_path):
    cmd = [sys.executable, os.path.abspath(__file__), "--single", clip_name,
           "--single-config", label, "--single-seconds", str(seconds),
           "--warmup", str(warmup), "--single-out", out_path]
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    r = subprocess.run(cmd, env=env, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    for line in (r.stdout or "").splitlines():
        if line.startswith("  frames"):
            print(line, flush=True)
    if r.returncode != 0:
        raise SystemExit(f"{clip_name}/{label} failed:\n{(r.stdout or '')[-1500:]}\n"
                         f"{(r.stderr or '')[-2500:]}")
    with open(out_path, encoding="utf-8") as f:
        return json.load(f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clips", nargs="*", default=None)
    ap.add_argument("--seconds", type=float, default=0.0)
    ap.add_argument("--warmup", type=float, default=1.0)
    ap.add_argument("--single", default=None)
    ap.add_argument("--single-config", default=None)
    ap.add_argument("--single-seconds", type=float, default=0.0)
    ap.add_argument("--single-out", default=None)
    a = ap.parse_args()
    os.makedirs(OUT_DIR, exist_ok=True)

    if a.single:
        clip = next(c for c in CLIPS if c[0] == a.single)
        label, pose_on, gate_on = next(c for c in CONFIGS if c[0] == a.single_config)
        run_one(label, clip, pose_on, gate_on, a.single_seconds, a.warmup, a.single_out)
        return

    clips = [c for c in CLIPS if a.clips is None or c[0] in a.clips]
    results, tmp = [], os.path.join(OUT_DIR, "_bench_single.json")
    for clip in clips:
        if not os.path.exists(clip[1]):
            print(f"SKIP {clip[0]}: not found", flush=True)
            continue
        print(f"\n=== {clip[0]}  ({clip[4]})", flush=True)
        for label, pose_on, gate_on in CONFIGS:
            print(f"  -- {label}", flush=True)
            results.append(spawn(clip[0], label, pose_on, gate_on,
                                 a.seconds or clip[3], a.warmup, tmp))

    # ---- incremental cost, per clip, against that clip's own baseline
    by_clip = {}
    for r in results:
        by_clip.setdefault(r["clip"], {})[r["config"]] = r
    deltas = []
    for clip, cfgs in by_clip.items():
        A, B, C = (cfgs.get("A_pose_off"), cfgs.get("B_pose_on_gate_off"),
                   cfgs.get("C_pose_on_gate_on"))
        if not (A and B and C):
            continue
        posed = C["players"]["with_keypoints"]
        deltas.append({
            "clip": clip,
            "resolution": A["resolution"],
            "frames": A["frames"],
            "baseline_total_ms_per_frame": A["total_ms_per_frame"]["mean"],
            "pose_only_total_ms_per_frame": B["total_ms_per_frame"]["mean"],
            "pose_plus_gate_total_ms_per_frame": C["total_ms_per_frame"]["mean"],
            "cost_of_pose_ms_per_frame": round(B["total_ms_per_frame"]["mean"]
                                               - A["total_ms_per_frame"]["mean"], 4),
            "cost_of_gate_ms_per_frame": round(C["total_ms_per_frame"]["mean"]
                                               - B["total_ms_per_frame"]["mean"], 4),
            "gate_stage_ms_per_frame": C["pose_quality_gate_ms_per_frame"]["mean"],
            "fps": {k: v["fps_end_to_end"] for k, v in cfgs.items()},
            "p50_total_ms": {k: v["total_ms_per_frame"]["p50"] for k, v in cfgs.items()},
            "p95_total_ms": {k: v["total_ms_per_frame"]["p95"] for k, v in cfgs.items()},
            "peak_vram_mb": {k: v["peak_vram_mb"] for k, v in cfgs.items()},
            "vram_delta_pose_mb": round(B["peak_vram_mb"] - A["peak_vram_mb"], 1),
            "vram_delta_gate_mb": round(C["peak_vram_mb"] - B["peak_vram_mb"], 1),
            "players_with_keypoints": posed,
            "status_counts": C["status_counts"],
        })

    doc = {
        "configurations": {c[0]: {"pose": c[1], "quality_gate": c[2]} for c in CONFIGS},
        "method": "one fresh process per configuration; CUDA synchronised; warm-up "
                  "discarded; every figure is milliseconds per frame, with GPU stages "
                  "amortised over their chunk and frames_per_call published alongside",
        "runs": results,
        "incremental_cost": deltas,
    }
    p = os.path.join(OUT_DIR, "benchmark.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1, default=str)
    print("\n--- incremental cost (ms per frame)")
    for d in deltas:
        print(f"  {d['clip']:16s} {d['resolution']}  base {d['baseline_total_ms_per_frame']:.2f}"
              f"  +pose {d['cost_of_pose_ms_per_frame']:+.2f}"
              f"  +gate {d['cost_of_gate_ms_per_frame']:+.3f}"
              f"  (gate stage {d['gate_stage_ms_per_frame']:.4f})"
              f"  vram {d['peak_vram_mb']}")
    print(f"-> {p}")


if __name__ == "__main__":
    main()
