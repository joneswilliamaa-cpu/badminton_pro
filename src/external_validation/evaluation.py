"""
Join the BLIND predictions with the human ground truth (only now, after inference) and measure.
Nothing is fitted here: no temperature, threshold or calibration is chosen on this data - the
frozen model's own temperature and review thresholds are used as they are.
"""
from __future__ import annotations

import collections
import os
import sys
from typing import Dict, List

import numpy as np

from src.external_validation import common as K, criteria as CR

if K.ROOT not in sys.path:
    sys.path.insert(0, K.ROOT)

SERVES = ("High Serve", "Flick Serve", "Low Serve")
SIMILAR = [{"Smash", "Drop"}, {"Drop", "Net Shot"}, {"Drive", "Net Shot"}, {"Clear", "Lift"},
           {"Drive", "Smash"}, {"Lift", "Net Shot"}, {"Clear", "Drop"}]


def join(predictions: List[Dict], gt: List[Dict]) -> List[Dict]:
    by = {p["event_id"]: p for p in predictions}
    rows = []
    for g in gt:
        p = by.get(g["event_id"])
        r = {"event_id": g["event_id"], "validation_video_id": g["validation_video_id"],
             "timestamp_s": g.get("timestamp_s"), "contact_frame": g["contact_frame"],
             "player": g.get("player"), "ground_truth_class": g["ground_truth_class"],
             "gt_confidence": g.get("confidence"), "serve_flag": g.get("serve_flag"),
             "reviewer": g.get("reviewer")}
        if g["ground_truth_class"] in K.REJECTION_STATES:
            r["evaluation_status"] = "EXCLUDED_GROUND_TRUTH_" + g["ground_truth_class"]
        elif p is None:
            r["evaluation_status"] = "NOT_RUN"
        elif p["status"] == "INSUFFICIENT_EVIDENCE":
            r["evaluation_status"] = "EXCLUDED_INSUFFICIENT_EVIDENCE"
        else:
            r["evaluation_status"] = "EVALUABLE"
        if p is not None:
            r.update({k: p.get(k) for k in ("status", "predicted_class", "decided_class",
                                             "confidence", "probabilities", "review_state",
                                             "review_reasons", "qc_status", "rejection_reason",
                                             "rejection_detail", "window_evidence",
                                             "pipeline_fingerprint", "model_sha256",
                                             "contact_source")})
        rows.append(r)
    return rows


def _prob_matrix(rows):
    from src.stroke_multimodal import config as C
    return np.array([[r["probabilities"][c] for c in C.CLASS_NAMES] for r in rows], np.float64)


def categorise(r: Dict) -> List[str]:
    gt, pr = r["ground_truth_class"], r["predicted_class"]
    w = r.get("window_evidence") or {}
    ev = w.get("evidence") or {}
    cats = []
    if r.get("gt_confidence") == "LOW":
        cats.append("true stroke ambiguity (reviewer confidence LOW)")
    if gt in SERVES and pr in SERVES:
        cats.append("serve subtype confusion")
    if (w.get("shuttle_measured_frames") or 0) < 10:
        cats.append("shuttle detection failure (< 10 of 31 frames)")
    if ev.get("pose") != "MEASURED" or (w.get("pose_measured_fraction") or 0) < 0.5:
        cats.append("pose failure")
    if w.get("player_track_quality") not in (None, "CONSISTENT"):
        cats.append("player association failure")
    cfd = w.get("court_frame_distance")
    if cfd is None or cfd > 15:
        cats.append("court geometry failure (no court within 15 frames of contact)")
    est = w.get("contact_estimate")
    if isinstance(est, (int, float)) and abs(est - r["contact_frame"]) > 3:
        cats.append("contact timing ambiguity (automatic flight onset %+d frames from the "
                    "human contact)" % (est - r["contact_frame"]))
    if (w.get("racket_measured_frames") or 0) == 0:
        cats.append("racket not detected (informational: this model does not read the racket "
                    "stream)")
    if {gt, pr} in SIMILAR:
        cats.append("visually similar stroke")
    if not [c for c in cats if not c.startswith("racket")]:
        cats.append("model classification error")
    return cats


def evaluate(rows: List[Dict], inventory: Dict, player_overlap_videos=()) -> Dict:
    from src.stroke_multimodal import config as C, metrics as MT
    inv = {r["id"]: r for r in inventory["videos"] if r.get("id")}
    ev = [r for r in rows if r["evaluation_status"] == "EVALUABLE"]
    out = {"labelled_events": len(rows), "evaluable_events": len(ev),
           "status_counts": dict(collections.Counter(r["evaluation_status"] for r in rows)),
           "insufficient_evidence_by_reason": dict(collections.Counter(
               r.get("rejection_reason") for r in rows
               if r["evaluation_status"] == "EXCLUDED_INSUFFICIENT_EVIDENCE")),
           "ground_truth_rejections": {s: sum(r["ground_truth_class"] == s for r in rows)
                                       for s in K.REJECTION_STATES}}
    support = {c: sum(r["ground_truth_class"] == c for r in ev) for c in C.CLASS_NAMES}
    out["per_class_support"] = support
    out["sample_size_flags"] = {c: ("OK" if n >= K.PREFERRED_PER_CLASS else "MEETS_MINIMUM"
                                    if n >= CR.MIN_PER_CLASS else "LOW_SAMPLE_VALIDATION")
                                for c, n in support.items()}
    if not ev:
        out.update(blocked=None, overall=None, macro_f1_well_sampled=None,
                   per_class_recall={}, groups={})
        return out
    y = np.array([C.CLASS_NAMES.index(r["ground_truth_class"]) for r in ev])
    P = _prob_matrix(ev)
    rep = MT.classification_report(y, P)
    cm = np.array(rep["confusion_matrix"])
    present = [i for i in range(9) if support[C.CLASS_NAMES[i]]]
    prec = {C.CLASS_NAMES[i]: rep["per_class"][C.CLASS_NAMES[i]]["precision"] for i in range(9)}
    rec_ = {C.CLASS_NAMES[i]: rep["per_class"][C.CLASS_NAMES[i]]["recall"] for i in range(9)}
    f1 = {C.CLASS_NAMES[i]: rep["per_class"][C.CLASS_NAMES[i]]["f1"] for i in range(9)}
    well = [c for c, n in support.items() if n >= CR.MIN_PER_CLASS]
    conf = P.max(1)
    pred = P.argmax(1)
    correct = pred == y
    out["overall"] = {
        "accuracy": rep["accuracy"], "balanced_accuracy": rep["balanced_accuracy"],
        "macro_precision": float(np.mean([prec[C.CLASS_NAMES[i]] for i in present])),
        "macro_recall": float(np.mean([rec_[C.CLASS_NAMES[i]] for i in present])),
        "macro_f1": rep["macro_f1_present_classes"], "macro_f1_all_9": rep["macro_f1_all_9"],
        "weighted_f1": rep["weighted_f1"], "top2": rep["top2"], "top3": rep["top3"],
        "classes_absent": rep["classes_absent"]}
    out["macro_f1_well_sampled"] = float(np.mean([f1[c] for c in well])) if well else None
    out["per_class"] = {c: {"support": support[c], "precision": prec[c], "recall": rec_[c],
                            "f1": f1[c],
                            "false_positives": int(cm[:, i].sum() - cm[i, i]),
                            "false_negatives": int(cm[i, :].sum() - cm[i, i]),
                            "sample_size": out["sample_size_flags"][c]}
                        for i, c in enumerate(C.CLASS_NAMES)}
    out["per_class_recall"] = rec_
    out["confusion_matrix"] = cm.tolist()
    hist = np.histogram(conf, bins=10, range=(0, 1))[0].tolist()
    out["confidence"] = {"mean": float(conf.mean()), "median": float(np.median(conf)),
                         "histogram_0_to_1_in_10_bins": hist,
                         "mean_when_correct": float(conf[correct].mean()) if correct.any()
                         else None,
                         "mean_when_incorrect": float(conf[~correct].mean()) if (~correct).any()
                         else None}
    out["calibration"] = rep["calibration"]
    out["calibration_note"] = "the frozen model's own temperature (%s); nothing fitted on " \
                              "this data" % "1.0"
    rs = collections.Counter(r.get("review_state") for r in ev)
    out["review_states"] = dict(rs)
    sel = np.array([r.get("review_state") != C.REVIEW_REQUIRED for r in ev])
    out["selective"] = {"coverage": float(sel.mean()),
                        "accuracy": float(correct[sel].mean()) if sel.any() else None,
                        "macro_f1": MT.classification_report(y[sel], P[sel])[
                            "macro_f1_present_classes"] if sel.sum() > 1 else None,
                        "note": "REVIEW_REQUIRED outputs treated as abstentions"}

    def summ(idx):
        idx = np.array(idx)
        if len(idx) == 0:
            return None
        r = MT.classification_report(y[idx], P[idx])
        return {"n": int(len(idx)), "accuracy": r["accuracy"],
                "macro_f1": r["macro_f1_present_classes"],
                "balanced_accuracy": r["balanced_accuracy"], "classes_absent": r["classes_absent"]}
    groups = collections.defaultdict(list)
    vids = collections.defaultdict(list)
    srcs = collections.defaultdict(list)
    players = collections.defaultdict(list)
    for k, r in enumerate(ev):
        v = inv.get(r["validation_video_id"], {})
        groups[v.get("group", "?")].append(k)
        vids[r["validation_video_id"]].append(k)
        srcs[v.get("source", "?")].append(k)
        if r.get("player"):
            players[r["player"]].append(k)
    out["groups"] = {g: summ(ix) for g, ix in groups.items()}
    out["per_video"] = {v: summ(ix) for v, ix in vids.items()}
    out["per_match"] = {v: summ(ix) for v, ix in vids.items()}
    out["per_match_note"] = "one validation video = one match here (no match spans two files)"
    out["per_player"] = {p: summ(ix) for p, ix in players.items()} or "no player metadata"
    out["per_source"] = {s: summ(ix) for s, ix in srcs.items()}
    po = set(player_overlap_videos)
    out["player_overlap_subsets"] = {
        "videos_sharing_a_player_with_training": summ(
            [k for k, r in enumerate(ev) if r["validation_video_id"] in po]),
        "videos_without_player_overlap": summ(
            [k for k, r in enumerate(ev) if r["validation_video_id"] not in po]),
        "player_overlap_videos": sorted(po)}
    # serves
    serve = {}
    for s in SERVES:
        i = C.CLASS_NAMES.index(s)
        rows_s = [k for k in range(len(ev)) if y[k] == i]
        to_serve = sum(1 for k in rows_s if C.CLASS_NAMES[pred[k]] in SERVES and pred[k] != i)
        to_other = sum(1 for k in rows_s if C.CLASS_NAMES[pred[k]] not in SERVES)
        serve[s] = {"support": support[s], "precision": prec[s], "recall": rec_[s], "f1": f1[s],
                    "confused_with_other_serves": to_serve,
                    "confused_with_non_serve_strokes": to_other,
                    "mean_confidence": float(conf[rows_s].mean()) if rows_s else None,
                    "sample_size": out["sample_size_flags"][s]}
    out["serves"] = serve
    out["serve_annotation"] = {
        "subtype_confirmed": sum(r.get("serve_flag") == "SUBTYPE_CONFIRMED" for r in rows),
        "generic_serve": sum(r.get("serve_flag") == "GENERIC_SERVE" for r in rows),
        "generic_serve_uncertain": sum(r.get("serve_flag") == "GENERIC_SERVE" and
                                       r["ground_truth_class"] == "UNCERTAIN" for r in rows),
        "serve_insufficient_evidence": sum(r.get("serve_flag") in ("SUBTYPE_CONFIRMED",
                                                                   "GENERIC_SERVE") and
                                           r["evaluation_status"] ==
                                           "EXCLUDED_INSUFFICIENT_EVIDENCE" for r in rows)}
    errors = []
    for k, r in enumerate(ev):
        if correct[k]:
            continue
        top = np.argsort(-P[k])[:3]
        cats = categorise(r)
        errors.append({"event_id": r["event_id"], "video": r["validation_video_id"],
                       "timestamp_s": r["timestamp_s"], "contact_frame": r["contact_frame"],
                       "ground_truth": r["ground_truth_class"],
                       "prediction": C.CLASS_NAMES[pred[k]], "confidence": float(conf[k]),
                       "top3": [[C.CLASS_NAMES[t], float(P[k, t])] for t in top],
                       "group": inv.get(r["validation_video_id"], {}).get("group"),
                       "source": inv.get(r["validation_video_id"], {}).get("source"),
                       "evidence": (r.get("window_evidence") or {}).get("evidence"),
                       "categories": cats, "primary_category": cats[0]})
    out["errors"] = errors
    out["error_categories"] = dict(collections.Counter(c for e in errors
                                                       for c in e["categories"]))
    out["top_confusions"] = sorted(([C.CLASS_NAMES[i], C.CLASS_NAMES[j], int(cm[i, j])]
                                    for i in range(9) for j in range(9)
                                    if i != j and cm[i, j]), key=lambda x: -x[2])[:10]
    out["blocked"] = None
    return out
