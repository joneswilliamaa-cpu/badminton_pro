"""
Identity evidence: the interpretable components a continuation decision is made from.

THE ONE RULE THAT SHAPES EVERYTHING HERE
    Missing evidence is UNKNOWN, never zero. A court score of `None` because the
    homography did not validate is a completely different fact from a court score of 0.0
    because the two positions are nine metres apart, and collapsing them is how a system
    starts penalising continuations for the camera looking away. Every component is
    independently nullable, and the combiner takes a weighted mean over the components
    that EXIST rather than over a fixed vector with holes filled in.

WHY THE SCORING LIVES IN ONE MODULE
    The same functions grade the frozen-test episodes offline and the live tracks online.
    A second implementation for evaluation is a second thing that can be right while
    production is wrong, so there isn't one.

WHAT THE MEASUREMENT SAYS ABOUT EACH COMPONENT (56 frozen episodes, see
STABLE_GLOBAL_PLAYER_IDENTITY_REPORT.md)
    court_position   AUC 0.928 - by far the strongest, available on 54% of episodes
    spatial          AUC 0.758 - the tracker's own Kalman prediction vs where the new
                                 track appeared, in player heights
    scale            AUC 0.705
    temporal         AUC 0.244 in the direction the OLD model assumed, i.e. actively
                     ANTI-predictive. See `temporal_prior` for what that does and does
                     not license.
    motion           AUC 0.448 - indistinguishable from chance, kept as a reported
                     component and given zero weight by the calibration
"""
from __future__ import annotations

import dataclasses
import math
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

# ------------------------------------------------------------------ outcome vocabulary
NEW_STABLE_ID = "NEW_STABLE_ID"
MATCH_EXISTING_STABLE_ID = "MATCH_EXISTING_STABLE_ID"
AMBIGUOUS = "AMBIGUOUS"
UNMATCHED_OLD_IDENTITY = "UNMATCHED_OLD_IDENTITY"
UNMATCHED_NEW_TRACK = "UNMATCHED_NEW_TRACK"
NO_CANDIDATE = "NO_CANDIDATE"
ASSIGNMENT_OUTCOMES = (NEW_STABLE_ID, MATCH_EXISTING_STABLE_ID, AMBIGUOUS,
                       UNMATCHED_OLD_IDENTITY, UNMATCHED_NEW_TRACK, NO_CANDIDATE)

# identity_status, as published on the record
STATUS_NEW = "NEW"
STATUS_ACTIVE = "ACTIVE"
STATUS_LOST = "LOST"
STATUS_CANDIDATE = "CANDIDATE_FOR_CONTINUATION"
STATUS_MATCHED = "MATCHED"
STATUS_AMBIGUOUS = "AMBIGUOUS"
STATUS_CLOSED = "CLOSED"
# Cross-shot addition. This module stays the single source of truth for the PUBLISHED
# identity vocabulary - `src/identity/cross_shot.py` imports these names rather than
# redefining the strings, and `perception_schema` mirrors the tuples. A test pins all
# three to agree, which is what stops a new code path from quietly widening the schema.
STATUS_CROSS_SHOT_CANDIDATE = "CROSS_SHOT_CANDIDATE"
IDENTITY_STATES = (STATUS_NEW, STATUS_ACTIVE, STATUS_LOST, STATUS_CANDIDATE,
                   STATUS_MATCHED, STATUS_AMBIGUOUS, STATUS_CLOSED,
                   STATUS_CROSS_SHOT_CANDIDATE)

# identity_source - provenance of the assignment, always published
SRC_TRACK_CONTINUITY = "TRACK_CONTINUITY"
SRC_TEMPORAL_SPATIAL = "TEMPORAL_SPATIAL_MATCH"
SRC_APPEARANCE = "APPEARANCE_MATCH"
SRC_MULTI_EVIDENCE = "MULTI_EVIDENCE_MATCH"
SRC_NEW_IDENTITY = "NEW_IDENTITY"
SRC_AMBIGUOUS = "AMBIGUOUS"
SRC_UNKNOWN = "UNKNOWN"
# Cross-shot additions. `CROSS_SHOT_COURT_MATCH` names the EVIDENCE that carried an
# identity across a camera transition - court-plane geometry and nothing else - so a
# consumer can treat those matches differently from same-shot multi-evidence ones
# without having to infer it. Both are reachable only when the cross-shot policy is
# enabled AND fully measured, which it is not in the shipped configuration.
SRC_CROSS_SHOT_COURT_MATCH = "CROSS_SHOT_COURT_MATCH"
SRC_CROSS_SHOT_REJECTED = "CROSS_SHOT_REJECTED"
IDENTITY_SOURCES = (SRC_TRACK_CONTINUITY, SRC_TEMPORAL_SPATIAL, SRC_APPEARANCE,
                    SRC_MULTI_EVIDENCE, SRC_NEW_IDENTITY, SRC_AMBIGUOUS, SRC_UNKNOWN,
                    SRC_CROSS_SHOT_COURT_MATCH, SRC_CROSS_SHOT_REJECTED)

# The evidence component names, in the order they are published.
COMPONENTS = ("temporal", "spatial", "court_position", "motion", "appearance", "pose",
              "shot_context")


def _f(v, nd=4) -> Optional[float]:
    if v is None:
        return None
    x = float(v)
    return None if not math.isfinite(x) else round(x, nd)


# ------------------------------------------------------------------ scoring kernels
def decay(value: Optional[float], tau: float) -> Optional[float]:
    """exp(-value / tau), or None when the input is unavailable. Never returns 0 for
    'unknown' - that is what `None` is for."""
    if value is None or tau is None or tau <= 0:
        return None
    v = float(value)
    if not math.isfinite(v):
        return None
    return float(math.exp(-max(v, 0.0) / tau))


def scale_score(height_ratio: Optional[float], tau_log: float) -> Optional[float]:
    """A player's apparent height cannot change abruptly. Symmetric in log space, so
    growing by 30% and shrinking by 30% score the same."""
    if height_ratio is None or height_ratio <= 0:
        return None
    return decay(abs(math.log(height_ratio)), tau_log)


def temporal_prior(gap_frames: int, model: dict) -> Optional[float]:
    """
    The temporal component - a PIECEWISE FEASIBILITY PRIOR, not a decay.

    WHY NOT A DECAY. The shipped model used
        exp(-(gap - 1) / (tracker.max_lost_frames / 2))
    which anchors the identity prior to the TRACK SURVIVAL window. Those are different
    quantities: a continuation episode can only exist BECAUSE the gap exceeded what the
    tracker could bridge - otherwise the tracker would have re-associated and no new id
    would have been born. Measured on the frozen episodes, that formula scores every real
    continuation at a median 0.057 while scoring different-player pairs 0.165.

    WHY NOT A FITTED MONOTONE FUNCTION EITHER. On this data `gap` has AUC 0.244 in the
    assumed direction - i.e. LONGER gaps are associated with SAME_PLAYER. That is a
    property of the CANDIDATE GENERATOR, not of identity: short-gap candidates are
    dominated by clutter tracks being born near an ending one, while a genuine
    fragmentation is definitionally long. Fitting a monotone increasing function of gap
    would learn the sampling bias and would invert on any corpus with a different
    candidate policy.

    SO: the honest model is a feasibility window with a flat interior. Inside
    [min_gap, max_gap] the prior is a constant taken from the measured base rate; outside
    it, the episode is infeasible and the score is 0.0 - a real statement ("this gap is
    outside the identity continuity window"), not missing evidence.
    """
    if gap_frames is None:
        return None
    g = int(gap_frames)
    lo, hi = int(model["min_gap_frames"]), int(model["max_gap_frames"])
    if g < lo or g > hi:
        return 0.0
    edge = int(model.get("short_gap_boundary_frames", lo))
    return float(model["short_gap_prior"] if g < edge else model["long_gap_prior"])


# ------------------------------------------------------------------------- evidence
@dataclasses.dataclass
class IdentityEvidence:
    """
    One candidate continuation, scored. Every component is `Optional[float]` in [0, 1].

    `None` means the component could not be computed and is EXCLUDED from the combined
    score. `0.0` means it was computed and says "not the same player".
    """
    temporal: Optional[float] = None
    spatial: Optional[float] = None
    court_position: Optional[float] = None
    motion: Optional[float] = None
    appearance: Optional[float] = None
    pose: Optional[float] = None
    shot_context: Optional[float] = None
    # raw measurements behind the scores, for auditing a decision after the fact
    raw: Dict[str, object] = dataclasses.field(default_factory=dict)

    def available(self) -> List[str]:
        return [c for c in COMPONENTS if getattr(self, c) is not None]

    def missing(self) -> List[str]:
        return [c for c in COMPONENTS if getattr(self, c) is None]

    def to_dict(self) -> dict:
        return {c: _f(getattr(self, c)) for c in COMPONENTS}

    def combine(self, weights: Dict[str, float]) -> Tuple[Optional[float], dict]:
        """
        Weighted mean over the components that EXIST.

        The denominator is the sum of weights of AVAILABLE components, so a missing court
        score widens the uncertainty rather than dragging the score down. `shot_context`
        is excluded here - it is a hard gate applied by the caller, not a term.
        """
        num = den = 0.0
        used = []
        for c in COMPONENTS:
            if c == "shot_context":
                continue
            v = getattr(self, c)
            w = float(weights.get(c, 0.0))
            if v is None or w <= 0.0:
                continue
            num += w * float(v)
            den += w
            used.append(c)
        if den <= 0.0:
            return None, {"components_used": [], "weight_mass": 0.0}
        return num / den, {"components_used": used,
                           "weight_mass": round(den, 4),
                           "weight_mass_share": round(
                               den / max(sum(max(float(weights.get(c, 0.0)), 0.0)
                                             for c in COMPONENTS if c != "shot_context"),
                                         1e-9), 4)}


def score_pair(feat: dict, model: dict) -> IdentityEvidence:
    """
    Build the evidence for one (old identity, new track) pair from measured features.

    `feat` carries only MEASUREMENTS - gap, distances, ratios - and any of them may be
    None. This function never invents one.
    """
    k = model["kernels"]
    ev = IdentityEvidence()
    ev.temporal = temporal_prior(feat.get("gap_frames"), model["temporal"])
    ev.spatial = decay(feat.get("prediction_distance_h"), k["position_tau_h"])
    ev.court_position = decay(feat.get("court_distance_m"), k["court_tau_m"])

    mc = feat.get("motion_cosine")
    ev.motion = None if mc is None else (float(mc) + 1.0) / 2.0

    ev.appearance = feat.get("appearance_similarity")
    ev.pose = feat.get("pose_similarity")

    same_shot = feat.get("same_shot")
    ev.shot_context = None if same_shot is None else (1.0 if same_shot else 0.0)

    # The scale term is folded into `spatial`: both describe "did the box move/change in
    # a way a single player could". Keeping it as its own published component would imply
    # an independence the two do not have.
    sc = scale_score(feat.get("bbox_height_ratio"), k["scale_tau_log"])
    if ev.spatial is not None and sc is not None:
        ev.spatial = float(np.sqrt(ev.spatial * sc))
    elif ev.spatial is None:
        ev.spatial = sc

    ev.raw = {kk: feat.get(kk) for kk in
              ("gap_frames", "prediction_distance_h", "prediction_distance_px",
               "court_distance_m", "bbox_height_ratio", "motion_cosine",
               "same_shot", "n_players_at_birth", "court_valid_both_ends")}
    return ev


# ---------------------------------------------------------------- track profiles
@dataclasses.dataclass
class TrackIdentityProfile:
    """
    What is known about one track, aggregated over its RELIABLE observations only.

    Not the last frame against the first frame. A single crop is one sample of a noisy
    process; a profile is the aggregate the identity layer is entitled to reason about.

    BOUNDED BY CONSTRUCTION. `representative_boxes` and any embedding are rolling
    aggregates with a fixed cap, so memory does not grow with video length - which is a
    correctness property for a streaming pipeline, not just a performance one.
    """
    track_id: int
    start_frame: int
    end_frame: Optional[int] = None
    confirmed_observation_count: int = 0
    reliable_observation_count: int = 0
    representative_boxes: List[List[float]] = dataclasses.field(default_factory=list)
    court_position_history: List[List[float]] = dataclasses.field(default_factory=list)
    # Cross-shot only. Positions from frames where the homography validated, and the
    # frame indices they came from. Rolling and capped at `max_history`, like everything
    # else here, so a long track costs no more memory than a short one.
    court_valid_positions: List[List[float]] = dataclasses.field(default_factory=list)
    court_valid_frames: List[int] = dataclasses.field(default_factory=list)
    appearance_embedding: Optional[List[float]] = None
    appearance_variance: Optional[float] = None
    appearance_sample_count: int = 0
    motion_state: Optional[List[float]] = None
    pose_features: Optional[Dict[str, float]] = None
    shot_id_at_start: int = 0
    shot_id_at_end: int = 0
    court_valid_at_start: bool = False
    court_valid_at_end: bool = False
    last_detection_source: str = ""
    n_high_confidence: int = 0
    n_recovered: int = 0
    n_predicted: int = 0
    max_history: int = 16

    # ---------------------------------------------------------------- reliability
    @staticmethod
    def observation_is_reliable(detection_source: str, confirmed: bool,
                                box_wh: Optional[Sequence[float]],
                                policy: dict) -> Tuple[bool, Optional[str]]:
        """
        The default exclusions, stated once and applied everywhere.

        A PREDICTED observation is excluded unconditionally: the detector did not see that
        player on that frame, so it carries no evidence about who they are. A RECOVERED
        observation is a real low-confidence detection and is admitted only under the
        explicitly configured policy.
        """
        if detection_source == "predicted":
            return False, "PREDICTED_OBSERVATION"
        if detection_source == "recovered_low_confidence" and not policy.get(
                "allow_recovered", False):
            return False, "RECOVERED_NOT_ALLOWED"
        if not confirmed and not policy.get("allow_tentative", False):
            return False, "TRACK_NOT_CONFIRMED"
        if box_wh is not None:
            w, h = float(box_wh[0]), float(box_wh[1])
            if h < float(policy.get("min_box_height_px", 0.0)):
                return False, "BOX_TOO_SMALL"
            if w <= 0 or h <= 0:
                return False, "DEGENERATE_BOX"
        return True, None

    def add(self, frame_index: int, bbox: Sequence[float], court_xy, velocity,
            detection_source: str, reliable: bool, court_valid: Optional[bool] = None):
        self.end_frame = int(frame_index)
        self.shot_id_at_end = self.shot_id_at_end
        if detection_source == "high_confidence":
            self.n_high_confidence += 1
        elif detection_source == "recovered_low_confidence":
            self.n_recovered += 1
        else:
            self.n_predicted += 1
        self.last_detection_source = detection_source
        if not reliable:
            return
        self.reliable_observation_count += 1
        # ROLLING, capped. Never a growing list of every crop the track ever had.
        self.representative_boxes.append([round(float(v), 2) for v in bbox])
        if len(self.representative_boxes) > self.max_history:
            self.representative_boxes.pop(0)
        if court_xy is not None:
            self.court_position_history.append([round(float(court_xy[0]), 4),
                                                round(float(court_xy[1]), 4)])
            if len(self.court_position_history) > self.max_history:
                self.court_position_history.pop(0)
            # A SEPARATE, STRICTER history for the cross-shot profile, and it exists
            # because `Track.court_xy` is STICKY: the tracker keeps the last solved
            # position when the homography stops validating, so on a court-invalid frame
            # `court_xy` is a stale value rather than None. Appending those would pad a
            # profile with a repeated old position and make its median look confident -
            # the exact "never guess court coordinates" failure. This list takes an
            # observation only when the court validated ON THAT FRAME.
            #
            # `court_position_history` above is left exactly as it was, so the measured
            # same-shot path is not altered by any of this.
            if court_valid:
                self.court_valid_positions.append(
                    [round(float(court_xy[0]), 4), round(float(court_xy[1]), 4)])
                self.court_valid_frames.append(int(frame_index))
                if len(self.court_valid_positions) > self.max_history:
                    self.court_valid_positions.pop(0)
                    self.court_valid_frames.pop(0)
        if velocity is not None:
            self.motion_state = [round(float(velocity[0]), 4),
                                 round(float(velocity[1]), 4)]

    # ------------------------------------------------------------------- quality
    def evidence_quality(self, policy: dict) -> float:
        """
        How much this profile can be trusted, in [0, 1].

        Driven by the count of RELIABLE observations, saturating at the configured
        target. A profile built from two frames is not evidence of the same strength as
        one built from thirty, and the assignment layer needs to know that.
        """
        target = max(int(policy.get("quality_saturation_observations", 10)), 1)
        return round(min(self.reliable_observation_count / target, 1.0), 4)

    def usable_for_identity(self, policy: dict) -> bool:
        return (self.reliable_observation_count
                >= int(policy.get("min_reliable_observations", 3)))

    def to_dict(self) -> dict:
        d = dataclasses.asdict(self)
        d.pop("max_history", None)
        return d
