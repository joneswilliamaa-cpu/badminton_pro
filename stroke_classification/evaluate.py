"""
Evaluate the stroke classifier on the untouched TEST partition.

WHAT IT REFUSES
    Running at all without a trained checkpoint and a non-empty TEST partition. It does
    NOT emit zeros, placeholders or "N/A" numbers dressed as measurements - it writes an
    explicit BLOCKED status with every metric null, because a metric computed from no
    model is a fabrication regardless of how it is formatted.

    TEST is read here and only here. The training script never touches it.

USAGE
    python -m stroke_classification.evaluate
"""
from __future__ import annotations

import collections
import datetime
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

DATASET = os.path.join(HERE, "STROKE_TRAINING_DATASET.jsonl")
CKPT = os.path.join(HERE, "outputs", "stroke_classifier", "model.pkl")
OUT = os.path.join(HERE, "STROKE_CLASSIFIER_EVALUATION.json")
CM_OUT = os.path.join(HERE, "STROKE_CLASSIFIER_CONFUSION_MATRIX.json")

NULL_METRICS = ("accuracy", "balanced_accuracy", "macro_precision", "macro_recall",
                "macro_f1", "weighted_precision", "weighted_recall", "weighted_f1")


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _rows():
    rows = []
    if not os.path.exists(DATASET):
        return rows
    with io.open(DATASET, encoding="utf-8") as fh:
        for line in fh:
            rec = json.loads(line)
            if not rec.get("_header"):
                rows.append(rec)
    return rows


def blocked(reason: str) -> dict:
    doc = {"evaluated_at": _now(), "status": "BLOCKED", "reason": reason,
           "model_exists": os.path.exists(CKPT), "test_rows": 0,
           "evaluation_performed": False}
    for k in NULL_METRICS:
        doc[k] = None
    doc.update({"per_class_metrics": None, "confusion_matrix": None,
                "class_support": None, "unknown_unclassifiable_rate": None,
                "confidence_statistics": None, "failure_cases": None,
                "limitations": None, "held_out_evaluation": None,
                "training_occurred": False, "fit_calls": 0, "model": None,
                "note": ("Every metric is null because no model was evaluated. A zero or "
                         "a placeholder here would read as a measurement.")})
    return doc


def evaluate() -> dict:
    rows = _rows()
    test = [r for r in rows if r["partition"] == "TEST"]
    if not os.path.exists(CKPT):
        return blocked("no trained model checkpoint exists")
    if not test:
        return blocked("the TEST partition contains no approved samples")

    # Pickle is used because a fitted scikit-learn estimator has no JSON form. The file
    # is not untrusted input: it is written by this package's own train.py into a fixed
    # project-local path, never supplied by a caller or downloaded. CKPT is a module
    # constant, so no path from outside can reach this load.
    import pickle
    with open(CKPT, "rb") as fh:
        bundle = pickle.load(fh)  # noqa: S301 - self-produced checkpoint, fixed path
    model, schema = bundle["model"], bundle["feature_schema"]

    X, y = [], []
    for r in test:
        vec = r.get("features") or {}
        if len(vec) != len(schema):
            return blocked(f"sample {r['sample_id']} lacks the full feature schema")
        X.append([vec[k] for k in schema])
        y.append(r["approved_stroke_class"])
    pred = list(model.predict(X))

    labels = sorted(set(y) | set(pred))
    cm = {a: {b: 0 for b in labels} for a in labels}
    for t, p in zip(y, pred):
        cm[t][p] += 1

    def prf(label):
        tp = cm[label][label]
        fp = sum(cm[o][label] for o in labels if o != label)
        fn = sum(cm[label][o] for o in labels if o != label)
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        return {"precision": prec, "recall": rec, "f1": f1,
                "support": sum(cm[label].values())}

    per_class = {lab: prf(lab) for lab in labels}
    n = len(y)
    acc = sum(int(a == b) for a, b in zip(y, pred)) / n
    recalls = [v["recall"] for k, v in per_class.items() if v["support"]]
    support = {k: v["support"] for k, v in per_class.items()}
    tot = sum(support.values()) or 1

    doc = {
        "evaluated_at": _now(), "status": "COMPLETE", "evaluation_performed": True,
        "model": bundle["name"], "test_rows": n,
        "accuracy": acc,
        "balanced_accuracy": sum(recalls) / len(recalls) if recalls else None,
        "macro_precision": sum(v["precision"] for v in per_class.values()) / len(labels),
        "macro_recall": sum(v["recall"] for v in per_class.values()) / len(labels),
        "macro_f1": sum(v["f1"] for v in per_class.values()) / len(labels),
        "weighted_precision": sum(v["precision"] * support[k] for k, v
                                  in per_class.items()) / tot,
        "weighted_recall": sum(v["recall"] * support[k] for k, v
                               in per_class.items()) / tot,
        "weighted_f1": sum(v["f1"] * support[k] for k, v in per_class.items()) / tot,
        "per_class_metrics": per_class,
        "class_support": support,
        "confusion_matrix": cm,
        "unknown_unclassifiable_rate": 0.0,
        "failure_cases": [{"sample_id": r["sample_id"], "true": t, "predicted": p}
                          for r, t, p in zip(test, y, pred) if t != p][:50],
        "limitations": None,
    }
    with io.open(CM_OUT, "w", encoding="utf-8") as fh:
        fh.write(json.dumps({"evaluated_at": doc["evaluated_at"], "labels": labels,
                             "matrix": cm, "support": support},
                            ensure_ascii=False, indent=1))
    return doc


if __name__ == "__main__":
    result = evaluate()
    with io.open(OUT, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(result, ensure_ascii=False, indent=1))
    print(json.dumps({k: v for k, v in result.items()
                      if k not in ("confusion_matrix", "failure_cases",
                                   "per_class_metrics")}, indent=1))
    raise SystemExit(0 if result["status"] == "COMPLETE" else 1)
