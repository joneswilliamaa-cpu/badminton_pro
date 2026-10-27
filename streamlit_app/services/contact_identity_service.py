"""
Persistent-player attribution for the Contact & Stroke result.

WHY A SEPARATE PASS
    `contact_stroke_service.py` is part of the frozen stroke model's pipeline fingerprint
    (`src/stroke_multimodal/fingerprint.py::CODE["contact_local_court"]`), so it must stay
    byte-identical. Its contacts name a positional reference (PLAYER_01 = far half,
    PLAYER_02 = near half). This module runs AFTER it, on a copy of its result, and re-keys
    every contact-derived row by the persistent player the identity layer resolved.

HOW A CONTACT FINDS ITS TRACK
    Exactly the way the contact association picked its pose row: with alternation (the
    default, `association_method` "chain_*") the row is `sides_by_rank(...)[side]`; with the
    geometric fallback it is `associate_player(...)["player_index"]`. The row carries the
    `local_track_id`; the identity resolution maps (track, frame) -> player. No association
    is re-decided here.

WHAT A ROW BECOMES
    player_id                 "Player N" when the tracklet is a confirmed participant,
                              else None (unattributed - never moved to whoever is on that half)
    persistent_player_id      "P7" / None
    track_id                  the tracker id at the contact
    player_identity_confidence, identity_state
    positional_player_ref     the original PLAYER_01 / PLAYER_02, kept visible
Rally sequence rows additionally gain `hitter_player_id` / `hitter_track_id`.
"""
from __future__ import annotations

import copy
from typing import Any, Dict, Optional, Sequence

SERVICE_VERSION = "contact_identity_service/1"


def track_at_contact(row: Dict[str, Any], court, poses: Dict[int, list],
                     shuttle: Dict[int, dict]) -> Optional[int]:
    from src.contact import association as CA
    from src.contact import detect as CDET
    frame, side = row.get("frame"), row.get("side")
    if not isinstance(frame, int) or court is None:
        return None
    method = str(row.get("association_method") or "")
    p = None
    if method.startswith("chain") and side:
        p = CA.sides_by_rank(court, poses, frame).get(side)
    elif method.startswith("geometric"):
        a = CDET.associate_player(frame, court, poses, shuttle)
        idx = a.get("player_index")
        rows = poses.get(frame) or []
        p = rows[idx] if isinstance(idx, int) and 0 <= idx < len(rows) else None
    if not isinstance(p, dict):
        return None
    tid = p.get("local_track_id")
    return int(tid) if isinstance(tid, int) else None


def apply(result: Optional[Dict[str, Any]], frames: Sequence[dict],
          analysis: Optional[dict]) -> Optional[Dict[str, Any]]:
    """A COPY of the contact/stroke result keyed by persistent players (unchanged without a
    resolution, so analyses made before the identity layer keep the half references)."""
    from streamlit_app.services import player_identity_service as PIDS
    res = PIDS.resolution(analysis)
    if res is None or not isinstance(result, dict):
        return result
    contacts = (result.get("contact") or {}).get("events") or []
    if not contacts:
        return result
    from src.contact import detect as CDET
    from streamlit_app.services import contact_stroke_service as CSS
    out = copy.deepcopy(result)
    frames = [f for f in (frames or []) if isinstance(f, dict)]
    poses, shuttle, _valid = CDET.perception_to_evidence(frames)
    court = CSS.court_frame_for(out.get("video_id"), frames)
    labels = {pid: res.label(pid) for pid in res.players}
    by_frame: Dict[int, Dict[str, Any]] = {}
    attributed = 0
    for row in out["contact"]["events"]:
        track = track_at_contact(row, court, poses, shuttle)
        ev = res.event_contract(track, row["frame"]) if track is not None else {
            "player_id": None, "player_identity_confidence": None,
            "identity_state": "NO_TRACK_AT_CONTACT", "track_segment_id": None}
        pid = ev["player_id"]
        attributed += pid is not None
        # The five-field downstream contract. `track_segment_id` matters here because a
        # contact belongs to a SEGMENT of a track, not to the whole trajectory: two contacts
        # on one tracker id can belong to two different people.
        patch = {"positional_player_ref": row.get("player_id"),
                 "player_id": labels.get(pid, pid) if pid else None,
                 "persistent_player_id": pid, "track_id": track,
                 "track_segment_id": ev.get("track_segment_id"),
                 "player_identity_confidence": ev["player_identity_confidence"],
                 "identity_state": ev["identity_state"]}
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
                step["player_identity_confidence"] = patch[
                    "player_identity_confidence"]
                step["identity_state"] = patch["identity_state"]
    out["persistent_identity"] = {
        "service_version": SERVICE_VERSION, "applied": True,
        "contacts": len(contacts), "attributed_to_a_participant": attributed,
        "unattributed": len(contacts) - attributed,
        "rule": "a contact belongs to the persistent player whose tracklet holds the pose row "
                "the contact association chose; a contact on a non-participant tracklet stays "
                "unattributed and is never moved to whoever stands on that half"}
    return out
