"""
Decision fusion: rule evidence + Laya opinion -> one decision record.

THE RULE THAT MATTERS
    Disagreement is not resolved. If the rule engine says clear and Laya says drop, the
    result is AMBIGUOUS with label=None. There is no tie-break, because no tie-break has
    been validated on labelled data - and picking the "more confident" of two uncalibrated
    numbers would be arbitrary dressed as a method.

WHAT LAYA CAN AND CANNOT DO HERE
    It can CONFIRM the rule engine, raising decision_confidence.
    It can CONTRADICT it, which forces AMBIGUOUS.
    It can ABSTAIN, which leaves the rule verdict standing.
    It cannot rescue a verdict the rules could not reach: a rule engine reporting
    INSUFFICIENT_EVIDENCE stays insufficient no matter what Laya says, because the missing
    input is a measurement and a language model cannot supply one.

That last point is the whole safety argument for this design. Laya never manufactures
evidence; it only agrees or disagrees about evidence that exists.
"""
from __future__ import annotations

import os
import sys
import time
from typing import Any, Dict, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_decision import features as FE                          # noqa: E402
from src.stroke_decision import laya as LY                              # noqa: E402
from src.stroke_decision import rules as RU                             # noqa: E402
from src.stroke_decision import schema as S                             # noqa: E402

FUSION_VERSION = "stroke_decision_fusion/1"


class StrokeDecisionFusion:
    """Runs the whole chain for one contact event and returns a decision record."""

    version = FUSION_VERSION

    def __init__(self, config: Optional[Dict[str, Any]] = None,
                 laya_transport=None, laya_enabled: bool = True):
        self.config = config or S.rules_config()
        self.extractor = FE.StrokeEvidenceExtractor(self.config)
        self.engine = RU.PhysicsStrokeEngine(self.config)
        self.laya = LY.LayaDecisionEngine(self.config, transport=laya_transport,
                                          enabled=laya_enabled)

    # ------------------------------------------------------------------ one event
    def decide(self, *, shot_feature_record: Optional[Dict[str, Any]],
               contact_event: Optional[Dict[str, Any]] = None,
               rally_context: Optional[Dict[str, Any]] = None,
               video_id: Optional[str] = None,
               fps: Optional[float] = None) -> Dict[str, Any]:
        timings: Dict[str, float] = {}

        t0 = time.perf_counter()
        feats = self.extractor.extract(shot_feature_record, contact_event,
                                       rally_context, fps)
        timings["feature_extraction_ms"] = round((time.perf_counter() - t0) * 1000, 3)

        t0 = time.perf_counter()
        rule = self.engine.decide(feats)
        timings["rule_engine_ms"] = round((time.perf_counter() - t0) * 1000, 3)

        event = contact_event or {}
        event_id = feats.get("event_id") or event.get("event_id") or "unknown"
        contact_frame = event.get("contact_frame")

        # Laya is asked only when the rules reached a verdict worth a second opinion.
        # Calling it on an INSUFFICIENT_EVIDENCE event would spend a request on a decision
        # it cannot change.
        rule_state = rule["rule_decision_state"]
        ask_laya = rule_state in (S.CONFIDENT, S.AMBIGUOUS, S.UNCERTAIN)
        if ask_laya:
            t0 = time.perf_counter()
            laya = self.laya.call(feats, rule, event)
            timings["laya_ms"] = round((time.perf_counter() - t0) * 1000, 3)
        else:
            laya = {"laya_status": S.LAYA_DISABLED, "laya_decision": None,
                    "laya_confidence": None, "laya_model": None,
                    "laya_model_version": None, "latency_ms": 0.0,
                    "note": ("Laya was not called: the rule engine returned %s, which a "
                             "second opinion cannot change because the missing input is a "
                             "measurement." % rule_state)}
            timings["laya_ms"] = 0.0

        t0 = time.perf_counter()
        fused = self._fuse(rule, laya)
        timings["fusion_ms"] = round((time.perf_counter() - t0) * 1000, 3)
        timings["total_decision_ms"] = round(sum(timings.values()), 3)

        return S.decision_record(
            event_id=event_id, video_id=video_id, contact_frame=contact_frame,
            label=fused["label"], decision_state=fused["decision_state"],
            decision_confidence=fused["decision_confidence"],
            rule_scores=rule["scores"], rule_label=rule.get("rule_label"),
            rule_score=rule.get("top_score"),
            laya_decision=laya.get("laya_decision"),
            laya_confidence=laya.get("laya_confidence"),
            laya_status=laya.get("laya_status"),
            agreement=fused["agreement"],
            contact_confidence=FE.value_of(feats, "contact_confidence"),
            temporal_window_complete=feats.get("temporal_window_complete"),
            feature_quality=feats.get("feature_quality"),
            evidence_states=feats.get("evidence_states") or {},
            reasons=list(rule.get("reasons") or []) + fused["reasons"],
            laya_model=laya.get("laya_model"),
            laya_model_version=laya.get("laya_model_version"),
            latency_ms=timings,
            rule_detail=rule.get("detail"),
            laya_note=laya.get("note"),
        )

    # ------------------------------------------------------------------ the fusion
    def _fuse(self, rule: Dict[str, Any], laya: Dict[str, Any]) -> Dict[str, Any]:
        rule_label = rule.get("rule_label")
        rule_state = rule["rule_decision_state"]
        rule_score = rule.get("top_score") or 0.0
        laya_label = laya.get("laya_decision")
        laya_conf = laya.get("laya_confidence")
        laya_ok = laya.get("laya_status") == S.LAYA_OK
        reasons = []

        # A rules verdict the rules could not reach is never rescued.
        if rule_state in (S.INSUFFICIENT_EVIDENCE,):
            reasons.append("RULE_INSUFFICIENT_LAYA_CANNOT_SUPPLY_A_MEASUREMENT")
            return {"label": None, "decision_state": S.INSUFFICIENT_EVIDENCE,
                    "decision_confidence": None, "agreement": None, "reasons": reasons}

        # Laya unavailable, disabled, malformed, invalid or abstaining: the rule verdict
        # stands exactly as it was.
        if not laya_ok or laya_label is None:
            reasons.append("LAYA_%s_RULE_VERDICT_STANDS" % laya.get("laya_status"))
            return {"label": rule_label if rule_state == S.CONFIDENT else None,
                    "decision_state": rule_state,
                    "decision_confidence": (round(rule_score, 6)
                                            if rule_state == S.CONFIDENT else None),
                    "agreement": None, "reasons": reasons}

        # Both present.
        if rule_label is not None and laya_label == rule_label:
            reasons.append("RULE_AND_LAYA_AGREE")
            confidence = round(min(1.0, (rule_score + (laya_conf or rule_score)) / 2.0), 6)
            return {"label": rule_label, "decision_state": S.CONFIDENT,
                    "decision_confidence": confidence, "agreement": True,
                    "reasons": reasons}

        if rule_label is not None and laya_label != rule_label:
            reasons.append("RULE_SAYS_%s_LAYA_SAYS_%s_NO_VALIDATED_TIE_BREAK"
                           % (rule_label, laya_label))
            return {"label": None, "decision_state": S.AMBIGUOUS,
                    "decision_confidence": None, "agreement": False, "reasons": reasons}

        # The rules abstained (UNCERTAIN or AMBIGUOUS) but Laya named a class. Laya alone is
        # not sufficient: it is an opinion on evidence the rules already judged too weak.
        reasons.append("LAYA_ALONE_IS_NOT_SUFFICIENT_RULE_STATE_%s" % rule_state)
        return {"label": None, "decision_state": rule_state,
                "decision_confidence": None, "agreement": False, "reasons": reasons}
