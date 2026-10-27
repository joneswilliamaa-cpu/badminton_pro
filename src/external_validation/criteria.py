"""
PRE-REGISTERED status rule for the external validation. Written before ANY ground truth exists
(2026-10-03) and copied into the lock, so it cannot be tuned to the result.

Primary population: events whose human label is one of the 9 classes AND whose window passed
the frozen QC (INSUFFICIENT_EVIDENCE events are excluded and reported separately). The primary
prediction is the model's top-1 class; REVIEW_REQUIRED outputs are also reported as abstentions.

    BLOCKED            no locked human ground truth, or the frozen model / pipeline check fails
    INSUFFICIENT_DATA  fewer than MIN_TOTAL evaluable events, or more than half of the 9
                       classes below MIN_PER_CLASS evaluable events
    FAIL               macro-F1 < MACRO_F1_PASS (classes with >= MIN_PER_CLASS events)
    PASS_WITH_LIMITATIONS
                       macro-F1 >= MACRO_F1_PASS but any class below MIN_PER_CLASS, any
                       well-sampled class with recall < MIN_CLASS_RECALL, or any validation group
                       below GROUP_MACRO_F1 / without data
    PASS               macro-F1 >= MACRO_F1_PASS, every class >= MIN_PER_CLASS with recall >=
                       MIN_CLASS_RECALL, and every group >= GROUP_MACRO_F1

MACRO_F1_PASS = 0.70 is the candidate's own internal TEST macro-F1 level (0.734 +- 0.038 over
seeds in the EXPERIMENTAL bake-off): passing means "not clearly worse on new footage than on the
internal held-out videos" - it is not a production criterion. Production readiness stays with
the production gates.
"""
from __future__ import annotations

from typing import Dict

MIN_PER_CLASS = 30
MIN_TOTAL = 9 * MIN_PER_CLASS
MACRO_F1_PASS = 0.70
MIN_CLASS_RECALL = 0.50
GROUP_MACRO_F1 = 0.60
PASS_CRITERIA = {"registered_at": "2026-10-03 (before any ground truth existed)",
                 "min_per_class": MIN_PER_CLASS, "min_total": MIN_TOTAL,
                 "macro_f1_pass": MACRO_F1_PASS, "min_class_recall": MIN_CLASS_RECALL,
                 "group_macro_f1": GROUP_MACRO_F1,
                 "primary_metric": "macro-F1 of the top-1 prediction over evaluable events of "
                                   "classes with >= min_per_class events"}


def status(metrics: Dict) -> Dict:
    """`metrics` from evaluation.evaluate(); returns the status and the reasons."""
    if metrics.get("blocked"):
        return {"status": "EXTERNAL_VALIDATION_BLOCKED", "reasons": metrics["blocked"]}
    per = metrics["per_class_support"]
    low = [c for c, n in per.items() if n < MIN_PER_CLASS]
    if metrics["evaluable_events"] < MIN_TOTAL or len(low) > len(per) / 2:
        return {"status": "EXTERNAL_VALIDATION_INSUFFICIENT_DATA",
                "reasons": ["%d evaluable events (minimum %d); classes below %d events: %s" % (
                    metrics["evaluable_events"], MIN_TOTAL, MIN_PER_CLASS, ", ".join(low))]}
    mf1 = metrics["macro_f1_well_sampled"]
    if mf1 is None or mf1 < MACRO_F1_PASS:
        return {"status": "EXTERNAL_VALIDATION_FAIL",
                "reasons": ["macro-F1 %.3f < %.2f on the well-sampled classes" % (
                    mf1 or 0.0, MACRO_F1_PASS)]}
    lim = []
    if low:
        lim.append("LOW_SAMPLE_VALIDATION: %s" % ", ".join(low))
    weak = [c for c, r in metrics["per_class_recall"].items()
            if per.get(c, 0) >= MIN_PER_CLASS and r < MIN_CLASS_RECALL]
    if weak:
        lim.append("recall < %.2f: %s" % (MIN_CLASS_RECALL, ", ".join(weak)))
    for g in ("A", "B", "C"):
        gm = (metrics.get("groups") or {}).get(g)
        if not gm or gm.get("macro_f1") is None:
            lim.append("group %s has no evaluable events" % g)
        elif gm["macro_f1"] < GROUP_MACRO_F1:
            lim.append("group %s macro-F1 %.3f < %.2f" % (g, gm["macro_f1"], GROUP_MACRO_F1))
    if lim:
        return {"status": "EXTERNAL_VALIDATION_PASS_WITH_LIMITATIONS", "reasons": lim}
    return {"status": "EXTERNAL_VALIDATION_PASS", "reasons": []}
