"""
PLAYER_PERFORMANCE_ANALYTICS - what the pipeline actually observed about each player.

THE ONE QUESTION THIS ANSWERS
    "Over the frames on which this pipeline saw this local track, what was measured about
    its visibility, its movement, its position and the availability of its evidence?"

THE QUESTION IT REFUSES
    "How did this player perform?" Nothing here can answer that. Performance in badminton
    is made of shots, rallies and points; this layer sees a box that moved, a homography
    that sometimes validated and a skeleton that was sometimes graded. Those are consistent
    with a player working hard and equally consistent with a player walking to pick up the
    shuttle, an umpire, or - measurably - a footballer.

    So the report separates MEASURED PERFORMANCE OBSERVATIONS from VALIDATED BADMINTON
    PERFORMANCE, and the second section is empty by construction.

READ-ONLY WITH RESPECT TO PERCEPTION
    This layer consumes finished frame records. It never writes to one, never re-runs a
    detector, never touches a track, never changes a threshold and never enables anything.
    `observe` deep-reads and copies; the input dict is not mutated.

IDENTITY IS SCOPED, AND THE SCOPE IS IN THE ID
    `analytics_player_id` is "<video_id>:track_<n>". The video id is IN the key, so two
    videos cannot collide in one accumulator map, and `merge` does not exist. An attempt to
    feed a second video into one instance raises rather than silently pooling two people.
    `global_player_id` stays null: cross-shot identity is unmeasured, and the frozen
    56-episode corpus contains zero cross-shot episodes to measure it with.

    A track CAN outlive a camera cut for a few frames while it is LOST. That is detected,
    counted and flagged, and the displacement segment that spans the cut is excluded from
    the distance total - a pixel path across a cut is not a path anybody walked.

SEVEN EVIDENCE STATES, NEVER COLLAPSED
    MEASURED / VALIDATED / CANDIDATE / AMBIGUOUS / MISSING / UNAVAILABLE / NOT_VALIDATED.
    A cell whose status is not MEASURED, VALIDATED or CANDIDATE carries value null, and
    `metric()` RAISES if asked to build one that carries a number. Zero is a measurement;
    null is not; and "the layer is disabled" is not "the count was zero".

    VALIDATED is structurally unreachable in this build: `VALIDATED_SOURCES` is empty, and
    `metric()` refuses the status unless the source is in it. That is the single edit a
    future validated upstream layer has to make.

THE LAYER CANNOT TELL BADMINTON FROM FOOTBALL, AND DOES NOT PRETEND TO
    The rally work measured this directly: on the football control the court model validated
    on 1% of frames, and on `video1_kff` - real 1080p broadcast badminton - it validated on
    2%. A court-validity discriminator that ranks real badminton barely above football is
    not a discriminator. So the domain is DECLARED by configuration, never inferred, and the
    default declaration is "not declared" - under which every court-dependent and
    badminton-semantic metric is UNAVAILABLE rather than quietly computed over the handful
    of frames where a homography happened to fit.

BOUNDED BY CONSTRUCTION
    Per-player state is O(1) in video length: running sums, a fixed occupancy grid and a
    fixed-width speed histogram. No per-frame history is retained anywhere. The player map
    itself is capped and evictions are COUNTED, so a churn workload cannot grow it without
    the report saying so. The soak measures all of it at 54,000 frames.

QUANTILES ARE QUANTISED, AND SAY SO
    median and p95 come from the histogram, so they carry the bin width in their unit and in
    their provenance. An exact quantile would need every sample retained, which is the
    unbounded buffer this design refuses. Reporting a quantised number as exact would be a
    precision claim nobody measured.
"""
from __future__ import annotations

import collections
import dataclasses
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

POLICY_VERSION = "player_performance_analytics/1"
SCHEMA_VERSION = "player_performance/1"

# ==================================================================== evidence states
MEASURED = "MEASURED"
VALIDATED = "VALIDATED"
CANDIDATE = "CANDIDATE"
AMBIGUOUS = "AMBIGUOUS"
MISSING = "MISSING"
UNAVAILABLE = "UNAVAILABLE"
NOT_VALIDATED = "NOT_VALIDATED"
EVIDENCE_STATES = (MEASURED, VALIDATED, CANDIDATE, AMBIGUOUS, MISSING, UNAVAILABLE,
                   NOT_VALIDATED)

# The three states under which a cell may carry a number. Everything else carries null.
VALUE_BEARING_STATES = (MEASURED, VALIDATED, CANDIDATE)

# WHICH UPSTREAM SOURCES MAY STAMP `VALIDATED`.
# Empty, and that emptiness is the whole point: no component in this repository has had its
# correctness established against ground truth, so nothing may claim VALIDATED. A future
# validated layer is added here, in one place, and `metric()` starts accepting it.
VALIDATED_SOURCES: Tuple[str, ...] = ()

# ==================================================================== identity contract
IDENTITY_SCOPE_LOCAL = "LOCAL_TRACK"
# A persistent player inside ONE video, resolved by src/identity/player_identity.py from
# tracklet segments. Still clip-scoped and still NOT global: `global_player_id` stays null.
IDENTITY_SCOPE_PERSISTENT = "PERSISTENT_PLAYER"
IDENTITY_SCOPES = (IDENTITY_SCOPE_LOCAL, IDENTITY_SCOPE_PERSISTENT)
IDENTITY_STATUS_NOT_GLOBAL = "NOT_GLOBAL"
IDENTITY_STATUSES = (IDENTITY_STATUS_NOT_GLOBAL,)
GLOBAL_PLAYER_ANALYTICS = "NOT_AVAILABLE"

# ==================================================================== domain
# DECLARED, NEVER INFERRED. See the module docstring: court validity was measured and does
# not separate badminton from football.
DOMAIN_BADMINTON = "BADMINTON_DECLARED"
DOMAIN_NON_BADMINTON = "NON_BADMINTON_OR_UNSUPPORTED"
DOMAIN_UNAVAILABLE = "BADMINTON_SEMANTICS_UNAVAILABLE"
DOMAIN_STATUSES = (DOMAIN_BADMINTON, DOMAIN_NON_BADMINTON, DOMAIN_UNAVAILABLE)
# The only declaration that unlocks court-dependent metrics.
DOMAIN_DECLARATIONS = ("NOT_DECLARED", "BADMINTON", "NON_BADMINTON")
DECLARATION_PROVENANCE = "DECLARED_BY_CONFIGURATION_NOT_MEASURED"

# ==================================================================== coordinate spaces
SPACE_PIXELS = "IMAGE_PIXELS"
SPACE_COURT = "COURT_METERS"
SPACE_NONE = "NONE"
COORDINATE_SPACES = (SPACE_PIXELS, SPACE_COURT, SPACE_NONE)

# ==================================================================== units
U_FRAMES = "frames"
U_SECONDS = "seconds"
U_PIXELS = "pixels"
U_PX_PER_S = "pixels_per_second"
U_METERS = "meters"
U_M_PER_S = "meters_per_second"
U_FRACTION = "fraction"
U_COUNT = "count"
U_CELLS = "cells"
U_INDEX = "frame_index"
U_M2 = "meters_squared"
U_NONE = "none"
UNITS = (U_FRAMES, U_SECONDS, U_PIXELS, U_PX_PER_S, U_METERS, U_M_PER_S, U_FRACTION,
         U_COUNT, U_CELLS, U_INDEX, U_M2, U_NONE)

# ==================================================================== court geometry
# BWF court, metres, in the court model's own coordinate frame. Used only to place a
# validated court coordinate into a geometric region; never to assert a tactical position.
COURT_LENGTH_M = 13.4
COURT_WIDTH_M = 6.1
NET_Y_M = COURT_LENGTH_M / 2.0

# Halves are named by the COORDINATE, not by "near" and "far". A near/far claim was
# retracted in this project once already: ~13% of the pose corpus is side-mirrored and the
# corpus's own near/far labels are broken, so a camera-relative name here would import a
# defect this layer has no way to detect.
HALF_LOW_Y = "COURT_HALF_LOW_Y"
HALF_HIGH_Y = "COURT_HALF_HIGH_Y"
DEPTH_REGIONS = ("front", "mid", "rear")
LATERAL_REGIONS = ("left", "centre", "right")

# ==================================================================== external reference
# The fastest speed any human has been recorded running, in metres per second (Usain Bolt's
# peak instantaneous speed over 100 m). It is used for ONE purpose: to COUNT how many
# court-speed samples exceed it. It filters nothing, gates nothing and changes no value.
#
# WHY THIS EXISTS. On two seconds of real broadcast footage this layer measured a peak court
# speed of 46.3 m/s - roughly 167 km/h, and about 3.7x the fastest human ever recorded.
# That number is a true statement about what the tracker's boxes did between two frames and
# a false statement about anybody's movement. Publishing the peak with nothing beside it
# invites the second reading, and silently discarding it would mean inventing a plausibility
# threshold fitted to this dataset - exactly what the intensity thresholds ship null to
# avoid. Counting is the honest middle: the number stays, and so does the reason to doubt it.
#
# It is an EXTERNAL PUBLISHED CONSTANT, not a value fitted here, which is what makes using
# it different from calibration. There is no pixel-space equivalent, because pixels per
# second has no physical meaning without geometry; for pixel speed the histogram's overflow
# count is the only available signal and it is published instead.
HUMAN_SPRINT_RECORD_M_PER_S = 12.42
SPRINT_REFERENCE_PROVENANCE = ("EXTERNAL_PUBLISHED_CONSTANT_NOT_FITTED_TO_THIS_DATASET_"
                               "AND_USED_ONLY_TO_COUNT_NEVER_TO_FILTER")

# ==================================================================== reason codes
R_DISABLED = "PLAYER_PERFORMANCE_ANALYTICS_DISABLED"
R_COMPONENT_FAILED = "PLAYER_PERFORMANCE_ANALYTICS_COMPONENT_FAILED"
R_NOT_VALIDATED = ("NO_METRIC_IN_THIS_RECORD_HAS_BEEN_VALIDATED_AGAINST_ANY_GROUND_TRUTH")
R_NOT_A_PERFORMANCE_CLAIM = ("MOVEMENT_AND_VISIBILITY_MEASUREMENTS_ARE_NOT_BADMINTON_"
                             "PERFORMANCE_AND_NO_SKILL_IS_CLAIMED")
R_IDENTITY_LOCAL_ONLY = "IDENTITY_IS_A_LOCAL_TRACK_AND_DOES_NOT_PERSIST_ACROSS_CAMERA_CUTS"
R_COURT_INVALID = "COURT_GEOMETRY_WAS_NOT_VALID_ON_ANY_OBSERVED_FRAME"
R_COURT_PARTIAL = "COURT_GEOMETRY_WAS_VALID_ON_ONLY_A_SUBSET_OF_THE_OBSERVED_FRAMES"
R_DOMAIN_NOT_DECLARED = ("BADMINTON_DOMAIN_WAS_NOT_DECLARED_SO_COURT_DEPENDENT_METRICS_"
                         "ARE_WITHHELD")
R_DOMAIN_NON_BADMINTON = "INPUT_IS_DECLARED_NON_BADMINTON_SO_BADMINTON_SEMANTICS_ARE_WITHHELD"
R_FPS_UNAVAILABLE = "FRAME_RATE_UNAVAILABLE_OR_INVALID_SO_TIME_DERIVED_METRICS_ARE_WITHHELD"
R_NO_TIMESTAMPS = "NO_USABLE_TIMESTAMP_ON_THIS_FRAME"
R_OUT_OF_ORDER = "FRAME_ARRIVED_OUT_OF_ORDER_AND_WAS_REFUSED"
R_DUPLICATE_FRAME = "DUPLICATE_FRAME_INDEX_REPLACED_THE_PREVIOUS_OBSERVATION"
R_NON_FINITE = "A_NON_FINITE_INPUT_WAS_DISCARDED"
R_DEGENERATE_BOX = "A_DEGENERATE_OR_INVALID_BOUNDING_BOX_WAS_DISCARDED"
R_DUPLICATE_TRACK = "DUPLICATE_LOCAL_TRACK_ID_WITHIN_ONE_FRAME_WAS_REFUSED"
R_PREDICTED_ONLY = "EVERY_OBSERVATION_OF_THIS_TRACK_WAS_A_KALMAN_PREDICTION"
R_POSE_UNAVAILABLE = "POSE_LAYER_IS_NOT_ENABLED_WHICH_IS_NOT_THE_SAME_AS_NO_POSE"
R_INTENSITY_NOT_CALIBRATED = ("MOVEMENT_INTENSITY_THRESHOLDS_ARE_NOT_CALIBRATED_AND_SHIP_"
                              "NULL")
R_EXPERIMENTAL_DISABLED = ("THE_EXPERIMENTAL_UPSTREAM_LAYER_IS_DISABLED_WHICH_IS_NOT_THE_"
                           "SAME_AS_A_ZERO_COUNT")
R_ATTRIBUTION_NOT_VALIDATED = ("CONTACT_ATTRIBUTION_IS_NOT_VALIDATED_SO_NO_PER_PLAYER_"
                               "CONTACT_COUNT_CAN_BE_PRODUCED")
R_TRACK_SPANS_CUT = "THIS_TRACK_WAS_OBSERVED_IN_MORE_THAN_ONE_CAMERA_SHOT"
R_SPARSE_OBSERVATION = "TOO_FEW_OBSERVATIONS_TO_COMPUTE_A_DISPLACEMENT"
R_PLAYER_EVICTED = "THE_TRACKED_PLAYER_MAP_REACHED_ITS_CAP_AND_THE_OLDEST_ENTRY_WAS_EVICTED"
R_QUANTISED = "QUANTILES_ARE_READ_FROM_A_FIXED_WIDTH_HISTOGRAM_AND_ARE_QUANTISED"
R_IDENTITY_PERSISTENT = ("IDENTITY_IS_A_PERSISTENT_PLAYER_WITHIN_THIS_VIDEO_AGGREGATED_OVER_"
                         "TRACKLET_SEGMENTS_AND_IS_NOT_GLOBAL")

REASON_CODES = (
    R_DISABLED, R_COMPONENT_FAILED, R_NOT_VALIDATED, R_NOT_A_PERFORMANCE_CLAIM,
    R_IDENTITY_LOCAL_ONLY, R_COURT_INVALID, R_COURT_PARTIAL, R_DOMAIN_NOT_DECLARED,
    R_DOMAIN_NON_BADMINTON, R_FPS_UNAVAILABLE, R_NO_TIMESTAMPS, R_OUT_OF_ORDER,
    R_DUPLICATE_FRAME, R_NON_FINITE, R_DEGENERATE_BOX, R_DUPLICATE_TRACK,
    R_PREDICTED_ONLY, R_POSE_UNAVAILABLE, R_INTENSITY_NOT_CALIBRATED,
    R_EXPERIMENTAL_DISABLED, R_ATTRIBUTION_NOT_VALIDATED, R_TRACK_SPANS_CUT,
    R_SPARSE_OBSERVATION, R_PLAYER_EVICTED, R_QUANTISED, R_IDENTITY_PERSISTENT)

# ==================================================================== forbidden output
# Sports intelligence this layer must never manufacture. A test scans this module's source
# with the tuple itself excised - the self-reference trap that has bitten this project ten
# times - and the schema scans every emitted record.
FORBIDDEN_RECORD_KEYS = (
    "winner", "unforced_error", "unforced_errors", "smash_count", "clear_count",
    "drop_count", "serve_count", "serve_statistics", "hit_count", "shot_accuracy",
    "rally_wins", "rallies_won", "points_won", "point_won", "tactical_superiority",
    "fatigue", "fatigue_index", "skill_level", "player_ranking", "rank", "score",
    "player_better", "better_player", "performance_score", "performance_rating",
    "efficiency_rating", "technique_quality", "balance_quality", "injury_risk",
    "confirmed_shot_count", "confirmed_hit_count", "validated_performance")

# ==================================================================== refused config keys
# Features this layer REFUSES TO HAVE, as distinct from features it has switched off. The
# resolver imports this so a config asking for one by name fails with the reason, instead of
# the generic "unknown key" that would let a caller think it was merely misspelled.
#
# WHY THIS LIST LIVES HERE AND NOT IN `config_validation`. Two existing test modules assert
# that no force, override or bypass flag exists anywhere in the config module, by scanning
# its source from their own block to end of file. Appending a block that NAMES those words -
# in order to forbid them - trips those guards. That is the self-reference trap this project
# has hit repeatedly, arriving from the opposite direction: here the guard's vocabulary
# collides with another guard's scan. Neither test is weakened; the vocabulary moved to the
# module whose contract it describes.
REFUSED_CONFIG_KEYS = ("global_player_id", "global_identity", "aggregate_global",
                       "global_player_analytics", "cross_video_merge", "merge_videos",
                       "merge_across_videos", "force", "override", "bypass",
                       "allow_unvalidated", "assume_badminton")

# Comparison outcomes. Deliberately no PLAYER_A_BETTER: "higher" is a fact about two
# numbers, "better" is a judgement that needs a validated evaluation policy to mean anything.
CMP_A_HIGHER = "PLAYER_A_HIGHER"
CMP_B_HIGHER = "PLAYER_B_HIGHER"
CMP_TIE = "TIE"
CMP_NOT_COMPARABLE = "NOT_COMPARABLE"
COMPARISON_OUTCOMES = (CMP_A_HIGHER, CMP_B_HIGHER, CMP_TIE, CMP_NOT_COMPARABLE)
COMPARISON_SCOPE_CLIP = "CLIP_LOCAL"
COMPARISON_SCOPES = (COMPARISON_SCOPE_CLIP,)

# Metric groups, in published order. The order is fixed here so two runs serialise the
# same bytes without anyone reaching for sort_keys.
METRIC_GROUPS = ("observation", "movement", "court_coverage", "movement_intensity",
                 "pose_availability", "tracking_quality", "experimental_evidence")


class PlayerPerformanceError(ValueError):
    """A violation of the analytics contract. Never caught to continue."""


class AnalyticsScopeError(PlayerPerformanceError):
    """An attempt to cross a scope boundary: two videos, or two identity scopes."""


def _finite(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _r(v, n=4):
    return None if v is None else round(float(v), n)


# ==================================================================== one metric cell
def metric(value, unit: str, status: str, reason: Optional[str] = None,
           source: Optional[str] = None, note: str = "",
           quantisation: Optional[float] = None) -> dict:
    """
    ONE METRIC, with its evidence state attached rather than implied.

    THE RULE THAT DOES THE WORK: a cell whose status is not MEASURED, VALIDATED or
    CANDIDATE may not carry a value. Building one raises. That is what makes
    "UNAVAILABLE means zero" impossible to write by accident rather than merely discouraged
    - the failure happens at construction, in the layer, not at review time.

    VALIDATED additionally requires a source in `VALIDATED_SOURCES`, which is empty. No
    caller in this build can produce a validated cell.
    """
    if status not in EVIDENCE_STATES:
        raise PlayerPerformanceError(f"unknown evidence status {status!r}")
    if unit not in UNITS:
        raise PlayerPerformanceError(f"unknown unit {unit!r}")
    if status not in VALUE_BEARING_STATES and value is not None:
        raise PlayerPerformanceError(
            f"a {status} metric may not carry the value {value!r}. Zero is a measurement, "
            f"null is not, and an unavailable metric holding a number is exactly how an "
            f"absence becomes a statistic.")
    if status in VALUE_BEARING_STATES and value is None:
        raise PlayerPerformanceError(
            f"a {status} metric must carry a value; use MISSING or UNAVAILABLE instead of "
            f"a null with a measured status.")
    if status == VALIDATED and (source is None or source not in VALIDATED_SOURCES):
        raise PlayerPerformanceError(
            f"VALIDATED requires a source in VALIDATED_SOURCES, which is empty in this "
            f"build: no upstream component has had its correctness established, so nothing "
            f"may be stamped VALIDATED. Got source={source!r}.")
    if status not in VALUE_BEARING_STATES and reason is None:
        raise PlayerPerformanceError(
            f"a {status} metric must carry a reason - a metric that is absent without a "
            f"stated cause cannot be audited.")
    if value is not None:
        _assert_value_finite(value)
    cell = {"value": value, "unit": unit, "status": status}
    if reason is not None:
        cell["reason"] = reason
    if source is not None:
        cell["source"] = source
    if quantisation is not None:
        cell["quantisation"] = _r(quantisation, 6)
    if note:
        cell["note"] = note
    return cell


def _assert_value_finite(value) -> None:
    """A metric value may be a number, or a flat container of numbers/strings."""
    if isinstance(value, bool) or isinstance(value, str):
        return
    if isinstance(value, (int, float)):
        if not math.isfinite(float(value)):
            raise PlayerPerformanceError(f"metric value {value!r} is not finite")
        return
    if isinstance(value, dict):
        for v in value.values():
            _assert_value_finite(v)
        return
    if isinstance(value, (list, tuple)):
        for v in value:
            _assert_value_finite(v)
        return
    raise PlayerPerformanceError(f"metric value of type {type(value).__name__} is not "
                                 f"serialisable as a metric")


# ==================================================================== policy
@dataclasses.dataclass
class AnalyticsPolicy:
    """
    Resolved configuration.

    THE SPLIT THAT MATTERS. `NOT_CALIBRATED` values ship null and gate a metric off; a null
    is never given a magic default. `DECLARED_STRUCTURAL` values are bounds and grid sizes
    that shape how a measurement is stored, not what it means - they are declared here so
    the report cannot disagree with the code, and none of them encodes an athletic claim.
    """
    enabled: bool = False
    mode: str = "experimental"
    action: str = "observe"
    policy_version: str = POLICY_VERSION
    schema_version: str = SCHEMA_VERSION
    # ---- DECLARED, never inferred. See the module docstring.
    domain_declaration: str = "NOT_DECLARED"
    # ---- NOT CALIBRATED. All null. Each one gates a metric group off.
    stationary_speed_px_per_s: Optional[float] = None
    stationary_speed_m_per_s: Optional[float] = None
    burst_speed_px_per_s: Optional[float] = None
    burst_speed_m_per_s: Optional[float] = None
    minimum_burst_duration_seconds: Optional[float] = None
    # ---- DECLARED STRUCTURAL. Storage shape and refusal bounds, not athletic meaning.
    max_tracked_players: int = 256
    court_grid_cols: int = 6
    court_grid_rows: int = 12
    speed_histogram_bin_px_per_s: float = 25.0
    speed_histogram_bins: int = 200
    court_speed_histogram_bin_m_per_s: float = 0.25
    court_speed_histogram_bins: int = 80
    # A displacement measured across a gap this long is not a measured path. The segment is
    # excluded and COUNTED; it is a refusal bound, not a movement model.
    max_displacement_gap_frames: int = 15
    max_camera_shots_tracked: int = 32
    include_non_players: bool = False
    # KINEMATIC VALIDITY (src/components/kinematic_validity.py). Off by default so the
    # per-track debug records stay the raw, count-never-filter measurements their tests pin;
    # the PUBLISHED persistent-player records (src/components/player_identity.py) switch it
    # on: there an INVALID / UNCERTAIN court step never enters distance, speed, the speed
    # histogram, the movement duration or the coverage grid.
    kinematic_validation: bool = False

    REQUIRED_FOR_INTENSITY = ("stationary_speed_px_per_s", "burst_speed_px_per_s",
                              "minimum_burst_duration_seconds")

    EVIDENCE_CLASS = {
        "domain_declaration": "DECLARED_NOT_MEASURED",
        "stationary_speed_px_per_s": "NOT_CALIBRATED",
        "stationary_speed_m_per_s": "NOT_CALIBRATED",
        "burst_speed_px_per_s": "NOT_CALIBRATED",
        "burst_speed_m_per_s": "NOT_CALIBRATED",
        "minimum_burst_duration_seconds": "NOT_CALIBRATED",
        "max_tracked_players": "DECLARED_STRUCTURAL",
        "court_grid_cols": "DECLARED_STRUCTURAL",
        "court_grid_rows": "DECLARED_STRUCTURAL",
        "speed_histogram_bin_px_per_s": "DECLARED_STRUCTURAL",
        "speed_histogram_bins": "DECLARED_STRUCTURAL",
        "court_speed_histogram_bin_m_per_s": "DECLARED_STRUCTURAL",
        "court_speed_histogram_bins": "DECLARED_STRUCTURAL",
        "max_displacement_gap_frames": "DECLARED_STRUCTURAL",
        "max_camera_shots_tracked": "DECLARED_STRUCTURAL",
        "include_non_players": "DECLARED_STRUCTURAL",
        "kinematic_validation": "DECLARED_STRUCTURAL",
    }

    @classmethod
    def from_dict(cls, cfg: Optional[dict]) -> "AnalyticsPolicy":
        p = cls()
        for k, v in (cfg or {}).items():
            if not hasattr(p, k):
                raise PlayerPerformanceError(
                    f"unknown player_performance_analytics key {k!r}")
            setattr(p, k, v)
        return p

    def intensity_available(self) -> bool:
        return all(getattr(self, k) is not None for k in self.REQUIRED_FOR_INTENSITY)

    def to_dict(self) -> dict:
        return {f.name: getattr(self, f.name) for f in dataclasses.fields(self)}


# ==================================================================== histogram
class _Histogram:
    """
    Fixed-width, fixed-count, O(1) memory. Quantiles are quantised and say so.

    An exact quantile needs every sample retained, which for 54,000 frames times N players
    is exactly the unbounded per-frame history the brief forbids. So the bin width travels
    with the number: `quantile()` returns the LOWER EDGE of the containing bin, and the true
    quantile lies in [value, value + quantisation).

    THE EDGE DIRECTION IS NOT COSMETIC. Reporting the upper edge was tried first and
    produced a median of 75 px/s next to an exact peak of 60 px/s on a constant-speed
    fixture - a median above the maximum, which reads as a bug and would have been quoted
    as one. The lower edge of a sample's own bin is never above that sample, so it is never
    above the peak.
    """

    def __init__(self, width: float, bins: int):
        self.width = float(width)
        self.bins = int(bins)
        self.counts = [0] * (self.bins + 1)          # last cell is the overflow bin
        self.n = 0

    def add(self, v: float) -> None:
        if not _finite(v) or v < 0:
            return
        idx = int(v / self.width)
        self.counts[min(idx, self.bins)] += 1
        self.n += 1

    def quantile(self, q: float) -> Optional[float]:
        if self.n == 0:
            return None
        target = q * self.n
        seen = 0
        for i, c in enumerate(self.counts):
            seen += c
            if seen >= target:
                # Lower edge of the containing bin, including for the overflow bin, whose
                # saturation the caller can see separately through `overflow`.
                return self.width * min(i, self.bins)
        return self.width * self.bins

    @property
    def overflow(self) -> int:
        return self.counts[self.bins]


# ==================================================================== per player state
class _PlayerAccumulator:
    """
    One local track's running evidence. O(1) in video length, by construction.

    Nothing here is a list that grows with frames. Distances and speeds are running sums
    and a histogram; occupancy is a fixed grid; camera shots are a capped set. The soak
    measures that this holds at 54,000 frames rather than trusting it.
    """

    def __init__(self, analytics_player_id: str, video_id: str,
                 local_track_id: Optional[int], policy: AnalyticsPolicy,
                 player_id: Optional[str] = None):
        self.analytics_player_id = analytics_player_id
        self.video_id = video_id
        self.local_track_id = None if local_track_id is None else int(local_track_id)
        # Persistent mode: one accumulator per PLAYER, fed by every tracklet segment the
        # identity layer mapped to it. Displacement across a stitch gap longer than
        # `max_displacement_gap_frames`, or across a cut, is skipped exactly as within a
        # track, so stitching never invents a straight-line run between two tracklets.
        self.player_id = player_id
        self.track_ids: set = set()
        self.p = policy

        self.frames_observed = 0
        self.first_frame: Optional[int] = None
        self.last_frame: Optional[int] = None
        self.first_timestamp: Optional[float] = None
        self.last_timestamp: Optional[float] = None

        # provenance split
        self.detected_frames = 0
        self.recovered_frames = 0
        self.predicted_frames = 0
        self.confirmed_frames = 0

        # continuity
        self.gap_count = 0
        self.max_gap_frames = 0
        self.fragment_count = 0
        self._prev_seen_frame: Optional[int] = None

        # pixel movement, from the ground-contact point
        self._prev_pt: Optional[Tuple[float, float]] = None
        self._prev_pt_frame: Optional[int] = None
        self._prev_pt_time: Optional[float] = None
        self._prev_pt_shot: Optional[int] = None
        self.pixel_distance = 0.0
        self.pixel_speed_sum = 0.0
        self.pixel_speed_n = 0
        self.pixel_speed_peak: Optional[float] = None
        self.pixel_hist = _Histogram(policy.speed_histogram_bin_px_per_s,
                                     policy.speed_histogram_bins)
        self.movement_seconds = 0.0
        self.segments_skipped_gap = 0
        self.segments_skipped_cut = 0

        # court movement
        self.court_frames = 0
        self._prev_court: Optional[Tuple[float, float]] = None
        self._prev_court_frame: Optional[int] = None
        self._prev_court_time: Optional[float] = None
        self._prev_court_shot: Optional[int] = None
        self.court_distance = 0.0
        self.court_speed_sum = 0.0
        self.court_speed_n = 0
        self.court_speed_peak: Optional[float] = None
        self.court_hist = _Histogram(policy.court_speed_histogram_bin_m_per_s,
                                     policy.court_speed_histogram_bins)
        self.court_movement_seconds = 0.0
        # Counted, never filtered. See HUMAN_SPRINT_RECORD_M_PER_S.
        self.court_speed_above_human_record = 0
        # set by the analytics layer when policy.kinematic_validation is on (it knows fps)
        self.kv = None
        # validated records only: the TWO-STEP SUSTAINED speed series, min(v_prev, v) over
        # consecutive player-dominated VALID steps. Every published speed statistic of a
        # validated record (mean, median, p95, peak) is computed on this ONE series, so a
        # quantile can never exceed the peak (see _assert_record_invariants) and a one-frame
        # spike or a fit-dominated step sets none of them.
        self.sustained_hist = _Histogram(policy.court_speed_histogram_bin_m_per_s,
                                         policy.court_speed_histogram_bins)
        self.sustained_sum = 0.0
        self.sustained_n = 0
        self.sustained_peak: Optional[float] = None
        self._prev_player_v: Optional[float] = None
        self.court_segments_skipped_gap = 0
        self.court_segments_skipped_cut = 0

        # court position moments (Welford-free running sums are enough here and exact for
        # the magnitudes involved; the count is reported so a consumer can see the base)
        self.cx_sum = 0.0
        self.cy_sum = 0.0
        self.cx2_sum = 0.0
        self.cy2_sum = 0.0

        # occupancy
        cells = max(1, int(policy.court_grid_cols)) * max(1, int(policy.court_grid_rows))
        self.grid = [0] * cells
        self.region_frames: Dict[str, int] = collections.OrderedDict()
        for half in (HALF_LOW_Y, HALF_HIGH_Y):
            for depth in DEPTH_REGIONS:
                for lat in LATERAL_REGIONS:
                    self.region_frames[f"{half}|{depth}|{lat}"] = 0

        # intensity, only accumulated when thresholds exist
        self.stationary_frames = 0
        self.moving_frames = 0
        self.burst_count = 0
        self._in_burst = False
        self._burst_start_time: Optional[float] = None

        # pose
        self.pose_key_present = 0
        self.pose_with_keypoints = 0
        self.pose_low = 0
        self.pose_graded = 0
        self.pose_missing = 0
        self.pose_not_attempted = 0
        self.keypoint_available_sum = 0.0
        self.keypoint_frames = 0
        self.pose_runs = 0
        self._pose_prev = False

        # camera shots, capped
        self.camera_shots: List[int] = []
        self.camera_shots_truncated = False

        # experimental upstream, counted per player and NEVER promoted
        self.experimental_racket_association = 0
        self.experimental_attribution = 0
        self.experimental_pose_gate_high = 0

    # ---------------------------------------------------------------- ingest
    def observe(self, frame_index: int, timestamp: float, shot_id: Optional[int],
                player: dict, court_valid: bool, homography=None) -> None:
        self.frames_observed += 1
        if self.first_frame is None:
            self.first_frame = frame_index
            self.first_timestamp = timestamp
            self.fragment_count = 1
        self.last_frame = frame_index
        self.last_timestamp = timestamp

        # ---- continuity. A gap is measured in SOURCE frame indices, so a strided run does
        # not report a fabricated gap for frames nobody asked the pipeline to decode.
        if self._prev_seen_frame is not None:
            step = frame_index - self._prev_seen_frame
            if step > 1:
                self.gap_count += 1
                self.fragment_count += 1
                self.max_gap_frames = max(self.max_gap_frames, step - 1)
        self._prev_seen_frame = frame_index

        prov = player.get("provenance")
        if prov == "detected":
            self.detected_frames += 1
        elif prov == "recovered":
            self.recovered_frames += 1
        elif prov == "predicted":
            self.predicted_frames += 1
        if player.get("confirmed"):
            self.confirmed_frames += 1

        if shot_id is not None:
            if shot_id not in self.camera_shots:
                if len(self.camera_shots) < max(1, int(self.p.max_camera_shots_tracked)):
                    self.camera_shots.append(int(shot_id))
                else:
                    self.camera_shots_truncated = True

        self._observe_pose(player)

        # ---- movement is measured from REAL observations only. A Kalman prediction is the
        # tracker's estimate of where a player would be, not a place anybody was seen; the
        # distance between two predictions is a property of the motion model.
        real = prov in ("detected", "recovered")
        pt = player.get("foot_image_xy")
        if real and isinstance(pt, (list, tuple)) and len(pt) == 2 \
                and _finite(pt[0]) and _finite(pt[1]):
            self._observe_pixel(frame_index, timestamp, shot_id,
                                (float(pt[0]), float(pt[1])))
        cp = player.get("court_position")
        if real and court_valid and isinstance(cp, dict) \
                and _finite(cp.get("x")) and _finite(cp.get("y")):
            if self.kv is not None:
                self._observe_court_validated(frame_index, timestamp, shot_id,
                                              (float(cp["x"]), float(cp["y"])), player,
                                              homography)
            else:
                self._observe_court(frame_index, timestamp, shot_id,
                                    (float(cp["x"]), float(cp["y"])))

    def _observe_pose(self, player: dict) -> None:
        if "pose" not in player:
            self._pose_prev = False
            return
        self.pose_key_present += 1
        pose = player.get("pose")
        kps = None
        if isinstance(pose, dict):
            status = pose.get("status")
            kps = pose.get("keypoints")
            if status == "LOW":
                self.pose_low += 1
            if status in ("HIGH", "MEDIUM", "LOW"):
                self.pose_graded += 1
            elif status == "MISSING":
                self.pose_missing += 1
            elif status == "NOT_ATTEMPTED":
                self.pose_not_attempted += 1
            if status == "HIGH":
                self.experimental_pose_gate_high += 1
        elif pose is None:
            self.pose_missing += 1
        have = isinstance(kps, list) and len(kps) > 0
        if have:
            self.pose_with_keypoints += 1
            ok = sum(1 for k in kps
                     if isinstance(k, dict) and _finite(k.get("confidence"))
                     and float(k["confidence"]) > 0.0)
            self.keypoint_available_sum += ok / float(len(kps))
            self.keypoint_frames += 1
            if not self._pose_prev:
                self.pose_runs += 1
        self._pose_prev = bool(have)

    def _observe_pixel(self, frame_index: int, timestamp: float, shot_id, pt) -> None:
        prev, pf, pt_time, pshot = (self._prev_pt, self._prev_pt_frame,
                                    self._prev_pt_time, self._prev_pt_shot)
        self._prev_pt, self._prev_pt_frame = pt, frame_index
        self._prev_pt_time, self._prev_pt_shot = timestamp, shot_id
        if prev is None or pf is None or pt_time is None:
            return
        if shot_id is not None and pshot is not None and shot_id != pshot:
            # A camera cut. The two points are in different framings, so their separation
            # is a property of the edit, not of the player.
            self.segments_skipped_cut += 1
            return
        gap = frame_index - pf
        if gap <= 0 or gap > max(1, int(self.p.max_displacement_gap_frames)):
            self.segments_skipped_gap += 1
            return
        dt = timestamp - pt_time
        d = math.hypot(pt[0] - prev[0], pt[1] - prev[1])
        if not _finite(d):
            return
        self.pixel_distance += d
        if dt > 0:
            v = d / dt
            self.pixel_speed_sum += v
            self.pixel_speed_n += 1
            self.pixel_speed_peak = v if self.pixel_speed_peak is None \
                else max(self.pixel_speed_peak, v)
            self.pixel_hist.add(v)
            self.movement_seconds += dt
            self._observe_intensity(v, dt, timestamp)

    def _observe_intensity(self, v: float, dt: float, timestamp: float) -> None:
        """Only ever reached when the thresholds are configured. Never invented here."""
        if not self.p.intensity_available():
            return
        if v < float(self.p.stationary_speed_px_per_s):
            self.stationary_frames += 1
        else:
            self.moving_frames += 1
        if v >= float(self.p.burst_speed_px_per_s):
            if not self._in_burst:
                self._in_burst = True
                self._burst_start_time = timestamp
        else:
            if self._in_burst and self._burst_start_time is not None:
                held = timestamp - self._burst_start_time
                if held >= float(self.p.minimum_burst_duration_seconds):
                    self.burst_count += 1
            self._in_burst = False
            self._burst_start_time = None

    def _observe_court(self, frame_index: int, timestamp: float, shot_id, cp) -> None:
        self.court_frames += 1
        x, y = cp
        self.cx_sum += x
        self.cy_sum += y
        self.cx2_sum += x * x
        self.cy2_sum += y * y

        cols = max(1, int(self.p.court_grid_cols))
        rows = max(1, int(self.p.court_grid_rows))
        cx = min(cols - 1, max(0, int(x / COURT_WIDTH_M * cols)))
        cy = min(rows - 1, max(0, int(y / COURT_LENGTH_M * rows)))
        self.grid[cy * cols + cx] += 1
        self.region_frames[_region_key(x, y)] += 1

        prev, pf, ptime, pshot = (self._prev_court, self._prev_court_frame,
                                  self._prev_court_time, self._prev_court_shot)
        self._prev_court, self._prev_court_frame = cp, frame_index
        self._prev_court_time, self._prev_court_shot = timestamp, shot_id
        if prev is None or pf is None or ptime is None:
            return
        if shot_id is not None and pshot is not None and shot_id != pshot:
            self.court_segments_skipped_cut += 1
            return
        gap = frame_index - pf
        if gap <= 0 or gap > max(1, int(self.p.max_displacement_gap_frames)):
            self.court_segments_skipped_gap += 1
            return
        dt = timestamp - ptime
        d = math.hypot(cp[0] - prev[0], cp[1] - prev[1])
        if not _finite(d):
            return
        self.court_distance += d
        if dt > 0:
            v = d / dt
            self.court_speed_sum += v
            self.court_speed_n += 1
            self.court_speed_peak = v if self.court_speed_peak is None \
                else max(self.court_speed_peak, v)
            self.court_hist.add(v)
            if v > HUMAN_SPRINT_RECORD_M_PER_S:
                self.court_speed_above_human_record += 1
            self.court_movement_seconds += dt

    def _observe_court_validated(self, frame_index: int, timestamp: float, shot_id, cp,
                                 player: dict, homography) -> None:
        """
        `_observe_court` behind the kinematic validity layer. Same refusals (a camera cut or
        a gap longer than max_displacement_gap_frames starts a new reference and is counted),
        then every step is VALID / INVALID / UNCERTAIN, and only VALID steps and valid
        positions reach distance, speed, duration and the coverage grid. Raw values are kept
        in the validator's summary, never in a published speed cell.
        """
        bb = player.get("bbox")
        pt = player.get("foot_image_xy")
        obs = {"frame": frame_index, "t": timestamp, "court": cp, "shot": shot_id,
               "H": homography,
               "foot_img": (tuple(float(v) for v in pt)
                            if isinstance(pt, (list, tuple)) and len(pt) == 2 else None),
               "box_h": (float(bb[3]) - float(bb[1])
                         if isinstance(bb, (list, tuple)) and len(bb) == 4 else None),
               "track_id": player.get("local_track_id")}
        pf, pshot = self._prev_court_frame, self._prev_court_shot
        self._prev_court, self._prev_court_frame = cp, frame_index
        self._prev_court_time, self._prev_court_shot = timestamp, shot_id
        if pf is not None:
            if shot_id is not None and pshot is not None and shot_id != pshot:
                self.court_segments_skipped_cut += 1
                self.kv.reset()
                self._prev_player_v = None
            else:
                gap = frame_index - pf
                if gap <= 0 or gap > max(1, int(self.p.max_displacement_gap_frames)):
                    self.court_segments_skipped_gap += 1
                    self.kv.reset()
                    self._prev_player_v = None
        r = self.kv.step(obs)
        if r is None:
            position_ok = self.kv.position_valid(obs)
        else:
            position_ok = r["validity_state"] == "VALID" or (
                r["invalid_reason"] == "IDENTITY_TRANSITION"
                and self.kv.position_valid(obs))
        if position_ok:
            self.court_frames += 1
            x, y = cp
            self.cx_sum += x
            self.cy_sum += y
            self.cx2_sum += x * x
            self.cy2_sum += y * y
            cols = max(1, int(self.p.court_grid_cols))
            rows = max(1, int(self.p.court_grid_rows))
            cx = min(cols - 1, max(0, int(x / COURT_WIDTH_M * cols)))
            cy = min(rows - 1, max(0, int(y / COURT_LENGTH_M * rows)))
            self.grid[cy * cols + cx] += 1
            self.region_frames[_region_key(x, y)] += 1
        if r is None:
            return
        raw_v = r["raw_speed_mps"]
        if raw_v is not None and raw_v > HUMAN_SPRINT_RECORD_M_PER_S:
            self.court_speed_above_human_record += 1
        if r["validity_state"] != "VALID":
            self._prev_player_v = None
            return
        v = r["speed_mps"]
        self.court_distance += r["distance_m"]
        self.court_speed_sum += v
        self.court_speed_n += 1
        self.court_speed_peak = v if self.court_speed_peak is None \
            else max(self.court_speed_peak, v)
        self.court_hist.add(v)
        self.court_movement_seconds += r["dt_s"]
        # the sustained series - the same rule as KinematicValidator.sustained_peak, which
        # _court_movement checks it against
        if r.get("fit_dominated"):
            self._prev_player_v = None
        else:
            if self._prev_player_v is not None:
                s2 = min(self._prev_player_v, v)
                self.sustained_hist.add(s2)
                self.sustained_sum += s2
                self.sustained_n += 1
                self.sustained_peak = s2 if self.sustained_peak is None \
                    else max(self.sustained_peak, s2)
            self._prev_player_v = v

    # ---------------------------------------------------------------- readout
    @property
    def spans_camera_cut(self) -> bool:
        return len(self.camera_shots) > 1 or self.camera_shots_truncated

    @property
    def predicted_only(self) -> bool:
        return self.frames_observed > 0 and (self.detected_frames + self.recovered_frames) == 0


def _region_key(x: float, y: float) -> str:
    """
    Place a validated court coordinate into a purely geometric region.

    Halves are named by coordinate, and depth is measured from the NET outward within the
    player's own half, so "front" means near the net in the court model's frame. It is
    geometry, not tactics: no attacking, defensive or formation claim is made or derivable.
    """
    half = HALF_LOW_Y if y < NET_Y_M else HALF_HIGH_Y
    depth_from_net = abs(y - NET_Y_M) / max(NET_Y_M, 1e-9)
    if depth_from_net < 1.0 / 3.0:
        depth = "front"
    elif depth_from_net < 2.0 / 3.0:
        depth = "mid"
    else:
        depth = "rear"
    frac = x / max(COURT_WIDTH_M, 1e-9)
    lat = "left" if frac < 1.0 / 3.0 else ("centre" if frac < 2.0 / 3.0 else "right")
    return f"{half}|{depth}|{lat}"


# ==================================================================== the layer
class PlayerPerformanceAnalytics:
    """
    One instance per video. Frame-synchronous, streaming, CPU-only, deterministic.

    `observe(record)` accumulates and publishes a small per-frame node.
    `finalize()` produces the PLAYER_PERFORMANCE_RECORDs. The two costs are benchmarked
    separately because they are different shapes of work - a per-frame cost amortised over
    the video and a per-player cost paid once - and dividing one total by the other count
    would misattribute both.
    """

    def __init__(self, cfg: Optional[dict] = None, video_id: str = "",
                 fps: Optional[float] = None, identity_resolver=None):
        self.policy = AnalyticsPolicy.from_dict(cfg)
        self.video_id = str(video_id)
        # `identity_resolver(frame_index, local_track_id) -> player_id | None`. When given,
        # records aggregate by PERSISTENT PLAYER, never by raw track; observations the
        # identity layer left unassigned (background, uncertain, occluded edges) are counted
        # and excluded rather than credited to anybody.
        self.identity_resolver = identity_resolver
        self.unassigned_observations = 0
        self.fps = float(fps) if _finite(fps) and fps and fps > 0 else None
        self.players: "collections.OrderedDict[str, _PlayerAccumulator]" = \
            collections.OrderedDict()
        self.frames_seen = 0
        self.records_emitted = 0
        self.player_observations = 0
        self.failures = 0
        self.out_of_order = 0
        self.duplicate_frames = 0
        self.non_finite_inputs = 0
        self.degenerate_boxes = 0
        self.duplicate_tracks = 0
        self.evicted_players = 0
        self.scope_violations = 0
        self.reason_counts: collections.Counter = collections.Counter()
        self._last_frame_index: Optional[int] = None
        self.finalize_calls = 0

    # ---------------------------------------------------------------- domain
    def domain_status(self) -> str:
        d = self.policy.domain_declaration
        if d == "BADMINTON":
            return DOMAIN_BADMINTON
        if d == "NON_BADMINTON":
            return DOMAIN_NON_BADMINTON
        return DOMAIN_UNAVAILABLE

    def badminton_semantics_permitted(self) -> bool:
        return self.domain_status() == DOMAIN_BADMINTON

    # ---------------------------------------------------------------- entry point
    def observe(self, rec: dict) -> dict:
        """
        Accumulate one frame and publish the per-frame node. NEVER raises, NEVER mutates
        the input record.

        FAIL-CLOSED: any exception becomes a structured UNAVAILABLE node carrying
        PLAYER_PERFORMANCE_ANALYTICS_COMPONENT_FAILED. An `AnalyticsScopeError` is the one
        exception, and it propagates: a cross-video merge is a bug in the caller, and
        swallowing it into a tidy record would pool two people under one id.
        """
        try:
            out = self._observe(rec)
        except AnalyticsScopeError:
            self.scope_violations += 1
            raise
        except Exception as exc:                                       # noqa: BLE001
            self.failures += 1
            out = self._frame_node([R_COMPONENT_FAILED], [], court_valid=False)
            out["diagnostics"]["analytics_error"] = type(exc).__name__
        self.records_emitted += 1
        for r in out["reason_codes"]:
            self.reason_counts[r] += 1
        return out

    def _observe(self, rec: dict) -> dict:
        self.frames_seen += 1
        if not self.policy.enabled:
            return self._frame_node([R_DISABLED], [], court_valid=False)
        if not isinstance(rec, dict):
            self.non_finite_inputs += 1
            return self._frame_node([R_NON_FINITE], [], court_valid=False)

        fi = rec.get("frame_index")
        ts = rec.get("timestamp_seconds")
        if not isinstance(fi, int) or isinstance(fi, bool) or fi < 0:
            self.non_finite_inputs += 1
            return self._frame_node([R_NON_FINITE], [], court_valid=False)
        if not _finite(ts) or ts < 0:
            self.non_finite_inputs += 1
            return self._frame_node([R_NO_TIMESTAMPS], [], court_valid=False)
        fi, ts = int(fi), float(ts)

        video_id = rec.get("video_id")
        if video_id is not None and self.video_id and str(video_id) != self.video_id:
            raise AnalyticsScopeError(
                f"record belongs to video {video_id!r} but this analytics instance is "
                f"scoped to {self.video_id!r}. Analytics are CLIP LOCAL: track ids are "
                f"local to a video and merging two videos into one player would invent an "
                f"identity nothing measured.")

        reasons: List[str] = []
        if self._last_frame_index is not None:
            if fi == self._last_frame_index:
                # A duplicate frame is one physical frame delivered twice. It is refused
                # rather than accumulated: counting it twice would inflate every visibility
                # fraction and add a zero-length displacement to the movement total.
                self.duplicate_frames += 1
                return self._frame_node([R_DUPLICATE_FRAME], [],
                                        court_valid=bool((rec.get("court") or {})
                                                         .get("valid")))
            if fi < self._last_frame_index:
                self.out_of_order += 1
                return self._frame_node([R_OUT_OF_ORDER], [],
                                        court_valid=bool((rec.get("court") or {})
                                                         .get("valid")))
        self._last_frame_index = fi

        court_valid = bool((rec.get("court") or {}).get("valid"))
        shot = rec.get("shot") or {}
        shot_id = shot.get("shot_id")
        shot_id = int(shot_id) if isinstance(shot_id, int) and not isinstance(shot_id, bool) \
            else None

        observed: List[str] = []
        seen_tracks: set = set()
        seen_players: set = set()
        for player in (rec.get("players") or []):
            if not isinstance(player, dict):
                continue
            tid = player.get("local_track_id")
            if not isinstance(tid, int) or isinstance(tid, bool):
                self.non_finite_inputs += 1
                continue
            if tid in seen_tracks:
                # Two records for one track on one frame. Refused outright: the schema
                # already forbids it, and accepting the second would double this player's
                # frame count and add a spurious displacement between the two boxes.
                self.duplicate_tracks += 1
                if R_DUPLICATE_TRACK not in reasons:
                    reasons.append(R_DUPLICATE_TRACK)
                continue
            seen_tracks.add(tid)
            if not self._box_usable(player):
                self.degenerate_boxes += 1
                if R_DEGENERATE_BOX not in reasons:
                    reasons.append(R_DEGENERATE_BOX)
                continue
            if player.get("is_player") is False and not self.policy.include_non_players:
                continue
            if self.identity_resolver is not None:
                pid = self.identity_resolver(fi, tid)
                if pid is None:
                    self.unassigned_observations += 1
                    continue
                if pid in seen_players:
                    # two tracks resolved to one player on one frame cannot both be them;
                    # the identity layer forbids it, and this refuses it if it ever happens
                    self.duplicate_tracks += 1
                    if R_DUPLICATE_TRACK not in reasons:
                        reasons.append(R_DUPLICATE_TRACK)
                    continue
                seen_players.add(pid)
                acc = self._persistent_accumulator(str(pid))
                acc.track_ids.add(int(tid))
            else:
                acc = self._accumulator(tid)
            acc.observe(fi, ts, shot_id, player, court_valid,
                        homography=((rec.get("court") or {}).get("homography_image_to_court")
                                    if court_valid else None))
            self.player_observations += 1
            observed.append(acc.analytics_player_id)

        if not court_valid:
            reasons.append(R_COURT_INVALID)
        if not self.badminton_semantics_permitted():
            reasons.append(R_DOMAIN_NON_BADMINTON
                           if self.domain_status() == DOMAIN_NON_BADMINTON
                           else R_DOMAIN_NOT_DECLARED)
        return self._frame_node(reasons, sorted(observed), court_valid)

    @staticmethod
    def _box_usable(player: dict) -> bool:
        b = player.get("bbox")
        if not isinstance(b, (list, tuple)) or len(b) != 4:
            return False
        if any(not _finite(v) for v in b):
            return False
        return b[2] > b[0] and b[3] > b[1]

    def _accumulator(self, local_track_id: int) -> _PlayerAccumulator:
        pid = analytics_player_id(self.video_id, local_track_id)
        acc = self.players.get(pid)
        if acc is not None:
            return acc
        cap = max(1, int(self.policy.max_tracked_players))
        while len(self.players) >= cap:
            # BOUNDED, AND THE LOSS IS COUNTED. A churn workload that mints thousands of
            # short-lived ids must not grow this map without the report saying that records
            # were dropped. Silently capping would publish an analytics set that claims to
            # cover the video and does not.
            self.players.popitem(last=False)
            self.evicted_players += 1
        acc = _PlayerAccumulator(pid, self.video_id, local_track_id, self.policy)
        self._attach_kinematics(acc)
        self.players[pid] = acc
        return acc

    def _persistent_accumulator(self, player_id: str) -> _PlayerAccumulator:
        pid = persistent_analytics_player_id(self.video_id, player_id)
        acc = self.players.get(pid)
        if acc is not None:
            return acc
        cap = max(1, int(self.policy.max_tracked_players))
        while len(self.players) >= cap:
            self.players.popitem(last=False)
            self.evicted_players += 1
        acc = _PlayerAccumulator(pid, self.video_id, None, self.policy, player_id=player_id)
        self._attach_kinematics(acc)
        self.players[pid] = acc
        return acc

    def _attach_kinematics(self, acc: _PlayerAccumulator) -> None:
        if self.policy.kinematic_validation:
            from src.components.kinematic_validity import KinematicValidator
            acc.kv = KinematicValidator(self.fps)

    # ---------------------------------------------------------------- per frame node
    def _frame_node(self, reasons: Sequence[str], observed: Sequence[str],
                    court_valid: bool) -> dict:
        codes = sorted(set(list(reasons) + [R_NOT_VALIDATED, R_NOT_A_PERFORMANCE_CLAIM,
                                            R_IDENTITY_LOCAL_ONLY]))
        for c in codes:
            if c not in REASON_CODES:
                raise PlayerPerformanceError(f"unknown reason code {c!r}")
        return {
            "schema_version": SCHEMA_VERSION,
            "policy_version": self.policy.policy_version,
            "status": ("OBSERVED" if self.policy.enabled and R_COMPONENT_FAILED not in codes
                       else "UNAVAILABLE"),
            "validation_status": NOT_VALIDATED,
            "domain_status": self.domain_status(),
            "identity_scope": IDENTITY_SCOPE_LOCAL,
            "global_player_analytics": GLOBAL_PLAYER_ANALYTICS,
            "court_status": "VALID" if court_valid else "INVALID",
            "observed_analytics_player_ids": list(observed),
            "observed_player_count": len(observed),
            "reason_codes": codes,
            "diagnostics": {
                "frames_seen": self.frames_seen,
                "tracked_players": len(self.players),
                "tracked_player_capacity": int(self.policy.max_tracked_players),
                "evicted_players": self.evicted_players,
                # The aggregate is produced by `finalize`, not per frame. Saying so here
                # stops a consumer reading an empty per-frame node as "no players".
                "aggregate_published_here": False,
            },
        }

    # ---------------------------------------------------------------- finalize
    def finalize(self) -> List[dict]:
        """
        One PLAYER_PERFORMANCE_RECORD per observed local track, ordered by
        `analytics_player_id`.

        Ordering is by id string, which is deterministic and independent of insertion
        order, dict iteration and object identity. Calling this twice returns byte-identical
        records: it reads accumulated state and writes none.
        """
        self.finalize_calls += 1
        return [self._record(self.players[k]) for k in sorted(self.players)]

    def _record(self, a: _PlayerAccumulator) -> dict:
        reasons: List[str] = [R_NOT_VALIDATED, R_NOT_A_PERFORMANCE_CLAIM,
                              (R_IDENTITY_PERSISTENT if a.player_id is not None
                               else R_IDENTITY_LOCAL_ONLY), R_QUANTISED]
        if a.spans_camera_cut:
            reasons.append(R_TRACK_SPANS_CUT)
        if a.predicted_only:
            reasons.append(R_PREDICTED_ONLY)
        if a.court_frames == 0:
            reasons.append(R_COURT_INVALID)
        elif a.court_frames < a.frames_observed:
            reasons.append(R_COURT_PARTIAL)
        if not self.badminton_semantics_permitted():
            reasons.append(R_DOMAIN_NON_BADMINTON
                           if self.domain_status() == DOMAIN_NON_BADMINTON
                           else R_DOMAIN_NOT_DECLARED)
        if self.fps is None:
            reasons.append(R_FPS_UNAVAILABLE)
        if not self.policy.intensity_available():
            reasons.append(R_INTENSITY_NOT_CALIBRATED)
        if a.pose_key_present == 0:
            reasons.append(R_POSE_UNAVAILABLE)
        reasons.append(R_EXPERIMENTAL_DISABLED)
        reasons.append(R_ATTRIBUTION_NOT_VALIDATED)

        groups = {
            "observation": self._observation(a),
            "movement": self._movement(a),
            "court_coverage": self._court_coverage(a),
            "movement_intensity": self._intensity(a),
            "pose_availability": self._pose(a),
            "tracking_quality": self._tracking_quality(a),
            "experimental_evidence": self._experimental(a),
        }
        codes = sorted(set(reasons))
        for c in codes:
            if c not in REASON_CODES:
                raise PlayerPerformanceError(f"unknown reason code {c!r}")
        out = {
            "schema_version": SCHEMA_VERSION,
            "policy_version": self.policy.policy_version,
            "analytics_player_id": a.analytics_player_id,
            "identity": self._identity(a),
            "domain": {
                "domain_status": self.domain_status(),
                "declaration": self.policy.domain_declaration,
                "declaration_provenance": DECLARATION_PROVENANCE,
                "badminton_semantics_permitted": self.badminton_semantics_permitted(),
                "why_not_inferred":
                    "court validity was measured as a domain discriminator and failed: the "
                    "football control validated on 1% of frames and real 1080p broadcast "
                    "badminton (video1_kff) on 2%. A signal that ranks real badminton "
                    "barely above football cannot decide this, so it is declared.",
            },
            **groups,
            "metric_summary": _summarise(groups),
            "provenance": self._provenance(a),
            "reason_codes": codes,
            **({"kinematic_validity": dict(
                a.kv.summary(), enabled=True,
                applies_to=["cumulative_court_distance_m", "mean_court_speed_mps",
                            "median_court_speed_mps", "p95_court_speed_mps",
                            "peak_court_speed_mps", "court_movement_duration_seconds",
                            "court_displacement_samples", "court_coverage"],
                note="INVALID / UNCERTAIN steps are excluded from every metric listed; "
                     "their raw values are kept here and nowhere else")}
               if a.kv is not None else {}),
            "validation_status": NOT_VALIDATED,
            # DELIBERATELY NULL. A wall-clock stamp would make two identical runs produce
            # different bytes, and determinism here is a requirement, not a convenience.
            "generated_at": None,
        }
        _assert_record_invariants(out)
        return out

    # ---------------------------------------------------------------- identity block
    def _identity(self, a: _PlayerAccumulator) -> dict:
        if a.player_id is not None:
            return {
                "global_player_id": None,
                "identity_scope": IDENTITY_SCOPE_PERSISTENT,
                "identity_status": IDENTITY_STATUS_NOT_GLOBAL,
                "source_clip": a.video_id,
                "player_id": a.player_id,
                "local_track_id": None,
                "track_ids": sorted(a.track_ids),
                "global_player_analytics": GLOBAL_PLAYER_ANALYTICS,
                "cross_shot_identity": UNAVAILABLE,
                "camera_shot_ids": list(a.camera_shots),
                "camera_shot_ids_truncated": a.camera_shots_truncated,
                "spans_camera_cut": a.spans_camera_cut,
                "identity_note":
                    "a persistent player within THIS video, resolved from tracklet segments "
                    "by the player identity layer (see the analysis `player_identity` block). "
                    "It never identifies the same person in another video.",
            }
        return {
            "global_player_id": None,
            "identity_scope": IDENTITY_SCOPE_LOCAL,
            "identity_status": IDENTITY_STATUS_NOT_GLOBAL,
            "source_clip": a.video_id,
            "local_track_id": a.local_track_id,
            "global_player_analytics": GLOBAL_PLAYER_ANALYTICS,
            "cross_shot_identity": UNAVAILABLE,
            "camera_shot_ids": list(a.camera_shots),
            "camera_shot_ids_truncated": a.camera_shots_truncated,
            "spans_camera_cut": a.spans_camera_cut,
            "identity_note":
                "a local tracker id. It does not persist across camera cuts and never "
                "identifies the same person in another video. Two records with the same "
                "local_track_id and different source_clip are different players.",
        }

    # ---------------------------------------------------------------- 6.1 visibility
    def _observation(self, a: _PlayerAccumulator) -> dict:
        n = a.frames_observed
        span = None
        if a.first_frame is not None and a.last_frame is not None:
            span = a.last_frame - a.first_frame + 1
        duration = None
        if a.first_timestamp is not None and a.last_timestamp is not None:
            duration = max(0.0, a.last_timestamp - a.first_timestamp)
        return {
            "frames_observed": metric(n, U_FRAMES, MEASURED),
            "observation_duration_seconds": (
                metric(_r(duration), U_SECONDS, MEASURED) if duration is not None
                else metric(None, U_SECONDS, MISSING, reason=R_NO_TIMESTAMPS)),
            "first_frame": (metric(a.first_frame, U_INDEX, MEASURED)
                            if a.first_frame is not None
                            else metric(None, U_INDEX, MISSING, reason=R_SPARSE_OBSERVATION)),
            "last_frame": (metric(a.last_frame, U_INDEX, MEASURED)
                           if a.last_frame is not None
                           else metric(None, U_INDEX, MISSING, reason=R_SPARSE_OBSERVATION)),
            # The fraction of the track's OWN span on which it was observed. Not a fraction
            # of the video: a track that existed for 40 of 54,000 frames and was visible
            # throughout was 100% visible while it existed, and dividing by the video would
            # report 0.0007 and call it a visibility problem.
            "visibility_fraction": (
                metric(_r(n / span), U_FRACTION, MEASURED,
                       note="observed frames divided by the track's own first-to-last "
                            "span, not by the video length")
                if span else metric(None, U_FRACTION, MISSING,
                                    reason=R_SPARSE_OBSERVATION)),
            "track_span_frames": (metric(span, U_FRAMES, MEASURED) if span
                                  else metric(None, U_FRAMES, MISSING,
                                              reason=R_SPARSE_OBSERVATION)),
            "tracking_gap_count": metric(a.gap_count, U_COUNT, MEASURED),
            "maximum_tracking_gap": metric(a.max_gap_frames, U_FRAMES, MEASURED),
            "track_fragment_count": metric(a.fragment_count, U_COUNT, MEASURED),
        }

    # ---------------------------------------------------------------- 6.2 movement
    def _movement(self, a: _PlayerAccumulator) -> dict:
        px = self._pixel_movement(a)
        px.update(self._court_movement(a))
        return px

    def _pixel_movement(self, a: _PlayerAccumulator) -> dict:
        have = a.pixel_speed_n > 0
        w = a.pixel_hist.width
        no_speed_reason = (R_SPARSE_OBSERVATION if not have else None)
        out = {
            "cumulative_pixel_distance": (
                metric(_r(a.pixel_distance), U_PIXELS, MEASURED,
                       note="summed over consecutive REAL observations of this track "
                            "within one camera shot; Kalman-predicted frames contribute "
                            "nothing")
                if (a.detected_frames + a.recovered_frames) > 1
                else metric(None, U_PIXELS, MISSING, reason=R_SPARSE_OBSERVATION)),
            "mean_pixel_speed": (metric(_r(a.pixel_speed_sum / a.pixel_speed_n), U_PX_PER_S,
                                        MEASURED)
                                 if have else metric(None, U_PX_PER_S, MISSING,
                                                     reason=no_speed_reason)),
            "median_pixel_speed": (
                metric(_r(a.pixel_hist.quantile(0.5)), U_PX_PER_S, MEASURED,
                       quantisation=w, note="lower edge of the containing histogram bin; the true median lies in [value, value + quantisation)")
                if have else metric(None, U_PX_PER_S, MISSING, reason=no_speed_reason)),
            "p95_pixel_speed": (
                metric(_r(a.pixel_hist.quantile(0.95)), U_PX_PER_S, MEASURED,
                       quantisation=w, note="lower edge of the containing histogram bin; the true p95 lies in [value, value + quantisation)")
                if have else metric(None, U_PX_PER_S, MISSING, reason=no_speed_reason)),
            "peak_pixel_speed": (metric(_r(a.pixel_speed_peak), U_PX_PER_S, MEASURED,
                                        note="exact, not quantised")
                                 if have else metric(None, U_PX_PER_S, MISSING,
                                                     reason=no_speed_reason)),
            "movement_duration_seconds": (metric(_r(a.movement_seconds), U_SECONDS, MEASURED)
                                          if have else metric(None, U_SECONDS, MISSING,
                                                              reason=no_speed_reason)),
            "displacement_samples": metric(a.pixel_speed_n, U_COUNT, MEASURED),
            "segments_excluded_long_gap": metric(a.segments_skipped_gap, U_COUNT, MEASURED),
            "segments_excluded_camera_cut": metric(a.segments_skipped_cut, U_COUNT, MEASURED),
            "speed_histogram_overflow": metric(a.pixel_hist.overflow, U_COUNT, MEASURED),
        }
        return out

    def _court_movement(self, a: _PlayerAccumulator) -> dict:
        """Court-normalised movement. Emitted only from a validated homography."""
        reason, blocked = self._court_block_reason(a)
        if blocked:
            return {
                "cumulative_court_distance_m": metric(None, U_METERS, UNAVAILABLE,
                                                      reason=reason),
                "mean_court_speed_mps": metric(None, U_M_PER_S, UNAVAILABLE, reason=reason),
                "median_court_speed_mps": metric(None, U_M_PER_S, UNAVAILABLE,
                                                 reason=reason),
                "p95_court_speed_mps": metric(None, U_M_PER_S, UNAVAILABLE, reason=reason),
                "peak_court_speed_mps": metric(None, U_M_PER_S, UNAVAILABLE, reason=reason),
                "court_movement_duration_seconds": metric(None, U_SECONDS, UNAVAILABLE,
                                                          reason=reason),
                "court_displacement_samples": metric(None, U_COUNT, UNAVAILABLE,
                                                     reason=reason),
                "court_speed_samples_above_human_sprint_record": metric(
                    None, U_COUNT, UNAVAILABLE, reason=reason),
            }
        have = a.court_speed_n > 0
        w = a.court_hist.width
        if a.kv is not None:
            return self._court_movement_validated(a)
        return {
            "cumulative_court_distance_m": (
                metric(_r(a.court_distance), U_METERS, MEASURED)
                if a.court_frames > 1 else metric(None, U_METERS, MISSING,
                                                  reason=R_SPARSE_OBSERVATION)),
            "mean_court_speed_mps": (
                metric(_r(a.court_speed_sum / a.court_speed_n), U_M_PER_S, MEASURED)
                if have else metric(None, U_M_PER_S, MISSING, reason=R_SPARSE_OBSERVATION)),
            "median_court_speed_mps": (
                metric(_r(a.court_hist.quantile(0.5)), U_M_PER_S, MEASURED, quantisation=w)
                if have else metric(None, U_M_PER_S, MISSING, reason=R_SPARSE_OBSERVATION)),
            "p95_court_speed_mps": (
                metric(_r(a.court_hist.quantile(0.95)), U_M_PER_S, MEASURED, quantisation=w)
                if have else metric(None, U_M_PER_S, MISSING, reason=R_SPARSE_OBSERVATION)),
            "peak_court_speed_mps": (
                metric(_r(a.court_speed_peak), U_M_PER_S, MEASURED,
                       note="exact, and a SINGLE-SAMPLE maximum. It is the most "
                            "artifact-sensitive number in this record: one box jump "
                            "between two frames sets it. Read it next to "
                            "court_speed_samples_above_human_sprint_record before quoting "
                            "it as athletic performance.")
                if have else metric(None, U_M_PER_S, MISSING, reason=R_SPARSE_OBSERVATION)),
            "court_speed_samples_above_human_sprint_record": metric(
                a.court_speed_above_human_record, U_COUNT, MEASURED,
                note=f"samples faster than {HUMAN_SPRINT_RECORD_M_PER_S} m/s, the fastest "
                     f"speed any human has been recorded running. A non-zero count means "
                     f"the speed distribution contains tracker artifacts. NOTHING is "
                     f"filtered on this: the reference is an external published constant "
                     f"used only to count."),
            "court_movement_duration_seconds": (
                metric(_r(a.court_movement_seconds), U_SECONDS, MEASURED)
                if have else metric(None, U_SECONDS, MISSING, reason=R_SPARSE_OBSERVATION)),
            "court_displacement_samples": metric(a.court_speed_n, U_COUNT, MEASURED),
        }

    def _court_movement_validated(self, a: _PlayerAccumulator) -> dict:
        """
        Court movement behind the kinematic validity layer. Distance and duration: VALID
        steps. Speed statistics (mean, median, p95, peak): the TWO-STEP SUSTAINED series of
        player-dominated VALID steps, all four from that one series.

        WHY NOT THE SINGLE-STEP SPEEDS. On the published clips 37-46% of VALID steps are
        fit-dominated (the court fit moved more than the player's foot) and many high single
        steps are isolated one-frame spikes: one track had a single-step p95 of 8.75 m/s with
        a sustained maximum of 3.76 m/s. A peak on the sustained series next to quantiles on
        the single-step series put a quantile above the maximum, which the record invariant
        rightly refuses. The single-step figures stay in `kinematic_validity`.
        """
        if (a.sustained_peak is None) != (a.kv.sustained_peak is None) or (
                a.sustained_peak is not None
                and abs(a.sustained_peak - a.kv.sustained_peak) > 1e-9):
            raise PlayerPerformanceError(
                f"sustained peak {a.sustained_peak} disagrees with the kinematic validator's "
                f"{a.kv.sustained_peak}: the two implementations of the rule diverged")
        have = a.sustained_n > 0
        w = a.sustained_hist.width
        basis = ("two-step sustained speed, min(v[i-1], v[i]) over consecutive "
                 "player-dominated VALID steps (src/components/kinematic_validity.py)")
        sparse = metric(None, U_M_PER_S, MISSING, reason=R_SPARSE_OBSERVATION)
        return {
            "cumulative_court_distance_m": (
                metric(_r(a.court_distance), U_METERS, MEASURED, note="VALID steps only")
                if a.court_frames > 1 else metric(None, U_METERS, MISSING,
                                                  reason=R_SPARSE_OBSERVATION)),
            "mean_court_speed_mps": (
                metric(_r(a.sustained_sum / a.sustained_n), U_M_PER_S, MEASURED, note=basis)
                if have else dict(sparse)),
            "median_court_speed_mps": (
                metric(_r(a.sustained_hist.quantile(0.5)), U_M_PER_S, MEASURED,
                       quantisation=w, note=basis) if have else dict(sparse)),
            "p95_court_speed_mps": (
                metric(_r(a.sustained_hist.quantile(0.95)), U_M_PER_S, MEASURED,
                       quantisation=w, note=basis) if have else dict(sparse)),
            "peak_court_speed_mps": (
                metric(_r(a.sustained_peak), U_M_PER_S, MEASURED,
                       note=basis + ": a single-frame spike or a step where the court fit "
                                    "moved more than the player cannot set it. The "
                                    "single-step valid peak is in kinematic_validity.")
                if have else dict(sparse)),
            "court_speed_samples_above_human_sprint_record": metric(
                a.court_speed_above_human_record, U_COUNT, MEASURED,
                note=f"RAW steps faster than {HUMAN_SPRINT_RECORD_M_PER_S} m/s (counted before "
                     f"validation; every one of them is excluded from the speed cells)"),
            "court_movement_duration_seconds": (
                metric(_r(a.court_movement_seconds), U_SECONDS, MEASURED)
                if a.court_speed_n > 0 else metric(None, U_SECONDS, MISSING,
                                                   reason=R_SPARSE_OBSERVATION)),
            "court_displacement_samples": metric(a.court_speed_n, U_COUNT, MEASURED,
                                                 note="VALID steps"),
            **self._kinematic_cells(a),
        }

    def _kinematic_cells(self, a: _PlayerAccumulator) -> dict:
        """Step counts of the kinematic validity layer (only when it ran). The speed and
        distance cells above are then VALID steps only; raw values live in the record's
        `kinematic_validity` block, never in a speed cell."""
        if a.kv is None:
            return {}
        c = a.kv.counts
        note = "court steps classified by src/components/kinematic_validity.py"
        return {"court_steps_valid": metric(c["VALID"], U_COUNT, MEASURED, note=note),
                "court_steps_invalid": metric(c["INVALID"], U_COUNT, MEASURED, note=note),
                "court_steps_uncertain": metric(c["UNCERTAIN"], U_COUNT, MEASURED, note=note),
                "court_steps_fit_dominated": metric(
                    a.kv.fit_dominated_steps, U_COUNT, MEASURED,
                    note="VALID steps on which the court fit moved more than the player's "
                         "foot; they end a sustained run"),
                "court_speed_samples_sustained": metric(
                    a.sustained_n, U_COUNT, MEASURED,
                    note="samples of the two-step sustained series the speed cells use")}

    def _court_block_reason(self, a: _PlayerAccumulator) -> Tuple[Optional[str], bool]:
        """
        Why court-dependent metrics are withheld, or None if they are not.

        The domain check comes FIRST. A football clip whose court model happened to fit on
        three frames would otherwise publish a court coverage map, and that map would be
        badminton court semantics applied to something that is not a badminton court.
        """
        if not self.badminton_semantics_permitted():
            return (R_DOMAIN_NON_BADMINTON
                    if self.domain_status() == DOMAIN_NON_BADMINTON
                    else R_DOMAIN_NOT_DECLARED), True
        if a.court_frames == 0:
            return R_COURT_INVALID, True
        return None, False

    # ---------------------------------------------------------------- 6.3 coverage
    def _court_coverage(self, a: _PlayerAccumulator) -> dict:
        reason, blocked = self._court_block_reason(a)
        cols = max(1, int(self.policy.court_grid_cols))
        rows = max(1, int(self.policy.court_grid_rows))
        cells = cols * rows
        if blocked:
            return {
                "court_valid_frames": metric(a.court_frames, U_FRAMES, MEASURED,
                                             note="frames on which a homography validated; "
                                                  "reported even when the coverage map is "
                                                  "withheld, so the withholding is visible"),
                "occupied_cells": metric(None, U_CELLS, UNAVAILABLE, reason=reason),
                "grid_cells": metric(cells, U_CELLS, MEASURED),
                "coverage_fraction": metric(None, U_FRACTION, UNAVAILABLE, reason=reason),
                "mean_court_position": metric(None, U_METERS, UNAVAILABLE, reason=reason),
                "court_position_variance": metric(None, U_M2, UNAVAILABLE, reason=reason),
                "position_density": metric(None, U_NONE, UNAVAILABLE, reason=reason),
                "time_by_court_region": metric(None, U_SECONDS, UNAVAILABLE, reason=reason),
                "region_definition": metric(None, U_NONE, UNAVAILABLE, reason=reason),
            }
        occupied = sum(1 for c in a.grid if c)
        n = a.court_frames
        mx, my = a.cx_sum / n, a.cy_sum / n
        vx = max(0.0, a.cx2_sum / n - mx * mx)
        vy = max(0.0, a.cy2_sum / n - my * my)
        # Region time needs a frame rate; without one the OCCUPANCY COUNTS still stand.
        if self.fps:
            region_time = {k: _r(v / self.fps) for k, v in a.region_frames.items()}
            region_cell = metric(region_time, U_SECONDS, MEASURED,
                                 note="seconds are frames divided by the source frame rate")
        else:
            region_cell = metric(None, U_SECONDS, UNAVAILABLE, reason=R_FPS_UNAVAILABLE)
        return {
            "court_valid_frames": metric(a.court_frames, U_FRAMES, MEASURED),
            "occupied_cells": metric(occupied, U_CELLS, MEASURED),
            "grid_cells": metric(cells, U_CELLS, MEASURED),
            "coverage_fraction": metric(_r(occupied / cells), U_FRACTION, MEASURED),
            "mean_court_position": metric({"x": _r(mx), "y": _r(my)}, U_METERS, MEASURED),
            "court_position_variance": metric({"x": _r(vx), "y": _r(vy)}, U_M2, MEASURED),
            "position_density": metric(
                {"cells_occupied": occupied, "frames": n,
                 "frames_per_occupied_cell": _r(n / occupied) if occupied else 0.0},
                U_NONE, MEASURED),
            "frames_by_court_region": metric(dict(a.region_frames), U_FRAMES, MEASURED),
            "time_by_court_region": region_cell,
            "region_definition": metric(
                "GEOMETRIC_ONLY: halves named by coordinate, depth measured from the net "
                "within the player's own half, lateral thirds of the court width. No "
                "attacking, defensive or tactical meaning is claimed or derivable.",
                U_NONE, MEASURED),
        }

    # ---------------------------------------------------------------- 6.4 intensity
    def _intensity(self, a: _PlayerAccumulator) -> dict:
        """
        Descriptive only, and OFF unless thresholds were configured.

        The thresholds ship null on purpose. Fitting "stationary" and "burst" to this
        dataset and then reporting intensity against them would be measuring the thresholds,
        not the players. With them null every cell here is UNAVAILABLE and the speed
        distribution in `movement` is the descriptive alternative the brief allows.
        """
        if not self.policy.intensity_available():
            r = R_INTENSITY_NOT_CALIBRATED
            return {
                "stationary_fraction": metric(None, U_FRACTION, UNAVAILABLE, reason=r),
                "moving_fraction": metric(None, U_FRACTION, UNAVAILABLE, reason=r),
                "movement_burst_count": metric(None, U_COUNT, UNAVAILABLE, reason=r),
                "high_velocity_intervals": metric(None, U_COUNT, UNAVAILABLE, reason=r),
                "thresholds": metric(None, U_NONE, UNAVAILABLE, reason=r),
            }
        total = a.stationary_frames + a.moving_frames
        return {
            "stationary_fraction": (metric(_r(a.stationary_frames / total), U_FRACTION,
                                           MEASURED)
                                    if total else metric(None, U_FRACTION, MISSING,
                                                         reason=R_SPARSE_OBSERVATION)),
            "moving_fraction": (metric(_r(a.moving_frames / total), U_FRACTION, MEASURED)
                                if total else metric(None, U_FRACTION, MISSING,
                                                     reason=R_SPARSE_OBSERVATION)),
            "movement_burst_count": metric(a.burst_count, U_COUNT, MEASURED),
            "high_velocity_intervals": metric(a.burst_count, U_COUNT, MEASURED,
                                              note="the same intervals as "
                                                   "movement_burst_count, named for the "
                                                   "descriptive reading"),
            "thresholds": metric(
                {"stationary_speed_px_per_s": self.policy.stationary_speed_px_per_s,
                 "burst_speed_px_per_s": self.policy.burst_speed_px_per_s,
                 "minimum_burst_duration_seconds":
                     self.policy.minimum_burst_duration_seconds},
                U_NONE, MEASURED,
                note="supplied by configuration. These describe pixel speed and carry no "
                     "athletic meaning; nothing here calibrated them."),
        }

    # ---------------------------------------------------------------- 6.5 pose
    def _pose(self, a: _PlayerAccumulator) -> dict:
        if a.pose_key_present == 0:
            r = R_POSE_UNAVAILABLE
            return {
                "pose_available_fraction": metric(None, U_FRACTION, UNAVAILABLE, reason=r),
                "pose_low_fraction": metric(None, U_FRACTION, UNAVAILABLE, reason=r),
                "keypoint_availability": metric(None, U_FRACTION, UNAVAILABLE, reason=r),
                "pose_continuity": metric(None, U_COUNT, UNAVAILABLE, reason=r),
                "pose_frames": metric(0, U_FRAMES, MEASURED,
                                      note="frames on which a pose key was present at all"),
            }
        n = a.pose_key_present
        return {
            "pose_available_fraction": metric(_r(a.pose_with_keypoints / n), U_FRACTION,
                                              MEASURED),
            "pose_low_fraction": metric(_r(a.pose_low / n), U_FRACTION, MEASURED),
            "keypoint_availability": (
                metric(_r(a.keypoint_available_sum / a.keypoint_frames), U_FRACTION,
                       MEASURED,
                       note="mean fraction of keypoints emitted with a positive "
                            "confidence. Not a quality threshold: it says the model "
                            "produced a point, not that the point is correct.")
                if a.keypoint_frames else metric(None, U_FRACTION, MISSING,
                                                 reason=R_SPARSE_OBSERVATION)),
            "pose_continuity": metric(a.pose_runs, U_COUNT, MEASURED,
                                      note="number of contiguous runs of frames with "
                                           "keypoints; 1 means unbroken"),
            "pose_frames": metric(n, U_FRAMES, MEASURED),
            "pose_graded_frames": metric(a.pose_graded, U_FRAMES, MEASURED),
            "pose_missing_frames": metric(a.pose_missing, U_FRAMES, MEASURED),
            "pose_not_attempted_frames": metric(a.pose_not_attempted, U_FRAMES, MEASURED),
            "technique_quality": metric(
                None, U_NONE, UNAVAILABLE,
                reason=R_NOT_A_PERFORMANCE_CLAIM,
                note="fatigue, balance, injury and technique are not derivable from pose "
                     "availability. Wrists are the weakest joint in this model's measured "
                     "accuracy, and no validated method infers any of these."),
        }

    # ---------------------------------------------------------------- 6.6 track quality
    def _tracking_quality(self, a: _PlayerAccumulator) -> dict:
        n = a.frames_observed
        real = a.detected_frames + a.recovered_frames
        return {
            "track_duration_seconds": (
                metric(_r(max(0.0, (a.last_timestamp or 0.0) - (a.first_timestamp or 0.0))),
                       U_SECONDS, MEASURED)
                if a.first_timestamp is not None
                else metric(None, U_SECONDS, MISSING, reason=R_NO_TIMESTAMPS)),
            "track_duration_frames": metric(n, U_FRAMES, MEASURED),
            "gap_count": metric(a.gap_count, U_COUNT, MEASURED),
            "maximum_gap_frames": metric(a.max_gap_frames, U_FRAMES, MEASURED),
            "predicted_frame_fraction": (metric(_r(a.predicted_frames / n), U_FRACTION,
                                                MEASURED)
                                         if n else metric(None, U_FRACTION, MISSING,
                                                          reason=R_SPARSE_OBSERVATION)),
            "observed_frame_fraction": (metric(_r(real / n), U_FRACTION, MEASURED)
                                        if n else metric(None, U_FRACTION, MISSING,
                                                         reason=R_SPARSE_OBSERVATION)),
            "detected_frames": metric(a.detected_frames, U_FRAMES, MEASURED),
            "recovered_frames": metric(a.recovered_frames, U_FRAMES, MEASURED),
            "predicted_frames": metric(a.predicted_frames, U_FRAMES, MEASURED),
            "confirmed_frames": metric(a.confirmed_frames, U_FRAMES, MEASURED),
            "fragmentation": metric(a.fragment_count, U_COUNT, MEASURED),
            "identity_scope": metric(IDENTITY_SCOPE_LOCAL, U_NONE, MEASURED),
            "spans_camera_cut": metric(a.spans_camera_cut, U_NONE, MEASURED),
            "diagnostic_note": metric(
                "track quality is evidence ABOUT the measurement, not player performance. "
                "A fragmented track describes the tracker, not the athlete.",
                U_NONE, MEASURED),
        }

    # ---------------------------------------------------------------- 7 experimental
    def _experimental(self, a: _PlayerAccumulator) -> dict:
        """
        Experimental upstream evidence, quarantined in its own block and never promoted.

        Every layer that could feed this ships DISABLED, so in the shipped configuration
        every cell here is UNAVAILABLE. Crucially UNAVAILABLE, not zero: "the contact layer
        did not run" and "this player made no contact" are different facts, and only one of
        them is true.
        """
        r = R_EXPERIMENTAL_DISABLED
        out = {
            "contact_event_candidates": metric(None, U_COUNT, UNAVAILABLE, reason=r,
                                               source="temporal_contact_event_segmentation"),
            "attributed_contact_candidates": metric(
                None, U_COUNT, UNAVAILABLE, reason=r, source="contact_event_attribution"),
            "racket_association_frames": (
                metric(a.experimental_racket_association, U_FRAMES, CANDIDATE,
                       source="racket_association",
                       note="frames on which the experimental racket association layer "
                            "attached a racket to this track. NOT_VALIDATED evidence.")
                if a.experimental_racket_association
                else metric(None, U_FRAMES, UNAVAILABLE, reason=r,
                            source="racket_association")),
            "pose_gate_high_frames": (
                metric(a.experimental_pose_gate_high, U_FRAMES, MEASURED,
                       source="pose_quality_gate",
                       note="the pose quality gate is PROMOTED, so this is a measured "
                            "count. It is a statement about pose quality, not performance.")
                if a.pose_key_present
                else metric(None, U_FRAMES, UNAVAILABLE, reason=R_POSE_UNAVAILABLE,
                            source="pose_quality_gate")),
            # THE BRIEF'S OWN FIELD NAME, kept verbatim so the contract is unambiguous.
            # Its invariant is enforced below: it can never carry a number in this build.
            "confirmed_player_contact_count": metric(
                None, U_COUNT, UNAVAILABLE, reason=R_ATTRIBUTION_NOT_VALIDATED,
                source="contact_event_attribution",
                note="contact attribution is NOT validated, so no per-player contact count "
                     "exists. This is UNAVAILABLE, not zero."),
            "experimental_note": metric(
                "candidate counts from experimental layers are NOT player statistics. "
                "'12 contact candidates' is not '12 hits': neither the contact detection "
                "nor the attribution that would say whose hit it was has been validated.",
                U_NONE, MEASURED),
        }
        return out

    # ---------------------------------------------------------------- 17 provenance
    def _provenance(self, a: _PlayerAccumulator) -> dict:
        court_status = "VALID_ON_SOME_FRAMES" if a.court_frames else "INVALID"
        if a.court_frames == a.frames_observed and a.frames_observed:
            court_status = "VALID"
        return {
            "source_clip": a.video_id,
            "analytics_player_id": a.analytics_player_id,
            "local_track_id": a.local_track_id,
            "player_id": a.player_id,
            "track_ids": sorted(a.track_ids) if a.player_id is not None else None,
            "frame_range": [a.first_frame, a.last_frame],
            "frames_observed": a.frames_observed,
            "court_valid_frames": a.court_frames,
            "court_status": court_status,
            "coordinate_spaces": {
                "movement_pixel": SPACE_PIXELS,
                "movement_court": SPACE_COURT if a.court_frames else SPACE_NONE,
                "coverage": SPACE_COURT if a.court_frames else SPACE_NONE,
            },
            "source_frame_rate": self.fps,
            "upstream_sources": sorted({
                "player_tracking", "court_geometry",
                *(["pose_estimation"] if a.pose_key_present else []),
            }),
            "measurement_class": "DIRECTLY_MEASURED_FROM_ENABLED_PERCEPTION_OUTPUTS",
            "experimental_sources_consumed": [],
            "validated_sources_consumed": [],
            "no_validated_contact_claim":
                "no field in this record asserts a contact, a shot or a hit. The "
                "experimental block carries candidate counts only, and they are marked "
                "UNAVAILABLE or CANDIDATE, never VALIDATED.",
            "policy_evidence_class": dict(AnalyticsPolicy.EVIDENCE_CLASS),
        }

    # ---------------------------------------------------------------- comparison
    def compare_players(self, a_id: str, b_id: str,
                        records: Optional[Sequence[dict]] = None) -> dict:
        """
        Read-only metric-by-metric comparison of two players in ONE clip.

        Refuses across clips by raising: a cross-video comparison is not a NOT_COMPARABLE
        result to be reported, it is a request that should never have been made, and
        answering it with a tidy verdict would legitimise the question.
        """
        recs = list(records) if records is not None else self.finalize()
        by_id = {r["analytics_player_id"]: r for r in recs}
        return compare_records(by_id.get(a_id), by_id.get(b_id), a_id, b_id)

    # ---------------------------------------------------------------- stats
    def stats(self) -> dict:
        tracked = list(self.players.values())
        return {
            "policy_version": self.policy.policy_version,
            "schema_version": SCHEMA_VERSION,
            "metric_correctness": "NOT_MEASURED",
            "accuracy_note":
                "no metric in this layer has been validated against ground truth. There is "
                "no annotated distance, no annotated speed and no annotated court position "
                "in this repository, so every number below describes what the layer "
                "COMPUTED, not whether it is right.",
            "domain_status": self.domain_status(),
            "badminton_semantics_permitted": self.badminton_semantics_permitted(),
            "frames_seen": int(self.frames_seen),
            "records_emitted": int(self.records_emitted),
            "player_observations": int(self.player_observations),
            "tracked_players": len(self.players),
            "tracked_player_capacity": int(self.policy.max_tracked_players),
            "players_bounded": len(self.players) <= int(self.policy.max_tracked_players),
            "evicted_players": int(self.evicted_players),
            "players_evicted_note":
                "an eviction means the analytics set no longer covers the whole video. It "
                "is counted rather than silent so a churn workload cannot quietly truncate "
                "the report.",
            "tracks_spanning_camera_cut": sum(1 for a in tracked if a.spans_camera_cut),
            "predicted_only_tracks": sum(1 for a in tracked if a.predicted_only),
            "out_of_order_frames": int(self.out_of_order),
            "duplicate_frames": int(self.duplicate_frames),
            "duplicate_tracks": int(self.duplicate_tracks),
            "degenerate_boxes": int(self.degenerate_boxes),
            "non_finite_inputs": int(self.non_finite_inputs),
            "analytics_failures": int(self.failures),
            "scope_violations": int(self.scope_violations),
            "finalize_calls": int(self.finalize_calls),
            "reason_counts": {k: int(v) for k, v in sorted(self.reason_counts.items())},
            "source_frame_rate": self.fps,
            # Claims this layer does not make, counted so the zero is visible rather than
            # merely asserted in prose.
            "global_player_ids_emitted": 0,
            "validated_metrics_emitted": 0,
            "shot_counts_emitted": 0,
            "hit_counts_emitted": 0,
            "points_emitted": 0,
            "winners_emitted": 0,
            "skill_ratings_emitted": 0,
            "player_rankings_emitted": 0,
        }


# ==================================================================== helpers
def analytics_player_id(video_id: str, local_track_id: int) -> str:
    """
    The scoped id. The VIDEO IS IN THE KEY, which is what makes a cross-video collision
    impossible rather than merely unlikely: `track_17` from two clips are two different
    strings, so no map can ever merge them.
    """
    return f"{video_id}:track_{int(local_track_id)}"


def persistent_analytics_player_id(video_id: str, player_id: str) -> str:
    """The persistent-player id: still clip-scoped, so two videos can never share one."""
    return f"{video_id}:player_{player_id}"


def parse_analytics_player_id(pid: str) -> Tuple[str, int]:
    """Inverse of the above. Raises rather than guessing at a malformed id."""
    if not isinstance(pid, str) or ":track_" not in pid:
        raise PlayerPerformanceError(f"not an analytics_player_id: {pid!r}")
    clip, _, tail = pid.rpartition(":track_")
    try:
        return clip, int(tail)
    except ValueError:
        raise PlayerPerformanceError(f"not an analytics_player_id: {pid!r}") from None


def _summarise(groups: Dict[str, dict]) -> dict:
    """
    Count every cell by evidence state, DERIVED from the tree rather than maintained.

    A hand-kept tally is a second source of truth that drifts; this one cannot disagree with
    the record it summarises because it is computed from it.
    """
    counts = collections.Counter()
    total = 0
    for g in groups.values():
        for cell in g.values():
            if isinstance(cell, dict) and "status" in cell:
                counts[cell["status"]] += 1
                total += 1
    return {
        "measured_count": int(counts[MEASURED]),
        "validated_count": int(counts[VALIDATED]),
        "candidate_count": int(counts[CANDIDATE]),
        "ambiguous_count": int(counts[AMBIGUOUS]),
        "missing_count": int(counts[MISSING]),
        "unavailable_count": int(counts[UNAVAILABLE]),
        "not_validated_count": int(counts[NOT_VALIDATED]),
        "total_metrics": int(total),
    }


def _assert_record_invariants(rec: dict) -> None:
    """
    The invariants that make an unsafe record impossible to publish rather than merely
    unlikely. Checked in the layer, and again in the schema at the serialisation boundary.
    """
    if rec["identity"]["global_player_id"] is not None:
        raise PlayerPerformanceError(
            "global_player_id must be null: cross-shot identity is unmeasured")
    if rec["identity"]["identity_scope"] not in IDENTITY_SCOPES:
        raise PlayerPerformanceError("identity_scope must be LOCAL_TRACK or "
                                     "PERSISTENT_PLAYER")
    if rec["validation_status"] != NOT_VALIDATED:
        raise PlayerPerformanceError("validation_status must remain NOT_VALIDATED")
    if rec["metric_summary"]["validated_count"] != 0:
        raise PlayerPerformanceError(
            "a VALIDATED metric was published, but VALIDATED_SOURCES is empty")
    if rec["generated_at"] is not None:
        raise PlayerPerformanceError(
            "generated_at must be null - a wall clock makes two identical runs differ")
    contact = rec["experimental_evidence"].get("confirmed_player_contact_count", {})
    if contact.get("value") is not None or contact.get("status") != UNAVAILABLE:
        raise PlayerPerformanceError(
            "confirmed_player_contact_count must stay UNAVAILABLE with a null value while "
            "contact attribution is not validated")
    for group in METRIC_GROUPS:
        for name, cell in rec[group].items():
            if not isinstance(cell, dict) or "status" not in cell:
                raise PlayerPerformanceError(f"{group}.{name} is not a metric cell")
            if cell["status"] not in VALUE_BEARING_STATES and cell["value"] is not None:
                raise PlayerPerformanceError(
                    f"{group}.{name} is {cell['status']} but carries a value")
    # A QUANTISED QUANTILE MUST NOT EXCEED THE EXACT PEAK. This started as a real defect:
    # the histogram first reported the UPPER edge of the containing bin, which put a median
    # of 75 px/s next to a peak of 60 px/s on a constant-speed fixture. The rule is checked
    # rather than merely fixed, so a future change to the bin arithmetic cannot reintroduce
    # a median above the maximum.
    for quant, peak in (("median_pixel_speed", "peak_pixel_speed"),
                        ("p95_pixel_speed", "peak_pixel_speed"),
                        ("median_court_speed_mps", "peak_court_speed_mps"),
                        ("p95_court_speed_mps", "peak_court_speed_mps")):
        qv = rec["movement"].get(quant, {}).get("value")
        pv = rec["movement"].get(peak, {}).get("value")
        if isinstance(qv, (int, float)) and isinstance(pv, (int, float)) and qv > pv:
            raise PlayerPerformanceError(
                f"movement.{quant} ({qv}) exceeds movement.{peak} ({pv}) - a quantile "
                f"above the maximum is a binning error, not a measurement")


# ==================================================================== comparison engine
def compare_records(a: Optional[dict], b: Optional[dict], a_id: str = "",
                    b_id: str = "") -> dict:
    """
    Compare two PLAYER_PERFORMANCE_RECORDs, metric by metric.

    NO RANKING. Every outcome is a statement about two numbers - HIGHER, TIE, or
    NOT_COMPARABLE - and the record says explicitly that higher is not better. Ranking two
    players requires a validated evaluation policy that defines what "better" means for
    badminton, and no such policy exists.
    """
    if a is None or b is None:
        missing = [i for i, r in ((a_id, a), (b_id, b)) if r is None]
        return {
            "comparison_scope": COMPARISON_SCOPE_CLIP,
            "player_a": a_id, "player_b": b_id,
            "comparison_status": CMP_NOT_COMPARABLE,
            "reason": f"no analytics record for {missing}",
            "comparisons": [],
            "validation_status": NOT_VALIDATED,
        }
    clip_a = a["identity"]["source_clip"]
    clip_b = b["identity"]["source_clip"]
    if clip_a != clip_b:
        raise AnalyticsScopeError(
            f"refusing to compare {a['analytics_player_id']!r} with "
            f"{b['analytics_player_id']!r}: they belong to different clips ({clip_a!r} vs "
            f"{clip_b!r}). Track identities are local, so these are not known to be "
            f"different people or the same person - the comparison has no meaning, and "
            f"returning NOT_COMPARABLE would imply the question was well formed.")
    if a["identity"]["identity_scope"] != b["identity"]["identity_scope"]:
        raise AnalyticsScopeError(
            "refusing to compare records with different identity scopes")

    rows: List[dict] = []
    for group in METRIC_GROUPS:
        for name in sorted(set(a[group]) & set(b[group])):
            ca, cb = a[group][name], b[group][name]
            rows.append(_compare_cell(group, name, ca, cb))
    return {
        "comparison_scope": COMPARISON_SCOPE_CLIP,
        "source_clip": clip_a,
        "player_a": a["analytics_player_id"],
        "player_b": b["analytics_player_id"],
        "observation_a": {
            "frames_observed": a["observation"]["frames_observed"]["value"],
            "frame_range": a["provenance"]["frame_range"]},
        "observation_b": {
            "frames_observed": b["observation"]["frames_observed"]["value"],
            "frame_range": b["provenance"]["frame_range"]},
        "comparable_count": sum(1 for r in rows
                                if r["comparison_status"] != CMP_NOT_COMPARABLE),
        "not_comparable_count": sum(1 for r in rows
                                    if r["comparison_status"] == CMP_NOT_COMPARABLE),
        "comparisons": rows,
        "validation_status": NOT_VALIDATED,
        "ranking": None,
        "why_no_ranking":
            "HIGHER is a fact about two numbers. BETTER is a judgement that needs a "
            "validated performance evaluation policy to mean anything, and none exists. "
            "Covering more pixels is not playing better badminton, and the observation "
            "windows above may differ in length.",
        "comparability_note":
            "two players observed over different frame ranges are not directly comparable "
            "on cumulative metrics. The observation blocks are published so a consumer can "
            "see the windows rather than assume they match.",
    }


def _compare_cell(group: str, name: str, ca: dict, cb: dict) -> dict:
    """One metric. NOT_COMPARABLE unless both sides are value-bearing and share a unit."""
    row = {
        "metric": name, "group": group,
        "player_a": {"value": ca.get("value"), "unit": ca.get("unit"),
                     "status": ca.get("status")},
        "player_b": {"value": cb.get("value"), "unit": cb.get("unit"),
                     "status": cb.get("status")},
    }
    if ca.get("status") not in VALUE_BEARING_STATES \
            or cb.get("status") not in VALUE_BEARING_STATES:
        row["comparison_status"] = CMP_NOT_COMPARABLE
        row["reason"] = "one or both sides carry no value"
        return row
    if ca.get("unit") != cb.get("unit"):
        row["comparison_status"] = CMP_NOT_COMPARABLE
        row["reason"] = f"incompatible units: {ca.get('unit')} vs {cb.get('unit')}"
        return row
    va, vb = ca.get("value"), cb.get("value")
    if not isinstance(va, (int, float)) or not isinstance(vb, (int, float)) \
            or isinstance(va, bool) or isinstance(vb, bool):
        row["comparison_status"] = CMP_NOT_COMPARABLE
        row["reason"] = "not a scalar metric"
        return row
    # EXACT equality is a TIE. No epsilon: a tolerance would be an invented threshold, and
    # both values come from the same code path on the same inputs, so bit equality is
    # meaningful here rather than accidental.
    if va == vb:
        row["comparison_status"] = CMP_TIE
    else:
        row["comparison_status"] = CMP_A_HIGHER if va > vb else CMP_B_HIGHER
    row["difference"] = _r(va - vb)
    row["higher_is_not_better"] = True
    return row


# ==================================================================== disabled record
def empty_record() -> dict:
    """The per-frame node a disabled layer publishes. Constructed, never hand-written."""
    return PlayerPerformanceAnalytics({}).observe(
        {"frame_index": 0, "timestamp_seconds": 0.0})
