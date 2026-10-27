"""
Two external sources, read as SCHEMAS (`external_sources/1`). Neither ships data or a usable model
here; both are gated.

1. Badminton hit detection - github.com/kwyoke/Badminton-hit-detection @ 7dad97e (no licence)
   A 14-frame GRU over two players' pose (near / far) + shuttle, classes
   `class_vocab = ['nohit', 'hit_near', 'hit_far']` (domain_rnn.ipynb). Its postprocessing keeps
   frames whose top probability exceeds 0.95 and merges hits closer than fps / 2.
   NEAR / FAR IS THE HITTER'S SIDE, NOT A PERSON. In doubles the authors feed each rally twice
   (player ids 1+3 and 2+4) with the SAME side labels (organise_input_features.ipynb), so even
   their doubles output names a court half. Here a prediction becomes a contact ANCHOR carrying
   that half as a hint (`hit_near` -> `bottom`, `hit_far` -> `top`, the camera-near half being
   the bottom of the frame); the hitter is then decided by the project's own attribution rule,
   or left unknown. A hint never becomes A / B / C / D.
   No prediction exists in this project: the model needs TensorFlow (not installed), its
   checkpoint has no checksum or licence, and running it is not authorised.

2. Drone_BD_ControlArea - github.com/Ning-D/Drone_BD_ControlArea @ 14a6a74 (no licence)
   Per-frame CSVs (Google Drive, NOT in the repository, not fetched) with four player boxes and
   a shuttle point, top-view drone video, 30 fps. Columns (from its plot.py): `frame` (0-based,
   counted from each RALLY CLIP's first frame, not the match's), `p{1..4}x_output0`,
   `p{1..4}y_output0` (top-left),
   `p{1..4}x_output2`, `p{1..4}y_output2` (bottom-right) in pixels, `shuttle_x`, `shuttle_y`
   (labelled only on hit / drop samples). p1..p4 are COLUMN POSITIONS: the repository never
   states they are stable identities, so they are dataset slots, never tracker ids or people.

USE GATES: only schema handling and synthetic tests are allowed. Fetching or evaluating either
dataset, loading either checkpoint, training and production are refused with the reasons.
"""
from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Optional, Sequence

VERSION = "external_sources/1"
HIT_DETECTION = {
    "repository": "https://github.com/kwyoke/Badminton-hit-detection",
    "commit": "7dad97e2da86332158319451ec5c2ab1a1f4a289",
    "licence": "NONE_DECLARED (no LICENSE file)",
    "classes": ("nohit", "hit_near", "hit_far"),
    "window_frames": 14, "source_conf_thresh": 0.95,
    "source_min_frames_apart": "fps / 2",
    # domain_rnn.ipynb NUM_RELAX: a window is a hit when a hit lies anywhere in its LAST 6
    # frames, so the frame a prediction names is uncertain by up to 6 frames
    "label_relax_frames": 6,
    # process_pred_probs.ipynb OFFSET: prediction index i is video frame i + 13
    "prediction_index_to_frame_offset": 13,
    "checkpoint": "mm_weights/shuttlepose/150.* (TensorFlow; data sha256 51b8c28d...), no checksum "
                  "published, not loaded",
}
DRONE_BD = {
    "repository": "https://github.com/Ning-D/Drone_BD_ControlArea",
    "commit": "14a6a74969f54adb57e013faa4fb24298794e985",
    "licence": "NONE_DECLARED (no LICENSE file)",
    "data": "Google Drive (study videos + per-frame CSVs, processed maps, weights); not in the "
            "repository; README: 'will be fully released soon'",
}
SIDE_HINT = {"hit_near": "bottom", "hit_far": "top"}
ALLOWED_USES = ("schema", "synthetic_test")
BLOCKED_USES = ("fetch", "evaluate", "load_checkpoint", "train", "production")


class UsageBlocked(PermissionError):
    pass


def require_use(source: str, use: str) -> None:
    if source not in ("hit_detection", "drone_bd"):
        raise UsageBlocked("unknown source %r" % source)
    if use in ALLOWED_USES:
        return
    if use not in BLOCKED_USES:
        raise UsageBlocked("unknown use %r" % use)
    reasons = ["NO_LICENCE_DECLARED"]
    if source == "hit_detection":
        reasons += ["CHECKPOINT_UNVERIFIED_NO_CHECKSUM", "TENSORFLOW_NOT_INSTALLED",
                    "TRAINING_DATA_INCLUDES_BROADCAST_FOOTAGE"]
    else:
        reasons += ["DATA_NOT_HELD_LOCALLY", "PARTICIPANT_CONSENT_UNDOCUMENTED",
                    "DATASET_NOT_FULLY_RELEASED"]
    if use == "production":
        reasons.append("PRODUCTION_REQUIRES_SEPARATE_OWNER_APPROVAL")
    raise UsageBlocked("%s use %r is blocked: %s" % (source, use, ", ".join(reasons)))


# ------------------------------------------------------------------ hit-detection predictions
def parse_hit_predictions(rows: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """Rows in the source's prediction form: {frame, label in class_vocab} and optionally
    {score} (the source's top probability). Malformed rows are REJECTED and counted, never
    repaired. `nohit` rows are dropped (they are not events)."""
    hits, rejected, nohit = [], [], 0
    last = None
    for i, r in enumerate(rows or []):
        if not isinstance(r, dict):
            rejected.append({"row": i, "reason": "NOT_AN_OBJECT"})
            continue
        f, lab = r.get("frame"), r.get("label")
        if not isinstance(f, int) or isinstance(f, bool) or f < 0:
            rejected.append({"row": i, "reason": "FRAME_NOT_A_NON_NEGATIVE_INTEGER"})
            continue
        if lab not in HIT_DETECTION["classes"]:
            rejected.append({"row": i, "reason": "LABEL_NOT_IN_SOURCE_VOCAB:%s" % lab})
            continue
        s = r.get("score")
        if s is not None and (not isinstance(s, (int, float)) or isinstance(s, bool)
                              or not math.isfinite(s) or not 0 <= s <= 1):
            rejected.append({"row": i, "reason": "SCORE_NOT_A_PROBABILITY"})
            continue
        if last is not None and f < last:
            rejected.append({"row": i, "reason": "FRAMES_OUT_OF_ORDER"})
            continue
        last = f
        if lab == "nohit":
            nohit += 1
            continue
        hits.append({"frame": f, "label": lab, "score": s})
    return {"hits": hits, "nohit_rows": nohit, "rejected": rejected}


def to_contacts(parsed: Dict[str, Any], fps: float, frame_offset: int = 0,
                source_ref: str = "kwyoke_hit_detection") -> List[Dict[str, Any]]:
    """Hit predictions -> contact anchors in contact_adapter's normalised form, which the doubles
    pipeline accepts. `frame_offset` maps the source's frame numbering onto the project video's
    (declared by the caller; 0 when the same video is decoded from its first frame). Duplicate
    and near-duplicate suppression is the pipeline's existing policy, applied downstream.
    The source's own frame and its timing uncertainty travel with every anchor: the frame is
    kept as given (`source_frame`) and is NOT claimed to be within the project's tolerance."""
    out = []
    u = HIT_DETECTION["label_relax_frames"]
    for n, h in enumerate(parsed["hits"]):
        f = h["frame"] + int(frame_offset)
        out.append({"event_id": "%s_%d" % (source_ref, n), "frame_index": f,
                    "status": "CONTACT_CANDIDATE", "side": SIDE_HINT[h["label"]],
                    "time": {"t": f / float(fps), "source": "FRAME_OVER_FPS",
                             "reliability": "UNVERIFIED"},
                    "source_prediction": {"source": source_ref, "label": h["label"],
                                          "score": h["score"],
                                          "score_kind": "SOURCE_SOFTMAX_UNCALIBRATED",
                                          "source_frame": h["frame"],
                                          "timing_uncertainty_frames": u,
                                          "timing_uncertainty_window": [f - u, f],
                                          "timing_uncertainty_basis":
                                              "SOURCE_LABEL_RULE_HIT_IN_LAST_%d_FRAMES" % u,
                                          "within_project_tolerance": "NOT_VALIDATED"}})
    return out


# ------------------------------------------------------------------ Drone_BD per-frame rows
def _num(v) -> Optional[float]:
    """A finite number, or a CSV string holding one (csv.DictReader yields strings). Booleans,
    blanks and NaN are not numbers."""
    if isinstance(v, bool):
        return None
    try:
        x = float(v)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def parse_drone_bd_rows(rows: Iterable[Dict[str, Any]], width: int, height: int,
                        fps: Optional[float] = None, frame_offset: int = 0) -> Dict[str, Any]:
    """Per-frame Drone_BD rows -> frames with up to four DATASET SLOTS (P1..P4) in pixels.
    A box with a missing or non-finite corner, zero / negative size or outside the frame is
    rejected and counted; it is never clipped or repaired. `frame_offset` (declared, never
    estimated) maps a sample's 0-based `frame` onto the video's frame index; with `fps` each
    frame also gets timestamp_seconds = frame_index / fps."""
    for k, v in (("width", width), ("height", height)):
        if not isinstance(v, int) or isinstance(v, bool) or v <= 0:
            raise ValueError("%s must be a positive integer (the video's, declared)" % k)
    if not isinstance(frame_offset, int) or isinstance(frame_offset, bool):
        raise ValueError("frame_offset must be an integer")
    if fps is not None and (_num(fps) is None or fps <= 0):
        raise ValueError("fps must be a positive number when given")
    frames, problems = [], {}

    def bump(k):
        problems[k] = problems.get(k, 0) + 1
    seen = set()
    for r in rows or []:
        f = _num(r.get("frame")) if isinstance(r, dict) else None
        f = int(f) if f is not None and f.is_integer() else None
        if f is None or f < 0:
            bump("FRAME_INVALID")
            continue
        if f in seen:
            bump("DUPLICATE_FRAME")
            continue
        seen.add(f)
        players = []
        for k in range(1, 5):
            c = [_num(r.get("p%dx_output0" % k)), _num(r.get("p%dy_output0" % k)),
                 _num(r.get("p%dx_output2" % k)), _num(r.get("p%dy_output2" % k))]
            if any(v is None for v in c):
                bump("BOX_MISSING")
                continue
            x1, y1, x2, y2 = c
            if x2 <= x1 or y2 <= y1:
                bump("BOX_NOT_POSITIVE")
                continue
            if x1 < 0 or y1 < 0 or x2 > width or y2 > height:
                bump("BOX_OUTSIDE_FRAME")
                continue
            players.append({"dataset_slot": "P%d" % k, "bbox": [x1, y1, x2, y2],
                            "provenance": "annotated", "track_id": None})
        sx, sy = _num(r.get("shuttle_x")), _num(r.get("shuttle_y"))
        shuttle = [sx, sy] if sx is not None and sy is not None else None
        fi = f + int(frame_offset)
        frames.append({"frame_index": fi, "source_frame": f,
                       "timestamp_seconds": round(fi / float(fps), 6) if fps else None,
                       "players": players, "four_boxes": len(players) == 4,
                       "shuttle_px": shuttle, "shuttle_labelled": shuttle is not None})
    frames.sort(key=lambda x: x["frame_index"])
    return {"frames": frames, "problems": problems, "frame_offset": int(frame_offset),
            # `source_frame` is CLIP-local. The offset is the caller's declaration; nothing in
            # this module can verify it, so the result never says it is a match frame.
            "frame_scope": "CLIP", "frame_offset_verified": False,
            "slot_semantics": "column positions p1..p4; identity stability NOT stated by the "
                              "source"}


# ------------------------------------------------------------------ perception metrics
def _iou(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / u if u > 0 else 0.0


def box_metrics(gt_frames: Sequence[Dict[str, Any]], records_by_frame: Dict[int, dict],
                iou_thresh: float = 0.5, include_predicted: bool = False) -> Dict[str, Any]:
    """Player-box precision / recall / mean IoU and four-player count accuracy against annotated
    frames. Runtime `predicted` boxes are excluded unless asked for, and counted apart.
    ID switches are NOT computed: they need verified ground-truth identities."""
    tp = fp = fn = 0
    ious, count_ok, frames, predicted_seen = [], 0, 0, 0
    for g in gt_frames:
        rec = records_by_frame.get(g["frame_index"])
        if rec is None:
            continue
        frames += 1
        preds = []
        for p in rec.get("players") or []:
            if p.get("provenance") == "predicted":
                predicted_seen += 1
                if not include_predicted:
                    continue
            if isinstance(p.get("bbox"), (list, tuple)) and len(p["bbox"]) == 4:
                preds.append(list(map(float, p["bbox"])))
        gts = [x["bbox"] for x in g["players"]]
        pairs = sorted(((_iou(a, b), i, j) for i, a in enumerate(gts)
                        for j, b in enumerate(preds)), reverse=True)
        used_g, used_p = set(), set()
        for v, i, j in pairs:
            if v < iou_thresh or i in used_g or j in used_p:
                continue
            used_g.add(i)
            used_p.add(j)
            ious.append(v)
        tp += len(used_g)
        fn += len(gts) - len(used_g)
        fp += len(preds) - len(used_p)
        count_ok += int(len(preds) == len(gts) == 4)
    return {"frames_evaluated": frames, "tp": tp, "fp": fp, "fn": fn,
            "precision": round(tp / (tp + fp), 4) if tp + fp else None,
            "recall": round(tp / (tp + fn), 4) if tp + fn else None,
            "mean_iou": round(sum(ious) / len(ious), 4) if ious else None,
            "four_player_count_accuracy": round(count_ok / frames, 4) if frames else None,
            "runtime_predicted_boxes_seen": predicted_seen,
            "predicted_boxes_included": include_predicted,
            "id_switches": "NOT_MEASURED: no verified ground-truth identities"}


def hit_event_metrics(pred_frames: Sequence[int], gt_frames: Sequence[int], fps: float,
                      pred_sides: Optional[Sequence[str]] = None,
                      gt_sides: Optional[Sequence[Optional[str]]] = None) -> Dict[str, Any]:
    """Hit-event precision / recall / F1 with the project's matcher at its declared tolerance,
    timing error, missed and duplicate counts, and near / far accuracy ONLY on matched events
    whose ground truth carries a side."""
    from src.contact_events.evaluation import match, tolerance_frames
    tol = tolerance_frames(fps)
    m = match(list(gt_frames), list(pred_frames), tol)
    matched_pred = {p["predicted_index"] for p in m["matches"]}
    matched_truth = [p["truth_frame"] for p in m["matches"]]
    dups = sum(1 for j, f in enumerate(pred_frames) if j not in matched_pred and
               any(abs(f - t) <= tol for t in matched_truth))
    side = None
    if pred_sides is not None and gt_sides is not None:
        pairs = [(pred_sides[p["predicted_index"]], gt_sides[p["truth_index"]])
                 for p in m["matches"] if gt_sides[p["truth_index"]] is not None]
        side = {"n": len(pairs), "correct": sum(1 for a, b in pairs if a == b),
                "accuracy": round(sum(1 for a, b in pairs if a == b) / len(pairs), 4)
                if pairs else None}
    errs = [p["abs_error"] for p in m["matches"]]
    return {"tolerance_frames": tol, "tp": m["tp"], "fp": m["fp"], "fn": m["fn"],
            "precision": m["precision"], "recall": m["recall"], "f1": m["f1"],
            "missed": m["fn"], "duplicates": dups,
            "timing_abs_mean_frames": round(sum(errs) / len(errs), 3) if errs else None,
            "timing_abs_mean_ms": round(sum(errs) / len(errs) * 1000 / fps, 1) if errs else None,
            "side_accuracy": side if side is not None else "NOT_MEASURED: no side ground truth"}
