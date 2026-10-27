"""
Decision fusion and the validator.

THE FAILURE THIS CATCHES
    A fusion layer that "helpfully" resolves disagreement. If the rules say clear and Laya
    says drop, any rule for choosing between two uncalibrated numbers is arbitrary. The only
    honest output is AMBIGUOUS, and the only way to keep it honest is to test that no input
    combination produces a label when the two disagree.
"""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.stroke_decision import fusion as FU     # noqa: E402
from src.stroke_decision import schema as S      # noqa: E402
from src.stroke_decision import validator as V   # noqa: E402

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


SMASH_REC = {
    "feature_status": "AVAILABLE", "event_id": "ev1",
    "spatial": {"contact_height_m": m(2.7, "meters")},
    "shuttle_geometry": {"post_contact_speed": m(30.0, "meters_per_second"),
                         "shuttle_trajectory_angle": m(-35.0, "degrees"),
                         "shuttle_vertical_velocity": m(-18.0, "meters_per_second"),
                         "estimated_landing_normalised": m(0.5, "normalised")},
    "racket_geometry": {"racket_speed": m(19.0, "meters_per_second")},
    "court_geometry": {"player_to_net_distance_m": m(5.0, "meters")},
    "temporal": {"temporal_coverage_ratio": m(1.0)}}
EV = {"event_id": "ev1", "contact_frame": 500, "probability": 0.9,
      "window_start": 485, "window_end": 515}
RALLY = {"is_rally_opening": False}

VALIDATOR = V.StrokeDecisionValidator()


def decide(transport=None, enabled=True, rec=SMASH_REC, ev=EV, rally=RALLY):
    f = FU.StrokeDecisionFusion(laya_transport=transport, laya_enabled=enabled)
    return f.decide(shot_feature_record=rec, contact_event=ev,
                    rally_context=rally, video_id="V1")


@check("test_01_rule_only_produces_a_valid_confident_record")
def _t01():
    d = decide()
    assert d["stroke"]["label"] == "smash", d["stroke"]
    assert d["stroke"]["decision_state"] == S.CONFIDENT
    assert d["evidence"]["laya_status"] == S.LAYA_NOT_CONFIGURED
    assert d["evidence"]["agreement"] is None
    assert VALIDATOR.validate(d)["valid"], VALIDATOR.validate(d)["problems"]


@check("test_02_agreement_raises_confidence_and_records_it")
def _t02():
    d = decide(lambda _p: {"decision": "smash", "confidence": 0.84})
    assert d["stroke"]["label"] == "smash"
    assert d["stroke"]["decision_state"] == S.CONFIDENT
    assert d["evidence"]["agreement"] is True
    assert "RULE_AND_LAYA_AGREE" in d["reasons"]
    assert d["evidence"]["laya_confidence"] == 0.84
    assert VALIDATOR.validate(d)["valid"]


@check("test_03_disagreement_is_AMBIGUOUS_with_no_label")
def _t03():
    for other in ("drop", "clear", "drive", "lift", "net_shot"):
        d = decide(lambda _p, o=other: {"decision": o, "confidence": 0.99})
        assert d["stroke"]["decision_state"] == S.AMBIGUOUS, (other, d["stroke"])
        assert d["stroke"]["label"] is None, other
        assert d["evidence"]["agreement"] is False
        assert any("NO_VALIDATED_TIE_BREAK" in r for r in d["reasons"]), d["reasons"]
        assert VALIDATOR.validate(d)["valid"]


@check("test_04_a_confident_laya_cannot_overrule_the_rules")
def _t04():
    """Even at confidence 1.0 against a rule score of 1.0, the answer is abstention."""
    d = decide(lambda _p: {"decision": "drop", "confidence": 1.0})
    assert d["stroke"]["label"] is None
    assert d["stroke"]["decision_state"] == S.AMBIGUOUS
    assert d["stroke"]["decision_confidence"] is None


@check("test_05_laya_cannot_rescue_insufficient_evidence")
def _t05():
    """The safety argument: Laya never supplies a measurement."""
    d = decide(lambda _p: {"decision": "smash", "confidence": 1.0},
               ev={"event_id": "ev1", "contact_frame": 500, "probability": 0.9,
                   "window_start": 490, "window_end": 510})
    assert d["stroke"]["decision_state"] == S.INSUFFICIENT_EVIDENCE
    assert d["stroke"]["label"] is None
    assert any("LAYA_CANNOT_SUPPLY_A_MEASUREMENT" in r for r in d["reasons"]), d["reasons"]
    # and Laya was not even called
    assert d["evidence"]["laya_status"] in (S.LAYA_DISABLED,), d["evidence"]["laya_status"]


@check("test_06_laya_alone_is_not_sufficient")
def _t06():
    """An ambiguous rule verdict plus a decisive Laya is still not a label."""
    ambiguous = {
        "feature_status": "AVAILABLE", "event_id": "ev2",
        "spatial": {"contact_height_m": m(1.0, "meters")},
        "shuttle_geometry": {"post_contact_speed": m(6.0, "meters_per_second"),
                             "shuttle_trajectory_angle": m(-12.0, "degrees"),
                             "shuttle_vertical_velocity": m(-2.0, "meters_per_second"),
                             "estimated_landing_normalised": m(0.5, "normalised")},
        "racket_geometry": {"racket_speed": m(5.0, "meters_per_second")},
        "court_geometry": {"player_to_net_distance_m": m(1.0, "meters")},
        "temporal": {"temporal_coverage_ratio": m(1.0)}}
    d = decide(lambda _p: {"decision": "drop", "confidence": 0.99}, rec=ambiguous,
               ev={"event_id": "ev2", "contact_frame": 500, "probability": 0.9,
                   "window_start": 485, "window_end": 515})
    assert d["stroke"]["label"] is None, d["stroke"]
    assert d["stroke"]["decision_state"] in (S.AMBIGUOUS, S.UNCERTAIN)
    assert VALIDATOR.validate(d)["valid"]


@check("test_07_every_laya_failure_leaves_the_rule_verdict_standing")
def _t07():
    transports = {
        "raises": lambda _p: (_ for _ in ()).throw(ConnectionError("down")),
        "malformed": lambda _p: "not json",
        "no_decision": lambda _p: {},
        "invalid": lambda _p: {"decision": "block"},
        "generic_serve": lambda _p: {"decision": "serve"},
        "abstains": lambda _p: {"decision": "UNCERTAIN"},
    }
    for name, t in transports.items():
        d = decide(t)
        assert d["stroke"]["label"] == "smash", (name, d["stroke"])
        assert d["stroke"]["decision_state"] == S.CONFIDENT, (name, d["stroke"])
        assert d["evidence"]["laya_status"] != S.LAYA_OK or \
            d["evidence"]["laya_decision"] is None, name
        assert VALIDATOR.validate(d)["valid"], (name, VALIDATOR.validate(d)["problems"])


@check("test_08_laya_disabled_still_produces_a_decision")
def _t08():
    d = decide(enabled=False)
    assert d["stroke"]["label"] == "smash"
    assert d["evidence"]["laya_status"] == S.LAYA_DISABLED
    assert VALIDATOR.validate(d)["valid"]


# --------------------------------------------------------------------- schema
@check("test_09_the_schema_refuses_a_forbidden_label")
def _t09():
    for bad in ("serve", "block", "push", "press", "net_kill", "generic_serve"):
        try:
            S.decision_record(
                event_id="e", video_id="v", contact_frame=1, label=bad,
                decision_state=S.CONFIDENT, decision_confidence=0.9, rule_scores={},
                rule_label=bad, rule_score=0.9, laya_decision=None, laya_confidence=None,
                laya_status=S.LAYA_NOT_CONFIGURED, agreement=None,
                contact_confidence=0.9, temporal_window_complete=True,
                feature_quality=1.0, evidence_states={})
        except S.SchemaError:
            continue
        raise AssertionError("%r was accepted as a label" % bad)


@check("test_10_the_schema_refuses_a_label_on_a_review_state")
def _t10():
    for state in (S.UNCERTAIN, S.AMBIGUOUS, S.INSUFFICIENT_EVIDENCE, S.NOT_A_STROKE):
        try:
            S.decision_record(
                event_id="e", video_id="v", contact_frame=1, label="smash",
                decision_state=state, decision_confidence=0.9, rule_scores={},
                rule_label="smash", rule_score=0.9, laya_decision=None,
                laya_confidence=None, laya_status=S.LAYA_NOT_CONFIGURED, agreement=None,
                contact_confidence=0.9, temporal_window_complete=True,
                feature_quality=1.0, evidence_states={})
        except S.SchemaError:
            continue
        raise AssertionError("%s accepted a label" % state)
    # and CONFIDENT with no label is equally refused
    try:
        S.decision_record(
            event_id="e", video_id="v", contact_frame=1, label=None,
            decision_state=S.CONFIDENT, decision_confidence=None, rule_scores={},
            rule_label=None, rule_score=None, laya_decision=None, laya_confidence=None,
            laya_status=S.LAYA_NOT_CONFIGURED, agreement=None, contact_confidence=0.9,
            temporal_window_complete=True, feature_quality=1.0, evidence_states={})
    except S.SchemaError:
        pass
    else:
        raise AssertionError("CONFIDENT with no label was accepted")


@check("test_11_no_field_is_named_probability")
def _t11():
    d = decide()
    for block in (d["stroke"], d["evidence"]):
        for key in block:
            assert "probabilit" not in key.lower(), (
                "a field is named %r; these are evidence scores, not probabilities" % key)
    assert d["versions"]["calibration_status"] == "NOT_CALIBRATED"
    semantics = d["evidence"]["confidence_semantics"].lower()
    assert "not_calibrated" in semantics and "probability" in semantics, semantics
    # the fields that DO exist must carry the evidence-score names
    assert "rule_evidence_score" in d["evidence"]
    assert "decision_confidence" in d["stroke"]


@check("test_12_versions_are_recorded_on_every_record")
def _t12():
    d = decide(lambda _p: {"decision": "smash", "confidence": 0.8})
    v = d["versions"]
    for key in ("decision_schema_version", "taxonomy_version", "rule_engine_version",
                "config_version", "calibration_status", "laya_status"):
        assert v.get(key), key
    assert v["taxonomy_version"] == "production_9_class_v1"
    assert v["decision_schema_version"] == "stroke_decision_v1"


@check("test_13_latency_is_measured_per_stage")
def _t13():
    d = decide(lambda _p: {"decision": "smash", "confidence": 0.8})
    lat = d["latency_ms"]
    for stage in ("feature_extraction_ms", "rule_engine_ms", "laya_ms", "fusion_ms",
                  "total_decision_ms"):
        assert stage in lat, stage
        assert lat[stage] >= 0.0, stage
    assert lat["total_decision_ms"] >= lat["rule_engine_ms"]


# ------------------------------------------------------------------ validator
@check("test_14_the_validator_catches_a_planted_contradiction")
def _t14():
    d = decide()
    bad = dict(d)
    bad["stroke"] = dict(d["stroke"])
    bad["stroke"]["decision_state"] = S.AMBIGUOUS      # label still present
    r = VALIDATOR.validate(bad)
    assert not r["valid"], "a label on AMBIGUOUS passed validation"
    assert any("carries label" in p for p in r["problems"]), r["problems"]


@check("test_15_the_validator_catches_a_forbidden_label_and_a_bad_score")
def _t15():
    d = decide()
    bad = dict(d)
    bad["stroke"] = dict(d["stroke"]); bad["stroke"]["label"] = "block"
    assert not VALIDATOR.validate(bad)["valid"]

    bad2 = dict(d)
    bad2["evidence"] = dict(d["evidence"])
    bad2["evidence"]["rule_scores"] = dict(d["evidence"]["rule_scores"])
    bad2["evidence"]["rule_scores"]["smash"] = 1.7
    r = VALIDATOR.validate(bad2)
    assert not r["valid"] and any("outside 0-1" in p for p in r["problems"]), r["problems"]


@check("test_16_the_validator_catches_confident_on_an_incomplete_window")
def _t16():
    d = decide()
    bad = dict(d)
    bad["evidence"] = dict(d["evidence"])
    bad["evidence"]["temporal_window_complete"] = False
    r = VALIDATOR.validate(bad)
    assert not r["valid"]
    assert any("incomplete temporal window" in p for p in r["problems"]), r["problems"]


@check("test_17_the_validator_catches_confident_on_disagreement")
def _t17():
    d = decide()
    bad = dict(d)
    bad["evidence"] = dict(d["evidence"])
    bad["evidence"]["agreement"] = False
    r = VALIDATOR.validate(bad)
    assert not r["valid"]
    assert any("disagree" in p for p in r["problems"]), r["problems"]


@check("test_18_validate_many_summarises_by_state")
def _t18():
    records = [decide(), decide(lambda _p: {"decision": "drop", "confidence": 0.9})]
    summary = VALIDATOR.validate_many(records)
    assert summary["records"] == 2
    assert summary["all_valid"] is True, summary["problems"]
    assert set(summary["by_decision_state"]) <= set(S.DECISION_STATES)


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    print("NOTE: this runner has no skip state; a skipped count cannot be measured.")
