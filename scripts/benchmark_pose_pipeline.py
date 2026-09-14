"""
STEP 3 - run the pose benchmark across real production clips and batch sizes.

    python scripts/benchmark_pose_pipeline.py                 # full sweep
    python scripts/benchmark_pose_pipeline.py --clips edwin_720p --batches 1 4
    python scripts/benchmark_pose_pipeline.py --quick         # short, for a smoke check

For every clip this runs:
    * one BASELINE pass with pose disabled, and
    * one pass per batch size with pose enabled,
under identical decode, chunk and threshold settings, with CUDA synchronisation on and
warm-up frames discarded. The baseline is what makes the pose cost attributable: the
difference between the two is the only defensible statement about what pose costs, and
it is measured per clip rather than assumed constant.

Nothing here changes production. Pose is enabled through the config dict held in memory
for the duration of a run; `config/unified_pipeline.yaml` is not written to.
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

import torch                                                    # noqa: E402
import yaml                                                     # noqa: E402

from src.benchmarks.benchmark_pose import (BATCH_SIZES, CLIPS,   # noqa: E402
                                           FrameCollector, by_court_validity,
                                           by_player_count, correctness, coverage,
                                           noise_band_from_repeats, percentiles,
                                           select_batch, write_json)
from src.unified_pipeline import UnifiedPerceptionPipeline       # noqa: E402

OUT_DIR = os.path.join(HERE, "outputs", "pose_benchmark")
POSE_MODEL = "usyd-community/vitpose-base-simple"


def load_cfg():
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    with open(os.path.join(HERE, cfg["base_config"]), encoding="utf-8") as f:
        base = yaml.safe_load(f)
    base["detector"]["min_confidence"] = cfg["detector_overrides"]["person_min_confidence"]
    cfg["output"]["annotated_video"] = False
    cfg["benchmark"] = {"enabled": True, "cuda_sync": True, "warmup_frames": 16}
    return cfg, base


def gpu_snapshot():
    if not torch.cuda.is_available():
        return {}
    free, total = torch.cuda.mem_get_info()
    return {
        "peak_allocated_mb": round(torch.cuda.max_memory_allocated() / 1e6, 1),
        "peak_reserved_mb": round(torch.cuda.max_memory_reserved() / 1e6, 1),
        "driver_used_mb": round((total - free) / 1e6, 1),
        "driver_total_mb": round(total / 1e6, 1),
    }


def run_one(label, video, start, seconds, batch_size, cfg, base, warmup_s):
    """
    One measured pass. `batch_size=None` means pose disabled (the baseline).

    Model load, warm-up and the timed run are separated: cuDNN autotune and the lazy
    CUDA context land in the first few frames and would otherwise dominate p99.
    """
    cfg = copy.deepcopy(cfg)
    cfg["pose"] = ({"enabled": False} if batch_size is None else
                   {"enabled": True, "model": POSE_MODEL, "batch_size": int(batch_size),
                    "provenance_allowlist": ["detected"]})
    tag = "baseline_nopose" if batch_size is None else f"batch{batch_size}"
    print(f"\n=== {label} / {tag}", flush=True)

    pipe = UnifiedPerceptionPipeline(cfg, base)

    if warmup_s > 0:
        w = copy.deepcopy(cfg)
        w["video"] = {"start_sec": start, "seconds": warmup_s}
        pipe.cfg = w
        pipe.run(video, on_record=lambda r: None)
        pipe.watch.t.clear(); pipe.watch.n.clear()
        pipe.watch.frames.clear(); pipe.watch.samples.clear()
        if pipe.pose is not None:
            for k in pipe.pose.counts:
                pipe.pose.counts[k] = 0
        print(f"  warm-up {warmup_s}s discarded", flush=True)

    cfg["video"] = {"start_sec": start, "seconds": seconds}
    pipe.cfg = cfg
    if torch.cuda.is_available():
        torch.cuda.reset_peak_memory_stats()
        torch.cuda.synchronize()

    col = FrameCollector()
    t0 = time.perf_counter()
    meta = pipe.run(video, on_record=col.on_record)
    wall = time.perf_counter() - t0
    mem = gpu_snapshot()

    rows = col.rows
    pose_ms = list(pipe.watch.samples.get("pose", []))
    e2e = list(pipe.watch.samples.get("end_to_end_frame", []))
    n = len(rows)

    det = sum(r["n_detected"] for r in rows)
    rec = sum(r["n_recovered"] for r in rows)
    pre = sum(r["n_predicted"] for r in rows)
    posed = sum(r["n_posed"] for r in rows)

    out = {
        "clip": label, "video": os.path.basename(video), "tag": tag,
        "pose_enabled": batch_size is not None, "batch_size": batch_size,
        "frames": n, "start_sec": start, "seconds": seconds,
        "resolution": [meta.get("width"), meta.get("height")],
        "source_fps": meta.get("fps"), "chunk": meta.get("chunk"),
        "wall_seconds": round(wall, 3),
        "fps_end_to_end": round(n / max(wall, 1e-9), 3),
        "end_to_end_ms_per_frame": percentiles(e2e),
        "wall_ms_per_frame": round(1000.0 * wall / max(n, 1), 3),
        "pose_ms_per_frame": percentiles(pose_ms),
        "pose_ms_per_frame_with_players": percentiles(
            [m for i, m in enumerate(pose_ms) if i < n and rows[i]["n_detected"] > 0]),
        "gpu_memory": mem,
        "coverage": coverage(det, rec, pre, posed),
        "by_player_count": by_player_count(rows, pose_ms),
        "by_court_validity": by_court_validity(rows, pose_ms),
        "correctness": correctness(rows),
        "pose_component_stats": (meta.get("pose") or {}),
        "stage_timing": meta.get("stage_timing", {}),
        "component_failures": meta.get("component_failures", {}),
        "shot_boundaries": sum(1 for r in rows if r["is_boundary"]),
        "pose_key_present_in_output": any(r["pose_key_present"] for r in rows),
    }
    del pipe
    if torch.cuda.is_available():
        torch.cuda.empty_cache()

    e = out["end_to_end_ms_per_frame"]
    p = out["pose_ms_per_frame"]
    print(f"  frames {n}  e2e {e['mean']:.2f} ms/f (p95 {e['p95']:.2f})  "
          f"pose {(p['mean'] or 0):.2f} ms/f  posed {posed}/{det} detected  "
          f"vram {mem.get('peak_allocated_mb')} MB", flush=True)
    return out


def spawn(label, batch, secs, warmup, out_path):
    """
    Run ONE configuration in a FRESH PROCESS.

    Peak-VRAM figures measured back-to-back in one process were uninterpretable: they
    cycled through the same values regardless of batch size, because the caching
    allocator's state carried across runs. A new process per configuration is the only
    way to get a peak that means what it says. It also removes any chance of one run's
    warm caches flattering the next.
    """
    cmd = [sys.executable, os.path.abspath(__file__), "--single", label,
           "--single-batch", ("none" if batch is None else str(batch)),
           "--single-seconds", str(secs), "--warmup-seconds", str(warmup),
           "--single-out", out_path]
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    r = subprocess.run(cmd, env=env, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    for line in (r.stdout or "").splitlines():
        if line.startswith("  frames"):        # the parent already printed the header
            print(line, flush=True)
    if r.returncode != 0:
        raise SystemExit(f"run failed ({label}, batch {batch}):\n"
                         f"{(r.stdout or '')[-2000:]}\n{(r.stderr or '')[-3000:]}")
    with open(out_path, encoding="utf-8") as f:
        return json.load(f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clips", nargs="*", default=None)
    ap.add_argument("--batches", nargs="*", type=int, default=list(BATCH_SIZES))
    ap.add_argument("--warmup-seconds", type=float, default=1.0)
    ap.add_argument("--quick", action="store_true",
                    help="1 s per clip - smoke check only, not a production measurement")
    ap.add_argument("--repeat-clip", default="edwin_720p",
                    help="clip repeated at one batch size to measure the noise band")
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--out", default=OUT_DIR)
    ap.add_argument("--in-process", action="store_true",
                    help="do NOT isolate each run; faster, but VRAM becomes unreliable")
    # internal: one configuration, one process
    ap.add_argument("--single", default=None)
    ap.add_argument("--single-batch", default=None)
    ap.add_argument("--single-seconds", type=float, default=None)
    ap.add_argument("--single-out", default=None)
    a = ap.parse_args()

    cfg, base = load_cfg()

    if a.single:
        label, video, start, _sec, note = [c for c in CLIPS if c[0] == a.single][0]
        b = None if a.single_batch == "none" else int(a.single_batch)
        r = run_one(label, video, start, a.single_seconds, b, cfg, base,
                    a.warmup_seconds)
        r["clip_note"] = note
        r["isolated_process"] = True
        write_json(a.single_out, r)
        return

    clips = [c for c in CLIPS if a.clips is None or c[0] in a.clips]
    missing = [c[1] for c in clips if not os.path.exists(c[1])]
    if missing:
        raise SystemExit("missing video(s):\n  " + "\n  ".join(missing))

    os.makedirs(a.out, exist_ok=True)
    runs, t_start = [], time.perf_counter()

    def do(label, video, start, secs, b, note, path):
        if a.in_process:
            r = run_one(label, video, start, secs, b, cfg, base, a.warmup_seconds)
            r["clip_note"] = note
            r["isolated_process"] = False
            write_json(path, r)
            return r
        print(f"\n=== {label} / "
              f"{'baseline_nopose' if b is None else f'batch{b}'}", flush=True)
        return spawn(label, b, secs, a.warmup_seconds, path)

    for label, video, start, seconds, note in clips:
        secs = 1.0 if a.quick else seconds
        for b in [None] + list(a.batches):
            tag = "baseline_nopose" if b is None else f"batch{b}"
            runs.append(do(label, video, start, secs, b, note,
                           os.path.join(a.out, "runs", f"{label}__{tag}.json")))

    # ---- noise band: the same configuration, repeated. Without this there is no way
    # to say whether a difference between batch sizes is real.
    noise = {"clip": a.repeat_clip, "batch_size": 4, "means": [], "vram": []}
    rc = [c for c in CLIPS if c[0] == a.repeat_clip]
    if rc and a.repeats > 1:
        label, video, start, seconds, note = rc[0]
        secs = 1.0 if a.quick else seconds
        print(f"\n=== noise band: {label} batch 4 x{a.repeats}", flush=True)
        for i in range(a.repeats):
            r = do(label, video, start, secs, 4, note,
                   os.path.join(a.out, "runs", f"_noise_{label}_{i}.json"))
            noise["means"].append(r["end_to_end_ms_per_frame"]["mean"])
            noise["vram"].append(r["gpu_memory"].get("peak_allocated_mb"))
        noise["band_pct"] = noise_band_from_repeats(noise["means"])
        noise["vram_band_pct"] = noise_band_from_repeats(noise["vram"])
    else:
        noise["band_pct"] = 0.0

    # ---- aggregate each batch size across clips, then choose
    agg = {}
    for b in a.batches:
        rs = [r for r in runs if r["batch_size"] == b]
        if not rs:
            continue
        tot_f = sum(r["frames"] for r in rs)
        def w(field, stat):
            """Frames-weighted mean of a per-clip statistic.

            A max across clips would report the worst clip's tail as if it were the
            configuration's tail, which says more about which clips were chosen than
            about the batch size. The per-clip values are kept below so the spread
            stays visible.
            """
            return round(sum(r[field][stat] * r["frames"] for r in rs) / tot_f, 4)

        agg[b] = {
            "clips": len(rs), "frames": tot_f,
            "end_to_end_ms_per_frame": {
                "mean": w("end_to_end_ms_per_frame", "mean"),
                "p95": w("end_to_end_ms_per_frame", "p95"),
                "p99": w("end_to_end_ms_per_frame", "p99"),
                "worst_clip_p95": round(max(r["end_to_end_ms_per_frame"]["p95"]
                                            for r in rs), 4),
                "per_clip_mean": {r["clip"]: r["end_to_end_ms_per_frame"]["mean"]
                                  for r in rs}},
            "pose_ms_per_frame_mean": round(
                sum((r["pose_ms_per_frame"]["mean"] or 0.0) * r["frames"]
                    for r in rs) / tot_f, 4),
            # worst case across clips: memory headroom is a worst-case question, unlike
            # latency. The per-clip values are kept so the spread stays auditable.
            "peak_allocated_mb": max(r["gpu_memory"].get("peak_allocated_mb", 0)
                                     for r in rs),
            "peak_reserved_mb": max(r["gpu_memory"].get("peak_reserved_mb", 0)
                                    for r in rs),
            "peak_allocated_mb_per_clip": {r["clip"]: r["gpu_memory"].get(
                "peak_allocated_mb") for r in rs},
            "correctness": {
                k: sum(r["correctness"][k] for r in rs)
                for k in ("poses_emitted", "keypoints_emitted", "expected_keypoints",
                          "keypoint_defects", "predicted_records_carrying_pose",
                          "recovered_records_carrying_pose")},
            "coverage": coverage(
                sum(r["coverage"]["detected_player_records"] for r in rs),
                sum(r["coverage"]["recovered_player_records"] for r in rs),
                sum(r["coverage"]["predicted_player_records"] for r in rs),
                sum(r["coverage"]["players_sent_to_pose"] for r in rs)),
        }

    base_runs = [r for r in runs if r["batch_size"] is None]
    baseline_ms = (round(sum(r["end_to_end_ms_per_frame"]["mean"] * r["frames"]
                             for r in base_runs)
                         / max(sum(r["frames"] for r in base_runs), 1), 4)
                   if base_runs else None)

    decision = select_batch(agg, noise["band_pct"])
    summary = {
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "elapsed_minutes": round((time.perf_counter() - t_start) / 60.0, 2),
        "pose_model": POSE_MODEL,
        "hardware": (torch.cuda.get_device_name(0) if torch.cuda.is_available()
                     else "cpu"),
        "torch": torch.__version__, "cuda": torch.version.cuda,
        "python": sys.version.split()[0],
        "clips": [{"label": c[0], "note": c[4]} for c in clips],
        "baseline_nopose_ms_per_frame": baseline_ms,
        "noise_band": noise,
        "by_batch": agg,
        "decision": decision,
        "per_clip_baseline": {r["clip"]: r["end_to_end_ms_per_frame"]["mean"]
                              for r in base_runs},
    }
    if baseline_ms:
        for b, v in agg.items():
            v["pose_overhead_ms_per_frame"] = round(
                v["end_to_end_ms_per_frame"]["mean"] - baseline_ms, 4)
            v["pose_overhead_pct"] = round(
                100.0 * v["pose_overhead_ms_per_frame"] / baseline_ms, 2)

    p = write_json(os.path.join(a.out, "summary.json"), summary)
    print(f"\n{'batch':>6}{'e2e ms/f':>11}{'p95':>9}{'p99':>9}{'pose ms/f':>11}"
          f"{'vram MB':>10}{'defects':>9}")
    for b in sorted(agg):
        v = agg[b]
        print(f"{b:>6}{v['end_to_end_ms_per_frame']['mean']:>11.2f}"
              f"{v['end_to_end_ms_per_frame']['p95']:>9.2f}"
              f"{v['end_to_end_ms_per_frame']['p99']:>9.2f}"
              f"{v['pose_ms_per_frame_mean']:>11.2f}{v['peak_allocated_mb']:>10.1f}"
              f"{v['correctness']['keypoint_defects']:>9}")
    print(f"\nbaseline (pose off) {baseline_ms} ms/frame")
    print(f"noise band {noise['band_pct']}%  from {noise['means']}")
    print(f"SELECTED_BATCH_SIZE = {decision['selected']}")
    print(f"summary -> {p}")


if __name__ == "__main__":
    main()
