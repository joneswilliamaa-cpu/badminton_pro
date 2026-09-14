"""
The descriptor ladder: the least description that uniquely picks out one track.

CLIMB ONLY AS FAR AS UNIQUENESS REQUIRES
    LEVEL 1  shirt colour
    LEVEL 2  shirt + shorts colour
    LEVEL 3  shirt + shorts + court side
    LEVEL 4  track id

    A longer descriptor is not a better one. "Yellow Shirt with Black Shorts on the Left"
    when the shirt alone was unique adds three things a reader has to verify and one more
    place to be wrong. So each level is tried in order and the first unique one wins.

NOTHING IS INVENTED TO REACH UNIQUENESS
    If every level is still shared, the answer is the track id - which is always unique
    and claims nothing. A descriptor is never padded with an attribute that is AMBIGUOUS
    or UNAVAILABLE just to make the string look distinguishing.

A DESCRIPTOR IS A TEMPORARY REFERENCE
    It names a tracked object inside ONE video for the length of one conversation. It is
    not identity, not persistent, and not comparable to anything in other footage.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services.player_reference import reference_models as RM       # noqa: E402
from streamlit_app.services.visual_descriptor import court_position_descriptor as CPD  # noqa: E402

SERVICE_VERSION = "visual_descriptor_service/1"

LEVEL_SHIRT = 1
LEVEL_SHIRT_SHORTS = 2
LEVEL_SHIRT_SHORTS_COURT = 3
LEVEL_TRACK_ID = 4

LEVEL_NAMES = {
    LEVEL_SHIRT: "shirt colour",
    LEVEL_SHIRT_SHORTS: "shirt and shorts colour",
    LEVEL_SHIRT_SHORTS_COURT: "shirt and shorts colour with court side",
    LEVEL_TRACK_ID: "track id",
}

TEMPORARY_REFERENCE = ("A temporary reference to a tracked object within this video. It "
                       "is not a personal identity and does not persist across videos.")

GARMENT_LABEL = {"shirt_color": "Shirt", "shorts_color": "Shorts",
                 "shoe_color": "Shoes"}

POSITION_LABEL = {CPD.LEFT: "Left Court", CPD.RIGHT: "Right Court",
                  CPD.FRONT: "Front Court", CPD.BACK: "Back Court",
                  CPD.CENTER: "Centre Court"}


def _colour(mapping: Dict[str, Any], attribute: str) -> Optional[str]:
    attr = (mapping.get("attributes") or {}).get(attribute) or {}
    return attr.get("value") if attr.get("available") else None


def _position_words(position: Dict[str, Any]) -> List[str]:
    """Only definite sides. AMBIGUOUS and UNAVAILABLE contribute nothing."""
    out = []
    for axis in ("side", "depth"):
        value = (position.get(axis) or {}).get("position")
        if value in POSITION_LABEL and value != CPD.CENTER:
            out.append(value)
    return out


def _position_for(positions, mapping):
    """
    Court position for a mapping, tolerating either key form.

    `points_by_track` keys by the analytics track id ("track_1") while an appearance
    mapping carries the bare id ("1"). Looking up only one form silently returned no
    position, so LEVEL 3 was unreachable and every shared-colour track fell to the track
    id - the ladder looked correct and never actually climbed.
    """
    track = str((mapping or {}).get("track_id") or "")
    return (positions.get(track)
            or positions.get(f"track_{track}")
            or positions.get(track.replace("track_", ""))
            or {})


def signature(mapping: Dict[str, Any], level: int,
              position: Optional[Dict[str, Any]] = None):
    """
    The comparable key for one track at one level, or None when unusable.

    None means "this level cannot describe this track" - an absent shirt colour makes
    LEVEL 1 unusable rather than making it match everything.
    """
    shirt = _colour(mapping, "shirt_color")
    if level == LEVEL_TRACK_ID:
        return ("TRACK", str(mapping.get("track_id")))
    if shirt is None:
        return None
    if level == LEVEL_SHIRT:
        return ("SHIRT", shirt)
    shorts = _colour(mapping, "shorts_color")
    if level == LEVEL_SHIRT_SHORTS:
        return None if shorts is None else ("SHIRT_SHORTS", shirt, shorts)

    # LEVEL 3 does NOT require shorts. Requiring it meant a track whose shorts colour is
    # AMBIGUOUS could never reach this level and fell straight to the track id - throwing
    # away a measured court position that actually distinguished it. Shorts are included
    # when available and omitted when not; nothing is invented either way.
    words = _position_words(position or {})
    if not words:
        return None
    return ("SHIRT_SHORTS_COURT", shirt, shorts, tuple(sorted(words)))


def render(mapping: Dict[str, Any], level: int,
           position: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The human label for one track at one level."""
    from streamlit_app.services.identity_mapping import track_identity_models as TIM
    track_label = TIM.display_name(mapping.get("track_id"))
    shirt = _colour(mapping, "shirt_color")
    shorts = _colour(mapping, "shorts_color")

    if level == LEVEL_TRACK_ID or shirt is None:
        return {"label": track_label, "parts": [track_label], "level": LEVEL_TRACK_ID,
                "glyph": "", "track_label": track_label}

    glyph = RM.COLOR_GLYPHS.get(str(shirt).upper(), "")
    parts = [f"{glyph} {str(shirt).capitalize()} Shirt".strip()]
    if level >= LEVEL_SHIRT_SHORTS and shorts:
        shorts_glyph = RM.COLOR_GLYPHS.get(str(shorts).upper(), "")
        parts.append(f"{shorts_glyph} {str(shorts).capitalize()} Shorts".strip())
    if level >= LEVEL_SHIRT_SHORTS_COURT:
        for word in _position_words(position or {}):
            parts.append(f"📍 {POSITION_LABEL[word]}")

    return {"label": " · ".join(parts), "parts": parts, "level": level,
            "glyph": glyph, "shirt": shirt, "shorts": shorts,
            "track_label": track_label,
            "with_track": " · ".join(parts + [track_label])}


def describe_all(mappings: Sequence[Dict[str, Any]],
                 positions: Optional[Dict[str, Dict[str, Any]]] = None
                 ) -> Dict[str, Any]:
    """
    A minimal unique descriptor for every track in this video.

    Uniqueness is judged only against the tracks in THIS video's mapping. A descriptor
    that is unique here says nothing about any other footage, and is not meant to.
    """
    positions = positions or {}
    records = list(mappings or [])
    resolved: Dict[str, Dict[str, Any]] = {}

    for level in (LEVEL_SHIRT, LEVEL_SHIRT_SHORTS, LEVEL_SHIRT_SHORTS_COURT):
        counts: Dict[Any, int] = {}
        signatures: Dict[str, Any] = {}
        for m in records:
            if m["player_key"] in resolved:
                continue
            sig = signature(m, level, _position_for(positions, m))
            signatures[m["player_key"]] = sig
            if sig is not None:
                counts[sig] = counts.get(sig, 0) + 1
        for m in records:
            key = m["player_key"]
            if key in resolved:
                continue
            sig = signatures.get(key)
            if sig is not None and counts.get(sig) == 1:
                out = render(m, level, _position_for(positions, m))
                resolved[key] = {**out, "unique": True, "level": level,
                                 "level_name": LEVEL_NAMES[level],
                                 "signature": sig,
                                 "why": (f"unique among the tracks in this video by "
                                         f"{LEVEL_NAMES[level]}."),
                                 "temporary_reference": TEMPORARY_REFERENCE}

    for m in records:
        key = m["player_key"]
        if key in resolved:
            continue
        out = render(m, LEVEL_TRACK_ID)
        resolved[key] = {**out, "unique": True, "level": LEVEL_TRACK_ID,
                         "level_name": LEVEL_NAMES[LEVEL_TRACK_ID],
                         "signature": signature(m, LEVEL_TRACK_ID),
                         "why": ("no appearance or court descriptor was unique in this "
                                 "video, so the track id is used. It is always unique "
                                 "and claims nothing."),
                         "temporary_reference": TEMPORARY_REFERENCE}

    return {
        "service_version": SERVICE_VERSION,
        "source": "DETERMINISTIC_REPORT",
        "model_used": False,
        "descriptors": resolved,
        "levels_used": sorted({d["level"] for d in resolved.values()}),
        "video_scoped": True,
        "temporary_reference": TEMPORARY_REFERENCE,
        "ladder": LEVEL_NAMES,
    }


def candidate_card(mapping: Dict[str, Any],
                   position: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Everything a person needs to tell two similar tracks apart, for the chooser.

    Shows every descriptor available rather than the minimal one: when the system cannot
    decide, the reader needs the full picture, including the attributes that are
    ambiguous.
    """
    from streamlit_app.services.identity_mapping import track_identity_models as TIM
    attrs = mapping.get("attributes") or {}
    rows = []
    for name in ("shirt_color", "shorts_color", "shoe_color"):
        a = attrs.get(name) or {}
        rows.append({
            "attribute": name,
            "label": GARMENT_LABEL[name],
            "value": a.get("value") if a.get("available") else None,
            "status": a.get("status"),
            "glyph": (RM.COLOR_GLYPHS.get(str(a.get("value")).upper(), "")
                      if a.get("available") else ""),
        })
    position = position or {}
    side = (position.get("side") or {}).get("position")
    depth = (position.get("depth") or {}).get("position")
    return {
        "player_key": mapping["player_key"],
        "track_id": mapping.get("track_id"),
        "track_label": TIM.display_name(mapping.get("track_id")),
        "attributes": rows,
        "court_side": side,
        "court_depth": depth,
        "court_label": " · ".join(POSITION_LABEL[p] for p in (side, depth)
                                  if p in POSITION_LABEL),
        "position_sentence": CPD.sentence(position, TIM.display_name(
            mapping.get("track_id"))) if position else None,
        "position_rule": CPD.DESCRIPTOR_RULE,
        "temporary_reference": TEMPORARY_REFERENCE,
    }
