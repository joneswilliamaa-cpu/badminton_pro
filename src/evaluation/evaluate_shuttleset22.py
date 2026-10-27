"""
Measured evaluation for the ShuttleSet22 baseline. Computes; never estimates.

WHAT IS REPORTED AND WHY NOT ACCURACY ALONE
    At 356:1 imbalance a constant predictor scores well on accuracy. Macro-F1, balanced
    accuracy and per-class support are what say whether the model learned anything about
    the rare classes, so they are reported together and accuracy is never quoted alone.

UNSEEN-PLAYER PERFORMANCE IS A PROPERTY OF THE SPLIT
    It is reported for the TEST partition, which is player-disjoint from TRAIN, and
    explicitly NOT reported for VALIDATION, which shares players. Labelling a
    within-player score as generalisation is the single easiest way to overstate a result
    here.
"""
from __future__ import annotations

import collections
from typing import Any, Dict, List, Optional, Sequence

EVAL_VERSION = "shuttleset22_evaluation/1"


def evaluate(model, X, y_true: Sequence[str], ids: Sequence[str],
             records: Sequence[dict], partition: str,
             player_disjoint_from_train: bool,
             all_labels: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    import numpy as np
    from sklearn.metrics import (accuracy_score, balanced_accuracy_score,
                                 classification_report, confusion_matrix, f1_score,
                                 precision_recall_fscore_support)

    y_pred = model.predict(X)
    # The label set comes from the CLASS MAP, not from what happens to appear here.
    # Taking it from the data silently drops any class with zero support, and the two
    # serve classes have exactly that: a serve is the first stroke of a rally, so it
    # never has a predecessor and never gets a feature vector. Omitting them would hide
    # the single largest consequence of the reconstructed feature set.
    labels = (sorted(set(all_labels)) if all_labels
              else sorted(set(list(y_true) + list(y_pred))))

    precision, recall, f1, support = precision_recall_fscore_support(
        y_true, y_pred, labels=labels, zero_division=0)
    matrix = confusion_matrix(y_true, y_pred, labels=labels)

    confidence = None
    if hasattr(model, "predict_proba"):
        probabilities = model.predict_proba(X)
        top = probabilities.max(axis=1)
        confidence = {
            "mean": float(top.mean()), "median": float(np.median(top)),
            "p10": float(np.percentile(top, 10)),
            "p90": float(np.percentile(top, 90)),
            "below_0_5": int((top < 0.5).sum()),
            "correct_mean": float(top[np.array(y_pred) == np.array(y_true)].mean())
            if (np.array(y_pred) == np.array(y_true)).any() else None,
            "incorrect_mean": float(top[np.array(y_pred) != np.array(y_true)].mean())
            if (np.array(y_pred) != np.array(y_true)).any() else None,
        }

    wrong = [i for i, (a, b) in enumerate(zip(y_true, y_pred)) if a != b]
    failures = [{
        "sample_id": ids[i], "true_label": y_true[i], "predicted_label": y_pred[i],
        "match_id": records[i].get("match_id"),
        "source_rally_key": records[i].get("source_rally_key"),
        "player_name": records[i].get("player_name"),
    } for i in wrong[:40]]

    confused = collections.Counter()
    for i in wrong:
        confused[(y_true[i], y_pred[i])] += 1

    per_player = {}
    if player_disjoint_from_train:
        by_player = collections.defaultdict(list)
        for i, record in enumerate(records):
            if record.get("player_name"):
                by_player[record["player_name"]].append(i)
        for player, idx in sorted(by_player.items()):
            truth = [y_true[i] for i in idx]
            pred = [y_pred[i] for i in idx]
            per_player[player] = {
                "samples": len(idx),
                "accuracy": round(float(accuracy_score(truth, pred)), 4),
                "macro_f1": round(float(f1_score(truth, pred, average="macro",
                                                 zero_division=0)), 4)}

    per_match = {}
    by_match = collections.defaultdict(list)
    for i, record in enumerate(records):
        by_match[record["match_id"]].append(i)
    for match, idx in sorted(by_match.items()):
        truth = [y_true[i] for i in idx]
        pred = [y_pred[i] for i in idx]
        per_match[match] = {
            "samples": len(idx),
            "accuracy": round(float(accuracy_score(truth, pred)), 4),
            "macro_f1": round(float(f1_score(truth, pred, average="macro",
                                             zero_division=0)), 4)}

    return {
        "evaluation_version": EVAL_VERSION,
        "partition": partition,
        "samples": len(y_true),
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "balanced_accuracy": round(float(balanced_accuracy_score(y_true, y_pred)), 4),
        "macro_f1": round(float(f1_score(y_true, y_pred, average="macro",
                                         zero_division=0)), 4),
        "weighted_f1": round(float(f1_score(y_true, y_pred, average="weighted",
                                            zero_division=0)), 4),
        "per_class": [{"label": label, "precision": round(float(p), 4),
                       "recall": round(float(r), 4), "f1": round(float(f), 4),
                       "support": int(s),
                       "zero_support": int(s) == 0}
                      for label, p, r, f, s in zip(labels, precision, recall, f1,
                                                   support)],
        "classes_with_zero_support": [label for label, s in zip(labels, support)
                                      if int(s) == 0],
        "zero_support_note": (
            "A class with zero support was not evaluated because no sample of it "
            "reached this partition. It is listed rather than omitted: a per-class "
            "table that silently drops empty classes reads as though every class was "
            "scored."),
        "confusion_matrix": {"labels": labels, "matrix": matrix.tolist()},
        "most_confused_pairs": [{"true": a, "predicted": b, "count": n}
                                for (a, b), n in confused.most_common(15)],
        "confidence_distribution": confidence,
        "failure_examples": failures,
        "failure_count": len(wrong),
        "per_match": per_match,
        "per_player": per_player,
        "unseen_player_performance": (
            {"measurable": True,
             "reason": "TEST shares no player with TRAIN",
             "macro_f1": round(float(f1_score(y_true, y_pred, average="macro",
                                              zero_division=0)), 4)}
            if player_disjoint_from_train else
            {"measurable": False,
             "reason": "this partition shares players with TRAIN, so its score is "
                       "WITHIN-PLAYER and must not be read as generalisation to "
                       "unseen players"}),
        "sklearn_report": classification_report(y_true, y_pred, labels=labels,
                                                zero_division=0, output_dict=True),
    }
