"""
STEP 1 + STEP 2 — why the detector misses players, and what confidence would recover.

This runs BEFORE any recovery tuning, because the recovery band has to come from
measurement rather than from a guess. It makes one pass over the video, caching every
raw detection down to a floor well below the operating threshold, then answers two
questions:

STEP 1  For every frame with fewer than the expected players, WHY?
        Categories are assigned by measurable rules, never by guessing. The rule that
        fires first wins, and the ordering is deliberate: structural explanations
        (camera cut, invalid court) are tested before appearance explanations
        (blur, size), because a missing player during a close-up is not a "small
        player" problem even though the measurement would say so.

STEP 2  Of the detections BELOW the high threshold, which ones are real players?
        A weak box is treated as a real player when it lands where a confirmed player
        track already is - that is the only ground truth available without hand
        labelling, and it is honest because the track was established from
        high-confidence evidence on earlier frames. Everything else in the band is
        counted as a non-player candidate. That gives a precision/recall curve over
        the recovery threshold, which is what the band is then set from.

Nothing here modifies the tracker; it observes a normal run.
"""
from __future__ import annotations

import collections
import json
from typing import List

import cv2
import numpy as np

from .association import iou_matrix
from .court_mapper import inside_court

# category constants, in the order the rules are evaluated
CAMERA_CUT = "CAMERA_CUT"
COURT_INVALID = "COURT_INVALID"
LOW_CONFIDENCE = "LOW_CONFIDENCE"
DETECTION_THRESHOLD = "DETECTION_THRESHOLD"
PLAYER_OVERLAP = "PLAYER_OVERLAP"
PARTIAL_OCCLUSION = "PARTIAL_OCCLUSION"
EDGE_OF_FRAME = "EDGE_OF_FRAME"
SMALL_PLAYER = "SMALL_PLAYER"
MOTION_BLUR = "MOTION_BLUR"
BAD_BBOX = "BAD_BBOX"
TRUE_OUT_OF_FRAME = "TRUE_OUT_OF_FRAME"
UNKNOWN = "UNKNOWN"


def blur_score(frame_bgr, bbox):
    """Variance of Laplacian inside the box. Low = blurred."""
    h, w = frame_bgr.shape[:2]
    x1, y1, x2, y2 = [int(round(v)) for v in bbox]
    x1, y1 = max(0, x1), max(0, y1)
    x2, y2 = min(w, x2), min(h, y2)
    if x2 - x1 < 8 or y2 - y1 < 8:
        return None
    g = cv2.cvtColor(frame_bgr[y1:y2, x1:x2], cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(g, cv2.CV_64F).var())


def classify_miss(track, frame, all_dets, court, is_cut, frames_since_cut, cfg,
                  blur_reference):
    """
    Assign ONE category to a confirmed player track that has no high-confidence
    detection this frame. Returns (category, evidence dict).
    """
    rc = cfg["detection_recovery"]
    hi_thr = cfg["tracker"]["high_confidence_threshold"]
    H, W = frame.shape[:2]
    pred = track.bbox
    ev = {}

    # -- structural causes first ------------------------------------------------
    if is_cut or frames_since_cut < cfg["shot_boundary"]["min_shot_frames"]:
        return CAMERA_CUT, {"frames_since_cut": int(frames_since_cut)}

    # -- is there ANY detector evidence near the prediction? --------------------
    near = []
    if all_dets:
        ious = iou_matrix([pred], [d.bbox_xyxy for d in all_dets])[0]
        for j, d in enumerate(all_dets):
            if ious[j] >= rc["min_iou_with_prediction"]:
                near.append((d, float(ious[j])))
    near.sort(key=lambda z: -z[1])
    ev["n_candidates_near_prediction"] = len(near)

    if near:
        best, best_iou = near[0]
        ev["best_candidate_confidence"] = round(float(best.confidence), 4)
        ev["best_candidate_iou"] = round(best_iou, 4)
        ev["best_candidate_bbox"] = [round(float(v), 1) for v in best.bbox_xyxy]
        # evidence exists but sits under the high gate -> a threshold problem
        if best.confidence >= rc["min_candidate_confidence"]:
            return (LOW_CONFIDENCE if best.confidence >= 0.25 else DETECTION_THRESHOLD), ev
        return DETECTION_THRESHOLD, ev

    # -- no candidate at all: explain the absence -------------------------------
    x1, y1, x2, y2 = pred
    cx = (x1 + x2) / 2.0
    bw, bh = max(x2 - x1, 1e-6), max(y2 - y1, 1e-6)
    ev["predicted_bbox"] = [round(float(v), 1) for v in pred]
    ev["predicted_height_px"] = round(float(bh), 1)

    margin = 0.02
    if x1 < W * margin or x2 > W * (1 - margin) or y1 < 0 or y2 > H * (1 - margin / 2):
        return EDGE_OF_FRAME, ev

    if court is not None and not court.valid:
        return COURT_INVALID, ev

    if court is not None and court.valid and track.court_xy is not None:
        if not inside_court(track.court_xy,
                            cfg["player_filter"]["court_margin_m"]):
            ev["court_xy"] = [round(float(v), 2) for v in track.court_xy]
            return TRUE_OUT_OF_FRAME, ev

    # overlap with ANOTHER high-confidence detection -> the player is behind someone
    hi_dets = [d for d in all_dets if d.confidence >= hi_thr]
    if hi_dets:
        ious = iou_matrix([pred], [d.bbox_xyxy for d in hi_dets])[0]
        if len(ious) and ious.max() >= 0.25:
            ev["overlap_iou_with_other_player"] = round(float(ious.max()), 4)
            return PLAYER_OVERLAP, ev
        if len(ious) and ious.max() >= 0.10:
            ev["overlap_iou_with_other_player"] = round(float(ious.max()), 4)
            return PARTIAL_OCCLUSION, ev

    b = blur_score(frame, pred)
    ev["blur_var_laplacian"] = None if b is None else round(b, 2)
    if b is not None and blur_reference and b < 0.45 * blur_reference:
        return MOTION_BLUR, ev

    if bh < 0.06 * H:
        return SMALL_PLAYER, ev

    if bw / bh > 1.6 or bw / bh < 0.15:
        ev["aspect"] = round(float(bw / bh), 3)
        return BAD_BBOX, ev

    return UNKNOWN, ev


def confidence_analysis(records_bands, cfg):
    """
    STEP 2 — precision/recall over the recovery threshold.

    records_bands: list of dicts {confidence, matches_player_track, matches_nonplayer,
                                  iou_with_player_track}
    A candidate "matches a player track" when it overlaps a CONFIRMED player track's
    predicted box; that is the working definition of a real player detection here.
    """
    rc = cfg["detection_recovery"]
    hi = cfg["tracker"]["high_confidence_threshold"]
    cands = [c for c in records_bands if c["confidence"] < hi]
    total_players = sum(1 for c in cands if c["matches_player_track"])

    curve = []
    for thr in np.arange(0.05, hi + 1e-9, 0.05):
        sel = [c for c in cands if c["confidence"] >= thr]
        tp = sum(1 for c in sel if c["matches_player_track"])
        fp = len(sel) - tp
        prec = tp / len(sel) if sel else 1.0
        rec = tp / total_players if total_players else 0.0
        curve.append({"threshold": round(float(thr), 3),
                      "candidates": len(sel),
                      "player_matched": int(tp),
                      "non_player": int(fp),
                      "precision": round(prec, 4),
                      "recall_of_recoverable": round(rec, 4),
                      "f1": round(2 * prec * rec / max(prec + rec, 1e-9), 4)})

    def dist(pred):
        v = [c["confidence"] for c in records_bands if pred(c)]
        if not v:
            return None
        a = np.asarray(v)
        return {"n": len(v), "mean": round(float(a.mean()), 4),
                "p10": round(float(np.percentile(a, 10)), 4),
                "median": round(float(np.median(a)), 4),
                "p90": round(float(np.percentile(a, 90)), 4)}

    return {
        "method": "a sub-threshold detection is treated as a REAL player when it "
                  "overlaps a CONFIRMED player track's predicted box (IoU >= "
                  f"{rc['min_iou_with_prediction']}); all other sub-threshold "
                  "detections are counted as non-player candidates",
        "high_confidence_threshold": hi,
        "distributions": {
            "A_confirmed_player_detections": dist(
                lambda c: c["confidence"] >= hi and c["matches_player_track"]),
            "B_subthreshold_matching_player_track": dist(
                lambda c: c["confidence"] < hi and c["matches_player_track"]),
            "C_non_player_detections": dist(
                lambda c: not c["matches_player_track"]),
        },
        "recoverable_total": int(total_players),
        "precision_recall_curve": curve,
    }
