"""
Offline evaluation metrics for doubles_stroke_event/1 (`doubles_stroke_metrics/1`).

Matching is the project's own one-to-one matcher (src/contact_events/evaluation.match, greedy by
smallest frame distance, explicit tolerance). Every number below is SEPARATE; none is a blend:

    hit_detection            precision / recall / F1 of hit events (timing only), the missed
                             rate, and DUPLICATES: unmatched events within tolerance of a hit
                             that another event already matched
    timing                   absolute frame error of matched hits
    hitter_attribution       accuracy over all players, two forms (over attributed hits, and with
                             unknown_hitter counted wrong) plus known-hitter coverage
    stroke_given_hitter      stroke accuracy ONLY where the hitter was attributed correctly
    end_to_end               reference hits with a matched event, the right track AND the right
                             stroke, over all reference hits
    abstention               unknown_hitter rate, and the rate of events with no stroke class
    classification           per-class precision / recall / F1, macro-F1, confusion matrix
                             (an event without a class is ABSTAINED, a miss for recall)

A reference event: {"frame", "track_id" (None = hitter not labelled), "stroke" (None = not
labelled), optional "conditions": ["occlusion", "crossing", "missing_detection", ...]}.
`stratified` recomputes everything per stratum and reports None below `min_support`.
"""
from __future__ import annotations

import statistics
from typing import Any, Callable, Dict, List, Optional, Sequence

VERSION = "doubles_stroke_metrics/1"
ABSTAINED = "ABSTAINED"


def classification_metrics(y_true: Sequence[str], y_pred: Sequence[Optional[str]],
                           labels: Sequence[str]) -> Dict[str, Any]:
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
            key = ABSTAINED if p is None else p
            confusion[t][key] = confusion[t].get(key, 0) + 1
    return {"n": n, "n_scored": len(scored), "coverage": len(scored) / n if n else None,
            "macro_f1": sum(f1s) / len(f1s) if f1s else None,
            "per_class": per_class, "confusion": confusion}


def _ratio(k: int, n: int) -> Optional[float]:
    return round(k / n, 4) if n else None


def event_metrics(predicted: Sequence[Dict[str, Any]], reference: Sequence[Dict[str, Any]],
                  tol_frames: int, labels: Sequence[str]) -> Dict[str, Any]:
    from src.contact_events.evaluation import match
    m = match([int(r["frame"]) for r in reference],
              [int(p["frame_index"]) for p in predicted], tol_frames)
    with_hitter = attributed = hitter_ok = 0
    with_both = stroke_ok_given_hitter = end_to_end_ok = 0
    y_true, y_pred = [], []
    for pair in m["matches"]:
        ref = reference[pair["truth_index"]]
        ev = predicted[pair["predicted_index"]]
        known = ev.get("hitter_attribution_status") == "candidate"
        right_track = known and ref.get("track_id") is not None and \
            ev.get("track_id") == ref["track_id"]
        if ref.get("track_id") is not None:
            with_hitter += 1
            attributed += int(known)
            hitter_ok += int(right_track)
        label = ev.get("stroke_label") if ev.get("classification_status") == "classified" \
            else None
        if ref.get("stroke") is not None:
            y_true.append(ref["stroke"])
            y_pred.append(label)
        if right_track and ref.get("stroke") is not None:
            with_both += 1
            stroke_ok_given_hitter += int(label == ref["stroke"])
            end_to_end_ok += int(label == ref["stroke"])
    n_events = len(predicted)
    errors = [p["abs_error"] for p in m["matches"]]
    matched_pred = {p["predicted_index"] for p in m["matches"]}
    matched_truth = [p["truth_frame"] for p in m["matches"]]
    duplicates = sum(1 for j, ev in enumerate(predicted) if j not in matched_pred and
                     any(abs(int(ev["frame_index"]) - t) <= tol_frames for t in matched_truth))
    return {
        "version": VERSION,
        "hit_detection": {**{k: m[k] for k in ("tolerance_frames", "truth", "predicted", "tp",
                                               "fp", "fn", "precision", "recall", "f1")},
                          "missed_rate": _ratio(m["fn"], m["truth"]),
                          "duplicate_events": duplicates,
                          "duplicate_rate": _ratio(duplicates, n_events)},
        "timing": {"n": len(errors),
                   "abs_median_frames": statistics.median(errors) if errors else None,
                   "abs_mean_frames": round(statistics.mean(errors), 3) if errors else None},
        "hitter_attribution": {
            "matched_reference_hits_with_known_hitter": with_hitter,
            "attributed": attributed, "correct": hitter_ok,
            "accuracy_on_attributed": _ratio(hitter_ok, attributed),
            "accuracy_unknown_counted_wrong": _ratio(hitter_ok, with_hitter),
            "known_hitter_coverage": _ratio(attributed, with_hitter)},
        "stroke_given_hitter": {"n": with_both, "correct": stroke_ok_given_hitter,
                                "accuracy": _ratio(stroke_ok_given_hitter, with_both)},
        "end_to_end": {"reference_hits": len(reference), "correct": end_to_end_ok,
                       "rate": _ratio(end_to_end_ok, len(reference))},
        "abstention": {
            "events": n_events,
            "unknown_hitter_rate": _ratio(sum(1 for e in predicted
                                              if e.get("hitter_attribution_status")
                                              != "candidate"), n_events),
            "no_stroke_class_rate": _ratio(sum(1 for e in predicted
                                               if e.get("classification_status")
                                               != "classified"), n_events)},
        "classification": classification_metrics(y_true, y_pred, labels),
    }


def stratified(predicted: Sequence[Dict[str, Any]], reference: Sequence[Dict[str, Any]],
               tol_frames: int, labels: Sequence[str],
               key: Callable[[Dict[str, Any]], Sequence[str]], min_support: int = 20
               ) -> Dict[str, Any]:
    """The same metrics per stratum of the REFERENCE (e.g. condition, track, side, class).
    Predictions are kept whole so false positives are not hidden; a stratum below
    `min_support` reference events reports its count and no metric."""
    strata: Dict[str, List[int]] = {}
    for i, r in enumerate(reference):
        for s in key(r) or ():
            strata.setdefault(str(s), []).append(i)
    out = {}
    for s, idx in sorted(strata.items()):
        refs = [reference[i] for i in idx]
        if len(refs) < min_support:
            out[s] = {"reference_hits": len(refs), "metrics": None,
                      "why": "BELOW_MIN_SUPPORT_%d" % min_support}
            continue
        mm = event_metrics(predicted, refs, tol_frames, labels)
        out[s] = {"reference_hits": len(refs), "metrics": {
            "hit_recall": mm["hit_detection"]["recall"],
            "hitter_attribution": mm["hitter_attribution"],
            "stroke_given_hitter": mm["stroke_given_hitter"], "end_to_end": mm["end_to_end"]}}
    return out
