"""
Measurement-aware movement estimation (defect O4, BADMINTON-PRODUCTION-HARDENING-002, B4).

Generated paths only. These tests pin the measurement RULES (what may be integrated) and the
benchmark's recorded facts. They do not make any estimator the product's: none met every
pre-set criterion, and the published analytics still use the raw sum.
"""
from __future__ import annotations

import json
import math
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.components import movement_smoothing as MS                      # noqa: E402

FPS = 30.0


def _line(n=61, speed=3.0, source=MS.OBSERVED):
    return [MS.sample(i / FPS, 1.0 + speed * i / FPS, 2.0, source) for i in range(n)]


def test_01_a_clean_straight_path_is_measured_exactly_by_the_raw_sum():
    out = MS.measure(_line())
    assert abs(out["distance_m"] - 6.0) < 1e-9 and abs(out["peak_speed_mps"] - 3.0) < 1e-6
    assert out["status"] == "MEASURED_RAW" and out["segments"] == 1
    assert abs(out["moving_seconds"] - 2.0) < 1e-9


def test_02_predicted_interpolated_and_invalid_samples_never_count_as_travel():
    for source in (MS.PREDICTED, MS.INTERPOLATED, MS.INVALID):
        only = MS.measure(_line(source=source))
        assert only["distance_m"] is None and only["status"] == "UNAVAILABLE"
        assert only["reason"] == "NO_OBSERVED_SEGMENT"
        assert only["sample_counts"][source] == 61
        mixed = _line()
        for i in range(20, 40):                     # the tracker coasts for 20 frames
            mixed[i] = MS.sample(mixed[i]["t"], mixed[i]["x"], mixed[i]["y"], source)
        out = MS.measure(mixed, max_gap_seconds=5.0)
        observed_only = 3.0 * (19 / FPS) + 3.0 * (20 / FPS)
        assert abs(out["distance_m"] - observed_only) < 1e-9, (source, out["distance_m"])
        assert out["segments"] == 2


def test_03_a_repeated_predicted_position_adds_no_distance():
    samples = _line(31)
    frozen = samples[-1]
    for k in range(1, 31):                          # the same predicted state, 30 times
        samples.append(MS.sample(frozen["t"] + k / FPS, frozen["x"], frozen["y"], MS.PREDICTED))
    assert abs(MS.measure(samples)["distance_m"] - 3.0) < 1e-9


def test_04_a_long_gap_is_not_integrated_and_is_reported():
    first = [MS.sample(i / FPS, 1.0, 2.0) for i in range(10)]
    later = [MS.sample(5.0 + i / FPS, 5.0, 6.0) for i in range(10)]     # reappears 5.7 m away
    out = MS.measure(first + later)
    assert out["distance_m"] == 0.0, "the jump across the gap is not travel"
    assert out["segments"] == 2 and out["sample_counts"]["long_gap"] == 1
    assert out["unintegrated_gap_seconds"] > 4.5


def test_05_non_increasing_or_non_finite_timestamps_split_the_path_and_give_no_speed():
    samples = _line(20)
    samples[10] = MS.sample(samples[9]["t"], samples[10]["x"], samples[10]["y"])   # dt = 0
    out = MS.measure(samples)
    assert out["sample_counts"]["non_increasing_time"] == 1
    assert math.isfinite(out["peak_speed_mps"]) and out["peak_speed_mps"] < 3.5
    broken = _line(20)
    broken[5] = MS.sample(float("nan"), 1.0, 2.0)
    broken[12] = MS.sample(broken[12]["t"], float("inf"), 2.0)
    out = MS.measure(broken)
    assert out["sample_counts"]["non_finite"] == 2 and math.isfinite(out["distance_m"])
    backwards = [MS.sample(1.0 - i / FPS, float(i), 0.0) for i in range(10)]
    assert MS.measure(backwards)["distance_m"] is None


def test_06_invalid_court_calibration_gives_no_physical_quantity_and_never_zero():
    out = MS.measure(_line(), court_valid=False)
    assert out["status"] == "UNAVAILABLE" and out["reason"] == "COURT_CALIBRATION_INVALID"
    for field in ("distance_m", "mean_speed_mps", "peak_speed_mps", "moving_seconds"):
        assert out[field] is None, field
    empty = MS.measure([])
    assert empty["distance_m"] is None and empty["status"] == "UNAVAILABLE"
    single = MS.measure([MS.sample(0.0, 1.0, 1.0)])
    assert single["distance_m"] is None and single["dropped_single_sample_segments"] == 1


def test_07_missing_coordinates_are_missing_not_the_origin():
    samples = _line(30)
    samples[15] = MS.sample(samples[15]["t"], None, None)
    out = MS.measure(samples)
    assert out["segments"] == 2 and out["distance_m"] < 3.0
    assert out["peak_speed_mps"] < 3.5, "no leap to (0, 0) and back"


def test_08_an_unknown_source_or_method_is_refused():
    for call in (lambda: MS.sample(0.0, 1.0, 1.0, "GUESSED"),
                 lambda: MS.measure(_line(), "magic")):
        try:
            call()
        except ValueError:
            continue
        raise AssertionError("accepted")


def test_09_every_estimate_is_marked_experimental_and_its_path_is_marked_estimated():
    for method in MS.METHODS:
        out = MS.measure(_line(), method)
        assert out["experimental"] is True
        expected = MS.OBSERVED if method == MS.RAW else "SMOOTHED_ESTIMATE"
        assert {p["source"] for p in out["path"]} == {expected}, method


def test_10_irregular_frame_intervals_use_the_real_timestamps():
    rng = np.random.default_rng(7)
    times = np.cumsum(rng.uniform(0.02, 0.05, 80))
    samples = [MS.sample(float(t), 1.0 + 2.0 * float(t - times[0]), 3.0) for t in times]
    truth = 2.0 * float(times[-1] - times[0])
    for method in (MS.RAW, MS.SAVGOL, MS.KALMAN):
        out = MS.measure(samples, method)
        assert abs(out["distance_m"] - truth) / truth < 0.02, (method, out["distance_m"])
        assert abs(out["peak_speed_mps"] - 2.0) < 0.3, (method, out["peak_speed_mps"])


def test_11_noise_inflates_the_raw_sum_and_the_kalman_estimate_much_less():
    rng = np.random.default_rng(11)
    clean = _line(301, speed=2.0)
    noisy = [MS.sample(s["t"], s["x"] + rng.normal(0, 0.10), s["y"] + rng.normal(0, 0.10))
             for s in clean]
    truth = 20.0
    raw = MS.measure(noisy)["distance_m"]
    kalman = MS.measure(noisy, MS.KALMAN, {"measurement_sigma_m": 0.10,
                                           "acceleration_sigma": 10.0})["distance_m"]
    assert raw > truth * 1.5, raw
    assert abs(kalman - truth) / truth < 0.10, kalman


def test_12_a_smoother_keeps_a_real_fast_direction_change():
    """
    A lunge and return at 5 m/s with a footwork-like 8 m/s^2 must not be flattened.

    (An instantaneous reversal, which no player can make, IS shortened by about 11%: the
    constant-velocity model cannot follow infinite acceleration. That limit is recorded in
    reports/MOVEMENT_METRICS_REMEDIATION.md rather than hidden by this test.)
    """
    from evaluation.movement import smoothing_benchmark as SB
    xy = SB._profile([(3.0, 3.5), (3.0, 6.0), (3.0, 3.5)], 5.0, 8.0, 1.0 / FPS)
    samples = [MS.sample(i / FPS, float(p[0]), float(p[1])) for i, p in enumerate(xy)]
    truth = 5.0
    out = MS.measure(samples, MS.KALMAN, {"measurement_sigma_m": 0.10,
                                          "acceleration_sigma": 10.0})
    true_peak = MS.measure(samples)["peak_speed_mps"]
    # the benchmark criterion (c): at least 80% of the true peak
    assert out["peak_speed_mps"] > 0.8 * true_peak, (out["peak_speed_mps"], true_peak)
    assert abs(out["distance_m"] - truth) / truth < 0.05, out["distance_m"]
    # the unphysical step reversal: documented, bounded, and still not flattened in speed
    step, x = [], 3.0
    for i in range(90):
        v = 5.0 if 30 <= i < 45 else (-5.0 if 45 <= i < 60 else 0.0)
        x += v / FPS
        step.append(MS.sample(i / FPS, x, 3.0))
    shortened = MS.measure(step, MS.KALMAN, {"measurement_sigma_m": 0.10,
                                             "acceleration_sigma": 10.0})
    assert 0.85 * 5.0 < shortened["distance_m"] < 5.0
    assert shortened["peak_speed_mps"] > 0.8 * 5.0


# ------------------------------------------------------------------ the recorded benchmark
def _record():
    path = os.path.join(ROOT, "evaluation", "results", "movement_smoothing.json")
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def test_13_the_recorded_benchmark_reproduces_the_defect_on_the_raw_sum():
    raw = _record()["held_out"][MS.RAW]
    assert raw["moving_mean_abs_relative_error"]["0.00"] == 0.0
    assert raw["moving_mean_abs_relative_error"]["0.05"] > 0.5
    assert raw["moving_mean_abs_relative_error"]["0.15"] > 2.0
    assert raw["stationary_15cm_m_per_10s"] > 50.0


def test_14_the_record_is_synthetic_uses_separate_seeds_and_claims_no_winner_it_lacks():
    record = _record()
    assert record["label"] == "SYNTHETIC_ONLY" and record["data_kind"] == "SYNTHETIC"
    tuning, held, second = (set(record["tuning_seeds"]), set(record["held_out_seeds"]),
                            set(record["round2"]["seeds"]))
    assert not tuning & held and not tuning & second and not held & second
    for block in (record["held_out"], record["round2"]["held_out"]):
        for method, row in block.items():
            assert row["acceptable"] == all(row["criteria"].values()), method
    listed = record["acceptable_methods"] + record["round2"]["acceptable_methods"]
    for method in listed:
        source = record["held_out"].get(method) or record["round2"]["held_out"][method]
        assert source["acceptable"]


def test_15_the_published_analytics_were_not_switched_to_an_estimator():
    """No estimator passed every criterion, so the product still publishes the raw sum."""
    source = open(os.path.join(ROOT, "src", "components", "player_performance.py"),
                  encoding="utf-8").read()
    assert "movement_smoothing" not in source
    record = _record()
    if not (record["acceptable_methods"] or record["round2"]["acceptable_methods"]):
        assert "movement_smoothing" not in source
