"""
The last gate: a decision record is checked before anything downstream may read it.

WHY A SEPARATE VALIDATOR
    The fusion layer builds records and could, in principle, build a wrong one. A validator
    that re-derives the contradictions from the record itself catches a fusion bug that unit
    tests of fusion would miss, because it does not share fusion's assumptions.

WHAT IT REFUSES
    A forbidden label in any spelling. A label on a review state. A CONFIDENT state with no
    label. A serve subtype produced without serve context. A score outside 0-1. An
    unrecognised evidence state. A record claiming a complete temporal window while also
    reporting the window incomplete.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_decision import schema as S                             # noqa: E402

VALIDATOR_VERSION = "stroke_decision_validator/1"


class StrokeDecisionValidator:
    """Checks one record. Returns findings rather than raising, so a run can report all."""

    version = VALIDATOR_VERSION

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config = config or S.rules_config()
        self.taxonomy = S.taxonomy()

    def validate(self, record: Dict[str, Any]) -> Dict[str, Any]:
        problems: List[str] = []
        stroke = record.get("stroke") or {}
        evidence = record.get("evidence") or {}
        label = stroke.get("label")
        state = stroke.get("decision_state")

        if record.get("schema_version") != S.SCHEMA_VERSION:
            problems.append("schema_version=%r, expected %r"
                            % (record.get("schema_version"), S.SCHEMA_VERSION))
        if state not in S.DECISION_STATES:
            problems.append("decision_state=%r is not a known state" % state)

        # ---- label rules
        if label is not None:
            if label in S.FORBIDDEN_LABELS:
                problems.append("label=%r may never be produced" % label)
            elif label not in self.taxonomy["classes"]:
                problems.append("label=%r is not one of the nine" % label)
            if state not in S.LABEL_BEARING_STATES:
                problems.append("state %s carries label %r; only %s may"
                                % (state, label, list(S.LABEL_BEARING_STATES)))
        elif state in S.LABEL_BEARING_STATES:
            problems.append("state %s carries no label" % state)

        # ---- serve subtype requires serve context
        if label in self.taxonomy["serve_classes"]:
            detail = record.get("rule_detail") or {}
            gated = (detail.get(label) or {}).get("gated")
            if gated:
                problems.append(
                    "label=%s was produced although its own rule detail reports it gated: %s"
                    % (label, (detail.get(label) or {}).get("gate_reason")))

        # ---- scores
        for name, value in (evidence.get("rule_scores") or {}).items():
            if name not in self.taxonomy["classes"]:
                problems.append("rule_scores has non-canonical class %r" % name)
            elif not isinstance(value, (int, float)) or not 0.0 <= float(value) <= 1.0:
                problems.append("rule score %r=%r outside 0-1" % (name, value))

        for key, st in (evidence.get("evidence_states") or {}).items():
            if st not in S.VALUE_STATES:
                problems.append("evidence state %r for %r is unknown" % (st, key))

        # ---- window consistency
        complete = evidence.get("temporal_window_complete")
        if complete is False and state == S.CONFIDENT:
            problems.append(
                "a CONFIDENT decision was produced on an incomplete temporal window")
        if "TEMPORAL_WINDOW_INCOMPLETE" in (record.get("reasons") or []) and complete:
            problems.append(
                "reasons say the window is incomplete but temporal_window_complete is true")

        # ---- laya
        if evidence.get("laya_status") not in S.LAYA_STATES:
            problems.append("laya_status=%r is not a known state"
                            % evidence.get("laya_status"))
        if evidence.get("agreement") is False and state == S.CONFIDENT:
            problems.append(
                "rule and Laya disagree yet the state is CONFIDENT; disagreement must be "
                "AMBIGUOUS")

        # ---- confidence semantics
        if "probability" in str(record).lower().replace("probabilit", "probabilit"):
            # the word may legitimately appear in an explanatory note, so only a FIELD
            # named probability is a defect
            for block in (stroke, evidence):
                for key in block:
                    if "probabilit" in key.lower():
                        problems.append("a field is named %r; scores are not probabilities"
                                        % key)

        versions = record.get("versions") or {}
        for required in ("decision_schema_version", "taxonomy_version",
                         "rule_engine_version", "config_version", "calibration_status"):
            if not versions.get(required):
                problems.append("versions.%s is missing" % required)
        if versions.get("calibration_status") != "NOT_CALIBRATED":
            problems.append(
                "calibration_status=%r. If calibration has genuinely been performed this "
                "check must be updated deliberately, with the reliability evidence."
                % versions.get("calibration_status"))

        return {
            "validator_version": VALIDATOR_VERSION,
            "valid": not problems,
            "problems": problems,
            "production_safe": S.is_production_safe(record) and not problems,
            "label": label,
            "decision_state": state,
        }

    def validate_many(self, records) -> Dict[str, Any]:
        results = [self.validate(r) for r in records]
        bad = [r for r in results if not r["valid"]]
        by_state: Dict[str, int] = {}
        for r in results:
            by_state[r["decision_state"]] = by_state.get(r["decision_state"], 0) + 1
        return {
            "validator_version": VALIDATOR_VERSION,
            "records": len(results),
            "valid": len(results) - len(bad),
            "invalid": len(bad),
            "all_valid": not bad,
            "by_decision_state": by_state,
            "problems": [p for r in bad for p in r["problems"]][:50],
        }
