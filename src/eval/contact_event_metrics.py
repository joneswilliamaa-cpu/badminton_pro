"""
EVENT-LEVEL CONTACT METRICS: temporal matching, precision / recall / F1, timing accuracy,
duplicate / merge / split accounting, and CLIP-level confidence intervals.

WHAT THIS MODULE IS, AND WHAT IT IS NOT
    It is the measuring instrument. It contains no thresholds of its own beyond an explicit
    timing tolerance passed in by the caller, and it produces no verdict.

    It is NOT evidence about the contact pipeline. Running it requires ground-truth contact
    labels, and this repository has none. Every function here returns explicit nulls and a
    NOT_MEASURED marker when the ground truth is empty - never zero. A precision of 0.0 and
    "precision was never measured" are opposite statements, and only one of them is true.

    The module IS verified, by synthetic fixtures in the test suite. Testing a measuring
    instrument against known inputs is not fabricating a measurement, and the synthetic
    fixtures never touch the real label store.

THE MATCHING RULE, AND WHY IT IS GREEDY-BY-DISTANCE
    A predicted event matches a ground-truth contact when they are on the same clip and their
    reference frames are within `timing_tolerance_frames`. Candidate pairs are sorted by
    absolute frame distance and consumed greedily, so the closest pair wins first and each
    side is used at most once.

    That ordering matters. Matching in event order instead would let an early prediction claim
    a distant ground truth and strand the nearby one, inventing a false positive and a false
    negative from a single correct detection. Greedy-by-distance is also deterministic, which
    a Hungarian assignment on ties would not be without a documented tie-break.
"""
from __future__ import annotations

import math
import random
from typing import Dict, List, Optional, Sequence, Tuple

NOT_MEASURED = "NOT_MEASURED"


def _finite(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


# ===================================================================== temporal matching
def match_events(predicted: Sequence[dict], truth: Sequence[dict],
                 timing_tolerance_frames: int) -> dict:
    """
    Greedy-by-distance one-to-one matching within a clip.

    `predicted` items need `clip` and `frame` (the event's reference frame - the peak). `truth`
    items need `clip` and `frame`. Both may carry an `id` for provenance.

    Returns matched pairs, unmatched predictions (false positives), unmatched truths (false
    negatives), and the DUPLICATE accounting: predictions that fell inside the tolerance of an
    already-claimed ground truth. Those are counted separately as well as being false
    positives, because "two detections of one contact" and "one detection of a contact that
    is not there" are different failures with different fixes.
    """
    pairs = []
    for i, p in enumerate(predicted):
        for j, t in enumerate(truth):
            if p.get("clip") != t.get("clip"):
                continue
            d = abs(int(p["frame"]) - int(t["frame"]))
            if d <= int(timing_tolerance_frames):
                pairs.append((d, i, j))
    # closest first; ties broken by index so the result is a total order and reproducible
    pairs.sort(key=lambda r: (r[0], r[1], r[2]))

    used_p: set = set()
    used_t: set = set()
    matched: List[dict] = []
    duplicates: List[dict] = []
    for d, i, j in pairs:
        if i in used_p:
            continue
        if j in used_t:
            # this prediction is within tolerance of a ground truth already claimed by a
            # closer prediction: a DUPLICATE detection of one physical contact
            if i not in used_p:
                duplicates.append({"prediction_index": i,
                                   "prediction_id": predicted[i].get("id"),
                                   "truth_id": truth[j].get("id"),
                                   "frame_error": int(p_err(predicted[i], truth[j]))})
            continue
        used_p.add(i)
        used_t.add(j)
        matched.append({
            "prediction_index": i, "truth_index": j,
            "prediction_id": predicted[i].get("id"), "truth_id": truth[j].get("id"),
            "clip": truth[j].get("clip"),
            "frame_error": int(predicted[i]["frame"]) - int(truth[j]["frame"]),
            "abs_frame_error": d,
        })
    dup_idx = {r["prediction_index"] for r in duplicates}
    return {
        "timing_tolerance_frames": int(timing_tolerance_frames),
        "matched": matched,
        "false_positives": [{"prediction_index": i, "prediction_id": predicted[i].get("id"),
                             "clip": predicted[i].get("clip"),
                             "frame": int(predicted[i]["frame"]),
                             "is_duplicate_of_a_matched_truth": i in dup_idx}
                            for i in range(len(predicted)) if i not in used_p],
        "false_negatives": [{"truth_index": j, "truth_id": truth[j].get("id"),
                             "clip": truth[j].get("clip"),
                             "frame": int(truth[j]["frame"])}
                            for j in range(len(truth)) if j not in used_t],
        "duplicate_detections": duplicates,
        "matching_rule": "greedy by absolute frame distance, one-to-one, within clip",
    }


def p_err(p: dict, t: dict) -> int:
    return int(p["frame"]) - int(t["frame"])


# ============================================================ precision / recall / F1
def prf(tp: int, fp: int, fn: int) -> dict:
    """
    Precision, recall, F1 - each null when its denominator is zero.

    A precision of 0.0 when nothing was predicted would be a claim that every prediction was
    wrong, which is not what "no predictions" means. The same for recall with no ground truth.
    """
    precision = (tp / (tp + fp)) if (tp + fp) > 0 else None
    recall = (tp / (tp + fn)) if (tp + fn) > 0 else None
    if precision is None or recall is None or (precision + recall) == 0:
        f1 = None
    else:
        f1 = 2 * precision * recall / (precision + recall)
    return {
        "tp": int(tp), "fp": int(fp), "fn": int(fn),
        "precision": (None if precision is None else round(precision, 4)),
        "recall": (None if recall is None else round(recall, 4)),
        "f1": (None if f1 is None else round(f1, 4)),
        "precision_undefined_reason": (None if precision is not None
                                       else "no predictions were made, so precision has no "
                                            "denominator. This is NOT a precision of 0."),
        "recall_undefined_reason": (None if recall is not None
                                    else "there is no ground truth to recall, so recall has "
                                         "no denominator. This is NOT a recall of 0."),
    }


# ========================================================= clip-level confidence intervals
def clip_bootstrap_ci(per_clip: Dict[str, Dict[str, int]], metric: str,
                      iterations: int = 10000, seed: int = 20260826,
                      alpha: float = 0.05) -> Optional[dict]:
    """
    Percentile bootstrap over CLIPS, resampling whole clips with replacement.

    THE UNIT OF RESAMPLING IS THE CLIP, AND THAT IS THE WHOLE POINT. Events inside one clip
    share a court, lighting, players, camera and detector failure modes, and several packets
    can even represent one event - so they are not independent. Bootstrapping events, packets
    or frames would report an interval several times too narrow and would be the single
    easiest way to manufacture a promotable-looking result from a tiny corpus.

    `per_clip` maps clip -> {"tp": .., "fp": .., "fn": ..}. Returns None when fewer than two
    clips carry data, because an interval estimated from one cluster is not an interval.
    """
    clips = [c for c, v in per_clip.items()
             if (v.get("tp", 0) + v.get("fp", 0) + v.get("fn", 0)) > 0]
    if len(clips) < 2:
        return None
    rng = random.Random(seed)
    samples: List[float] = []
    for _ in range(int(iterations)):
        drawn = [per_clip[rng.choice(clips)] for _ in clips]
        tp = sum(d.get("tp", 0) for d in drawn)
        fp = sum(d.get("fp", 0) for d in drawn)
        fn = sum(d.get("fn", 0) for d in drawn)
        v = prf(tp, fp, fn)[metric]
        if v is not None:
            samples.append(v)
    if not samples:
        return None
    samples.sort()
    lo = samples[max(0, int((alpha / 2) * len(samples)) - 1)]
    hi = samples[min(len(samples) - 1, int((1 - alpha / 2) * len(samples)))]
    return {
        "metric": metric,
        "resampling_unit": "CLIP",
        "why_clip": "events within a clip share court, lighting, players, camera and detector "
                    "failure modes, and several packets can represent one event. Resampling "
                    "events or frames would report an interval several times too narrow.",
        "clips": len(clips),
        "iterations": int(iterations),
        "seed": int(seed),
        "point_estimate": prf(sum(per_clip[c].get("tp", 0) for c in clips),
                              sum(per_clip[c].get("fp", 0) for c in clips),
                              sum(per_clip[c].get("fn", 0) for c in clips))[metric],
        "ci_lower": round(lo, 4), "ci_upper": round(hi, 4),
        "interval_width": round(hi - lo, 4),
        "caveat": (f"the interval is estimated by resampling {len(clips)} clips. With this few "
                   f"clusters the interval is itself uncertain, and the point estimate must "
                   f"not be quoted without it."),
    }


# ================================================================== timing accuracy
def timing_accuracy(matched: Sequence[dict]) -> dict:
    """
    Signed and absolute frame error over MATCHED pairs only.

    Unmatched predictions have no timing error - they have no referent - so including them as
    zero or as the tolerance would both be fabrications.
    """
    if not matched:
        return {"n": 0, "median_abs_frame_error": None, "p90_abs_frame_error": None,
                "mean_signed_frame_error": None, "max_abs_frame_error": None,
                "status": NOT_MEASURED,
                "reason": "no matched pairs, so there is no timing error to measure. This is "
                          "NOT a timing error of 0."}
    abs_err = sorted(abs(m["frame_error"]) for m in matched)
    signed = [m["frame_error"] for m in matched]

    def pct(vals, q):
        if not vals:
            return None
        i = min(len(vals) - 1, max(0, int(round((q / 100.0) * (len(vals) - 1)))))
        return vals[i]

    return {
        "n": len(matched),
        "status": "MEASURED",
        "median_abs_frame_error": pct(abs_err, 50),
        "p90_abs_frame_error": pct(abs_err, 90),
        "max_abs_frame_error": abs_err[-1],
        "mean_signed_frame_error": round(sum(signed) / len(signed), 4),
        "signed_error_note": "a consistently non-zero signed error means a systematic timing "
                             "OFFSET, which is correctable; a large absolute error with a "
                             "signed mean near zero means jitter, which is not.",
    }


def boundary_accuracy(matched: Sequence[dict], predicted: Sequence[dict],
                      truth: Sequence[dict]) -> dict:
    """
    Start and end frame error, measured ONLY where both sides publish boundaries.

    The segmentation layer publishes `start_frame` and `end_frame`; a ground-truth annotation
    of a single reviewed frame does not. So this is honestly reported as unmeasurable unless
    the truth carries an extent, rather than being silently computed against the packet's
    context window - which is a property of the packet generator, not of the contact.
    """
    usable = []
    for m in matched:
        p = predicted[m["prediction_index"]]
        t = truth[m["truth_index"]]
        if all(k in p for k in ("start_frame", "end_frame")) and \
           all(k in t for k in ("start_frame", "end_frame")):
            usable.append((int(p["start_frame"]) - int(t["start_frame"]),
                           int(p["end_frame"]) - int(t["end_frame"])))
    if not usable:
        return {"n": 0, "status": NOT_MEASURED,
                "reason": "ground-truth annotations record a reviewed event window, not a "
                          "frame-accurate contact extent, so boundary error has nothing to be "
                          "measured against. Computing it against the packet's context window "
                          "would measure the packet generator, not the contact."}
    starts = sorted(abs(a) for a, _ in usable)
    ends = sorted(abs(b) for _, b in usable)
    return {"n": len(usable), "status": "MEASURED",
            "median_abs_start_error": starts[len(starts) // 2],
            "median_abs_end_error": ends[len(ends) // 2]}


# ============================================================ merge / split accounting
def merge_split_accounting(predicted: Sequence[dict], truth: Sequence[dict],
                           timing_tolerance_frames: int) -> dict:
    """
    MERGED and SPLIT events, counted independently of the one-to-one match.

    merged  one prediction within tolerance of two or more ground truths: two physical
            contacts reported as one event.
    split   two or more predictions within tolerance of one ground truth: one physical contact
            reported as several events.

    Both are invisible to precision and recall alone - a merge looks like one TP plus one FN,
    a split like one TP plus one FP - so they are counted separately. Over-merging and
    over-splitting are exactly the two failures the segmentation layer's own report flags.
    """
    merged, split = [], []
    for i, p in enumerate(predicted):
        hits = [j for j, t in enumerate(truth)
                if p.get("clip") == t.get("clip")
                and abs(int(p["frame"]) - int(t["frame"])) <= int(timing_tolerance_frames)]
        if len(hits) > 1:
            merged.append({"prediction_index": i, "prediction_id": p.get("id"),
                           "truth_ids": [truth[j].get("id") for j in hits]})
    for j, t in enumerate(truth):
        hits = [i for i, p in enumerate(predicted)
                if p.get("clip") == t.get("clip")
                and abs(int(p["frame"]) - int(t["frame"])) <= int(timing_tolerance_frames)]
        if len(hits) > 1:
            split.append({"truth_index": j, "truth_id": t.get("id"),
                          "prediction_ids": [predicted[i].get("id") for i in hits]})
    return {"merged_events": merged, "merged_count": len(merged),
            "split_events": split, "split_count": len(split)}


# ======================================================================== the evaluation
def evaluate(predicted: Sequence[dict], truth: Sequence[dict],
             timing_tolerance_frames: int, uncertain_truths: Sequence[dict] = (),
             predicted_ambiguous: Sequence[dict] = (),
             bootstrap_iterations: int = 10000, seed: int = 20260826) -> dict:
    """
    The whole event-level evaluation. Returns NOT_MEASURED, not zeros, when truth is empty.

    UNCERTAIN GROUND TRUTH IS EXCLUDED FROM PRECISION AND RECALL AND REPORTED SEPARATELY. A
    reviewer who could not tell has not told us the prediction is wrong, so scoring a
    prediction against an UNCERTAIN truth as a false positive would penalise the model for the
    footage being unclear. Predictions landing on UNCERTAIN truths are counted in their own
    bucket, and the rate is published because a model whose hits concentrate there has not
    been evaluated at all.
    """
    if not truth:
        return {
            "status": NOT_MEASURED,
            "reason": "there is no ground truth to evaluate against. No shuttle-contact label "
                      "exists in this repository, so contact precision, recall and F1 are not "
                      "measured. They are NOT zero.",
            "CONTACT_PRECISION": NOT_MEASURED,
            "CONTACT_RECALL": NOT_MEASURED,
            "CONTACT_F1": NOT_MEASURED,
            "TIMING_ACCURACY": NOT_MEASURED,
            "predicted_events": len(predicted),
            "ground_truth_contacts": 0,
            "ground_truth_uncertain": len(uncertain_truths),
            "note": "the predicted event count is the GENERATION rate and is not accuracy.",
        }

    m = match_events(predicted, truth, timing_tolerance_frames)
    tp = len(m["matched"])
    fp = len(m["false_positives"])
    fn = len(m["false_negatives"])
    overall = prf(tp, fp, fn)

    per_clip: Dict[str, Dict[str, int]] = {}
    for r in m["matched"]:
        per_clip.setdefault(r["clip"], {}).setdefault("tp", 0)
        per_clip[r["clip"]]["tp"] = per_clip[r["clip"]].get("tp", 0) + 1
    for r in m["false_positives"]:
        per_clip.setdefault(r["clip"], {})
        per_clip[r["clip"]]["fp"] = per_clip[r["clip"]].get("fp", 0) + 1
    for r in m["false_negatives"]:
        per_clip.setdefault(r["clip"], {})
        per_clip[r["clip"]]["fn"] = per_clip[r["clip"]].get("fn", 0) + 1

    # predictions that landed on an UNCERTAIN ground truth: neither right nor wrong
    on_uncertain = []
    if uncertain_truths:
        um = match_events([predicted[r["prediction_index"]]
                           for r in m["false_positives"]], uncertain_truths,
                          timing_tolerance_frames)
        on_uncertain = um["matched"]

    total_pred = len(predicted) + len(predicted_ambiguous)
    return {
        "status": "MEASURED",
        "timing_tolerance_frames": int(timing_tolerance_frames),
        "event_level": overall,
        "CONTACT_PRECISION": overall["precision"],
        "CONTACT_RECALL": overall["recall"],
        "CONTACT_F1": overall["f1"],
        "per_clip": per_clip,
        "clip_level_ci": {
            k: clip_bootstrap_ci(per_clip, k, bootstrap_iterations, seed)
            for k in ("precision", "recall", "f1")},
        "timing": timing_accuracy(m["matched"]),
        "TIMING_ACCURACY": timing_accuracy(m["matched"])["median_abs_frame_error"],
        "boundary": boundary_accuracy(m["matched"], predicted, truth),
        "merge_split": merge_split_accounting(predicted, truth, timing_tolerance_frames),
        "duplicate_detections": len(m["duplicate_detections"]),
        "duplicate_detail": m["duplicate_detections"],
        "false_positive_detail": m["false_positives"],
        "false_negative_detail": m["false_negatives"],
        "ambiguity": {
            "predicted_ambiguous": len(predicted_ambiguous),
            "predicted_ambiguous_share": (None if total_pred == 0
                                          else round(len(predicted_ambiguous) / total_pred, 4)),
            "ground_truth_uncertain": len(uncertain_truths),
            "predictions_landing_on_uncertain_truth": len(on_uncertain),
            "uncertain_exclusion_note":
                "UNCERTAIN ground truth is EXCLUDED from precision and recall. A reviewer who "
                "could not tell has not told us the prediction is wrong, so scoring against it "
                "would penalise the model for unclear footage. The rate is published because a "
                "model whose hits concentrate there has not been evaluated.",
            "forced_decision_count": len([r for r in on_uncertain]),
        },
        "matching": {"rule": m["matching_rule"], "matched": m["matched"]},
    }
