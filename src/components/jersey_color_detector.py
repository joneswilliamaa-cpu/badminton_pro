"""
Garment colour from a masked region, in a controlled vocabulary.

WHY THIS IS NOT "THE DOMINANT PIXEL"
    A torso crop contains skin, court, shadow, racket and whatever is behind the player.
    Taking the modal pixel returns the court about as often as the shirt. So the region is
    masked first - skin removed by an HSV rule, extremes of brightness removed as
    shadow/blowout - and the colour is decided from what survives, with the surviving
    fraction reported so a reader can see how much of the crop actually contributed.

WHY MULTICOLOR IS A REAL ANSWER
    A two-tone jersey has no dominant colour, and picking the larger half is a coin toss
    dressed as a measurement. When no bin holds a clear plurality the answer is
    MULTICOLOR, and when even that is unclear it is AMBIGUOUS.

The same code serves shirt, shorts and shoes; only the region and the strictness differ.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

DETECTOR_VERSION = "garment_color/1"

# The controlled vocabulary. Nothing outside this may be emitted.
COLORS: Tuple[str, ...] = ("BLACK", "WHITE", "RED", "BLUE", "GREEN", "YELLOW",
                           "ORANGE", "PURPLE", "PINK", "GREY", "BROWN")

# Hue bands in OpenCV's 0-179 scale. Red wraps, so it has two bands.
_HUE_BANDS: Tuple[Tuple[str, int, int], ...] = (
    ("RED", 0, 9), ("ORANGE", 10, 20), ("YELLOW", 21, 33), ("GREEN", 34, 85),
    ("BLUE", 86, 125), ("PURPLE", 126, 145), ("PINK", 146, 168), ("RED", 169, 179),
)

# Declared for extraction, never calibrated against a result.
DECLARED = {
    "min_pixels": 60,               # below this a region cannot support a colour claim
    "min_surviving_fraction": 0.15,  # of the region, after masking
    "value_black_max": 55,          # V below this is black regardless of hue
    "value_dark_grey_max": 95,
    "saturation_grey_max": 42,      # S below this is greyscale, not a hue
    "value_white_min": 175,
    "plurality": 0.45,              # winning share needed to name a single colour
    "multicolor_second": 0.25,      # runner-up share that makes it MULTICOLOR
    "skin_hue_lo": 0, "skin_hue_hi": 25,
    "skin_sat_lo": 30, "skin_sat_hi": 165,
    "skin_val_lo": 60,
}
PROVENANCE = "DECLARED_FOR_EXTRACTION_NOT_CALIBRATED"


def _skin_mask(hsv: np.ndarray) -> np.ndarray:
    """
    A coarse skin rule. Coarse is correct here: over-removing costs coverage, which is
    reported, while under-removing puts an arm's colour on the shirt.
    """
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    d = DECLARED
    return ((h >= d["skin_hue_lo"]) & (h <= d["skin_hue_hi"])
            & (s >= d["skin_sat_lo"]) & (s <= d["skin_sat_hi"])
            & (v >= d["skin_val_lo"]))


def _classify_pixels(hsv: np.ndarray) -> np.ndarray:
    """Every surviving pixel to one vocabulary label. Achromatic decided before hue."""
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    d = DECLARED
    out = np.full(h.shape, "", dtype=object)

    black = v <= d["value_black_max"]
    grey = (~black) & (s <= d["saturation_grey_max"]) & (v < d["value_white_min"])
    white = (~black) & (s <= d["saturation_grey_max"]) & (v >= d["value_white_min"])
    out[black] = "BLACK"
    out[grey] = "GREY"
    out[white] = "WHITE"

    chromatic = ~(black | grey | white)
    for name, lo, hi in _HUE_BANDS:
        sel = chromatic & (h >= lo) & (h <= hi)
        out[sel] = name
    # Dark, low-saturation orange/red reads as brown rather than as a bright hue.
    brown = chromatic & (v <= d["value_dark_grey_max"]) & \
        (((h >= 0) & (h <= 20)) | ((h >= 169) & (h <= 179)))
    out[brown] = "BROWN"
    return out


def detect(bgr: Optional[np.ndarray], strict: bool = False) -> Dict[str, Any]:
    """
    One region's colour, with the coverage that produced it.

    `strict` raises the evidence bar for small, frequently occluded regions - shoes. The
    same code with a higher bar is preferable to a second implementation that could drift.
    """
    d = dict(DECLARED)
    if strict:
        d["min_pixels"] = 120
        d["min_surviving_fraction"] = 0.30
        d["plurality"] = 0.60

    if bgr is None or not getattr(bgr, "size", 0):
        return {"value": None, "status": "UNAVAILABLE", "confidence": None,
                "reason": "no pixels", "detector_version": DETECTOR_VERSION,
                "strict": strict}
    total = int(bgr.shape[0] * bgr.shape[1])
    if total < d["min_pixels"]:
        return {"value": None, "status": "UNAVAILABLE", "confidence": None,
                "reason": f"region too small ({total} px, need {d['min_pixels']})",
                "detector_version": DETECTOR_VERSION, "strict": strict}
    try:
        import cv2
        hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    except Exception as exc:                                              # noqa: BLE001
        return {"value": None, "status": "UNAVAILABLE", "confidence": None,
                "reason": f"colour conversion failed: {type(exc).__name__}",
                "detector_version": DETECTOR_VERSION, "strict": strict}

    v = hsv[..., 2]
    keep = ~_skin_mask(hsv)
    keep &= (v > 12) & (v < 245)          # drop crushed shadow and blown highlight
    surviving = int(keep.sum())
    fraction = surviving / max(1, total)

    if surviving < d["min_pixels"] or fraction < d["min_surviving_fraction"]:
        return {"value": None, "status": "UNAVAILABLE", "confidence": None,
                "reason": (f"only {surviving} px ({fraction:.0%}) survived masking; "
                           f"skin, shadow and background were removed and too little "
                           f"garment remained"),
                "surviving_pixels": surviving, "surviving_fraction": round(fraction, 4),
                "detector_version": DETECTOR_VERSION, "strict": strict}

    labels = _classify_pixels(hsv)[keep]
    names, counts = np.unique(labels.astype(str), return_counts=True)
    order = np.argsort(-counts)
    names, counts = names[order], counts[order]
    shares = counts / counts.sum()
    top, top_share = str(names[0]), float(shares[0])
    second_share = float(shares[1]) if len(shares) > 1 else 0.0
    hist = {str(n): round(float(s), 4) for n, s in zip(names[:6], shares[:6])}

    if top_share >= d["plurality"] and second_share < d["multicolor_second"]:
        return {"value": top, "status": "MEASURED",
                "confidence": round(min(0.99, top_share), 4),
                "histogram": hist, "surviving_pixels": surviving,
                "surviving_fraction": round(fraction, 4),
                "detector_version": DETECTOR_VERSION, "strict": strict}
    if top_share + second_share >= 0.55 and second_share >= d["multicolor_second"]:
        return {"value": "MULTICOLOR", "status": "MEASURED",
                "confidence": round(min(0.99, top_share + second_share), 4),
                "histogram": hist, "surviving_pixels": surviving,
                "surviving_fraction": round(fraction, 4),
                "components": [str(names[0]), str(names[1])],
                "reason": "no single colour holds a plurality; naming one would be a "
                          "coin toss dressed as a measurement",
                "detector_version": DETECTOR_VERSION, "strict": strict}
    return {"value": None, "status": "AMBIGUOUS", "confidence": None,
            "histogram": hist, "surviving_pixels": surviving,
            "surviving_fraction": round(fraction, 4),
            "candidates": [str(n) for n in names[:3]],
            "reason": f"no colour reached the {d['plurality']:.0%} plurality "
                      f"(top {top} at {top_share:.0%})",
            "detector_version": DETECTOR_VERSION, "strict": strict}


def aggregate(observations: Sequence[Dict[str, Any]],
              min_observations: int = 3,
              agreement: float = 0.60) -> Dict[str, Any]:
    """
    Combine per-frame colours into one answer for a track.

    Deterministic: sorted counting, no sampling, no recency weighting. Agreement across
    frames raises CONFIDENCE in the measurement and never its STATUS - forty frames
    agreeing shows the extractor is stable, not that it is right.
    """
    measured = [o for o in observations if o.get("status") == "MEASURED"
                and o.get("value")]
    if not measured:
        reasons = sorted({str(o.get("reason") or o.get("status"))
                          for o in observations})[:3]
        return {"value": None, "status": "UNAVAILABLE", "confidence": None,
                "observations": len(observations), "measured_observations": 0,
                "reason": ("no frame produced a usable colour"
                           + (f" ({'; '.join(reasons)})" if reasons else "")),
                "detector_version": DETECTOR_VERSION}
    if len(measured) < min_observations:
        return {"value": None, "status": "AMBIGUOUS", "confidence": None,
                "observations": len(observations),
                "measured_observations": len(measured),
                "candidates": sorted({str(o["value"]) for o in measured}),
                "reason": (f"only {len(measured)} usable observation(s); "
                           f"{min_observations} are required before a colour is named"),
                "detector_version": DETECTOR_VERSION}

    counts: Dict[str, int] = {}
    conf: Dict[str, List[float]] = {}
    for o in measured:
        v = str(o["value"])
        counts[v] = counts.get(v, 0) + 1
        conf.setdefault(v, []).append(float(o.get("confidence") or 0.0))
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    top, top_n = ranked[0]
    share = top_n / len(measured)

    if share >= agreement:
        return {"value": top, "status": "MEASURED",
                "confidence": round(min(0.99, share * (sum(conf[top]) / len(conf[top]))),
                                    4),
                "observations": len(observations),
                "measured_observations": len(measured),
                "agreement": round(share, 4),
                "distribution": {k: v for k, v in ranked},
                "aggregation": "DETERMINISTIC_MAJORITY_WITH_AGREEMENT_FLOOR",
                "status_note": "agreement raises confidence in the measurement, never its "
                               "status. Frames agreeing shows the extractor is stable.",
                "detector_version": DETECTOR_VERSION}
    return {"value": None, "status": "AMBIGUOUS", "confidence": None,
            "observations": len(observations), "measured_observations": len(measured),
            "agreement": round(share, 4),
            "distribution": {k: v for k, v in ranked},
            "candidates": [k for k, _ in ranked[:3]],
            "reason": f"observations disagree; the most common colour holds only "
                      f"{share:.0%}, below the {agreement:.0%} floor",
            "detector_version": DETECTOR_VERSION}
