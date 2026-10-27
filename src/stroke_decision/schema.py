"""
The stroke decision record, and the states it may carry.

WHY A SEPARATE SCHEMA MODULE
    Every consumer - the fusion layer, the validator, the benchmark, the dashboard - needs
    the same answer to "what shape is a decision". Writing it once means a new state cannot
    be introduced in one place and missed in another.

BACKWARD COMPATIBILITY
    This schema is ADDITIVE. It does not modify src/schemas/perception_schema.py, and a
    decision record is designed to sit under an event's own key without changing any
    existing field. Nothing in the existing pipeline is required to read it.

THE ONE RULE ABOUT CONFIDENCE
    `evidence_score` and `decision_confidence` are not probabilities. The configuration
    records calibration_status NOT_CALIBRATED, and this module refuses to name any field
    `probability`.
"""
from __future__ import annotations

import io
import json
import os
from typing import Any, Dict, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

SCHEMA_VERSION = "stroke_decision_v1"
TAXONOMY_VERSION = "production_9_class_v1"

TAXONOMY_PATH = os.path.join(ROOT, "config", "stroke_taxonomy.dataset.json")
RULES_PATH = os.path.join(ROOT, "config", "stroke_decision_rules.json")

# Decision states. Exactly one is set on every record.
CONFIDENT = "CONFIDENT"
UNCERTAIN = "UNCERTAIN"
AMBIGUOUS = "AMBIGUOUS"
INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
NOT_A_STROKE = "NOT_A_STROKE"

DECISION_STATES = (CONFIDENT, UNCERTAIN, AMBIGUOUS, INSUFFICIENT_EVIDENCE, NOT_A_STROKE)
# A label may accompany only CONFIDENT. Everything else carries label=None.
LABEL_BEARING_STATES = (CONFIDENT,)
REVIEW_STATES = (UNCERTAIN, AMBIGUOUS, INSUFFICIENT_EVIDENCE, NOT_A_STROKE)

# Evidence-value states, reused verbatim from src/components/shot_features.py so a decision
# record and a feature record describe validity in the same words.
MEASURED = "MEASURED"
MISSING = "MISSING"
UNAVAILABLE = "UNAVAILABLE"
FEATURE_AMBIGUOUS = "AMBIGUOUS"
NOT_VALIDATED = "NOT_VALIDATED"
VALUE_STATES = (MEASURED, MISSING, UNAVAILABLE, FEATURE_AMBIGUOUS, NOT_VALIDATED)

# Laya adapter outcomes.
LAYA_OK = "OK"
LAYA_NOT_CONFIGURED = "NOT_CONFIGURED"
LAYA_UNAVAILABLE = "UNAVAILABLE"
LAYA_TIMEOUT = "TIMEOUT"
LAYA_MALFORMED = "MALFORMED"
LAYA_INVALID_CLASS = "INVALID_CLASS"
LAYA_NO_DECISION = "NO_DECISION"
LAYA_DISABLED = "DISABLED"
LAYA_STATES = (LAYA_OK, LAYA_NOT_CONFIGURED, LAYA_UNAVAILABLE, LAYA_TIMEOUT,
               LAYA_MALFORMED, LAYA_INVALID_CLASS, LAYA_NO_DECISION, LAYA_DISABLED)

# Labels that may never be produced, in any spelling.
FORBIDDEN_LABELS = frozenset({
    "serve", "generic_serve", "Serve", "Generic Serve", "long_serve", "short_serve",
    "push", "push_shot", "block", "block_shot", "net_kill", "kill", "press",
    "forehand", "backhand", "defence", "other", "unknown",
})


class SchemaError(ValueError):
    """A record shape or label that must not reach production. Never defaulted."""


def _load(path):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def taxonomy() -> Dict[str, Any]:
    """The nine, read from config. Never written down in this module."""
    doc = _load(TAXONOMY_PATH)
    classes = list(doc["classes"])
    if len(classes) != 9:
        raise SchemaError("the taxonomy declares %d classes; exactly 9 are required"
                          % len(classes))
    return {"classes": classes,
            "display": dict(doc["relationship_to_display_taxonomy"]["map"]),
            "serve_classes": list(doc["serve_classes"]),
            "non_serve_classes": list(doc["non_serve_classes"])}


def rules_config() -> Dict[str, Any]:
    return _load(RULES_PATH)


def versions(laya_status: str = LAYA_NOT_CONFIGURED,
             laya_model: Optional[str] = None,
             laya_model_version: Optional[str] = None) -> Dict[str, Any]:
    """
    Everything needed to reproduce a decision. Recorded on every record.

    Laya's model and version are carried as supplied at call time rather than read from
    config, because a runtime may serve a different build than the config names - and a
    record that claimed the configured version would be wrong in exactly the case that
    matters.
    """
    cfg = rules_config()
    return {
        "decision_schema_version": SCHEMA_VERSION,
        "taxonomy_version": TAXONOMY_VERSION,
        "rule_engine_version": cfg["rule_engine_version"],
        "config_version": cfg["config_version"],
        "calibration_status": cfg["calibration_status"],
        "laya_status": laya_status,
        "laya_model": laya_model,
        "laya_model_version": laya_model_version,
    }


def decision_record(*, event_id: str, video_id: Optional[str],
                    contact_frame: Optional[int],
                    label: Optional[str], decision_state: str,
                    decision_confidence: Optional[float],
                    rule_scores: Dict[str, float],
                    rule_label: Optional[str],
                    rule_score: Optional[float],
                    laya_decision: Optional[str],
                    laya_confidence: Optional[float],
                    laya_status: str,
                    agreement: Optional[bool],
                    contact_confidence: Optional[float],
                    temporal_window_complete: bool,
                    feature_quality: Optional[float],
                    evidence_states: Dict[str, str],
                    reasons: Any = (),
                    laya_model: Optional[str] = None,
                    laya_model_version: Optional[str] = None,
                    latency_ms: Optional[Dict[str, float]] = None,
                    **extra) -> Dict[str, Any]:
    """
    Build one decision record, or refuse.

    The refusals are the point: a forbidden label, a label on a non-CONFIDENT state, or a
    CONFIDENT state with no label are all contradictions that must not be representable.
    """
    if decision_state not in DECISION_STATES:
        raise SchemaError("decision_state=%r must be one of %s"
                          % (decision_state, list(DECISION_STATES)))
    if laya_status not in LAYA_STATES:
        raise SchemaError("laya_status=%r must be one of %s"
                          % (laya_status, list(LAYA_STATES)))

    classes = taxonomy()["classes"]
    if label is not None:
        if label in FORBIDDEN_LABELS:
            raise SchemaError(
                "label=%r may never be produced. It is not renamed into a neighbour; the "
                "record is refused." % label)
        if label not in classes:
            raise SchemaError("label=%r is not one of the nine canonical classes: %s"
                              % (label, classes))
        if decision_state not in LABEL_BEARING_STATES:
            raise SchemaError(
                "decision_state=%s carries label=%r. Only %s may carry a label; a review "
                "state with a label would read as a classification."
                % (decision_state, label, list(LABEL_BEARING_STATES)))
    elif decision_state in LABEL_BEARING_STATES:
        raise SchemaError("decision_state=%s with label=None is a contradiction"
                          % decision_state)

    for name, value in (rule_scores or {}).items():
        if name not in classes:
            raise SchemaError("rule_scores contains %r, which is not a canonical class"
                              % name)
        if not isinstance(value, (int, float)) or not 0.0 <= float(value) <= 1.0:
            raise SchemaError("rule score for %r is %r; scores are 0-1" % (name, value))

    for key, state in (evidence_states or {}).items():
        if state not in VALUE_STATES:
            raise SchemaError("evidence state %r for %r is not one of %s"
                              % (state, key, list(VALUE_STATES)))

    return {
        "schema_version": SCHEMA_VERSION,
        "event_id": event_id,
        "video_id": video_id,
        "contact_frame": contact_frame,
        "stroke": {
            "label": label,
            "label_display": (taxonomy()["display"].get(label) if label else None),
            "decision_state": decision_state,
            # deliberately not named `probability` or `score`
            "decision_confidence": decision_confidence,
        },
        "evidence": {
            "contact_confidence": contact_confidence,
            "temporal_window_complete": bool(temporal_window_complete),
            "feature_quality": feature_quality,
            "rule_scores": dict(rule_scores or {}),
            "rule_label": rule_label,
            "rule_evidence_score": rule_score,
            "laya_decision": laya_decision,
            "laya_confidence": laya_confidence,
            "laya_status": laya_status,
            "agreement": agreement,
            "evidence_states": dict(evidence_states or {}),
            "confidence_semantics": (
                "rule_evidence_score and decision_confidence are EVIDENCE SCORES from "
                "configured thresholds. calibration_status is NOT_CALIBRATED, so neither "
                "is a probability."),
        },
        "reasons": list(reasons or []),
        "latency_ms": dict(latency_ms or {}),
        "versions": versions(laya_status, laya_model, laya_model_version),
        **extra,
    }


def is_production_safe(record: Dict[str, Any]) -> bool:
    """True when nothing in this record could be read as an unsupported classification."""
    stroke = record.get("stroke") or {}
    label = stroke.get("label")
    if label in FORBIDDEN_LABELS:
        return False
    if label is not None and label not in taxonomy()["classes"]:
        return False
    if label is not None and stroke.get("decision_state") not in LABEL_BEARING_STATES:
        return False
    return True
