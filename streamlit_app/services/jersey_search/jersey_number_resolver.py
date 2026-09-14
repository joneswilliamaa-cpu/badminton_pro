"""
Reading a jersey number off an appearance record, under the evidence rules.

The record may already carry an aggregated value. That value is re-checked here against
the same rules rather than trusted, so a number that reached the record by a weaker path
is still refused at the point of display.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services.jersey_search import number_evidence as NE   # noqa: E402


def resolve(mapping: Dict[str, Any]) -> Dict[str, Any]:
    """
    The jersey number for one mapped track, with its evidence and status.

    Absence is the expected outcome for badminton and is reported as such - never as 0.
    """
    attr = (mapping.get("attributes") or {}).get("jersey_number") or {}
    status = str(attr.get("status") or NE.UNAVAILABLE).upper()
    observations = attr.get("observations")

    base = {
        "player_key": mapping.get("player_key"),
        "display_name": mapping.get("display_name"),
        "track_id": mapping.get("track_id"),
        "video_id": mapping.get("video_id"),
        "rule": NE.EVIDENCE_RULE,
        "not_zero": NE.NOT_ZERO,
        "evidence_ids": attr.get("evidence_ids") or [],
        "extraction_method": attr.get("extraction_method"),
        "source_frame_range": attr.get("source_frame_range"),
    }

    if not attr.get("available") or attr.get("value") is None:
        return {**base, "value": None, "status": status,
                "observations": observations,
                "explanation": (attr.get("explanation") or NE.NO_NUMBER_MESSAGE)}

    # A value is present. Re-check the observation count before showing it: a number
    # backed by fewer frames than the rule requires is refused here even if an earlier
    # stage accepted it.
    if observations is not None and int(observations) < NE.MIN_OBSERVATIONS:
        return {**base, "value": None, "status": NE.UNAVAILABLE,
                "observations": observations,
                "explanation": (f"a value was aggregated from {observations} "
                                f"observation(s), fewer than the {NE.MIN_OBSERVATIONS} "
                                f"required. A single frame is never sufficient.")}

    return {**base, "value": attr["value"], "status": NE.MEASURED,
            "observations": observations, "confidence": attr.get("confidence"),
            "explanation": None}
