"""
Prototype / metric-learning classifier.

    canonical [31, 104] window + mask
        -> RobustNormaliser (fitted on TRAIN) -> temporal conv encoder -> masked attention pool
        -> embedding (cosine: L2-normalised; or Euclidean)
        -> distance to CLASS PROTOTYPES -> 9-class logits

Training: episodic prototypical loss (support/query drawn WITHOUT replacement from TRAIN, so no
example is duplicated or fabricated; a class with fewer than 2 TRAIN windows cannot form a query
and only contributes support), plus an optional supervised-contrastive term. Early stopping uses
VALIDATION macro-F1 with prototypes recomputed from TRAIN.

PROTOTYPES COME FROM TRAIN ONLY: after training, each class prototype is the mean embedding of all
its TRAIN windows. Validation, test and unseen windows never contribute. The prototypes are saved
inside the artifact.
"""
from __future__ import annotations

import math
import os
import sys
from typing import Dict, Optional

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_multimodal import config as C, metrics as MT            # noqa: E402
from src.stroke_multimodal.encoders import StreamEncoder                 # noqa: E402
from src.stroke_multimodal.model import MaskedAttentionPool               # noqa: E402
from src.stroke_alternatives import representations as R                # noqa: E402
from src.stroke_alternatives.classical import ClassicalModel, NATIVE, sha_bytes  # noqa: E402

DEFAULTS = {"d_model": 64, "embedding_dim": 64, "metric": "cosine", "dropout": 0.1,
            "k_shot": 5, "k_query": 5, "supcon_weight": 0.0, "supcon_temperature": 0.1,
            "lr": 1e-3, "weight_decay": 1e-4, "epochs": 60, "patience": 10,
            "device": None}


class PrototypeNet(nn.Module):
    def __init__(self, d_model=64, emb=64, metric="cosine", dropout=0.1):
        super().__init__()
        if metric not in ("cosine", "euclidean"):
            raise ValueError("metric must be cosine or euclidean")
        self.metric = metric
        self.enc = StreamEncoder(C.N_FEATURES, d_model, 2, dropout)
        self.pool = MaskedAttentionPool(d_model)
        self.head = nn.Sequential(nn.Linear(d_model, d_model), nn.ReLU(),
                                  nn.Linear(d_model, emb))
        self.log_scale = nn.Parameter(torch.tensor(math.log(10.0)))
        self.register_buffer("prototypes", torch.zeros(C.N_CLASSES, emb))
        self.register_buffer("proto_valid", torch.zeros(C.N_CLASSES, dtype=torch.bool))
        self.register_buffer("proto_count", torch.zeros(C.N_CLASSES, dtype=torch.long))

    def embed(self, X, M):
        tok, valid = self.enc(X, M)
        keep = valid.clone()
        none = ~keep.any(1)
        keep[none, C.PRE] = True                    # no measured frame: neutral contact token
        pooled, _ = self.pool(tok, keep)
        z = self.head(pooled)
        return F.normalize(z, dim=-1) if self.metric == "cosine" else z

    def logits(self, z, protos, valid):
        if self.metric == "cosine":
            s = self.log_scale.exp() * z @ F.normalize(protos, dim=-1).T
        else:
            s = -torch.cdist(z, protos) ** 2
        return s.masked_fill(~valid[None, :], -1e4)


def _windows(X_flat: np.ndarray):
    """RAW_ENGINEERED/1 rows (NaN = missing) -> canonical window + mask tensors."""
    W = X_flat.reshape(len(X_flat), C.WINDOW, C.N_FEATURES)
    M = ~np.isnan(W)
    return torch.as_tensor(np.nan_to_num(W)).float(), torch.as_tensor(M)


class PrototypeModel(ClassicalModel):
    model_type = "prototype"
    preprocessing = NATIVE
    file_name = "model.pt"

    def __init__(self, representation=R.RAW, params=None, seed=0):
        if representation != R.RAW:
            raise ValueError("the prototype encoder reads the temporal window: RAW_ENGINEERED/1")
        super().__init__(representation, dict(DEFAULTS, **(params or {})), seed)
        p = self.params
        self.net = PrototypeNet(p["d_model"], p["embedding_dim"], p["metric"], p["dropout"])
        self.history = []

    @property
    def dev(self):
        d = self.params.get("device")
        return torch.device(d or ("cuda" if torch.cuda.is_available() else "cpu"))

    # ---------------------------------------------------------------- train
    exclude_classes = ()          # few-shot NOVEL_CLASS study: classes the encoder never sees

    def _fit(self, Z, y, Z_val, y_val):
        exclude_classes = tuple(self.exclude_classes)
        p = self.params
        torch.manual_seed(self.seed)
        rng = np.random.default_rng(self.seed)
        dev = self.dev
        X, M = _windows(Z)
        keep_rows = ~np.isin(y, list(exclude_classes))
        self.net.enc.norm.fit(X[keep_rows], M[keep_rows])          # TRAIN only
        self.net.to(dev)
        Xd, Md = X.to(dev), M.to(dev)
        yt = torch.as_tensor(y, device=dev)
        by = {c: np.where((y == c) & keep_rows)[0] for c in range(C.N_CLASSES)}
        opt = torch.optim.AdamW(self.net.parameters(), lr=p["lr"],
                                weight_decay=p["weight_decay"])
        per_ep = max(1, int(keep_rows.sum()) // (C.N_CLASSES * (p["k_shot"] + p["k_query"])))
        best, best_state, bad = -1.0, None, 0
        for ep in range(int(p["epochs"])):
            self.net.train()
            tot = 0.0
            for _ in range(per_ep):
                sup, qry, ql = [], [], []
                for c, ix in by.items():
                    if len(ix) < 2:
                        continue
                    s = min(p["k_shot"], len(ix) // 2)
                    q = min(p["k_query"], len(ix) - s)
                    pick = rng.choice(ix, s + q, replace=False)
                    sup.append((c, pick[:s]))
                    qry.append(pick[s:])
                    ql += [c] * q
                rows = np.concatenate([b for _, b in sup] + qry)
                emb = self.net.embed(Xd[rows], Md[rows])
                protos = torch.zeros(C.N_CLASSES, emb.shape[1], device=dev)
                valid = torch.zeros(C.N_CLASSES, dtype=torch.bool, device=dev)
                o = 0
                for c, b in sup:
                    protos[c] = emb[o:o + len(b)].mean(0)
                    valid[c] = True
                    o += len(b)
                qe = emb[o:]
                qy = torch.as_tensor(ql, device=dev)
                loss = F.cross_entropy(self.net.logits(qe, protos, valid), qy)
                if p["supcon_weight"] > 0:
                    loss = loss + p["supcon_weight"] * supcon(emb, yt[rows],
                                                              p["supcon_temperature"])
                opt.zero_grad(set_to_none=True)
                loss.backward()
                torch.nn.utils.clip_grad_norm_(self.net.parameters(), 1.0)
                opt.step()
                tot += float(loss.detach())
            self.set_prototypes(Z, y, exclude_classes)
            score = None
            if Z_val is not None:
                pr = MT.softmax(self._scores(Z_val))
                score = MT.classification_report(y_val, pr)["macro_f1_present_classes"] or 0.0
            self.history.append({"epoch": ep, "loss": tot / per_ep, "val_macro_f1": score})
            if score is None:
                continue
            if score > best:
                best, bad = score, 0
                best_state = {k: v.detach().cpu().clone() for k, v in
                              self.net.state_dict().items()}
            else:
                bad += 1
                if bad >= p["patience"]:
                    break
        if best_state is not None:
            self.net.load_state_dict(best_state)
        self.set_prototypes(Z, y, exclude_classes)
        self.fit_info = {"epochs_run": len(self.history), "best_val_macro_f1": best,
                         "episodes_per_epoch": per_ep,
                         "prototype_counts": self.net.proto_count.tolist(),
                         "excluded_from_encoder_training": [C.CLASS_NAMES[c] for c in
                                                            exclude_classes]}

    @torch.no_grad()
    def embed(self, Z: np.ndarray, bs: int = 512) -> torch.Tensor:
        self.net.eval()
        X, M = _windows(Z)
        out = [self.net.embed(X[s:s + bs].to(self.dev), M[s:s + bs].to(self.dev))
               for s in range(0, len(X), bs)]
        return torch.cat(out) if out else torch.zeros(0, self.params["embedding_dim"])

    @torch.no_grad()
    def set_prototypes(self, Z_train: np.ndarray, y_train: np.ndarray, exclude=(),
                       support_index: Optional[Dict[int, np.ndarray]] = None):
        """Class means of TRAIN embeddings (or of an explicit TRAIN support set)."""
        E = self.embed(Z_train)
        protos = torch.zeros_like(self.net.prototypes)
        valid = torch.zeros_like(self.net.proto_valid)
        count = torch.zeros_like(self.net.proto_count)
        for c in range(C.N_CLASSES):
            ix = support_index[c] if support_index is not None else \
                np.where(y_train == c)[0]
            if len(ix) == 0 or (support_index is None and c in exclude):
                continue
            protos[c] = E[torch.as_tensor(ix, device=E.device)].mean(0)
            valid[c] = True
            count[c] = len(ix)
        self.net.prototypes.copy_(protos)
        self.net.proto_valid.copy_(valid)
        self.net.proto_count.copy_(count)

    @torch.no_grad()
    def _scores(self, Z):
        z = self.embed(Z)
        return self.net.logits(z, self.net.prototypes, self.net.proto_valid).cpu().numpy() \
            .astype(np.float64)

    def prototype_similarity(self) -> np.ndarray:
        P = F.normalize(self.net.prototypes, dim=-1)
        return (P @ P.T).cpu().numpy()

    # ---------------------------------------------------------------- persistence
    def normalizer_fingerprint(self) -> str:
        n = self.net.enc.norm
        return sha_bytes(np.concatenate([n.centre.detach().cpu().numpy(),
                                         n.scale.detach().cpu().numpy()]).tobytes())

    def _save_model(self, path):
        torch.save({k: v.detach().cpu() for k, v in self.net.state_dict().items()}, path)

    def _load_model(self, path):
        self.net.load_state_dict(torch.load(path, map_location="cpu", weights_only=True))
        self.net.to(self.dev).eval()


def supcon(emb, y, temperature=0.1):
    """Supervised contrastive loss (Khosla et al. 2020) over one episode's embeddings."""
    z = F.normalize(emb, dim=-1)
    sim = z @ z.T / temperature
    n = len(y)
    eye = torch.eye(n, dtype=torch.bool, device=z.device)
    pos = (y[:, None] == y[None, :]) & ~eye
    logp = sim.masked_fill(eye, -1e9).log_softmax(1)
    has = pos.any(1)
    if not has.any():
        return sim.new_zeros(())
    return -(logp * pos).sum(1)[has].div(pos.sum(1)[has]).mean()
