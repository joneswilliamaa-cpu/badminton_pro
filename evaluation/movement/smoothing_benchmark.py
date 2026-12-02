"""
Movement estimators against generated paths with known truth (defect O4). SYNTHETIC_ONLY.

PROTOCOL (fixed before the held-out seeds are scored)
    1. Paths: straight, lateral, forward lunge and return, backward recovery, rapid direction
       changes, a stationary player, a temporary occlusion (tracker-predicted samples), missing
       frames, irregular frame intervals. Speeds and accelerations are bounded at values
       plausible for badminton footwork (peak about 5 m/s, about 8 m/s^2).
    2. Noise: independent Gaussian position error of 0, 5 and 15 cm per axis.
    3. TUNING seeds choose each method's parameters by the lowest mean absolute relative
       distance error on the moving paths. HELD-OUT seeds produce every reported number.
    4. A method is ACCEPTABLE only if, on held-out seeds, all of these hold:
         a. moving paths, every noise level: |relative distance error| <= 0.10 on average;
         b. no noise: it does not shorten a moving path by more than 5%;
         c. rapid direction change: the peak speed it reports is at least 80% of true peak;
         d. stationary player at 15 cm noise: at most 0.5 m reported per 10 s.
       The criteria were written with the paths, before any held-out result existed.

ROUND 2 (declared after round 1, scored on seeds round 1 never used)
    Round 1 result: no method met all four criteria; the Kalman smoother met a-c and failed d
    (a standing player still accumulated metres). One further candidate was then added,
    `kalman_rts_hold` (the Kalman smoother followed by a small hold radius). Because it was
    designed after seeing round 1, it is tuned on the tuning seeds with an objective that
    includes the standing case, and scored ONLY on ROUND2_SEEDS, which no earlier step read.
    The four criteria are unchanged.

    python evaluation/movement/smoothing_benchmark.py
"""
from __future__ import annotations

import json
import math
import os
import sys
import time
from typing import Dict, List

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.components import movement_smoothing as MS                      # noqa: E402

FPS = 30.0
NOISE_LEVELS = (0.0, 0.05, 0.15)
TUNING_SEEDS = tuple(range(100, 110))
HELD_OUT_SEEDS = tuple(range(200, 230))
ROUND2_SEEDS = tuple(range(300, 330))
MOVING = ("straight", "lateral", "forward_lunge", "backward_recovery", "rapid_direction_change",
          "occlusion", "missing_frames", "irregular_intervals")
ALL_PATHS = MOVING + ("stationary",)

GRID = {
    MS.RAW: [{}],
    MS.MEDIAN: [{"window": w} for w in (3, 5, 7, 9)],
    MS.SAVGOL: [{"window": w, "order": o} for w in (7, 9, 11, 15, 21) for o in (2, 3)],
    MS.KALMAN: [{"measurement_sigma_m": m, "acceleration_sigma": a}
                for m in (0.05, 0.10, 0.15) for a in (3.0, 6.0, 10.0)],
    MS.DEADBAND: [{"radius_m": r} for r in (0.05, 0.10, 0.15, 0.25, 0.40)],
}
ROUND2_GRID = {
    MS.KALMAN_HOLD: [{"measurement_sigma_m": m, "acceleration_sigma": a, "radius_m": r}
                     for m in (0.10, 0.15) for a in (6.0, 10.0)
                     for r in (0.02, 0.04, 0.06, 0.08, 0.12)],
}


# ------------------------------------------------------------------ truth
def _profile(waypoints, speed, accel, dt):
    """A path through waypoints with trapezoidal speed (stops at each waypoint)."""
    points = [np.array(waypoints[0], dtype=float)]
    for target in waypoints[1:]:
        start = points[-1]
        vector = np.array(target, dtype=float) - start
        length = float(np.linalg.norm(vector))
        if length == 0:
            continue
        direction = vector / length
        travelled, v = 0.0, 0.0
        while travelled < length - 1e-9:
            braking = v * v / (2 * accel)
            v = max(0.05, v - accel * dt) if length - travelled <= braking \
                else min(speed, v + accel * dt)
            step = min(v * dt, length - travelled)
            travelled += step
            points.append(start + direction * travelled)
    return np.array(points)


def truth_path(name: str, rng) -> Dict:
    dt = 1.0 / FPS
    hold = lambda p, seconds: np.repeat(np.array([p], dtype=float), int(seconds * FPS), axis=0)
    if name == "straight":
        xy = _profile([(3.0, 1.5), (3.0, 6.0)], 3.5, 6.0, dt)
    elif name == "lateral":
        xy = _profile([(0.8, 4.0), (5.3, 4.0), (0.8, 4.0), (5.3, 4.0)], 4.0, 8.0, dt)
    elif name == "forward_lunge":
        xy = np.vstack([hold((3.0, 3.5), 0.5), _profile([(3.0, 3.5), (3.6, 6.2)], 5.0, 8.0, dt),
                        hold((3.6, 6.2), 0.3), _profile([(3.6, 6.2), (3.0, 3.5)], 3.0, 6.0, dt),
                        hold((3.0, 3.5), 0.5)])
    elif name == "backward_recovery":
        xy = np.vstack([_profile([(3.0, 5.5), (2.2, 1.0)], 3.5, 6.0, dt), hold((2.2, 1.0), 0.4),
                        _profile([(2.2, 1.0), (3.0, 3.5)], 3.0, 6.0, dt)])
    elif name == "rapid_direction_change":
        corners = [(3.0, 3.5)]
        for _ in range(10):
            corners.append((float(rng.uniform(0.8, 5.3)), float(rng.uniform(0.8, 6.2))))
        xy = _profile(corners, 5.0, 8.0, dt)
    elif name in ("occlusion", "missing_frames", "irregular_intervals"):
        xy = _profile([(1.0, 1.5), (5.0, 2.0), (4.5, 6.0), (1.2, 5.5), (3.0, 3.5)], 3.5, 6.0, dt)
    elif name == "stationary":
        xy = hold((3.0, 3.5), 10.0)
    else:
        raise ValueError(name)
    t = np.arange(len(xy)) * dt
    return {"t": t, "xy": xy}


def observe(name: str, truth: Dict, noise: float, rng) -> Dict:
    """What the pipeline would hand over, and the truth for exactly what is observable."""
    t, xy = truth["t"].copy(), truth["xy"].copy()
    keep = np.ones(len(t), dtype=bool)
    source = np.array([MS.OBSERVED] * len(t), dtype=object)
    if name == "occlusion":
        lo = len(t) // 3
        source[lo:lo + int(0.8 * FPS)] = MS.PREDICTED          # the tracker coasts
    if name == "missing_frames":
        keep = rng.random(len(t)) > 0.15
        keep[0] = keep[-1] = True
    if name == "irregular_intervals":
        t = t + rng.uniform(-0.3, 0.3, len(t)) / FPS
        t = np.maximum.accumulate(t + np.arange(len(t)) * 1e-6)
    noisy = xy + rng.normal(0.0, noise, xy.shape) if noise > 0 else xy.copy()
    predicted = source == MS.PREDICTED
    if predicted.any():                                         # coast in a straight line
        first = int(np.argmax(predicted))
        velocity = (noisy[first - 1] - noisy[first - 2]) * 1.0
        for k, i in enumerate(np.flatnonzero(predicted), 1):
            noisy[i] = noisy[first - 1] + velocity * k
    samples = [MS.sample(float(t[i]), float(noisy[i, 0]), float(noisy[i, 1]), str(source[i]))
               for i in range(len(t)) if keep[i]]
    # Truth restricted to what a correct system may integrate: observed runs, short gaps.
    reference = MS.measure(
        [MS.sample(float(t[i]), float(xy[i, 0]), float(xy[i, 1]), str(source[i]))
         for i in range(len(t)) if keep[i]], MS.RAW)
    full = float(np.hypot(*np.diff(xy, axis=0).T).sum())
    speeds = np.hypot(*np.diff(xy, axis=0).T) / np.diff(truth["t"])
    return {"samples": samples, "true_distance_observable": reference["distance_m"] or 0.0,
            "true_distance_full": full, "true_peak": float(speeds.max()) if len(speeds) else 0.0,
            "truth_xy": xy, "truth_t": t, "keep": keep, "source": source}


def _score(name: str, noise: float, seed: int, method: str, params: Dict) -> Dict:
    rng = np.random.default_rng(seed * 1000 + ALL_PATHS.index(name) * 10
                                + NOISE_LEVELS.index(noise))
    truth = truth_path(name, rng)
    seen = observe(name, truth, noise, rng)
    out = MS.measure(seen["samples"], method, params)
    true_d = seen["true_distance_observable"]
    distance = out["distance_m"] or 0.0
    lookup = {round(float(tt), 6): xy for tt, xy in zip(seen["truth_t"], seen["truth_xy"])}
    errors = [math.hypot(p["x"] - lookup[round(p["t"], 6)][0],
                         p["y"] - lookup[round(p["t"], 6)][1])
              for p in out["path"] if round(p["t"], 6) in lookup]
    return {"distance": distance, "true_distance": true_d,
            "relative_error": (distance - true_d) / true_d if true_d > 0 else None,
            "absolute_error": distance - true_d,
            "peak": out["peak_speed_mps"], "true_peak": seen["true_peak"],
            "position_rmse": float(np.sqrt(np.mean(np.square(errors)))) if errors else None,
            "counts": out["sample_counts"]}


def tune(grids=None, include_stationary: bool = False) -> Dict[str, Dict]:
    chosen = {}
    for method, grid in (grids or GRID).items():
        best, best_err = None, None
        for params in grid:
            errs = [abs(_score(p, n, s, method, params)["relative_error"])
                    for p in MOVING for n in NOISE_LEVELS for s in TUNING_SEEDS]
            mean = float(np.mean(errs))
            if include_stationary:
                # metres reported for a 10 s standing player, as a fraction of 10 m
                still = [_score("stationary", n, s, method, params)["distance"] / 10.0
                         for n in NOISE_LEVELS for s in TUNING_SEEDS]
                mean += float(np.mean(still))
            if best_err is None or mean < best_err:
                best, best_err = params, mean
        chosen[method] = {"params": best, "tuning_mean_abs_relative_error": round(best_err, 4)}
    return chosen


def evaluate(chosen: Dict[str, Dict], seeds=None) -> Dict:
    seeds = seeds or HELD_OUT_SEEDS
    table = {}
    for method, pick in chosen.items():
        params = pick["params"]
        rows = {}
        for noise in NOISE_LEVELS:
            cell = {}
            for name in ALL_PATHS:
                scores = [_score(name, noise, s, method, params) for s in seeds]
                rel = [s["relative_error"] for s in scores if s["relative_error"] is not None]
                cell[name] = {
                    "mean_distance_m": round(float(np.mean([s["distance"] for s in scores])), 3),
                    "true_distance_m": round(float(np.mean([s["true_distance"]
                                                            for s in scores])), 3),
                    "mean_relative_error": round(float(np.mean(rel)), 4) if rel else None,
                    "mean_abs_relative_error": round(float(np.mean(np.abs(rel))), 4)
                    if rel else None,
                    "mean_absolute_error_m": round(float(np.mean([s["absolute_error"]
                                                                  for s in scores])), 3),
                    "peak_speed_ratio": round(float(np.mean(
                        [s["peak"] / s["true_peak"] for s in scores if s["true_peak"] > 0])), 3)
                    if any(s["true_peak"] > 0 for s in scores) else None,
                    "position_rmse_m": round(float(np.mean(
                        [s["position_rmse"] for s in scores
                         if s["position_rmse"] is not None])), 4)}
            rows["%.2f" % noise] = cell
        moving_abs = {n: float(np.mean([rows[n][p]["mean_abs_relative_error"] for p in MOVING]))
                      for n in rows}
        clean_short = min(rows["0.00"][p]["mean_relative_error"] for p in MOVING)
        peak_ratio = min(rows[n]["rapid_direction_change"]["peak_speed_ratio"] for n in rows)
        peak_ratio_max = max(rows[n]["rapid_direction_change"]["peak_speed_ratio"] for n in rows)
        stationary = rows["0.15"]["stationary"]["mean_distance_m"]
        criteria = {"a_moving_abs_rel_error_le_0.10_every_noise":
                        all(v <= 0.10 for v in moving_abs.values()),
                    "b_clean_path_not_shortened_gt_5pct": clean_short >= -0.05,
                    "c_peak_speed_ge_80pct_on_direction_change": peak_ratio >= 0.80,
                    "d_stationary_15cm_le_0.5m_per_10s": stationary <= 0.5}
        table[method] = {"params": params, "by_noise": rows,
                         "moving_mean_abs_relative_error": {k: round(v, 4)
                                                            for k, v in moving_abs.items()},
                         "worst_clean_relative_error": round(clean_short, 4),
                         "direction_change_peak_ratio_min": peak_ratio,
                         "direction_change_peak_ratio_max": peak_ratio_max,
                         "stationary_15cm_m_per_10s": stationary,
                         "criteria": criteria, "acceptable": all(criteria.values())}
    return table


def main() -> Dict:
    started = time.time()
    chosen = tune()
    table = evaluate(chosen)
    chosen2 = tune(ROUND2_GRID, include_stationary=True)
    table2 = evaluate(chosen2, ROUND2_SEEDS)
    # the round-1 Kalman smoother on the same fresh seeds, for a like-for-like comparison
    table2.update({"%s (round-1 parameters)" % MS.KALMAN: evaluate(
        {MS.KALMAN: chosen[MS.KALMAN]}, ROUND2_SEEDS)[MS.KALMAN],
        "%s (reference)" % MS.RAW: evaluate({MS.RAW: chosen[MS.RAW]}, ROUND2_SEEDS)[MS.RAW]})
    out = {"benchmark": "movement_smoothing", "data_kind": "SYNTHETIC",
           "label": "SYNTHETIC_ONLY", "fps": FPS, "noise_levels_m": list(NOISE_LEVELS),
           "tuning_seeds": list(TUNING_SEEDS), "held_out_seeds": list(HELD_OUT_SEEDS),
           "paths": list(ALL_PATHS), "tuned": chosen, "held_out": table,
           "acceptable_methods": [m for m, r in table.items() if r["acceptable"]],
           "round2": {"seeds": list(ROUND2_SEEDS), "tuned": chosen2, "held_out": table2,
                      "acceptable_methods": [m for m, r in table2.items() if r["acceptable"]]},
           "seconds": round(time.time() - started, 1),
           "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    path = os.path.join(ROOT, "evaluation", "results", "movement_smoothing.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(out, handle, indent=1)
    for method, row in list(table.items()) + [("R2 " + k, v) for k, v in table2.items()]:
        print("%-38s %-52s moving|rel| %s  clean %+.3f  peak %.2f-%.2f  still %.2f m  %s" % (
            method, json.dumps(row["params"]), row["moving_mean_abs_relative_error"],
            row["worst_clean_relative_error"], row["direction_change_peak_ratio_min"],
            row["direction_change_peak_ratio_max"], row["stationary_15cm_m_per_10s"],
            "ACCEPTABLE" if row["acceptable"] else "not acceptable"))
    return out


if __name__ == "__main__":
    main()
