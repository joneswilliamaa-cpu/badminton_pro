"""
The rollout gate: which contact feature MAY be enabled for production, and why not.
(`contact_rollout_gate/1`; reports/PRODUCTION_ROLLOUT_AND_ROLLBACK.md)

The runtime already fails safe (every configuration doubt routes to legacy). This gate is the
PRE-DEPLOYMENT check: given a proposed configuration and the recorded evidence, each feature is
ALLOW or BLOCK with every reason. It reads files; it writes nothing and changes no flag.

EVIDENCE IT REQUIRES (none exists today, so every production feature is BLOCKED)
    evaluation   outputs/contact_stroke/next_eval/evaluation_results.json - a frozen-plan result
                 on an untouched, rights-cleared held-out set, with `acceptance.passed` per arm
    authorisation outputs/contact_stroke/production_change_authorisations.json - an APPLIED
                 entry naming the feature (`"feature": "<name>"`)
    identity     for alignment / attribution, an identity evaluation result
    review       for attribution, a human-review workflow for UNKNOWN / uncertain hitters
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

GATE_VERSION = "contact_rollout_gate/1"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
EVAL_RESULTS = os.path.join(ROOT, "outputs", "contact_stroke", "next_eval",
                            "evaluation_results.json")
AUTHORISATIONS = os.path.join(ROOT, "outputs", "contact_stroke",
                              "production_change_authorisations.json")

ALLOW = "ALLOW"
BLOCK = "BLOCK"

# feature -> (what must be on for it to mean anything, the evidence it needs)
FEATURES: Dict[str, Dict[str, Any]] = {
    "dashboard_route_flagged": {
        "requires": [], "evidence": ["authorisation"],
        "note": "behaviour-neutral while every flag is off"},
    "court_policy_shot_consensus": {
        "requires": ["dashboard_route_flagged"],
        "evidence": ["authorisation", "evaluation:court_policy_shot_consensus"],
        "also": "court_identity_alignment wherever identity resolutions exist"},
    "court_identity_alignment": {
        "requires": ["dashboard_route_flagged", "court_policy_shot_consensus"],
        "evidence": ["authorisation", "evaluation:identity_alignment"]},
    "shuttle_trajectory": {
        "requires": ["dashboard_route_flagged"], "evidence": ["authorisation"],
        "note": "additive diagnostics; no production key changes"},
    "temporal_contact": {
        "requires": ["dashboard_route_flagged"], "evidence": ["authorisation"],
        "note": "no model exists (training gate BLOCKED); outcomes only"},
    "doubles_attribution": {
        "requires": ["dashboard_route_flagged", "court_policy_shot_consensus",
                     "court_identity_alignment"],
        "evidence": ["authorisation", "evaluation:doubles_attribution",
                     "human_review_for_unknown_hitters"]},
    "contact_diagnostics": {
        "requires": ["dashboard_route_flagged"], "evidence": ["authorisation"],
        "note": "trial / operator diagnostics; never shown to coaches"},
}


def _load(path: str, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def current_config() -> Dict[str, bool]:
    """What is switched on now, read from the three configuration files."""
    from src.contact_events import court_alignment as CAL
    from src.contact_events import production_flags as PF
    from streamlit_app.services import contact_analysis_router as CAR
    flags = PF.load()
    route = CAR.load()
    return {
        "dashboard_route_flagged": route.route == CAR.FLAGGED,
        "court_policy_shot_consensus": flags.court_policy == PF.COURT_SHOT_CONSENSUS,
        "court_identity_alignment": CAL.load_config().enabled,
        "shuttle_trajectory": flags.shuttle_trajectory,
        "temporal_contact": flags.temporal_contact,
        "doubles_attribution": flags.doubles_attribution,
        "contact_diagnostics": flags.contact_diagnostics,
    }


def evidence(eval_path: str = EVAL_RESULTS, auth_path: str = AUTHORISATIONS) -> Dict[str, Any]:
    results = _load(eval_path, None)
    auth = _load(auth_path, {}) or {}
    passed = set()
    if isinstance(results, dict):
        for arm, r in (results.get("arms") or {}).items():
            if (r.get("acceptance") or {}).get("passed") is True and \
                    results.get("dataset_independent") is True:
                passed.add(arm)
    authorised = {a.get("feature") for a in auth.get("authorisations") or []
                  if a.get("status") == "APPLIED" and a.get("feature")}
    return {"evaluations_passed": sorted(passed), "features_authorised": sorted(authorised),
            "human_review_for_unknown_hitters": bool(
                isinstance(results, dict) and results.get("human_review_workflow") is True),
            "evaluation_file_present": results is not None}


def gate(proposed: Optional[Dict[str, bool]] = None,
         ev: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """ALLOW / BLOCK per feature for a proposed configuration (default: everything on)."""
    proposed = dict(proposed or {k: True for k in FEATURES})
    ev = ev or evidence()
    out = {}
    for name, spec in FEATURES.items():
        reasons: List[str] = []
        for dep in spec["requires"]:
            if not proposed.get(dep):
                reasons.append(f"DEPENDENCY_OFF:{dep}")
        for need in spec["evidence"]:
            if need == "authorisation" and name not in ev["features_authorised"]:
                reasons.append("NO_OWNER_AUTHORISATION")
            elif need.startswith("evaluation:") and need.split(":", 1)[1] not in \
                    ev["evaluations_passed"]:
                reasons.append("NO_PASSING_INDEPENDENT_EVALUATION:" + need.split(":", 1)[1])
            elif need == "human_review_for_unknown_hitters" and \
                    not ev["human_review_for_unknown_hitters"]:
                reasons.append("NO_HUMAN_REVIEW_WORKFLOW_FOR_UNKNOWN_HITTERS")
        out[name] = {"requested": bool(proposed.get(name)),
                     "decision": BLOCK if reasons else ALLOW, "reasons": reasons,
                     "note": spec.get("note") or spec.get("also")}
    return {"gate_version": GATE_VERSION, "proposed": proposed, "evidence": ev,
            "features": out,
            "allowed": sorted(k for k, v in out.items() if v["decision"] == ALLOW)}


def state() -> Dict[str, Any]:
    """The live configuration and whether it is the rolled-back (legacy) state."""
    cfg = current_config()
    return {"gate_version": GATE_VERSION, "config": cfg,
            "state": "LEGACY_ALL_OFF" if not any(cfg.values()) else "EXPERIMENTAL_ON",
            "violations": [k for k, on in cfg.items()
                           if on and gate(cfg)["features"][k]["decision"] == BLOCK]}
