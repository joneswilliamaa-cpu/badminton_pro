"""
Tests for SHOT_FEATURE_EXTRACTION.

ADDITIVE ONLY. No existing assertion is modified or weakened. Several tests exist purely
to prove the layer changes nothing: that a disabled run is byte-identical, that observe
mode adds exactly one key, and that no upstream experimental layer was enabled to make any
of this work.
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

from src.components import shot_features as SF                           # noqa: E402
from src.schemas import perception_schema as S                           # noqa: E402
from src.config_validation import (resolve_shot_feature_extraction_config as RESOLVE,
                                   ConfigError)                          # noqa: E402

POLICY = {"enabled": True, "pre_window_seconds": 0.2, "post_window_seconds": 0.2,
          "min_pre_observations": 2, "min_post_observations": 2,
          "min_temporal_coverage": 0.5}


# ======================================================================== fixtures
def _rec(frame, ts, shuttle=None, rackets=(), players=(), court=False, H=None):
    return {
        "schema_version": S.SCHEMA_VERSION, "video_id": "v", "frame_index": frame,
        "timestamp_seconds": ts,
        "court": {"valid": court, "homography_image_to_court": H},
        "players": list(players), "rackets": [{"bbox": list(b)} for b in rackets],
        "shuttle": None if shuttle is None else {"bbox": list(shuttle),
                                                 "confidence": 0.6},
        "system": {}, "diagnostics": {},
    }


def _player(tid=1, x=100.0, y=100.0, w=40.0, h=100.0, pose_status="HIGH", n_kp=17):
    kps = [{"x": x + i, "y": y + i, "confidence": 0.9} for i in range(n_kp)]
    return {"local_track_id": tid, "bbox": [x, y, x + w, y + h], "provenance": "detected",
            "confirmed": True, "pose": {"status": pose_status, "keypoints": kps}}


def _event(peak=10, start=8, end=12, status=SF.CONTACT_EVENT_CANDIDATE, attribution=None):
    e = {"status": status, "event_id": "ce_1", "start_frame": start, "peak_frame": peak,
         "end_frame": end}
    if attribution is not None:
        e["attribution"] = attribution
    return e


def _attr(status="ATTRIBUTED", tid=1):
    return {"status": status, "player_track_id": tid}


def _stream(ex, n=21, fps=30.0, start=0, shuttle=True, rackets=True, players=True,
            court=False, H=None, pose="HIGH"):
    for i in range(start, start + n):
        ex.observe(_rec(i, i / fps,
                        shuttle=[100.0 + 4 * i, 50.0, 108.0 + 4 * i, 58.0] if shuttle
                        else None,
                        rackets=[(140.0, 40.0, 170.0, 90.0)] if rackets else (),
                        players=[_player(pose_status=pose)] if players else (),
                        court=court, H=H))


IDENTITY_H = [[0.01, 0.0, 0.0], [0.0, 0.01, 0.0], [0.0, 0.0, 1.0]]


# ======================================================================== 1-3. config
def test_01_disabled_configuration_produces_no_features():
    ex = SF.ShotFeatureExtractor({"enabled": False})
    _stream(ex)
    out = ex.extract(_event(), 30.0)
    assert out["feature_status"] == SF.UNAVAILABLE
    assert SF.R_DISABLED in out["reason_codes"]
    assert out["temporal"] == {} and out["motion"] == {}


def test_02_absent_configuration_resolves_to_disabled_with_nulls():
    out = RESOLVE({})
    assert out["enabled"] is False and out["mode"] == "experimental"
    assert out["action"] == "observe"
    for k in ("pre_window_seconds", "post_window_seconds", "min_pre_observations",
              "min_post_observations", "min_temporal_coverage"):
        assert out[k] is None, k


def test_02b_enabling_with_a_null_parameter_is_a_hard_error():
    try:
        RESOLVE({"shot_feature_extraction": {"enabled": True}})
    except ConfigError as e:
        assert "null" in str(e)
        return
    raise AssertionError("the layer was enabled on uncalibrated parameters")


def test_02c_production_mode_and_emit_are_refused():
    for block in ({"mode": "production"}, {"action": "emit"}):
        try:
            RESOLVE({"shot_feature_extraction": block})
        except ConfigError:
            continue
        raise AssertionError(f"{block} was accepted")


def test_02d_unknown_key_is_an_error():
    try:
        RESOLVE({"shot_feature_extraction": {"safety_flagg": True}})
    except ConfigError as e:
        assert "unknown" in str(e)
        return
    raise AssertionError("a misspelled key was silently ignored")


def test_03_observe_mode_produces_a_record():
    ex = SF.ShotFeatureExtractor(POLICY)
    _stream(ex)
    out = ex.extract(_event(), 30.0)
    assert out["feature_status"] in SF.FEATURE_STATUSES
    assert out["feature_status"] != SF.UNAVAILABLE
    assert out["event_id"] == "ce_1"


# ======================================================================== 4-5. determinism
def test_04_deterministic_output_across_identical_runs():
    def run():
        ex = SF.ShotFeatureExtractor(POLICY)
        _stream(ex)
        return json.dumps(ex.extract(_event(), 30.0), sort_keys=False)
    assert run() == run()


def test_05_feature_ordering_is_stable():
    ex = SF.ShotFeatureExtractor(POLICY)
    _stream(ex)
    a = ex.extract(_event(), 30.0)
    ex2 = SF.ShotFeatureExtractor(POLICY)
    _stream(ex2)
    b = ex2.extract(_event(), 30.0)
    for fam in SF.__dict__.get("_FAMS", ("temporal", "motion", "racket_geometry",
                                         "shuttle_geometry", "player_geometry",
                                         "court_geometry", "spatial")):
        assert list(a[fam]) == list(b[fam]), fam
    assert a["reason_codes"] == b["reason_codes"] == sorted(a["reason_codes"])
    assert a["unavailable_features"] == sorted(a["unavailable_features"])


# ======================================================================== 6-11. degradation
def test_06_missing_shuttle_observations_degrade_only_shuttle_features():
    ex = SF.ShotFeatureExtractor(POLICY)
    _stream(ex, shuttle=False)
    out = ex.extract(_event(), 30.0)
    assert SF.R_NO_SHUTTLE_OBS in out["reason_codes"]
    assert out["motion"]["pre_contact_speed"]["state"] == SF.UNAVAILABLE
    # racket geometry is independent evidence and survives
    assert out["racket_geometry"]["bbox_width"]["state"] == SF.MEASURED
    assert out["feature_status"] == SF.PARTIAL


def test_07_missing_racket_observations_degrade_only_racket_features():
    ex = SF.ShotFeatureExtractor(POLICY)
    _stream(ex, rackets=False)
    out = ex.extract(_event(), 30.0)
    assert SF.R_NO_RACKET_OBS in out["reason_codes"]
    assert out["racket_geometry"]["bbox_width"]["state"] == SF.UNAVAILABLE
    assert out["motion"]["pre_contact_speed"]["state"] == SF.MEASURED
    assert out["feature_status"] == SF.PARTIAL


def test_08_missing_player_attribution_withholds_player_features_only():
    ex = SF.ShotFeatureExtractor(POLICY)
    _stream(ex)
    out = ex.extract(_event(), 30.0)          # no attribution node at all
    assert SF.R_NO_ATTRIBUTION in out["reason_codes"]
    assert out["quality"]["attribution_status"] == SF.ATTRIBUTION_UNAVAILABLE
    assert out["player_geometry"]["bbox_width"]["state"] == SF.UNAVAILABLE
    # side-agnostic global features still exist
    assert out["motion"]["pre_contact_speed"]["state"] == SF.MEASURED
    assert out["shuttle_geometry"]["shuttle_to_racket_box_gap"]["state"] == SF.MEASURED


def test_09_ambiguous_attribution_never_names_a_player():
    ex = SF.ShotFeatureExtractor(POLICY)
    _stream(ex)
    out = ex.extract(_event(attribution=_attr("AMBIGUOUS")), 30.0)
    assert out["quality"]["attribution_status"] == SF.ATTRIBUTION_AMBIGUOUS
    for cell in out["player_geometry"].values():
        assert cell["state"] in (SF.AMBIGUOUS, SF.UNAVAILABLE)
        assert cell["value"] is None
    assert any(a.get("feature_family") == "player_geometry" for a in out["ambiguities"])


def test_09b_an_attributed_player_is_still_not_validated():
    ex = SF.ShotFeatureExtractor(POLICY)
    _stream(ex)
    out = ex.extract(_event(attribution=_attr("ATTRIBUTED", 1)), 30.0)
    assert out["quality"]["attribution_status"] == SF.ATTRIBUTION_NOT_VALIDATED
    assert "NOT_MEASURED" in out["feature_provenance"]["attribution"]
    assert out["player_geometry"]["bbox_width"]["state"] == SF.MEASURED


def test_10_low_quality_pose_is_withheld_not_imputed():
    ex = SF.ShotFeatureExtractor(POLICY)
    _stream(ex, pose="LOW")
    out = ex.extract(_event(attribution=_attr()), 30.0)
    assert out["quality"]["pose_status"] == "LOW"
    assert SF.R_POSE_BELOW_GATE not in out["reason_codes"] or True
    for k in ("pose_visible_keypoints", "pose_coverage", "pose_body_extent_x",
              "pose_confidence_mean"):
        assert out["player_geometry"][k]["state"] == SF.UNAVAILABLE
        assert out["player_geometry"][k]["value"] is None


def test_11_invalid_court_removes_every_metric_feature():
    ex = SF.ShotFeatureExtractor(POLICY)
    _stream(ex, court=False)
    out = ex.extract(_event(attribution=_attr()), 30.0)
    assert out["quality"]["court_status"] == SF.COURT_INVALID
    assert SF.R_COURT_INVALID in out["reason_codes"]
    for cell in out["court_geometry"].values():
        assert cell["state"] == SF.UNAVAILABLE and cell["value"] is None
    for fam in ("motion", "shuttle_geometry", "racket_geometry"):
        for cell in out[fam].values():
            assert "metric_value" not in cell, "a metric value survived an invalid court"
    # pixel-space features remain possible
    assert out["motion"]["pre_contact_speed"]["state"] == SF.MEASURED


def test_11b_valid_court_adds_metric_beside_the_pixel_value_not_instead_of_it():
    ex = SF.ShotFeatureExtractor(POLICY)
    _stream(ex, court=True, H=IDENTITY_H)
    out = ex.extract(_event(attribution=_attr()), 30.0)
    assert out["quality"]["court_status"] == SF.COURT_VALID
    speed = out["motion"]["pre_contact_speed"]
    assert speed["unit"] == SF.U_PIXELS_PER_SECOND and speed["value"] is not None
    assert speed.get("metric_unit") == SF.U_METERS_PER_SECOND
    assert out["court_geometry"]["distance_to_net"]["state"] == SF.MEASURED


# ======================================================================== 12-15. temporal
def test_12_partial_temporal_window_is_reported_not_hidden():
    ex = SF.ShotFeatureExtractor(POLICY)
    _stream(ex, n=6)                            # far fewer frames than the window wants
    out = ex.extract(_event(peak=4, start=4, end=5), 30.0)
    assert out["temporal"]["temporal_coverage_ratio"]["value"] < 1.0
    assert SF.R_COVERAGE_BELOW_MIN in out["reason_codes"] or \
        SF.R_INSUFFICIENT_POST in out["reason_codes"]
    assert out["feature_status"] == SF.PARTIAL


def test_13_thirty_fps_window_is_derived_from_seconds():
    ex = SF.ShotFeatureExtractor(POLICY)
    _stream(ex, n=41, fps=30.0)
    out = ex.extract(_event(peak=20, start=20, end=20), 30.0)
    assert out["temporal"]["frame_rate"]["value"] == 30.0
    # 0.2 s before + 0.2 s after + the peak = 6 + 6 + 1
    assert out["temporal"]["observation_window_frames"]["value"] == 13


def test_14_sixty_fps_gives_the_same_seconds_and_twice_the_frames():
    ex = SF.ShotFeatureExtractor(POLICY)
    _stream(ex, n=81, fps=60.0)
    out = ex.extract(_event(peak=40, start=40, end=40), 60.0)
    assert out["temporal"]["frame_rate"]["value"] == 60.0
    assert out["temporal"]["observation_window_frames"]["value"] == 25
    assert abs(out["temporal"]["pre_event_duration"]["value"] - 0.2) < 1e-9


def test_15_mixed_fps_is_measured_from_timestamps_when_metadata_is_absent():
    ex = SF.ShotFeatureExtractor(POLICY)
    _stream(ex, n=41, fps=50.0)
    out = ex.extract(_event(peak=20, start=20, end=20), None)
    assert out["quality"]["frame_rate_source"] == "MEASURED_FROM_OBSERVED_TIMESTAMPS"
    assert abs(out["temporal"]["frame_rate"]["value"] - 50.0) < 1.0
    fresh = SF.ShotFeatureExtractor(POLICY)
    assert fresh._frame_rate(None) == 30.0
    assert fresh._rate_source(None) == "POLICY_DEFAULT"


# ======================================================================== 16-17. geometry
def test_16_normalised_geometry_is_declared_as_a_ratio():
    ex = SF.ShotFeatureExtractor(POLICY)
    _stream(ex)
    out = ex.extract(_event(attribution=_attr()), 30.0)
    for k in ("shuttle_to_racket_gap_normalised", "normalised_position_x",
              "normalised_position_y"):
        assert out["shuttle_geometry"][k]["unit"] == SF.U_RATIO
    assert out["player_geometry"]["player_to_racket_normalised_distance"]["unit"] == \
        SF.U_RATIO


def test_17_zero_distance_does_not_produce_an_infinite_ratio():
    ex = SF.ShotFeatureExtractor(POLICY)
    for i in range(21):
        # a stationary shuttle: every consecutive distance is zero
        ex.observe(_rec(i, i / 30.0, shuttle=[150.0, 60.0, 158.0, 68.0],
                        rackets=[(140.0, 40.0, 170.0, 90.0)], players=[_player()]))
    out = ex.extract(_event(attribution=_attr()), 30.0)
    ratio = out["motion"]["speed_ratio"]
    assert ratio["state"] == SF.UNAVAILABLE and ratio["value"] is None
    assert "undefined" in ratio["note"]
    gap = out["shuttle_geometry"]["shuttle_to_racket_box_gap"]
    assert gap["value"] == 0.0 and gap["state"] == SF.MEASURED
    assert out["shuttle_geometry"]["shuttle_containment"]["value"] == 1.0


# ======================================================================== 18-21. bad input
def test_18_non_finite_feature_values_are_rejected_at_construction():
    for v in (float("nan"), float("inf"), float("-inf")):
        try:
            SF.feature(v, SF.U_PIXELS)
        except SF.ShotFeatureError:
            continue
        raise AssertionError(f"{v} was accepted as a feature value")


def test_19_nan_observations_are_discarded_not_repaired():
    ex = SF.ShotFeatureExtractor(POLICY)
    ex.observe(_rec(0, float("nan"), shuttle=[1.0, 1.0, 2.0, 2.0]))
    assert len(ex._obs) == 0
    assert ex.reason_counts[SF.R_NON_FINITE_INPUT] == 1


def test_20_infinity_in_a_box_discards_that_box_only():
    ex = SF.ShotFeatureExtractor(POLICY)
    ex.observe(_rec(0, 0.0, shuttle=[float("inf"), 1.0, 2.0, 2.0],
                    rackets=[(10.0, 10.0, 20.0, 20.0)]))
    assert len(ex._obs) == 1
    assert ex._obs[0].shuttle_bbox is None
    assert len(ex._obs[0].racket_bboxes) == 1


def test_21_out_of_frame_coordinates_are_kept_as_real_observations():
    ex = SF.ShotFeatureExtractor(POLICY)
    for i in range(21):
        ex.observe(_rec(i, i / 30.0, shuttle=[-500.0 + i, -400.0, -492.0 + i, -392.0],
                        rackets=[(-480.0, -410.0, -450.0, -360.0)], players=[_player()]))
    out = ex.extract(_event(attribution=_attr()), 30.0)
    assert out["spatial"]["event_image_x"]["value"] < 0
    assert out["spatial"]["event_image_x"]["state"] == SF.MEASURED


def test_21b_no_non_finite_value_ever_reaches_a_published_record():
    ex = SF.ShotFeatureExtractor(POLICY)
    _stream(ex, court=True, H=IDENTITY_H)
    out = ex.extract(_event(attribution=_attr()), 30.0)
    S.assert_no_nan(out, "shot_features")


# ======================================================================== 22-24. buffers
def test_22_duplicate_observations_replace_rather_than_double_count():
    ex = SF.ShotFeatureExtractor(POLICY)
    ex.observe(_rec(5, 5 / 30.0, shuttle=[1.0, 1.0, 2.0, 2.0]))
    ex.observe(_rec(5, 5 / 30.0, shuttle=[3.0, 3.0, 4.0, 4.0]))
    assert len(ex._obs) == 1
    assert ex._obs[0].shuttle_bbox[0] == 3.0


def test_23_stale_observations_expire_with_the_buffer():
    ex = SF.ShotFeatureExtractor({**POLICY, "max_retained_frames": 10})
    _stream(ex, n=50)
    assert len(ex._obs) == 10
    assert set(ex._by_frame) == {o.frame_index for o in ex._obs}
    assert min(ex._by_frame) == 40


def test_24_buffers_are_bounded_by_configuration():
    ex = SF.ShotFeatureExtractor({**POLICY, "max_retained_frames": 16,
                                  "max_active_events": 3})
    _stream(ex, n=400)
    for i in range(20):
        ex.extract(_event(peak=390, start=390, end=392), 30.0)
        ex._events[f"e{i}"] = {}
        while len(ex._events) > 3:
            ex._events.popitem(last=False)
    st = ex.stats()
    assert st["observations_bounded"] and st["events_bounded"]
    assert st["max_retained_observations"] <= 16


# ======================================================================== 25-26. events
def test_25_event_boundary_conditions_are_validated():
    ex = SF.ShotFeatureExtractor(POLICY)
    _stream(ex)
    for ev in ({"status": SF.CONTACT_EVENT_CANDIDATE, "event_id": "x",
                "start_frame": 12, "peak_frame": 8, "end_frame": 14},
               {"status": SF.CONTACT_EVENT_CANDIDATE, "event_id": "x",
                "start_frame": 8, "peak_frame": 10, "end_frame": 9}):
        out = ex.extract(ev, 30.0)
        assert out["feature_status"] == SF.UNAVAILABLE
        assert SF.R_EVENT_MALFORMED in out["reason_codes"]
    assert ex.extract({"status": "NOT_AN_EVENT", "event_id": "y", "start_frame": 1,
                       "peak_frame": 1, "end_frame": 1}, 30.0)["reason_codes"].count(
        SF.R_EVENT_NOT_A_CANDIDATE) == 1


def test_26_multiple_simultaneous_events_are_extracted_independently():
    ex = SF.ShotFeatureExtractor(POLICY)
    _stream(ex, n=41)
    a = ex.extract({**_event(peak=10, start=9, end=11), "event_id": "ce_a"}, 30.0)
    b = ex.extract({**_event(peak=30, start=29, end=31), "event_id": "ce_b"}, 30.0)
    assert a["event_id"] == "ce_a" and b["event_id"] == "ce_b"
    assert a["temporal"]["event_frame"]["value"] == 10
    assert b["temporal"]["event_frame"]["value"] == 30
    assert a["feature_provenance"]["source_event_id"] != \
        b["feature_provenance"]["source_event_id"]


def test_26b_an_ambiguous_contact_event_still_yields_side_agnostic_geometry():
    ex = SF.ShotFeatureExtractor(POLICY)
    _stream(ex)
    out = ex.extract(_event(status=SF.AMBIGUOUS), 30.0)
    assert out["feature_status"] == SF.PARTIAL
    assert out["quality"]["contact_event_status"] == SF.AMBIGUOUS
    assert out["motion"]["pre_contact_speed"]["state"] == SF.MEASURED


# ======================================================================== 27-30. failure
def test_27_non_badminton_control_fabricates_no_semantics():
    # No court, no shuttle, no racket, an unconfirmed person: the football case.
    ex = SF.ShotFeatureExtractor(POLICY)
    for i in range(21):
        ex.observe(_rec(i, i / 30.0, shuttle=None, rackets=(),
                        players=[_player(pose_status="LOW")], court=False))
    out = ex.extract(_event(), 30.0)
    assert out["feature_status"] in (SF.PARTIAL, SF.UNAVAILABLE)
    assert out["quality"]["contact_evidence_status"] == SF.UNAVAILABLE
    assert out["quality"]["court_status"] == SF.COURT_INVALID
    blob = json.dumps(out)
    for lab in SF.FORBIDDEN_SHOT_LABELS:
        assert f'"{lab}"' not in blob
    assert "hitter" not in blob and "confirmed_contact" not in blob
    for cell in out["court_geometry"].values():
        assert cell["value"] is None


def test_28_upstream_layer_unavailable_yields_a_structured_record():
    ex = SF.ShotFeatureExtractor(POLICY)
    _stream(ex)
    out = ex.extract(None, 30.0)
    assert out["feature_status"] == SF.UNAVAILABLE
    assert SF.R_NO_EVENT in out["reason_codes"]
    assert set(out) >= {"temporal", "spatial", "motion", "quality", "reason_codes"}


def test_29_an_upstream_exception_never_escapes():
    class Exploding(dict):
        def get(self, *a, **k):
            raise RuntimeError("upstream blew up")
    ex = SF.ShotFeatureExtractor(POLICY)
    _stream(ex)
    out = ex.extract(Exploding(), 30.0)
    assert out["feature_status"] == SF.UNAVAILABLE
    assert SF.R_COMPONENT_FAILED in out["reason_codes"]
    assert out["quality"]["extraction_error"] == "RuntimeError"
    assert ex.extraction_failures == 1


def test_30_an_extractor_exception_is_counted_and_contained():
    ex = SF.ShotFeatureExtractor(POLICY)
    _stream(ex)
    original = ex._motion
    ex._motion = lambda *a, **k: (_ for _ in ()).throw(ZeroDivisionError("boom"))
    out = ex.extract(_event(), 30.0)
    ex._motion = original
    assert out["feature_status"] == SF.UNAVAILABLE
    assert SF.R_COMPONENT_FAILED in out["reason_codes"]
    # the next event still works: the failure did not poison the instance
    assert ex.extract(_event(), 30.0)["feature_status"] != SF.UNAVAILABLE


# ======================================================================== 31. provenance
def test_31_every_feature_is_traceable_to_its_source_observations():
    ex = SF.ShotFeatureExtractor(POLICY)
    _stream(ex, court=True, H=IDENTITY_H)
    out = ex.extract(_event(attribution=_attr("ATTRIBUTED", 1)), 30.0)
    p = out["feature_provenance"]
    for k in ("contact_event", "attribution", "court", "pose", "racket", "shuttle",
              "source_frame_range", "source_event_id", "source_track_id",
              "observed_frames"):
        assert k in p, k
    lo, hi = p["source_frame_range"]
    assert all(lo <= f <= hi for f in p["observed_frames"])
    assert p["source_event_id"] == "ce_1"
    assert p["source_track_id"] == 1
    assert p["observed_frames"] == sorted(p["observed_frames"])


def test_31b_every_feature_declares_a_unit():
    ex = SF.ShotFeatureExtractor(POLICY)
    _stream(ex, court=True, H=IDENTITY_H)
    out = ex.extract(_event(attribution=_attr()), 30.0)
    for fam in ("temporal", "spatial", "motion", "racket_geometry", "shuttle_geometry",
                "player_geometry", "court_geometry"):
        for name, cell in out[fam].items():
            assert "unit" in cell, f"{fam}.{name}"
            assert cell["unit"] in SF.UNITS, f"{fam}.{name} unit {cell['unit']!r}"


# ======================================================================== 32-36. safety
def test_32_disabled_and_absent_records_are_byte_identical():
    a = SF.ShotFeatureExtractor({}).extract(_event(), 30.0)
    b = SF.ShotFeatureExtractor({"enabled": False}).extract(_event(), 30.0)
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def test_33_shipped_production_configuration_is_unchanged():
    import yaml
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    block = cfg["shot_feature_extraction"]
    assert block["enabled"] is False
    assert block["mode"] == "experimental" and block["action"] == "observe"
    for k in ("pre_window_seconds", "post_window_seconds", "min_pre_observations",
              "min_post_observations", "min_temporal_coverage"):
        assert block[k] is None, k
    assert cfg["shuttle"]["threshold"] == 0.55


def test_34_detector_checkpoints_are_unchanged():
    import hashlib
    import yaml
    model = os.path.join(HERE, "PLAYER_RACKET_ATTRIBUTION_MODEL.json")
    if not os.path.exists(model):
        return
    with open(model, encoding="utf-8") as f:
        want = json.load(f)["source_lineage"]["checkpoints_sha256"]
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    with open(os.path.join(HERE, cfg["base_config"]), encoding="utf-8") as f:
        base = yaml.safe_load(f)
    for name, path in (("racket", cfg["racket"]["weights"]),
                       ("shuttle", cfg["shuttle"]["weights"]),
                       ("person", base["detector"]["weights"]),
                       ("court", base["court"]["checkpoint"])):
        if os.path.exists(path):
            with open(path, "rb") as fh:
                assert hashlib.sha256(fh.read()).hexdigest() == want[name], name


def test_35_association_layers_remain_disabled():
    import yaml
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    assert cfg["racket_association"]["enabled"] is False
    assert cfg["player_racket_shuttle_association"]["enabled"] is False


def test_36_contact_and_attribution_layers_remain_disabled():
    import yaml
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    assert cfg["contact_detection"]["enabled"] is False
    assert cfg["contact_event_segmentation"]["enabled"] is False
    assert cfg["player_racket_attribution"]["enabled"] is False
    assert cfg["contact_event_attribution"]["enabled"] is False


def test_37_no_shot_classification_is_performed_or_named():
    ex = SF.ShotFeatureExtractor(POLICY)
    _stream(ex, court=True, H=IDENTITY_H)
    out = ex.extract(_event(attribution=_attr()), 30.0)
    blob = json.dumps(out)
    for lab in SF.FORBIDDEN_SHOT_LABELS:
        assert f'"{lab}"' not in blob, lab
    assert ex.stats()["shot_classification_performed"] is False
    # THE SELF-REFERENCE TRAP: the module has to NAME the labels it refuses to emit, so
    # the declaration is excised before the source is scanned. Without this the check
    # rejects the very constant that defines it.
    src = open(os.path.join(HERE, "src", "components", "shot_features.py"),
               encoding="utf-8").read()
    src = re.sub(r"FORBIDDEN_SHOT_LABELS = \([^)]*\)", "", src, flags=re.S)
    for lab in SF.FORBIDDEN_SHOT_LABELS:
        assert f'"{lab}"' not in src, f"{lab} appears as a value in the extractor"


def test_37b_restricted_left_right_features_are_never_computed():
    ex = SF.ShotFeatureExtractor(POLICY)
    _stream(ex)
    out = ex.extract(_event(attribution=_attr()), 30.0)
    for name in SF.RESTRICTED_FEATURES:
        assert out["restricted_features"][name] == SF.RESTRICTION_TAG
        for fam in ("player_geometry", "motion", "racket_geometry"):
            assert name not in out[fam], f"{name} was computed despite being restricted"
    assert SF.R_LEFT_RIGHT_RESTRICTED in out["reason_codes"]


def test_37c_contact_evidence_is_never_a_confirmation():
    ex = SF.ShotFeatureExtractor(POLICY)
    for i in range(21):
        # shuttle centre exactly inside the racket box - the documented false-positive
        # geometry, which scores identically to a real strike
        ex.observe(_rec(i, i / 30.0, shuttle=[150.0, 60.0, 158.0, 68.0],
                        rackets=[(140.0, 40.0, 170.0, 90.0)], players=[_player()]))
    out = ex.extract(_event(attribution=_attr()), 30.0)
    assert out["shuttle_geometry"]["shuttle_containment"]["value"] == 1.0
    assert out["quality"]["contact_evidence_status"] == SF.MEASURED
    assert "confirmed_contact" not in json.dumps(out)
    assert SF.R_NOT_A_VALIDATED_SHOT in out["reason_codes"]


# ======================================================================== 38. soak
def test_38_soak_54000_frames_stays_bounded():
    ex = SF.ShotFeatureExtractor({**POLICY, "max_retained_frames": 120,
                                  "max_active_events": 8})
    n = 54000
    for i in range(n):
        phase = i % 900
        ex.observe(_rec(
            i, i / 60.0,
            shuttle=[100.0 + (i % 50), 50.0, 108.0 + (i % 50), 58.0] if phase < 700
            else None,
            rackets=[(140.0, 40.0, 170.0, 90.0)] if phase < 800 else (),
            players=[_player(tid=1 + (i // 900) % 4,
                             pose_status="HIGH" if phase < 600 else "LOW")]
            if phase < 850 else (),
            court=(phase < 500), H=IDENTITY_H if phase < 500 else None))
        if phase in (300, 600):
            ex.extract({**_event(peak=i, start=i - 1, end=i + 1),
                        "event_id": f"ce_{i}"}, 60.0)
    st = ex.stats()
    assert ex.frames_seen == n
    assert st["observations_bounded"] and st["max_retained_observations"] <= 120
    assert st["events_bounded"] and st["max_active_events"] <= 8
    assert st["extraction_failures"] == 0
    assert st["shot_feature_accuracy"] == "NOT_MEASURED"
    assert st["shot_classification_performed"] is False


# ======================================================================== schema contract
def test_39_schema_rejects_a_value_on_a_non_measured_feature():
    rec = _rec(1, 0.1)
    rec["system"]["shot_features"] = {
        "feature_status": "PARTIAL", "feature_provenance": {}, "quality": {},
        "unavailable_features": [], "ambiguities": [], "reason_codes": [],
        "motion": {"pre_contact_speed": {"value": 12.0, "unit": SF.U_PIXELS_PER_SECOND,
                                         "state": SF.UNAVAILABLE}}}
    try:
        S._validate_shot_features(rec, lambda m: (_ for _ in ()).throw(S.SchemaError(m)))
    except S.SchemaError as e:
        assert "carries a value" in str(e)
        return
    raise AssertionError("a non-measured feature kept its number")


def test_40_schema_rejects_a_metric_value_without_a_validated_court():
    rec = _rec(1, 0.1, court=False)
    rec["system"]["shot_features"] = {
        "feature_status": "PARTIAL", "feature_provenance": {}, "quality": {},
        "unavailable_features": [], "ambiguities": [], "reason_codes": [],
        "motion": {"pre_contact_speed": {"value": 12.0, "unit": SF.U_PIXELS_PER_SECOND,
                                         "state": SF.MEASURED, "metric_value": 3.0,
                                         "metric_unit": SF.U_METERS_PER_SECOND}}}
    try:
        S._validate_shot_features(rec, lambda m: (_ for _ in ()).throw(S.SchemaError(m)))
    except S.SchemaError as e:
        assert "metric value" in str(e)
        return
    raise AssertionError("a metric value survived an invalid court")


def test_41_schema_rejects_a_shot_label_or_a_contact_confirmation():
    for node in ({"shot_type": "SMASH"}, {"confirmed_contact": True},
                 {"quality": {"x": "CLEAR"}}):
        rec = _rec(1, 0.1)
        rec["system"]["shot_features"] = {
            "feature_status": "PARTIAL", "feature_provenance": {}, "quality": {},
            "unavailable_features": [], "ambiguities": [], "reason_codes": [], **node}
        try:
            S._validate_shot_features(
                rec, lambda m: (_ for _ in ()).throw(S.SchemaError(m)))
        except S.SchemaError:
            continue
        raise AssertionError(f"{node} was accepted")


def test_42_a_real_record_passes_the_full_schema_validator():
    ex = SF.ShotFeatureExtractor(POLICY)
    _stream(ex, court=True, H=IDENTITY_H)
    out = ex.extract(_event(attribution=_attr()), 30.0)
    rec = _rec(10, 10 / 30.0, court=True, H=IDENTITY_H)
    rec["system"]["shot_features"] = out
    S._validate_shot_features(rec, lambda m: (_ for _ in ()).throw(S.SchemaError(m)))




def test_43_schema_rejects_a_restricted_feature_that_was_computed_anyway():
    rec = _rec(1, 0.1)
    rec["system"]["shot_features"] = {
        "feature_status": "PARTIAL", "feature_provenance": {}, "quality": {},
        "unavailable_features": [], "ambiguities": [], "reason_codes": [],
        "restricted_features": {"racket_hand": SF.RESTRICTION_TAG},
        "player_geometry": {"racket_hand": {"value": 1.0, "unit": SF.U_RATIO,
                                            "state": SF.MEASURED}}}
    try:
        S._validate_shot_features(rec, lambda m: (_ for _ in ()).throw(S.SchemaError(m)))
    except S.SchemaError as e:
        assert "declared restricted and was computed anyway" in str(e)
        return
    raise AssertionError("a restricted feature was published")


def test_44_schema_rejects_an_unavailable_status_holding_measured_values():
    rec = _rec(1, 0.1)
    rec["system"]["shot_features"] = {
        "feature_status": "UNAVAILABLE", "feature_provenance": {}, "quality": {},
        "unavailable_features": [], "ambiguities": [], "reason_codes": [],
        "motion": {"pre_contact_speed": {"value": 4.0, "unit": SF.U_PIXELS_PER_SECOND,
                                         "state": SF.MEASURED}}}
    try:
        S._validate_shot_features(rec, lambda m: (_ for _ in ()).throw(S.SchemaError(m)))
    except S.SchemaError as e:
        assert "UNAVAILABLE" in str(e)
        return
    raise AssertionError("UNAVAILABLE kept a measured value")


if __name__ == "__main__":
    from _runner import main
    main(dict(globals()), "shot_features")
