"""
EXPERIMENTAL few-shot study for the prototype classifier. It does NOT bypass the production gates
and does NOT show that few-shot learning solves insufficient production coverage: a class with 3
training windows and 0 held-out windows cannot be evaluated however it is learned.

Support sets are drawn from TRAIN rows only, without replacement; a class with fewer TRAIN windows
than requested contributes all it has, and the actual count is recorded. Query windows are the
validation / test / unseen partitions, which never contribute to a prototype.

Two encoders are studied:
    ALL_CLASS     trained on every TRAIN class; only the prototypes are rebuilt from N shots.
    NOVEL_CLASS   High Serve and Flick Serve are excluded from encoder training; their
                  prototypes come only from the N-shot support (the genuine few-shot question).
"""
from __future__ import annotations

import os
import sys
from typing import Dict, Sequence

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_multimodal import config as C                           # noqa: E402
from src.stroke_alternatives import metrics as M                        # noqa: E402

SHOTS = (1, 3, 5, 10, 20)
NOVEL = (C.CLASS_KEYS.index("high_serve"), C.CLASS_KEYS.index("flick_serve"))


def draw_support(y_train: np.ndarray, n_shot: int, rng: np.random.Generator) -> Dict[int, np.ndarray]:
    """Indices INTO THE TRAIN ROWS (never into another partition)."""
    out = {}
    for c in range(C.N_CLASSES):
        ix = np.where(y_train == c)[0]
        out[c] = rng.choice(ix, min(n_shot, len(ix)), replace=False) if len(ix) else ix
    return out


def study(model, Z_train: np.ndarray, y_train: np.ndarray, queries: Dict[str, tuple],
          shots: Sequence[int] = SHOTS, draws: int = 5, seed: int = 0) -> Dict:
    """`queries`: {partition: (Z, y)}. Restores the full-TRAIN prototypes afterwards."""
    rng = np.random.default_rng(seed)
    out = {}
    try:
        for n in shots:
            per = []
            for d in range(draws):
                sup = draw_support(y_train, n, rng)
                model.set_prototypes(Z_train, y_train, support_index=sup)
                rec = {"draw": d, "support_counts": {C.CLASS_NAMES[c]: int(len(v))
                                                     for c, v in sup.items()}}
                for part, (Z, y) in queries.items():
                    pr = M.softmax(model.scores(Z))
                    r = M.classification_report(y, pr)
                    rec[part] = {"macro_f1": r["macro_f1_present_classes"],
                                 "per_class_recall": {k: v["recall"] for k, v in
                                                      r["per_class"].items() if v["support"]},
                                 "mean_confidence": float(pr.max(1).mean()),
                                 "classes_absent": r["classes_absent"]}
                per.append(rec)
            agg = {}
            for part in queries:
                f = [p[part]["macro_f1"] for p in per]
                classes = sorted({k for p in per for k in p[part]["per_class_recall"]})
                agg[part] = {"macro_f1_mean": float(np.mean(f)),
                             "macro_f1_sd_over_support_draws": float(np.std(f, ddof=1))
                             if len(f) > 1 else 0.0,
                             "per_class_recall_mean": {
                                 c: float(np.mean([p[part]["per_class_recall"][c] for p in per
                                                   if c in p[part]["per_class_recall"]]))
                                 for c in classes},
                             "mean_confidence": float(np.mean([p[part]["mean_confidence"]
                                                               for p in per]))}
            out[str(n)] = {"draws": per, "aggregate": agg,
                           "support_counts_first_draw": per[0]["support_counts"]}
    finally:
        model.set_prototypes(Z_train, y_train)
    return out
