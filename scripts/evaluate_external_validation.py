"""
Join the BLIND predictions with the locked human ground truth and measure (no fitting of any
kind). Writes outputs/external_validation/{predictions.jsonl, predictions.csv, probabilities.npz,
metrics.json, confusion_matrix.csv, per_class_metrics.csv} and the RESULTS / ERROR_ANALYSIS /
FINAL reports, with the pre-registered status (src/external_validation/criteria.py).

Without a locked, human-labelled validation set the status is EXTERNAL_VALIDATION_BLOCKED and
the reports say why - no metric is produced from anything else.

    .venv313/Scripts/python.exe scripts/evaluate_external_validation.py
"""
from __future__ import annotations

import csv
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from src.external_validation import common as K, manifest as MF          # noqa: E402
from src.external_validation import annotation as A, evaluation as EV    # noqa: E402
from src.external_validation import criteria as CR                       # noqa: E402
import external_validation_reports as REP                                 # noqa: E402

BLIND = os.path.join(K.OUT_DIR, "predictions_blind.jsonl")


def blocked(reasons):
    st = {"status": "EXTERNAL_VALIDATION_BLOCKED", "reasons": reasons}
    REP.outcome_reports(None, st, None)
    print(json.dumps(st, indent=1))
    return 0


def main():
    from src.stroke_multimodal import config as C, fingerprint as FP
    reasons = []
    try:
        m = MF.load()
        fp = FP.compute()
        MF.verify(m, fp)
    except MF.FrozenModelError as e:
        return blocked(["frozen model check failed: %s" % e])
    lock = json.load(open(K.LOCK, encoding="utf-8")) if os.path.exists(K.LOCK) else None
    if not lock or not lock.get("locked"):
        reasons.append("no locked validation set: %s" % ((lock or {}).get("reason") or
                                                          "reports/EXTERNAL_VALIDATION_LOCK.json "
                                                          "is not locked"))
        return blocked(reasons)
    import run_external_validation as RUN
    try:
        RUN.verify_lock(m, fp)
    except RUN.LockError as e:
        return blocked([str(e)])
    if K.sha256_file(K.GROUND_TRUTH) != lock["annotation_sha256"]:
        return blocked(["the ground truth changed after the lock - the run must be restarted"])
    preds = K.jl(BLIND)
    need = ("validation_video_id", "event_id", "contact_frame", "timestamp_s", "status",
            "model_id", "model_sha256", "pipeline_fingerprint")
    missing = [p.get("event_id") for p in preds if any(k not in p for k in need) or (
        p.get("status") == "PREDICTED" and (p.get("predicted_class") is None or
                                            not p.get("probabilities")))]
    if missing:
        return blocked(["%d predictions lack a required field (e.g. %s)" % (len(missing),
                                                                         missing[:3])])
    stray = [p["event_id"] for p in preds if p.get("model_sha256") != lock["model"][
        "checkpoint_sha256"] or p.get("pipeline_fingerprint") != lock["pipeline_fingerprint"]]
    if stray:
        return blocked(["%d predictions were made with another model / pipeline" % len(stray)])
    gt = A.ground_truth()
    inv = json.load(open(K.INVENTORY, encoding="utf-8"))
    rows = EV.join(preds, gt)
    leak = json.load(open(os.path.join(K.OUT_DIR, "leakage.json"), encoding="utf-8"))
    overlap = {v["id"] for v in leak["videos"] if v.get("player_overlap")}
    metrics = EV.evaluate(rows, inv, player_overlap_videos=overlap)
    status = CR.status(metrics)
    os.makedirs(K.OUT_DIR, exist_ok=True)
    K.write_jsonl(os.path.join(K.OUT_DIR, "predictions.jsonl"), rows)
    cols = ["event_id", "validation_video_id", "timestamp_s", "contact_frame",
            "ground_truth_class", "predicted_class", "decided_class", "confidence",
            "review_state", "evaluation_status", "qc_status", "rejection_reason",
            "contact_source", "pipeline_fingerprint", "model_sha256"]
    with open(os.path.join(K.OUT_DIR, "predictions.csv"), "w", newline="",
              encoding="utf-8") as fh:
        w = csv.DictWriter(fh, cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)
    with_p = [r for r in rows if r.get("probabilities")]
    np.savez_compressed(
        os.path.join(K.OUT_DIR, "probabilities.npz"),
        event_ids=np.array([r["event_id"] for r in with_p]),
        class_names=np.array(C.CLASS_NAMES),
        probabilities=np.array([[r["probabilities"][c] for c in C.CLASS_NAMES] for r in with_p])
        if with_p else np.zeros((0, 9)),
        ground_truth=np.array([r["ground_truth_class"] for r in with_p]))
    K.write_json(os.path.join(K.OUT_DIR, "metrics.json"),
                 dict(metrics, status=status, lock_sha256=K.sha256_file(K.LOCK),
                      evaluated_at=K.now()))
    if metrics.get("confusion_matrix"):
        with open(os.path.join(K.OUT_DIR, "confusion_matrix.csv"), "w", newline="",
                  encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["true \\ predicted"] + list(C.CLASS_NAMES))
            for i, c in enumerate(C.CLASS_NAMES):
                w.writerow([c] + metrics["confusion_matrix"][i])
        with open(os.path.join(K.OUT_DIR, "per_class_metrics.csv"), "w", newline="",
                  encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["class", "support", "precision", "recall", "f1", "false_positives",
                        "false_negatives", "sample_size"])
            for c, v in metrics["per_class"].items():
                w.writerow([c, v["support"], "%.4f" % v["precision"], "%.4f" % v["recall"],
                            "%.4f" % v["f1"], v["false_positives"], v["false_negatives"],
                            v["sample_size"]])
    REP.outcome_reports(metrics, status, lock)
    print(json.dumps({"status": status, "evaluable": metrics["evaluable_events"]}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
