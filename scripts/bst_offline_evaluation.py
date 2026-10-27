"""
Offline evaluation of the BST stroke classifier (`bst_offline_evaluation/1`).

It evaluates ONLY when all three hold, and otherwise refuses (status BLOCKED, exit 3):
    1. a verified checkpoint is registered (config/bst_stroke_classifier.json, checked by
       BSTStrokeClassifier.validate_checkpoint);
    2. an AUTHORISED, HELD-OUT evaluation set is declared in that config under `evaluation_set`
       ({manifest, sha256, taxonomy, owner_authorisation_reference}); none exists today;
    3. its ground truth is labelled in the checkpoint's OWN taxonomy. BST labels are never mapped
       onto production_9_class_v1, so a production-labelled set cannot score BST.
Nothing here creates, infers or borrows ground truth. The local ShuttleSet / BadmintonDB copies are
BST's own training source and are not rights-cleared: they are never an evaluation set.

THE EVALUATION MANIFEST (`bst_evaluation_manifest/1`, JSONL), when an owner provides one:
    {"session_id", "event_frame", "label": <source label in the checkpoint taxonomy>,
     "fps", "width", "height", "match_format"}
Each row is classified from the session's stored perception records with the registered
checkpoint, in this process only: the config file is never written, so production stays off.

    python scripts/bst_offline_evaluation.py --check            prerequisites, as JSON
    python scripts/bst_offline_evaluation.py --check --write    ... also written to
                                    outputs/stroke_classification/bst/evaluation_status.json
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import sys
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_bst import classifier as C                              # noqa: E402
from src.stroke_bst import labels as L                                  # noqa: E402
from src.stroke_bst import segmentation as SEG                          # noqa: E402

VERSION = "bst_offline_evaluation/1"
OUT = os.path.join(ROOT, "outputs", "stroke_classification", "bst", "evaluation_status.json")
ABSTAINED = "ABSTAINED"
SCORED_STATUSES = (C.CANDIDATE, C.AMBIGUOUS, C.UNKNOWN)


# ------------------------------------------------------------------ metrics
def classification_metrics(y_true: Sequence[str], y_pred: Sequence[Optional[str]],
                           labels: Sequence[str]) -> Dict[str, Any]:
    """Per-class precision / recall / F1, macro-F1 and a confusion matrix. A prediction of None
    is an abstention: it is a miss for recall and is never counted as a class."""
    if len(y_true) != len(y_pred):
        raise ValueError("y_true and y_pred differ in length")
    n = len(y_true)
    scored = [(t, p) for t, p in zip(y_true, y_pred) if p is not None]
    per_class, f1s = {}, []
    for c in labels:
        tp = sum(1 for t, p in scored if t == c and p == c)
        predicted = sum(1 for _, p in scored if p == c)
        support = sum(1 for t in y_true if t == c)
        prec = tp / predicted if predicted else 0.0
        rec = tp / support if support else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        per_class[c] = {"precision": prec, "recall": rec, "f1": f1, "support": support}
        if support:
            f1s.append(f1)
    confusion = {t: {**{p: 0 for p in labels}, ABSTAINED: 0} for t in labels}
    for t, p in zip(y_true, y_pred):
        if t in confusion:
            confusion[t][ABSTAINED if p is None else p] = confusion[t].get(
                ABSTAINED if p is None else p, 0) + 1
    correct = sum(1 for t, p in scored if t == p)
    return {"n": n, "n_scored": len(scored), "coverage": len(scored) / n if n else 0.0,
            "accuracy": correct / n if n else 0.0,
            "accuracy_on_scored": correct / len(scored) if scored else 0.0,
            "macro_f1": sum(f1s) / len(f1s) if f1s else 0.0,
            "per_class": per_class, "confusion": confusion}


def localisation_errors(gt_frames: Sequence[int], pred_frames: Sequence[Optional[int]],
                        fps: float) -> Dict[str, Any]:
    """Absolute frame error of each matched event (pairwise); None is unmatched."""
    errs = sorted(abs(int(p) - int(g)) for g, p in zip(gt_frames, pred_frames) if p is not None)

    def q(f):
        if not errs:
            return None
        k = (len(errs) - 1) * f
        lo, hi = int(k), min(int(k) + 1, len(errs) - 1)
        return errs[lo] + (errs[hi] - errs[lo]) * (k - lo)
    med = q(0.5)
    return {"n": len(errs), "unmatched": sum(1 for p in pred_frames if p is None),
            "median_frames": med, "p90_frames": q(0.9),
            "median_seconds": med / fps if med is not None and fps else None}


# ------------------------------------------------------------------ prerequisites
def prerequisites(config_path: str = C.CONFIG_PATH) -> Dict[str, Any]:
    try:
        raw = json.load(open(config_path, encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}
    cfg = C.load_config(config_path)
    blockers, details = [], {}
    check = C.BSTStrokeClassifier(cfg).validate_checkpoint()          # reads; never enables
    if not check["ok"]:
        blockers.append("NO_VERIFIED_CHECKPOINT")
        details["checkpoint"] = check["reasons"]
    es = raw.get("evaluation_set")
    if not isinstance(es, dict):
        blockers += ["NO_AUTHORISED_EVALUATION_SET", "NO_GROUND_TRUTH_IN_BST_TAXONOMY"]
    else:
        path = os.path.join(ROOT, es.get("manifest") or "")
        if not es.get("owner_authorisation_reference"):
            blockers.append("EVALUATION_SET_NOT_AUTHORISED")
        if not os.path.isfile(path):
            blockers.append("EVALUATION_MANIFEST_MISSING")
        elif hashlib.sha256(open(path, "rb").read()).hexdigest() != es.get("sha256"):
            blockers.append("EVALUATION_MANIFEST_SHA256_MISMATCH")
        if es.get("taxonomy") != (cfg.get("variant") or {}).get("taxonomy"):
            blockers.append("GROUND_TRUTH_TAXONOMY_DIFFERS_FROM_THE_CHECKPOINT")
    return {"version": VERSION, "status": "BLOCKED" if blockers else "READY",
            "blockers": blockers, "details": details,
            "classifier_enabled_in_production": bool(cfg.get("enabled"))}


# ------------------------------------------------------------------ the run
def run(rows: Iterable[Dict[str, Any]], records_for: Callable[[str], List[Dict[str, Any]]],
        clf: "C.BSTStrokeClassifier") -> Dict[str, Any]:
    """Classify every manifest row and score it. `records_for(session_id)` returns that
    session's stored perception records. A refused event is an abstention, never a class."""
    v = clf.cfg["variant"]
    labels = L.TAXONOMIES[v["taxonomy"]]
    y_true, y_pred, statuses = [], [], {}
    current: Dict[str, Dict[int, Dict[str, Any]]] = {}          # one session in memory at a time
    for row in rows:
        if row["label"] not in labels:
            raise ValueError("ground-truth label %r is not in %s" % (row["label"], v["taxonomy"]))
        sid = row["session_id"]
        if sid not in current:
            current = {sid: {r["frame_index"]: r for r in records_for(sid)}}
        video = {k: row.get(k) for k in ("fps", "width", "height", "match_format")}
        w = {**SEG.window(int(row["event_frame"]), float(row["fps"]), v["segmentation"]),
             "event_id": row.get("event_id"), "frame_index": int(row["event_frame"]),
             "contact_status": "GROUND_TRUTH_EVENT", "strategy": v["segmentation"]}
        r = clf.classify_event(current[sid], w, video)
        statuses[r["status"]] = statuses.get(r["status"], 0) + 1
        y_true.append(row["label"])
        y_pred.append(r["stroke_label_source"] if r["status"] in SCORED_STATUSES else None)
    return {"metrics": classification_metrics(y_true, y_pred, labels), "statuses": statuses,
            "note": "events are placed at the ground-truth frame: localisation is not measured "
                    "by this run"}


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    pre = prerequisites()
    doc = {**pre, "checked_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
           "metrics": None}
    if pre["status"] != "READY" or "--check" in argv:
        if "--write" in argv:
            os.makedirs(os.path.dirname(OUT), exist_ok=True)
            with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
                json.dump(doc, fh, indent=1)
        print(json.dumps(doc, indent=1))
        return 3 if pre["status"] != "READY" else 0
    raise SystemExit("an authorised evaluation set exists: wire its records loader here "
                     "(run(rows, records_for, clf)) under the owner's evaluation authorisation")


if __name__ == "__main__":
    raise SystemExit(main())
