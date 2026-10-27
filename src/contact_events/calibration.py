"""
Score calibration and abstention for a FUTURE contact model, fitted on CALIBRATION units only.

Nothing has been fitted: no authorized calibration data exists. The served detector's score is
an uncalibrated sigmoid and stays so.

    platt_fit(scores, labels, units)      -> {"a", "b"}  p_cal = sigmoid(a * logit(s) + b)
    reliability(p, labels, bins)          -> per-bin predicted vs observed rate, with counts
    abstention_threshold(p, labels, target_precision)
                                          -> the lowest threshold whose calibration precision
                                             reaches the target (declared rule); below it the
                                             candidate abstains
Every fitting function refuses a unit registered CONSUMED_FINAL_TEST or DETECTOR_TRAINING:
calibrating on data the model was fitted on, or on a final test, is the error this prevents.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence

from src.contact_events import data_usage as DU

FORBIDDEN_FOR_CALIBRATION = ("CONSUMED_FINAL_TEST", "DETECTOR_TRAINING")


class CalibrationError(ValueError):
    pass


def _check_units(units: Sequence[str], table=None) -> None:
    table = DU.used() if table is None else table
    for u in units:
        bad = DU.usages_of(u, table) & set(FORBIDDEN_FOR_CALIBRATION)
        if bad:
            raise CalibrationError(f"unit {u} is {sorted(bad)}: not usable for calibration")


def _logit(p: float, eps: float = 1e-6) -> float:
    p = min(1 - eps, max(eps, float(p)))
    return math.log(p / (1 - p))


def platt_fit(scores: Sequence[float], labels: Sequence[int], units: Sequence[str],
              table=None, iterations: int = 100) -> Dict[str, Any]:
    _check_units(units, table)
    if len(scores) != len(labels) or not scores:
        raise CalibrationError("scores and labels must be non-empty and aligned")
    if len(set(int(y) for y in labels)) < 2:
        raise CalibrationError("calibration needs both classes")
    import numpy as np
    x = np.array([_logit(s) for s in scores], dtype=np.float64)
    y = np.array([int(v) for v in labels], dtype=np.float64)
    a, b = 1.0, 0.0
    for _ in range(int(iterations)):                 # Newton-Raphson on the log-likelihood
        z = a * x + b
        p = 1.0 / (1.0 + np.exp(-z))
        w = p * (1 - p) + 1e-12
        g = np.array([np.sum((p - y) * x), np.sum(p - y)])
        hess = np.array([[np.sum(w * x * x), np.sum(w * x)], [np.sum(w * x), np.sum(w)]])
        step = np.linalg.solve(hess + 1e-9 * np.eye(2), g)
        a, b = a - step[0], b - step[1]
        if np.max(np.abs(step)) < 1e-10:
            break
    return {"a": float(a), "b": float(b), "n": len(scores), "units": len(set(units)),
            "method": "platt_logit"}


def apply(model: Dict[str, Any], score: float) -> float:
    return 1.0 / (1.0 + math.exp(-(model["a"] * _logit(score) + model["b"])))


def reliability(p: Sequence[float], labels: Sequence[int], bins: int = 10) -> List[Dict]:
    out = []
    for k in range(bins):
        lo, hi = k / bins, (k + 1) / bins
        idx = [i for i, v in enumerate(p) if (lo <= v < hi) or (k == bins - 1 and v == 1.0)]
        if not idx:
            out.append({"bin": [lo, hi], "n": 0, "mean_predicted": None, "observed": None})
            continue
        out.append({"bin": [round(lo, 3), round(hi, 3)], "n": len(idx),
                    "mean_predicted": round(sum(p[i] for i in idx) / len(idx), 4),
                    "observed": round(sum(int(labels[i]) for i in idx) / len(idx), 4)})
    return out


def abstention_threshold(p: Sequence[float], labels: Sequence[int],
                         target_precision: float) -> Optional[float]:
    """Lowest threshold t with precision(p >= t) >= target on the calibration set, else None."""
    pairs = sorted(zip(p, labels), key=lambda t: -t[0])
    best, tp, n = None, 0, 0
    for v, y in pairs:
        n += 1
        tp += int(y)
        if tp / n >= float(target_precision):
            best = v
    return None if best is None else round(float(best), 6)
