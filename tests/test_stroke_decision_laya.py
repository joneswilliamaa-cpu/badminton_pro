"""
The Laya adapter: payload construction, reply validation, and every failure path.

WHY THIS SUITE MATTERS MORE THAN USUAL
    Laya is not present in this repository, so the adapter's only exercised paths in
    production today are the failure paths. A fake transport is injected to drive the
    success path as well - otherwise "it works when Laya answers" would be untested
    speculation.

The fake transports here are test doubles for a contract, not a claim about Laya's real
API. `call()` with transport=None reports NOT_CONFIGURED precisely because no real contract
is known.
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.stroke_decision import features as F  # noqa: E402
from src.stroke_decision import laya as L      # noqa: E402
from src.stroke_decision import rules as R     # noqa: E402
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


EX = F.StrokeEvidenceExtractor()
ENGINE = R.PhysicsStrokeEngine()

REC = {"feature_status": "AVAILABLE", "event_id": "ev1",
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

FEATS = EX.extract(REC, EV, {"is_rally_opening": False})
RULE = ENGINE.decide(FEATS)


def adapter(transport=None, enabled=True):
    return L.LayaDecisionEngine(transport=transport, enabled=enabled)


# ---------------------------------------------------------------- the payload
@check("test_01_the_payload_is_structured_evidence_not_pixels")
def _t01():
    p = adapter().build_evidence(FEATS, RULE, EV)
    blob = json.dumps(p)
    for banned in ("frame_data", "image", "jpeg", "png", "base64", "pixels", "video_path"):
        assert banned not in blob.lower(), banned
    assert p["evidence_schema_version"] == L.EVIDENCE_SCHEMA_VERSION
    assert p["shuttle"]["speed_post_mps"] == 30.0
    assert p["player"]["contact_height_m"] == 2.7
    assert p["candidate_classes"] == S.taxonomy()["classes"]
    assert p["rule_evidence"]["smash"] > 0


@check("test_02_unavailable_evidence_is_named_not_hidden")
def _t02():
    rec = dict(REC)
    rec["shuttle_geometry"] = {k: v for k, v in REC["shuttle_geometry"].items()
                               if k != "estimated_landing_normalised"}
    feats = EX.extract(rec, EV, {"is_rally_opening": False})
    p = adapter().build_evidence(feats, ENGINE.decide(feats), EV)
    assert "landing_zone_normalised" in p["unavailable_evidence"], \
        p["unavailable_evidence"]
    assert p["shuttle"]["landing_zone_normalised"] is None


@check("test_03_the_payload_forbids_the_classes_that_must_not_come_back")
def _t03():
    p = adapter().build_evidence(FEATS, RULE, EV)
    never = p["instructions"]["never_return"]
    for banned in ("serve", "block", "push", "press", "net_kill"):
        assert banned in never, banned
    assert "high_serve" in p["instructions"]["serve_rule"]


# ---------------------------------------------------------------- failure paths
@check("test_04_no_transport_is_NOT_CONFIGURED_not_a_decision")
def _t04():
    out = adapter().call(FEATS, RULE, EV)
    assert out["laya_status"] == S.LAYA_NOT_CONFIGURED, out["laya_status"]
    assert out["laya_decision"] is None
    assert out["note"], "no reason was recorded"


@check("test_05_disabled_is_distinct_from_unavailable")
def _t05():
    out = adapter(enabled=False).call(FEATS, RULE, EV)
    assert out["laya_status"] == S.LAYA_DISABLED, out["laya_status"]
    assert out["laya_decision"] is None


@check("test_06_a_raising_transport_is_UNAVAILABLE")
def _t06():
    def boom(_payload):
        raise ConnectionError("refused")
    out = adapter(boom).call(FEATS, RULE, EV)
    assert out["laya_status"] == S.LAYA_UNAVAILABLE, out["laya_status"]
    assert "ConnectionError" in out["note"]
    assert out["laya_decision"] is None


@check("test_07_a_hanging_transport_times_out_and_does_not_block")
def _t07():
    cfg = S.rules_config()
    cfg["laya"]["timeout_seconds"] = {"value": 0.25, "unit": "seconds"}

    def hang(_payload):
        time.sleep(5.0)
        return {"decision": "smash"}

    eng = L.LayaDecisionEngine(cfg, transport=hang)
    started = time.perf_counter()
    out = eng.call(FEATS, RULE, EV)
    elapsed = time.perf_counter() - started
    assert out["laya_status"] == S.LAYA_TIMEOUT, out["laya_status"]
    assert elapsed < 2.0, "the call blocked for %.2fs despite a 0.25s timeout" % elapsed
    assert out["laya_decision"] is None


@check("test_08_malformed_replies_are_rejected")
def _t08():
    for reply in ("not json at all", "{broken", 42, [1, 2, 3], {"decision": 7}):
        out = adapter(lambda _p, r=reply: r).call(FEATS, RULE, EV)
        assert out["laya_status"] in (S.LAYA_MALFORMED, S.LAYA_NO_DECISION), \
            (reply, out["laya_status"])
        assert out["laya_decision"] is None


@check("test_09_an_empty_or_absent_decision_is_NO_DECISION")
def _t09():
    for reply in (None, {}, {"decision": None}, {"decision": "   "},
                  {"confidence": 0.9}):
        out = adapter(lambda _p, r=reply: r).call(FEATS, RULE, EV)
        assert out["laya_status"] == S.LAYA_NO_DECISION, (reply, out["laya_status"])


@check("test_10_a_generic_serve_reply_is_rejected_not_mapped")
def _t10():
    """The single most likely wrong answer on this taxonomy."""
    for bad in ("serve", "Serve", "generic_serve", "Generic Serve",
                "long_serve", "short_serve"):
        out = adapter(lambda _p, b=bad: {"decision": b, "confidence": 0.95}).call(
            FEATS, RULE, EV)
        assert out["laya_status"] == S.LAYA_INVALID_CLASS, (bad, out["laya_status"])
        assert out["laya_decision"] is None, \
            "%r produced a decision instead of being rejected" % bad
        assert "NOT mapped" in out["note"] or "not one of the nine" in out["note"]


@check("test_11_an_out_of_taxonomy_class_is_rejected")
def _t11():
    for bad in ("block", "push", "press", "net_kill", "forehand", "backhand",
                "overhead", "Smash", "SMASH", "unknown"):
        out = adapter(lambda _p, b=bad: {"decision": b}).call(FEATS, RULE, EV)
        assert out["laya_status"] == S.LAYA_INVALID_CLASS, (bad, out["laya_status"])
        assert out["laya_decision"] is None


# ---------------------------------------------------------------- success path
@check("test_12_a_valid_reply_is_accepted")
def _t12():
    def good(_payload):
        return {"decision": "smash", "confidence": 0.84, "reason": "steep and fast",
                "alternatives": ["drop", "clear"]}
    out = adapter(good).call(FEATS, RULE, EV)
    assert out["laya_status"] == S.LAYA_OK, out
    assert out["laya_decision"] == "smash"
    assert out["laya_confidence"] == 0.84
    assert out["laya_reason"] == "steep and fast"
    assert out["laya_alternatives"] == ["drop", "clear"]


@check("test_13_a_json_string_reply_is_parsed")
def _t13():
    out = adapter(lambda _p: json.dumps({"decision": "clear", "confidence": 0.7})).call(
        FEATS, RULE, EV)
    assert out["laya_status"] == S.LAYA_OK, out["laya_status"]
    assert out["laya_decision"] == "clear"


@check("test_14_an_abstention_is_accepted_without_a_class")
def _t14():
    for word in ("UNCERTAIN", "INSUFFICIENT_EVIDENCE", "uncertain"):
        out = adapter(lambda _p, w=word: {"decision": w, "confidence": 0.3}).call(
            FEATS, RULE, EV)
        assert out["laya_status"] == S.LAYA_OK, (word, out["laya_status"])
        assert out["laya_decision"] is None, word
        assert out["laya_abstention"] == word.upper(), out["laya_abstention"]


@check("test_15_an_out_of_range_confidence_becomes_None")
def _t15():
    for bad in (1.5, -0.2, "high", None, float("nan")):
        out = adapter(lambda _p, b=bad: {"decision": "drop", "confidence": b}).call(
            FEATS, RULE, EV)
        assert out["laya_decision"] == "drop"
        assert out["laya_confidence"] is None, (bad, out["laya_confidence"])


@check("test_16_alternatives_are_filtered_to_the_taxonomy")
def _t16():
    out = adapter(lambda _p: {"decision": "smash",
                              "alternatives": ["drop", "block", "serve", "clear", 7]}).call(
        FEATS, RULE, EV)
    assert out["laya_alternatives"] == ["drop", "clear"], out["laya_alternatives"]


# ---------------------------------------------------------------- replay record
@check("test_17_every_call_records_what_replay_needs")
def _t17():
    out = adapter(lambda _p: {"decision": "smash", "confidence": 0.8}).call(
        FEATS, RULE, EV)
    for key in ("request_payload", "raw_reply", "laya_model", "laya_model_version",
                "requested_at", "latency_ms", "adapter_version"):
        assert key in out, key
    assert out["request_payload"]["event_id"] == "ev1"
    assert out["latency_ms"] >= 0.0


@check("test_18_no_secret_is_recorded_on_a_call")
def _t18():
    out = adapter(lambda _p: {"decision": "smash"}).call(FEATS, RULE, EV)
    blob = json.dumps(out).lower()
    for secret in ("api_key", "apikey", "token", "password", "secret", "authorization",
                   "bearer", "credential"):
        assert secret not in blob, secret


@check("test_19_the_config_records_laya_as_absent_rather_than_inventing_one")
def _t19():
    cfg = S.rules_config()["laya"]
    assert cfg["status"] == "NOT_CONFIGURED", cfg["status"]
    assert cfg["endpoint"] is None
    assert cfg["model"] is None
    assert "not present in this repository" in cfg["status_detail"].lower() or \
        "no laya module" in cfg["status_detail"].lower()
    assert cfg["what_must_be_supplied"]


@check("test_20_the_adapter_never_raises_whatever_the_transport_does")
def _t20():
    class Nasty:
        def __call__(self, _payload):
            raise BaseException("not even an Exception")
    for transport in (Nasty(), lambda _p: (_ for _ in ()).throw(MemoryError("oom")),
                      lambda _p: {"decision": {"nested": "object"}}):
        out = adapter(transport).call(FEATS, RULE, EV)
        assert out["laya_status"] in S.LAYA_STATES, out["laya_status"]
        assert out["laya_decision"] is None


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    print("NOTE: this runner has no skip state; a skipped count cannot be measured.")
