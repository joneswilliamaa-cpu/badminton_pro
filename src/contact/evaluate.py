"""
Event-level contact evaluation (Phases 9, 10, 11, 12, 16).

WHY THIS FILE AND NOT THE TRAINING METRICS
    `src.contact.train` reports FRAME-level precision and recall: every window is a sample and
    the twelve frames around one contact each count separately. That is the right metric for
    fitting, and the wrong one for the question this project asks. The 27% baseline is an
    EVENT recall - how many of the 45 real contacts produced a detection - so the comparison
    has to be made after temporal NMS has collapsed a run of frames into one event.

MATCHING IS ONE-TO-ONE AND THE TOLERANCE IS DECLARED
    A predicted event matches a ground-truth contact when their frames differ by at most
    `tolerance` frames, greedily by smallest distance, each side claimed at most once. The
    tolerance has no default in the matching function: whether a prediction 6 frames from the
    truth counts as correct is the single most outcome-determining parameter here, and it is
    fixed before the measurement rather than discovered during it.

    `EVENT_TOLERANCE = 5` frames = 167 ms at 30 fps. Justified by measurement, not taste: the
    stroke classifier's own jitter study (`reports/stroke_evaluation_report.md` §5) shows
    +-2 frames costs under 0.02 macro-F1 and +-6 frames costs 0.08. So 5 frames is the band
    inside which a contact is still useful to the downstream consumer, which is what a
    tolerance should mean.

THE THRESHOLD IS SWEPT ON VALIDATION AND FROZEN BEFORE TEST
    `calibrate_event_threshold` runs on validation videos only. `evaluate_partition` then
    applies the frozen value. Sweeping on test would be choosing the operating point after
    seeing the answer.
"""
from __future__ import annotations

import collections
import datetime
import io
import json
import math
import os
import statistics
import sys
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.contact import dataset as CD                                   # noqa: E402
from src.contact import detect as CDET                                  # noqa: E402
from src.contact import features as CF                                  # noqa: E402
from src.contact import labels as CL                                    # noqa: E402
from src.stroke.court_frame import load_court_frame, load_perframe_validity  # noqa: E402

EVALUATOR_VERSION = "contact_event_evaluator/1"

# DECLARED BEFORE ANY MEASUREMENT. See the module docstring for the justification.
EVENT_TOLERANCE = 5
# The frame bands Phase 12 asks to report.
REPORT_BANDS = (1, 2, 3, 5)
# Event-level threshold grid, the same grid Phase 9 declares.
THRESHOLD_GRID = (0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50,
                  0.55, 0.60, 0.65, 0.70, 0.75, 0.80, 0.85, 0.90)
MIN_RECALL = 0.80


class EvaluationError(RuntimeError):
    """An evaluation precondition is violated."""


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


# ==================================================================== matching
def match_events(truth_frames: Sequence[int], predicted_frames: Sequence[int],
                 tolerance: Optional[int]) -> Dict[str, Any]:
    """
    One-to-one greedy matching by smallest frame distance within `tolerance`.

    Greedy by distance rather than by order, so a reordering of either list cannot change the
    result. `tolerance` is mandatory.
    """
    if tolerance is None:
        raise EvaluationError(
            "match_events requires an explicit tolerance. No default exists because the "
            "tolerance decides the result, and it must be fixed before the measurement.")
    tol = abs(int(tolerance))
    pairs: List[Tuple[int, int, int]] = []
    for i, t in enumerate(truth_frames):
        for j, p in enumerate(predicted_frames):
            d = abs(int(p) - int(t))
            if d <= tol:
                pairs.append((d, i, j))
    pairs.sort()
    used_t: Set[int] = set()
    used_p: Set[int] = set()
    matched: List[Dict[str, int]] = []
    for d, i, j in pairs:
        if i in used_t or j in used_p:
            continue
        used_t.add(i)
        used_p.add(j)
        matched.append({"truth_index": i, "predicted_index": j,
                        "truth_frame": int(truth_frames[i]),
                        "predicted_frame": int(predicted_frames[j]),
                        "signed_error": int(predicted_frames[j]) - int(truth_frames[i]),
                        "abs_error": int(d)})
    tp = len(matched)
    fp = len(predicted_frames) - tp
    fn = len(truth_frames) - tp
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
    return {"tolerance_frames": tol, "truth": len(truth_frames),
            "predicted": len(predicted_frames), "tp": tp, "fp": fp, "fn": fn,
            "precision": round(prec, 6), "recall": round(rec, 6), "f1": round(f1, 6),
            "matches": matched,
            "unmatched_truth_indices": sorted(set(range(len(truth_frames))) - used_t),
            "unmatched_predicted_indices": sorted(
                set(range(len(predicted_frames))) - used_p)}


def temporal_error_stats(matched: Sequence[dict], fps: float = 30.0) -> Dict[str, Any]:
    """Mean / median error and the +-1/2/3/5 frame bands Phase 12 asks for."""
    if not matched:
        return {"n": 0, "mean_abs_frames": None, "median_abs_frames": None,
                "mean_signed_frames": None, "mean_abs_ms": None,
                **{f"within_{b}_frames": None for b in REPORT_BANDS}}
    a = [abs(m["abs_error"]) for m in matched]
    s = [m["signed_error"] for m in matched]
    n = len(a)
    out = {
        "n": n,
        "mean_abs_frames": round(sum(a) / n, 4),
        "median_abs_frames": round(statistics.median(a), 4),
        "mean_signed_frames": round(sum(s) / n, 4),
        "median_signed_frames": round(statistics.median(s), 4),
        "max_abs_frames": max(a),
        "mean_abs_ms": round(1000.0 * (sum(a) / n) / fps, 2),
        "median_abs_ms": round(1000.0 * statistics.median(a) / fps, 2),
    }
    for b in REPORT_BANDS:
        out[f"within_{b}_frames"] = round(sum(1 for v in a if v <= b) / n, 6)
    return out


# ==================================================================== per video
def evidence_for(video_id: str) -> Dict[str, Any]:
    """Load one video's court, shuttle, pose and court-validity evidence."""
    court = load_court_frame(video_id)
    shuttle = CL.index_shuttle(video_id, None)
    frames = set()
    for f in shuttle:
        frames.update(range(f - 40, f + 41))
    pose = CL.index_pose(video_id, frames)
    validity = load_perframe_validity(video_id)
    val_keys = sorted(validity)

    def cv(f: int) -> bool:
        if not val_keys:
            return True
        i = int(np.searchsorted(val_keys, f, side="right")) - 1
        return False if i < 0 else bool(validity[val_keys[i]]["valid"])

    return {"court": court, "shuttle": shuttle, "pose": pose,
            "court_valid": {f: cv(f) for f in frames}}


def evaluate_video(detector: CDET.ContactDetector, video_id: str,
                   threshold: Optional[float] = None, fps: float = 30.0,
                   tolerance: int = EVENT_TOLERANCE,
                   frame_range: Optional[Tuple[int, int]] = None,
                   evidence: Optional[Dict[str, Any]] = None,
                   verbose: bool = False) -> Dict[str, Any]:
    """Detect and score one video against its annotated contacts."""
    ev = evidence or evidence_for(video_id)
    contacts = CL.load_contacts(CL.BFMD, video_id)
    if frame_range:
        lo, hi = frame_range
        contacts = [c for c in contacts if lo <= c["contact_frame"] <= hi]
    truth = [c["contact_frame"] for c in contacts]

    det = detector.detect_video(video_id, ev["court"], ev["pose"], ev["shuttle"],
                               ev["court_valid"], fps, frame_range,
                               threshold=threshold, verbose=verbose)
    pred = [e["frame"] for e in det["events"]]
    m = match_events(truth, pred, tolerance)

    # ---- per stroke type recall. The question Phase 12 calls extremely important.
    by_stroke = collections.defaultdict(lambda: {"total": 0, "matched": 0,
                                                 "abs_errors": []})
    matched_truth = {x["truth_index"]: x for x in m["matches"]}
    for i, c in enumerate(contacts):
        lab = c.get("stroke_label") or "<none>"
        by_stroke[lab]["total"] += 1
        if i in matched_truth:
            by_stroke[lab]["matched"] += 1
            by_stroke[lab]["abs_errors"].append(matched_truth[i]["abs_error"])
    per_stroke = {}
    for lab, v in sorted(by_stroke.items()):
        errs = v["abs_errors"]
        per_stroke[lab] = {
            "total": v["total"], "matched": v["matched"],
            "recall": round(v["matched"] / max(1, v["total"]), 6),
            "mean_abs_error_frames": (round(sum(errs) / len(errs), 3) if errs else None)}

    # ---- player association accuracy, measured only where a match exists
    #
    # THE TWO PASSES ARE SCORED SEPARATELY AND BOTH ARE REPORTED
    #   `geometric_*` is the per-contact nearest-wrist-in-pixels cue on its own, gated by the
    #     margin test. Scoring it alone is the only way to see what the sequence prior added,
    #     and it is the number that must not be quietly replaced by the better one.
    #   `side_*` is what the detector actually EMITS - the alternating chain when
    #     `use_alternation` is on, otherwise identical to the geometric pass.
    # Coverage differs between them on purpose: the geometric pass abstains when the margin is
    # too small, the chain does not, so `*_evaluated` is reported next to each accuracy and no
    # comparison has to assume equal denominators.
    assoc = {"evaluated": 0, "correct": 0, "ambiguous": 0, "no_evidence": 0,
             "side_correct": 0, "side_evaluated": 0,
             "geometric_side_correct": 0, "geometric_side_evaluated": 0,
             "method": None}
    for x in m["matches"]:
        e = det["events"][x["predicted_index"]]
        c = contacts[x["truth_index"]]
        a = e.get("association") or {}
        st = a.get("status")
        truth_side = c.get("side")
        assoc["method"] = e.get("association_method")

        # ---- pass 1: geometric only, under its own abstention rule
        if st == CDET.A_ASSOCIATED:
            assoc["evaluated"] += 1
            # The pose rows carry no player_id, so identity is checked through SIDE, which the
            # contact annotation does carry on every row. Reported as what it is.
            if e.get("side_geometric") and truth_side:
                assoc["geometric_side_evaluated"] += 1
                if e["side_geometric"] == truth_side:
                    assoc["geometric_side_correct"] += 1
                    assoc["correct"] += 1
        elif st == CDET.A_AMBIGUOUS_MARGIN:
            assoc["ambiguous"] += 1
        else:
            assoc["no_evidence"] += 1

        # ---- pass 2: what the detector emits
        if e.get("side") and truth_side:
            assoc["side_evaluated"] += 1
            if e["side"] == truth_side:
                assoc["side_correct"] += 1
    assoc["side_accuracy"] = (round(assoc["side_correct"] / assoc["side_evaluated"], 6)
                              if assoc["side_evaluated"] else None)
    assoc["geometric_side_accuracy"] = (
        round(assoc["geometric_side_correct"] / assoc["geometric_side_evaluated"], 6)
        if assoc["geometric_side_evaluated"] else None)
    _as = det.get("association") or {}
    assoc["chain_count"] = _as.get("chain_count")
    assoc["emission_fitted"] = _as.get("emission_fitted")
    assoc["feature_missing_rate"] = _as.get("feature_missing_rate")

    return {
        "video_id": video_id,
        "threshold": det["threshold"],
        "annotated_contacts": len(truth),
        "predicted_events": len(pred),
        "tp": m["tp"], "fp": m["fp"], "fn": m["fn"],
        "precision": m["precision"], "recall": m["recall"], "f1": m["f1"],
        "tolerance_frames": m["tolerance_frames"],
        "temporal_error": temporal_error_stats(m["matches"], fps),
        "per_stroke": per_stroke,
        "player_association": assoc,
        "frames_scored": det["frames_scored"],
        "frames_not_scored": det["frames_not_scored"],
        "candidate_frames": det["candidate_frames"],
        "above_threshold_frames": det["above_threshold_frames"],
        "association_outcomes": det["association_outcomes"],
        "_detection": det,
        "_contacts": contacts,
        "_match": {k: v for k, v in m.items() if k != "matches"},
    }


def aggregate(per_video: Sequence[dict], fps: float = 30.0) -> Dict[str, Any]:
    """Pool per-video results, reporting the spread. Videos are the independent unit."""
    if not per_video:
        return {"videos": 0}
    tp = sum(v["tp"] for v in per_video)
    fp = sum(v["fp"] for v in per_video)
    fn = sum(v["fn"] for v in per_video)
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
    per_stroke = collections.defaultdict(lambda: {"total": 0, "matched": 0})
    for v in per_video:
        for lab, s in v["per_stroke"].items():
            per_stroke[lab]["total"] += s["total"]
            per_stroke[lab]["matched"] += s["matched"]
    strokes = {lab: {"total": s["total"], "matched": s["matched"],
                     "recall": round(s["matched"] / max(1, s["total"]), 6)}
               for lab, s in sorted(per_stroke.items())}
    bands: Dict[str, Optional[float]] = {}
    for b in REPORT_BANDS:
        vals = [v["temporal_error"][f"within_{b}_frames"] for v in per_video
                if v["temporal_error"][f"within_{b}_frames"] is not None]
        n = [v["temporal_error"]["n"] for v in per_video
             if v["temporal_error"][f"within_{b}_frames"] is not None]
        bands[f"within_{b}_frames"] = (
            round(sum(x * k for x, k in zip(vals, n)) / max(1, sum(n)), 6)
            if vals else None)
    maes = [v["temporal_error"]["mean_abs_frames"] for v in per_video
            if v["temporal_error"]["mean_abs_frames"] is not None]
    ns = [v["temporal_error"]["n"] for v in per_video
          if v["temporal_error"]["mean_abs_frames"] is not None]
    sa = [(v["player_association"]["side_correct"],
           v["player_association"]["side_evaluated"]) for v in per_video]
    sc, se = sum(x[0] for x in sa), sum(x[1] for x in sa)
    ga = [(v["player_association"].get("geometric_side_correct", 0),
           v["player_association"].get("geometric_side_evaluated", 0)) for v in per_video]
    gc, ge = sum(x[0] for x in ga), sum(x[1] for x in ga)
    methods = sorted({v["player_association"].get("method") for v in per_video
                      if v["player_association"].get("method")})
    return {
        "videos": len(per_video),
        "annotated_contacts": sum(v["annotated_contacts"] for v in per_video),
        "predicted_events": sum(v["predicted_events"] for v in per_video),
        "tp": tp, "fp": fp, "fn": fn,
        "precision": round(prec, 6), "recall": round(rec, 6), "f1": round(f1, 6),
        "recall_per_video": {
            "mean": round(sum(v["recall"] for v in per_video) / len(per_video), 6),
            "min": round(min(v["recall"] for v in per_video), 6),
            "max": round(max(v["recall"] for v in per_video), 6),
            "std": round(statistics.pstdev([v["recall"] for v in per_video]), 6)
            if len(per_video) > 1 else 0.0},
        "precision_per_video": {
            "mean": round(sum(v["precision"] for v in per_video) / len(per_video), 6),
            "min": round(min(v["precision"] for v in per_video), 6),
            "max": round(max(v["precision"] for v in per_video), 6)},
        "temporal_error": {
            "mean_abs_frames": (round(sum(m * k for m, k in zip(maes, ns))
                                      / max(1, sum(ns)), 4) if maes else None),
            "mean_abs_ms": (round(1000.0 * sum(m * k for m, k in zip(maes, ns))
                                  / max(1, sum(ns)) / fps, 2) if maes else None),
            **bands},
        "per_stroke": strokes,
        "player_association": {
            "method": methods[0] if len(methods) == 1 else methods,
            "side_evaluated": se, "side_correct": sc,
            "side_accuracy": round(sc / se, 6) if se else None,
            # The per-contact cue on its own, so the gain from the sequence prior is visible
            # rather than folded into one number.
            "geometric_side_evaluated": ge, "geometric_side_correct": gc,
            "geometric_side_accuracy": round(gc / ge, 6) if ge else None,
            "geometric_note": ("nearest wrist to the shuttle in IMAGE PIXELS, abstaining when "
                               "the two wrists are within the declared margin"),
            "note": ("pose rows carry no player_id, so identity is validated through the "
                     "court SIDE the contact annotation states on every row")},
        "unit_of_independence": "video",
    }


# ==================================================================== calibration
def calibrate_event_threshold(detector: CDET.ContactDetector,
                              videos: Sequence[str], fps: float = 30.0,
                              tolerance: int = EVENT_TOLERANCE,
                              grid: Sequence[float] = THRESHOLD_GRID,
                              min_recall: float = MIN_RECALL,
                              verbose: bool = True) -> Dict[str, Any]:
    """
    Sweep the EVENT-level threshold on validation videos only (Phase 9).

    The evidence and the per-frame scores are computed once per video and reused across the
    grid, so the sweep costs one pass rather than seventeen.
    """
    cached: List[Tuple[str, Dict[str, Any], List[int], np.ndarray, List[dict]]] = []
    for v in videos:
        if verbose:
            print(f"  scoring {v[:52]} for the sweep ...", file=sys.stderr, flush=True)
        ev = evidence_for(v)
        cands = detector.candidate_frames(ev["shuttle"], ev["pose"])
        frames, probs, _c = detector.score_frames(
            cands, ev["court"], ev["pose"], ev["shuttle"], ev["court_valid"], fps)
        cached.append((v, ev, frames, probs, CL.load_contacts(CL.BFMD, v)))

    rows = []
    for thr in grid:
        tp = fp = fn = 0
        errs: List[int] = []
        for v, ev, frames, probs, contacts in cached:
            events = CDET.temporal_nms(frames, probs, thr, detector.nms_window)
            m = match_events([c["contact_frame"] for c in contacts],
                             [e["frame"] for e in events], tolerance)
            tp += m["tp"]
            fp += m["fp"]
            fn += m["fn"]
            errs.extend(abs(x["abs_error"]) for x in m["matches"])
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
        rows.append({"threshold": round(float(thr), 4), "tp": tp, "fp": fp, "fn": fn,
                     "precision": round(prec, 6), "recall": round(rec, 6),
                     "f1": round(f1, 6),
                     "mean_abs_error_frames": (round(sum(errs) / len(errs), 3)
                                               if errs else None)})
        if verbose:
            print(f"    thr={thr:.2f} P={prec:.4f} R={rec:.4f} F1={f1:.4f}",
                  file=sys.stderr, flush=True)

    eligible = [r for r in rows if r["recall"] >= float(min_recall)]
    if eligible:
        best = max(eligible, key=lambda r: (r["f1"], r["recall"]))
        rule = f"best F1 among thresholds with event recall >= {min_recall}"
    else:
        best = max(rows, key=lambda r: (r["recall"], r["f1"]))
        rule = f"no threshold reached event recall {min_recall}; fell back to best recall"
    return {"grid": list(grid), "rows": rows, "selected": best,
            "selection_rule": rule, "min_recall_constraint": float(min_recall),
            "videos": list(videos), "level": "event", "selected_on": "validation",
            "tolerance_frames": int(tolerance)}


def evaluate_partition(detector: CDET.ContactDetector, partition: str,
                       threshold: Optional[float] = None, fps: float = 30.0,
                       tolerance: int = EVENT_TOLERANCE,
                       verbose: bool = True) -> Dict[str, Any]:
    """Evaluate every BFMD video in one declared partition."""
    videos = CD.videos_for(partition)
    per_video = []
    for v in videos:
        if verbose:
            print(f"  [{partition:17s}] {v[:48]}", file=sys.stderr, flush=True)
        r = evaluate_video(detector, v, threshold, fps, tolerance)
        for k in ("_detection", "_contacts"):
            r.pop(k, None)
        per_video.append(r)
        if verbose:
            print(f"      gt={r['annotated_contacts']:4d} pred={r['predicted_events']:4d} "
                  f"P={r['precision']:.4f} R={r['recall']:.4f} F1={r['f1']:.4f} "
                  f"err={r['temporal_error']['mean_abs_frames']}",
                  file=sys.stderr, flush=True)
    return {"partition": partition, "videos": len(per_video),
            "per_video": per_video, "aggregate": aggregate(per_video, fps)}
