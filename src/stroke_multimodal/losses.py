"""
Losses. The classification loss is the EXISTING src/stroke/model.py FocalLoss (gamma 0 = class-
weighted cross-entropy); class weights come from TRAIN counts only. The optional hierarchical
auxiliary head (ablation arm H) adds a SERVE / NON_SERVE cross-entropy - the family is derived
from the frozen class mapping, never from a label source.
"""
from __future__ import annotations

import os
import sys
from typing import Dict

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke.model import FocalLoss                                   # noqa: E402
from src.stroke_multimodal import config as C                           # noqa: E402

WEIGHTING = ("none", "inverse", "sqrt_inverse")


def class_weights(counts: np.ndarray, scheme: str) -> np.ndarray:
    """Per-class weights from TRAIN counts, mean 1 over present classes; absent classes get 0."""
    if scheme not in WEIGHTING:
        raise ValueError("unknown class weighting %r (one of %s)" % (scheme, WEIGHTING))
    counts = np.asarray(counts, np.float64)
    w = np.zeros(len(counts), np.float32)
    present = counts > 0
    if not present.any():
        raise ValueError("no class has a training sample")
    if scheme == "none":
        w[present] = 1.0
    else:
        inv = counts[present].sum() / (present.sum() * counts[present])
        w[present] = inv if scheme == "inverse" else np.sqrt(inv)
    w[present] = w[present] / w[present].mean()
    return w


def serve_family() -> torch.Tensor:
    """class id -> 1 for the SERVE family, 0 otherwise (from the frozen mapping)."""
    return torch.as_tensor([1 if k in C.SERVE_KEYS else 0 for k in C.CLASS_KEYS])


class StrokeLoss(nn.Module):
    def __init__(self, weights: np.ndarray, gamma: float = 0.0, label_smoothing: float = 0.0,
                 aux_weight: float = 0.0):
        super().__init__()
        self.cls = FocalLoss(torch.as_tensor(weights, dtype=torch.float32), gamma,
                             label_smoothing)
        self.aux_weight = float(aux_weight)
        self.register_buffer("family", serve_family())

    def forward(self, out: Dict[str, torch.Tensor], y: torch.Tensor) -> torch.Tensor:
        loss = self.cls(out["logits"].float(), y)
        if self.aux_weight > 0 and "family_logits" in out:
            loss = loss + self.aux_weight * F.cross_entropy(out["family_logits"].float(),
                                                            self.family[y])
        return loss
