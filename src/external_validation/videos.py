"""
Video identity: probe (sha256, duration, fps, resolution) and a perceptual signature made of the
video's KEYFRAMES (decoded by ffmpeg with -skip_frame nokey, so even a 90-minute broadcast takes
seconds), each reduced to a 256-bit difference hash.

Duplicate content is decided by TIME-OFFSET CONSISTENCY, not by frame similarity alone: two
different matches filmed by the same venue camera look alike frame by frame, but only the same
footage (a re-encode, a sub-clip, a re-upload) makes many frames agree on ONE time offset.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from typing import Dict, Optional

import numpy as np

from src.external_validation import common as K

SIG_DIR = os.path.join(K.OUT_DIR, "signatures")          # hashes only - kept after cleanup
HW, HH = 17, 16                                           # 16x16 = 256-bit dHash
MATCH_BITS = 20                                           # <= 20 of 256 bits differ
OFFSET_BIN_S = 2.0
MIN_CONSISTENT = 6                                        # frames agreeing on one offset


def ffmpeg_exe() -> str:
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def probe(path: str) -> Dict:
    import cv2
    cap = cv2.VideoCapture(path)
    n = cap.get(cv2.CAP_PROP_FRAME_COUNT)
    fps = cap.get(cv2.CAP_PROP_FPS)
    w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    ok, _ = cap.read()
    cap.release()
    return {"bytes": os.path.getsize(path), "frames": int(n), "fps": round(float(fps), 3),
            "duration_s": round(n / fps, 2) if fps else None, "resolution": [w, h],
            "decodes": bool(ok)}


def _cache_key(path: str) -> str:
    st = os.stat(path)
    return re.sub(r"[^A-Za-z0-9]+", "_", K.rel(path))[-80:] + "_%d_%d" % (
        st.st_size, int(st.st_mtime))


def identity(path: str) -> Dict:
    """sha256 + probe, cached on (path, size, mtime) so the 100+ project videos hash once."""
    os.makedirs(SIG_DIR, exist_ok=True)
    cp = os.path.join(SIG_DIR, _cache_key(path) + ".id.json")
    if os.path.exists(cp):
        with open(cp, encoding="utf-8") as fh:
            return json.load(fh)
    rec = {"path": K.rel(path), "sha256": K.sha256_file(path), **probe(path)}
    K.write_json(cp, rec)
    return rec


def signature(path: str) -> Dict:
    """Keyframe times + 256-bit dHashes (cached)."""
    os.makedirs(SIG_DIR, exist_ok=True)
    cp = os.path.join(SIG_DIR, _cache_key(path) + ".sig.npz")
    if os.path.exists(cp):
        z = np.load(cp)
        return {"t": z["t"], "h": z["h"]}
    cmd = [ffmpeg_exe(), "-hide_banner", "-nostats", "-skip_frame", "nokey", "-i", path, "-an",
           "-vf", "scale=%d:%d:flags=area,format=gray,showinfo" % (HW, HH), "-vsync", "vfr",
           "-f", "rawvideo", "pipe:1"]
    p = subprocess.run(cmd, capture_output=True)
    raw = np.frombuffer(p.stdout, np.uint8)
    n = raw.size // (HW * HH)
    frames = raw[: n * HW * HH].reshape(n, HH, HW).astype(np.int16)
    times = [float(m) for m in re.findall(rb"pts_time:([0-9.]+)", p.stderr)]
    times = np.array(times[:n], np.float64)
    if len(times) != n:
        n = min(n, len(times))
        frames, times = frames[:n], times[:n]
    bits = (frames[:, :, 1:] > frames[:, :, :-1]).reshape(n, -1)
    h = np.packbits(bits, axis=1)
    np.savez_compressed(cp, t=times, h=h)
    return {"t": times, "h": h}


DENSE_FPS = 2.0


def dense_signature(path: str, fps: float = DENSE_FPS) -> Dict:
    """Uniform sampling (full decode) - used for CANDIDATES so any reference keyframe has a
    candidate frame within 1/(2*fps) s of it, whatever either file's keyframe placement."""
    os.makedirs(SIG_DIR, exist_ok=True)
    cp = os.path.join(SIG_DIR, _cache_key(path) + ".dense%g.npz" % fps)
    if os.path.exists(cp):
        z = np.load(cp)
        return {"t": z["t"], "h": z["h"]}
    cmd = [ffmpeg_exe(), "-hide_banner", "-nostats", "-loglevel", "error", "-i", path, "-an",
           "-vf", "fps=%g,scale=%d:%d:flags=area,format=gray" % (fps, HW, HH),
           "-f", "rawvideo", "pipe:1"]
    p = subprocess.run(cmd, capture_output=True)
    raw = np.frombuffer(p.stdout, np.uint8)
    n = raw.size // (HW * HH)
    frames = raw[: n * HW * HH].reshape(n, HH, HW).astype(np.int16)
    bits = (frames[:, :, 1:] > frames[:, :, :-1]).reshape(n, -1)
    h = np.packbits(bits, axis=1)
    t = np.arange(n, dtype=np.float64) / fps
    np.savez_compressed(cp, t=t, h=h)
    return {"t": t, "h": h}


def _pm1(h: np.ndarray) -> np.ndarray:
    return np.unpackbits(h, axis=1).astype(np.float32) * 2 - 1


MIN_SPACING_S = 1.0          # all-intra encodes (every frame a keyframe) -> at most 1 frame/s
SEGMENT_MIN_S = 15.0         # a coherent duplicated stretch at least one rally long
DUPLICATE_COVERAGE = 0.5     # >= half of the candidate duplicated -> the same footage


def thin(sig: Dict) -> Dict:
    t, h = sig["t"], sig["h"]
    keep, last = [], -1e9
    for i, ti in enumerate(t):
        if ti - last >= MIN_SPACING_S:
            keep.append(i)
            last = ti
    keep = np.array(keep, int)
    return {"t": t[keep], "h": h[keep]} if len(keep) else sig


def _gap(t: np.ndarray) -> float:
    return float(np.median(np.diff(t))) if len(t) > 1 else 1.0


def contains(ref_kf: Dict, cand_dense: Dict) -> Dict:
    """
    Does the REFERENCE video contain footage of the CANDIDATE (or vice versa)?
    Each reference keyframe (thinned to <= 1/s) is matched to its best candidate frame
    (<= MATCH_BITS). Reference keyframes that are consecutive in time AND agree on one offset
    (within 1 s) form a coherent shared SEGMENT; shared footage of one rally or more is
    >= SEGMENT_MIN_S long.
        DUPLICATE_CONTENT  shared segments cover >= DUPLICATE_COVERAGE of the candidate
        SUSPECTED          a shared segment >= SEGMENT_MIN_S, less coverage
        CLEAN              no such segment
    Different matches at one venue look alike frame by frame, but their best matches fall at
    unrelated times, so they never form a coherent segment.
    """
    r = thin(ref_kf)
    c = cand_dense
    nr, nc = len(r["t"]), len(c["t"])
    if nr < 3 or nc < 3:
        return {"verdict": "INCONCLUSIVE", "why": "fewer than 3 frames", "segments": [],
                "coverage": 0.0}
    R_, C_ = _pm1(r["h"]), _pm1(c["h"])
    best_d = np.full(nr, 256.0)
    best_j = np.zeros(nr, int)
    for s0 in range(0, nc, 4096):
        dist = (256 - R_ @ C_[s0:s0 + 4096].T) / 2
        j = dist.argmin(1)
        d = dist[np.arange(nr), j]
        upd = d < best_d
        best_d[upd], best_j[upd] = d[upd], j[upd] + s0
    hit = best_d <= MATCH_BITS
    gr = _gap(r["t"])
    tol = 1.0 + 0.5 / DENSE_FPS
    segs, cur = [], []
    for i in np.argsort(r["t"]):
        if not hit[i]:
            continue
        o = c["t"][best_j[i]] - r["t"][i]
        if cur and abs(o - cur[-1][1]) <= tol and r["t"][i] - cur[-1][0] <= 3 * max(gr, 1.0):
            cur.append((r["t"][i], o))
        else:
            if len(cur) >= 3:
                segs.append(cur)
            cur = [(r["t"][i], o)]
    if len(cur) >= 3:
        segs.append(cur)
    out = []
    for sg in segs:
        o = float(np.median([x[1] for x in sg]))
        out.append({"ref_start_s": round(sg[0][0], 1), "ref_end_s": round(sg[-1][0], 1),
                    "cand_start_s": round(sg[0][0] + o, 1), "cand_end_s": round(sg[-1][0] + o, 1),
                    "length_s": round(sg[-1][0] - sg[0][0], 1), "frames": len(sg),
                    "offset_s": round(o, 1)})
    long_segs = [x for x in out if x["length_s"] >= SEGMENT_MIN_S]
    dur = float(c["t"][-1] - c["t"][0]) if nc > 1 else 1.0
    iv = sorted((x["cand_start_s"], x["cand_end_s"]) for x in long_segs)
    covered, last = 0.0, -1e18
    for a0, a1 in iv:                                     # union of covered candidate time
        a0 = max(a0, last)
        if a1 > a0:
            covered += a1 - a0
        last = max(last, a1)
    coverage = covered / dur if dur > 0 else 0.0
    verdict = "DUPLICATE_CONTENT" if coverage >= DUPLICATE_COVERAGE else \
        "SUSPECTED" if long_segs else "CLEAN"
    return {"verdict": verdict, "coverage": round(coverage, 3), "segments": long_segs,
            "reference_keyframes": nr, "candidate_frames": nc,
            "similar_fraction": round(float(hit.mean()), 3)}
