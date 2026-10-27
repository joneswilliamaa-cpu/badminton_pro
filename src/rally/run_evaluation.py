"""
Evaluate the calibrated rally segmenter on held-out videos (Phase 14).

WHAT IS HELD OUT FROM WHAT
    The policy was fitted on TRAIN videos by `src.rally.calibrate`. This script reads
    `val`, `test` and `unseen_video_test` and never refits anything. `train` is evaluated
    too, and labelled as such, so the fit/generalise gap is visible rather than implied.

WHAT IS REFUSED
    ShuttleSet22. Its 4,944 rally boundaries are derived from the first and last stroke
    frame - the converter documents them as "a narrower span than the rally" - so
    `evaluate_video` raises rather than scoring against them. Only BFMD (1,058) and S2 (207)
    publish source-stated boundaries, and only BFMD has the per-frame shuttle evidence the
    segmenter reads.

PER-VIDEO FIRST
    Rallies inside one video share a camera, a venue and two players. Every metric is
    reported per video, and the pooled figure is published beside the spread.
"""
from __future__ import annotations

import argparse
import datetime
import io
import json
import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.rally import BOUNDARY_GROUND_TRUTH                            # noqa: E402
from src.rally import evaluate as EV                                   # noqa: E402
from src.rally import rally_corpus_loader as RC                        # noqa: E402
from src.rally import segmenter as SEG                                 # noqa: E402
from src.rally.calibrate import (IOU_THRESHOLD, OUT_DIR,               # noqa: E402
                                 TOLERANCE_FRAMES, load_policy)

RUNNER_VERSION = "rally_evaluation_runner/1"
PARTITIONS = ("train", "val", "test", "unseen_video_test")


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def evaluate_partition(partition: str, policy: Dict[str, Any], dataset: str = "BFMD",
                       fps: float = 30.0, iou: float = IOU_THRESHOLD,
                       tol: int = TOLERANCE_FRAMES,
                       verbose: bool = True) -> Dict[str, Any]:
    videos = RC.videos_for(partition, dataset)
    per_video: List[dict] = []
    skipped: List[dict] = []
    for v in videos:
        try:
            out = SEG.segment_from_annotations(v, dataset, policy, fps)
        except SEG.RallySegmentationError as exc:
            skipped.append({"video_id": v, "reason": str(exc)})
            continue
        gt = [r for r in SEG.ground_truth_records(v, dataset, fps)
              if r.get("boundary_source") == BOUNDARY_GROUND_TRUTH]
        if not gt:
            skipped.append({"video_id": v,
                            "reason": "no ground-truth rally intervals for this video"})
            continue
        m = EV.evaluate_video(gt, out["rallies"], v, iou, tol, fps)
        m["stats"] = {k: out["stats"][k] for k in
                      ("rallies_completed", "contacts_seen", "contacts_outside_rally",
                       "end_candidate_entries", "recoveries", "out_of_order_frames",
                       "duplicate_frames")}
        per_video.append(m)
        if verbose:
            print(f"  [{partition:17s}] {v[:46]:46s} "
                  f"gt={m['annotated_rallies']:4d} pred={m['predicted_rallies']:4d} "
                  f"F1={m['rally_f1']:.4f} IoU={m['temporal_iou_mean']:.4f} "
                  f"start={m['start_frame_error']['mean_abs_frames']:.1f}f "
                  f"end={m['end_frame_error']['mean_abs_frames']:.1f}f",
                  file=sys.stderr, flush=True)
    return {"partition": partition, "videos": len(per_video), "per_video": per_video,
            "skipped": skipped, "aggregate": EV.aggregate(per_video)}


def run(dataset: str = "BFMD", fps: float = 30.0, out_dir: str = OUT_DIR,
        partitions: Sequence[str] = PARTITIONS, verbose: bool = True) -> Dict[str, Any]:
    policy = load_policy(dataset, out_dir)
    results = {p: evaluate_partition(p, policy, dataset, fps, verbose=verbose)
               for p in partitions}
    held_out = [m for p in partitions if p != "train"
                for m in results[p]["per_video"]]
    report = {
        "runner_version": RUNNER_VERSION,
        "evaluated_at": _now(),
        "dataset": dataset,
        "fps": fps,
        "policy": policy,
        "policy_provenance": ("calibrated on TRAIN videos only by src.rally.calibrate; "
                              "not refitted here"),
        "evaluation_constants": {"iou_threshold": IOU_THRESHOLD,
                                 "tolerance_frames": TOLERANCE_FRAMES},
        "truth_boundary_source": BOUNDARY_GROUND_TRUTH,
        "excluded_from_evaluation": {
            "ShuttleSet22": ("4,944 rally boundaries are DERIVED from first/last stroke "
                             "frame, which the converter documents as narrower than the "
                             "rally. evaluate_video raises rather than scoring them."),
            "S2": ("207 source-stated boundaries exist, but S2 ships no video and no "
                   "per-frame shuttle track, so the segmenter has no evidence to run on."),
        },
        "partitions": results,
        "held_out_aggregate": EV.aggregate(held_out),
        "validation_status": "NOT_VALIDATED",
    }
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"{dataset}_rally_evaluation.json")
    with io.open(path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1, ensure_ascii=False)
    report["report_file"] = os.path.relpath(path, ROOT).replace("\\", "/")
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dataset", default="BFMD")
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--out-dir", default=OUT_DIR)
    a = ap.parse_args(argv)
    rep = run(a.dataset, a.fps, a.out_dir)
    sys.stdout.reconfigure(encoding="utf-8")
    slim = {
        "policy": rep["policy"],
        "constants": rep["evaluation_constants"],
        "per_partition": {
            p: {
                "videos": rep["partitions"][p]["videos"],
                "annotated": rep["partitions"][p]["aggregate"].get("annotated_rallies"),
                "predicted": rep["partitions"][p]["aggregate"].get("predicted_rallies"),
                "pooled_f1": rep["partitions"][p]["aggregate"].get("pooled_rally_f1"),
                "f1_per_video": rep["partitions"][p]["aggregate"].get("rally_f1_per_video"),
                "iou_per_video": rep["partitions"][p]["aggregate"].get(
                    "temporal_iou_mean_per_video"),
                "start_err": rep["partitions"][p]["aggregate"].get(
                    "start_frame_error_mean_abs_frames_per_video"),
                "end_err": rep["partitions"][p]["aggregate"].get(
                    "end_frame_error_mean_abs_frames_per_video"),
            } for p in rep["partitions"]},
        "held_out_aggregate": {
            k: rep["held_out_aggregate"].get(k) for k in
            ("videos", "annotated_rallies", "predicted_rallies", "pooled_rally_f1",
             "pooled_rally_precision", "pooled_rally_recall", "rally_f1_per_video",
             "temporal_iou_mean_per_video",
             "start_frame_error_mean_abs_frames_per_video",
             "end_frame_error_mean_abs_frames_per_video")},
        "report_file": rep["report_file"],
    }
    print(json.dumps(slim, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
