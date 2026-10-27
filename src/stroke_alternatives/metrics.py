"""
ONE set of metrics for every model: the multimodal benchmark's own implementation
(src/stroke_multimodal/metrics.py), plus grouped reports and the project's frozen Cramér's V
(scripts/phase5f_audit.cramers_v - the source-independence gate's own function, not a copy).
Validation, test and unseen are always reported separately; they are never averaged together.
"""
from __future__ import annotations

import collections
import os
import sys
from typing import Dict, Sequence

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

from src.stroke_multimodal import config as C, metrics as MT            # noqa: E402

softmax = MT.softmax
classification_report = MT.classification_report
calibration = MT.calibration
SUMMARY_KEYS = ("n", "accuracy", "macro_f1_present_classes", "macro_f1_all_9",
                "balanced_accuracy", "weighted_f1", "top2", "top3", "classes_absent")


def summary(r: Dict) -> Dict:
    out = {k: r.get(k) for k in SUMMARY_KEYS}
    cal = r.get("calibration") or {}
    out["ece"] = cal.get("ece")
    out["brier"] = cal.get("brier")
    out["per_class_recall"] = {n: v["recall"] for n, v in r["per_class"].items()
                               if v["support"]}
    return out


def grouped(y: np.ndarray, probs: np.ndarray, groups: Sequence, min_n: int = 1) -> Dict:
    """Per-group summary (source, video, match, player ...)."""
    by = collections.defaultdict(list)
    for i, g in enumerate(groups):
        by[str(g)].append(i)
    out = {}
    for g, ix in sorted(by.items()):
        if len(ix) < min_n:
            continue
        ix = np.array(ix)
        r = classification_report(y[ix], probs[ix])
        out[g] = {k: r[k] for k in ("n", "accuracy", "macro_f1_present_classes",
                                    "balanced_accuracy", "classes_absent")}
    return out


def cramers_v(classes: Sequence[int], domains: Sequence[str]) -> Dict:
    """The FROZEN project implementation (phase5f_audit.cramers_v), imported, not re-derived."""
    import phase5f_audit as FA
    return FA.cramers_v([{"class": C.CLASS_NAMES[int(c)], "domain": str(d)}
                         for c, d in zip(classes, domains)])
