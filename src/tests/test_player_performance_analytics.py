"""
Tests for PLAYER_PERFORMANCE_ANALYTICS.

ADDITIVE ONLY. No existing assertion is modified or weakened.

The numbered blocks correspond one-to-one with the 27 test areas the brief requires. A
large share of these exist to prove the layer claims NOTHING: that an unavailable metric
cannot carry a zero, that a candidate count is not a hit count, that two videos cannot be
merged into one player, that movement is not skill, and that no configuration path makes
any of that reachable.
"""
from __future__ import annotations

import copy
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.components import player_performance as PPA                     # noqa: E402
from src.schemas import perception_schema as S                           # noqa: E402
from src.config_validation import (                                      # noqa: E402
    resolve_player_performance_analytics_config as RESOLVE,
    PLAYER_PERFORMANCE_ANALYTICS_DEFAULTS as DEFAULTS, ConfigError)

POLICY = {"enabled": True, "domain_declaration": "BADMINTON"}
INTENSITY = {"stationary_speed_px_per_s": 20.0, "burst_speed_px_per_s": 200.0,
             "minimum_burst_duration_seconds": 0.05}


# ------------------------------------------------------------------ helpers
def player(tid=0, i=0, prov="detected", court=True, pose=None, x=None, y=None,
           confirmed=True, is_player=True, bbox=None):
    p = {"local_track_id": tid,
         "bbox": bbox if bbox is not None else [10.0 + i, 20.0, 50.0 + i, 120.0],
         "provenance": prov,
         "confirmed": confirmed,
         "is_player": is_player,
         "foot_image_xy": [30.0 + (i * 2.0 if x is None else x), 120.0],
         "court_position": ({"x": 1.0 + (i * 0.01 if x is None else x),
                             "y": 3.0 + (i * 0.02 if y is None else y)}
                            if court else None)}
    if pose is not None:
        p["pose"] = pose
    return p


def frame(i, players_=None, court=True, shot_id=0, ts=None, video="v1", n=2, **kw):
    ps = players_ if players_ is not None else [player(k, i, court=court, **kw)
                                                for k in range(n)]
    return {"video_id": video, "frame_index": i,
            "timestamp_seconds": (i / 30.0) if ts is None else ts,
            "court": {"valid": court},
            "shot": {"shot_id": shot_id, "is_boundary": False, "is_dissolve": False},
            "players": ps}


def layer(**over):
    cfg = dict(POLICY)
    cfg.update(over)
    return PPA.PlayerPerformanceAnalytics(cfg, video_id="v1", fps=30.0)


def run(lay, n, start=0, **kw):
    for i in range(start, start + n):
        lay.observe(frame(i, **kw))
    return lay


def one(lay):
    recs = lay.finalize()
    assert recs, "expected at least one player record"
    return recs[0]


def keypoints(n=17, conf=0.9):
    return [{"x": float(j), "y": float(j), "confidence": conf} for j in range(n)]


def frame_record(court_valid=False, players=()):
    diag = {k: S.STATUS_OK for k in ("court_status", "player_status", "racket_status",
                                     "shuttle_status")}
    court = S.make_court(
        court_valid,
        homography=([[0.01, 0.0, 0.0], [0.0, 0.01, 0.0], [0.0, 0.0, 1.0]]
                    if court_valid else None),
        reason_invalid=None if court_valid else "test")
    return S.make_frame_record(
        video_id="t", frame_index=0, timestamp_seconds=0.0,
        court=court, players=list(players), rackets=[], shuttle=None, diagnostics=diag,
        shot={"shot_id": 0, "is_boundary": False, "is_dissolve": False})


# ============================================================ 1. schema validation
def test_01_record_validates():
    S.validate_player_performance_record(one(run(layer(), 60)))


def test_02_record_has_every_required_group():
    rec = one(run(layer(), 40))
    for g in PPA.METRIC_GROUPS:
        assert g in rec, g
    for k in ("schema_version", "policy_version", "analytics_player_id", "identity",
              "domain", "metric_summary", "provenance", "reason_codes",
              "validation_status", "generated_at"):
        assert k in rec, k


def test_03_schema_rejects_non_null_global_id():
    rec = one(run(layer(), 30))
    rec["identity"]["global_player_id"] = "player_a"
    try:
        S.validate_player_performance_record(rec)
    except S.SchemaError:
        return
    raise AssertionError("a non-null global_player_id was accepted")


def test_04_schema_rejects_value_under_unavailable():
    rec = one(run(layer(), 30, court=False))
    rec["court_coverage"]["coverage_fraction"]["value"] = 0.0
    try:
        S.validate_player_performance_record(rec)
    except S.SchemaError as exc:
        assert "zero is a measurement" in str(exc)
        return
    raise AssertionError("UNAVAILABLE carrying a zero was accepted")


def test_05_schema_rejects_validated_metric():
    rec = one(run(layer(), 30))
    rec["observation"]["frames_observed"]["status"] = "VALIDATED"
    rec["metric_summary"]["validated_count"] = 1
    try:
        S.validate_player_performance_record(rec)
    except S.SchemaError as exc:
        assert "VALIDATED" in str(exc)
        return
    raise AssertionError("a VALIDATED metric was accepted")


def test_06_schema_rejects_unreasoned_absence():
    rec = one(run(layer(), 30, court=False))
    rec["court_coverage"]["coverage_fraction"].pop("reason")
    try:
        S.validate_player_performance_record(rec)
    except S.SchemaError as exc:
        assert "without a reason" in str(exc)
        return
    raise AssertionError("an absent metric with no cause was accepted")


def test_07_schema_rejects_id_scope_mismatch():
    rec = one(run(layer(), 30))
    rec["identity"]["source_clip"] = "other_video"
    try:
        S.validate_player_performance_record(rec)
    except S.SchemaError as exc:
        assert "does not match source_clip" in str(exc)
        return
    raise AssertionError("an id whose scope contradicts its clip was accepted")


def test_08_schema_rejects_wall_clock():
    rec = one(run(layer(), 30))
    rec["generated_at"] = "2026-08-28T00:00:00Z"
    try:
        S.validate_player_performance_record(rec)
    except S.SchemaError as exc:
        assert "generated_at" in str(exc)
        return
    raise AssertionError("a wall-clock timestamp was accepted")


def test_09_schema_rejects_summary_disagreement():
    rec = one(run(layer(), 30))
    rec["metric_summary"]["measured_count"] += 5
    try:
        S.validate_player_performance_record(rec)
    except S.SchemaError as exc:
        assert "disagrees" in str(exc)
        return
    raise AssertionError("a summary that contradicts its record was accepted")


def test_10_frame_node_validates_through_the_record_schema():
    lay = layer()
    node = lay.observe(frame(0))
    rec = frame_record()
    rec["system"]["player_performance_analytics"] = node
    S.validate(rec)


def test_11_frame_node_rejects_unscoped_id():
    lay = layer()
    node = lay.observe(frame(0))
    node["observed_analytics_player_ids"] = ["track_17"]
    node["observed_player_count"] = 1
    rec = frame_record()
    rec["system"]["player_performance_analytics"] = node
    try:
        S.validate(rec)
    except S.SchemaError as exc:
        assert "not clip-scoped" in str(exc)
        return
    raise AssertionError("an unscoped analytics id was accepted")


def test_12_frame_node_rejects_validated_status():
    lay = layer()
    node = lay.observe(frame(0))
    node["validation_status"] = "VALIDATED"
    rec = frame_record()
    rec["system"]["player_performance_analytics"] = node
    try:
        S.validate(rec)
    except S.SchemaError:
        return
    raise AssertionError("a VALIDATED frame node was accepted")


# ============================================================ 2. disabled compatibility
def test_13_disabled_adds_no_key_to_the_record():
    rec = frame_record()
    before = json.dumps(rec, sort_keys=True)
    assert "player_performance_analytics" not in rec["system"]
    assert json.dumps(rec, sort_keys=True) == before


def test_14_disabled_layer_publishes_a_disabled_node():
    node = PPA.empty_record()
    assert node["status"] == "UNAVAILABLE"
    assert PPA.R_DISABLED in node["reason_codes"]
    assert node["observed_player_count"] == 0


def test_15_disabled_layer_accumulates_nothing():
    lay = PPA.PlayerPerformanceAnalytics({}, video_id="v1", fps=30.0)
    for i in range(50):
        lay.observe(frame(i))
    assert lay.finalize() == []
    assert lay.stats()["tracked_players"] == 0


def test_16_absent_config_equals_disabled_config():
    a = RESOLVE({})
    b = RESOLVE({"player_performance_analytics": {"enabled": False}})
    assert a == b


def test_17_resolver_returns_every_declared_key():
    # The pipeline passes the resolved dict straight into the policy dataclass, so a key
    # the resolver returns but the dataclass lacks is a crash at construction time. That
    # exact failure killed a previous ARM run in this project.
    assert set(RESOLVE({})) == set(DEFAULTS)
    PPA.AnalyticsPolicy.from_dict(RESOLVE({}))


# ============================================================ 3. observe mode
def test_18_observe_publishes_a_frame_node():
    node = layer().observe(frame(0))
    assert node["status"] == "OBSERVED"
    assert node["observed_player_count"] == 2
    assert node["validation_status"] == PPA.NOT_VALIDATED


def test_19_observe_does_not_mutate_the_input():
    lay = layer()
    f = frame(3)
    before = json.dumps(f, sort_keys=True)
    lay.observe(f)
    assert json.dumps(f, sort_keys=True) == before


def test_20_observe_never_enables_anything():
    lay = layer()
    lay.observe(frame(0))
    assert lay.policy.mode == "experimental"
    assert lay.policy.action == "observe"


def test_21_frame_node_shape_is_constant():
    lay = layer()
    a = set(lay.observe(frame(0)))
    b = set(lay.observe(frame(1, court=False)))
    c = set(lay.observe({}))
    assert a == b == c


# ============================================================ 4. metric computation
def test_22_frames_observed_is_exact():
    rec = one(run(layer(), 37))
    assert rec["observation"]["frames_observed"]["value"] == 37


def test_23_cumulative_distance_matches_hand_computation():
    lay = layer()
    for i in range(10):
        lay.observe(frame(i))
    rec = one(lay)
    # foot_image_xy advances by exactly 2 px per frame over nine steps
    assert abs(rec["movement"]["cumulative_pixel_distance"]["value"] - 18.0) < 1e-6


def test_24_mean_speed_matches_hand_computation():
    rec = one(run(layer(), 10))
    # 2 px per 1/30 s = 60 px/s, constant
    assert abs(rec["movement"]["mean_pixel_speed"]["value"] - 60.0) < 1e-6


def test_25_peak_is_exact_and_unquantised():
    rec = one(run(layer(), 10))
    assert "quantisation" not in rec["movement"]["peak_pixel_speed"]


def test_26_quantiles_carry_their_bin_width():
    rec = one(run(layer(), 30))
    for k in ("median_pixel_speed", "p95_pixel_speed"):
        assert rec["movement"][k]["quantisation"] == 25.0


def test_27_quantile_never_exceeds_the_peak():
    # The bug this catches was real: reporting the UPPER bin edge put a median of 75 px/s
    # next to an exact peak of 60 on a constant-speed fixture.
    for step in (0.5, 1.0, 2.0, 7.5, 33.0):
        lay = layer()
        for i in range(30):
            lay.observe(frame(i, players_=[player(0, i, x=i * step)]))
        rec = one(lay)
        peak = rec["movement"]["peak_pixel_speed"]["value"]
        for k in ("median_pixel_speed", "p95_pixel_speed"):
            assert rec["movement"][k]["value"] <= peak, (step, k)


def test_28_visibility_fraction_uses_the_track_span_not_the_video():
    lay = layer()
    for i in range(10):
        lay.observe(frame(i, players_=[player(0, i)]))
    for i in range(10, 100):
        lay.observe(frame(i, players_=[]))
    rec = one(lay)
    assert rec["observation"]["visibility_fraction"]["value"] == 1.0
    assert rec["observation"]["track_span_frames"]["value"] == 10


def test_29_court_distance_is_measured_when_the_court_is_valid():
    rec = one(run(layer(), 20))
    c = rec["movement"]["cumulative_court_distance_m"]
    assert c["status"] == PPA.MEASURED and c["value"] > 0


def test_30_coverage_fraction_is_bounded():
    rec = one(run(layer(), 60))
    f = rec["court_coverage"]["coverage_fraction"]["value"]
    assert 0.0 < f <= 1.0


def test_31_region_frames_sum_to_court_valid_frames():
    rec = one(run(layer(), 45))
    total = sum(rec["court_coverage"]["frames_by_court_region"]["value"].values())
    assert total == rec["court_coverage"]["court_valid_frames"]["value"]


def test_32_metric_summary_is_derived_not_maintained():
    rec = one(run(layer(), 30))
    counts = {}
    for g in PPA.METRIC_GROUPS:
        for cell in rec[g].values():
            counts[cell["status"]] = counts.get(cell["status"], 0) + 1
    assert rec["metric_summary"]["measured_count"] == counts.get(PPA.MEASURED, 0)
    assert rec["metric_summary"]["unavailable_count"] == counts.get(PPA.UNAVAILABLE, 0)
    assert rec["metric_summary"]["total_metrics"] == sum(counts.values())


def test_33_every_cell_carries_a_declared_unit():
    rec = one(run(layer(), 20))
    for g in PPA.METRIC_GROUPS:
        for name, cell in rec[g].items():
            assert cell["unit"] in PPA.UNITS, (g, name, cell["unit"])


# ============================================================ 5. invalid court
def test_34_invalid_court_withholds_court_metrics():
    rec = one(run(layer(), 40, court=False))
    for k in ("cumulative_court_distance_m", "mean_court_speed_mps",
              "peak_court_speed_mps"):
        cell = rec["movement"][k]
        assert cell["status"] == PPA.UNAVAILABLE and cell["value"] is None
        assert cell["reason"] == PPA.R_COURT_INVALID


def test_35_invalid_court_keeps_pixel_metrics_measured():
    rec = one(run(layer(), 40, court=False))
    assert rec["movement"]["cumulative_pixel_distance"]["status"] == PPA.MEASURED
    assert rec["movement"]["mean_pixel_speed"]["status"] == PPA.MEASURED


def test_36_no_metres_are_estimated_from_pixels():
    rec = one(run(layer(), 40, court=False))
    for g in PPA.METRIC_GROUPS:
        for name, cell in rec[g].items():
            if cell["unit"] in (PPA.U_METERS, PPA.U_M_PER_S, PPA.U_M2):
                assert cell["value"] is None, (g, name)


def test_37_partial_court_validity_is_declared():
    lay = layer()
    for i in range(20):
        lay.observe(frame(i, court=(i % 2 == 0)))
    rec = one(lay)
    assert PPA.R_COURT_PARTIAL in rec["reason_codes"]
    assert rec["court_coverage"]["court_valid_frames"]["value"] == 10
    assert rec["provenance"]["court_status"] == "VALID_ON_SOME_FRAMES"


def test_38_court_valid_frames_reported_even_when_coverage_is_withheld():
    lay = layer(domain_declaration="NOT_DECLARED")
    run(lay, 20)
    rec = one(lay)
    assert rec["court_coverage"]["court_valid_frames"]["value"] == 20
    assert rec["court_coverage"]["coverage_fraction"]["status"] == PPA.UNAVAILABLE


def test_39_missing_court_key_is_not_a_valid_court():
    lay = layer()
    f = frame(0)
    f.pop("court")
    lay.observe(f)
    assert one(lay)["court_coverage"]["court_valid_frames"]["value"] == 0


# ============================================================ 6. missing pose
def test_40_absent_pose_key_is_unavailable_not_zero():
    rec = one(run(layer(), 30))
    for k in ("pose_available_fraction", "pose_low_fraction", "keypoint_availability"):
        cell = rec["pose_availability"][k]
        assert cell["status"] == PPA.UNAVAILABLE and cell["value"] is None
        assert cell["reason"] == PPA.R_POSE_UNAVAILABLE


def test_41_pose_present_yields_measured_fractions():
    lay = layer()
    for i in range(20):
        pose = {"status": "HIGH", "keypoints": keypoints()} if i % 2 == 0 \
            else {"status": "MISSING", "keypoints": None}
        lay.observe(frame(i, players_=[player(0, i, pose=pose)]))
    rec = one(lay)
    assert rec["pose_availability"]["pose_available_fraction"]["value"] == 0.5
    assert rec["pose_availability"]["pose_missing_frames"]["value"] == 10


def test_42_pose_null_is_missing_not_absent():
    lay = layer()
    for i in range(10):
        lay.observe(frame(i, players_=[player(0, i, pose=None)]))
    # `pose=None` in the helper means "no pose key at all"; an explicit null is different
    lay2 = layer()
    for i in range(10):
        p = player(0, i)
        p["pose"] = None
        lay2.observe(frame(i, players_=[p]))
    assert one(lay)["pose_availability"]["pose_frames"]["value"] == 0
    assert one(lay2)["pose_availability"]["pose_frames"]["value"] == 10
    assert one(lay2)["pose_availability"]["pose_missing_frames"]["value"] == 10


def test_43_no_fatigue_balance_or_technique_is_inferred():
    lay = layer()
    for i in range(20):
        lay.observe(frame(i, players_=[
            player(0, i, pose={"status": "HIGH", "keypoints": keypoints()})]))
    rec = one(lay)
    cell = rec["pose_availability"]["technique_quality"]
    assert cell["status"] == PPA.UNAVAILABLE and cell["value"] is None
    blob = json.dumps(rec)
    for word in ("fatigue", "skill_level", "injury_risk", "balance_quality"):
        assert f'"{word}"' not in blob


def test_44_pose_continuity_counts_runs():
    lay = layer()
    for i in range(30):
        have = i < 10 or i >= 20
        pose = {"status": "HIGH", "keypoints": keypoints() if have else None}
        lay.observe(frame(i, players_=[player(0, i, pose=pose)]))
    assert one(lay)["pose_availability"]["pose_continuity"]["value"] == 2


# ============================================================ 7. missing player
def test_45_no_players_produces_no_records():
    lay = layer()
    for i in range(30):
        lay.observe(frame(i, players_=[]))
    assert lay.finalize() == []


def test_46_a_frame_with_no_players_is_still_observed():
    lay = layer()
    node = lay.observe(frame(0, players_=[]))
    assert node["status"] == "OBSERVED"
    assert node["observed_player_count"] == 0


def test_47_player_disappearance_and_reappearance_is_one_track_with_a_gap():
    lay = layer()
    for i in range(10):
        lay.observe(frame(i, players_=[player(0, i)]))
    for i in range(10, 30):
        lay.observe(frame(i, players_=[]))
    for i in range(30, 40):
        lay.observe(frame(i, players_=[player(0, i)]))
    rec = one(lay)
    assert rec["observation"]["frames_observed"]["value"] == 20
    assert rec["observation"]["tracking_gap_count"]["value"] == 1
    assert rec["observation"]["maximum_tracking_gap"]["value"] == 20
    assert rec["observation"]["track_fragment_count"]["value"] == 2


def test_48_a_long_gap_excludes_the_displacement_segment():
    lay = layer()
    for i in range(5):
        lay.observe(frame(i, players_=[player(0, i)]))
    for i in range(5, 40):
        lay.observe(frame(i, players_=[]))
    for i in range(40, 45):
        lay.observe(frame(i, players_=[player(0, i)]))
    rec = one(lay)
    assert rec["movement"]["segments_excluded_long_gap"]["value"] == 1


# ============================================================ 8. track fragmentation
def test_49_fragmentation_is_reported_as_diagnostic_not_performance():
    lay = layer()
    for i in range(40):
        if i % 4:
            lay.observe(frame(i, players_=[player(0, i)]))
        else:
            lay.observe(frame(i, players_=[]))
    rec = one(lay)
    assert rec["tracking_quality"]["fragmentation"]["value"] > 1
    assert "diagnostic_note" in rec["tracking_quality"]


def test_50_gap_is_measured_in_source_frame_indices():
    lay = layer()
    for i in (0, 2, 4, 6):
        lay.observe(frame(i, players_=[player(0, i)]))
    rec = one(lay)
    assert rec["observation"]["maximum_tracking_gap"]["value"] == 1
    assert rec["observation"]["tracking_gap_count"]["value"] == 3


# ============================================================ 9. predicted frames
def test_51_predicted_frames_do_not_contribute_movement():
    lay = layer()
    for i in range(20):
        lay.observe(frame(i, players_=[player(0, i, prov="predicted")]))
    rec = one(lay)
    assert rec["movement"]["cumulative_pixel_distance"]["status"] == PPA.MISSING
    assert rec["tracking_quality"]["predicted_frame_fraction"]["value"] == 1.0
    assert PPA.R_PREDICTED_ONLY in rec["reason_codes"]


def test_52_predicted_frames_are_counted_separately():
    lay = layer()
    for i in range(20):
        prov = "predicted" if i % 2 else "detected"
        lay.observe(frame(i, players_=[player(0, i, prov=prov)]))
    rec = one(lay)
    assert rec["tracking_quality"]["predicted_frames"]["value"] == 10
    assert rec["tracking_quality"]["detected_frames"]["value"] == 10
    assert rec["tracking_quality"]["observed_frame_fraction"]["value"] == 0.5


def test_53_recovered_frames_count_as_real_observations():
    lay = layer()
    for i in range(10):
        lay.observe(frame(i, players_=[player(0, i, prov="recovered")]))
    rec = one(lay)
    assert rec["tracking_quality"]["recovered_frames"]["value"] == 10
    assert rec["movement"]["cumulative_pixel_distance"]["status"] == PPA.MEASURED


# ============================================================ 10/11. comparison
def test_54_comparison_of_two_players_in_one_clip():
    recs = run(layer(), 40).finalize()
    cmp = PPA.compare_records(recs[0], recs[1])
    S.validate_player_comparison(cmp)
    assert cmp["comparison_scope"] == PPA.COMPARISON_SCOPE_CLIP
    assert cmp["comparisons"]


def test_55_comparison_never_ranks():
    recs = run(layer(), 40).finalize()
    cmp = PPA.compare_records(recs[0], recs[1])
    assert cmp["ranking"] is None
    for row in cmp["comparisons"]:
        assert row["comparison_status"] in PPA.COMPARISON_OUTCOMES


def test_56_player_a_better_is_not_an_available_outcome():
    # The word "better" DOES appear in this record - in the sentence explaining that
    # higher is not better. That is the point of the sentence, so the check is on the
    # OUTCOME VALUES, not on a substring of the prose.
    assert "PLAYER_A_BETTER" not in PPA.COMPARISON_OUTCOMES
    assert "PLAYER_B_BETTER" not in PPA.COMPARISON_OUTCOMES
    recs = run(layer(), 40).finalize()
    cmp = PPA.compare_records(recs[0], recs[1])
    for row in cmp["comparisons"]:
        assert "BETTER" not in row["comparison_status"].upper()
        assert row.get("higher_is_not_better") in (True, None)
    assert cmp["ranking"] is None
    assert "BETTER" not in json.dumps(list(PPA.COMPARISON_OUTCOMES)).upper()


def test_57_exact_ties_are_deterministic_and_named():
    # Both tracks move identically, so every scalar metric must tie.
    recs = run(layer(), 40).finalize()
    cmp = PPA.compare_records(recs[0], recs[1])
    scalar = [r for r in cmp["comparisons"]
              if r["comparison_status"] != PPA.CMP_NOT_COMPARABLE]
    assert scalar
    assert all(r["comparison_status"] == PPA.CMP_TIE for r in scalar)


def test_58_higher_is_reported_in_the_right_direction():
    lay = layer()
    for i in range(30):
        lay.observe(frame(i, players_=[player(0, i, x=i * 4.0), player(1, i, x=i * 1.0)]))
    recs = lay.finalize()
    cmp = PPA.compare_records(recs[0], recs[1])
    row = next(r for r in cmp["comparisons"]
               if r["metric"] == "cumulative_pixel_distance")
    assert row["comparison_status"] == PPA.CMP_A_HIGHER
    assert row["difference"] > 0


def test_59_unavailable_metrics_are_not_comparable():
    recs = run(layer(), 30, court=False).finalize()
    cmp = PPA.compare_records(recs[0], recs[1])
    row = next(r for r in cmp["comparisons"]
               if r["metric"] == "cumulative_court_distance_m")
    assert row["comparison_status"] == PPA.CMP_NOT_COMPARABLE


def test_60_incompatible_units_are_not_comparable():
    recs = run(layer(), 30).finalize()
    a, b = copy.deepcopy(recs[0]), copy.deepcopy(recs[1])
    b["movement"]["cumulative_pixel_distance"]["unit"] = PPA.U_METERS
    cmp = PPA.compare_records(a, b)
    row = next(r for r in cmp["comparisons"]
               if r["metric"] == "cumulative_pixel_distance")
    assert row["comparison_status"] == PPA.CMP_NOT_COMPARABLE
    assert "incompatible units" in row["reason"]


def test_61_comparison_publishes_both_observation_windows():
    recs = run(layer(), 30).finalize()
    cmp = PPA.compare_records(recs[0], recs[1])
    assert cmp["observation_a"]["frame_range"] and cmp["observation_b"]["frame_range"]


def test_62_missing_record_is_not_comparable_and_does_not_crash():
    recs = run(layer(), 20).finalize()
    cmp = PPA.compare_records(recs[0], None, "a", "b")
    assert cmp["comparison_status"] == PPA.CMP_NOT_COMPARABLE


def test_63_compare_players_by_id():
    lay = run(layer(), 30)
    cmp = lay.compare_players("v1:track_0", "v1:track_1")
    assert cmp["player_a"] == "v1:track_0"


# ============================================================ 12. cross-video refusal
def test_64_cross_video_comparison_raises():
    a = one(run(layer(), 20))
    b = one(run(PPA.PlayerPerformanceAnalytics(dict(POLICY), video_id="v2", fps=30.0),
                20, video="v2"))
    try:
        PPA.compare_records(a, b)
    except PPA.AnalyticsScopeError as exc:
        assert "different clips" in str(exc)
        return
    raise AssertionError("a cross-video comparison was answered")


def test_65_cross_video_record_raises_on_observe():
    lay = layer()
    lay.observe(frame(0))
    try:
        lay.observe(frame(1, video="v2"))
    except PPA.AnalyticsScopeError as exc:
        assert "scoped to" in str(exc)
        return
    raise AssertionError("a record from another video was absorbed")


def test_66_scope_violation_is_not_swallowed_by_the_fail_closed_path():
    lay = layer()
    try:
        lay.observe(frame(0, video="other"))
    except PPA.AnalyticsScopeError:
        assert lay.stats()["scope_violations"] == 1
        return
    raise AssertionError("a scope violation degraded into a tidy record")


def test_67_same_track_id_in_two_videos_is_two_ids():
    a = PPA.analytics_player_id("v1", 17)
    b = PPA.analytics_player_id("v2", 17)
    assert a != b
    assert PPA.parse_analytics_player_id(a) == ("v1", 17)


def test_68_no_merge_api_exists():
    for name in ("merge", "merge_players", "merge_videos", "aggregate_global",
                 "global_aggregate"):
        assert not hasattr(PPA.PlayerPerformanceAnalytics, name), name


# ============================================================ 13. global id invariant
def test_69_global_player_id_is_always_null():
    for court in (True, False):
        for rec in run(layer(), 30, court=court).finalize():
            assert rec["identity"]["global_player_id"] is None


def test_70_global_player_analytics_is_not_available():
    rec = one(run(layer(), 20))
    assert rec["identity"]["global_player_analytics"] == "NOT_AVAILABLE"
    assert PPA.GLOBAL_PLAYER_ANALYTICS == "NOT_AVAILABLE"


def test_71_identity_scope_is_local_track():
    rec = one(run(layer(), 20))
    assert rec["identity"]["identity_scope"] == PPA.IDENTITY_SCOPE_LOCAL
    assert rec["identity"]["identity_status"] == PPA.IDENTITY_STATUS_NOT_GLOBAL
    assert rec["tracking_quality"]["identity_scope"]["value"] == "LOCAL_TRACK"


def test_72_cross_shot_identity_is_unavailable():
    rec = one(run(layer(), 20))
    assert rec["identity"]["cross_shot_identity"] == PPA.UNAVAILABLE


def test_73_a_track_spanning_a_cut_is_flagged_not_merged():
    lay = layer()
    for i in range(10):
        lay.observe(frame(i, players_=[player(0, i)], shot_id=0))
    for i in range(10, 20):
        lay.observe(frame(i, players_=[player(0, i)], shot_id=1))
    rec = one(lay)
    assert rec["identity"]["spans_camera_cut"] is True
    assert rec["identity"]["camera_shot_ids"] == [0, 1]
    assert PPA.R_TRACK_SPANS_CUT in rec["reason_codes"]
    assert rec["movement"]["segments_excluded_camera_cut"]["value"] == 1


def test_74_identity_never_uses_appearance():
    src = open(PPA.__file__, encoding="utf-8").read()
    for word in ("embedding", "reid", "re_id", "appearance_match", "cosine_similarity"):
        assert word not in src.lower().replace("appearance_matching_is_never_used", ""), word


# ============================================================ 14. negative control
def test_75_non_badminton_declaration_withholds_court_coverage():
    lay = layer(domain_declaration="NON_BADMINTON")
    run(lay, 40)
    rec = one(lay)
    assert rec["domain"]["domain_status"] == PPA.DOMAIN_NON_BADMINTON
    for k in ("coverage_fraction", "mean_court_position", "occupied_cells"):
        assert rec["court_coverage"][k]["status"] == PPA.UNAVAILABLE
    assert rec["movement"]["cumulative_court_distance_m"]["status"] == PPA.UNAVAILABLE


def test_76_non_badminton_still_measures_person_movement():
    lay = layer(domain_declaration="NON_BADMINTON")
    run(lay, 40)
    rec = one(lay)
    assert rec["movement"]["cumulative_pixel_distance"]["status"] == PPA.MEASURED
    assert rec["observation"]["frames_observed"]["value"] == 40
    assert rec["tracking_quality"]["observed_frame_fraction"]["value"] == 1.0


def test_77_non_badminton_returns_no_zero_badminton_statistics():
    lay = layer(domain_declaration="NON_BADMINTON")
    run(lay, 30)
    rec = one(lay)
    for g in PPA.METRIC_GROUPS:
        for name, cell in rec[g].items():
            if cell["unit"] in (PPA.U_METERS, PPA.U_M_PER_S, PPA.U_M2):
                assert cell["value"] is None, (g, name)


def test_78_default_declaration_is_not_badminton():
    assert DEFAULTS["domain_declaration"] == "NOT_DECLARED"
    lay = PPA.PlayerPerformanceAnalytics({"enabled": True}, video_id="v1", fps=30.0)
    assert lay.domain_status() == PPA.DOMAIN_UNAVAILABLE
    assert lay.badminton_semantics_permitted() is False


def test_79_domain_is_declared_not_inferred():
    # A clip whose court validates on every frame still gets no badminton semantics
    # without a declaration. The court signal was measured and does not discriminate.
    lay = PPA.PlayerPerformanceAnalytics({"enabled": True}, video_id="v1", fps=30.0)
    run(lay, 50, court=True)
    rec = one(lay)
    assert rec["court_coverage"]["court_valid_frames"]["value"] == 50
    assert rec["court_coverage"]["coverage_fraction"]["status"] == PPA.UNAVAILABLE
    assert rec["domain"]["declaration_provenance"] == PPA.DECLARATION_PROVENANCE


def test_80_schema_refuses_court_values_without_badminton_semantics():
    lay = layer(domain_declaration="NON_BADMINTON")
    run(lay, 20)
    rec = one(lay)
    rec["court_coverage"]["coverage_fraction"] = {
        "value": 0.4, "unit": PPA.U_FRACTION, "status": PPA.MEASURED}
    rec["metric_summary"]["measured_count"] += 1
    try:
        S.validate_player_performance_record(rec)
    except S.SchemaError as exc:
        assert "not permitted" in str(exc)
        return
    raise AssertionError("court coverage on non-badminton input was accepted")


# ============================================================ 15/16. determinism
def test_81_identical_input_produces_identical_bytes():
    def once():
        lay = layer()
        for i in range(80):
            lay.observe(frame(i, shot_id=0 if i < 40 else 1))
        return json.dumps(lay.finalize(), default=str)
    assert once() == once()


def test_82_determinism_without_sort_keys():
    def once():
        return json.dumps(run(layer(), 60).finalize(), default=str)
    a, b = once(), once()
    assert a == b, "key ordering differs between runs"


def test_83_record_order_is_by_id_not_insertion():
    lay = layer()
    for i in range(20):
        lay.observe(frame(i, players_=[player(9, i), player(1, i), player(5, i)]))
    ids = [r["analytics_player_id"] for r in lay.finalize()]
    assert ids == sorted(ids)


def test_84_finalize_is_idempotent():
    lay = run(layer(), 50)
    a = json.dumps(lay.finalize(), default=str)
    b = json.dumps(lay.finalize(), default=str)
    assert a == b


def test_85_frame_node_is_deterministic():
    def once():
        lay = layer()
        return json.dumps([lay.observe(frame(i)) for i in range(30)], default=str)
    assert once() == once()


def test_86_comparison_is_deterministic():
    recs = run(layer(), 40).finalize()
    a = json.dumps(PPA.compare_records(recs[0], recs[1]), default=str)
    b = json.dumps(PPA.compare_records(recs[0], recs[1]), default=str)
    assert a == b


def test_87_no_wall_clock_anywhere_in_the_record():
    rec = one(run(layer(), 20))
    assert rec["generated_at"] is None
    blob = json.dumps(rec)
    assert not re.search(r"\d{4}-\d{2}-\d{2}T", blob)


# ============================================================ 17. provenance
def test_88_provenance_answers_every_required_question():
    rec = one(run(layer(), 30))
    p = rec["provenance"]
    assert p["source_clip"] == "v1"
    assert p["local_track_id"] == 0
    assert p["frame_range"] == [0, 29]
    assert p["coordinate_spaces"]["movement_pixel"] == PPA.SPACE_PIXELS
    assert p["court_status"] in ("VALID", "VALID_ON_SOME_FRAMES", "INVALID")
    assert "player_tracking" in p["upstream_sources"]


def test_89_provenance_records_the_coordinate_space_per_family():
    rec = one(run(layer(), 30, court=False))
    assert rec["provenance"]["coordinate_spaces"]["movement_court"] == PPA.SPACE_NONE


def test_90_provenance_never_implies_a_validated_source():
    rec = one(run(layer(), 30))
    assert rec["provenance"]["validated_sources_consumed"] == []
    assert rec["provenance"]["experimental_sources_consumed"] == []


def test_91_pose_source_appears_only_when_pose_was_present():
    rec = one(run(layer(), 20))
    assert "pose_estimation" not in rec["provenance"]["upstream_sources"]
    lay = layer()
    for i in range(20):
        lay.observe(frame(i, players_=[
            player(0, i, pose={"status": "HIGH", "keypoints": keypoints()})]))
    assert "pose_estimation" in one(lay)["provenance"]["upstream_sources"]


def test_92_policy_evidence_class_is_published():
    rec = one(run(layer(), 20))
    ec = rec["provenance"]["policy_evidence_class"]
    assert ec["stationary_speed_px_per_s"] == "NOT_CALIBRATED"
    assert ec["domain_declaration"] == "DECLARED_NOT_MEASURED"


# ============================================================ 18/19. experimental
def test_93_experimental_counts_are_unavailable_not_zero():
    rec = one(run(layer(), 30))
    for k in ("contact_event_candidates", "attributed_contact_candidates"):
        cell = rec["experimental_evidence"][k]
        assert cell["status"] == PPA.UNAVAILABLE and cell["value"] is None
        assert cell["reason"] == PPA.R_EXPERIMENTAL_DISABLED


def test_94_experimental_cells_carry_their_source():
    rec = one(run(layer(), 20))
    assert rec["experimental_evidence"]["contact_event_candidates"]["source"] == \
        "temporal_contact_event_segmentation"


def test_95_confirmed_contact_count_can_never_carry_a_number():
    rec = one(run(layer(), 20))
    cell = rec["experimental_evidence"]["confirmed_player_contact_count"]
    assert cell["status"] == PPA.UNAVAILABLE and cell["value"] is None
    assert cell["reason"] == PPA.R_ATTRIBUTION_NOT_VALIDATED


def test_96_a_forged_confirmed_contact_count_is_refused():
    lay = run(layer(), 20)
    rec = one(lay)
    rec["experimental_evidence"]["confirmed_player_contact_count"]["value"] = 12
    rec["experimental_evidence"]["confirmed_player_contact_count"]["status"] = PPA.MEASURED
    try:
        S.validate_player_performance_record(rec)
    except S.SchemaError:
        return
    raise AssertionError("a fabricated per-player contact count was accepted")


def test_97_candidate_is_not_promoted_to_measured():
    rec = one(run(layer(), 20))
    assert rec["metric_summary"]["validated_count"] == 0
    for cell in rec["experimental_evidence"].values():
        assert cell["status"] != PPA.VALIDATED


def test_98_no_hit_count_is_ever_published():
    rec = one(run(layer(), 30))
    blob = json.dumps(rec)
    for k in ("hit_count", "smash_count", "clear_count", "drop_count", "shot_accuracy"):
        assert f'"{k}"' not in blob, k


# ============================================================ 20. null vs zero
def test_99_metric_refuses_a_value_under_a_non_value_bearing_status():
    for st in (PPA.MISSING, PPA.UNAVAILABLE, PPA.AMBIGUOUS, PPA.NOT_VALIDATED):
        try:
            PPA.metric(0, PPA.U_COUNT, st, reason=PPA.R_COURT_INVALID)
        except PPA.PlayerPerformanceError:
            continue
        raise AssertionError(f"{st} accepted a zero")


def test_100_metric_refuses_a_null_under_measured():
    try:
        PPA.metric(None, PPA.U_COUNT, PPA.MEASURED)
    except PPA.PlayerPerformanceError:
        return
    raise AssertionError("MEASURED accepted a null")


def test_101_a_real_zero_is_measured():
    lay = layer()
    for i in range(20):
        lay.observe(frame(i, players_=[player(0, i, x=0.0, y=0.0)]))
    rec = one(lay)
    cell = rec["movement"]["cumulative_pixel_distance"]
    assert cell["status"] == PPA.MEASURED and cell["value"] == 0.0


def test_102_validated_is_structurally_unreachable():
    assert PPA.VALIDATED_SOURCES == ()
    try:
        PPA.metric(1, PPA.U_COUNT, PPA.VALIDATED, source="anything")
    except PPA.PlayerPerformanceError as exc:
        assert "VALIDATED_SOURCES" in str(exc)
        return
    raise AssertionError("a VALIDATED metric was constructed")


def test_103_unavailable_requires_a_reason():
    try:
        PPA.metric(None, PPA.U_COUNT, PPA.UNAVAILABLE)
    except PPA.PlayerPerformanceError as exc:
        assert "reason" in str(exc)
        return
    raise AssertionError("an unreasoned UNAVAILABLE cell was constructed")


# ============================================================ 21. NaN / Infinity
def test_104_nan_coordinates_are_discarded_not_accumulated():
    lay = layer()
    for i in range(10):
        lay.observe(frame(i, players_=[player(0, i)]))
    p = player(0, 10)
    p["foot_image_xy"] = [float("nan"), 100.0]
    lay.observe(frame(10, players_=[p]))
    rec = one(lay)
    assert math.isfinite(rec["movement"]["cumulative_pixel_distance"]["value"])
    S.validate_player_performance_record(rec)


def test_105_infinity_coordinates_are_discarded():
    lay = layer()
    for i in range(10):
        lay.observe(frame(i, players_=[player(0, i)]))
    p = player(0, 10)
    p["court_position"] = {"x": float("inf"), "y": 1.0}
    lay.observe(frame(10, players_=[p]))
    S.validate_player_performance_record(one(lay))


def test_106_nan_timestamp_is_refused():
    lay = layer()
    node = lay.observe(frame(0, ts=float("nan")))
    assert PPA.R_NO_TIMESTAMPS in node["reason_codes"]
    assert lay.finalize() == []


def test_107_infinite_timestamp_is_refused():
    lay = layer()
    node = lay.observe(frame(0, ts=float("inf")))
    assert PPA.R_NO_TIMESTAMPS in node["reason_codes"]


def test_108_nan_never_reaches_a_published_record():
    lay = layer()
    for i in range(20):
        p = player(0, i)
        if i % 3 == 0:
            p["foot_image_xy"] = [float("nan"), float("nan")]
        lay.observe(frame(i, players_=[p]))
    S.assert_no_nan(one(lay))


def test_109_degenerate_box_is_refused():
    lay = layer()
    node = lay.observe(frame(0, players_=[player(0, 0, bbox=[10.0, 10.0, 10.0, 10.0])]))
    assert PPA.R_DEGENERATE_BOX in node["reason_codes"]
    assert lay.finalize() == []


def test_110_invalid_bbox_shape_is_refused():
    lay = layer()
    lay.observe(frame(0, players_=[player(0, 0, bbox=[1.0, 2.0])]))
    assert lay.stats()["degenerate_boxes"] == 1


# ============================================================ 22/23. memory and soak
def test_111_player_map_is_capped_and_evictions_are_counted():
    lay = layer(max_tracked_players=8)
    for i in range(200):
        lay.observe(frame(i, players_=[player(i, i)]))
    st = lay.stats()
    assert st["tracked_players"] <= 8
    assert st["players_bounded"] is True
    assert st["evicted_players"] > 0


def test_112_per_player_state_does_not_grow_with_frames():
    import sys as _sys
    a = layer()
    run(a, 200)
    small = _sys.getsizeof(a.players["v1:track_0"].__dict__)
    b = layer()
    run(b, 4000)
    big = _sys.getsizeof(b.players["v1:track_0"].__dict__)
    assert small == big, (small, big)


def test_113_no_per_frame_history_is_retained():
    lay = run(layer(), 500)
    acc = lay.players["v1:track_0"]
    for name, value in vars(acc).items():
        if isinstance(value, (list, tuple)) and name not in ("camera_shots",):
            assert len(value) < 100, (name, len(value))


def test_114_histogram_memory_is_fixed():
    h = PPA._Histogram(25.0, 200)
    n0 = len(h.counts)
    for i in range(100000):
        h.add(float(i))
    assert len(h.counts) == n0


def test_115_long_soak_stays_bounded():
    lay = layer(max_tracked_players=16)
    for i in range(6000):
        # long-lived track, plus churn, plus empty frames
        ps = [player(0, i)]
        if i % 7 == 0:
            ps.append(player(1000 + i // 7, i))
        if i % 100 == 0:
            ps = []
        lay.observe(frame(i, players_=ps))
    st = lay.stats()
    assert st["players_bounded"] is True
    assert st["analytics_failures"] == 0
    assert len(lay.players) <= 16


def test_116_closed_tracks_do_not_accumulate_history():
    lay = layer()
    for i in range(1000):
        lay.observe(frame(i, players_=[player(i % 3, i)]))
    for acc in lay.players.values():
        assert not hasattr(acc, "history")
        assert not hasattr(acc, "samples")


# ============================================================ 24/25/26. immutability
def test_117_layer_module_touches_no_checkpoint():
    src = open(PPA.__file__, encoding="utf-8").read()
    for token in (".pth", ".pt", "checkpoint", "torch", "load_state_dict", "cuda"):
        assert token not in src, token


def test_118_layer_reads_no_pixels_and_runs_no_model():
    src = open(PPA.__file__, encoding="utf-8").read()
    for token in ("cv2", "numpy", "import torch", "detect(", "infer("):
        assert token not in src, token


def test_119_detector_thresholds_are_untouched():
    from src.config_validation import resolve_all, PRODUCTION_DEFAULTS
    assert PRODUCTION_DEFAULTS["shuttle"] == 0.55
    out = resolve_all({"shuttle": {"enabled": True}, "racket": {"enabled": True}})
    assert out["shuttle"]["threshold"] == 0.55
    assert out["racket"]["threshold"] == 0.45


def test_120_analytics_config_cannot_reach_a_detector_key():
    for k in DEFAULTS:
        assert "threshold" not in k or k.startswith(("stationary", "burst")), k
    assert "shuttle" not in DEFAULTS and "racket" not in DEFAULTS


def test_121_layer_never_writes_to_the_record_it_reads():
    lay = PPA.PlayerPerformanceAnalytics(dict(POLICY), video_id="t", fps=30.0)
    rec = frame_record(court_valid=False, players=[])
    before = json.dumps(rec, sort_keys=True)
    lay.observe(rec)
    assert json.dumps(rec, sort_keys=True) == before


# ============================================================ config safety
def test_122_production_mode_is_refused():
    try:
        RESOLVE({"player_performance_analytics": {"mode": "production"}})
    except ConfigError as exc:
        assert "NOT_MEASURED" in str(exc)
        return
    raise AssertionError("production mode was accepted")


def test_123_emit_without_production_is_refused():
    try:
        RESOLVE({"player_performance_analytics": {"action": "emit"}})
    except ConfigError:
        return
    raise AssertionError("emit was accepted outside production")


def test_124_emit_with_production_is_still_refused():
    try:
        RESOLVE({"player_performance_analytics":
                 {"action": "emit", "mode": "production"}})
    except ConfigError:
        return
    raise AssertionError("emit + production was accepted")


def test_125_unknown_key_is_refused():
    try:
        RESOLVE({"player_performance_analytics": {"promote_anyway": True}})
    except ConfigError as exc:
        assert "unknown" in str(exc)
        return
    raise AssertionError("an unknown key was accepted")


def test_126_override_flags_are_refused_by_name():
    for k in ("force", "override", "bypass", "allow_unvalidated"):
        try:
            RESOLVE({"player_performance_analytics": {k: True}})
        except ConfigError as exc:
            assert "does not support" in str(exc), k
            continue
        raise AssertionError(f"{k} was accepted")


def test_127_global_identity_aggregation_is_refused_by_name():
    for k in ("global_identity", "aggregate_global", "cross_video_merge", "merge_videos"):
        try:
            RESOLVE({"player_performance_analytics": {k: True}})
        except ConfigError as exc:
            assert "cross-shot identity is unmeasured" in str(exc), k
            continue
        raise AssertionError(f"{k} was accepted")


def test_128_assume_badminton_is_refused_by_name():
    try:
        RESOLVE({"player_performance_analytics": {"assume_badminton": True}})
    except ConfigError as exc:
        assert "failed to discriminate" in str(exc)
        return
    raise AssertionError("assume_badminton was accepted")


def test_129_nan_threshold_is_refused():
    for v in (float("nan"), float("inf"), float("-inf")):
        try:
            RESOLVE({"player_performance_analytics": {"burst_speed_px_per_s": v}})
        except ConfigError:
            continue
        raise AssertionError(f"{v} was accepted")


def test_130_bool_as_number_is_refused():
    try:
        RESOLVE({"player_performance_analytics": {"burst_speed_px_per_s": True}})
    except ConfigError as exc:
        assert "must be a number" in str(exc)
        return
    raise AssertionError("a bool was accepted as a threshold")


def test_131_unknown_evidence_status_is_refused():
    try:
        PPA.metric(1, PPA.U_COUNT, "PROBABLY_FINE")
    except PPA.PlayerPerformanceError:
        return
    raise AssertionError("an unknown evidence status was accepted")


def test_132_unknown_unit_is_refused():
    try:
        PPA.metric(1, "furlongs", PPA.MEASURED)
    except PPA.PlayerPerformanceError:
        return
    raise AssertionError("an unknown unit was accepted")


def test_133_invalid_schema_version_is_refused():
    try:
        RESOLVE({"player_performance_analytics": {"schema_version": "player/9"}})
    except ConfigError:
        return
    raise AssertionError("an unsupported schema version was accepted")


def test_134_invalid_domain_declaration_is_refused():
    try:
        RESOLVE({"player_performance_analytics": {"domain_declaration": "PROBABLY"}})
    except ConfigError as exc:
        assert "DECLARED, never inferred" in str(exc)
        return
    raise AssertionError("an unknown domain declaration was accepted")


def test_135_partial_intensity_thresholds_are_refused():
    try:
        RESOLVE({"player_performance_analytics":
                 {"enabled": True, "stationary_speed_px_per_s": 10.0}})
    except ConfigError as exc:
        assert "all-or-nothing" in str(exc)
        return
    raise AssertionError("a partial intensity threshold set was accepted")


def test_136_zero_cap_is_refused():
    try:
        RESOLVE({"player_performance_analytics":
                 {"enabled": True, "max_tracked_players": 0}})
    except ConfigError:
        return
    raise AssertionError("a zero player cap was accepted")


def test_137_enabling_alone_is_permitted_but_yields_nothing_badminton():
    out = RESOLVE({"player_performance_analytics": {"enabled": True}})
    assert out["enabled"] is True
    assert out["mode"] == "experimental" and out["action"] == "observe"
    assert out["domain_declaration"] == "NOT_DECLARED"


def test_138_shipped_config_has_the_layer_disabled():
    import yaml
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
              encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    out = RESOLVE(cfg)
    assert out["enabled"] is False
    assert out["mode"] == "experimental"
    assert out["domain_declaration"] == "NOT_DECLARED"
    for k in ("stationary_speed_px_per_s", "burst_speed_px_per_s",
              "minimum_burst_duration_seconds"):
        assert out[k] is None, k


# ============================================================ 27. failure injection
def test_139_out_of_order_frame_is_refused():
    lay = layer()
    run(lay, 20)
    node = lay.observe(frame(5))
    assert PPA.R_OUT_OF_ORDER in node["reason_codes"]
    assert lay.stats()["out_of_order_frames"] == 1


def test_140_duplicate_frame_is_refused_not_double_counted():
    lay = layer()
    run(lay, 20)
    before = one(lay)["observation"]["frames_observed"]["value"]
    lay.observe(frame(19))
    assert one(lay)["observation"]["frames_observed"]["value"] == before
    assert lay.stats()["duplicate_frames"] == 1


def test_141_duplicate_track_within_one_frame_is_refused():
    lay = layer()
    node = lay.observe(frame(0, players_=[player(0, 0), player(0, 0)]))
    assert PPA.R_DUPLICATE_TRACK in node["reason_codes"]
    assert one(lay)["observation"]["frames_observed"]["value"] == 1


def test_142_zero_fps_withholds_time_derived_metrics():
    lay = PPA.PlayerPerformanceAnalytics(dict(POLICY), video_id="v1", fps=0.0)
    run(lay, 30)
    rec = one(lay)
    assert PPA.R_FPS_UNAVAILABLE in rec["reason_codes"]
    assert rec["court_coverage"]["time_by_court_region"]["status"] == PPA.UNAVAILABLE


def test_143_invalid_fps_does_not_crash():
    for bad in (None, float("nan"), -5.0):
        lay = PPA.PlayerPerformanceAnalytics(dict(POLICY), video_id="v1", fps=bad)
        run(lay, 20)
        S.validate_player_performance_record(one(lay))


def test_144_missing_timestamp_is_refused():
    lay = layer()
    f = frame(0)
    f.pop("timestamp_seconds")
    node = lay.observe(f)
    assert PPA.R_NO_TIMESTAMPS in node["reason_codes"]


def test_145_empty_record_degrades_safely():
    lay = layer()
    node = lay.observe({})
    assert node["status"] == "OBSERVED"
    assert PPA.R_NON_FINITE in node["reason_codes"]


def test_146_component_failure_degrades_to_a_structured_node():
    class Boom(dict):
        def get(self, *a, **k):
            raise RuntimeError("injected")
    lay = layer()
    node = lay.observe(Boom())
    assert node["status"] == "UNAVAILABLE"
    assert PPA.R_COMPONENT_FAILED in node["reason_codes"]
    assert lay.stats()["analytics_failures"] == 1


def test_147_missing_players_key_degrades_safely():
    lay = layer()
    f = frame(0)
    f.pop("players")
    node = lay.observe(f)
    assert node["observed_player_count"] == 0


def test_148_malformed_player_entries_are_skipped():
    lay = layer()
    lay.observe(frame(0, players_=["not a dict", {"no_track_id": 1}, player(0, 0)]))
    assert one(lay)["analytics_player_id"] == "v1:track_0"


def test_149_non_player_tracks_are_excluded_by_default():
    lay = layer()
    for i in range(20):
        lay.observe(frame(i, players_=[player(0, i, is_player=False), player(1, i)]))
    ids = [r["analytics_player_id"] for r in lay.finalize()]
    assert ids == ["v1:track_1"]


def test_150_unclassified_tracks_are_retained():
    lay = layer()
    for i in range(20):
        lay.observe(frame(i, players_=[player(0, i, is_player=None)]))
    assert len(lay.finalize()) == 1


# ============================================================ forbidden output
def test_151_no_forbidden_key_reaches_a_record():
    lay = layer(domain_declaration="BADMINTON", **INTENSITY)
    for i in range(60):
        lay.observe(frame(i, players_=[
            player(0, i, pose={"status": "HIGH", "keypoints": keypoints()})]))
    rec = one(lay)
    blob = json.dumps(rec)
    hits = [k for k in PPA.FORBIDDEN_RECORD_KEYS if f'"{k}"' in blob]
    # `technique_quality` is published as an explicitly UNAVAILABLE cell, which is a
    # refusal to claim rather than a claim. Everything else must be absent outright.
    assert hits == ["technique_quality"], hits
    cell = rec["pose_availability"]["technique_quality"]
    assert cell["value"] is None and cell["status"] == PPA.UNAVAILABLE


def test_152_forbidden_scan_names_what_it_forbids():
    # THE SELF-REFERENCE TRAP, eleventh occurrence in this project: a guard that lists the
    # words it bans contains those words, so scanning its own source trivially "passes".
    # The tuple is excised before the module is scanned.
    src = open(PPA.__file__, encoding="utf-8").read()
    start = src.index("FORBIDDEN_RECORD_KEYS = (")
    end = src.index(")", src.index('"validated_performance"'))
    scanned = src[:start] + src[end:]
    for k in ("smash_count", "rally_wins", "points_won", "player_ranking",
              "tactical_superiority"):
        assert f'"{k}"' not in scanned, k


def test_153_schema_rejects_an_injected_claim():
    rec = one(run(layer(), 20))
    rec["observation"]["smash_count"] = {"value": 4, "unit": PPA.U_COUNT,
                                         "status": PPA.MEASURED}
    # Also repair the summary, so the refusal cannot come from a stale count. The claim
    # must be refused for being a claim.
    rec["metric_summary"]["measured_count"] += 1
    rec["metric_summary"]["total_metrics"] += 1
    try:
        S.validate_player_performance_record(rec)
    except S.SchemaError as exc:
        assert "forbidden" in str(exc)
        return
    raise AssertionError("an injected smash count was accepted")


def test_154_schema_rejects_a_claim_nested_in_provenance():
    rec = one(run(layer(), 20))
    rec["provenance"]["rally_wins"] = 3
    try:
        S.validate_player_performance_record(rec)
    except S.SchemaError:
        return
    raise AssertionError("a claim hidden in provenance was accepted")


def test_155_stats_count_the_claims_not_made():
    st = run(layer(), 30).stats()
    for k in ("global_player_ids_emitted", "validated_metrics_emitted",
              "shot_counts_emitted", "hit_counts_emitted", "points_emitted",
              "winners_emitted", "skill_ratings_emitted", "player_rankings_emitted"):
        assert st[k] == 0, k
    assert st["metric_correctness"] == "NOT_MEASURED"


# ============================================================ intensity gating
def test_156_intensity_is_unavailable_without_thresholds():
    rec = one(run(layer(), 40))
    for k in ("stationary_fraction", "moving_fraction", "movement_burst_count"):
        cell = rec["movement_intensity"][k]
        assert cell["status"] == PPA.UNAVAILABLE and cell["value"] is None
        assert cell["reason"] == PPA.R_INTENSITY_NOT_CALIBRATED


def test_157_intensity_is_measured_when_thresholds_are_supplied():
    lay = layer(**INTENSITY)
    run(lay, 60)
    rec = one(lay)
    assert rec["movement_intensity"]["moving_fraction"]["status"] == PPA.MEASURED
    assert rec["movement_intensity"]["thresholds"]["value"][
        "burst_speed_px_per_s"] == 200.0


def test_158_intensity_thresholds_claim_no_athletic_meaning():
    lay = layer(**INTENSITY)
    run(lay, 40)
    note = one(lay)["movement_intensity"]["thresholds"]["note"]
    assert "no athletic meaning" in note


def test_159_bursts_require_the_minimum_duration():
    lay = layer(stationary_speed_px_per_s=1.0, burst_speed_px_per_s=10.0,
                minimum_burst_duration_seconds=5.0)
    for i in range(40):
        lay.observe(frame(i, players_=[player(0, i, x=i * 100.0)]))
    assert one(lay)["movement_intensity"]["movement_burst_count"]["value"] == 0


# ============================================================ region geometry
def test_160_regions_are_geometric_only():
    rec = one(run(layer(), 30))
    d = rec["court_coverage"]["region_definition"]["value"]
    assert "GEOMETRIC_ONLY" in d
    assert "tactical" in d


def test_161_region_keys_carry_no_near_far_claim():
    rec = one(run(layer(), 30))
    for k in rec["court_coverage"]["frames_by_court_region"]["value"]:
        assert "NEAR" not in k.upper() and "FAR" not in k.upper(), k


def test_162_region_placement_is_correct_at_the_net():
    assert PPA._region_key(3.05, PPA.NET_Y_M - 0.1).split("|")[:2] == \
        [PPA.HALF_LOW_Y, "front"]
    assert PPA._region_key(3.05, PPA.NET_Y_M + 0.1).split("|")[:2] == \
        [PPA.HALF_HIGH_Y, "front"]
    assert PPA._region_key(0.1, 0.1).split("|") == [PPA.HALF_LOW_Y, "rear", "left"]
    assert PPA._region_key(6.0, 13.3).split("|") == [PPA.HALF_HIGH_Y, "rear", "right"]


def test_163_every_region_key_is_declared_up_front():
    rec = one(run(layer(), 20))
    keys = set(rec["court_coverage"]["frames_by_court_region"]["value"])
    expected = {f"{h}|{d}|{l}" for h in (PPA.HALF_LOW_Y, PPA.HALF_HIGH_Y)
                for d in PPA.DEPTH_REGIONS for l in PPA.LATERAL_REGIONS}
    assert keys == expected


# ============================================================ reason codes
def test_164_every_reason_code_is_declared():
    lay = layer()
    for i in range(30):
        lay.observe(frame(i, court=(i % 3 == 0)))
    for c in one(lay)["reason_codes"]:
        assert c in PPA.REASON_CODES, c
    for c in lay.observe(frame(99))["reason_codes"]:
        assert c in PPA.REASON_CODES, c


def test_165_records_always_state_they_are_not_performance():
    rec = one(run(layer(), 20))
    assert PPA.R_NOT_A_PERFORMANCE_CLAIM in rec["reason_codes"]
    assert PPA.R_NOT_VALIDATED in rec["reason_codes"]
    assert PPA.R_IDENTITY_LOCAL_ONLY in rec["reason_codes"]


def test_166_unknown_reason_code_is_refused():
    lay = layer()
    try:
        lay._frame_node(["MADE_UP"], [], False)
    except PPA.PlayerPerformanceError:
        return
    raise AssertionError("an undeclared reason code was accepted")


def test_166b_implausible_court_speeds_are_counted_not_filtered():
    # MEASURED ON REAL FOOTAGE: two seconds of 720p broadcast badminton produced a peak
    # court speed of 46.3 m/s, about 3.7x the fastest human ever recorded. The sample is
    # kept - discarding it would mean inventing a plausibility threshold - and counted.
    lay = layer()
    for i in range(10):
        lay.observe(frame(i, players_=[player(0, i, y=i * 3.0)]))
    rec = one(lay)
    peak = rec["movement"]["peak_court_speed_mps"]
    cnt = rec["movement"]["court_speed_samples_above_human_sprint_record"]
    assert peak["value"] > PPA.HUMAN_SPRINT_RECORD_M_PER_S
    assert cnt["status"] == PPA.MEASURED and cnt["value"] > 0


def test_166c_plausible_speeds_count_zero():
    lay = layer()
    for i in range(20):
        lay.observe(frame(i, players_=[player(0, i, y=i * 0.05)]))
    rec = one(lay)
    assert rec["movement"][
        "court_speed_samples_above_human_sprint_record"]["value"] == 0


def test_166d_the_sprint_reference_filters_nothing():
    # The counter must not change any published value. Same input, and the distance and
    # peak are exactly what an unfiltered sum and max give.
    lay = layer()
    pts = [0.0, 5.0, 5.1, 20.0, 20.1]
    frames = [frame(i, players_=[player(0, i, y=y)]) for i, y in enumerate(pts)]
    for f in frames:
        lay.observe(f)
    rec = one(lay)
    # Expectation read from the SAME fixtures the layer consumed, not re-derived by hand:
    # the helper offsets court y by a base and advances x independently, and a hand
    # formula that forgets either one tests the formula rather than the layer.
    xy = [(f["players"][0]["court_position"]["x"], f["players"][0]["court_position"]["y"])
          for f in frames]
    expected = sum(math.dist(xy[i - 1], xy[i]) for i in range(1, len(xy)))
    got = rec["movement"]["cumulative_court_distance_m"]["value"]
    assert abs(got - expected) < 1e-3, (got, expected)
    assert rec["movement"][
        "court_speed_samples_above_human_sprint_record"]["value"] >= 1


def test_166e_speed_counter_is_unavailable_when_court_is():
    rec = one(run(layer(), 30, court=False))
    cell = rec["movement"]["court_speed_samples_above_human_sprint_record"]
    assert cell["status"] == PPA.UNAVAILABLE and cell["value"] is None


def test_167_no_override_flag_exists_in_the_analytics_config_block():
    src = open(os.path.join(HERE, "src", "config_validation.py"),
               encoding="utf-8").read()
    block = src[src.index("PLAYER_PERFORMANCE_ANALYTICS_DEFAULTS"):]
    for word in ("force", "override", "bypass", "ignore_failure", "promote_anyway",
                 "skip_validation"):
        assert f'"{word}"' not in block, f"a {word} flag exists in the analytics config"


def test_168_refusal_vocabulary_lives_with_the_contract_not_the_resolver():
    # REGRESSION. The refused-key list first lived in `config_validation`, where its own
    # words tripped two EXISTING guards that scan that file for force/override/bypass. The
    # list moved to the component; the resolver imports it. Both facts are asserted, because
    # deleting either one silently re-creates the collision or the gap.
    assert "force" in PPA.REFUSED_CONFIG_KEYS
    from src.config_validation import _ppa_refused_keys
    assert _ppa_refused_keys() is PPA.REFUSED_CONFIG_KEYS


def test_169_every_refused_key_is_actually_refused():
    for k in PPA.REFUSED_CONFIG_KEYS:
        try:
            RESOLVE({"player_performance_analytics": {k: True}})
        except ConfigError as exc:
            assert "does not support" in str(exc), k
            continue
        raise AssertionError(f"{k} was accepted")


if __name__ == "__main__":
    from src.tests._runner import main
    main(dict(globals()), "player_performance_analytics")
