"""
Deterministic player crops with provenance, and an honest quality verdict.

WHY QUALITY IS COMPUTED BEFORE ANYTHING READS THE CROP
    A 14-pixel-wide, motion-blurred, half-occluded player will still produce a colour
    histogram and an OCR guess. Both will be confident and both will be meaningless. So
    every crop is graded first, and the extractors refuse to run on an UNUSABLE one: an
    absent attribute is recoverable, a confidently wrong one is not.

REGIONS COME FROM POSE, NOT FROM FRACTIONS OF THE BOX
    Splitting a bounding box at fixed ratios puts the "torso" on the court whenever a
    player lunges. Where pose keypoints exist they define the regions; where they do not,
    the fallback is used AND recorded, so a reader can tell which crops were anatomically
    located and which were guessed from a rectangle.
"""
from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

SERVICE_VERSION = "player_crop_service/1"

# COCO keypoint indices, the layout the pose component emits.
KP = {"nose": 0, "l_shoulder": 5, "r_shoulder": 6, "l_hip": 11, "r_hip": 12,
      "l_knee": 13, "r_knee": 14, "l_ankle": 15, "r_ankle": 16}

GOOD, DEGRADED, UNUSABLE = "GOOD", "DEGRADED", "UNUSABLE"

# Thresholds are DECLARED so extraction can be attempted, never calibrated against a
# result. No evaluation selected any of these numbers.
DECLARED_THRESHOLDS = {
    "min_width_px": 24,
    "min_height_px": 48,
    "good_width_px": 48,
    "good_height_px": 120,
    "min_blur_variance": 15.0,      # variance of Laplacian; below this is heavy blur
    "good_blur_variance": 60.0,
    "min_box_confidence": 0.30,
    "max_truncation": 0.25,         # fraction of the box outside the frame
    "min_keypoint_confidence": 0.30,
}
THRESHOLD_PROVENANCE = "DECLARED_FOR_EXTRACTION_NOT_CALIBRATED"


def _clip_box(box: Sequence[float], w: int, h: int) -> Tuple[int, int, int, int]:
    x1, y1, x2, y2 = [float(v) for v in box]
    return (max(0, int(round(x1))), max(0, int(round(y1))),
            min(w, int(round(x2))), min(h, int(round(y2))))


def truncation_fraction(box: Sequence[float], w: int, h: int) -> float:
    """How much of the detected box falls outside the frame. A truncated player is partial."""
    x1, y1, x2, y2 = [float(v) for v in box]
    full = max(1.0, (x2 - x1) * (y2 - y1))
    cx1, cy1, cx2, cy2 = _clip_box(box, w, h)
    inside = max(0, cx2 - cx1) * max(0, cy2 - cy1)
    return round(1.0 - (inside / full), 4)


def blur_variance(bgr: np.ndarray) -> float:
    """Variance of the Laplacian. Low variance means few edges, which means blur."""
    try:
        import cv2
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        return float(cv2.Laplacian(gray, cv2.CV_64F).var())
    except Exception:                                                     # noqa: BLE001
        return 0.0


def crop_digest(bgr: np.ndarray) -> str:
    """
    Content digest of the actual pixels.

    Deterministic and content-addressed: the same pixels always produce the same id, so a
    crop referenced in an evidence record can be found again and verified.
    """
    return hashlib.sha256(np.ascontiguousarray(bgr).tobytes()).hexdigest()[:24]


def grade(bgr: np.ndarray, box: Sequence[float], frame_w: int, frame_h: int,
          box_confidence: Optional[float]) -> Dict[str, Any]:
    """Grade one crop. GOOD, DEGRADED or UNUSABLE, with every measurement that decided."""
    h, w = (bgr.shape[:2] if bgr is not None and bgr.size else (0, 0))
    t = DECLARED_THRESHOLDS
    blur = blur_variance(bgr) if h and w else 0.0
    trunc = truncation_fraction(box, frame_w, frame_h)
    conf = float(box_confidence) if box_confidence is not None else None

    reasons: List[str] = []
    if w < t["min_width_px"] or h < t["min_height_px"]:
        reasons.append(f"too small ({w}x{h})")
    if blur < t["min_blur_variance"]:
        reasons.append(f"too blurred (laplacian var {blur:.1f})")
    if trunc > t["max_truncation"]:
        reasons.append(f"truncated ({trunc:.0%} outside frame)")
    if conf is not None and conf < t["min_box_confidence"]:
        reasons.append(f"low box confidence ({conf:.2f})")

    if reasons:
        verdict = UNUSABLE
    elif (w >= t["good_width_px"] and h >= t["good_height_px"]
          and blur >= t["good_blur_variance"]):
        verdict = GOOD
    else:
        verdict = DEGRADED
    return {
        "quality": verdict,
        "width": int(w), "height": int(h),
        "blur_variance": round(blur, 3),
        "truncation": trunc,
        "box_confidence": conf,
        "reasons": reasons,
        "thresholds": dict(t),
        "threshold_provenance": THRESHOLD_PROVENANCE,
    }


def _kp_point(pose: Any, name: str, min_conf: float) -> Optional[Tuple[float, float]]:
    """One keypoint in IMAGE coordinates, or None when it is absent or low confidence."""
    if not pose:
        return None
    pts = pose.get("keypoints") if isinstance(pose, dict) else None
    if not pts:
        return None
    i = KP.get(name)
    if i is None or i >= len(pts):
        return None
    p = pts[i]
    # The pose component emits {"x", "y", "confidence"} dicts. Sequence form is accepted
    # too so a fixture can use the compact layout without a second code path.
    try:
        if isinstance(p, dict):
            x, y = float(p["x"]), float(p["y"])
            c = float(p.get("confidence", 1.0))
        else:
            x, y = float(p[0]), float(p[1])
            c = float(p[2]) if len(p) > 2 else 1.0
    except (TypeError, ValueError, IndexError, KeyError):
        return None
    return (x, y) if c >= min_conf else None


def regions(box: Sequence[float], pose: Any, frame_w: int,
            frame_h: int) -> Dict[str, Any]:
    """
    Torso, lower-body and shoe regions.

    Pose-derived where the keypoints allow it, and the method is recorded either way. A
    box split at fixed ratios places the torso on the court the moment a player lunges,
    and a reader must be able to tell which crops were anatomically located.
    """
    x1, y1, x2, y2 = _clip_box(box, frame_w, frame_h)
    bh, bw = max(1, y2 - y1), max(1, x2 - x1)
    mc = DECLARED_THRESHOLDS["min_keypoint_confidence"]

    ls = _kp_point(pose, "l_shoulder", mc)
    rs = _kp_point(pose, "r_shoulder", mc)
    lh = _kp_point(pose, "l_hip", mc)
    rh = _kp_point(pose, "r_hip", mc)
    lk = _kp_point(pose, "l_knee", mc)
    rk = _kp_point(pose, "r_knee", mc)
    la = _kp_point(pose, "l_ankle", mc)
    ra = _kp_point(pose, "r_ankle", mc)

    out: Dict[str, Any] = {"method": {}, "boxes": {}}

    # ---- torso: shoulders to hips
    if (ls or rs) and (lh or rh):
        sy = min([p[1] for p in (ls, rs) if p])
        hy = max([p[1] for p in (lh, rh) if p])
        xs = [p[0] for p in (ls, rs, lh, rh) if p]
        tx1, tx2 = min(xs), max(xs)
        pad = 0.15 * max(1.0, tx2 - tx1)
        out["boxes"]["torso"] = _clip_box((tx1 - pad, sy, tx2 + pad, hy),
                                          frame_w, frame_h)
        out["method"]["torso"] = "POSE_SHOULDERS_TO_HIPS"
    else:
        out["boxes"]["torso"] = _clip_box(
            (x1 + 0.18 * bw, y1 + 0.20 * bh, x2 - 0.18 * bw, y1 + 0.52 * bh),
            frame_w, frame_h)
        out["method"]["torso"] = "BOX_FRACTION_FALLBACK"

    # ---- lower body: hips to knees
    if (lh or rh) and (lk or rk):
        hy = min([p[1] for p in (lh, rh) if p])
        ky = max([p[1] for p in (lk, rk) if p])
        xs = [p[0] for p in (lh, rh, lk, rk) if p]
        px1, px2 = min(xs), max(xs)
        pad = 0.20 * max(1.0, px2 - px1)
        out["boxes"]["lower_body"] = _clip_box((px1 - pad, hy, px2 + pad, ky),
                                               frame_w, frame_h)
        out["method"]["lower_body"] = "POSE_HIPS_TO_KNEES"
    else:
        out["boxes"]["lower_body"] = _clip_box(
            (x1 + 0.20 * bw, y1 + 0.50 * bh, x2 - 0.20 * bw, y1 + 0.75 * bh),
            frame_w, frame_h)
        out["method"]["lower_body"] = "BOX_FRACTION_FALLBACK"

    # ---- shoes: below the ankles. Only from pose: a fixed fraction of a box is as
    # likely to be court as shoe, and shoe colour is the attribute least able to
    # survive a wrong region.
    if la or ra:
        ay = max([p[1] for p in (la, ra) if p])
        xs = [p[0] for p in (la, ra) if p]
        sx1, sx2 = min(xs), max(xs)
        pad = 0.35 * max(6.0, sx2 - sx1)
        foot_h = max(6.0, 0.06 * bh)
        out["boxes"]["shoes"] = _clip_box(
            (sx1 - pad, ay - 0.35 * foot_h, sx2 + pad, ay + foot_h),
            frame_w, frame_h)
        out["method"]["shoes"] = "POSE_BELOW_ANKLES"
    else:
        out["boxes"]["shoes"] = None
        out["method"]["shoes"] = "UNAVAILABLE_NO_ANKLE_KEYPOINTS"
    return out


def make_crops(frame_bgr: np.ndarray, box: Sequence[float], pose: Any,
               video_id: str, track_id: Any, frame_index: int,
               timestamp: Optional[float], box_confidence: Optional[float],
               want: Sequence[str] = ("full", "torso", "lower_body", "shoes"),
               occlusion_status: str = "UNKNOWN") -> Dict[str, Any]:
    """
    Every crop this frame supports, with full provenance and a quality grade.

    The source frame is never modified: each crop is a copy. Only the requested regions
    are produced, because generating a shoe crop nobody reads is cost with no evidence.
    """
    if frame_bgr is None or not getattr(frame_bgr, "size", 0):
        return {"available": False, "reason": "no frame image",
                "quality": {"quality": UNUSABLE, "reasons": ["no frame"]}}
    fh, fw = frame_bgr.shape[:2]
    x1, y1, x2, y2 = _clip_box(box, fw, fh)
    if x2 <= x1 or y2 <= y1:
        return {"available": False, "reason": "degenerate bounding box",
                "quality": {"quality": UNUSABLE, "reasons": ["degenerate box"]}}

    full = frame_bgr[y1:y2, x1:x2].copy()
    q = grade(full, box, fw, fh, box_confidence)
    reg = regions(box, pose, fw, fh)

    crops: Dict[str, Any] = {}
    for name in want:
        if name == "full":
            arr, rbox, method = full, (x1, y1, x2, y2), "DETECTION_BOX"
        else:
            rbox = reg["boxes"].get(name)
            method = reg["method"].get(name, "UNAVAILABLE")
            if not rbox:
                crops[name] = {"available": False, "region_method": method,
                               "reason": "region could not be located"}
                continue
            rx1, ry1, rx2, ry2 = rbox
            if rx2 <= rx1 or ry2 <= ry1:
                crops[name] = {"available": False, "region_method": method,
                               "reason": "degenerate region"}
                continue
            arr = frame_bgr[ry1:ry2, rx1:rx2].copy()
        crops[name] = {
            "available": bool(arr.size),
            "image": arr,
            "bounding_box": [int(v) for v in rbox],
            "region_method": method,
            "crop_digest": crop_digest(arr) if arr.size else None,
            "width": int(arr.shape[1]) if arr.size else 0,
            "height": int(arr.shape[0]) if arr.size else 0,
        }

    return {
        "available": True,
        "service_version": SERVICE_VERSION,
        "video_id": video_id,
        "track_id": str(track_id),
        "scoped_track_id": f"{video_id}:{track_id}",
        "frame_index": int(frame_index),
        "timestamp": (round(float(timestamp), 4) if timestamp is not None else None),
        "bounding_box": [x1, y1, x2, y2],
        "box_confidence": (float(box_confidence) if box_confidence is not None
                           else None),
        "quality": q,
        "crop_quality": q["quality"],
        "visibility": round(1.0 - q["truncation"], 4),
        "occlusion_status": occlusion_status,
        "region_methods": reg["method"],
        "crops": crops,
        "source_frame_unmodified": True,
    }


def usable(crop_record: Dict[str, Any]) -> bool:
    """
    Whether an extractor may read this crop at all.

    An UNUSABLE crop still yields a histogram and an OCR guess; both are confident and
    meaningless. Refusing here is what keeps a 14-pixel blur from becoming a jersey number.
    """
    return bool(crop_record.get("available")
                and crop_record.get("crop_quality") in (GOOD, DEGRADED))
