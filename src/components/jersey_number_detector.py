"""
Jersey number extraction, with real OCR and an honest refusal when there is none.

A DOMAIN FACT THAT SHAPES EVERYTHING BELOW
    Badminton players do not generally wear numbered jerseys. Football, basketball and
    rugby do; badminton kit is typically unnumbered, sometimes carrying a name or a
    sponsor instead. On badminton footage this detector will return UNAVAILABLE on almost
    every track, and that is the CORRECT answer rather than a failure to extract.

    That matters because a number detector that wants to find numbers will find them:
    sponsor text, court markings and shirt seams all produce plausible digits. The bar
    here is set on the assumption that most crops contain no number at all.

NEVER FROM ONE FRAME
    A single 0.42-confidence "18" is not a jersey number. Observations are collected per
    frame and aggregated over a bounded window, and a number is named only when enough
    frames agree. Disagreement returns AMBIGUOUS with the candidates, because "18 or 16"
    is far more useful to a reader than a majority vote that hides the disagreement.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

DETECTOR_VERSION = "jersey_number/1"

# Declared for extraction, never calibrated against a result.
DECLARED = {
    "min_crop_width": 32,
    "min_crop_height": 32,
    "min_ocr_confidence": 0.40,      # per-observation floor
    "min_observations": 3,           # never a number from one frame
    "agreement": 0.60,               # share of agreeing observations required
    "max_digits": 2,                 # badminton/most sports; 3 would admit noise
    "upscale_to": 128,               # small crops are upscaled before OCR
}
PROVENANCE = "DECLARED_FOR_EXTRACTION_NOT_CALIBRATED"

_DIGITS = re.compile(r"\d{1,3}")

_READER = {"obj": None, "tried": False, "error": None}


def ocr_backend() -> Dict[str, Any]:
    """
    Which OCR is available, if any. Never downloads at probe time.

    A missing backend is a measured state: every number becomes UNAVAILABLE with the
    reason attached, and nothing is guessed from pixel heuristics.
    """
    if _READER["tried"]:
        return {"available": _READER["obj"] is not None, "backend": "easyocr",
                "error": _READER["error"]}
    _READER["tried"] = True
    try:
        import easyocr
        import torch
        _READER["obj"] = easyocr.Reader(
            ["en"], gpu=bool(torch.cuda.is_available()), verbose=False)
        return {"available": True, "backend": "easyocr",
                "gpu": bool(torch.cuda.is_available())}
    except Exception as exc:                                              # noqa: BLE001
        _READER["error"] = f"{type(exc).__name__}: {exc}"[:200]
        return {"available": False, "backend": "easyocr", "error": _READER["error"]}


def detect(torso_bgr: Optional[np.ndarray]) -> Dict[str, Any]:
    """
    Read digits from one torso crop.

    Returns the RAW observation. It is never a jersey number on its own, however confident:
    a number is a temporal conclusion, and this is one frame's evidence toward it.
    """
    if torso_bgr is None or not getattr(torso_bgr, "size", 0):
        return {"value": None, "status": "UNAVAILABLE", "confidence": None,
                "reason": "no crop", "detector_version": DETECTOR_VERSION}
    h, w = torso_bgr.shape[:2]
    if w < DECLARED["min_crop_width"] or h < DECLARED["min_crop_height"]:
        return {"value": None, "status": "UNAVAILABLE", "confidence": None,
                "reason": f"crop too small for OCR ({w}x{h})",
                "detector_version": DETECTOR_VERSION}

    backend = ocr_backend()
    if not backend.get("available"):
        return {"value": None, "status": "UNAVAILABLE", "confidence": None,
                "reason": (f"no OCR backend: {backend.get('error')}. Numbers are not "
                           f"guessed from pixel heuristics."),
                "ocr_backend": backend, "detector_version": DETECTOR_VERSION}

    try:
        import cv2
        img = torso_bgr
        # Upscale small crops: OCR on a 40px-tall torso reads noise.
        if max(h, w) < DECLARED["upscale_to"]:
            scale = DECLARED["upscale_to"] / max(1, max(h, w))
            img = cv2.resize(img, None, fx=scale, fy=scale,
                             interpolation=cv2.INTER_CUBIC)
        results = _READER["obj"].readtext(img, allowlist="0123456789", detail=1,
                                          paragraph=False)
    except Exception as exc:                                              # noqa: BLE001
        return {"value": None, "status": "UNAVAILABLE", "confidence": None,
                "reason": f"OCR failed: {type(exc).__name__}",
                "detector_version": DETECTOR_VERSION}

    candidates: List[Tuple[int, float]] = []
    for item in results or []:
        try:
            _box, text, conf = item[0], str(item[1]), float(item[2])
        except (IndexError, TypeError, ValueError):
            continue
        for m in _DIGITS.findall(text):
            if len(m) > DECLARED["max_digits"]:
                continue
            candidates.append((int(m), conf))

    if not candidates:
        return {"value": None, "status": "UNAVAILABLE", "confidence": None,
                "reason": "no digits found in this crop",
                "ocr_regions": len(results or []),
                "detector_version": DETECTOR_VERSION}

    candidates.sort(key=lambda c: (-c[1], c[0]))
    value, conf = candidates[0]
    if conf < DECLARED["min_ocr_confidence"]:
        return {"value": None, "status": "UNAVAILABLE", "confidence": None,
                "reason": (f"best digit {value} at {conf:.2f} is below the "
                           f"{DECLARED['min_ocr_confidence']} floor"),
                "rejected_candidates": [{"value": v, "confidence": round(c, 4)}
                                        for v, c in candidates[:4]],
                "detector_version": DETECTOR_VERSION}
    return {"value": int(value), "status": "OBSERVED", "confidence": round(conf, 4),
            "all_candidates": [{"value": v, "confidence": round(c, 4)}
                               for v, c in candidates[:4]],
            "observation_note": "a single-frame observation, not a jersey number",
            "detector_version": DETECTOR_VERSION}


def aggregate(observations: Sequence[Dict[str, Any]],
              min_observations: int = DECLARED["min_observations"],
              agreement: float = DECLARED["agreement"]) -> Dict[str, Any]:
    """
    Turn per-frame observations into a number, or refuse.

    NOT a majority vote. When observations disagree - 18, 16, 18 - the majority is 18 with
    two of three, and returning it would hide that the extractor read a different number
    on a third of the frames it could read at all. Below the agreement floor the answer is
    AMBIGUOUS, carrying every candidate.
    """
    seen = [o for o in observations
            if o.get("status") == "OBSERVED" and o.get("value") is not None]
    if not seen:
        reasons = sorted({str(o.get("reason") or "")[:60] for o in observations
                          if o.get("reason")})[:2]
        return {"value": None, "status": "UNAVAILABLE", "confidence": None,
                "observations": len(observations), "usable_observations": 0,
                "reason": ("no frame produced a readable number"
                           + (f" ({'; '.join(reasons)})" if reasons else "")),
                "domain_note": ("badminton kit is typically unnumbered, so UNAVAILABLE is "
                                "the expected result on this sport rather than a "
                                "failure to extract"),
                "detector_version": DETECTOR_VERSION}
    if len(seen) < min_observations:
        return {"value": None, "status": "AMBIGUOUS", "confidence": None,
                "observations": len(observations), "usable_observations": len(seen),
                "candidates": sorted({int(o["value"]) for o in seen}),
                "reason": (f"only {len(seen)} readable observation(s); "
                           f"{min_observations} are required. A number from one frame is "
                           f"not a jersey number."),
                "detector_version": DETECTOR_VERSION}

    counts: Dict[int, int] = {}
    confs: Dict[int, List[float]] = {}
    for o in seen:
        v = int(o["value"])
        counts[v] = counts.get(v, 0) + 1
        confs.setdefault(v, []).append(float(o.get("confidence") or 0.0))
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    top, n = ranked[0]
    share = n / len(seen)

    if share >= agreement:
        mean_conf = sum(confs[top]) / len(confs[top])
        return {"value": int(top), "status": "MEASURED",
                "confidence": round(min(0.99, share * mean_conf), 4),
                "observations": len(observations), "usable_observations": len(seen),
                "agreement": round(share, 4),
                "distribution": {int(k): int(v) for k, v in ranked},
                "aggregation": "DETERMINISTIC_AGREEMENT_FLOOR",
                "status_note": ("MEASURED, not VALIDATED. Frames agreeing shows the "
                                "extractor is consistent; only a human label shows it is "
                                "right."),
                "detector_version": DETECTOR_VERSION}
    return {"value": None, "status": "AMBIGUOUS", "confidence": None,
            "observations": len(observations), "usable_observations": len(seen),
            "agreement": round(share, 4),
            "distribution": {int(k): int(v) for k, v in ranked},
            "candidates": [int(k) for k, _ in ranked],
            "reason": (f"observations disagree; the most common reading holds only "
                       f"{share:.0%}, below the {agreement:.0%} floor. Taking the "
                       f"majority would hide that a different number was read on the "
                       f"rest."),
            "detector_version": DETECTOR_VERSION}
