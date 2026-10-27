"""
Feature extraction for the stroke decision engine.

THE FAILURE THIS CATCHES
    A missing measurement silently becoming 0.0. Zero is a legitimate speed and a
    legitimate angle, so a feature set that cannot distinguish "measured zero" from "not
    measured" will make the rule engine fire on absence.
"""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.stroke_decision import features as F  # noqa: E402
from src.stroke_decision import schema as S    # noqa: E402

_PASSED, _FAILED = [], []


def check(name):
    def wrap(fn):
        try:
            fn()
            _PASSED.append(name)
        except AssertionError as exc:
            _FAILED.append(f"  FAIL  {name}: {exc}")
        except Exception as exc:                                  # noqa: BLE001
            _FAILED.append(f"  FAIL  {name}: {type(exc).__name__}: {exc}")
        return fn
    return wrap


def m(v, unit="ratio"):
    return {"value": v, "unit": unit, "state": "MEASURED"}


def full_record(**over):
    rec = {
        "feature_status": "AVAILABLE", "event_id": "ev1",
        "spatial": {"contact_height_m": m(2.6, "meters")},
        "shuttle_geometry": {
            "post_contact_speed": m(30.0, "meters_per_second"),
            "pre_contact_speed": m(12.0, "meters_per_second"),
            "shuttle_trajectory_angle": m(-35.0, "degrees"),
            "shuttle_vertical_velocity": m(-18.0, "meters_per_second"),
            "acceleration_post": m(-4.0, "meters_per_second"),
            "estimated_landing_normalised": m(0.5, "normalised")},
        "racket_geometry": {"racket_speed": m(19.0, "meters_per_second")},
        "court_geometry": {"player_to_net_distance_m": m(5.0, "meters"),
                           "player_court_y_normalised": m(0.8, "normalised")},
        "temporal": {"temporal_coverage_ratio": m(1.0)},
    }
    rec.update(over)
    return rec


def event(**over):
    e = {"event_id": "ev1", "contact_frame": 500, "window_start": 485,
         "window_end": 515, "probability": 0.9}
    e.update(over)
    return e


EX = F.StrokeEvidenceExtractor()


@check("test_01_a_full_record_yields_measured_features")
def _t01():
    f = EX.extract(full_record(), event(), {"is_rally_opening": False})
    assert f["temporal_window_complete"] is True
    assert f["feature_quality"] > 0.8, f["feature_quality"]
    assert F.value_of(f, "contact_height_m") == 2.6
    assert F.value_of(f, "shuttle_speed_post_mps") == 30.0
    assert F.value_of(f, "shuttle_trajectory_angle_deg") == -35.0
    for name in ("contact_height_m", "shuttle_speed_post_mps", "racket_speed_mps"):
        assert f["evidence_states"][name] == S.MEASURED, name


@check("test_02_a_missing_measurement_is_None_not_zero")
def _t02():
    rec = full_record()
    del rec["shuttle_geometry"]["post_contact_speed"]
    f = EX.extract(rec, event())
    node = f["features"]["shuttle_speed_post_mps"]
    assert node["state"] == S.MISSING, node
    assert node["value"] is None, "a missing speed became %r" % node["value"]
    assert F.value_of(f, "shuttle_speed_post_mps") is None
    # and a MEASURED zero is still readable, which is the distinction that matters
    rec["shuttle_geometry"]["post_contact_speed"] = m(0.0, "meters_per_second")
    f2 = EX.extract(rec, event())
    assert F.value_of(f2, "shuttle_speed_post_mps") == 0.0
    assert f2["evidence_states"]["shuttle_speed_post_mps"] == S.MEASURED


@check("test_03_an_upstream_non_measured_state_is_respected")
def _t03():
    rec = full_record()
    rec["shuttle_geometry"]["post_contact_speed"] = {
        "value": 99.0, "unit": "meters_per_second", "state": "AMBIGUOUS"}
    f = EX.extract(rec, event())
    assert F.value_of(f, "shuttle_speed_post_mps") is None, \
        "a value whose own state was AMBIGUOUS was read as measured"


@check("test_04_an_unavailable_upstream_record_blocks_every_feature")
def _t04():
    f = EX.extract({"feature_status": "UNAVAILABLE", "event_id": "ev1"}, event())
    assert all(s == S.UNAVAILABLE for s in f["evidence_states"].values()), \
        f["evidence_states"]
    assert f["feature_quality"] == 0.0
    assert "UPSTREAM_FEATURES_UNAVAILABLE" in f["reasons"]


@check("test_05_no_record_at_all_is_reported_not_crashed")
def _t05():
    f = EX.extract(None, event())
    assert f["feature_quality"] == 0.0
    assert "NO_FEATURE_RECORD" in f["reasons"]
    assert all(v is None for v in
               (F.value_of(f, n) for n in F.FEATURE_NAMES))


@check("test_06_an_incomplete_window_is_detected_and_never_padded")
def _t06():
    f = EX.extract(full_record(), event(window_start=490, window_end=510))
    assert f["temporal_window_complete"] is False
    assert "TEMPORAL_WINDOW_INCOMPLETE" in f["reasons"]
    ok = EX.extract(full_record(), event())
    assert ok["temporal_window_complete"] is True


@check("test_07_restricted_side_features_are_refused_by_name")
def _t07():
    for name in ("left_arm_velocity", "right_arm_velocity", "racket_hand",
                 "handedness", "stroke_side", "left_wrist_trajectory",
                 "right_wrist_trajectory"):
        assert name in F.RESTRICTED, name
        assert name not in F.FEATURE_NAMES, \
            "%s is RESTRICTED yet appears in the decision feature set" % name
    # planting one must not make it readable
    rec = full_record()
    rec["motion"] = {"right_arm_velocity": m(25.0, "meters_per_second")}
    f = EX.extract(rec, event())
    assert F.value_of(f, "racket_speed_mps") == 19.0, \
        "a restricted per-arm velocity was substituted for racket speed"
    rec2 = full_record()
    del rec2["racket_geometry"]["racket_speed"]
    rec2["motion"] = {"right_arm_velocity": m(25.0, "meters_per_second")}
    f2 = EX.extract(rec2, event())
    assert F.value_of(f2, "racket_speed_mps") is None, \
        "racket speed was filled from a RESTRICTED per-arm velocity"


@check("test_08_serve_context_needs_rally_evidence")
def _t08():
    f = EX.extract(full_record(), event())
    assert f["features"]["serve_context"]["state"] == S.MISSING, \
        "serve context was established without rally evidence"
    f2 = EX.extract(full_record(), event(), {"is_rally_opening": False})
    assert f2["features"]["serve_context"]["value"] is False
    low = full_record()
    low["spatial"]["contact_height_m"] = m(1.0, "meters")
    f3 = EX.extract(low, event(), {"is_rally_opening": True})
    assert f3["features"]["serve_context"]["value"] is True
    high = full_record()
    f4 = EX.extract(high, event(), {"is_rally_opening": True})
    assert f4["features"]["serve_context"]["value"] is False, \
        "a rally-opening contact at 2.6 m passed the below-waist proxy"


@check("test_09_serve_context_is_ambiguous_without_contact_height")
def _t09():
    rec = full_record()
    del rec["spatial"]["contact_height_m"]
    f = EX.extract(rec, event(), {"is_rally_opening": True})
    assert f["features"]["serve_context"]["state"] == S.AMBIGUOUS, \
        f["features"]["serve_context"]


@check("test_10_contact_confidence_is_marked_not_validated")
def _t10():
    f = EX.extract(full_record(), event(probability=0.77))
    node = f["features"]["contact_confidence"]
    assert node["state"] == S.NOT_VALIDATED, node["state"]
    assert node["value"] == 0.77, "the gate value must remain readable"
    assert "NOT_VALIDATED" in node["note"] or "not validated" in node["note"].lower()


@check("test_11_every_feature_carries_a_unit_and_a_state")
def _t11():
    f = EX.extract(full_record(), event(), {"is_rally_opening": False})
    for name in F.FEATURE_NAMES:
        node = f["features"][name]
        for key in ("value", "unit", "state", "note"):
            assert key in node, (name, key)
        assert node["state"] in S.VALUE_STATES, (name, node["state"])


@check("test_12_extraction_is_deterministic")
def _t12():
    a = EX.extract(full_record(), event(), {"is_rally_opening": False})
    b = EX.extract(full_record(), event(), {"is_rally_opening": False})
    assert a["features"] == b["features"]
    assert a["feature_quality"] == b["feature_quality"]


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    print("NOTE: this runner has no skip state; a skipped count cannot be measured.")
