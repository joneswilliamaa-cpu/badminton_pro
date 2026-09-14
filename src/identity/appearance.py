"""
Appearance embedding for identity - an INTERFACE and an EXPERIMENT, not a promotion.

WHY THIS IS NOT WIRED INTO PRODUCTION BY DEFAULT
    The measured error analysis on the frozen episodes attributes only 2 of 10 continuity
    errors to appearance; the rest are geometric. Adding a second network to the per-frame
    path is a real cost - VRAM, latency, another checkpoint to pin - and the brief is
    explicit that it must not be paid on a hunch. So this module exists in three states,
    the default is DISABLED, and `scripts/identity_appearance_experiment.py` is what
    decides whether the state should ever change.

THREE STATES, AND WHAT EACH MEANS
    disabled       no model is loaded, `extract` returns None, and the identity evidence
                   carries `appearance = null`. NOT zero - the evidence was never sought.
    experimental   embeddings are computed and REPORTED but carry weight 0 in the
                   production decision. Use to gather evidence on live footage without
                   letting it change an answer.
    enabled        embeddings participate in the decision at their configured weight.
                   Reachable only by a config change that a measurement justified.

TWO EMBEDDERS ARE COMPARED, ON PURPOSE
    HSV_HISTOGRAM  a torso colour histogram. Costs nothing, needs no checkpoint, and on
                   racket sports is a strong baseline because kit colour IS the identity
                   signal a human uses at this resolution.
    RESNET50_IMAGENET  a generic ImageNet-pretrained embedding. It is NOT a person-ReID
                   model and is not presented as one; it is the strongest
                   no-training-required deep descriptor available in this environment,
                   and naming it accurately matters more than the result looking good.

    Comparing a free baseline against a costly one is the only way the eventual answer
    ("is the deep model worth its cost") can mean anything.

AGGREGATION IS OVER MULTIPLE FRAMES, ALWAYS
    A single crop is one sample of a noisy process - motion blur, a turn away from
    camera, a partial occlusion. `aggregate` reduces several observations to one vector
    and the method is configurable, because which one is right is an empirical question
    and the experiment answers it.
"""
from __future__ import annotations

import math
from typing import List, Optional, Sequence

import numpy as np

DISABLED = "disabled"
EXPERIMENTAL = "experimental"
ENABLED = "enabled"
MODES = (DISABLED, EXPERIMENTAL, ENABLED)

HSV_HISTOGRAM = "hsv_histogram"
RESNET50_IMAGENET = "resnet50_imagenet"
BACKENDS = (HSV_HISTOGRAM, RESNET50_IMAGENET)

MEDIAN = "median"
NORMALISED_MEAN = "normalised_mean"
QUALITY_WEIGHTED_MEAN = "quality_weighted_mean"
AGGREGATIONS = (MEDIAN, NORMALISED_MEAN, QUALITY_WEIGHTED_MEAN)


def _l2(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return v if n < 1e-9 else v / n


def cosine(a, b) -> Optional[float]:
    """Cosine similarity mapped to [0, 1]. None if either side is missing."""
    if a is None or b is None:
        return None
    x, y = np.asarray(a, np.float64), np.asarray(b, np.float64)
    if x.shape != y.shape or not np.isfinite(x).all() or not np.isfinite(y).all():
        return None
    d = float(np.linalg.norm(x) * np.linalg.norm(y))
    if d < 1e-9:
        return None
    return float(np.clip((float(np.dot(x, y)) / d + 1.0) / 2.0, 0.0, 1.0))


def torso_crop(frame_bgr: np.ndarray, box_xyxy, top=0.15, bottom=0.60):
    """
    The TORSO band of a player box, which is where the kit is.

    Head and legs are cropped away deliberately: the head is a few pixels at far-court
    scale and the legs are mostly bare skin and court, so both add variance without
    adding identity. The band is a fixed fraction of the box so it means the same thing
    at every player scale.
    """
    h, w = frame_bgr.shape[:2]
    x1, y1, x2, y2 = [float(v) for v in box_xyxy]
    bh = y2 - y1
    ty1 = int(max(0, math.floor(y1 + top * bh)))
    ty2 = int(min(h, math.ceil(y1 + bottom * bh)))
    tx1 = int(max(0, math.floor(x1)))
    tx2 = int(min(w, math.ceil(x2)))
    if tx2 - tx1 < 4 or ty2 - ty1 < 4:
        return None
    return frame_bgr[ty1:ty2, tx1:tx2]


class AppearanceEmbedder:
    """
    The interface STEP 5 asks for: `extract(player_crops) -> embeddings`.

    Construction never loads a model in `disabled` mode, so a production run that does not
    want appearance pays nothing at all - not even the import.
    """

    def __init__(self, mode: str = DISABLED, backend: str = HSV_HISTOGRAM,
                 device: str = "cpu", aggregation: str = QUALITY_WEIGHTED_MEAN,
                 min_box_height_px: float = 60.0, hist_bins=(12, 8, 4)):
        if mode not in MODES:
            raise ValueError(f"appearance mode must be one of {MODES}, got {mode!r}")
        if backend not in BACKENDS:
            raise ValueError(f"appearance backend must be one of {BACKENDS}, "
                             f"got {backend!r}")
        if aggregation not in AGGREGATIONS:
            raise ValueError(f"aggregation must be one of {AGGREGATIONS}, "
                             f"got {aggregation!r}")
        self.mode = mode
        self.backend = backend
        self.device = device
        self.aggregation = aggregation
        self.min_box_height_px = float(min_box_height_px)
        self.hist_bins = tuple(hist_bins)
        self._model = None
        self._tf = None
        self.skipped = {"too_small": 0, "bad_crop": 0, "disabled": 0}
        if mode != DISABLED and backend == RESNET50_IMAGENET:
            self._load_resnet()

    @property
    def active(self) -> bool:
        return self.mode != DISABLED

    @property
    def influences_decision(self) -> bool:
        """Only `enabled` may change an answer. `experimental` observes and reports."""
        return self.mode == ENABLED

    def _load_resnet(self):
        import torch
        import torchvision
        from torchvision.models import ResNet50_Weights
        w = ResNet50_Weights.IMAGENET1K_V2
        m = torchvision.models.resnet50(weights=w)
        m.fc = torch.nn.Identity()            # 2048-d pooled features
        self._model = m.eval().to(self.device)
        self._tf = w.transforms()
        self._torch = torch

    # ------------------------------------------------------------------- extract
    def extract(self, player_crops: Sequence[np.ndarray]) -> List[Optional[np.ndarray]]:
        """
        One embedding per input crop, in input order, `None` where it could not be made.

        Index alignment is the safety property, exactly as in the pose component: a crop
        that is too small or unreadable yields None in its own slot rather than shifting
        every later embedding onto the wrong player.
        """
        if not self.active:
            self.skipped["disabled"] += len(player_crops)
            return [None] * len(player_crops)
        out: List[Optional[np.ndarray]] = []
        usable, idx = [], []
        for i, c in enumerate(player_crops):
            if c is None or c.size == 0 or c.shape[0] < 4 or c.shape[1] < 4:
                self.skipped["bad_crop"] += 1
                out.append(None)
                continue
            if c.shape[0] < self.min_box_height_px * 0.45:
                # the torso band is ~45% of the box, so this is the box-height floor
                self.skipped["too_small"] += 1
                out.append(None)
                continue
            out.append(None)
            usable.append(c)
            idx.append(i)
        if not usable:
            return out
        vecs = (self._hsv(usable) if self.backend == HSV_HISTOGRAM
                else self._resnet(usable))
        for i, v in zip(idx, vecs):
            out[i] = v
        return out

    def _hsv(self, crops) -> List[np.ndarray]:
        import cv2
        hb, sb, vb = self.hist_bins
        out = []
        for c in crops:
            hsv = cv2.cvtColor(c, cv2.COLOR_BGR2HSV)
            hist = cv2.calcHist([hsv], [0, 1, 2], None, [hb, sb, vb],
                                [0, 180, 0, 256, 0, 256])
            out.append(_l2(hist.flatten().astype(np.float64)))
        return out

    def _resnet(self, crops) -> List[np.ndarray]:
        import cv2
        torch = self._torch
        batch = []
        for c in crops:
            rgb = cv2.cvtColor(c, cv2.COLOR_BGR2RGB)
            t = torch.from_numpy(rgb).permute(2, 0, 1)
            batch.append(self._tf(t))
        x = torch.stack(batch).to(self.device)
        with torch.inference_mode():
            f = self._model(x).float().cpu().numpy()
        return [_l2(v.astype(np.float64)) for v in f]

    # ----------------------------------------------------------------- aggregate
    def aggregate(self, embeddings: Sequence[Optional[np.ndarray]],
                  qualities: Optional[Sequence[float]] = None):
        """
        Reduce several observations of one track to a single vector, plus its spread.

        Returns `(vector, variance, n_used)`. The variance is the mean cosine DISTANCE of
        each sample from the aggregate - a track whose appearance is inconsistent across
        frames should not be trusted as strongly as one whose is stable, and the
        assignment layer is given the number rather than left to assume.
        """
        vs = [np.asarray(e, np.float64) for e in embeddings if e is not None]
        if not vs:
            return None, None, 0
        M = np.stack(vs)
        if self.aggregation == MEDIAN:
            v = np.median(M, axis=0)
        elif self.aggregation == NORMALISED_MEAN:
            v = np.mean(np.stack([_l2(r) for r in M]), axis=0)
        else:
            q = None
            if qualities is not None:
                q = np.array([w for w, e in zip(qualities, embeddings)
                              if e is not None], np.float64)
                if q.size != M.shape[0] or not np.isfinite(q).all() or q.sum() <= 0:
                    q = None
            if q is None:
                q = np.ones(M.shape[0], np.float64)
            v = np.average(np.stack([_l2(r) for r in M]), axis=0, weights=q)
        v = _l2(v)
        sims = [cosine(r, v) for r in M]
        sims = [s for s in sims if s is not None]
        var = float(np.mean([1.0 - s for s in sims])) if sims else None
        return v, (None if var is None else round(var, 5)), int(M.shape[0])

    def meta(self) -> dict:
        return {"mode": self.mode, "backend": self.backend,
                "aggregation": self.aggregation,
                "influences_decision": self.influences_decision,
                "min_box_height_px": self.min_box_height_px,
                "embedding_dim": (int(np.prod(self.hist_bins))
                                  if self.backend == HSV_HISTOGRAM else 2048),
                "is_a_trained_person_reid_model": False,
                "skipped": dict(self.skipped)}
