"""
Composite references: appearance and court position together.

FILTERS ARE APPLIED, NOT SCORED
    "Yellow shirt with black shorts on the left" is three exact conditions. Each removes
    candidates; none ranks them. There is no nearest-colour fallback and no embedding
    similarity, because a near match is precisely the case where the wrong player is most
    plausible - and a scored answer would hide that behind a confident single result.

THE SYSTEM NEVER PICKS THE LAST ONE STANDING BY LUCK
    Zero matches is UNAVAILABLE and two matches is AMBIGUOUS, whatever the filters were.
    Narrowing from four candidates to two is progress; it is not an answer.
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
from streamlit_app.services.player_reference import reference_models as RM        # noqa: E402
from streamlit_app.services.visual_descriptor import court_position_descriptor as CPD  # noqa: E402
from streamlit_app.services.visual_descriptor import descriptor_service as DS      # noqa: E402

SERVICE_VERSION = "composite_resolver/1"

_COLOR_ALTERNATION = "|".join(
    re.escape(w) for w in sorted(
        set([c.lower() for c in CR.COLORS] + list(CR.COLOR_SYNONYMS)),
        key=len, reverse=True))

# Colour tied to a named garment: "black shorts", "yellow shirt", "in a red top".
_GARMENT_COLOR = re.compile(
    rf"\b({_COLOR_ALTERNATION})\s+(shirt|jersey|top|kit|shorts|shoes?|trainers)\b",
    re.I)

# Court-position phrases. Only definite sides; "middle" maps to centre, not to a side.
_POSITION_PATTERNS = (
    (r"\b(?:on|to|at|near|in)\s+the\s+left\b|\bleft\s+(?:side|court|hand)\b|"
     r"\bleft\s+player\b", CPD.LEFT),
    (r"\b(?:on|to|at|near|in)\s+the\s+right\b|\bright\s+(?:side|court|hand)\b|"
     r"\bright\s+player\b", CPD.RIGHT),
    (r"\b(?:near|at|in|to)\s+the\s+front\b|\bfront\s+(?:court|of the court)\b|"
     r"\bnear\s+the\s+net\b", CPD.FRONT),
    (r"\b(?:near|at|in|to)\s+the\s+back\b|\bback\s+(?:court|of the court)\b|"
     r"\brear\s+court\b", CPD.BACK),
    (r"\bin\s+the\s+(?:middle|centre|center)\b|\bcent(?:re|er)\s+court\b", CPD.CENTER),
)
_POSITION_RE = tuple((re.compile(p, re.I), value) for p, value in _POSITION_PATTERNS)


def parse(question: str) -> Dict[str, Any]:
    """
    The filters a question asks for: garment colours and court positions.

    A bare colour with no garment defaults to the shirt, which is stated in the result
    so a reader can see the assumption rather than discover it in the answer.
    """
    text = str(question or "")
    colours: Dict[str, str] = {}
    for match in _GARMENT_COLOR.finditer(text):
        resolved = CR.resolve_color(match.group(1))
        if resolved["status"] != "RESOLVED":
            continue
        garment = CR.resolve_garment(match.group(2))
        colours[garment["attribute"]] = resolved["resolved"]

    if not colours:
        from streamlit_app.services import player_reference as PR
        reference = PR.extract_reference(text)
        if reference.get("kind") == "APPEARANCE":
            resolved = CR.resolve_color(reference["term"])
            if resolved["status"] == "RESOLVED":
                colours[reference.get("attribute", "shirt_color")] = \
                    resolved["resolved"]

    positions = []
    for pattern, value in _POSITION_RE:
        if pattern.search(text):
            positions.append(value)

    return {"colours": colours, "positions": sorted(set(positions)),
            "has_filters": bool(colours or positions),
            "garment_defaulted": bool(colours) and "shirt_color" in colours
                                 and not _GARMENT_COLOR.search(text)}


def resolve(analysis: Optional[Dict[str, Any]], question: str,
            records: Optional[Sequence[dict]] = None,
            frame_records: Optional[Sequence[dict]] = None,
            bundles: Optional[Sequence[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """
    A composite reference to one scoped track, or a refusal naming the candidates.

    Every filter is exact. Candidates that survive all of them are returned in full when
    more than one remains - the caller, or a person, chooses.
    """
    mapped = IM.mapping(analysis, records)
    filters = parse(question)
    base: Dict[str, Any] = {
        "service_version": SERVICE_VERSION,
        "source": "DETERMINISTIC_REPORT", "model_used": False,
        "question": question, "filters": filters, "video_scoped": True,
        "temporary_reference": DS.TEMPORARY_REFERENCE,
        "not_identity": RM.APPEARANCE_IS_NOT_IDENTITY,
    }

    if not filters["has_filters"]:
        return {**base, "status": RM.NO_REFERENCE, "candidates": [],
                "message": RM.message(RM.NO_REFERENCE)}

    if not mapped["players"]:
        status = (RM.CROSS_VIDEO_RECORD_REJECTED if mapped["rejected_count"]
                  else RM.APPEARANCE_NOT_AVAILABLE)
        return {**base, "status": status, "candidates": [],
                "message": RM.message(status),
                "rejected_count": mapped["rejected_count"]}

    positions = {}
    if frame_records is not None and bundles:
        grouped = CPD.points_by_track(frame_records, bundles)
        positions = {track: CPD.describe(points)
                     for track, points in grouped.items()}

    survivors, eliminated = [], []
    for player in mapped["players"]:
        track = str(player.get("track_id"))
        failed = None
        for attribute, wanted in filters["colours"].items():
            attr = (player.get("attributes") or {}).get(attribute) or {}
            if not attr.get("available") or str(attr["value"]).upper() != wanted:
                failed = (f"{attribute.replace('_color', '')} colour is "
                          f"{attr.get('value') or attr.get('status')}, not {wanted}")
                break
        if failed is None and filters["positions"]:
            position = positions.get(track) or positions.get(f"track_{track}") or {}
            measured = {(position.get("side") or {}).get("position"),
                        (position.get("depth") or {}).get("position")}
            for wanted in filters["positions"]:
                if wanted not in measured:
                    failed = (f"measured court position is "
                              f"{', '.join(sorted(m for m in measured if m)) or 'unavailable'}"
                              f", not {wanted}")
                    break
        (survivors if failed is None else eliminated).append(
            {"player": player, "reason": failed})

    survivors.sort(key=lambda s: s["player"]["player_key"])
    cards = [DS.candidate_card(s["player"],
                               positions.get(str(s["player"].get("track_id"))))
             for s in survivors]

    if not survivors:
        return {**base, "status": RM.UNAVAILABLE, "candidates": [],
                "message": ("No player in this video matches that description."),
                "eliminated": [{"track": e["player"]["track_id"],
                                "reason": e["reason"]} for e in eliminated]}

    if len(survivors) > 1:
        # Narrowing four candidates to two is progress, not an answer.
        return {**base, "status": RM.AMBIGUOUS, "candidates": cards,
                "candidate_keys": [s["player"]["player_key"] for s in survivors],
                "message": (f"{len(survivors)} players match this description. The "
                            f"system cannot choose between them."),
                "requires_selection": True}

    only = survivors[0]["player"]
    described = DS.describe_all(mapped["players"], positions)
    return {**base, "status": RM.RESOLVED,
            "player_key": only["player_key"],
            "track_id": f"track_{only['track_id']}",
            "mapping": only,
            "candidates": cards,
            "label": described["descriptors"].get(only["player_key"]),
            "position": positions.get(str(only.get("track_id")))}
