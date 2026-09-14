"""
Natural player references: "the player in yellow" to one video-scoped track.

THE RESOLVER NEVER CHOOSES BETWEEN CANDIDATES
    Two tracks in yellow is the common case, not an edge case, and the honest answer is
    both of them plus a refusal to pick. Choosing by confidence, by track order or by
    "most likely" would answer a question the footage does not settle - and the resulting
    performance report would be a real player's numbers under someone else's description.

FOUR REFUSALS, FOUR MEANINGS
    AMBIGUOUS                    several tracks match
    UNAVAILABLE                  no track matches that description
    APPEARANCE_NOT_AVAILABLE     this video has no appearance data at all
    CROSS_VIDEO_RECORD_REJECTED  data exists, for different footage
"""
from __future__ import annotations

import os
import re
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services.appearance_search import color_resolver as CR         # noqa: E402
from streamlit_app.services.identity_mapping import identity_mapping_service as IM  # noqa: E402
from streamlit_app.services.jersey_search import jersey_search_service as JS      # noqa: E402
from streamlit_app.services.player_reference import appearance_label as AL        # noqa: E402
from streamlit_app.services.player_reference import reference_models as RM        # noqa: E402

SERVICE_VERSION = "reference_resolver/1"

_COLOR_WORDS = sorted(
    set([c.lower() for c in CR.COLORS] + list(CR.COLOR_SYNONYMS)
        + list(CR.VAGUE_COLOR_WORDS)), key=len, reverse=True)

# The reference shapes the brief lists, plus the bare "yellow player" form.
_REFERENCE_PATTERNS = (
    r"\bplayer\s+(?:who\s+is\s+)?(?:in|wearing)\s+(?:the\s+|a\s+)?(\w+)",
    r"\b(\w+)\s+shirt\s+player\b",
    r"\b(\w+)\s+player\b",
    r"\bplayer\s+with\s+the\s+(\w+)\b",
    r"\bthe\s+one\s+in\s+(\w+)\b",
    r"\b(?:in|wearing)\s+(?:the\s+|a\s+)?(\w+)\s+(?:shirt|jersey|top|kit)\b",
)
_REFERENCE_RE = tuple(re.compile(p, re.I) for p in _REFERENCE_PATTERNS)

_TRACK_REFERENCE = re.compile(r"\btrack[\s_]*(\d{1,3})\b", re.I)


def extract_reference(question: str) -> Dict[str, Any]:
    """
    The appearance description in a question, if there is one.

    Only colour words are accepted as descriptions. A stray adjective is not treated as
    a colour, and a vague colour word is carried through so the resolver can refuse it
    with the reason rather than silently failing to match.
    """
    text = str(question or "")

    number = JS.number_in(text)
    if number is not None:
        return {"kind": "JERSEY_NUMBER", "number": number, "term": str(number)}

    track = _TRACK_REFERENCE.search(text)
    if track:
        return {"kind": "TRACK_ID", "track_id": track.group(1), "term": track.group(0)}

    for pattern in _REFERENCE_RE:
        match = pattern.search(text)
        if not match:
            continue
        word = match.group(1).lower()
        if word not in _COLOR_WORDS:
            continue
        garment = CR.resolve_garment(text)
        return {"kind": "APPEARANCE", "term": word,
                "attribute": garment["attribute"],
                "garment_defaulted": garment.get("defaulted", False)}

    return {"kind": None, "term": None}


def resolve(analysis: Optional[Dict[str, Any]], question: str,
            records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    A natural reference to one scoped player key, or a refusal that names its kind.

    Resolution is always inside one video. `IM.mapping` has already rejected records from
    other footage, so nothing here can match across videos even by accident.
    """
    mapped = IM.mapping(analysis, records)
    reference = extract_reference(question)
    base: Dict[str, Any] = {
        "service_version": SERVICE_VERSION,
        "source": "DETERMINISTIC_REPORT",
        "model_used": False,
        "question": question,
        "reference": reference,
        "video_scoped": True,
        "not_identity": RM.APPEARANCE_IS_NOT_IDENTITY,
    }

    if reference["kind"] is None:
        return {**base, "status": RM.NO_REFERENCE,
                "message": RM.message(RM.NO_REFERENCE)}

    # A track reference is answerable without appearance data at all.
    if reference["kind"] == "TRACK_ID":
        return _resolve_track(base, analysis, reference, records)

    if not mapped["players"]:
        status = (RM.CROSS_VIDEO_RECORD_REJECTED if mapped["rejected_count"]
                  else RM.APPEARANCE_NOT_AVAILABLE)
        return {**base, "status": status, "candidates": [],
                "message": RM.message(status),
                "rejected_count": mapped["rejected_count"],
                "rejected": mapped["rejected"]}

    if reference["kind"] == "JERSEY_NUMBER":
        return _resolve_number(base, analysis, reference, records, mapped)

    return _resolve_appearance(base, reference, mapped)


def _resolve_track(base, analysis, reference, records):
    mapping = IM.by_track(analysis, reference["track_id"], records)
    if mapping is None:
        # The track may exist in analytics without an appearance record. That is not a
        # failure of the reference; it is answerable, just without appearance.
        return {**base, "status": RM.RESOLVED, "player_key": None,
                "track_id": f"track_{reference['track_id']}",
                "label": {"label": f"Track {reference['track_id']}",
                          "source": "TRACK_ID"},
                "appearance_available": False,
                "message": (f"Track {reference['track_id']} was referenced directly. No "
                            f"appearance record exists for it in this video.")}
    labels = AL.labels_for([mapping])
    return {**base, "status": RM.RESOLVED, "player_key": mapping["player_key"],
            "track_id": f"track_{mapping['track_id']}",
            "mapping": mapping, "appearance_available": True,
            "label": labels[mapping["player_key"]]}


def _resolve_number(base, analysis, reference, records, mapped):
    found = JS.search(analysis, reference["number"], records)
    if found["status"] == "SINGLE_TRACK":
        key = found["matches"][0]["player_key"]
        mapping = IM.by_key(analysis, key, records)
        labels = AL.labels_for(mapped["players"])
        return {**base, "status": RM.RESOLVED, "player_key": key,
                "track_id": f"track_{mapping['track_id']}",
                "mapping": mapping, "appearance_available": True,
                "label": labels.get(key), "jersey_result": found}
    if found["status"] == "MULTIPLE_TRACKS":
        return {**base, "status": RM.AMBIGUOUS,
                "candidates": [m["display_name"] for m in found["matches"]],
                "message": RM.message(RM.AMBIGUOUS), "jersey_result": found}
    return {**base, "status": RM.UNAVAILABLE, "candidates": [],
            "message": found["message"], "jersey_result": found,
            "detail": found.get("detail")}


def _resolve_appearance(base, reference, mapped):
    resolved_color = CR.resolve_color(reference["term"])
    if resolved_color["status"] != "RESOLVED":
        return {**base, "status": RM.UNAVAILABLE, "candidates": [],
                "message": resolved_color.get("reason",
                                              RM.message(RM.UNAVAILABLE)),
                "color_resolution": resolved_color}

    wanted = resolved_color["resolved"]
    attribute = reference.get("attribute", "shirt_color")
    matches = []
    for player in mapped["players"]:
        attr = (player.get("attributes") or {}).get(attribute) or {}
        if attr.get("available") and str(attr["value"]).upper() == wanted:
            matches.append(player)
    matches.sort(key=lambda m: m["player_key"])

    labels = AL.labels_for(mapped["players"], attribute)
    if not matches:
        return {**base, "status": RM.UNAVAILABLE, "candidates": [], "color": wanted,
                "message": RM.message(RM.UNAVAILABLE)}
    if len(matches) > 1:
        # Never a choice. Two tracks in yellow is the ordinary case here.
        return {**base, "status": RM.AMBIGUOUS, "color": wanted,
                "candidates": [m["display_name"] for m in matches],
                "candidate_keys": [m["player_key"] for m in matches],
                "message": RM.message(RM.AMBIGUOUS),
                "detail": (f"{len(matches)} tracks in this video have a measured "
                           f"{wanted} {attribute.replace('_color', '')}.")}

    only = matches[0]
    return {**base, "status": RM.RESOLVED, "player_key": only["player_key"],
            "track_id": f"track_{only['track_id']}", "mapping": only,
            "color": wanted, "appearance_available": True,
            "label": labels[only["player_key"]]}


def resolve_pair(analysis: Optional[Dict[str, Any]], question: str,
                 records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    Two references from one question, each resolved independently.

    A comparison needs BOTH sides unique. If either is ambiguous the comparison is
    refused with that side's reason - a half-resolved comparison is not a comparison.
    """
    parts = re.split(r"\band\b|\bvs\.?\b|\bversus\b|,", str(question or ""),
                     flags=re.I)
    resolutions, seen = [], set()
    for part in parts:
        if not part.strip():
            continue
        out = resolve(analysis, part, records)
        if out["status"] == RM.RESOLVED and out.get("player_key") not in seen:
            seen.add(out.get("player_key"))
            resolutions.append(out)
        elif out["status"] in (RM.AMBIGUOUS, RM.CROSS_VIDEO_RECORD_REJECTED):
            return {"service_version": SERVICE_VERSION, "status": out["status"],
                    "source": "DETERMINISTIC_REPORT", "model_used": False,
                    "message": out["message"], "failed_side": out,
                    "refused_because": (f"one side of the comparison is "
                                        f"{out['status']}, so the comparison is refused "
                                        f"rather than half-answered.")}

    if len(resolutions) >= 2:
        return {"service_version": SERVICE_VERSION, "status": RM.RESOLVED,
                "source": "DETERMINISTIC_REPORT", "model_used": False,
                "a": resolutions[0], "b": resolutions[1]}
    return {"service_version": SERVICE_VERSION, "status": RM.AMBIGUOUS_REFERENCE,
            "source": "DETERMINISTIC_REPORT", "model_used": False,
            "resolved_count": len(resolutions),
            "message": ("A comparison needs two players that each resolve uniquely. "
                        f"{len(resolutions)} of the references in this question did.")}


# ============================================================ follow-up references
_PRONOUN = re.compile(r"\b(?:their|them|they|his|her|hers|that player|the player)\b",
                      re.I)


def is_pronoun_reference(question: str) -> bool:
    """Whether a question refers to a player without describing one."""
    text = str(question or "")
    if extract_reference(text)["kind"] is not None:
        return False
    return bool(_PRONOUN.search(text))


def inherit(analysis: Optional[Dict[str, Any]], question: str,
            previous: Optional[Dict[str, Any]],
            records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    Resolve "their" from the previous turn, or refuse.

    THREE CONDITIONS, ALL REQUIRED
        exactly one player was resolved last turn; that turn was about THIS video; and
        the previous resolution actually succeeded.

    Silently inheriting would attach one player's numbers to a question about another -
    and because the previous turn was correct, nothing on screen would look wrong.
    """
    base = {
        "service_version": SERVICE_VERSION,
        "source": "DETERMINISTIC_REPORT", "model_used": False,
        "question": question, "inherited": True,
    }
    if not previous or previous.get("status") != RM.RESOLVED:
        return {**base, "status": RM.AMBIGUOUS_REFERENCE,
                "message": RM.message(RM.AMBIGUOUS_REFERENCE),
                "why": "the previous turn did not resolve to exactly one player."}

    previous_video = str(previous.get("video_id") or "")
    current_video = ""
    key = previous.get("player_key")
    if key and ":" in str(key):
        previous_video = str(key).rsplit(":", 1)[0]
    mapped = IM.mapping(analysis, records)
    if mapped["players"]:
        current_video = str(mapped["players"][0]["video_id"])
    elif previous_video:
        # No appearance data in the current analysis. A previous resolution that carried
        # a video scope cannot be confirmed to belong here, so it is not inherited.
        return {**base, "status": RM.AMBIGUOUS_REFERENCE,
                "message": RM.message(RM.AMBIGUOUS_REFERENCE),
                "why": ("the current analysis has no appearance data, so the previous "
                        "player reference cannot be confirmed to belong to this video.")}

    if previous_video and current_video and previous_video != current_video:
        return {**base, "status": RM.CROSS_VIDEO_RECORD_REJECTED,
                "message": RM.message(RM.CROSS_VIDEO_RECORD_REJECTED),
                "why": (f"the previous player was resolved in {previous_video!r}, and "
                        f"this analysis is {current_video!r}.")}

    return {**base, "status": RM.RESOLVED,
            "player_key": previous.get("player_key"),
            "track_id": previous.get("track_id"),
            "label": previous.get("label"),
            "mapping": previous.get("mapping"),
            "inherited_from": previous.get("question"),
            "note": ("read as a follow-up about the player resolved in the previous "
                     "turn. The evidence is re-read; the previous answer is not "
                     "extended.")}
