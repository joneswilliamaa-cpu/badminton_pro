"""
Doubles stroke layer cost (`doubles_stroke_benchmark/1`) on SYNTHETIC four-player rallies.

There is no doubles stroke model, so the cost measured is the layer itself: the shared per-video
evidence (court plan per camera shot, timeline, trajectory) and, per hit, the four-player
evidence window and hitter attribution. No GPU is used. Numbers say nothing about accuracy.

    python scripts/doubles_stroke_benchmark.py            print
    python scripts/doubles_stroke_benchmark.py --write    also outputs/stroke_classification/doubles/benchmark.json
"""
from __future__ import annotations

import datetime
import json
import os
import platform
import statistics
import sys
import time
import tracemalloc

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

import test_doubles_stroke_classification as T                         # noqa: E402
from src.stroke_doubles import pipeline as P                            # noqa: E402

OUT = os.path.join(ROOT, "outputs", "stroke_classification", "doubles", "benchmark.json")


def measure(n_frames: int, every: int = 90):
    frames = [T._rec(f, [T._player(t, T.BOXES[t]) for t in T.BOXES], shuttle=(510.0, 465.0))
              for f in range(n_frames)]
    contacts = [T.hit(c, eid=str(c)) for c in range(60, n_frames - 60, every)]
    pipe = T.on()
    tracemalloc.start()
    t0 = time.perf_counter()
    ctx = pipe.build_context(frames, T.DOUBLES)
    t_ctx = time.perf_counter() - t0
    hits = pipe.detect_candidate_hit(contacts, ctx.video_id)["hits"]
    per = []
    for h in hits:
        t = time.perf_counter()
        pipe.predict_event(h, ctx, T.DOUBLES)
        per.append((time.perf_counter() - t) * 1000)
    total = time.perf_counter() - t0
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    per.sort()
    return {"frames": n_frames, "players": 4, "events": len(hits),
            "context_build_ms": round(t_ctx * 1000, 1),
            "context_ms_per_frame": round(t_ctx * 1000 / n_frames, 3),
            "per_event_median_ms": round(statistics.median(per), 3),
            "per_event_p90_ms": round(per[int(0.9 * (len(per) - 1))], 3),
            "total_s": round(total, 3),
            "python_heap_peak_mb": round(peak / 2 ** 20, 2)}


def measure_buffers(n_frames: int, max_frames: int = 90):
    """The live path: FourPlayerBuffers fed frame by frame. Its memory should not grow with
    the video once every buffer is full."""
    from src.stroke_doubles import buffers as B
    buf = B.FourPlayerBuffers(max_frames=max_frames)
    tracemalloc.start()
    t0 = time.perf_counter()
    for f in range(n_frames):
        buf.push(T._rec(f, [T._player(t, T.BOXES[t]) for t in T.BOXES], shuttle=(510.0, 465.0)))
    secs = time.perf_counter() - t0
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    t1 = time.perf_counter()
    buf.sequence(3, n_frames - 30, n_frames)
    return {"frames": n_frames, "players": 4, "max_frames_per_player": max_frames,
            "push_ms_per_frame": round(secs * 1000 / n_frames, 4),
            "sequence_ms": round((time.perf_counter() - t1) * 1000, 3),
            "python_heap_peak_mb": round(peak / 2 ** 20, 2)}


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    doc = {"version": "doubles_stroke_benchmark/2",
           "measured_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
           "what": "the doubles layer on synthetic four-player rallies: evidence + attribution; "
                   "no stroke model exists for doubles, so no model cost is included",
           "environment": {"python": platform.python_version()},
           "runs": [measure(900), measure(2700), measure(9000)],
           "live_buffers": [measure_buffers(900), measure_buffers(9000)],
           "gpu": "not used"}
    if "--write" in argv:
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(doc, fh, indent=1)
    print(json.dumps(doc, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
