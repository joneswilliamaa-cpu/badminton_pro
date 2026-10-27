"""
Shoe colour and appearance - SUPPORTING evidence only.

Regions: a small square around each ankle keypoint (COCO left/right ankle from the pose layer,
the same anchoring as the existing lower-body channel), kept separately for the left and the
right foot. Without a reliable ankle keypoint there is no region: a guessed foot is not a foot.

Per region (`describe`):
  * quality floor - side >= min_patch_px, Laplacian sharpness >= min_sharpness, overlap with
    any OTHER person's box <= max_overlap (a crossing opponent's shoe is not this player's);
  * grey-world white balance from the WHOLE FRAME (gains clipped to [0.5, 2]; the player's
    own box is no reference - a saturated shirt would dominate it), so a warmer camera or
    venue light does not read as a different shoe;
  * the court: pixels whose chroma lies within `floor_delta` of the floor's median chroma
    (a band just below the player's box) are removed - court colour and reflections are not
    shoe colour; a region left with < min_shoe_fraction shoe pixels is LOW_QUALITY;
  * descriptor: an 8x8 chroma (Lab a, b) distribution, three dominant colours (k-means on
    Lab, with weights) and the median lightness.
Per identity piece (`aggregate`): one vote per independent view; MEASURED with >= min_views
views. `similarity` is the histogram intersection (0..1). Shoe evidence never identifies
anyone by itself; fusion only lets it SUPPORT or CONTRADICT another cue's hypothesis.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from src.identity.hybrid.cues import common as C

BINS = 8


def regions(box, legs, h: float) -> Dict[str, List[float]]:
    """{"left"|"right": [x1, y1, x2, y2]} around each reliable ankle keypoint."""
    if legs is None:
        return {}
    x1b, y1b, x2b, y2b = [float(v) for v in box]
    out = {}
    for side, A in (("left", legs[4]), ("right", legs[5])):
        if A is None:
            continue
        out[side] = [A[0] - 0.06 * h, A[1] - 0.01 * h, A[0] + 0.06 * h,
                     min(A[1] + 0.05 * h, y2b + 0.01 * h)]
    return out


def _clip(img, r):
    H, W = img.shape[:2]
    x1, y1 = int(max(0, math.floor(r[0]))), int(max(0, math.floor(r[1])))
    x2, y2 = int(min(W, math.ceil(r[2]))), int(min(H, math.ceil(r[3])))
    if x2 <= x1 or y2 <= y1:
        return None
    return img[y1:y2, x1:x2]


def _overlap(r, other) -> float:
    ix = max(0.0, min(r[2], other[2]) - max(r[0], other[0]))
    iy = max(0.0, min(r[3], other[3]) - max(r[1], other[1]))
    a = max(1e-9, (r[2] - r[0]) * (r[3] - r[1]))
    return ix * iy / a


def gray_world_gains(person_bgr) -> np.ndarray:
    m = person_bgr.reshape(-1, 3).astype(np.float64).mean(axis=0)
    g = float(m.mean()) / np.maximum(m, 1e-6)
    return np.clip(g, 0.5, 2.0)


def _lab(bgr, gains) -> np.ndarray:
    import cv2
    x = np.clip(bgr.astype(np.float64) * gains, 0, 255).astype(np.uint8)
    return cv2.cvtColor(x, cv2.COLOR_BGR2LAB).reshape(-1, 3).astype(np.float64)


def describe(frame_bgr, box, legs, other_boxes: Sequence, cfg: Dict[str, Any]
             ) -> Dict[str, Any]:
    """One keyframe -> {"state", "sides": {"left"|"right": {...}}, "reasons"}. Never raises
    on bad input; an unusable foot is reported, never filled in."""
    import cv2
    out: Dict[str, Any] = {"sides": {}, "reasons": []}
    try:
        x1b, y1b, x2b, y2b = [float(v) for v in box]
        h = y2b - y1b
        img = np.asarray(frame_bgr)
        if img.ndim != 3 or img.shape[2] != 3 or h <= 0:
            out.update(state=C.LOW_QUALITY, reasons=["INVALID_FRAME_OR_BOX"])
            return out
        regs = regions(box, legs, h)
        if not regs:
            out.update(state=C.NOT_VISIBLE, reasons=["NO_RELIABLE_ANKLE_KEYPOINT"])
            return out
        person = _clip(img, [x1b, y1b, x2b, y2b])
        if person is None or person.size == 0:
            out.update(state=C.LOW_QUALITY, reasons=["PERSON_CROP_EMPTY"])
            return out
        gains = gray_world_gains(img[::8, ::8])
        floor = _clip(img, [x1b, y2b + 0.01 * h, x2b, y2b + 0.07 * h])
        floor_ab = None
        if floor is not None and floor.size >= 30:
            floor_ab = np.median(_lab(floor, gains)[:, 1:], axis=0)
        for side, r in regs.items():
            why = None
            patch = _clip(img, r)
            if patch is None or min(patch.shape[:2]) < int(cfg["min_patch_px"]):
                why = "TOO_SMALL"
            elif max((_overlap(r, o) for o in other_boxes), default=0.0) > \
                    float(cfg["max_overlap"]):
                why = "OVERLAPS_ANOTHER_PERSON"
            else:
                g = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
                sharp = float(cv2.Laplacian(g, cv2.CV_64F).var())
                if sharp < float(cfg["min_sharpness"]):
                    why = "BLURRED"
            if why:
                out["sides"][side] = {"state": C.LOW_QUALITY, "why": why}
                continue
            lab = _lab(patch, gains)
            keep = np.ones(len(lab), bool)
            if floor_ab is not None:
                keep &= np.linalg.norm(lab[:, 1:] - floor_ab, axis=1) > float(cfg["floor_delta"])
            if keep.mean() < float(cfg["min_shoe_fraction"]):
                out["sides"][side] = {"state": C.LOW_QUALITY, "why": "MOSTLY_FLOOR",
                                      "shoe_fraction": round(float(keep.mean()), 3)}
                continue
            px = lab[keep]
            hist, _, _ = np.histogram2d(px[:, 1], px[:, 2], bins=BINS,
                                        range=[[0, 256], [0, 256]])
            hist = hist.flatten() / max(1.0, hist.sum())
            k = min(3, len(px))
            crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0)
            _, lbl, centers = cv2.kmeans(px.astype(np.float32), k, None, crit, 2,
                                         cv2.KMEANS_PP_CENTERS)
            wts = np.bincount(lbl.flatten(), minlength=k) / float(len(lbl))
            dom = sorted(([round(float(c[0]), 1), round(float(c[1]), 1),
                           round(float(c[2]), 1), round(float(w), 3)]
                          for c, w in zip(centers, wts)), key=lambda d: -d[3])
            out["sides"][side] = {"state": C.MEASURED, "rect": [round(v, 1) for v in r],
                                  "px": int(len(px)), "sharpness": round(sharp, 1),
                                  "shoe_fraction": round(float(keep.mean()), 3),
                                  "chroma_hist": [round(float(v), 5) for v in hist],
                                  "dominant_lab": dom,
                                  "median_L": round(float(np.median(px[:, 0])), 1)}
        ok = [s for s in out["sides"].values() if s["state"] == C.MEASURED]
        out["state"] = C.MEASURED if ok else C.LOW_QUALITY
        out["gains"] = [round(float(g), 3) for g in gains]
    except Exception as exc:                                              # noqa: BLE001
        out.update(state=C.LOW_QUALITY, reasons=[f"FAILED: {type(exc).__name__}"])
    return out


def similarity(a: Optional[Sequence[float]], b: Optional[Sequence[float]]) -> Optional[float]:
    if a is None or b is None:
        return None
    return float(np.minimum(np.asarray(a), np.asarray(b)).sum())


def aggregate(obs: Sequence[Dict[str, Any]], cfg: Dict[str, Any],
              guard_ranges=()) -> Dict[str, Any]:
    """Shoe observations of one identity piece ({"frame", "shoe": describe(...)}) -> one
    descriptor (mean of per-view mean histograms over both feet), with the left/right
    agreement noted. Never MEASURED from fewer than min_views independent views."""
    use = [o for o in obs if not C.in_any(o["frame"], guard_ranges)
           and (o.get("shoe") or {}).get("state") == C.MEASURED]
    out: Dict[str, Any] = {"cue": "shoes", "observations": len(obs), "used": len(use),
                           "views": 0, "state": None, "chroma_hist": None,
                           "left_right_similarity": None, "evidence": []}
    if not obs:
        out["state"] = C.NOT_VISIBLE
        return out
    if not use:
        out["state"] = C.LOW_QUALITY if any((o.get("shoe") or {}).get("state") ==
                                            C.LOW_QUALITY for o in obs) else C.NOT_VISIBLE
        return out
    view_h, lr = [], []
    for view in C.views(use, int(cfg["view_gap_frames"])):
        hs = []
        for o in view:
            sides = o["shoe"]["sides"]
            per = [np.asarray(s["chroma_hist"]) for s in sides.values()
                   if s.get("state") == C.MEASURED]
            hs.extend(per)
            if all(sides.get(k, {}).get("state") == C.MEASURED for k in ("left", "right")):
                lr.append(similarity(sides["left"]["chroma_hist"],
                                     sides["right"]["chroma_hist"]))
        if hs:
            m = np.mean(hs, axis=0)
            view_h.append(m / max(1e-9, m.sum()))
            out["evidence"].append({"frame": view[0]["frame"]})
    out["views"] = len(view_h)
    if len(view_h) < int(cfg["min_views"]):
        out["state"] = C.AMBIGUOUS
        return out
    agg = np.mean(view_h, axis=0)
    out.update(state=C.MEASURED, chroma_hist=[round(float(v), 5) for v in agg / agg.sum()],
               left_right_similarity=round(float(np.median(lr)), 3) if lr else None)
    return out
