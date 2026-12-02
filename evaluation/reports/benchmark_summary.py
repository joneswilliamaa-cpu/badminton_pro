"""
Rebuild the aggregate result files from the append-only history.

    python -X utf8 evaluation/reports/benchmark_summary.py

Writes evaluation/results/{model,tracking,pipeline,coach,performance}_benchmarks.json and
evaluation_manifest.json. Each aggregate lists, per benchmark key, the LATEST record that is not
superseded (evaluation/results/superseded.json names records that must not be used, with the
reason), and every entry carries its benchmark_id, dataset_id, model hash and config hash so it
can be traced to the full record in history/. Nothing in history/ is modified.
"""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from evaluation import core as C                                         # noqa: E402

GROUPS = {
    "model_benchmarks.json": ("pose_estimation", "person_detection", "racket_detection",
                              "shuttle_detection", "court_keypoints", "court_geometry_invariant",
                              "contact_detection", "stroke_classification", "rally_segmentation",
                              "scoreboard_ocr", "movement_analytics"),
    "tracking_benchmarks.json": ("player_tracking",),
    "pipeline_benchmarks.json": ("pipeline_end_to_end", "dashboard_views"),
    "coach_benchmarks.json": ("ai_coach",),
    "performance_benchmarks.json": ("pipeline_performance",),
}


def _link(r):
    return {"benchmark_id": r["benchmark_id"], "benchmark": r["benchmark"],
            "scenario": (r.get("config") or {}).get("scenario") if isinstance(r.get("config"), dict)
            else None,
            "timestamp_utc": r["timestamp_utc"], "result": r["result"],
            "data_kind": r["data_kind"], "dataset_id": r["dataset_id"],
            "dataset_provenance": r["dataset_provenance"], "model_id": r["model_id"],
            "model_sha256": r["model_sha256"], "config_hash": r["config_hash"],
            "git_commit": (r.get("git") or {}).get("commit"),
            "acceptance_verdict": (r.get("acceptance") or {}).get("verdict"),
            "history_file": "evaluation/results/history/%s.json" % r["benchmark_id"]}


def main() -> int:
    hist = C.load_history()
    sup_path = os.path.join(C.RESULTS, "superseded.json")
    superseded = {}
    if os.path.isfile(sup_path):
        superseded = {s["benchmark_id"]: s["reason"]
                      for s in json.load(open(sup_path, encoding="utf-8"))["superseded"]}
    usable = [r for r in hist if r["benchmark_id"] not in superseded]
    latest = C.latest_by_benchmark(usable)
    for fname, names in GROUPS.items():
        rows = []
        for key, r in sorted(latest.items()):
            if r["benchmark"] in names:
                rows.append(dict(_link(r), metrics=r["metrics"], limitations=r["limitations"],
                                 environment=r["environment"], resolution=r["resolution"],
                                 frame_count=r["frame_count"],
                                 processing_seconds=r["processing_seconds"],
                                 failure_count=r["failure_count"], acceptance=r["acceptance"]))
        doc = {"schema": "benchmark_aggregate/1", "generated_utc": C._dt.datetime.now(
            C._dt.timezone.utc).isoformat(timespec="seconds"),
               "source": "evaluation/results/history (latest non-superseded record per key)",
               "records": rows}
        with open(os.path.join(C.RESULTS, fname), "w", encoding="utf-8", newline="\n") as f:
            json.dump(doc, f, indent=1, default=C._json_default)
    manifest = {
        "schema": "evaluation_manifest/1",
        "generated_utc": C._dt.datetime.now(C._dt.timezone.utc).isoformat(timespec="seconds"),
        "history_records": len(hist), "superseded_records": len(superseded),
        "current": [_link(r) for _k, r in sorted(latest.items())],
        "superseded": [{"benchmark_id": k, "reason": v} for k, v in sorted(superseded.items())],
        "datasets": json.load(open(os.path.join(ROOT, "evaluation", "datasets",
                                                "evaluation_manifest.json"), encoding="utf-8")),
    }
    with open(os.path.join(C.RESULTS, "evaluation_manifest.json"), "w", encoding="utf-8",
              newline="\n") as f:
        json.dump(manifest, f, indent=1, default=C._json_default)
    print("history %d, superseded %d, current keys %d" % (len(hist), len(superseded), len(latest)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
