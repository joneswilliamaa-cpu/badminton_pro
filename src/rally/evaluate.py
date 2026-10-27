"""
Rally boundary metrics (Phase 14).

WHAT IS COMPARED, AND WHAT IS REFUSED
    Predicted intervals against ANNOTATED intervals. A derived boundary - ShuttleSet22's
    first/last stroke frame - is NOT scored as ground truth, and `evaluate_video` raises if
    asked to. The converter itself records that a derived span is "narrower than the rally",
    so scoring against it would measure the derivation.

THE MATCHING TOLERANCE IS AN EXPLICIT ARGUMENT
    Whether a predicted start 12 frames from the true start counts as correct is the single
    most outcome-determining parameter in rally evaluation. It has no default here, exactly
    as `src/eval/rally_corpus.match_boundaries` refuses one, and it is recorded in every
    result so a number can never be read without the tolerance that produced it.

RALLY-LEVEL PRECISION / RECALL / F1 USE IoU, NOT BOUNDARY PROXIMITY
    Two boundaries can both be close while the intervals they bound overlap barely at all.
    A predicted rally counts as a true positive when its temporal IoU with an unclaimed
    annotated rally is at least `iou_threshold`, matched one-to-one greedily by best IoU.
    Boundary-time precision/recall are reported separately because they answer a different
    question - how well the edges are placed, given a match.

EVERY NUMBER IS PER VIDEO FIRST
    Rallies inside one video share a camera, a venue and two players. Pooling them across
    videos and reporting one figure understates the variance by roughly the square root of
    the rallies per video. Per-video results are the primary output; the pooled figure is
    reported beside them with the spread.
"""
from __future__ import annotations

import collections
import math
import statistics
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.rally import BOUNDARY_DERIVED, BOUNDARY_GROUND_TRUTH

EVALUATOR_VERSION = "rally_boundary_evaluator/1"
NOT_MEASURED = "NOT_MEASURED"


class RallyEvaluationError(ValueError):
    """An evaluation precondition is violated."""


def interval_iou(a: Tuple[float, float], b: Tuple[float, float]) -> float:
    lo = max(a[0], b[0])
    hi = min(a[1], b[1])
    inter = max(0.0, hi - lo)
    union = (a[1] - a[0]) + (b[1] - b[0]) - inter
    return inter / union if union > 0 else 0.0


def _frames(rec: dict) -> Optional[Tuple[int, int]]:
    a, b = rec.get("start_frame"), rec.get("end_frame")
    if isinstance(a, int) and isinstance(b, int) and b >= a:
        return (a, b)
    return None


def match_rallies(truth: Sequence[dict], predicted: Sequence[dict],
                  iou_threshold: float) -> Dict[str, Any]:
    """
    One-to-one greedy matching by best IoU. Each side is claimed at most once.

    Greedy-by-best-IoU rather than first-overlap: first-overlap makes the result depend on
    list order, and a reordering must not change a measurement.
    """
    if iou_threshold is None:
        raise RallyEvaluationError(
            "match_rallies requires an explicit iou_threshold. No default exists because "
            "the threshold decides the result.")
    t = [(i, _frames(r)) for i, r in enumerate(truth)]
    p = [(j, _frames(r)) for j, r in enumerate(predicted)]
    t = [(i, f) for i, f in t if f]
    p = [(j, f) for j, f in p if f]

    pairs: List[Tuple[int, int, float]] = []
    for i, tf in t:
        for j, pf in p:
            v = interval_iou((float(tf[0]), float(tf[1])), (float(pf[0]), float(pf[1])))
            if v > 0.0:
                pairs.append((i, j, v))
    pairs.sort(key=lambda x: (-x[2], x[0], x[1]))
    used_t, used_p = set(), set()
    matched: List[Dict[str, Any]] = []
    for i, j, v in pairs:
        if i in used_t or j in used_p or v < float(iou_threshold):
            continue
        used_t.add(i)
        used_p.add(j)
        tf, pf = dict(t)[i], dict(p)[j]
        matched.append({
            "truth_index": i, "predicted_index": j, "iou": round(v, 6),
            "truth_rally_id": truth[i].get("rally_id"),
            "predicted_rally_id": predicted[j].get("rally_id"),
            "start_error_frames": pf[0] - tf[0],
            "end_error_frames": pf[1] - tf[1],
            "truth_duration_frames": tf[1] - tf[0],
            "predicted_duration_frames": pf[1] - pf[0],
            "duration_error_frames": (pf[1] - pf[0]) - (tf[1] - tf[0]),
        })
    tp = len(matched)
    fp = len(p) - tp
    fn = len(t) - tp
    # Over/under segmentation: how often one annotated rally overlaps several predictions,
    # and how often it overlaps none. Reported separately from FP/FN because they diagnose
    # different failures - a split versus a miss.
    over = under = 0
    for i, tf in t:
        ov = [1 for j, pf in p
              if interval_iou((float(tf[0]), float(tf[1])),
                              (float(pf[0]), float(pf[1]))) > 0.0]
        if len(ov) > 1:
            over += 1
        if not ov:
            under += 1
    prec = tp / (tp + fp) if (tp + fp) else None
    rec = tp / (tp + fn) if (tp + fn) else None
    f1 = (2 * prec * rec / (prec + rec)) if (prec and rec) else (
        0.0 if (prec is not None and rec is not None) else None)
    return {
        "iou_threshold": float(iou_threshold),
        "truth_count": len(t), "predicted_count": len(p),
        "matched": tp, "false_positive": fp, "false_negative": fn,
        "rally_precision": None if prec is None else round(prec, 6),
        "rally_recall": None if rec is None else round(rec, 6),
        "rally_f1": None if f1 is None else round(f1, 6),
        "over_segmented_truth": over,
        "under_segmented_truth": under,
        "over_segmentation_rate": round(over / max(1, len(t)), 6),
        "under_segmentation_rate": round(under / max(1, len(t)), 6),
        "matches": matched,
    }


def _stats(vals: Sequence[float], fps: float) -> Dict[str, Any]:
    if not vals:
        return {"n": 0, "mean_frames": None, "median_frames": None,
                "p90_abs_frames": None, "max_abs_frames": None,
                "mean_abs_ms": None, "median_abs_ms": None}
    a = sorted(abs(v) for v in vals)
    return {
        "n": len(vals),
        "mean_frames": round(sum(vals) / len(vals), 3),
        "median_frames": round(statistics.median(vals), 3),
        "mean_abs_frames": round(sum(a) / len(a), 3),
        "median_abs_frames": round(statistics.median(a), 3),
        "p90_abs_frames": round(a[min(len(a) - 1, int(0.9 * len(a)))], 3),
        "max_abs_frames": round(a[-1], 3),
        "mean_abs_ms": round(1000.0 * (sum(a) / len(a)) / fps, 1),
        "median_abs_ms": round(1000.0 * statistics.median(a) / fps, 1),
    }


def boundary_time_metrics(matched: Sequence[dict], tolerance_frames: int,
                          truth_n: int, pred_n: int) -> Dict[str, Any]:
    """
    Start/end precision and recall at a declared frame tolerance, among MATCHED rallies.

    Reported separately from rally-level F1: a boundary can be misplaced inside an interval
    that still overlaps correctly, and conflating the two hides which one failed.
    """
    if tolerance_frames is None:
        raise RallyEvaluationError(
            "boundary_time_metrics requires an explicit tolerance_frames. No default "
            "exists because the tolerance decides the result.")
    tol = abs(int(tolerance_frames))
    s_ok = sum(1 for m in matched if abs(m["start_error_frames"]) <= tol)
    e_ok = sum(1 for m in matched if abs(m["end_error_frames"]) <= tol)
    return {
        "tolerance_frames": tol,
        "start_within_tolerance": s_ok,
        "end_within_tolerance": e_ok,
        "rally_start_precision": round(s_ok / pred_n, 6) if pred_n else None,
        "rally_start_recall": round(s_ok / truth_n, 6) if truth_n else None,
        "rally_end_precision": round(e_ok / pred_n, 6) if pred_n else None,
        "rally_end_recall": round(e_ok / truth_n, 6) if truth_n else None,
    }


def evaluate_video(truth: Sequence[dict], predicted: Sequence[dict], video_id: str,
                   iou_threshold: float, tolerance_frames: int,
                   fps: float = 30.0) -> Dict[str, Any]:
    """
    Metrics for one video. Refuses derived truth.

    `truth` records must carry `boundary_source == "ground_truth"`. A derived boundary is a
    computation, and Phase 14 says not to treat it as equivalent.
    """
    bad = [r.get("boundary_source") for r in truth
           if r.get("boundary_source") != BOUNDARY_GROUND_TRUTH]
    if bad:
        raise RallyEvaluationError(
            f"{len(bad)} truth interval(s) for {video_id!r} carry boundary_source "
            f"{sorted(set(map(str, bad)))} rather than {BOUNDARY_GROUND_TRUTH!r}. A "
            f"derived boundary is a computation and scoring against it would measure the "
            f"derivation, not the segmenter.")
    m = match_rallies(truth, predicted, iou_threshold)
    matched = m["matches"]
    ious = [x["iou"] for x in matched]
    return {
        "evaluator_version": EVALUATOR_VERSION,
        "video_id": video_id,
        "fps": fps,
        "truth_boundary_source": BOUNDARY_GROUND_TRUTH,
        "annotated_rallies": m["truth_count"],
        "predicted_rallies": m["predicted_count"],
        "rally_precision": m["rally_precision"],
        "rally_recall": m["rally_recall"],
        "rally_f1": m["rally_f1"],
        "iou_threshold": m["iou_threshold"],
        "temporal_iou_mean": round(sum(ious) / len(ious), 6) if ious else None,
        "temporal_iou_median": round(statistics.median(ious), 6) if ious else None,
        "temporal_iou_min": round(min(ious), 6) if ious else None,
        "matched": m["matched"],
        "false_positive": m["false_positive"],
        "false_negative": m["false_negative"],
        "over_segmentation_rate": m["over_segmentation_rate"],
        "under_segmentation_rate": m["under_segmentation_rate"],
        "start_frame_error": _stats([x["start_error_frames"] for x in matched], fps),
        "end_frame_error": _stats([x["end_error_frames"] for x in matched], fps),
        "duration_error": _stats([x["duration_error_frames"] for x in matched], fps),
        "boundary_time_metrics": boundary_time_metrics(
            matched, tolerance_frames, m["truth_count"], m["predicted_count"]),
        "validation_status": "NOT_VALIDATED",
    }


def aggregate(per_video: Sequence[dict]) -> Dict[str, Any]:
    """
    Pool per-video results, reporting the SPREAD alongside the mean.

    Videos are the independent unit. A single pooled number over rallies would narrow the
    apparent precision by roughly the square root of the rallies per video.
    """
    if not per_video:
        return {"videos": 0, "note": "nothing to aggregate"}
    def col(k):
        return [v[k] for v in per_video if isinstance(v.get(k), (int, float))]

    tp = sum(v["matched"] for v in per_video)
    fp = sum(v["false_positive"] for v in per_video)
    fn = sum(v["false_negative"] for v in per_video)
    prec = tp / (tp + fp) if (tp + fp) else None
    rec = tp / (tp + fn) if (tp + fn) else None
    f1 = 2 * prec * rec / (prec + rec) if (prec and rec) else None
    out = {
        "evaluator_version": EVALUATOR_VERSION,
        "videos": len(per_video),
        "annotated_rallies": sum(v["annotated_rallies"] for v in per_video),
        "predicted_rallies": sum(v["predicted_rallies"] for v in per_video),
        "pooled_matched": tp, "pooled_false_positive": fp, "pooled_false_negative": fn,
        "pooled_rally_precision": None if prec is None else round(prec, 6),
        "pooled_rally_recall": None if rec is None else round(rec, 6),
        "pooled_rally_f1": None if f1 is None else round(f1, 6),
        "unit_of_independence": "video",
    }
    for k in ("rally_f1", "rally_precision", "rally_recall", "temporal_iou_mean",
              "over_segmentation_rate", "under_segmentation_rate"):
        vals = col(k)
        out[f"{k}_per_video"] = {
            "n": len(vals),
            "mean": round(sum(vals) / len(vals), 6) if vals else None,
            "min": round(min(vals), 6) if vals else None,
            "max": round(max(vals), 6) if vals else None,
            "std": round(statistics.pstdev(vals), 6) if len(vals) > 1 else 0.0,
        }
    for k in ("start_frame_error", "end_frame_error", "duration_error"):
        means = [v[k]["mean_abs_frames"] for v in per_video
                 if v.get(k, {}).get("mean_abs_frames") is not None]
        out[f"{k}_mean_abs_frames_per_video"] = {
            "n": len(means),
            "mean": round(sum(means) / len(means), 3) if means else None,
            "min": round(min(means), 3) if means else None,
            "max": round(max(means), 3) if means else None,
        }
    if len(per_video) < 3:
        out["precision_warning"] = (
            f"only {len(per_video)} independent video(s); any narrow reading of these "
            f"numbers is unsupported")
    return out
