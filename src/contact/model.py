"""
Contact detection models (Phases 6 and 8): rule-based baseline, MLP, GRU, TCN.

WHY THE RULE BASELINE IS IN HERE
    Phase 6 asks for a comparison against the existing detector and against a rule-based
    proximity baseline. The existing detector cannot be re-run cheaply frame by frame on
    cached windows - it needs racket boxes this corpus does not have - so it is measured
    separately, in its own harness, under its own calibrated config. What lives here is the
    STRONGEST RULE AVAILABLE ON THIS FEATURE SET: a proximity-and-discontinuity rule over
    wrist distance and shuttle direction change, with its thresholds fitted on validation.

    That is the honest baseline for a learned model to beat. A learned model that cannot beat
    two thresholds over the same features has not earned its parameters.

RECALL IS THE OBJECTIVE, AND THE LOSS SAYS SO
    Missed contacts cost downstream stroke classification and rally segmentation outright,
    while a false positive is absorbed by temporal NMS and by the rally state machine's
    hysteresis. So the training loss is asymmetric by construction - `pos_weight` on the
    positive class - and the threshold is chosen afterwards on validation. The asymmetry is a
    declared decision, not a tuned hyperparameter.

NORMALISATION TRAVELS WITH THE WEIGHTS
    Feature standardisation is a module buffer applied inside `forward`, fitted on TRAIN only.
    A scaler kept beside the model is a scaler that can be forgotten at inference.
"""
from __future__ import annotations

import math
from typing import Any, Dict, Optional, Sequence, Tuple

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

MODEL_VERSION = "contact_model/1"

ARCH_RULE = "rule"
ARCH_MLP = "mlp"
ARCH_GRU = "gru"
ARCH_TCN = "tcn"
LEARNED_ARCHITECTURES = (ARCH_MLP, ARCH_GRU, ARCH_TCN)
ARCHITECTURES = (ARCH_RULE,) + LEARNED_ARCHITECTURES


class ModelError(ValueError):
    """An architecture or shape contract was violated."""


# ============================================================ rule baseline
class ProximityRuleBaseline:
    """
    The strongest rule available on this feature set. Two thresholds, fitted on validation.

    Score for the centre frame:
        closeness    = 1 - min(1, min_wrist_dist / d0)       how near a wrist the shuttle is
        discontinuity= max(direction_change_norm, speed_change_symmetric)

        score = min(closeness, discontinuity)

    `min` rather than a weighted sum: a contact needs BOTH a hand near the shuttle AND the
    shuttle's motion to break. A sum lets a very close wrist alone carry a frame, which is
    exactly the false positive the existing detector's confounder guard exists to catch.

    `d0` is the wrist-distance scale in normalised court units, fitted on validation. It plays
    the role the racket-diagonal normalisation plays in the existing detector, but measured in
    court units rather than in racket pixels - so it does not depend on the racket's apparent
    size, which varies with court depth and was one of the audit's contributing causes.
    """

    def __init__(self, d0: float = 0.10):
        self.d0 = float(d0)
        self.arch = ARCH_RULE

    def score_windows(self, X: np.ndarray, centre: int,
                      idx: Dict[str, int]) -> np.ndarray:
        """`X` is (N, T, F). Reads only the centre frame's features."""
        if X.ndim != 3:
            raise ModelError(f"expected (N, T, F), got {tuple(X.shape)}")
        c = X[:, centre, :]
        wd = c[:, idx["interaction.min_wrist_dist"]]
        present = c[:, idx["shuttle.present"]]
        dirn = c[:, idx["shuttle.direction_change_deg_norm"]]
        spd = c[:, idx["shuttle.speed_change_symmetric"]]
        closeness = 1.0 - np.minimum(1.0, wd / max(1e-9, self.d0))
        closeness = np.clip(closeness, 0.0, 1.0)
        # A zero wrist distance with no shuttle present is an absent measurement, not a
        # perfect one. The mask makes that explicit rather than letting it score 1.0.
        closeness = np.where(present > 0.5, closeness, 0.0)
        disc = np.maximum(dirn, spd)
        return np.minimum(closeness, disc).astype(np.float32)

    def describe(self) -> Dict[str, Any]:
        return {"model_version": MODEL_VERSION, "architecture": ARCH_RULE,
                "wrist_distance_scale_court_units": self.d0,
                "parameters": 1,
                "rule": "min(closeness_to_nearest_wrist, shuttle_discontinuity)",
                "why_min": ("a contact needs both a hand near the shuttle and the shuttle's "
                            "motion to break; a sum would let proximity alone carry a frame")}


# ============================================================ learned components
class FeatureNormaliser(nn.Module):
    """Per-feature standardisation held as buffers so it travels with the weights."""

    def __init__(self, n_features: int):
        super().__init__()
        self.register_buffer("mean", torch.zeros(n_features))
        self.register_buffer("scale", torch.ones(n_features))
        self.register_buffer("mask", torch.ones(n_features))
        self.register_buffer("fitted", torch.zeros(1))

    @torch.no_grad()
    def fit(self, x: torch.Tensor) -> "FeatureNormaliser":
        if x.dim() != 3:
            raise ModelError(f"expected (N, T, F), got {tuple(x.shape)}")
        flat = x.reshape(-1, x.shape[-1]).float()
        self.mean.copy_(flat.mean(0))
        std = flat.std(0)
        # A zero-variance feature carries no information and must not be amplified into noise.
        self.scale.copy_(torch.where(std < 1e-6, torch.ones_like(std), std))
        self.fitted.fill_(1.0)
        return self

    @torch.no_grad()
    def set_mask(self, mask: np.ndarray) -> "FeatureNormaliser":
        """
        Ablation mask, applied AFTER standardisation.

        Zeroing a standardised channel sets it to its training mean, which is the correct
        "this information is unavailable" signal. Zeroing the raw value would instead assert a
        specific measurement.
        """
        self.mask.copy_(torch.as_tensor(mask, dtype=self.mask.dtype))
        return self

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return ((x - self.mean) / self.scale) * self.mask


class AttentionPool(nn.Module):
    """Learned pooling over time. Mean would dilute the contact frame; max would lose the swing."""

    def __init__(self, dim: int):
        super().__init__()
        self.score = nn.Linear(dim, 1)

    def forward(self, h: torch.Tensor) -> torch.Tensor:
        w = torch.softmax(self.score(h).squeeze(-1), dim=1)
        return torch.einsum("nt,ntd->nd", w, h)

    def weights(self, h: torch.Tensor) -> torch.Tensor:
        return torch.softmax(self.score(h).squeeze(-1), dim=1)


class MLPBackbone(nn.Module):
    """Flattens the window. The baseline that says how much needs temporal structure."""

    def __init__(self, window: int, n_features: int, hidden: int = 256,
                 dropout: float = 0.3):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(window * n_features, hidden), nn.ReLU(), nn.Dropout(dropout),
            nn.Linear(hidden, hidden // 2), nn.ReLU(), nn.Dropout(dropout))
        self.out_dim = hidden // 2

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x.flatten(1))


class GRUBackbone(nn.Module):
    """Per-frame projection -> 2-layer bidirectional GRU -> attention pooling."""

    def __init__(self, n_features: int, proj: int = 96, hidden: int = 96,
                 layers: int = 2, dropout: float = 0.3, bidirectional: bool = True):
        super().__init__()
        self.proj = nn.Sequential(nn.Linear(n_features, proj), nn.ReLU(),
                                  nn.LayerNorm(proj))
        self.gru = nn.GRU(proj, hidden, num_layers=layers, batch_first=True,
                          bidirectional=bidirectional,
                          dropout=dropout if layers > 1 else 0.0)
        d = hidden * (2 if bidirectional else 1)
        self.pool = AttentionPool(d)
        self.drop = nn.Dropout(dropout)
        self.out_dim = d

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        h, _ = self.gru(self.proj(x))
        return self.drop(self.pool(h))

    def attention(self, x: torch.Tensor) -> torch.Tensor:
        h, _ = self.gru(self.proj(x))
        return self.pool.weights(h)


class _TCNBlock(nn.Module):
    """One dilated residual block, left-padded so it never reads its own future."""

    def __init__(self, cin: int, cout: int, k: int, dilation: int, dropout: float):
        super().__init__()
        self.pad = (k - 1) * dilation
        self.c1 = nn.Conv1d(cin, cout, k, dilation=dilation)
        self.c2 = nn.Conv1d(cout, cout, k, dilation=dilation)
        self.n1 = nn.BatchNorm1d(cout)
        self.n2 = nn.BatchNorm1d(cout)
        self.drop = nn.Dropout(dropout)
        self.down = nn.Conv1d(cin, cout, 1) if cin != cout else None

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        y = F.relu(self.n1(self.c1(F.pad(x, (self.pad, 0)))))
        y = self.drop(y)
        y = F.relu(self.n2(self.c2(F.pad(y, (self.pad, 0)))))
        y = self.drop(y)
        res = x if self.down is None else self.down(x)
        return F.relu(y + res)


class TCNBackbone(nn.Module):
    """Dilated causal convolutions. Receptive field reported, not guessed."""

    def __init__(self, n_features: int, channels: Sequence[int] = (96, 96, 96),
                 kernel: int = 3, dropout: float = 0.2):
        super().__init__()
        blocks = []
        cin = n_features
        rf = 1
        for i, cout in enumerate(channels):
            d = 2 ** i
            blocks.append(_TCNBlock(cin, cout, kernel, d, dropout))
            rf += 2 * (kernel - 1) * d
            cin = cout
        self.blocks = nn.Sequential(*blocks)
        self.receptive_field = rf
        self.pool = AttentionPool(cin)
        self.out_dim = cin

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        h = self.blocks(x.transpose(1, 2)).transpose(1, 2)
        return self.pool(h)

    def attention(self, x: torch.Tensor) -> torch.Tensor:
        h = self.blocks(x.transpose(1, 2)).transpose(1, 2)
        return self.pool.weights(h)


class ContactModel(nn.Module):
    """
    Binary contact probability for the window's anchor frame.

    Carries its own window mode and ablation arm so a checkpoint cannot be served under a
    different causality regime or with a different feature subset than it was fitted on.
    """

    def __init__(self, window: int, n_features: int, arch: str = ARCH_TCN,
                 window_mode: str = "offline", hidden: int = 96, dropout: float = 0.3,
                 ablation_arm: str = "E_full"):
        super().__init__()
        if arch not in LEARNED_ARCHITECTURES:
            raise ModelError(f"unknown learned architecture {arch!r}; expected "
                             f"{LEARNED_ARCHITECTURES}")
        self.arch = arch
        self.window = int(window)
        self.n_features = int(n_features)
        self.window_mode = str(window_mode)
        self.ablation_arm = str(ablation_arm)
        self.norm = FeatureNormaliser(n_features)
        if arch == ARCH_MLP:
            self.backbone: nn.Module = MLPBackbone(window, n_features, hidden * 2, dropout)
        elif arch == ARCH_GRU:
            self.backbone = GRUBackbone(n_features, hidden, hidden, 2, dropout)
        else:
            self.backbone = TCNBackbone(n_features, (hidden, hidden, hidden), 3,
                                        max(0.0, dropout - 0.1))
        self.head = nn.Linear(self.backbone.out_dim, 1)

    @property
    def causal_safe(self) -> bool:
        """True when no frame after the anchor is read. Decided by the WINDOW, not the arch."""
        return self.window_mode == "online"

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        if x.dim() != 3:
            raise ModelError(f"expected (N, T, F), got {tuple(x.shape)}")
        if x.shape[1] != self.window or x.shape[2] != self.n_features:
            raise ModelError(
                f"this model was built for windows of ({self.window}, {self.n_features}) "
                f"and was given ({x.shape[1]}, {x.shape[2]}). A silently reshaped window "
                f"would be a different feature space.")
        return self.head(self.backbone(self.norm(x))).squeeze(-1)

    def attention(self, x: torch.Tensor) -> Optional[torch.Tensor]:
        fn = getattr(self.backbone, "attention", None)
        return None if fn is None else fn(self.norm(x))

    def parameter_count(self) -> int:
        return sum(p.numel() for p in self.parameters())

    def describe(self) -> Dict[str, Any]:
        d = {
            "model_version": MODEL_VERSION,
            "architecture": self.arch,
            "window_mode": self.window_mode,
            "causal_safe": self.causal_safe,
            "window_frames": self.window,
            "features_per_frame": self.n_features,
            "ablation_arm": self.ablation_arm,
            "parameters": self.parameter_count(),
            "output": "single logit -> sigmoid contact probability for the anchor frame",
            "normalisation": "per-feature standardisation in module buffers, fitted on "
                             "TRAIN only",
            "racket_features": False,
        }
        if isinstance(self.backbone, TCNBackbone):
            d["receptive_field_frames"] = self.backbone.receptive_field
        return d


def build_model(arch: str, window: int, n_features: int, window_mode: str = "offline",
                hidden: int = 96, dropout: float = 0.3,
                ablation_arm: str = "E_full") -> ContactModel:
    return ContactModel(window, n_features, arch, window_mode, hidden, dropout,
                        ablation_arm)


class RecallWeightedBCE(nn.Module):
    """
    Class-weighted BCE with an optional focal term.

    `pos_weight` is the declared asymmetry: a missed contact costs a stroke and can cost a
    rally boundary, while a false positive is absorbed by temporal NMS and by the rally state
    machine's hysteresis. With `gamma = 0` this is exactly weighted BCE, which is why both
    live in one code path - a second implementation would be a second thing to drift.
    """

    def __init__(self, pos_weight: float = 1.0, gamma: float = 0.0):
        super().__init__()
        self.register_buffer("pos_weight", torch.tensor(float(pos_weight)))
        self.gamma = float(gamma)

    def forward(self, logits: torch.Tensor, target: torch.Tensor) -> torch.Tensor:
        t = target.float()
        bce = F.binary_cross_entropy_with_logits(
            logits, t, pos_weight=self.pos_weight, reduction="none")
        if self.gamma <= 0.0:
            return bce.mean()
        p = torch.sigmoid(logits)
        pt = torch.where(t > 0.5, p, 1.0 - p)
        return (((1.0 - pt) ** self.gamma) * bce).mean()
