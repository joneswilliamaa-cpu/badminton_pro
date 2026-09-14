"""
ByteTrack-style multi-object tracker with court-aware association and explicit states.

State machine
    new high-confidence detection -> TENTATIVE
    TENTATIVE + min_confirmed_frames consecutive matches -> CONFIRMED
    CONFIRMED, detection missing -> LOST      (Kalman keeps predicting)
    LOST, matched again within max_lost_frames -> CONFIRMED, SAME ID
    LOST longer than max_lost_frames -> REMOVED

The two-stage cascade, and why the second stage cannot create IDs
    Stage 1 matches HIGH-confidence detections against confirmed and lost tracks.
    Stage 2 matches the LOW-confidence leftovers against tracks that stage 1 could not
    match. A partially occluded player usually survives as a low-confidence box, so
    stage 2 is what keeps their ID alive through a crossing. But a low-confidence box is
    also what a line judge's leg or a crowd artefact looks like, so stage 2 is allowed
    to RECOVER an existing track and never to create one. New IDs come only from
    unmatched high-confidence detections. This asymmetry is the whole point of ByteTrack
    and it is the difference between recovering a player and inventing a phantom.

    Stage 3 matches remaining high-confidence detections against TENTATIVE tracks, so a
    genuine new player still confirms quickly without competing with established tracks.
"""
from __future__ import annotations

from typing import List, Optional

import numpy as np

from .association import build_cost, hungarian, iou_matrix
from .kalman import KalmanBoxFilter, xyah_to_xyxy, xyxy_to_xyah
from .schemas import Detection, EventType, TrackState


class Track:
    __slots__ = ("track_id", "mean", "cov", "state", "hits", "age", "time_since_update",
                 "confidence", "court_xy", "court_history", "player_score",
                 "last_bbox", "start_frame", "court_half", "_kf", "_is_player",
                 "detection_source", "detector_confidence", "recovery_confidence",
                 "frames_since_real_detection", "shot_id", "n_recovered", "n_predicted")

    def __init__(self, track_id, det: Detection, kf: KalmanBoxFilter, frame_idx: int):
        self._kf = kf
        self.track_id = track_id
        self.mean, self.cov = kf.initiate(xyxy_to_xyah(det.bbox_xyxy))
        self.state = TrackState.TENTATIVE
        self.hits = 1
        self.age = 1
        self.time_since_update = 0
        self.confidence = float(det.confidence)
        self.court_xy: Optional[tuple] = None
        self.court_history: List[tuple] = []
        self.player_score = 0.0
        self.last_bbox = list(map(float, det.bbox_xyxy))
        self.start_frame = int(frame_idx)
        self.court_half: Optional[str] = None
        self._is_player = False
        # provenance: what evidence backs this track's box THIS frame
        self.detection_source = "high_confidence"
        self.detector_confidence = float(det.confidence)
        self.recovery_confidence = None
        self.frames_since_real_detection = 0
        self.shot_id = 0
        self.n_recovered = 0
        self.n_predicted = 0

    @property
    def bbox(self):
        return xyah_to_xyxy(self.mean)

    @property
    def foot_xy(self):
        x1, y1, x2, y2 = self.bbox
        return ((x1 + x2) / 2.0, y2)

    def predict(self):
        # a stationary player's height must not drift downward while unobserved
        if self.time_since_update > 0:
            self.mean[7] = 0.0
        self.mean, self.cov = self._kf.predict(self.mean, self.cov)
        self.age += 1
        self.time_since_update += 1

    def update(self, det: Detection, court_xy, min_confirmed_frames: int,
               source: str = "high_confidence", recovery_confidence=None):
        self.mean, self.cov = self._kf.update(self.mean, self.cov,
                                              xyxy_to_xyah(det.bbox_xyxy))
        self.confidence = float(det.confidence)
        self.last_bbox = list(map(float, det.bbox_xyxy))
        self.hits += 1
        self.time_since_update = 0
        # a real detector box backs this frame, whatever its confidence
        self.detection_source = source
        self.detector_confidence = float(det.confidence)
        self.recovery_confidence = recovery_confidence
        self.frames_since_real_detection = 0
        if source == "recovered_low_confidence":
            self.n_recovered += 1
        if court_xy is not None:
            self.court_xy = court_xy
            self.court_history.append(court_xy)
            if len(self.court_history) > 60:
                self.court_history.pop(0)
        if self.state == TrackState.TENTATIVE and self.hits >= min_confirmed_frames:
            self.state = TrackState.CONFIRMED
        elif self.state == TrackState.LOST:
            self.state = TrackState.CONFIRMED

    def mark_missed(self, max_lost_frames: int, min_confirmed_frames: int):
        # no detector evidence this frame: the reported box is a Kalman prediction and
        # must be labelled as such. Confidence is cleared rather than carried forward,
        # because a stale confidence read as current is exactly how a prediction gets
        # mistaken for a detection downstream.
        self.detection_source = "predicted"
        self.detector_confidence = None
        self.recovery_confidence = None
        self.frames_since_real_detection += 1
        self.n_predicted += 1
        if self.state == TrackState.TENTATIVE:
            # an unconfirmed track that misses even once is far more likely to be a
            # detector artefact than a real player, so it dies immediately
            self.state = TrackState.REMOVED
        elif self.state in (TrackState.CONFIRMED, TrackState.LOST):
            self.state = TrackState.LOST
            if self.time_since_update > max_lost_frames:
                self.state = TrackState.REMOVED

    def velocity_mps(self, fps: float, window: int = 5):
        """Ground-plane velocity from court history. None when court was unavailable."""
        h = self.court_history
        if len(h) < 2:
            return None
        a = h[-min(window, len(h))]
        b = h[-1]
        n = min(window, len(h)) - 1
        if n <= 0:
            return None
        dt = n / max(fps, 1e-6)
        return ((b[0] - a[0]) / dt, (b[1] - a[1]) / dt)


class ByteTrackCourt:
    def __init__(self, cfg, court_mapper=None, recovery=None):
        self.cfg = cfg
        self.kf = KalmanBoxFilter()
        self.tracks: List[Track] = []
        self._next_id = 1
        self.events = []
        self.frame_idx = -1
        self.court_mapper = court_mapper
        self._recently_removed = []          # (track_id, frame, bbox, court_xy)
        # recovery is optional so BASELINE B (tracker without recovery) is the SAME
        # code path with this set to None, rather than a separate implementation that
        # could differ in some other way and confound the comparison
        self.recovery = recovery
        self.recovery_events = []
        self.recovery_rejections = []
        self.shot_id = 0
        self.shot_boundaries = []
        # used by the gap-scaled court criterion in _check_id_switch; the pipeline sets
        # it from the video. 30 is a safe default: a lower fps makes the bound grow
        # faster per frame, i.e. errs toward dropping the criterion rather than trusting
        # a stale position.
        self.fps = 30.0

    # ------------------------------------------------------------------ helpers
    def _emit(self, etype: EventType, track_id, **extra):
        self.events.append({"frame_index": int(self.frame_idx),
                            "event": etype.value,
                            "track_id": None if track_id is None else int(track_id),
                            **extra})

    def _new_track(self, det, court_xy):
        t = Track(self._next_id, det, self.kf, self.frame_idx)
        t.shot_id = self.shot_id
        t.court_xy = court_xy
        if court_xy is not None:
            t.court_history.append(court_xy)
        self._next_id += 1
        self.tracks.append(t)
        self._emit(EventType.TRACK_CREATED, t.track_id,
                   bbox=[round(v, 1) for v in t.last_bbox])
        # NOTE: the ID-switch check deliberately does NOT run here. A track with one hit
        # may never confirm, and a track that dies tentative never had an identity to
        # switch. It runs on confirmation instead.
        return t

    def _check_id_switch(self, new_track):
        """
        Heuristic only, and labelled as such everywhere it is reported.

        A genuine ID switch is invisible without ground truth. What IS observable is the
        signature of one: a track disappears and, within a short window, a new ID
        appears essentially where the old one was. That is logged as POSSIBLE, never
        counted as a confirmed switch, and the report verifies by eye.

        THREE CORRECTIONS, all from the Video 2 event audit (see
        ID_SWITCH_REGRESSION_FIX_REPORT.md). The original version over-counted, and the
        over-count scaled with the number of tracks created rather than with the number
        of identity errors, which made it useless as a regression signal.

        1. ONE CLAIM PER REMOVED TRACK
           A removed track was previously compared against every new track inside the
           window, so one death could raise several flags. On Video 2 track 8 was
           flagged against new tracks 10 AND 12, and track 16 against 17 AND 18 - four
           flags describing two episodes. A removed track is now CONSUMED by its first
           match and cannot be claimed again.

        2. THE COURT CRITERION MUST ACCOUNT FOR ELAPSED TIME
           It compared a court position frozen at removal against a current one using a
           fixed 1.5 m threshold, with gaps of up to 44 frames (0.73 s at 60 fps). A
           player moving 3 m/s covers 2.2 m in that time, so the comparison was between
           two positions that no longer describe the same instant. The bound now grows
           with the gap at MAX_PLAYER_SPEED_MPS; a stale position simply cannot
           constrain identity, and the criterion correctly stops firing once it is too
           old to mean anything.

        3. ONLY CONFIRMED TRACKS MAY BE FLAGGED
           The check ran at track CREATION, when the new track has exactly one hit and
           may never confirm. All seven Video 2 flags had hits == 1. A track that dies
           tentative never had an identity to switch, so the check now runs at
           CONFIRMATION instead.
        """
        cfg = self.cfg["id_switch_heuristic"]
        best = None
        for entry in self._recently_removed:
            tid, frame, bbox, court_xy = entry
            gap = self.frame_idx - frame
            if gap > cfg["window_frames"]:
                continue
            iou = float(iou_matrix([bbox], [new_track.last_bbox])[0, 0])
            close_court = None
            if court_xy is not None and new_track.court_xy is not None:
                close_court = float(np.hypot(court_xy[0] - new_track.court_xy[0],
                                             court_xy[1] - new_track.court_xy[1]))
            # a court position `gap` frames old can only bound identity to within the
            # distance a player could have covered in that time
            court_bound = cfg["court_distance_m"]
            if gap > 0 and self.fps and cfg.get("scale_court_with_gap", True):
                # the stored position is `gap` frames old, so the player could be
                # anywhere inside a radius that GROWS with the elapsed time
                court_bound = (cfg["court_distance_m"]
                               + cfg["max_player_speed_mps"] * (gap / float(self.fps)))
                # ...and the criterion is only usable while that radius still
                # discriminates. Once it exceeds the typical separation between two
                # DIFFERENT players it would match anyone to anyone, so it is dropped.
                if court_bound > cfg["court_criterion_max_useful_m"]:
                    close_court = None
            court_hit = close_court is not None and close_court <= court_bound
            if iou >= cfg["iou_threshold"] or court_hit:
                score = iou + (1.0 if court_hit else 0.0)
                if best is None or score > best[0]:
                    best = (score, entry, iou, close_court, gap)
        if best is None:
            return
        _, entry, iou, close_court, gap = best
        tid = entry[0]
        self._emit(EventType.POSSIBLE_ID_SWITCH, new_track.track_id,
                   replaced_track_id=int(tid), gap_frames=int(gap),
                   iou=round(iou, 3),
                   court_distance_m=None if close_court is None
                   else round(close_court, 2))
        # consumed: this death has been accounted for and cannot be claimed again
        self._recently_removed.remove(entry)

    # -------------------------------------------------------------------- update
    def update(self, detections: List[Detection], frame_idx: int, court,
               is_shot_boundary: bool = False):
        """
        detections       : already confidence-filtered to >= low threshold
        court            : CourtFrame from court_mapper, or None
        is_shot_boundary : True on the first frame of a new shot. Increments the shot
                           id, which strands every existing track in the PREVIOUS shot
                           and therefore blocks recovery across the boundary. Tracks are
                           not force-removed - a static camera returning to the same
                           angle should still be able to associate normally - but the
                           recovery gate refuses them, because "the player was here
                           before the cut" is not evidence about after it.
        """
        self.frame_idx = int(frame_idx)
        if is_shot_boundary:
            self.shot_id += 1
            self.shot_boundaries.append(int(frame_idx))
        cfg = self.cfg["tracker"]
        use_court = bool(cfg["use_court_coordinates"] and court is not None
                         and court.valid)

        for t in self.tracks:
            t.predict()

        def court_of(det):
            if not use_court:
                return None
            return court.image_to_court(det.foot_xy)

        hi = [d for d in detections if d.confidence >= cfg["high_confidence_threshold"]]
        lo = [d for d in detections if d.confidence < cfg["high_confidence_threshold"]]
        hi_court = [court_of(d) for d in hi]
        lo_court = [court_of(d) for d in lo]

        active = [t for t in self.tracks
                  if t.state in (TrackState.CONFIRMED, TrackState.LOST)]
        tentative = [t for t in self.tracks if t.state == TrackState.TENTATIVE]

        ca = self.cfg["court_association"]
        court_weight = ca["weight"] if (use_court and ca["enabled"]) else 0.0
        max_d = ca["max_distance_m"]

        # ---- stage 1: high-confidence vs confirmed/lost
        cost, _, _ = build_cost([t.bbox for t in active], [d.bbox_xyxy for d in hi],
                                [t.court_xy for t in active], hi_court,
                                court_weight, max_d, cfg["match_iou_threshold"],
                                use_court and ca["enabled"])
        m1, un_t1, un_d1 = hungarian(cost)
        for ti, di in m1:
            was_lost = active[ti].state == TrackState.LOST
            gap = active[ti].time_since_update
            active[ti].update(hi[di], hi_court[di], cfg["min_confirmed_frames"])
            # a high-confidence detection re-anchors the track in the CURRENT shot, so
            # recovery becomes available again after a cut without ever reaching back
            # across it
            active[ti].shot_id = self.shot_id
            if was_lost:
                self._emit(EventType.TRACK_RECOVERED, active[ti].track_id,
                           gap_frames=int(gap), via="high_confidence")

        # ---- stage 2: low-confidence vs still-unmatched tracks. RECOVERY ONLY.
        #
        # Hungarian PROPOSES a pairing; the recovery gate DISPOSES. A proposal that
        # fails any gate is discarded and the track stays unmatched, so the fallback is
        # an honestly-labelled prediction rather than a weakly-justified detection.
        # NOTE ON BASELINE INTEGRITY
        # Stage 2 runs whether or not a recovery gate is installed. With no gate it
        # behaves exactly as the previously-measured baseline did (ungated low-confidence
        # association); with a gate installed each proposal must additionally survive
        # the gates. Disabling stage 2 in the no-gate case would weaken the baseline and
        # make recovery look better by comparison, which would invalidate every number
        # in the comparison table. Provenance labelling applies in BOTH modes, because
        # it describes the evidence, not the mode.
        rest = [active[i] for i in un_t1]
        if lo and rest:
            cost2, _, _ = build_cost([t.bbox for t in rest], [d.bbox_xyxy for d in lo],
                                     [t.court_xy for t in rest], lo_court,
                                     court_weight, max_d,
                                     cfg["low_match_iou_threshold"],
                                     use_court and ca["enabled"])
            m2, un_t2, _ = hungarian(cost2)
            matched_tracks = set()
            for ti, di in m2:
                track, det = rest[ti], lo[di]
                rc = None
                if self.recovery is not None:
                    same_shot = (track.shot_id == self.shot_id)
                    decision = self.recovery.evaluate(track, det, court, same_shot)
                    if not decision.accepted:
                        self.recovery_rejections.append({
                            "frame_index": self.frame_idx,
                            "track_id": int(track.track_id),
                            "detector_confidence": round(float(det.confidence), 4),
                            "failed_gate": decision.failed_gate,
                            "detail": decision.detail})
                        continue
                    # STEP 4: a candidate two tracks explain equally well is a coin
                    # flip, and a coin flip is how an ID switch happens
                    ok, amb = self.recovery.check_ambiguity(
                        track, det, court,
                        [t for t in self.tracks if t is not track
                         and t.state in (TrackState.CONFIRMED, TrackState.LOST)])
                    if not ok:
                        self.recovery_rejections.append({
                            "frame_index": self.frame_idx,
                            "track_id": int(track.track_id),
                            "detector_confidence": round(float(det.confidence), 4),
                            "failed_gate": "ambiguity",
                            "detail": {**decision.detail, **amb}})
                        continue
                    decision.detail.update(amb)
                    rc = decision.recovery_confidence
                was_lost = track.state == TrackState.LOST
                gap = track.time_since_update
                track.update(det, lo_court[di], cfg["min_confirmed_frames"],
                             source="recovered_low_confidence",
                             recovery_confidence=rc)
                matched_tracks.add(ti)
                self.recovery_events.append({
                    "frame_index": self.frame_idx,
                    "track_id": int(track.track_id),
                    "detector_confidence": round(float(det.confidence), 4),
                    "recovery_confidence": rc,
                    "gap_frames": int(gap),
                    "gated": self.recovery is not None,
                    "score_margin": (decision.detail.get("score_margin")
                                     if self.recovery is not None else None),
                    "bbox_xyxy": [round(float(v), 1) for v in det.bbox_xyxy]})
                if was_lost:
                    self._emit(EventType.TRACK_RECOVERED, track.track_id,
                               gap_frames=int(gap), via="recovered_low_confidence",
                               detector_confidence=round(float(det.confidence), 4),
                               recovery_confidence=rc)
            still = [rest[i] for i in range(len(rest)) if i not in matched_tracks]
        else:
            still = rest

        # ---- stage 3: leftover high-confidence vs tentative
        leftover = [hi[i] for i in un_d1]
        leftover_court = [hi_court[i] for i in un_d1]
        if leftover and tentative:
            cost3, _, _ = build_cost([t.bbox for t in tentative],
                                     [d.bbox_xyxy for d in leftover],
                                     [t.court_xy for t in tentative], leftover_court,
                                     court_weight, max_d, cfg["match_iou_threshold"],
                                     use_court and ca["enabled"])
            m3, un_t3, un_d3 = hungarian(cost3)
            for ti, di in m3:
                before = tentative[ti].state
                tentative[ti].update(leftover[di], leftover_court[di],
                                     cfg["min_confirmed_frames"])
                if (before == TrackState.TENTATIVE
                        and tentative[ti].state == TrackState.CONFIRMED):
                    self._emit(EventType.TRACK_CONFIRMED, tentative[ti].track_id)
            unmatched_tent = [tentative[i] for i in un_t3]
            new_dets = [(leftover[i], leftover_court[i]) for i in un_d3]
        else:
            unmatched_tent = tentative
            new_dets = list(zip(leftover, leftover_court))

        # ---- ageing
        for t in still + unmatched_tent:
            prev = t.state
            t.mark_missed(cfg["max_lost_frames"], cfg["min_confirmed_frames"])
            if prev == TrackState.CONFIRMED and t.state == TrackState.LOST:
                self._emit(EventType.TRACK_LOST, t.track_id)

        # ---- confirmations that happened in stage 1/2
        for t in self.tracks:
            if (t.state == TrackState.CONFIRMED and t.hits == cfg["min_confirmed_frames"]
                    and t.time_since_update == 0):
                already = any(e["event"] == EventType.TRACK_CONFIRMED.value
                              and e["track_id"] == t.track_id for e in self.events[-8:])
                if not already:
                    self._emit(EventType.TRACK_CONFIRMED, t.track_id)
                    # correction 3: a track only has an identity worth switching once
                    # it confirms, so the check runs here rather than at creation
                    self._check_id_switch(t)

        # ---- births: unmatched HIGH-confidence detections only
        for det, cxy in new_dets:
            if det.confidence >= cfg["new_track_confidence_threshold"]:
                self._new_track(det, cxy)

        # ---- reap
        removed = [t for t in self.tracks if t.state == TrackState.REMOVED]
        for t in removed:
            if t.hits >= cfg["min_confirmed_frames"]:
                self._emit(EventType.TRACK_REMOVED, t.track_id,
                           age_frames=int(t.age), hits=int(t.hits))
                self._recently_removed.append(
                    (t.track_id, self.frame_idx, list(t.last_bbox), t.court_xy))
        self._recently_removed = [
            r for r in self._recently_removed
            if self.frame_idx - r[1] <= self.cfg["id_switch_heuristic"]["window_frames"]]
        self.tracks = [t for t in self.tracks if t.state != TrackState.REMOVED]
        return self.tracks
