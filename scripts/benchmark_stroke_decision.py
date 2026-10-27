"""
Offline benchmark: rule-only vs Laya-only vs fusion.

    python scripts/benchmark_stroke_decision.py

WHAT THIS CAN AND CANNOT REPORT
    Accuracy, macro F1, per-class precision and recall, and a confusion matrix all require
    ground truth. This project holds ZERO approved stroke annotations, so those figures are
    reported as NOT_MEASURABLE with the reason, and no number is invented for them.

    Latency, abstention rate and ambiguous rate need no labels. Those ARE measured, on a
    deterministic mechanism suite that exercises each configured class shape - and they are
    labelled as a mechanism measurement, not an accuracy measurement, everywhere they appear.

The distinction matters because a benchmark table with real latency numbers next to blank
accuracy numbers invites a reader to assume the blanks are zeros or the table is broken.
They are neither: one column is measurable today and the other is not.
"""
from __future__ import annotations

import collections
import io
import json
import os
import statistics
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_decision import fusion as FU                            # noqa: E402
from src.stroke_decision import schema as S                             # noqa: E402
from src.stroke_decision import validator as VA                         # noqa: E402

BENCHMARK_VERSION = "stroke_decision_benchmark/1"

ANNOTATIONS = os.path.join(ROOT, "data", "production", "annotations",
                           "stroke_annotations.jsonl")
EXPORT_MANIFEST = os.path.join(ROOT, "data", "production", "manifest",
                               "annotated_production_manifest.jsonl")
REPORTS = os.path.join(ROOT, "reports")

NOT_MEASURABLE = "NOT_MEASURABLE"


def m(v, unit="ratio"):
    return {"value": v, "unit": unit, "state": "MEASURED"}


# One feature set per configured class. These exercise the rules; they are NOT sampled from
# labelled badminton and carry no claim about real-world frequency or separability.
SHAPES = {
    "smash": dict(height=2.7, post=30.0, angle=-35.0, vvel=-18.0, racket=19.0,
                  netd=5.0, landing=0.5),
    "drop": dict(height=2.6, post=7.0, angle=-15.0, vvel=-5.0, racket=6.0,
                 netd=5.0, landing=0.2),
    "clear": dict(height=2.6, post=18.0, angle=25.0, vvel=8.0, racket=18.0,
                  netd=5.0, landing=0.9),
    "drive": dict(height=1.5, post=18.0, angle=2.0, vvel=0.5, racket=14.0,
                  netd=3.0, landing=0.5),
    "lift": dict(height=0.9, post=12.0, angle=45.0, vvel=12.0, racket=10.0,
                 netd=2.0, landing=0.9),
    "net_shot": dict(height=1.1, post=6.0, angle=-2.0, vvel=-1.0, racket=5.0,
                     netd=1.0, landing=0.2),
    "high_serve": dict(height=1.0, post=16.0, angle=45.0, vvel=13.0, racket=12.0,
                       netd=4.5, landing=0.9),
    "flick_serve": dict(height=1.0, post=18.0, angle=22.0, vvel=9.0, racket=17.0,
                        netd=4.5, landing=0.9),
    "low_serve": dict(height=1.0, post=6.0, angle=3.0, vvel=1.0, racket=6.0,
                      netd=4.5, landing=0.2),
}
SERVES = ("high_serve", "flick_serve", "low_serve")

# Degradation cases, to measure abstention behaviour rather than accuracy.
DEGRADED = {
    "missing_shuttle": dict(height=2.7, racket=19.0, netd=5.0),
    "missing_racket": dict(height=2.7, post=30.0, angle=-35.0, vvel=-18.0, netd=5.0,
                           landing=0.5),
    "missing_contact_height": dict(post=30.0, angle=-35.0, vvel=-18.0, racket=19.0,
                                   netd=5.0, landing=0.5),
    "between_drop_and_net_shot": dict(height=1.0, post=6.0, angle=-12.0, vvel=-2.0,
                                      racket=5.0, netd=1.0, landing=0.5),
}


def record(height=None, post=None, angle=None, vvel=None, racket=None,
           netd=None, landing=None):
    shuttle, court, spatial, racket_g = {}, {}, {}, {}
    if height is not None:
        spatial["contact_height_m"] = m(height, "meters")
    if post is not None:
        shuttle["post_contact_speed"] = m(post, "meters_per_second")
    if angle is not None:
        shuttle["shuttle_trajectory_angle"] = m(angle, "degrees")
    if vvel is not None:
        shuttle["shuttle_vertical_velocity"] = m(vvel, "meters_per_second")
    if landing is not None:
        shuttle["estimated_landing_normalised"] = m(landing, "normalised")
    if racket is not None:
        racket_g["racket_speed"] = m(racket, "meters_per_second")
    if netd is not None:
        court["player_to_net_distance_m"] = m(netd, "meters")
    return {"feature_status": "AVAILABLE", "event_id": "bench",
            "spatial": spatial, "shuttle_geometry": shuttle,
            "racket_geometry": racket_g, "court_geometry": court,
            "temporal": {"temporal_coverage_ratio": m(1.0)}}


EVENT = {"event_id": "bench", "contact_frame": 500, "probability": 0.9,
         "window_start": 485, "window_end": 515}


# --------------------------------------------------------------- ground truth
def ground_truth():
    """Approved annotations, if any exist. Returns the count and why it is what it is."""
    found = []
    for path in (ANNOTATIONS, EXPORT_MANIFEST):
        if not os.path.exists(path):
            continue
        for line in io.open(path, encoding="utf-8"):
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            label = row.get("label") or row.get("stroke_label")
            status = row.get("review_status") or row.get("annotation_status")
            if status == "APPROVED" and label in S.taxonomy()["classes"]:
                found.append(row)
    return {
        "approved_samples": len(found),
        "sources_checked": [os.path.relpath(ANNOTATIONS, ROOT),
                            os.path.relpath(EXPORT_MANIFEST, ROOT)],
        "sources_present": [os.path.relpath(p, ROOT)
                            for p in (ANNOTATIONS, EXPORT_MANIFEST)
                            if os.path.exists(p)],
        "sufficient_for_accuracy": len(found) > 0,
        "why": ("no APPROVED annotation with a canonical label exists. The Roboflow manual "
                "annotation queue admitted 0 of 16,751 windowed candidates because every "
                "one is licence-blocked, so nothing has been annotated yet."
                if not found else "%d approved samples found" % len(found)),
    }


# ------------------------------------------------------------------- the arms
def run_arm(arm, shape, laya_label=None):
    """One decision under one arm. `laya_label` drives the Laya-only and fusion arms."""
    if arm == "rule_only":
        transport, enabled = None, False
    elif arm == "laya_only":
        transport = (lambda _p: {"decision": laya_label, "confidence": 0.8}) \
            if laya_label else (lambda _p: {})
        enabled = True
    else:
        transport = (lambda _p: {"decision": laya_label, "confidence": 0.8}) \
            if laya_label else None
        enabled = True
    fus = FU.StrokeDecisionFusion(laya_transport=transport, laya_enabled=enabled)
    rally = {"is_rally_opening": shape.get("_serve", False)}
    clean = {k: v for k, v in shape.items() if not k.startswith("_")}
    started = time.perf_counter()
    d = fus.decide(shot_feature_record=record(**clean), contact_event=EVENT,
                   rally_context=rally, video_id="bench")
    d["_wall_ms"] = round((time.perf_counter() - started) * 1000.0, 3)
    return d


def measure(arm, repeats=20):
    """
    Behaviour and latency for one arm. No accuracy: there is no ground truth to score
    against, so this reports what the engine DID, not whether it was right.
    """
    states = collections.Counter()
    labels = collections.Counter()
    wall, stages = [], collections.defaultdict(list)
    validator = VA.StrokeDecisionValidator()
    invalid = 0

    cases = []
    for cls, shape in SHAPES.items():
        s = dict(shape)
        s["_serve"] = cls in SERVES
        # for the Laya arms, Laya is told the class this shape was built for. That is NOT a
        # measurement of Laya - it is a stand-in that lets the fusion logic be exercised.
        cases.append((cls, s, cls))
    for name, shape in DEGRADED.items():
        cases.append((name, dict(shape), None))

    for _ in range(repeats):
        for _name, shape, laya_label in cases:
            d = run_arm(arm, shape, laya_label)
            states[d["stroke"]["decision_state"]] += 1
            labels[d["stroke"]["label"] or "<none>"] += 1
            wall.append(d["_wall_ms"])
            for k, v in d["latency_ms"].items():
                stages[k].append(v)
            if not validator.validate(d)["valid"]:
                invalid += 1

    total = sum(states.values())
    abstained = total - states.get(S.CONFIDENT, 0)
    return {
        "arm": arm,
        "decisions": total,
        "by_state": dict(states),
        "by_label": dict(labels),
        "abstention_rate": round(abstained / total, 6) if total else None,
        "ambiguous_rate": (round(states.get(S.AMBIGUOUS, 0) / total, 6)
                           if total else None),
        "insufficient_evidence_rate": (
            round(states.get(S.INSUFFICIENT_EVIDENCE, 0) / total, 6) if total else None),
        "invalid_records": invalid,
        "latency_ms": {
            "total_p50": round(statistics.median(wall), 3) if wall else None,
            "total_mean": round(statistics.fmean(wall), 3) if wall else None,
            "total_max": round(max(wall), 3) if wall else None,
            "per_stage_mean": {k: round(statistics.fmean(v), 3)
                               for k, v in sorted(stages.items())},
        },
        "accuracy": NOT_MEASURABLE,
        "macro_f1": NOT_MEASURABLE,
        "per_class_precision": NOT_MEASURABLE,
        "per_class_recall": NOT_MEASURABLE,
        "confusion_matrix": NOT_MEASURABLE,
    }


def _arm_comparison(arms):
    """
    Whether the three arms are actually distinguishable in this run.

    They are not, and saying so matters: three identical rows in a results table read as a
    finding ("Laya adds nothing") when the real cause is that the stand-in transport always
    returns the class the shape was built for, so fusion never has a disagreement to
    resolve. Without a real Laya there is no arm comparison to make.
    """
    keys = ("abstention_rate", "ambiguous_rate", "insufficient_evidence_rate",
            "by_state")
    signatures = {arm: tuple(str(r[k]) for k in keys) for arm, r in arms.items()}
    identical = len(set(signatures.values())) == 1
    return {
        "arms_distinguishable": not identical,
        "status": ("NOT_COMPARABLE" if identical else "COMPARABLE"),
        "why": (
            "All three arms produced identical state distributions. That is not evidence "
            "that Laya adds nothing: the stand-in transport returns the class each shape "
            "was built for, so the fusion layer never sees a disagreement and the rule "
            "verdict passes through unchanged. A real comparison needs a real Laya AND "
            "ground truth to score against; neither exists."
            if identical else
            "The arms produced different state distributions, so their behaviour differs "
            "under this suite. This still says nothing about accuracy."),
    }


def main():
    gt = ground_truth()
    arms = {arm: measure(arm) for arm in ("rule_only", "laya_only", "rule_plus_laya")}

    failures = []
    for name, shape in DEGRADED.items():
        d = run_arm("rule_only", shape)
        failures.append({
            "case": name,
            "decision_state": d["stroke"]["decision_state"],
            "label": d["stroke"]["label"],
            "reasons": d["reasons"][:4],
            "feature_quality": d["evidence"]["feature_quality"],
        })

    doc = {
        "benchmark_version": BENCHMARK_VERSION,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "status": "ACCURACY_NOT_MEASURABLE_NO_GROUND_TRUTH",
        "ground_truth": gt,
        "accuracy_metrics_status": NOT_MEASURABLE,
        "accuracy_metrics_reason": gt["why"],
        "what_was_measured": (
            "Latency, abstention rate, ambiguous rate and record validity. These need no "
            "labels. They are MECHANISM measurements on a deterministic suite of configured "
            "class shapes, not accuracy on real badminton."),
        "what_was_not_measured": [
            "accuracy", "macro F1", "per-class precision", "per-class recall",
            "confusion matrix"],
        "laya_arms_caveat": (
            "The laya_only and rule_plus_laya arms use a stand-in transport that returns "
            "the class each shape was built for. That exercises the fusion logic and "
            "measures its latency. It is NOT a measurement of Laya, which is absent from "
            "this repository - so the two Laya arms carry no information about how a real "
            "Laya would perform."),
        "arms": arms,
        "arm_comparison_status": _arm_comparison(arms),
        "failure_cases": failures,
        "mechanism_suite": {
            "class_shapes": len(SHAPES),
            "degraded_cases": len(DEGRADED),
            "repeats": 20,
            "not_a_test_set": (
                "these shapes were written from the configured thresholds. Scoring the "
                "engine on them would measure whether the code matches its own config, "
                "which is what the unit tests already do."),
        },
    }

    os.makedirs(REPORTS, exist_ok=True)
    io.open(os.path.join(REPORTS, "stroke_decision_benchmark.json"), "w",
            encoding="utf-8").write(json.dumps(doc, indent=1))
    _markdown(doc)

    print("=" * 78)
    print("STROKE DECISION BENCHMARK")
    print("=" * 78)
    print("ground-truth approved samples :", gt["approved_samples"])
    print("accuracy / macro F1 / P / R   :", NOT_MEASURABLE)
    print("   reason                     :", gt["why"])
    print()
    print("%-16s %9s %10s %10s %12s %10s"
          % ("arm", "decisions", "abstain", "ambiguous", "insufficient", "p50 ms"))
    for arm, r in arms.items():
        print("%-16s %9d %9.1f%% %9.1f%% %11.1f%% %10.3f"
              % (arm, r["decisions"], (r["abstention_rate"] or 0) * 100,
                 (r["ambiguous_rate"] or 0) * 100,
                 (r["insufficient_evidence_rate"] or 0) * 100,
                 r["latency_ms"]["total_p50"] or 0.0))
    ac = doc["arm_comparison_status"]
    print()
    print("arm comparison      :", ac["status"])
    print("   ", ac["why"][:150])
    print()
    print("per-stage mean latency (rule_only):")
    for k, v in arms["rule_only"]["latency_ms"]["per_stage_mean"].items():
        print("   %-26s %8.3f ms" % (k, v))
    print()
    print("failure cases:")
    for f in failures:
        print("   %-28s %-22s label=%s q=%.2f"
              % (f["case"], f["decision_state"], f["label"], f["feature_quality"] or 0))
    print()
    print("invalid records across all arms:",
          sum(r["invalid_records"] for r in arms.values()))
    print("wrote reports/stroke_decision_benchmark.{md,json}")
    return doc


def _markdown(doc):
    a = doc["arms"]
    lines = [
        "# Stroke decision benchmark",
        "",
        "**Status: `ACCURACY_NOT_MEASURABLE_NO_GROUND_TRUTH`**",
        "",
        "## Why there are no accuracy numbers",
        "",
        "> %s" % doc["ground_truth"]["why"],
        "",
        "Accuracy, macro F1, per-class precision and recall, and a confusion matrix all "
        "require labelled samples. **%d approved annotations exist.** Those five figures "
        "are reported as `NOT_MEASURABLE` and no value is invented for them."
        % doc["ground_truth"]["approved_samples"],
        "",
        "Sources checked: " + ", ".join("`%s`" % s
                                        for s in doc["ground_truth"]["sources_checked"]),
        "",
        "## What was measured",
        "",
        doc["what_was_measured"],
        "",
        "| arm | decisions | abstention | ambiguous | insufficient | p50 latency | invalid |",
        "|---|---|---|---|---|---|---|",
    ]
    for arm, r in a.items():
        lines.append("| `%s` | %d | %.1f%% | %.1f%% | %.1f%% | %.3f ms | %d |"
                     % (arm, r["decisions"], (r["abstention_rate"] or 0) * 100,
                        (r["ambiguous_rate"] or 0) * 100,
                        (r["insufficient_evidence_rate"] or 0) * 100,
                        r["latency_ms"]["total_p50"] or 0.0, r["invalid_records"]))
    lines += [
        "",
        "| metric | value |",
        "|---|---|",
        "| accuracy | **`NOT_MEASURABLE`** |",
        "| macro F1 | **`NOT_MEASURABLE`** |",
        "| per-class precision | **`NOT_MEASURABLE`** |",
        "| per-class recall | **`NOT_MEASURABLE`** |",
        "| confusion matrix | **`NOT_MEASURABLE`** |",
        "",
        "## The arm comparison could not be made",
        "",
        "**Status: `%s`**" % doc["arm_comparison_status"]["status"],
        "",
        "> %s" % doc["arm_comparison_status"]["why"],
        "",
        "## The two Laya arms carry no information about Laya",
        "",
        "> %s" % doc["laya_arms_caveat"],
        "",
        "## Per-stage latency (rule-only)",
        "",
        "| stage | mean ms |",
        "|---|---|",
    ]
    for k, v in a["rule_only"]["latency_ms"]["per_stage_mean"].items():
        lines.append("| `%s` | %.3f |" % (k, v))
    lines += ["", "## Failure cases", "",
              "| case | decision state | label | feature quality |", "|---|---|---|---|"]
    for f in doc["failure_cases"]:
        lines.append("| `%s` | `%s` | %s | %.2f |"
                     % (f["case"], f["decision_state"], f["label"] or "—",
                        f["feature_quality"] or 0))
    lines += ["",
              "## The mechanism suite is not a test set",
              "",
              "> %s" % doc["mechanism_suite"]["not_a_test_set"],
              ""]
    io.open(os.path.join(REPORTS, "stroke_decision_benchmark.md"), "w",
            encoding="utf-8").write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
