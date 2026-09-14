"""
Scope: the rule that a track only means anything inside the video it came from.

WHY A BARE TRACK ID IS REFUSED
    `track_2` exists in every video this pipeline has ever processed. Looking one up
    without a video is not an ambiguous query, it is a category error - and the failure
    mode is the worst kind available here: one match's jersey number and shirt colour
    attached to a different match's player, with a real evidence id behind it.

    So the minimum key is `video_id + track_id`, `bare_lookup` raises, and a record whose
    scope does not match the analysis is REJECTED rather than merged.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

SCOPE_SEPARATOR = ":"

# Refusal reasons, kept distinct because they need different fixes.
BARE_TRACK_LOOKUP = "BARE_TRACK_LOOKUP_REFUSED"
CROSS_VIDEO_RECORD = "CROSS_VIDEO_RECORD_REJECTED"
UNSCOPED_RECORD = "UNSCOPED_RECORD_REJECTED"
MISSING_VIDEO_ID = "MISSING_VIDEO_ID_REJECTED"


class ScopeError(ValueError):
    """Raised when a lookup or a record has no usable video scope."""


def player_key(video_id: Optional[str], track_id: Optional[str]) -> str:
    """The only identity key this system uses. Both halves are required."""
    if not video_id:
        raise ScopeError(f"{MISSING_VIDEO_ID}: a track id alone identifies nobody, "
                         f"because every video has a track_1.")
    if not track_id:
        raise ScopeError(f"{UNSCOPED_RECORD}: no track id was supplied.")
    return f"{video_id}{SCOPE_SEPARATOR}{track_id}"


def split_key(key: str):
    text = str(key or "")
    if SCOPE_SEPARATOR not in text:
        raise ScopeError(f"{UNSCOPED_RECORD}: {text!r} carries no video scope.")
    video, track = text.rsplit(SCOPE_SEPARATOR, 1)
    if not video or not track:
        raise ScopeError(f"{UNSCOPED_RECORD}: {text!r} is not a scoped key.")
    return video, track


def bare_lookup(track_id: str):
    """
    Always raises. Present so the refusal is a callable fact rather than a convention.

    A function that quietly returned None here would let a caller treat "no record" and
    "you asked the wrong question" as the same outcome.
    """
    raise ScopeError(
        f"{BARE_TRACK_LOOKUP}: {track_id!r} was looked up without a video. Track ids are "
        f"only unique inside one video, so this lookup could return another match's "
        f"player. Use player_key(video_id, track_id).")


def record_video_id(record: Dict[str, Any]) -> Optional[str]:
    if record.get("video_id"):
        return str(record["video_id"])
    scoped = record.get("scoped_track_id")
    if scoped and SCOPE_SEPARATOR in str(scoped):
        return str(scoped).rsplit(SCOPE_SEPARATOR, 1)[0]
    return None


def analysis_identifiers(analysis: Optional[Dict[str, Any]]) -> str:
    """Everything that could name this analysis's footage, lowercased for matching."""
    a = analysis or {}
    return " ".join(str(x) for x in (a.get("session_id") or "", a.get("video") or "",
                                     a.get("jsonl") or "")).lower()


def belongs_to(record: Dict[str, Any],
               analysis: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Whether an appearance record was produced from this analysis's footage.

    Matching is on the video scope only. Never on the track suffix: `...:2` matches `...:2`
    in every video ever processed, which is exactly the contamination this prevents.
    """
    video = record_video_id(record)
    if not video:
        return {"accepted": False, "reason": UNSCOPED_RECORD,
                "detail": "the record carries no video id or scoped track id."}
    if analysis is None:
        return {"accepted": False, "reason": MISSING_VIDEO_ID,
                "detail": "no analysis was supplied to scope against."}
    if str(analysis.get("session_id") or "") and \
            record.get("session_id") == analysis.get("session_id"):
        return {"accepted": True, "reason": None, "video_id": video}
    if video.strip().lower() in analysis_identifiers(analysis):
        return {"accepted": True, "reason": None, "video_id": video}
    return {"accepted": False, "reason": CROSS_VIDEO_RECORD, "video_id": video,
            "detail": (f"the record was produced from {video!r}, which is not this "
                       f"analysis's footage. Appearance data is not imported across "
                       f"videos.")}
