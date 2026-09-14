"""
TEMPORAL CONTACT EVENT SEGMENTATION.

THE ONE QUESTION THIS ANSWERS
    "Which frame-level contact OBSERVATIONS belong to the same temporal incident, when does
    that incident start, peak and end, how much evidence supports it, and does the evidence
    agree with itself?"

THE QUESTION IT REFUSES, AND WHY THE REFUSAL IS STRUCTURAL
    It does NOT answer "was this a real shuttle-racket contact". It cannot: the upstream
    layer's own evidence boundary is

        CONTACT_CANDIDATE_GENERATION = MEASURED
        CONTACT_CLASSIFICATION       = NOT_MEASURED

    and there is no shuttle-contact ground truth anywhere in this repository. Segmenting
    unlabelled observations into tidier groups produces tidier UNLABELLED groups; it creates
    no evidence about correctness. So the published statuses are CONTACT_EVENT_CANDIDATE /
    CONTACT_EVENT_AMBIGUOUS / CONTACT_EVENT_REJECTED, the words CONFIRMED / TRUE / HIT /
    SHOT are absent from the vocabulary, and the schema rejects them as keys.

WHY THIS LAYER EXISTS AT ALL, GIVEN THAT THE UPSTREAM LAYER ALREADY GROUPS
    `MULTI_FRAME_CONTACT_CANDIDATE_DETECTION` de-duplicates its own windows and publishes one
    record per group. That grouping has a KNOWN, DOCUMENTED defect, recorded as failure mode
    4 of MULTI_FRAME_CONTACT_IMPLEMENTATION_REPORT.md:

        "Adjacent incidents inside one dedup window merge, and the group's best-ranked status
         hides the others."

    Its group status is `max` over a status RANK, so a REJECTED observation - the
    racket-head confounder verdict, the single most important negative signal available -
    sits inside a CANDIDATE group and is visible only if a consumer reads
    `member_status_counts`. This layer does NOT reimplement that grouping and does not touch
    it. It consumes the FRAME-LEVEL observations and aggregates them by a different, explicit
    rule in which contradictory evidence CANNOT be hidden:

        positive + rejected  ->  AMBIGUOUS, never CANDIDATE

    That is the whole reason it is a separate layer rather than a tweak: the upstream rule is
    frozen production behaviour, and its output is unchanged by anything here.

INPUT
    `contact_detection.WindowObservation` - the per-window decision the upstream component
    already computes, exposed read-only. This layer reruns NOTHING: no detector, no pose, no
    association, no shuttle validity, no window feature extraction. It never sees a pixel.

FPS SAFETY, WHICH THE UPSTREAM LAYER DOES NOT HAVE
    The upstream de-duplication window is expressed in FRAMES and was selected on a corpus
    containing both 30 fps and 60 fps footage, so it means 0.2 s on one clip and 0.1 s on
    another. That is a real, inherited FPS dependence. This layer therefore measures the gap
    between observations in BOTH frames and SECONDS, publishes both, and supports an optional
    physical-seconds bound alongside the frame bound. With the seconds bound unset the frame
    dependence remains and is declared rather than hidden.

BOUNDED STATE
    At most ONE active event at a time - there is at most one shuttle per frame, so at most
    one incident can be accumulating - and its member observations live in a
    `deque(maxlen=...)`. Nothing else is retained. Occupancy is a function of configuration,
    never of video length, and a soak measures it.
"""
from __future__ import annotations

import collections
import dataclasses
import hashlib
import math
from typing import Deque, Dict, List, Optional, Sequence, Tuple

from src.components.contact_detection import (AMBIGUOUS as OBS_AMBIGUOUS,
                                              CANDIDATE as OBS_CANDIDATE,
                                              CONTACT_EVENT_STATUSES as OBS_EVENT_STATUSES,
                                              CONTACT_POSITIVE_STATUSES as OBS_POSITIVE,
                                              CONTACT_STATUSES as OBS_STATUSES,
                                              HIGH_EVIDENCE as OBS_HIGH_EVIDENCE,
                                              NONE as OBS_NONE,
                                              REJECTED as OBS_REJECTED,
                                              WindowObservation)
from src.components.shuttle_validity import iou, valid_box

# ------------------------------------------------------------------- published statuses
# THE VOCABULARY IS THE EVIDENCE BOUNDARY. Every value says "candidate" or weaker. There is
# deliberately no CONFIRMED, no TRUE_CONTACT, no HIT and no SHOT, and the schema refuses them
# as keys as well as values - a later caller must not be able to smuggle one in.
NONE = "NONE"
CONTACT_EVENT_CANDIDATE = "CONTACT_EVENT_CANDIDATE"
CONTACT_EVENT_AMBIGUOUS = "CONTACT_EVENT_AMBIGUOUS"
CONTACT_EVENT_REJECTED = "CONTACT_EVENT_REJECTED"
EVENT_STATUSES = (NONE, CONTACT_EVENT_CANDIDATE, CONTACT_EVENT_AMBIGUOUS,
                  CONTACT_EVENT_REJECTED)
# Statuses that describe an actual segmented event, i.e. may carry boundaries and a peak.
EMITTED_STATUSES = (CONTACT_EVENT_CANDIDATE, CONTACT_EVENT_AMBIGUOUS,
                    CONTACT_EVENT_REJECTED)
# The ONLY status a downstream consumer may read as positive evidence of a possible contact -
# and even that is a CANDIDATE, not a contact. AMBIGUOUS is published as itself so the rate
# stays measurable, and is deliberately not usable.
USABLE_STATUSES = (CONTACT_EVENT_CANDIDATE,)

# Words that must never appear in this layer's vocabulary, asserted by a test against the
# module's own source. Listed explicitly so the prohibition is checkable rather than a habit.
FORBIDDEN_TERMS = ("CONFIRMED_CONTACT", "TRUE_CONTACT", "HIT_CONFIRMED", "SHOT_CONFIRMED")

# ------------------------------------------------------------------- lifecycle states
# The state machine is published in `stats()` so a reviewer can see how often each transition
# fired. CLOSED is transient - an event is closed and then immediately disposed of - so the
# terminal dispositions are separate and counted separately.
LIFECYCLE_NO_ACTIVE_EVENT = "NO_ACTIVE_EVENT"
LIFECYCLE_OPEN = "OPEN"
LIFECYCLE_ACCUMULATING = "ACCUMULATING"
LIFECYCLE_CLOSED = "CLOSED"
LIFECYCLE_STATES = (LIFECYCLE_NO_ACTIVE_EVENT, LIFECYCLE_OPEN, LIFECYCLE_ACCUMULATING,
                    LIFECYCLE_CLOSED)
DISPOSITION_EMITTED = "EMITTED"
DISPOSITION_EXPIRED = "EXPIRED"
DISPOSITION_DISCARDED_ON_RESET = "DISCARDED_ON_RESET"
DISPOSITION_FLUSHED_AT_END_OF_VIDEO = "FLUSHED_AT_END_OF_VIDEO"
DISPOSITIONS = (DISPOSITION_EMITTED, DISPOSITION_EXPIRED, DISPOSITION_DISCARDED_ON_RESET,
                DISPOSITION_FLUSHED_AT_END_OF_VIDEO)

# ---------------------------------------------------------------------- reason codes
R_DISABLED = "CONTACT_EVENT_SEGMENTATION_DISABLED"
R_POLICY_NOT_MEASURED = "CONTACT_EVENT_SEGMENTATION_POLICY_NOT_MEASURED"
R_COMPONENT_FAILED = "CONTACT_EVENT_SEGMENTATION_COMPONENT_FAILED"
R_UPSTREAM_LAYER_DISABLED = "CONTACT_CANDIDATE_LAYER_DISABLED_SO_NO_OBSERVATIONS"
R_NO_OBSERVATION_THIS_FRAME = "NO_EVALUABLE_CONTACT_OBSERVATION_ON_THIS_FRAME"
R_NO_ACTIVE_EVENT = "NO_ACTIVE_EVENT"
R_EVENT_ACCUMULATING = "AN_EVENT_IS_OPEN_AND_STILL_ACCUMULATING"

# ---- closure causes. Each names WHY the incident ended, because "it ended" and "we stopped
# looking" are different facts and only one of them is about the footage.
R_CLOSED_ON_FRAME_GAP = "CLOSED_BECAUSE_THE_FRAME_GAP_EXCEEDED_THE_CONTINUATION_WINDOW"
R_CLOSED_ON_TIME_GAP = "CLOSED_BECAUSE_THE_PHYSICAL_GAP_EXCEEDED_THE_CONTINUATION_WINDOW"
R_CLOSED_ON_RACKET_CHANGE = "CLOSED_BECAUSE_THE_CANDIDATE_RACKET_CHANGED_IDENTITY"
R_CLOSED_ON_DURATION_CAP = "CLOSED_BECAUSE_THE_EVENT_REACHED_THE_MAXIMUM_DURATION"
R_CLOSED_ON_OBSERVATION_CAP = "CLOSED_BECAUSE_THE_EVENT_REACHED_THE_OBSERVATION_CAP"
R_CLOSED_AT_END_OF_VIDEO = "CLOSED_AT_END_OF_VIDEO_AND_NOT_PUBLISHED_IN_JSONL"
R_DISCARDED_ON_RESET = "DISCARDED_BECAUSE_TEMPORAL_STATE_WAS_RESET_MID_EVENT"

# ---- status aggregation causes
R_ALL_OBSERVATIONS_REJECTED = "EVERY_OBSERVATION_IN_THE_EVENT_WAS_REJECTED"
R_CONTRADICTORY_EVIDENCE = ("THE_EVENT_CONTAINS_BOTH_POSITIVE_AND_REJECTED_OBSERVATIONS_"
                            "SO_IT_CANNOT_BE_RESOLVED")
R_ONLY_AMBIGUOUS_OBSERVATIONS = "THE_EVENT_CONTAINS_ONLY_AMBIGUOUS_OBSERVATIONS"
R_INSUFFICIENT_SUPPORT = "THE_EVENT_HAS_FEWER_SUPPORTING_OBSERVATIONS_THAN_THE_POLICY_REQUIRES"
R_POSITIVE_SUPPORT = "THE_EVENT_HAS_POSITIVE_OBSERVATIONS_AND_NO_CONTRADICTION"

# ---- peak selection, and which tie-break decided it
R_PEAK_BY_CLOSEST_APPROACH = "PEAK_SELECTED_BY_CLOSEST_MEASURED_APPROACH"
R_PEAK_TIE_BROKEN_ON_SCORE = "PEAK_TIE_BROKEN_ON_UPSTREAM_SCORE"
R_PEAK_TIE_BROKEN_ON_SUPPORT = "PEAK_TIE_BROKEN_ON_TEMPORAL_SUPPORT"
R_PEAK_TIE_BROKEN_ON_FRAME_INDEX = "PEAK_TIE_BROKEN_ON_EARLIEST_FRAME_INDEX"
R_PEAK_APPROACH_NOT_MEASURABLE = "NO_OBSERVATION_CARRIED_A_MEASURED_APPROACH"

# ---- input validation. Corrupted production input is RECORDED, never silently repaired.
R_DUPLICATE_FRAME_INDEX = "REFUSED_A_DUPLICATE_OBSERVATION_FRAME_INDEX"
R_NON_MONOTONIC_FRAME_INDEX = "REFUSED_A_NON_MONOTONIC_OBSERVATION_FRAME_INDEX"
R_NON_MONOTONIC_TIMESTAMP = "REFUSED_A_NON_MONOTONIC_OBSERVATION_TIMESTAMP"
R_NON_FINITE_TIMESTAMP = "REFUSED_A_NON_FINITE_OBSERVATION_TIMESTAMP"
R_INVALID_STATUS = "REFUSED_AN_OBSERVATION_WITH_A_STATUS_OUTSIDE_THE_UPSTREAM_VOCABULARY"
R_NEGATIVE_DURATION = "REFUSED_AN_EVENT_WHOSE_DURATION_WOULD_BE_NEGATIVE"
R_SHOT_RESET = "TEMPORAL_STATE_RESET_AT_A_SHOT_BOUNDARY"
R_SEQUENCE_RESET = "TEMPORAL_STATE_RESET_ON_A_NON_MONOTONIC_FRAME_OR_TIMESTAMP"
R_GAP_RESET = "TEMPORAL_STATE_RESET_AFTER_A_LONG_OBSERVATION_GAP"

# ---- the standing evidence boundary, attached to EVERY emitted event
R_NO_CONTACT_GROUND_TRUTH = ("SEGMENTATION_ONLY_NO_CONTACT_GROUND_TRUTH_EXISTS_SO_THIS_IS_"
                             "NOT_A_CONFIRMED_CONTACT")

SEGMENTATION_REASONS = (
    R_DISABLED, R_POLICY_NOT_MEASURED, R_COMPONENT_FAILED, R_UPSTREAM_LAYER_DISABLED,
    R_NO_OBSERVATION_THIS_FRAME, R_NO_ACTIVE_EVENT, R_EVENT_ACCUMULATING,
    R_CLOSED_ON_FRAME_GAP, R_CLOSED_ON_TIME_GAP, R_CLOSED_ON_RACKET_CHANGE,
    R_CLOSED_ON_DURATION_CAP, R_CLOSED_ON_OBSERVATION_CAP, R_CLOSED_AT_END_OF_VIDEO,
    R_DISCARDED_ON_RESET,
    R_ALL_OBSERVATIONS_REJECTED, R_CONTRADICTORY_EVIDENCE, R_ONLY_AMBIGUOUS_OBSERVATIONS,
    R_INSUFFICIENT_SUPPORT, R_POSITIVE_SUPPORT,
    R_PEAK_BY_CLOSEST_APPROACH, R_PEAK_TIE_BROKEN_ON_SCORE, R_PEAK_TIE_BROKEN_ON_SUPPORT,
    R_PEAK_TIE_BROKEN_ON_FRAME_INDEX, R_PEAK_APPROACH_NOT_MEASURABLE,
    R_DUPLICATE_FRAME_INDEX, R_NON_MONOTONIC_FRAME_INDEX, R_NON_MONOTONIC_TIMESTAMP,
    R_NON_FINITE_TIMESTAMP, R_INVALID_STATUS, R_NEGATIVE_DURATION,
    R_SHOT_RESET, R_SEQUENCE_RESET, R_GAP_RESET,
    R_NO_CONTACT_GROUND_TRUTH,
)

POLICY_VERSION = "contact_event_segmentation/1"
SUPPORTED_POLICY_VERSIONS = (POLICY_VERSION,)

# The only implemented action. `observe` adds a record and removes nothing, so a bug in this
# layer cannot delete or alter any existing production field.
ACTIONS = ("observe",)


def _finite(*vals) -> bool:
    for v in vals:
        if isinstance(v, bool):
            return False
        try:
            if not math.isfinite(float(v)):
                return False
        except (TypeError, ValueError):
            return False
    return True


def _r(v, n=4):
    return None if v is None else round(float(v), n)


def event_id_for(video_id: str, peak_frame_index: int,
                 policy_version: str = POLICY_VERSION) -> str:
    """
    DETERMINISTIC event id, scoped to ONE VIDEO and ONE POLICY VERSION.

    Same video, same policy, same peak frame gives the same id - across runs, machines, chunk
    sizes and process restarts. It depends on no counter, no object identity, no wall clock
    and no random seed.

    THE POLICY VERSION IS PART OF THE KEY on purpose: two different segmentation rules that
    happened to pick the same peak frame are not the same event, and an id that collided
    across them would let a cached decision be read as current.

    THE PREFIX IS `ce_` AND NOT `ct_`. The upstream contact layer mints `ct_` ids for ITS
    de-duplicated groups. These are a different partition of the same observations, so
    reusing the prefix - or worse, the id - would let two different groupings be joined as if
    they agreed. There is deliberately NO claim of identity across videos.
    """
    key = f"{video_id}|{policy_version}|{int(peak_frame_index)}"
    return "ce_" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


def event_key_for(video_id: str, peak_frame_index: int) -> str:
    return f"{video_id}|{int(peak_frame_index)}"


# ================================================================== the decision policy
class SegmentationPolicy:
    """
    Three states, and no fallback threshold anywhere.

        DISABLED      nothing evaluated; the schema key is absent.
        NOT_MEASURED  enabled with a required parameter null -> every frame resolves to NONE
                      with R_POLICY_NOT_MEASURED, loudly, rather than a default deciding
                      where an incident begins and ends.
        CONFIGURED    enabled and fully specified.

    FAIL CLOSED means something specific for this layer. Its action is `observe`: it adds a
    record and removes nothing, so the risk is not deletion but ASSERTION - a broken
    configuration must not be able to assert an event. An unusable policy therefore segments
    nothing and says so, and ConfigError fires at config-load time so it cannot be missed.

    PARAMETER EVIDENCE CLASSES, declared per parameter rather than in prose:
        MEASURED_STRUCTURAL  derivable from the upstream layer's own frozen window geometry
                             without any accuracy ground truth
        NOT_CALIBRATED       controls what counts as sufficient evidence, and no contact
                             labels exist to calibrate it against
    """

    REQUIRED = ("max_gap_frames", "max_event_duration_frames", "min_support_count")

    # Declared here so the report cannot disagree with the code.
    EVIDENCE_CLASS = {
        "max_gap_frames": "MEASURED_STRUCTURAL",
        "max_gap_seconds": "MEASURED_STRUCTURAL",
        "max_event_duration_frames": "MEASURED_STRUCTURAL",
        "min_support_count": "NOT_CALIBRATED",
        "separate_on_racket_change": "MEASURED_STRUCTURAL",
        "reset_gap_frames": "MEASURED_STRUCTURAL",
        "max_retained_observations": "MEASURED_STRUCTURAL",
        "max_active_events": "MEASURED_STRUCTURAL",
    }

    def __init__(self, cfg: Optional[dict] = None):
        c = dict(cfg or {})
        self.enabled = bool(c.get("enabled", False))
        self.mode = str(c.get("mode", "experimental"))
        self.action = str(c.get("action", "observe"))
        self.policy_version = str(c.get("policy_version", POLICY_VERSION))

        # ---- grouping
        self.max_gap_frames = c.get("max_gap_frames")
        # OPTIONAL physical form. None means "frames only", and the inherited FPS dependence
        # is then a declared limitation rather than a hidden one.
        self.max_gap_seconds = c.get("max_gap_seconds")
        self.max_event_duration_frames = c.get("max_event_duration_frames")
        self.separate_on_racket_change = bool(c.get("separate_on_racket_change", True))

        # ---- support
        self.min_support_count = c.get("min_support_count")

        # ---- state bounds
        self.reset_gap_frames = int(c.get("reset_gap_frames", 30))
        self.max_retained_observations = int(c.get("max_retained_observations", 64))
        # There is at most ONE shuttle per frame, so at most one incident can be
        # accumulating. Kept as a parameter so the bound is explicit and checkable rather
        # than an unstated assumption in the code.
        self.max_active_events = int(c.get("max_active_events", 1))

        self.missing = [k for k in self.REQUIRED if c.get(k) is None]

    @property
    def state(self) -> str:
        if not self.enabled:
            return "DISABLED"
        return "NOT_MEASURED" if self.missing else "CONFIGURED"

    @property
    def usable(self) -> bool:
        return self.state == "CONFIGURED"

    # ------------------------------------------------------------------- continuation
    def continues(self, prev: WindowObservation, nxt: WindowObservation
                  ) -> Tuple[bool, Optional[str]]:
        """
        `(continues, closure_reason)` for two consecutive observations.

        THREE SEPARATORS, and every one of them is threshold-free or structural:

          FRAME GAP     two observations whose upstream windows cannot overlap share no
                        evidence, so beyond that they are statements about different frames.
          PHYSICAL GAP  the same rule in seconds, when configured. The upstream window is in
                        FRAMES and was selected on a corpus mixing 30 and 60 fps, so the
                        frame form means different physical durations on different clips.
          RACKET CHANGE if the candidate racket boxes of the two observations do not overlap
                        AT ALL, they are about DIFFERENT RACKETS - two players striking in
                        quick succession - and merging them would fabricate one incident out
                        of two. This is the separator that keeps "a new incident can still
                        become a separate event even when it occurs close to a previous one"
                        true, and it needs no threshold: the test is IoU > 0, not IoU > x.
        """
        gap_frames = int(nxt.frame_index) - int(prev.frame_index)
        if gap_frames > int(self.max_gap_frames):
            return False, R_CLOSED_ON_FRAME_GAP
        if self.max_gap_seconds is not None:
            gap_s = float(nxt.timestamp) - float(prev.timestamp)
            if _finite(gap_s) and gap_s > float(self.max_gap_seconds):
                return False, R_CLOSED_ON_TIME_GAP
        if self.separate_on_racket_change:
            a, b = prev.racket_bbox, nxt.racket_bbox
            if valid_box(a) and valid_box(b) and iou(a, b) <= 0.0:
                return False, R_CLOSED_ON_RACKET_CHANGE
        return True, None

    # ------------------------------------------------------------ status aggregation
    def aggregate_status(self, observations: Sequence[WindowObservation]
                         ) -> Tuple[str, List[str]]:
        """
        `(event_status, reasons)`.

        CONTRADICTION-AWARE, NOT BEST-RANK. This is the single most important difference from
        the upstream de-duplication, which takes `max` over a status rank and therefore lets
        a CANDIDATE observation hide a REJECTED one in the same group. Here:

            every observation REJECTED            -> CONTACT_EVENT_REJECTED
            any positive AND any REJECTED         -> CONTACT_EVENT_AMBIGUOUS   (contradiction)
            any positive, no REJECTED             -> CONTACT_EVENT_CANDIDATE
            only AMBIGUOUS                        -> CONTACT_EVENT_AMBIGUOUS

        A REJECTED observation is the racket-head confounder verdict - the most important
        negative signal this pipeline has - so it DEMOTES the event rather than being
        outvoted. It is also never removed: the counts and the source frames stay in the
        published provenance either way.

        Insufficient support DEMOTES rather than deletes. Dropping a weakly supported event
        would make the event rate unmeasurable and would hide exactly the thin evidence a
        reviewer needs to see.
        """
        n_pos = sum(1 for o in observations if o.status in OBS_POSITIVE)
        n_amb = sum(1 for o in observations if o.status == OBS_AMBIGUOUS)
        n_rej = sum(1 for o in observations if o.status == OBS_REJECTED)
        reasons: List[str] = []

        if n_pos == 0 and n_amb == 0 and n_rej > 0:
            return CONTACT_EVENT_REJECTED, [R_ALL_OBSERVATIONS_REJECTED]
        if n_pos > 0 and n_rej > 0:
            return CONTACT_EVENT_AMBIGUOUS, [R_CONTRADICTORY_EVIDENCE]
        if n_pos == 0:
            # only ambiguous, or ambiguous plus rejected with no positive at all
            reasons.append(R_ONLY_AMBIGUOUS_OBSERVATIONS)
            if n_rej > 0:
                reasons.append(R_CONTRADICTORY_EVIDENCE)
            return CONTACT_EVENT_AMBIGUOUS, reasons

        # positive, uncontradicted. The support gate is the last thing that can demote it.
        if len(observations) < int(self.min_support_count):
            return CONTACT_EVENT_AMBIGUOUS, [R_INSUFFICIENT_SUPPORT]
        return CONTACT_EVENT_CANDIDATE, [R_POSITIVE_SUPPORT]

    # ---------------------------------------------------------------- peak selection
    def select_peak(self, observations: Sequence[WindowObservation], event_status: str
                    ) -> Tuple[Optional[WindowObservation], List[str]]:
        """
        `(peak_observation, reasons)`. Deterministic, documented, and PRESERVED rather than
        recomputed.

        THE CRITERION IS THE UPSTREAM LAYER'S OWN. That layer established - and recorded as
        failure mode 3 of its report - that ranking a group by SCORE misplaces event timing,
        because trajectory change is unavoidably smeared across the window while the closest
        measured approach is not. So the primary key here is the same `gap_over_racket_diagonal`
        that layer used. Inventing a different criterion would silently disagree with the
        timing the upstream evidence supports, and recomputing geometry here is impossible
        anyway: this layer never sees a pixel.

        THE CANDIDATE POOL IS THE STRONGEST CLASS PRESENT, not every observation. For an event
        that contains positives, the peak must be a POSITIVE observation - taking an
        AMBIGUOUS or REJECTED frame as the peak of a candidate event would attach the event's
        timing to evidence the event is not made of.

        TIE-BREAKS, in order, each recorded in the reasons so the choice is auditable:
            1. smallest measured approach            (the primary criterion)
            2. highest upstream score
            3. highest temporal support
            4. earliest frame index                  (total order, so never arbitrary)
        """
        pool = [o for o in observations if o.status in OBS_POSITIVE]
        if not pool:
            pool = [o for o in observations if o.status == OBS_AMBIGUOUS]
        if not pool:
            pool = [o for o in observations if o.status == OBS_REJECTED]
        if not pool:
            pool = list(observations)
        if not pool:
            return None, [R_PEAK_APPROACH_NOT_MEASURABLE]

        def key(o: WindowObservation):
            gap = (math.inf if o.gap_over_racket_diagonal is None
                   else float(o.gap_over_racket_diagonal))
            score = -1.0 if o.score is None else float(o.score)
            support = -1.0 if o.temporal_support is None else float(o.temporal_support)
            return (gap, -score, -support, int(o.frame_index))

        ranked = sorted(pool, key=key)
        peak = ranked[0]
        reasons = [R_PEAK_BY_CLOSEST_APPROACH]
        if peak.gap_over_racket_diagonal is None:
            reasons = [R_PEAK_APPROACH_NOT_MEASURABLE]
        if len(ranked) > 1:
            k0, k1 = key(ranked[0]), key(ranked[1])
            if k0[0] == k1[0]:
                if k0[1] != k1[1]:
                    reasons.append(R_PEAK_TIE_BROKEN_ON_SCORE)
                elif k0[2] != k1[2]:
                    reasons.append(R_PEAK_TIE_BROKEN_ON_SUPPORT)
                else:
                    reasons.append(R_PEAK_TIE_BROKEN_ON_FRAME_INDEX)
        return peak, reasons

    def to_dict(self) -> dict:
        return {
            "enabled": self.enabled, "state": self.state, "mode": self.mode,
            "action": self.action, "policy_version": self.policy_version,
            "max_gap_frames": self.max_gap_frames,
            "max_gap_seconds": self.max_gap_seconds,
            "max_event_duration_frames": self.max_event_duration_frames,
            "min_support_count": self.min_support_count,
            "separate_on_racket_change": self.separate_on_racket_change,
            "reset_gap_frames": self.reset_gap_frames,
            "max_retained_observations": self.max_retained_observations,
            "max_active_events": self.max_active_events,
            "parameter_evidence_class": dict(self.EVIDENCE_CLASS),
            "unmeasured_parameters": list(self.missing),
            "reruns_no_upstream_component": True,
            "reads_pixels": False,
            "contact_classification": "NOT_MEASURED",
        }


# ========================================================================= the event
class _ActiveEvent:
    """
    One accumulating incident. Bounded by construction.

    Member observations live in a `deque(maxlen=...)`, so an event that never closes cannot
    grow without limit. When the cap is reached the event is CLOSED and the fact is recorded
    (`R_CLOSED_ON_OBSERVATION_CAP`) rather than silently dropping the overflow, because a
    silently truncated event would misreport its own duration.
    """

    def __init__(self, first: WindowObservation, max_retained: int):
        self.observations: Deque[WindowObservation] = collections.deque(
            maxlen=max(1, int(max_retained)))
        self.observations.append(first)
        self.opened_on_frame_index = int(first.computed_on_frame_index)
        self.truncated = False
        self.lifecycle = LIFECYCLE_OPEN

    def __len__(self) -> int:
        return len(self.observations)

    def add(self, obs: WindowObservation) -> None:
        self.observations.append(obs)
        self.lifecycle = LIFECYCLE_ACCUMULATING

    @property
    def last(self) -> WindowObservation:
        return self.observations[-1]

    @property
    def first(self) -> WindowObservation:
        return self.observations[0]

    @property
    def start_frame(self) -> int:
        return int(self.first.frame_index)

    @property
    def end_frame(self) -> int:
        return int(self.last.frame_index)

    @property
    def duration_frames(self) -> int:
        return self.end_frame - self.start_frame + 1

    def would_exceed_duration(self, nxt: WindowObservation, cap: int) -> bool:
        return (int(nxt.frame_index) - self.start_frame + 1) > int(cap)

    def full(self) -> bool:
        return len(self.observations) >= self.observations.maxlen


def empty_record(status: str = NONE, reasons: Optional[Sequence[str]] = None,
                 policy_version: str = POLICY_VERSION, enabled: bool = False,
                 mode: str = "experimental", action: str = "observe",
                 emitted_on_frame_index: Optional[int] = None,
                 lifecycle: str = LIFECYCLE_NO_ACTIVE_EVENT) -> dict:
    """A record that asserts nothing. Every optional field present and null."""
    return {
        "enabled": bool(enabled),
        "mode": mode,
        "action": action,
        "policy_version": policy_version,
        "status": status,
        "lifecycle": lifecycle,
        "event_id": None,
        "event_key": None,
        "start_frame": None,
        "peak_frame": None,
        "end_frame": None,
        "start_timestamp_s": None,
        "peak_timestamp_s": None,
        "end_timestamp_s": None,
        "duration_frames": None,
        "duration_seconds": None,
        "support_count": None,
        "emitted_on_frame_index": (None if emitted_on_frame_index is None
                                   else int(emitted_on_frame_index)),
        "latency_frames": None,
        "upstream_latency_frames": None,
        "total_latency_frames": None,
        "evidence": {"candidate_count": None, "high_evidence_count": None,
                     "ambiguous_count": None, "rejected_count": None,
                     "peak_gap_over_racket_diagonal": None,
                     "peak_score": None, "peak_temporal_support": None,
                     "max_observation_gap_frames": None,
                     "max_observation_gap_seconds": None},
        "provenance": {"source_observation_frames": [],
                       "source_observation_statuses": [],
                       "upstream_policy_version": None,
                       "segmentation_policy_version": policy_version,
                       "contact_classification": "NOT_MEASURED"},
        "reasons": list(reasons or []),
    }


# ===================================================================== the segmenter
class ContactEventSegmenter:
    """
    One instance per video. Frame-synchronous, streaming, CPU-only, deterministic.

    It consumes ONLY the frame-level observations the upstream contact layer already
    produced. It reruns no detector, reads no pixel, and touches no existing production
    field. `segment()` returns the record to publish on THIS frame; whether anything
    downstream ever acts on it is a separate, unmade decision.
    """

    def __init__(self, cfg: Optional[dict] = None, video_id: str = "",
                 upstream_policy_version: Optional[str] = None):
        self.policy = SegmentationPolicy(cfg)
        self.video_id = str(video_id)
        self.upstream_policy_version = upstream_policy_version

        self._event: Optional[_ActiveEvent] = None
        self._last_obs: Optional[WindowObservation] = None
        self._emitted_peak_frames: set = set()
        # THE TWO CLOCKS. Observations are about frame `e` but arrive on frame
        # `e + upstream_latency`, because the upstream layer needs a forward window before it
        # can decide. Expiry must be measured in the OBSERVATION clock, so the offset between
        # the two is learned from the observations themselves rather than assumed.
        #
        # Comparing an emitting frame index against an observation frame index directly makes
        # every event expire `upstream_latency` frames early - which it did, and which the
        # short-gap and 30-vs-60-fps tests caught.
        self._upstream_latency = 0

        self.frames_seen = 0
        self.observations_consumed = 0
        self.observations_refused = 0
        self.events_emitted = 0
        self.events_discarded_on_reset = 0
        self.events_truncated = 0
        self.max_observations_held = 0
        self.max_active_events_held = 0
        self.max_observed_latency = 0
        self.lifecycle = LIFECYCLE_NO_ACTIVE_EVENT

        self.status_counts = collections.Counter()
        self.observation_status_counts = collections.Counter()
        self.reason_counts = collections.Counter()
        self.lifecycle_counts = collections.Counter()
        self.disposition_counts = collections.Counter()
        self.closure_cause_counts = collections.Counter()
        self.refusal_counts = collections.Counter()
        self.resets = collections.Counter()
        self.flushed_events: List[dict] = []

    # ------------------------------------------------------------------ input hygiene
    def _refuse(self, obs, reason: str) -> None:
        self.observations_refused += 1
        self.refusal_counts[reason] += 1

    def _validate(self, obs: WindowObservation) -> Optional[str]:
        """
        `None` if the observation is usable, else the refusal reason.

        CORRUPTED PRODUCTION INPUT IS RECORDED, NEVER SILENTLY REPAIRED. Each refusal is
        counted under its own cause and published in `stats()`, so a run that quietly stopped
        segmenting because upstream started emitting NaN timestamps is visible rather than
        indistinguishable from a run with no incidents.
        """
        if obs.status not in OBS_STATUSES:
            return R_INVALID_STATUS
        if not isinstance(obs.frame_index, int) or isinstance(obs.frame_index, bool):
            return R_INVALID_STATUS
        if obs.frame_index < 0:
            return R_NON_MONOTONIC_FRAME_INDEX
        if not _finite(obs.timestamp) or float(obs.timestamp) < 0:
            return R_NON_FINITE_TIMESTAMP
        if self._last_obs is not None:
            if int(obs.frame_index) == int(self._last_obs.frame_index):
                return R_DUPLICATE_FRAME_INDEX
            if int(obs.frame_index) < int(self._last_obs.frame_index):
                return R_NON_MONOTONIC_FRAME_INDEX
            if float(obs.timestamp) < float(self._last_obs.timestamp):
                return R_NON_MONOTONIC_TIMESTAMP
        return None

    # --------------------------------------------------------------------- the frame
    def reset(self, reason: str = "explicit") -> Optional[dict]:
        """
        Discard all temporal state. Returns None - a discarded event is NEVER emitted.

        An event whose observations straddle a reset would be assembled from two different
        pieces of footage, so it is dropped and counted (`events_discarded_on_reset`) rather
        than published. Losing an event loudly beats publishing a fabricated one.
        """
        if self._event is not None:
            self.events_discarded_on_reset += 1
            self.disposition_counts[DISPOSITION_DISCARDED_ON_RESET] += 1
        self._event = None
        self._last_obs = None
        self.lifecycle = LIFECYCLE_NO_ACTIVE_EVENT
        self.resets[reason] += 1
        return None

    def segment(self, observation: Optional[WindowObservation], frame_index: int,
                timestamp: float, shot_id: Optional[int] = None,
                is_shot_boundary: bool = False,
                upstream_enabled: bool = True) -> dict:
        """
        One frame in, one record out. Never raises on data.

        `observation` is the upstream layer's frame-level decision for this frame, or None
        when no window was evaluable. A None observation is NOT an absence of evidence about
        the footage - it means the upstream window was incomplete - so it neither opens nor
        closes an event on its own; only a real gap between two observations does.
        """
        self.frames_seen += 1
        base = empty_record(
            status=NONE, policy_version=self.policy.policy_version,
            enabled=self.policy.enabled, mode=self.policy.mode,
            action=self.policy.action, emitted_on_frame_index=frame_index,
            lifecycle=self.lifecycle)

        if not self.policy.enabled:
            return self._finish(base, [R_DISABLED])
        if not upstream_enabled:
            return self._finish(base, [R_UPSTREAM_LAYER_DISABLED])
        if not self.policy.usable:
            return self._finish(base, [R_POLICY_NOT_MEASURED])

        if is_shot_boundary:
            self.reset("shot_boundary")
            base["lifecycle"] = self.lifecycle
            return self._finish(base, [R_SHOT_RESET, R_NO_ACTIVE_EVENT])

        if observation is None:
            # Nothing to consume. An open event may still EXPIRE, measured from the last
            # observation's frame rather than from this one, so expiry means "no observation
            # for long enough" and not "this frame was quiet".
            emitted = self._maybe_expire(frame_index)
            if emitted is not None:
                return emitted
            base["lifecycle"] = self.lifecycle
            return self._finish(base, [R_NO_OBSERVATION_THIS_FRAME,
                                       R_EVENT_ACCUMULATING if self._event is not None
                                       else R_NO_ACTIVE_EVENT])

        refusal = self._validate(observation)
        if refusal is not None:
            self._refuse(observation, refusal)
            if refusal in (R_NON_MONOTONIC_FRAME_INDEX, R_NON_MONOTONIC_TIMESTAMP,
                           R_NON_FINITE_TIMESTAMP):
                # the sequence this state describes no longer exists
                self.reset("sequence_fault")
                base["lifecycle"] = self.lifecycle
                return self._finish(base, [refusal, R_SEQUENCE_RESET])
            base["lifecycle"] = self.lifecycle
            return self._finish(base, [refusal])

        self.observations_consumed += 1
        self.observation_status_counts[observation.status] += 1
        # Learned, not assumed. Taken from every accepted observation, including NONE-status
        # ones, because it is a property of the upstream window and not of this incident.
        self._upstream_latency = max(
            0, int(observation.computed_on_frame_index) - int(observation.frame_index))

        # A NONE observation is a real, valid statement: the upstream layer evaluated this
        # window and found no candidate. It cannot join an event, and it does not by itself
        # end one - only the GAP between two event-bearing observations does that.
        if observation.status not in OBS_EVENT_STATUSES:
            self._last_obs = observation
            emitted = self._maybe_expire(frame_index)
            if emitted is not None:
                return emitted
            base["lifecycle"] = self.lifecycle
            return self._finish(base, [R_EVENT_ACCUMULATING if self._event is not None
                                       else R_NO_ACTIVE_EVENT])

        emitted = self._consume_event_observation(observation, frame_index)
        self._last_obs = observation
        if emitted is not None:
            return emitted
        base["lifecycle"] = self.lifecycle
        return self._finish(base, [R_EVENT_ACCUMULATING])

    # ----------------------------------------------------------- the state machine
    def _consume_event_observation(self, obs: WindowObservation, frame_index: int
                                   ) -> Optional[dict]:
        emitted = None
        if self._event is not None:
            continues, cause = self.policy.continues(self._event.last, obs)
            if not continues:
                emitted = self._close_and_emit(frame_index, cause)
            elif self._event.would_exceed_duration(
                    obs, int(self.policy.max_event_duration_frames)):
                emitted = self._close_and_emit(frame_index, R_CLOSED_ON_DURATION_CAP)
            elif self._event.full():
                self._event.truncated = True
                self.events_truncated += 1
                emitted = self._close_and_emit(frame_index, R_CLOSED_ON_OBSERVATION_CAP)
        if self._event is None:
            self._event = _ActiveEvent(obs, self.policy.max_retained_observations)
            self.lifecycle = LIFECYCLE_OPEN
            self.lifecycle_counts[LIFECYCLE_OPEN] += 1
        else:
            self._event.add(obs)
            self.lifecycle = LIFECYCLE_ACCUMULATING
            self.lifecycle_counts[LIFECYCLE_ACCUMULATING] += 1
        self.max_observations_held = max(self.max_observations_held, len(self._event))
        self.max_active_events_held = max(self.max_active_events_held, 1)
        return emitted

    def _maybe_expire(self, frame_index: int) -> Optional[dict]:
        """
        Close an open event that has gone quiet for longer than the continuation window.

        MEASURED IN THE OBSERVATION CLOCK, WHICH IS THE WHOLE SUBTLETY. An observation about
        frame `e` arrives on frame `e + upstream_latency`, so the newest observation frame that
        COULD have been delivered by emitting frame `t` is `t - upstream_latency`. Comparing
        `t` against the event's last observation frame directly would expire every event
        `upstream_latency` frames early - closing incidents that the very next delivery would
        have continued.

        The offset is learned from the observations rather than assumed, so it is correct for
        any upstream window size and needs no shared configuration.
        """
        if self._event is None:
            return None
        observation_clock_now = int(frame_index) - int(self._upstream_latency)
        quiet = observation_clock_now - self._event.end_frame
        if quiet > int(self.policy.max_gap_frames):
            return self._close_and_emit(frame_index, R_CLOSED_ON_FRAME_GAP)
        return None

    def _close_and_emit(self, frame_index: int, cause: Optional[str]) -> Optional[dict]:
        ev, self._event = self._event, None
        self.lifecycle = LIFECYCLE_NO_ACTIVE_EVENT
        if ev is None:
            return None
        self.lifecycle_counts[LIFECYCLE_CLOSED] += 1
        rec = self._build(ev, frame_index, cause, DISPOSITION_EMITTED)
        if rec is None:
            return None
        self.events_emitted += 1
        self.disposition_counts[DISPOSITION_EMITTED] += 1
        if cause:
            self.closure_cause_counts[cause] += 1
        return rec

    def _build(self, ev: _ActiveEvent, frame_index: int, cause: Optional[str],
               disposition: str) -> Optional[dict]:
        observations = list(ev.observations)
        status, status_reasons = self.policy.aggregate_status(observations)
        peak, peak_reasons = self.policy.select_peak(observations, status)
        if peak is None:
            return None

        start, end = ev.start_frame, ev.end_frame
        if end < start:
            # unreachable given the monotonicity refusals above, and checked anyway: a
            # negative duration would be published as a fact about the footage
            self._refuse(None, R_NEGATIVE_DURATION)
            return None

        start_ts = float(observations[0].timestamp)
        end_ts = float(observations[-1].timestamp)
        duration_s = end_ts - start_ts
        if not _finite(duration_s) or duration_s < 0:
            self._refuse(None, R_NEGATIVE_DURATION)
            return None

        gaps_f = [int(b.frame_index) - int(a.frame_index)
                  for a, b in zip(observations, observations[1:])]
        gaps_s = [float(b.timestamp) - float(a.timestamp)
                  for a, b in zip(observations, observations[1:])]

        n_cand = sum(1 for o in observations if o.status == OBS_CANDIDATE)
        n_high = sum(1 for o in observations if o.status == OBS_HIGH_EVIDENCE)
        n_amb = sum(1 for o in observations if o.status == OBS_AMBIGUOUS)
        n_rej = sum(1 for o in observations if o.status == OBS_REJECTED)

        upstream_latency = (int(peak.computed_on_frame_index) - int(peak.frame_index))
        latency = int(frame_index) - int(peak.frame_index)

        rec = empty_record(status=status, policy_version=self.policy.policy_version,
                           enabled=True, mode=self.policy.mode, action=self.policy.action,
                           emitted_on_frame_index=frame_index,
                           lifecycle=LIFECYCLE_CLOSED)
        rec.update({
            "event_id": event_id_for(self.video_id, peak.frame_index,
                                     self.policy.policy_version),
            "event_key": event_key_for(self.video_id, peak.frame_index),
            "start_frame": int(start),
            "peak_frame": int(peak.frame_index),
            "end_frame": int(end),
            "start_timestamp_s": round(start_ts, 4),
            "peak_timestamp_s": round(float(peak.timestamp), 4),
            "end_timestamp_s": round(end_ts, 4),
            "duration_frames": int(ev.duration_frames),
            "duration_seconds": round(duration_s, 4),
            "support_count": len(observations),
            "latency_frames": latency,
            "upstream_latency_frames": upstream_latency,
            # The composed delay. Published because this layer's latency STACKS on the
            # upstream layer's, and reporting only its own would understate the real distance
            # between an event and the record that names it.
            "total_latency_frames": latency,
            "evidence": {
                "candidate_count": n_cand,
                "high_evidence_count": n_high,
                "ambiguous_count": n_amb,
                "rejected_count": n_rej,
                "peak_gap_over_racket_diagonal": _r(peak.gap_over_racket_diagonal),
                "peak_score": _r(peak.score),
                "peak_temporal_support": _r(peak.temporal_support),
                "max_observation_gap_frames": (max(gaps_f) if gaps_f else 0),
                "max_observation_gap_seconds": (round(max(gaps_s), 4) if gaps_s else 0.0),
            },
            "provenance": {
                # EVERY source frame and EVERY source status, in order. This is what makes a
                # REJECTED observation inside an otherwise positive event impossible to lose:
                # it is in the counts above AND named here.
                "source_observation_frames": [int(o.frame_index) for o in observations],
                "source_observation_statuses": [o.status for o in observations],
                "upstream_policy_version": self.upstream_policy_version,
                "segmentation_policy_version": self.policy.policy_version,
                "contact_classification": "NOT_MEASURED",
            },
        })
        reasons = list(status_reasons) + list(peak_reasons)
        if cause:
            reasons.append(cause)
        if ev.truncated:
            reasons.append(R_CLOSED_ON_OBSERVATION_CAP)
        # The standing evidence boundary, on EVERY event. A consumer reading one record in
        # isolation still learns that this is a segmentation result and not a contact.
        reasons.append(R_NO_CONTACT_GROUND_TRUTH)

        if disposition == DISPOSITION_EMITTED:
            if int(peak.frame_index) in self._emitted_peak_frames:
                # Two events may never share a peak frame: their ids would collide and a
                # consumer would read one event twice. Structurally unreachable because a
                # peak frame belongs to exactly one closed event, and refused here anyway.
                self._refuse(None, R_DUPLICATE_FRAME_INDEX)
                return None
            self._emitted_peak_frames.add(int(peak.frame_index))
            self.max_observed_latency = max(self.max_observed_latency, latency)
        return self._finish(rec, reasons)

    def _finish(self, rec: dict, reasons: Sequence[str]) -> dict:
        seen = set(rec["reasons"])
        for r in reasons:
            if r not in seen:
                seen.add(r)
                rec["reasons"].append(r)
        self.status_counts[rec["status"]] += 1
        for r in rec["reasons"]:
            self.reason_counts[r] += 1
        return rec

    # ------------------------------------------------------------------------- flush
    def flush(self) -> List[dict]:
        """
        Close an event still open at end of video.

        The JSONL is written once per frame and never rewritten, so an event whose closure
        condition never arrived has no later frame to be emitted on. It is returned here for
        the RUN MANIFEST instead - not injected into the last frame's record, which would
        attribute an event to a frame it did not occur on. The same convention the upstream
        contact layer uses for its own open groups.
        """
        out: List[dict] = []
        if self._event is not None:
            ev, self._event = self._event, None
            self.lifecycle = LIFECYCLE_NO_ACTIVE_EVENT
            rec = self._build(ev, ev.end_frame, R_CLOSED_AT_END_OF_VIDEO,
                              DISPOSITION_FLUSHED_AT_END_OF_VIDEO)
            if rec is not None:
                rec["emitted_on_frame_index"] = None
                rec["latency_frames"] = None
                rec["total_latency_frames"] = None
                rec["not_published_in_jsonl_because"] = (
                    "the event was still open when the video ended and the JSONL is written "
                    "once per frame")
                self.disposition_counts[DISPOSITION_FLUSHED_AT_END_OF_VIDEO] += 1
                out.append(rec)
        self.flushed_events = out
        return out

    # ---------------------------------------------------------------------- reporting
    def stats(self) -> dict:
        return {
            **self.policy.to_dict(),
            "video_id": self.video_id,
            "upstream_policy_version": self.upstream_policy_version,
            "frames_seen": int(self.frames_seen),
            "observations_consumed": int(self.observations_consumed),
            "observations_refused": int(self.observations_refused),
            "events_emitted": int(self.events_emitted),
            "events_discarded_on_reset": int(self.events_discarded_on_reset),
            "events_truncated": int(self.events_truncated),
            "max_observations_held": int(self.max_observations_held),
            "max_observations_capacity": int(self.policy.max_retained_observations),
            "max_active_events_held": int(self.max_active_events_held),
            "max_active_events_capacity": int(self.policy.max_active_events),
            "max_observed_latency_frames": int(self.max_observed_latency),
            "lifecycle": self.lifecycle,
            "published_status_counts": {k: int(v) for k, v
                                        in sorted(self.status_counts.items())},
            "observation_status_counts": {k: int(v) for k, v
                                          in sorted(self.observation_status_counts.items())},
            "lifecycle_counts": {k: int(v) for k, v in sorted(self.lifecycle_counts.items())},
            "disposition_counts": {k: int(v) for k, v
                                   in sorted(self.disposition_counts.items())},
            "closure_cause_counts": {k: int(v) for k, v
                                     in sorted(self.closure_cause_counts.items())},
            "refusal_counts": {k: int(v) for k, v in sorted(self.refusal_counts.items())},
            "reason_counts": {k: int(v) for k, v in sorted(self.reason_counts.items())},
            "resets": {k: int(v) for k, v in sorted(self.resets.items())},
            "flushed_events": list(self.flushed_events),
            "contact_event_generation": "MEASURED",
            "contact_classification": "NOT_MEASURED",
            "contact_accuracy_note":
                "this layer segments unlabelled contact CANDIDATES into event CANDIDATES. No "
                "shuttle-contact ground truth exists in this repository, so contact "
                "precision, recall and timing accuracy are not measured and are not reported.",
        }
