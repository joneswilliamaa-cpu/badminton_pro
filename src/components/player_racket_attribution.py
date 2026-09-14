"""
PLAYER_RACKET_ATTRIBUTION and CONTACT_EVENT_ATTRIBUTION. Two logically separate layers.

WHAT THIS LAYER CLAIMS, AND WHAT IT REFUSES TO CLAIM
    It says which player track a racket detection is most plausibly attributed to under a
    stated policy, and it says AMBIGUOUS, REJECTED or UNAVAILABLE whenever the evidence does
    not support exactly one answer. It never says who hit the shuttle. The vocabulary has no
    `hitter`, no `confirmed_player`, no `actual_player` and no `shot_owner`, and a test asserts
    those words are absent from this module's own source.

    ATTRIBUTED != VALIDATED_CORRECT. No attribution ground truth exists in this repository, so
    attribution accuracy is NOT_MEASURED and this module publishes no number that could be
    mistaken for one. Scores are named `raw_score` / `uncalibrated_score`; the words
    `probability` and `confidence` never appear as keys.

THE FOUR STATES ARE NOT INTERCHANGEABLE
    ATTRIBUTED   one candidate is selected under the configured deterministic policy.
    AMBIGUOUS    two or more plausible candidates, and the evidence does not separate them.
    REJECTED     attribution was attempted and every candidate failed a hard eligibility rule.
    UNAVAILABLE  required evidence was not there to attempt attribution at all.

    UNAVAILABLE != REJECTED, and AMBIGUOUS != REJECTED. Absence of evidence is not rejection,
    so the three are produced by different code paths and never collapsed.

WHY THIS DOES NOT REPLACE THE EXISTING ASSOCIATION LAYER
    `racket_association` exists, is DISABLED in production, and its own decision lock records
    NEEDS_IMPROVEMENT after broader revalidation: precision 0.7333, 4 false associations on 32
    held-out episodes, and a racket-id flip-rate UPPER BOUND of 0.114 between consecutive
    frames. Two consequences shape this module:

      1. In production the `racket_association` key is ABSENT from every player record, so this
         layer cannot depend on it. It computes its own single-frame geometry by IMPORTING the
         audited helpers from that module - reuse, not a copied second implementation.
      2. Where an association record IS present it is recorded as one evidence channel and is
         never authoritative. A layer whose own lock says NEEDS_IMPROVEMENT cannot confer
         correctness on a consumer.

    The documented flip rate is also why temporal support may reinforce a candidate that
    already exists on this frame but may never create one: an unstable racket index carried
    forward would manufacture ownership.

DETERMINISM IS A TOTAL ORDER, NOT A SOLVER
    Candidates are ordered by `(-raw_score, player_track_id, racket_detection_id)`. That is a
    total order over STABLE identities, so no result depends on dict order, insertion order,
    thread scheduling or a solver's arbitrary choice among equal-cost optima. The existing
    association layer sorts on score alone and hands ties to scipy, whose choice among equal
    solutions is unspecified - that is the specific weakness this ordering fixes.

    Assignment is greedy over that order rather than Hungarian. Greedy is not guaranteed
    globally optimal, and that is accepted deliberately: any pair close enough for the
    difference to matter is already inside `ambiguity_margin` and therefore already AMBIGUOUS,
    and a deterministic suboptimal assignment is worth more here than an optimal one whose
    identity can change between runs.
"""
from __future__ import annotations

import collections
import dataclasses
import math
from typing import Dict, List, Optional, Sequence, Tuple

# REUSE, not reimplementation. These helpers were audited and measured in the association
# layer; a parallel copy here would be a second geometry that could silently disagree.
from .racket_association import (containment, gap_to_box, geometry_score, pose_score,
                                 valid_box)

POLICY_VERSION = "player_racket_attribution/1"
EVENT_POLICY_VERSION = "contact_event_attribution/1"

# ------------------------------------------------------------------------ the four states
ATTRIBUTED = "ATTRIBUTED"
AMBIGUOUS = "AMBIGUOUS"
REJECTED = "REJECTED"
UNAVAILABLE = "UNAVAILABLE"
ATTRIBUTION_STATUSES = (ATTRIBUTED, AMBIGUOUS, REJECTED, UNAVAILABLE)

# The only status a downstream consumer may read as naming a player - and even that names a
# candidate attribution, not a verified owner.
NAMED_STATUSES = (ATTRIBUTED,)

# A status that may be configured for the no-evidence case. ATTRIBUTED is deliberately absent:
# resolving "no evidence" into an attribution is the silent positive this layer exists to
# prevent, and it would make the unavailable rate unmeasurable.
NO_EVIDENCE_STATUSES = (UNAVAILABLE, AMBIGUOUS)

# Words that must never appear in this module. Asserted by a test against the source.
FORBIDDEN_TERMS = ("hitter", "confirmed_player", "actual_player", "shot_owner",
                   "verified_player", "true_player")

# ---------------------------------------------------------------- the evidence hierarchy
# There is deliberately NO validated level. No combination of heuristic evidence is ground
# truth, so the ladder tops out at "event temporal overlap" and stops.
L0_NO_EVIDENCE = "L0_NO_EVIDENCE"
L1_SINGLE_FRAME_GEOMETRY = "L1_SINGLE_FRAME_GEOMETRY"
L2_TEMPORAL_CONSISTENCY = "L2_TEMPORAL_CONSISTENCY"
L3_EVENT_TEMPORAL_OVERLAP = "L3_EVENT_TEMPORAL_OVERLAP"
EVIDENCE_LEVELS = (L0_NO_EVIDENCE, L1_SINGLE_FRAME_GEOMETRY, L2_TEMPORAL_CONSISTENCY,
                   L3_EVENT_TEMPORAL_OVERLAP)
EVIDENCE_LEVEL_MEANING = {
    L0_NO_EVIDENCE: "no evidence of any kind. Resolves to UNAVAILABLE.",
    L1_SINGLE_FRAME_GEOMETRY: "one frame of bbox geometry. A CANDIDATE only - a racket near a "
                              "player on one frame is a coincidence away from a false "
                              "attribution.",
    L2_TEMPORAL_CONSISTENCY: "the same player-racket relationship held across consecutive "
                             "frames. Stronger, and still not correctness: a persistently "
                             "mis-detected racket is persistently mis-attributed.",
    L3_EVENT_TEMPORAL_OVERLAP: "a contact event candidate overlaps a stable attribution "
                               "interval. The strongest level available, and it inherits every "
                               "uncertainty below it plus the unvalidated status of the "
                               "contact event itself.",
}

# ------------------------------------------------------- player-racket reason codes
PR_DISABLED = "PLAYER_RACKET_ATTRIBUTION_DISABLED"
PR_POLICY_NOT_MEASURED = "PLAYER_RACKET_ATTRIBUTION_POLICY_NOT_MEASURED"
PR_COMPONENT_FAILED = "PLAYER_RACKET_ATTRIBUTION_COMPONENT_FAILED"
PR_NO_PLAYER_IN_FRAME = "NO_PLAYER_RECORD_ON_THIS_FRAME"
PR_NO_RACKET_IN_FRAME = "NO_RACKET_DETECTION_ON_THIS_FRAME"
PR_RACKET_BOX_INVALID = "EVERY_RACKET_BOX_ON_THIS_FRAME_IS_INVALID"
PR_PLAYER_BOX_INVALID = "PLAYER_BOX_INVALID"
PR_PLAYER_PREDICTED = "PLAYER_RECORD_IS_A_KALMAN_PREDICTION_AND_IS_NEVER_POSITIVE_EVIDENCE"
PR_PLAYER_RECOVERED_NOT_PERMITTED = "PLAYER_RECORD_IS_RECOVERED_AND_POLICY_DOES_NOT_PERMIT_IT"
PR_PLAYER_NOT_CONFIRMED = "PLAYER_TRACK_NOT_CONFIRMED"
PR_PROVENANCE_MISSING = "PLAYER_RECORD_CARRIES_NO_PROVENANCE"
PR_PROVENANCE_UNKNOWN = "PLAYER_RECORD_PROVENANCE_OUTSIDE_THE_PUBLISHED_VOCABULARY"
PR_NO_CANDIDATE_IN_GATE = "NO_RACKET_WITHIN_THE_DISTANCE_GATE"
PR_BELOW_THRESHOLD = "BEST_RAW_SCORE_BELOW_THE_ATTRIBUTION_THRESHOLD"
PR_WITHIN_AMBIGUITY_MARGIN = "RUNNER_UP_WITHIN_THE_AMBIGUITY_MARGIN"
PR_RACKET_TAKEN = "RACKET_ATTRIBUTED_TO_A_HIGHER_SCORING_PLAYER"
PR_ALL_CANDIDATES_INELIGIBLE = "EVERY_CANDIDATE_VIOLATED_A_HARD_ELIGIBILITY_RULE"
PR_ATTRIBUTED = "ATTRIBUTED_UNDER_THE_CONFIGURED_POLICY"
PLAYER_RACKET_REASONS = (
    PR_DISABLED, PR_POLICY_NOT_MEASURED, PR_COMPONENT_FAILED, PR_NO_PLAYER_IN_FRAME,
    PR_NO_RACKET_IN_FRAME, PR_RACKET_BOX_INVALID, PR_PLAYER_BOX_INVALID, PR_PLAYER_PREDICTED,
    PR_PLAYER_RECOVERED_NOT_PERMITTED, PR_PLAYER_NOT_CONFIRMED, PR_PROVENANCE_MISSING,
    PR_PROVENANCE_UNKNOWN, PR_NO_CANDIDATE_IN_GATE, PR_BELOW_THRESHOLD,
    PR_WITHIN_AMBIGUITY_MARGIN, PR_RACKET_TAKEN, PR_ALL_CANDIDATES_INELIGIBLE, PR_ATTRIBUTED)

# ------------------------------------------------------- contact-event reason codes
CE_DISABLED = "CONTACT_EVENT_ATTRIBUTION_DISABLED"
CE_POLICY_NOT_MEASURED = "CONTACT_EVENT_ATTRIBUTION_POLICY_NOT_MEASURED"
CE_COMPONENT_FAILED = "CONTACT_EVENT_ATTRIBUTION_COMPONENT_FAILED"
CE_UPSTREAM_LAYER_ABSENT = "CONTACT_EVENT_LAYER_DISABLED_SO_THERE_IS_NO_EVENT_TO_ATTRIBUTE"
CE_NO_EVENT_THIS_FRAME = "NO_CONTACT_EVENT_CANDIDATE_ON_THIS_FRAME"
CE_EVENT_NOT_USABLE = "CONTACT_EVENT_STATUS_IS_NOT_A_CANDIDATE_SO_THERE_IS_NOTHING_TO_ATTRIBUTE"
CE_EVENT_MALFORMED = "CONTACT_EVENT_RECORD_IS_MALFORMED"
CE_NO_ATTRIBUTION_EVIDENCE = "NO_PLAYER_RACKET_ATTRIBUTION_EVIDENCE_OVERLAPS_THIS_EVENT"
CE_MISSING_AT_JOIN_FRAME = "NO_ATTRIBUTION_AT_THE_PRIMARY_JOIN_FRAME"
CE_ONLY_PREDICTED_EVIDENCE = "ONLY_PREDICTED_PLAYER_EVIDENCE_OVERLAPS_THIS_EVENT"
CE_CONFLICTING_SPAN = "DIFFERENT_PLAYERS_WERE_ATTRIBUTED_WITHIN_THE_EVENT_SPAN"
CE_COMPETITIVE_CANDIDATES = "TWO_OR_MORE_PLAYERS_HAVE_COMPETITIVE_EVIDENCE_OVER_THIS_EVENT"
CE_OUTSIDE_EVERY_INTERVAL = "THE_EVENT_FALLS_OUTSIDE_EVERY_VALID_ATTRIBUTION_INTERVAL"
CE_INSUFFICIENT_OVERLAP = "THE_ATTRIBUTION_INTERVAL_OVERLAP_IS_BELOW_THE_POLICY_MINIMUM"
CE_JOINED_AT_PEAK = "JOINED_AT_THE_EVENT_PEAK_FRAME"
CE_JOINED_FROM_SURROUNDING = "JOINED_FROM_A_SURROUNDING_INTERVAL_BECAUSE_THE_PEAK_HAD_NO_" \
                             "ATTRIBUTION"
CE_NOT_A_VERIFIED_HITTER = ("ATTRIBUTION_OF_A_CONTACT_EVENT_CANDIDATE_ONLY_NO_CONTACT_GROUND_"
                            "TRUTH_AND_NO_ATTRIBUTION_GROUND_TRUTH_EXIST")
CONTACT_EVENT_ATTRIBUTION_REASONS = (
    CE_DISABLED, CE_POLICY_NOT_MEASURED, CE_COMPONENT_FAILED, CE_UPSTREAM_LAYER_ABSENT,
    CE_NO_EVENT_THIS_FRAME, CE_EVENT_NOT_USABLE, CE_EVENT_MALFORMED,
    CE_NO_ATTRIBUTION_EVIDENCE, CE_MISSING_AT_JOIN_FRAME, CE_ONLY_PREDICTED_EVIDENCE,
    CE_CONFLICTING_SPAN, CE_COMPETITIVE_CANDIDATES, CE_OUTSIDE_EVERY_INTERVAL,
    CE_INSUFFICIENT_OVERLAP, CE_JOINED_AT_PEAK, CE_JOINED_FROM_SURROUNDING,
    CE_NOT_A_VERIFIED_HITTER)

# --------------------------------------------------------------------- the temporal join
# THE PRIMARY JOIN FRAME. Declared as a constant so the choice is auditable rather than
# whichever frame happened to carry an attribution.
JOIN_AT_PEAK = "EVENT_PEAK_FRAME"
JOIN_AT_START = "EVENT_START_FRAME"
JOIN_AT_END = "EVENT_END_FRAME"
PRIMARY_JOIN_FRAMES = (JOIN_AT_PEAK, JOIN_AT_START, JOIN_AT_END)
PRIMARY_JOIN_FRAME_DEFAULT = JOIN_AT_PEAK
PRIMARY_JOIN_FRAME_RATIONALE = (
    "The event PEAK is the default because it is the only one of the three that the upstream "
    "layer selected on evidence: it is the observation of closest measured approach, and the "
    "contact-event schema guarantees the peak is one of the event's own source observation "
    "frames. `start_frame` and `end_frame` are artefacts of the upstream pre/post window - "
    "they mark where the analysis window opened and closed, not where anything happened - so "
    "joining on either would attach a player to a frame chosen by the window size. The peak is "
    "the PRIMARY reference, not the only one consulted: every frame in [start, end] is "
    "evaluated, and a disagreement across the span is reported rather than resolved by the "
    "peak alone.")

# What to do when different players are attributed within one event's span.
ON_CONFLICT_AMBIGUOUS = "AMBIGUOUS"
ON_CONFLICT_REJECTED = "REJECTED"
ON_CONFLICT_POLICIES = (ON_CONFLICT_AMBIGUOUS, ON_CONFLICT_REJECTED)

# ------------------------------------------------------------------------- provenance
# The PUBLISHED, lowercase vocabulary. Matching a different spelling would silently make every
# prediction eligible - the same trap the association layer documents.
PROV_DETECTED = "detected"
PROV_RECOVERED = "recovered"
PROV_PREDICTED = "predicted"
PUBLISHED_PROVENANCE = (PROV_DETECTED, PROV_RECOVERED, PROV_PREDICTED)

# Which evidence actually decided. A consumer that wants to treat geometry-only attributions
# differently from temporally supported ones reads one field.
E_GEOMETRY = "SINGLE_FRAME_GEOMETRY"
E_GEOMETRY_TEMPORAL = "SINGLE_FRAME_GEOMETRY_AND_TEMPORAL_SUPPORT"
E_GEOMETRY_POSE = "SINGLE_FRAME_GEOMETRY_AND_POSE"
E_GEOMETRY_POSE_TEMPORAL = "SINGLE_FRAME_GEOMETRY_POSE_AND_TEMPORAL_SUPPORT"
E_NONE = "NO_EVIDENCE"
ATTRIBUTION_EVIDENCE_PROVENANCE = (E_GEOMETRY, E_GEOMETRY_TEMPORAL, E_GEOMETRY_POSE,
                                   E_GEOMETRY_POSE_TEMPORAL, E_NONE)

# Evidence sub-keys. A component that was not computed must be PRESENT AND NULL: an absent key
# and a zero are both lies about what happened.
PLAYER_RACKET_EVIDENCE_KEYS = ("raw_score", "geometric_score", "temporal_support",
                               "ambiguity_margin", "runner_up_raw_score", "candidate_count",
                               "player_provenance", "existing_association_status",
                               "evidence_level", "evidence_provenance")
CONTACT_EVENT_EVIDENCE_KEYS = ("primary_join_frame", "primary_join_frame_index",
                               "attribution_at_join_frame", "frames_in_span",
                               "frames_with_attribution", "distinct_players_in_span",
                               "interval_overlap_frames", "consecutive_support_at_join",
                               "runner_up_player_track_id", "evidence_level",
                               "raw_score_at_join")


def _finite(*vals) -> bool:
    for v in vals:
        try:
            if not math.isfinite(float(v)):
                return False
        except (TypeError, ValueError):
            return False
    return True


# ==================================================================== the policies
class AttributionPolicy:
    """
    The player-racket acceptance rule. Three states and no fallback threshold anywhere.

        DISABLED      nothing evaluated; the schema key is absent.
        NOT_MEASURED  enabled with a required parameter null -> every player resolves to
                      UNAVAILABLE with POLICY_NOT_MEASURED, loudly and per decision, rather
                      than a default silently deciding who owns a racket.
        CONFIGURED    enabled and fully specified.
    """

    REQUIRED = ("attribution_threshold", "ambiguity_margin", "max_gap_player_heights",
                "min_consecutive_support")

    def __init__(self, cfg: Optional[dict] = None):
        c = dict(cfg or {})
        self.enabled = bool(c.get("enabled", False))
        self.mode = str(c.get("mode", "experimental"))
        self.action = str(c.get("action", "observe"))
        self.policy_version = str(c.get("policy_version", POLICY_VERSION))
        self.attribution_threshold = c.get("attribution_threshold")
        self.ambiguity_margin = c.get("ambiguity_margin")
        self.max_gap_player_heights = c.get("max_gap_player_heights")
        self.min_consecutive_support = c.get("min_consecutive_support")
        self.tau_player_heights = float(c.get("tau_player_heights", 0.6))
        self.containment_weight = float(c.get("containment_weight", 0.0))
        self.allow_recovered_players = bool(c.get("allow_recovered_players", False))
        self.require_confirmed_track = bool(c.get("require_confirmed_track", True))
        self.use_pose_evidence = bool(c.get("use_pose_evidence", False))
        self.pose_weight = float(c.get("pose_weight", 0.0))
        self.pose_tau_player_heights = float(c.get("pose_tau_player_heights", 0.25))
        self.pose_min_keypoint_confidence = float(c.get("pose_min_keypoint_confidence", 0.3))
        self.use_temporal_evidence = bool(c.get("use_temporal_evidence", False))
        self.temporal_weight = float(c.get("temporal_weight", 0.0))
        self.temporal_expiry_frames = int(c.get("temporal_expiry_frames", 5))
        self.max_retained_profiles = int(c.get("max_retained_profiles", 16))
        self.max_retained_intervals = int(c.get("max_retained_intervals", 64))
        self.use_existing_association_evidence = bool(
            c.get("use_existing_association_evidence", False))
        self.no_evidence_status = str(c.get("no_evidence_status", UNAVAILABLE))
        self.missing = [k for k in self.REQUIRED if c.get(k) is None]

    @property
    def state(self) -> str:
        if not self.enabled:
            return "DISABLED"
        return "NOT_MEASURED" if self.missing else "CONFIGURED"

    @property
    def usable(self) -> bool:
        return self.state == "CONFIGURED"

    def combine(self, geo, pose, temporal) -> Tuple[Optional[float], str]:
        """
        Weighted mean over the components that EXIST. Geometry is mandatory.

        The denominator is the sum of the weights of AVAILABLE components, never a fixed vector
        with holes filled in, so a missing pose widens uncertainty instead of counting against
        a player. The result is an UNCALIBRATED raw score - it is not a probability and is
        never named one.
        """
        if geo is None:
            return None, E_NONE
        num, den = float(geo.score), 1.0
        used_pose = used_temporal = False
        if self.use_pose_evidence and pose is not None and self.pose_weight > 0:
            num += self.pose_weight * float(pose.score)
            den += self.pose_weight
            used_pose = True
        if self.use_temporal_evidence and temporal is not None and self.temporal_weight > 0:
            num += self.temporal_weight * float(temporal.score)
            den += self.temporal_weight
            used_temporal = True
        score = num / den if den > 0 else None
        if score is not None:
            score = min(max(float(score), 0.0), 1.0)
        prov = (E_GEOMETRY_POSE_TEMPORAL if (used_pose and used_temporal)
                else E_GEOMETRY_POSE if used_pose
                else E_GEOMETRY_TEMPORAL if used_temporal
                else E_GEOMETRY)
        return score, prov

    def to_dict(self) -> dict:
        return {
            "enabled": self.enabled, "state": self.state, "mode": self.mode,
            "action": self.action, "policy_version": self.policy_version,
            "attribution_threshold": self.attribution_threshold,
            "ambiguity_margin": self.ambiguity_margin,
            "max_gap_player_heights": self.max_gap_player_heights,
            "min_consecutive_support": self.min_consecutive_support,
            "tau_player_heights": self.tau_player_heights,
            "containment_weight": self.containment_weight,
            "allow_recovered_players": self.allow_recovered_players,
            "require_confirmed_track": self.require_confirmed_track,
            "use_pose_evidence": self.use_pose_evidence, "pose_weight": self.pose_weight,
            "use_temporal_evidence": self.use_temporal_evidence,
            "temporal_weight": self.temporal_weight,
            "temporal_expiry_frames": self.temporal_expiry_frames,
            "max_retained_profiles": self.max_retained_profiles,
            "max_retained_intervals": self.max_retained_intervals,
            "use_existing_association_evidence": self.use_existing_association_evidence,
            "no_evidence_status": self.no_evidence_status,
            "unmeasured_parameters": list(self.missing),
        }


class EventAttributionPolicy:
    """The contact-event join rule. Same three states, same refusal to default."""

    REQUIRED = ("min_interval_overlap_frames",)

    def __init__(self, cfg: Optional[dict] = None):
        c = dict(cfg or {})
        self.enabled = bool(c.get("enabled", False))
        self.mode = str(c.get("mode", "experimental"))
        self.action = str(c.get("action", "observe"))
        self.policy_version = str(c.get("policy_version", EVENT_POLICY_VERSION))
        self.primary_join_frame = str(c.get("primary_join_frame",
                                            PRIMARY_JOIN_FRAME_DEFAULT))
        self.min_interval_overlap_frames = c.get("min_interval_overlap_frames")
        self.require_attribution_at_primary_join_frame = bool(
            c.get("require_attribution_at_primary_join_frame", True))
        self.on_conflicting_span = str(c.get("on_conflicting_span", ON_CONFLICT_AMBIGUOUS))
        self.allow_peak_gap_fill = bool(c.get("allow_peak_gap_fill", False))
        self.no_evidence_status = str(c.get("no_evidence_status", UNAVAILABLE))
        self.missing = [k for k in self.REQUIRED if c.get(k) is None]

    @property
    def state(self) -> str:
        if not self.enabled:
            return "DISABLED"
        return "NOT_MEASURED" if self.missing else "CONFIGURED"

    @property
    def usable(self) -> bool:
        return self.state == "CONFIGURED"

    def to_dict(self) -> dict:
        return {
            "enabled": self.enabled, "state": self.state, "mode": self.mode,
            "action": self.action, "policy_version": self.policy_version,
            "primary_join_frame": self.primary_join_frame,
            "primary_join_frame_rationale": PRIMARY_JOIN_FRAME_RATIONALE,
            "min_interval_overlap_frames": self.min_interval_overlap_frames,
            "require_attribution_at_primary_join_frame":
                self.require_attribution_at_primary_join_frame,
            "on_conflicting_span": self.on_conflicting_span,
            "allow_peak_gap_fill": self.allow_peak_gap_fill,
            "no_evidence_status": self.no_evidence_status,
            "unmeasured_parameters": list(self.missing),
        }


# ================================================================ temporal evidence
@dataclasses.dataclass
class TemporalSupport:
    """How long this player-racket relationship has held. Never evidence on its own."""
    consecutive_support: int = 0
    recent_support_count: int = 0
    frames_since_first: int = 0
    frames_since_last: int = 0
    gaps: int = 0
    racket_identity_changes: int = 0
    score: float = 0.0

    def to_dict(self) -> dict:
        return {"consecutive_support": int(self.consecutive_support),
                "recent_support_count": int(self.recent_support_count),
                "frames_since_first": int(self.frames_since_first),
                "frames_since_last": int(self.frames_since_last),
                "gaps": int(self.gaps),
                "racket_identity_changes": int(self.racket_identity_changes),
                "score": round(float(self.score), 4)}


@dataclasses.dataclass
class Profile:
    """
    A bounded temporal evidence profile for ONE player track.

    Every entry carries a creation frame, a last-update frame and an expiry condition, so the
    store is a function of players on court rather than of video length.
    """
    player_track_id: int
    racket_detection_id: Optional[int]
    created_frame: int
    last_update_frame: int
    consecutive_support: int = 1
    total_support: int = 1
    gaps: int = 0
    racket_identity_changes: int = 0
    interval_start_frame: int = 0
    recent: collections.deque = dataclasses.field(default_factory=lambda:
                                                  collections.deque(maxlen=32))

    def expired(self, frame_index: int, expiry_frames: int) -> bool:
        age = int(frame_index) - int(self.last_update_frame)
        return age < 0 or age > int(expiry_frames)


@dataclasses.dataclass
class Interval:
    """
    A closed STABLE attribution interval, retained for the contact-event join.

    An interval is only recorded once `consecutive_support >= min_consecutive_support`: a
    single-frame coincidence is a candidate, not an interval.
    """
    player_track_id: int
    racket_detection_id: Optional[int]
    start_frame: int
    end_frame: int
    consecutive_support: int
    closed_reason: str
    # DIAGNOSTIC, and the only field with a default. An interval that never saw the racket
    # id change has zero changes, so 0 is the correct value rather than a stand-in for a
    # missing measurement - which is why it may default while `closed_reason` may not: an
    # interval that cannot say WHY it closed is not publishable. Both internal call sites
    # pass it explicitly by keyword.
    racket_identity_changes: int = 0

    def covers(self, frame_index: int) -> bool:
        return int(self.start_frame) <= int(frame_index) <= int(self.end_frame)

    def overlap(self, start: int, end: int) -> int:
        lo = max(int(self.start_frame), int(start))
        hi = min(int(self.end_frame), int(end))
        return max(0, hi - lo + 1)

    def to_dict(self) -> dict:
        return {"player_track_id": int(self.player_track_id),
                "racket_detection_id": (None if self.racket_detection_id is None
                                        else int(self.racket_detection_id)),
                "start_frame": int(self.start_frame), "end_frame": int(self.end_frame),
                "consecutive_support": int(self.consecutive_support),
                "racket_identity_changes": int(self.racket_identity_changes),
                "closed_reason": self.closed_reason}


# ==================================================================== record builders
def empty_player_record(status: str = UNAVAILABLE, reason: str = PR_DISABLED,
                        policy_version: str = POLICY_VERSION) -> dict:
    """
    The attribution value for a player that was not attributed. Always the SAME shape.

    A consumer must never have to distinguish "the key is absent" from "the key is present and
    empty" to learn what happened; the status and the reason say it. Note that the key is
    absent entirely when the layer is DISABLED - this record is for the enabled-but-no-result
    case.
    """
    return {
        "policy_version": policy_version,
        "status": status,
        "player_track_id": None,
        "racket_detection_id": None,
        "evidence": {k: None for k in PLAYER_RACKET_EVIDENCE_KEYS},
        "reason_codes": [reason],
    }


def empty_event_record(status: str = UNAVAILABLE, reasons: Optional[Sequence[str]] = None,
                       policy_version: str = EVENT_POLICY_VERSION,
                       enabled: bool = False, mode: str = "experimental",
                       action: str = "observe") -> dict:
    """A contact-event attribution record that asserts nothing."""
    return {
        "enabled": bool(enabled),
        "mode": mode,
        "action": action,
        "policy_version": policy_version,
        "status": status,
        "player_track_id": None,
        "racket_detection_id": None,
        "event_id": None,
        "evidence": {k: None for k in CONTACT_EVENT_EVIDENCE_KEYS},
        "reason_codes": list(reasons or []),
    }


# ============================================================ the player-racket attributor
class PlayerRacketAttributor:
    """
    One instance per video. Frame-synchronous, streaming, CPU-only, deterministic.

    STREAMING AND CHUNK INVARIANT. Everything needed to decide frame N is supplied for frame N;
    the only carried state is the bounded temporal profile store, keyed by track id and expired
    by frame index. It never looks ahead, so where a caller draws a chunk boundary cannot change
    a result.

    FAIL CLOSED, AND WHAT THAT MEANS HERE. The action is `observe`: this layer adds a record and
    removes nothing, so the risk is not deletion but ASSERTION. `attribute()` never raises on
    data - an invalid box, a NaN coordinate, a missing provenance and an empty frame all resolve
    to an explicit status. The caller's guard exists for programming errors, and on a guard trip
    the caller must publish nothing rather than a partial attribution.
    """

    def __init__(self, cfg: Optional[dict] = None):
        self.policy = AttributionPolicy(cfg)
        self._profiles: Dict[int, Profile] = {}
        self._intervals: collections.deque = collections.deque(
            maxlen=max(1, int(self.policy.max_retained_intervals)))
        self._shot_id: Optional[int] = None
        self.frame_index = -1

        self.frames_seen = 0
        self.frames_evaluated = 0
        self.players_seen = 0
        self.players_eligible = 0
        self.pairs_scored = 0
        self.status_counts = collections.Counter()
        self.reason_counts = collections.Counter()
        self.provenance_counts = collections.Counter()
        self.multi_candidate_frames = 0
        self.ownership_changes = 0
        self.stale_ownership_events = 0
        self.one_to_one_violations = 0
        self.predicted_player_attribution_violations = 0
        self.intervals_opened = 0
        self.intervals_closed = 0
        self.max_profiles_held = 0
        self.max_intervals_held = 0

    # ------------------------------------------------------------------- eligibility
    def eligibility(self, player: dict) -> Tuple[bool, Optional[str], Optional[str]]:
        """
        Which player records may receive an attribution at all. Returns
        `(eligible, reason_if_not, provenance)`.

        The order is deliberate. Provenance is checked FIRST, before the box, because a
        PREDICTED record often has a perfectly well-formed box - it is a motion model's opinion
        about where a player should be, and rejecting it for the right reason matters for the
        measured rates.
        """
        if "provenance" not in player or player.get("provenance") is None:
            return False, PR_PROVENANCE_MISSING, None
        prov = str(player.get("provenance"))
        if prov not in PUBLISHED_PROVENANCE:
            return False, PR_PROVENANCE_UNKNOWN, prov
        if prov == PROV_PREDICTED:
            # NEVER positive attribution evidence, and there is deliberately no config key that
            # could change this. A predicted player must never inherit an attributed racket.
            return False, PR_PLAYER_PREDICTED, prov
        if prov == PROV_RECOVERED and not self.policy.allow_recovered_players:
            return False, PR_PLAYER_RECOVERED_NOT_PERMITTED, prov
        if self.policy.require_confirmed_track and player.get("confirmed") is False:
            return False, PR_PLAYER_NOT_CONFIRMED, prov
        if not valid_box(player.get("bbox")):
            return False, PR_PLAYER_BOX_INVALID, prov
        return True, None, prov

    @staticmethod
    def _pose_of(player: dict):
        pose = player.get("pose")
        if not isinstance(pose, dict):
            return None, None
        return pose.get("keypoints"), pose.get("status")

    @staticmethod
    def _existing_association_status(player: dict) -> Optional[str]:
        """
        The existing association layer's opinion, RECORDED and never authoritative.

        That layer's own decision lock says NEEDS_IMPROVEMENT: precision 0.7333 with 4 false
        associations on 32 held-out episodes. It is published here so an analyst can compare the
        two mechanisms, and it never changes a status.
        """
        ra = player.get("racket_association")
        if not isinstance(ra, dict):
            return None
        return ra.get("status")

    # -------------------------------------------------------------------- one frame
    def attribute(self, players: Sequence[dict], rackets: Sequence[dict], frame_index: int,
                  shot_id: Optional[int] = None,
                  is_shot_boundary: bool = False) -> List[dict]:
        """
        One frame. Returns one attribution record per player, in the SAME ORDER as `players`.

        Never raises on data. Every malformed input resolves to an explicit status with a reason
        code.
        """
        self.frame_index = int(frame_index)
        self.frames_seen += 1
        self.players_seen += len(players)

        # A shot boundary invalidates every carried profile: across a cut the camera changed, so
        # "this player held a racket a moment ago" is a statement about different footage.
        if is_shot_boundary or (self._shot_id is not None and shot_id != self._shot_id):
            self._close_all_intervals("SHOT_BOUNDARY")
            self._profiles.clear()
        self._shot_id = shot_id

        if not self.policy.enabled:
            return [empty_player_record(UNAVAILABLE, PR_DISABLED,
                                        self.policy.policy_version) for _ in players]
        if not self.policy.usable:
            out = [empty_player_record(UNAVAILABLE, PR_POLICY_NOT_MEASURED,
                                       self.policy.policy_version) for _ in players]
            for _ in out:
                self.status_counts[UNAVAILABLE] += 1
                self.reason_counts[PR_POLICY_NOT_MEASURED] += 1
            return out

        self.frames_evaluated += 1
        out: List[Optional[dict]] = [None] * len(players)
        eligible: List[int] = []
        prov_of: Dict[int, Optional[str]] = {}

        for i, p in enumerate(players):
            ok, why, prov = self.eligibility(p if isinstance(p, dict) else {})
            prov_of[i] = prov
            if ok:
                eligible.append(i)
                self.players_eligible += 1
            else:
                out[i] = self._record(UNAVAILABLE, None, None, {}, [why], prov,
                                      self._existing_association_status(p)
                                      if isinstance(p, dict) else None)
                self.status_counts[UNAVAILABLE] += 1
                self.reason_counts[why] += 1

        if not eligible:
            reason = PR_NO_PLAYER_IN_FRAME if not players else None
            if reason:
                pass                       # no players at all: nothing to return per player
            self._expire(players)
            return [r for r in out]

        usable_rackets = [(j, d) for j, d in enumerate(rackets)
                          if isinstance(d, dict) and valid_box(d.get("bbox"))]
        n_invalid = len(rackets) - len(usable_rackets)
        if not usable_rackets:
            reason = PR_RACKET_BOX_INVALID if n_invalid else PR_NO_RACKET_IN_FRAME
            for i in eligible:
                # UNAVAILABLE, not REJECTED: no racket was weighed and found wanting, there was
                # nothing to weigh. Collapsing these would make the rejection rate meaningless.
                out[i] = self._record(UNAVAILABLE, None, None, {}, [reason], prov_of[i],
                                      self._existing_association_status(players[i]))
                self.status_counts[UNAVAILABLE] += 1
                self.reason_counts[reason] += 1
            self._expire(players)
            return [r for r in out]

        scored = self._score_pairs(players, usable_rackets, eligible)
        decisions = self._assign(scored, eligible, players, prov_of)
        for i in eligible:
            out[i] = decisions[i]
            self.status_counts[decisions[i]["status"]] += 1
            for r in decisions[i]["reason_codes"]:
                self.reason_counts[r] += 1
            ep = decisions[i]["evidence"].get("evidence_provenance")
            if ep:
                self.provenance_counts[ep] += 1
            if (decisions[i]["status"] == ATTRIBUTED
                    and prov_of.get(i) == PROV_PREDICTED):
                # Structurally unreachable - a predicted player never enters `eligible`. Counted
                # anyway, because a metric that can only ever read zero is the one that proves
                # the invariant held rather than that nobody checked.
                self.predicted_player_attribution_violations += 1

        self._check_one_to_one(decisions, eligible)
        self._update_profiles(players, decisions, eligible)
        self._expire(players)
        self.max_profiles_held = max(self.max_profiles_held, len(self._profiles))
        self.max_intervals_held = max(self.max_intervals_held, len(self._intervals))
        return [r for r in out]

    # ------------------------------------------------------------------ scoring
    def _score_pairs(self, players, usable_rackets, eligible) -> Dict[Tuple[int, int], dict]:
        out: Dict[Tuple[int, int], dict] = {}
        for j, det in usable_rackets:
            for i in eligible:
                p = players[i]
                geo = geometry_score(det["bbox"], p["bbox"], self.policy.tau_player_heights,
                                     self.policy.containment_weight)
                if geo is None:
                    continue
                if geo.gap_player_heights > float(self.policy.max_gap_player_heights):
                    continue                          # outside the gate: not a candidate
                kps, status = self._pose_of(p)
                pose = (pose_score(det["bbox"], kps, p["bbox"], status,
                                   self.policy.pose_tau_player_heights,
                                   self.policy.pose_min_keypoint_confidence)
                        if self.policy.use_pose_evidence else None)
                temporal = self._temporal_for(p, j)
                s, prov = self.policy.combine(geo, pose, temporal)
                if s is None or not _finite(s):
                    continue
                self.pairs_scored += 1
                out[(j, i)] = {"raw_score": float(s), "geo": geo, "pose": pose,
                               "temporal": temporal, "evidence_provenance": prov}
        return out

    def _temporal_for(self, player: dict, racket_detection_id: int) -> Optional[TemporalSupport]:
        """
        Support from THIS track's own recent attributions, or None - never a zero.

        "This player has not been seen holding a racket" and "this player was recently seen
        holding one" are different facts, and only the second is evidence. Temporal support can
        only reinforce a geometric candidate that already exists on this frame; it never creates
        one. That rule is what stops the documented racket-id instability (flip-rate upper bound
        0.114) from manufacturing ownership.
        """
        if not self.policy.use_temporal_evidence:
            return None
        tid = player.get("local_track_id")
        prof = self._profiles.get(tid)
        if prof is None:
            return None
        age = self.frame_index - int(prof.last_update_frame)
        expiry = int(self.policy.temporal_expiry_frames)
        if age < 0 or age > expiry:
            return None
        decay = 1.0 - (age / max(float(expiry), 1e-6))
        return TemporalSupport(
            consecutive_support=prof.consecutive_support,
            recent_support_count=len(prof.recent),
            frames_since_first=self.frame_index - int(prof.created_frame),
            frames_since_last=age, gaps=prof.gaps,
            racket_identity_changes=prof.racket_identity_changes,
            score=min(max(decay, 0.0), 1.0))

    # -------------------------------------------- deterministic one-to-one assignment
    def _assign(self, scored, eligible, players, prov_of) -> Dict[int, dict]:
        """
        Resolve the whole frame at once, with AMBIGUOUS and REJECTED as real outcomes.

        THE TOTAL ORDER IS THE DETERMINISM GUARANTEE. Candidates are ordered by
        `(-raw_score, player_track_id, racket_detection_id)`. Every component is a stable
        identity, so the result cannot depend on dict order, insertion order, thread scheduling
        or a solver's arbitrary tie choice.

        AMBIGUITY IS CHECKED PER RACKET AND BEFORE ANY ASSIGNMENT. If a racket's two best
        players are within `ambiguity_margin`, that racket is ambiguous however tidy a global
        assignment would have been: the evidence for that particular racket genuinely does not
        separate two people. BOTH tied candidates learn they were tied - telling only the winner
        would leave the runner-up reporting a bare UNAVAILABLE, which reads as "no racket was
        near me" when the truth is "a racket was equally near us".
        """
        thr = float(self.policy.attribution_threshold)
        margin = float(self.policy.ambiguity_margin)
        out: Dict[int, dict] = {}

        def tid_of(i):
            v = players[i].get("local_track_id")
            return (0, int(v)) if isinstance(v, int) and not isinstance(v, bool) else (1, i)

        by_racket: Dict[int, List[Tuple[float, tuple, int]]] = collections.defaultdict(list)
        for (j, i), v in scored.items():
            by_racket[j].append((float(v["raw_score"]), tid_of(i), i))

        ambiguous: Dict[int, Tuple[int, dict, Optional[float]]] = {}
        accepted: List[Tuple[float, tuple, int, int]] = []
        for j in sorted(by_racket):
            rows = sorted(by_racket[j], key=lambda t: (-t[0], t[1], j))
            if len(rows) > 1:
                self.multi_candidate_frames += 1
            best_s, _bt, best_i = rows[0]
            if best_s < thr:
                continue                                   # no candidate clears the bar
            if len(rows) > 1 and (best_s - rows[1][0]) < margin:
                for s, _t, i in rows[:2]:
                    ambiguous[i] = (j, scored[(j, i)], rows[1][0])
                continue
            accepted.append((best_s, _bt, best_i, j))

        # greedy over the SAME total order. Documented in the module docstring: not guaranteed
        # globally optimal, and deterministic, which is the trade this layer chooses.
        taken_players: set = set()
        taken_rackets: set = set()
        matched: Dict[int, int] = {}
        for _s, _t, i, j in sorted(accepted, key=lambda t: (-t[0], t[1], t[3])):
            if i in taken_players or j in taken_rackets:
                continue
            taken_players.add(i)
            taken_rackets.add(j)
            matched[i] = j

        for i in eligible:
            assoc = self._existing_association_status(players[i])
            if i in ambiguous:
                j, v, runner = ambiguous[i]
                out[i] = self._record(AMBIGUOUS, players[i].get("local_track_id"), j, v,
                                      [PR_WITHIN_AMBIGUITY_MARGIN], prov_of[i], assoc,
                                      runner_up=runner, candidate_count=len(by_racket[j]),
                                      withhold_score=True)
                continue
            if i in matched:
                j = matched[i]
                v = scored[(j, i)]
                runner = self._runner_up(by_racket[j], i)
                out[i] = self._record(ATTRIBUTED, players[i].get("local_track_id"), j, v,
                                      [PR_ATTRIBUTED], prov_of[i], assoc,
                                      runner_up=runner, candidate_count=len(by_racket[j]))
                continue
            mine = sorted(((v["raw_score"], j) for (j, ii), v in scored.items() if ii == i),
                          key=lambda t: (-t[0], t[1]))
            if not mine:
                # UNAVAILABLE: no racket was inside the gate, so no candidate was weighed.
                out[i] = self._record(UNAVAILABLE, players[i].get("local_track_id"), None, {},
                                      [PR_NO_CANDIDATE_IN_GATE], prov_of[i], assoc)
                continue
            s, j = mine[0]
            v = scored[(j, i)]
            if s < thr:
                out[i] = self._record(REJECTED, players[i].get("local_track_id"), j, v,
                                      [PR_BELOW_THRESHOLD], prov_of[i], assoc,
                                      candidate_count=len(by_racket[j]))
            else:
                out[i] = self._record(REJECTED, players[i].get("local_track_id"), j, v,
                                      [PR_RACKET_TAKEN], prov_of[i], assoc,
                                      candidate_count=len(by_racket[j]))
        return out

    @staticmethod
    def _runner_up(rows, winner_i) -> Optional[float]:
        others = [s for s, _t, i in rows if i != winner_i]
        return max(others) if others else None

    def _record(self, status, player_track_id, racket_detection_id, v, reasons, provenance,
                association_status, runner_up=None, candidate_count=None,
                withhold_score: bool = False) -> dict:
        geo = v.get("geo") if isinstance(v, dict) else None
        temporal = v.get("temporal") if isinstance(v, dict) else None
        raw = v.get("raw_score") if isinstance(v, dict) else None
        # AMBIGUOUS carries no raw score by construction: the point of the status is that no
        # single score decided, and publishing one would invite a consumer to use it.
        if withhold_score:
            raw = None
        level = (L2_TEMPORAL_CONSISTENCY if temporal is not None
                 else L1_SINGLE_FRAME_GEOMETRY if geo is not None
                 else L0_NO_EVIDENCE)
        return {
            "policy_version": self.policy.policy_version,
            "status": status,
            "player_track_id": (None if status not in NAMED_STATUSES
                                else (int(player_track_id)
                                      if isinstance(player_track_id, int)
                                      and not isinstance(player_track_id, bool) else None)),
            "racket_detection_id": (None if racket_detection_id is None
                                    else int(racket_detection_id)),
            "evidence": {
                "raw_score": (None if raw is None else round(float(raw), 4)),
                "geometric_score": (None if geo is None else round(float(geo.score), 4)),
                "temporal_support": (None if temporal is None else temporal.to_dict()),
                "ambiguity_margin": self.policy.ambiguity_margin,
                "runner_up_raw_score": (None if runner_up is None
                                        else round(float(runner_up), 4)),
                "candidate_count": (None if candidate_count is None
                                    else int(candidate_count)),
                "player_provenance": provenance,
                "existing_association_status": association_status,
                "evidence_level": level,
                "evidence_provenance": (v.get("evidence_provenance", E_NONE)
                                        if isinstance(v, dict) else E_NONE),
            },
            "reason_codes": list(reasons),
        }

    # ------------------------------------------------------------- structural checks
    def _check_one_to_one(self, decisions, eligible) -> None:
        """
        Count violations rather than assume the invariant. A metric that reads zero because it
        was measured is different from one that reads zero because nobody looked.
        """
        rackets = [decisions[i]["racket_detection_id"] for i in eligible
                   if decisions[i]["status"] == ATTRIBUTED]
        players = [decisions[i]["player_track_id"] for i in eligible
                   if decisions[i]["status"] == ATTRIBUTED]
        if len(rackets) != len(set(rackets)):
            self.one_to_one_violations += 1
        if len([p for p in players if p is not None]) != len(
                {p for p in players if p is not None}):
            self.one_to_one_violations += 1

    # ------------------------------------------------------------- temporal profiles
    def _update_profiles(self, players, decisions, eligible) -> None:
        attributed_tids = set()
        for i in eligible:
            d = decisions[i]
            if d["status"] != ATTRIBUTED:
                continue
            tid = d["player_track_id"]
            if tid is None:
                continue
            attributed_tids.add(tid)
            rid = d["racket_detection_id"]
            prof = self._profiles.get(tid)
            if prof is None:
                if len(self._profiles) >= int(self.policy.max_retained_profiles):
                    # Bounded by construction. Evict the least recently updated profile and
                    # record it, rather than growing without limit or silently dropping.
                    oldest = min(self._profiles.values(),
                                 key=lambda pr: (pr.last_update_frame, pr.player_track_id))
                    self._close_interval(oldest, "EVICTED_AT_PROFILE_CAP")
                    self._profiles.pop(oldest.player_track_id, None)
                self._profiles[tid] = Profile(
                    player_track_id=tid, racket_detection_id=rid,
                    created_frame=self.frame_index, last_update_frame=self.frame_index,
                    interval_start_frame=self.frame_index)
                self._profiles[tid].recent.append(self.frame_index)
                self.intervals_opened += 1
                continue
            gap = self.frame_index - int(prof.last_update_frame)
            if gap > 1:
                prof.gaps += 1
                prof.consecutive_support = 1
                self._close_interval(prof, "SUPPORT_GAP")
                prof.interval_start_frame = self.frame_index
            else:
                prof.consecutive_support += 1
            if rid != prof.racket_detection_id:
                # The documented instability, counted per occurrence rather than smoothed away.
                prof.racket_identity_changes += 1
                self.ownership_changes += 1
                self._close_interval(prof, "RACKET_IDENTITY_CHANGED")
                prof.interval_start_frame = self.frame_index
                prof.consecutive_support = 1
            prof.racket_detection_id = rid
            prof.last_update_frame = self.frame_index
            prof.total_support += 1
            prof.recent.append(self.frame_index)

    def _close_interval(self, prof: Profile, reason: str) -> None:
        """Record a stable interval, if it was ever stable. A single-frame coincidence is a
        candidate and never becomes an interval."""
        need = int(self.policy.min_consecutive_support or 1 << 30)
        if prof.consecutive_support >= need:
            self._intervals.append(Interval(
                player_track_id=prof.player_track_id,
                racket_detection_id=prof.racket_detection_id,
                start_frame=int(prof.interval_start_frame),
                end_frame=int(prof.last_update_frame),
                consecutive_support=int(prof.consecutive_support),
                racket_identity_changes=int(prof.racket_identity_changes),
                closed_reason=reason))
            self.intervals_closed += 1

    def _close_all_intervals(self, reason: str) -> None:
        for prof in sorted(self._profiles.values(), key=lambda p: p.player_track_id):
            self._close_interval(prof, reason)

    def _expire(self, players) -> None:
        """
        Bounded by construction. A profile survives only while its track is live AND inside the
        expiry window; both are checked every frame, so the store cannot outgrow the number of
        players on court.
        """
        live = {p.get("local_track_id") for p in players if isinstance(p, dict)}
        expiry = int(self.policy.temporal_expiry_frames)
        for tid in sorted(self._profiles, key=lambda t: (t is None, t)):
            prof = self._profiles[tid]
            if tid not in live or prof.expired(self.frame_index, expiry):
                self.stale_ownership_events += 1
                self._close_interval(prof, "EXPIRED" if tid in live else "TRACK_GONE")
                self._profiles.pop(tid, None)

    # ------------------------------------------------------- the interval view for STEP 7
    def intervals_overlapping(self, start: int, end: int) -> List[Interval]:
        """
        Every retained stable interval overlapping `[start, end]`, plus the LIVE profiles
        expressed as open intervals.

        Live profiles are included because an event's peak often arrives while the attribution
        that covers it is still open - excluding them would make the join fail on exactly the
        events it exists to serve.
        """
        out: List[Interval] = [iv for iv in self._intervals if iv.overlap(start, end) > 0]
        need = int(self.policy.min_consecutive_support or 1 << 30)
        for tid in sorted(self._profiles, key=lambda t: (t is None, t)):
            prof = self._profiles[tid]
            if prof.consecutive_support < need:
                continue
            live = Interval(player_track_id=prof.player_track_id,
                            racket_detection_id=prof.racket_detection_id,
                            start_frame=int(prof.interval_start_frame),
                            end_frame=int(prof.last_update_frame),
                            consecutive_support=int(prof.consecutive_support),
                            racket_identity_changes=int(prof.racket_identity_changes),
                            closed_reason="LIVE")
            if live.overlap(start, end) > 0:
                out.append(live)
        return sorted(out, key=lambda iv: (iv.start_frame, iv.player_track_id,
                                           iv.end_frame))

    # ------------------------------------------------------------------------ stats
    def stats(self) -> dict:
        seen = max(1, self.players_seen)
        attributed = int(self.status_counts[ATTRIBUTED])
        ambiguous = int(self.status_counts[AMBIGUOUS])
        rejected = int(self.status_counts[REJECTED])
        unavailable = int(self.status_counts[UNAVAILABLE])
        decided = attributed + ambiguous + rejected + unavailable
        return {
            **self.policy.to_dict(),
            # BRIEF S15. Accuracy is NOT_MEASURED and says so in the payload itself, so a
            # consumer reading stats() cannot mistake a mechanism rate for a correctness rate.
            # No attribution ground truth exists in this repository; temporal stability,
            # heuristic score and agreement-with-nearest-player are all mechanism behaviour.
            "attribution_accuracy": "NOT_MEASURED",
            "accuracy_note": ("no attribution ground truth exists in this repository, so "
                              "correctness is unmeasured. Every rate below describes "
                              "MECHANISM BEHAVIOUR, not correctness."),
            "frames_seen": int(self.frames_seen),
            "frames_evaluated": int(self.frames_evaluated),
            "player_records_seen": int(self.players_seen),
            "player_records_eligible": int(self.players_eligible),
            "eligible_player_coverage": {
                "numerator": int(self.players_eligible), "denominator": int(self.players_seen),
                "rate": (round(self.players_eligible / seen, 4) if self.players_seen else None)},
            "pairs_scored": int(self.pairs_scored),
            "status_counts": {k: int(self.status_counts[k]) for k in ATTRIBUTION_STATUSES},
            "status_rates": {
                k: {"numerator": int(self.status_counts[k]), "denominator": decided,
                    "rate": (round(self.status_counts[k] / decided, 4) if decided else None)}
                for k in ATTRIBUTION_STATUSES},
            "reason_counts": {k: int(v) for k, v in sorted(self.reason_counts.items())},
            "evidence_provenance_counts": {k: int(v) for k, v
                                           in sorted(self.provenance_counts.items())},
            "multi_candidate_racket_decisions": int(self.multi_candidate_frames),
            "ownership_changes": int(self.ownership_changes),
            "stale_ownership_events": int(self.stale_ownership_events),
            "one_to_one_violations": int(self.one_to_one_violations),
            "predicted_player_attribution_violations":
                int(self.predicted_player_attribution_violations),
            "intervals_opened": int(self.intervals_opened),
            "intervals_closed": int(self.intervals_closed),
            "profiles_held": len(self._profiles),
            "max_profiles_held": int(self.max_profiles_held),
            "max_profiles_capacity": int(self.policy.max_retained_profiles),
            "intervals_held": len(self._intervals),
            "max_intervals_held": int(self.max_intervals_held),
            "max_intervals_capacity": int(self.policy.max_retained_intervals),
            "bounded": (self.max_profiles_held <= int(self.policy.max_retained_profiles)
                        and self.max_intervals_held
                        <= int(self.policy.max_retained_intervals)),
            "attribution_accuracy": "NOT_MEASURED",
            "accuracy_note": "every number here measures MECHANISM BEHAVIOUR. No attribution "
                             "ground truth exists, so no rate above is evidence that an "
                             "attributed player is the correct one.",
        }


# ========================================================== the contact-event attributor
# The statuses of a contact_event record this layer will attempt to attribute at all. Mirrors
# the upstream layer's own USABLE_STATUSES: an AMBIGUOUS or REJECTED event is not a contact
# claim, so there is nothing to attribute.
USABLE_EVENT_STATUSES = ("CONTACT_EVENT_CANDIDATE",)
EMITTED_EVENT_STATUSES = ("CONTACT_EVENT_CANDIDATE", "CONTACT_EVENT_AMBIGUOUS",
                          "CONTACT_EVENT_REJECTED")

# The documented case table. Every branch below names its case, and a test asserts every case
# is reachable, so the table cannot drift from the code.
CASE_TABLE = {
    "A_SINGLE_PLAYER_THROUGHOUT": "one player is attributed across the whole event span and at "
                                  "the primary join frame -> ATTRIBUTED",
    "B_DIFFERENT_PLAYER_DURING": "one player before and a different player during the span -> "
                                 "AMBIGUOUS or REJECTED per on_conflicting_span",
    "C_MISSING_AT_JOIN_FRAME": "no attribution at the primary join frame while valid intervals "
                               "surround the event -> UNAVAILABLE, or ATTRIBUTED with an "
                               "explicit gap-fill reason when allow_peak_gap_fill is set",
    "D_ONLY_PREDICTED_PLAYER": "only predicted player evidence exists -> UNAVAILABLE",
    "E_COMPETITIVE_CANDIDATES": "two or more eligible players have competitive evidence over "
                                "the event -> AMBIGUOUS",
    "F_NO_EVENT": "no contact event candidate on this frame -> UNAVAILABLE",
    "G_EVENT_NOT_USABLE": "the event status is AMBIGUOUS or REJECTED -> UNAVAILABLE, because "
                          "the event is not a contact claim to attribute",
    "H_OUTSIDE_EVERY_INTERVAL": "the event falls outside every valid attribution interval -> "
                                "REJECTED, because intervals existed and none covers it",
    "I_INSUFFICIENT_OVERLAP": "an interval covers the join frame but the span overlap is below "
                              "min_interval_overlap_frames -> REJECTED",
}


class ContactEventAttributor:
    """
    One instance per video. Consumes a contact_event candidate plus the player-racket layer's
    temporal evidence, and produces a frame-level attribution record.

    WHAT THIS ATTRIBUTES. A CONTACT EVENT CANDIDATE, not a verified hitter. The upstream event is
    itself unvalidated - `contact_classification` is NOT_MEASURED throughout this repository -
    so this layer's output inherits that and adds its own unvalidated attribution on top. Every
    emitted record carries `ATTRIBUTION_OF_A_CONTACT_EVENT_CANDIDATE_ONLY_...` as a standing
    reason code so a consumer reading one record in isolation still learns it.
    """

    def __init__(self, cfg: Optional[dict] = None):
        self.policy = EventAttributionPolicy(cfg)
        self.frames_seen = 0
        self.events_seen = 0
        self.events_usable = 0
        self.status_counts = collections.Counter()
        self.reason_counts = collections.Counter()
        self.case_counts = collections.Counter()
        self.join_success = 0
        self.join_failure = 0
        self.conflicting_spans = 0

    def attribute(self, contact_event: Optional[dict],
                  attributor: Optional[PlayerRacketAttributor],
                  players: Optional[Sequence[dict]] = None) -> dict:
        """
        One frame. Returns the contact-event attribution record to publish.

        Never raises on data. A malformed event, a missing attributor and an absent event all
        resolve to an explicit status with a reason code.
        """
        self.frames_seen += 1
        pv = self.policy.policy_version
        if not self.policy.enabled:
            return empty_event_record(UNAVAILABLE, [CE_DISABLED], pv)
        if not self.policy.usable:
            return self._finish(empty_event_record(UNAVAILABLE, [CE_POLICY_NOT_MEASURED], pv,
                                                   True, self.policy.mode,
                                                   self.policy.action), None)

        base = lambda: empty_event_record(UNAVAILABLE, [], pv, True, self.policy.mode,   # noqa
                                          self.policy.action)

        if contact_event is None:
            rec = base()
            rec["reason_codes"] = [CE_UPSTREAM_LAYER_ABSENT]
            return self._finish(rec, "F_NO_EVENT")
        if not isinstance(contact_event, dict):
            rec = base()
            rec["reason_codes"] = [CE_EVENT_MALFORMED]
            return self._finish(rec, "F_NO_EVENT")

        st = contact_event.get("status")
        if st not in EMITTED_EVENT_STATUSES:
            rec = base()
            rec["reason_codes"] = [CE_NO_EVENT_THIS_FRAME]
            return self._finish(rec, "F_NO_EVENT")
        self.events_seen += 1
        if st not in USABLE_EVENT_STATUSES:
            # UNAVAILABLE, not REJECTED. No candidate player was weighed and found wanting;
            # there was no contact claim to attribute in the first place.
            rec = base()
            rec["reason_codes"] = [CE_EVENT_NOT_USABLE]
            rec["event_id"] = contact_event.get("event_id")
            return self._finish(rec, "G_EVENT_NOT_USABLE")

        start = contact_event.get("start_frame")
        peak = contact_event.get("peak_frame")
        end = contact_event.get("end_frame")
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in (start, peak, end)) \
                or not (start <= peak <= end):
            rec = base()
            rec["reason_codes"] = [CE_EVENT_MALFORMED]
            rec["event_id"] = contact_event.get("event_id")
            return self._finish(rec, "F_NO_EVENT")
        self.events_usable += 1

        join_index = {JOIN_AT_PEAK: peak, JOIN_AT_START: start,
                      JOIN_AT_END: end}[self.policy.primary_join_frame]
        span_frames = int(end) - int(start) + 1
        rec = base()
        rec["event_id"] = contact_event.get("event_id")
        ev = rec["evidence"]
        ev["primary_join_frame"] = self.policy.primary_join_frame
        ev["primary_join_frame_index"] = int(join_index)
        ev["frames_in_span"] = span_frames

        if attributor is None:
            rec["reason_codes"] = [CE_NO_ATTRIBUTION_EVIDENCE]
            return self._finish(rec, "F_NO_EVENT")

        intervals = attributor.intervals_overlapping(int(start), int(end))
        if not intervals:
            # Case D takes precedence when the only player evidence that exists is predicted:
            # the distinction between "nobody was there" and "only an unobserved box was there"
            # is exactly what UNAVAILABLE's reason code has to carry.
            if players is not None and self._only_predicted(players):
                rec["reason_codes"] = [CE_ONLY_PREDICTED_EVIDENCE]
                return self._finish(rec, "D_ONLY_PREDICTED_PLAYER")
            rec["reason_codes"] = [CE_NO_ATTRIBUTION_EVIDENCE]
            ev["frames_with_attribution"] = 0
            ev["distinct_players_in_span"] = 0
            return self._finish(rec, "F_NO_EVENT")

        covered = sorted({f for iv in intervals for f in range(max(int(start), iv.start_frame),
                                                               min(int(end), iv.end_frame) + 1)})
        distinct = sorted({iv.player_track_id for iv in intervals})
        ev["frames_with_attribution"] = len(covered)
        ev["distinct_players_in_span"] = len(distinct)
        at_join = [iv for iv in intervals if iv.covers(int(join_index))]
        ev["attribution_at_join_frame"] = bool(at_join)

        # ---- case E / B: more than one player has evidence over this event
        if len(distinct) > 1:
            players_at_join = sorted({iv.player_track_id for iv in at_join})
            if len(players_at_join) > 1:
                rec["status"] = AMBIGUOUS
                rec["reason_codes"] = [CE_COMPETITIVE_CANDIDATES]
                ev["runner_up_player_track_id"] = players_at_join[1]
                ev["evidence_level"] = L3_EVENT_TEMPORAL_OVERLAP
                return self._finish(rec, "E_COMPETITIVE_CANDIDATES")
            self.conflicting_spans += 1
            rec["status"] = (AMBIGUOUS if self.policy.on_conflicting_span
                             == ON_CONFLICT_AMBIGUOUS else REJECTED)
            rec["reason_codes"] = [CE_CONFLICTING_SPAN]
            ev["runner_up_player_track_id"] = (players_at_join[0] if players_at_join
                                               else distinct[1])
            ev["evidence_level"] = L3_EVENT_TEMPORAL_OVERLAP
            return self._finish(rec, "B_DIFFERENT_PLAYER_DURING")

        chosen_player = distinct[0]
        gap_filled = False
        if not at_join:
            if self.policy.require_attribution_at_primary_join_frame \
                    and not self.policy.allow_peak_gap_fill:
                rec["reason_codes"] = [CE_MISSING_AT_JOIN_FRAME]
                ev["evidence_level"] = L2_TEMPORAL_CONSISTENCY
                return self._finish(rec, "C_MISSING_AT_JOIN_FRAME")
            if not self.policy.allow_peak_gap_fill:
                rec["status"] = REJECTED
                rec["reason_codes"] = [CE_OUTSIDE_EVERY_INTERVAL]
                ev["evidence_level"] = L2_TEMPORAL_CONSISTENCY
                return self._finish(rec, "H_OUTSIDE_EVERY_INTERVAL")
            gap_filled = True
            at_join = intervals

        best = sorted(at_join, key=lambda iv: (-iv.consecutive_support, iv.player_track_id,
                                               iv.start_frame))[0]
        overlap = best.overlap(int(start), int(end))
        ev["interval_overlap_frames"] = int(overlap)
        ev["consecutive_support_at_join"] = int(best.consecutive_support)
        need = int(self.policy.min_interval_overlap_frames)
        if overlap < need:
            rec["status"] = REJECTED
            rec["reason_codes"] = [CE_INSUFFICIENT_OVERLAP]
            ev["evidence_level"] = L3_EVENT_TEMPORAL_OVERLAP
            return self._finish(rec, "I_INSUFFICIENT_OVERLAP")

        rec["status"] = ATTRIBUTED
        rec["player_track_id"] = int(chosen_player)
        rec["racket_detection_id"] = (None if best.racket_detection_id is None
                                      else int(best.racket_detection_id))
        rec["reason_codes"] = [CE_JOINED_FROM_SURROUNDING if gap_filled else CE_JOINED_AT_PEAK]
        ev["evidence_level"] = L3_EVENT_TEMPORAL_OVERLAP
        self.join_success += 1
        return self._finish(rec, "C_MISSING_AT_JOIN_FRAME" if gap_filled
                            else "A_SINGLE_PLAYER_THROUGHOUT")

    @staticmethod
    def _only_predicted(players: Sequence[dict]) -> bool:
        provs = {str(p.get("provenance")) for p in players if isinstance(p, dict)}
        return bool(provs) and provs <= {PROV_PREDICTED}

    def _finish(self, rec: dict, case: Optional[str]) -> dict:
        """Attach the standing evidence boundary and count. Every emitted record says, in its
        own reason codes, that it attributes a CANDIDATE and that no ground truth exists."""
        if CE_NOT_A_VERIFIED_HITTER not in rec["reason_codes"]:
            rec["reason_codes"].append(CE_NOT_A_VERIFIED_HITTER)
        self.status_counts[rec["status"]] += 1
        for r in rec["reason_codes"]:
            self.reason_counts[r] += 1
        if case:
            self.case_counts[case] += 1
            # PUBLISHED on the record, not only counted. The case table is the documented
            # answer to BRIEF S8 ("document every case"), and a table that only appears in
            # aggregate statistics cannot be checked against an individual decision - nor
            # can a test prove that every documented case is actually reachable.
            rec["case"] = case
            rec["evidence"]["evidence_level"] = rec["evidence"].get("evidence_level") \
                or L0_NO_EVIDENCE
        if rec["status"] != ATTRIBUTED and case not in (None, "F_NO_EVENT",
                                                        "G_EVENT_NOT_USABLE"):
            self.join_failure += 1
        return rec

    def stats(self) -> dict:
        decided = sum(self.status_counts[k] for k in ATTRIBUTION_STATUSES)
        usable = max(1, self.events_usable)
        return {
            **self.policy.to_dict(),
            # BRIEF S15. Accuracy is NOT_MEASURED and says so in the payload itself, so a
            # consumer reading stats() cannot mistake a mechanism rate for a correctness rate.
            # No attribution ground truth exists in this repository; temporal stability,
            # heuristic score and agreement-with-nearest-player are all mechanism behaviour.
            "attribution_accuracy": "NOT_MEASURED",
            "accuracy_note": ("no attribution ground truth exists in this repository, so "
                              "correctness is unmeasured. Every rate below describes "
                              "MECHANISM BEHAVIOUR, not correctness."),
            "frames_seen": int(self.frames_seen),
            "contact_events_seen": int(self.events_seen),
            "contact_events_usable": int(self.events_usable),
            "event_coverage": {"numerator": int(self.events_usable),
                               "denominator": int(self.events_seen),
                               "rate": (round(self.events_usable / self.events_seen, 4)
                                        if self.events_seen else None)},
            "status_counts": {k: int(self.status_counts[k]) for k in ATTRIBUTION_STATUSES},
            "status_rates": {
                k: {"numerator": int(self.status_counts[k]), "denominator": decided,
                    "rate": (round(self.status_counts[k] / decided, 4) if decided else None)}
                for k in ATTRIBUTION_STATUSES},
            "reason_counts": {k: int(v) for k, v in sorted(self.reason_counts.items())},
            "case_counts": {k: int(self.case_counts[k]) for k in sorted(CASE_TABLE)},
            "case_table": dict(CASE_TABLE),
            "temporal_join_success": {"numerator": int(self.join_success),
                                      "denominator": int(self.events_usable),
                                      "rate": (round(self.join_success / usable, 4)
                                               if self.events_usable else None)},
            "conflicting_attribution_rate": {"numerator": int(self.conflicting_spans),
                                             "denominator": int(self.events_usable),
                                             "rate": (round(self.conflicting_spans / usable, 4)
                                                      if self.events_usable else None)},
            "contact_event_attribution_accuracy": "NOT_MEASURED",
            "accuracy_note": "the upstream contact event is itself unvalidated "
                             "(contact_classification NOT_MEASURED), and no attribution ground "
                             "truth exists. Nothing here is evidence that an attributed player "
                             "hit anything.",
        }
