"""
Modality ablation for the temporal stroke classifier (section 27).

    python scripts/ablate_temporal_stroke_classifier.py

WHAT IT REPORTS NOW
    The seven arms, the columns each actually uses, which arms are DEGENERATE, and the
    per-arm inference latency and VRAM - all of which are measurable without any labels.

WHAT IT CANNOT REPORT
    Accuracy, macro F1, per-class precision and recall, and the confusion matrix. Those need
    approved annotations, of which there are 0. They are reported NOT_MEASURABLE and no value
    is invented. The confusion pairs from section 28 are listed with the same status.

THE DEGENERATE ARMS ARE THE POINT OF RUNNING THIS EARLY
    Two of the seven arms differ only by the racket modality, which contributes 0 columns. So
    "does racket help?" is not answerable by this ablation at all - and discovering that
    before annotation begins is worth more than discovering it after.
"""
from __future__ import annotations

import io
import json
import os
import statistics
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_temporal import classifier as CL                        # noqa: E402
from src.stroke_temporal import dataset as DS                           # noqa: E402
from src.stroke_temporal import labels as LB                            # noqa: E402
from src.stroke_temporal import modalities as MO                        # noqa: E402

NOT_MEASURABLE = "NOT_MEASURABLE"
REPORTS = os.path.join(ROOT, "reports")


def measure_arm(name, spec, repeats=12):
    """Latency and VRAM for one arm, using a random-weight checkpoint as a stand-in."""
    import numpy as np
    import torch

    mods = [m for m in spec["modalities"] if m in MO.MODALITIES]
    clf = CL.TemporalStrokeClassifier(modalities=mods)
    net = clf.build()
    params = sum(p.numel() for p in net.parameters())

    # A random-weight forward pass measures cost, not correctness. Marked as such.
    clf.state = CL.TRAINED
    clf.checkpoint = "<random weights: latency stand-in, not a trained model>"

    window = np.random.RandomState(17).normal(0, 1, (31, 104))
    lat = []
    for _ in range(repeats):
        started = time.perf_counter()
        clf.predict(window)
        lat.append((time.perf_counter() - started) * 1000.0)

    vram = None
    if torch.cuda.is_available():
        torch.cuda.reset_peak_memory_stats()
        clf.predict(window)
        vram = round(torch.cuda.max_memory_allocated() / 1e6, 2)

    return {
        "arm": name,
        "modalities": spec["modalities"],
        "modalities_with_columns": spec["modalities_with_columns"],
        "modalities_that_are_empty": spec["modalities_that_are_empty"],
        "active_columns": spec["column_count"],
        "uses_rule_validation": spec["uses_rule_validation"],
        "degenerate": spec["degenerate"],
        "identical_to": spec["identical_to"],
        "why_degenerate": spec["why_degenerate"],
        "parameters": params,
        "latency_ms_p50": round(statistics.median(lat), 3),
        "latency_ms_mean": round(statistics.fmean(lat), 3),
        "latency_ms_max": round(max(lat), 3),
        "vram_mb_peak": vram,
        "vram_note": (None if vram is not None else
                      "CUDA unavailable in this process; VRAM not measured"),
        "accuracy": NOT_MEASURABLE,
        "macro_f1": NOT_MEASURABLE,
        "per_class_precision": NOT_MEASURABLE,
        "per_class_recall": NOT_MEASURABLE,
        "confusion_matrix": NOT_MEASURABLE,
        "abstention_rate": NOT_MEASURABLE,
        "ambiguous_rate": NOT_MEASURABLE,
        "metrics_blocked_because": (
            "0 approved annotations exist, so there is nothing to score against. A rate "
            "computed on random weights would measure the random head, not the arm."),
        "latency_caveat": (
            "measured with randomly-initialised weights. Latency is a property of the "
            "architecture and the active column count, so it is valid. Nothing else here is."),
    }


def main():
    arms_spec = MO.ablation_arms()
    dataset = DS.report()

    arms = {name: measure_arm(name, spec)
            for name, spec in arms_spec["arms"].items()}

    doc = {
        "ablation_version": "temporal_stroke_ablation/1",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "status": "METRICS_BLOCKED_NO_APPROVED_ANNOTATIONS",
        "approved_samples": dataset["eligibility"]["eligible_count"],
        "metrics_blocked_because": dataset["training_blocked_because"],
        "arm_count": arms_spec["arm_count"],
        "distinguishable_arm_count": arms_spec["distinguishable_arm_count"],
        "degenerate_arms": arms_spec["degenerate_arms"],
        "why_arms_are_degenerate": arms_spec["why_arms_are_degenerate"],
        "ablation_method": arms_spec["ablation_method"],
        "ablation_method_note": arms_spec["ablation_method_note"],
        "racket_absent_reason": arms_spec["racket_absent_reason"],
        "arms": arms,
        "confusion_pairs": {
            "pairs": [list(p) for p in LB.CONFUSION_PAIRS],
            "status": NOT_MEASURABLE,
            "why": ("per-pair error analysis requires a confusion matrix, which requires "
                    "labels. The pairs are listed so the analysis is ready to run."),
            "note_on_lift_vs_high_serve": (
                "this pair is already handled structurally rather than statistically: the "
                "rule engine gates rally classes when serve context is established, after "
                "lift was measured scoring 1.000 on a high serve. The pair remains listed "
                "because the MODEL must also be checked on it once trained."),
        },
        "dataset": dataset["eligibility"],
    }

    os.makedirs(REPORTS, exist_ok=True)
    io.open(os.path.join(REPORTS, "temporal_stroke_ablation.json"), "w",
            encoding="utf-8").write(json.dumps(doc, indent=1, default=str))

    print("=" * 84)
    print("TEMPORAL STROKE CLASSIFIER - MODALITY ABLATION")
    print("=" * 84)
    print("approved annotations :", doc["approved_samples"])
    print("accuracy / F1 / P / R / confusion :", NOT_MEASURABLE)
    print("   because           :", doc["metrics_blocked_because"])
    print()
    print("%-30s %5s %9s %9s %8s %s"
          % ("arm", "cols", "params", "p50 ms", "degen", "identical to"))
    for name, a in arms.items():
        print("%-30s %5d %9d %9.3f %8s %s"
              % (name, a["active_columns"], a["parameters"], a["latency_ms_p50"],
                 a["degenerate"], a["identical_to"] or ""))
    print()
    print("arms: %d, independently measurable: %d, degenerate: %s"
          % (doc["arm_count"], doc["distinguishable_arm_count"],
             doc["degenerate_arms"]))
    print()
    print("ablation method      :", doc["ablation_method"])
    print("   every arm has the same parameter count; masking does not narrow the input.")
    print()
    print(doc["why_arms_are_degenerate"] or "")
    print()
    print("confusion pairs queued for analysis (%d):" % len(LB.CONFUSION_PAIRS))
    for a, b in LB.CONFUSION_PAIRS:
        print("   %-14s vs %-14s %s" % (a, b, NOT_MEASURABLE))
    print("\nwrote reports/temporal_stroke_ablation.json")
    return doc


if __name__ == "__main__":
    main()
