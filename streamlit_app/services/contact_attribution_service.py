"""
Canonical contact records and per-player statistics split by hitter evidence
(BADMINTON-PRODUCTION-READINESS-004, workstream C).

`hitter_evidence_service` (round 003) puts a state on every contact. Until now the per-player
figures in the reports, the pages and the Coach still counted every contact under the side
decoder's `player_id`, so an UNCERTAIN contact was counted for a player exactly like a confirmed
one. This module is the one place those figures are split.

THE RULES (one definition, used by every consumer)
    CONFIRMED       counted in the player's confirmed figures
    INFERRED        counted for the player, but in a separate column, never added to confirmed
    UNCERTAIN       kept as an event, counted for NO player ("not attributed")
    HITTER_UNKNOWN  kept as an event, counted for no player
    (no state)      the hitter layer did not run on this result: NOT_EVALUATED, nothing split

THE LEGACY FIELD
    Owner decision 2 (round 006, patch P03): `player_id` is blank for UNCERTAIN and
    HITTER_UNKNOWN contacts; the side decoder's answer stays in `decoder_player_id` and is
    copied into `legacy_player_id` with that meaning stated. It is never used for an
    attributed figure here. The authoritative player
    of a contact is `player_id` of the canonical record, which is None unless the state is
    CONFIRMED or INFERRED.

CONFIDENCE
    No calibrated attribution confidence exists, so `attribution_confidence` is None and
    `attribution_confidence_calibrated` is False. No number is invented.

ACCURACY
    Synthetic evidence only. Real-world accuracy: NOT_EVALUATED_NO_ELIGIBLE_DATA.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Sequence

SERVICE_VERSION = "contact_attribution_service/1"
SCHEMA_VERSION = "canonical_contact/1"
CONFIRMED, INFERRED, UNCERTAIN, HITTER_UNKNOWN = ("CONFIRMED", "INFERRED", "UNCERTAIN",
                                                  "HITTER_UNKNOWN")
NOT_EVALUATED = "NOT_EVALUATED"
STATES = (CONFIRMED, INFERRED, UNCERTAIN, HITTER_UNKNOWN)
COUNTED_FOR_PLAYER = (CONFIRMED, INFERRED)
REAL_WORLD_ACCURACY = "NOT_EVALUATED_NO_ELIGIBLE_DATA"
LEGACY_MEANING = ("the side decoder's answer, kept unchanged for older consumers; it is not "
                  "hitter attribution")
NOT_ATTRIBUTED_TEXT = ("Contacts whose hitter is uncertain or unknown are kept as events and "
                       "counted for no player.")


def state_of(row: Dict[str, Any]) -> str:
    state = row.get("hitter_state")
    return state if state in STATES else NOT_EVALUATED


def _events(result: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [r for r in ((result or {}).get("events") or []) if isinstance(r, dict)]


def _contacts(result: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [r for r in (((result or {}).get("contact") or {}).get("events") or [])
            if isinstance(r, dict)]


def _named_stroke(row: Dict[str, Any]) -> Optional[str]:
    """A stroke name only where the classifier accepted one; 'Unknown' is not a stroke."""
    if not row.get("stroke_label"):
        return None
    name = row.get("stroke")
    return name if name and name != "Unknown" else None


def evaluated(result: Optional[Dict[str, Any]]) -> bool:
    rows = _events(result) or _contacts(result)
    return bool(rows) and all(state_of(r) != NOT_EVALUATED for r in rows)


# ------------------------------------------------------------------ canonical contact records
def canonical_contacts(result: Optional[Dict[str, Any]],
                       analysis_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    One record per detected contact, in frame order, in the `canonical_contact/1` schema.
    Built from the contact events (the detector's own list); the match event with the same
    frame supplies the rally and the stroke.
    """
    by_frame = {}
    for row in _events(result):
        by_frame.setdefault(row.get("frame_id"), row)
    prefix = str(analysis_id or "analysis")
    out = []
    for contact in sorted(_contacts(result), key=lambda r: (r.get("frame") is None,
                                                            r.get("frame") or 0)):
        frame = contact.get("frame")
        event = by_frame.get(frame) or {}
        state = state_of(contact)
        committed = state in COUNTED_FOR_PLAYER
        out.append({
            "schema_version": SCHEMA_VERSION,
            "contact_id": "%s:c%s" % (prefix, "%07d" % frame if isinstance(frame, int)
                                      else "invalid-%s" % contact.get("index")),
            "frame": frame if isinstance(frame, int) else None,
            "timestamp_seconds": contact.get("timestamp_seconds"),
            "clock": contact.get("clock"),
            "rally_id": event.get("rally_id"),
            "player_id": contact.get("hitter_player_id") if committed else None,
            "attribution_status": state,
            "attribution_evidence": {
                "basis": contact.get("hitter_basis"),
                "candidates": contact.get("hitter_candidates"),
                "probable_missed_contact_before": contact.get("missed_contact_before"),
                "side_geometric": contact.get("side_geometric"),
                "side_decoded": contact.get("side")},
            "attribution_confidence": None,
            "attribution_confidence_calibrated": False,
            "source_method": ("court-position cue and sequence decoder agree" if state == CONFIRMED
                              else "sequence decoder only" if state == INFERRED
                              else "no hitter committed" if state in (UNCERTAIN, HITTER_UNKNOWN)
                              else "hitter evidence not evaluated"),
            "uncertainty_reason": None if state == CONFIRMED else contact.get("hitter_reason"),
            # the decoder's answer: since owner decision 2 (round 006) `player_id` is blank
            # for UNCERTAIN / HITTER_UNKNOWN and the answer lives in decoder_player_id
            "legacy_player_id": contact.get("decoder_player_id", contact.get("player_id")),
            "legacy_player_id_meaning": LEGACY_MEANING,
            "stroke": _named_stroke(event),
            "stroke_status": event.get("stroke_status"),
            "contact_confidence": contact.get("confidence"),
        })
    return out


# ------------------------------------------------------------------ per-player split
def player_split(result: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Per-player contact and stroke counts, CONFIRMED and INFERRED kept apart, UNCERTAIN and
    HITTER_UNKNOWN counted for nobody. Reads the match events (one per contact).
    """
    rows = _events(result)
    base = {"service_version": SERVICE_VERSION, "real_world_accuracy": REAL_WORLD_ACCURACY,
            "rule": NOT_ATTRIBUTED_TEXT}
    if not rows:
        return dict(base, available=False, state=NOT_EVALUATED, players=[],
                    not_attributed={}, counts={s: 0 for s in STATES},
                    message="No contact was detected, so nothing can be attributed.")
    if not evaluated(result):
        return dict(base, available=False, state=NOT_EVALUATED, players=[],
                    not_attributed={}, counts={s: 0 for s in STATES},
                    message=("Hitter evidence was not evaluated on this result, so no "
                             "per-player figure is attributed."))
    players: Dict[str, Dict[str, Any]] = {}
    not_attributed = {UNCERTAIN: {"contacts": 0, "by_stroke": {}},
                      HITTER_UNKNOWN: {"contacts": 0, "by_stroke": {}}}
    counts = {s: 0 for s in STATES}
    for row in rows:
        state = state_of(row)
        counts[state] += 1
        stroke = _named_stroke(row)
        if state in COUNTED_FOR_PLAYER and row.get("hitter_player_id"):
            slot = players.setdefault(row["hitter_player_id"], {
                "player_id": row["hitter_player_id"],
                CONFIRMED: {"contacts": 0, "by_stroke": {}},
                INFERRED: {"contacts": 0, "by_stroke": {}}})[state]
        else:
            if state in COUNTED_FOR_PLAYER:          # a committed state with no player: unknown
                state = HITTER_UNKNOWN
            slot = not_attributed[state]
        slot["contacts"] += 1
        if stroke:
            slot["by_stroke"][stroke] = slot["by_stroke"].get(stroke, 0) + 1
    return dict(base, available=True, state="EVALUATED",
                players=[players[k] for k in sorted(players)],
                not_attributed=not_attributed, counts=counts,
                attributed=counts[CONFIRMED] + counts[INFERRED],
                unattributed=counts[UNCERTAIN] + counts[HITTER_UNKNOWN], message=None)


def rows_for_table(split: Dict[str, Any],
                   label: Callable[[str], str] = str) -> List[Dict[str, Any]]:
    """One row per player plus one per not-attributed state, for a page or a report table."""
    out = []
    for p in split.get("players") or []:
        out.append({"Player": label(p["player_id"]),
                    "Confirmed contacts": p[CONFIRMED]["contacts"],
                    "Confirmed strokes": _strokes(p[CONFIRMED]["by_stroke"]),
                    "Inferred contacts": p[INFERRED]["contacts"],
                    "Inferred strokes": _strokes(p[INFERRED]["by_stroke"])})
    for state, text in ((UNCERTAIN, "Not attributed: hitter uncertain"),
                        (HITTER_UNKNOWN, "Not attributed: hitter unknown")):
        block = (split.get("not_attributed") or {}).get(state) or {}
        if block.get("contacts"):
            out.append({"Player": text, "Confirmed contacts": None, "Confirmed strokes": "",
                        "Inferred contacts": None, "Inferred strokes": "",
                        "Not attributed contacts": block["contacts"],
                        "Not attributed strokes": _strokes(block["by_stroke"])})
    return out


def _strokes(by_stroke: Dict[str, int]) -> str:
    return ", ".join("%s %d" % (k, v) for k, v in sorted(by_stroke.items())) or "none named"


def summary_sentences(split: Dict[str, Any],
                      label: Callable[[str], str] = str) -> List[str]:
    """Plain sentences; every number is a count from `split`."""
    if not split.get("available"):
        return [split.get("message") or "Hitter evidence is not available."]
    out = []
    for p in split.get("players") or []:
        c, i = p[CONFIRMED]["contacts"], p[INFERRED]["contacts"]
        out.append("%s: %d contact%s with a confirmed hitter and %d inferred."
                   % (label(p["player_id"]), c, "" if c == 1 else "s", i))
    u = (split["not_attributed"].get(UNCERTAIN) or {}).get("contacts", 0)
    k = (split["not_attributed"].get(HITTER_UNKNOWN) or {}).get("contacts", 0)
    if u or k:
        out.append("%d contact%s with an uncertain hitter and %d with an unknown hitter are "
                   "counted for no player." % (u, "" if u == 1 else "s", k))
    return out


def report_section(result: Optional[Dict[str, Any]],
                   analysis_id: Optional[str] = None) -> Dict[str, Any]:
    """The report's hitter-attribution section: split, canonical records, and their limits."""
    split = player_split(result)
    return {"provenance": "HITTER EVIDENCE — court-position cue and sequence decoder; "
                          "validated on synthetic rallies only",
            "schema_version": SCHEMA_VERSION, "available": split["available"],
            "state": split["state"], "message": split.get("message"),
            "counts": split["counts"], "players": split["players"],
            "not_attributed": split["not_attributed"], "rule": NOT_ATTRIBUTED_TEXT,
            "legacy_player_id": LEGACY_MEANING,
            "attribution_confidence_calibrated": False,
            "real_world_accuracy": REAL_WORLD_ACCURACY,
            "contacts": canonical_contacts(result, analysis_id) if split["available"] else []}
