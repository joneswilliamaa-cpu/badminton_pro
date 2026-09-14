"""
The STABLE / GLOBAL PLAYER IDENTITY layer.

WHERE THIS SITS, AND WHY IT SITS THERE

    Person detection -> ByteTrack -> track lifecycle -> [THIS MODULE] -> stable_player_id

    Identity decisions live ABOVE the tracker and never inside it. The tracker's job is
    frame-to-frame association under a motion model; identity's job is deciding whether
    two DIFFERENT tracker ids are the same physical person. Burying the second inside the
    first is how a tracker starts silently merging players to make its own metrics look
    better, and it makes the identity policy impossible to evaluate on its own.

THREE IDS, THREE MEANINGS, NEVER ALIASED
    track_id           the tracker's. Short-lived; dies on fragmentation or a cut.
    stable_player_id   survives fragmentation WITHIN a session when the evidence supports
                       it. Never simply copied from track_id.
    global_player_id   survives shot boundaries and videos. Requires stronger evidence
                       than this project has, so it is **always null** under the shipped
                       configuration - see `GlobalIdentityPolicy`.

THE FAILURE DIRECTION IS CHOSEN ON PURPOSE
    A false MERGE credits one player's movement to another and corrupts every downstream
    statistic. A false SPLIT costs continuity and is visible as two ids for one person.
    Every ambiguous case therefore resolves to a NEW identity, and the assignment supports
    outright rejection rather than being forced onto its best candidate.
"""
from __future__ import annotations

import collections
import json
import math
import os
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from .cross_shot import (BOUNDARY_DISSOLVE, BOUNDARY_HARD_CUT, BOUNDARY_NONE,
                         CourtProfile, CrossShotPolicy, GapEvidence,
                         SRC_CROSS_SHOT_COURT_MATCH, SRC_CROSS_SHOT_REJECTED,
                         XR_NO_CANDIDATE, XS_AMBIGUOUS, XS_CANDIDATE,
                         XS_MATCHED, XS_NEW, describe_gap)
from .evidence import (AMBIGUOUS, COMPONENTS, IDENTITY_SOURCES, MATCH_EXISTING_STABLE_ID,
                       NEW_STABLE_ID, NO_CANDIDATE, SRC_AMBIGUOUS, SRC_MULTI_EVIDENCE,
                       SRC_NEW_IDENTITY, SRC_TEMPORAL_SPATIAL, SRC_TRACK_CONTINUITY,
                       SRC_UNKNOWN,
                       STATUS_ACTIVE, STATUS_AMBIGUOUS, STATUS_CLOSED, STATUS_LOST,
                       STATUS_MATCHED, STATUS_NEW, IdentityEvidence,
                       TrackIdentityProfile, score_pair)

MODEL_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "identity_model.json")

# Shot transition kinds the policy distinguishes. A boundary is not automatically a new
# player, but it IS a different evidence regime.
TRANSITION_NONE = "CONTINUOUS_SHOT"
TRANSITION_HARD_CUT = "HARD_CUT"
TRANSITION_DISSOLVE = "DISSOLVE_OR_WIPE"
TRANSITIONS = (TRANSITION_NONE, TRANSITION_HARD_CUT, TRANSITION_DISSOLVE)


class IdentityModel:
    """The locked continuity model. Loading is strict, for the same reason the pose
    quality gate's is: a model running on undocumented numbers still assigns identities."""

    __slots__ = ("raw", "temporal", "kernels", "weights", "decision", "lock", "path",
                 "profile")

    def __init__(self, doc: dict, path: str = ""):
        self.raw, self.path = doc, path
        self.lock = doc.get("decision_lock") or {}
        if not self.lock.get("locked"):
            raise ValueError(f"{path or 'identity_model'}: decision_lock.locked is not "
                             f"true - an unlocked model must not assign identities")
        if self.lock.get("frozen_test_used_for_selection") is not False:
            raise ValueError(f"{path or 'identity_model'}: the lock does not assert the "
                             f"frozen test was excluded from selection")
        self.temporal = doc["temporal"]
        self.kernels = doc["kernels"]
        self.weights = doc["weights"]
        self.decision = doc["decision"]
        self.profile = doc.get("weight_profile")

    @classmethod
    def load(cls, path: str = MODEL_PATH) -> "IdentityModel":
        with open(path, encoding="utf-8") as f:
            return cls(json.load(f), path)

    def as_dict(self) -> dict:
        return {"weight_profile": self.profile, "temporal": self.temporal,
                "kernels": self.kernels, "weights": self.weights,
                "decision": self.decision,
                "locked_at": self.lock.get("locked_at"),
                "development_videos": self.lock.get("development_videos"),
                "frozen_test_video": self.lock.get("frozen_test_video")}


class GlobalIdentityPolicy:
    """
    Whether a `global_player_id` may be emitted at all.

    Shipped DISABLED, and the reason is a measurement rather than caution: the frozen
    56-episode corpus contains **zero** cross-shot episodes, because the candidate
    generator that produced it required the two tracks to share a shot id. So the
    cross-shot behaviour of any global identity rule is entirely unmeasured, and STEP 12's
    requirement G1 fails outright. `global_player_id` is null.
    """

    def __init__(self, cfg: dict):
        self.enabled = bool(cfg.get("enabled", False))
        self.require_appearance = bool(cfg.get("require_appearance", True))
        self.min_profile_observations = int(cfg.get("minimum_profile_observations", 20))
        self.min_profile_quality = float(cfg.get("minimum_profile_quality", 0.8))
        self.ambiguity_margin = float(cfg.get("ambiguity_margin", 0.25))
        self.max_time_gap_seconds = float(cfg.get("max_time_gap_seconds", 10.0))
        self.cross_video_enabled = bool(cfg.get("cross_video_enabled", False))
        self.blocked_reason = None
        if not self.enabled:
            self.blocked_reason = "GLOBAL_IDENTITY_DISABLED"

    def assign(self, *_args, **_kwargs) -> Tuple[None, str]:
        """Always null under the shipped configuration. Never guesses."""
        return None, (self.blocked_reason or "INSUFFICIENT_EVIDENCE")


class StableIdentity:
    """One physical player, as far as the evidence supports. The state machine's node."""

    __slots__ = ("stable_id", "index", "state", "track_ids", "profile",
                 "last_seen_frame", "last_shot_id", "created_frame", "match_count",
                 "last_score")

    def __init__(self, stable_id: str, index: int, profile: TrackIdentityProfile,
                 frame: int, shot_id: int):
        self.stable_id = stable_id
        self.index = index
        self.state = STATUS_NEW
        self.track_ids = [int(profile.track_id)]
        self.profile = profile
        self.created_frame = int(frame)
        self.last_seen_frame = int(frame)
        self.last_shot_id = int(shot_id)
        self.match_count = 0
        self.last_score = None


class StableIdentityManager:
    """
    Streaming identity assignment. One instance per video.

    BOUNDED BY CONSTRUCTION. Closed identities are retired once they fall outside the
    continuation window, and `max_retained_identities` caps the pool regardless. Profiles
    hold a rolling window of boxes and court positions, never every crop. Memory is
    therefore a function of the number of players on court, not of video length.
    """

    def __init__(self, cfg: dict, video_id: str, fps: float, model: IdentityModel,
                 embedder=None):
        self.cfg = cfg
        self.video_id = video_id
        self.fps = float(fps) or 30.0
        self.model = model
        self.embedder = embedder
        self.reliability = dict(cfg.get("reliability", {}))
        self.cand_cfg = dict(cfg.get("candidates", {}))
        self.shot_cfg = dict(cfg.get("across_shot_boundary", {}))
        self.global_policy = GlobalIdentityPolicy(cfg.get("global_identity", {}))
        self.max_retained = int(cfg.get("max_retained_identities", 32))
        # ---- CROSS-SHOT: a SECOND candidate path, not a second identity system.
        # It ships DISABLED with null thresholds, so `usable` is False and every branch
        # guarded by it is dead code at runtime. That is what makes "same-shot output is
        # byte-identical with cross_shot off" a structural property rather than a hope.
        self.same_shot_enabled = bool(
            dict(cfg.get("same_shot", {})).get("enabled", True))
        self.cross_shot = CrossShotPolicy(cfg.get("cross_shot"))
        self.cross_shot_events: collections.deque = collections.deque(
            maxlen=int(cfg.get("event_log_capacity", 512)))
        self.cross_shot_pairs_considered = 0
        self.cross_shot_pairs_accepted = 0
        self.cross_shot_rejections = collections.Counter()

        self.identities: Dict[str, StableIdentity] = {}
        self.by_track: Dict[int, str] = {}
        self.profiles: Dict[int, TrackIdentityProfile] = {}
        self._next_index = 1
        self.frame_index = -1
        # ---- DIAGNOSTIC LOGS, BOUNDED. These grow with the number of track births, not
        # with frame count, but "grows more slowly" is not "bounded": a long broadcast
        # produces thousands of births and the soak measured the drift. The retained
        # window is a deque and the TRUE totals are kept as counters, so `stats()` still
        # reports how many events really happened while memory stays flat.
        #
        # 512 is comfortably more than any per-frame lookup needs - `record_for` only
        # ever reads back an event from the CURRENT frame - and more than any reporting
        # consumer slices.
        self.event_log_capacity = int(cfg.get("event_log_capacity", 512))
        self.events: collections.deque = collections.deque(
            maxlen=self.event_log_capacity)
        self.events_recorded = 0
        self.counts = collections.Counter()
        self._last_transition = TRANSITION_NONE
        # Bounded history of camera transitions. A track becomes ELIGIBLE for identity
        # several frames after it is born - it needs reliable observations first - so by
        # the time the assignment runs, "was there a cut?" is a question about the GAP,
        # not about the current frame. Keeping only the recent window keeps this bounded.
        self._boundaries: collections.deque = collections.deque(maxlen=256)
        self._dissolves: collections.deque = collections.deque(maxlen=256)

    # ------------------------------------------------------------------ helpers
    def _new_stable_id(self) -> str:
        sid = f"{self.video_id}_player_{self._next_index:02d}"
        self._next_index += 1
        return sid

    def _reliable(self, detection_source, confirmed, bbox) -> Tuple[bool, Optional[str]]:
        w = float(bbox[2]) - float(bbox[0])
        h = float(bbox[3]) - float(bbox[1])
        return TrackIdentityProfile.observation_is_reliable(
            detection_source, confirmed, (w, h), self.reliability)

    # ------------------------------------------------------------------- ingest
    def update(self, frame_index: int, tracks: Sequence, court_valid: bool,
               shot_id: int, is_shot_boundary: bool = False,
               is_dissolve: bool = False) -> Dict[int, dict]:
        """
        One frame. Returns `{track_id: identity_record}` for every supplied track.

        The record is what the schema publishes. A track that is not eligible for identity
        still gets a record - with `stable_player_id: null` and a reason - because
        "not eligible" and "no answer" are different facts.
        """
        self.frame_index = int(frame_index)
        transition = (TRANSITION_DISSOLVE if is_dissolve else
                      TRANSITION_HARD_CUT if is_shot_boundary else TRANSITION_NONE)
        self._last_transition = transition
        if is_shot_boundary:
            self._boundaries.append(self.frame_index)
        if is_dissolve:
            self._dissolves.append(self.frame_index)

        live = set()
        births: List[TrackIdentityProfile] = []
        for t in tracks:
            tid = int(t.track_id)
            live.add(tid)
            confirmed = getattr(t.state, "value", str(t.state)) == "confirmed"
            bbox = [float(v) for v in t.bbox]
            src = getattr(t, "detection_source", "")
            ok, _why = self._reliable(src, confirmed, bbox)
            prof = self.profiles.get(tid)
            if prof is None:
                prof = TrackIdentityProfile(
                    track_id=tid, start_frame=self.frame_index,
                    shot_id_at_start=int(shot_id),
                    court_valid_at_start=bool(court_valid),
                    max_history=int(self.cfg.get("profile_history", 16)))
                self.profiles[tid] = prof
            prof.shot_id_at_end = int(shot_id)
            prof.court_valid_at_end = bool(court_valid)
            if confirmed:
                prof.confirmed_observation_count += 1
            prof.add(self.frame_index, bbox, getattr(t, "court_xy", None),
                     t.velocity_mps(self.fps) if hasattr(t, "velocity_mps") else None,
                     src, ok, court_valid=bool(court_valid))
            if (tid not in self.by_track and confirmed
                    and prof.usable_for_identity(self.reliability)):
                births.append(prof)

        # ---- retire identities whose tracks are gone and whose window has closed
        self._retire(live)

        # ---- assign the newly eligible tracks, one-to-one against eligible candidates
        if births:
            self._assign(births, shot_id, transition)

        # ---- refresh the live identities' state
        for tid in live:
            sid = self.by_track.get(tid)
            if sid is None:
                continue
            ident = self.identities[sid]
            ident.last_seen_frame = self.frame_index
            ident.last_shot_id = int(shot_id)
            if ident.state in (STATUS_NEW, STATUS_LOST, STATUS_MATCHED):
                ident.state = STATUS_ACTIVE if ident.state != STATUS_MATCHED \
                    else STATUS_MATCHED
            ident.profile = self.profiles[tid]

        return {int(t.track_id): self.record_for(int(t.track_id), t)
                for t in tracks}

    # -------------------------------------------------------- candidate generation
    def _eligible_candidates(self, prof: TrackIdentityProfile, shot_id: int,
                             transition: str) -> List[StableIdentity]:
        """
        STEP 8. Only RECENTLY ENDED identities, never the whole history of the video.

        Eligibility is temporal, shot-based and quality-based. An identity whose track is
        still live is excluded outright: a live track cannot also be the thing a new track
        is a continuation of, and allowing it is how one player becomes two ids for the
        same instant.
        """
        max_gap = int(self.model.temporal["max_gap_frames"])
        min_gap = int(self.model.temporal["min_gap_frames"])
        allow_cross_shot = bool(self.shot_cfg.get("enabled", False))
        out = []
        for ident in self.identities.values():
            if ident.state == STATUS_CLOSED:
                continue
            last_tid = ident.track_ids[-1]
            if last_tid == prof.track_id:
                continue
            if any(t in self.by_track and self.by_track[t] == ident.stable_id
                   and t in self.profiles and self.profiles[t].end_frame
                   == self.frame_index for t in ident.track_ids):
                continue                        # its track is live THIS frame
            gap = prof.start_frame - ident.last_seen_frame
            if not (min_gap <= gap <= max_gap):
                continue
            if ident.last_shot_id != shot_id and not allow_cross_shot:
                continue
            if not ident.profile.usable_for_identity(self.reliability):
                continue
            if (ident.profile.evidence_quality(self.reliability)
                    < float(self.cand_cfg.get("min_profile_quality", 0.0))):
                continue
            out.append(ident)
        return out

    def _features(self, ident: StableIdentity, prof: TrackIdentityProfile,
                  shot_id: int) -> dict:
        old = ident.profile
        gap = prof.start_frame - ident.last_seen_frame
        f = {"gap_frames": gap, "same_shot": ident.last_shot_id == shot_id,
             "court_distance_m": None, "prediction_distance_h": None,
             "prediction_distance_px": None, "bbox_height_ratio": None,
             "motion_cosine": None, "appearance_similarity": None,
             "pose_similarity": None,
             "court_valid_both_ends": bool(old.court_valid_at_end
                                           and prof.court_valid_at_start)}
        if old.court_position_history and prof.court_position_history:
            a = old.court_position_history[-1]
            b = prof.court_position_history[0]
            if old.court_valid_at_end and prof.court_valid_at_start:
                f["court_distance_m"] = float(math.dist(a, b))
        if old.representative_boxes and prof.representative_boxes:
            ob, nb = old.representative_boxes[-1], prof.representative_boxes[0]
            oh = max(ob[3] - ob[1], 1e-6)
            nh = max(nb[3] - nb[1], 1e-6)
            f["bbox_height_ratio"] = nh / oh
            d = math.dist(((ob[0] + ob[2]) / 2.0, (ob[1] + ob[3]) / 2.0),
                          ((nb[0] + nb[2]) / 2.0, (nb[1] + nb[3]) / 2.0))
            f["prediction_distance_px"] = d
            f["prediction_distance_h"] = d / oh
        if (self.embedder is not None and self.embedder.influences_decision
                and old.appearance_embedding is not None
                and prof.appearance_embedding is not None):
            from .appearance import cosine
            f["appearance_similarity"] = cosine(old.appearance_embedding,
                                                prof.appearance_embedding)
        return f

    # ------------------------------------------------- STEP 9 one-to-one assignment
    def _assign(self, births: List[TrackIdentityProfile], shot_id: int,
                transition: str):
        """
        A cost matrix and a one-to-one assignment WITH REJECTION.

        Independent greedy matching lets two new tracks both claim the same old identity;
        that is a duplicate identity in one frame, which is exactly the failure this whole
        layer exists to prevent. The Hungarian solution is computed over the pairs that
        clear the score threshold, and any pair that does not clear it is never in the
        matrix at all - so a weak best candidate produces a NEW identity rather than a
        forced match.
        """
        cands: List[StableIdentity] = []
        for prof in births:
            for c in self._eligible_candidates(prof, shot_id, transition):
                if c not in cands:
                    cands.append(c)

        thr = float(self.model.decision["min_match_score"])
        margin = float(self.model.decision["ambiguity_margin"])
        n, m = len(births), len(cands)
        scores = np.full((n, m), np.nan)
        evidence: Dict[Tuple[int, int], IdentityEvidence] = {}
        gates: Dict[Tuple[int, int], Optional[str]] = {}

        for i, prof in enumerate(births):
            for j, ident in enumerate(cands):
                if ident not in self._eligible_candidates(prof, shot_id, transition):
                    continue
                feat = self._features(ident, prof, shot_id)
                ev = score_pair(feat, {"temporal": self.model.temporal,
                                       "kernels": self.model.kernels})
                gate = self._shot_gate(ident, prof, shot_id, transition, ev)
                gates[(i, j)] = gate
                evidence[(i, j)] = ev
                if gate is not None:
                    continue
                s, _meta = ev.combine(self.model.weights)
                if s is not None:
                    scores[i, j] = s

        used_old, results = set(), {}
        pairs = []
        xs_result: Dict[int, tuple] = {}
        if n and m:
            valid = np.where(np.isfinite(scores) & (scores >= thr))
            if len(valid[0]):
                cost = np.full((n, m), 1e6)
                for i, j in zip(*valid):
                    cost[i, j] = 1.0 - scores[i, j]
                try:
                    from scipy.optimize import linear_sum_assignment
                    ri, ci = linear_sum_assignment(cost)
                except ImportError:                                  # pragma: no cover
                    ri, ci = _greedy_one_to_one(cost)
                for i, j in zip(ri, ci):
                    if cost[i, j] < 1e5:
                        pairs.append((int(i), int(j)))

        # ---- STEP 3/7: the cross-shot path, run ONCE over the whole board.
        #
        # It runs here, after the same-shot solver has decided but before any new id is
        # minted, so that (a) it never competes for an identity the same-shot path just
        # took, and (b) a track it matches is never given a new id first and rewritten
        # afterwards. It is a single global assignment over all still-unresolved births
        # against all cross-shot-eligible identities - never a per-track greedy loop.
        if self.cross_shot.usable:
            claimed = {cands[j].stable_id for _i, j in pairs}
            unresolved = [i for i in range(n)
                          if not any(ii == i for ii, _jj in pairs)]
            xs_result = self._cross_shot_assignment(births, unresolved, shot_id, claimed)

        for i, prof in enumerate(births):
            j = next((jj for ii, jj in pairs if ii == i), None)
            row = scores[i]
            finite = np.where(np.isfinite(row))[0]
            ranked = sorted(finite, key=lambda k: -row[k])
            best = row[ranked[0]] if len(ranked) else None
            second = row[ranked[1]] if len(ranked) > 1 else None
            ambiguous = (best is not None and second is not None
                         and (best - second) < margin and best >= thr)

            if ambiguous:
                outcome, sid, src = AMBIGUOUS, None, SRC_AMBIGUOUS
            elif j is not None and j not in used_old:
                used_old.add(j)
                ident = cands[j]
                ident.track_ids.append(int(prof.track_id))
                ident.state = STATUS_MATCHED
                ident.match_count += 1
                ident.last_score = float(row[j])
                ident.profile = prof
                self.by_track[int(prof.track_id)] = ident.stable_id
                outcome, sid = MATCH_EXISTING_STABLE_ID, ident.stable_id
                used = evidence[(i, j)].available()
                src = (SRC_MULTI_EVIDENCE if len([u for u in used
                                                  if u != "shot_context"]) > 1
                       else SRC_TEMPORAL_SPATIAL)
            else:
                outcome, sid, src = (NO_CANDIDATE if m == 0 else NEW_STABLE_ID,
                                     None, SRC_NEW_IDENTITY)
                # The cross-shot path only ever speaks for a track the same-shot path
                # left unresolved, and only when it is fully measured and enabled.
                xs = xs_result.get(i)
                if xs is not None:
                    ident_xs, state_xs, score_xs, reason_xs, n_considered_xs = xs
                    if state_xs == XS_MATCHED and ident_xs is not None:
                        ident_xs.track_ids.append(int(prof.track_id))
                        ident_xs.state = STATUS_MATCHED
                        ident_xs.match_count += 1
                        ident_xs.last_score = score_xs
                        ident_xs.profile = prof
                        self.by_track[int(prof.track_id)] = ident_xs.stable_id
                        outcome, sid = MATCH_EXISTING_STABLE_ID, ident_xs.stable_id
                        src, best = SRC_CROSS_SHOT_COURT_MATCH, score_xs
                    elif state_xs == XS_AMBIGUOUS:
                        outcome, src = AMBIGUOUS, SRC_CROSS_SHOT_REJECTED
                    elif n_considered_xs:
                        # At least one real cross-shot candidate was evaluated and
                        # refused. Only then is CROSS_SHOT_REJECTED true; with zero
                        # candidates the source stays NEW_IDENTITY.
                        src = SRC_CROSS_SHOT_REJECTED

            if sid is None:
                sid = self._new_stable_id()
                ident = StableIdentity(sid, self._next_index - 1, prof,
                                       prof.start_frame, shot_id)
                if outcome == AMBIGUOUS:
                    ident.state = STATUS_AMBIGUOUS
                self.identities[sid] = ident
                self.by_track[int(prof.track_id)] = sid

            self.counts[outcome] += 1
            self.events_recorded += 1
            results[int(prof.track_id)] = outcome
            ev_used = evidence.get((i, j)) if j is not None else None
            self.events.append({
                "frame_index": self.frame_index,
                "new_track_id": int(prof.track_id),
                "stable_player_id": sid,
                "outcome": outcome,
                "identity_source": src,
                # Which path decided. On a cross-shot decision the runner-up, margin and
                # candidate counts below describe the SAME-SHOT board, which was empty or
                # non-matching by construction - the cross-shot detail for this pair is
                # in `cross_shot_events`. Saying which path spoke keeps the two readable
                # apart instead of leaving a reader to infer it from the source string.
                "path": ("cross_shot" if src in (SRC_CROSS_SHOT_COURT_MATCH,
                                                 SRC_CROSS_SHOT_REJECTED)
                         else "same_shot"),
                "identity_score": None if best is None else round(float(best), 4),
                "runner_up_score": None if second is None else round(float(second), 4),
                "score_margin": (None if (best is None or second is None)
                                 else round(float(best - second), 4)),
                "n_candidates": int(len(finite)),
                "n_candidates_considered": m,
                "shot_transition": (self.transition_in_gap(
                    cands[j].last_seen_frame, prof.start_frame) if j is not None
                    else (self.transition_in_gap(
                        min((c.last_seen_frame for c in cands), default=prof.start_frame),
                        prof.start_frame) if cands else transition)),
                "gate": gates.get((i, j)) if j is not None else None,
                "evidence": ev_used.to_dict() if ev_used else None,
            })
        # every candidate nobody took
        for j, ident in enumerate(cands):
            if j not in used_old and ident.state != STATUS_CLOSED:
                ident.state = STATUS_LOST
                self.counts["UNMATCHED_OLD_IDENTITY"] += 1

    # ------------------------------------------------------- STEP 3/5/6/7 cross-shot
    def _court_profile(self, prof: TrackIdentityProfile, tail: bool) -> CourtProfile:
        """
        A `CourtProfile` from this track's COURT-VALID observations only.

        `tail=True` for an ending track (the last positions before the camera left it),
        `tail=False` for a new one (the first positions after it came back). Built from
        `court_valid_positions`, never from `court_position_history`, because the latter
        can contain the tracker's sticky last-known position from frames where the
        homography did not solve.
        """
        pts = prof.court_valid_positions
        frames = prof.court_valid_frames
        if not pts:
            return CourtProfile()
        k = int(self.cfg.get("profile_history", 16))
        if tail:
            pts, frames = pts[-k:], frames[-k:]
        else:
            pts, frames = pts[:k], frames[:k]
        return CourtProfile.from_positions(pts, frames)

    def _cross_shot_candidates(self, prof: TrackIdentityProfile, shot_id: int,
                               claimed: set) -> List[Tuple[StableIdentity, GapEvidence]]:
        """
        STEP 3 - which ended identities may be considered for this new track.

        A candidate must: still be retained, not be live this frame, not have been taken
        by the same-shot solver this frame, have ENDED in a different shot or with a
        camera transition between the two, and sit inside the cross-shot gap window.
        Everything else - the court evidence, the profile sizes, the boundary type - is
        decided by the policy, not here, so that the eligibility rule and the acceptance
        rule stay separable and separately testable.
        """
        out = []
        max_gap = int(self.cross_shot.max_gap_frames)
        for ident in self.identities.values():
            if ident.state == STATUS_CLOSED or ident.stable_id in claimed:
                continue
            if ident.track_ids[-1] == prof.track_id:
                continue
            if any(t in self.by_track and self.by_track[t] == ident.stable_id
                   and t in self.profiles
                   and self.profiles[t].end_frame == self.frame_index
                   for t in ident.track_ids):
                continue                                    # its track is live now
            gap = prof.start_frame - ident.last_seen_frame
            if gap < 1 or gap > max_gap:
                continue
            ev = describe_gap(ident.last_seen_frame, prof.start_frame,
                              self._boundaries, self._dissolves)
            crossed = (ident.last_shot_id != shot_id
                       or ev.boundary_type != BOUNDARY_NONE)
            if not crossed:
                continue                                    # same shot: the other path
            out.append((ident, ev))
        return out

    def _cross_shot_assignment(self, births: List[TrackIdentityProfile],
                               unresolved: Sequence[int], shot_id: int,
                               claimed: set) -> Dict[int, tuple]:
        """
        STEP 7 - one globally consistent one-to-one assignment, with UNMATCHED and
        AMBIGUOUS as real outcomes.

        Returns `{birth_index: (identity_or_None, state, score, reason)}`. Every pair
        that was considered is recorded in `cross_shot_events` whether it was accepted
        or not, because "why did this NOT match?" is the question an operator asks, and
        a rejection with no record is indistinguishable from a pair nobody looked at.
        """
        if not unresolved:
            return {}
        pool: List[StableIdentity] = []
        decisions, gaps = {}, {}
        for i in unresolved:
            prof = births[i]
            for ident, ev in self._cross_shot_candidates(prof, shot_id, claimed):
                if ident not in pool:
                    pool.append(ident)
                    if ident.state not in (STATUS_MATCHED, STATUS_CLOSED):
                        ident.state = XS_CANDIDATE
                j = pool.index(ident)
                d = self.cross_shot.evaluate_pair(
                    self._court_profile(ident.profile, tail=True),
                    self._court_profile(prof, tail=False), ev,
                    new_track_confirmed=True)
                decisions[(i, j)] = d
                gaps[(i, j)] = ev
                self.cross_shot_pairs_considered += 1
                if d.accepted:
                    self.cross_shot_pairs_accepted += 1
                elif d.reason:
                    self.cross_shot_rejections[d.reason] += 1
                self.cross_shot_events.append({
                    "frame_index": self.frame_index,
                    "new_track_id": int(prof.track_id),
                    "old_stable_player_id": ident.stable_id,
                    "old_track_id": int(ident.track_ids[-1]),
                    **d.to_dict(),
                    "n_boundaries_in_gap": ev.n_boundaries,
                })

        if not pool:
            return {i: (None, XS_NEW, None, XR_NO_CANDIDATE, 0) for i in unresolved}

        # `assign` indexes rows 0..n_new-1, so map birth indices onto a dense range.
        rows = list(unresolved)
        dense = {(rows.index(i), j): d for (i, j), d in decisions.items()}
        solved = self.cross_shot.assign(dense, len(rows), len(pool))
        out = {}
        for r, i in enumerate(rows):
            j, state, score = solved[r]
            reason = None
            if state != XS_MATCHED:
                # Report a reason only when it is UNAMBIGUOUS: no candidates at all, or
                # every candidate rejected for the same cause. Picking the first of
                # several different reasons would name one arbitrarily and read as the
                # explanation; the full per-pair detail is in `cross_shot_events`.
                mine = [d for (ii, _jj), d in decisions.items() if ii == i]
                if not mine:
                    reason = XR_NO_CANDIDATE
                else:
                    causes = {d.reason for d in mine}
                    reason = causes.pop() if len(causes) == 1 else None
            # `n_considered` is published separately from `reason` because ABSENCE and
            # REJECTION are different facts. Zero candidates means the cross-shot path
            # had nothing to say about this track - it is simply a new identity - and
            # reporting that as CROSS_SHOT_REJECTED would claim a refusal that never
            # happened. The A/B caught exactly this on a clip with no camera cuts.
            n_considered = sum(1 for (ii, _jj) in decisions if ii == i)
            out[i] = (None if j is None else pool[j], state, score, reason,
                      n_considered)
        return out

    def transition_in_gap(self, from_frame: int, to_frame: int) -> str:
        """
        The strongest camera transition anywhere in (from_frame, to_frame].

        Asked about the GAP, not about the current frame. A track needs several reliable
        observations before it is eligible for identity, so by the time the assignment
        runs the cut that separated the two tracks is already several frames in the past -
        and a policy that only looked at `is_shot_boundary` on the assignment frame would
        walk an identity straight through a replay.
        """
        lo, hi = int(from_frame), int(to_frame)
        if any(lo < d <= hi for d in self._dissolves):
            return TRANSITION_DISSOLVE
        if any(lo < b <= hi for b in self._boundaries):
            return TRANSITION_HARD_CUT
        return TRANSITION_NONE

    def _shot_gate(self, ident, prof, shot_id, transition, ev) -> Optional[str]:
        """
        STEP 10. A shot boundary is not automatically a new player, but it IS a different
        evidence regime, and by default identity does not cross one.

        Replays, crowd shots, graphics and close-ups all arrive as boundaries; carrying an
        identity through one without appearance evidence would be asserting continuity
        across footage that may not even show the match.
        """
        in_gap = self.transition_in_gap(ident.last_seen_frame, prof.start_frame)
        crossed = (ident.last_shot_id != shot_id) or in_gap != TRANSITION_NONE
        if not crossed:
            return None
        if not bool(self.shot_cfg.get("enabled", False)):
            return "ACROSS_SHOT_BOUNDARY_DISABLED"
        # A graphic wipe or dissolve is checked FIRST and independently of the score: it
        # is a statement about what the camera was showing, and no amount of geometric
        # agreement makes a replay the same instant of play.
        if in_gap == TRANSITION_DISSOLVE and not bool(
                self.shot_cfg.get("allow_dissolve", False)):
            return "ACROSS_DISSOLVE_DISABLED"
        gap_s = (prof.start_frame - ident.last_seen_frame) / max(self.fps, 1e-6)
        if gap_s > float(self.shot_cfg.get("max_gap_seconds", 2.0)):
            return "ACROSS_SHOT_GAP_TOO_LONG"
        if bool(self.shot_cfg.get("require_appearance", True)) and ev.appearance is None:
            return "ACROSS_SHOT_REQUIRES_APPEARANCE"
        s, _ = ev.combine(self.model.weights)
        if s is None or s < float(self.shot_cfg.get("minimum_match_score", 0.8)):
            return "ACROSS_SHOT_SCORE_BELOW_MINIMUM"
        return None

    # ------------------------------------------------------------------- retiring
    def _retire(self, live: set):
        max_gap = int(self.model.temporal["max_gap_frames"])
        if self.cross_shot.usable:
            # An identity has to outlive the LONGER of the two windows, or the
            # cross-shot path would be looking for candidates that were already retired.
            # `max_retained_identities` still caps the pool, so this widens the time
            # window without unbounding the memory.
            max_gap = max(max_gap, int(self.cross_shot.max_gap_frames))
        for sid, ident in list(self.identities.items()):
            if any(t in live for t in ident.track_ids):
                continue
            if self.frame_index - ident.last_seen_frame > max_gap:
                ident.state = STATUS_CLOSED
        # bounded pool regardless of what the window says
        closed = [i for i in self.identities.values() if i.state == STATUS_CLOSED]
        if len(self.identities) > self.max_retained and closed:
            closed.sort(key=lambda i: i.last_seen_frame)
            for ident in closed[:len(self.identities) - self.max_retained]:
                self.identities.pop(ident.stable_id, None)
                for t in ident.track_ids:
                    self.by_track.pop(t, None)
                    self.profiles.pop(t, None)

        # ---- DEAD TRACK BOOKKEEPING. This is the part that actually bounds memory on a
        # long video, and it was measured rather than assumed.
        #
        # The previous rule dropped a profile only when its track was absent from
        # `by_track`. But a track that was ever given a stable id stays in `by_track` for
        # as long as its identity lives, so on footage where the same few identities
        # absorb thousands of successive tracks NOTHING was ever dropped. A 54,000-frame
        # soak (scripts/benchmark_cross_shot_memory.py) measured 2,400 retained profiles
        # and +10.4 MB of identity-layer allocation over the second half alone. The four
        # short A/B clips could not have shown it - 180 frames cannot distinguish a
        # bounded structure from one that grows slowly.
        #
        # A dead track is dropped from BOTH maps once it falls outside the continuation
        # window, because past that point no candidate generator can reach it. The live
        # identity keeps its evidence regardless: `ident.profile` holds the object by
        # reference, so removing the dict entry frees the thousands nobody references.
        horizon = self.frame_index - max_gap
        for tid in list(self.profiles):
            if tid in live:
                continue
            prof = self.profiles[tid]
            end = prof.end_frame if prof.end_frame is not None else prof.start_frame
            if tid not in self.by_track or end < horizon:
                self.profiles.pop(tid, None)
        for tid in list(self.by_track):
            if tid in live:
                continue
            prof = self.profiles.get(tid)
            if prof is None:
                self.by_track.pop(tid, None)

    # --------------------------------------------------------------- the record
    def record_for(self, track_id: int, track=None) -> dict:
        """
        The additive `identity` value for one player record.

        `identity_score` is NOT called a confidence and NOT called a probability: it is
        the combined evidence score, uncalibrated, and naming it anything else would
        assert a calibration nobody has done. The schema rejects the field name
        `identity_confidence` outright.

        A stable id IS published on a `predicted` frame of a track that already has one.
        That is deliberate and is not the thing the provenance rule forbids: identity is
        a property of the TRACK, and the record already carries `provenance: predicted`
        beside it, so a consumer that wants only observed positions filters on the field
        that means that. What is forbidden - and enforced in `_reliable` and
        `usable_for_identity` - is a predicted observation CREATING or contributing
        EVIDENCE to an identity. A track that has never had a reliable observation can
        never be given one.
        """
        tid = int(track_id)
        sid = self.by_track.get(tid)
        ident = self.identities.get(sid) if sid else None
        gid, gwhy = self.global_policy.assign()
        if ident is None:
            return {
                "stable_player_id": None, "global_player_id": gid,
                "global_player_id_withheld_because": None if gid else gwhy,
                "identity_status": STATUS_NEW, "identity_score": None,
                "identity_source": SRC_UNKNOWN,
                "identity_evidence": {c: None for c in COMPONENTS},
            }
        ev = next((e for e in reversed(self.events) if e["new_track_id"] == tid), None)
        assigned_this_frame = bool(ev and ev["frame_index"] == self.frame_index)
        if assigned_this_frame:
            source = ev["identity_source"]
            score = ev["identity_score"]
            evidence = ev["evidence"] or {c: None for c in COMPONENTS}
            state = ident.state
        else:
            # The identity persists because the TRACKER's own association held; no
            # identity-layer decision was made on this frame, so none is claimed.
            source = SRC_TRACK_CONTINUITY
            score = None
            evidence = {c: None for c in COMPONENTS}
            state = STATUS_ACTIVE if ident.last_seen_frame == self.frame_index \
                else ident.state
        return {
            "stable_player_id": sid,
            "global_player_id": gid,
            "global_player_id_withheld_because": None if gid else gwhy,
            "identity_status": state,
            "identity_score": score,
            "identity_source": source,
            "identity_evidence": evidence,
        }

    def created_from_reliable_evidence(self, track_id: int) -> Optional[bool]:
        """True when this track's identity rests on real detector observations."""
        sid = self.by_track.get(int(track_id))
        if sid is None:
            return None
        prof = self.profiles.get(int(track_id))
        return bool(prof and prof.usable_for_identity(self.reliability))

    # ------------------------------------------------------------------- stats
    def stats(self) -> dict:
        return {
            "video_id": self.video_id,
            "stable_identities_created": self._next_index - 1,
            "identities_retained": len(self.identities),
            "tracks_with_an_identity": len(self.by_track),
            "assignment_outcomes": {k: int(v) for k, v in sorted(self.counts.items())},
            # TRUE total, from a counter. `events` is a bounded deque holding only the
            # most recent `event_log_capacity`, so its length would under-report on a
            # long video - which is exactly the kind of quietly-wrong number this
            # codebase keeps finding.
            "events": int(self.events_recorded),
            "events_retained_in_log": len(self.events),
            "model": self.model.as_dict(),
            "global_identity": {
                "enabled": self.global_policy.enabled,
                "emitted": 0,
                "withheld_because": self.global_policy.blocked_reason
                or "INSUFFICIENT_EVIDENCE",
            },
            "appearance": (self.embedder.meta() if self.embedder is not None
                           else {"mode": "disabled"}),
            "same_shot": {"enabled": self.same_shot_enabled},
            "cross_shot": {
                **self.cross_shot.to_dict(),
                "pairs_considered": int(self.cross_shot_pairs_considered),
                "pairs_accepted": int(self.cross_shot_pairs_accepted),
                "rejection_reasons": {k: int(v) for k, v
                                      in sorted(self.cross_shot_rejections.items())},
                "pairs_retained_in_log": len(self.cross_shot_events),
            },
            "memory": {
                "profiles_held": len(self.profiles),
                "tracks_indexed": len(self.by_track),
                "max_retained_identities": self.max_retained,
                "profile_history_cap": int(self.cfg.get("profile_history", 16)),
                "event_log_capacity": self.event_log_capacity,
                # Measured, not asserted: scripts/benchmark_cross_shot_memory.py drives
                # 54,000 frames with tracks churning across cuts and checks that these
                # structures stop growing. Before the retirement fix it reached 2,400
                # profiles; the four short A/B clips were far too short to reveal it.
                "bounded": True,
            },
        }


def _greedy_one_to_one(cost):                                        # pragma: no cover
    """Fallback when scipy is absent. Still one-to-one - never independent greedy."""
    n, m = cost.shape
    pairs = sorted(((cost[i, j], i, j) for i in range(n) for j in range(m)))
    ri, ci, ui, uj = [], [], set(), set()
    for _c, i, j in pairs:
        if i in ui or j in uj:
            continue
        ui.add(i)
        uj.add(j)
        ri.append(i)
        ci.append(j)
    return np.array(ri, int), np.array(ci, int)
