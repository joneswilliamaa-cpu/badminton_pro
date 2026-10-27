"""
Pluggable LEARNED person re-identification for the identity layer (V5).

    provider = make_person_reid(name)          # never raises
    provider.available()                       # False unless an APPROVED checkpoint loaded
    provider.extract_embedding(crop_bgr)       # unit vector, or None (invalid / low quality)
    provider.compare(a, b)                     # cosine similarity in [0, 1], or None
    provider.batch_compare(query, gallery)     # [similarity | None] per gallery entry

WHAT "APPROVED" MEANS
    A model may run only if it is listed in config/reid_models.json with: file path, sha256,
    architecture, training data, licence, input size, embedding dimension, and who approved
    it for this deployment and when. The file must exist and hash to the listed sha256.
    Nothing is downloaded, and nothing outside that registry is ever loaded. An ImageNet
    classifier is not a person-ReID model and is refused by name (the hardening measured
    ResNet18 / ResNet50 crop features at AUC 0.59 / 0.57 on same-kit teammates - no better
    than colour histograms).

FAILURE MODES (none of them raises; none of them fabricates a score)
    unavailable        no approved model                     -> available() False
    disabled           cross-cut ReID switched off in config  -> available() False
    load failure       file missing, hash mismatch, import / runtime error -> unavailable
    invalid crop       None, empty, non-finite, wrong shape  -> extract_embedding None
    low-quality crop   smaller than the model's minimum, or blurred -> None
    Every None is UNAVAILABLE evidence downstream: it carries no weight, it is never 0.
"""
from __future__ import annotations

import hashlib
import json
import os
from collections import Counter
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REGISTRY = os.path.join(ROOT, "config", "reid_models.json")

AVAILABLE, UNAVAILABLE, DISABLED = "AVAILABLE", "UNAVAILABLE", "DISABLED"
REQUIRED_FIELDS = ("name", "path", "sha256", "architecture", "training_data", "license",
                   "input_size", "embedding_dim", "approved_by", "approved_at")
REFUSED_ARCHITECTURES = ("imagenet_classifier",)


class PersonReIDProvider:
    """The interface. This base class is the UNAVAILABLE provider."""

    name = "none"

    def __init__(self, reason: Optional[str] = None, status: str = UNAVAILABLE):
        self.status = status
        self.reason = reason or "no approved person-ReID model is registered"
        self.rejected = Counter()          # why crops produced no embedding
        self.model_info: Dict[str, Any] = {}

    # -- the four required methods
    def available(self) -> bool:
        return self.status == AVAILABLE

    def extract_embedding(self, crop) -> Optional[np.ndarray]:
        if not self.available():
            return None
        ok, why = self._valid_crop(crop)
        if not ok:
            self.rejected[why] += 1
            return None
        try:
            e = self._embed(crop)
        except Exception as exc:                                          # noqa: BLE001
            self.rejected[f"RUNTIME_ERROR:{type(exc).__name__}"] += 1
            return None
        return _unit(e)

    @staticmethod
    def compare(a, b) -> Optional[float]:
        a, b = _unit(a), _unit(b)
        if a is None or b is None or a.shape != b.shape:
            return None
        return float(np.clip((float(np.dot(a, b)) + 1.0) / 2.0, 0.0, 1.0))

    def batch_compare(self, query, gallery: Sequence) -> List[Optional[float]]:
        return [self.compare(query, g) for g in (gallery or [])]

    # -- the identity layer's video-pass interface (player_identity_io.embed_video)
    def embed(self, frame_bgr, boxes) -> List[Optional[np.ndarray]]:
        out = []
        for b in boxes or []:
            out.append(self.extract_embedding(_crop(frame_bgr, b)))
        return out

    def meta(self) -> dict:
        return {"provider": self.name, "status": self.status, "reason": self.reason,
                "is_a_trained_person_reid_model": self.available(),
                "model": self.model_info or None,
                "rejected_crops": dict(self.rejected)}

    # -- for subclasses
    min_height_px = 64
    min_width_px = 24

    def _valid_crop(self, crop):
        if crop is None:
            return False, "INVALID_CROP_NONE"
        arr = np.asarray(crop)
        if arr.ndim != 3 or arr.shape[2] != 3 or arr.size == 0:
            return False, "INVALID_CROP_SHAPE"
        if not np.isfinite(arr.astype(np.float64)).all():
            return False, "INVALID_CROP_NONFINITE"
        if arr.shape[0] < self.min_height_px or arr.shape[1] < self.min_width_px:
            return False, "LOW_QUALITY_TOO_SMALL"
        if float(arr.std()) < 2.0:
            return False, "LOW_QUALITY_FLAT"
        return True, None

    def _embed(self, crop) -> np.ndarray:            # pragma: no cover - subclasses only
        raise NotImplementedError


class DisabledReID(PersonReIDProvider):
    name = "disabled"

    def __init__(self, reason: str = "cross-cut ReID is switched off (v5.cross_cut_reid)"):
        super().__init__(reason, status=DISABLED)


class ApprovedCheckpointReID(PersonReIDProvider):
    """
    A TorchScript person-ReID checkpoint named in config/reid_models.json. Loaded lazily,
    verified by sha256 first; any failure leaves the provider UNAVAILABLE with the reason.
    """

    def __init__(self, entry: dict):
        super().__init__()
        self.name = entry.get("name", "unnamed")
        self.model_info = {k: entry.get(k) for k in REQUIRED_FIELDS if k != "path"}
        missing = [k for k in REQUIRED_FIELDS if not entry.get(k)]
        if missing:
            self.reason = f"registry entry incomplete: {missing}"
            return
        if entry["architecture"] in REFUSED_ARCHITECTURES:
            self.reason = f"{entry['architecture']} is not a person-ReID model"
            return
        path = entry["path"] if os.path.isabs(entry["path"]) else os.path.join(ROOT, entry["path"])
        if not os.path.exists(path):
            self.reason = f"checkpoint not found: {entry['path']}"
            return
        got = _sha256(path)
        if got != entry["sha256"]:
            self.reason = f"checkpoint hash {got[:12]} != registered {entry['sha256'][:12]}"
            return
        try:
            import torch
            self._torch = torch
            self._model = torch.jit.load(path, map_location="cpu").eval()
            self._size = tuple(int(v) for v in entry["input_size"])      # (h, w)
            self.min_height_px = max(16, self._size[0] // 4)
        except Exception as exc:                                          # noqa: BLE001
            self.reason = f"model load failed: {type(exc).__name__}: {exc}"[:200]
            return
        self.status, self.reason = AVAILABLE, None
        self.model_info["sha256"] = got

    def _embed(self, crop) -> np.ndarray:
        import cv2
        h, w = self._size
        img = cv2.resize(np.asarray(crop), (w, h), interpolation=cv2.INTER_LINEAR)
        x = img[:, :, ::-1].astype(np.float32) / 255.0          # BGR -> RGB
        x = (x - np.array([0.485, 0.456, 0.406], np.float32)) / \
            np.array([0.229, 0.224, 0.225], np.float32)
        t = self._torch.from_numpy(np.ascontiguousarray(x.transpose(2, 0, 1)))[None]
        with self._torch.no_grad():
            return self._model(t)[0].cpu().numpy().astype(np.float64)


def registry(path: str = REGISTRY) -> dict:
    if not os.path.exists(path):
        return {"models": []}
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {"models": [], "error": "unreadable registry"}
    return data if isinstance(data.get("models"), list) else {"models": []}


def approved_names(path: str = REGISTRY) -> List[str]:
    return [m.get("name") for m in registry(path)["models"] if m.get("name")]


def make_person_reid(name: Optional[str], enabled: bool = True,
                     path: str = REGISTRY) -> PersonReIDProvider:
    """Never raises; returns an UNAVAILABLE provider with the reason when anything is wrong."""
    if not enabled:
        return DisabledReID()
    if not name or name == "none":
        return PersonReIDProvider()
    entry = next((m for m in registry(path)["models"] if m.get("name") == name), None)
    if entry is None:
        return PersonReIDProvider(f"{name!r} is not in config/reid_models.json (approved: "
                                  f"{approved_names(path) or 'none'})")
    try:
        return ApprovedCheckpointReID(entry)
    except Exception as exc:                                              # noqa: BLE001
        return PersonReIDProvider(f"{type(exc).__name__}: {exc}"[:200])


# ---------------------------------------------------------------------- helpers
def _unit(e) -> Optional[np.ndarray]:
    if e is None:
        return None
    v = np.asarray(e, np.float64).ravel()
    if v.size == 0 or not np.isfinite(v).all():
        return None
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-9 else None


def _crop(frame, box):
    if frame is None or box is None:
        return None
    try:
        x1, y1, x2, y2 = (int(round(float(v))) for v in box)
    except (TypeError, ValueError):
        return None
    h, w = frame.shape[:2]
    x1, y1, x2, y2 = max(0, x1), max(0, y1), min(w, x2), min(h, y2)
    if x2 <= x1 or y2 <= y1:
        return None
    return frame[y1:y2, x1:x2]


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
