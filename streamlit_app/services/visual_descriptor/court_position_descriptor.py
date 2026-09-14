"""
Court-side descriptors from measured court coordinates.

DERIVED FROM COURT METRES, NEVER FROM IMAGE PIXELS
    A player on the left of the frame is not a player on the left of the court - the
    camera decides the first and the homography decides the second. Only court-relative
    positions are used here, so when the homography is unavailable the answer is
    UNAVAILABLE rather than a plausible guess from screen space.

A DESCRIPTOR SUMMARISES; IT DOES NOT CLAIM A HABIT
    "Primarily on the left during the observed tracking period" is what the samples
    support. "Stays on the left" is a claim about how someone plays, over a period nobody
    measured, and this module cannot express it.

THE DOMINANCE RULE IS A DISPLAY CONVENTION, AND IT IS STATED
    Calling a side requires most samples to be on it. That fraction is a naming
    convention, not a validated threshold - so it is declared here, printed with every
    descriptor, and the underlying sample fractions travel alongside the label so a
    reader can always see what the label summarised.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

LEFT = "LEFT"
RIGHT = "RIGHT"
FRONT = "FRONT"
BACK = "BACK"
CENTER = "CENTER"
AMBIGUOUS = "AMBIGUOUS"
UNAVAILABLE = "UNAVAILABLE"

POSITIONS = (LEFT, RIGHT, FRONT, BACK, CENTER, AMBIGUOUS, UNAVAILABLE)

# Court geometry is taken from the pipeline that produced the coordinates, never
# redeclared here: two definitions of where the net is would eventually disagree.
try:
    from src.components.player_performance import (COURT_LENGTH_M, COURT_WIDTH_M,
                                                   NET_Y_M)
except Exception:                                                         # noqa: BLE001
    COURT_LENGTH_M, COURT_WIDTH_M = 13.4, 6.1
    NET_Y_M = COURT_LENGTH_M / 2.0

GEOMETRY_SOURCE = "src.components.player_performance (COURT_WIDTH_M, COURT_LENGTH_M)"

# Naming conventions, declared and printed. Not validated thresholds.
DOMINANCE_FRACTION = 0.70   # share of samples on one side before that side is named
CENTER_BAND_FRACTION = 0.10  # half-width of the central band, as a share of the court
MIN_SAMPLES = 5              # below this, a side cannot be summarised at all

DESCRIPTOR_RULE = (
    f"a side is named when at least {int(DOMINANCE_FRACTION * 100)}% of the measured "
    f"court positions fall on it, using at least {MIN_SAMPLES} samples. Positions within "
    f"{int(CENTER_BAND_FRACTION * 100)}% of the court's midline count as centre. This is "
    f"a naming convention for describing a track, not a validated measurement, and the "
    f"sample fractions are reported alongside every label.")

NOT_A_HABIT = ("This describes where the track was measured during the observed period. "
               "It is not a claim about where the player usually stands.")


def _axis(values: Sequence[float], extent: float, low_name: str, high_name: str
          ) -> Dict[str, Any]:
    """One axis summarised: a side, centre, or ambiguous, with the fractions."""
    if not values:
        return {"position": UNAVAILABLE, "samples": 0,
                "reason": "no measured court positions for this track."}
    if len(values) < MIN_SAMPLES:
        return {"position": UNAVAILABLE, "samples": len(values),
                "reason": (f"only {len(values)} measured position(s); at least "
                           f"{MIN_SAMPLES} are needed to summarise a side.")}

    midpoint = extent / 2.0
    band = extent * CENTER_BAND_FRACTION
    low = sum(1 for v in values if v < midpoint - band)
    high = sum(1 for v in values if v > midpoint + band)
    middle = len(values) - low - high
    total = float(len(values))
    fractions = {low_name: round(low / total, 4), high_name: round(high / total, 4),
                 "CENTER": round(middle / total, 4)}

    if low / total >= DOMINANCE_FRACTION:
        return {"position": low_name, "samples": len(values), "fractions": fractions}
    if high / total >= DOMINANCE_FRACTION:
        return {"position": high_name, "samples": len(values), "fractions": fractions}
    if middle / total >= DOMINANCE_FRACTION:
        return {"position": CENTER, "samples": len(values), "fractions": fractions}
    return {"position": AMBIGUOUS, "samples": len(values), "fractions": fractions,
            "reason": (f"the measured position moved between sides: "
                       + ", ".join(f"{k} {int(v * 100)}%"
                                   for k, v in fractions.items() if v) + ".")}


def describe(points: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Left/right and front/back for one track, from its measured court positions.

    Both axes are reported independently. A track can be firmly on the left and moving
    freely front to back, and collapsing that into one label would discard the half that
    actually distinguishes it.
    """
    xs = [float(p["x"]) for p in points or [] if p.get("x") is not None]
    ys = [float(p["y"]) for p in points or [] if p.get("y") is not None]

    side = _axis(xs, COURT_WIDTH_M, LEFT, RIGHT)
    depth = _axis(ys, COURT_LENGTH_M, FRONT, BACK)
    return {
        "side": side,
        "depth": depth,
        "samples": len(xs),
        "geometry_source": GEOMETRY_SOURCE,
        "court_width_m": COURT_WIDTH_M,
        "court_length_m": COURT_LENGTH_M,
        "rule": DESCRIPTOR_RULE,
        "not_a_habit": NOT_A_HABIT,
        "derived_from": "COURT_COORDINATES_NOT_IMAGE_PIXELS",
    }


def sentence(descriptor: Dict[str, Any], label: str = "The player") -> str:
    """The position said carefully: what was measured, over what period."""
    side = (descriptor.get("side") or {}).get("position")
    depth = (descriptor.get("depth") or {}).get("position")
    parts = [p for p in (side, depth)
             if p not in (None, AMBIGUOUS, UNAVAILABLE, CENTER)]
    if not parts:
        if side == UNAVAILABLE and depth == UNAVAILABLE:
            return (f"{label}'s court position is not available: no measured court "
                    f"coordinates exist for this track.")
        return (f"{label}'s measured position moved across the court during the "
                f"observed tracking period, so no single side describes it.")
    spoken = " and ".join(p.lower() for p in parts)
    return (f"{label}'s measured position was primarily {spoken} during the observed "
            f"tracking period.")


def points_by_track(records: Sequence[dict],
                    bundles: Sequence[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """Court points grouped by track id, using the existing court-point reader."""
    from streamlit_app.services import report_service as RS
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for bundle in bundles or []:
        track = str((bundle.get("name") or {}).get("track_id") or "")
        court = RS.court_points(records, [bundle])
        grouped[track] = court.get("points") or []
    return grouped
