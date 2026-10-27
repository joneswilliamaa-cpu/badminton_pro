"""
Adapters for the persistent player identity layer: record formats in, crops in, a
resolution out. Nothing here decides identity - that is `player_identity.py`.

TWO INPUT FORMATS, ONE MANAGER
    unified   `outputs/analysis/<session>.jsonl`, one unified-pipeline record per frame.
              Carries pose, `is_player`, provenance and the court homography.
    segment   `outputs/identity_ground_truth/candidates/segments/<tag>_frames.json`, the
              tracker-only runs the frozen 56-episode identity ground truth was labelled
              on. No pose, no `is_player`, court positions already projected. Shot
              boundaries and dissolves come from the matching `<tag>_episodes.json`.

APPEARANCE IS OPTIONAL AND PLUGGABLE
    `PlayerAppearanceEncoder` wraps the EXISTING `src/identity/appearance.AppearanceEmbedder`
    (HSV torso histogram - measured ROC-AUC 0.948 on the frozen episodes, no checkpoint, no
    new dependency). It is not a learned person-ReID model and says so. When the video
    cannot be read, or the backend is not available, the encoder reports UNAVAILABLE and
    identity proceeds on the other signals: production never depends on it.
"""
from __future__ import annotations

import json
import math
import os
import time
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

from src.identity import player_identity as PI

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SEGMENTS = os.path.join(ROOT, "outputs", "identity_ground_truth", "candidates", "segments")


# ======================================================================= appearance
class PlayerAppearanceEncoder:
    """`encode(frame_bgr, boxes) -> [embedding | None]`, index-aligned to `boxes`."""

    AVAILABLE = "AVAILABLE"
    UNAVAILABLE = PI.UNAVAILABLE

    def __init__(self, backend: str = "hsv_histogram", min_box_height_px: float = 40.0):
        self.backend = backend
        self.status = self.UNAVAILABLE
        self.reason: Optional[str] = None
        self._emb = None
        try:
            from src.identity.appearance import AppearanceEmbedder, EXPERIMENTAL, BACKENDS
            if backend not in BACKENDS:
                self.reason = f"backend {backend!r} is not one of {BACKENDS}"
                return
            if backend != "hsv_histogram":
                # A deep backend is a second network in the path; it is only reachable by an
                # explicit config change, never as a silent upgrade.
                self.reason = "only the hsv_histogram backend is approved for identity"
                return
            self._emb = AppearanceEmbedder(mode=EXPERIMENTAL, backend=backend,
                                           min_box_height_px=min_box_height_px)
            self.status = self.AVAILABLE
        except Exception as exc:                                          # noqa: BLE001
            self.reason = f"{type(exc).__name__}: {exc}"[:200]

    @property
    def available(self) -> bool:
        return self.status == self.AVAILABLE

    def encode(self, frame_bgr, boxes, torsos=None, crop: str = "core"
               ) -> List[Optional[np.ndarray]]:
        if not self.available:
            return [None] * len(boxes)
        from src.identity.appearance import torso_crop
        if crop == "torso_band":
            crops = [torso_crop(frame_bgr, b) for b in boxes]
        else:
            crops = [core_crop(frame_bgr, b, (torsos or [None] * len(boxes))[i])
                     for i, b in enumerate(boxes)]
        return self._emb.extract(crops)

    def encode_lower(self, frame_bgr, boxes, legs, cfg: dict) -> List[Dict[str, np.ndarray]]:
        """
        Lower-body evidence per box: {"shorts"|"shins"|"shoes": HSV histogram}. A channel is
        simply ABSENT (UNAVAILABLE) when the box is too small, its keypoints are unreliable,
        the patch is tiny or blurred - it is never a zero vector.
        """
        if not self.available:
            return [{} for _ in boxes]
        bins = self._emb.hist_bins
        out = []
        for b, lg in zip(boxes, legs or [None] * len(boxes)):
            chans = {}
            for ch, patches in lower_body_patches(frame_bgr, b, lg, cfg).items():
                h = _hsv_hist(patches, bins)
                if h is not None:
                    chans[ch] = h
            out.append(chans)
        return out

    def meta(self) -> dict:
        return {"status": self.status, "backend": self.backend, "reason": self.reason,
                "is_a_trained_person_reid_model": False,
                **({"embedder": self._emb.meta()} if self._emb is not None else {})}


# ======================================================================= learned ReID
class ReIDProvider:
    """
    The plug for a LEARNED person re-identification model. Optional by construction: the
    identity layer runs - and is benchmarked - without one, and every caller must accept
    `embed` returning None per box (UNAVAILABLE). A provider must say what it is
    (`meta()["is_a_trained_person_reid_model"]`) so an ImageNet backbone can never pass for
    person ReID.
    """
    name = "abstract"
    AVAILABLE = "AVAILABLE"

    def __init__(self):
        self.status = PI.UNAVAILABLE
        self.reason: Optional[str] = "abstract provider"

    @property
    def available(self) -> bool:
        return self.status == self.AVAILABLE

    def embed(self, frame_bgr, boxes) -> List[Optional[np.ndarray]]:
        return [None] * len(boxes)

    def meta(self) -> dict:
        return {"provider": self.name, "status": self.status, "reason": self.reason,
                "is_a_trained_person_reid_model": False}


class NullReIDProvider(ReIDProvider):
    """
    The shipped provider: always UNAVAILABLE. Phase 10 of the hardening measured the only
    learned appearance models available offline (ImageNet ResNet18 / ResNet50 global features
    of the person crop) on the development teammate pairs: AUC 0.588 / 0.573, no better than
    the HSV channels (0.556-0.626) at 17 / 37 ms per crop on CPU. A trained person-ReID
    checkpoint (e.g. OSNet on Market-1501/MSMT17) is the justified next step, but none is
    present and adding one is a new model + dependency + licence decision, not a config flip.
    """
    name = "none"

    def __init__(self, reason: Optional[str] = None):
        super().__init__()
        self.reason = reason or ("no trained person-ReID checkpoint is approved; ImageNet "
                                 "backbones measured no better than colour histograms on "
                                 "same-kit teammates (PLAYER_IDENTITY_BENCHMARK, Phase 10)")


REID_PROVIDERS = {"none": NullReIDProvider}


def make_reid_provider(name: Optional[str]) -> ReIDProvider:
    """`none`, or a model APPROVED in config/reid_models.json (src/identity/person_reid.py);
    anything else is UNAVAILABLE with the reason. Never raises."""
    cls = REID_PROVIDERS.get(name or "none")
    if cls is None:
        from src.identity import person_reid as PR
        if name in PR.approved_names():
            return PR.make_person_reid(name)
        return NullReIDProvider(f"unknown ReID provider {name!r}; known: {sorted(REID_PROVIDERS)}"
                                f" + approved {PR.approved_names()}")
    try:
        return cls()
    except Exception as exc:                                              # noqa: BLE001
        return NullReIDProvider(f"{type(exc).__name__}: {exc}"[:200])


def _available(provider) -> bool:
    """`available` is a property on ReIDProvider and a method on person_reid providers."""
    a = getattr(provider, "available", False)
    return bool(a() if callable(a) else a)


# ======================================================================= lower body
def _rect(img, x1, y1, x2, y2, min_px):
    H, W = img.shape[:2]
    x1, y1 = int(max(0, np.floor(x1))), int(max(0, np.floor(y1)))
    x2, y2 = int(min(W, np.ceil(x2))), int(min(H, np.ceil(y2)))
    if x2 - x1 < min_px or y2 - y1 < min_px:
        return None
    return img[y1:y2, x1:x2]


def _sharp(patch, min_sharpness) -> bool:
    import cv2
    g = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(g, cv2.CV_64F).var()) >= min_sharpness


def lower_body_patches(frame_bgr, box, legs, cfg) -> Dict[str, list]:
    """
    Pose-anchored lower-body patches (COCO hips/knees/ankles from the pose layer):
      shorts  hips down to 3/4 of the way to the knees, across hips and knees
      shins   each leg from knee to just above the ankle (socks, knee supports, calves)
      shoes   a small square around each ankle, clipped to just below the box
    Without the keypoints a channel is not cropped at all: a guessed leg is not a leg.
    """
    out: Dict[str, list] = {}
    if legs is None:
        return out
    x1b, y1b, x2b, y2b = [float(v) for v in box]
    h = y2b - y1b
    if h < cfg["min_box_height_px"]:
        return out
    mp, ms = int(cfg["min_patch_px"]), float(cfg["min_sharpness"])
    LH, RH, LK, RK, LA, RA = legs

    def keep(p):
        return p is not None and _sharp(p, ms)
    if None not in (LH, RH, LK, RK):
        hy = min(LH[1], RH[1])
        ky = (LK[1] + RK[1]) / 2.0
        xs = [LH[0], RH[0], LK[0], RK[0]]
        if ky > hy:
            p = _rect(frame_bgr, min(xs), hy, max(xs), hy + 0.75 * (ky - hy), mp)
            if keep(p):
                out["shorts"] = [p]
    shins = []
    for K, A in ((LK, LA), (RK, RA)):
        if K is None or A is None or A[1] <= K[1]:
            continue
        L = math.dist(K, A)
        hw = max(3.0, 0.15 * L)
        p = _rect(frame_bgr, min(K[0], A[0]) - hw, K[1], max(K[0], A[0]) + hw,
                  A[1] - 0.1 * L, mp)
        if keep(p):
            shins.append(p)
    if shins:
        out["shins"] = shins
    shoes = []
    for A in (LA, RA):
        if A is None:
            continue
        p = _rect(frame_bgr, A[0] - 0.06 * h, A[1] - 0.01 * h, A[0] + 0.06 * h,
                  min(A[1] + 0.05 * h, y2b + 0.01 * h), mp)
        if keep(p):
            shoes.append(p)
    if shoes:
        out["shoes"] = shoes
    return out


def _hsv_hist(patches, bins) -> Optional[np.ndarray]:
    import cv2
    acc = None
    for c in patches:
        hsv = cv2.cvtColor(c, cv2.COLOR_BGR2HSV)
        hist = cv2.calcHist([hsv], [0, 1, 2], None, list(bins),
                            [0, 180, 0, 256, 0, 256]).flatten().astype(np.float64)
        acc = hist if acc is None else acc + hist
    if acc is None:
        return None
    n = float(np.linalg.norm(acc))
    return acc / n if n > 1e-9 else None


def core_crop(frame_bgr: np.ndarray, box, torso=None):
    """
    Shirt pixels only. With pose: the shoulder-hip rectangle shrunk 10% each side. Without:
    the central 40% x 30% of the box (x 0.30-0.70, y 0.20-0.50), which stays on the torso for
    every stance the detector boxes while excluding most of the floor a wide stance adds.
    """
    h, w = frame_bgr.shape[:2]
    if torso is not None:
        x1, y1, x2, y2 = [float(v) for v in torso]
        dx = 0.10 * (x2 - x1)
        x1, x2 = x1 + dx, x2 - dx
        y1 = y1 + 0.05 * (y2 - y1)
    else:
        bx1, by1, bx2, by2 = [float(v) for v in box]
        bw, bh = bx2 - bx1, by2 - by1
        x1, x2 = bx1 + 0.30 * bw, bx1 + 0.70 * bw
        y1, y2 = by1 + 0.20 * bh, by1 + 0.50 * bh
    x1, y1 = int(max(0, np.floor(x1))), int(max(0, np.floor(y1)))
    x2, y2 = int(min(w, np.ceil(x2))), int(min(h, np.ceil(y2)))
    if x2 - x1 < 4 or y2 - y1 < 4:
        return None
    return frame_bgr[y1:y2, x1:x2]


def region_visibility(rect, others) -> float:
    """Share of `rect` (x1, y1, x2, y2) NOT covered by any of the `others` boxes, on a 24 x 24
    grid of cell centres (a union of boxes, not the largest single overlap)."""
    x1, y1, x2, y2 = [float(v) for v in rect]
    if x2 <= x1 or y2 <= y1:
        return 0.0
    if not others:
        return 1.0
    n = 24
    xs = x1 + (np.arange(n) + 0.5) * (x2 - x1) / n
    ys = y1 + (np.arange(n) + 0.5) * (y2 - y1) / n
    X, Y = np.meshgrid(xs, ys)
    cov = np.zeros_like(X, dtype=bool)
    for b in others:
        cov |= (X >= b[0]) & (X <= b[2]) & (Y >= b[1]) & (Y <= b[3])
    return float(1.0 - cov.mean())


def core_rect(frame_shape, box, torso=None):
    """The rectangle core_crop() cuts (same arithmetic), or None when it is too small."""
    h, w = frame_shape[:2]
    if torso is not None:
        x1, y1, x2, y2 = [float(v) for v in torso]
        dx = 0.10 * (x2 - x1)
        x1, x2 = x1 + dx, x2 - dx
        y1 = y1 + 0.05 * (y2 - y1)
    else:
        bx1, by1, bx2, by2 = [float(v) for v in box]
        bw, bh = bx2 - bx1, by2 - by1
        x1, x2 = bx1 + 0.30 * bw, bx1 + 0.70 * bw
        y1, y2 = by1 + 0.20 * bh, by1 + 0.50 * bh
    x1, y1 = int(max(0, np.floor(x1))), int(max(0, np.floor(y1)))
    x2, y2 = int(min(w, np.ceil(x2))), int(min(h, np.ceil(y2)))
    if x2 - x1 < 4 or y2 - y1 < 4:
        return None
    return (x1, y1, x2, y2)


def lower_body_rects(box, legs, cfg) -> Dict[str, list]:
    """The rectangles lower_body_patches() cuts (same geometry), before clipping to the frame."""
    out: Dict[str, list] = {}
    if legs is None:
        return out
    x1b, y1b, x2b, y2b = [float(v) for v in box]
    h = y2b - y1b
    if h < cfg["min_box_height_px"]:
        return out
    LH, RH, LK, RK, LA, RA = legs
    if None not in (LH, RH, LK, RK):
        hy = min(LH[1], RH[1])
        ky = (LK[1] + RK[1]) / 2.0
        xs = [LH[0], RH[0], LK[0], RK[0]]
        if ky > hy:
            out["shorts"] = [(min(xs), hy, max(xs), hy + 0.75 * (ky - hy))]
    shins = []
    for K, A in ((LK, LA), (RK, RA)):
        if K is None or A is None or A[1] <= K[1]:
            continue
        L = math.dist(K, A)
        hw = max(3.0, 0.15 * L)
        shins.append((min(K[0], A[0]) - hw, K[1], max(K[0], A[0]) + hw, A[1] - 0.1 * L))
    if shins:
        out["shins"] = shins
    shoes = [(A[0] - 0.06 * h, A[1] - 0.01 * h, A[0] + 0.06 * h,
              min(A[1] + 0.05 * h, y2b + 0.01 * h)) for A in (LA, RA) if A is not None]
    if shoes:
        out["shoes"] = shoes
    return out


def best_visible_body_crop(frame_bgr, box, others, torso, legs, encoder, lower_cfg: dict,
                           body_cfg: dict) -> dict:
    """
    V5.1 (brief section 19): from a partly occluded box, the body regions that are actually
    visible. Each candidate region (upper body = the shirt rectangle; shorts / shins / shoes)
    is scored on
        visibility   share not covered by another box   (>= body_crops.min_visibility)
        resolution   at least lower_body_encoder.min_patch_px on both sides
        blur         Laplacian variance >= lower_body_encoder.min_sharpness
        box quality  box height >= lower_body_encoder.min_box_height_px for the lower body
    and only the regions that pass are embedded, with the same encoder as V5's crops. A region
    that does not pass is UNAVAILABLE - missing evidence, never evidence against. Returns
    {"appearance"?: emb, "shorts"|"shins"|"shoes"?: emb, "visibility": {region: share},
     "regions": {region: MEASURED | UNAVAILABLE reason}}.
    """
    out: Dict[str, Any] = {"visibility": {}, "regions": {}}
    if encoder is None or not encoder.available:
        return out
    mv = float(body_cfg["min_visibility"])
    mp, ms = int(lower_cfg["min_patch_px"]), float(lower_cfg["min_sharpness"])
    x1b, y1b, x2b, y2b = [float(v) for v in box]
    out["visibility"]["full_body"] = round(region_visibility(box, others), 3)
    if body_cfg.get("upper_body", True):
        r = core_rect(frame_bgr.shape, box, torso)
        if r is None:
            out["regions"]["upper_body"] = "UNAVAILABLE_TOO_SMALL"
        else:
            v = region_visibility(r, others)
            out["visibility"]["upper_body"] = round(v, 3)
            patch = frame_bgr[r[1]:r[3], r[0]:r[2]]
            if v < mv:
                out["regions"]["upper_body"] = "UNAVAILABLE_OCCLUDED"
            elif not _sharp(patch, ms):
                out["regions"]["upper_body"] = "UNAVAILABLE_BLURRED"
            else:
                e = encoder.encode(frame_bgr, [box], [torso])[0]
                if e is not None:
                    out["appearance"] = e
                    out["regions"]["upper_body"] = "MEASURED"
                else:
                    out["regions"]["upper_body"] = "UNAVAILABLE_ENCODER"
    if body_cfg.get("lower_body", True) or body_cfg.get("shoes", True):
        bins = encoder._emb.hist_bins
        for ch, rects in lower_body_rects(box, legs, lower_cfg).items():
            if ch == "shoes" and not body_cfg.get("shoes", True):
                continue
            if ch != "shoes" and not body_cfg.get("lower_body", True):
                continue
            keep, vis = [], []
            for rc in rects:
                v = region_visibility(rc, others)
                vis.append(v)
                if v < mv:
                    continue
                patch = _rect(frame_bgr, *rc, mp)
                if patch is not None and _sharp(patch, ms):
                    keep.append(patch)
            out["visibility"][ch] = round(max(vis), 3) if vis else 0.0
            hist = _hsv_hist(keep, bins) if keep else None
            if hist is not None:
                out[ch] = hist
                out["regions"][ch] = "MEASURED"
            else:
                out["regions"][ch] = ("UNAVAILABLE_OCCLUDED" if vis and max(vis) < mv
                                      else "UNAVAILABLE_SMALL_OR_BLURRED")
    return out


def embed_video(video_path: str, requests: Dict[int, List[Tuple[int, tuple]]],
                encoder: Optional[PlayerAppearanceEncoder],
                frame_range: Optional[Tuple[int, int]] = None,
                detect_cuts: bool = False, crop_mode: str = "core",
                lower_cfg: Optional[dict] = None,
                reid_provider: Optional[ReIDProvider] = None,
                partial_requests: Optional[Dict[int, list]] = None,
                body_cfg: Optional[dict] = None
                ) -> Tuple[Dict[Tuple[int, int], np.ndarray], dict]:
    """
    Decode the requested source frames once, in order, and embed the requested boxes.

    Sequential decoding from the first requested frame: seeking per frame is slower than
    reading through on every codec we use, and it is also the only way frame N here is
    frame N in the pipeline (both count decoded frames from the same start).

    `partial_requests` (V5.1 adaptive crops only): frame -> [(track_id, bbox, torso, legs,
    other_boxes)] for boxes V5's sampling skipped as occluded; best_visible_body_crop() runs on
    them and the result is returned apart (info["_partial"]), never mixed into the V5 crops.
    """
    t0 = time.perf_counter()
    out: Dict[Tuple[int, int], np.ndarray] = {}
    partial_requests = partial_requests or {}
    embedding = encoder is not None and encoder.available and (bool(requests) or
                                                                bool(partial_requests))
    info = {"status": (encoder.status if encoder is not None else "DISABLED"),
            "frames_requested": len(requests), "frames_decoded": 0,
            "crops_requested": sum(len(v) for v in requests.values()), "crops_embedded": 0,
            "decode_seconds": 0.0, "embed_seconds": 0.0, "scene_cuts": [],
            "scene_cut_detection": "RAN" if detect_cuts else "DISABLED",
            "reason": encoder.reason if encoder is not None else None}
    if not embedding and not detect_cuts:
        return out, info
    if not embedding:
        requests, partial_requests = {}, {}
    if not video_path or not os.path.exists(video_path):
        info["status"] = PI.UNAVAILABLE
        info["scene_cut_detection"] = PI.UNAVAILABLE if detect_cuts else "DISABLED"
        info["reason"] = "the source video is not readable, so no crop can be taken"
        return out, info
    import cv2
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        info["status"] = PI.UNAVAILABLE
        info["reason"] = "the source video could not be opened"
        return out, info
    frames = sorted(set(requests) | set(partial_requests))
    first = frames[0] if frames else (frame_range[0] if frame_range else 0)
    last = frames[-1] if frames else (frame_range[1] if frame_range else -1)
    if frame_range and detect_cuts:
        first, last = min(first, frame_range[0]), max(last, frame_range[1])
    cap.set(cv2.CAP_PROP_POS_FRAMES, first)
    idx = first
    want = set(frames)
    td = te = tl = tr = 0.0
    lower_out: Dict[Tuple[int, int], dict] = {}
    reid_out: Dict[Tuple[int, int], np.ndarray] = {}
    partial_out: Dict[Tuple[int, int], dict] = {}
    tp = 0.0
    thumbs_prev = None
    diffs: List[Tuple[int, float]] = []
    while idx <= last:
        a = time.perf_counter()
        ok, img = cap.read()
        td += time.perf_counter() - a
        if not ok:
            break
        info["frames_decoded"] += 1
        # Every frame is decoded anyway, so the whole-frame change costs one thumbnail.
        g = cv2.cvtColor(cv2.resize(img, (64, 36), interpolation=cv2.INTER_AREA),
                         cv2.COLOR_BGR2GRAY).astype(np.float32)
        if detect_cuts and thumbs_prev is not None:
            diffs.append((idx, float(np.mean(np.abs(g - thumbs_prev)))))
        thumbs_prev = g
        if idx in partial_requests and lower_cfg is not None and body_cfg is not None:
            c = time.perf_counter()
            for it in partial_requests[idx]:
                r = best_visible_body_crop(img, it[1], it[4], it[2], it[3], encoder, lower_cfg,
                                           body_cfg)
                if any(k in r for k in ("appearance",) + PI.LOWER_CHANNELS):
                    partial_out[(idx, it[0])] = r
            tp += time.perf_counter() - c
        if idx in want and idx in requests:
            b = time.perf_counter()
            items = requests[idx]
            tids = [it[0] for it in items]
            embs = encoder.encode(img, [it[1] for it in items],
                                  [it[2] if len(it) > 2 else None for it in items],
                                  crop=crop_mode)
            for tid, e in zip(tids, embs):
                if e is not None:
                    out[(idx, tid)] = e
            if lower_cfg is not None:
                c = time.perf_counter()
                lows = encoder.encode_lower(img, [it[1] for it in items],
                                            [it[3] if len(it) > 3 else None for it in items],
                                            lower_cfg)
                for tid, lo in zip(tids, lows):
                    if lo:
                        lower_out[(idx, tid)] = lo
                tl += time.perf_counter() - c
            if reid_provider is not None and _available(reid_provider):
                c = time.perf_counter()
                for tid, r in zip(tids, reid_provider.embed(img, [it[1] for it in items])):
                    if r is not None:
                        reid_out[(idx, tid)] = r
                tr += time.perf_counter() - c
            te += time.perf_counter() - b
        idx += 1
    cap.release()
    info["scene_cuts"] = scene_cuts(diffs, fps=cap_fps(video_path)) if detect_cuts else []
    if detect_cuts:
        info["scene_cut_signal"] = scene_cut_signal(diffs, info["scene_cuts"],
                                                    fps=cap_fps(video_path))
    info.update(crops_embedded=len(out), decode_seconds=round(td, 3),
                embed_seconds=round(te, 3), total_seconds=round(time.perf_counter() - t0, 3))
    if lower_cfg is not None:
        info.update(lower_body_crops=len(lower_out), lower_body_seconds=round(tl, 3),
                    lower_body_channels={ch: sum(ch in v for v in lower_out.values())
                                         for ch in PI.LOWER_CHANNELS})
    if reid_provider is not None:
        info.update(reid=reid_provider.meta(), reid_crops=len(reid_out),
                    reid_seconds=round(tr, 3))
    if partial_requests:
        info.update(partial_requested=sum(len(v) for v in partial_requests.values()),
                    partial_crops=len(partial_out), partial_seconds=round(tp, 3))
    info["_lower"], info["_reid"], info["_partial"] = lower_out, reid_out, partial_out
    return out, info


def cap_fps(video_path: str) -> float:
    import cv2
    cap = cv2.VideoCapture(video_path)
    f = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    cap.release()
    return f if f > 0 else 30.0


def scene_cuts(diffs: List[Tuple[int, float]], fps: float = 30.0, floor: float = 5.0,
               ratio: float = 4.0) -> List[int]:
    """
    Frames that start a new scene according to the pixels: an isolated spike in the mean
    absolute change of a 64x36 grey thumbnail, at least `floor` grey levels AND `ratio`
    times the median change over the surrounding second.

    Development measurements (video1 broadcast, video2 fixed camera): hard cuts 45-63, the
    unflagged rally edit in video2 at f18593 7.4 against a local median of 0.55, broadcast
    camera motion p99 19.8 but never an ISOLATED spike, so the local median absorbs pans.
    This only ever ADDS scene boundaries, which removes court/motion continuity evidence -
    the conservative direction.
    """
    if not diffs:
        return []
    vals = np.array([d for _, d in diffs], np.float64)
    half = max(5, int(round(fps)))
    flagged = []
    for i, (f, d) in enumerate(diffs):
        if d < floor:
            continue
        lo, hi = max(0, i - half), min(len(vals), i + half + 1)
        ctx = np.concatenate([vals[lo:i], vals[i + 1:hi]])
        med = float(np.median(ctx)) if ctx.size else 0.0
        if d >= ratio * max(med, 0.25):
            flagged.append(int(f))
    # A run of flagged frames is ONE transition (a wipe, a graphic, a camera re-aim): a
    # boundary where it starts and one where it ends, so the transition is its own scene
    # rather than forty one-frame shots.
    out: List[int] = []
    join = max(3, int(round(0.25 * fps)))
    run: List[int] = []
    for f in flagged:
        if run and f - run[-1] > join:
            out.append(run[0])
            if len(run) > 1:
                out.append(run[-1] + 1)
            run = []
        run.append(f)
    if run:
        out.append(run[0])
        if len(run) > 1:
            out.append(run[-1] + 1)
    return sorted(set(out))


def scene_cut_signal(diffs: List[Tuple[int, float]], cuts: Sequence[int], fps: float = 30.0,
                     floor: float = 5.0, ratio: float = 4.0) -> List[dict]:
    """
    The evidence behind each boundary `scene_cuts` returned, for identity V5's CAMERA_CUT
    confidence: the thumbnail change at the frame, the median change over the surrounding
    second, their ratio, and how many consecutive frames were flagged (1 = a hard cut, more
    = a gradual transition). Uses the same rule as `scene_cuts`; changes nothing it returns.
    """
    if not diffs:
        return []
    vals = np.array([d for _, d in diffs], np.float64)
    pos = {f: i for i, (f, _) in enumerate(diffs)}
    half = max(5, int(round(fps)))
    join = max(3, int(round(0.25 * fps)))

    def local(i):
        lo, hi = max(0, i - half), min(len(vals), i + half + 1)
        ctx = np.concatenate([vals[lo:i], vals[i + 1:hi]])
        return float(np.median(ctx)) if ctx.size else 0.0
    flagged = sorted(f for i, (f, d) in enumerate(diffs)
                     if d >= floor and d >= ratio * max(local(i), 0.25))
    out = []
    for c in cuts:
        i = pos.get(c)
        if i is None:
            continue
        run = [f for f in flagged if abs(f - c) <= join]
        med = local(i)
        out.append({"frame": int(c), "change": round(float(vals[i]), 3),
                    "local_median": round(med, 3),
                    "ratio": round(float(vals[i]) / max(med, 0.25), 3),
                    "run_frames": max(1, len(run))})
    return out


# ======================================================================= inputs
def iter_jsonl(path: str) -> Iterable[dict]:
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                yield json.loads(line)


def manager_from_records(records: Iterable[dict], cfg: Optional[dict], video_id: str,
                         fps: float, match_mode: Optional[str] = None
                         ) -> PI.PlayerIdentityManager:
    m = PI.PlayerIdentityManager(cfg, video_id=video_id, fps=fps, match_mode=match_mode)
    for rec in records:
        m.update(rec)
    return m


def segment_paths(tag: str) -> Tuple[str, str]:
    return (os.path.join(SEGMENTS, f"{tag}_frames.json"),
            os.path.join(SEGMENTS, f"{tag}_episodes.json"))


def manager_from_segment(tag: str, cfg: Optional[dict] = None,
                         match_mode: Optional[str] = None) -> Tuple[PI.PlayerIdentityManager, dict]:
    """Feed a frozen tracker-only segment. Returns (manager, segment metadata)."""
    fpath, epath = segment_paths(tag)
    frames = json.load(open(fpath, encoding="utf-8"))["frames"]
    meta = json.load(open(epath, encoding="utf-8"))
    fps = float(meta.get("fps") or 30.0)
    m = PI.PlayerIdentityManager(cfg, video_id=meta.get("video_id", tag), fps=fps,
                                 match_mode=match_mode)
    bounds = set(meta.get("shot_boundaries") or [])
    diss = set(meta.get("dissolves") or [])
    for fr in frames:
        fi = int(fr["frame_index"])
        players = []
        for p in fr.get("players") or []:
            cp = p.get("court_position_m")
            players.append({
                "track_id": int(p["track_id"]), "bbox": p.get("bbox_xyxy"),
                "confidence": p.get("detector_confidence"),
                "real": p.get("detection_source") in ("high_confidence",
                                                      "recovered_low_confidence"),
                "is_player": None, "pose": None,
                "court_position": (cp[0], cp[1]) if cp else None})
        m.ingest_frame(fi, fi / fps, players, bool(fr.get("court_valid")), None, None,
                       fi in bounds, fi in diss)
    return m, meta


def add_appearance(manager: PI.PlayerIdentityManager, video_path: Optional[str],
                   encoder: Optional[PlayerAppearanceEncoder] = None) -> dict:
    """
    The video pass: appearance crops (if `appearance`) and pixel scene cuts (if
    `purity.detect_scene_cuts_in_pixels`). One sequential decode serves both. Returns the
    report; with neither requested, the video is not opened at all.
    """
    want_app = bool(manager.cfg["appearance"])
    want_cuts = bool(manager.cfg["purity"]["detect_scene_cuts_in_pixels"])
    if not want_app and not want_cuts:
        return {"status": "DISABLED", "scene_cut_detection": "DISABLED"}
    ac = manager.cfg["appearance_encoder"]
    enc = (encoder or PlayerAppearanceEncoder(ac["backend"], ac["min_box_height_px"])) \
        if want_app else None
    req = manager.appearance_requests() if want_app else {}
    frames = [f for f in manager.frame_info]
    rng = (min(frames), max(frames)) if frames else None
    lower_cfg = manager.cfg["lower_body_encoder"] if (want_app and manager.cfg["lower_body"]) \
        else None
    reid = make_reid_provider(manager.cfg.get("reid_provider")) if manager.cfg["reid"] else None
    # V5.1 adaptive body crops: only for a v5_1 / v6 resolution that asks for them
    body_cfg = manager.cfg["v5_1"]["body_crops"]
    adaptive = (want_app and lower_cfg is not None and manager.version in ("v5_1", "v6") and
                bool(body_cfg["adaptive_selection"]))
    preq = manager.appearance_requests_partial() if adaptive else None
    embs, info = embed_video(video_path, req, enc, frame_range=rng, detect_cuts=want_cuts,
                             crop_mode=ac.get("crop", "core"), lower_cfg=lower_cfg,
                             reid_provider=reid, partial_requests=preq,
                             body_cfg=body_cfg if adaptive else None)
    lower, reid_e = info.pop("_lower", {}), info.pop("_reid", {})
    partial = info.pop("_partial", {})
    if adaptive:
        info["observations_with_partial_crop"] = manager.attach_partial(partial)
    info["crop"] = ac.get("crop", "core")
    info["observations_with_embedding"] = manager.attach_appearance(embs, lower, reid_e)
    info["encoder"] = enc.meta() if enc is not None else None
    manager.add_scene_cuts(info.get("scene_cuts") or [])
    manager.scene_cut_signal = list(info.get("scene_cut_signal") or [])
    v6 = add_identity_crops(manager, video_path)
    if v6 is not None:
        info["v6_identity_crops"] = v6
    return info


def add_identity_crops(manager: PI.PlayerIdentityManager,
                       video_path: Optional[str]) -> Optional[dict]:
    """
    V6 keyframe crops (src/identity/player_identity_v6_crops.py) - only for a v6 resolution
    with a jersey or identity-embedding source enabled; any other mode never decodes for them.
    The embedding provider is built with the purpose the resolver will use, so an unapproved
    model never embeds a production crop.
    """
    if manager.version != "v6":
        return None
    c6 = manager.cfg["v6"]
    if not c6["enabled"] or not (c6["jersey"]["enabled"] or c6["reid"]["enabled"]):
        return None
    from src.identity import player_identity_v6_crops as CR
    from src.identity import player_identity_v6_evidence as EV
    purpose = "benchmark" if c6["evaluation_only"] else "identity"
    reid = EV.make_reid_v6(c6["reid"]["provider"], purpose) if c6["reid"]["enabled"] else None
    if reid is not None and not reid.available():
        reid = None
    return CR.collect_identity_crops(manager, video_path, c6["crops"], reid=reid)


def add_partial_crops(manager: PI.PlayerIdentityManager, video_path: Optional[str],
                      body_cfg: Optional[dict] = None,
                      encoder: Optional[PlayerAppearanceEncoder] = None) -> dict:
    """
    A separate pass for an ALREADY LOADED manager (the ablation loads a clip once and forks
    it): the V5.1 adaptive crops of the boxes V5's sampling skipped as occluded, attached to
    `obs.partial` only - the legacy / V4 / V5 crops of the shared observations are untouched.
    """
    ac = manager.cfg["appearance_encoder"]
    lower_cfg = manager.cfg["lower_body_encoder"]
    body_cfg = dict(body_cfg or PI.DEFAULTS["v5_1"]["body_crops"])
    enc = encoder or PlayerAppearanceEncoder(ac["backend"], ac["min_box_height_px"])
    preq = manager.appearance_requests_partial()
    _, info = embed_video(video_path, {}, enc, partial_requests=preq, lower_cfg=lower_cfg,
                          body_cfg=body_cfg)
    partial = info.pop("_partial", {})
    info.pop("_lower", None), info.pop("_reid", None)
    info["observations_with_partial_crop"] = manager.attach_partial(partial)
    info["body_cfg"] = body_cfg
    return info


def resolve(records: Iterable[dict], cfg: Optional[dict], video_id: str, fps: float,
            video_path: Optional[str] = None, match_mode: Optional[str] = None) -> dict:
    """Records in, resolution out. The one call the analysis runner needs."""
    t0 = time.perf_counter()
    m = manager_from_records(records, cfg, video_id, fps, match_mode)
    t1 = time.perf_counter()
    app = add_appearance(m, video_path)
    t2 = time.perf_counter()
    doc = m.finalize()
    t3 = time.perf_counter()
    doc["appearance_run"] = app
    doc["timing_seconds"].update({"read_records": round(t1 - t0, 4),
                                  "appearance": round(t2 - t1, 4),
                                  "resolve": round(t3 - t2, 4),
                                  "total": round(t3 - t0, 4),
                                  "frames": m.frames_ingested,
                                  "ms_per_frame": round(1000.0 * (t3 - t0) /
                                                        max(1, m.frames_ingested), 4),
                                  "ms_per_frame_excluding_appearance": round(
                                      1000.0 * ((t1 - t0) + (t3 - t2)) /
                                      max(1, m.frames_ingested), 4)})
    return doc


def resolve_segment(tag: str, cfg: Optional[dict] = None, match_mode: Optional[str] = None,
                    with_video: bool = True) -> dict:
    t0 = time.perf_counter()
    m, meta = manager_from_segment(tag, cfg, match_mode)
    app = add_appearance(m, meta.get("video") if with_video else None)
    doc = m.finalize()
    doc["appearance_run"] = app
    doc["segment"] = {"tag": tag, "video": meta.get("video"), "start_sec": meta.get("start_sec"),
                      "fps": meta.get("fps")}
    doc["timing_seconds"]["total"] = round(time.perf_counter() - t0, 4)
    return doc
