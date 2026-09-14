"""
Appearance search: find video-scoped tracks by measured clothing colour.

DETERMINISTIC, AND NO MODEL
    "Who is wearing black?" is a lookup over measured attributes. Sending it to a
    language model adds a way to be wrong and nothing else, so this service answers it
    directly and returns `model_used: false`.

TWO MATCHES IS AN ANSWER, NOT A FAILURE
    When two tracks both wore black, the honest result is both of them plus a statement
    that shirt colour cannot separate them. Picking one - by confidence, by track order,
    by anything - would answer a question the evidence does not settle.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services.appearance_search import appearance_query_parser as QP  # noqa: E402
from streamlit_app.services.appearance_search import color_resolver as CR           # noqa: E402
from streamlit_app.services.appearance_search import search_models as SM            # noqa: E402
from streamlit_app.services.identity_mapping import identity_mapping_service as IM  # noqa: E402
from streamlit_app.services.identity_mapping import track_identity_models as TIM    # noqa: E402

SERVICE_VERSION = "appearance_search_service/1"

ATTRIBUTE_LABELS = {"shirt_color": "shirt", "shorts_color": "shorts",
                    "shoe_color": "shoe"}


def search(analysis: Optional[Dict[str, Any]], color: str,
           attribute: str = "shirt_color",
           records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    Every track in THIS video whose measured attribute equals the colour.

    Only MEASURED attributes match. An AMBIGUOUS shirt is not a black shirt that the
    system is unsure about - it is a shirt whose colour the evidence does not settle, and
    counting it as a match would turn a disagreement into a result.
    """
    mapped = IM.mapping(analysis, records)
    resolved = CR.resolve_color(color)
    base: Dict[str, Any] = {
        "service_version": SERVICE_VERSION,
        "source": "DETERMINISTIC_REPORT",
        "model_used": False,
        "query": {"color": color, "attribute": attribute,
                  "resolved_color": resolved.get("resolved")},
        "video_scoped": True,
        "rejected_records": mapped["rejected"],
        "disclaimer": SM.APPEARANCE_DISCLAIMER,
        "not_a_person": TIM.NOT_A_PERSON,
    }

    if not mapped["players"]:
        return {**base, "status": SM.NO_APPEARANCE_DATA, "matches": [],
                "message": "Appearance information is not available for this video.",
                "detail": (f"{mapped['rejected_count']} appearance record(s) exist but "
                           f"were produced from other videos and are not imported."
                           if mapped["rejected_count"] else None)}

    if resolved["status"] != "RESOLVED":
        return {**base, "status": SM.AMBIGUOUS_QUERY, "matches": [],
                "message": resolved.get("reason", "That colour could not be resolved."),
                "candidates": resolved.get("candidates")}

    wanted = resolved["resolved"]
    matches, unavailable = [], []
    for player in mapped["players"]:
        attr = (player.get("attributes") or {}).get(attribute) or {}
        if attr.get("available") and str(attr.get("value")).upper() == wanted:
            matches.append({"player_key": player["player_key"],
                            "display_name": player["display_name"],
                            "track_id": player["track_id"],
                            "value": attr["value"],
                            "status": attr["status"],
                            "observations": attr.get("observations"),
                            "evidence_ids": attr.get("evidence_ids") or []})
        elif not attr.get("available"):
            unavailable.append({"display_name": player["display_name"],
                                "status": attr.get("status"),
                                "explanation": attr.get("explanation")})

    # Deterministic ordering, so the same search always lists the same tracks in the
    # same sequence. Order that drifted would read as changing evidence.
    matches.sort(key=lambda m: m["player_key"])
    label = ATTRIBUTE_LABELS.get(attribute, attribute)

    if not matches:
        return {**base, "status": SM.NO_MATCH, "matches": [],
                "unavailable": unavailable,
                "message": (f"No tracked player in this video has a measured {label} "
                            f"colour of {wanted}."),
                "detail": (f"{len(unavailable)} track(s) have no measured {label} "
                           f"colour." if unavailable else None)}

    if len(matches) == 1:
        return {**base, "status": SM.FOUND_ONE, "matches": matches,
                "unavailable": unavailable,
                "message": (f"The player matching the measured {wanted} {label} colour "
                            f"is {matches[0]['display_name']}.")}

    return {**base, "status": SM.FOUND_MANY, "matches": matches,
            "unavailable": unavailable,
            "message": (f"The system found {len(matches)} tracked players with a "
                        f"measured {label} colour of {wanted}: "
                        + ", ".join(m["display_name"] for m in matches) + "."),
            "ambiguity_note": (f"More than one tracked player matches the measured "
                               f"{label} colour {wanted}. The system cannot determine "
                               f"which person you mean from {label} colour alone.")}


def search_question(analysis: Optional[Dict[str, Any]], question: str,
                    records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """Parse a natural question and run the search."""
    parsed = QP.parse(question)
    if parsed["status"] != "RESOLVED":
        mapped = IM.mapping(analysis, records)
        return {
            "service_version": SERVICE_VERSION,
            "source": "DETERMINISTIC_REPORT", "model_used": False,
            "status": SM.AMBIGUOUS_QUERY, "matches": [], "parsed": parsed,
            "query": {"color": None, "attribute": parsed["garment"]["attribute"]},
            "message": parsed.get("reason") or "That colour could not be resolved.",
            "candidates": (parsed.get("color") or {}).get("candidates"),
            "disclaimer": SM.APPEARANCE_DISCLAIMER,
            "not_a_person": TIM.NOT_A_PERSON,
            "rejected_records": mapped["rejected"],
        }
    out = search(analysis, parsed["color"]["resolved"],
                 parsed["garment"]["attribute"], records)
    out["parsed"] = parsed
    return out


def lines(result: Dict[str, Any]) -> List[str]:
    """The result as sentences, for the chat surface and the report."""
    out = [result.get("message") or ""]
    if result.get("ambiguity_note"):
        out.append(result["ambiguity_note"])
    if result.get("detail"):
        out.append(result["detail"])
    out.append(result.get("disclaimer") or SM.APPEARANCE_DISCLAIMER)
    return [ln for ln in out if ln]
