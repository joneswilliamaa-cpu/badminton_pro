"""
Stroke decision features: an ADAPTER over the existing extractor, not a second one.

WHAT THIS IS
    `src/components/shot_features.py` already extracts grouped, unit-carrying, validity-
    tagged geometry and kinematics for a contact event. This module reads that record and
    projects it into the flat, named quantities the rule engine asks for - contact height,
    shuttle speed, trajectory angle, vertical velocity, net distance, landing zone.

WHAT IT IS NOT
    A new feature extractor. It does not open a video, load a model, or recompute anything
    the pipeline already produced. If the existing record does not carry a quantity, this
    module reports it MISSING - it does not derive it from a different signal and present
    the result as a measurement.

THE RULE ABOUT ZERO
    A missing measurement is never 0.0. Every feature is a (value, unit, state) triple and a
    consumer must read the state. Zero is a legitimate speed; absence is not.

SIDE-AGNOSTIC BY CONSTRUCTION
    The restricted features - left/right arm velocity, wrist trajectories, racket_hand,
    handedness, stroke_side - are refused by name. The project measured ~13% mirrored sides
    in its pose corpus, so a rule built on them would encode a known-broken signal.
"""
from __future__ import annotations

import math
import os
import sys
from typing import Any, Dict, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_decision import schema as S                             # noqa: E402

FEATURES_VERSION = "stroke_decision_features/1"

# Refused by name. Reading one would put a known-unreliable signal into a decision.
RESTRICTED = ("left_arm_velocity", "right_arm_velocity", "left_wrist_trajectory",
              "right_wrist_trajectory", "racket_hand", "handedness", "stroke_side")

# The flat names the rule engine consumes.
FEATURE_NAMES = (
    "contact_height_m",
    "contact_confidence",
    "shuttle_speed_post_mps",
    "shuttle_speed_pre_mps",
    "shuttle_vertical_velocity_mps",
    "shuttle_trajectory_angle_deg",
    "shuttle_acceleration_mps2",
    "racket_speed_mps",
    "net_distance_m",
    "player_zone_normalised",
    "landing_zone_normalised",
    "temporal_coverage_ratio",
    "serve_context",
)


def feature(value, unit, state=S.MEASURED, note="", source=None) -> Dict[str, Any]:
    """
    One feature. A non-MEASURED state forces value to None so a consumer cannot read a
    number that is not a measurement even by mistake.
    """
    if state != S.MEASURED:
        value = None
    elif value is not None and not (isinstance(value, (int, float, bool, str))
                                    and (not isinstance(value, float)
                                         or math.isfinite(value))):
        state, value = S.MISSING, None
    return {"value": value, "unit": unit, "state": state, "note": note,
            "source": source}


def _missing(unit, note, source=None):
    return feature(None, unit, S.MISSING, note, source)


def _unavailable(unit, note, source=None):
    return feature(None, unit, S.UNAVAILABLE, note, source)


def _num(node) -> Optional[float]:
    """
    Pull a number out of a shot_features entry, honouring its own state.

    shot_features entries are {value, unit, state, ...}. A bare number is accepted too,
    because some groups carry plain floats. Anything whose own state is not MEASURED
    returns None - the upstream validity decision is respected, never overridden.
    """
    if node is None:
        return None
    if isinstance(node, dict):
        if node.get("state") not in (None, S.MEASURED):
            return None
        node = node.get("value")
    if isinstance(node, bool) or not isinstance(node, (int, float)):
        return None
    return float(node) if math.isfinite(float(node)) else None


def _first(record: Dict[str, Any], groups, *names) -> Tuple[Optional[float], Optional[str]]:
    """First available named quantity across the given groups, with where it came from."""
    for group in groups:
        block = record.get(group) or {}
        if not isinstance(block, dict):
            continue
        for name in names:
            if name in block:
                value = _num(block[name])
                if value is not None:
                    return value, "%s.%s" % (group, name)
    return None, None


class StrokeEvidenceExtractor:
    """
    Projects one shot_features record into the rule engine's flat feature set.

    Stateless and deterministic: the same record always yields the same features, which is
    what makes rule-only replay possible.
    """

    version = FEATURES_VERSION

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config = config or S.rules_config()

    # ------------------------------------------------------------------ entry point
    def extract(self, shot_feature_record: Optional[Dict[str, Any]],
                contact_event: Optional[Dict[str, Any]] = None,
                rally_context: Optional[Dict[str, Any]] = None,
                fps: Optional[float] = None) -> Dict[str, Any]:
        """
        Build the feature set. Never raises: a missing input yields a record whose states
        say so, because a decision engine that throws on absent perception cannot run over
        real video.
        """
        rec = shot_feature_record or {}
        event = contact_event or {}
        out: Dict[str, Any] = {}

        upstream_ok = rec.get("feature_status") in ("AVAILABLE", "PARTIAL")
        if not rec:
            note = "no shot_features record was supplied for this event"
            for name in FEATURE_NAMES:
                out[name] = _missing(None, note)
            return self._finish(out, rec, event, complete=False,
                                reason="NO_FEATURE_RECORD")
        if not upstream_ok:
            note = ("the upstream shot_features record reports feature_status=%r, so its "
                    "values may not be used" % rec.get("feature_status"))
            for name in FEATURE_NAMES:
                out[name] = _unavailable(None, note, "shot_features.feature_status")
            return self._finish(out, rec, event, complete=False,
                                reason="UPSTREAM_FEATURES_UNAVAILABLE")

        geo = ("shuttle_geometry", "racket_geometry", "player_geometry", "court_geometry",
               "motion", "spatial", "temporal")

        # ---- contact
        height, src = _first(rec, ("spatial", "player_geometry", "court_geometry"),
                             "contact_height_m", "contact_height", "shuttle_height_m")
        out["contact_height_m"] = (feature(height, "height_m", S.MEASURED,
                                          "contact height above the court plane", src)
                                   if height is not None else
                                   _missing("height_m",
                                            "no contact height is carried by the upstream "
                                            "record; overhead/low rules cannot fire"))
        conf = _num(event.get("probability")) or _num(event.get("confidence"))
        out["contact_confidence"] = (
            feature(conf, "ratio", S.NOT_VALIDATED,
                    "the contact layer's own confidence. Marked NOT_VALIDATED because the "
                    "contact layer is NOT_VALIDATED in this project; it is used as a gate, "
                    "not as a calibrated number.", "contact_event.probability")
            if conf is not None else
            _missing("ratio", "the contact event carries no confidence"))
        # NOT_VALIDATED must still expose its number for gating, unlike MISSING.
        if conf is not None:
            out["contact_confidence"]["value"] = conf

        # ---- shuttle kinematics
        post, src = _first(rec, geo, "post_contact_speed", "shuttle_speed_post")
        out["shuttle_speed_post_mps"] = (
            feature(post, "speed_mps", S.MEASURED, "shuttle speed after contact", src)
            if post is not None else
            _missing("speed_mps", "post-contact shuttle speed is not measured; smash, "
                                  "drive and net-shot speed rules cannot fire"))
        pre, src = _first(rec, geo, "pre_contact_speed", "shuttle_speed_pre")
        out["shuttle_speed_pre_mps"] = (
            feature(pre, "speed_mps", S.MEASURED, "shuttle speed before contact", src)
            if pre is not None else _missing("speed_mps", "not measured"))
        vv, src = _first(rec, geo, "shuttle_vertical_velocity", "vertical_velocity_post",
                         "vertical_velocity")
        out["shuttle_vertical_velocity_mps"] = (
            feature(vv, "speed_mps", S.MEASURED,
                    "signed; negative is downward travel", src)
            if vv is not None else
            _missing("speed_mps", "vertical velocity is not measured; the sign that "
                                  "separates lifting from attacking strokes is unavailable"))
        ang, src = _first(rec, geo, "shuttle_trajectory_angle", "trajectory_angle_post",
                          "trajectory_angle")
        out["shuttle_trajectory_angle_deg"] = (
            feature(ang, "angle_deg", S.MEASURED,
                    "0 horizontal, negative downward", src)
            if ang is not None else
            _missing("angle_deg", "trajectory angle is not measured; every "
                                  "trajectory-shape rule is unavailable"))
        acc, src = _first(rec, geo, "acceleration_post", "shuttle_acceleration", "accel")
        out["shuttle_acceleration_mps2"] = (
            feature(acc, "accel_mps2", S.MEASURED, "post-contact acceleration", src)
            if acc is not None else _missing("accel_mps2", "not measured"))

        # ---- racket. Side-agnostic only.
        rspeed, src = _first(rec, ("racket_geometry", "motion"),
                             "racket_speed", "racket_velocity", "swing_speed")
        out["racket_speed_mps"] = (
            feature(rspeed, "speed_mps", S.MEASURED, "racket-head speed, side-agnostic", src)
            if rspeed is not None else
            _missing("speed_mps",
                     "racket speed is not measured. The per-arm velocities that do exist "
                     "are RESTRICTED (NOT_RELIABLE_LEFT_RIGHT) and are deliberately not "
                     "substituted."))

        # ---- court
        netd, src = _first(rec, ("court_geometry", "player_geometry", "spatial"),
                           "player_to_net_distance_m", "net_distance_m",
                           "distance_to_net_m")
        out["net_distance_m"] = (
            feature(netd, "distance_m", S.MEASURED, "contact distance to the net", src)
            if netd is not None else
            _missing("distance_m", "net distance is not measured; net-shot and "
                                   "front/rear-court rules cannot fire"))
        zone, src = _first(rec, ("court_geometry", "player_geometry"),
                           "player_court_y_normalised", "player_zone_normalised",
                           "player_court_y")
        out["player_zone_normalised"] = (
            feature(zone, "normalised", S.MEASURED,
                    "0 at the net, 1 at the baseline of the player's own half", src)
            if zone is not None else _missing("normalised", "not measured"))
        land, src = _first(rec, ("shuttle_geometry", "court_geometry"),
                           "estimated_landing_normalised", "landing_zone_normalised",
                           "landing_y_normalised")
        out["landing_zone_normalised"] = (
            feature(land, "normalised", S.MEASURED,
                    "0 at the net, 1 at the opponent baseline", src)
            if land is not None else
            _missing("normalised",
                     "no landing estimate is carried. Estimating one from a partial "
                     "trajectory would be a model, not a measurement, so clear/drop/serve "
                     "destination rules stay unavailable."))

        # ---- temporal
        cov, src = _first(rec, ("temporal", "quality"),
                          "temporal_coverage_ratio", "temporal_observation_coverage")
        out["temporal_coverage_ratio"] = (
            feature(cov, "ratio", S.MEASURED, "fraction of the window observed", src)
            if cov is not None else _missing("ratio", "not measured"))

        # ---- serve context. A serve is the first contact of a rally; without rally
        # evidence this is NOT_ESTABLISHED and no serve class may be scored.
        out["serve_context"] = self._serve_context(rally_context, out)

        complete = self._window_complete(event, rec)
        return self._finish(out, rec, event, complete=complete)

    # ------------------------------------------------------------------ serve context
    def _serve_context(self, rally_context, out) -> Dict[str, Any]:
        cfg = self.config["thresholds"]["serve_context"]
        if not rally_context:
            return feature(None, None, S.MISSING,
                           "no rally context was supplied, so whether this contact opens a "
                           "rally is unknown. Serve classes are not scored.")
        is_open = rally_context.get("is_rally_opening")
        if is_open is None:
            return feature(None, None, S.MISSING,
                           "rally context carries no is_rally_opening flag")
        if not is_open:
            return feature(False, None, S.MEASURED,
                           "not the first contact of a rally, so not a serve")
        height = out["contact_height_m"]
        if height["state"] != S.MEASURED:
            return feature(None, None, S.AMBIGUOUS,
                           "this contact opens a rally, but contact height is not measured, "
                           "so the below-waist service condition cannot be checked")
        below_waist = height["value"] <= cfg["max_contact_height_m"]["value"]
        return feature(bool(below_waist), None, S.MEASURED,
                       "rally-opening contact with height %.2f m against the %.2f m "
                       "below-waist proxy" % (height["value"],
                                              cfg["max_contact_height_m"]["value"]))

    # ------------------------------------------------------------------ window
    def _window_complete(self, event, rec) -> bool:
        """
        31 frames, all present. Never inferred from a coverage ratio alone - a ratio of 1.0
        on a 20-frame window is still not 31 frames.
        """
        start = event.get("window_start")
        end = event.get("window_end")
        if start is None or end is None:
            frames = event.get("window_frames")
            return frames == 31
        return (end - start) == 30

    # ------------------------------------------------------------------ finish
    def _finish(self, out, rec, event, complete=True, reason=None) -> Dict[str, Any]:
        measured = [n for n in FEATURE_NAMES if out[n]["state"] == S.MEASURED]
        quality = round(len(measured) / float(len(FEATURE_NAMES)), 6)
        states = {n: out[n]["state"] for n in FEATURE_NAMES}
        reasons = [reason] if reason else []
        if not complete:
            reasons.append("TEMPORAL_WINDOW_INCOMPLETE")
        return {
            "features_version": FEATURES_VERSION,
            "event_id": (event or {}).get("event_id") or rec.get("event_id"),
            "features": out,
            "evidence_states": states,
            "feature_quality": quality,
            "measured_count": len(measured),
            "feature_count": len(FEATURE_NAMES),
            "temporal_window_complete": bool(complete),
            "restricted_features_refused": list(RESTRICTED),
            "upstream_feature_status": rec.get("feature_status"),
            "reasons": reasons,
            "no_missing_value_became_zero": (
                "every feature whose state is not MEASURED carries value=None. Absence is "
                "never represented as 0.0."),
        }


def value_of(features: Dict[str, Any], name: str) -> Optional[float]:
    """
    A feature's number, or None when it is not usable.

    NOT_VALIDATED is readable because contact_confidence is used as a gate; every other
    non-MEASURED state returns None.
    """
    node = (features.get("features") or {}).get(name)
    if not node:
        return None
    if node["state"] == S.MEASURED:
        return node["value"]
    if node["state"] == S.NOT_VALIDATED:
        return node.get("value")
    return None
