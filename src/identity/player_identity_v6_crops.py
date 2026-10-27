"""
V6 keyframe crops (brief section 10): OCR and ReID never run on every frame. One sequential
decode keeps, per raw track, the REAL detections every `stride_frames` that are tall enough,
not covered by another box, and sharp; for each it stores

    upper   the shirt region (top 8-55% of the box, full width) as JPEG - jersey text
    body    the whole box as JPEG - identity embedding
    quality height, sharpness (Laplacian variance), occlusion (coverage by other boxes), facing
            (BACK / FRONT / None, from the shoulders: a printed name is on the back)

on `manager.identity_crops[(frame, track_id)]` (shared by forks, never by another video), and -
when a V6 ReID provider is given - the embedding on `obs.v6_reid`. The resolver reads these
lazily: only chains whose decision needs jersey evidence are ever OCR'd.
"""
from __future__ import annotations

import time
from collections import defaultdict
from typing import Dict, Optional, Tuple

import numpy as np

from src.identity import player_identity as PI


def crop_requests(manager, cfg: dict) -> Dict[int, list]:
    """frame -> [(track_id, obs, coverage)] of the keyframe candidates."""
    stride = max(1, int(cfg["stride_frames"]))
    by_frame = defaultdict(list)
    for tid, obs in manager.tracks.items():
        for o in obs:
            by_frame[o.frame].append((tid, o))
    req: Dict[int, list] = defaultdict(list)
    for tid, obs in manager.tracks.items():
        last = None
        for o in obs:
            if not o.real or o.h < float(cfg["min_height_px"]):
                continue
            if last is not None and o.frame - last < stride:
                continue
            cov = max([PI._coverage(o.bbox, o2.bbox) for t2, o2 in by_frame[o.frame]
                       if t2 != tid] or [0.0])
            if cov > float(cfg["max_occlusion"]):
                continue
            req[o.frame].append((tid, o, cov))
            last = o.frame
    return dict(req)


def _clip(img, x1, y1, x2, y2):
    H, W = img.shape[:2]
    x1, y1 = int(max(0, np.floor(x1))), int(max(0, np.floor(y1)))
    x2, y2 = int(min(W, np.ceil(x2))), int(min(H, np.ceil(y2)))
    if x2 - x1 < 8 or y2 - y1 < 8:
        return None
    return img[y1:y2, x1:x2]


def collect_identity_crops(manager, video_path: Optional[str], cfg: dict,
                           reid=None) -> dict:
    """The keyframe pass. Returns the report; never raises on a decode failure (the crops are
    then simply absent - NOT_VISIBLE downstream)."""
    import cv2
    t0 = time.perf_counter()
    req = crop_requests(manager, cfg)
    info = {"keyframes_requested": sum(len(v) for v in req.values()), "keyframes_kept": 0,
            "rejected_blur": 0, "reid_embeddings": 0, "decode_seconds": 0.0,
            "reid_seconds": 0.0, "status": "OK"}
    store: Dict[Tuple[int, int], dict] = {}
    manager.identity_crops = store
    if not req or not video_path:
        info["status"] = "NO_REQUESTS" if not req else "NO_VIDEO"
        return info
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        info["status"] = "VIDEO_UNREADABLE"
        return info
    frames = sorted(req)
    cap.set(cv2.CAP_PROP_POS_FRAMES, frames[0])
    idx, want = frames[0], set(frames)
    q = int(cfg.get("jpeg_quality", 92))
    while idx <= frames[-1]:
        a = time.perf_counter()
        ok, img = cap.read()
        info["decode_seconds"] += time.perf_counter() - a
        if not ok:
            info["status"] = "DECODE_STOPPED_EARLY"
            break
        if idx in want:
            bodies, owners = [], []
            for tid, o, cov in req[idx]:
                x1, y1, x2, y2 = o.bbox
                h = y2 - y1
                upper = _clip(img, x1, y1 + 0.08 * h, x2, y1 + 0.55 * h)
                body = _clip(img, x1, y1, x2, y2)
                if upper is None or body is None:
                    continue
                g = cv2.cvtColor(upper, cv2.COLOR_BGR2GRAY)
                sharp = float(cv2.Laplacian(g, cv2.CV_64F).var())
                if sharp < float(cfg["min_sharpness"]):
                    info["rejected_blur"] += 1
                    continue
                okj, uj = cv2.imencode(".jpg", upper, [cv2.IMWRITE_JPEG_QUALITY, q])
                okb, bj = cv2.imencode(".jpg", body, [cv2.IMWRITE_JPEG_QUALITY, q])
                if not (okj and okb):
                    continue
                store[(idx, tid)] = {"upper": uj.tobytes(), "body": bj.tobytes(),
                                     "h": round(float(h), 1), "sharpness": round(sharp, 1),
                                     "coverage": round(float(cov), 3), "facing": o.facing}
                info["keyframes_kept"] += 1
                bodies.append(body)
                owners.append(o)
            if reid is not None and reid.available() and bodies:
                b = time.perf_counter()
                for o, e in zip(owners, reid.extract_batch(bodies)):
                    if e is not None:
                        o.v6_reid = e
                        info["reid_embeddings"] += 1
                info["reid_seconds"] += time.perf_counter() - b
        idx += 1
    cap.release()
    info["decode_seconds"] = round(info["decode_seconds"], 3)
    info["reid_seconds"] = round(info["reid_seconds"], 3)
    info["total_seconds"] = round(time.perf_counter() - t0, 3)
    return info
