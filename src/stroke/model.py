"""
Lightweight temporal stroke classifiers: MLP, GRU, TCN.

WHY NO TRANSFORMER
    Phase 6 asks for the simplest model that classifies reliably, and the corpus is
    9,000-odd training windows over 12 classes. A transformer's attention has more
    parameters than there are samples, and its advantage - long-range dependence - is
    irrelevant over 31 frames. All three models here fit comfortably in an RTX 3060's
    memory alongside the perception stack.

THE THREE ARCHITECTURES, AND WHAT EACH IS FOR
    MLP   Flattens the window. The baseline that says how much of the task is solvable
          from a bag of frames with no temporal structure at all. If the GRU cannot beat
          it, the sequence model is not earning its keep.
    GRU   Per-frame projection, then a 2-layer bidirectional GRU, then attention pooling.
          This is the recommended architecture from the brief.
    TCN   Dilated causal convolutions. Cheaper than the GRU and the natural choice if the
          model ever has to run per-frame in a streaming loop.

CAUSALITY IS A PROPERTY OF THE MODEL, NOT ONLY OF THE WINDOW
    A bidirectional GRU reads the whole window at once, so it is legitimate only in
    OFFLINE mode. In ONLINE mode the window already ends at the contact frame, but a
    bidirectional pass over it would still let frame t-30 see frame t, which is fine
    causally - every frame in the window is in the past. So bidirectionality is allowed in
    both modes, and what `online` guarantees is that no frame AFTER the contact is read.
    `TemporalStrokeModel.causal_safe` records this explicitly so the distinction is not
    left to a reader's inference.

NORMALISATION LIVES IN THE MODEL
    Feature standardisation is stored as buffers on the module and applied inside
    `forward`. That is deliberate: a scaler kept beside the model is a scaler that can be
    forgotten at inference, which is exactly the train/inference mismatch that broke the
    previous stroke arm. Statistics are fitted on TRAIN ONLY.
"""
from __future__ import annotations

import math
from typing import Any, Dict, Optional, Sequence

import torch
import torch.nn as nn
import torch.nn.functional as F

MODEL_VERSION = "stroke_temporal_model/1"

ARCH_MLP = "mlp"
ARCH_GRU = "gru"
ARCH_TCN = "tcn"
ARCHITECTURES = (ARCH_MLP, ARCH_GRU, ARCH_TCN)


class ModelError(ValueError):
    """An architecture or shape contract was violated."""


class FeatureNormaliser(nn.Module):
    """
    Per-feature standardisation held as module buffers, so it travels with the weights.

    Constant features get scale 1.0 rather than 1/0. A feature with zero training variance
    carries no information and must not be amplified into noise.
    """

    def __init__(self, n_features: int):
        super().__init__()
        self.register_buffer("mean", torch.zeros(n_features))
        self.register_buffer("scale", torch.ones(n_features))
        self.register_buffer("fitted", torch.zeros(1))

    @torch.no_grad()
    def fit(self, x: torch.Tensor) -> "FeatureNormaliser":
        """`x` is (N, T, F). Statistics are pooled over samples and time."""
        if x.dim() != 3:
            raise ModelError(f"expected (N, T, F), got {tuple(x.shape)}")
        flat = x.reshape(-1, x.shape[-1]).float()
        self.mean.copy_(flat.mean(0))
        std = flat.std(0)
        std = torch.where(std < 1e-6, torch.ones_like(std), std)
        self.scale.copy_(std)
        self.fitted.fill_(1.0)
        return self

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return (x - self.mean) / self.scale


class AttentionPool(nn.Module):
    """
    Learned pooling over time.

    Mean pooling would dilute the contact frame, which is where most of the signal is; max
    pooling would keep one frame and throw away the swing. A learned weight per frame lets
    the model decide, and the weights are inspectable in the evaluation report.
    """

    def __init__(self, dim: int):
        super().__init__()
        self.score = nn.Linear(dim, 1)

    def forward(self, h: torch.Tensor) -> torch.Tensor:
        w = torch.softmax(self.score(h).squeeze(-1), dim=1)
        return torch.einsum("nt,ntd->nd", w, h)

    def weights(self, h: torch.Tensor) -> torch.Tensor:
        return torch.softmax(self.score(h).squeeze(-1), dim=1)


class MLPBackbone(nn.Module):
    """Flatten the window. No temporal structure, on purpose."""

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

    def __init__(self, n_features: int, proj: int = 128, hidden: int = 128,
                 layers: int = 2, dropout: float = 0.3, bidirectional: bool = True):
        super().__init__()
        self.proj = nn.Sequential(
            nn.Linear(n_features, proj), nn.ReLU(), nn.LayerNorm(proj))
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
    """One dilated residual block. Left-padded, so it never reads its own future."""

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
    """Dilated causal convolutions. Receptive field is reported, not guessed."""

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


class TemporalStrokeModel(nn.Module):
    """
    One source dataset's classifier. Carries its own taxonomy identity and window mode.

    `source_dataset` and `window_mode` are attributes rather than external bookkeeping so
    a checkpoint cannot be applied to the wrong corpus or the wrong causality regime
    without the mismatch being detectable.
    """

    def __init__(self, n_classes: int, window: int, n_features: int,
                 arch: str = ARCH_GRU, source_dataset: str = "",
                 window_mode: str = "offline", hidden: int = 128,
                 dropout: float = 0.3, **kw):
        super().__init__()
        if arch not in ARCHITECTURES:
            raise ModelError(f"unknown architecture {arch!r}; expected {ARCHITECTURES}")
        if n_classes < 2:
            raise ModelError(f"a classifier needs at least 2 classes, got {n_classes}")
        self.arch = arch
        self.n_classes = int(n_classes)
        self.window = int(window)
        self.n_features = int(n_features)
        self.source_dataset = str(source_dataset)
        self.window_mode = str(window_mode)
        self.norm = FeatureNormaliser(n_features)
        if arch == ARCH_MLP:
            self.backbone: nn.Module = MLPBackbone(window, n_features, hidden * 2, dropout)
        elif arch == ARCH_GRU:
            self.backbone = GRUBackbone(n_features, hidden, hidden, 2, dropout)
        else:
            self.backbone = TCNBackbone(n_features, (hidden, hidden, hidden), 3,
                                        max(0.0, dropout - 0.1))
        self.head = nn.Linear(self.backbone.out_dim, self.n_classes)

    @property
    def causal_safe(self) -> bool:
        """
        True when nothing after the contact frame is read.

        This is decided by the WINDOW, not the architecture: an online window ends on the
        contact frame, so even a bidirectional pass over it only sees the past.
        """
        return self.window_mode == "online"

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        if x.dim() != 3:
            raise ModelError(f"expected (N, T, F), got {tuple(x.shape)}")
        if x.shape[1] != self.window or x.shape[2] != self.n_features:
            raise ModelError(
                f"this model was built for windows of ({self.window}, "
                f"{self.n_features}) and was given ({x.shape[1]}, {x.shape[2]}). A "
                f"silently reshaped window would be a different feature space.")
        return self.head(self.backbone(self.norm(x)))

    def attention(self, x: torch.Tensor) -> Optional[torch.Tensor]:
        """Per-frame attention weights, where the backbone has them."""
        fn = getattr(self.backbone, "attention", None)
        if fn is None:
            return None
        return fn(self.norm(x))

    def parameter_count(self) -> int:
        return sum(p.numel() for p in self.parameters())

    def describe(self) -> Dict[str, Any]:
        d = {
            "model_version": MODEL_VERSION,
            "architecture": self.arch,
            "source_dataset": self.source_dataset,
            "window_mode": self.window_mode,
            "causal_safe": self.causal_safe,
            "window_frames": self.window,
            "features_per_frame": self.n_features,
            "classes": self.n_classes,
            "parameters": self.parameter_count(),
            "normalisation": "per-feature standardisation held in module buffers, "
                             "fitted on TRAIN only",
        }
        if isinstance(self.backbone, TCNBackbone):
            d["receptive_field_frames"] = self.backbone.receptive_field
        return d


def build_model(arch: str, n_classes: int, window: int, n_features: int,
                source_dataset: str = "", window_mode: str = "offline",
                hidden: int = 128, dropout: float = 0.3) -> TemporalStrokeModel:
    return TemporalStrokeModel(n_classes, window, n_features, arch, source_dataset,
                               window_mode, hidden, dropout)


class FocalLoss(nn.Module):
    """
    Class-weighted focal loss.

    Offered because the BFMD corpus is 33.8 : 1 majority to minority. It reweights
    EXISTING samples; it synthesises nothing. With `gamma=0` it reduces exactly to
    weighted cross-entropy, which is why both are the same code path - a separate
    implementation would be a second thing to drift.
    """

    def __init__(self, weight: Optional[torch.Tensor] = None, gamma: float = 1.0,
                 label_smoothing: float = 0.0):
        super().__init__()
        self.register_buffer("weight",
                             weight if weight is not None else torch.tensor([]))
        self.gamma = float(gamma)
        self.label_smoothing = float(label_smoothing)

    def forward(self, logits: torch.Tensor, target: torch.Tensor) -> torch.Tensor:
        w = self.weight if self.weight.numel() else None
        ce = F.cross_entropy(logits, target, weight=w, reduction="none",
                             label_smoothing=self.label_smoothing)
        if self.gamma <= 0.0:
            return ce.mean()
        logp = F.log_softmax(logits, dim=1).gather(1, target[:, None]).squeeze(1)
        return (((1.0 - logp.exp()) ** self.gamma) * ce).mean()
