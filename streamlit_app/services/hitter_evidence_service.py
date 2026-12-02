"""
Hitter evidence on the real contact/stroke result (defect O1).

WHERE THIS RUNS
    `views/contact_stroke._result` is the one accessor every page and service uses to reach
    the contact/stroke result. It calls `apply()` here on the result the (hash-pinned)
    contact service returned, before the rallies are published as the canonical set. So the
    states below are on every contact every consumer sees. The pinned service and the pinned
    decoder are not edited; this reads what they already publish.

WHAT IT ADDS TO EVERY CONTACT (and to the matching stroke event, match event and rally step)
    hitter_state        CONFIRMED       the court-position cue and the sequence decoder agree
                        INFERRED        only the sequence decoder answered, nothing suggests a
                                        contact was missed before it, and its confidence is
                                        above the threshold. An inference, not an observation.
                        UNCERTAIN       the two cues disagree, the decoder's confidence is
                                        low, or (doubles) the hitter's slot identity is in
                                        doubt at that frame. Both candidates are kept.
                        HITTER_UNKNOWN  no side was published, the frame number is invalid,
                                        or the only cue is the sequence prior after a
                                        probable missed contact
    hitter_player_id    the player reference, ONLY for CONFIRMED and INFERRED; otherwise None
    hitter_candidates   the sides in play
    hitter_basis / hitter_reason
    decoder_player_id   what the decoder answered, unchanged, for audit

WHAT IT DOES NOT DO
    It does not change `player_id` (the decoder's answer, which older consumers still read),
    it never gives a contact the previous hitter, it never names a hitter for an inferred
    (missed) contact, and it never upgrades a state. Whether `player_id` should be blanked for
    UNCERTAIN and HITTER_UNKNOWN contacts is an owner decision recorded in
    reports/HITTER_ATTRIBUTION_PIPELINE_INTEGRATION.md.

EVIDENCE
    Synthetic rallies only (evaluation/attribution). No accuracy on real play is claimed.
"""
from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional, Sequence

from src.contact import side_evidence as SE

SERVICE_VERSION = "hitter_evidence_service/1"
CONFIRMED, INFERRED, UNCERTAIN, HITTER_UNKNOWN = "CONFIRMED", "INFERRED", "UNCERTAIN", \
    "HITTER_UNKNOWN"
STATES = (CONFIRMED, INFERRED, UNCERTAIN, HITTER_UNKNOWN)
NAMES_A_HITTER = (CONFIRMED, INFERRED)

REASON_INVALID_FRAME = "INVALID_FRAME_NUMBER"
REASON_SLOT_UNCERTAIN = "DOUBLES_SLOT_IDENTITY_UNCERTAIN"
REASON_NO_TRACK = "NO_PLAYER_TRACK_AT_CONTACT"
EVIDENCE_LABEL = "SYNTHETIC_ONLY"

STATE_TEXT = {
    CONFIRMED: "Confirmed: position and sequence agree",
    INFERRED: "Inferred from the rally sequence",
    UNCERTAIN: "Uncertain: the evidence disagrees",
    HITTER_UNKNOWN: "Unknown",
}


def _state(row: Dict[str, Any]) -> str:
    if row["hitter_state"] == SE.HITTER_ATTRIBUTED:
        return CONFIRMED if row["basis"] == SE.BASIS_AGREEMENT else INFERRED
    if row["reason"] in (SE.REASON_DISAGREE, SE.REASON_LOW_CONFIDENCE):
        return UNCERTAIN
    return HITTER_UNKNOWN


def _valid_frame(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def classify(contacts: Sequence[Dict[str, Any]], fps: Optional[float] = None,
             slot_uncertain_at=None) -> Dict[str, Any]:
    """
    One patch per contact, keyed by its position in `contacts`, plus the inferred gaps.

    `slot_uncertain_at(frame, player_ref)` may be supplied for doubles: when it returns a
    reason, a CONFIRMED or INFERRED hitter becomes UNCERTAIN (the side may be right; which
    partner it was is not known).
    """
    usable = [(i, c) for i, c in enumerate(contacts) if _valid_frame(c.get("frame"))]
    outcome = SE.attribute([c for _i, c in usable], fps=fps or 30.0)
    by_frame: Dict[int, Dict[str, Any]] = {}
    for row in outcome["contacts"]:
        by_frame.setdefault(row["frame"], row)
    patches: Dict[int, Dict[str, Any]] = {}
    for index, contact in enumerate(contacts):
        decoder = contact.get("positional_player_ref", contact.get("player_id"))
        if not _valid_frame(contact.get("frame")):
            patches[index] = {"hitter_state": HITTER_UNKNOWN, "hitter_player_id": None,
                              "hitter_candidates": [], "hitter_basis": None,
                              "hitter_reason": REASON_INVALID_FRAME,
                              "decoder_player_id": decoder,
                              "missed_contact_before": False}
            continue
        row = by_frame[contact["frame"]]
        state, reason = _state(row), row["reason"]
        if state in NAMES_A_HITTER and contact.get("player_id") in (None, ""):
            # e.g. the identity layer found no track at the contact: there is nobody to name
            state, reason = HITTER_UNKNOWN, REASON_NO_TRACK
        if state in NAMES_A_HITTER and slot_uncertain_at is not None:
            doubt = slot_uncertain_at(contact["frame"], contact.get("player_id"))
            if doubt:
                state, reason = UNCERTAIN, REASON_SLOT_UNCERTAIN
        patches[index] = {
            "hitter_state": state,
            "hitter_player_id": contact.get("player_id") if state in NAMES_A_HITTER else None,
            "hitter_candidates": row["candidates"],
            "hitter_basis": row["basis"] if state in NAMES_A_HITTER else None,
            "hitter_reason": reason,
            "decoder_player_id": decoder,
            "missed_contact_before": row["probable_missed_contact_before"]}
    counts = {state: 0 for state in STATES}
    for patch in patches.values():
        counts[patch["hitter_state"]] += 1
    return {"patches": patches, "inferred_gaps": outcome["inferred_gaps"], "counts": counts}


def apply(result: Optional[Dict[str, Any]], slot_uncertain_at=None) -> Optional[Dict[str, Any]]:
    """
    A COPY of the contact/stroke result with the hitter evidence on every contact. A result
    with no contact events comes back unchanged apart from a NOT_EVALUATED block. Idempotent.
    """
    if not isinstance(result, dict):
        return result
    if (result.get("hitter_attribution") or {}).get("service_version") == SERVICE_VERSION:
        return result
    contacts = (result.get("contact") or {}).get("events") or []
    out = copy.deepcopy(result)
    if not contacts:
        out["hitter_attribution"] = {
            "service_version": SERVICE_VERSION, "available": False, "state": "NOT_EVALUATED",
            "message": "No contact was detected, so there is no hitter to attribute.",
            "counts": {state: 0 for state in STATES}, "inferred_gaps": [],
            "evidence_label": EVIDENCE_LABEL}
        return out
    outcome = classify(out["contact"]["events"], out.get("fps"), slot_uncertain_at)
    by_frame: Dict[Any, Dict[str, Any]] = {}
    for index, row in enumerate(out["contact"]["events"]):
        row.update(outcome["patches"][index])
        if _valid_frame(row.get("frame")):
            by_frame.setdefault(row["frame"], outcome["patches"][index])
    for row in (out.get("stroke") or {}).get("events") or []:
        patch = by_frame.get(row.get("frame"))
        if patch:
            row.update(patch)
    for row in out.get("events") or []:
        patch = by_frame.get(row.get("frame_id"))
        if patch:
            row.update(patch)
    for rally in (out.get("rally") or {}).get("rallies") or []:
        for step in rally.get("sequence") or []:
            patch = by_frame.get(step.get("frame"))
            if patch:
                step["hitter_state"] = patch["hitter_state"]
                step["hitter_reason"] = patch["hitter_reason"]
                # an identity layer may already have written the persistent player here; it
                # is kept only when this layer commits to a hitter
                if patch["hitter_state"] not in NAMES_A_HITTER:
                    step["hitter_player_id"] = None
                elif step.get("hitter_player_id") is None:
                    step["hitter_player_id"] = patch["hitter_player_id"]
    # owner decision 2 (round 005 patch P03): where no hitter is committed the legacy
    # player_id is blanked; the decoder's answer stays in decoder_player_id for audit
    for rows in ((out.get("contact") or {}).get("events") or [],
                 (out.get("stroke") or {}).get("events") or [], out.get("events") or []):
        for row in rows:
            if row.get("hitter_state") in (UNCERTAIN, HITTER_UNKNOWN):
                row["player_id"] = None
    for rally in (out.get("rally") or {}).get("rallies") or []:
        for step in rally.get("sequence") or []:
            if step.get("hitter_state") in (UNCERTAIN, HITTER_UNKNOWN):
                step["player_id"] = None
    counts = outcome["counts"]
    total = sum(counts.values())
    out["hitter_attribution"] = {
        "service_version": SERVICE_VERSION, "evidence_version": SE.VERSION,
        "available": True, "state": "EVALUATED", "contacts": total, "counts": counts,
        "named": counts[CONFIRMED] + counts[INFERRED],
        "not_named": counts[UNCERTAIN] + counts[HITTER_UNKNOWN],
        "inferred_gaps": outcome["inferred_gaps"],
        "inferred_missed_contacts": len(outcome["inferred_gaps"]),
        "evidence_label": EVIDENCE_LABEL,
        "player_id_field": "blank where no hitter is committed (owner decision 2); the "
                           "decoder's answer is in decoder_player_id.",
        "note": ("A hitter is named only where the evidence supports it. Validated on "
                 "synthetic rallies only; accuracy on real play has not been measured.")}
    return out


def summary_sentence(result: Optional[Dict[str, Any]]) -> Optional[str]:
    """One deterministic sentence for a page or the coach, or None when not evaluated."""
    block = (result or {}).get("hitter_attribution") or {}
    if not block.get("available"):
        return None
    counts, total = block["counts"], block["contacts"]
    parts = ["%d of %d detected contact%s %s a hitter the evidence supports (%d confirmed by "
             "position and sequence, %d inferred from the sequence alone)"
             % (block["named"], total, "" if total == 1 else "s",
                "has" if block["named"] == 1 else "have",
                counts[CONFIRMED], counts[INFERRED])]
    if block["not_named"]:
        parts.append("%d %s not attributed (%d uncertain, %d unknown)"
                     % (block["not_named"], "is" if block["not_named"] == 1 else "are",
                        counts[UNCERTAIN], counts[HITTER_UNKNOWN]))
    if block["inferred_missed_contacts"]:
        parts.append("%d contact%s probably missed between detected ones and %s no hitter"
                     % (block["inferred_missed_contacts"],
                        " was" if block["inferred_missed_contacts"] == 1 else "s were",
                        "has" if block["inferred_missed_contacts"] == 1 else "have"))
    return "; ".join(parts) + "."


def rows_for_table(result: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """What the Contact & Stroke page lists: one row per contact, hitter shown only if named."""
    rows = []
    for event in ((result or {}).get("contact") or {}).get("events") or []:
        state = event.get("hitter_state")
        if state is None:
            continue
        rows.append({"Time": event.get("clock"), "Frame": event.get("frame"),
                     "Hitter": event.get("hitter_player_id") if state in NAMES_A_HITTER
                     else "Not attributed",
                     "Evidence": STATE_TEXT[state],
                     "Why": event.get("hitter_reason") or event.get("hitter_basis") or "",
                     "Candidates": ", ".join(event.get("hitter_candidates") or []) or "none"})
    return rows
