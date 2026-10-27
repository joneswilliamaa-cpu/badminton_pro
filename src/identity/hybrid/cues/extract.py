"""
The multi-cue keyframe pass: one sequential decode of the video, per track segment a bounded,
time-spread set of keyframes, and per keyframe the jersey-text read (one provider call, split
into a jersey-number and a printed-name read) and the shoe description.

    index = extract(manager, f0, video_path, cfg, providers=...)

Selection (never every frame): a keyframe is a REAL detection at least `min_height_px` tall,
not covered by another box beyond `max_occlusion` (V6 keyframe rules). Text reads per track
segment are capped at `max_reads_per_track_segment`, spread over the segment's time (one per
time bin) and BACK-facing first within a bin; shoes use every `stride_frames`-th candidate
(cheap, no model). Crops: `box_upper` is byte-identical to the V6 shirt crop (so the
benchmark's content-addressed read cache applies); `pose_torso` takes the pose torso rectangle,
rectified by the hip-line angle.

Failure is a state, never an exception into identity: a disabled, unapproved, unhealthy or
remote provider -> UNAVAILABLE; a provider error or timeout -> UNAVAILABLE (PROVIDER_ERROR),
never NOT_DETECTED; the per-video time budget exhausted -> UNAVAILABLE (BUDGET); an unreadable
video -> status VIDEO_UNREADABLE with no observations. Raw crops are never stored: a read keeps
the crop's sha256 and coordinates.
"""
from __future__ import annotations

import hashlib
import math
import os
import time
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import numpy as np

from src.identity.hybrid.cues import common as C
from src.identity.hybrid.cues import shoes as SH

LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")


def provider_for(cfg: Dict[str, Any], purpose: str):
    """(provider or None, status) - the V6 jersey provider named by the config, loaded only if
    its registry approval allows `purpose`, healthy, and LOCAL (footage never leaves the
    machine). One provider reads both text cues."""
    from src.identity import player_identity_v6_evidence as V6E
    name = cfg.get("text_provider") or "none"
    if name == "none":
        return None, {"status": C.UNAVAILABLE, "why": "no provider configured"}
    p = V6E.make_jersey(name, purpose=purpose)
    if not p.available():
        return None, {"status": C.UNAVAILABLE, "why": p.reason}
    url = getattr(p, "url", None)
    if url and (urlparse(url).hostname or "") not in LOCAL_HOSTS:
        return None, {"status": C.UNAVAILABLE,
                      "why": f"provider at {urlparse(url).hostname} is not local: footage "
                             f"may not leave the machine"}
    h = p.health_check()
    if not h.get("ok"):
        return None, {"status": C.UNAVAILABLE, "why": f"health check failed: {h.get('reason')}"}
    return p, {"status": p.status, "model": p.model_info(), "health": h}


def _coverage(box, others) -> float:
    from src.identity import player_identity as PI
    return max([PI._coverage(box, o) for o in others] or [0.0])


def _segments(f0) -> Dict[str, Dict[str, Any]]:
    out = {}
    for t in f0.tracklets:
        real = [o for o in t.obs if o.real]
        if real:
            out[t.id] = {"track_id": t.track_id, "frames": [real[0].frame, real[-1].frame],
                         "obs": real}
    return out


def _spread(cands, n):
    """Up to n candidates spread over time (one per time bin), BACK-facing then tallest."""
    if not cands or n <= 0:
        return []
    out = []
    for b in np.array_split(np.arange(len(cands)), min(n, len(cands))):
        if len(b):
            out.append(max((cands[i] for i in b),
                           key=lambda oc: (oc[0].facing == "BACK", oc[0].h)))
    return out


def plan(m, f0, cfg: Dict[str, Any], events=None) -> Dict[str, Any]:
    """Which keyframes are read and described - decided from tracker data only. With the
    crossing `events`, up to `reads_per_crossing_side` extra text keyframes are placed in each
    window just before and just after every crossing (outside its guard window): that is where
    a crossing decision needs evidence, and a budget spread over a long segment misses it."""
    kf = cfg["keyframes"]
    by_frame: Dict[int, List[Tuple[int, Any]]] = defaultdict(list)
    for tid, obs in m.tracks.items():
        for o in obs:
            if o.real:
                by_frame[o.frame].append((tid, o))
    text: Dict[int, List[Tuple[int, Any, float]]] = defaultdict(list)
    shoe: Dict[int, List[Tuple[int, Any, float]]] = defaultdict(list)
    segs = _segments(f0)
    cap = int(cfg["budget"]["max_reads_per_track_segment"])
    stride = max(1, int(kf["stride_frames"]))
    for sid, s in segs.items():
        tid = s["track_id"]
        cands, last = [], None
        for o in s["obs"]:
            if last is not None and o.frame - last < stride:
                continue
            last = o.frame
            cov = _coverage(o.bbox, [o2.bbox for t2, o2 in by_frame[o.frame] if t2 != tid])
            cands.append((o, cov))
            if o.legs is not None:
                shoe[o.frame].append((tid, o, cov))
        tall = [(o, cov) for o, cov in cands if o.h >= float(kf["min_height_px"])
                and cov <= float(kf["max_occlusion"])]
        if not tall:
            continue
        chosen = {o.frame: (o, cov) for o, cov in _spread(tall, cap)}
        per_side = int(cfg["budget"].get("reads_per_crossing_side") or 0)
        guard = int(cfg["association"]["crossing_guard_frames"])
        win = int(cfg["budget"].get("crossing_window_frames") or 0)
        for ev in events or ():
            if int(tid) not in [int(x) for x in ev["tracks"]]:
                continue
            e0, e1 = (int(v) for v in ev["frames"])
            for lo, hi in ((e0 - guard - win, e0 - guard - 1), (e1 + guard + 1, e1 + guard + win)):
                side = [(o, cov) for o, cov in tall if lo <= o.frame <= hi]
                for o, cov in _spread(side, per_side):
                    chosen.setdefault(o.frame, (o, cov))
        for o, cov in chosen.values():
            text[o.frame].append((tid, o, cov))
    return {"text": dict(text), "shoes": dict(shoe), "segments": segs,
            "others": {f: [(t, o.bbox) for t, o in v] for f, v in by_frame.items()
                       if f in text or f in shoe}}


def _clip(img, x1, y1, x2, y2):
    H, W = img.shape[:2]
    x1, y1 = int(max(0, np.floor(x1))), int(max(0, np.floor(y1)))
    x2, y2 = int(min(W, np.ceil(x2))), int(min(H, np.ceil(y2)))
    if x2 - x1 < 8 or y2 - y1 < 8:
        return None, None
    return img[y1:y2, x1:x2], [x1, y1, x2, y2]


def text_crop(img, o, region: str) -> Tuple[Optional[np.ndarray], Optional[list],
                                              Optional[float]]:
    """(crop, bbox in frame pixels, rectification angle or None)."""
    import cv2
    x1, y1, x2, y2 = o.bbox
    h = y2 - y1
    if region == "pose_torso" and o.torso is not None:
        tx1, ty1, tx2, ty2 = [float(v) for v in o.torso]
        pw, ph = 0.10 * (tx2 - tx1), 0.10 * (ty2 - ty1)
        crop, bb = _clip(img, tx1 - pw, ty1 - ph, tx2 + pw, ty2 + ph)
        ang = None
        legs = o.legs
        if crop is not None and legs is not None and legs[0] is not None and legs[1] is not None:
            (lx, ly), (rx, ry) = legs[0][:2], legs[1][:2]
            a = math.degrees(math.atan2(ly - ry, lx - rx))
            a = a - 180.0 if a > 90 else a + 180.0 if a < -90 else a
            if 3.0 <= abs(a) <= 30.0:
                hh, ww = crop.shape[:2]
                M = cv2.getRotationMatrix2D((ww / 2.0, hh / 2.0), a, 1.0)
                crop = cv2.warpAffine(crop, M, (ww, hh), flags=cv2.INTER_LINEAR,
                                      borderMode=cv2.BORDER_REPLICATE)
                ang = round(a, 1)
        return crop, bb, ang
    crop, bb = _clip(img, x1, y1 + 0.08 * h, x2, y1 + 0.55 * h)      # V6 shirt region
    return crop, bb, None


def _split(read: Dict[str, Any], frame, tid, crop_meta, quality, provider, pstatus, prep):
    out = []
    failed = str(read.get("raw") or "").startswith("inference failed")
    for cue, field in ((C.CUES[0], "number"), (C.CUES[1], "name")):
        st = read.get("state")
        if failed:
            st = C.UNAVAILABLE
        elif st == C.MEASURED and not read.get(field):
            st = C.NOT_DETECTED            # this cue's own value was not read
        out.append({"cue": cue, "frame": int(frame), "track_id": int(tid),
                    "state": st if st in C.STATES else C.NOT_DETECTED,
                    "value": read.get(field) if st == C.MEASURED else None,
                    "raw": (str(read.get("raw"))[:120] if read.get("raw") is not None
                            else None),
                    "confidence": read.get("confidence"), "provider": provider,
                    "provider_status": pstatus, "crop": crop_meta, "quality": quality,
                    "preprocessing": prep, **({"why": "PROVIDER_ERROR"} if failed else {})})
    return out


def extract(m, f0, video_path: Optional[str], cfg: Dict[str, Any], provider=None,
            provider_status: Optional[Dict[str, Any]] = None, purpose: str = "identity",
            clock=time.perf_counter, events=None) -> Dict[str, Any]:
    """The cue index of one video. Never raises."""
    t_start = clock()
    idx: Dict[str, Any] = {"version": C.VERSION, "purpose": purpose, "status": "OK",
                           "config_sha256": C.sha(cfg), "reads": [], "shoes": [],
                           "errors": [], "timing": {}}
    want_text = bool(cfg["jersey_number"]["enabled"] or cfg["player_name"]["enabled"])
    want_shoes = bool(cfg["shoes"]["enabled"])
    pst = provider_status or ({"status": C.UNAVAILABLE, "why": "no provider"}
                              if provider is None else {"status": provider.status})
    idx["providers"] = {"text": pst}
    try:
        pl = plan(m, f0, cfg, events)
    except Exception as exc:                                              # noqa: BLE001
        idx.update(status="PLAN_FAILED", errors=[f"{type(exc).__name__}: {exc}"[:200]])
        return idx
    idx["segments"] = {sid: {"track_id": s["track_id"], "frames": s["frames"]}
                       for sid, s in pl["segments"].items()}
    idx["source_digest"] = C.sha(idx["segments"])
    idx["counts"] = {"text_keyframes": sum(len(v) for v in pl["text"].values()),
                     "shoe_keyframes": sum(len(v) for v in pl["shoes"].values())}
    frames = sorted(set(pl["text"] if want_text else []) | set(pl["shoes"] if want_shoes
                                                                else []))
    if not frames:
        idx["status"] = "NOTHING_TO_READ"
        return idx
    if not video_path or not os.path.exists(video_path):
        idx["status"] = "NO_VIDEO"
        return idx
    import cv2
    st = os.stat(video_path)
    idx["video"] = {"path": os.path.basename(video_path), "size": st.st_size}
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        idx["status"] = "VIDEO_UNREADABLE"
        return idx
    prep = C.sha({"region": cfg["text_region"],
                  "jpeg_quality": cfg["keyframes"]["jpeg_quality"]})
    budget_s = float(cfg["budget"]["max_seconds_per_video"])
    t_read = t_shoe = t_decode = 0.0
    pname = getattr(provider, "name", None)
    try:
        cap.set(cv2.CAP_PROP_POS_FRAMES, frames[0])
        idx_f, want = frames[0], set(frames)
        while idx_f <= frames[-1]:
            a = clock()
            if idx_f in want:
                ok, img = cap.read()
            else:
                ok, img = cap.grab(), None
            t_decode += clock() - a
            if not ok:
                idx["status"] = "DECODE_STOPPED_EARLY"
                break
            if idx_f in want:
                if want_text:
                    for tid, o, cov in pl["text"].get(idx_f, []):
                        crop, bb, ang = text_crop(img, o, cfg["text_region"])
                        if crop is None:
                            # recorded, never silently dropped: no provider call is made
                            idx["reads"].extend(_split(
                                {"state": C.NOT_VISIBLE, "raw": "CROP_OUTSIDE_FRAME"}, idx_f,
                                tid, {"bbox": None, "region": cfg["text_region"],
                                      "rectified_deg": None, "sha256": None},
                                {"h": round(float(o.h), 1), "coverage": round(float(cov), 3),
                                 "sharpness": None, "facing": o.facing},
                                pname, pst.get("status"), prep))
                            continue
                        ok2, buf = cv2.imencode(".jpg", crop, [
                            cv2.IMWRITE_JPEG_QUALITY, int(cfg["keyframes"]["jpeg_quality"])])
                        if not ok2:
                            continue
                        jpeg = buf.tobytes()
                        g = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
                        quality = {"h": round(float(o.h), 1), "coverage": round(float(cov), 3),
                                   "sharpness": round(float(cv2.Laplacian(g, cv2.CV_64F).var()),
                                                      1), "facing": o.facing}
                        meta = {"bbox": bb, "region": cfg["text_region"],
                                "rectified_deg": ang,
                                "sha256": hashlib.sha256(jpeg).hexdigest()}
                        if provider is None:
                            read = {"state": C.UNAVAILABLE, "raw": pst.get("why")}
                        elif clock() - t_start > budget_s:
                            read = {"state": C.UNAVAILABLE, "raw": "BUDGET"}
                        elif quality["sharpness"] < float(cfg["keyframes"]["min_sharpness"]):
                            read = {"state": C.LOW_QUALITY, "raw": "BLURRED"}
                        else:
                            b = clock()
                            try:
                                read = provider.read_jpeg(jpeg)
                            except Exception as exc:                      # noqa: BLE001
                                read = {"state": C.UNAVAILABLE,
                                        "raw": f"inference failed: {type(exc).__name__}"}
                            t_read += clock() - b
                        idx["reads"].extend(_split(read, idx_f, tid, meta, quality, pname,
                                                   pst.get("status"), prep))
                if want_shoes:
                    others = pl["others"].get(idx_f, [])
                    for tid, o, cov in pl["shoes"].get(idx_f, []):
                        b = clock()
                        d = SH.describe(img, o.bbox, o.legs,
                                        [bb for t2, bb in others if t2 != tid], cfg["shoes"])
                        t_shoe += clock() - b
                        idx["shoes"].append({"frame": int(idx_f), "track_id": int(tid),
                                             "shoe": d})
            idx_f += 1
    except Exception as exc:                                              # noqa: BLE001
        idx["errors"].append(f"{type(exc).__name__}: {exc}"[:200])
        idx["status"] = "PARTIAL"
    finally:
        cap.release()
    idx["timing"] = {"decode_s": round(t_decode, 3), "provider_s": round(t_read, 3),
                     "shoes_s": round(t_shoe, 3), "total_s": round(clock() - t_start, 3),
                     "provider_stats": dict(getattr(provider, "stats", {}) or {})}
    return idx
