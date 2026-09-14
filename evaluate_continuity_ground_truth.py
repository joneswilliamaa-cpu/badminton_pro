"""
STEP 9-12 - evaluate the shipped identity-continuity classifier against the FROZEN
manual ground truth.

    python evaluate_continuity_ground_truth.py

Runs only after labels/ground_truth_identity_continuity.json exists. The classifier's
predictions were produced during mining and sat quarantined in candidates/analysis/ the
whole time; this is the first and only place the two meet.

HOW A PER-PAIR PREDICTION IS DERIVED
    The classifier emits at most one event per NEW track - its single best candidate. So
    for a labelled pair (old, new):

        event exists for exactly this pair, class TRACK_FRAGMENTATION -> SAME_PLAYER
        event exists for exactly this pair, class AMBIGUOUS           -> AMBIGUOUS
        event exists for this pair, any other class                   -> DIFFERENT_PLAYER
        no event for this pair                                        -> DIFFERENT_PLAYER

    The last line is not a convenience. In production, a pair the classifier never
    nominates is a pair whose identities stay separate, which is operationally identical
    to calling them different players. Scoring it any other way would let the classifier
    escape responsibility for the continuations it fails to propose.

NO THRESHOLD IS CHANGED HERE
    STEP 11 measures whether the shipped thresholds separate the classes and reports what
    a re-fitted threshold would score under leave-one-out. It writes numbers; it does not
    write config.
"""
from __future__ import annotations

import argparse
import collections
import json
import os

import numpy as np

from player_tracking.config import load_config
from player_tracking.continuity_groundtruth import (
    DIFFERENT_PLAYER, Episode, SAME_PLAYER, STRATUM_AXES, UNCERTAIN, error_analysis,
    evaluate, per_stratum, reid_decision, separation, sweep_threshold, wilson)
from player_tracking.identity_continuity import AMBIGUOUS, TRACK_FRAGMENTATION
from player_tracking.schemas import to_jsonable

HERE = os.path.dirname(os.path.abspath(__file__))
EXTRA_AXES = ("court_validity", "far_court_similar_scale")


def load_predictions(out_dir):
    """
    (video_id, segment_id, old, new) -> prediction, and -> component scores.

    Read from the quarantined analysis files. Nothing in this function can affect the
    labels, which are already on disk and frozen.
    """
    base = os.path.join(out_dir, "candidates", "analysis")
    seg_video = {}
    for fn in sorted(os.listdir(os.path.join(out_dir, "candidates", "segments"))):
        if fn.endswith("_episodes.json"):
            d = json.load(open(os.path.join(out_dir, "candidates", "segments", fn),
                               encoding="utf-8"))
            seg_video[d["tag"]] = d["video_id"]

    preds, scores, raw = {}, {}, {}
    for fn in sorted(os.listdir(base)):
        if not fn.endswith("_analysis.json"):
            continue
        d = json.load(open(os.path.join(base, fn), encoding="utf-8"))
        tag = d["tag"]
        vid = seg_video.get(tag, tag)
        for p in d["candidate_pairs"]:
            key = (vid, tag, int(p["old_track"]), int(p["new_track"]))
            scores[key] = {k: v for k, v in p.items()
                           if k.endswith("_score") or k == "fragmentation_score"}
        for e in d["events"]:
            if e["old_track_id"] is None:
                continue
            key = (vid, tag, int(e["old_track_id"]), int(e["new_track_id"]))
            cls = e["classification"]
            preds[key] = (SAME_PLAYER if cls == TRACK_FRAGMENTATION
                          else AMBIGUOUS if cls == AMBIGUOUS else DIFFERENT_PLAYER)
            raw[key] = {"classification": cls, "confidence": e["confidence"],
                        "fragmentation_score": e["fragmentation_score"],
                        "score_margin": e["score_margin"],
                        "components": e["components"],
                        "n_candidates": e["n_candidates"]}
    return preds, scores, raw, seg_video


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir",
                    default=os.path.join(HERE, "outputs", "identity_ground_truth"))
    a = ap.parse_args()
    cfg = load_config()
    thr = cfg["identity_continuity"]["thresholds"]

    gt_path = os.path.join(a.out_dir, "labels",
                           "ground_truth_identity_continuity.json")
    gt = json.load(open(gt_path, encoding="utf-8"))
    labels = gt["episodes"]
    frozen = json.load(open(os.path.join(a.out_dir, "labels",
                                         "episodes_frozen.json"),
                            encoding="utf-8"))["episodes"]
    episodes = [Episode(**{k: v for k, v in e.items()
                           if k != "source_episode_id"}) for e in frozen]
    by_key = {e.key: e for e in episodes}
    by_eid = {e.episode_id: e for e in episodes}
    labels_by_eid = {L["episode_id"]: L for L in labels}

    preds, scores, raw, _ = load_predictions(a.out_dir)
    # a pair the classifier never nominated is a pair it keeps separate
    for e in episodes:
        preds.setdefault(e.key, DIFFERENT_PLAYER)

    ev = os.path.join(a.out_dir, "evaluation")
    os.makedirs(ev, exist_ok=True)

    # ---------------------------------------------------------------- STEP 9
    doc = evaluate(labels, preds)
    joined = []
    for L in labels:
        e = by_eid[L["episode_id"]]
        joined.append({
            "episode_id": L["episode_id"], "video_id": e.video_id,
            "segment_id": e.segment_id,
            "old_track_id": e.old_track_id, "new_track_id": e.new_track_id,
            "gap_frames": e.gap_frames,
            "final_label": L["final_label"],
            "passes_run": L["passes_run"], "passes_agreed": L["passes_agreed"],
            "classifier_prediction": preds.get(e.key),
            "classifier_raw": raw.get(e.key, {"classification":
                                              "NOT_NOMINATED"}),
            "scores": scores.get(e.key),
            "strata": e.strata,
            "correct": (None if L["final_label"] == UNCERTAIN
                        or preds.get(e.key) == AMBIGUOUS
                        else L["final_label"] == preds.get(e.key)),
        })
    doc["joined"] = joined
    with open(os.path.join(ev, "classifier_vs_ground_truth.json"), "w",
              encoding="utf-8") as f:
        json.dump(to_jsonable(doc), f, indent=1)

    cm = collections.Counter()
    for j in joined:
        cm[(j["final_label"], j["classifier_prediction"])] += 1
    rows = [SAME_PLAYER, DIFFERENT_PLAYER, UNCERTAIN]
    cols = [SAME_PLAYER, DIFFERENT_PLAYER, AMBIGUOUS]
    with open(os.path.join(ev, "confusion_matrix.json"), "w", encoding="utf-8") as f:
        json.dump({
            "note": "rows = frozen manual label, cols = classifier prediction. "
                    "UNCERTAIN rows and AMBIGUOUS columns are excluded from "
                    "precision/recall and reported separately.",
            "matrix": {r: {c: int(cm[(r, c)]) for c in cols} for r in rows},
            "row_totals": {r: int(sum(cm[(r, c)] for c in cols)) for r in rows},
            "col_totals": {c: int(sum(cm[(r, c)] for r in rows)) for c in cols},
        }, f, indent=1)

    # ------------------------------------------------- STEP 9 per-stratum
    for e in episodes:
        e.strata["court_validity"] = ("court_valid" if e.geometry.get(
            "court_valid_both_ends") else "court_invalid")
        h = None
        nb = e.geometry.get("new_start_bbox")
        if nb:
            h = nb[3] - nb[1]
        e.strata["far_court_similar_scale"] = (
            "far_similar" if (h is not None and h < 110
                              and e.strata.get("scale_change") == "small")
            else "other")
    ps = per_stratum(labels, preds, by_key, axes=tuple(STRATUM_AXES) + EXTRA_AXES)
    by_video = {}
    for vid in sorted({e.video_id for e in episodes}):
        sub = [L for L in labels if by_eid[L["episode_id"]].video_id == vid]
        m = evaluate(sub, preds)
        by_video[vid] = {"n": m["n_scored"], "accuracy": m["accuracy"],
                         "same_player_f1": m["same_player"]["f1"],
                         "different_player_f1": m["different_player"]["f1"],
                         "uncertain": m["n_excluded_ground_truth_uncertain"]}
    with open(os.path.join(ev, "per_stratum_metrics.json"), "w",
              encoding="utf-8") as f:
        json.dump(to_jsonable({"per_stratum": ps, "per_video": by_video}), f, indent=1)

    # ---------------------------------------------------------------- STEP 10
    err = error_analysis(doc, by_key, labels_by_eid)
    with open(os.path.join(ev, "error_analysis.json"), "w", encoding="utf-8") as f:
        json.dump(to_jsonable(err), f, indent=1)

    # ---------------------------------------------------------------- STEP 11
    comps = ("fragmentation_score", "temporal_score", "position_score",
             "motion_score", "scale_score", "court_score")
    sep = {c: separation(labels, scores, c) for c in comps}
    sw = sweep_threshold(labels, scores, "fragmentation_score")
    calib = {
        "shipped_thresholds": thr,
        "component_separation": sep,
        "fragmentation_score_sweep": sw,
        "shipped_threshold_verdict": _verdict(sw, thr, sep),
    }
    dd = os.path.join(a.out_dir, "distributions")
    os.makedirs(dd, exist_ok=True)
    with open(os.path.join(dd, "fragmentation_score_distribution.json"), "w",
              encoding="utf-8") as f:
        json.dump(to_jsonable(calib), f, indent=1)

    # ---------------------------------------------------------------- STEP 12
    reid = reid_decision(doc, err)
    with open(os.path.join(ev, "reid_decision.json"), "w", encoding="utf-8") as f:
        json.dump(to_jsonable(reid), f, indent=1)

    # ------------------------------------------------------------------- print
    print("=" * 62)
    print(f"scored {doc['n_scored']}   uncertain(gt) "
          f"{doc['n_excluded_ground_truth_uncertain']}   ambiguous(clf) "
          f"{doc['n_excluded_classifier_ambiguous']}")
    print(f"accuracy {doc['accuracy']}  CI95 {doc['accuracy_ci95']}")
    for k in ("same_player", "different_player"):
        d = doc[k]
        print(f"{k:<18} P {d['precision']}  R {d['recall']}  F1 {d['f1']}   "
              f"tp{d['tp']} fp{d['fp']} fn{d['fn']}")
    print("\nconfusion (row=truth, col=pred)")
    print(f"{'':<18}" + "".join(f"{c:>18}" for c in cols))
    for r in rows:
        print(f"{r:<18}" + "".join(f"{cm[(r, c)]:>18}" for c in cols))
    print(f"\nerrors {err['n_errors']}  " +
          "  ".join(f"{k}={v}" for k, v in err["cause_counts"].items()))
    print(f"needing appearance {err['n_needing_appearance']} / {err['n_errors']}")
    print(f"\nfragmentation score separation: {sep['fragmentation_score'].get('overlap')}"
          f"  auc {sep['fragmentation_score'].get('auc')}")
    print(f"sweep: best in-sample thr {sw.get('best_in_sample_threshold')} "
          f"F1 {sw.get('best_in_sample_f1')}   LOO acc "
          f"{sw.get('leave_one_out_accuracy')} CI {sw.get('leave_one_out_accuracy_ci95')}")
    print(f"shipped fragmentation_min_score {thr['fragmentation_min_score']}: "
          f"{calib['shipped_threshold_verdict']}")
    print(f"\nREID: {reid['decision']}  - {reid['reason']}")
    print("=" * 62)


def _verdict(sw, thr, sep):
    if not sw.get("n"):
        return "not measurable - no scored episodes"
    s = sep["fragmentation_score"]
    o = s.get("overlap")
    t = thr["fragmentation_min_score"]
    if o and o["gap"] > 0:
        return (f"the two classes are linearly separable on this score "
                f"(SAME min {o['same_min']} > DIFFERENT max {o['different_max']}); "
                f"the shipped cut {t} "
                + ("lies inside the separating gap and is correct"
                   if o["different_max"] < t <= o["same_min"]
                   else f"lies OUTSIDE the separating band "
                        f"[{o['different_max']}, {o['same_min']}] and is misplaced"))
    if o:
        return (f"the classes OVERLAP on this score (SAME min {o['same_min']} <= "
                f"DIFFERENT max {o['different_max']}, auc {s.get('auc')}); no single "
                f"cut separates them and the shipped {t} cannot be validated by "
                "moving it")
    return "only one class present among scored episodes - separation not measurable"


if __name__ == "__main__":
    main()
