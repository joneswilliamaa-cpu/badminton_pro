"""
Temporal event metrics.

`match_events`: one-to-one matching of predicted to ground-truth event times within a tolerance
(Hungarian on |dt|), giving precision / recall / F1 and the timing error of matched pairs.
`match_segments`: one-to-one matching of predicted to ground-truth intervals by temporal IoU,
giving segment precision / recall / F1, mean tIoU and start/end boundary errors.
Times may be frames or seconds; the caller states the unit.
"""
from __future__ import annotations

from typing import Dict, List, Sequence, Tuple

import numpy as np
from scipy.optimize import linear_sum_assignment


def _prf(tp, n_pred, n_gt):
    p = tp / n_pred if n_pred else None
    r = tp / n_gt if n_gt else None
    f = (2 * p * r / (p + r)) if p and r else (0.0 if p is not None and r is not None else None)
    return p, r, f


def match_events(gt: Sequence[float], pred: Sequence[float], tolerance: float) -> Dict:
    gt, pred = list(gt), list(pred)
    pairs: List[Tuple[int, int]] = []
    if gt and pred:
        d = np.abs(np.subtract.outer(np.asarray(gt, float), np.asarray(pred, float)))
        cost = np.where(d <= tolerance, d, 1e9)
        r, c = linear_sum_assignment(cost)
        pairs = [(a, b) for a, b in zip(r, c) if cost[a, b] < 1e9]
    errs = [float(pred[b] - gt[a]) for a, b in pairs]
    p, r, f = _prf(len(pairs), len(pred), len(gt))
    return {"tp": len(pairs), "fp": len(pred) - len(pairs), "fn": len(gt) - len(pairs),
            "precision": p, "recall": r, "f1": f, "tolerance": tolerance,
            "mean_abs_error": float(np.mean(np.abs(errs))) if errs else None,
            "median_abs_error": float(np.median(np.abs(errs))) if errs else None,
            "mean_signed_error": float(np.mean(errs)) if errs else None,
            "pairs": pairs}


def tiou(a: Sequence[float], b: Sequence[float]) -> float:
    inter = max(0.0, min(a[1], b[1]) - max(a[0], b[0]))
    union = max(a[1], b[1]) - min(a[0], b[0])
    return inter / union if union > 0 else 0.0


def match_segments(gt: Sequence[Sequence[float]], pred: Sequence[Sequence[float]],
                   tiou_min: float = 0.5) -> Dict:
    gt, pred = list(gt), list(pred)
    pairs = []
    if gt and pred:
        m = np.array([[tiou(g, p) for p in pred] for g in gt])
        cost = np.where(m >= tiou_min, 1 - m, 1e9)
        r, c = linear_sum_assignment(cost)
        pairs = [(a, b, float(m[a, b])) for a, b in zip(r, c) if cost[a, b] < 1e9]
    p, r, f = _prf(len(pairs), len(pred), len(gt))
    starts = [abs(pred[b][0] - gt[a][0]) for a, b, _ in pairs]
    ends = [abs(pred[b][1] - gt[a][1]) for a, b, _ in pairs]
    return {"tp": len(pairs), "fp": len(pred) - len(pairs), "fn": len(gt) - len(pairs),
            "precision": p, "recall": r, "f1": f, "tiou_min": tiou_min,
            "mean_tiou": float(np.mean([x[2] for x in pairs])) if pairs else None,
            "mean_start_error": float(np.mean(starts)) if starts else None,
            "mean_end_error": float(np.mean(ends)) if ends else None}
