"""
Shorts colour, from the pose-derived lower-body region.

WHY THIS IS A THIN WRAPPER AND NOT A SECOND IMPLEMENTATION
    Shorts colour is the same measurement as shirt colour over a different region. Writing
    it twice would give two masking rules that drift apart, and the first symptom would be
    a shirt and shorts disagreeing about the same fabric. So the extraction lives in
    `jersey_color_detector` and this module supplies the region and the strictness.

WHAT IT MUST NOT CONFUSE
    Skin is removed by the shared mask. Court and socks are excluded by the REGION: hips
    to knees, from pose, never a fixed fraction of the box. A lunging player's box-derived
    "lower body" is frequently court, and court is green or blue often enough to look like
    a plausible answer.
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Sequence

import numpy as np

from src.components import jersey_color_detector as GC

DETECTOR_VERSION = "shorts_color/1"

# Shorts sit between hips and knees and are usually a solid colour, so the shirt bar is
# appropriate. Shoes are the region that needs a stricter one.
MIN_OBSERVATIONS = 3
AGREEMENT = 0.60


def detect(lower_body_bgr: Optional[np.ndarray]) -> Dict[str, Any]:
    out = GC.detect(lower_body_bgr, strict=False)
    out["detector_version"] = DETECTOR_VERSION
    out["region"] = "LOWER_BODY_HIPS_TO_KNEES"
    if out.get("status") == "UNAVAILABLE":
        out.setdefault("reason", "insufficient segmentation")
        out["region_note"] = ("the region is taken from pose keypoints. Where they were "
                              "absent the box fallback was used, and a lunging player's "
                              "box-derived lower body is frequently court.")
    return out


def aggregate(observations: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    out = GC.aggregate(observations, min_observations=MIN_OBSERVATIONS,
                       agreement=AGREEMENT)
    out["detector_version"] = DETECTOR_VERSION
    return out
