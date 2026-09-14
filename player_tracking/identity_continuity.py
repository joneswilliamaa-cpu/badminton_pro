"""
Identity continuity analysis: does a new track id mean a NEW PLAYER, or the same player
starting over?

The distinction this module exists to make
    TRACK FRAGMENTATION   player X held track 8, track 8 died, player X now holds
                          track 10. One player, two ids. Downstream statistics are
                          split, not corrupted.
    TRUE ID SWITCH        player X is assigned an id that belongs to player Y. Two
                          players, tangled ids. Downstream statistics are WRONG - X's
                          distance covered is credited to Y.

    These have different costs and different fixes, and the previous ID-switch heuristic
    could not tell them apart. Every one of the seven Video 2 flags had to be separated
    by hand. This module does it from evidence.

What it is NOT
    It does not merge tracks. It observes, scores and labels; the tracker's ids are left
    exactly as they are, and `identity_continuity` is an ADDITIVE field on the perception
    record. Stitching identities is a later decision that should only be taken once the
    numbers here say the classification is trustworthy.

Cost
    CPU only. It reuses the tracker's own Kalman state to predict where a dead track
    should have been, so there is no second detector, no appearance model and no GPU
    work. Per-frame cost is a dictionary update; the analysis proper runs once at the
    end of the clip.
"""
from __future__ import annotations

import collections
import dataclasses
import math
from typing import Dict, List, Optional, Tuple

import numpy as np

from .kalman import KalmanBoxFilter, xyah_to_xyxy
from .schemas import TrackState

# ---------------------------------------------------------------- classifications
CONTINUOUS_IDENTITY = "CONTINUOUS_IDENTITY"
TRACK_FRAGMENTATION = "TRACK_FRAGMENTATION"
TRUE_ID_SWITCH = "TRUE_ID_SWITCH"
CAMERA_CUT_RESET = "CAMERA_CUT_RESET"
GRAPHIC_WIPE_TRANSITION = "GRAPHIC_WIPE_TRANSITION"
PLAYER_LEFT_FRAME = "PLAYER_LEFT_FRAME"
PLAYER_REENTERED_FRAME = "PLAYER_REENTERED_FRAME"
DETECTION_LOSS = "DETECTION_LOSS"
TRACKER_EXPIRATION = "TRACKER_EXPIRATION"
AMBIGUOUS = "AMBIGUOUS"
UNKNOWN = "UNKNOWN"

# ------------------------------------------------------------- loss attributions
LOW_CONFIDENCE_ONLY = "LOW_CONFIDENCE_ONLY"
NO_DETECTOR_EVIDENCE = "NO_DETECTOR_EVIDENCE"
OCCLUSION = "OCCLUSION"
EDGE_OF_FRAME = "EDGE_OF_FRAME"
CAMERA_TRANSITION = "CAMERA_TRANSITION"
COURT_INVALID = "COURT_INVALID"
RECOVERY_LIMIT = "RECOVERY_LIMIT"


@dataclasses.dataclass
class LifecycleRecord:
    """Raw evidence about one track's life. No interpretation is stored here."""
    track_id: int
    start_frame: int
    end_frame: Optional[int] = None
    duration_frames: int = 0
    start_bbox: Optional[List[float]] = None
    end_bbox: Optional[List[float]] = None
    first_velocity: Optional[List[float]] = None
    last_velocity: Optional[List[float]] = None
    first_court_position: Optional[List[float]] = None
    last_court_position: Optional[List[float]] = None
    court_valid_at_start: bool = False
    court_valid_at_end: bool = False
    first_detection_source: str = ""
    last_detection_source: str = ""
    max_prediction_gap: int = 0
    shot_id_at_start: int = 0
    shot_id_at_end: int = 0
    n_high_confidence: int = 0
    n_recovered: int = 0
    n_predicted: int = 0
    was_player: bool = False
    # tail provenance, for STEP 8 attribution
    tail_sources: List[str] = dataclasses.field(default_factory=list)
    tail_court_valid: List[bool] = dataclasses.field(default_factory=list)
    ended_at_shot_boundary: bool = False
    # tracker state at death, so the KF can be run forward (STEP 3)
    _final_mean: Optional[np.ndarray] = None
    _final_cov: Optional[np.ndarray] = None
    termination_reason: Optional[str] = None

    def to_dict(self):
        d = {k: v for k, v in dataclasses.asdict(self).items()
             if not k.startswith("_")}
        return d


def _centre(b):
    return ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0)


def _height(b):
    return max(b[3] - b[1], 1e-6)


class IdentityContinuityAnalyzer:
    """
    Fed one frame at a time; produces lifecycle records, candidate pairs and classified
    events at the end.

    observe() is deliberately cheap - it copies a handful of scalars per live track.
    Everything expensive happens once in analyse().
    """

    def __init__(self, cfg, frame_wh, fps):
        self.cfg = cfg
        self.ic = cfg.get("identity_continuity", {})
        self.W, self.H = frame_wh
        self.fps = float(fps) or 30.0
        self.max_lost = int(cfg["tracker"]["max_lost_frames"])
        self.kf = KalmanBoxFilter()

        self.records: Dict[int, LifecycleRecord] = {}
        self._alive: Dict[int, dict] = {}
        self._boundaries: List[int] = []
        self._dissolves: List[int] = []
        self.frame_idx = -1
        # short history of live track positions, for TRUE_ID_SWITCH teleport detection
        self._prev_positions: Dict[int, Tuple[int, List[float]]] = {}
        self.teleports: List[dict] = []

    # ------------------------------------------------------------------- ingest
    def observe(self, frame_idx, tracks, court_valid, shot_id,
                is_shot_boundary=False, is_dissolve=False, is_player_fn=None):
        self.frame_idx = int(frame_idx)
        if is_shot_boundary:
            self._boundaries.append(int(frame_idx))
            if is_dissolve:
                self._dissolves.append(int(frame_idx))

        seen = set()
        for t in tracks:
            if t.state not in (TrackState.CONFIRMED, TrackState.LOST):
                continue
            tid = int(t.track_id)
            seen.add(tid)
            bbox = [float(v) for v in t.bbox]
            court = (None if t.court_xy is None
                     else [float(t.court_xy[0]), float(t.court_xy[1])])
            vel = t.velocity_mps(self.fps)
            vel = None if vel is None else [float(vel[0]), float(vel[1])]
            is_player = bool(is_player_fn(t)) if is_player_fn else True

            r = self.records.get(tid)
            if r is None:
                r = LifecycleRecord(
                    track_id=tid, start_frame=int(frame_idx), start_bbox=bbox,
                    first_velocity=vel, first_court_position=court,
                    court_valid_at_start=bool(court_valid),
                    first_detection_source=t.detection_source,
                    shot_id_at_start=int(shot_id))
                self.records[tid] = r

            r.end_frame = int(frame_idx)
            r.end_bbox = bbox
            r.last_velocity = vel
            r.last_court_position = court
            r.court_valid_at_end = bool(court_valid)
            r.last_detection_source = t.detection_source
            r.shot_id_at_end = int(shot_id)
            r.duration_frames = r.end_frame - r.start_frame + 1
            r.max_prediction_gap = max(r.max_prediction_gap,
                                       int(t.frames_since_real_detection))
            r.was_player = r.was_player or is_player
            if t.detection_source == "high_confidence":
                r.n_high_confidence += 1
            elif t.detection_source == "recovered_low_confidence":
                r.n_recovered += 1
            else:
                r.n_predicted += 1
            r.tail_sources.append(t.detection_source)
            r.tail_court_valid.append(bool(court_valid))
            if len(r.tail_sources) > 30:
                r.tail_sources.pop(0)
                r.tail_court_valid.pop(0)
            r._final_mean = np.array(t.mean, dtype=np.float64)
            r._final_cov = np.array(t.cov, dtype=np.float64)
            r.ended_at_shot_boundary = bool(is_shot_boundary)

            # STEP 6 evidence: a live track whose position TELEPORTS is the signature of
            # an identity being reassigned, as opposed to a track simply ending
            prev = self._prev_positions.get(tid)
            if prev is not None and prev[0] == frame_idx - 1:
                d = math.dist(_centre(prev[1]), _centre(bbox))
                if d > self.ic.get("teleport_distance_h", 2.5) * _height(bbox):
                    self.teleports.append({
                        "frame_index": int(frame_idx), "track_id": tid,
                        "distance_px": round(d, 1),
                        "from_bbox": [round(v, 1) for v in prev[1]],
                        "to_bbox": [round(v, 1) for v in bbox]})
            self._prev_positions[tid] = (int(frame_idx), bbox)

        for tid in list(self._prev_positions):
            if tid not in seen:
                self._prev_positions.pop(tid, None)

    # -------------------------------------------------------- STEP 3 prediction
    def predict_forward(self, rec: LifecycleRecord, n_frames: int):
        """
        Where the tracker itself would have put this track n frames after it died.

        Uses the stored Kalman state, so this is the tracker's own opinion rather than a
        second motion model invented here. Extrapolation is capped at max_lost_frames:
        beyond the window the tracker was willing to keep the track, its prediction is
        not evidence about anything.
        """
        if rec._final_mean is None:
            return None, None
        n = int(min(max(n_frames, 0), self.max_lost))
        mean, cov = rec._final_mean.copy(), rec._final_cov.copy()
        for _ in range(n):
            mean[7] = 0.0                      # height velocity does not drift
            mean, cov = self.kf.predict(mean, cov)
        return xyah_to_xyxy(mean).tolist(), n

    # --------------------------------------------------- STEP 8 loss attribution
    def attribute_loss(self, rec: LifecycleRecord) -> str:
        tail = rec.tail_sources[-self.ic.get("tail_window", 10):]
        tail_court = rec.tail_court_valid[-self.ic.get("tail_window", 10):]
        if rec.ended_at_shot_boundary or rec.end_frame in set(self._boundaries):
            return CAMERA_TRANSITION
        if rec.end_bbox is not None and self._near_edge(rec.end_bbox):
            return EDGE_OF_FRAME
        if tail and all(s == "predicted" for s in tail):
            return NO_DETECTOR_EVIDENCE
        if tail and tail_court and not any(tail_court):
            return COURT_INVALID
        if tail and all(s != "high_confidence" for s in tail):
            return LOW_CONFIDENCE_ONLY
        if rec.max_prediction_gap >= self.max_lost:
            return TRACKER_EXPIRATION
        if rec.n_predicted > 0 and tail and tail[-1] == "predicted":
            return RECOVERY_LIMIT
        return UNKNOWN

    def _near_edge(self, bbox) -> bool:
        m = self.ic.get("frame_edge_margin_frac", 0.03)
        x1, y1, x2, y2 = bbox
        return (x1 <= self.W * m or x2 >= self.W * (1 - m)
                or y1 <= self.H * m or y2 >= self.H * (1 - m))

    # ------------------------------------------------------------ STEP 4 scoring
    def score_pair(self, old: LifecycleRecord, new: LifecycleRecord) -> dict:
        """
        Interpretable continuity score. Every component is in [0,1], 1 = strong evidence
        for "same player", and every component is reported so a verdict can be argued
        with rather than taken on faith.
        """
        gap = new.start_frame - old.end_frame
        ev = {"temporal_gap_frames": int(gap)}

        # A. temporal - decays over the window the tracker itself would have waited
        tau = max(self.max_lost / 2.0, 1.0)
        temporal = math.exp(-max(gap - 1, 0) / tau)

        # B. predicted position - the tracker's own forward prediction vs where the new
        #    track actually appeared, normalised by player height so a far-court player
        #    is not judged on the same pixel scale as a near-court one
        pred_bbox, used = self.predict_forward(old, gap)
        if pred_bbox is None or new.start_bbox is None:
            position, dist_px = 0.0, None
        else:
            dist_px = math.dist(_centre(pred_bbox), _centre(new.start_bbox))
            h = _height(pred_bbox)
            position = math.exp(-(dist_px / h) / self.ic.get("position_tau_h", 1.0))
        ev["prediction_distance_px"] = None if dist_px is None else round(dist_px, 2)
        ev["predicted_bbox"] = None if pred_bbox is None else [round(v, 1)
                                                               for v in pred_bbox]

        # C. motion - direction agreement between the old track's last court velocity
        #    and the displacement actually observed. Unavailable without court, in which
        #    case it is omitted rather than guessed.
        motion = None
        if (old.last_velocity and old.last_court_position
                and new.first_court_position and old.court_valid_at_end
                and new.court_valid_at_start):
            v = np.array(old.last_velocity, float)
            disp = (np.array(new.first_court_position, float)
                    - np.array(old.last_court_position, float))
            if np.linalg.norm(v) > 0.2 and np.linalg.norm(disp) > 1e-3:
                cos = float(np.dot(v, disp)
                            / (np.linalg.norm(v) * np.linalg.norm(disp)))
                motion = (cos + 1.0) / 2.0
            else:
                motion = 0.75          # near-stationary: weakly supportive, not decisive
        ev["motion_score_available"] = motion is not None

        # D. scale - a player's apparent height cannot change abruptly inside one shot
        scale = None
        if old.end_bbox and new.start_bbox:
            ratio = _height(new.start_bbox) / _height(old.end_bbox)
            ev["bbox_size_ratio"] = round(float(ratio), 3)
            scale = math.exp(-abs(math.log(max(ratio, 1e-6)))
                             / self.ic.get("scale_tau_log", 0.35))

        # E. court - only when BOTH ends were on a validated homography. A stale court
        #    reading is not evidence; see the ID-switch audit where a 44-frame-old
        #    position produced four false flags.
        court = None
        court_d = None
        if (old.court_valid_at_end and new.court_valid_at_start
                and old.last_court_position and new.first_court_position):
            court_d = math.dist(old.last_court_position, new.first_court_position)
            court = math.exp(-court_d / self.ic.get("court_tau_m", 2.0))
        ev["court_distance_m"] = None if court_d is None else round(court_d, 3)
        ev["court_valid"] = court is not None

        # F. shot continuity is a HARD GATE, not a score
        same_shot = (old.shot_id_at_end == new.shot_id_at_start)
        ev["same_shot"] = bool(same_shot)

        parts = {"temporal_score": temporal, "position_score": position}
        if motion is not None:
            parts["motion_score"] = motion
        if scale is not None:
            parts["scale_score"] = scale
        if court is not None:
            parts["court_score"] = court

        w = self.ic.get("weights", {})
        num = den = 0.0
        for k, v in parts.items():
            wt = float(w.get(k, 1.0))
            num += wt * v
            den += wt
        score = (num / den) if den else 0.0
        if not same_shot:
            score = 0.0            # a different shot is not a continuation, full stop

        out = {"old_track": old.track_id, "new_track": new.track_id,
               "fragmentation_score": round(float(score), 4)}
        out.update({k: round(float(v), 4) for k, v in parts.items()})
        out["evidence"] = ev
        return out

    # ------------------------------------------------- STEP 2/5/7/9 full analysis
    def analyse(self, players_only=True) -> dict:
        recs = [r for r in self.records.values()
                if (r.was_player or not players_only)]
        for r in recs:
            r.termination_reason = self.attribute_loss(r)

        by_id = {r.track_id: r for r in recs}
        last_frame = max((r.end_frame or 0) for r in recs) if recs else 0
        boundaries = set(self._boundaries)
        dissolves = set(self._dissolves)

        # ---- STEP 2: candidate pairs, same shot only
        max_gap = int(self.ic.get("max_continuation_gap_frames", self.max_lost * 2))
        pairs = []
        for new in recs:
            for old in recs:
                if old.track_id == new.track_id or old.end_frame is None:
                    continue
                gap = new.start_frame - old.end_frame
                if not (0 < gap <= max_gap):
                    continue
                if old.shot_id_at_end != new.shot_id_at_start:
                    continue
                pairs.append(self.score_pair(old, new))

        # ---- STEP 5: ambiguity. Best vs runner-up PER NEW TRACK.
        by_new = collections.defaultdict(list)
        for p in pairs:
            by_new[p["new_track"]].append(p)

        thr = self.ic["thresholds"]
        events = []
        eid = 0
        for new_id, cands in by_new.items():
            cands.sort(key=lambda p: -p["fragmentation_score"])
            best = cands[0]
            second = cands[1] if len(cands) > 1 else None
            margin = (best["fragmentation_score"]
                      - (second["fragmentation_score"] if second else 0.0))
            best["best_candidate_score"] = best["fragmentation_score"]
            best["second_best_candidate_score"] = (
                second["fragmentation_score"] if second else None)
            best["score_margin"] = round(float(margin), 4)

            eid += 1
            cls, conf = self._classify(by_id[best["old_track"]], by_id[new_id],
                                       best, margin, boundaries, dissolves)
            events.append({
                "event_id": f"cont_{eid:03d}",
                "old_track_id": int(best["old_track"]),
                "new_track_id": int(new_id),
                "classification": cls,
                "confidence": round(float(conf), 4),
                "fragmentation_score": best["fragmentation_score"],
                "score_margin": best["score_margin"],
                "second_best_candidate_score": best["second_best_candidate_score"],
                "components": {k: v for k, v in best.items()
                               if k.endswith("_score") and k != "fragmentation_score"},
                "evidence": best["evidence"],
                "old_termination_reason": by_id[best["old_track"]].termination_reason,
                "n_candidates": len(cands),
            })

        # ---- new tracks with NO candidate at all
        for new in recs:
            if new.track_id in by_new:
                continue
            if new.start_frame <= (min((r.start_frame for r in recs), default=0) + 2):
                continue                       # present from the start of the clip
            eid += 1
            cls = self._classify_orphan(new, boundaries, dissolves)
            events.append({
                "event_id": f"cont_{eid:03d}",
                "old_track_id": None, "new_track_id": int(new.track_id),
                "classification": cls, "confidence": 0.6,
                "fragmentation_score": 0.0, "score_margin": None,
                "second_best_candidate_score": None, "components": {},
                "evidence": {"reason": "no candidate continuation within "
                                       f"{max_gap} frames in the same shot",
                             "started_near_edge": self._near_edge(new.start_bbox)
                             if new.start_bbox else None},
                "old_termination_reason": None, "n_candidates": 0,
            })

        # ---- STEP 6: true ID switches, from teleport evidence only
        true_switches = self._true_id_switches(by_id)
        for ts in true_switches:
            eid += 1
            events.append({
                "event_id": f"cont_{eid:03d}",
                "old_track_id": ts["displaced_track_id"],
                "new_track_id": ts["track_id"],
                "classification": TRUE_ID_SWITCH,
                "confidence": round(ts["confidence"], 4),
                "fragmentation_score": 0.0, "score_margin": None,
                "second_best_candidate_score": None, "components": {},
                "evidence": ts, "old_termination_reason": None, "n_candidates": 0,
            })

        return {
            "lifecycle_records": [r.to_dict() for r in recs],
            "candidate_pairs": pairs,
            "events": events,
            "shot_boundaries": sorted(boundaries),
            "dissolves": sorted(dissolves),
            "teleports": self.teleports,
            "last_frame": last_frame,
        }

    # ------------------------------------------------------------- classification
    def _classify(self, old, new, pair, margin, boundaries, dissolves):
        thr = self.ic["thresholds"]
        ev = pair["evidence"]
        gap = ev["temporal_gap_frames"]
        score = pair["fragmentation_score"]

        # camera transition inside the gap voids any continuation claim
        span = range(old.end_frame, new.start_frame + 1)
        if any(b in dissolves for b in span):
            return GRAPHIC_WIPE_TRANSITION, 0.9
        if any(b in boundaries for b in span):
            return CAMERA_CUT_RESET, 0.9
        if not ev["same_shot"]:
            return CAMERA_CUT_RESET, 0.8

        # STEP 7: exit and re-entry beat fragmentation when the geometry says so
        old_edge = old.end_bbox is not None and self._near_edge(old.end_bbox)
        new_edge = new.start_bbox is not None and self._near_edge(new.start_bbox)
        if old_edge and new_edge and gap >= thr["exit_reentry_min_gap_frames"]:
            return PLAYER_REENTERED_FRAME, 0.75

        if margin < thr["min_score_margin"] and pair["second_best_candidate_score"]:
            return AMBIGUOUS, 0.5

        if score >= thr["fragmentation_min_score"]:
            return TRACK_FRAGMENTATION, min(0.99, score)
        if score <= thr["different_player_max_score"]:
            # a new track that is NOT a continuation of anything is a new player, or a
            # detector loss that produced an unrelated track
            return (DETECTION_LOSS if old.termination_reason in
                    (NO_DETECTOR_EVIDENCE, LOW_CONFIDENCE_ONLY, RECOVERY_LIMIT)
                    else UNKNOWN), 0.6
        return AMBIGUOUS, 0.5

    def _classify_orphan(self, new, boundaries, dissolves):
        near = [b for b in boundaries if 0 <= new.start_frame - b <= 5]
        if near:
            return (GRAPHIC_WIPE_TRANSITION if near[0] in dissolves
                    else CAMERA_CUT_RESET)
        if new.start_bbox is not None and self._near_edge(new.start_bbox):
            return PLAYER_REENTERED_FRAME
        return CONTINUOUS_IDENTITY

    def _true_id_switches(self, by_id):
        """
        STEP 6 — a true switch needs a LIVE track to jump onto another player's position.

        Track fragmentation ends one track and starts another; nothing teleports. An
        identity switch keeps the same id and moves it discontinuously onto a different
        physical player. Only the second pattern is reported here, which is why
        fragmentation can never be miscounted as a switch by construction.
        """
        out = []
        thr = self.ic["thresholds"]
        for tp in self.teleports:
            tid = tp["track_id"]
            fi = tp["frame_index"]
            # did some OTHER track end near where this one landed, just before?
            for other in by_id.values():
                if other.track_id == tid or other.end_frame is None:
                    continue
                if not (0 <= fi - other.end_frame <= thr["switch_window_frames"]):
                    continue
                if other.end_bbox is None:
                    continue
                d = math.dist(_centre(other.end_bbox), _centre(tp["to_bbox"]))
                if d <= thr["switch_landing_distance_h"] * _height(tp["to_bbox"]):
                    out.append({
                        "track_id": int(tid),
                        "displaced_track_id": int(other.track_id),
                        "frame_index": int(fi),
                        "teleport_distance_px": tp["distance_px"],
                        "landing_distance_px": round(d, 1),
                        "confidence": 0.8,
                        "note": "a live track jumped discontinuously onto the last "
                                "position of a different track - the signature of an "
                                "identity being reassigned rather than a track ending",
                    })
                    break
        return out


def summarise_events(analysis, fps, frames_processed) -> dict:
    """STEP 12 metrics."""
    ev = analysis["events"]
    recs = analysis["lifecycle_records"]
    c = collections.Counter(e["classification"] for e in ev)
    frag = [e for e in ev if e["classification"] == TRACK_FRAGMENTATION]
    gaps = [e["evidence"]["temporal_gap_frames"] for e in frag
            if "temporal_gap_frames" in e["evidence"]]
    scores = [e["fragmentation_score"] for e in frag]
    minutes = frames_processed / max(fps, 1e-6) / 60.0
    shots = len(analysis["shot_boundaries"]) + 1
    tail = collections.Counter(
        r["last_detection_source"] for r in recs
        if r["track_id"] in {e["old_track_id"] for e in frag})
    term = collections.Counter(r["termination_reason"] for r in recs)
    return {
        "total_player_tracks": len(recs),
        "tracks_terminated": sum(1 for r in recs
                                 if r["end_frame"] is not None
                                 and r["end_frame"] < analysis["last_frame"]),
        "new_tracks_created": max(len(recs) - 1, 0),
        "candidate_continuation_pairs": len(analysis["candidate_pairs"]),
        "classification_counts": {k: int(v) for k, v in c.most_common()},
        "fragmentation_events": len(frag),
        "ambiguous_events": int(c.get(AMBIGUOUS, 0)),
        "player_exit_events": int(c.get(PLAYER_LEFT_FRAME, 0)),
        "player_reentry_events": int(c.get(PLAYER_REENTERED_FRAME, 0)),
        "camera_cut_resets": int(c.get(CAMERA_CUT_RESET, 0)),
        "graphic_wipe_transitions": int(c.get(GRAPHIC_WIPE_TRANSITION, 0)),
        "true_id_switches": int(c.get(TRUE_ID_SWITCH, 0)),
        "fragmentation_rate_per_minute": round(len(frag) / max(minutes, 1e-9), 3),
        "fragmentation_rate_per_1000_frames": round(
            1000.0 * len(frag) / max(frames_processed, 1), 3),
        "fragmentation_rate_per_shot": round(len(frag) / max(shots, 1), 3),
        "average_temporal_gap_before_continuation": (
            round(float(np.mean(gaps)), 2) if gaps else None),
        "median_fragmentation_score": (
            round(float(np.median(scores)), 4) if scores else None),
        "detection_source_before_fragmentation": {k: int(v)
                                                  for k, v in tail.most_common()},
        "termination_reasons": {str(k): int(v) for k, v in term.most_common()},
    }
