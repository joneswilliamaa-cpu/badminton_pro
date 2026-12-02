"""
The coach's structured view of one analysis, built from the canonical records.

WHY
    Coach services each used to reach for their own source: a rally reader here, a bundle
    cell there, a sentence already formatted for a page somewhere else. This builds ONE
    context from the records the pages themselves read, and every number in it says where it
    came from. Free-form dashboard text is never a source of a number.

EVERY NUMERICAL VALUE CARRIES
    value, unit, availability, source_field, provenance, confidence (None where the layer
    publishes none; never invented), and reliability where the quantity is experimental.

PLAYERS
    A player is a canonical id (S1, S2 in singles; D1..D4 in doubles). A display name is a
    label on that record. `resolve_player` maps what a person typed ("Player 1", "player 01",
    a custom name, or the stored court-half reference "PLAYER_01") to the canonical record,
    or says why it cannot. Formatting never creates a player, and a court half in doubles
    never names one.

This module computes nothing new and changes no stored record.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from streamlit_app.services import movement_reliability as MR
from streamlit_app.services import player_naming as PN

CONTEXT_VERSION = "coach_canonical_context/1"
AVAILABLE, UNAVAILABLE, UNCERTAIN, NOT_EVALUATED = "AVAILABLE", "UNAVAILABLE", "UNCERTAIN", \
    "NOT_EVALUATED"
RESOLVED, AMBIGUOUS, UNRESOLVED = "RESOLVED", "AMBIGUOUS", "UNRESOLVED"

# The assigner's fixed key for each slot (src/doubles_slots). Used only when the analysis
# does not carry its own slot table.
DEFAULT_SLOT_OF = {"S1": "near", "S2": "far", "D1": "near", "D2": "near2", "D3": "far",
                   "D4": "far2"}
HALF_OF_SLOT = {"near": "near", "near2": "near", "far": "far", "far2": "far"}
METRIC_UNITS = {"meters": "m", "meters_per_second": "m/s", "seconds": "s"}


def _slot_table(analysis: Optional[dict]) -> Dict[str, str]:
    keys = ((analysis or {}).get("doubles_slots") or {}).get("player_keys") or {}
    table = {str(key): slot for slot, key in keys.items()}
    return table or dict(DEFAULT_SLOT_OF)


def _discipline(analysis: Optional[dict], players: Sequence[str]) -> str:
    mode = str((analysis or {}).get("match_mode") or
               ((analysis or {}).get("doubles_slots") or {}).get("mode") or "").lower()
    if mode in ("singles", "doubles"):
        return mode
    return "doubles" if len(players) > 2 else "singles" if len(players) == 2 else "unknown"


def _metric(card_key: str, cell: Optional[dict]) -> Dict[str, Any]:
    cell = cell if isinstance(cell, dict) else {}
    measured = cell.get("value") is not None and cell.get("evidence_status") == "MEASURED"
    out = {"metric": card_key, "value": cell.get("value") if measured else None,
           "unit": METRIC_UNITS.get(cell.get("unit"), cell.get("unit")),
           "availability": AVAILABLE if measured else UNAVAILABLE,
           "evidence_status": cell.get("evidence_status") or "NOT_MEASURED",
           "source_field": cell.get("metric_name") or "cells.%s" % card_key,
           "provenance": {"component": cell.get("source_component"),
                          "evidence_id": cell.get("evidence_id"),
                          "validated": bool((cell.get("provenance") or {}).get("validated"))},
           "confidence": None,
           "reliability": MR.status_for(card_key)}
    if MR.is_experimental(card_key):
        out["reliability_note"] = MR.SHORT_NOTE
        out["established_fact"] = False
    return out


def players_of(ctx: Dict[str, Any]) -> List[Dict[str, Any]]:
    analysis = ctx.get("analysis")
    slots = _slot_table(analysis)
    labels = ctx.get("labels") or {}
    details = ctx.get("player_labels") or {}
    out = []
    for bundle in ctx.get("bundles") or []:
        name = bundle.get("name") or {}
        key = str(name.get("track_id") or name.get("player_id") or "")
        if not key:
            continue
        slot = slots.get(key)
        detail = details.get(key) or {}
        default = name.get("display") or key
        display = labels.get(key) or default
        out.append({
            "canonical_player_id": key,
            "display_name": display,
            "display_name_is_custom": detail.get("source") not in (None, "DEFAULT")
            and display != default,
            "default_label": default,
            "slot": slot, "court_half": HALF_OF_SLOT.get(slot),
            "team_id": ("%s_TEAM" % HALF_OF_SLOT[slot].upper()) if slot in HALF_OF_SLOT
            else None,
            "raw_track_ids": [str(t) for t in name.get("track_ids") or []],
            "identity_status": name.get("identity_status"),
            "names_a_person": bool(detail.get("names_a_person")),
            "metrics": {key_: _metric(key_, cell)
                        for key_, cell in sorted((bundle.get("cells") or {}).items())}})
    return out


def resolve_player(context: Dict[str, Any], reference: Any) -> Dict[str, Any]:
    """
    The canonical player a typed or stored reference denotes.

    Order: an exact custom display name; then the reference's own identifier space. Two
    players matching the same text is AMBIGUOUS, never a pick.
    """
    text = " ".join(str(reference if reference is not None else "").split())
    players = context.get("players") or []
    out = {"reference": text, "status": UNRESOLVED, "canonical_player_id": None,
           "matched_on": None, "reason": None}
    if not text:
        out["reason"] = "no reference was given"
        return out

    def settle(matches, how):
        ids = sorted({p["canonical_player_id"] for p in matches})
        if len(ids) == 1:
            out.update(status=RESOLVED, canonical_player_id=ids[0], matched_on=how)
        elif len(ids) > 1:
            out.update(status=AMBIGUOUS, matched_on=how, candidates=ids,
                       reason="more than one player matches %r" % text)
        return bool(ids)

    lowered = text.lower()
    if settle([p for p in players if p["canonical_player_id"].lower() == lowered],
              "canonical id"):
        return out
    custom = [p for p in players if p["display_name_is_custom"]
              and str(p["display_name"]).strip().lower() == lowered]
    ref = PN.parse(text)
    if ref.space == PN.SLOT:
        by_label = [p for p in players
                    if PN.same_player(p["default_label"], text)]
        clash = {p["canonical_player_id"] for p in custom} - \
            {p["canonical_player_id"] for p in by_label}
        if custom and clash:
            out.update(status=AMBIGUOUS, matched_on="display name and slot label",
                       candidates=sorted({p["canonical_player_id"] for p in custom + by_label}),
                       reason="%r is one player's custom name and another player's default "
                              "label" % text)
            return out
        if settle(by_label, "slot label"):
            return out
    if settle(custom, "custom display name"):
        return out
    if ref.space == PN.COURT_HALF:
        half = PN.HALF_OF.get(ref.number)
        in_half = [p for p in players if p["court_half"] == half]
        if context.get("discipline") == "singles" and len(in_half) == 1:
            out.update(status=RESOLVED, canonical_player_id=in_half[0]["canonical_player_id"],
                       matched_on="court half (singles: one player per half)")
            return out
        out["reason"] = ("%s is a court half. In doubles a half holds two players, so it "
                         "does not name one." % ref.canonical_label
                         if context.get("discipline") == "doubles"
                         else "%s is a court half and no single player is known to hold it."
                         % ref.canonical_label)
        if len(in_half) > 1:
            out.update(status=AMBIGUOUS, candidates=sorted(p["canonical_player_id"]
                                                           for p in in_half),
                       matched_on="court half")
        return out
    out["reason"] = "no player in this analysis is called %r" % text
    return out


def _events(result: Optional[dict], context: Dict[str, Any]) -> Dict[str, Any]:
    block = (result or {}).get("contact") or {}
    contacts = []
    for row in block.get("events") or []:
        state = row.get("hitter_state") or NOT_EVALUATED
        hitter = None
        if state in ("CONFIRMED", "INFERRED") and row.get("hitter_player_id"):
            resolved = resolve_player(context, row["hitter_player_id"])
            hitter = resolved["canonical_player_id"]
        contacts.append({"event_id": "contact_f%s" % row.get("frame"), "frame": row.get("frame"),
                         "timestamp_seconds": row.get("timestamp_seconds"),
                         "hitter_state": state, "hitter_canonical_player_id": hitter,
                         "hitter_reference": row.get("hitter_player_id")
                         if state in ("CONFIRMED", "INFERRED") else None,
                         "detection_confidence": row.get("confidence"),
                         "confidence_calibrated": False,
                         "source_field": "contact.events[].", "provenance": "contact detector"})
    strokes = []
    for row in ((result or {}).get("stroke") or {}).get("events") or []:
        classification = row.get("classification") or {}
        strokes.append({"event_id": "contact_f%s" % row.get("frame"), "frame": row.get("frame"),
                        "label": row.get("stroke_label"),
                        "label_accepted": bool(classification.get("accepted")),
                        "confidence": row.get("stroke_confidence",
                                              classification.get("confidence")),
                        "confidence_calibrated": False,
                        "availability": AVAILABLE if classification.get("accepted")
                        else UNAVAILABLE,
                        "hitter_state": row.get("hitter_state") or NOT_EVALUATED,
                        "source_field": "stroke.events[]", "provenance": "stroke classifier",
                        "validated": False})
    return {"contact_events": contacts, "stroke_events": strokes,
            "contact_availability": AVAILABLE if block.get("available") else UNAVAILABLE,
            "hitter_attribution": (result or {}).get("hitter_attribution")}


def _court(frames: Optional[Sequence[dict]]) -> Dict[str, Any]:
    total = valid = 0
    for frame in frames or []:
        if not isinstance(frame, dict):
            continue
        total += 1
        valid += bool((frame.get("court") or {}).get("valid"))
    if not total:
        return {"availability": UNAVAILABLE, "frames": 0, "valid_frames": None,
                "valid_share": None, "unit": "fraction of frames", "source_field": "frames[].court.valid"}
    return {"availability": AVAILABLE if valid else UNAVAILABLE, "frames": total,
            "valid_frames": valid, "valid_share": round(valid / total, 4),
            "unit": "fraction of frames", "source_field": "frames[].court.valid",
            "provenance": "court keypoint fit per frame", "confidence": None}


def _scoreboard(analysis: Optional[dict]) -> Dict[str, Any]:
    session_id = (analysis or {}).get("session_id")
    document = None
    if session_id:
        try:
            from src.scoreboard import store as SB
            document = SB.load(str(session_id))
        except Exception:                                                 # noqa: BLE001
            document = None
    return {"availability": AVAILABLE if document else UNAVAILABLE,
            "source_field": "outputs/scoreboard/<analysis id>/scoreboard.json",
            "provenance": "scoreboard OCR on an owner-calibrated region",
            "validated": False,
            "coach_reads_values": False,
            "note": "The coach does not state scores; readings are on the Points page."}


def build(ctx: Dict[str, Any], result: Optional[dict] = None) -> Dict[str, Any]:
    """
    The canonical context for the loaded analysis. `result` is the contact/stroke result from
    `views/contact_stroke.result_for(ctx)`; without it, events are NOT_EVALUATED and rallies
    come from whatever set is published for these frames.
    """
    from streamlit_app.services import canonical_rally_service as CRS
    from streamlit_app.services import doubles_identity_evidence_service as DIE
    analysis = ctx.get("analysis") or {}
    frames = ctx.get("frames") or []
    players = players_of(ctx)
    context: Dict[str, Any] = {
        "context_version": CONTEXT_VERSION,
        "analysis_id": analysis.get("session_id"),
        "match_id": (frames[0].get("video_id") if frames and isinstance(frames[0], dict)
                     else None) or analysis.get("session_id"),
        "discipline": _discipline(analysis, [p["canonical_player_id"] for p in players]),
        "players": players,
        "teams": sorted({p["team_id"] for p in players if p["team_id"]}),
    }
    canonical = CRS.for_frames(frames)
    context["rallies"] = {
        "availability": canonical["status"], "total": canonical.get("total"),
        "unit": "rallies", "source_field": "canonical_rally_service.for_frames",
        "provenance": canonical.get("source"), "schema_version": CRS.SCHEMA_VERSION,
        "confidence": None,
        "records": [{k: record.get(k) for k in CRS.RECORD_FIELDS}
                    for record in canonical["rallies"]]}
    context.update(_events(result, context))
    context["movement"] = dict(MR.describe(), source_field="players[].metrics")
    context["court_calibration"] = _court(frames)
    context["scoreboard"] = _scoreboard(analysis)
    certainty = DIE.evaluate(analysis, frames)
    context["doubles_identity"] = {
        "availability": AVAILABLE if certainty["available"] else certainty["state"],
        "uncertain_players": certainty.get("uncertain_players") or [],
        "source_field": "doubles_identity_evidence_service.evaluate"}
    from streamlit_app.services import identity_warning_service as IWS
    swaps = IWS.warnings(analysis, frames)
    slots = IWS.canonical_slots(analysis)
    context["doubles_identity"].update({
        "suspected_swaps": swaps.get("warnings") or [],
        "unresolved_swaps": swaps.get("unresolved") or 0,
        "identity_changed": False,
        "canonical_slot_state": slots["state"], "canonical_slot_count": slots["count"],
        "canonical_slot_expected": slots["expected"]})
    context["source_references"] = {
        "analysis": "outputs/analysis/%s.json" % analysis.get("session_id"),
        "frames": "outputs/analysis/%s.jsonl" % analysis.get("session_id"),
        "rallies": "canonical_rally_service (published by views/contact_stroke._result)",
        "events": "contact_stroke_service result + hitter_evidence_service",
        "metrics": "player_performance_service bundles"}
    return context


def numeric_claims(context: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Every number the context offers, flat, each with unit, availability and source."""
    claims = []
    for player in context.get("players") or []:
        for name, metric in player["metrics"].items():
            if metric["value"] is not None:
                claims.append({"what": "%s.%s" % (player["canonical_player_id"], name),
                               "value": metric["value"], "unit": metric["unit"],
                               "availability": metric["availability"],
                               "source_field": metric["source_field"],
                               "provenance": metric["provenance"],
                               "established_fact": metric.get("established_fact", True)})
    rallies = context.get("rallies") or {}
    if rallies.get("total") is not None:
        claims.append({"what": "rallies.total", "value": rallies["total"], "unit": "rallies",
                       "availability": rallies["availability"],
                       "source_field": rallies["source_field"],
                       "provenance": rallies["provenance"], "established_fact": True})
    court = context.get("court_calibration") or {}
    if court.get("valid_share") is not None:
        claims.append({"what": "court.valid_share", "value": court["valid_share"],
                       "unit": court["unit"], "availability": court["availability"],
                       "source_field": court["source_field"],
                       "provenance": court.get("provenance"), "established_fact": True})
    return claims
