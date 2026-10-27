"""
Contact -> persistent player, through the SAME court that found the contact (`contact_identity_
alignment/1`). A new bridge BESIDE streamlit_app/services/contact_identity_service.py, which is not
changed and stays the default.

The legacy bridge matches every contact to a track through ONE court per video - the first
valid-flagged homography (contact_stroke_service.court_frame_for). When the contacts were found
with per-shot courts, that is a second court, and the matched player can be someone else. This
bridge asks the alignment provider (court_alignment.CourtProvider) for the court AT THE CONTACT'S
FRAME and uses the legacy bridge's own lookup (`track_at_contact`) through it. The identity
resolution itself (who a track is) is read, never changed.

    no identity resolution         -> nothing is re-keyed; the result says NO_IDENTITY_RESOLUTION
    no aligned court at the frame  -> the contact keeps no persistent player:
                                      identity_state "ALIGNMENT_ABSTAINED:<reason>"
    an aligned court               -> the legacy five-field contract, plus the court's fingerprint
Disabled by default; reached only through contact_analysis_router when alignment is enabled AND
the court policy is shot_consensus.
"""
from __future__ import annotations

import copy
from typing import Any, Dict, Optional, Sequence

BRIDGE_VERSION = "contact_identity_alignment/1"


def apply(result: Optional[Dict[str, Any]], frames: Sequence[dict], analysis: Optional[dict],
          provider) -> Optional[Dict[str, Any]]:
    """A COPY of the result, contacts re-keyed through their own shot's aligned court."""
    from streamlit_app.services import contact_identity_service as CID
    from streamlit_app.services import player_identity_service as PIDS
    if not isinstance(result, dict):
        return result
    out = copy.deepcopy(result)
    res = PIDS.resolution(analysis)
    contacts = (out.get("contact") or {}).get("events") or []
    summary = {"bridge_version": BRIDGE_VERSION, "court_source": "court_alignment/1",
               "contacts": len(contacts)}
    if res is None:
        out["identity_alignment"] = {**summary, "status": "NO_IDENTITY_RESOLUTION",
                                     "re_keyed": 0}
        return out
    if not contacts:
        out["identity_alignment"] = {**summary, "status": "NO_CONTACTS", "re_keyed": 0}
        return out
    from src.contact import detect as CDET
    frames = [f for f in (frames or []) if isinstance(f, dict)]
    poses, shuttle, _valid = CDET.perception_to_evidence(frames)
    labels = {pid: res.label(pid) for pid in res.players}
    by_frame: Dict[int, Dict[str, Any]] = {}
    attributed = abstained = 0
    for row in contacts:
        court, info = provider.court_at(row.get("frame"))
        if court is None:
            abstained += 1
            patch = {"positional_player_ref": row.get("player_id"), "player_id": None,
                     "persistent_player_id": None, "track_id": None, "track_segment_id": None,
                     "player_identity_confidence": None,
                     "identity_state": "ALIGNMENT_ABSTAINED:" + ",".join(info["reasons"]),
                     "court_alignment": {"shot_id": info["shot_id"], "fingerprint": None}}
        else:
            track = CID.track_at_contact(row, court, poses, shuttle)
            ev = res.event_contract(track, row["frame"]) if track is not None else {
                "player_id": None, "player_identity_confidence": None,
                "identity_state": "NO_TRACK_AT_CONTACT", "track_segment_id": None}
            pid = ev["player_id"]
            attributed += pid is not None
            patch = {"positional_player_ref": row.get("player_id"),
                     "player_id": labels.get(pid, pid) if pid else None,
                     "persistent_player_id": pid, "track_id": track,
                     "track_segment_id": ev.get("track_segment_id"),
                     "player_identity_confidence": ev["player_identity_confidence"],
                     "identity_state": ev["identity_state"],
                     "court_alignment": {"shot_id": info["shot_id"],
                                         "fingerprint": info["fingerprint"]}}
        row.update(patch)
        by_frame[row["frame"]] = patch
    for row in (out.get("stroke") or {}).get("events") or []:
        if row.get("frame") in by_frame:
            row.update(by_frame[row["frame"]])
    for row in out.get("events") or []:
        if row.get("frame_id") in by_frame:
            row.update(by_frame[row["frame_id"]])
    for rally in (out.get("rally") or {}).get("rallies") or []:
        for step in rally.get("sequence") or []:
            patch = by_frame.get(step.get("frame"))
            if patch:
                step["player_id"] = patch["player_id"]
                step["hitter_player_id"] = patch["persistent_player_id"]
                step["hitter_track_id"] = patch["track_id"]
                step["hitter_track_segment_id"] = patch["track_segment_id"]
                step["player_identity_confidence"] = patch["player_identity_confidence"]
                step["identity_state"] = patch["identity_state"]
    out["identity_alignment"] = {**summary, "status": "APPLIED", "re_keyed": len(contacts),
                                 "attributed_to_a_participant": attributed,
                                 "abstained_no_aligned_court": abstained,
                                 "validated": False}
    return out
