"""
Conflicts between tracks that carry the same number.

Two tracks reading the same jersey number is not a merge signal. It is either an OCR
error or two players genuinely wearing the same number, and the system cannot tell which.
Either way the answer is both tracks and a statement that no single one is selected -
picking one would be choosing between two explanations on no evidence.
"""
from __future__ import annotations

from typing import Any, Dict, List, Sequence

SINGLE_TRACK = "SINGLE_TRACK"
MULTIPLE_TRACKS = "MULTIPLE_TRACKS"
NO_TRACK = "NO_TRACK"


def resolve_matches(matches: Sequence[Dict[str, Any]], number: int) -> Dict[str, Any]:
    """Which track a number points to, or a refusal naming all candidates."""
    ordered = sorted(matches, key=lambda m: m["player_key"])
    if not ordered:
        return {"status": NO_TRACK, "matches": [], "number": number,
                "message": (f"No track in this video has a measured jersey number of "
                            f"{number}.")}
    if len(ordered) == 1:
        return {"status": SINGLE_TRACK, "matches": ordered, "number": number,
                "message": (f"The track with a measured jersey number of {number} is "
                            f"{ordered[0]['display_name']}.")}
    return {"status": MULTIPLE_TRACKS, "matches": ordered, "number": number,
            "message": (f"More than one track carries evidence for jersey number "
                        f"{number}: "
                        + ", ".join(m["display_name"] for m in ordered) + "."),
            "note": ("No single player is selected. Two tracks reading the same number "
                     "is either an OCR error or two players wearing the same number, "
                     "and the evidence does not distinguish them.")}
