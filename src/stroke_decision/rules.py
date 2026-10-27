"""
The deterministic physics/rule engine: per-class evidence scores from measured features.

WHAT A SCORE IS
    A weighted sum of satisfied conditions, divided by the weight of the conditions that
    could be EVALUATED. So a class scored on two of its four conditions reports the score
    those two support, and separately reports that half its evidence was unavailable. It
    does not silently treat a missing condition as a failed one - those are different
    things, and conflating them is how a rule engine quietly converges on whatever class
    needs the fewest features.

WHAT A SCORE IS NOT
    A probability. The configuration records calibration_status NOT_CALIBRATED. No
    threshold here has been fitted to labelled badminton data, because this project holds
    zero approved stroke labels.

DETERMINISM
    Pure function of (features, config). No clock, no randomness, no I/O, no model. The
    same feature record always yields the same scores, which is what makes rule-only replay
    a real debugging tool.

SERVE GATING
    The three serve classes are scored ONLY when serve context is MEASURED true. A
    rally-opening contact struck above the waist proxy, or an event with no rally context,
    scores no serve class at all - rather than scoring one weakly and letting a margin
    decide.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_decision import features as F                           # noqa: E402
from src.stroke_decision import schema as S                             # noqa: E402

RULES_VERSION = "stroke_rules_v1"

# Condition name -> the feature it needs. A condition whose feature is unusable is
# UNEVALUATED, never False.
CONDITION_FEATURE = {
    "contact_overhead": "contact_height_m",
    "contact_not_overhead": "contact_height_m",
    "contact_low": "contact_height_m",
    "shuttle_speed_high": "shuttle_speed_post_mps",
    "shuttle_speed_mid": "shuttle_speed_post_mps",
    "shuttle_speed_slow": "shuttle_speed_post_mps",
    "trajectory_steep_down": "shuttle_trajectory_angle_deg",
    "trajectory_shallow_down": "shuttle_trajectory_angle_deg",
    "trajectory_flat": "shuttle_trajectory_angle_deg",
    "trajectory_up": "shuttle_trajectory_angle_deg",
    "trajectory_steep_up": "shuttle_trajectory_angle_deg",
    "vertical_velocity_ascending": "shuttle_vertical_velocity_mps",
    "vertical_velocity_descending": "shuttle_vertical_velocity_mps",
    "racket_speed_fast": "racket_speed_mps",
    "racket_speed_controlled": "racket_speed_mps",
    "net_distance_at_net": "net_distance_m",
    "net_distance_mid": "net_distance_m",
    "landing_front": "landing_zone_normalised",
    "landing_rear": "landing_zone_normalised",
    "serve_context": "serve_context",
}

UNEVALUATED = "UNEVALUATED"


class PhysicsStrokeEngine:
    """Per-class evidence scores. Deterministic, configuration-driven, training-free."""

    version = RULES_VERSION

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config = config or S.rules_config()
        self.t = self.config["thresholds"]
        # `note` is documentation inside the config block, not a class. Filtering it here
        # keeps `weights` a pure class->conditions map, so a caller can trust its keys.
        self.weights = {k: v for k, v in self.config["evidence_weights"].items()
                        if k != "note"}
        self.taxonomy = S.taxonomy()

    # ------------------------------------------------------------------ conditions
    def _evaluate(self, name: str, feats: Dict[str, Any]):
        """True, False, or UNEVALUATED when the needed feature is not usable."""
        needed = CONDITION_FEATURE[name]
        node = (feats.get("features") or {}).get(needed) or {}
        if name == "serve_context":
            if node.get("state") != S.MEASURED:
                return UNEVALUATED
            return bool(node.get("value"))
        v = F.value_of(feats, needed)
        if v is None:
            return UNEVALUATED

        ch = self.t["contact_height"]
        rs = self.t["racket_speed"]
        ss = self.t["shuttle_speed"]
        ta = self.t["trajectory_angle"]
        vv = self.t["vertical_velocity"]
        nd = self.t["net_distance"]
        lz = self.t["landing_zone"]

        if name == "contact_overhead":
            return v >= ch["overhead_min_m"]["value"]
        if name == "contact_not_overhead":
            return v < ch["overhead_min_m"]["value"]
        if name == "contact_low":
            return v <= ch["low_max_m"]["value"]

        if name == "shuttle_speed_high":
            return v >= ss["smash_min_mps"]["value"]
        if name == "shuttle_speed_mid":
            return ss["drive_min_mps"]["value"] <= v < ss["smash_min_mps"]["value"]
        if name == "shuttle_speed_slow":
            return v <= ss["slow_max_mps"]["value"]

        if name == "trajectory_steep_down":
            return v <= ta["steep_down_max_deg"]["value"]
        if name == "trajectory_shallow_down":
            return ta["steep_down_max_deg"]["value"] < v <= ta["shallow_down_max_deg"]["value"]
        if name == "trajectory_flat":
            return abs(v) <= ta["flat_band_deg"]["value"]
        if name == "trajectory_up":
            return v >= ta["up_min_deg"]["value"]
        if name == "trajectory_steep_up":
            return v >= ta["steep_up_min_deg"]["value"]

        if name == "vertical_velocity_ascending":
            return v >= vv["ascending_min_mps"]["value"]
        if name == "vertical_velocity_descending":
            return v <= vv["descending_max_mps"]["value"]

        if name == "racket_speed_fast":
            return v >= rs["fast_min_mps"]["value"]
        if name == "racket_speed_controlled":
            return v <= rs["controlled_max_mps"]["value"]

        if name == "net_distance_at_net":
            return v <= nd["at_net_max_m"]["value"]
        if name == "net_distance_mid":
            return nd["at_net_max_m"]["value"] < v <= nd["mid_court_max_m"]["value"]

        if name == "landing_front":
            return v <= lz["front_max_normalised"]["value"]
        if name == "landing_rear":
            return v >= lz["rear_min_normalised"]["value"]

        raise KeyError("no evaluator for condition %r" % name)

    # ------------------------------------------------------------------ scoring
    def score(self, feats: Dict[str, Any]) -> Dict[str, Any]:
        """
        Score every class. Returns scores plus, per class, exactly which conditions fired,
        which failed and which could not be evaluated.
        """
        min_q = self.config["decision"]["min_feature_quality"]["value"]
        serve_ok = self._evaluate("serve_context", feats)
        serve_classes = set(self.taxonomy["serve_classes"])

        scores: Dict[str, float] = {}
        detail: Dict[str, Any] = {}
        for cls in self.taxonomy["classes"]:
            weights = self.weights[cls]
            fired, failed, uneval = [], [], []
            hit_weight = 0.0
            evaluable_weight = 0.0
            for cond, w in weights.items():
                verdict = self._evaluate(cond, feats)
                if verdict is UNEVALUATED:
                    uneval.append(cond)
                    continue
                evaluable_weight += w
                if verdict:
                    fired.append(cond)
                    hit_weight += w
                else:
                    failed.append(cond)

            total_weight = sum(weights.values())
            coverage = (round(evaluable_weight / total_weight, 6) if total_weight else 0.0)
            gated = False
            gate_reason = None

            if cls in serve_classes and serve_ok is not True:
                gated = True
                gate_reason = (
                    "serve context is %s, so no serve subtype is scored. A serve class "
                    "must not be reachable without evidence that the event is a serve."
                    % ("not established" if serve_ok is UNEVALUATED else "false"))
            elif cls not in serve_classes and serve_ok is True:
                # The symmetric gate, and it is badminton, not bookkeeping. A high serve is
                # kinematically almost identical to a lift - low contact, steep upward
                # trajectory, ascending shuttle, rear landing - and before this gate existed
                # `lift` scored 1.000 on a high serve, tying it and forcing AMBIGUOUS. The
                # separator is not the swing; it is that a serve opens a rally and a rally
                # stroke does not. So when serve context is established, the rally classes
                # are gated exactly as the serve classes are gated when it is not.
                gated = True
                gate_reason = (
                    "this contact opens a rally and satisfies the below-waist service "
                    "condition, so it is a serve. A rally stroke is not scored against a "
                    "serve, because several of them (lift most of all) are kinematically "
                    "indistinguishable from one.")
            elif coverage < min_q:
                gated = True
                gate_reason = (
                    "only %.0f%% of this class's evidence weight could be evaluated, below "
                    "the %.0f%% minimum. Scoring it would reward needing fewer features."
                    % (coverage * 100, min_q * 100))

            raw = (round(hit_weight / evaluable_weight, 6) if evaluable_weight else 0.0)
            scores[cls] = 0.0 if gated else raw
            detail[cls] = {
                "score": scores[cls],
                "raw_score_before_gate": raw,
                "evidence_coverage": coverage,
                "conditions_fired": sorted(fired),
                "conditions_failed": sorted(failed),
                "conditions_unevaluated": sorted(uneval),
                "gated": gated,
                "gate_reason": gate_reason,
            }

        ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
        top_label, top_score = ranked[0]
        runner_score = ranked[1][1] if len(ranked) > 1 else 0.0
        scored_any = any(not d["gated"] for d in detail.values())

        return {
            "rule_engine_version": RULES_VERSION,
            "config_version": self.config["config_version"],
            "scores": scores,
            "detail": detail,
            "ranked": [{"label": k, "score": v} for k, v in ranked],
            "top_label": top_label if top_score > 0 else None,
            "top_score": top_score,
            "runner_up_score": runner_score,
            "margin": round(top_score - runner_score, 6),
            "any_class_scored": scored_any,
            "serve_context": (serve_ok if serve_ok is not UNEVALUATED
                              else "NOT_ESTABLISHED"),
            "scores_are_not_probabilities": (
                "each score is satisfied weight divided by EVALUABLE weight, against "
                "thresholds recorded as NOT_CALIBRATED."),
        }

    # ------------------------------------------------------------------ verdict
    def decide(self, feats: Dict[str, Any]) -> Dict[str, Any]:
        """
        The rule engine's own verdict, before any Laya input.

        Prefers a review state over a weak classification, in this order: incomplete window,
        contact confidence, nothing scorable, insufficient score, insufficient margin.
        """
        d = self.config["decision"]
        result = self.score(feats)
        reasons: List[str] = []

        if d["require_complete_temporal_window"]["value"] and \
                not feats.get("temporal_window_complete"):
            reasons.append("TEMPORAL_WINDOW_INCOMPLETE")
            return self._verdict(None, S.INSUFFICIENT_EVIDENCE, result, reasons)

        conf = F.value_of(feats, "contact_confidence")
        if conf is None:
            reasons.append("CONTACT_CONFIDENCE_MISSING")
            return self._verdict(None, S.INSUFFICIENT_EVIDENCE, result, reasons)
        if conf < d["min_contact_confidence"]["value"]:
            reasons.append("CONTACT_CONFIDENCE_BELOW_%.2f"
                           % d["min_contact_confidence"]["value"])
            return self._verdict(None, S.INSUFFICIENT_EVIDENCE, result, reasons)

        if not result["any_class_scored"]:
            reasons.append("NO_CLASS_REACHED_MIN_FEATURE_QUALITY")
            return self._verdict(None, S.INSUFFICIENT_EVIDENCE, result, reasons)

        if result["top_score"] < d["min_evidence_score"]["value"]:
            reasons.append("TOP_SCORE_%.3f_BELOW_%.2f"
                           % (result["top_score"], d["min_evidence_score"]["value"]))
            return self._verdict(None, S.UNCERTAIN, result, reasons)

        if result["margin"] < d["min_margin_over_runner_up"]["value"]:
            reasons.append("MARGIN_%.3f_BELOW_%.2f"
                           % (result["margin"],
                              d["min_margin_over_runner_up"]["value"]))
            return self._verdict(None, S.AMBIGUOUS, result, reasons)

        return self._verdict(result["top_label"], S.CONFIDENT, result, reasons)

    def _verdict(self, label, state, result, reasons) -> Dict[str, Any]:
        out = dict(result)
        out["rule_label"] = label
        out["rule_decision_state"] = state
        out["reasons"] = reasons
        return out
