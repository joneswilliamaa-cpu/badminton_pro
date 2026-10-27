"""
Shared vocabulary of the multi-cue evidence.

STATES (an evidence item is always one of these; a missing cue is never a negative vote)
    MEASURED      enough independent views agree
    AMBIGUOUS     read, but too few views or too little agreement
    CONFLICT      at least two values each supported by enough independent views
    NOT_DETECTED  eligible crops, no readable value
    NOT_VISIBLE   no eligible crop (too small, occluded, facing away, inside a crossing)
    LOW_QUALITY   crops existed but all failed the quality floor
    UNAVAILABLE   the provider is disabled, not approved, missing, timed out or over budget
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List, Sequence, Tuple

MEASURED, AMBIGUOUS, CONFLICT = "MEASURED", "AMBIGUOUS", "CONFLICT"
NOT_DETECTED, NOT_VISIBLE, LOW_QUALITY, UNAVAILABLE = (
    "NOT_DETECTED", "NOT_VISIBLE", "LOW_QUALITY", "UNAVAILABLE")
STATES = (MEASURED, AMBIGUOUS, CONFLICT, NOT_DETECTED, NOT_VISIBLE, LOW_QUALITY, UNAVAILABLE)
CUES = ("jersey_number", "player_name", "shoes")
VERSION = "hybrid_multi_cue/1"


def canon(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def sha(obj: Any) -> str:
    return hashlib.sha256(canon(obj).encode()).hexdigest()


def key(frame: int, track_id: int) -> str:
    return f"{int(frame)}:{int(track_id)}"


def unkey(k: str) -> Tuple[int, int]:
    f, t = k.split(":")
    return int(f), int(t)


def views(items: Sequence[Dict[str, Any]], gap_frames: int) -> List[List[Dict[str, Any]]]:
    """Group observations into INDEPENDENT VIEWS: a view is a window of `gap_frames` starting
    at its first observation (adjacent frames of one pose are not independent confirmations).
    Windows are fixed, never chained: reads every 25 frames over a minute are many views, not
    one. Items need a "frame"."""
    out: List[List[Dict[str, Any]]] = []
    for it in sorted(items, key=lambda x: x["frame"]):
        if out and it["frame"] - out[-1][0]["frame"] < int(gap_frames):
            out[-1].append(it)
        else:
            out.append([it])
    return out


def in_any(frame: int, ranges: Sequence[Tuple[int, int]]) -> bool:
    return any(a <= frame <= b for a, b in ranges)
