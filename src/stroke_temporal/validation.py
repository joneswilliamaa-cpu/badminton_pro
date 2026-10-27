"""
Rule validation over the temporal classifier's output, and the abstention policy.

THE ORDER OF AUTHORITY
    The temporal classifier is PRIMARY. The deterministic engine in `src/stroke_decision/`
    is a VALIDATOR: it supplies rule evidence, feature quality and physical consistency for
    the class the model chose. It does not compete for the decision.

    That is the difference from the previous task. There, rules decided and Laya could only
    agree. Here, the model decides and the rules can only confirm, contradict, or decline to
    judge - and a contradiction becomes AMBIGUOUS rather than a silent override in either
    direction.

WHY A CONTRADICTION IS NOT RESOLVED
    A model confidence is a softmax output from an uncalibrated head. A rule score is
    satisfied weight over evaluable weight against thresholds recorded NOT_CALIBRATED.
    Choosing between two uncalibrated numbers is arbitrary. So model=drop against
    rules=clear returns AMBIGUOUS, exactly as section 17 requires.

SERVE GATING IS INHERITED, NOT REINVENTED
    The rule engine already gates serve classes without serve context and rally classes with
    it - the fix for `lift` scoring 1.000 on a high serve. This layer reuses that rather than
    implementing a second serve policy which could disagree with the first.
"""
from __future__ import annotations

import os
import sys
import time
from typing import Any, Dict, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_decision import features as DF                          # noqa: E402
from src.stroke_decision import rules as DR                             # noqa: E402
from src.stroke_temporal import labels as LB                            # noqa: E402

VALIDATION_VERSION = "temporal_rule_validation/1"
FUSION_POLICY_VERSION = "temporal_rule_fusion/1"

CONFIG_PATH = os.path.join(ROOT, "config", "temporal_stroke_classifier.json")


def _config() -> Dict[str, Any]:
    import io
    import json
    with io.open(CONFIG_PATH, encoding="utf-8") as fh:
        return json.load(fh)


class StrokeValidationFusion:
    """
    Fuses a model prediction with rule evidence into a decision or an abstention.

    Deterministic once the inputs are fixed: no clock, no randomness, no network. The same
    (prediction, features) pair always yields the same decision.
    """

    version = FUSION_POLICY_VERSION

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config = config or _config()
        self.fusion = self.config["fusion"]
        self.extractor = DF.StrokeEvidenceExtractor()
        self.engine = DR.PhysicsStrokeEngine()

    # ------------------------------------------------------------------ validate
    def validate(self, prediction: Dict[str, Any], *,
                 shot_feature_record: Optional[Dict[str, Any]] = None,
                 contact_event: Optional[Dict[str, Any]] = None,
                 rally_context: Optional[Dict[str, Any]] = None,
                 video_id: Optional[str] = None) -> Dict[str, Any]:
        timings: Dict[str, float] = {"model_ms": prediction.get("latency_ms", 0.0)}

        t0 = time.perf_counter()
        feats = self.extractor.extract(shot_feature_record, contact_event, rally_context)
        timings["feature_extraction_ms"] = round((time.perf_counter() - t0) * 1000, 3)

        t0 = time.perf_counter()
        rule = self.engine.decide(feats)
        timings["rule_engine_ms"] = round((time.perf_counter() - t0) * 1000, 3)

        t0 = time.perf_counter()
        fused = self._fuse(prediction, rule, feats)
        timings["fusion_ms"] = round((time.perf_counter() - t0) * 1000, 3)
        timings["total_ms"] = round(sum(timings.values()), 3)

        event = contact_event or {}
        return {
            "validation_version": VALIDATION_VERSION,
            "fusion_policy_version": FUSION_POLICY_VERSION,
            "event_id": prediction.get("event_id") or event.get("event_id"),
            "video_id": video_id,
            "contact_frame": event.get("contact_frame"),
            "stroke": {
                "label": fused["label"],
                "label_display": (LB.display_names().get(fused["label"])
                                  if fused["label"] else None),
                "confidence": fused["decision_confidence"],
                "state": fused["state"],
            },
            "model": {
                "version": prediction.get("classifier_version"),
                "state": prediction.get("model_state"),
                "arch": prediction.get("arch"),
                "checkpoint": prediction.get("checkpoint"),
                "label": prediction.get("model_label"),
                "model_score": prediction.get("model_confidence"),
                "scores": prediction.get("model_scores") or {},
                "modalities_used": prediction.get("modalities_used"),
            },
            "evidence": {
                "contact_confidence": DF.value_of(feats, "contact_confidence"),
                "feature_quality": feats.get("feature_quality"),
                "temporal_window_complete": feats.get("temporal_window_complete"),
                "rule_scores": rule.get("scores") or {},
                "rule_label": rule.get("rule_label"),
                "rule_evidence_score": rule.get("top_score"),
                "rule_state": rule.get("rule_decision_state"),
                "serve_context": rule.get("serve_context"),
                "evidence_states": feats.get("evidence_states") or {},
                "explanation": self._explain(fused["label"], rule),
            },
            "validation": {
                "rule_agreement": fused["agreement"],
                "abstained": fused["label"] is None,
                "physical_consistency": fused["physical_consistency"],
                "reasons": fused["reasons"],
            },
            "latency_ms": timings,
            "versions": {
                "taxonomy_version": LB.TAXONOMY_VERSION,
                "classifier_version": prediction.get("classifier_version"),
                "rule_engine_version": rule.get("rule_engine_version"),
                "fusion_policy_version": FUSION_POLICY_VERSION,
                "calibration_status": "NOT_CALIBRATED",
            },
            "confidence_semantics": (
                "model_score is an uncalibrated softmax output. rule_evidence_score is "
                "satisfied weight over evaluable weight against thresholds recorded "
                "NOT_CALIBRATED. decision_confidence combines them and is NOT a probability."),
        }

    # ------------------------------------------------------------------ the policy
    def _fuse(self, prediction, rule, feats) -> Dict[str, Any]:
        f = self.fusion
        reasons = []
        model_label = prediction.get("model_label")
        model_score = prediction.get("model_confidence")
        rule_label = rule.get("rule_label")
        rule_score = rule.get("top_score") or 0.0
        rule_state = rule.get("rule_decision_state")

        # The model has not spoken: either untrained, or it abstained on its own inputs.
        if model_label is None:
            reasons.append("MODEL_%s" % (prediction.get("reasons") or ["NO_LABEL"])[0])
            return {"label": None, "state": LB.INSUFFICIENT_EVIDENCE,
                    "decision_confidence": None, "agreement": None,
                    "physical_consistency": "NOT_ASSESSED", "reasons": reasons}

        if not feats.get("temporal_window_complete"):
            reasons.append("TEMPORAL_WINDOW_INCOMPLETE")
            return {"label": None, "state": LB.INSUFFICIENT_EVIDENCE,
                    "decision_confidence": None, "agreement": None,
                    "physical_consistency": "NOT_ASSESSED", "reasons": reasons}

        if model_score is not None and model_score < f["min_model_confidence"]["value"]:
            reasons.append("MODEL_CONFIDENCE_%.3f_BELOW_%.2f"
                           % (model_score, f["min_model_confidence"]["value"]))
            return {"label": None, "state": LB.UNCERTAIN,
                    "decision_confidence": None, "agreement": None,
                    "physical_consistency": "NOT_ASSESSED", "reasons": reasons}

        quality = feats.get("feature_quality") or 0.0
        if quality < f["min_feature_quality"]["value"]:
            reasons.append("FEATURE_QUALITY_%.3f_BELOW_%.2f"
                           % (quality, f["min_feature_quality"]["value"]))
            return {"label": None, "state": LB.INSUFFICIENT_EVIDENCE,
                    "decision_confidence": None, "agreement": None,
                    "physical_consistency": "NOT_ASSESSED", "reasons": reasons}

        # Serve gating is the rule engine's, reused. A model naming a serve class on an event
        # whose serve context is not established is contradicted by physics.
        serve_ctx = rule.get("serve_context")
        model_is_serve = model_label in LB.serve_classes()
        if model_is_serve and serve_ctx is not True:
            reasons.append("MODEL_SAYS_%s_BUT_SERVE_CONTEXT_%s"
                           % (model_label, serve_ctx))
            return {"label": None, "state": LB.AMBIGUOUS,
                    "decision_confidence": None, "agreement": False,
                    "physical_consistency": "SERVE_CONTEXT_CONTRADICTS_MODEL",
                    "reasons": reasons}
        if (not model_is_serve) and serve_ctx is True:
            reasons.append("MODEL_SAYS_%s_BUT_THIS_CONTACT_OPENS_A_RALLY" % model_label)
            return {"label": None, "state": LB.AMBIGUOUS,
                    "decision_confidence": None, "agreement": False,
                    "physical_consistency": "SERVE_CONTEXT_CONTRADICTS_MODEL",
                    "reasons": reasons}

        # The rules could not judge. The model stands, flagged as unvalidated.
        if rule_state == LB.INSUFFICIENT_EVIDENCE or rule_label is None:
            if f["require_rule_support"]["value"]:
                reasons.append("RULE_ENGINE_%s_AND_RULE_SUPPORT_IS_REQUIRED" % rule_state)
                return {"label": None, "state": LB.INSUFFICIENT_EVIDENCE,
                        "decision_confidence": None, "agreement": None,
                        "physical_consistency": "NOT_ASSESSED", "reasons": reasons}
            reasons.append("RULE_ENGINE_%s_MODEL_UNVALIDATED" % rule_state)
            return {"label": model_label, "state": LB.CONFIDENT,
                    "decision_confidence": round(float(model_score or 0.0), 6),
                    "agreement": None,
                    "physical_consistency": "NOT_ASSESSED", "reasons": reasons}

        # Both spoke.
        if rule_label == model_label:
            reasons.append("MODEL_AND_RULES_AGREE")
            blend = f["agreement_blend"]["model_weight"]
            confidence = round(blend * float(model_score or 0.0)
                               + (1.0 - blend) * float(rule_score), 6)
            return {"label": model_label, "state": LB.CONFIDENT,
                    "decision_confidence": confidence, "agreement": True,
                    "physical_consistency": "CONSISTENT", "reasons": reasons}

        # Contradiction. Supporting evidence for the model's own class decides whether this
        # is a disagreement or merely the rules preferring a different class more.
        model_class_evidence = (rule.get("scores") or {}).get(model_label, 0.0)
        tolerance = f["contradiction_tolerance"]["value"]
        if model_class_evidence >= tolerance:
            reasons.append(
                "RULES_PREFER_%s_BUT_SUPPORT_%s_AT_%.3f_ABOVE_TOLERANCE_%.2f"
                % (rule_label, model_label, model_class_evidence, tolerance))
            return {"label": None, "state": LB.AMBIGUOUS,
                    "decision_confidence": None, "agreement": False,
                    "physical_consistency": "PARTIAL_SUPPORT", "reasons": reasons}

        reasons.append("MODEL_SAYS_%s_RULES_SAY_%s_NO_VALIDATED_TIE_BREAK"
                       % (model_label, rule_label))
        return {"label": None, "state": LB.AMBIGUOUS,
                "decision_confidence": None, "agreement": False,
                "physical_consistency": "CONTRADICTED", "reasons": reasons}

    # ------------------------------------------------------------------ explain
    def _explain(self, label, rule) -> Dict[str, Any]:
        """
        The measured evidence behind a decision.

        Built from the rule engine's own fired conditions, so an explanation cannot contradict
        the measurements: it lists what was checked and true, not a narrative.
        """
        if label is None:
            return {"label": None, "evidence_for": [], "note":
                    "no label was produced, so there is nothing to explain"}
        detail = (rule.get("detail") or {}).get(label) or {}
        return {
            "label": label,
            "evidence_for": detail.get("conditions_fired") or [],
            "evidence_against": detail.get("conditions_failed") or [],
            "evidence_unavailable": detail.get("conditions_unevaluated") or [],
            "evidence_coverage": detail.get("evidence_coverage"),
            "note": ("every item is a rule condition that was evaluated against a measured "
                     "feature. Nothing here is generated text."),
        }
