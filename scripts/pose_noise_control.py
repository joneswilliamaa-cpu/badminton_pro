"""
How much of the batch-to-batch end-to-end difference is actually attributable to pose?

WHY THIS EXISTS
    The sweep produced a contradiction: on the edwin clip the POSE STAGE was 2.8 ms
    slower at batch 1 than at batch 4, while END-TO-END was 4.4 ms *faster* at batch 1.
    Batch size cannot change the other ~297 ms of the pipeline, so a swing that large in
    the opposite direction has to be run-to-run variation.

    The sweep's noise band was estimated from three repeats run back-to-back, which
    measures the best case - same thermal state, same warm caches - not the conditions
    under which the batch sizes were actually compared (spread over ~40 minutes).

    So this measures the control directly: the SAME configuration, repeated and
    ALTERNATED, in fresh processes. The baseline arm has no pose at all, so every bit of
    its spread is base-pipeline noise. That bounds how large a difference between two
    pose configurations has to be before it means anything.

    python scripts/pose_noise_control.py --repeats 5

Alternation matters. Running five baselines and then five batch-4s would confound the
comparison with anything that drifts over time (thermal throttling, background load);
interleaving them cancels a linear drift.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.benchmarks.benchmark_pose import CLIPS, write_json      # noqa: E402

BENCH = os.path.join(HERE, "scripts", "benchmark_pose_pipeline.py")
OUT = os.path.join(HERE, "outputs", "pose_benchmark", "noise_control.json")


def one(clip, batch, seconds, warmup, path):
    cmd = [sys.executable, BENCH, "--single", clip,
           "--single-batch", ("none" if batch is None else str(batch)),
           "--single-seconds", str(seconds), "--warmup-seconds", str(warmup),
           "--single-out", path]
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    r = subprocess.run(cmd, env=env, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise SystemExit(f"{clip}/{batch} failed:\n{(r.stderr or '')[-2500:]}")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def spread(v):
    v = np.asarray(v, float)
    m = float(v.mean())
    return {"n": int(v.size), "mean": round(m, 3),
            "min": round(float(v.min()), 3), "max": round(float(v.max()), 3),
            "range_ms": round(float(v.max() - v.min()), 3),
            # the pose arm of the baseline is all zeros; a percentage of zero is not a
            # number and must not be reported as one
            "range_pct": (round(float(100.0 * (v.max() - v.min()) / m), 3)
                          if abs(m) > 1e-9 else None),
            "sd_ms": round(float(v.std(ddof=1)), 3) if v.size > 1 else 0.0}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clip", default="edwin_720p")
    ap.add_argument("--repeats", type=int, default=5)
    ap.add_argument("--arms", nargs="*", default=["none", "1", "4"])
    ap.add_argument("--warmup-seconds", type=float, default=1.0)
    ap.add_argument("--seconds", type=float, default=None,
                    help="override the clip's default window, e.g. to reach frames "
                         "with more players than the default window contains")
    ap.add_argument("--out", default=OUT)
    a = ap.parse_args()

    label, _v, _s, seconds, note = [c for c in CLIPS if c[0] == a.clip][0]
    seconds = a.seconds if a.seconds is not None else seconds
    d = os.path.join(HERE, "outputs", "pose_benchmark", "noise_runs")
    os.makedirs(d, exist_ok=True)

    e2e = {arm: [] for arm in a.arms}
    pose = {arm: [] for arm in a.arms}
    print(f"{label}: {a.repeats} repeats x arms {a.arms}, alternating", flush=True)
    for i in range(a.repeats):
        for arm in a.arms:                       # alternate, do not block
            b = None if arm == "none" else int(arm)
            r = one(label, b, seconds, a.warmup_seconds,
                    os.path.join(d, f"{label}_{arm}_{i}.json"))
            e2e[arm].append(r["end_to_end_ms_per_frame"]["mean"])
            pose[arm].append(r["pose_ms_per_frame"]["mean"] or 0.0)
            print(f"  rep {i} arm {arm:>4}: e2e {e2e[arm][-1]:7.2f} ms  "
                  f"pose {pose[arm][-1]:6.2f} ms", flush=True)

    res = {"clip": label, "clip_note": note, "repeats": a.repeats,
           "seconds_per_run": seconds,
           "end_to_end": {arm: spread(v) for arm, v in e2e.items()},
           "pose_stage": {arm: spread(v) for arm, v in pose.items()},
           "raw": {"end_to_end": e2e, "pose_stage": pose}}

    base = res["end_to_end"].get("none")
    if base:
        res["base_pipeline_noise_ms"] = base["range_ms"]
        res["base_pipeline_noise_pct"] = base["range_pct"]
        res["interpretation"] = (
            f"the pose-free pipeline alone varies by {base['range_ms']:.2f} ms/frame "
            f"({base['range_pct']:.2f}%) across identical repeats. Any end-to-end "
            f"difference between two pose configurations smaller than this is not "
            f"evidence about pose.")
    for arm in a.arms:
        if arm != "none" and base:
            delta = res["end_to_end"][arm]["mean"] - base["mean"]
            res.setdefault("pose_overhead_ms", {})[arm] = round(delta, 3)

    write_json(a.out, res)
    print(f"\n{'arm':>6}{'e2e mean':>11}{'range':>9}{'sd':>8}{'pose mean':>11}"
          f"{'pose range':>12}")
    for arm in a.arms:
        E, P = res["end_to_end"][arm], res["pose_stage"][arm]
        print(f"{arm:>6}{E['mean']:>11.2f}{E['range_ms']:>9.2f}{E['sd_ms']:>8.2f}"
              f"{P['mean']:>11.2f}{P['range_ms']:>12.2f}")
    if base:
        print(f"\n{res['interpretation']}")
        print(f"pose overhead vs baseline: {res.get('pose_overhead_ms')}")
    print(f"-> {a.out}")


if __name__ == "__main__":
    main()
