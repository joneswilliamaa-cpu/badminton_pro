"""
Mandatory release gates for contact detection, and the release state they imply
(`contact_release_gates/1`). Reads recorded evidence only; writes nothing; enables nothing.

STATES (exactly one)
    IMPLEMENTATION_INCOMPLETE          a software gate fails
    INTEGRATED_DISABLED                software gates pass; the independent evaluation CANNOT be
                                       run yet (its dataset prerequisites are not met)
    READY_FOR_INDEPENDENT_EVALUATION   the frozen dataset is ready; the evaluation has not run
    VALIDATION_FAILED                  the independent evaluation ran and failed
    PRODUCTION_READY_PENDING_APPROVAL  every gate passes except the owner's activation approval
    PRODUCTION_ENABLED                 approved AND a feature is switched on
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, List

GATES_VERSION = "contact_release_gates/1"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PR = os.path.join(ROOT, "outputs", "contact_stroke", "production_readiness")
FILES = {
    "plan": os.path.join(ROOT, "outputs", "contact_stroke", "next_eval",
                         "contact_evaluation_plan.v1.json"),
    "criteria_authorisation": os.path.join(ROOT, "config",
                                           "contact_acceptance_criteria_authorisation.json"),
    "dataset_check": os.path.join(PR, "evaluation_dataset_check.json"),
    "independent_results": os.path.join(ROOT, "outputs", "contact_stroke", "next_eval",
                                        "evaluation_results.json"),
    "runtime_verification": os.path.join(PR, "runtime_verification.json"),
    "regression": os.path.join(ROOT, "outputs", "contact_stroke", "test_results.json"),
    "defects": os.path.join(PR, "known_defects.json"),
    "activation_approval": os.path.join(ROOT, "config", "contact_activation_approval.json"),
}
PASS, FAIL, NOT_RUN = "PASS", "FAIL", "NOT_RUN"
SOFTWARE = ("no_prediction_only_contacts", "safe_unknown_abstention_path",
            "regression_tests", "rollback_tested", "configuration_and_cache_isolation")


def _load(key):
    try:
        with open(FILES[key], encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _module_ok(reg, name):
    m = ((reg or {}).get("modules") or {}).get(name) or {}
    return bool(m) and (m.get("failed") == 0) and (m.get("passed") or 0) > 0


def evaluate() -> Dict[str, Any]:
    g: Dict[str, Dict[str, Any]] = {}
    plan = _load("plan") or {}
    src = (((plan.get("acceptance") or {}).get("criteria") or {}).get("source") or "")
    crit = _load("criteria_authorisation")
    g["acceptance_criteria_authorised"] = {
        "status": PASS if crit and crit.get("approved_by") else FAIL,
        "evidence": ("plan v1 records the bar as: " + src[:60] + "...") if src else "no plan",
        "needs": "the owner's recorded approval of the bar (precision LB >= 0.80, recall LB >= "
                 "0.70, <= 2 false contacts/min, ...) or an approved replacement"}
    ds = _load("dataset_check") or {}
    g["rights_cleared_independent_dataset"] = {
        "status": PASS if ds.get("status") == "READY_FOR_INDEPENDENT_EVALUATION" else FAIL,
        "evidence": f"dataset check: {ds.get('status')}; blockers {ds.get('blockers')}"}
    res = _load("independent_results")
    indep = bool(res and res.get("dataset_independent") and res.get("rights_cleared"))
    passed = bool(indep and all((a.get("acceptance") or {}).get("passed")
                                for a in (res.get("arms") or {}).values()))
    g["independent_evaluation_passed"] = {
        "status": NOT_RUN if not res else (PASS if passed else FAIL),
        "evidence": "no independent results exist" if not res else "see results file"}
    g["singles_and_doubles_documented"] = {
        "status": NOT_RUN if not res else (
            PASS if {"SINGLES", "DOUBLES"} <= set(res.get("disciplines") or []) else FAIL),
        "evidence": "development diagnostics exist for both; independent results do not"}
    defects = _load("defects") or {"defects": []}
    open_crit = [d["id"] for d in defects.get("defects", [])
                 if d.get("severity") == "CRITICAL" and d.get("status") != "RESOLVED"]
    g["no_unresolved_critical_defects"] = {
        "status": FAIL if open_crit else PASS, "evidence": open_crit}
    reg = _load("regression") or {}
    comp = ((reg.get("regression") or {}).get("comparison")) or {}
    # a baseline module that printed no summary did not run: never a pass
    new = [k for k, v in comp.items() if v.get("new_failures") or v.get("unnamed_new_failures")
           or v.get("no_summary")]
    # modules without a baseline (this project's own suites) have no pre-existing failures:
    # any failure there fails the gate
    new_modules_failing = sorted(k for k, v in (reg.get("modules") or {}).items()
                                 if k not in comp and ((v.get("failed") or 0) > 0
                                                       or v.get("passed") is None))
    g["regression_tests"] = {
        "status": PASS if comp and not new and not new_modules_failing else FAIL,
        "evidence": {"new_failures": new, "new_modules_failing": new_modules_failing,
                     # a module that printed no summary did not run (e.g. failed to start)
                     "modules_without_summary": sorted(
                         k for k, v in (reg.get("modules") or {}).items()
                         if v.get("passed") is None),
                     "measured_at": reg.get("measured_at"),
                     "pre_existing": {k: v.get("now_failing") for k, v in comp.items()
                                      if v.get("now_failing")}}}
    g["no_prediction_only_contacts"] = {
        "status": PASS if _module_ok(reg, "tests/test_contact_production_pipeline.py") else
        NOT_RUN, "evidence": "event detector: a contact needs an OBSERVED shuttle (test module "
                             "tests/test_contact_production_pipeline.py)"}
    g["safe_unknown_abstention_path"] = {
        "status": PASS if _module_ok(reg, "tests/test_doubles_contact_intelligence.py") else
        NOT_RUN, "evidence": "UNKNOWN / UNVERIFIABLE / CANDIDATE outcomes (tests)"}
    g["rollback_tested"] = {
        "status": PASS if _module_ok(reg, "tests/test_production_readiness.py") else NOT_RUN,
        "evidence": "rollback drill through the coach view (production-readiness test 06)"}
    rv = _load("runtime_verification") or {}
    g["configuration_and_cache_isolation"] = {
        "status": PASS if rv.get("all_pass") else FAIL,
        "evidence": f"runtime verification {rv.get('generated_at')}: all_pass={rv.get('all_pass')}"}
    appr = _load("activation_approval")
    g["human_approval_before_activation"] = {
        "status": PASS if appr and appr.get("approved_by") else FAIL,
        "evidence": "no activation approval recorded" if not appr else "recorded"}
    software_ok = all(g[k]["status"] == PASS for k in SOFTWARE)
    if not software_ok:
        state = "IMPLEMENTATION_INCOMPLETE"
    elif g["rights_cleared_independent_dataset"]["status"] != PASS:
        state = "INTEGRATED_DISABLED"
    elif g["independent_evaluation_passed"]["status"] == NOT_RUN:
        state = "READY_FOR_INDEPENDENT_EVALUATION"
    elif g["independent_evaluation_passed"]["status"] == FAIL:
        state = "VALIDATION_FAILED"
    elif any(v["status"] != PASS for k, v in g.items()
             if k != "human_approval_before_activation"):
        state = "VALIDATION_FAILED"
    elif g["human_approval_before_activation"]["status"] != PASS:
        state = "PRODUCTION_READY_PENDING_APPROVAL"
    else:
        state = "PRODUCTION_ENABLED"
    return {"gates_version": GATES_VERSION, "release_state": state, "gates": g,
            "failing": sorted(k for k, v in g.items() if v["status"] != PASS)}
