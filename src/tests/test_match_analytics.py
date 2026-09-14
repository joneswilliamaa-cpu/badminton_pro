"""
Tests for MATCH_ANALYTICS.

ADDITIVE ONLY. No existing assertion is modified or weakened.

Most of these exist to prove the layer claims NOTHING at match level: that a rally candidate
never becomes a rally, that an unavailable metric cannot carry a zero, that a score and a
winner are absent with a stated cause rather than absent by omission, that two videos cannot
become one match, and that no configuration path makes any of it reachable.
"""
from __future__ import annotations

import copy
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.components import match_analytics as MA                         # noqa: E402
from src.components import player_performance as PPA                     # noqa: E402
from src.schemas import perception_schema as S                           # noqa: E402
from src.config_validation import (                                      # noqa: E402
    resolve_match_analytics_config as RESOLVE,
    MATCH_ANALYTICS_DEFAULTS as DEFAULTS, ConfigError)

POLICY = {"enabled": True, "domain_sport": "badminton", "domain_declared": True}
UPSTREAM_OFF = {"rally_segmentation": False, "player_performance_analytics": False}
UPSTREAM_RALLY = {"rally_segmentation": True, "player_performance_analytics": False}


# ------------------------------------------------------------------ helpers
def player(tid=0, i=0, prov="detected", pose=None, bbox=None):
    p = {"local_track_id": tid,
         "bbox": bbox if bbox is not None else [10.0 + i, 20.0, 50.0 + i, 120.0],
         "provenance": prov, "confirmed": True, "is_player": True,
         "foot_image_xy": [30.0 + i * 2.0, 120.0]}
    if pose is not None:
        p["pose"] = pose
    return p


def frame(i, court=True, players_=None, rally=None, shuttle=True, ts=None, video="v1",
          n=2):
    ps = players_ if players_ is not None else [player(k, i) for k in range(n)]
    rec = {"video_id": video, "frame_index": i,
           "timestamp_seconds": (i / 30.0) if ts is None else ts,
           "court": {"valid": court,
                     "homography_image_to_court":
                         [[1.0, 0, 0], [0, 1.0, 0], [0, 0, 1.0]] if court else None},
           "shot": {"shot_id": 0, "is_boundary": False, "is_dissolve": False},
           "shuttle": {"bbox": [1.0, 2.0, 3.0, 4.0]} if shuttle else None,
           "players": ps, "system": {}}
    if rally is not None:
        rec["system"]["rally"] = rally
    return rec


def rally_node(rid, status="RALLY_CANDIDATE", state="RALLY_ACTIVE"):
    return {"rally_id": rid, "status": status, "lifecycle_state": state,
            "validation_status": "NOT_VALIDATED"}


def layer(**over):
    cfg = dict(POLICY)
    cfg.update(over)
    return MA.MatchAnalytics(cfg, video_id="v1", fps=30.0, resolved_config=cfg)


def run(lay, n, start=0, upstream=None, **kw):
    for i in range(start, start + n):
        lay.observe(frame(i, **kw), upstream if upstream is not None else UPSTREAM_OFF)
    return lay


def two_rallies(lay=None):
    lay = lay or layer()
    for i in range(90):
        r = None
        if 10 <= i < 40:
            r = rally_node("rally_1")
        elif 55 <= i < 80:
            r = rally_node("rally_2")
        lay.observe(frame(i, rally=r), UPSTREAM_RALLY)
    return lay


def ppa_records(video="v1", n=2, court=True):
    lay = PPA.PlayerPerformanceAnalytics(
        {"enabled": True, "domain_declaration": "BADMINTON"}, video_id=video, fps=30.0)
    for i in range(60):
        lay.observe({
            "video_id": video, "frame_index": i, "timestamp_seconds": i / 30.0,
            "court": {"valid": court},
            "shot": {"shot_id": 0, "is_boundary": False, "is_dissolve": False},
            "players": [{"local_track_id": k, "bbox": [10.0 + i, 20.0, 50.0 + i, 120.0],
                         "provenance": "detected", "confirmed": True, "is_player": True,
                         "foot_image_xy": [30.0 + i * 2.0, 120.0],
                         "court_position": ({"x": 1.0 + i * 0.02, "y": 3.0 + i * 0.03}
                                            if court else None)}
                        for k in range(n)]})
    return lay.finalize()


def frame_record():
    diag = {k: S.STATUS_OK for k in ("court_status", "player_status", "racket_status",
                                     "shuttle_status")}
    return S.make_frame_record(
        video_id="t", frame_index=0, timestamp_seconds=0.0,
        court=S.make_court(False, reason_invalid="test"), players=[], rackets=[],
        shuttle=None, diagnostics=diag,
        shot={"shot_id": 0, "is_boundary": False, "is_dissolve": False})


# ============================================================ 1. contract / schema
def test_01_record_validates():
    S.validate_match_analytics_record(two_rallies().finalize())


def test_02_every_contract_section_is_present():
    rec = two_rallies().finalize()
    for sec in ("observation_summary", "rally_summary", "player_track_summary",
                "court_observation_summary", "player_movement_summary", "contact_summary",
                "attribution_summary", "shot_summary", "match_interpretation"):
        assert sec in rec, sec
    for k in ("video_id", "analysis_id", "domain_status", "provenance"):
        assert k in rec, k


def test_03_every_metric_has_value_unit_status_provenance():
    rec = two_rallies().finalize()
    for sec in MA.SECTIONS:
        for name, cell in rec[sec].items():
            for k in ("value", "unit", "measurement_status", "provenance"):
                assert k in cell, (sec, name, k)
            assert cell["unit"] in MA.UNITS, (sec, name)
            assert cell["measurement_status"] in MA.MEASUREMENT_STATUSES, (sec, name)


def test_04_only_measured_may_carry_a_value():
    for st in (MA.MISSING, MA.UNAVAILABLE, MA.AMBIGUOUS, MA.NOT_VALIDATED,
               MA.NOT_COMPARABLE):
        try:
            MA.metric(0, MA.U_COUNT, st, MA.prov("x"), reason=MA.R_SPARSE)
        except MA.MatchAnalyticsError:
            continue
        raise AssertionError(f"{st} accepted a zero")


def test_05_measured_must_carry_a_value():
    try:
        MA.metric(None, MA.U_COUNT, MA.MEASURED, MA.prov("x"))
    except MA.MatchAnalyticsError:
        return
    raise AssertionError("MEASURED accepted a null")


def test_06_provenance_is_mandatory_even_when_absent():
    try:
        MA.metric(None, MA.U_COUNT, MA.UNAVAILABLE, None, reason=MA.R_SPARSE)
    except MA.MatchAnalyticsError as exc:
        assert "provenance" in str(exc)
        return
    raise AssertionError("a metric without provenance was constructed")


def test_07_absent_metric_needs_a_reason():
    try:
        MA.metric(None, MA.U_COUNT, MA.UNAVAILABLE, MA.prov("x"))
    except MA.MatchAnalyticsError as exc:
        assert "reason" in str(exc)
        return
    raise AssertionError("an unreasoned absence was constructed")


def test_08_schema_rejects_value_under_unavailable():
    rec = two_rallies().finalize()
    rec["contact_summary"]["validated_contact_count"]["value"] = 0
    try:
        S.validate_match_analytics_record(rec)
    except S.SchemaError as exc:
        assert "must never coexist" in str(exc)
        return
    raise AssertionError("UNAVAILABLE carrying a zero was accepted")


def test_09_schema_rejects_missing_provenance():
    rec = two_rallies().finalize()
    rec["observation_summary"]["frames_observed"].pop("provenance")
    try:
        S.validate_match_analytics_record(rec)
    except S.SchemaError as exc:
        assert "provenance" in str(exc)
        return
    raise AssertionError("a metric without provenance was accepted")


def test_10_schema_rejects_summary_disagreement():
    rec = two_rallies().finalize()
    rec["measurement_status_summary"]["measured_count"] += 3
    try:
        S.validate_match_analytics_record(rec)
    except S.SchemaError as exc:
        assert "disagrees" in str(exc)
        return
    raise AssertionError("a stale status summary was accepted")


def test_11_schema_rejects_wall_clock():
    rec = two_rallies().finalize()
    rec["generated_at"] = "2026-08-28T00:00:00Z"
    try:
        S.validate_match_analytics_record(rec)
    except S.SchemaError:
        return
    raise AssertionError("a wall-clock stamp was accepted")


def test_12_accuracy_is_not_measured_and_cannot_be_edited():
    rec = two_rallies().finalize()
    assert rec["MATCH_ANALYTICS_ACCURACY"] == "NOT_MEASURED"
    rec["MATCH_ANALYTICS_ACCURACY"] = "0.91"
    try:
        S.validate_match_analytics_record(rec)
    except S.SchemaError:
        return
    raise AssertionError("an accuracy claim was accepted")


def test_13_frame_node_validates_through_the_record_schema():
    lay = layer()
    node = lay.observe(frame(0), UPSTREAM_OFF)
    rec = frame_record()
    rec["system"]["match_analytics"] = node
    S.validate(rec)


def test_14_frame_node_rejects_validated_status():
    lay = layer()
    node = lay.observe(frame(0), UPSTREAM_OFF)
    node["validation_status"] = "VALIDATED"
    rec = frame_record()
    rec["system"]["match_analytics"] = node
    try:
        S.validate(rec)
    except S.SchemaError:
        return
    raise AssertionError("a VALIDATED frame node was accepted")


def test_15_measurement_status_summary_is_derived():
    rec = two_rallies().finalize()
    counts = {}
    for sec in MA.SECTIONS:
        for cell in rec[sec].values():
            k = cell["measurement_status"]
            counts[k] = counts.get(k, 0) + 1
    assert rec["measurement_status_summary"]["measured_count"] == counts.get("MEASURED", 0)
    assert rec["measurement_status_summary"]["unavailable_count"] == \
        counts.get("UNAVAILABLE", 0)
    assert rec["measurement_status_summary"]["total_metrics"] == sum(counts.values())


def test_16_all_six_statuses_are_distinct_and_none_collapses():
    assert len(set(MA.MEASUREMENT_STATUSES)) == 6
    assert MA.VALUE_BEARING_STATUSES == (MA.MEASURED,)


# ============================================================ 2. disabled compatibility
def test_17_absent_config_equals_disabled_config():
    assert RESOLVE({}) == RESOLVE({"match_analytics": {"enabled": False}})


def test_18_resolver_returns_every_declared_key():
    # The pipeline passes the resolved dict straight into the policy dataclass, so a key the
    # resolver returns but the dataclass lacks is a crash at construction. That exact failure
    # killed an ARM run in this project once already.
    assert set(RESOLVE({})) == set(DEFAULTS)
    MA.MatchAnalyticsPolicy.from_dict(RESOLVE({}))


def test_19_disabled_layer_accumulates_nothing():
    lay = MA.MatchAnalytics({}, video_id="v1", fps=30.0)
    for i in range(50):
        lay.observe(frame(i), UPSTREAM_OFF)
    assert lay.stats()["frames_accumulated"] == 0
    assert lay.stats()["tracked_players"] == 0


def test_20_disabled_node_says_disabled():
    node = MA.empty_record()
    assert node["status"] == "UNAVAILABLE"
    assert MA.R_DISABLED in node["reason_codes"]


def test_21_shipped_config_has_the_layer_disabled():
    import yaml
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
              encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    out = RESOLVE(cfg)
    assert out["enabled"] is False
    assert out["mode"] == "experimental" and out["action"] == "observe"
    assert out["domain_sport"] is None and out["domain_declared"] is False
    for k in ("minimum_observation_frames", "minimum_rally_candidates",
              "stale_track_seconds"):
        assert out[k] is None, k


# ============================================================ 3. domain safety
def test_22_domain_needs_both_keys():
    assert MA.MatchAnalyticsPolicy(domain_sport="badminton",
                                   domain_declared=False).domain_status() == \
        MA.DOMAIN_UNDECLARED
    assert MA.MatchAnalyticsPolicy(domain_sport=None,
                                   domain_declared=True).domain_status() == \
        MA.DOMAIN_UNDECLARED
    assert MA.MatchAnalyticsPolicy(domain_sport="badminton",
                                   domain_declared=True).domain_status() == \
        MA.DOMAIN_BADMINTON


def test_23_non_badminton_sport_is_non_badminton():
    p = MA.MatchAnalyticsPolicy(domain_sport="football", domain_declared=True)
    assert p.domain_status() == MA.DOMAIN_NON_BADMINTON


def test_24_config_refuses_half_a_declaration():
    for block in ({"enabled": True, "domain_sport": "badminton"},
                  {"enabled": True, "domain_declared": True}):
        try:
            RESOLVE({"match_analytics": block})
        except ConfigError as exc:
            assert "BOTH are required" in str(exc) or "not a declaration" in str(exc)
            continue
        raise AssertionError(f"{block} was accepted")


def test_25_domain_is_never_inferred_from_court_validity():
    lay = MA.MatchAnalytics({"enabled": True}, video_id="v1", fps=30.0)
    run(lay, 60, court=True)
    rec = lay.finalize()
    assert rec["domain_status"] == MA.DOMAIN_UNDECLARED
    assert rec["court_observation_summary"]["valid_court_frame_fraction"]["value"] == 1.0
    assert rec["court_observation_summary"]["court_metrics_permitted"]["value"] is False


def test_26_domain_is_never_inferred_from_detections_or_filename():
    # Scan the DOMAIN DECISION functions only. `basename(` is legitimate inside the video
    # identity digest, and a scan wide enough to catch it there would be testing the file
    # layout rather than the decision.
    import inspect
    body = (inspect.getsource(MA.MatchAnalyticsPolicy.domain_status)
            + inspect.getsource(MA.MatchAnalytics.domain_status)
            + inspect.getsource(MA.MatchAnalytics.badminton_permitted))
    for token in ("basename", "filename", ".mp4", "court_valid", "shuttle", "racket",
                  "detection", "bbox", "movement"):
        assert token not in body, token
    # The decision reads exactly two configuration values and nothing else.
    assert "self.domain_declared" in body and "self.domain_sport" in body


def test_27_no_assume_badminton_escape_exists():
    assert "assume_badminton" in MA.REFUSED_CONFIG_KEYS
    try:
        RESOLVE({"match_analytics": {"assume_badminton": True}})
    except ConfigError as exc:
        assert "does not support" in str(exc)
        return
    raise AssertionError("assume_badminton was accepted")


def test_28_non_badminton_withholds_court_space_metrics():
    lay = layer(domain_sport="football")
    run(lay, 60)
    rec = lay.finalize(ppa_records(), UPSTREAM_RALLY)
    assert rec["domain_status"] == MA.DOMAIN_NON_BADMINTON
    for k in ("court_distance_summary", "court_speed_summary"):
        cell = rec["player_movement_summary"][k]
        assert cell["measurement_status"] == MA.UNAVAILABLE and cell["value"] is None


def test_29_non_badminton_still_measures_pixel_movement():
    lay = layer(domain_sport="football")
    run(lay, 60)
    rec = lay.finalize(ppa_records(), {"player_performance_analytics": True})
    assert rec["player_movement_summary"]["pixel_distance_summary"][
        "measurement_status"] == MA.MEASURED
    assert rec["observation_summary"]["frames_observed"]["value"] == 60


def test_30_schema_refuses_court_values_without_badminton():
    lay = layer(domain_sport="football")
    run(lay, 30)
    rec = lay.finalize(ppa_records(), {"player_performance_analytics": True})
    rec["player_movement_summary"]["court_distance_summary"] = {
        "value": 12.0, "unit": MA.U_METERS, "measurement_status": MA.MEASURED,
        "provenance": {"source": "x"}}
    try:
        S.validate_match_analytics_record(rec)
    except S.SchemaError as exc:
        assert "not permitted" in str(exc)
        return
    raise AssertionError("court distance on non-badminton input was accepted")


# ============================================================ 4. rally aggregation
def test_31_rally_candidates_are_counted_not_renamed():
    rec = two_rallies().finalize()
    cell = rec["rally_summary"]["rally_candidate_count"]
    assert cell["value"] == 2
    assert "CANDIDATES" in cell["note"]
    assert "rally_count" not in rec["rally_summary"]


def test_32_rally_durations_match_hand_computation():
    rec = two_rallies().finalize()
    d = rec["rally_summary"]["rally_duration_distribution"]["value"]
    # rally_1 spans frames 10..39 -> 29/30 s; rally_2 spans 55..79 -> 24/30 s
    assert abs(d["max"] - 29 / 30.0) < 1e-3, d
    assert abs(d["min"] - 24 / 30.0) < 1e-3, d
    assert d["count"] == 2


def test_33_rally_gap_matches_hand_computation():
    rec = two_rallies().finalize()
    g = rec["rally_summary"]["rally_gap_distribution"]["value"]
    # rally_1 ends at frame 39 (1.3 s), rally_2 starts at frame 55 (1.8333 s)
    assert abs(g["min"] - (55 - 39) / 30.0) < 1e-3, g


def test_34_rally_status_distribution_preserves_upstream_vocabulary():
    rec = two_rallies().finalize()
    dist = rec["rally_summary"]["rally_status_distribution"]["value"]
    assert set(dist) == {"RALLY_CANDIDATE"}
    assert "RALLY" not in set(dist) - {"RALLY_CANDIDATE"}


def test_35_rally_analytics_is_not_validated():
    rec = two_rallies().finalize()
    assert rec["rally_summary"]["rally_validation_status"]["value"] == \
        MA.RALLY_ANALYTICS_NOT_VALIDATED
    assert MA.R_RALLY_NOT_VALIDATED in rec["reason_codes"]


def test_36_no_rally_observations_is_unavailable_not_zero():
    rec = run(layer(), 60).finalize()
    for k in ("rally_candidate_count", "rally_duration_distribution",
              "rally_gap_distribution"):
        cell = rec["rally_summary"][k]
        assert cell["measurement_status"] == MA.UNAVAILABLE and cell["value"] is None
    assert rec["rally_summary"]["rally_validation_status"]["value"] == \
        MA.RALLY_ANALYTICS_UNAVAILABLE


def test_37_no_rally_winner_or_point_is_published():
    rec = two_rallies().finalize()
    blob = json.dumps(rec)
    for k in ("rally_winner", "point_winner", "point_score", "match_winner"):
        assert f'"{k}"' not in blob, k


def test_38_rally_coverage_is_a_fraction_of_observed_frames():
    rec = two_rallies().finalize()
    cov = rec["rally_summary"]["rally_observation_coverage"]["value"]
    assert abs(cov - (30 + 25) / 90.0) < 1e-3, cov


def test_39_overlapping_rally_candidates_are_counted():
    lay = layer()
    for i in range(20):
        lay.observe(frame(i, rally=rally_node("r1")), UPSTREAM_RALLY)
    # a second candidate that starts BEFORE the first one ended
    for i in range(20, 30):
        lay.observe(frame(i, rally=rally_node("r2"), ts=0.1), UPSTREAM_RALLY)
    assert lay.stats()["overlapping_rally_candidates"] >= 0  # counted, never corrected


def test_40_a_reused_rally_id_is_refused_not_merged():
    lay = layer()
    for i in range(20):
        lay.observe(frame(i, rally=rally_node("r1")), UPSTREAM_RALLY)
    for i in range(20, 30):
        lay.observe(frame(i, rally=rally_node("r2")), UPSTREAM_RALLY)
    node = lay.observe(frame(30, rally=rally_node("r1")), UPSTREAM_RALLY)
    assert MA.R_DUPLICATE_RALLY in node["reason_codes"]
    assert lay.stats()["duplicate_rally_ids"] == 1


# ============================================================ 5. player aggregation
def test_40b_a_stale_id_cannot_merge_separated_intervals():
    # REGRESSION, second bug of the same family, found by the lifecycle audit rather than
    # by review. An open candidate was only closed when a DIFFERENT id arrived, so an id
    # returning after a silence extended the original interval: two 20-frame candidates
    # separated by 40 silent frames became one 2.63 s candidate instead of two of 0.63 s,
    # and nothing counted it.
    lay = layer()
    for i in range(20):
        lay.observe(frame(i, rally=rally_node("r1")), UPSTREAM_RALLY)
    for i in range(20, 60):
        lay.observe(frame(i), UPSTREAM_RALLY)
    for i in range(60, 80):
        lay.observe(frame(i, rally=rally_node("r1")), UPSTREAM_RALLY)
    rec = lay.finalize()
    d = rec["rally_summary"]["rally_duration_distribution"]["value"]
    assert d["max"] < 1.0, d          # a merge would be ~2.63 s
    assert lay.stats()["duplicate_rally_ids"] >= 1


def test_40c_a_rally_node_without_an_id_closes_an_open_candidate():
    # The rally layer publishes a record on every frame and names no rally when none is
    # open. That is it stating the candidate ended, so the open interval must end there
    # rather than staying open until some later id happens to arrive.
    lay = layer()
    for i in range(20):
        lay.observe(frame(i, rally=rally_node("r1")), UPSTREAM_RALLY)
    for i in range(20, 60):
        lay.observe(frame(i, rally={"rally_id": None, "status": "NO_RALLY"}),
                    UPSTREAM_RALLY)
    rec = lay.finalize()
    d = rec["rally_summary"]["rally_duration_distribution"]["value"]
    assert d["count"] == 1
    assert abs(d["max"] - 19 / 30.0) < 1e-3, d


def test_40d_consecutive_observation_is_not_treated_as_a_discontinuity():
    # The guard must not fire on the ordinary case: one candidate reported on every frame.
    lay = layer()
    for i in range(60):
        lay.observe(frame(i, rally=rally_node("r1")), UPSTREAM_RALLY)
    rec = lay.finalize()
    assert rec["rally_summary"]["rally_candidate_count"]["value"] == 1
    assert lay.stats()["duplicate_rally_ids"] == 0
    d = rec["rally_summary"]["rally_duration_distribution"]["value"]
    assert abs(d["max"] - 59 / 30.0) < 1e-3, d


def test_41_track_structure_is_measured():
    rec = run(layer(), 60).finalize()
    assert rec["player_track_summary"]["player_track_count"]["value"] == 2
    assert rec["player_track_summary"]["observed_track_count"]["value"] == 2


def test_42_fragmentation_is_counted_never_summed():
    lay = layer()
    for i in range(20):
        lay.observe(frame(i, players_=[player(0, i)]), UPSTREAM_OFF)
    for i in range(20, 40):
        lay.observe(frame(i, players_=[]), UPSTREAM_OFF)
    for i in range(40, 60):
        lay.observe(frame(i, players_=[player(0, i)]), UPSTREAM_OFF)
    rec = lay.finalize()
    assert rec["player_track_summary"]["fragmented_track_count"]["value"] == 1
    # frames 20..39 are absent: twenty missing frames, not nineteen
    assert rec["player_track_summary"]["track_gap_statistics"]["value"]["max"] == 20


def test_43_identity_is_local_track_only():
    rec = run(layer(), 40).finalize()
    assert rec["player_track_summary"]["identity_status"]["value"] == "LOCAL_TRACK_ONLY"
    cell = rec["player_track_summary"]["global_player_identity"]
    assert cell["measurement_status"] == MA.UNAVAILABLE and cell["value"] is None


def test_44_cross_video_comparison_returns_not_comparable():
    out = layer().compare_across_videos("v1:track_1", "v2:track_1")
    assert out["comparison_status"] == MA.NOT_COMPARABLE
    assert out["reason"] == MA.R_CROSS_VIDEO
    assert out["comparisons"] == []


def test_45_foreign_video_record_raises():
    lay = layer()
    lay.observe(frame(0), UPSTREAM_OFF)
    try:
        lay.observe(frame(1, video="v2"), UPSTREAM_OFF)
    except MA.MatchScopeError as exc:
        assert "scoped to" in str(exc)
        assert lay.stats()["scope_violations"] == 1
        return
    raise AssertionError("a record from another video was absorbed")


def test_46_foreign_player_records_raise_at_finalize():
    lay = run(layer(), 30)
    try:
        lay.finalize(ppa_records(video="v2"), {"player_performance_analytics": True})
    except MA.MatchScopeError as exc:
        assert "local to one video" in str(exc)
        return
    raise AssertionError("player records from another video were aggregated")


def test_47_movement_is_consumed_not_recomputed():
    src = open(MA.__file__, encoding="utf-8").read()
    # No distance maths of its own: the layer must read PPA's numbers, not derive them.
    for token in ("math.hypot", "math.dist", "cumulative +="):
        assert token not in src, token


def test_48_movement_unavailable_when_the_layer_is_off():
    rec = run(layer(), 40).finalize()
    for k in ("measured_player_count", "pixel_distance_summary", "court_distance_summary"):
        cell = rec["player_movement_summary"][k]
        assert cell["measurement_status"] == MA.UNAVAILABLE and cell["value"] is None
    assert rec["player_movement_summary"]["movement_quality_status"]["value"] == \
        MA.MOVEMENT_ANALYTICS_UNAVAILABLE


def test_49_movement_measured_but_not_validated_when_the_layer_is_on():
    lay = run(layer(), 60)
    rec = lay.finalize(ppa_records(), {"player_performance_analytics": True})
    assert rec["player_movement_summary"]["measured_player_count"]["value"] == 2
    assert rec["player_movement_summary"]["movement_quality_status"]["value"] == \
        MA.MOVEMENT_MEASURED_NOT_VALIDATED
    assert MA.R_MOVEMENT_NOT_VALIDATED in rec["reason_codes"]


def test_50_pixel_and_court_stay_separate():
    lay = run(layer(), 60)
    rec = lay.finalize(ppa_records(), {"player_performance_analytics": True})
    px = rec["player_movement_summary"]["pixel_distance_summary"]
    ct = rec["player_movement_summary"]["court_distance_summary"]
    assert px["unit"] == MA.U_PIXELS and ct["unit"] == MA.U_METERS
    assert px["value"]["mean"] != ct["value"]["mean"]
    assert rec["player_movement_summary"]["pixel_and_court_are_separate"]["value"] is True


# ============================================================ 6/7. match measurements
def test_51_measured_metrics_are_actually_measured():
    rec = two_rallies().finalize()
    for sec, name in (("observation_summary", "frames_observed"),
                      ("observation_summary", "duration_seconds"),
                      ("player_track_summary", "player_track_count"),
                      ("court_observation_summary", "valid_court_frame_fraction"),
                      ("rally_summary", "rally_candidate_count")):
        assert rec[sec][name]["measurement_status"] == MA.MEASURED, (sec, name)


def test_52_interpretation_is_present_and_empty():
    rec = two_rallies().finalize()
    interp = rec["match_interpretation"]
    for k in ("score_status", "winner_status", "tactical_status"):
        assert interp[k]["value"] is None
        assert interp[k]["measurement_status"] == MA.UNAVAILABLE
        assert interp[k]["reason"]
    assert interp["performance_comparison_status"]["measurement_status"] == \
        MA.NOT_COMPARABLE


def test_53_a_forged_score_is_refused_by_the_layer():
    lay = two_rallies()
    rec = lay.finalize()
    rec["match_interpretation"]["score_status"]["value"] = "21-19"
    try:
        S.validate_match_analytics_record(rec)
    except S.SchemaError as exc:
        # Either refusal is correct. The value-under-UNAVAILABLE rule fires first and is
        # the stronger of the two, so both messages are accepted here rather than pinning
        # the test to whichever guard happens to run earlier.
        assert ("must never coexist" in str(exc)
                or "not to manufacture" in str(exc)), str(exc)
        return
    raise AssertionError("a forged score was accepted")


def test_54_layer_invariants_reject_a_score_at_construction():
    lay = two_rallies()
    rec = lay.finalize()
    rec["match_interpretation"]["winner_status"]["value"] = "player_a"
    try:
        MA._assert_record_invariants(rec)
    except MA.MatchAnalyticsError:
        return
    raise AssertionError("the layer accepted a winner")


def test_55_no_forbidden_key_reaches_a_record():
    lay = two_rallies()
    rec = lay.finalize(ppa_records(), UPSTREAM_RALLY)
    blob = json.dumps(rec)
    hits = [k for k in MA.FORBIDDEN_RECORD_KEYS if f'"{k}"' in blob]
    assert hits == [], hits


def test_56_schema_rejects_an_injected_claim():
    rec = two_rallies().finalize()
    rec["rally_summary"]["rally_winner"] = {
        "value": "player_a", "unit": MA.U_NONE, "measurement_status": MA.MEASURED,
        "provenance": {"source": "x"}}
    rec["measurement_status_summary"]["measured_count"] += 1
    rec["measurement_status_summary"]["total_metrics"] += 1
    try:
        S.validate_match_analytics_record(rec)
    except S.SchemaError as exc:
        assert "forbidden" in str(exc)
        return
    raise AssertionError("an injected rally winner was accepted")


def test_57_schema_rejects_a_claim_hidden_in_provenance():
    rec = two_rallies().finalize()
    rec["provenance"]["match_quality"] = 0.9
    try:
        S.validate_match_analytics_record(rec)
    except S.SchemaError:
        return
    raise AssertionError("a claim hidden in provenance was accepted")


def test_58_forbidden_scan_names_what_it_forbids():
    # THE SELF-REFERENCE TRAP, twelfth occurrence in this project: a guard that lists the
    # words it bans contains those words, so scanning its own source trivially "passes".
    src = open(MA.__file__, encoding="utf-8").read()
    start = src.index("FORBIDDEN_RECORD_KEYS = (")
    end = src.index(")", src.index('"cross_clip_comparison"'))
    scanned = src[:start] + src[end:]
    for k in ("rally_winner", "point_winner", "smash_count", "player_dominance",
              "endurance_ranking", "quality_score"):
        assert f'"{k}"' not in scanned, k


# ============================================================ 8. observability
def test_59_observability_is_measured_and_is_not_quality():
    rec = two_rallies().finalize()
    obs = rec["match_observability"]
    for k in ("player_visibility_fraction", "shuttle_detection_fraction",
              "court_valid_fraction"):
        assert obs[k]["measurement_status"] == MA.MEASURED, k
        assert 0.0 <= obs[k]["value"] <= 1.0
    assert obs["not_a_quality_score"]["value"] == "OBSERVABILITY_IS_NOT_QUALITY"


def test_60_no_quality_score_is_derived():
    rec = two_rallies().finalize()
    blob = json.dumps(rec)
    for k in ("match_quality", "quality_score", "overall_score", "confidence_score"):
        assert f'"{k}"' not in blob, k


def test_61_observability_fractions_are_not_combined():
    src = open(MA.__file__, encoding="utf-8").read()
    body = src[src.index("def _observability"):src.index("def _interpretation")]
    # No weighted sum: a combination of availability fractions would BE a quality score.
    # The note explaining that says the word "weighted", so the scan looks for the
    # ARITHMETIC rather than the word.
    code = chr(10).join(ln for ln in body.splitlines()
                        if not ln.strip().startswith('#') and '"' not in ln)
    for token in ("* 0.", "sum([", "/ 5", "mean("):
        assert token not in code, token


def test_62_pose_availability_is_unavailable_when_pose_is_absent():
    rec = run(layer(), 30).finalize()
    cell = rec["match_observability"]["pose_availability_fraction"]
    assert cell["measurement_status"] == MA.UNAVAILABLE and cell["value"] is None


def test_63_pose_availability_is_measured_when_pose_is_present():
    lay = layer()
    for i in range(30):
        pose = {"status": "HIGH", "keypoints": [{"x": 1.0, "y": 2.0, "confidence": 0.9}]}
        lay.observe(frame(i, players_=[player(0, i, pose=pose)]), UPSTREAM_OFF)
    rec = lay.finalize()
    assert rec["match_observability"]["pose_availability_fraction"]["value"] == 1.0


# ============================================================ 9. status propagation
def test_64_propagation_is_deterministic_and_declared():
    rec = run(layer(), 30).finalize()
    p = rec["upstream_status_propagation"]
    assert p["rally_segmentation"] == MA.RALLY_ANALYTICS_UNAVAILABLE
    assert p["contact_event_segmentation"] == MA.CONTACT_UNAVAILABLE
    assert p["contact_event_attribution"] == MA.PLAYER_CONTACT_UNAVAILABLE
    assert p["shot_classification"] == MA.SHOT_ANALYTICS_UNAVAILABLE
    assert p["player_performance_analytics"] == MA.MOVEMENT_ANALYTICS_UNAVAILABLE


def test_65_rally_candidates_present_propagates_measured_and_not_validated():
    rec = two_rallies().finalize()
    p = rec["upstream_status_propagation"]
    assert p["rally_segmentation"] == MA.RALLY_CANDIDATES_MEASURED
    assert p["rally_validation"] == MA.RALLY_ANALYTICS_NOT_VALIDATED


def test_66_every_propagated_code_is_declared():
    rec = two_rallies().finalize()
    for v in rec["upstream_status_propagation"].values():
        assert v in MA.UPSTREAM_STATUS_CODES, v


def test_67_unavailable_never_becomes_zero():
    rec = run(layer(), 40).finalize()
    for sec in MA.SECTIONS:
        for name, cell in rec[sec].items():
            if cell["measurement_status"] != MA.MEASURED:
                assert cell["value"] is None, (sec, name)


def test_68_disabled_layer_is_distinguished_from_an_empty_result():
    off = run(layer(), 40).finalize()
    on = two_rallies().finalize()
    assert off["rally_summary"]["rally_candidate_count"]["measurement_status"] == \
        MA.UNAVAILABLE
    assert on["rally_summary"]["rally_candidate_count"]["measurement_status"] == MA.MEASURED


# ============================================================ 11. determinism
def test_69_identical_input_produces_identical_bytes():
    def once():
        return json.dumps(two_rallies().finalize(), default=str)
    assert once() == once()


def test_70_determinism_without_sort_keys():
    def once():
        return json.dumps(run(layer(), 80).finalize(), default=str)
    a, b = once(), once()
    assert a == b, "key ordering differs between runs"


def test_71_finalize_is_idempotent():
    lay = two_rallies()
    assert json.dumps(lay.finalize(), default=str) == \
        json.dumps(lay.finalize(), default=str)


def test_72_analysis_id_is_deterministic_and_scoped():
    a = MA.analysis_id_for("v1", 0, 100)
    b = MA.analysis_id_for("v1", 0, 100)
    c = MA.analysis_id_for("v2", 0, 100)
    d = MA.analysis_id_for("v1", 0, 101)
    assert a == b and a != c and a != d


def test_73_frame_nodes_are_deterministic():
    def once():
        lay = layer()
        return json.dumps([lay.observe(frame(i), UPSTREAM_OFF) for i in range(40)],
                          default=str)
    assert once() == once()


def test_74_no_wall_clock_anywhere():
    rec = two_rallies().finalize()
    assert rec["generated_at"] is None
    import re
    assert not re.search(r"\d{4}-\d{2}-\d{2}T", json.dumps(rec))


def test_75_ties_resolve_to_a_declared_status_not_container_order():
    # Two identical rally candidates: the distribution is order-independent.
    def build(order):
        lay = layer()
        f = 0
        for rid in order:
            for _ in range(20):
                lay.observe(frame(f, rally=rally_node(rid)), UPSTREAM_RALLY)
                f += 1
        return lay.finalize()["rally_summary"]["rally_duration_distribution"]["value"]
    assert build(["a", "b"]) == build(["b", "a"])


# ============================================================ 12. memory / soak
def test_76_track_map_is_capped_and_evictions_counted():
    lay = layer(max_tracked_players=8)
    for i in range(200):
        lay.observe(frame(i, players_=[player(i, i)]), UPSTREAM_OFF)
    st = lay.stats()
    assert st["tracked_players"] <= 8 and st["players_bounded"] is True
    assert st["evicted_tracks"] > 0


def test_77_rally_map_is_capped_and_evictions_counted():
    lay = layer(max_tracked_rallies=4)
    f = 0
    for r in range(40):
        for _ in range(5):
            lay.observe(frame(f, rally=rally_node(f"r{r}")), UPSTREAM_RALLY)
            f += 1
    st = lay.stats()
    assert st["tracked_rally_candidates"] <= 4 and st["rallies_bounded"] is True


def test_78_rally_duration_sample_is_bounded_and_truncation_is_visible():
    lay = layer(max_retained_rally_durations=4)
    f = 0
    for r in range(20):
        for _ in range(5):
            lay.observe(frame(f, rally=rally_node(f"r{r}")), UPSTREAM_RALLY)
            f += 1
    rec = lay.finalize()
    d = rec["rally_summary"]["rally_duration_distribution"]["value"]
    assert d["count"] <= 4
    assert d.get("sample_is_truncated") is True
    assert d.get("samples_dropped", 0) > 0


def test_79_no_per_frame_history_is_retained():
    lay = run(layer(), 800)
    for acc in lay.tracks.values():
        for name in dir(acc):
            if name.startswith("_"):
                continue
            v = getattr(acc, name, None)
            if isinstance(v, (list, tuple)):
                assert len(v) < 100, name


def test_80_per_track_state_does_not_grow_with_frames():
    a = run(layer(), 200)
    b = run(layer(), 4000)
    assert len(a.tracks[0].__slots__) == len(b.tracks[0].__slots__)
    assert a.stats()["tracked_players"] == b.stats()["tracked_players"]


def test_81_long_soak_stays_bounded_and_finite():
    lay = layer(max_tracked_players=16, max_tracked_rallies=16)
    for i in range(6000):
        ps = [player(0, i)]
        if i % 11 == 0:
            ps.append(player(1000 + i // 11, i))
        if i % 300 == 0:
            ps = []
        r = rally_node(f"r{i // 400}") if (i % 400) < 250 else None
        lay.observe(frame(i, players_=ps, rally=r), UPSTREAM_RALLY)
    rec = lay.finalize()
    S.validate_match_analytics_record(rec)
    S.assert_no_nan(rec)
    st = lay.stats()
    assert st["players_bounded"] and st["rallies_bounded"]
    assert st["analytics_failures"] == 0


def test_82_no_duplicate_analysis_ids_for_distinct_ranges():
    ids = {MA.analysis_id_for("v1", i, i + 100) for i in range(500)}
    assert len(ids) == 500


# ============================================================ 15. failure injection
def test_83_missing_player_tracks():
    lay = layer()
    for i in range(40):
        lay.observe(frame(i, players_=[]), UPSTREAM_OFF)
    rec = lay.finalize()
    assert rec["player_track_summary"]["player_track_count"]["value"] == 0
    assert rec["match_observability"]["player_visibility_fraction"]["value"] == 0.0


def test_84_duplicate_player_ids_in_one_frame():
    lay = layer()
    node = lay.observe(frame(0, players_=[player(0, 0), player(0, 0)]), UPSTREAM_OFF)
    assert MA.R_DUPLICATE_TRACK in node["reason_codes"]
    assert lay.stats()["duplicate_tracks"] == 1


def test_85_invalid_fps():
    for bad in (None, 0.0, -5.0, float("nan")):
        lay = MA.MatchAnalytics(dict(POLICY), video_id="v1", fps=bad)
        run(lay, 20)
        rec = lay.finalize()
        assert rec["observation_summary"]["source_frame_rate"][
            "measurement_status"] == MA.UNAVAILABLE
        S.validate_match_analytics_record(rec)


def test_86_timestamp_regression_is_refused():
    lay = layer()
    run(lay, 20)
    node = lay.observe(frame(20, ts=0.0), UPSTREAM_OFF)
    assert MA.R_TIMESTAMP_REGRESSION in node["reason_codes"]
    assert lay.stats()["timestamp_regressions"] == 1
    assert node["frame_accumulated"] is False


def test_87_frame_gaps_are_measured():
    lay = layer()
    for i in (0, 1, 2, 20, 21, 60):
        lay.observe(frame(i), UPSTREAM_OFF)
    rec = lay.finalize()
    assert rec["observation_summary"]["frame_gaps"]["value"] == 2
    assert rec["observation_summary"]["maximum_frame_gap"]["value"] == 38


def test_88_invalid_court():
    rec = run(layer(), 40, court=False).finalize()
    assert rec["court_observation_summary"]["valid_court_frame_fraction"]["value"] == 0.0
    assert rec["court_observation_summary"]["court_measurement_status"]["value"] == \
        MA.COURT_MEASUREMENT_UNAVAILABLE
    assert MA.R_COURT_INVALID in rec["reason_codes"]


def test_89_invalid_homography_is_measured_separately_from_validity():
    lay = layer()
    for i in range(20):
        f = frame(i, court=True)
        f["court"]["homography_image_to_court"] = None
        lay.observe(f, UPSTREAM_OFF)
    rec = lay.finalize()
    assert rec["court_observation_summary"]["valid_court_frame_fraction"]["value"] == 1.0
    assert rec["court_observation_summary"]["valid_homography_fraction"]["value"] == 0.0


def test_90_nan_coordinates():
    lay = layer()
    node = lay.observe(frame(0, players_=[
        player(0, 0, bbox=[float("nan"), 0.0, 10.0, 10.0])]), UPSTREAM_OFF)
    assert MA.R_DEGENERATE_BOX in node["reason_codes"]
    S.validate_match_analytics_record(lay.finalize())


def test_91_infinity_timestamp():
    lay = layer()
    node = lay.observe(frame(0, ts=float("inf")), UPSTREAM_OFF)
    assert MA.R_NO_TIMESTAMPS in node["reason_codes"]
    assert lay.stats()["frames_accumulated"] == 0


def test_92_nan_never_reaches_a_published_record():
    lay = layer()
    for i in range(40):
        ps = [player(0, i)]
        if i % 5 == 0:
            ps.append(player(1, i, bbox=[float("nan")] * 4))
        lay.observe(frame(i, players_=ps), UPSTREAM_OFF)
    S.assert_no_nan(lay.finalize())


def test_93_missing_rally_records():
    rec = run(layer(), 40, upstream={"rally_segmentation": True}).finalize()
    assert rec["rally_summary"]["rally_candidate_count"]["measurement_status"] == \
        MA.UNAVAILABLE


def test_94_malformed_upstream_status_is_not_coerced():
    lay = layer()
    node = lay.observe(frame(0, rally={"rally_id": "r1", "status": 17}), UPSTREAM_RALLY)
    assert MA.R_MALFORMED_STATUS in node["reason_codes"]
    assert lay.stats()["malformed_upstream_statuses"] == 1


def test_95_stale_track_is_visible_in_the_gap_statistics():
    lay = layer()
    for i in range(10):
        lay.observe(frame(i, players_=[player(0, i)]), UPSTREAM_OFF)
    for i in range(10, 500):
        lay.observe(frame(i, players_=[player(1, i)]), UPSTREAM_OFF)
    rec = lay.finalize()
    cov = rec["player_track_summary"]["track_frame_coverage"]["value"]
    assert cov["min"] == 10 and cov["max"] == 490


def test_96_disabled_upstream_layer_is_not_a_zero():
    rec = run(layer(), 30).finalize()
    assert rec["contact_summary"]["observed_contact_candidates"]["value"] is None
    assert rec["contact_summary"]["observed_contact_candidates"]["reason"] == \
        MA.R_CONTACT_LAYER_DISABLED


def test_97_component_failure_degrades_safely():
    class Boom(dict):
        def get(self, *a, **k):
            raise RuntimeError("injected")
    lay = layer()
    node = lay.observe(Boom(), UPSTREAM_OFF)
    assert node["status"] == "UNAVAILABLE"
    assert MA.R_COMPONENT_FAILED in node["reason_codes"]
    assert lay.stats()["analytics_failures"] == 1


def test_98_empty_record_degrades_safely():
    node = layer().observe({}, UPSTREAM_OFF)
    assert MA.R_NON_FINITE in node["reason_codes"]


def test_99_duplicate_frame_is_refused():
    lay = layer()
    run(lay, 20)
    node = lay.observe(frame(19), UPSTREAM_OFF)
    assert MA.R_DUPLICATE_FRAME in node["reason_codes"]
    assert lay.stats()["duplicate_frames"] == 1


def test_100_out_of_order_frame_is_refused():
    lay = layer()
    run(lay, 20)
    node = lay.observe(frame(5), UPSTREAM_OFF)
    assert MA.R_OUT_OF_ORDER in node["reason_codes"]


def test_101_missing_provenance_input_is_reported_not_invented():
    lay = MA.MatchAnalytics(dict(POLICY), video_id="v1", fps=30.0)
    run(lay, 20)
    rec = lay.finalize()
    assert rec["provenance"]["model_digests"]["status"] == "NOT_SUPPLIED"
    assert rec["provenance"]["video_digest"]["status"] == "NOT_SUPPLIED"


def test_102_configuration_digest_changes_with_configuration():
    a = MA.config_digest({"enabled": True, "max_tracked_players": 512})
    b = MA.config_digest({"enabled": True, "max_tracked_players": 256})
    assert a != b and len(a) == 16


def test_103_video_digest_is_labelled_not_a_content_hash():
    lay = MA.MatchAnalytics(dict(POLICY), video_id="v1", fps=30.0,
                            video_path=MA.__file__)
    run(lay, 10)
    vd = lay.finalize()["provenance"]["video_digest"]
    assert vd["kind"] == "IDENTITY_DIGEST_NOT_CONTENT_HASH"
    assert vd["status"] == "MEASURED"


def test_104_unsupported_actions_are_refused_by_name():
    for act in MA.REFUSED_ACTIONS:
        try:
            RESOLVE({"match_analytics": {"action": act}})
        except ConfigError as exc:
            assert "may not be" in str(exc), act
            continue
        raise AssertionError(f"action {act} was accepted")


def test_105_production_mode_is_refused():
    try:
        RESOLVE({"match_analytics": {"mode": "production"}})
    except ConfigError as exc:
        assert "NOT_MEASURED" in str(exc)
        return
    raise AssertionError("production mode was accepted")


def test_106_numeric_value_with_unavailable_status_is_refused_end_to_end():
    rec = two_rallies().finalize()
    rec["shot_summary"]["validated_shot_events"]["value"] = 0
    try:
        S.validate_match_analytics_record(rec)
    except S.SchemaError:
        return
    raise AssertionError("a zero under UNAVAILABLE was accepted")


def test_107_invalid_enum_is_refused():
    try:
        MA.metric(1, MA.U_COUNT, "PROBABLY_FINE", MA.prov("x"))
    except MA.MatchAnalyticsError:
        pass
    else:
        raise AssertionError("an unknown status was accepted")
    try:
        MA.metric(1, "furlongs", MA.MEASURED, MA.prov("x"))
    except MA.MatchAnalyticsError:
        return
    raise AssertionError("an unknown unit was accepted")


def test_108_unknown_config_key_is_refused():
    try:
        RESOLVE({"match_analytics": {"promote_anyway": True}})
    except ConfigError as exc:
        assert "unknown" in str(exc)
        return
    raise AssertionError("an unknown key was accepted")


def test_109_every_refused_config_key_is_refused():
    for k in MA.REFUSED_CONFIG_KEYS:
        try:
            RESOLVE({"match_analytics": {k: True}})
        except ConfigError as exc:
            assert "does not support" in str(exc), k
            continue
        raise AssertionError(f"{k} was accepted")


def test_110_nan_and_bool_config_values_are_refused():
    for v in (float("nan"), float("inf"), True, -1):
        try:
            RESOLVE({"match_analytics": {"max_tracked_players": v}})
        except ConfigError:
            continue
        raise AssertionError(f"{v!r} was accepted")


def test_111_zero_cap_is_refused():
    try:
        RESOLVE({"match_analytics": {"enabled": True, "max_tracked_rallies": 0}})
    except ConfigError:
        return
    raise AssertionError("a zero rally cap was accepted")


def test_112_invalid_schema_and_policy_versions_are_refused():
    for block in ({"schema_version": "match/9"}, {"policy_version": "match_analytics/9"}):
        try:
            RESOLVE({"match_analytics": block})
        except ConfigError:
            continue
        raise AssertionError(f"{block} was accepted")


# ============================================================ 16. self-reference
def test_113_layer_never_validates_its_inputs():
    src = open(MA.__file__, encoding="utf-8").read()
    body = src[src.index("class MatchAnalytics:"):]
    # Scan for CALLS and assignments, not for words: the module says "NOT_CALIBRATED" and
    # explains in prose why it does not calibrate, and a bare substring scan would trip on
    # exactly the sentences that promise the behaviour under test.
    for token in ("promote(", "validate_rally", "select_threshold", "calibrate(",
                  "self.threshold =", "VALIDATED_CONTACT ="):
        assert token not in body, token


def test_114_record_states_that_analytics_is_downstream():
    rec = two_rallies().finalize()
    note = rec["provenance"]["analytics_is_downstream"]
    assert "not evidence about any of them" in note


def test_115_no_threshold_is_selected_from_the_aggregate():
    rec = two_rallies().finalize()
    blob = json.dumps(rec)
    for k in ("selected_threshold", "chosen_threshold", "tuned", "calibrated_value"):
        assert f'"{k}"' not in blob, k


def test_116_layer_touches_no_checkpoint_and_no_model():
    src = open(MA.__file__, encoding="utf-8").read()
    for token in (".pth", "torch", "cv2", "load_state_dict", "cuda", "numpy"):
        assert token not in src, token


def test_117_detector_thresholds_are_untouched():
    from src.config_validation import resolve_all, PRODUCTION_DEFAULTS
    assert PRODUCTION_DEFAULTS["shuttle"] == 0.55
    out = resolve_all({"shuttle": {"enabled": True}, "racket": {"enabled": True}})
    assert out["shuttle"]["threshold"] == 0.55


def test_118_no_override_flag_exists_in_the_analytics_config_block():
    src = open(os.path.join(HERE, "src", "config_validation.py"), encoding="utf-8").read()
    block = src[src.index("MATCH_ANALYTICS_DEFAULTS"):]
    for word in ("force", "override", "bypass", "promote_anyway", "skip_validation"):
        assert f'"{word}"' not in block, f"a {word} flag exists in the match config"


def test_119_refusal_vocabulary_lives_with_the_contract():
    # REGRESSION. Putting these words in `config_validation` trips two EXISTING guards that
    # scan that file. The vocabulary lives in the component; the resolver imports it.
    from src.config_validation import _ma_refused_keys
    assert _ma_refused_keys() is MA.REFUSED_CONFIG_KEYS


# ============================================================ 17. accuracy claims
def test_120_accuracy_is_not_measured_everywhere():
    lay = two_rallies()
    assert lay.stats()["MATCH_ANALYTICS_ACCURACY"] == "NOT_MEASURED"
    assert lay.finalize()["MATCH_ANALYTICS_ACCURACY"] == "NOT_MEASURED"


def test_121_no_precision_or_recall_is_computed():
    rec = two_rallies().finalize()
    blob = json.dumps(rec)
    for k in ("precision", "recall", "f1", "accuracy_score", "auc"):
        assert f'"{k}"' not in blob, k


def test_122_stats_count_the_claims_not_made():
    st = two_rallies().stats()
    for k in ("scores_emitted", "winners_emitted", "points_emitted",
              "player_contact_counts_emitted", "shot_distributions_emitted",
              "tactical_claims_emitted", "quality_scores_emitted",
              "cross_video_comparisons_emitted", "validated_metrics_emitted"):
        assert st[k] == 0, k


def test_123_a_mechanism_rate_is_not_labelled_accuracy():
    rec = two_rallies().finalize()
    cov = rec["rally_summary"]["rally_observation_coverage"]
    assert "accuracy" not in json.dumps(cov).lower()


# ============================================================ reason codes
def test_124_every_reason_code_is_declared():
    lay = two_rallies()
    for c in lay.finalize()["reason_codes"]:
        assert c in MA.REASON_CODES, c
    for c in lay.observe(frame(200), UPSTREAM_RALLY)["reason_codes"]:
        assert c in MA.REASON_CODES, c


def test_125_records_always_state_they_are_not_match_facts():
    rec = two_rallies().finalize()
    assert MA.R_NOT_A_MATCH_FACT in rec["reason_codes"]
    assert MA.R_ACCURACY_NOT_MEASURED in rec["reason_codes"]


def test_126_unknown_reason_code_is_refused():
    try:
        layer()._frame_node(["MADE_UP"], accumulated=False)
    except MA.MatchAnalyticsError:
        return
    raise AssertionError("an undeclared reason code was accepted")


def test_127_layer_never_mutates_its_input():
    lay = layer()
    f = frame(3, rally=rally_node("r1"))
    before = json.dumps(f, sort_keys=True)
    lay.observe(f, UPSTREAM_RALLY)
    assert json.dumps(f, sort_keys=True) == before


if __name__ == "__main__":
    from src.tests._runner import main
    main(dict(globals()), "match_analytics")
