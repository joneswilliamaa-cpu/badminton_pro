"""Evaluation metrics and calibration. Macro-F1 and per-class recall are first-class citizens."""
from __future__ import annotations

from typing import Dict, List, Optional

import numpy as np

from src.stroke_multimodal import config as C


def softmax(logits: np.ndarray, temperature: float = 1.0) -> np.ndarray:
    z = logits / float(temperature)
    z = z - z.max(1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(1, keepdims=True)


def confusion(y: np.ndarray, p: np.ndarray, n: int = C.N_CLASSES) -> np.ndarray:
    cm = np.zeros((n, n), np.int64)
    for a, b in zip(y, p):
        cm[a, b] += 1
    return cm


def classification_report(y: np.ndarray, probs: np.ndarray) -> Dict:
    pred = probs.argmax(1)
    cm = confusion(y, pred)
    support = cm.sum(1)
    tp = np.diag(cm).astype(float)
    prec = np.divide(tp, cm.sum(0), out=np.zeros_like(tp), where=cm.sum(0) > 0)
    rec = np.divide(tp, support, out=np.zeros_like(tp), where=support > 0)
    f1 = np.divide(2 * prec * rec, prec + rec, out=np.zeros_like(tp), where=(prec + rec) > 0)
    present = support > 0
    order = np.argsort(-probs, 1)
    topk = {k: float(np.mean([y[i] in order[i, :k] for i in range(len(y))])) if len(y) else None
            for k in (1, 2, 3)}
    return {
        "n": int(len(y)), "accuracy": float((pred == y).mean()) if len(y) else None,
        "macro_f1_present_classes": float(f1[present].mean()) if present.any() else None,
        "macro_f1_all_9": float(f1.mean()),
        "weighted_f1": float((f1 * support).sum() / support.sum()) if support.sum() else None,
        "balanced_accuracy": float(rec[present].mean()) if present.any() else None,
        "top1": topk[1], "top2": topk[2], "top3": topk[3],
        "per_class": {C.CLASS_NAMES[i]: {"support": int(support[i]), "precision": float(prec[i]),
                                         "recall": float(rec[i]), "f1": float(f1[i])}
                      for i in range(C.N_CLASSES)},
        "classes_absent": [C.CLASS_NAMES[i] for i in range(C.N_CLASSES) if not present[i]],
        "confusion_matrix": cm.tolist(), "calibration": calibration(y, probs)}


def calibration(y: np.ndarray, probs: np.ndarray, bins: int = 15) -> Dict:
    if not len(y):
        return {}
    conf = probs.max(1)
    pred = probs.argmax(1)
    correct = (pred == y).astype(float)
    edges = np.linspace(0, 1, bins + 1)
    rel, ece = [], 0.0
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (conf > lo) & (conf <= hi)
        if m.any():
            gap = abs(correct[m].mean() - conf[m].mean())
            ece += m.mean() * gap
            rel.append({"bin": [round(lo, 3), round(hi, 3)], "n": int(m.sum()),
                        "accuracy": float(correct[m].mean()), "confidence": float(conf[m].mean())})
    onehot = np.eye(C.N_CLASSES)[y]
    brier = float(((probs - onehot) ** 2).sum(1).mean())
    classwise = {}
    for k in range(C.N_CLASSES):
        pk = probs[:, k]
        yk = (y == k).astype(float)
        e = 0.0
        for lo, hi in zip(edges[:-1], edges[1:]):
            m = (pk > lo) & (pk <= hi)
            if m.any():
                e += m.mean() * abs(yk[m].mean() - pk[m].mean())
        classwise[C.CLASS_NAMES[k]] = round(float(e), 4)
    return {"ece": round(float(ece), 4), "brier": round(brier, 4), "reliability": rel,
            "classwise_ece": classwise, "mean_confidence": float(conf.mean())}


def fit_temperature(logits: np.ndarray, y: np.ndarray) -> float:
    """Temperature scaling on VALIDATION logits only (1-D NLL minimisation, golden section)."""
    def nll(t):
        p = softmax(logits, t)
        return -np.log(np.clip(p[np.arange(len(y)), y], 1e-12, 1)).mean()
    lo, hi = 0.05, 10.0
    g = (5 ** 0.5 - 1) / 2
    a, b = hi - g * (hi - lo), lo + g * (hi - lo)
    for _ in range(80):
        if nll(a) < nll(b):
            hi = b
        else:
            lo = a
        a, b = hi - g * (hi - lo), lo + g * (hi - lo)
    return float((lo + hi) / 2)
