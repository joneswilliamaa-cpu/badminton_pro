"""
Run component benchmarks and append their records to evaluation/results/history/.

    python -X utf8 evaluation/runners/run_model_benchmarks.py --only pose_estimation,court_keypoints
    python -X utf8 evaluation/runners/run_model_benchmarks.py --all

Each benchmark module exposes run(cfg) -> records. Records are validated against
evaluation/schemas/benchmark_result.schema.json and written with exclusive create, so earlier
results are never overwritten. Afterwards run evaluation/reports/benchmark_summary.py to rebuild
the aggregate JSON files from the full history.
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import sys
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
os.chdir(ROOT)

import yaml                                                              # noqa: E402

from evaluation import core as C                                         # noqa: E402

ALL = ["pose_estimation", "court_keypoints", "player_tracking", "detector_coverage",
       "contact_detection", "stroke_classification", "rally_segmentation", "scoreboard_ocr",
       "movement_analytics", "ai_coach", "dashboard_views"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--all", action="store_true")
    a = ap.parse_args(argv)
    names = ALL if a.all else [n for n in a.only.split(",") if n]
    if not names:
        ap.error("name benchmarks with --only or use --all")
    with open(os.path.join(ROOT, "evaluation", "config", "benchmark_config.yaml"),
              encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    failures = 0
    for n in names:
        mod = importlib.import_module("evaluation.benchmarks." + n)
        print("== %s" % n, flush=True)
        try:
            recs = mod.run(cfg)
        except Exception:                                                  # noqa: BLE001
            failures += 1
            print("BENCHMARK ERROR %s\n%s" % (n, traceback.format_exc()), flush=True)
            continue
        for r in recs:
            p = C.save_record(r)
            print("  %-34s %-32s -> %s" % (r["benchmark"], r["result"],
                                          os.path.relpath(p, ROOT)), flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
