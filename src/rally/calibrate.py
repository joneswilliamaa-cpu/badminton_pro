"""
Calibrate the rally temporal thresholds against annotated boundaries.

WHY THIS EXISTS
    The five parameters in the existing rally layer ship `null`, and the config gate refuses
    to run with a null because "no rally ground truth exists to calibrate a start threshold
    or an end gap against". That premise was wrong - 1,265 source-stated rally intervals
    exist - and this module is what turns them into fitted values.

    A fitted value is only honest if it is fitted on data the evaluation does not use.
    `calibrate` reads TRAIN videos only. The partition comes from
    `badminton_dataset/unified/splits/`, the same video-level split the stroke work uses.
    Running it against val, test or the unseen video RAISES.

WHAT IS BEING FITTED
    shuttle_gap_seconds     how long the shuttle may be absent before the rally is quiet
    contact_gap_seconds     how long without a contact before the rally is quiet
    end_confirm_seconds     how long both must stay quiet before the rally is complete
    start_backdate_seconds  how far before the opening contact the rally is taken to start
    minimum_duration_seconds  the shortest interval that is still reported as a rally

    Objective: mean per-video rally F1 at a DECLARED IoU threshold, with the mean absolute
    boundary error as the tie-break. F1 rather than IoU alone because a segmenter that
    merges two rallies into one long interval can score respectable IoU while producing half
    as many rallies as occurred.

SEARCH, NOT OPTIMISATION
    A coordinate sweep over declared candidate grids. It is not gradient descent and it is
    not a black box: every value tried is recorded, so the reported optimum can be checked
    against its neighbours and a flat optimum is visible as flat.
"""
from __future__ import annotations

import argparse
import collections
import copy
import datetime
import io
import itertools
import json
import os
import statistics
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.rally import BOUNDARY_GROUND_TRUTH                            # noqa: E402
from src.rally import evaluate as EV                                   # noqa: E402
from src.rally import rally_corpus_loader as RC                        # noqa: E402
from src.rally import segmenter as SEG                                 # noqa: E402
from src.rally import state_machine as SM                              # noqa: E402

CALIBRATOR_VERSION = "rally_calibrator/1"
OUT_DIR = os.path.join(ROOT, "outputs", "rally")

# DECLARED search grids. Chosen to bracket plausible badminton timing - a rally's dead time
# between points is a second or more, and a mid-rally shuttle dropout is a few frames - not
# fitted to an outcome before the search began.
GRIDS = {
    "shuttle_gap_seconds": [0.3, 0.5, 0.7, 1.0, 1.3, 1.6, 2.0],
    "contact_gap_seconds": [0.8, 1.2, 1.6, 2.0, 2.5, 3.0],
    "end_confirm_seconds": [0.0, 0.2, 0.4, 0.7, 1.0],
    "start_backdate_seconds": [0.0, 0.3, 0.5, 0.8, 1.2],
    "minimum_duration_seconds": [0.3, 0.5, 0.8],
}

SEED_POLICY = {
    "shuttle_gap_seconds": 1.0,
    "contact_gap_seconds": 1.6,
    "end_confirm_seconds": 0.4,
    "start_backdate_seconds": 0.5,
    "minimum_duration_seconds": 0.5,
    "minimum_contacts": 1,
    "end_on_camera_cut": True,
}

# The evaluation constants are DECLARED BEFORE the search and are not tuned by it. Fitting
# the tolerance alongside the thresholds would let the search choose the ruler it is
# measured with.
IOU_THRESHOLD = 0.5
TOLERANCE_FRAMES = 15          # half a second at 30 fps


class CalibrationError(RuntimeError):
    """Calibration could not run as specified."""


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


class _Cache:
    """
    Evidence and ground truth per video, loaded once.

    The sweep evaluates hundreds of policies; re-reading the shuttle track each time would
    dominate the runtime and change nothing.
    """

    def __init__(self, videos: Sequence[str], dataset: str, fps: float):
        self.fps = fps
        self.streams: Dict[str, list] = {}
        self.truth: Dict[str, list] = {}
        self.meta: Dict[str, dict] = {}
        for v in videos:
            stream, meta = SEG.evidence_from_annotations(v, dataset, fps)
            gt = [r for r in SEG.ground_truth_records(v, dataset, fps)
                  if r.get("boundary_source") == BOUNDARY_GROUND_TRUTH]
            if not gt:
                raise CalibrationError(
                    f"{v!r} has no ground-truth rally intervals; it cannot calibrate "
                    f"anything and a derived boundary is not a substitute")
            self.streams[v] = stream
            self.truth[v] = gt
            self.meta[v] = meta


def score_policy(policy: Dict[str, Any], cache: _Cache,
                 iou_threshold: float = IOU_THRESHOLD,
                 tolerance_frames: int = TOLERANCE_FRAMES) -> Dict[str, Any]:
    """Mean per-video rally F1 for one policy, with the boundary error beside it."""
    per_video = []
    for v, stream in cache.streams.items():
        out = SEG.segment(stream, v, policy, cache.fps)
        m = EV.evaluate_video(cache.truth[v], out["rallies"], v, iou_threshold,
                             tolerance_frames, cache.fps)
        per_video.append(m)
    f1s = [m["rally_f1"] for m in per_video if m["rally_f1"] is not None]
    ious = [m["temporal_iou_mean"] for m in per_video
            if m["temporal_iou_mean"] is not None]
    errs = []
    for m in per_video:
        for k in ("start_frame_error", "end_frame_error"):
            if m[k]["mean_abs_frames"] is not None:
                errs.append(m[k]["mean_abs_frames"])
    return {
        "policy": {k: policy.get(k) for k in GRIDS},
        "mean_rally_f1": round(sum(f1s) / len(f1s), 6) if f1s else 0.0,
        "min_rally_f1": round(min(f1s), 6) if f1s else 0.0,
        "mean_temporal_iou": round(sum(ious) / len(ious), 6) if ious else 0.0,
        "mean_abs_boundary_error_frames": round(sum(errs) / len(errs), 3) if errs else None,
        "videos": len(per_video),
        "predicted_rallies": sum(m["predicted_rallies"] for m in per_video),
        "annotated_rallies": sum(m["annotated_rallies"] for m in per_video),
    }


def _better(a: Dict[str, Any], b: Optional[Dict[str, Any]]) -> bool:
    """F1 first; mean absolute boundary error breaks a tie. Deterministic."""
    if b is None:
        return True
    if a["mean_rally_f1"] != b["mean_rally_f1"]:
        return a["mean_rally_f1"] > b["mean_rally_f1"]
    ae = a["mean_abs_boundary_error_frames"]
    be = b["mean_abs_boundary_error_frames"]
    if ae is None or be is None:
        return ae is not None
    return ae < be


def calibrate(dataset: str = "BFMD", partition: str = "train", fps: float = 30.0,
              rounds: int = 2, out_dir: str = OUT_DIR,
              verbose: bool = True) -> Dict[str, Any]:
    """
    Coordinate sweep over `GRIDS`, on TRAIN videos only.

    Refuses any partition other than train: a threshold fitted on the data it is then
    measured on is not a measurement.
    """
    if partition != "train":
        raise CalibrationError(
            f"calibration partition is {partition!r}. Thresholds are fitted on TRAIN only; "
            f"fitting on {partition!r} would contaminate the evaluation that reads it.")
    videos = RC.videos_for(partition, dataset)
    if not videos:
        raise CalibrationError(f"no {dataset} videos in partition {partition!r}")
    if verbose:
        print(f"  loading evidence for {len(videos)} {partition} videos ...",
              file=sys.stderr, flush=True)
    cache = _Cache(videos, dataset, fps)

    policy = dict(SEED_POLICY)
    history: List[Dict[str, Any]] = []
    best = score_policy(policy, cache)
    best["stage"] = "seed"
    history.append(best)
    if verbose:
        print(f"  seed  F1={best['mean_rally_f1']:.4f} "
              f"IoU={best['mean_temporal_iou']:.4f} "
              f"err={best['mean_abs_boundary_error_frames']}", file=sys.stderr)

    for r in range(int(rounds)):
        improved = False
        for key, values in GRIDS.items():
            local_best = None
            for v in values:
                trial = dict(policy)
                trial[key] = v
                s = score_policy(trial, cache)
                s["stage"] = f"round{r + 1}:{key}={v}"
                history.append(s)
                if _better(s, local_best):
                    local_best = s
                    local_best["_value"] = v
            if local_best is not None and _better(local_best, best):
                policy[key] = local_best["_value"]
                best = local_best
                improved = True
                if verbose:
                    print(f"  r{r + 1} {key:26s} -> {local_best['_value']:<5} "
                          f"F1={best['mean_rally_f1']:.4f} "
                          f"IoU={best['mean_temporal_iou']:.4f} "
                          f"err={best['mean_abs_boundary_error_frames']}",
                          file=sys.stderr, flush=True)
        if not improved:
            if verbose:
                print(f"  round {r + 1} produced no improvement; stopping",
                      file=sys.stderr)
            break

    final = {k: policy[k] for k in policy}
    per_video = []
    for v, stream in cache.streams.items():
        out = SEG.segment(stream, v, final, fps)
        per_video.append(EV.evaluate_video(cache.truth[v], out["rallies"], v,
                                           IOU_THRESHOLD, TOLERANCE_FRAMES, fps))

    report = {
        "calibrator_version": CALIBRATOR_VERSION,
        "calibrated_at": _now(),
        "dataset": dataset,
        "partition_fitted_on": partition,
        "videos_fitted_on": sorted(videos),
        "video_count": len(videos),
        "fps": fps,
        "evaluation_constants_declared_before_search": {
            "iou_threshold": IOU_THRESHOLD,
            "tolerance_frames": TOLERANCE_FRAMES,
            "why": ("fitting the ruler alongside the thresholds would let the search choose "
                    "how it is measured"),
        },
        "search": {
            "method": "coordinate sweep over declared grids",
            "grids": GRIDS,
            "seed_policy": SEED_POLICY,
            "rounds_requested": rounds,
            "evaluations": len(history),
            "objective": "mean per-video rally F1, mean absolute boundary error as "
                         "tie-break",
        },
        "calibrated_policy": final,
        "train_score": {k: best[k] for k in
                        ("mean_rally_f1", "min_rally_f1", "mean_temporal_iou",
                         "mean_abs_boundary_error_frames", "predicted_rallies",
                         "annotated_rallies")},
        "train_per_video": [
            {"video_id": m["video_id"], "annotated": m["annotated_rallies"],
             "predicted": m["predicted_rallies"], "rally_f1": m["rally_f1"],
             "temporal_iou_mean": m["temporal_iou_mean"],
             "start_mean_abs_frames": m["start_frame_error"]["mean_abs_frames"],
             "end_mean_abs_frames": m["end_frame_error"]["mean_abs_frames"]}
            for m in per_video],
        "history": history,
        "provenance": ("every threshold is CALIBRATED against source-stated rally "
                       "boundaries on TRAIN videos. None is a default and none was chosen "
                       "by looking at val, test or the unseen video."),
    }
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"{dataset}_rally_policy.json")
    with io.open(path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1, ensure_ascii=False)
    report["policy_file"] = os.path.relpath(path, ROOT).replace("\\", "/")
    return report


def load_policy(dataset: str = "BFMD", out_dir: str = OUT_DIR) -> Dict[str, Any]:
    """
    The calibrated policy. Raises if none exists rather than falling back to a default.

    A default here would put uncalibrated bounds back into the segmenter, which is exactly
    what the original gate existed to prevent.
    """
    path = os.path.join(out_dir, f"{dataset}_rally_policy.json")
    if not os.path.exists(path):
        raise CalibrationError(
            f"no calibrated rally policy at {path}. Run:\n"
            f"  python -m src.rally.calibrate --dataset {dataset}\n"
            f"A default is not supplied: an uncalibrated gap would decide where a rally "
            f"ends.")
    with io.open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    return doc["calibrated_policy"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dataset", default="BFMD")
    ap.add_argument("--partition", default="train")
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--rounds", type=int, default=2)
    ap.add_argument("--out-dir", default=OUT_DIR)
    a = ap.parse_args(argv)
    rep = calibrate(a.dataset, a.partition, a.fps, a.rounds, a.out_dir)
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps({
        "calibrated_policy": rep["calibrated_policy"],
        "train_score": rep["train_score"],
        "videos_fitted_on": rep["video_count"],
        "evaluations": rep["search"]["evaluations"],
        "train_per_video": rep["train_per_video"],
        "policy_file": rep["policy_file"],
    }, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
