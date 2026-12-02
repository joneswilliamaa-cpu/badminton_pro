"""Classification metrics: per-class precision/recall/F1/support, FPR/FNR, confusion matrix,
macro/weighted F1, balanced accuracy, top-1 accuracy and expected calibration error."""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence

import numpy as np


def classification_report(y_true: Sequence[str], y_pred: Sequence[str],
                          labels: Sequence[str],
                          confidences: Optional[Sequence[float]] = None) -> Dict:
    labels = list(labels)
    idx = {l: i for i, l in enumerate(labels)}
    n = len(labels)
    cm = np.zeros((n, n), dtype=int)
    for t, p in zip(y_true, y_pred):
        if t in idx and p in idx:
            cm[idx[t], idx[p]] += 1
    total = int(cm.sum())
    per = {}
    f1s, sup = [], []
    recalls = []
    for i, l in enumerate(labels):
        tp = int(cm[i, i])
        fp = int(cm[:, i].sum() - tp)
        fn = int(cm[i, :].sum() - tp)
        tn = total - tp - fp - fn
        p = tp / (tp + fp) if tp + fp else None
        r = tp / (tp + fn) if tp + fn else None
        f = (2 * p * r / (p + r)) if p and r else (0.0 if (p is not None and r is not None) else None)
        per[l] = {"precision": p, "recall": r, "f1": f, "support": tp + fn,
                  "fpr": fp / (fp + tn) if fp + tn else None,
                  "fnr": fn / (fn + tp) if fn + tp else None}
        if tp + fn:
            f1s.append(f or 0.0)
            sup.append(tp + fn)
            recalls.append(r or 0.0)
    out = {"labels": labels, "confusion_matrix": cm.tolist(), "per_class": per,
           "n": total,
           "top1_accuracy": float(np.trace(cm) / total) if total else None,
           "macro_f1": float(np.mean(f1s)) if f1s else None,
           "weighted_f1": float(np.average(f1s, weights=sup)) if f1s else None,
           "balanced_accuracy": float(np.mean(recalls)) if recalls else None}
    if confidences is not None:
        out["ece"] = expected_calibration_error(
            [t == p for t, p in zip(y_true, y_pred)], confidences)
    return out


def expected_calibration_error(correct: Sequence[bool], conf: Sequence[float],
                               bins: int = 10) -> Optional[float]:
    c = np.asarray(conf, float)
    ok = np.asarray(correct, float)
    if not len(c):
        return None
    edges = np.linspace(0, 1, bins + 1)
    ece = 0.0
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (c > lo) & (c <= hi) if lo > 0 else (c >= lo) & (c <= hi)
        if m.any():
            ece += m.mean() * abs(ok[m].mean() - c[m].mean())
    return float(ece)
