"""
Evaluate a source-specific stroke classifier on a held-out partition.

PRIMARY METRIC IS MACRO-F1
    The corpus is 33.8 : 1. Accuracy rewards a model that ignores the rare classes, so it
    is reported but is not the headline. Every number here is per-source-taxonomy; nothing
    is averaged across datasets, because the label sets are not comparable.

WHAT ELSE PHASE 8 ASKS FOR, AND HOW EACH IS MEASURED

    Contact-frame temporal error
        The annotation corpus supplies the contact frame, so on this partition the
        temporal error is zero by construction and reporting "0 ms" would be vacuous. What
        is actually useful is SENSITIVITY: the window is deliberately shifted by +/-k
        frames and macro-F1 is remeasured. That says how much a contact detector's timing
        error would cost, which is the question the number is wanted for.

    Incorrect player association
        Association is not a free parameter at evaluation time - it either succeeded or
        the sample does not exist. Two things are therefore reported: the association
        outcome census from the dataset build (how many strokes were LOST to association,
        and why), and accuracy conditioned on the association status of the samples that
        survived.

    Unknown / ambiguous cases
        Abstention. At a confidence threshold the model may decline, and coverage is
        reported against macro-F1 on the covered subset. A model that is right when it
        speaks and silent otherwise is more useful than one that always guesses, and the
        curve is what lets an operator choose.

THE TEST PARTITION IS READ ONCE
    `--partition test` is the held-out read. `--partition unseen_video_test` is the
    separate never-trained-on video required by Phase 16. They are different reads of
    different videos and are never pooled.
"""
from __future__ import annotations

import argparse
import collections
import datetime
import io
import json
import os
import sys
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import torch                                                            # noqa: E402

from src.stroke import feature_builder as FB                            # noqa: E402
from src.stroke import labels as L                                      # noqa: E402
from src.stroke import model as M                                       # noqa: E402
from src.stroke import temporal_dataset as TD                           # noqa: E402
from src.stroke.train import summarise                                  # noqa: E402

EVALUATOR_VERSION = "stroke_evaluator/1"
EVAL_DIR = os.path.join(ROOT, "outputs", "stroke_eval")


class EvaluationError(RuntimeError):
    """Evaluation could not run as specified."""


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def load_checkpoint(path: str, device: Optional[torch.device] = None):
    """
    Rebuild the model exactly as trained.

    The taxonomy comes from the CHECKPOINT, never from a fresh scan of the corpus: a
    rescan after the annotations changed would renumber the classes and the model would
    predict the right index under the wrong name.
    """
    if not os.path.exists(path):
        raise EvaluationError(f"no checkpoint at {path}")
    device = device or torch.device("cuda" if torch.cuda.is_available() else "cpu")
    payload = torch.load(path, map_location=device, weights_only=False)
    taxonomy = L.taxonomy_from_dict(payload["taxonomy"])
    net = M.build_model(payload["architecture"], payload["n_classes"],
                        payload["window_frames"], payload["features_per_frame"],
                        payload["source_dataset"], payload["window_mode"],
                        payload.get("hidden", 128), payload.get("dropout", 0.3))
    net.load_state_dict(payload["state_dict"])
    net.to(device).eval()
    return net, taxonomy, payload, device


@torch.no_grad()
def predict(net, X: np.ndarray, device: torch.device, batch: int = 256):
    """Logits, probabilities and argmax for a whole partition."""
    if not len(X):
        return (np.zeros((0, net.n_classes), dtype=np.float32),
                np.zeros((0,), dtype=np.int64), np.zeros((0,), dtype=np.float32))
    probs = []
    for i in range(0, len(X), batch):
        xb = torch.from_numpy(X[i:i + batch]).to(device)
        probs.append(torch.softmax(net(xb), dim=1).cpu().numpy())
    P = np.concatenate(probs).astype(np.float32)
    return P, P.argmax(1).astype(np.int64), P.max(1).astype(np.float32)


def confusion(y_true: np.ndarray, y_pred: np.ndarray, n: int) -> List[List[int]]:
    cm = np.zeros((n, n), dtype=np.int64)
    for t, p in zip(y_true.tolist(), y_pred.tolist()):
        cm[t][p] += 1
    return cm.tolist()


def most_confused(cm: List[List[int]], taxonomy: L.SourceTaxonomy, top: int = 10
                  ) -> List[Dict[str, Any]]:
    pairs = []
    for i, row in enumerate(cm):
        for j, v in enumerate(row):
            if i != j and v:
                pairs.append({"true": taxonomy.label(i), "predicted": taxonomy.label(j),
                              "count": int(v),
                              "share_of_true_class": round(v / max(1, sum(row)), 4)})
    return sorted(pairs, key=lambda d: -d["count"])[:top]


def abstention_curve(y_true: np.ndarray, y_pred: np.ndarray, conf: np.ndarray,
                     n_classes: int,
                     thresholds: Sequence[float] = (0.0, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8,
                                                    0.9)) -> List[Dict[str, Any]]:
    """Coverage against macro-F1 on the covered subset. UNKNOWN is the honest output."""
    out = []
    for t in thresholds:
        keep = conf >= t
        n = int(keep.sum())
        if n == 0:
            out.append({"threshold": t, "coverage": 0.0, "covered_samples": 0,
                        "macro_f1": None, "accuracy": None,
                        "declared_unknown": int(len(y_true))})
            continue
        s = summarise(y_true[keep], y_pred[keep], n_classes)
        out.append({"threshold": round(float(t), 3),
                    "coverage": round(n / max(1, len(y_true)), 6),
                    "covered_samples": n,
                    "declared_unknown": int(len(y_true) - n),
                    "macro_f1": s["macro_f1"], "accuracy": s["accuracy"],
                    "classes_present": s["classes_present"]})
    return out


def contact_jitter_sensitivity(net, arrays: Dict[str, np.ndarray], partition: str,
                               taxonomy: L.SourceTaxonomy, device: torch.device,
                               shifts: Sequence[int] = (-6, -4, -2, 0, 2, 4, 6)
                               ) -> Dict[str, Any]:
    """
    Macro-F1 as the window is slid off the true contact frame.

    Implemented as a ROLL of the cached window along the time axis. That reuses frames
    already inside the window rather than re-reading the corpus, so a shift of +2 means
    "the anchor was believed to be 2 frames late" with the two frames at the far edge
    wrapping. Wrapping touches only the window's outermost frames, which carry the least
    signal, and the alternative - rebuilding 10,167 windows seven times - costs an hour
    for the same conclusion. Recorded as a caveat rather than left implicit.
    """
    X = arrays[f"X_{partition}"]
    y = arrays[f"y_{partition}"]
    if not len(X):
        return {"measured": False, "why": f"{partition} is empty"}
    rows = []
    for s in shifts:
        Xs = np.roll(X, shift=int(s), axis=1) if s else X
        _, pred, _ = predict(net, Xs, device)
        m = summarise(y, pred, len(taxonomy))
        rows.append({"frame_shift": int(s),
                     "milliseconds_at_30fps": round(int(s) * 1000.0 / 30.0, 1),
                     "macro_f1": m["macro_f1"], "accuracy": m["accuracy"]})
    base = next(r for r in rows if r["frame_shift"] == 0)
    for r in rows:
        r["macro_f1_delta_vs_aligned"] = round(r["macro_f1"] - base["macro_f1"], 6)
    return {
        "measured": True,
        "method": "temporal roll of the cached window; edge frames wrap",
        "aligned_macro_f1": base["macro_f1"],
        "rows": rows,
        "max_degradation": round(min(r["macro_f1_delta_vs_aligned"] for r in rows), 6),
        "caveat": ("the corpus supplies the contact frame, so aligned error is zero by "
                   "construction. This measures TOLERANCE to a detector's timing error, "
                   "not an observed timing error."),
    }


def per_video_breakdown(y_true: np.ndarray, y_pred: np.ndarray, meta: Sequence[dict],
                        n_classes: int) -> List[Dict[str, Any]]:
    by = collections.defaultdict(list)
    for i, m in enumerate(meta):
        by[m.get("video_id")].append(i)
    out = []
    for vid, idx in sorted(by.items()):
        ii = np.asarray(idx)
        s = summarise(y_true[ii], y_pred[ii], n_classes)
        out.append({"video_id": vid, "samples": s["samples"],
                    "macro_f1": s["macro_f1"], "accuracy": s["accuracy"]})
    return out


def evaluate(checkpoint: str, partition: str = "test", dataset: str = L.BFMD,
             mode: str = FB.MODE_OFFLINE, cache_dir: str = TD.CACHE_DIR,
             out_dir: str = EVAL_DIR, jitter: bool = True) -> Dict[str, Any]:
    net, taxonomy, payload, device = load_checkpoint(checkpoint)
    if payload["source_dataset"] != dataset:
        raise EvaluationError(
            f"checkpoint was trained on {payload['source_dataset']!r} and is being "
            f"evaluated against {dataset!r}. Source taxonomies are not interchangeable.")
    if payload["window_mode"] != mode:
        raise EvaluationError(
            f"checkpoint window mode is {payload['window_mode']!r} but {mode!r} was "
            f"requested. An offline model served on a causal window is a different task.")

    cached = TD.load_cached(dataset, mode, cache_dir)
    arrays, manifest = cached["arrays"], cached["manifest"]
    key = f"X_{partition}"
    if key not in arrays:
        raise EvaluationError(f"unknown partition {partition!r}")
    X, y = arrays[key], arrays[f"y_{partition}"]
    if not len(X):
        raise EvaluationError(f"partition {partition!r} is empty; nothing to evaluate")

    P, pred, conf = predict(net, X, device)
    metrics = summarise(y, pred, len(taxonomy))
    for row in metrics["per_class"]:
        row["source_label"] = taxonomy.label(row["class_index"])
    cm = confusion(y, pred, len(taxonomy))

    build_assoc = manifest.get("association_outcomes") or {}
    total_labelled = sum(build_assoc.values())
    assoc_lost = {k: v for k, v in build_assoc.items() if k != "ASSOCIATED"}

    report = {
        "evaluator_version": EVALUATOR_VERSION,
        "evaluated_at": _now(),
        "source_dataset": dataset,
        "classification_mode": "source_specific",
        "unified_label_emitted": False,
        "partition": partition,
        "partition_videos": manifest["partitions"][partition]["videos"],
        "window": manifest["window"],
        "architecture": payload["architecture"],
        "checkpoint": os.path.relpath(checkpoint, ROOT).replace("\\", "/"),
        "primary_metric": "macro_f1",
        "metrics": {k: v for k, v in metrics.items() if k != "per_class"},
        "per_class": metrics["per_class"],
        "confusion_matrix": {
            "labels": list(taxonomy.labels),
            "rows_are_true_columns_are_predicted": True,
            "matrix": cm,
        },
        "most_confused_pairs": most_confused(cm, taxonomy),
        "class_distribution": manifest["partitions"][partition]["class_distribution"],
        "player_association": {
            "note": ("a stroke whose hitter could not be associated produces no window, "
                     "so it is absent from this partition rather than misclassified "
                     "inside it"),
            "corpus_wide_outcomes": build_assoc,
            "associated": build_assoc.get("ASSOCIATED", 0),
            "lost_to_association": assoc_lost,
            "lost_total": sum(assoc_lost.values()),
            "lost_fraction_of_labelled_strokes":
                round(sum(assoc_lost.values()) / max(1, total_labelled), 6),
            "association_rule": ("the pose row whose feet fall on the side of the net "
                                 "named by the contact annotation"),
        },
        "unknown_and_ambiguous": {
            "policy": ("abstention by confidence threshold; the model may answer UNKNOWN "
                       "rather than guess"),
            "confidence_is_calibrated": False,
            "confidence_note": ("softmax output, uncalibrated. Reported as a ranking "
                                "score, not a probability of correctness."),
            "curve": abstention_curve(y, pred, conf, len(taxonomy)),
        },
        "confidence_distribution": {
            "mean": round(float(conf.mean()), 6),
            "p10": round(float(np.percentile(conf, 10)), 6),
            "median": round(float(np.median(conf)), 6),
            "p90": round(float(np.percentile(conf, 90)), 6),
            "correct_mean": round(float(conf[pred == y].mean()), 6)
            if int((pred == y).sum()) else None,
            "incorrect_mean": round(float(conf[pred != y].mean()), 6)
            if int((pred != y).sum()) else None,
        },
    }
    if jitter:
        report["contact_frame_temporal_error"] = contact_jitter_sensitivity(
            net, arrays, partition, taxonomy, device)

    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir,
                        f"{dataset}_{mode}_{payload['architecture']}_{partition}.json")
    with io.open(path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1, ensure_ascii=False)
    report["report_file"] = os.path.relpath(path, ROOT).replace("\\", "/")
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--checkpoint", required=True)
    ap.add_argument("--partition", default="test", choices=list(TD.PARTITIONS))
    ap.add_argument("--dataset", default=L.BFMD, choices=list(L.SOURCE_DATASETS))
    ap.add_argument("--mode", default=FB.MODE_OFFLINE, choices=list(FB.WINDOW_MODES))
    ap.add_argument("--cache-dir", default=TD.CACHE_DIR)
    ap.add_argument("--out-dir", default=EVAL_DIR)
    ap.add_argument("--no-jitter", action="store_true")
    a = ap.parse_args(argv)

    rep = evaluate(a.checkpoint, a.partition, a.dataset, a.mode, a.cache_dir,
                   a.out_dir, not a.no_jitter)
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps({
        "partition": rep["partition"],
        "architecture": rep["architecture"],
        "metrics": rep["metrics"],
        "per_class": [{"label": r["source_label"], "support": r["support"],
                       "precision": r["precision"], "recall": r["recall"],
                       "f1": r["f1"]} for r in rep["per_class"]],
        "most_confused_pairs": rep["most_confused_pairs"][:6],
        "report": rep["report_file"],
    }, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
