"""
Modality encoders. Each maps one stream [N, T, ...] + mask to per-frame tokens [N, T, D] and a
per-frame validity [N, T] (False = no observed evidence in that frame for this modality).

MASKED, NOT IMPUTED
    Values are multiplied by their mask and the mask itself is an input channel, so a masked 0.0
    is never indistinguishable from a measured 0.0. In the pose graph, aggregation is
    renormalised over OBSERVED neighbours only: a masked joint contributes nothing.
"""
from __future__ import annotations

import os
import sys
from typing import List, Sequence, Tuple

import torch
import torch.nn as nn
import torch.nn.functional as F

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import numpy as np


def adjacency(n_joints: int, edges: Sequence[Tuple[int, int]]) -> torch.Tensor:
    """Symmetric adjacency with self-loops, from the pose model's published edges."""
    A = torch.eye(n_joints)
    for a, b in edges:
        A[a, b] = 1.0
        A[b, a] = 1.0
    return A


class STGCNBlock(nn.Module):
    """Masked spatial graph convolution -> temporal convolution, residual, BN, dropout."""

    def __init__(self, cin: int, cout: int, A: torch.Tensor, t_kernel: int = 5,
                 dropout: float = 0.1):
        super().__init__()
        self.register_buffer("A", A)
        self.spatial = nn.Conv2d(cin, cout, 1)
        self.temporal = nn.Sequential(
            nn.BatchNorm2d(cout), nn.ReLU(),
            nn.Conv2d(cout, cout, (t_kernel, 1), padding=(t_kernel // 2, 0)),
            nn.BatchNorm2d(cout), nn.Dropout(dropout))
        self.res = nn.Identity() if cin == cout else nn.Conv2d(cin, cout, 1)

    def forward(self, x: torch.Tensor, m: torch.Tensor):
        # x [N, C, T, J]; m [N, T, J] in {0,1}
        mm = m.unsqueeze(1)
        num = torch.einsum("nctj,ij->ncti", x * mm, self.A)
        den = torch.einsum("ntj,ij->nti", m, self.A).unsqueeze(1)
        agg = num / den.clamp(min=1.0)
        node_valid = (den > 0).float()                       # a node with >= 1 observed nbr
        y = self.temporal(self.spatial(agg)) * node_valid
        out = F.relu(y + self.res(x) * node_valid)
        return out, node_valid.squeeze(1)


class PoseEncoder(nn.Module):
    """ST-GCN over the project skeleton -> per-frame pose tokens."""

    def __init__(self, edges, n_joints: int = 17, in_ch: int = 3,
                 channels: Sequence[int] = (32, 64, 64), d_model: int = 64,
                 dropout: float = 0.1):
        super().__init__()
        A = adjacency(n_joints, edges)
        blocks: List[nn.Module] = []
        c = in_ch + 1                                       # + mask channel
        for co in channels:
            blocks.append(STGCNBlock(c, co, A, 5, dropout))
            c = co
        self.blocks = nn.ModuleList(blocks)
        self.proj = nn.Linear(c, d_model)

    def forward(self, pose: torch.Tensor, mask: torch.Tensor):
        # pose [N, T, J, C]; mask [N, T, J]
        m = mask.float()
        x = torch.cat([pose * m.unsqueeze(-1), m.unsqueeze(-1)], -1).permute(0, 3, 1, 2)
        for b in self.blocks:
            x, m = b(x, m)
        # masked mean over joints -> [N, T, C]
        w = m.unsqueeze(1)
        h = (x * w).sum(-1) / w.sum(-1).clamp(min=1.0)
        valid = m.sum(-1) > 0
        return self.proj(h.transpose(1, 2)), valid


class TemporalConvEncoder(nn.Module):
    """[values * mask, mask] -> linear -> residual dilated (non-causal) convs -> tokens."""

    def __init__(self, n_in: int, d_model: int = 64, layers: int = 2, kernel: int = 3,
                 dropout: float = 0.1):
        super().__init__()
        self.inp = nn.Linear(2 * n_in, d_model)
        self.convs = nn.ModuleList()
        for i in range(layers):
            d = 2 ** i
            self.convs.append(nn.Sequential(
                nn.Conv1d(d_model, d_model, kernel, padding=d * (kernel // 2), dilation=d),
                nn.BatchNorm1d(d_model), nn.ReLU(), nn.Dropout(dropout)))

    def forward(self, x: torch.Tensor, mask: torch.Tensor):
        m = mask.float()
        h = self.inp(torch.cat([x * m, m], -1))
        valid = m.sum(-1) > 0
        h = h * valid.unsqueeze(-1)
        z = h.transpose(1, 2)
        for c in self.convs:
            z = z + c(z)
        return z.transpose(1, 2), valid


class RobustNormaliser(nn.Module):
    """
    Per-channel robust standardisation + asinh, held as buffers so it travels with the weights.
    Fitted on MEASURED entries of the TRAIN partition only. A channel never measured, or with
    no spread at all, keeps centre 0 / scale 1 (it carries no information to amplify).
    """

    def __init__(self, n_channels: int):
        super().__init__()
        self.register_buffer("centre", torch.zeros(n_channels))
        self.register_buffer("scale", torch.ones(n_channels))
        self.register_buffer("fitted", torch.zeros(1))

    @torch.no_grad()
    def fit(self, X: torch.Tensor, M: torch.Tensor) -> "RobustNormaliser":
        Xf = X.reshape(-1, X.shape[-1]).detach().cpu().double().numpy()
        Mf = M.reshape(-1, M.shape[-1]).detach().cpu().bool().numpy()
        centre = np.zeros(Xf.shape[1])
        scale = np.ones(Xf.shape[1])
        for c in range(Xf.shape[1]):
            v = Xf[Mf[:, c], c]
            if len(v) < 2:
                continue
            q25, med, q75 = np.quantile(v, [0.25, 0.5, 0.75])
            sc = (q75 - q25) / 1.349
            if sc < 1e-6:                                    # >50% identical: MAD, then std
                sc = 1.4826 * np.median(np.abs(v - med))
            if sc < 1e-6:
                sc = v.std()
            centre[c] = med
            scale[c] = sc if sc >= 1e-6 else 1.0
        self.centre.copy_(torch.as_tensor(centre, dtype=torch.float32))
        self.scale.copy_(torch.as_tensor(scale, dtype=torch.float32))
        self.fitted.fill_(1.0)
        return self

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return torch.asinh((x.float() - self.centre) / self.scale)


class StreamEncoder(nn.Module):
    """RobustNormaliser (TRAIN-fitted, measured entries) -> TemporalConvEncoder."""

    def __init__(self, n_in: int, d_model: int = 64, layers: int = 2, dropout: float = 0.1):
        super().__init__()
        self.norm = RobustNormaliser(n_in)
        self.enc = TemporalConvEncoder(n_in, d_model, layers, 3, dropout)

    def forward(self, x: torch.Tensor, mask: torch.Tensor):
        return self.enc(self.norm(x), mask)


# The engineered stream is one StreamEncoder over the 104 builder features.
EngineeredEncoder = StreamEncoder
