"""
Evidence-aware hitter-side attribution, including the case where a contact was missed.

THE DEFECT THIS ADDRESSES (O1)
    The side decoder (`association.py`) leans on alternation: consecutive contacts in a rally
    are on opposite sides. That is right about badminton and wrong about a detector that
    misses contacts. After one missed contact the alternation phase is inverted, and on
    synthetic rallies side accuracy fell from 0.95 (after a detected contact) to 0.61 (after
    a missed one), below the 0.87 of the court-position cue used alone.

WHAT THIS MODULE DOES
    It does not re-decode and does not edit the decoder (that file is hash-pinned). It reads
    what the decoder already publishes for each detected contact:

        side             the decoder's answer (sequence prior + per-contact cues)
        side_geometric   the court-position cue on its own, or None
        player_confidence the decoder's posterior for its answer (not calibrated)

    and classifies each contact:

        HITTER_ATTRIBUTED   the two cues agree, or only the sequence cue exists and nothing
                            suggests a contact was missed before it
        HITTER_UNKNOWN      the cues disagree, or the only cue is the sequence prior and a
                            contact was probably missed upstream, or confidence is too low

    A contact is never given the previous hitter by default, and an UNKNOWN keeps both
    candidates so a reader can see what was in doubt.

    It also reports each probable missed contact as an INFERRED gap between two observed
    contacts. An inferred contact has no hitter: nothing observed it.

THE MISSED-CONTACT TEST IS TAKEN FROM THE DECODER'S OWN MEASURED TABLE
    `association.TRANSITION_P_SAME` shows same-side pairs becoming likely again at gaps of 55
    frames and more (at 30 fps), which its authors read as "a contact in between was missed".
    The same edge is used here, scaled by frame rate. It is declared from that table, not
    tuned on any benchmark in this repository.

STATUS
    Opt-in and not wired: the service that would call it is hash-pinned. Evaluated on
    synthetic rallies only (evaluation/attribution). No real-contact accuracy is claimed.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

VERSION = "side_evidence/1"

HITTER_ATTRIBUTED, HITTER_UNKNOWN = "HITTER_ATTRIBUTED", "HITTER_UNKNOWN"
CONTACT_OBSERVED, CONTACT_INFERRED = "OBSERVED", "INFERRED"

BASIS_AGREEMENT = "position_cue_and_sequence_agree"
BASIS_SEQUENCE_ONLY = "sequence_only_no_position_cue"
REASON_DISAGREE = "POSITION_CUE_AND_SEQUENCE_DISAGREE"
REASON_SEQUENCE_AFTER_MISS = "ONLY_SEQUENCE_CUE_AFTER_PROBABLE_MISSED_CONTACT"
REASON_LOW_CONFIDENCE = "CONFIDENCE_BELOW_THRESHOLD"
REASON_NO_SIDE = "NO_SIDE_PUBLISHED"

# From association.TRANSITION_LOWER_EDGES: the last bucket, where a missed contact becomes the
# likely explanation, starts at 55 frames measured at 30 fps.
MISSED_CONTACT_GAP_SECONDS = 55.0 / 30.0
# association.RALLY_GAP_SECONDS: a silence this long starts a new rally, not a missed contact.
RALLY_GAP_SECONDS = 6.0
DEFAULT_MIN_CONFIDENCE = 0.60


def _norm(side) -> Optional[str]:
    return str(side).lower() if side not in (None, "") else None


def attribute(events: Sequence[Dict[str, Any]], fps: float = 30.0,
              min_confidence: float = DEFAULT_MIN_CONFIDENCE,
              missed_gap_seconds: float = MISSED_CONTACT_GAP_SECONDS,
              rally_gap_seconds: float = RALLY_GAP_SECONDS) -> Dict[str, Any]:
    """
    Classify every detected contact. Does not modify `events`.

    Returns {"contacts": [...], "inferred_gaps": [...], "summary": {...}}.
    """
    fps = float(fps) if fps else 30.0
    ordered = sorted((e for e in events if e.get("frame") is not None),
                     key=lambda e: int(e["frame"]))
    contacts: List[Dict[str, Any]] = []
    inferred: List[Dict[str, Any]] = []
    previous_frame: Optional[int] = None
    doubt_upstream = False          # a probable miss since the last agreed contact
    for event in ordered:
        frame = int(event["frame"])
        gap_seconds = None if previous_frame is None else (frame - previous_frame) / fps
        new_rally = gap_seconds is None or gap_seconds > rally_gap_seconds
        if new_rally:
            doubt_upstream = False
        probable_miss = (not new_rally) and gap_seconds >= missed_gap_seconds
        if probable_miss:
            doubt_upstream = True
            inferred.append({
                "contact_state": CONTACT_INFERRED, "between_frames": [previous_frame, frame],
                "gap_seconds": round(gap_seconds, 3), "hitter_state": HITTER_UNKNOWN,
                "hitter_side": None,
                "note": "a contact was probably missed in this gap; nothing observed it, so "
                        "it has no hitter"})
        sequence, position = _norm(event.get("side")), _norm(event.get("side_geometric"))
        confidence = event.get("player_confidence")
        candidates = sorted({s for s in (sequence, position) if s})
        row = {"frame": frame, "contact_state": CONTACT_OBSERVED,
               "sequence_side": sequence, "position_side": position,
               "confidence": confidence, "confidence_calibrated": False,
               "probable_missed_contact_before": bool(probable_miss),
               "missed_contact_upstream": bool(doubt_upstream),
               "candidates": candidates, "hitter_side": None,
               "hitter_state": HITTER_UNKNOWN, "basis": None, "reason": None}
        if sequence is None and position is None:
            row["reason"] = REASON_NO_SIDE
        elif sequence is not None and position is not None and sequence != position:
            row["reason"] = REASON_DISAGREE
        elif sequence is not None and position is not None:
            row.update(hitter_side=sequence, hitter_state=HITTER_ATTRIBUTED,
                       basis=BASIS_AGREEMENT)
            doubt_upstream = False          # two cues agree: the phase is re-anchored here
        elif position is None:
            if doubt_upstream:
                row["reason"] = REASON_SEQUENCE_AFTER_MISS
            elif confidence is not None and float(confidence) < min_confidence:
                row["reason"] = REASON_LOW_CONFIDENCE
            else:
                row.update(hitter_side=sequence, hitter_state=HITTER_ATTRIBUTED,
                           basis=BASIS_SEQUENCE_ONLY)
        else:                               # a position cue with no sequence answer
            row["reason"] = REASON_NO_SIDE
        contacts.append(row)
        previous_frame = frame
    attributed = [c for c in contacts if c["hitter_state"] == HITTER_ATTRIBUTED]
    reasons: Dict[str, int] = {}
    for c in contacts:
        if c["reason"]:
            reasons[c["reason"]] = reasons.get(c["reason"], 0) + 1
    return {"version": VERSION, "contacts": contacts, "inferred_gaps": inferred,
            "summary": {"observed_contacts": len(contacts), "attributed": len(attributed),
                        "unknown": len(contacts) - len(attributed),
                        "inferred_missed_contacts": len(inferred),
                        "unknown_reasons": reasons,
                        "coverage": (len(attributed) / len(contacts)) if contacts else None}}
