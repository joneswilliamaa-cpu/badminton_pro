"""
Doubles identity certainty on the real slot assignment (defect O2).

WHERE THIS RUNS
    The slot assigner's output for an analysis is stored in the analysis view as
    `doubles_slots.segments`: for each of the four slots, which raw tracker id held it over
    which frames. This service replays those segments, frame by frame, together with the same
    frames' player records (box, court position, detector confidence) through
    `src/doubles_slots/certainty.SlotCertainty`. It therefore judges the assignment the
    tracker and assigner ACTUALLY produced for this video. The assigner, its runner and the
    slot service hold the owner's uncommitted changes and are not edited.

WHAT IT REPORTS, PER CANONICAL PLAYER (D1..D4)
    raw_track_ids        every tracker id that held the slot, in order (never rewritten)
    canonical_player_id  D1..D4, the assigner's key (never reassigned here)
    slot, team, court_side
    identity_state       CERTAIN, or UNCERTAIN from the first frame the partners could have
                         been confused
    confirmed_history    the frame span before that, which stays attributed
    uncertain_from_frame, reasons, occlusion events

WHAT IT NEVER DOES
    It never swaps two canonical identities, never creates a player, and never declares a
    pair recovered from position or motion (those are what failed). A pair becomes CERTAIN
    again only through `confirmations`: independent evidence a person supplies. No
    re-identification model is used, downloaded or trained.

EVIDENCE
    Synthetic scenes only (evaluation/doubles). A flag is a statement of doubt, not a
    detected swap: about a third of clean crossings are flagged.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from src.doubles_slots import certainty as CERT

SERVICE_VERSION = "doubles_identity_evidence_service/1"
CERTAIN, UNCERTAIN = CERT.CERTAIN, CERT.UNCERTAIN
NOT_APPLICABLE, NOT_EVALUATED = "NOT_APPLICABLE", "NOT_EVALUATED"
TEAM = {"near": "NEAR_TEAM", "near2": "NEAR_TEAM", "far": "FAR_TEAM", "far2": "FAR_TEAM"}
SIDE = {"near": "near", "near2": "near", "far": "far", "far2": "far"}
EVIDENCE_LABEL = "SYNTHETIC_ONLY"


def _block(analysis: Optional[dict]) -> Optional[dict]:
    block = (analysis or {}).get("doubles_slots")
    return block if isinstance(block, dict) else None


def _unavailable(state: str, message: str) -> Dict[str, Any]:
    return {"service_version": SERVICE_VERSION, "available": False, "state": state,
            "message": message, "players": {}, "events": [], "evidence_label": EVIDENCE_LABEL}


def _holders(segments: Dict[str, list]) -> Dict[str, List[tuple]]:
    out = {}
    for slot, runs in (segments or {}).items():
        out[slot] = sorted((int(r["start_frame"]), int(r["end_frame"]), str(r["tid"]))
                           for r in runs or [] if r.get("start_frame") is not None
                           and r.get("end_frame") is not None)
    return out


def _players(frame: dict) -> List[Dict[str, Any]]:
    """The frame's player records in the shape the certainty layer reads."""
    out = []
    for player in frame.get("players") or []:
        if not isinstance(player, dict) or not player.get("bbox"):
            continue
        tid = player.get("local_track_id", player.get("raw_track_id", player.get("track_id")))
        if tid is None:
            continue
        out.append({"local_track_id": str(tid), "bbox": player["bbox"],
                    "court_position": player.get("court_position"),
                    "confidence": player.get("confidence")})
    return out


def evaluate(analysis: Optional[dict], frames: Optional[Sequence[dict]],
             confirmations: Optional[Sequence[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """
    Replay the stored slot assignment through the certainty layer.

    `confirmations`: [{"frame": int, "player": "D1" | slot name, "evidence": "..."}], the only
    way a pair becomes CERTAIN again.
    """
    block = _block(analysis)
    if block is None or block.get("mode") != "doubles":
        return _unavailable(NOT_APPLICABLE, "This analysis is not a doubles slot view.")
    segments, keys = block.get("segments") or {}, block.get("player_keys") or {}
    if not segments or not frames:
        return _unavailable(NOT_EVALUATED, "The slot assignment or the frame records are not "
                                           "available, so identity certainty was not assessed.")
    holders = _holders(segments)
    slot_of = {str(key): slot for slot, key in keys.items()}
    pending = sorted(((int(c["frame"]), slot_of.get(str(c["player"]), str(c["player"])),
                       str(c.get("evidence") or "")) for c in confirmations or []),
                     key=lambda c: c[0])
    layer = CERT.SlotCertainty()
    cursor = {slot: 0 for slot in holders}
    history: Dict[str, List[Dict[str, Any]]] = {slot: [] for slot in layer.state}
    open_span: Dict[str, Optional[int]] = {slot: None for slot in layer.state}
    first_frame: Dict[str, Optional[int]] = {slot: None for slot in layer.state}
    last_frame = None
    observed = 0
    for frame in frames:
        index = frame.get("frame_index") if isinstance(frame, dict) else None
        if not isinstance(index, int):
            continue
        assigned = {}
        for slot, runs in holders.items():
            i = cursor[slot]
            while i < len(runs) and runs[i][1] < index:
                i += 1
            cursor[slot] = i
            if i < len(runs) and runs[i][0] <= index <= runs[i][1]:
                assigned[slot] = (runs[i][2], "REPLAYED")
        before = dict(layer.state)
        while pending and pending[0][0] <= index:
            at, slot, evidence = pending.pop(0)
            if slot in layer.state:
                layer.confirm(at, slot, evidence)
        layer.observe(index, assigned, _players(frame))
        observed += 1
        last_frame = index
        for slot in layer.state:
            if slot in assigned and first_frame[slot] is None:
                first_frame[slot] = index
            if before[slot] == CERTAIN and layer.state[slot] == UNCERTAIN:
                open_span[slot] = index
            if before[slot] == UNCERTAIN and layer.state[slot] == CERTAIN \
                    and open_span[slot] is not None:
                history[slot].append({"start_frame": open_span[slot], "end_frame": index - 1})
                open_span[slot] = None
    players: Dict[str, Dict[str, Any]] = {}
    for slot in layer.state:
        key = keys.get(slot)
        if key is None:
            continue
        spans = list(history[slot])
        if open_span[slot] is not None:
            spans.append({"start_frame": open_span[slot], "end_frame": last_frame})
        first_doubt = spans[0]["start_frame"] if spans else None
        start = first_frame[slot]
        confirmed = None
        if start is not None:
            end = last_frame if first_doubt is None else first_doubt - 1
            confirmed = {"start_frame": start, "end_frame": end} if end >= start else None
        players[str(key)] = {
            "canonical_player_id": str(key), "slot": slot, "team_id": TEAM.get(slot),
            "court_side": SIDE.get(slot),
            "label": (block.get("labels") or {}).get(slot),
            "raw_track_ids": [r[2] for r in holders.get(slot, [])],
            "identity_state": layer.state[slot],
            "identity_confidence": None,
            "identity_confidence_note": "no calibrated identity confidence exists; the state "
                                        "is CERTAIN or UNCERTAIN",
            "occlusion_status": layer.reason[slot],
            "uncertain_from_frame": first_doubt,
            "uncertain_spans": spans,
            "confirmed_history": confirmed,
            "reasons": sorted({e["reason"] for e in layer.events if slot in e["slots"]
                               and not e["reason"].startswith("CONFIRMED_BY:")}),
        }
    uncertain = [k for k, p in players.items() if p["identity_state"] == UNCERTAIN]
    return {
        "service_version": SERVICE_VERSION, "available": True, "state": "EVALUATED",
        "frames_observed": observed, "players": players, "events": list(layer.events),
        "uncertain_players": uncertain,
        "any_uncertain": bool(uncertain),
        "recovery_rule": "A pair marked uncertain stays uncertain until independent evidence "
                         "(a person's confirmation) is supplied. Position and motion are "
                         "refused as evidence.",
        "canonical_ids_reassigned": False,
        "evidence_label": EVIDENCE_LABEL,
        "note": ("A flag means the two partners could have been confused from that frame, "
                 "not that they were. Validated on synthetic scenes only."),
        "message": ""}


def uncertain_at(evaluation: Optional[Dict[str, Any]], frame, player_ref) -> Optional[str]:
    """
    Is this specific player's identity in doubt at this frame? Returns the reason, or None.
    A reference that does not name one of the four players (for example a court half) is
    never downgraded here: it does not claim to be a person.
    """
    if not evaluation or not evaluation.get("available") or not isinstance(frame, int):
        return None
    for key, player in evaluation["players"].items():
        if str(player_ref) not in (key, str(player.get("label")), player.get("slot")):
            continue
        for span in player["uncertain_spans"]:
            if span["start_frame"] <= frame <= (span["end_frame"] if span["end_frame"]
                                                is not None else frame):
                return (player["reasons"] or [UNCERTAIN])[0]
    return None


def checker(analysis: Optional[dict], frames: Optional[Sequence[dict]]):
    """A `slot_uncertain_at(frame, player_ref)` for the hitter evidence layer, or None."""
    evaluation = evaluate(analysis, frames)
    if not evaluation["available"]:
        return None, evaluation
    return (lambda frame, ref: uncertain_at(evaluation, frame, ref)), evaluation


def rows_for_table(evaluation: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    rows = []
    for key, player in sorted(((evaluation or {}).get("players") or {}).items()):
        confirmed = player["confirmed_history"]
        rows.append({
            "Player": "%s (%s)" % (player.get("label") or key, key),
            "Team": player["team_id"], "Slot": player["slot"],
            "Tracker ids": ", ".join(player["raw_track_ids"]) or "none",
            "Identity": ("Certain" if player["identity_state"] == CERTAIN
                         else "Uncertain from frame %s" % player["uncertain_from_frame"]),
            "Confirmed span": ("frames %d to %d" % (confirmed["start_frame"],
                                                    confirmed["end_frame"])
                               if confirmed else "none"),
            "Why": ", ".join(player["reasons"]) or ""})
    return rows
