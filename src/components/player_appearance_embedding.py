"""
Appearance embedding for track association.

WHAT THIS IS, STATED PLAINLY
    A deterministic colour-structure descriptor: HSV histograms over horizontal bands of
    the crop. It is NOT a learned person re-identification model. No re-ID network is
    installed here, and calling a colour histogram an "appearance embedding" without
    saying so would let a reader assume a capability that does not exist.

    `embedding_kind` therefore reports COLOR_HISTOGRAM_NOT_LEARNED_REID on every vector,
    and it survives into every artefact that stores one.

WHAT IT MAY BE USED FOR
    Track consistency, appearance similarity and re-identification SUPPORT within one
    video. Two crops of the same player in the same kit under the same lighting will score
    highly; so will two different players in the same team kit, which is exactly the limit
    a colour descriptor has and a learned model would not.

WHAT IT IS NOT
    Not identity proof. Not biometric identification. Not usable to recognise a person
    outside this match. Those are recorded as prohibitions on the vector itself, because
    the constraint has to travel with the data.
"""
from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

EMBEDDING_VERSION = "appearance_color_histogram/1"
EMBEDDING_KIND = "COLOR_HISTOGRAM_NOT_LEARNED_REID"

# Declared structure. Changing any of these changes the embedding, which is why the
# version and a digest of the configuration travel with every vector.
DECLARED = {
    "bands": 4,            # horizontal bands: head/torso/hips/legs, roughly
    "hue_bins": 12,
    "saturation_bins": 3,
    "value_bins": 3,
    "min_pixels": 60,
}
DIMENSION = DECLARED["bands"] * DECLARED["hue_bins"] * \
    DECLARED["saturation_bins"] * DECLARED["value_bins"]

PROHIBITED_USES = (
    "identity proof",
    "biometric identification",
    "recognising a person outside this match",
    "cross-video association without explicit authorisation",
)


def config_digest() -> str:
    import json
    return hashlib.sha256(
        json.dumps({"v": EMBEDDING_VERSION, **DECLARED},
                   sort_keys=True).encode()).hexdigest()[:16]


def embed(bgr: Optional[np.ndarray]) -> Dict[str, Any]:
    """
    One crop to one vector. Deterministic: same pixels, same vector, always.

    Returns UNAVAILABLE rather than a zero vector when there is nothing to describe. A
    zero vector is a point in the space and would be "similar" to other zero vectors,
    silently associating two tracks that were both simply unreadable.
    """
    if bgr is None or not getattr(bgr, "size", 0):
        return {"vector": None, "status": "UNAVAILABLE",
                "reason": "no pixels", "embedding_version": EMBEDDING_VERSION,
                "embedding_kind": EMBEDDING_KIND}
    h, w = bgr.shape[:2]
    if h * w < DECLARED["min_pixels"]:
        return {"vector": None, "status": "UNAVAILABLE",
                "reason": f"crop too small ({h * w} px)",
                "embedding_version": EMBEDDING_VERSION,
                "embedding_kind": EMBEDDING_KIND}
    try:
        import cv2
        hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    except Exception as exc:                                              # noqa: BLE001
        return {"vector": None, "status": "UNAVAILABLE",
                "reason": f"colour conversion failed: {type(exc).__name__}",
                "embedding_version": EMBEDDING_VERSION,
                "embedding_kind": EMBEDDING_KIND}

    bands = DECLARED["bands"]
    hb, sb, vb = (DECLARED["hue_bins"], DECLARED["saturation_bins"],
                  DECLARED["value_bins"])
    step = max(1, h // bands)
    parts: List[np.ndarray] = []
    for b in range(bands):
        y0 = b * step
        y1 = h if b == bands - 1 else min(h, (b + 1) * step)
        band = hsv[y0:y1]
        if band.size == 0:
            parts.append(np.zeros(hb * sb * vb, dtype=np.float64))
            continue
        hh = np.clip((band[..., 0].astype(np.int32) * hb) // 180, 0, hb - 1)
        ss = np.clip((band[..., 1].astype(np.int32) * sb) // 256, 0, sb - 1)
        vv = np.clip((band[..., 2].astype(np.int32) * vb) // 256, 0, vb - 1)
        idx = (hh * sb * vb) + (ss * vb) + vv
        hist = np.bincount(idx.ravel(), minlength=hb * sb * vb).astype(np.float64)
        total = hist.sum()
        parts.append(hist / total if total else hist)
    vec = np.concatenate(parts)
    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec = vec / norm

    rounded = [round(float(x), 6) for x in vec]   # rounded so the digest is stable
    return {
        "vector": rounded,
        "status": "MEASURED",
        "embedding_version": EMBEDDING_VERSION,
        "embedding_kind": EMBEDDING_KIND,
        "embedding_dimension": len(rounded),
        "model_digest": config_digest(),
        "embedding_digest": hashlib.sha256(
            ",".join(f"{x:.6f}" for x in rounded).encode()).hexdigest()[:16],
        "prohibited_uses": list(PROHIBITED_USES),
        "kind_note": ("a colour-structure descriptor, not a learned re-identification "
                      "embedding. Two players in the same team kit will score highly, "
                      "which is the limit of what colour can tell you."),
    }


def similarity(a: Sequence[float], b: Sequence[float]) -> Optional[float]:
    """Cosine similarity. None when either vector is missing, never a default of 0."""
    if not a or not b or len(a) != len(b):
        return None
    va, vb = np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64)
    na, nb = float(np.linalg.norm(va)), float(np.linalg.norm(vb))
    if na == 0 or nb == 0:
        return None
    return round(float(np.dot(va, vb) / (na * nb)), 6)


def aggregate(embeddings: Sequence[Dict[str, Any]],
              max_retained: int = 32) -> Dict[str, Any]:
    """
    One representative vector per track, from a BOUNDED sample.

    The buffer has a hard cap: an unbounded list of per-frame vectors is a memory leak
    with a respectable name. The retained sample is taken deterministically (evenly
    spaced across what arrived) so two runs of the same video aggregate identically.
    """
    usable = [e for e in embeddings if e.get("status") == "MEASURED" and e.get("vector")]
    if not usable:
        return {"vector": None, "status": "UNAVAILABLE",
                "observations": len(embeddings), "used": 0,
                "reason": "no usable embedding was produced for this track",
                "embedding_version": EMBEDDING_VERSION,
                "embedding_kind": EMBEDDING_KIND}
    if len(usable) > max_retained:
        step = len(usable) / max_retained
        usable = [usable[int(i * step)] for i in range(max_retained)]

    mat = np.asarray([e["vector"] for e in usable], dtype=np.float64)
    mean = mat.mean(axis=0)
    norm = float(np.linalg.norm(mean))
    if norm > 0:
        mean = mean / norm
    rounded = [round(float(x), 6) for x in mean]

    sims = [similarity(e["vector"], rounded) for e in usable]
    sims = [s for s in sims if s is not None]
    return {
        "vector": rounded,
        "status": "MEASURED",
        "observations": len(embeddings),
        "used": len(usable),
        "max_retained": max_retained,
        "internal_consistency": (round(sum(sims) / len(sims), 4) if sims else None),
        "embedding_version": EMBEDDING_VERSION,
        "embedding_kind": EMBEDDING_KIND,
        "embedding_dimension": len(rounded),
        "model_digest": config_digest(),
        "embedding_digest": hashlib.sha256(
            ",".join(f"{x:.6f}" for x in rounded).encode()).hexdigest()[:16],
        "prohibited_uses": list(PROHIBITED_USES),
        "aggregation": "DETERMINISTIC_EVENLY_SPACED_SAMPLE_THEN_MEAN",
        "bounded_note": (f"at most {max_retained} vectors are retained per track. An "
                         f"unbounded per-frame buffer is a memory leak with a "
                         f"respectable name."),
    }
