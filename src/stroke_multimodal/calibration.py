"""
Calibration: reliability, ECE, Brier, class-wise ECE (metrics.calibration) and temperature scaling.

Temperature is fitted on VALIDATION only. Whether to USE it is also decided on validation only:
the validation videos are split in two by a stable hash, T is fitted on half A and judged on half
B (and vice versa); it is adopted only if it lowers held-out NLL and does not raise held-out ECE
on both folds. The test and unseen sets never enter either step.
"""
from __future__ import annotations

import hashlib
import os
import sys
from typing import Dict, Sequence

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_multimodal import metrics as MT                          # noqa: E402


def nll(logits: np.ndarray, y: np.ndarray, T: float = 1.0) -> float:
    p = MT.softmax(logits, T)
    return float(-np.log(np.clip(p[np.arange(len(y)), y], 1e-12, None)).mean())


def _fold(video: str) -> int:
    return int(hashlib.sha1(video.encode()).hexdigest(), 16) % 2


def decide_temperature(logits: np.ndarray, y: np.ndarray, videos: Sequence[str]) -> Dict:
    """Validation-only decision. Returns the T to use (1.0 when scaling is not adopted)."""
    if len(y) == 0:
        return {"temperature": 1.0, "adopted": False, "why": "empty validation set"}
    fold = np.array([_fold(v) for v in videos])
    checks = []
    for a in (0, 1):
        tr, ho = fold == a, fold != a
        if tr.sum() < 10 or ho.sum() < 10:
            continue
        T = MT.fit_temperature(logits[tr], y[tr])
        checks.append({"fit_fold": a, "T": T,
                       "heldout_nll_before": nll(logits[ho], y[ho]),
                       "heldout_nll_after": nll(logits[ho], y[ho], T),
                       "heldout_ece_before": MT.calibration(y[ho], MT.softmax(logits[ho]))["ece"],
                       "heldout_ece_after": MT.calibration(y[ho],
                                                           MT.softmax(logits[ho], T))["ece"]})
    T_full = MT.fit_temperature(logits, y)
    if not checks:
        return {"temperature": 1.0, "adopted": False, "fitted_temperature": T_full,
                "folds": [], "why": "too few validation videos to judge scaling out of fold"}
    ok = all(c["heldout_nll_after"] < c["heldout_nll_before"]
             and c["heldout_ece_after"] <= c["heldout_ece_before"] for c in checks)
    return {"temperature": T_full if ok else 1.0, "adopted": ok, "fitted_temperature": T_full,
            "folds": checks,
            "why": "lowers held-out NLL and does not raise held-out ECE on every validation fold"
            if ok else "does not improve held-out validation calibration on every fold"}


def reliability_plot(cal: Dict, path: str, title: str) -> str:
    """Write a reliability diagram PNG from metrics.calibration()['reliability']."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    rel = [r for r in cal["reliability"] if r["n"]]
    fig, ax = plt.subplots(figsize=(4.2, 4.2), dpi=110)
    ax.plot([0, 1], [0, 1], "--", color="#888", lw=1)
    if rel:
        ax.bar([r["confidence"] for r in rel], [r["accuracy"] for r in rel], width=1 / 15,
               alpha=0.55, edgecolor="#333", label="accuracy per confidence bin")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.set_xlabel("mean confidence")
    ax.set_ylabel("accuracy")
    ax.set_title("%s\nECE %.3f  Brier %.3f" % (title, cal["ece"], cal["brier"]), fontsize=9)
    fig.tight_layout()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fig.savefig(path)
    plt.close(fig)
    return path
