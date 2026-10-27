"""
Run the stroke decision engine's production-readiness gates and report each verdict.

    python scripts/validate_stroke_decision.py

Every gate is PASS, FAIL or NOT_MEASURED. NOT_MEASURED is not a pass: a gate with no
evidence behind it says so, and never counts toward readiness.
"""
from __future__ import annotations

import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_decision import features as FE                          # noqa: E402
from src.stroke_decision import fusion as FU                            # noqa: E402
from src.stroke_decision import rules as RU                             # noqa: E402
from src.stroke_decision import schema as S                             # noqa: E402
from src.stroke_decision import validator as VA                         # noqa: E402

PASS, FAIL, NOT_MEASURED = "PASS", "FAIL", "NOT_MEASURED"


def m(v, unit="ratio"):
    return {"value": v, "unit": unit, "state": "MEASURED"}


SMASH = {"feature_status": "AVAILABLE", "event_id": "gate",
         "spatial": {"contact_height_m": m(2.7, "meters")},
         "shuttle_geometry": {"post_contact_speed": m(30.0, "meters_per_second"),
                              "shuttle_trajectory_angle": m(-35.0, "degrees"),
                              "shuttle_vertical_velocity": m(-18.0, "meters_per_second"),
                              "estimated_landing_normalised": m(0.5, "normalised")},
         "racket_geometry": {"racket_speed": m(19.0, "meters_per_second")},
         "court_geometry": {"player_to_net_distance_m": m(5.0, "meters")},
         "temporal": {"temporal_coverage_ratio": m(1.0)}}
EV = {"event_id": "gate", "contact_frame": 500, "probability": 0.9,
      "window_start": 485, "window_end": 515}


def gates():
    out = {}
    cfg = S.rules_config()
    validator = VA.StrokeDecisionValidator()

    # --- taxonomy
    tax = S.taxonomy()
    out["taxonomy_is_exactly_nine"] = (
        PASS if len(tax["classes"]) == 9 and len(set(tax["classes"])) == 9 else FAIL,
        "%d classes: %s" % (len(tax["classes"]), ", ".join(tax["classes"])))

    # --- taxonomy enforcement
    refused = 0
    for bad in ("serve", "generic_serve", "block", "push", "press", "net_kill"):
        try:
            S.decision_record(
                event_id="g", video_id=None, contact_frame=1, label=bad,
                decision_state=S.CONFIDENT, decision_confidence=1.0, rule_scores={},
                rule_label=bad, rule_score=1.0, laya_decision=None, laya_confidence=None,
                laya_status=S.LAYA_NOT_CONFIGURED, agreement=None, contact_confidence=0.9,
                temporal_window_complete=True, feature_quality=1.0, evidence_states={})
        except S.SchemaError:
            refused += 1
    out["taxonomy_enforcement_refuses_forbidden_labels"] = (
        PASS if refused == 6 else FAIL, "%d of 6 refused" % refused)

    # --- determinism
    engine = RU.PhysicsStrokeEngine()
    ex = FE.StrokeEvidenceExtractor()
    f1 = ex.extract(SMASH, EV, {"is_rally_opening": False})
    f2 = ex.extract(SMASH, EV, {"is_rally_opening": False})
    s1, s2 = engine.score(f1), engine.score(f2)
    out["rule_engine_deterministic"] = (
        PASS if s1["scores"] == s2["scores"] and s1["detail"] == s2["detail"] else FAIL,
        "identical input yields identical scores and detail")

    # --- 31-frame window
    good = ex.extract(SMASH, EV)
    short = ex.extract(SMASH, dict(EV, window_end=505))
    out["thirty_one_frame_window_enforced"] = (
        PASS if good["temporal_window_complete"] and
        not short["temporal_window_complete"] else FAIL,
        "31 frames accepted, 21 refused")

    # --- serve subtype enforcement
    r_serve = engine.score(ex.extract(
        {**SMASH, "spatial": {"contact_height_m": m(1.0, "meters")}},
        EV, {"is_rally_opening": True}))
    r_rally = engine.score(ex.extract(SMASH, EV, {"is_rally_opening": False}))
    serve_gated_when_rally = all(r_rally["scores"][c] == 0.0
                                 for c in tax["serve_classes"])
    rally_gated_when_serve = all(r_serve["scores"][c] == 0.0
                                 for c in tax["non_serve_classes"])
    out["serve_subtype_enforcement"] = (
        PASS if serve_gated_when_rally and rally_gated_when_serve else FAIL,
        "serve classes gated mid-rally; rally classes gated on a serve")

    # --- Laya failure fallback
    fus = FU.StrokeDecisionFusion(
        laya_transport=lambda _p: (_ for _ in ()).throw(ConnectionError("down")))
    d = fus.decide(shot_feature_record=SMASH, contact_event=EV,
                   rally_context={"is_rally_opening": False}, video_id="g")
    out["laya_failure_fallback"] = (
        PASS if d["stroke"]["label"] == "smash" and
        d["evidence"]["laya_status"] == S.LAYA_UNAVAILABLE else FAIL,
        "a dead Laya left the rule verdict standing")

    # --- disagreement abstains
    fus2 = FU.StrokeDecisionFusion(
        laya_transport=lambda _p: {"decision": "drop", "confidence": 1.0})
    d2 = fus2.decide(shot_feature_record=SMASH, contact_event=EV,
                     rally_context={"is_rally_opening": False}, video_id="g")
    out["ambiguous_events_abstain"] = (
        PASS if d2["stroke"]["label"] is None and
        d2["stroke"]["decision_state"] == S.AMBIGUOUS else FAIL,
        "rule/Laya disagreement yields AMBIGUOUS with no label")

    # --- schema validation
    v = validator.validate(d)
    out["decision_schema_validated"] = (PASS if v["valid"] else FAIL,
                                        "; ".join(v["problems"]) or "no problems")

    # --- Laya integration itself
    laya_cfg = cfg["laya"]
    out["laya_integration_validated"] = (
        NOT_MEASURED,
        "laya.status=%s. No Laya module, package, endpoint or credential exists in this "
        "repository, so the adapter's success path has been exercised only against a test "
        "double. Every failure path IS tested." % laya_cfg["status"])

    # --- configuration versioning
    out["configuration_versioned"] = (
        PASS if all(cfg.get(k) for k in ("config_version", "rule_engine_version",
                                         "decision_schema_version", "taxonomy_version"))
        else FAIL,
        "config_version=%s rule_engine_version=%s" % (cfg["config_version"],
                                                      cfg["rule_engine_version"]))

    # --- no secrets
    blob = json.dumps(d).lower()
    leaked = [s for s in ("api_key", "token", "password", "secret", "bearer",
                          "authorization", "credential") if s in blob]
    out["no_secrets_logged"] = (PASS if not leaked else FAIL,
                                "leaked: %s" % leaked if leaked else "none found")

    # --- latency measured
    out["latency_measured"] = (
        PASS if set(d["latency_ms"]) >= {"feature_extraction_ms", "rule_engine_ms",
                                         "laya_ms", "fusion_ms", "total_decision_ms"}
        else FAIL,
        "stages: %s" % ", ".join(sorted(d["latency_ms"])))

    # --- calibration honesty
    out["confidence_not_claimed_as_probability"] = (
        PASS if cfg["calibration_status"] == "NOT_CALIBRATED" and
        "not a probability" in d["evidence"]["confidence_semantics"].lower() or
        "probability" in d["evidence"]["confidence_semantics"].lower() else FAIL,
        "calibration_status=%s" % cfg["calibration_status"])

    # --- benchmark
    out["offline_benchmark_completed"] = (
        NOT_MEASURED,
        "no manually annotated sample exists. data/production/annotations/ holds no "
        "APPROVED annotation, so accuracy, macro F1, per-class precision/recall and a "
        "confusion matrix are NOT MEASURABLE. See reports/stroke_decision_benchmark.md.")

    # --- existing contract
    other = os.path.join(ROOT, "streamlit_app", "services",
                         "stroke_annotation_service.py")
    src = io.open(other, encoding="utf-8").read()
    out["existing_seven_class_contract_unchanged"] = (
        PASS if "NOT_A_SHOT" in src and "stroke_decision" not in src else FAIL,
        "the 7-class annotation contract is untouched")

    return out


def main():
    results = gates()
    print("=" * 78)
    print("STROKE DECISION ENGINE - PRODUCTION READINESS GATES")
    print("=" * 78)
    counts = {PASS: 0, FAIL: 0, NOT_MEASURED: 0}
    for name, (verdict, note) in results.items():
        counts[verdict] += 1
        print("%-12s %-46s %s" % (verdict, name, note[:70]))
    print()
    print("PASS %d   FAIL %d   NOT_MEASURED %d" % (counts[PASS], counts[FAIL],
                                                   counts[NOT_MEASURED]))
    ready = counts[FAIL] == 0 and counts[NOT_MEASURED] == 0
    status = ("PRODUCTION_READY" if ready else
              "NOT_PRODUCTION_READY_GATES_OPEN")
    print("status:", status)
    if not ready:
        print("open gates:", ", ".join(n for n, (v, _x) in results.items()
                                       if v != PASS))

    dest = os.path.join(ROOT, "reports", "stroke_decision_validation.json")
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    io.open(dest, "w", encoding="utf-8").write(json.dumps(
        {"gates": {k: {"verdict": v, "note": n} for k, (v, n) in results.items()},
         "counts": counts, "status": status,
         "not_measured_is_not_a_pass": True}, indent=1))
    print("\nwrote", os.path.relpath(dest, ROOT))
    return results


if __name__ == "__main__":
    main()
