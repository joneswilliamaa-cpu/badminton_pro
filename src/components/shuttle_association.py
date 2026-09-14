"""
PLAYER-RACKET-SHUTTLE ASSOCIATION.

THE ONE QUESTION THIS ANSWERS
    "Given a detected shuttle and the currently eligible players that already have an
    associated racket, is there evidence that the shuttle is associated with ONE of those
    player-racket pairs on THIS frame?"

WHAT IT DOES NOT ANSWER, AND MUST NEVER BE READ AS ANSWERING
    Not "who hit the shuttle". Not "the racket touched the shuttle". Not the stroke, not
    the hand, not the moment of contact. This layer makes no claim about physical contact
    whatsoever - it publishes an ASSOCIATION HYPOTHESIS for one frame, scoped to local
    track ids, and it expires with them. Contact / hit-candidate detection is a separate
    component that does not exist yet, and nothing here should be treated as a down payment
    on it.

WHY THE OUTPUT IS FRAME-LEVEL AND NOT PER PLAYER
    There is at most ONE shuttle per frame (`keep_best_only: true`), so the question has
    exactly one answer per frame. Publishing a copy of that answer on every player record
    would create N places for one fact to live and N chances for them to disagree; the
    record names the associated track instead. Predicted players are excluded by
    eligibility, so a Kalman box can never be the named track.

WHAT IT INHERITS, AND THE HONEST CONSEQUENCE
    Eligibility requires `racket_association.status == ASSOCIATED`, and that layer is
    CONDITIONALLY_READY on a 14-episode frozen test with a Wilson interval of [0.70, 1.00].
    This layer therefore cannot be better validated than its input. That is a fact about
    the measurement, not a reason to loosen the gate: promoting a REJECTED or AMBIGUOUS
    racket into shuttle evidence would launder an upstream refusal into a downstream claim.

FAILURE DIRECTION, CHOSEN ON PURPOSE
    UNKNOWN / AMBIGUOUS / NONE always beats a wrong player. A false association here
    attributes a shuttle - and later, whatever a hit detector computes from it - to the
    wrong person, and there is no downstream stage that can detect the error.
"""
from __future__ import annotations

import collections
import dataclasses
import math
from typing import Dict, List, Optional, Sequence, Tuple

# --------------------------------------------------------------------------- statuses
# Every one is reachable from a real input; `test_every_status_is_reachable` constructs a
# case for each. Definitions are the brief's, restated so the code is the documentation.
ASSOCIATED = "ASSOCIATED"          # one candidate has sufficient, clearly separated evidence
REJECTED = "REJECTED"              # eligible candidates exist; none passes acceptance
AMBIGUOUS = "AMBIGUOUS"            # >1 plausible candidate, evidence does not separate them
NONE = "NONE"                      # no relevant candidate exists (incl. no shuttle at all)
NOT_EVALUATED = "NOT_EVALUATED"    # required upstream evidence unavailable
SHUTTLE_ASSOCIATION_STATUSES = (ASSOCIATED, REJECTED, AMBIGUOUS, NONE, NOT_EVALUATED)

# ---------------------------------------------------------------------- reason codes
# One per way a decision can be reached. A record without a reason is not publishable.
R_DISABLED = "SHUTTLE_ASSOCIATION_DISABLED"
R_NOT_MEASURED = "SHUTTLE_ASSOCIATION_POLICY_NOT_MEASURED"
R_COMPONENT_FAILED = "SHUTTLE_ASSOCIATION_COMPONENT_FAILED"
# NOT_EVALUATED: the upstream layer this one consumes did not run at all. Distinct from
# "it ran and associated nobody", which is a measurement and resolves to NONE.
R_RACKET_LAYER_ABSENT = "PLAYER_RACKET_ASSOCIATION_NOT_AVAILABLE"
# NONE
R_NO_SHUTTLE = "NO_SHUTTLE_DETECTED_THIS_FRAME"
R_SHUTTLE_GEOMETRY_INVALID = "SHUTTLE_GEOMETRY_INVALID"
R_NO_ELIGIBLE_PAIR = "NO_ELIGIBLE_PLAYER_RACKET_PAIR"
R_NO_CANDIDATE_IN_GATE = "NO_PAIR_WITHIN_DISTANCE_GATE"
# REJECTED / AMBIGUOUS / ASSOCIATED
R_BELOW_THRESHOLD = "SCORE_BELOW_ASSOCIATION_THRESHOLD"
R_AMBIGUOUS_MARGIN = "RUNNER_UP_WITHIN_AMBIGUITY_MARGIN"
R_ACCEPTED = "ACCEPTED"
SHUTTLE_ASSOCIATION_REASONS = (
    R_DISABLED, R_NOT_MEASURED, R_COMPONENT_FAILED, R_RACKET_LAYER_ABSENT,
    R_NO_SHUTTLE, R_SHUTTLE_GEOMETRY_INVALID, R_NO_ELIGIBLE_PAIR,
    R_NO_CANDIDATE_IN_GATE, R_BELOW_THRESHOLD, R_AMBIGUOUS_MARGIN, R_ACCEPTED)

# Why an individual player was not an eligible candidate. Counted, so a run can say WHY
# coverage is what it is rather than only that it is low.
E_PREDICTED = "PLAYER_RECORD_IS_A_PREDICTION"
E_RECOVERED = "PLAYER_RECORD_IS_A_RECOVERED_DETECTION"
E_NOT_CONFIRMED = "PLAYER_TRACK_NOT_CONFIRMED"
E_NO_RACKET_KEY = "PLAYER_CARRIES_NO_RACKET_ASSOCIATION"
E_RACKET_NOT_ASSOCIATED = "RACKET_ASSOCIATION_NOT_ASSOCIATED"
E_RACKET_ID_UNRESOLVABLE = "RACKET_DETECTION_ID_DOES_NOT_RESOLVE"
E_PLAYER_BOX_INVALID = "PLAYER_BOX_INVALID"
E_RACKET_BOX_INVALID = "RACKET_BOX_INVALID"
INELIGIBILITY_REASONS = (E_PREDICTED, E_RECOVERED, E_NOT_CONFIRMED, E_NO_RACKET_KEY,
                         E_RACKET_NOT_ASSOCIATED, E_RACKET_ID_UNRESOLVABLE,
                         E_PLAYER_BOX_INVALID, E_RACKET_BOX_INVALID)

# ------------------------------------------------------------------------ provenance
# WHICH evidence actually decided, not which was configured.
P_GEOMETRY = "SHUTTLE_GEOMETRY"
P_GEOMETRY_POSE = "SHUTTLE_GEOMETRY_AND_POSE"
P_GEOMETRY_TEMPORAL = "SHUTTLE_GEOMETRY_AND_TEMPORAL"
P_GEOMETRY_POSE_TEMPORAL = "SHUTTLE_GEOMETRY_POSE_AND_TEMPORAL"
P_NONE = "NO_EVIDENCE"
SHUTTLE_ASSOCIATION_PROVENANCE = (P_GEOMETRY, P_GEOMETRY_POSE, P_GEOMETRY_TEMPORAL,
                                  P_GEOMETRY_POSE_TEMPORAL, P_NONE)

# THE PUBLISHED provenance vocabulary is LOWERCASE. The brief writes REAL_DETECTION /
# PREDICTED; `perception_schema` publishes `detected` / `recovered` / `predicted`, and the
# record is what this layer reads. Matching the brief's spelling instead silently made
# every prediction eligible in the racket layer - a real bug that cost a rerun there, and
# `test_the_provenance_vocabulary_matches_what_the_schema_publishes` pins it here.
PROV_DETECTED = "detected"
PROV_RECOVERED = "recovered"
PROV_PREDICTED = "predicted"

# The upstream status that alone makes a pair eligible.
UPSTREAM_ASSOCIATED = "ASSOCIATED"

# Upper-limb keypoints, as a SET, read only side-agnostically. `pose_quality.capabilities`
# permits NO upper-limb feature at any level and `wrist_trajectory` is ALWAYS_RESTRICTED,
# so this term is an experimental candidate that must earn promotion by measurement -
# exactly as it had to in the racket layer, where it earned none.
UPPER_LIMB_KEYPOINTS = (5, 6, 7, 8, 9, 10)
POSE_STATUSES_PERMITTED = ("HIGH", "MEDIUM")

# Bound on how many candidates are echoed into the published record. The TRUE count is
# always `candidate_count`; this only caps the size of the debug list.
MAX_PUBLISHED_CANDIDATES = 8


def _finite(*vals) -> bool:
    for v in vals:
        try:
            if not math.isfinite(float(v)):
                return False
        except (TypeError, ValueError):
            return False
    return True


def valid_box(b) -> bool:
    """Finite AND positive extent. A NaN box and a zero-area box break different things."""
    if b is None or len(b) < 4 or not _finite(*b[:4]):
        return False
    return float(b[2]) > float(b[0]) and float(b[3]) > float(b[1])


def centre(b) -> Tuple[float, float]:
    return ((float(b[0]) + float(b[2])) / 2.0, (float(b[1]) + float(b[3])) / 2.0)


def gap_to_box(point, box) -> float:
    """Euclidean distance from a point to the nearest point of a box; 0.0 inside it."""
    px, py = point
    dx = max(float(box[0]) - px, 0.0, px - float(box[2]))
    dy = max(float(box[1]) - py, 0.0, py - float(box[3]))
    return math.hypot(dx, dy)


# ===================================================================== score components
@dataclasses.dataclass
class ShuttleRacketEvidence:
    """
    How close the shuttle is to the racket, measured BOTH ways and scored on ONE of them.

    WHY BOTH. The brief says not to assume centre distance is sufficient, and it is right
    to be suspicious in both directions: the racket box is where the strings are, so the
    nearest-boundary gap is the physically meaningful quantity - but racket box AREA varies
    45x across this corpus (48,734 px^2 to 1,089 px^2), so its extent is not a stable unit.
    Both are computed and published; which one FEEDS THE SCORE is a configured, calibrated
    choice (`racket_metric`), selected on validation and never assumed.

    NORMALISATION IS BY PLAYER HEIGHT, not by the racket. A racket box is small, noisy and
    scale-unstable; a player box height is the one length in the frame that tracks distance
    from camera reliably, and it is what made the racket layer's gate comparable between
    near and far court.
    """
    centre_gap_px: float = 0.0
    box_gap_px: float = 0.0
    centre_gap_player_heights: float = 0.0
    box_gap_player_heights: float = 0.0
    metric: str = "box"
    score: float = 0.0

    def to_dict(self) -> dict:
        return {"centre_gap_px": round(self.centre_gap_px, 2),
                "box_gap_px": round(self.box_gap_px, 2),
                "centre_gap_player_heights": round(self.centre_gap_player_heights, 4),
                "box_gap_player_heights": round(self.box_gap_player_heights, 4),
                "metric_used": self.metric,
                "score": round(self.score, 4)}


def shuttle_racket_score(shuttle_box, racket_box, player_height_px: float,
                         tau_player_heights: float, metric: str = "box"
                         ) -> Optional[ShuttleRacketEvidence]:
    """Bounded, finite, interpretable. None when any input is unusable - never 0.0."""
    if not (valid_box(shuttle_box) and valid_box(racket_box)):
        return None
    h = float(player_height_px)
    if not math.isfinite(h) or h <= 0:
        return None
    sc = centre(shuttle_box)
    rc = centre(racket_box)
    centre_gap = math.hypot(sc[0] - rc[0], sc[1] - rc[1])
    box_gap = gap_to_box(sc, racket_box)
    cg_h, bg_h = centre_gap / h, box_gap / h
    if not _finite(cg_h, bg_h):
        return None
    use = bg_h if metric == "box" else cg_h
    tau = max(float(tau_player_heights), 1e-6)
    return ShuttleRacketEvidence(
        centre_gap_px=centre_gap, box_gap_px=box_gap,
        centre_gap_player_heights=cg_h, box_gap_player_heights=bg_h,
        metric=("box" if metric == "box" else "centre"),
        score=min(max(math.exp(-use / tau), 0.0), 1.0))


@dataclasses.dataclass
class ShuttlePlayerEvidence:
    """Shuttle to the player's own box, normalised by that player's height."""
    box_gap_px: float = 0.0
    box_gap_player_heights: float = 0.0
    player_height_px: float = 0.0
    score: float = 0.0

    def to_dict(self) -> dict:
        return {"box_gap_px": round(self.box_gap_px, 2),
                "box_gap_player_heights": round(self.box_gap_player_heights, 4),
                "player_height_px": round(self.player_height_px, 2),
                "score": round(self.score, 4)}


def shuttle_player_score(shuttle_box, player_box, tau_player_heights: float
                         ) -> Optional[ShuttlePlayerEvidence]:
    if not (valid_box(shuttle_box) and valid_box(player_box)):
        return None
    h = float(player_box[3]) - float(player_box[1])
    if not math.isfinite(h) or h <= 0:
        return None
    gap = gap_to_box(centre(shuttle_box), player_box)
    gap_h = gap / h
    if not math.isfinite(gap_h):
        return None
    tau = max(float(tau_player_heights), 1e-6)
    return ShuttlePlayerEvidence(
        box_gap_px=gap, box_gap_player_heights=gap_h, player_height_px=h,
        score=min(max(math.exp(-gap_h / tau), 0.0), 1.0))


@dataclasses.dataclass
class ShuttlePoseEvidence:
    """
    Side-agnostic distance from the shuttle to the player's upper-limb keypoint SET.

    NEVER a named side, never a hand attribution, never a trajectory. Swapping the two
    members of any left/right pair leaves every value here identical, which is the only
    form the pose quality gate's measured limitations permit even as an experiment.
    """
    min_gap_px: float = 0.0
    min_gap_player_heights: float = 0.0
    n_keypoints_used: int = 0
    pose_status: Optional[str] = None
    score: float = 0.0

    def to_dict(self) -> dict:
        return {"min_gap_px": round(self.min_gap_px, 2),
                "min_gap_player_heights": round(self.min_gap_player_heights, 4),
                "n_keypoints_used": int(self.n_keypoints_used),
                "pose_status": self.pose_status,
                "score": round(self.score, 4)}


def shuttle_pose_score(shuttle_box, keypoints, player_box, pose_status: Optional[str],
                       tau_player_heights: float, min_keypoint_confidence: float,
                       keypoint_indices: Sequence[int] = UPPER_LIMB_KEYPOINTS
                       ) -> Optional[ShuttlePoseEvidence]:
    """
    Returns None - not zero - whenever pose cannot contribute.

    "No pose evidence exists" and "the shuttle is far from this player's arms" are
    different facts, and collapsing them would let a missing pose count against a player.
    Every caller treats None as ABSENT and drops it from the combination.
    """
    if pose_status not in POSE_STATUSES_PERMITTED:
        return None
    if not keypoints or not valid_box(shuttle_box) or not valid_box(player_box):
        return None
    h = float(player_box[3]) - float(player_box[1])
    if h <= 0:
        return None
    sx, sy = centre(shuttle_box)
    best, used = None, 0
    for i in keypoint_indices:
        if i >= len(keypoints):
            continue
        kp = keypoints[i]
        x, y, c = ((kp.get("x"), kp.get("y"), kp.get("confidence"))
                   if isinstance(kp, dict)
                   else (kp[0], kp[1], kp[2] if len(kp) > 2 else None))
        if x is None or y is None or not _finite(x, y):
            continue
        if c is not None and _finite(c) and float(c) < float(min_keypoint_confidence):
            continue
        used += 1
        d = math.hypot(sx - float(x), sy - float(y))
        best = d if best is None else min(best, d)
    if best is None or used == 0:
        return None
    gap_h = best / h
    if not math.isfinite(gap_h):
        return None
    tau = max(float(tau_player_heights), 1e-6)
    return ShuttlePoseEvidence(
        min_gap_px=best, min_gap_player_heights=gap_h, n_keypoints_used=used,
        pose_status=pose_status,
        score=min(max(math.exp(-gap_h / tau), 0.0), 1.0))


@dataclasses.dataclass
class ShuttleTemporalEvidence:
    """
    Whether THIS player-racket pair was the accepted association on a recent frame.

    Never evidence in its own right: it can only reinforce a geometric candidate that
    already exists on this frame, and it expires. The previously REFUTED shuttle policy
    was displacement-based motion plausibility (TRUE and FALSE positive displacement
    distributions were measured indistinguishable, p50 10.81 vs 10.87 px/frame); this is a
    different quantity - repeated association to the same pair - and it is OFF until it is
    measured on its own terms.
    """
    frames_since: int = 0
    supported: bool = False
    same_racket: bool = False
    score: float = 0.0

    def to_dict(self) -> dict:
        return {"frames_since_last_association": int(self.frames_since),
                "supported": bool(self.supported),
                "same_racket_detection": bool(self.same_racket),
                "score": round(self.score, 4)}


# ======================================================================== the policy
class ShuttleAssociationPolicy:
    """
    The acceptance rule. Three states, and NO fallback threshold anywhere.

        DISABLED      `enabled: false`. Nothing is evaluated; the schema key is absent.
        NOT_MEASURED  enabled, but a required threshold is null. Every frame resolves to
                      NOT_EVALUATED with SHUTTLE_ASSOCIATION_POLICY_NOT_MEASURED, loudly,
                      rather than a default silently deciding who a shuttle belongs to.
        CONFIGURED    enabled and fully specified.
    """

    REQUIRED = ("association_threshold", "ambiguity_margin",
                "max_shuttle_gap_player_heights")

    def __init__(self, cfg: Optional[dict] = None):
        c = dict(cfg or {})
        self.enabled = bool(c.get("enabled", False))
        self.association_threshold = c.get("association_threshold")
        self.ambiguity_margin = c.get("ambiguity_margin")
        self.max_shuttle_gap_player_heights = c.get("max_shuttle_gap_player_heights")
        # Structural rather than calibrated: these say what is measured, not where the
        # boundary sits. They still appear in the calibration grid and are locked in config.
        self.racket_metric = str(c.get("racket_metric", "box"))
        self.tau_racket_player_heights = float(c.get("tau_racket_player_heights", 0.25))
        self.tau_player_player_heights = float(c.get("tau_player_player_heights", 0.5))
        self.player_shuttle_weight = float(c.get("player_shuttle_weight", 0.0))
        # Experimental terms. OFF until measured - promotion requires measured benefit,
        # not availability.
        self.use_pose = bool(c.get("use_pose_evidence", False))
        self.pose_weight = float(c.get("pose_weight", 0.0))
        self.tau_pose_player_heights = float(c.get("tau_pose_player_heights", 0.25))
        self.pose_min_keypoint_confidence = float(
            c.get("pose_min_keypoint_confidence", 0.3))
        self.use_temporal = bool(c.get("use_temporal_evidence", False))
        self.temporal_weight = float(c.get("temporal_weight", 0.0))
        self.temporal_expiry_frames = int(c.get("temporal_expiry_frames", 5))
        # Eligibility policy. `recovered` is CONFIGURABLE and evaluated separately;
        # `predicted` is not configurable here at all - see `_eligible`.
        self.allow_recovered_players = bool(c.get("allow_recovered_players", False))
        self.require_confirmed_track = bool(c.get("require_confirmed_track", True))
        self.missing = [k for k in self.REQUIRED if c.get(k) is None]

    @property
    def state(self) -> str:
        if not self.enabled:
            return "DISABLED"
        return "NOT_MEASURED" if self.missing else "CONFIGURED"

    @property
    def usable(self) -> bool:
        return self.state == "CONFIGURED"

    def combine(self, sr: Optional[ShuttleRacketEvidence],
                sp: Optional[ShuttlePlayerEvidence],
                pose: Optional[ShuttlePoseEvidence],
                temporal: Optional[ShuttleTemporalEvidence]
                ) -> Tuple[Optional[float], str]:
        """
        Weighted mean over the components that EXIST, plus the provenance of what decided.

        The denominator is the sum of the weights of AVAILABLE components, never a fixed
        vector with holes filled by zeros - a missing pose widens uncertainty instead of
        counting against a player. Shuttle-racket geometry is MANDATORY: without it there
        is no candidate at all, which is the whole premise of the layer.
        """
        if sr is None:
            return None, P_NONE
        num, den = sr.score, 1.0
        used_pose = used_temporal = False
        if sp is not None and self.player_shuttle_weight > 0:
            num += self.player_shuttle_weight * sp.score
            den += self.player_shuttle_weight
        if self.use_pose and pose is not None and self.pose_weight > 0:
            num += self.pose_weight * pose.score
            den += self.pose_weight
            used_pose = True
        if self.use_temporal and temporal is not None and self.temporal_weight > 0:
            num += self.temporal_weight * temporal.score
            den += self.temporal_weight
            used_temporal = True
        score = num / den if den > 0 else None
        if score is not None:
            score = min(max(float(score), 0.0), 1.0)
        prov = (P_GEOMETRY_POSE_TEMPORAL if (used_pose and used_temporal)
                else P_GEOMETRY_POSE if used_pose
                else P_GEOMETRY_TEMPORAL if used_temporal
                else P_GEOMETRY)
        return score, prov

    def to_dict(self) -> dict:
        return {"enabled": self.enabled, "state": self.state,
                "association_threshold": self.association_threshold,
                "ambiguity_margin": self.ambiguity_margin,
                "max_shuttle_gap_player_heights": self.max_shuttle_gap_player_heights,
                "racket_metric": self.racket_metric,
                "tau_racket_player_heights": self.tau_racket_player_heights,
                "tau_player_player_heights": self.tau_player_player_heights,
                "player_shuttle_weight": self.player_shuttle_weight,
                "use_pose_evidence": self.use_pose, "pose_weight": self.pose_weight,
                "use_temporal_evidence": self.use_temporal,
                "temporal_weight": self.temporal_weight,
                "temporal_expiry_frames": self.temporal_expiry_frames,
                "allow_recovered_players": self.allow_recovered_players,
                "require_confirmed_track": self.require_confirmed_track,
                "unmeasured_parameters": list(self.missing)}


# ===================================================================== the record shape
def decide(scores: Sequence[float], threshold: float, margin: float
           ) -> Tuple[str, str, Optional[float], Optional[float]]:
    """
    THE acceptance rule, in ONE place: (status, reason, runner_up, score_margin).

    `scores` must already be sorted descending. Exposed at module level and called BOTH by
    `ShuttleAssociator.associate` and by the calibration sweep, because a sweep that
    reimplements the rule is a sweep that can silently select a threshold for a policy the
    production code does not run. The racket layer's evaluation harness rebuilt candidate
    inputs by hand and the reconstruction quietly differed from production; this is the
    structural fix for that class of error.

    ORDER MATTERS AND IS DELIBERATE. The acceptance bar is checked BEFORE the ambiguity
    margin: two candidates that are indistinguishable but both far below the bar is a
    REJECTION, not an ambiguity - there is nothing to be ambiguous between when neither
    would have been accepted.
    """
    if not scores:
        return NONE, R_NO_CANDIDATE_IN_GATE, None, None
    best = float(scores[0])
    runner_up = float(scores[1]) if len(scores) > 1 else None
    gap = None if runner_up is None else best - runner_up
    if best < float(threshold):
        return REJECTED, R_BELOW_THRESHOLD, runner_up, gap
    if gap is not None and gap < float(margin):
        return AMBIGUOUS, R_AMBIGUOUS_MARGIN, runner_up, gap
    return ASSOCIATED, R_ACCEPTED, runner_up, gap


def empty_evidence() -> dict:
    """Every evidence key present and null. A component that was not computed must be
    NULL AND PRESENT - a missing key and a zero are both lies about what happened."""
    return {"racket_shuttle_score": None, "player_shuttle_score": None,
            "temporal_score": None, "pose_score": None,
            "runner_up_score": None, "score_margin": None}


def empty_record(status: str = NOT_EVALUATED, reason: str = R_DISABLED,
                 candidate_count: int = 0, ineligible=None) -> dict:
    """
    The association value for a frame that produced no decision. ALWAYS the same shape.

    A consumer must never have to distinguish "the key is absent" from "the key is present
    and empty" to learn what happened; `status` and `reason` say it outright.
    """
    return {"status": status,
            "score": None,
            "evidence": empty_evidence(),
            "candidate_count": int(candidate_count),
            "associated_local_track_id": None,
            "associated_racket_id": None,
            "reason": reason,
            "provenance": P_NONE,
            "candidates": [],
            "ineligible": dict(ineligible or {})}


# =================================================================== the associator
class ShuttleAssociator:
    """
    One instance per video. Frame-synchronous, streaming, CPU-only.

    STREAMING AND CHUNK INVARIANCE. Everything needed to decide frame N is supplied for
    frame N. The only carried state is the temporal support map, keyed by track id and
    expiring by frame index, so where the caller draws a chunk boundary cannot change a
    result - pinned by a test.

    BOUNDED. The support map holds at most one small record per LIVE track and is pruned
    every frame against the live set and the expiry window, so its size is a function of
    players on court rather than of video length. That claim is checked by a 54,000-frame
    soak, not asserted: the identity layer made the same claim from 630 frames and it was
    false by 10.4 MB.
    """

    def __init__(self, cfg: Optional[dict] = None):
        self.policy = ShuttleAssociationPolicy(cfg)
        self._support: Dict[int, dict] = {}
        self._shot_id: Optional[int] = None
        self.frame_index = -1
        self.counts = collections.Counter()
        self.reasons = collections.Counter()
        self.ineligible = collections.Counter()
        self.frames_seen = 0
        self.frames_evaluated = 0
        self.frames_with_shuttle = 0
        self.candidates_scored = 0

    # ------------------------------------------------------------------ eligibility
    def _eligible(self, player: dict, rackets: Sequence[dict]
                  ) -> Tuple[bool, Optional[str], Optional[int], Optional[dict]]:
        """
        Which player records may be a candidate at all. Returns
        (ok, why_not, racket_detection_id, racket_record).

        THE PREDICTED RULE IS NOT CONFIGURABLE HERE. A Kalman prediction is a motion
        model's opinion about where a player should be; the detector did not see them. The
        racket layer refuses to associate a real racket detection with an imagined box, and
        this layer refuses to build on one. There is deliberately no config key that could
        turn it on.

        THE RECOVERED RULE IS CONFIGURABLE, and is measured separately - the same treatment
        pose gave it (recovered poses reach PCK@0.10 0.848 vs 0.883 and are CAPPED at
        MEDIUM rather than banned or trusted).
        """
        if not isinstance(player, dict):
            # Defensive, and it earned its place: a malformed entry must resolve to an
            # explicit ineligibility, never to an AttributeError that takes the frame with
            # it. The caller's `_guard` is for programming errors, not for input shape.
            return False, E_PLAYER_BOX_INVALID, None, None
        prov = str(player.get("provenance", ""))
        if prov == PROV_PREDICTED:
            return False, E_PREDICTED, None, None
        if prov == PROV_RECOVERED and not self.policy.allow_recovered_players:
            return False, E_RECOVERED, None, None
        if self.policy.require_confirmed_track and player.get("confirmed") is False:
            return False, E_NOT_CONFIRMED, None, None
        if not valid_box(player.get("bbox")):
            return False, E_PLAYER_BOX_INVALID, None, None
        ra = player.get("racket_association")
        if not isinstance(ra, dict):
            return False, E_NO_RACKET_KEY, None, None
        if ra.get("status") != UPSTREAM_ASSOCIATED:
            # REJECTED and AMBIGUOUS are upstream REFUSALS. Promoting one here would turn
            # "we could not tell whose racket that is" into "that is their shuttle".
            return False, E_RACKET_NOT_ASSOCIATED, None, None
        rid = ra.get("racket_detection_id")
        if not isinstance(rid, int) or isinstance(rid, bool) \
                or rid < 0 or rid >= len(rackets):
            return False, E_RACKET_ID_UNRESOLVABLE, None, None
        det = rackets[rid]
        if not isinstance(det, dict) or not valid_box(det.get("bbox")):
            return False, E_RACKET_BOX_INVALID, None, None
        return True, None, int(rid), det

    @staticmethod
    def _pose_of(player: dict):
        """(keypoints, status) from either published pose shape, or (None, None)."""
        pose = player.get("pose")
        if not isinstance(pose, dict):
            return None, None
        return pose.get("keypoints"), pose.get("status")

    # ---------------------------------------------------------------------- one frame
    def associate(self, players: Sequence[dict], rackets: Sequence[dict],
                  shuttle: Optional[dict], frame_index: int,
                  shot_id: Optional[int] = None,
                  is_shot_boundary: bool = False,
                  racket_layer_enabled: bool = True) -> dict:
        """
        One frame, one record. Never raises on data.

        An invalid box, a missing pose, a NaN coordinate, an empty frame and an absent
        shuttle all resolve to an explicit status. The caller's `_guard` exists for
        programming errors, not for the inputs this method is specified to handle.
        """
        self.frame_index = int(frame_index)
        self.frames_seen += 1
        # A shot boundary invalidates carried support: across a cut the camera changed, so
        # "this pair was associated a moment ago" is a statement about different footage.
        if is_shot_boundary or (self._shot_id is not None and shot_id != self._shot_id):
            self._support.clear()
        self._shot_id = shot_id

        if not self.policy.enabled:
            return self._finish(empty_record(NOT_EVALUATED, R_DISABLED), players or [])
        if not self.policy.usable:
            return self._finish(empty_record(NOT_EVALUATED, R_NOT_MEASURED), players or [])
        if not racket_layer_enabled:
            # The layer this one consumes did not run. That is missing upstream evidence,
            # not a measurement that nobody was associated.
            return self._finish(empty_record(NOT_EVALUATED, R_RACKET_LAYER_ABSENT), players or [])

        self.frames_evaluated += 1

        # ---- eligibility first, so the ineligibility census exists even with no shuttle
        eligible: List[Tuple[int, dict, int, dict]] = []
        why_not = collections.Counter()
        for i, p in enumerate(players or []):
            ok, why, rid, det = self._eligible(p, rackets or [])
            if ok:
                eligible.append((i, p, rid, det))
            else:
                why_not[why] += 1
                self.ineligible[why] += 1

        if shuttle is None:
            # STEP 3, verbatim: absent shuttle -> NONE. Nothing is carried forward and
            # nothing is synthesised.
            return self._finish(empty_record(NONE, R_NO_SHUTTLE, len(eligible), why_not), players or [])
        self.frames_with_shuttle += 1
        sbox = shuttle.get("bbox") if isinstance(shuttle, dict) else None
        if not valid_box(sbox):
            return self._finish(empty_record(NONE, R_SHUTTLE_GEOMETRY_INVALID,
                                             len(eligible), why_not), players or [])
        if not eligible:
            return self._finish(empty_record(NONE, R_NO_ELIGIBLE_PAIR, 0, why_not), players or [])

        # ---- score every eligible pair against this frame's shuttle
        scored = []
        gate = float(self.policy.max_shuttle_gap_player_heights)
        for i, p, rid, det in eligible:
            ph = float(p["bbox"][3]) - float(p["bbox"][1])
            sr = shuttle_racket_score(sbox, det["bbox"], ph,
                                      self.policy.tau_racket_player_heights,
                                      self.policy.racket_metric)
            if sr is None:
                continue
            measured = (sr.box_gap_player_heights if self.policy.racket_metric == "box"
                        else sr.centre_gap_player_heights)
            if measured > gate:
                continue                     # outside the gate: never scored, never a candidate
            sp = shuttle_player_score(sbox, p["bbox"],
                                      self.policy.tau_player_player_heights)
            kps, status = self._pose_of(p)
            pose = (shuttle_pose_score(sbox, kps, p["bbox"], status,
                                       self.policy.tau_pose_player_heights,
                                       self.policy.pose_min_keypoint_confidence)
                    if self.policy.use_pose else None)
            temporal = self._temporal_for(p, rid)
            total, prov = self.policy.combine(sr, sp, pose, temporal)
            if total is None:
                continue
            self.candidates_scored += 1
            scored.append({"player_index": i,
                           "local_track_id": p.get("local_track_id"),
                           "racket_detection_id": rid,
                           "racket_association_score": (
                               (p.get("racket_association") or {}).get(
                                   "association_score")),
                           "score": total, "sr": sr, "sp": sp, "pose": pose,
                           "temporal": temporal, "provenance": prov})

        if not scored:
            return self._finish(empty_record(NONE, R_NO_CANDIDATE_IN_GATE,
                                             len(eligible), why_not), players or [])

        # ---- STEP 6: sort, look at the runner-up, and refuse rather than tie-break.
        # The rule itself is `decide`, shared with the calibration sweep so the two can
        # never disagree about what the policy does.
        scored.sort(key=lambda v: (-v["score"], int(v["local_track_id"] or 0)))
        best = scored[0]
        status, reason, runner_up, margin = decide(
            [v["score"] for v in scored],
            self.policy.association_threshold, self.policy.ambiguity_margin)

        rec = self._build(status, reason, best, runner_up, margin, len(eligible),
                          scored, why_not)
        if status == ASSOCIATED:
            self._remember(best)
        return self._finish(rec, players or [])

    # -------------------------------------------------------------------- assembling
    def _build(self, status, reason, best, runner_up, margin, n_eligible, scored,
               why_not) -> dict:
        """
        Assemble the published record.

        A SCORE IS PUBLISHED FOR ASSOCIATED AND FOR REJECTED, and withheld for AMBIGUOUS.
        A rejection legitimately reports the score it achieved against a NAMED pair -
        "0.61 against a 0.74 bar" is the evidence FOR the rejection, and suppressing it
        would make the refusal unauditable. AMBIGUOUS carries none by construction: the
        point of that status is that no single score decided. The same rule the racket
        layer's schema settled on after it wrongly rejected its own coherent REJECTED
        records.
        """
        named = status in (ASSOCIATED, REJECTED)
        ev = empty_evidence()
        ev["racket_shuttle_score"] = round(best["sr"].score, 4)
        ev["player_shuttle_score"] = (None if best["sp"] is None
                                      else round(best["sp"].score, 4))
        ev["pose_score"] = (None if best["pose"] is None
                            else round(best["pose"].score, 4))
        ev["temporal_score"] = (None if best["temporal"] is None
                                else round(best["temporal"].score, 4))
        ev["runner_up_score"] = (None if runner_up is None else round(runner_up, 4))
        ev["score_margin"] = None if margin is None else round(margin, 4)
        return {
            "status": status,
            "score": round(float(best["score"]), 4) if named else None,
            "evidence": ev,
            "candidate_count": int(n_eligible),
            "associated_local_track_id": (int(best["local_track_id"])
                                          if named and best["local_track_id"] is not None
                                          else None),
            "associated_racket_id": (int(best["racket_detection_id"]) if named else None),
            "reason": reason,
            "provenance": best["provenance"],
            # Bounded debug view: every candidate the decision weighed, so the outcome is
            # reconstructable without re-running the pipeline. `candidate_count` above is
            # the TRUE count; this list is capped.
            "candidates": [self._candidate_row(v)
                           for v in scored[:MAX_PUBLISHED_CANDIDATES]],
            "ineligible": {k: int(v) for k, v in sorted(why_not.items())},
        }

    @staticmethod
    def _candidate_row(v) -> dict:
        return {
            "local_track_id": (None if v["local_track_id"] is None
                               else int(v["local_track_id"])),
            "racket_detection_id": int(v["racket_detection_id"]),
            "score": round(float(v["score"]), 4),
            "racket_association_score": v["racket_association_score"],
            "shuttle_racket": v["sr"].to_dict(),
            "shuttle_player": None if v["sp"] is None else v["sp"].to_dict(),
            "shuttle_pose": None if v["pose"] is None else v["pose"].to_dict(),
            "temporal": None if v["temporal"] is None else v["temporal"].to_dict(),
        }

    def _finish(self, rec: dict, players=()) -> dict:
        """
        Count the decision AND expire stale support - on EVERY return path.

        `_expire` used to run only on the path that scored candidates. That left a real
        leak: a video whose shuttle appears once and then never again returns early with
        NO_SHUTTLE on every subsequent frame, so a support record for a long-dead track was
        never pruned. Age is still checked when the support is READ, so no stale evidence
        could be used - but the map itself grew, which is precisely the bounded-memory
        claim this layer has to make. Routing every exit through here makes the guarantee
        structural rather than dependent on which branch was taken.
        """
        self.counts[rec["status"]] += 1
        self.reasons[rec["reason"]] += 1
        self._expire(players)
        return rec

    # ---------------------------------------------------------------------- temporal
    def _temporal_for(self, player: dict, racket_id: int
                      ) -> Optional[ShuttleTemporalEvidence]:
        """
        Support from THIS pair's own recent accepted associations, or None.

        None - never zero - when there is no history, because "this pair has not been
        associated recently" and "this pair was associated a moment ago" are different
        facts and only the second is evidence. Temporal support can only reinforce a
        candidate that this frame's geometry already produced; it never creates one, which
        is the rule that stops a stale association outliving its evidence.
        """
        if not self.policy.use_temporal:
            return None
        tid = player.get("local_track_id")
        rec = self._support.get(tid)
        if rec is None:
            return None
        age = self.frame_index - int(rec["frame"])
        expiry = int(self.policy.temporal_expiry_frames)
        if age < 0 or age > expiry:
            return None
        decay = 1.0 - (age / max(float(expiry), 1e-6))
        return ShuttleTemporalEvidence(
            frames_since=age, supported=True,
            same_racket=(rec.get("racket_detection_id") == racket_id),
            score=min(max(decay, 0.0), 1.0))

    def _remember(self, best):
        tid = best["local_track_id"]
        if tid is not None:
            self._support[tid] = {"frame": self.frame_index,
                                  "racket_detection_id": best["racket_detection_id"]}

    def _expire(self, players):
        """Bounded by construction: a support record survives only while its track is live
        AND inside the expiry window. Both checked every frame."""
        live = {p.get("local_track_id") for p in players if isinstance(p, dict)}
        limit = int(self.policy.temporal_expiry_frames)
        for tid in list(self._support):
            if tid not in live or (self.frame_index
                                   - self._support[tid]["frame"]) > limit:
                self._support.pop(tid, None)

    # ------------------------------------------------------------------------ stats
    def stats(self) -> dict:
        return {
            **self.policy.to_dict(),
            "frames_seen": int(self.frames_seen),
            "frames_evaluated": int(self.frames_evaluated),
            "frames_with_shuttle": int(self.frames_with_shuttle),
            "candidates_scored": int(self.candidates_scored),
            "status_counts": {k: int(v) for k, v in sorted(self.counts.items())},
            "reason_counts": {k: int(v) for k, v in sorted(self.reasons.items())},
            "ineligibility_counts": {k: int(v) for k, v
                                     in sorted(self.ineligible.items())},
            "temporal_support_held": len(self._support),
            "association_coverage": (
                None if not self.frames_with_shuttle else
                round(self.counts[ASSOCIATED] / self.frames_with_shuttle, 4)),
        }
