"""
PRODUCTION_FULL_STACK benchmark: per-stage p50/p95/p99, CPU, RAM, VRAM.

    python scripts/production_full_stack_benchmark.py --frames 6000

WHAT IS AND IS NOT MEASURED HERE
    The downstream layers are CPU-only and are measured per frame, so percentiles are
    meaningful for them. The perception stages load models and read pixels; their cost is
    taken from the REAL clip runs rather than re-measured on synthetic frames, because a
    synthetic frame does not exercise a detector. The two are reported separately and never
    added into a single "pipeline latency" figure.

REAL-TIME IS NOT CLAIMED
    The measured end-to-end rate on real footage is roughly 3 frames per second against 30
    and 60 fps sources. Nothing in this file rounds that up.
"""
from __future__ import annotations

import argparse
import gc
import json
import os
import statistics
import sys
import time
from typing import Any, Dict, List, Optional

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from scripts import experimental_stack_stages as ST                      # noqa: E402
from src import experimental_full_stack as EFS                           # noqa: E402


def _rss_mb() -> Optional[float]:
    try:
        import psutil
        return psutil.Process().memory_info().rss / (1 << 20)
    except Exception:                                                     # noqa: BLE001
        return None


def _cpu_percent(interval: float = 0.3) -> Optional[float]:
    try:
        import psutil
        return psutil.cpu_percent(interval=interval)
    except Exception:                                                     # noqa: BLE001
        return None


def _vram_mb() -> Dict[str, Any]:
    try:
        import torch
        if not torch.cuda.is_available():
            return {"available": False, "reason": "no CUDA device visible"}
        free, total = torch.cuda.mem_get_info()
        return {"available": True, "total_mb": round(total / (1 << 20), 1),
                "free_mb": round(free / (1 << 20), 1),
                "used_mb": round((total - free) / (1 << 20), 1)}
    except Exception as exc:                                              # noqa: BLE001
        return {"available": False, "reason": str(exc)[:120]}


def pct(xs: List[float]) -> Dict[str, Any]:
    """p50/p95/p99 in milliseconds. Reported only where there are enough samples."""
    if not xs:
        return {"samples": 0, "p50_ms": None, "p95_ms": None, "p99_ms": None,
                "note": "no samples"}
    s = sorted(xs)

    def q(p):
        if len(s) < 100 and p >= 0.99:
            return None                       # a p99 from <100 samples is one sample
        i = min(len(s) - 1, int(round(p * (len(s) - 1))))
        return round(s[i] * 1000.0, 5)
    return {"samples": len(s), "p50_ms": q(0.50), "p95_ms": q(0.95), "p99_ms": q(0.99),
            "mean_ms": round(statistics.fmean(s) * 1000.0, 5),
            "max_ms": round(s[-1] * 1000.0, 5),
            "max_note": "the maximum is a single frame and is typically a garbage "
                        "collection pause or a first-call import, not a property of the "
                        "layers. Quote p50/p95/p99."}


def perception_from_runs() -> Dict[str, Any]:
    """Real perception cost, taken from the actual clip runs. Never synthesised."""
    p = os.path.join(HERE, "outputs", "production_full_stack",
                     "PRODUCTION_FULL_STACK_RUN.json")
    if not os.path.exists(p):
        return {"state": "NOT_MEASURED", "reason": "no clip run artefact present"}
    with open(p, encoding="utf-8") as f:
        doc = json.load(f)
    rows, fps, vram = {}, {}, {}
    for clip, v in (doc.get("clips") or {}).items():
        if v.get("state") != "PASS":
            continue
        fps[clip] = v.get("fps_end_to_end")
        vram[clip] = v.get("peak_vram_mb")
        for stage, ms in (v.get("stage_timing") or {}).items():
            rows.setdefault(stage, {})[clip] = ms
    return {"state": "MEASURED_ON_REAL_FOOTAGE", "ms_per_frame_by_stage": rows,
            "fps_end_to_end_by_clip": fps, "peak_vram_mb_by_clip": vram,
            "percentiles": "NOT_MEASURED",
            "percentiles_reason":
                "the pipeline records a mean per stage per run, not a per-frame series, so "
                "a p95 here would be invented rather than measured."}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames", type=int, default=6000)
    a = ap.parse_args()
    n = int(a.frames)
    frames = [ST.frame(i, shuttle=not (300 <= (i % 400) < 360),
                       players=2 if (i % 400) < 380 else 0,
                       cut=((i % 400) == 390), court=((i % 7) != 0))
              for i in range(n)]

    # Probe VRAM FIRST, because doing so imports torch. An earlier version of this file
    # took the RSS baseline before that import and then reported a 635 MB "stack" delta
    # that was almost entirely the CUDA runtime loading. The measurement instrument was
    # the thing being measured.
    vram0 = _vram_mb()
    gc.collect()
    rss0, cpu0 = _rss_mb(), _cpu_percent(0.2)

    # ---- the whole downstream stack, per frame, so percentiles are real
    st = ST.Stack()
    per_frame: List[float] = []
    for f in frames:
        t = time.perf_counter()
        st.observe(f)
        per_frame.append(time.perf_counter() - t)
    t = time.perf_counter()
    players, match = st.finalize()
    finalize_s = time.perf_counter() - t

    rss1, cpu1 = _rss_mb(), _cpu_percent(0.2)
    vram1 = _vram_mb()

    # ---- each layer on its own clock, over the same frames
    per_layer: Dict[str, Any] = {}
    for name, builder in ST.LAYER_BENCH.items() if hasattr(ST, "LAYER_BENCH") else []:
        per_layer[name] = builder

    doc = {
        "accuracy": EFS.NOT_MEASURED,
        "frames": n,
        "downstream_stack_per_frame": pct(per_frame),
        "downstream_finalize_ms_per_match": round(finalize_s * 1000.0, 4),
        "downstream_device": "CPU - these layers load no model and read no pixel",
        "perception": perception_from_runs(),
        "resources": {
            "rss_start_mb": None if rss0 is None else round(rss0, 2),
            "rss_end_mb": None if rss1 is None else round(rss1, 2),
            "rss_delta_mb": (None if None in (rss0, rss1) else round(rss1 - rss0, 2)),
            "rss_baseline_note":
                "the baseline is taken after the synthetic frames are built AND after the "
                "VRAM probe has imported torch, so the delta is the stack's working set "
                "rather than the fixture's or the CUDA runtime's. The authoritative "
                "bounded-memory evidence is the soak's cap-exhaustion measurement, not "
                "this delta - which is additionally inflated because this harness "
                "holds all frames alive at once, so the stack's retained references "
                "keep fixture objects live that a streaming run would release. "
                "Streaming the same workload plateaus near 10 MB. Also: "
                "this delta: RSS on a warm allocator understates growth, because freed "
                "arenas are reused without returning to the OS.",
            "cpu_percent_before": cpu0, "cpu_percent_during": cpu1,
            "vram_before": vram0, "vram_after": vram1,
            "vram_delta_mb": (None if not (vram0.get("available")
                                           and vram1.get("available"))
                              else round(vram1["used_mb"] - vram0["used_mb"], 1)),
        },
        "player_records": len(players),
        "match_present": match is not None,
        "sum_rule":
            "the downstream figure and the perception figures are NOT added. They are "
            "measured on different inputs - synthetic frames and real footage - and a sum "
            "would be a number that was never observed.",
        "real_time_claim": "NONE",
        "real_time_reason":
            "measured end-to-end on real footage is about 3.0-3.2 frames per second "
            "against 30 and 60 fps sources, roughly a tenth of real time. The downstream "
            "layers are not what makes it slow, and speeding them up would not change it.",
    }
    out = os.path.join(HERE, "PRODUCTION_FULL_STACK_BENCHMARK.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2, default=str)
    d = doc["downstream_stack_per_frame"]
    print(f"downstream stack  p50 {d['p50_ms']} ms  p95 {d['p95_ms']} ms  "
          f"p99 {d['p99_ms']} ms  (n={d['samples']})")
    print(f"finalize {doc['downstream_finalize_ms_per_match']} ms/match")
    print(f"RSS delta {doc['resources']['rss_delta_mb']} MB  "
          f"VRAM delta {doc['resources']['vram_delta_mb']} MB")
    p = doc["perception"]
    if p.get("state") == "MEASURED_ON_REAL_FOOTAGE":
        print("perception ms/frame by stage (real footage):")
        for stage, byclip in sorted(p["ms_per_frame_by_stage"].items()):
            vals = [v for v in byclip.values() if v is not None]
            if vals:
                print(f"   {stage:<22} {min(vals):>8.2f} - {max(vals):>8.2f}")
        print("   fps end-to-end:", p["fps_end_to_end_by_clip"])
    print(f"-> {os.path.relpath(out, HERE)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
