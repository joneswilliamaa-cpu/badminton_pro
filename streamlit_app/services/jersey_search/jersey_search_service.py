"""
Jersey number search, and the multi-step query that starts from one.

A NUMBER IS NOT A PERSON
    "Track 2 has a measured jersey number candidate of 18" is what this service says.
    "Player 18 is John Smith" is what it cannot say: there is no name field anywhere in
    this layer, and no source of names to fill one.

MULTI-STEP QUERIES STOP AT THE FIRST AMBIGUITY
    "What colour shirt is number 18 wearing?" resolves the number first. If the number
    resolves to two tracks, the chain stops there and says so - continuing to a shirt
    colour would present one track's clothing as the answer to a question about two.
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

from streamlit_app.services.identity_mapping import identity_mapping_service as IM  # noqa: E402
from streamlit_app.services.identity_mapping import track_identity_models as TIM    # noqa: E402
from streamlit_app.services.jersey_search import jersey_number_resolver as JR        # noqa: E402
from streamlit_app.services.jersey_search import number_conflict as NC               # noqa: E402
from streamlit_app.services.jersey_search import number_evidence as NE               # noqa: E402

SERVICE_VERSION = "jersey_search_service/1"

NUMBER_IN_QUESTION = re.compile(
    r"\b(?:jersey|shirt)?\s*(?:number|no\.?)\s*#?\s*(\d{1,3})\b|#\s*(\d{1,3})\b", re.I)

DISCLAIMER = ("A jersey number identifies a video-scoped track, not a verified personal "
              "identity.")


def number_in(question: str) -> Optional[int]:
    match = NUMBER_IN_QUESTION.search(str(question or ""))
    if not match:
        return None
    return int(next(g for g in match.groups() if g))


def all_numbers(analysis: Optional[Dict[str, Any]],
                records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """Every track's jersey number status in this video."""
    mapped = IM.mapping(analysis, records)
    return {
        "service_version": SERVICE_VERSION,
        "source": "DETERMINISTIC_REPORT", "model_used": False,
        "video_scoped": True,
        "tracks": [JR.resolve(m) for m in mapped["players"]],
        "rejected_records": mapped["rejected"],
        "rule": NE.EVIDENCE_RULE,
        "not_zero": NE.NOT_ZERO,
        "disclaimer": DISCLAIMER,
        "not_a_person": TIM.NOT_A_PERSON,
    }


def search(analysis: Optional[Dict[str, Any]], number: int,
           records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """Which track, if any, carries this measured jersey number."""
    listing = all_numbers(analysis, records)
    base = {
        "service_version": SERVICE_VERSION,
        "source": "DETERMINISTIC_REPORT", "model_used": False,
        "number": number, "video_scoped": True,
        "rule": NE.EVIDENCE_RULE, "not_zero": NE.NOT_ZERO,
        "disclaimer": DISCLAIMER, "not_a_person": TIM.NOT_A_PERSON,
        "rejected_records": listing["rejected_records"],
    }
    if not listing["tracks"]:
        return {**base, "status": NC.NO_TRACK, "matches": [],
                "message": "Appearance information is not available for this video."}

    matches = [t for t in listing["tracks"]
               if t["status"] == NE.MEASURED and t["value"] == number]
    resolved = NC.resolve_matches(matches, number)
    unread = [t["display_name"] for t in listing["tracks"]
              if t["status"] != NE.MEASURED]
    return {**base, **resolved,
            "tracks_without_a_number": unread,
            "detail": (f"{len(unread)} track(s) in this video have no measured jersey "
                       f"number. {NE.NOT_ZERO}" if unread else None)}


def shirt_color_of_number(analysis: Optional[Dict[str, Any]], number: int,
                          attribute: str = "shirt_color",
                          records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    The multi-step query: number -> track -> clothing colour.

    Every step can refuse, and a refusal stops the chain. The intermediate result is kept
    so a reader can see exactly where the question could not be carried further.
    """
    found = search(analysis, number, records)
    base = {
        "service_version": SERVICE_VERSION,
        "source": "DETERMINISTIC_REPORT", "model_used": False,
        "number": number, "attribute": attribute,
        "steps": ["JERSEY_NUMBER_SEARCH", "TRACK_RESOLUTION", "APPEARANCE_LOOKUP"],
        "number_result": found,
        "disclaimer": DISCLAIMER, "not_a_person": TIM.NOT_A_PERSON,
    }

    if found["status"] == NC.NO_TRACK:
        return {**base, "status": "NUMBER_NOT_FOUND", "value": None,
                "stopped_at": "JERSEY_NUMBER_SEARCH",
                "message": found["message"],
                "detail": found.get("detail")}

    if found["status"] == NC.MULTIPLE_TRACKS:
        return {**base, "status": "AMBIGUOUS_NUMBER", "value": None,
                "stopped_at": "TRACK_RESOLUTION",
                "message": (f"More than one track matches jersey number {number}, so "
                            f"the system cannot determine a single "
                            f"{attribute.replace('_', ' ')}."),
                "candidates": [m["display_name"] for m in found["matches"]]}

    match = found["matches"][0]
    mapped = IM.by_key(analysis, match["player_key"], records)
    attr = ((mapped or {}).get("attributes") or {}).get(attribute) or {}
    if not attr.get("available"):
        return {**base, "status": "ATTRIBUTE_UNAVAILABLE", "value": None,
                "stopped_at": "APPEARANCE_LOOKUP",
                "track": match["display_name"],
                "message": (f"{attr.get('explanation') or 'No value is reported'} for "
                            f"{match['display_name']}'s "
                            f"{attribute.replace('_', ' ')}.")}

    return {**base, "status": "RESOLVED", "value": attr["value"],
            "track": match["display_name"],
            "player_key": match["player_key"],
            "evidence_ids": attr.get("evidence_ids") or [],
            "message": (f"The track associated with the measured jersey number {number} "
                        f"has a measured {attribute.replace('_', ' ')} of "
                        f"{attr['value']}.")}


def lines(result: Dict[str, Any]) -> List[str]:
    out = [result.get("message") or ""]
    if result.get("note"):
        out.append(result["note"])
    if result.get("detail"):
        out.append(result["detail"])
    out.append(result.get("disclaimer") or DISCLAIMER)
    return [ln for ln in out if ln]
