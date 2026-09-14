"""
Shoe colour, and mostly the refusal to give one.

WHY THIS IS THE MOST CONSERVATIVE DETECTOR HERE
    Shoes are small, fast, low in the frame, frequently occluded by the other foot, and
    sit directly against the court. Every one of those makes a wrong answer easy and a
    right one hard, and the failure is invisible: "BLACK shoes" on a player wearing white
    shoes over a dark court line reads exactly like a measurement.

    So the bar is raised on all three axes - more pixels, more surviving fraction after
    masking, a larger plurality - and the region is taken ONLY from ankle keypoints. There
    is deliberately no box-fraction fallback: the bottom eighth of a bounding box is court
    at least as often as it is shoe, and a fallback here would manufacture exactly the
    confident error this component exists to avoid.

    UNAVAILABLE is the expected outcome on most footage. That is the correct answer, not a
    gap.
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Sequence

import numpy as np

from src.components import jersey_color_detector as GC

DETECTOR_VERSION = "shoe_color/1"

# Stricter than shorts on every axis, and requiring more agreeing frames.
MIN_OBSERVATIONS = 5
AGREEMENT = 0.70


def detect(shoe_bgr: Optional[np.ndarray], region_method: str = "") -> Dict[str, Any]:
    """Shoe colour from an ankle-derived region only. Any other region is refused."""
    if region_method and not str(region_method).startswith("POSE_"):
        return {"value": None, "status": "UNAVAILABLE", "confidence": None,
                "detector_version": DETECTOR_VERSION,
                "region": region_method,
                "reason": ("shoe colour is read only from an ankle-derived region. The "
                           "bottom of a bounding box is court at least as often as it is "
                           "shoe, and a fallback here would manufacture a confident "
                           "error.")}
    out = GC.detect(shoe_bgr, strict=True)
    out["detector_version"] = DETECTOR_VERSION
    out["region"] = region_method or "POSE_BELOW_ANKLES"
    out["conservatism_note"] = ("shoes are small, fast and sit against the court, so the "
                                "evidence bar is deliberately higher than for shirt or "
                                "shorts. UNAVAILABLE is the expected outcome on most "
                                "footage.")
    return out


def aggregate(observations: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    out = GC.aggregate(observations, min_observations=MIN_OBSERVATIONS,
                       agreement=AGREEMENT)
    out["detector_version"] = DETECTOR_VERSION
    return out
