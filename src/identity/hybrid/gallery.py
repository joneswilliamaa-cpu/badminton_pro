"""
Player profile and identity gallery (brief sections 12-14, 26-27).

    User -> PlayerProfile -> confirmed anchors -> identity gallery

Trust:
    HIGH  an anchor the user confirmed ("this is me"). The only kind used to link a new video.
    LOW   an AUTO_CONFIRMED segment of the user's player that passes EVERY admission check
          below. Recorded for later validation; never used to link videos, never promoted by
          itself.
Admission checks for LOW (all must hold, and each one's result is stored with the entry):
    the decision is AUTO_CONFIRMED and is the user's player; a whole tracker segment; the
    segment AND its chain verified TRACK_PURE; at least auto_entry_min_measured_evidence valid
    identity components; at least auto_entry_min_seconds long; no IDENTITY_CONFLICT or
    NEEDS_CONFIRMATION involving the user's player overlaps it (no recent identity switch).
NEVER admitted: NEEDS_CONFIRMATION, UNKNOWN, IDENTITY_CONFLICT, NEW_TRACK_CANDIDATE, a segment
the user said is not them. A correction INVALIDATES (append-only event) the anchor it
contradicts, the gallery entries made from that anchor, and every LOW entry admitted while that
segment was the user's reference.
"""
from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from src.identity.hybrid import policy as P
from src.identity.hybrid import store as ST

HIGH, LOW = "HIGH", "LOW"
ORIGIN_USER, ORIGIN_AUTO = "USER_CONFIRMED", "AUTO_VALIDATED"
NEARBY_S = 2.0


def profile_id(user_id: str) -> str:
    return "PP_" + hashlib.sha256(user_id.encode()).hexdigest()[:12]


def admission(d: Dict[str, Any], decisions: Sequence[Dict[str, Any]], user_player: Optional[str],
              cfg: Dict[str, Any], fps: float) -> Dict[str, Any]:
    """Every admission check for one AUTO segment, with its result."""
    g = cfg["gallery"]
    near = int(NEARBY_S * fps)
    blocked = [x["identity_segment_id"] for x in decisions
               if x["state"] in (P.IDENTITY_CONFLICT, P.NEEDS_CONFIRMATION)
               and user_player in (x.get("candidate_set") or [])
               and x["frame_start"] <= d["frame_end"] + near
               and x["frame_end"] >= d["frame_start"] - near]
    measured = d["evidence_summary"]["MEASURED"]
    checks = {
        "auto_confirmed": d["state"] == P.AUTO_CONFIRMED,
        "is_users_player": user_player is not None and d["player_id"] == user_player,
        "whole_tracker_segment": d["part"] == P.PART_WHOLE,
        "segment_verified_pure": d["base"]["segment_purity"] == g["auto_entry_purity"],
        "chain_verified_pure": d["base"]["chain_purity"] == g["auto_entry_purity"],
        "enough_evidence": len([m for m in measured if m != "camera_cut_context"]) >=
        int(g["auto_entry_min_measured_evidence"]),
        "long_enough": (d["frame_end"] - d["frame_start"] + 1) / fps >=
        float(g["auto_entry_min_seconds"]),
        "no_conflict_nearby": not blocked,
    }
    return {"identity_segment_id": d["identity_segment_id"], "checks": checks,
            "admitted": all(checks.values()), "blocked_by": blocked}


def features_hash(features: Optional[Sequence[float]]) -> str:
    return ST.sha([round(float(x), 6) for x in features or []])[:16]


def entry_id(user_id: str, video_id: str, iid: str, trust: str, features) -> str:
    return "ge_" + ST.sha([user_id, video_id, iid, trust, features_hash(features)])[:20]


def valid_entries(conn, user_id: str) -> List[Dict[str, Any]]:
    return ST.valid(conn, "gallery", "entry_id", "gallery_events", user_id)


def valid_anchors(conn, user_id: str) -> List[Dict[str, Any]]:
    return ST.valid(conn, "anchors", "anchor_id", "anchor_events", user_id)


def profile_features(conn, user_id: str, exclude_video: Optional[str] = None
                     ) -> Optional[List[float]]:
    """Mean appearance of the user's VALID HIGH-trust entries from OTHER videos, or None."""
    import json
    vecs = []
    for e in valid_entries(conn, user_id):
        if e["trust"] != HIGH or e["source_video_id"] == exclude_video:
            continue
        f = json.loads(e["features_json"])
        if f:
            vecs.append(np.asarray(f, float))
    if not vecs:
        return None
    return [round(float(x), 6) for x in np.mean(vecs, axis=0)]


def profile(conn, user_id: str) -> Dict[str, Any]:
    """The PlayerProfile (section 26), derived from the append-only rows - never stored as a
    mutable object."""
    anchors = valid_anchors(conn, user_id)
    entries = valid_entries(conn, user_id)
    every = ST.rows(conn.execute("SELECT admitted_at FROM gallery WHERE user_id=? UNION ALL "
                                 "SELECT created_at FROM anchors WHERE user_id=?",
                                 (user_id, user_id)))
    times = sorted(r[list(r)[0]] for r in every)
    inval = conn.execute("SELECT COUNT(*) FROM gallery_events e JOIN gallery g ON "
                         "g.entry_id=e.entry_id WHERE g.user_id=?", (user_id,)).fetchone()[0]
    return {
        "player_id": profile_id(user_id), "user_id": user_id,
        "confirmed_anchors": [{k: a[k] for k in ("anchor_id", "identity_segment_id",
                                                 "source_video_id", "frame_start",
                                                 "frame_end", "confidence",
                                                 "confirmation_source", "created_at")}
                              for a in anchors],
        "identity_gallery": [{k: e[k] for k in ("entry_id", "source_video_id",
                                                "identity_segment_id", "trust", "origin",
                                                "admitted_at")} for e in entries],
        "confidence_summary": {"anchors": len(anchors),
                               "high_trust_entries": sum(e["trust"] == HIGH for e in entries),
                               "low_trust_entries": sum(e["trust"] == LOW for e in entries),
                               "invalidated_entries": inval,
                               "videos": sorted({a["source_video_id"] for a in anchors})},
        "created_at": times[0] if times else None,
        "updated_at": times[-1] if times else None,
        "version": len(times) + inval,
    }
