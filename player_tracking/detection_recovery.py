"""
Gated recovery of REAL low-confidence detections onto existing confirmed player tracks.

The one rule that shapes everything here
    A recovered detection must be an actual RF-DETR box. This module never synthesises
    geometry, never nudges a prediction into the output as if it were evidence, and
    never lets "the tracker expected four players" become a reason to produce a fourth.
    If no candidate box passes the gates, the track stays in LOST and is reported as
    `predicted`, which is a different and clearly-labelled thing.

Why gating rather than simply lowering the detector threshold
    Lowering the global threshold raises recall and precision together only if the
    weak detections are all players, which they are not. The measured confidence
    analysis shows the 0.10-0.60 band contains both missed players AND crowd/official
    boxes. What separates them is not confidence, it is CONTEXT: a missed player
    appears where a confirmed player track just was, moving the way that player was
    moving, at the size that player was. A crowd box does not. So the band is opened
    only for candidates that satisfy that context, expressed as seven independent gates.

Every gate is a veto, and every rejection records which gate fired, so the miss
analysis can say why a recovery did not happen rather than reporting a bare failure.
"""
from __future__ import annotations

import dataclasses
from typing import List, Optional

import numpy as np

from .association import iou_matrix
from .schemas import Detection, TrackState


@dataclasses.dataclass
class RecoveryDecision:
    accepted: bool
    recovery_confidence: float
    failed_gate: Optional[str]
    detail: dict


class RecoveryGate:
    """All gates must pass. The first failure short-circuits and is recorded."""

    def __init__(self, cfg):
        self.cfg = cfg["detection_recovery"]
        self.pf_cfg = cfg["player_filter"]
        # `null` binds the staleness limit to the tracker's own lost-track lifetime.
        # The two express one policy - how long may we still claim this is the same
        # player - and disagreeing numbers created the Video 2 regression, where a
        # track could be alive but un-rescuable.
        self._max_stale = self.cfg["max_frames_since_real_detection"]
        if self._max_stale is None:
            self._max_stale = cfg["tracker"]["max_lost_frames"]

    # ---------------------------------------------------------------- individual gates
    def _confidence_band(self, det: Detection):
        lo = self.cfg["min_candidate_confidence"]
        hi = self.cfg["max_candidate_confidence"]
        if det.confidence < lo:
            return False, f"confidence {det.confidence:.3f} < {lo}"
        if det.confidence >= hi:
            # not a failure of evidence - stage 1 should already have taken it
            return False, f"confidence {det.confidence:.3f} >= {hi} (belongs to stage 1)"
        return True, None

    def _iou(self, track, det):
        v = float(iou_matrix([track.bbox], [det.bbox_xyxy])[0, 0])
        thr = self.cfg["min_iou_with_prediction"]
        return (v >= thr, None if v >= thr else f"iou {v:.3f} < {thr}"), v

    def _center_distance(self, track, det):
        tx1, ty1, tx2, ty2 = track.bbox
        dx1, dy1, dx2, dy2 = det.bbox_xyxy
        h = max(ty2 - ty1, 1e-6)
        tc = ((tx1 + tx2) / 2, (ty1 + ty2) / 2)
        dc = ((dx1 + dx2) / 2, (dy1 + dy2) / 2)
        d = float(np.hypot(tc[0] - dc[0], tc[1] - dc[1])) / h
        thr = self.cfg["max_center_distance_h"]
        return (d <= thr, None if d <= thr else f"centre dist {d:.2f}h > {thr}h"), d

    def _geometry(self, track, det):
        tx1, ty1, tx2, ty2 = track.bbox
        dx1, dy1, dx2, dy2 = det.bbox_xyxy
        th, dh = max(ty2 - ty1, 1e-6), max(dy2 - dy1, 1e-6)
        tw, dw = max(tx2 - tx1, 1e-6), max(dx2 - dx1, 1e-6)
        hr = dh / th
        ar = (dw / dh) / max(tw / th, 1e-6)
        if not (self.cfg["min_height_ratio"] <= hr <= self.cfg["max_height_ratio"]):
            return (False, f"height ratio {hr:.2f} outside "
                           f"[{self.cfg['min_height_ratio']}, "
                           f"{self.cfg['max_height_ratio']}]"), hr
        lim = self.cfg["max_aspect_ratio_change"]
        if not (1.0 / lim <= ar <= lim):
            return (False, f"aspect change {ar:.2f} outside [1/{lim}, {lim}]"), hr
        return (True, None), hr

    def _court(self, track, det, court):
        """Court gate. Disabled - not failed - when the homography is unavailable."""
        if court is None or not court.valid or track.court_xy is None:
            return (True, None), None
        c = court.image_to_court(det.foot_xy)
        if c is None:
            return (True, None), None
        d = float(np.hypot(c[0] - track.court_xy[0], c[1] - track.court_xy[1]))
        thr = self.cfg["max_court_distance_m"]
        return (d <= thr, None if d <= thr else f"court dist {d:.2f} m > {thr} m"), d

    def _staleness(self, track):
        n = getattr(track, "frames_since_real_detection", track.time_since_update)
        thr = self._max_stale
        return n <= thr, None if n <= thr else f"{n} frames since real detection > {thr}"

    def _eligible_track(self, track):
        if self.cfg["confirmed_tracks_only"]:
            if track.state not in (TrackState.CONFIRMED, TrackState.LOST):
                return False, f"track state {track.state.value} not confirmed/lost"
            if track.hits < 3:
                return False, "track never confirmed"
        # a track the player filter judges a non-player must never be revived into one
        if getattr(track, "_is_player", False) is False and track.player_score < \
                self.pf_cfg["demote_threshold"]:
            return False, (f"non-player track (score {track.player_score:.2f} < "
                           f"{self.pf_cfg['demote_threshold']})")
        return True, None

    # ------------------------------------------------------------------------ evaluate
    def evaluate(self, track, det: Detection, court, same_shot: bool) -> RecoveryDecision:
        detail = {}

        ok, why = self._eligible_track(track)
        if not ok:
            return RecoveryDecision(False, 0.0, "track_eligibility", {"reason": why})

        if self.cfg["block_across_cuts"] and not same_shot:
            return RecoveryDecision(False, 0.0, "shot_boundary",
                                    {"reason": "candidate is in a different shot"})

        ok, why = self._confidence_band(det)
        if not ok:
            return RecoveryDecision(False, 0.0, "confidence_band", {"reason": why})

        ok, why = self._staleness(track)
        if not ok:
            return RecoveryDecision(False, 0.0, "staleness", {"reason": why})

        (ok, why), iou = self._iou(track, det)
        detail["iou"] = round(iou, 4)
        if not ok:
            return RecoveryDecision(False, 0.0, "iou", {"reason": why, **detail})

        (ok, why), cd = self._center_distance(track, det)
        detail["center_distance_h"] = round(cd, 4)
        if not ok:
            return RecoveryDecision(False, 0.0, "center_distance", {"reason": why, **detail})

        (ok, why), hr = self._geometry(track, det)
        detail["height_ratio"] = round(hr, 4)
        if not ok:
            return RecoveryDecision(False, 0.0, "geometry", {"reason": why, **detail})

        (ok, why), court_d = self._court(track, det, court)
        detail["court_distance_m"] = None if court_d is None else round(court_d, 4)
        detail["court_gate_active"] = court_d is not None
        if not ok:
            return RecoveryDecision(False, 0.0, "court_distance", {"reason": why, **detail})

        # Recovery confidence: how strongly the CONTEXT supports the claim, which is a
        # different quantity from the detector's confidence and is reported separately.
        # Each term is 1.0 when perfect and decays to 0; the product keeps any single
        # weak signal from being outvoted.
        iou_term = min(iou / max(self.cfg["min_iou_with_prediction"], 1e-6), 1.0) ** 0.5
        dist_term = 1.0 - min(cd / max(self.cfg["max_center_distance_h"], 1e-6), 1.0)
        geo_term = 1.0 - min(abs(np.log(max(hr, 1e-6))) / abs(np.log(
            self.cfg["max_height_ratio"])), 1.0)
        terms = [max(iou_term, 1e-3), max(dist_term, 1e-3), max(geo_term, 1e-3)]
        if court_d is not None:
            terms.append(max(1.0 - min(court_d / self.cfg["max_court_distance_m"], 1.0),
                             1e-3))
        rc = float(np.prod(terms) ** (1.0 / len(terms)))
        detail["terms"] = {"iou": round(iou_term, 3), "distance": round(dist_term, 3),
                           "geometry": round(geo_term, 3)}
        return RecoveryDecision(True, round(rc, 4), None, detail)

    def score_only(self, track, det: Detection, court):
        """
        Association score for a (track, candidate) pair with NO gating.

        Used by the ambiguity check to ask how well a candidate fits OTHER tracks. It
        must ignore the gates: a rival track that fails a gate can still be close enough
        to make the assignment a coin flip, and gating it out first would hide exactly
        the ambiguity being looked for.
        """
        iou = float(iou_matrix([track.bbox], [det.bbox_xyxy])[0, 0])
        tx1, ty1, tx2, ty2 = track.bbox
        dx1, dy1, dx2, dy2 = det.bbox_xyxy
        h = max(ty2 - ty1, 1e-6)
        tc = ((tx1 + tx2) / 2, (ty1 + ty2) / 2)
        dc = ((dx1 + dx2) / 2, (dy1 + dy2) / 2)
        d = float(np.hypot(tc[0] - dc[0], tc[1] - dc[1])) / h
        dist_term = 1.0 - min(d / max(self.cfg["max_center_distance_h"], 1e-6), 1.0)
        return float(0.5 * iou + 0.5 * dist_term)

    def check_ambiguity(self, track, det: Detection, court, rivals):
        """
        STEP 4 — refuse a recovery that two tracks explain almost equally well.

        Returns (ok, detail). `rivals` are the other live tracks that could plausibly
        own this candidate. When the best and runner-up scores sit within
        min_score_margin the assignment is a coin flip; the recovery is refused, the
        track stays `predicted`, and normal tracker behaviour is preserved. Nothing is
        forced.
        """
        if not self.cfg.get("ambiguity_rejection", False):
            return True, {}
        best = self.score_only(track, det, court)
        scores = [(self.score_only(r, det, court), r.track_id) for r in rivals
                  if r.track_id != track.track_id]
        if not scores:
            return True, {"best_score": round(best, 4), "second_best_score": None,
                          "score_margin": None}
        second, second_id = max(scores)
        margin = best - second
        detail = {"best_score": round(best, 4),
                  "second_best_score": round(second, 4),
                  "score_margin": round(margin, 4),
                  "runner_up_track_id": int(second_id)}
        if margin < self.cfg["min_score_margin"]:
            return False, detail
        return True, detail
