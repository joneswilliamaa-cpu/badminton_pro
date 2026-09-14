"""
MATCH_ANALYTICS - observable match-level structure, and a refusal to invent the rest.

THE ONE QUESTION THIS ANSWERS
    "Across this whole video, what did the pipeline actually observe - how many frames, how
    many player tracks, how continuous were they, how often did the court validate, and how
    many rally CANDIDATES did the layer below propose?"

THE QUESTION IT REFUSES
    "Who won?" Nothing here can answer that, and nothing here is one enablement away from
    answering it. A score needs points; a point needs a rally outcome; a rally outcome needs
    a validated rally, a validated contact and a validated attribution. Every one of those is
    DISABLED or NOT_PROMOTED in this repository. So `score_status`, `winner_status`,
    `tactical_status` and `performance_comparison_status` exist in the schema for exactly one
    reason: to say UNAVAILABLE out loud, with a cause, rather than by omission.

THE TOP OF THE STACK, AND THE MOST DANGEROUS PLACE TO BE
    Every layer below publishes its own uncertainty. This one aggregates across a whole
    video, and aggregation launders uncertainty: "17 rally candidates, mean duration 4.2 s"
    reads like a match summary even though every word of it is conditional on a layer whose
    boundary accuracy is NOT_MEASURED. The defence is structural - upstream status is carried
    into every aggregate rather than summarised away, and the word CANDIDATE never becomes
    the word RALLY.

WHAT IT ACTUALLY RECEIVES UNDER THE SHIPPED CONFIGURATION
    Measured directly: frames, timestamps, court validity, player tracks, shuttle presence,
    pose availability. All production-enabled.
    UNAVAILABLE: rally, movement, contact, attribution, shot. All disabled upstream.

    So a shipped-configuration run produces a record that is mostly UNAVAILABLE. That is the
    honest state and it is the point: the layer reports what the pipeline can see, and the
    emptiness of the rest is the finding, not a defect to be filled in by switching
    something on.

ANALYTICS IS DOWNSTREAM AND CANNOT VALIDATE ITS INPUTS
    This layer never uses its own aggregate to validate rally segmentation, contact events,
    attribution or shot classification, never selects a threshold, and never declares a
    quality score. A consumer that wanted to do any of those would be reasoning in a circle:
    the aggregate is a function of those layers, so it cannot be evidence about them.
    `match_observability` exists and is deliberately NOT called `match_quality` - high
    observability means the pipeline could see things, not that what it saw was right.

DOMAIN IS DECLARED, NEVER INFERRED
    Both `sport: badminton` AND `declared: true` are required. Court validity was measured as
    a domain discriminator and FAILED: the football control validated on 1% of frames and
    real 1080p broadcast badminton on 2%. Racket and shuttle detectors fire on football too.
    The filename is not evidence. There is no assume_badminton escape.

BOUNDED BY CONSTRUCTION
    Per-track and per-rally state is O(1) in video length; the maps themselves are capped and
    every eviction is COUNTED. Nothing retains a per-frame history.
"""
from __future__ import annotations

import collections
import dataclasses
import hashlib
import json
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

POLICY_VERSION = "match_analytics/1"
SCHEMA_VERSION = "match_analytics/1"

# ==================================================================== measurement status
# The six the brief requires, kept distinct. Collapsing any two of them is the failure this
# whole layer exists to avoid.
MEASURED = "MEASURED"
MISSING = "MISSING"
UNAVAILABLE = "UNAVAILABLE"
AMBIGUOUS = "AMBIGUOUS"
NOT_VALIDATED = "NOT_VALIDATED"
NOT_COMPARABLE = "NOT_COMPARABLE"
MEASUREMENT_STATUSES = (MEASURED, MISSING, UNAVAILABLE, AMBIGUOUS, NOT_VALIDATED,
                        NOT_COMPARABLE)

# ONLY MEASURED may carry a value. NOT_VALIDATED deliberately may not: a number whose
# correctness is unknown is still a number a consumer will quote, and the layers below
# already publish their own unvalidated counts with the full context attached.
VALUE_BEARING_STATUSES = (MEASURED,)

# ==================================================================== upstream propagation
# Deterministic status propagation, declared as DATA so the report cannot disagree with the
# code and so a test can assert the mapping rather than re-implement it.
RALLY_ANALYTICS_UNAVAILABLE = "RALLY_ANALYTICS_UNAVAILABLE"
RALLY_CANDIDATES_MEASURED = "RALLY_CANDIDATES_MEASURED"
RALLY_ANALYTICS_NOT_VALIDATED = "RALLY_ANALYTICS_NOT_VALIDATED"
CONTACT_UNAVAILABLE = "CONTACT_UNAVAILABLE"
PLAYER_CONTACT_UNAVAILABLE = "PLAYER_CONTACT_UNAVAILABLE"
SHOT_ANALYTICS_UNAVAILABLE = "SHOT_ANALYTICS_UNAVAILABLE"
MOVEMENT_ANALYTICS_UNAVAILABLE = "MOVEMENT_ANALYTICS_UNAVAILABLE"
MOVEMENT_MEASURED_NOT_VALIDATED = "MOVEMENT_MEASURED_NOT_VALIDATED"
COURT_MEASUREMENT_UNAVAILABLE = "COURT_MEASUREMENT_UNAVAILABLE"
COURT_MEASUREMENT_MEASURED = "COURT_MEASUREMENT_MEASURED"
UPSTREAM_STATUS_CODES = (
    RALLY_ANALYTICS_UNAVAILABLE, RALLY_CANDIDATES_MEASURED, RALLY_ANALYTICS_NOT_VALIDATED,
    CONTACT_UNAVAILABLE, PLAYER_CONTACT_UNAVAILABLE, SHOT_ANALYTICS_UNAVAILABLE,
    MOVEMENT_ANALYTICS_UNAVAILABLE, MOVEMENT_MEASURED_NOT_VALIDATED,
    COURT_MEASUREMENT_UNAVAILABLE, COURT_MEASUREMENT_MEASURED)

# ==================================================================== domain
DOMAIN_BADMINTON = "BADMINTON"
DOMAIN_NON_BADMINTON = "NON_BADMINTON"
DOMAIN_UNDECLARED = "DOMAIN_NOT_DECLARED"
DOMAIN_STATUSES = (DOMAIN_BADMINTON, DOMAIN_NON_BADMINTON, DOMAIN_UNDECLARED)
SUPPORTED_SPORTS = ("badminton",)
DECLARATION_PROVENANCE = "DECLARED_BY_CONFIGURATION_NOT_INFERRED_FROM_ANY_SIGNAL"

# ==================================================================== units
U_FRAMES = "frames"
U_SECONDS = "seconds"
U_COUNT = "count"
U_FRACTION = "fraction"
U_PIXELS = "pixels"
U_PX_PER_S = "pixels_per_second"
U_METERS = "meters"
U_M_PER_S = "meters_per_second"
U_FPS = "frames_per_second"
U_NONE = "none"
UNITS = (U_FRAMES, U_SECONDS, U_COUNT, U_FRACTION, U_PIXELS, U_PX_PER_S, U_METERS,
         U_M_PER_S, U_FPS, U_NONE)

# ==================================================================== reason codes
R_DISABLED = "MATCH_ANALYTICS_DISABLED"
R_COMPONENT_FAILED = "MATCH_ANALYTICS_COMPONENT_FAILED"
R_ACCURACY_NOT_MEASURED = "MATCH_ANALYTICS_ACCURACY_IS_NOT_MEASURED_AGAINST_ANY_GROUND_TRUTH"
R_NOT_A_MATCH_FACT = ("AGGREGATED_OBSERVATIONS_ARE_NOT_MATCH_FACTS_AND_NO_SCORE_WINNER_OR_"
                      "TACTIC_IS_CLAIMED")
R_DOMAIN_NOT_DECLARED = "BADMINTON_DOMAIN_WAS_NOT_DECLARED_SO_BADMINTON_METRICS_ARE_WITHHELD"
R_DOMAIN_NON_BADMINTON = "INPUT_IS_DECLARED_NON_BADMINTON_SO_BADMINTON_SEMANTICS_ARE_WITHHELD"
R_COURT_INVALID = "COURT_GEOMETRY_WAS_NOT_VALID_ON_ANY_OBSERVED_FRAME"
R_RALLY_LAYER_DISABLED = "RALLY_SEGMENTATION_IS_DISABLED_WHICH_IS_NOT_THE_SAME_AS_NO_RALLIES"
R_RALLY_NOT_VALIDATED = ("RALLY_BOUNDARY_ACCURACY_IS_NOT_MEASURED_SO_A_CANDIDATE_IS_NOT_A_"
                         "RALLY")
R_MOVEMENT_LAYER_DISABLED = ("PLAYER_PERFORMANCE_ANALYTICS_IS_DISABLED_WHICH_IS_NOT_THE_"
                             "SAME_AS_NO_MOVEMENT")
R_MOVEMENT_NOT_VALIDATED = "PLAYER_MOVEMENT_METRIC_CORRECTNESS_IS_NOT_MEASURED"
R_CONTACT_LAYER_DISABLED = "CONTACT_LAYER_DISABLED_WHICH_IS_NOT_THE_SAME_AS_NO_CONTACT"
R_CONTACT_NOT_PROMOTED = "VALIDATED_CONTACT_PROMOTION_IS_REFUSED_SO_NO_CONTACT_IS_CONFIRMED"
R_ATTRIBUTION_NOT_VALIDATED = ("CONTACT_ATTRIBUTION_IS_NOT_VALIDATED_SO_NO_PER_PLAYER_"
                               "CONTACT_COUNT_EXISTS")
R_SHOT_LAYER_DISABLED = ("SHOT_CLASSIFICATION_IS_DISABLED_AND_ITS_ONLY_ACTIVE_LABEL_IS_A_"
                         "CANDIDATE")
R_POSE_UNAVAILABLE = "POSE_LAYER_IS_NOT_ENABLED_WHICH_IS_NOT_THE_SAME_AS_NO_POSE"
R_NO_SCORE = "NO_VALIDATED_RALLY_OUTCOME_EXISTS_SO_NO_POINT_CAN_BE_AWARDED"
R_NO_WINNER = "A_WINNER_REQUIRES_A_SCORE_AND_NO_SCORE_EXISTS"
R_NO_TACTICS = "NO_VALIDATED_SHOT_OR_POSITION_SEMANTICS_EXIST_SO_NO_TACTICAL_CLAIM_IS_POSSIBLE"
R_CROSS_VIDEO = ("PLAYER_IDENTITY_IS_LOCAL_TO_ONE_VIDEO_SO_A_CROSS_VIDEO_COMPARISON_IS_NOT_"
                 "COMPARABLE")
R_FPS_UNAVAILABLE = "FRAME_RATE_UNAVAILABLE_OR_INVALID_SO_TIME_DERIVED_METRICS_ARE_WITHHELD"
R_NO_TIMESTAMPS = "NO_USABLE_TIMESTAMP_ON_THIS_FRAME"
R_TIMESTAMP_REGRESSION = "TIMESTAMP_WENT_BACKWARDS_AND_THE_FRAME_WAS_REFUSED"
R_OUT_OF_ORDER = "FRAME_ARRIVED_OUT_OF_ORDER_AND_WAS_REFUSED"
R_DUPLICATE_FRAME = "DUPLICATE_FRAME_INDEX_WAS_REFUSED"
R_DUPLICATE_TRACK = "DUPLICATE_LOCAL_TRACK_ID_WITHIN_ONE_FRAME_WAS_REFUSED"
R_DUPLICATE_RALLY = "A_RALLY_ID_REAPPEARED_AFTER_ITS_CANDIDATE_CLOSED"
R_OVERLAPPING_RALLY = "TWO_RALLY_CANDIDATES_OVERLAP_IN_TIME_WHICH_A_SINGLE_TIMELINE_CANNOT"
R_NON_FINITE = "A_NON_FINITE_INPUT_WAS_DISCARDED"
R_DEGENERATE_BOX = "A_DEGENERATE_OR_INVALID_BOUNDING_BOX_WAS_DISCARDED"
R_FOREIGN_VIDEO = "A_RECORD_FROM_ANOTHER_VIDEO_WAS_REFUSED"
R_SPARSE = "TOO_FEW_OBSERVATIONS_TO_COMPUTE_THIS_AGGREGATE"
R_TRACK_EVICTED = "THE_TRACK_MAP_REACHED_ITS_CAP_AND_THE_OLDEST_ENTRY_WAS_EVICTED"
R_RALLY_EVICTED = "THE_RALLY_MAP_REACHED_ITS_CAP_AND_THE_OLDEST_ENTRY_WAS_EVICTED"
R_MALFORMED_STATUS = "AN_UPSTREAM_STATUS_VALUE_WAS_NOT_RECOGNISED_AND_WAS_NOT_COERCED"
R_PROVENANCE_INCOMPLETE = "A_REQUIRED_PROVENANCE_FIELD_WAS_NOT_SUPPLIED"
R_STALE_TRACK = "A_TRACK_WAS_LAST_SEEN_LONG_BEFORE_THE_END_OF_THE_VIDEO"

REASON_CODES = (
    R_DISABLED, R_COMPONENT_FAILED, R_ACCURACY_NOT_MEASURED, R_NOT_A_MATCH_FACT,
    R_DOMAIN_NOT_DECLARED, R_DOMAIN_NON_BADMINTON, R_COURT_INVALID, R_RALLY_LAYER_DISABLED,
    R_RALLY_NOT_VALIDATED, R_MOVEMENT_LAYER_DISABLED, R_MOVEMENT_NOT_VALIDATED,
    R_CONTACT_LAYER_DISABLED, R_CONTACT_NOT_PROMOTED, R_ATTRIBUTION_NOT_VALIDATED,
    R_SHOT_LAYER_DISABLED, R_POSE_UNAVAILABLE, R_NO_SCORE, R_NO_WINNER, R_NO_TACTICS,
    R_CROSS_VIDEO, R_FPS_UNAVAILABLE, R_NO_TIMESTAMPS, R_TIMESTAMP_REGRESSION,
    R_OUT_OF_ORDER, R_DUPLICATE_FRAME, R_DUPLICATE_TRACK, R_DUPLICATE_RALLY,
    R_OVERLAPPING_RALLY, R_NON_FINITE, R_DEGENERATE_BOX, R_FOREIGN_VIDEO, R_SPARSE,
    R_TRACK_EVICTED, R_RALLY_EVICTED, R_MALFORMED_STATUS, R_PROVENANCE_INCOMPLETE,
    R_STALE_TRACK)

# ==================================================================== forbidden output
# Match facts this layer must never manufacture. A test scans this module's source with the
# tuple excised - the self-reference trap this project has now hit eleven times - and the
# schema scans every emitted record.
FORBIDDEN_RECORD_KEYS = (
    "rally_winner", "point_winner", "match_winner", "shot_winner", "winner", "score",
    "point_score", "games_won", "sets_won", "player_shot_count", "player_hit_count",
    "player_contact_count", "player_possession", "shot_distribution", "smash_count",
    "clear_count", "drop_count", "serve_count", "unforced_error", "unforced_errors",
    "forced_error", "tactical_effectiveness", "tactical_pattern", "dominance",
    "player_dominance", "fatigue", "endurance_ranking", "match_quality", "quality_score",
    "player_ranking", "cross_clip_comparison")

# Section names, in published order. Fixed here so two runs serialise the same bytes without
# anyone reaching for sort_keys.
SECTIONS = ("observation_summary", "rally_summary", "player_track_summary",
            "court_observation_summary", "player_movement_summary", "contact_summary",
            "attribution_summary", "shot_summary", "match_observability",
            "match_interpretation")

# Config keys this layer REFUSES TO HAVE. Lives here rather than in `config_validation`
# because two existing test modules scan that file for these very words; the vocabulary
# belongs with the contract it describes. Same reasoning as player_performance.py.
REFUSED_CONFIG_KEYS = ("assume_badminton", "infer_domain", "force", "override", "bypass",
                       "allow_unvalidated", "declare_winner", "score_match",
                       "cross_video_merge", "merge_videos", "promote")

# Actions that are not merely unsupported but REFUSED BY NAME, so a config asking for one
# fails with the reason rather than with a bare "not in the allowed list".
REFUSED_ACTIONS = ("emit", "promote", "score_match", "declare_winner")
SUPPORTED_ACTIONS = ("observe",)
SUPPORTED_MODES = ("experimental",)


class MatchAnalyticsError(ValueError):
    """A violation of the match analytics contract. Never caught to continue."""


class MatchScopeError(MatchAnalyticsError):
    """An attempt to pool two videos into one match."""


def _finite(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _r(v, n=4):
    return None if v is None else round(float(v), n)


# ==================================================================== one metric
def metric(value, unit: str, status: str, provenance, reason: Optional[str] = None,
           note: str = "") -> dict:
    """
    ONE METRIC: value, unit, measurement_status, provenance. All four, always.

    THE RULE THAT DOES THE WORK: only MEASURED may carry a value. Building a cell with a
    number under MISSING, UNAVAILABLE, AMBIGUOUS, NOT_VALIDATED or NOT_COMPARABLE raises -
    at construction, in the layer, not at review time.

    PROVENANCE IS MANDATORY, including on an absent metric. "Which component would have
    produced this, and what state is it in" is precisely the question a consumer asks about
    an UNAVAILABLE cell, and answering it by omission is how an absence becomes a shrug.
    """
    if status not in MEASUREMENT_STATUSES:
        raise MatchAnalyticsError(f"unknown measurement_status {status!r}")
    if unit not in UNITS:
        raise MatchAnalyticsError(f"unknown unit {unit!r}")
    if status not in VALUE_BEARING_STATUSES and value is not None:
        raise MatchAnalyticsError(
            f"a {status} metric may not carry the value {value!r}. Zero is a measurement, "
            f"null is not, and an unavailable metric holding a number is exactly how an "
            f"absence becomes a match statistic.")
    if status in VALUE_BEARING_STATUSES and value is None:
        raise MatchAnalyticsError(
            f"a {status} metric must carry a value; use MISSING or UNAVAILABLE rather than "
            f"a null under a measured status.")
    if status not in VALUE_BEARING_STATUSES and not reason:
        raise MatchAnalyticsError(
            f"a {status} metric must carry a reason - a metric that is absent with no "
            f"stated cause cannot be audited.")
    if not provenance:
        raise MatchAnalyticsError(
            "every metric must carry provenance, including an absent one: 'which component "
            "would have produced this and what state is it in' is the question an "
            "UNAVAILABLE cell exists to answer.")
    if value is not None:
        _assert_finite(value)
    cell = {"value": value, "unit": unit, "measurement_status": status,
            "provenance": provenance if isinstance(provenance, dict)
            else {"source": str(provenance)}}
    if reason:
        cell["reason"] = reason
    if note:
        cell["note"] = note
    return cell


def _assert_finite(value) -> None:
    if isinstance(value, bool) or isinstance(value, str):
        return
    if isinstance(value, (int, float)):
        if not math.isfinite(float(value)):
            raise MatchAnalyticsError(f"metric value {value!r} is not finite")
        return
    if isinstance(value, dict):
        for v in value.values():
            _assert_finite(v)
        return
    if isinstance(value, (list, tuple)):
        for v in value:
            _assert_finite(v)
        return
    raise MatchAnalyticsError(
        f"metric value of type {type(value).__name__} is not serialisable as a metric")


def prov(source: str, status: Optional[str] = None, **extra) -> dict:
    """A provenance block. `status` is the upstream component's own state, not ours."""
    out = {"source": source}
    if status is not None:
        out["upstream_status"] = status
    out.update(extra)
    return out


# ==================================================================== policy
@dataclasses.dataclass
class MatchAnalyticsPolicy:
    """
    Resolved configuration.

    NO HIDDEN DEFAULTS FOR ANYTHING THAT COULD AFFECT A PRODUCTION DECISION. Every such
    value ships null and gates its metric off. The only non-null values are structural
    bounds - map caps and retention limits - which shape how a measurement is stored and
    never what it means.
    """
    enabled: bool = False
    mode: str = "experimental"
    action: str = "observe"
    policy_version: str = POLICY_VERSION
    schema_version: str = SCHEMA_VERSION
    # ---- DOMAIN. Both required; neither inferred.
    domain_sport: Optional[str] = None
    domain_declared: bool = False
    # ---- NOT CALIBRATED. All null. Each gates a decision-capable metric off.
    minimum_observation_frames: Optional[int] = None
    minimum_rally_candidates: Optional[int] = None
    stale_track_seconds: Optional[float] = None
    # ---- DECLARED STRUCTURAL bounds.
    max_tracked_players: int = 512
    max_tracked_rallies: int = 1024
    max_retained_rally_durations: int = 1024

    # Values whose absence gates a metric rather than defaulting it.
    NULLABLE = ("domain_sport", "minimum_observation_frames", "minimum_rally_candidates",
                "stale_track_seconds")

    EVIDENCE_CLASS = {
        "domain_sport": "DECLARED_NOT_INFERRED",
        "domain_declared": "DECLARED_NOT_INFERRED",
        "minimum_observation_frames": "NOT_CALIBRATED",
        "minimum_rally_candidates": "NOT_CALIBRATED",
        "stale_track_seconds": "NOT_CALIBRATED",
        "max_tracked_players": "DECLARED_STRUCTURAL",
        "max_tracked_rallies": "DECLARED_STRUCTURAL",
        "max_retained_rally_durations": "DECLARED_STRUCTURAL",
    }

    @classmethod
    def from_dict(cls, cfg: Optional[dict]) -> "MatchAnalyticsPolicy":
        p = cls()
        for k, v in (cfg or {}).items():
            if not hasattr(p, k):
                raise MatchAnalyticsError(f"unknown match_analytics key {k!r}")
            setattr(p, k, v)
        return p

    def domain_status(self) -> str:
        """
        BOTH conditions, never either. A sport named without `declared: true` is a note in a
        config file, not a declaration, and `declared: true` with no sport declares nothing.
        """
        if not self.domain_declared:
            return DOMAIN_UNDECLARED
        if self.domain_sport is None:
            return DOMAIN_UNDECLARED
        if str(self.domain_sport).lower() in SUPPORTED_SPORTS:
            return DOMAIN_BADMINTON
        return DOMAIN_NON_BADMINTON

    def to_dict(self) -> dict:
        return {f.name: getattr(self, f.name) for f in dataclasses.fields(self)}


# ==================================================================== ids and digests
def analysis_id_for(video_id: str, first_frame: Optional[int], last_frame: Optional[int],
                    policy_version: str = POLICY_VERSION) -> str:
    """
    DETERMINISTIC analysis id, scoped to one video, one policy version and one frame range.

    It depends on no counter object, no memory address, no wall clock and no dict order, so
    two identical runs produce the same id and two different frame ranges never collide.
    """
    key = f"{video_id}|{policy_version}|{first_frame}|{last_frame}"
    return f"match_{hashlib.sha1(key.encode('utf-8')).hexdigest()[:16]}"


def config_digest(cfg: Optional[dict]) -> str:
    """SHA-1 of the resolved configuration. Sorted here on purpose: this is a CONTENT hash,
    not a serialisation the determinism check inspects."""
    blob = json.dumps(cfg or {}, sort_keys=True, default=str)
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()[:16]


# ==================================================================== distributions
def distribution(values: Sequence[float], unit: str, source: dict,
                 dropped: int = 0) -> dict:
    """
    An exact five-number summary over a BOUNDED sample.

    Exact rather than quantised, because the sample is already capped by
    `max_retained_rally_durations` - so there is no unbounded buffer to avoid, and
    quantising would lose precision for no benefit. When the cap truncated the sample the
    dropped count travels with the summary, so a distribution over a partial sample can
    never be mistaken for one over the whole video.
    """
    vals = sorted(float(v) for v in values if _finite(v))
    if not vals:
        return metric(None, unit, MISSING, source, reason=R_SPARSE)
    n = len(vals)

    def q(p):
        if n == 1:
            return vals[0]
        idx = min(n - 1, max(0, int(round(p * (n - 1)))))
        return vals[idx]

    out = {"count": n, "min": _r(vals[0]), "max": _r(vals[-1]),
           "mean": _r(sum(vals) / n), "p50": _r(q(0.5)), "p95": _r(q(0.95))}
    if dropped:
        out["samples_dropped"] = int(dropped)
        out["sample_is_truncated"] = True
    return metric(out, unit, MEASURED, source,
                  note=("summary over a capped sample; samples_dropped records what the cap "
                        "discarded" if dropped else "exact five-number summary"))


# ==================================================================== per-track state
class _TrackState:
    """One local track's structural evidence. O(1) in video length."""

    __slots__ = ("track_id", "frames", "first_frame", "last_frame", "first_ts", "last_ts",
                 "gaps", "max_gap", "fragments", "_prev_frame", "detected", "predicted",
                 "recovered", "pose_frames", "pose_with_keypoints")

    def __init__(self, track_id: int, frame_index: int, ts: float):
        self.track_id = int(track_id)
        self.frames = 0
        self.first_frame = frame_index
        self.last_frame = frame_index
        self.first_ts = ts
        self.last_ts = ts
        self.gaps = 0
        self.max_gap = 0
        self.fragments = 1
        self._prev_frame: Optional[int] = None
        self.detected = 0
        self.predicted = 0
        self.recovered = 0
        self.pose_frames = 0
        self.pose_with_keypoints = 0

    def observe(self, frame_index: int, ts: float, player: dict) -> None:
        self.frames += 1
        self.last_frame = frame_index
        self.last_ts = ts
        if self._prev_frame is not None and frame_index - self._prev_frame > 1:
            self.gaps += 1
            self.fragments += 1
            self.max_gap = max(self.max_gap, frame_index - self._prev_frame - 1)
        self._prev_frame = frame_index
        p = player.get("provenance")
        if p == "detected":
            self.detected += 1
        elif p == "predicted":
            self.predicted += 1
        elif p == "recovered":
            self.recovered += 1
        if "pose" in player:
            self.pose_frames += 1
            pose = player.get("pose")
            kps = pose.get("keypoints") if isinstance(pose, dict) else None
            if isinstance(kps, list) and kps:
                self.pose_with_keypoints += 1

    @property
    def span(self) -> int:
        return self.last_frame - self.first_frame + 1


# ==================================================================== per-rally state
class _RallyState:
    """One rally CANDIDATE's extent. Never called a rally."""

    __slots__ = ("rally_id", "first_frame", "last_frame", "first_ts", "last_ts", "frames",
                 "statuses", "closed")

    def __init__(self, rally_id: str, frame_index: int, ts: float):
        self.rally_id = rally_id
        self.first_frame = frame_index
        self.last_frame = frame_index
        self.first_ts = ts
        self.last_ts = ts
        self.frames = 0
        self.statuses: collections.Counter = collections.Counter()
        self.closed = False

    def observe(self, frame_index: int, ts: float, status: Optional[str]) -> None:
        self.frames += 1
        self.last_frame = frame_index
        self.last_ts = ts
        if status:
            self.statuses[status] += 1

    @property
    def duration(self) -> float:
        return max(0.0, self.last_ts - self.first_ts)


# ==================================================================== the layer
class MatchAnalytics:
    """
    One instance per video. Frame-synchronous, streaming, CPU-only, deterministic.

    `observe(record)` accumulates. `finalize()` produces ONE match analytics record.
    Both costs are benchmarked separately: a per-frame cost amortised over the video and a
    per-match cost paid once. Dividing one by the other count would misattribute both.

    STRICTLY READ-ONLY. It never writes to a frame record, never re-runs a detector, never
    changes a track, never alters a threshold and never enables anything.
    """

    def __init__(self, cfg: Optional[dict] = None, video_id: str = "",
                 fps: Optional[float] = None, resolved_config: Optional[dict] = None,
                 model_metadata: Optional[dict] = None,
                 video_path: Optional[str] = None):
        self.policy = MatchAnalyticsPolicy.from_dict(cfg)
        self.video_id = str(video_id)
        self.fps = float(fps) if _finite(fps) and fps and fps > 0 else None
        self._resolved_config = resolved_config
        self._model_metadata = model_metadata or {}
        self._video_path = video_path

        self.frames_seen = 0
        self.frames_accumulated = 0
        self.records_emitted = 0
        self.first_frame: Optional[int] = None
        self.last_frame: Optional[int] = None
        self.first_ts: Optional[float] = None
        self.last_ts: Optional[float] = None
        self._prev_frame: Optional[int] = None
        self._prev_ts: Optional[float] = None
        self.frame_gaps = 0
        self.max_frame_gap = 0
        self.timestamp_regressions = 0
        self.out_of_order = 0
        self.duplicate_frames = 0
        self.duplicate_tracks = 0
        self.degenerate_boxes = 0
        self.non_finite_inputs = 0
        self.missing_timestamps = 0
        self.failures = 0
        self.scope_violations = 0
        self.finalize_calls = 0

        # frame-level availability counters
        self.court_valid_frames = 0
        self.homography_frames = 0
        self.shuttle_frames = 0
        self.player_frames = 0
        self.pose_key_frames = 0
        self.pose_keypoint_frames = 0
        self.rally_node_frames = 0
        self.rally_open_frames = 0

        # bounded maps
        self.tracks: "collections.OrderedDict[int, _TrackState]" = collections.OrderedDict()
        self.rallies: "collections.OrderedDict[str, _RallyState]" = collections.OrderedDict()
        self.evicted_tracks = 0
        self.evicted_rallies = 0
        self.rally_durations: collections.deque = collections.deque(
            maxlen=max(1, int(self.policy.max_retained_rally_durations)))
        self.rally_durations_dropped = 0
        self.rally_gaps: collections.deque = collections.deque(
            maxlen=max(1, int(self.policy.max_retained_rally_durations)))
        self.rally_gaps_dropped = 0
        self._closed_rally_ids: set = set()
        self._last_rally_end_ts: Optional[float] = None
        self._last_rally_end_frame: Optional[int] = None
        self.duplicate_rally_ids = 0
        self.overlapping_rallies = 0
        self.rally_status_counts: collections.Counter = collections.Counter()
        self.malformed_statuses = 0

        # upstream enablement, told EXPLICITLY rather than sniffed. An absent key and a
        # disabled layer are the same shape but different facts.
        self.upstream_enabled: Dict[str, bool] = {}
        self.reason_counts: collections.Counter = collections.Counter()

    # ---------------------------------------------------------------- domain
    def domain_status(self) -> str:
        return self.policy.domain_status()

    def badminton_permitted(self) -> bool:
        return self.domain_status() == DOMAIN_BADMINTON

    def _domain_reason(self) -> str:
        return (R_DOMAIN_NON_BADMINTON if self.domain_status() == DOMAIN_NON_BADMINTON
                else R_DOMAIN_NOT_DECLARED)

    # ---------------------------------------------------------------- entry point
    def observe(self, rec: dict, upstream_enabled: Optional[Dict[str, bool]] = None) -> dict:
        """
        Accumulate one frame and publish the per-frame node. NEVER mutates the input.

        FAIL-CLOSED: any exception becomes a structured UNAVAILABLE node carrying
        MATCH_ANALYTICS_COMPONENT_FAILED. A `MatchScopeError` is the one exception and it
        propagates: pooling two videos into one match is a caller bug, and absorbing it
        would produce a match record describing footage from two sources.
        """
        try:
            out = self._observe(rec, upstream_enabled or {})
        except MatchScopeError:
            self.scope_violations += 1
            raise
        except Exception as exc:                                       # noqa: BLE001
            self.failures += 1
            out = self._frame_node([R_COMPONENT_FAILED], accumulated=False)
            out["diagnostics"]["analytics_error"] = type(exc).__name__
        self.records_emitted += 1
        for r in out["reason_codes"]:
            self.reason_counts[r] += 1
        return out

    def _observe(self, rec: dict, upstream: Dict[str, bool]) -> dict:
        self.frames_seen += 1
        if upstream:
            self.upstream_enabled.update({k: bool(v) for k, v in upstream.items()})
        if not self.policy.enabled:
            return self._frame_node([R_DISABLED], accumulated=False)
        if not isinstance(rec, dict):
            self.non_finite_inputs += 1
            return self._frame_node([R_NON_FINITE], accumulated=False)

        fi = rec.get("frame_index")
        ts = rec.get("timestamp_seconds")
        if not isinstance(fi, int) or isinstance(fi, bool) or fi < 0:
            self.non_finite_inputs += 1
            return self._frame_node([R_NON_FINITE], accumulated=False)
        if not _finite(ts) or ts < 0:
            self.missing_timestamps += 1
            return self._frame_node([R_NO_TIMESTAMPS], accumulated=False)
        fi, ts = int(fi), float(ts)

        vid = rec.get("video_id")
        if vid is not None and self.video_id and str(vid) != self.video_id:
            raise MatchScopeError(
                f"record belongs to video {vid!r} but this match analytics instance is "
                f"scoped to {self.video_id!r}. A match is ONE video: pooling two would "
                f"produce a summary of footage from two sources under one analysis id, and "
                f"player identity is local to a video so the tracks could not be reconciled "
                f"even in principle.")

        reasons: List[str] = []
        if self._prev_frame is not None:
            if fi == self._prev_frame:
                self.duplicate_frames += 1
                return self._frame_node([R_DUPLICATE_FRAME], accumulated=False)
            if fi < self._prev_frame:
                self.out_of_order += 1
                return self._frame_node([R_OUT_OF_ORDER], accumulated=False)
        if self._prev_ts is not None and ts < self._prev_ts:
            # A timestamp that goes backwards while the frame index goes forwards is a
            # broken timeline. Accepting it would let a duration come out negative.
            self.timestamp_regressions += 1
            return self._frame_node([R_TIMESTAMP_REGRESSION], accumulated=False)

        prev_accumulated = self._prev_frame
        if self._prev_frame is not None and fi - self._prev_frame > 1:
            self.frame_gaps += 1
            self.max_frame_gap = max(self.max_frame_gap, fi - self._prev_frame - 1)

        self.frames_accumulated += 1
        if self.first_frame is None:
            self.first_frame, self.first_ts = fi, ts
        self.last_frame, self.last_ts = fi, ts
        self._prev_frame, self._prev_ts = fi, ts

        court = rec.get("court") or {}
        court_valid = bool(court.get("valid"))
        if court_valid:
            self.court_valid_frames += 1
        if court.get("homography_image_to_court") is not None:
            self.homography_frames += 1
        shuttle = rec.get("shuttle")
        if isinstance(shuttle, dict) and shuttle.get("bbox") is not None:
            self.shuttle_frames += 1

        # ---- player tracks
        seen: set = set()
        any_player = False
        for player in (rec.get("players") or []):
            if not isinstance(player, dict):
                continue
            tid = player.get("local_track_id")
            if not isinstance(tid, int) or isinstance(tid, bool):
                self.non_finite_inputs += 1
                continue
            if tid in seen:
                self.duplicate_tracks += 1
                if R_DUPLICATE_TRACK not in reasons:
                    reasons.append(R_DUPLICATE_TRACK)
                continue
            seen.add(tid)
            if not self._box_usable(player):
                self.degenerate_boxes += 1
                if R_DEGENERATE_BOX not in reasons:
                    reasons.append(R_DEGENERATE_BOX)
                continue
            any_player = True
            self._track(tid, fi, ts).observe(fi, ts, player)
            if "pose" in player:
                self.pose_key_frames += 1
                pose = player.get("pose")
                kps = pose.get("keypoints") if isinstance(pose, dict) else None
                if isinstance(kps, list) and kps:
                    self.pose_keypoint_frames += 1
        if any_player:
            self.player_frames += 1

        # ---- rally evidence, consumed ONLY as evidence
        self._observe_rally(rec, fi, ts, reasons, prev_accumulated)

        if not court_valid:
            reasons.append(R_COURT_INVALID)
        if not self.badminton_permitted():
            reasons.append(self._domain_reason())
        return self._frame_node(reasons, accumulated=True)

    @staticmethod
    def _box_usable(player: dict) -> bool:
        b = player.get("bbox")
        if not isinstance(b, (list, tuple)) or len(b) != 4:
            return False
        if any(not _finite(v) for v in b):
            return False
        return b[2] > b[0] and b[3] > b[1]

    def _track(self, tid: int, fi: int, ts: float) -> _TrackState:
        st = self.tracks.get(tid)
        if st is not None:
            return st
        cap = max(1, int(self.policy.max_tracked_players))
        while len(self.tracks) >= cap:
            # BOUNDED, AND THE LOSS IS COUNTED. Silently capping would publish a track count
            # that claims to cover the video and does not.
            self.tracks.popitem(last=False)
            self.evicted_tracks += 1
        st = _TrackState(tid, fi, ts)
        self.tracks[tid] = st
        return st

    def _observe_rally(self, rec: dict, fi: int, ts: float, reasons: List[str],
                       prev_accumulated: Optional[int] = None) -> None:
        """
        Aggregate rally CANDIDATES, preserving their upstream status.

        The rally layer's own vocabulary is carried through untouched. Nothing here promotes
        RALLY_CANDIDATE to RALLY, and the count is published under a name that says
        candidate.
        """
        # NAMESPACE-AWARE. In experimental_full_stack mode the rally layer publishes to
        # `experimental_analytics` instead of `system`, so no production key is written.
        # It is the same record either way; looking in one place only would silently read
        # zero rallies from a run that produced plenty, which is exactly what happened the
        # first time the full stack ran.
        node = ((rec.get("system") or {}).get("rally")
                or (rec.get("experimental_analytics") or {}).get("rally"))
        if not isinstance(node, dict):
            return
        self.rally_node_frames += 1
        status = node.get("status")
        if status is not None and not isinstance(status, str):
            self.malformed_statuses += 1
            if R_MALFORMED_STATUS not in reasons:
                reasons.append(R_MALFORMED_STATUS)
            status = None
        if status:
            self.rally_status_counts[status] += 1
        rid = node.get("rally_id")
        if not rid or not isinstance(rid, str):
            # The rally layer published a record and named NO rally. That is it explicitly
            # reporting that no candidate is open, so anything still open here ends now.
            # Leaving it open was a real defect: a later frame carrying the same id
            # extended it across the silence and merged two separated intervals.
            self._close_open_rallies(fi, ts, reasons)
            return
        self.rally_open_frames += 1

        st = self.rallies.get(rid)
        if st is not None and not st.closed and prev_accumulated is not None                 and st.last_frame != prev_accumulated:
            # THE SAME ID, AFTER A BREAK IN ITS OWN OBSERVATION. The rally layer reports an
            # open candidate on every frame it is open, so a gap in that reporting means the
            # candidate ended and the id came back. Appending here is exactly the merge this
            # audit exists to prevent: a fixture with two 20-frame intervals separated by 40
            # silent frames produced a single 2.63 s candidate instead of two of 0.63 s.
            st.closed = True
            self._retire(st)
            self.duplicate_rally_ids += 1
            if R_DUPLICATE_RALLY not in reasons:
                reasons.append(R_DUPLICATE_RALLY)
            return
        if st is not None and st.closed:
            # THE ID CAME BACK AFTER ITS CANDIDATE CLOSED. Found by test: closing a
            # candidate marked it closed but left it in the map, so a later frame carrying
            # the same id was silently appended to it - re-opening a closed candidate and
            # merging two separated intervals into one. The rally layer guarantees ids are
            # never reused, so this is upstream contract violation, counted rather than
            # absorbed.
            self.duplicate_rally_ids += 1
            if R_DUPLICATE_RALLY not in reasons:
                reasons.append(R_DUPLICATE_RALLY)
            return
        if st is None:
            if rid in self._closed_rally_ids:
                # A closed candidate's id came back. The rally layer guarantees this cannot
                # happen; recording it here means a future upstream change that broke the
                # guarantee would be visible rather than silently merging two candidates.
                self.duplicate_rally_ids += 1
                if R_DUPLICATE_RALLY not in reasons:
                    reasons.append(R_DUPLICATE_RALLY)
                return
            # close whatever was open: one timeline, one rally at a time
            self._close_open_rallies(fi, ts, reasons)
            cap = max(1, int(self.policy.max_tracked_rallies))
            while len(self.rallies) >= cap:
                _k, victim = self.rallies.popitem(last=False)
                self.evicted_rallies += 1
                self._retire(victim)
            st = _RallyState(rid, fi, ts)
            self.rallies[rid] = st
            if self._last_rally_end_ts is not None:
                gap = ts - self._last_rally_end_ts
                if gap >= 0:
                    if len(self.rally_gaps) == self.rally_gaps.maxlen:
                        self.rally_gaps_dropped += 1
                    self.rally_gaps.append(gap)
                else:
                    self.overlapping_rallies += 1
                    if R_OVERLAPPING_RALLY not in reasons:
                        reasons.append(R_OVERLAPPING_RALLY)
        st.observe(fi, ts, status)

    def _close_open_rallies(self, fi: int, ts: float, reasons: List[str]) -> None:
        for rid, st in list(self.rallies.items()):
            if st.closed:
                continue
            st.closed = True
            self._retire(st)

    def _retire(self, st: _RallyState) -> None:
        if len(self.rally_durations) == self.rally_durations.maxlen:
            self.rally_durations_dropped += 1
        self.rally_durations.append(st.duration)
        self._closed_rally_ids.add(st.rally_id)
        if self._last_rally_end_ts is None or st.last_ts > self._last_rally_end_ts:
            self._last_rally_end_ts = st.last_ts
            self._last_rally_end_frame = st.last_frame

    # ---------------------------------------------------------------- frame node
    def _frame_node(self, reasons: Sequence[str], accumulated: bool) -> dict:
        codes = sorted(set(list(reasons) + [R_ACCURACY_NOT_MEASURED, R_NOT_A_MATCH_FACT]))
        for c in codes:
            if c not in REASON_CODES:
                raise MatchAnalyticsError(f"unknown reason code {c!r}")
        return {
            "schema_version": SCHEMA_VERSION,
            "policy_version": self.policy.policy_version,
            "status": ("OBSERVING" if self.policy.enabled
                       and R_COMPONENT_FAILED not in codes else "UNAVAILABLE"),
            "validation_status": NOT_VALIDATED,
            "domain_status": self.domain_status(),
            "frame_accumulated": bool(accumulated),
            "reason_codes": codes,
            "diagnostics": {
                "frames_seen": self.frames_seen,
                "frames_accumulated": self.frames_accumulated,
                "tracked_players": len(self.tracks),
                "tracked_rally_candidates": len(self.rallies),
                # The MATCH record is produced by `finalize`, once. Saying so here stops a
                # consumer reading a per-frame node as the match summary.
                "match_record_published_here": False,
            },
        }

    # ---------------------------------------------------------------- finalize
    def finalize(self, player_performance_records: Optional[Sequence[dict]] = None,
                 upstream_enabled: Optional[Dict[str, bool]] = None) -> dict:
        """
        ONE match analytics record. Reading state, writing none: calling it twice returns
        byte-identical output.

        `player_performance_records` are the PLAYER_PERFORMANCE_ANALYTICS aggregates for
        THIS video, or None when that layer is disabled. They are not recomputed here - a
        second movement implementation would be a second thing to drift.
        """
        self.finalize_calls += 1
        if upstream_enabled:
            self.upstream_enabled.update({k: bool(v) for k, v in upstream_enabled.items()})
        # close anything still open so its duration reaches the distribution
        for st in self.rallies.values():
            if not st.closed:
                st.closed = True
                self._retire(st)

        ppa = [r for r in (player_performance_records or []) if isinstance(r, dict)]
        self._assert_ppa_scope(ppa)

        sections = {
            "observation_summary": self._observation_summary(),
            "rally_summary": self._rally_summary(),
            "player_track_summary": self._player_track_summary(),
            "court_observation_summary": self._court_summary(),
            "player_movement_summary": self._movement_summary(ppa),
            "contact_summary": self._contact_summary(),
            "attribution_summary": self._attribution_summary(),
            "shot_summary": self._shot_summary(),
            "match_observability": self._observability(),
            "match_interpretation": self._interpretation(),
        }
        rec = {
            "schema_version": SCHEMA_VERSION,
            "policy_version": self.policy.policy_version,
            "video_id": self.video_id,
            "analysis_id": analysis_id_for(self.video_id, self.first_frame,
                                           self.last_frame, self.policy.policy_version),
            "domain_status": self.domain_status(),
            "domain": {
                "sport": self.policy.domain_sport,
                "declared": bool(self.policy.domain_declared),
                "declaration_provenance": DECLARATION_PROVENANCE,
                "badminton_semantics_permitted": self.badminton_permitted(),
                "why_not_inferred":
                    "court validity was measured as a domain discriminator and failed - the "
                    "football control validated on 1% of frames and real 1080p broadcast "
                    "badminton on 2%. Racket and shuttle detectors fire on football too, "
                    "and a filename is not evidence.",
            },
            "MATCH_ANALYTICS_ACCURACY": "NOT_MEASURED",
            "accuracy_note":
                "no independently annotated match-level ground truth exists in this "
                "repository. No precision or recall is computed for score, winner, rally "
                "boundaries, player identity or tactics, because there is nothing to "
                "compute them against. A mechanism rate is not an accuracy metric.",
            **sections,
            "upstream_status_propagation": self._propagation(),
            "measurement_status_summary": _summarise(sections),
            "provenance": self._provenance(),
            "reason_codes": self._record_reasons(),
            "validation_status": NOT_VALIDATED,
            # DELIBERATELY NULL. A wall-clock stamp makes two identical runs differ.
            "generated_at": None,
        }
        _assert_record_invariants(rec)
        return rec

    def _assert_ppa_scope(self, ppa: Sequence[dict]) -> None:
        """A player record from another video must never be aggregated into this match."""
        for r in ppa:
            clip = (r.get("identity") or {}).get("source_clip")
            if clip is not None and self.video_id and str(clip) != self.video_id:
                raise MatchScopeError(
                    f"player performance record for clip {clip!r} was passed to a match "
                    f"analytics instance scoped to {self.video_id!r}. Player identity is "
                    f"local to one video, so aggregating it here would invent a person.")

    # ---------------------------------------------------------------- sections
    def _observation_summary(self) -> dict:
        src = prov("unified_pipeline", status="ENABLED")
        duration = None
        if self.first_ts is not None and self.last_ts is not None:
            duration = max(0.0, self.last_ts - self.first_ts)
        return {
            "frames_observed": metric(self.frames_accumulated, U_FRAMES, MEASURED, src),
            "frames_offered": metric(self.frames_seen, U_FRAMES, MEASURED, src,
                                     note="frames handed to this layer, including any it "
                                          "refused; the difference from frames_observed is "
                                          "the refusal count"),
            "duration_seconds": (metric(_r(duration), U_SECONDS, MEASURED, src)
                                 if duration is not None
                                 else metric(None, U_SECONDS, MISSING, src,
                                             reason=R_NO_TIMESTAMPS)),
            "source_frame_rate": (metric(_r(self.fps), U_FPS, MEASURED, src)
                                  if self.fps else metric(None, U_FPS, UNAVAILABLE, src,
                                                          reason=R_FPS_UNAVAILABLE)),
            "fps_status": metric("MEASURED" if self.fps else "UNAVAILABLE", U_NONE,
                                 MEASURED, src),
            "frame_gaps": metric(self.frame_gaps, U_COUNT, MEASURED, src),
            "maximum_frame_gap": metric(self.max_frame_gap, U_FRAMES, MEASURED, src),
            "timestamp_status": metric(
                "MONOTONIC" if self.timestamp_regressions == 0 else "REGRESSION_OBSERVED",
                U_NONE, MEASURED, src),
            "timestamp_regressions": metric(self.timestamp_regressions, U_COUNT, MEASURED,
                                            src),
            "frames_refused": metric(
                {"duplicate": self.duplicate_frames, "out_of_order": self.out_of_order,
                 "timestamp_regression": self.timestamp_regressions,
                 "non_finite": self.non_finite_inputs,
                 "missing_timestamp": self.missing_timestamps},
                U_COUNT, MEASURED, src),
        }

    def _rally_summary(self) -> dict:
        """
        Rally CANDIDATES, never rallies.

        When the rally layer is disabled every cell is UNAVAILABLE - not zero. "The layer did
        not run" and "there were no rallies" are different facts and only one of them is
        true.
        """
        enabled = self.upstream_enabled.get("rally_segmentation")
        src = prov("rally_segmentation",
                   status=("ENABLED" if enabled else "DISABLED") if enabled is not None
                   else "UNKNOWN")
        if not self.rally_node_frames:
            r = R_RALLY_LAYER_DISABLED
            return {
                "rally_candidate_count": metric(None, U_COUNT, UNAVAILABLE, src, reason=r),
                "rally_duration_distribution": metric(None, U_SECONDS, UNAVAILABLE, src,
                                                      reason=r),
                "rally_gap_distribution": metric(None, U_SECONDS, UNAVAILABLE, src,
                                                 reason=r),
                "rally_observation_coverage": metric(None, U_FRACTION, UNAVAILABLE, src,
                                                     reason=r),
                "rally_status_distribution": metric(None, U_COUNT, UNAVAILABLE, src,
                                                    reason=r),
                "rally_validation_status": metric(RALLY_ANALYTICS_UNAVAILABLE, U_NONE,
                                                  MEASURED, src),
            }
        n = len(self._closed_rally_ids)
        return {
            "rally_candidate_count": metric(
                n, U_COUNT, MEASURED, src,
                note="CANDIDATES. Rally boundary accuracy is NOT_MEASURED; a temporally "
                     "coherent segment is not a rally, and this count is not a rally count."),
            "rally_duration_distribution": distribution(
                list(self.rally_durations), U_SECONDS, src, self.rally_durations_dropped),
            "rally_gap_distribution": distribution(
                list(self.rally_gaps), U_SECONDS, src, self.rally_gaps_dropped),
            "rally_observation_coverage": metric(
                _r(self.rally_open_frames / max(self.frames_accumulated, 1)), U_FRACTION,
                MEASURED, src,
                note="fraction of observed frames on which a rally candidate was open"),
            "rally_status_distribution": metric(
                dict(sorted(self.rally_status_counts.items())), U_COUNT, MEASURED, src,
                note="the rally layer's OWN published statuses, carried through unchanged"),
            "rally_validation_status": metric(RALLY_ANALYTICS_NOT_VALIDATED, U_NONE,
                                              MEASURED, src),
            "rally_candidates_evicted": metric(self.evicted_rallies, U_COUNT, MEASURED, src),
            "duplicate_rally_ids": metric(self.duplicate_rally_ids, U_COUNT, MEASURED, src),
            "overlapping_rally_candidates": metric(self.overlapping_rallies, U_COUNT,
                                                   MEASURED, src),
        }

    def _player_track_summary(self) -> dict:
        src = prov("player_tracking", status="ENABLED")
        tracks = list(self.tracks.values())
        observed = [t for t in tracks if t.frames > 0]
        fragmented = [t for t in observed if t.fragments > 1]
        gaps = [t.max_gap for t in observed]
        return {
            "player_track_count": metric(len(tracks), U_COUNT, MEASURED, src),
            "observed_track_count": metric(len(observed), U_COUNT, MEASURED, src),
            "fragmented_track_count": metric(len(fragmented), U_COUNT, MEASURED, src),
            "track_gap_statistics": (
                distribution(gaps, U_FRAMES, src) if gaps
                else metric(None, U_FRAMES, MISSING, src, reason=R_SPARSE)),
            "track_visibility_distribution": (
                distribution([t.frames / max(t.span, 1) for t in observed], U_FRACTION, src)
                if observed else metric(None, U_FRACTION, MISSING, src, reason=R_SPARSE)),
            "track_frame_coverage": (
                distribution([t.frames for t in observed], U_FRAMES, src)
                if observed else metric(None, U_FRAMES, MISSING, src, reason=R_SPARSE)),
            "identity_status": metric(
                "LOCAL_TRACK_ONLY", U_NONE, MEASURED, src,
                note="track ids are local to this video and do not persist across camera "
                     "cuts. Fragmented tracks are COUNTED, never summed into one player."),
            "global_player_identity": metric(
                None, U_COUNT, UNAVAILABLE, prov("cross_shot_identity", status="DISABLED"),
                reason=R_CROSS_VIDEO),
            "tracks_evicted": metric(self.evicted_tracks, U_COUNT, MEASURED, src),
            "duplicate_track_ids_refused": metric(self.duplicate_tracks, U_COUNT, MEASURED,
                                                  src),
        }

    def _court_summary(self) -> dict:
        src = prov("court_geometry", status="ENABLED")
        n = max(self.frames_accumulated, 1)
        badminton = self.badminton_permitted()
        return {
            "valid_court_frame_fraction": metric(
                _r(self.court_valid_frames / n), U_FRACTION, MEASURED, src),
            "valid_court_frames": metric(self.court_valid_frames, U_FRAMES, MEASURED, src),
            "valid_homography_fraction": metric(
                _r(self.homography_frames / n), U_FRACTION, MEASURED, src,
                note="measured separately from court validity on purpose: the schema "
                     "guarantees a homography exactly when the court validated, so a "
                     "divergence between these two rows would be a defect worth seeing"),
            "court_measurement_status": metric(
                COURT_MEASUREMENT_MEASURED if (badminton and self.court_valid_frames)
                else COURT_MEASUREMENT_UNAVAILABLE, U_NONE, MEASURED, src,
                note="court MEASUREMENT requires both a validated homography and a declared "
                     "badminton domain. Court VALIDITY above is reported either way."),
            "court_metrics_permitted": metric(
                bool(badminton and self.court_valid_frames), U_NONE, MEASURED, src),
        }

    def _movement_summary(self, ppa: Sequence[dict]) -> dict:
        """
        Movement, consumed from PLAYER_PERFORMANCE_ANALYTICS and never recomputed.

        Court-space rows require BOTH a validated court AND a declared badminton domain, and
        they stay separate from the pixel rows: a pixel distance is never substituted for a
        court distance, in either direction.
        """
        enabled = self.upstream_enabled.get("player_performance_analytics")
        src = prov("player_performance_analytics",
                   status=("ENABLED" if enabled else "DISABLED") if enabled is not None
                   else "UNKNOWN",
                   metric_correctness="NOT_MEASURED")
        if not ppa:
            r = R_MOVEMENT_LAYER_DISABLED
            return {
                "measured_player_count": metric(None, U_COUNT, UNAVAILABLE, src, reason=r),
                "pixel_distance_summary": metric(None, U_PIXELS, UNAVAILABLE, src, reason=r),
                "pixel_speed_summary": metric(None, U_PX_PER_S, UNAVAILABLE, src, reason=r),
                "court_distance_summary": metric(None, U_METERS, UNAVAILABLE, src, reason=r),
                "court_speed_summary": metric(None, U_M_PER_S, UNAVAILABLE, src, reason=r),
                "movement_quality_status": metric(MOVEMENT_ANALYTICS_UNAVAILABLE, U_NONE,
                                                  MEASURED, src),
            }

        def vals(group, name):
            out = []
            for r in ppa:
                cell = (r.get(group) or {}).get(name) or {}
                if cell.get("status") == "MEASURED" and _finite(cell.get("value")):
                    out.append(float(cell["value"]))
            return out

        px_d = vals("movement", "cumulative_pixel_distance")
        px_s = vals("movement", "mean_pixel_speed")
        ct_d = vals("movement", "cumulative_court_distance_m")
        ct_s = vals("movement", "mean_court_speed_mps")
        court_ok = self.badminton_permitted() and bool(self.court_valid_frames)
        court_reason = (None if court_ok else
                        (self._domain_reason() if not self.badminton_permitted()
                         else R_COURT_INVALID))
        return {
            "measured_player_count": metric(len(ppa), U_COUNT, MEASURED, src),
            "pixel_distance_summary": distribution(px_d, U_PIXELS, src),
            "pixel_speed_summary": distribution(px_s, U_PX_PER_S, src),
            "court_distance_summary": (
                distribution(ct_d, U_METERS, src) if court_ok
                else metric(None, U_METERS, UNAVAILABLE, src, reason=court_reason)),
            "court_speed_summary": (
                distribution(ct_s, U_M_PER_S, src) if court_ok
                else metric(None, U_M_PER_S, UNAVAILABLE, src, reason=court_reason)),
            "movement_quality_status": metric(
                MOVEMENT_MEASURED_NOT_VALIDATED, U_NONE, MEASURED, src,
                note="the movement numbers are MEASURED; their CORRECTNESS is not. No "
                     "annotated distance or speed exists in this repository."),
            "pixel_and_court_are_separate": metric(
                True, U_NONE, MEASURED, src,
                note="a pixel distance is never substituted for a court distance in either "
                     "direction. They are different units answering different questions."),
        }

    def _contact_summary(self) -> dict:
        enabled = self.upstream_enabled.get("contact_event_segmentation")
        src = prov("contact_event_segmentation",
                   status=("ENABLED" if enabled else "DISABLED") if enabled is not None
                   else "UNKNOWN", promotion="REFUSED")
        return {
            "status": metric(CONTACT_UNAVAILABLE, U_NONE, MEASURED, src),
            "observed_contact_candidates": metric(None, U_COUNT, UNAVAILABLE, src,
                                                  reason=R_CONTACT_LAYER_DISABLED),
            "validated_contact_count": metric(None, U_COUNT, UNAVAILABLE, src,
                                              reason=R_CONTACT_NOT_PROMOTED),
            "reason": metric(R_CONTACT_LAYER_DISABLED, U_NONE, MEASURED, src),
        }

    def _attribution_summary(self) -> dict:
        enabled = self.upstream_enabled.get("contact_event_attribution")
        src = prov("contact_event_attribution",
                   status=("ENABLED" if enabled else "DISABLED") if enabled is not None
                   else "UNKNOWN")
        r = R_ATTRIBUTION_NOT_VALIDATED
        return {
            "status": metric(PLAYER_CONTACT_UNAVAILABLE, U_NONE, MEASURED, src),
            "attributed_events": metric(None, U_COUNT, UNAVAILABLE, src, reason=r),
            "ambiguous_events": metric(None, U_COUNT, UNAVAILABLE, src, reason=r),
            "unavailable_events": metric(None, U_COUNT, UNAVAILABLE, src, reason=r),
            "attribution_validation_status": metric(NOT_VALIDATED, U_NONE, MEASURED, src,
                                                    note="attribution accuracy is "
                                                         "structurally NOT_MEASURED"),
        }

    def _shot_summary(self) -> dict:
        enabled = self.upstream_enabled.get("shot_classification")
        src = prov("shot_classification",
                   status=("ENABLED" if enabled else "DISABLED") if enabled is not None
                   else "UNKNOWN", active_labels="SHOT_CANDIDATE")
        r = R_SHOT_LAYER_DISABLED
        return {
            "status": metric(SHOT_ANALYTICS_UNAVAILABLE, U_NONE, MEASURED, src),
            "measured_feature_events": metric(None, U_COUNT, UNAVAILABLE, src, reason=r),
            "validated_shot_events": metric(None, U_COUNT, UNAVAILABLE, src, reason=r),
            "classification_status": metric(
                SHOT_ANALYTICS_UNAVAILABLE, U_NONE, MEASURED, src,
                note="the shot classifier's only active label is SHOT_CANDIDATE. No smash, "
                     "clear or drop label exists to count."),
        }

    def _observability(self) -> dict:
        """
        MEASUREMENT ONLY. This is NOT match quality.

        High observability means the pipeline could see things. It says nothing about
        whether what it saw was right, and no score is derived from these fractions - a
        weighted combination would be exactly the invented quality metric the brief forbids.
        """
        src = prov("unified_pipeline", status="ENABLED")
        n = max(self.frames_accumulated, 1)
        rally_cov = (metric(_r(self.rally_open_frames / n), U_FRACTION, MEASURED,
                            prov("rally_segmentation", status="ENABLED"))
                     if self.rally_node_frames
                     else metric(None, U_FRACTION, UNAVAILABLE,
                                 prov("rally_segmentation", status="DISABLED"),
                                 reason=R_RALLY_LAYER_DISABLED))
        pose = (metric(_r(self.pose_keypoint_frames / max(self.pose_key_frames, 1)),
                       U_FRACTION, MEASURED, prov("pose_estimation", status="ENABLED"))
                if self.pose_key_frames
                else metric(None, U_FRACTION, UNAVAILABLE,
                            prov("pose_estimation", status="DISABLED"),
                            reason=R_POSE_UNAVAILABLE))
        return {
            "player_visibility_fraction": metric(_r(self.player_frames / n), U_FRACTION,
                                                 MEASURED, src),
            "shuttle_detection_fraction": metric(
                _r(self.shuttle_frames / n), U_FRACTION, MEASURED,
                prov("shuttle_detection", status="ENABLED", threshold=0.55)),
            "court_valid_fraction": metric(_r(self.court_valid_frames / n), U_FRACTION,
                                           MEASURED, prov("court_geometry",
                                                          status="ENABLED")),
            "pose_availability_fraction": pose,
            "rally_candidate_coverage": rally_cov,
            "not_a_quality_score": metric(
                "OBSERVABILITY_IS_NOT_QUALITY", U_NONE, MEASURED, src,
                note="these fractions describe how much the pipeline could SEE. They are "
                     "not combined into a score, because no quality metric has been "
                     "defined, calibrated or validated, and a weighted sum of availability "
                     "fractions would be an invented one."),
        }

    def _interpretation(self) -> dict:
        """Every match-level interpretation, present only to say UNAVAILABLE with a cause."""
        return {
            "score_status": metric(None, U_NONE, UNAVAILABLE,
                                   prov("validated_rally_outcome", status="DOES_NOT_EXIST"),
                                   reason=R_NO_SCORE),
            "winner_status": metric(None, U_NONE, UNAVAILABLE,
                                    prov("validated_rally_outcome", status="DOES_NOT_EXIST"),
                                    reason=R_NO_WINNER),
            "tactical_status": metric(None, U_NONE, UNAVAILABLE,
                                      prov("shot_classification", status="DISABLED"),
                                      reason=R_NO_TACTICS),
            "performance_comparison_status": metric(
                None, U_NONE, NOT_COMPARABLE,
                prov("cross_shot_identity", status="DISABLED"), reason=R_CROSS_VIDEO,
                note="within one video the player performance layer compares tracks and "
                     "refuses to rank them. Across videos there is no identity to compare."),
            "interpretation_note": metric(
                "NO_MATCH_FACT_IS_DERIVABLE_FROM_THE_CURRENT_EVIDENCE", U_NONE, MEASURED,
                prov("match_analytics", status="ENABLED"),
                note="a score needs points; a point needs a rally outcome; a rally outcome "
                     "needs a validated rally, contact and attribution. All are DISABLED or "
                     "NOT_PROMOTED, so the chain is broken at every link, not just one."),
        }

    # ---------------------------------------------------------------- propagation
    def _propagation(self) -> dict:
        """The status each upstream dependency propagates into this record, as data."""
        return {
            "rally_segmentation": (RALLY_CANDIDATES_MEASURED if self.rally_node_frames
                                   else RALLY_ANALYTICS_UNAVAILABLE),
            "rally_validation": (RALLY_ANALYTICS_NOT_VALIDATED if self.rally_node_frames
                                 else RALLY_ANALYTICS_UNAVAILABLE),
            "contact_event_segmentation": CONTACT_UNAVAILABLE,
            "contact_event_attribution": PLAYER_CONTACT_UNAVAILABLE,
            "shot_classification": SHOT_ANALYTICS_UNAVAILABLE,
            "player_performance_analytics": (
                MOVEMENT_MEASURED_NOT_VALIDATED
                if self.upstream_enabled.get("player_performance_analytics")
                else MOVEMENT_ANALYTICS_UNAVAILABLE),
            "court_geometry": (COURT_MEASUREMENT_MEASURED
                               if self.badminton_permitted() and self.court_valid_frames
                               else COURT_MEASUREMENT_UNAVAILABLE),
        }

    def _record_reasons(self) -> List[str]:
        codes = [R_ACCURACY_NOT_MEASURED, R_NOT_A_MATCH_FACT, R_CONTACT_LAYER_DISABLED,
                 R_CONTACT_NOT_PROMOTED, R_ATTRIBUTION_NOT_VALIDATED, R_SHOT_LAYER_DISABLED,
                 R_NO_SCORE, R_NO_WINNER, R_NO_TACTICS]
        if not self.rally_node_frames:
            codes.append(R_RALLY_LAYER_DISABLED)
        else:
            codes.append(R_RALLY_NOT_VALIDATED)
        if not self.upstream_enabled.get("player_performance_analytics"):
            codes.append(R_MOVEMENT_LAYER_DISABLED)
        else:
            codes.append(R_MOVEMENT_NOT_VALIDATED)
        if not self.badminton_permitted():
            codes.append(self._domain_reason())
        if not self.court_valid_frames:
            codes.append(R_COURT_INVALID)
        if self.fps is None:
            codes.append(R_FPS_UNAVAILABLE)
        if self.evicted_tracks:
            codes.append(R_TRACK_EVICTED)
        if self.evicted_rallies:
            codes.append(R_RALLY_EVICTED)
        if self.duplicate_rally_ids:
            codes.append(R_DUPLICATE_RALLY)
        if self.overlapping_rallies:
            codes.append(R_OVERLAPPING_RALLY)
        if self.malformed_statuses:
            codes.append(R_MALFORMED_STATUS)
        if self.timestamp_regressions:
            codes.append(R_TIMESTAMP_REGRESSION)
        out = sorted(set(codes))
        for c in out:
            if c not in REASON_CODES:
                raise MatchAnalyticsError(f"unknown reason code {c!r}")
        return out

    # ---------------------------------------------------------------- provenance
    def _provenance(self) -> dict:
        components = {
            "court_geometry": "ENABLED",
            "player_tracking": "ENABLED",
            "pose_estimation": "ENABLED" if self.pose_key_frames else "NOT_OBSERVED",
            "racket_detection": "ENABLED",
            "shuttle_detection": "ENABLED",
        }
        for name in ("rally_segmentation", "player_performance_analytics",
                     "contact_event_segmentation", "contact_event_attribution",
                     "shot_feature_extraction", "shot_classification"):
            en = self.upstream_enabled.get(name)
            components[name] = ("ENABLED" if en else "DISABLED") if en is not None \
                else "UNKNOWN"
        statuses = {
            "rally_segmentation": "READY_FOR_MEASUREMENT_BOUNDARY_ACCURACY_NOT_MEASURED",
            "player_performance_analytics":
                "READY_FOR_MEASUREMENT_METRIC_CORRECTNESS_NOT_MEASURED",
            "contact_event_segmentation": "DO_NOT_SHIP_ENABLED_ACCURACY_NOT_MEASURED",
            "contact_event_promotion": "REFUSED",
            "contact_event_attribution": "DO_NOT_SHIP_ENABLED_ACCURACY_NOT_MEASURED",
            "shot_feature_extraction": "READY_FOR_MEASUREMENT_MEASURED_GEOMETRY_ONLY",
            "shot_classification": "READY_FOR_MEASUREMENT_ONLY_ACTIVE_LABEL_IS_CANDIDATE",
            "cross_shot_identity": "DO_NOT_SHIP_NOT_CONFIRMABLE_ON_THIS_FOOTAGE",
            "court_geometry": "PRODUCTION",
            "player_tracking": "PRODUCTION",
            "shuttle_detection": "PRODUCTION_THRESHOLD_0.55",
            "pose_estimation": "PROMOTED_BEHIND_A_QUALITY_GATE",
        }
        return {
            "upstream_components": components,
            "upstream_statuses": statuses,
            "configuration_digest": config_digest(self._resolved_config),
            "configuration_digest_source": (
                "the RESOLVED match_analytics configuration" if self._resolved_config
                else "NOT_SUPPLIED"),
            "model_digests": self._model_digests(),
            "source_frame_range": [self.first_frame, self.last_frame],
            "source_frame_rate": self.fps,
            "video_digest": self._video_digest(),
            "analytics_is_downstream": (
                "this record is a FUNCTION of the components above. It is therefore not "
                "evidence about any of them, and is never used to validate rally "
                "segmentation, contact events, attribution, shot classification, a "
                "threshold or a quality score."),
            "no_validated_claim":
                "no field in this record asserts a score, a winner, a point, a player "
                "contact count or a tactical pattern.",
        }

    def _model_digests(self) -> dict:
        md = self._model_metadata or {}
        if not isinstance(md, dict) or not md:
            return {"status": "NOT_SUPPLIED",
                    "reason": R_PROVENANCE_INCOMPLETE,
                    "note": "model metadata was not passed to this layer. It is reported "
                            "as absent rather than filled in with a plausible digest."}
        out = {}
        for name, meta in sorted(md.items()):
            if isinstance(meta, dict):
                out[name] = {k: meta.get(k) for k in ("checkpoint", "sha1", "digest",
                                                      "path", "threshold")
                             if meta.get(k) is not None}
            else:
                out[name] = {"value": str(meta)}
        return out

    def _video_digest(self) -> dict:
        """
        An IDENTITY digest, explicitly not a content hash.

        Hashing multi-gigabyte footage on every run would cost more than the whole layer.
        Size and mtime identify the file well enough to detect a swap and are labelled so
        nobody reads them as a content guarantee.
        """
        import os
        p = self._video_path
        if not p or not os.path.exists(p):
            return {"status": "NOT_SUPPLIED", "reason": R_PROVENANCE_INCOMPLETE,
                    "kind": "IDENTITY_DIGEST_NOT_CONTENT_HASH"}
        st = os.stat(p)
        key = f"{os.path.basename(p)}|{st.st_size}|{int(st.st_mtime)}"
        return {"status": "MEASURED",
                "kind": "IDENTITY_DIGEST_NOT_CONTENT_HASH",
                "digest": hashlib.sha1(key.encode("utf-8")).hexdigest()[:16],
                "size_bytes": st.st_size,
                "note": "derived from basename, size and mtime. It detects a swapped file; "
                        "it does NOT certify the bytes."}

    # ---------------------------------------------------------------- queries
    def compare_across_videos(self, a_id: str, b_id: str) -> dict:
        """
        The "compare Player A across match 1 and match 2" query.

        Returns NOT_COMPARABLE rather than raising. This differs deliberately from the player
        performance layer, where a cross-clip comparison RAISES: there it is an internal API
        misuse, here it is a legitimate question from a user that deserves a structured
        answer explaining why it cannot be answered.
        """
        return {
            "query": "cross_video_player_comparison",
            "player_a": a_id, "player_b": b_id,
            "comparison_status": NOT_COMPARABLE,
            "reason": R_CROSS_VIDEO,
            "validation_status": NOT_VALIDATED,
            "what_would_be_required":
                "a separately validated cross-video identity layer. Cross-shot identity is "
                "DO_NOT_SHIP and could not be confirmed on this footage, so there is no "
                "basis on which two track ids from two videos could be the same person.",
            "comparisons": [],
        }

    # ---------------------------------------------------------------- stats
    def stats(self) -> dict:
        return {
            "policy_version": self.policy.policy_version,
            "schema_version": SCHEMA_VERSION,
            "MATCH_ANALYTICS_ACCURACY": "NOT_MEASURED",
            "accuracy_note":
                "no independently annotated match-level ground truth exists. Every number "
                "below describes what this layer AGGREGATED, not whether it is right.",
            "domain_status": self.domain_status(),
            "badminton_semantics_permitted": self.badminton_permitted(),
            "frames_seen": int(self.frames_seen),
            "frames_accumulated": int(self.frames_accumulated),
            "records_emitted": int(self.records_emitted),
            "tracked_players": len(self.tracks),
            "tracked_player_capacity": int(self.policy.max_tracked_players),
            "players_bounded": len(self.tracks) <= int(self.policy.max_tracked_players),
            "evicted_tracks": int(self.evicted_tracks),
            "tracked_rally_candidates": len(self.rallies),
            "tracked_rally_capacity": int(self.policy.max_tracked_rallies),
            "rallies_bounded": len(self.rallies) <= int(self.policy.max_tracked_rallies),
            "evicted_rallies": int(self.evicted_rallies),
            "closed_rally_candidates": len(self._closed_rally_ids),
            "retained_rally_durations": len(self.rally_durations),
            "rally_durations_dropped": int(self.rally_durations_dropped),
            "duplicate_rally_ids": int(self.duplicate_rally_ids),
            "overlapping_rally_candidates": int(self.overlapping_rallies),
            "frame_gaps": int(self.frame_gaps),
            "timestamp_regressions": int(self.timestamp_regressions),
            "out_of_order_frames": int(self.out_of_order),
            "duplicate_frames": int(self.duplicate_frames),
            "duplicate_tracks": int(self.duplicate_tracks),
            "degenerate_boxes": int(self.degenerate_boxes),
            "non_finite_inputs": int(self.non_finite_inputs),
            "missing_timestamps": int(self.missing_timestamps),
            "malformed_upstream_statuses": int(self.malformed_statuses),
            "analytics_failures": int(self.failures),
            "scope_violations": int(self.scope_violations),
            "finalize_calls": int(self.finalize_calls),
            "reason_counts": {k: int(v) for k, v in sorted(self.reason_counts.items())},
            # Claims this layer does not make, counted so the zero is visible rather than
            # merely asserted in prose.
            "scores_emitted": 0,
            "winners_emitted": 0,
            "points_emitted": 0,
            "player_contact_counts_emitted": 0,
            "shot_distributions_emitted": 0,
            "tactical_claims_emitted": 0,
            "quality_scores_emitted": 0,
            "cross_video_comparisons_emitted": 0,
            "validated_metrics_emitted": 0,
        }


# ==================================================================== helpers
def _summarise(sections: Dict[str, dict]) -> dict:
    """
    Count every cell by measurement status, DERIVED from the tree rather than maintained.

    A hand-kept tally is a second source of truth that drifts; this one cannot disagree with
    the record it summarises because it is computed from it.
    """
    counts = collections.Counter()
    total = 0
    for sec in sections.values():
        for cell in sec.values():
            if isinstance(cell, dict) and "measurement_status" in cell:
                counts[cell["measurement_status"]] += 1
                total += 1
    out = {f"{s.lower()}_count": int(counts[s]) for s in MEASUREMENT_STATUSES}
    out["total_metrics"] = int(total)
    return out


def _assert_record_invariants(rec: dict) -> None:
    """Checked in the layer, and again in the schema at the serialisation boundary."""
    if rec["validation_status"] != NOT_VALIDATED:
        raise MatchAnalyticsError("validation_status must remain NOT_VALIDATED")
    if rec["MATCH_ANALYTICS_ACCURACY"] != "NOT_MEASURED":
        raise MatchAnalyticsError(
            "MATCH_ANALYTICS_ACCURACY must be NOT_MEASURED while no annotated match-level "
            "ground truth exists")
    if rec["generated_at"] is not None:
        raise MatchAnalyticsError(
            "generated_at must be null - a wall clock makes two identical runs differ")
    if rec["domain_status"] not in DOMAIN_STATUSES:
        raise MatchAnalyticsError(f"unknown domain_status {rec['domain_status']!r}")
    for name in SECTIONS:
        sec = rec.get(name)
        if not isinstance(sec, dict):
            raise MatchAnalyticsError(f"section {name} is missing")
        for key, cell in sec.items():
            if not isinstance(cell, dict) or "measurement_status" not in cell:
                raise MatchAnalyticsError(f"{name}.{key} is not a metric cell")
            if cell["measurement_status"] not in VALUE_BEARING_STATUSES \
                    and cell["value"] is not None:
                raise MatchAnalyticsError(
                    f"{name}.{key} is {cell['measurement_status']} but carries a value")
            if "provenance" not in cell:
                raise MatchAnalyticsError(f"{name}.{key} carries no provenance")
    interp = rec["match_interpretation"]
    for key in ("score_status", "winner_status", "tactical_status"):
        if interp[key]["value"] is not None:
            raise MatchAnalyticsError(
                f"match_interpretation.{key} carries a value. A score, a winner and a "
                f"tactic are exactly what this layer exists not to manufacture.")
    if interp["performance_comparison_status"]["measurement_status"] != NOT_COMPARABLE:
        raise MatchAnalyticsError(
            "performance_comparison_status must be NOT_COMPARABLE while cross-video "
            "identity does not exist")


def empty_record() -> dict:
    """The per-frame node a disabled layer publishes. Constructed, never hand-written."""
    return MatchAnalytics({}).observe({"frame_index": 0, "timestamp_seconds": 0.0})
