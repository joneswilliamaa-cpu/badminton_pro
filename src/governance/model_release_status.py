"""
What a dashboard is allowed to say about the ShuttleSet22 stroke classifiers.

WHY THIS EXISTS AS A MODULE AND NOT A NOTE IN A REPORT
    A report says "research only" to whoever reads it. A dashboard renders whatever its
    code renders. The gap between those two is where a provisional result acquires a
    green badge, so the permission is expressed as data a renderer must consult and as a
    function that refuses the claims it must not make.

THE PROJECT'S OWN VOCABULARY
    This repository already grades shippability as DO_NOT_SHIP / CONDITIONALLY_READY /
    NOT_ESTABLISHED, and those are used here rather than a second scale that would have
    to be kept in step. The brief's research-facing words are carried alongside as a
    mapping, so a reader of either vocabulary gets the same answer.

THE BINDING FACT
    ShuttleSet22 publishes no contact coordinate for any serve - 0 of 4,083 rows across
    hit_x, hit_y and hit_area. A rally always opens with a serve, so no model trained on
    this corpus can classify one, and no rally-level claim built on it can be complete.
"""
from __future__ import annotations

import io
import json
import os
from typing import Any, Dict, List, Optional

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

SERVE_AUDIT = os.path.join(HERE, "reports", "serve_data_audit.json")
STEP9_REPORT = os.path.join(HERE, "reports", "step9_b5_vs_b10_comparison.json")

# The project's existing shippability vocabulary.
DO_NOT_SHIP = "DO_NOT_SHIP"
CONDITIONALLY_READY = "CONDITIONALLY_READY"
NOT_ESTABLISHED = "NOT_ESTABLISHED"

# The research-facing vocabulary, carried as a mapping rather than a rival scale.
RESEARCH_ONLY = "RESEARCH_ONLY"
PROVISIONAL = "PROVISIONAL"
VALIDATED_FOR_LIMITED_USE = "VALIDATED_FOR_LIMITED_USE"
PRODUCTION_READY = "PRODUCTION_READY"
INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"

RESEARCH_STATUSES = (RESEARCH_ONLY, PROVISIONAL, VALIDATED_FOR_LIMITED_USE,
                     PRODUCTION_READY, INSUFFICIENT_EVIDENCE)

# What a renderer may show, and what it may never show while the serve gap stands.
PERMITTED_DISPLAY = (
    "audit_status", "provisional_research_results", "missing_data_warnings",
    "model_validation_status", "per_class_metrics", "confusion_matrices",
    "dataset_limitations",
)
FORBIDDEN_DISPLAY = (
    "production_ready_badge", "full_rally_classification_claim",
    "serve_predictions", "promoted_strategy_without_approval",
    "fabricated_serve_coordinates",
)


class ReleaseClaimError(ValueError):
    """Refusal to make a claim the evidence does not support."""


def _read(path: str) -> Dict[str, Any]:
    if not os.path.exists(path):
        return {}
    with io.open(path, encoding="utf-8") as handle:
        return json.load(handle)


def evaluate(serve_audit_path: str = SERVE_AUDIT,
             step9_path: str = STEP9_REPORT) -> Dict[str, Any]:
    """The release status, derived from the audits. Nothing here can raise it."""
    serve = _read(serve_audit_path)
    step9 = _read(step9_path)

    missing_evidence = []
    if not serve:
        missing_evidence.append("reports/serve_data_audit.json")
    if not step9:
        missing_evidence.append("reports/step9_b5_vs_b10_comparison.json")

    serve_rows = (serve.get("counts") or {}).get("total_serve_rows")
    serve_with_contact = (serve.get("counts") or {}).get(
        "valid_serve_rows_with_a_contact_point")
    serve_representable = bool(serve_rows) and bool(serve_with_contact)

    blockers: List[Dict[str, str]] = []
    if missing_evidence:
        blockers.append({
            "id": "EVIDENCE_MISSING",
            "detail": "required audit reports are absent: %s" % missing_evidence})
    if serve and not serve_representable:
        blockers.append({
            "id": "SERVE_NOT_REPRESENTABLE",
            "detail": ("%s of %s serve strokes carry a contact coordinate. A rally "
                       "always opens with a serve, so no rally can be classified "
                       "completely." % (serve_with_contact, serve_rows))})
    if step9 and step9.get("final_status") != "VALID_COMPARISON":
        blockers.append({
            "id": "COMPARISON_NOT_VALID",
            "detail": "the Step 9 comparison status is %s"
                      % step9.get("final_status")})

    research_status = INSUFFICIENT_EVIDENCE if missing_evidence else (
        RESEARCH_ONLY if blockers else VALIDATED_FOR_LIMITED_USE)
    shippability = NOT_ESTABLISHED if missing_evidence else (
        DO_NOT_SHIP if blockers else CONDITIONALLY_READY)

    return {
        "research_status": research_status,
        "shippability": shippability,
        "production_ready": False,
        "why_never_production_ready_here": (
            "This function cannot return PRODUCTION_READY. Promotion is a human "
            "decision recorded through the governance gate, not a status a report "
            "computes about itself."),
        "blockers": blockers,
        "missing_evidence": missing_evidence,
        "serve_representable": serve_representable,
        "serve_rows": serve_rows,
        "serve_rows_with_a_contact_point": serve_with_contact,
        "comparison_status": step9.get("final_status"),
        "official_strategy": "OPTION_B_10_FEATURE",
        "permitted_display": list(PERMITTED_DISPLAY),
        "forbidden_display": list(FORBIDDEN_DISPLAY),
        "vocabulary": {"project": [DO_NOT_SHIP, CONDITIONALLY_READY, NOT_ESTABLISHED],
                       "research": list(RESEARCH_STATUSES)},
    }


def may_display(element: str, state: Optional[Dict[str, Any]] = None) -> bool:
    """Whether a dashboard element may be rendered. Unknown elements are refused."""
    state = evaluate() if state is None else state
    if element in FORBIDDEN_DISPLAY:
        return False
    if element in PERMITTED_DISPLAY:
        return True
    raise ReleaseClaimError(
        "%r is not a recognised display element. An unlisted element defaults to "
        "refused rather than permitted, because the list of things that must not be "
        "shown cannot be kept complete by guessing." % element)


def assert_displayable(element: str, state: Optional[Dict[str, Any]] = None) -> None:
    """Raise unless the element may be shown. The call a renderer makes first."""
    state = evaluate() if state is None else state
    if not may_display(element, state):
        raise ReleaseClaimError(
            "%r may not be displayed: %s"
            % (element, "; ".join(b["id"] for b in state["blockers"]) or "forbidden"))


def summary(state: Optional[Dict[str, Any]] = None) -> str:
    state = evaluate() if state is None else state
    lines = [
        "SHUTTLESET22 STROKE CLASSIFIER",
        "  research status : %s" % state["research_status"],
        "  shippability    : %s" % state["shippability"],
        "  production ready: %s" % state["production_ready"],
        "",
    ]
    for blocker in state["blockers"]:
        lines.append("  BLOCKER %-26s %s" % (blocker["id"], blocker["detail"]))
    if not state["blockers"]:
        lines.append("  no blockers recorded")
    return "\n".join(lines)
