"""
What the coach panel shows for the side-first attribution and landing layers. A READ of one result:
no threshold, no model, no arithmetic on a measurement, and nothing here decides anything.

    evidence(result) -> {"present": False} when the layers were not requested for this result, so the
    page is exactly what it was. Otherwise the rights answer, the court state, one row per contact and
    one per landing, each with its confidence or the reasons it has none.

THE STROKE COLUMN
    On SINGLES it is the served classifier's. On a doubles frame that classifier reads the partner
    standing further back, whoever hit, so its label is never shown there: the column reads the
    `hitter_stroke` layer (the attributed track's own window) or Unknown with the reason. No model is
    approved for that layer today, so on doubles it reads Unknown with MODEL_UNAVAILABLE. Each
    doubles row also carries that layer's status, the model version that produced it (or says no
    model did) and the identity layer's stable player id for the hitter, or null.

THE RULE-BASED STROKE (`rule_strokes`)
    The `hitter_stroke_rules` layer's records, in rows of their own, never merged into the stroke
    column above, so the TCN and the rules can be compared. Each row says `classifier_mode`
    RULE_BASED, the rule that fired or why none did, the evidence bands it read, and its score,
    which is evidence strength and not a probability. The taxonomy status travels with each row.

THE COURT (`court`, `court_shots`)
    Each camera shot's court as the layers used it, from the result's own plan: its status, why it
    has none, how many court-valid frames were candidates, how many were accepted and why the others
    were rejected, the support share and the quality flags. `contact_court_policy` is the court the
    CONTACT DETECTOR used, read from the result (no recorded policy: the legacy first-valid court,
    which no flag changed). The two are shown side by side, never merged.

THE EVALUATION SCOPE (`scope`)
    When the result was made in an evaluation scope (streamlit_app/services/
    contact_evaluation_scope.py), its record: the label, each feature's decision and reasons
    (court consensus included), the rights use asked, and production's state. Otherwise None.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

SCHEMA = "trajectory_evidence_panel/1"
UNKNOWN = "Unknown"
R_STROKE_FORMAT = "STROKE_NOT_SHOWN_OUTSIDE_SINGLES"
LAYERS = ("side_first_attribution", "landing_estimate", "hitter_stroke_rules")
VIEWER_NOTE = ("The pose, trail and mini-court overlay reads this same result, and decodes a frame "
               "only for a video the rights records clear.")
NO_STROKE_META = {"stroke_status": None, "stroke_model_version": None,
                  "hitter_stable_player_id": None}
SHOT_FIELDS = ("shot_id", "first_frame", "last_frame", "status", "reasons", "valid_flagged",
               "accepted", "rejected", "support_share", "quality_flags")


def _shots(plan: Dict[str, Any]) -> List[Dict[str, Any]]:
    """One row per camera shot of the plan the layers used, copied, never recomputed."""
    return [{k: s.get(k) for k in SHOT_FIELDS} for s in plan.get("shots") or []
            if isinstance(s, dict)]


def _hitter(rec: Dict[str, Any]) -> Optional[str]:
    if rec.get("attribution") != "TRACK":
        return None
    player = rec.get("persistent_player_id")
    return str(player) if player else "Track %s" % rec.get("track_id")


def _stroke_by_frame(result: Dict[str, Any]) -> Dict[int, Dict[str, Any]]:
    out = {}
    for row in (result.get("events") or []):
        frame = row.get("frame_id")
        if isinstance(frame, int):
            out[frame] = row
    return out


def _hitter_stroke(frame: Any, block: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The attributed track's own stroke, or Unknown with the reason it has none."""
    if not isinstance(block, dict) or block.get("state") != "OK":
        return {"stroke": UNKNOWN, "stroke_confidence": None, "stroke_reason": R_STROKE_FORMAT}
    for rec in block.get("records") or []:
        if rec.get("frame") == frame:
            named = rec.get("status") == "CLASSIFIED"
            why = list(rec.get("reasons") or []) or [rec.get("status")]
            return {"stroke": rec.get("stroke") if named else UNKNOWN,
                    "stroke_confidence": rec.get("confidence"),
                    "stroke_reason": None if named else ", ".join(str(w) for w in why),
                    "stroke_status": rec.get("status"),
                    "stroke_model_version": rec.get("model_version"),
                    "hitter_stable_player_id": rec.get("hitter_stable_player_id")}
    return {"stroke": UNKNOWN, "stroke_confidence": None, "stroke_reason": "NO_STROKE_RECORD"}


def _stroke(row: Optional[Dict[str, Any]], singles: bool) -> Dict[str, Any]:
    if not singles:
        return {"stroke": UNKNOWN, "stroke_confidence": None, "stroke_reason": R_STROKE_FORMAT}
    if row is None:
        return {"stroke": UNKNOWN, "stroke_confidence": None, "stroke_reason": "NO_STROKE_RECORD"}
    named = bool(row.get("stroke_label"))
    return {"stroke": (row.get("stroke") or UNKNOWN) if named else UNKNOWN,
            "stroke_confidence": row.get("stroke_confidence") if named else None,
            "stroke_reason": (row.get("classification") or {}).get("reason_short")}


def _contact_rows(block: Dict[str, Any], result: Dict[str, Any]) -> List[Dict[str, Any]]:
    singles = (result.get("discipline") or {}).get("state") == "SINGLES"
    strokes = _stroke_by_frame(result)
    rows = []
    for rec in block.get("records") or []:
        court = rec.get("court") or {}
        stroke = (_stroke(strokes.get(rec.get("frame")), singles) if singles else
                  _hitter_stroke(rec.get("frame"), result.get("hitter_stroke")))
        rows.append({"event_id": rec.get("event_id"), "frame": rec.get("frame"),
                     "hitter": _hitter(rec) or UNKNOWN,
                     "side": rec.get("side"), "hitter_confidence": rec.get("confidence"),
                     "hitter_reasons": list(rec.get("reasons") or []),
                     "court_validated": bool(court.get("available")),
                     "court_orientation": court.get("orientation"),
                     "court_placement": (court.get("placement") or {}).get("status"),
                     "evidence": list(rec.get("evidence_used") or []),
                     **NO_STROKE_META, **stroke})
    return rows


def _rule_rows(block: Dict[str, Any]) -> List[Dict[str, Any]]:
    """One row per contact of the rule layer: what it named, by which rule, on what evidence."""
    rows = []
    for rec in block.get("records") or []:
        named = rec.get("status") == "CLASSIFIED"
        track = rec.get("hitter_track_id")
        rows.append({"event_id": rec.get("event_id"), "frame": rec.get("frame"),
                     "hitter": "Track %s" % track if isinstance(track, int) else UNKNOWN,
                     "hitter_stable_player_id": rec.get("hitter_stable_player_id"),
                     "hitter_attribution_status": rec.get("hitter_attribution_status"),
                     "stroke": rec.get("stroke") if named else UNKNOWN,
                     "rule_confidence": rec.get("confidence") if named else None,
                     "confidence_meaning": rec.get("confidence_meaning"),
                     "rule_id": rec.get("rule_id") if named else None,
                     "evidence_summary": rec.get("evidence_summary"),
                     "abstention_reason": None if named else rec.get("abstention_reason"),
                     "reasons": list(rec.get("reasons") or []),
                     "classifier_mode": rec.get("classifier_mode"),
                     "classifier_version": rec.get("classifier_version"),
                     "is_trained_model": rec.get("is_trained_model"),
                     "taxonomy_status": rec.get("taxonomy_status"),
                     "status": rec.get("status")})
    return rows


def _landing_rows(block: Dict[str, Any]) -> List[Dict[str, Any]]:
    rows = []
    for rec in block.get("records") or []:
        if rec.get("status") == "NOT_APPLICABLE":
            continue                     # a mid-rally flight ends at the next hit: nothing to show
        call = rec.get("line_call") or {}
        rows.append({"frame": rec.get("contact_frame"), "status": rec.get("status"),
                     "court_xy_m": rec.get("court_xy_m"), "uncertainty_m": rec.get("uncertainty_m"),
                     "line_call": call.get("call"), "reasons": list(rec.get("reasons") or []),
                     "evidence": (rec.get("evidence") or {}).get("basis"),
                     "observed_points": (rec.get("evidence") or {}).get("observed_points_used")})
    return rows


def evidence(result: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The panel's content. Every state of a layer is reported, a failed one included."""
    result = result or {}
    described = result.get("trajectory_layers")
    if not isinstance(described, dict):
        return {"schema": SCHEMA, "present": False}
    plan = described.get("court_plan") or {}
    out: Dict[str, Any] = {
        "schema": SCHEMA, "present": True, "viewer_note": VIEWER_NOTE,
        "rights": described.get("rights"),
        "model_status": ((result.get("hitter_stroke") or {}).get("model_status") or {}).get("status"),
        "frame_geometry": (described.get("frame_geometry") or {}).get("status"),
        "court": {"shots_with_court": plan.get("shots_with_court"),
                  "shots_without_court": plan.get("shots_without_court")},
        "court_shots": _shots(plan), "court_plan_version": plan.get("plan_version"),
        "contact_court_policy": (result.get("contact_flags") or {}).get("court_policy_effective"),
        "scope": described.get("scope") if isinstance(described.get("scope"), dict) else None,
        "layers": {}, "contacts": [], "landings": [], "rule_strokes": [], "rule_layer": None}
    for key in LAYERS:
        block = result.get(key)
        if isinstance(block, dict):
            out["layers"][key] = {"state": block.get("state"),
                                  "reasons": list(block.get("reasons") or []),
                                  "message": block.get("message")}
    att = result.get("side_first_attribution")
    if isinstance(att, dict) and att.get("state") == "OK":
        out["contacts"] = _contact_rows(att, result)
    land = result.get("landing_estimate")
    if isinstance(land, dict) and land.get("state") == "OK":
        out["landings"] = _landing_rows(land)
    rules = result.get("hitter_stroke_rules")
    if isinstance(rules, dict) and rules.get("state") == "OK":
        out["rule_strokes"] = _rule_rows(rules)
        out["rule_layer"] = {"classifier_mode": rules.get("classifier_mode"),
                             "classifier_version": rules.get("classifier_version"),
                             "is_trained_model": rules.get("is_trained_model"),
                             "taxonomy_status": (rules.get("taxonomy") or {}).get("status"),
                             "classes_without_rule": list((rules.get("taxonomy") or {})
                                                          .get("classes_without_rule") or []),
                             "settings_status": rules.get("settings_status"),
                             "summary": rules.get("summary")}
    return out
