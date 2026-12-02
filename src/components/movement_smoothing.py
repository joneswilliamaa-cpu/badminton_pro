"""
Measurement-aware estimation of a player's court path, distance and speed.

THE DEFECT THIS ADDRESSES (O4)
    Distance is the sum of frame-to-frame steps. Each court position carries noise from the
    detector's foot point and from the homography, and noise always adds length: a player
    standing still accumulates metres, and a moving player's distance was measured 56-303%
    too long at 5-15 cm of position noise.

WHAT THIS MODULE DOES
    * Every sample keeps its SOURCE. Only OBSERVED samples are measurements. PREDICTED
      (the tracker's Kalman coast), INTERPOLATED and INVALID samples never contribute
      distance or speed and are never counted as observed travel.
    * The path is split into SEGMENTS wherever the time gap is too long, a timestamp is not
      increasing, or a non-observed sample interrupts it. Nothing is integrated across a
      split, and the time and count that were left out are reported.
    * Inside a segment the positions are estimated by one of several named methods, and
      distance and speed are computed from the estimate.

WHAT IT DOES NOT DO
    It does not decide which method the product uses. `evaluation/movement` measures each
    method against generated paths with known truth; the report records the result. No
    method is selected for reducing a number: the selection rule is fixed before the
    held-out seeds are scored.

    It is not wired into the published analytics. `player_performance.py` still publishes
    the raw sum.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

OBSERVED, PREDICTED, INTERPOLATED, INVALID = "OBSERVED", "PREDICTED", "INTERPOLATED", "INVALID"
SOURCES = (OBSERVED, PREDICTED, INTERPOLATED, INVALID)

RAW, MEDIAN, SAVGOL, KALMAN, DEADBAND = "raw", "median", "savgol", "kalman_rts", "deadband"
KALMAN_HOLD = "kalman_rts_hold"
METHODS = (RAW, MEDIAN, SAVGOL, KALMAN, DEADBAND, KALMAN_HOLD)

DEFAULT_MAX_GAP_SECONDS = 0.5
MIN_SEGMENT_SAMPLES = 2


def sample(t: float, x: Optional[float], y: Optional[float], source: str = OBSERVED,
           confidence: Optional[float] = None) -> Dict[str, Any]:
    if source not in SOURCES:
        raise ValueError("unknown sample source %r" % source)
    return {"t": t, "x": x, "y": y, "source": source, "confidence": confidence}


def _usable(item: Dict[str, Any]) -> bool:
    if item.get("source") != OBSERVED:
        return False
    values = (item.get("t"), item.get("x"), item.get("y"))
    return all(v is not None and isinstance(v, (int, float)) and math.isfinite(v)
               for v in values)


def segments(samples: Sequence[Dict[str, Any]],
             max_gap_seconds: float = DEFAULT_MAX_GAP_SECONDS) -> Dict[str, Any]:
    """
    Split the samples into runs of consecutive OBSERVED measurements.

    A run ends at a non-observed or non-finite sample, at a timestamp that does not
    increase, and at a time gap longer than `max_gap_seconds`.
    """
    runs: List[List[Dict[str, Any]]] = []
    current: List[Dict[str, Any]] = []
    counts = {source: 0 for source in SOURCES}
    counts.update(non_finite=0, non_increasing_time=0, long_gap=0)
    gap_seconds = 0.0
    for item in samples:
        source = item.get("source")
        if source in counts:
            counts[source] += 1
        if not _usable(item):
            if source == OBSERVED:
                counts["non_finite"] += 1
            if current:
                runs.append(current)
                current = []
            continue
        if current:
            dt = item["t"] - current[-1]["t"]
            if dt <= 0:
                counts["non_increasing_time"] += 1
                runs.append(current)
                current = []
            elif dt > max_gap_seconds:
                counts["long_gap"] += 1
                gap_seconds += dt
                runs.append(current)
                current = []
        current.append(item)
    if current:
        runs.append(current)
    kept = [run for run in runs if len(run) >= MIN_SEGMENT_SAMPLES]
    return {"segments": kept, "counts": counts, "unintegrated_gap_seconds": gap_seconds,
            "dropped_single_sample_segments": len(runs) - len(kept)}


# ------------------------------------------------------------------ estimators
def _median(values: np.ndarray, window: int) -> np.ndarray:
    window = max(1, int(window) | 1)
    half = window // 2
    padded = np.pad(values, (half, half), mode="edge")
    return np.array([np.median(padded[i:i + window]) for i in range(len(values))])


def _savgol(times: np.ndarray, values: np.ndarray, window: int, order: int) -> np.ndarray:
    """Local polynomial fit on the real timestamps, so irregular frame intervals are honoured."""
    window = max(3, int(window) | 1)
    half = window // 2
    out = np.empty_like(values, dtype=float)
    for i in range(len(values)):
        lo, hi = max(0, i - half), min(len(values), i + half + 1)
        degree = min(order, hi - lo - 1)
        if degree < 1:
            out[i] = values[i]
            continue
        coefficients = np.polyfit(times[lo:hi] - times[i], values[lo:hi], degree)
        out[i] = coefficients[-1]
    return out


def _kalman_rts(times: np.ndarray, values: np.ndarray, measurement_sigma: float,
                acceleration_sigma: float) -> np.ndarray:
    """Constant-velocity Kalman filter with a Rauch-Tung-Striebel backward pass, one axis."""
    n = len(values)
    r = measurement_sigma ** 2
    x = np.array([values[0], 0.0])
    p = np.array([[r, 0.0], [0.0, 25.0]])
    xs_f, ps_f, xs_p, ps_p, fs = [], [], [], [], []
    for i in range(n):
        if i == 0:
            x_pred, p_pred, f = x, p, np.eye(2)
        else:
            dt = float(times[i] - times[i - 1])
            f = np.array([[1.0, dt], [0.0, 1.0]])
            q = acceleration_sigma ** 2 * np.array([[dt ** 4 / 4, dt ** 3 / 2],
                                                    [dt ** 3 / 2, dt ** 2]])
            x_pred, p_pred = f @ x, f @ p @ f.T + q
        innovation = values[i] - x_pred[0]
        s = p_pred[0, 0] + r
        gain = p_pred[:, 0] / s
        x = x_pred + gain * innovation
        p = p_pred - np.outer(gain, p_pred[0, :])
        xs_f.append(x)
        ps_f.append(p)
        xs_p.append(x_pred)
        ps_p.append(p_pred)
        fs.append(f)
    smoothed = [None] * n
    smoothed[-1] = xs_f[-1]
    for i in range(n - 2, -1, -1):
        c = ps_f[i] @ fs[i + 1].T @ np.linalg.inv(ps_p[i + 1])
        smoothed[i] = xs_f[i] + c @ (smoothed[i + 1] - xs_p[i + 1])
    return np.array([s[0] for s in smoothed])


def _deadband(x: np.ndarray, y: np.ndarray, radius: float):
    """Hold the estimate until the measurement leaves a circle of `radius` around it."""
    ex, ey = np.empty_like(x), np.empty_like(y)
    cx, cy = x[0], y[0]
    for i in range(len(x)):
        dx, dy = x[i] - cx, y[i] - cy
        distance = math.hypot(dx, dy)
        if distance > radius:
            scale = (distance - radius) / distance
            cx, cy = cx + dx * scale, cy + dy * scale
        ex[i], ey[i] = cx, cy
    return ex, ey


def _estimate(run: Sequence[Dict[str, Any]], method: str, params: Dict[str, Any]):
    t = np.array([s["t"] for s in run], dtype=float)
    x = np.array([s["x"] for s in run], dtype=float)
    y = np.array([s["y"] for s in run], dtype=float)
    if method == RAW or len(run) < 3:
        return t, x, y
    if method == MEDIAN:
        w = params.get("window", 5)
        return t, _median(x, w), _median(y, w)
    if method == SAVGOL:
        w, o = params.get("window", 9), params.get("order", 2)
        return t, _savgol(t, x, w, o), _savgol(t, y, w, o)
    if method == KALMAN:
        m, a = params.get("measurement_sigma_m", 0.10), params.get("acceleration_sigma", 6.0)
        return t, _kalman_rts(t, x, m, a), _kalman_rts(t, y, m, a)
    if method == DEADBAND:
        ex, ey = _deadband(x, y, params.get("radius_m", 0.15))
        return t, ex, ey
    if method == KALMAN_HOLD:
        # The smoother removes most of the noise; the small hold radius then stops the
        # residual wander of a player who is standing still from being counted as travel.
        m, a = params.get("measurement_sigma_m", 0.10), params.get("acceleration_sigma", 6.0)
        sx, sy = _kalman_rts(t, x, m, a), _kalman_rts(t, y, m, a)
        ex, ey = _deadband(sx, sy, params.get("radius_m", 0.05))
        return t, ex, ey
    raise ValueError("unknown method %r" % method)


# ------------------------------------------------------------------ the measurement
def measure(samples: Sequence[Dict[str, Any]], method: str = RAW,
            params: Optional[Dict[str, Any]] = None,
            max_gap_seconds: float = DEFAULT_MAX_GAP_SECONDS,
            court_valid: bool = True) -> Dict[str, Any]:
    """
    Distance and speed from OBSERVED samples only.

    Returns None for every physical quantity, never 0, when the court calibration is invalid
    or no segment of two or more observed samples exists.
    """
    params = dict(params or {})
    split = segments(samples, max_gap_seconds)
    base = {"method": method, "params": params, "sample_counts": split["counts"],
            "segments": len(split["segments"]),
            "unintegrated_gap_seconds": round(split["unintegrated_gap_seconds"], 4),
            "dropped_single_sample_segments": split["dropped_single_sample_segments"],
            "experimental": True}
    empty = {**base, "distance_m": None, "moving_seconds": None, "mean_speed_mps": None,
             "peak_speed_mps": None, "path": []}
    if not court_valid:
        return {**empty, "status": "UNAVAILABLE", "reason": "COURT_CALIBRATION_INVALID"}
    if not split["segments"]:
        return {**empty, "status": "UNAVAILABLE", "reason": "NO_OBSERVED_SEGMENT"}
    distance, seconds, peak, path = 0.0, 0.0, 0.0, []
    for run in split["segments"]:
        t, x, y = _estimate(run, method, params)
        steps = np.hypot(np.diff(x), np.diff(y))
        dts = np.diff(t)
        distance += float(steps.sum())
        seconds += float(dts.sum())
        speeds = steps / dts
        if len(speeds):
            peak = max(peak, float(speeds.max()))
        path.extend({"t": float(a), "x": float(b), "y": float(c),
                     "source": "SMOOTHED_ESTIMATE" if method != RAW else OBSERVED}
                    for a, b, c in zip(t, x, y))
    return {**base, "status": "ESTIMATED" if method != RAW else "MEASURED_RAW",
            "reason": None, "distance_m": distance, "moving_seconds": seconds,
            "mean_speed_mps": distance / seconds if seconds > 0 else None,
            "peak_speed_mps": peak, "path": path}
