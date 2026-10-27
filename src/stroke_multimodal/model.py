"""
The multimodal stroke classifier (ST-GCN pose + trajectory + engineered encoders -> temporal
fusion Transformer -> 9-class logits) and the comparable baselines.

    A  MLP   } src/stroke/model.py, unchanged (engineered window only)
    B  GRU   }
    C  TCN   }
    D  TemporalTransformer  - engineered window, input projection + Transformer, no fusion
    E  MultimodalStrokeModel - any subset of {engineered, pose, trajectory, context}, which is how
                              the ablation arms are built (same code, modalities switched off)

Every model returns raw LOGITS [N, 9]; probabilities are an inference concern. Modality
dropout masks whole modalities during training only - it removes evidence, it never fakes it.
"""
from __future__ import annotations

import math
import os
import sys
from typing import Dict, Optional, Sequence

import torch
import torch.nn as nn

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke.model import build_model as build_legacy                   # noqa: E402
from src.stroke_multimodal import config as C                           # noqa: E402
from src.stroke_multimodal.encoders import (PoseEncoder, RobustNormaliser,  # noqa: E402
                                            StreamEncoder, EngineeredEncoder)

MODALITY_INDEX = {"engineered": 0, "pose": 1, "trajectory": 2, "context": 3}


class MaskedAttentionPool(nn.Module):
    """AttentionPool (src/stroke/model.py) with a padding mask."""

    def __init__(self, dim: int):
        super().__init__()
        self.score = nn.Linear(dim, 1)

    def forward(self, h, keep):
        s = self.score(h).squeeze(-1).masked_fill(~keep, float("-inf"))
        w = torch.softmax(s, dim=1)
        return torch.einsum("nt,ntd->nd", w, h), w


class FusionTransformer(nn.Module):
    """
    Tokens of every enabled modality (T each) + one always-present summary token, modality and
    temporal-position embeddings, padding mask from per-frame validity and modality
    availability, a small Transformer encoder, masked attention pooling.
    """

    def __init__(self, n_modalities: int, d_model: int = 64, heads: int = 4, layers: int = 2,
                 dropout: float = 0.1, window: int = C.WINDOW):
        super().__init__()
        self.mod_emb = nn.Embedding(n_modalities, d_model)
        self.pos_emb = nn.Parameter(torch.zeros(1, window, d_model))
        nn.init.normal_(self.pos_emb, std=0.02)
        self.summary = nn.Parameter(torch.zeros(1, 1, d_model))
        layer = nn.TransformerEncoderLayer(d_model, heads, 4 * d_model, dropout,
                                           batch_first=True, norm_first=True)
        self.encoder = nn.TransformerEncoder(layer, layers, enable_nested_tensor=False)
        self.pool = MaskedAttentionPool(d_model)
        self.out_norm = nn.LayerNorm(d_model)

    def forward(self, tokens, valid, mod_ids):
        # tokens: list of [N, T, D]; valid: list of [N, T] bool; mod_ids: list of int
        N = tokens[0].shape[0]
        seq = [t + self.pos_emb + self.mod_emb.weight[m] for t, m in zip(tokens, mod_ids)]
        x = torch.cat([self.summary.expand(N, -1, -1)] + seq, 1)
        keep = torch.cat([torch.ones(N, 1, dtype=torch.bool, device=x.device)] + valid, 1)
        h = self.encoder(x, src_key_padding_mask=~keep)
        pooled, w = self.pool(h, keep)
        return self.out_norm(pooled), w


class MultimodalStrokeModel(nn.Module):
    def __init__(self, modalities: Sequence[str] = ("engineered", "pose", "trajectory",
                                                     "context"),
                 skeleton_edges=None, n_pose_joints: int = 17, shuttle_dim: int = 17,
                 racket_dim: int = 5, context_dim: int = 8, d_model: int = 64,
                 heads: int = 4, layers: int = 2, dropout: float = 0.1,
                 modality_dropout: Optional[Dict[str, float]] = None,
                 hierarchical_aux: bool = False):
        super().__init__()
        mods = [m for m in modalities]
        for m in mods:
            if m not in MODALITY_INDEX:
                raise C.ContractError("unknown modality %r" % m)
        if not mods:
            raise C.ContractError("at least one modality is required")
        self.modalities = mods
        self.modality_dropout = dict(modality_dropout or {})
        self.enc = nn.ModuleDict()
        if "engineered" in mods:
            self.enc["engineered"] = EngineeredEncoder(C.N_FEATURES, d_model, 2, dropout)
        if "pose" in mods:
            if skeleton_edges is None:
                raise C.ContractError("the pose encoder needs the project skeleton")
            self.enc["pose"] = PoseEncoder(skeleton_edges, n_pose_joints, 3, (32, 64, 64),
                                           d_model, dropout)
        if "trajectory" in mods:
            self.enc["trajectory"] = StreamEncoder(shuttle_dim + racket_dim, d_model, 2,
                                                   dropout)
        if "context" in mods:
            self.enc["context"] = StreamEncoder(context_dim, d_model, 2, dropout)
        self.fusion = FusionTransformer(len(MODALITY_INDEX), d_model, heads, layers, dropout)
        self.head = nn.Linear(d_model, C.N_CLASSES)
        self.aux = nn.Linear(d_model, 2) if hierarchical_aux else None

    def normalisers(self):
        """name -> (RobustNormaliser, value keys, mask keys) for fitting on TRAIN."""
        keys = {"engineered": (("engineered_features",), ("engineered_mask",)),
                "trajectory": (("shuttle", "racket"), ("shuttle_mask", "racket_mask")),
                "context": (("context",), ("context_mask",))}
        return {n: (self.enc[n].norm,) + keys[n] for n in keys if n in self.enc}

    def _drop(self, name, valid):
        p = float(self.modality_dropout.get(name, 0.0))
        if not self.training or p <= 0:
            return valid
        keep = (torch.rand(valid.shape[0], 1, device=valid.device) >= p)
        return valid & keep

    def forward(self, b: Dict[str, torch.Tensor]) -> Dict[str, torch.Tensor]:
        tokens, valid, ids = [], [], []
        avail = b.get("modality_available")
        for name in self.modalities:
            if name == "engineered":
                t, v = self.enc[name](b["engineered_features"], b["engineered_mask"])
            elif name == "pose":
                t, v = self.enc[name](b["pose"], b["pose_mask"])
            elif name == "trajectory":
                x = torch.cat([b["shuttle"], b["racket"]], -1)
                m = torch.cat([b["shuttle_mask"], b["racket_mask"]], -1)
                t, v = self.enc[name](x, m)
            else:
                t, v = self.enc[name](b["context"], b["context_mask"])
            if avail is not None:
                v = v & avail[:, MODALITY_INDEX[name]].unsqueeze(1)
            v = self._drop(name, v)
            tokens.append(t * v.unsqueeze(-1))
            valid.append(v)
            ids.append(MODALITY_INDEX[name])
        z, w = self.fusion(tokens, valid, ids)
        out = {"logits": self.head(z), "attention": w}
        if self.aux is not None:
            out["family_logits"] = self.aux(z)
        return out


class TemporalTransformer(nn.Module):
    """Baseline D: engineered window -> projection -> Transformer -> masked pooling."""

    def __init__(self, d_model: int = 64, heads: int = 4, layers: int = 2, dropout: float = 0.1):
        super().__init__()
        self.norm = RobustNormaliser(C.N_FEATURES)
        self.inp = nn.Linear(2 * C.N_FEATURES, d_model)
        self.pos = nn.Parameter(torch.zeros(1, C.WINDOW, d_model))
        layer = nn.TransformerEncoderLayer(d_model, heads, 4 * d_model, dropout,
                                           batch_first=True, norm_first=True)
        self.encoder = nn.TransformerEncoder(layer, layers, enable_nested_tensor=False)
        self.pool = MaskedAttentionPool(d_model)
        self.head = nn.Linear(d_model, C.N_CLASSES)

    def normalisers(self):
        return {"engineered": (self.norm, ("engineered_features",), ("engineered_mask",))}

    def forward(self, b):
        m = b["engineered_mask"].float()
        x = self.inp(torch.cat([self.norm(b["engineered_features"]) * m, m], -1)) + self.pos
        keep = torch.ones(x.shape[:2], dtype=torch.bool, device=x.device)
        z, w = self.pool(self.encoder(x), keep)
        return {"logits": self.head(z), "attention": w}


class LegacyBaseline(nn.Module):
    """
    Baselines A-C: the existing src/stroke/model.py MLP / GRU / TCN, architecture unchanged.

    The brief requires one normalisation for every compared model, so the input goes through the
    same TRAIN-fitted RobustNormaliser as the new models and is multiplied by its mask; the legacy
    model's own FeatureNormaliser is pinned to identity (mean 0, scale 1, fitted). The legacy
    architectures have no mask input, so they cannot tell a masked entry from a measured median.
    """

    def __init__(self, arch: str, hidden: int = 128, dropout: float = 0.3):
        super().__init__()
        self.net = build_legacy(arch, C.N_CLASSES, C.WINDOW, C.N_FEATURES,
                                source_dataset="EXPERIMENTAL", window_mode="offline",
                                hidden=hidden, dropout=dropout)
        self.norm = RobustNormaliser(C.N_FEATURES)
        with torch.no_grad():
            self.net.norm.mean.zero_()
            self.net.norm.scale.fill_(1.0)
            self.net.norm.fitted.fill_(1.0)

    def normalisers(self):
        return {"engineered": (self.norm, ("engineered_features",), ("engineered_mask",))}

    def forward(self, b):
        x = self.norm(b["engineered_features"]) * b["engineered_mask"].float()
        return {"logits": self.net(x)}


def build(cfg: Dict, skeleton_edges=None) -> nn.Module:
    """One config dict -> one model. `cfg['arch']` in mlp|gru|tcn|transformer|multimodal."""
    arch = cfg["arch"]
    if arch in ("mlp", "gru", "tcn"):
        return LegacyBaseline(arch, cfg.get("hidden", 128), cfg.get("dropout", 0.3))
    if arch == "transformer":
        return TemporalTransformer(cfg.get("d_model", 64), cfg.get("heads", 4),
                                   cfg.get("layers", 2), cfg.get("dropout", 0.1))
    if arch == "multimodal":
        return MultimodalStrokeModel(
            cfg.get("modalities", ("engineered", "pose", "trajectory", "context")),
            skeleton_edges, cfg.get("n_pose_joints", 17), cfg.get("shuttle_dim", 17),
            cfg.get("racket_dim", 5), cfg.get("context_dim", 8), cfg.get("d_model", 64),
            cfg.get("heads", 4), cfg.get("layers", 2), cfg.get("dropout", 0.1),
            cfg.get("modality_dropout"), cfg.get("hierarchical_aux", False))
    raise C.ContractError("unknown arch %r" % arch)


def parameter_count(m: nn.Module) -> int:
    return sum(p.numel() for p in m.parameters())
