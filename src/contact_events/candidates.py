"""
`contact_candidate_event/1`: the existing learned contact detector, wrapped in an evidence
record that can abstain.

WHAT THIS LAYER ADDS, AND WHAT IT DOES NOT
    It adds no model and changes no score. The events at or above the detector's calibrated
    event threshold are exactly the events `src.contact.detect.ContactDetector.detect_video`
    emits in production (same checkpoint, same threshold, same NMS, same association pass).
    On top of each one it records:

      evidence references   the shuttle frames (with detector provenance), the racket boxes,
                            the pose rows and the court state the decision rests on
      missing evidence      named, never imputed
      a status              CANDIDATE_CONFIRMED  the detector fired AND the evidence the
                                                 detector's features need is present
                            CANDIDATE_UNRESOLVED the detector fired but that evidence is not
                                                 sufficient - an abstention, with reasons
                            CANDIDATE_REJECTED   a sub-threshold peak, kept for review

    "CONFIRMED" is the detector's decision passing its own evidence check. It is NOT a
    validated contact: `validated` is false on every record, and only the frozen-evaluation
    promotion path (CONTACT_DOWNSTREAM_CONTRACT.md) could ever produce CONTACT_VALIDATED.

WHY THE EVIDENCE RULES ARE WHAT THEY ARE (declared before any evaluation, never tuned)
    The detector's features are a 31-frame window of both players' pose plus the shuttle, in
    court-referenced coordinates (src/contact/features.py). So the rules ask whether that
    window is real:
      NO_COURT_FIT_IN_CAMERA_SHOT
                              the features are projected through ONE static court (the
                              dashboard's `court_frame_for`); the per-frame `court.valid` flag
                              enters the model only as a context feature. So the question is
                              whether the static court applies to this camera view: if no
                              frame of the peak's camera shot ever fitted a court, the view is
                              not the one the court was solved for (a close-up, a replay
                              angle) and every court feature is relocated.
                              REVISED BEFORE THE PROTOCOL WAS FROZEN: the first version tested
                              per-frame `court.valid` at the peak, which the parity check on
                              stored uploads (not evaluation data) showed abstains on fixed-
                              camera footage whose static court is fine - the flag is true on
                              3-57 of 300 frames there. Recorded in the evaluation report.
      CAMERA_CUT_IN_WINDOW    a window spanning two camera shots stitches two scenes together
      WINDOW_TRUNCATED        part of the window has no perception record at all
      SPARSE_SHUTTLE_EVIDENCE fewer than `min_shuttle_detections` real (DETECTOR-provenance)
                              shuttle observations around the peak; the contact signal is a
                              trajectory discontinuity and needs points to be one
      NO_POSE_EVIDENCE        no player with a visible wrist at the peak

RACKET-SHUTTLE PROXIMITY IS REPORTED, NEVER DECISIVE
    A shuttle false positive on a racket head scores a gap of exactly 0, identical to a real
    strike (shuttle-association memory, SHOT_FEATURE reports), and rackets are missed at
    contact often. Racket evidence is therefore recorded for review and can neither confirm
    nor reject a candidate. The detector itself uses no racket feature.

IDENTITY
    The candidate player is a LOCAL track reference (`local_track_id` of the pose row the
    association chose) plus the court side. No persistent identity is created or looked up.
"""
from __future__ import annotations

import hashlib
import json
import math
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

CANDIDATE_SCHEMA = "contact_candidate_event/1"
LAYER_VERSION = "contact_candidate_layer/1"

CONFIRMED = "CANDIDATE_CONFIRMED"
UNRESOLVED = "CANDIDATE_UNRESOLVED"
REJECTED = "CANDIDATE_REJECTED"
STATUSES = (CONFIRMED, UNRESOLVED, REJECTED)

R_BELOW = "BELOW_DETECTOR_THRESHOLD"
R_COURT = "NO_COURT_FIT_IN_CAMERA_SHOT"
R_CUT = "CAMERA_CUT_IN_WINDOW"
R_TRUNC = "WINDOW_TRUNCATED"
R_SHUTTLE = "SPARSE_SHUTTLE_EVIDENCE"
R_POSE = "NO_POSE_EVIDENCE"
ABSTENTION_REASONS = (R_COURT, R_CUT, R_TRUNC, R_SHUTTLE, R_POSE)

WRISTS = (9, 10)                       # COCO left/right wrist

# Declared 2026-10-10 before any evaluation run; every duration in SECONDS, converted by the
# source fps, so 25 and 30 fps footage get the same physical rule.
DEFAULT_CONFIG: Dict[str, Any] = {
    "layer_version": LAYER_VERSION,
    "candidate_floor_ratio": 0.5,       # sub-threshold peaks >= 0.5 x threshold are REJECTED
    "evidence_half_window_s": 8 / 30.0,  # shuttle evidence counted within +-0.267 s
    "min_shuttle_detections": 4,        # of the ~17 frames in that window
    "pose_reach_s": 2 / 30.0,           # a wrist within +-2 frames (at 30 fps) of the peak
    "min_wrist_visibility": 0.3,        # the threshold the project's pose code already uses
    "min_window_coverage": 0.9,         # share of the detector window with a perception record
    "require_court_valid": True,
    "abstain_on_camera_cut": True,
    "racket_reach_s": 1 / 30.0,         # racket boxes reported within +-1 frame (report only)
}


class CandidateError(ValueError):
    pass


def config_sha256(cfg: Dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest()


def frames_for_seconds(seconds: float, fps: float) -> int:
    if not (isinstance(fps, (int, float)) and fps > 0):
        raise CandidateError(f"invalid fps {fps!r}")
    return max(0, int(math.floor(float(seconds) * float(fps) + 1e-9)))


def timestamp_ms(frame: int, fps: float) -> float:
    if not (isinstance(fps, (int, float)) and fps > 0):
        raise CandidateError(f"invalid fps {fps!r}")
    return round(int(frame) * 1000.0 / float(fps), 3)


# ---------------------------------------------------------------- per-frame facts
def index_records(records: Sequence[dict]) -> Dict[int, dict]:
    out = {}
    for r in records:
        if isinstance(r, dict) and isinstance(r.get("frame_index"), int):
            out[r["frame_index"]] = r
    return out


def _shuttle_obs(rec: Optional[dict]) -> Optional[dict]:
    s = (rec or {}).get("shuttle")
    if isinstance(s, dict) and isinstance(s.get("bbox"), (list, tuple)) and len(s["bbox"]) == 4:
        return s
    return None


def _cut(rec: Optional[dict]) -> bool:
    sh = (rec or {}).get("shot") or {}
    return bool(sh.get("is_boundary")) or bool(sh.get("is_dissolve"))


def shot_id(rec: Optional[dict]) -> Any:
    return ((rec or {}).get("shot") or {}).get("shot_id")


def court_fit_by_shot(by_frame: Dict[int, dict]) -> Dict[Any, bool]:
    """Camera shot id -> whether any frame of that shot published a valid court fit."""
    out: Dict[Any, bool] = {}
    for rec in by_frame.values():
        sid = shot_id(rec)
        out[sid] = out.get(sid, False) or bool((rec.get("court") or {}).get("valid"))
    return out


def _wrist_visible(row: dict, min_vis: float) -> bool:
    vis = row.get("visibility") or []
    kps = row.get("keypoints_pixels") or []
    return any(i < len(vis) and i < len(kps) and float(vis[i] or 0.0) >= min_vis
               for i in WRISTS)


def assess(peak: int, by_frame: Dict[int, dict], poses: Dict[int, Sequence[dict]],
           court_valid: Dict[int, bool], fps: float, half: int,
           cfg: Dict[str, Any],
           shot_court: Optional[Dict[Any, bool]] = None) -> Dict[str, Any]:
    """Evidence around one peak, and the reasons (if any) the window is not usable."""
    if shot_court is None:
        shot_court = court_fit_by_shot(by_frame)
    ev = frames_for_seconds(cfg["evidence_half_window_s"], fps)
    reach = frames_for_seconds(cfg["pose_reach_s"], fps)
    rr = frames_for_seconds(cfg["racket_reach_s"], fps)
    win = range(peak - half, peak + half + 1)
    present = sum(1 for f in win if f in by_frame)
    coverage = present / float(len(win))
    shuttle_frames, provenance = [], {}
    for f in range(peak - ev, peak + ev + 1):
        s = _shuttle_obs(by_frame.get(f))
        if s is not None:
            provenance[f] = s.get("provenance")
            if s.get("provenance") in (None, "DETECTOR"):
                shuttle_frames.append(f)
    cut_frames = [f for f in win if _cut(by_frame.get(f))]
    wrist_frames = [f for f in range(peak - reach, peak + reach + 1)
                    if any(_wrist_visible(p, cfg["min_wrist_visibility"])
                           for p in (poses.get(f) or []))]
    rackets = []
    for f in range(peak - rr, peak + rr + 1):
        for k, rk in enumerate((by_frame.get(f) or {}).get("rackets") or []):
            if isinstance(rk, dict) and isinstance(rk.get("bbox"), (list, tuple)):
                rackets.append({"frame": f, "racket_detection_id": k,
                                "bbox": [round(float(v), 2) for v in rk["bbox"]],
                                "confidence": rk.get("confidence")})
    court_ok = bool(court_valid.get(peak))
    peak_shot = shot_id(by_frame.get(peak))
    shot_fit = bool(shot_court.get(peak_shot)) if peak in by_frame else False
    reasons = []
    if cfg["require_court_valid"] and not shot_fit:
        reasons.append(R_COURT)
    if cfg["abstain_on_camera_cut"] and cut_frames:
        reasons.append(R_CUT)
    if coverage < cfg["min_window_coverage"]:
        reasons.append(R_TRUNC)
    if len(shuttle_frames) < cfg["min_shuttle_detections"]:
        reasons.append(R_SHUTTLE)
    if not wrist_frames:
        reasons.append(R_POSE)
    missing = []
    if _shuttle_obs(by_frame.get(peak)) is None:
        missing.append("SHUTTLE_ON_PEAK_FRAME")
    if not rackets:
        missing.append("RACKET_NEAR_PEAK")
    if not wrist_frames:
        missing.append("WRIST_NEAR_PEAK")
    if not court_ok:
        missing.append("COURT_FIT_ON_PEAK_FRAME")
    if not shot_fit:
        missing.append("COURT_FIT_IN_CAMERA_SHOT")
    if coverage < 1.0:
        missing.append("PERCEPTION_RECORDS_IN_WINDOW")
    return {
        "window_frames": [peak - half, peak + half], "window_coverage": round(coverage, 4),
        "shuttle_detector_frames": shuttle_frames,
        "shuttle_provenance": {str(k): v for k, v in sorted(provenance.items())},
        "camera_cut_frames": cut_frames, "wrist_visible_frames": wrist_frames,
        "court_valid_on_peak": court_ok, "camera_shot_id": peak_shot,
        "court_fit_in_camera_shot": shot_fit, "racket_detections": rackets,
        "racket_role": "REPORTED_NEVER_DECISIVE",
        "players_on_peak_frame": len(poses.get(peak) or []),
        "abstention_reasons": reasons, "missing_evidence": missing,
    }


# ---------------------------------------------------------------- the layer
def build(detector, records: Sequence[dict], fps: float, video_id: str, court,
          cfg: Optional[Dict[str, Any]] = None,
          frame_range: Optional[Tuple[int, int]] = None,
          keep_scores: bool = False) -> Dict[str, Any]:
    """
    Run the detector exactly as production does, then build one candidate record per peak.

    Returns {"candidates": [...], "detector_run": {...accounting...}, "timing": {...}}, plus
    "scores" {frame: probability} for every scored frame when `keep_scores` (diagnostics).
    """
    from src.contact import detect as CDET
    cfg = dict(DEFAULT_CONFIG if cfg is None else cfg)
    if not (isinstance(fps, (int, float)) and fps > 0):
        raise CandidateError(f"invalid fps {fps!r}")
    t0 = time.perf_counter()
    by_frame = index_records(records)
    poses, shuttle, court_valid = CDET.perception_to_evidence(records)
    if frame_range is None and by_frame:
        frame_range = (min(by_frame), max(by_frame))
    run = detector.detect_video(video_id, court, poses, shuttle, court_valid, fps,
                                frame_range)
    t_det = time.perf_counter() - t0
    thr = float(run["threshold"])
    floor = thr * float(cfg["candidate_floor_ratio"])
    above = {int(e["frame"]): e for e in run["events"]}
    peaks = CDET.temporal_nms(run["scored_frames"], run["scored_probabilities"], floor,
                              detector.nms_window)
    half = int(detector.half)
    csha = config_sha256(cfg)
    shot_court = court_fit_by_shot(by_frame)
    out = []
    for pk in peaks:
        f = int(pk["frame"])
        e = above.get(f)
        a = assess(f, by_frame, poses, court_valid, fps, half, cfg, shot_court)
        if e is None:
            status, reasons = REJECTED, [R_BELOW]
        elif a["abstention_reasons"]:
            status, reasons = UNRESOLVED, list(a["abstention_reasons"])
        else:
            status, reasons = CONFIRMED, []
        player = None
        if e is not None:
            rows = poses.get(f) or []
            k = e.get("player_index")
            track = (rows[int(k)].get("local_track_id")
                     if isinstance(k, int) and 0 <= k < len(rows) else None)
            player = {"local_track_id": track, "side": e.get("side"),
                      "association_status": (e.get("association") or {}).get("status"),
                      "association_method": run.get("association_method"),
                      "association_score": e.get("player_confidence"),
                      "score_calibrated": False, "persistent_identity": None}
        out.append({
            "schema": CANDIDATE_SCHEMA,
            "candidate_id": "cc_%s" % hashlib.sha256(
                f"{video_id}|{f}|{csha}|{run['model_version']}".encode()).hexdigest()[:20],
            "video_id": video_id, "frame": f, "timestamp_ms": timestamp_ms(f, fps),
            "fps": float(fps), "status": status, "reasons": reasons, "validated": False,
            "detector_probability": float(pk["probability"]),
            "probability_calibrated": False,
            "detector_threshold": thr, "detector_threshold_level": run["threshold_level"],
            "nms_support_frames": pk["support"], "nms_span": pk["span"],
            "candidate_player": player,
            "evidence": a,
            "features_used": {"detector": ("31-frame window of both players' pose, shuttle "
                                           "trajectory and interaction features "
                                           "(src/contact/features.py); no racket feature"),
                              "status_rule": "window evidence sufficiency (this module)"},
            "versions": {"layer": LAYER_VERSION, "detector": run["detector_version"],
                         "model": run["model_version"], "config_sha256": csha},
        })
    extra = ({"scores": {int(f): float(p) for f, p in zip(run["scored_frames"],
                                                         run["scored_probabilities"])}}
             if keep_scores else {})
    return {**extra, "candidates": out,
            "detector_run": {k: run[k] for k in (
                "detector_version", "model_version", "threshold", "threshold_level",
                "threshold_source", "nms_window_frames", "candidate_reach_frames",
                "event_count", "frames_scored", "frames_not_scored", "candidate_frames",
                "association_method", "association_outcomes")},
            "config": cfg, "config_sha256": csha,
            "timing": {"detector_s": round(t_det, 4),
                       "total_s": round(time.perf_counter() - t0, 4)}}


def production_events(result: Dict[str, Any]) -> List[int]:
    """The frames production would show: every peak at or above the threshold."""
    return sorted(c["frame"] for c in result["candidates"] if c["status"] != REJECTED)


def confirmed_events(result: Dict[str, Any]) -> List[int]:
    return sorted(c["frame"] for c in result["candidates"] if c["status"] == CONFIRMED)
