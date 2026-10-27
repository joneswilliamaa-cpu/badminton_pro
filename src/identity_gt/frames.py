"""
Frames for the reviewer: decode, hash, draw ONE tracker box, encode PNG. Nothing else is drawn:
no other track, no id, no label, no score.

`frame_sha256` hashes the decoded RGB pixels. The manifest records it for every representative
frame, and the review screen re-checks it, so a seek that lands on the wrong frame is reported
instead of silently showing the reviewer a different picture than the one frozen.
"""
from __future__ import annotations

import hashlib
import os
import threading
from typing import Dict, Optional, Sequence, Tuple

import numpy as np

_READERS: Dict[str, "FrameSource"] = {}
_READERS_LOCK = threading.Lock()


class FrameSource:
    """Serialised reads from one video file (one decoder, one lock)."""

    def __init__(self, path: str):
        self.path = path
        self.lock = threading.Lock()
        self.cap = None
        self.size: Optional[Tuple[int, int]] = None
        self.fps: Optional[float] = None
        self.frame_count: Optional[int] = None

    def _open(self):
        import cv2
        cap = cv2.VideoCapture(self.path)
        if not cap.isOpened():
            raise FileNotFoundError(f"cannot open video {self.path}")
        self.size = (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
                     int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
        self.fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0) or None
        self.frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0) or None
        return cap

    def info(self) -> Dict[str, object]:
        with self.lock:
            if self.cap is None:
                self.cap = self._open()
            return {"width": self.size[0], "height": self.size[1], "fps": self.fps,
                    "frame_count": self.frame_count}

    def read(self, frame: int) -> Optional[np.ndarray]:
        """RGB pixels of `frame`, or None when it cannot be decoded."""
        import cv2
        with self.lock:
            if self.cap is None:
                self.cap = self._open()
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, int(frame))
            ok, img = self.cap.read()
            if not ok or img is None:
                # one reopen: a decoder that hit an error keeps failing until reopened
                self.cap.release()
                self.cap = self._open()
                self.cap.set(cv2.CAP_PROP_POS_FRAMES, int(frame))
                ok, img = self.cap.read()
                if not ok or img is None:
                    return None
            return cv2.cvtColor(img, cv2.COLOR_BGR2RGB)

    def close(self) -> None:
        with self.lock:
            if self.cap is not None:
                self.cap.release()
                self.cap = None


def source(path: str) -> FrameSource:
    with _READERS_LOCK:
        if path not in _READERS:
            _READERS[path] = FrameSource(path)
        return _READERS[path]


def release(under: str) -> int:
    """Close and forget every shared reader of a file under `under` (a decoder holds its file
    open, and on Windows an open file cannot be deleted)."""
    base = os.path.normcase(os.path.abspath(under))
    with _READERS_LOCK:
        gone = [p for p in _READERS
                if os.path.normcase(os.path.abspath(p)).startswith(base)]
        for p in gone:
            _READERS.pop(p).close()
    return len(gone)


def frame_sha256(img: np.ndarray) -> str:
    h = hashlib.sha256()
    h.update(("%dx%dx%d:" % (img.shape[0], img.shape[1],
                             img.shape[2] if img.ndim == 3 else 1)).encode())
    h.update(np.ascontiguousarray(img).tobytes())
    return h.hexdigest()


def _png(img: np.ndarray) -> bytes:
    import cv2
    ok, buf = cv2.imencode(".png", cv2.cvtColor(img, cv2.COLOR_RGB2BGR))
    if not ok:
        raise RuntimeError("PNG encoding failed")
    return buf.tobytes()


def render_full(img: np.ndarray, bbox: Optional[Sequence[float]],
                max_width: int = 960) -> bytes:
    """The whole frame, downscaled, with the one tracker box outlined (no text)."""
    import cv2
    out = img.copy()
    if bbox is not None:
        x1, y1, x2, y2 = [int(round(v)) for v in bbox]
        t = max(2, int(round(out.shape[1] / 400)))
        cv2.rectangle(out, (x1, y1), (x2, y2), (255, 0, 255), t)
    if out.shape[1] > max_width:
        s = max_width / out.shape[1]
        out = cv2.resize(out, (max_width, int(round(out.shape[0] * s))),
                         interpolation=cv2.INTER_AREA)
    return _png(out)


def render_crop(img: np.ndarray, bbox: Sequence[float], pad: float = 0.35,
                height: int = 320) -> bytes:
    """A zoom on the tracker box with some context around it."""
    import cv2
    h, w = img.shape[:2]
    x1, y1, x2, y2 = [float(v) for v in bbox]
    bw, bh = max(1.0, x2 - x1), max(1.0, y2 - y1)
    cx1 = int(max(0, x1 - pad * bw))
    cy1 = int(max(0, y1 - pad * bh))
    cx2 = int(min(w, x2 + pad * bw))
    cy2 = int(min(h, y2 + pad * bh))
    crop = img[cy1:cy2, cx1:cx2].copy()
    if crop.size == 0:
        crop = img.copy()
    else:
        t = max(1, int(round(crop.shape[1] / 150)))
        cv2.rectangle(crop, (int(x1 - cx1), int(y1 - cy1)), (int(x2 - cx1), int(y2 - cy1)),
                      (255, 0, 255), t)
    s = height / max(1, crop.shape[0])
    crop = cv2.resize(crop, (max(1, int(round(crop.shape[1] * s))), height),
                      interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
    return _png(crop)
