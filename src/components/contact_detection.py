"""
MULTI-FRAME SHUTTLE-RACKET CONTACT CANDIDATE DETECTION.

THE ONE QUESTION THIS ANSWERS, and the one it refuses to
    "At this timestamp, does the observed MULTI-FRAME evidence form a contact candidate,
    and what exactly is the evidence?"

    It does NOT answer "did player X hit the shuttle". It is not hit detection, not stroke
    classification, not rally segmentation. There is no contact ground truth anywhere in
    this repository (audited - see MULTI_FRAME_CONTACT_ARCHITECTURE.md section 7), so
    contact precision and recall are NOT MEASURED and nothing here may imply otherwise.
    The schema rejects the words that would imply it.

WHY SINGLE-FRAME PROXIMITY IS NOT IMPLEMENTED
    `distance(shuttle, racket) < threshold => HIT` is not merely insufficient on this
    footage, it is actively wrong. The shuttle detector runs at measured precision 0.728
    and a racket head is small, bright and shuttle-coloured here: 169 of 2,384 shuttle
    detections (7.1%) have their centre INSIDE a racket box and 135 (5.7%) are almost
    wholly inside one. A racket-head false positive produces containment 1.0 and gap 0.0 -
    the IDENTICAL geometry a genuine contact produces.

    So proximity is a NECESSARY TRIGGER and never a sufficient verdict. The decision path
    in `ContactPolicy.decide_verbose` is ordered so that proximity can only ever open the
    question, and a detection that stays glued to the same racket across the whole window
    is routed to REJECTED rather than to a candidate.

STRUCTURE, and why it is split this way
    `ContactBuffer`        bounded per-video temporal state. Five observation states, kept
                           distinct: a shuttle that is absent because the component FAILED
                           is not a shuttle that was absent.
    `extract_window_features`  pure measurement over a window. No thresholds, no verdict.
    `ContactPolicy`        the versioned decision. Thresholds live here and nowhere else.
    `_Group`               deterministic event de-duplication.
    `ContactDetector`      the per-video streaming facade the pipeline calls.

    Extraction is separate from policy so that every term is measurable on its own and a
    term that does not discriminate can be dropped from the policy without touching the
    extractor that measured it. Production and the ablation harness share ONE
    `decide_verbose`, because this project has already been burned by an ablation that
    reimplemented the rule and by one that silently received no input.

DELAYED CONFIRMATION, AND WHY THE EVENT FRAME STAYS CORRECT
    A contact candidate needs frames AFTER the event. The JSONL is written once per frame
    and never rewritten, so the record for event frame `e` is emitted on a LATER frame and
    names `e` explicitly:

        frame_index             the EVENT frame              <- the true event timing
        emitted_on_frame_index  where the record landed
        latency_frames          the difference, bounded

    Nothing is read ahead. Event frame `e` is only evaluated once every frame in its window
    has already been OBSERVED, which is what makes "never references a future frame before
    it exists" structural rather than a promise.

COORDINATE SPACE
    IMAGE SPACE (source video pixels) only, exactly like the shuttle temporal filter and
    the validity gate. `court_position` is deliberately unused: the shuttle is frequently
    above or outside the court polygon and the court is invalid on a large fraction of
    frames, so a court-dependent contact layer would degrade where it is needed most.

    Pixels are resolution-dependent and this corpus spans 720x1280 portrait, 1280x720 and
    1920x1080, so EVERY published magnitude carries a scale-free normalisation and THE
    POLICY READS ONLY THE SCALE-FREE FORMS. A policy reading raw pixels would mean a
    different thing on each clip.

STRIDE SAFETY
    Windows and gaps are counted in PROCESSED OBSERVATIONS, not raw frame-index deltas.
    With `runtime.stride > 1` frame indices advance by the stride, and a frame-delta window
    would report every frame as a gap. Physical time is still available and published via
    timestamps.
"""
from __future__ import annotations

import collections
import dataclasses
import hashlib
import math
from typing import Deque, Dict, List, Optional, Sequence, Tuple

# Pure geometry, REUSED BY IMPORT rather than copied. Copying it would let the two layers
# drift into measuring containment differently, and the racket-head confounder guard below
# is only meaningful if it measures containment exactly as the layer that characterised the
# confounder does.
from src.components.shuttle_validity import (centre, containment, diag, gap_to_box,
                                             iou, match_racket, valid_box)

# --------------------------------------------------------------------------- statuses
NONE = "NONE"
CANDIDATE = "CANDIDATE"
HIGH_EVIDENCE = "HIGH_EVIDENCE"
AMBIGUOUS = "AMBIGUOUS"
REJECTED = "REJECTED"
CONTACT_STATUSES = (NONE, CANDIDATE, HIGH_EVIDENCE, AMBIGUOUS, REJECTED)

# Statuses that assert a candidate was FORMED. Only these may carry an event id, an event
# frame, a racket or a score. NONE means no candidate existed on that frame.
CONTACT_EVENT_STATUSES = (CANDIDATE, HIGH_EVIDENCE, AMBIGUOUS, REJECTED)
# Statuses a downstream consumer may treat as positive evidence of a possible contact.
# AMBIGUOUS is deliberately NOT one of them and is deliberately NOT discarded either: it is
# published as itself so a consumer decides, and so the rate stays measurable.
CONTACT_POSITIVE_STATUSES = (CANDIDATE, HIGH_EVIDENCE)
# Worst to best. Used to pick ONE status for a group of neighbouring candidate frames.
_STATUS_RANK = {NONE: -1, REJECTED: 0, AMBIGUOUS: 1, CANDIDATE: 2, HIGH_EVIDENCE: 3}

# ------------------------------------------------------------------ observation states
# FIVE states, and NOT collapsible. "The detector found nothing" and "the detector failed"
# are different facts, and a trajectory computed across a component failure would be a
# fabricated observation of absence.
OBS_DETECTED = "DETECTED"
OBS_NO_DETECTION = "NO_DETECTION"
OBS_COMPONENT_FAILED = "COMPONENT_FAILED"
OBS_INVALID = "INVALID"
OBS_WITHHELD_UPSTREAM = "WITHHELD_UPSTREAM"
OBSERVATION_STATES = (OBS_DETECTED, OBS_NO_DETECTION, OBS_COMPONENT_FAILED, OBS_INVALID,
                      OBS_WITHHELD_UPSTREAM)
# Only this one ever feeds trajectory or proximity.
_USABLE_STATES = (OBS_DETECTED,)

# Mirrors `perception_schema.STATUS_*`. Defined locally so this component does not import
# the schema (the schema imports nothing from components, and that direction is kept
# one-way); a test asserts the two vocabularies agree.
COMPONENT_STATUS_OK = "ok"
COMPONENT_STATUS_FAILED = "failed"
COMPONENT_STATUS_SKIPPED = "skipped"
COMPONENT_STATUS_INVALID = "invalid"

# ---------------------------------------------------------------------- reason codes
R_DISABLED = "CONTACT_DETECTION_DISABLED"
R_POLICY_NOT_MEASURED = "CONTACT_POLICY_NOT_MEASURED"
R_COMPONENT_FAILED = "CONTACT_COMPONENT_FAILED"
R_WINDOW_INCOMPLETE = "TEMPORAL_WINDOW_NOT_YET_COMPLETE"
R_NO_SHUTTLE_AT_EVENT_FRAME = "NO_SHUTTLE_DETECTION_ON_THE_EVENT_FRAME"
R_NO_RACKET_IN_WINDOW = "NO_RACKET_DETECTION_IN_THE_EVENT_WINDOW"
R_NOT_NEAR_ANY_RACKET = "SHUTTLE_NOT_NEAR_ANY_RACKET_IN_THE_WINDOW"
R_CONFOUNDER_GEOMETRY = "GEOMETRY_MATCHES_A_RACKET_HEAD_CONFOUNDER_NOT_A_CONTACT"
R_INSUFFICIENT_TEMPORAL_SUPPORT = "NEAR_A_RACKET_BUT_TEMPORAL_EVIDENCE_IS_INCOMPLETE"
R_NO_TRAJECTORY_CHANGE = "NEAR_A_RACKET_BUT_THE_TRAJECTORY_DID_NOT_CHANGE"
R_DIRECTION_CHANGE = "DIRECTION_CHANGE_AT_A_RACKET"
R_SPEED_CHANGE = "SPEED_CHANGE_AT_A_RACKET"
R_DIRECTION_AND_SPEED_CHANGE = "DIRECTION_AND_SPEED_CHANGE_AT_A_RACKET"
R_PARTIAL_SUPPORT = "TRAJECTORY_CHANGE_ON_PARTIAL_TEMPORAL_SUPPORT"
R_MIXED_GROUP = "GROUPED_FRAMES_DISAGREED_ON_STATUS"
R_GROUP_TRUNCATED = "CANDIDATE_RUN_EXCEEDED_THE_GROUP_CAP_AND_WAS_SPLIT"
R_POSE_NOT_PERMITTED = "POSE_EVIDENCE_NOT_PERMITTED_BY_THE_POSE_QUALITY_POLICY"
R_ASSOCIATION_LAYER_DISABLED = "PLAYER_RACKET_ASSOCIATION_DISABLED_SO_NO_PLAYER_EVIDENCE"
R_ASSOCIATION_EXPERIMENTAL = "PLAYER_EVIDENCE_IS_EXPERIMENTAL_AND_CARRIES_NO_WEIGHT"
R_SHOT_RESET = "TEMPORAL_STATE_RESET_AT_A_SHOT_BOUNDARY"
R_SEQUENCE_RESET = "TEMPORAL_STATE_RESET_ON_A_NON_MONOTONIC_FRAME_OR_TIMESTAMP"
R_GAP_RESET = "TEMPORAL_STATE_RESET_AFTER_A_LONG_DETECTION_GAP"

CONTACT_REASONS = (
    R_DISABLED, R_POLICY_NOT_MEASURED, R_COMPONENT_FAILED, R_WINDOW_INCOMPLETE,
    R_NO_SHUTTLE_AT_EVENT_FRAME, R_NO_RACKET_IN_WINDOW, R_NOT_NEAR_ANY_RACKET,
    R_CONFOUNDER_GEOMETRY, R_INSUFFICIENT_TEMPORAL_SUPPORT, R_NO_TRAJECTORY_CHANGE,
    R_DIRECTION_CHANGE, R_SPEED_CHANGE, R_DIRECTION_AND_SPEED_CHANGE, R_PARTIAL_SUPPORT,
    R_MIXED_GROUP, R_GROUP_TRUNCATED, R_POSE_NOT_PERMITTED,
    R_ASSOCIATION_LAYER_DISABLED, R_ASSOCIATION_EXPERIMENTAL,
    R_SHOT_RESET, R_SEQUENCE_RESET, R_GAP_RESET,
)

# ------------------------------------------------------------------ evidence provenance
# WHY a term is null. "Not measurable from this window", "the policy is not allowed to use
# it" and "the layer that produces it is off" are three different facts, and a bare null
# collapses all three.
EV_PRESENT = "PRESENT"
EV_ABSENT = "ABSENT_NOT_MEASURABLE"
EV_NOT_PERMITTED = "NOT_PERMITTED"
EV_LAYER_DISABLED = "LAYER_DISABLED"
EVIDENCE_PROVENANCE = (EV_PRESENT, EV_ABSENT, EV_NOT_PERMITTED, EV_LAYER_DISABLED)

# The seven evidence terms the brief specifies. Each is a float in [0, 1] or null; a term
# that was not computed must be PRESENT AND NULL, because an absent key and a zero are both
# lies about what happened.
EVIDENCE_KEYS = ("proximity", "trajectory_change", "direction_change", "speed_change",
                 "temporal_support", "pose_support", "association_support")

# The policy version is published on every record. `resolve_contact_detection_config`
# refuses a version this build does not implement rather than silently applying a different
# rule under an old name.
POLICY_VERSION = "contact_detection/1"
SUPPORTED_POLICY_VERSIONS = (POLICY_VERSION,)

# The only implemented action. There is deliberately no gating action: this layer publishes
# a record and removes nothing, so a bug in it cannot delete a detection.
ACTIONS = ("observe",)

# Structural minima. A direction change at frame `e` needs at least one detection before it
# and one after it; below that there is no vector, and no threshold can rescue that.
MIN_PRE_OBSERVATIONS = 1
MIN_POST_OBSERVATIONS = 1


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


def event_id_for(video_id: str, event_frame_index: int) -> str:
    """
    DETERMINISTIC event id. Same video and same event frame gives the same id, across runs,
    machines, chunk sizes and process restarts.

    A counter would have been simpler and wrong: it depends on how many events happened to
    be emitted earlier, so the id of one event would change when an unrelated earlier frame
    changed. `event_key` is published alongside so the id stays auditable.
    """
    key = f"{video_id}|{int(event_frame_index)}"
    return "ct_" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


def event_key_for(video_id: str, event_frame_index: int) -> str:
    return f"{video_id}|{int(event_frame_index)}"


def assert_image_space(box, frame_wh, name="box", tolerance_px: float = 64.0) -> None:
    """
    Refuse a box that cannot be a SOURCE-PIXEL box for this frame size.

    The pipeline's detectors work in a 640x640 space and `scale_to_source` maps out of it;
    a restoration bug does not raise, it produces plausible boxes in the wrong place. This
    is the cheap boundary check for that class of error. The tolerance exists because a real
    detection legitimately extends slightly outside the frame.
    """
    if not valid_box(box):
        raise ValueError(f"{name} is not a valid box: {box!r}")
    w, h = float(frame_wh[0]), float(frame_wh[1])
    x1, y1, x2, y2 = (float(v) for v in box[:4])
    if (x1 < -tolerance_px or y1 < -tolerance_px
            or x2 > w + tolerance_px or y2 > h + tolerance_px):
        raise ValueError(
            f"{name} {box!r} is outside the {int(w)}x{int(h)} source frame by more than "
            f"{tolerance_px} px - it is probably still in detector space")


# =========================================================================== observations
@dataclasses.dataclass(frozen=True)
class Observation:
    """
    One PROCESSED frame. Everything here was actually observed; nothing is predicted,
    interpolated or carried forward.

    `shuttle_bbox` is None unless `state == DETECTED`. `racket_bboxes` is recorded on EVERY
    state, including frames with no shuttle, because the next frame's racket correspondence
    needs it.
    """
    frame_index: int
    timestamp: float
    state: str
    shuttle_bbox: Optional[Tuple[float, float, float, float]]
    shuttle_confidence: Optional[float]
    racket_bboxes: Tuple[Tuple[float, float, float, float], ...]
    shot_id: Optional[int]
    # Optional, provenance-marked. Present only when the (disabled) association layers ran.
    associated_track_id: Optional[int] = None
    associated_track_provenance: Optional[str] = None
    association_score: Optional[float] = None

    @property
    def usable(self) -> bool:
        return self.state in _USABLE_STATES and self.shuttle_bbox is not None


def classify_observation(shuttle: Optional[dict], shuttle_status: str,
                         withheld_upstream: bool, sequence_ok: bool) -> str:
    """
    Which of the five states this frame is in. Ordered most-specific first.

    ORDER MATTERS. `sequence_ok` is checked first because an out-of-sequence frame makes
    every other judgement about it meaningless. `withheld_upstream` beats a plain absence
    because a suppressed candidate is a decision, not a non-detection. A component failure
    beats a plain absence for the same reason.
    """
    if not sequence_ok:
        return OBS_INVALID
    if withheld_upstream:
        return OBS_WITHHELD_UPSTREAM
    if shuttle_status == COMPONENT_STATUS_FAILED:
        return OBS_COMPONENT_FAILED
    if shuttle is None:
        return OBS_NO_DETECTION
    if not isinstance(shuttle, dict) or not valid_box(shuttle.get("bbox")):
        return OBS_INVALID
    return OBS_DETECTED


class ContactBuffer:
    """
    Bounded, per-video, frame-synchronous temporal state.

    BOUNDED BY CONSTRUCTION, not by hope. Every container is a `deque(maxlen=...)` sized
    from configuration, so occupancy is a function of the window and NOT of video length.
    The identity layer once claimed bounded memory from a 630-frame run and was wrong by
    10.4 MB over 54,000 frames because one per-track dict was retained forever; a soak
    measures this one.

    RESET DISCARDS, IT NEVER CARRIES OVER. A window that straddles a shot boundary would
    describe two different pieces of footage.
    """

    def __init__(self, pre_frames: int, post_frames: int, extra: int = 2,
                 reset_gap_frames: int = 30):
        if pre_frames < 1 or post_frames < 1:
            raise ValueError("pre_frames and post_frames must be >= 1")
        self.pre_frames = int(pre_frames)
        self.post_frames = int(post_frames)
        self.reset_gap_frames = int(reset_gap_frames)
        self.capacity = int(pre_frames) + 1 + int(post_frames) + max(0, int(extra))
        self._obs: Deque[Observation] = collections.deque(maxlen=self.capacity)
        self._last_frame: Optional[int] = None
        self._last_ts: Optional[float] = None
        self._shot_id: Optional[int] = None
        # How many observations have been pushed since the last reset. The window is defined
        # over OBSERVATIONS, so this - not the frame index - is what says whether a full
        # backward window exists.
        self._since_reset = 0
        self.resets = collections.Counter()

    # ------------------------------------------------------------------------- state
    def reset(self, reason: str = "explicit") -> None:
        self._obs.clear()
        self._last_frame = None
        self._last_ts = None
        self._since_reset = 0
        self.resets[reason] += 1

    def begin_frame(self, frame_index: int, timestamp: float, shot_id,
                    is_shot_boundary: bool) -> Tuple[Optional[str], bool]:
        """
        `(reset_reason_code, sequence_ok)`, decided BEFORE the frame is stored.

        `sequence_ok` is False only for a genuinely broken sequence - a repeated or
        backwards frame index, or a non-monotonic timestamp. A shot boundary and a long gap
        are legitimate discontinuities, so they reset the state without marking the frame
        itself invalid.
        """
        if is_shot_boundary or (self._shot_id is not None and shot_id != self._shot_id):
            self.reset("shot_boundary")
            self._shot_id = shot_id
            return R_SHOT_RESET, True
        self._shot_id = shot_id
        if self._last_frame is not None:
            if frame_index <= self._last_frame:
                self.reset("frame_discontinuity")
                return R_SEQUENCE_RESET, False
            if self._last_ts is not None and timestamp <= self._last_ts:
                self.reset("non_monotonic_timestamp")
                return R_SEQUENCE_RESET, False
            if frame_index - self._last_frame > self.reset_gap_frames:
                self.reset("long_gap")
                return R_GAP_RESET, True
        return None, True

    def push(self, obs: Observation) -> None:
        self._obs.append(obs)
        self._since_reset += 1
        self._last_frame = obs.frame_index
        self._last_ts = obs.timestamp

    # ------------------------------------------------------------------------ window
    @property
    def observations(self) -> List[Observation]:
        return list(self._obs)

    @property
    def held(self) -> int:
        return len(self._obs)

    def window_ready(self) -> bool:
        """
        Is there a fully OBSERVED window centred on an event frame?

        Needs `pre_frames` observations before the event and `post_frames` after it, all
        since the last reset. Counted in observations, which is what makes this correct
        under `runtime.stride > 1`.
        """
        need = self.pre_frames + 1 + self.post_frames
        return len(self._obs) >= need and self._since_reset >= need

    def window(self) -> Optional[Tuple[List[Observation], int]]:
        """`(observations, event_position)` for the newest fully observed window."""
        if not self.window_ready():
            return None
        need = self.pre_frames + 1 + self.post_frames
        win = list(self._obs)[-need:]
        return win, self.pre_frames


# ====================================================================== the measurement
@dataclasses.dataclass
class ContactWindowFeatures:
    """
    Everything measurable about one event frame's window. NO thresholds, NO verdict.

    EVERY OPTIONAL FIELD IS None WHEN UNMEASURABLE, NEVER ZERO. "There was no post-event
    detection" and "the shuttle did not change direction" are opposite facts about a
    contact, and collapsing them would destroy the only signal this layer has.
    """
    event_frame_index: int
    event_timestamp: float
    event_state: str
    frame_width: int
    frame_height: int
    frame_diagonal_px: float

    # ---- window census
    pre_observations: int = 0
    post_observations: int = 0
    max_gap_pre_steps: Optional[int] = None
    max_gap_post_steps: Optional[int] = None
    state_counts: Dict[str, int] = dataclasses.field(default_factory=dict)
    window: List[dict] = dataclasses.field(default_factory=list)

    # ---- trajectory
    trajectory_available: bool = False
    direction_change_deg: Optional[float] = None
    speed_pre_px_per_frame: Optional[float] = None
    speed_post_px_per_frame: Optional[float] = None
    speed_pre_norm: Optional[float] = None
    speed_post_norm: Optional[float] = None
    speed_change_symmetric: Optional[float] = None      # |post-pre| / (post+pre), [0, 1]
    speed_change_ratio: Optional[float] = None          # diagnostic only

    # ---- proximity
    racket_count_event_frame: int = 0
    racket_count_in_window: int = 0
    proximity_available: bool = False
    gap_px: Optional[float] = None
    gap_over_racket_diagonal: Optional[float] = None
    gap_over_frame_diagonal: Optional[float] = None
    containment: Optional[float] = None
    proximity_frame_index: Optional[int] = None
    racket_detection_index: Optional[int] = None
    racket_bbox: Optional[List[float]] = None
    racket_diagonal_px: Optional[float] = None

    # ---- confounder guard (shuttle measured AGAINST THE SAME RACKET across the window)
    relative_motion_available: bool = False
    relative_motion_over_window_norm: Optional[float] = None
    relative_motion_steps: int = 0

    # ---- optional, provenance-marked
    association_available: bool = False
    association_support: Optional[float] = None
    candidate_track_id: Optional[int] = None
    candidate_track_provenance: Optional[str] = None

    # ---- derived, bounded evidence scalars in [0, 1]
    def proximity_score(self) -> Optional[float]:
        """
        `exp(-gap / racket_diagonal)`: 1.0 when the boxes touch, decaying with distance.

        NOT A PROBABILITY OF CONTACT. It is a bounded, scale-free restatement of a measured
        distance and nothing more, and the schema forbids publishing it under a calibrated
        name.
        """
        g = self.gap_over_racket_diagonal
        if g is None or not _finite(g):
            return None
        return math.exp(-max(float(g), 0.0))

    def direction_change_score(self) -> Optional[float]:
        d = self.direction_change_deg
        return None if d is None else min(1.0, max(0.0, float(d) / 180.0))

    def speed_change_score(self) -> Optional[float]:
        s = self.speed_change_symmetric
        return None if s is None else min(1.0, max(0.0, float(s)))

    def temporal_support_score(self, pre_frames: int, post_frames: int
                               ) -> Optional[float]:
        if pre_frames <= 0 or post_frames <= 0:
            return None
        pre = min(self.pre_observations, pre_frames) / float(pre_frames)
        post = min(self.post_observations, post_frames) / float(post_frames)
        return min(1.0, max(0.0, (pre + post) / 2.0))

    def trajectory_change_score(self) -> Optional[float]:
        parts = [v for v in (self.direction_change_score(), self.speed_change_score())
                 if v is not None]
        return None if not parts else sum(parts) / len(parts)

    def raw_dict(self) -> dict:
        return {
            "direction_change_deg": _r(self.direction_change_deg, 2),
            "speed_pre_px_per_frame": _r(self.speed_pre_px_per_frame, 3),
            "speed_post_px_per_frame": _r(self.speed_post_px_per_frame, 3),
            "speed_pre_norm": _r(self.speed_pre_norm, 6),
            "speed_post_norm": _r(self.speed_post_norm, 6),
            "speed_change_symmetric": _r(self.speed_change_symmetric),
            "speed_change_ratio": _r(self.speed_change_ratio),
            "gap_px": _r(self.gap_px, 2),
            "gap_over_racket_diagonal": _r(self.gap_over_racket_diagonal),
            "gap_over_frame_diagonal": _r(self.gap_over_frame_diagonal, 6),
            "containment": _r(self.containment),
            "racket_diagonal_px": _r(self.racket_diagonal_px, 2),
            "frame_diagonal_px": _r(self.frame_diagonal_px, 2),
            "relative_motion_over_window_norm": _r(
                self.relative_motion_over_window_norm),
            "relative_motion_steps": int(self.relative_motion_steps),
        }

    def window_dict(self) -> dict:
        return {
            "frames": list(self.window),
            "pre_observations": int(self.pre_observations),
            "post_observations": int(self.post_observations),
            "max_gap_pre_frames": (None if self.max_gap_pre_steps is None
                                   else int(self.max_gap_pre_steps)),
            "max_gap_post_frames": (None if self.max_gap_post_steps is None
                                    else int(self.max_gap_post_steps)),
            "state_counts": {k: int(v) for k, v in sorted(self.state_counts.items())},
            "racket_count_event_frame": int(self.racket_count_event_frame),
            "racket_count_in_window": int(self.racket_count_in_window),
        }


@dataclasses.dataclass
class _Side:
    """One side of the trajectory. `ok` is False when the side cannot be measured at all."""
    ok: bool = False
    ux: Optional[float] = None          # mean unit direction, x
    uy: Optional[float] = None          # mean unit direction, y
    speed: Optional[float] = None       # mean px per OBSERVATION step
    n_steps: int = 0
    max_gap: Optional[int] = None
    positions: Tuple[int, ...] = ()


def _side_steps(observations: Sequence[Observation], event_position: int, span: int,
                forward: bool, max_gap_frames: int) -> _Side:
    """
    One side of the trajectory, as the mean of PER-STEP velocities.

    WHY PER-STEP AND NOT WINDOW-ENDPOINT. An endpoint-to-event displacement smears the
    event across the whole window: with a clean synthetic reversal at frame 10, the
    endpoint form reports a 180 degree change at frames 8 through 12 alike, because every
    one of their post-windows contains the reversal. Averaging per-step UNIT vectors keeps
    the robustness of using the whole window - a single jittery detection cannot dominate -
    while no step ever crosses the event: the step ending at the event belongs to the pre
    side and the step leaving it belongs to the post side.

    A MISSING FRAME IS NEVER READ AS ZERO MOTION. Each step's velocity is its displacement
    divided by the OBSERVATION STEPS it spans, so a detection two frames later contributes
    half the per-frame velocity it would if it were adjacent. A step whose internal gap
    exceeds `max_gap_frames` is DROPPED, never averaged across.

    THE EVENT-ADJACENT STEP IS MANDATORY. Without it the side says nothing about the event
    frame specifically, only about the neighbourhood, and localisation is exactly what a
    contact candidate needs. Its absence makes the whole side unmeasurable rather than
    approximate.
    """
    out = _Side()
    if forward:
        lo, hi = event_position, min(len(observations) - 1, event_position + span)
    else:
        lo, hi = max(0, event_position - span), event_position
    dets = [i for i in range(lo, hi + 1) if observations[i].usable]
    if event_position not in dets or len(dets) < 2:
        return out
    pairs = list(zip(dets, dets[1:]))
    adjacent = pairs[0] if forward else pairs[-1]
    if (adjacent[1] - adjacent[0]) - 1 > max_gap_frames:
        return out

    ux = uy = speed = 0.0
    used: List[int] = []
    max_gap = 0
    n = 0
    for a, b in pairs:
        gap = (b - a) - 1
        if gap > max_gap_frames:
            continue
        max_gap = max(max_gap, gap)
        ca, cb = centre(observations[a].shuttle_bbox), centre(observations[b].shuttle_bbox)
        steps = float(b - a)
        vx, vy = (cb[0] - ca[0]) / steps, (cb[1] - ca[1]) / steps
        mag = math.hypot(vx, vy)
        if not _finite(vx, vy, mag):
            continue
        speed += mag
        if mag > 1e-9:
            ux += vx / mag
            uy += vy / mag
        n += 1
        used.extend((a, b))
    if n == 0:
        return out
    out.ok = True
    out.n_steps = n
    out.max_gap = max_gap
    out.ux, out.uy = ux / n, uy / n
    out.speed = speed / n
    out.positions = tuple(sorted(set(used)))
    return out


def extract_window_features(observations: Sequence[Observation], event_position: int,
                            frame_wh: Tuple[int, int],
                            pre_frames: int, post_frames: int,
                            max_gap_frames: int,
                            proximity_window_frames: int = 1
                            ) -> ContactWindowFeatures:
    """
    Measure one window. Pure, deterministic, threshold-free.

    `observations` is ordered oldest FIRST and `event_position` indexes the event frame
    inside it. Nothing outside the list is consulted, which is what makes "no candidate is
    ever built from stale evidence" a property of the signature rather than of the caller's
    discipline.
    """
    event = observations[event_position]
    w, h = int(frame_wh[0]), int(frame_wh[1])
    f = ContactWindowFeatures(
        event_frame_index=event.frame_index, event_timestamp=event.timestamp,
        event_state=event.state, frame_width=w, frame_height=h,
        frame_diagonal_px=math.hypot(w, h))

    # ---- census. Published for EVERY window, including ones that produce no candidate,
    # because "why was nothing found here" is the question a reviewer will ask.
    counts: Dict[str, int] = {}
    for i, o in enumerate(observations):
        counts[o.state] = counts.get(o.state, 0) + 1
        f.window.append({
            "frame_index": int(o.frame_index),
            "offset": int(i - event_position),
            "state": o.state,
            "bbox": (None if o.shuttle_bbox is None
                     else [round(float(v), 2) for v in o.shuttle_bbox]),
            "confidence": _r(o.shuttle_confidence),
            "racket_count": len(o.racket_bboxes),
            # filled in after the trajectory sides are resolved
            "used_for_trajectory": False,
        })
    f.state_counts = counts
    f.racket_count_event_frame = len(event.racket_bboxes)
    f.racket_count_in_window = sum(len(o.racket_bboxes) for o in observations)

    pre_side = [o for o in observations[:event_position] if o.usable]
    post_side = [o for o in observations[event_position + 1:] if o.usable]
    f.pre_observations = len(pre_side)
    f.post_observations = len(post_side)

    if not event.usable:
        # No shuttle on the event frame: there is no event to measure. Everything stays
        # None, and the census above still says exactly what the window contained.
        return f

    # ---- TRAJECTORY
    pre = _side_steps(observations, event_position, pre_frames, False, max_gap_frames)
    post = _side_steps(observations, event_position, post_frames, True, max_gap_frames)
    f.max_gap_pre_steps = pre.max_gap
    f.max_gap_post_steps = post.max_gap
    if (pre.ok and post.ok
            and f.pre_observations >= MIN_PRE_OBSERVATIONS
            and f.post_observations >= MIN_POST_OBSERVATIONS):
        pre_speed, post_speed = pre.speed, post.speed
        if _finite(pre_speed, post_speed, pre.ux, pre.uy, post.ux, post.uy):
            f.trajectory_available = True
            f.speed_pre_px_per_frame = pre_speed
            f.speed_post_px_per_frame = post_speed
            f.speed_pre_norm = pre_speed / f.frame_diagonal_px
            f.speed_post_norm = post_speed / f.frame_diagonal_px
            total = pre_speed + post_speed
            if total > 1e-9:
                f.speed_change_symmetric = abs(post_speed - pre_speed) / total
            if pre_speed > 1e-9:
                # diagnostic only. Guarded so a stationary pre-segment yields None rather
                # than an infinity the schema would have to reject.
                f.speed_change_ratio = post_speed / pre_speed
            npre = math.hypot(pre.ux, pre.uy)
            npost = math.hypot(post.ux, post.uy)
            if npre > 1e-9 and npost > 1e-9:
                cosang = (pre.ux * post.ux + pre.uy * post.uy) / (npre * npost)
                f.direction_change_deg = math.degrees(
                    math.acos(max(-1.0, min(1.0, cosang))))
            # mark what was consumed, so a reviewer can see which frames the numbers rest on
            for i in set(pre.positions) | set(post.positions):
                f.window[i]["used_for_trajectory"] = True

    # ---- PROXIMITY. Same-frame pairs only: a shuttle box and a racket box are evidence
    # about each other only when they were observed simultaneously. Minimised over a small
    # window because the racket detector misses individual frames.
    lo = max(0, event_position - int(proximity_window_frames))
    hi = min(len(observations) - 1, event_position + int(proximity_window_frames))
    best = None
    for i in range(lo, hi + 1):
        o = observations[i]
        if not o.usable or not o.racket_bboxes:
            continue
        sc = centre(o.shuttle_bbox)
        for k, rb in enumerate(o.racket_bboxes):
            rdiag = diag(rb)
            if rdiag <= 0:
                continue
            g = gap_to_box(sc, rb)
            gn = g / rdiag
            cont = containment(o.shuttle_bbox, rb)
            # deterministic: smallest normalised gap, then largest containment, then
            # earliest frame, then lowest detection index
            key = (gn, -cont, i, k)
            if best is None or key < best[0]:
                best = (key, o, k, rb, g, gn, cont, rdiag)
    if best is not None:
        _key, o, k, rb, g, gn, cont, rdiag = best
        f.proximity_available = True
        f.gap_px = g
        f.gap_over_racket_diagonal = gn
        f.gap_over_frame_diagonal = g / f.frame_diagonal_px
        f.containment = cont
        f.proximity_frame_index = int(o.frame_index)
        f.racket_detection_index = int(k)
        f.racket_bbox = [round(float(v), 2) for v in rb]
        f.racket_diagonal_px = rdiag

        # ---- CONFOUNDER GUARD. How far the shuttle moved RELATIVE TO THE SAME RACKET
        # across the window. Racket detections are not tracked, so the correspondence comes
        # from `match_racket` (highest IoU, and only if there is any overlap). Where the
        # correspondence breaks the term is None and the guard does NOT fire: an absence of
        # evidence must never manufacture a rejection.
        path, steps, prev = 0.0, 0, None
        for obs in observations:
            if not obs.usable or not obs.racket_bboxes:
                prev = None
                continue
            if prev is None:
                j = _nearest_racket_index(obs)
                prev = (obs, j) if j is not None else None
                continue
            pobs, pj = prev
            j = match_racket(obs.racket_bboxes, pobs.racket_bboxes[pj])
            # match_racket answers "which box in the FIRST list matches this box"; asked in
            # this direction it maps the previous racket forward into this frame.
            if j is None:
                prev = None
                continue
            sc_now, sc_prev = centre(obs.shuttle_bbox), centre(pobs.shuttle_bbox)
            rc_now, rc_prev = centre(obs.racket_bboxes[j]), centre(pobs.racket_bboxes[pj])
            dx = (sc_now[0] - rc_now[0]) - (sc_prev[0] - rc_prev[0])
            dy = (sc_now[1] - rc_now[1]) - (sc_prev[1] - rc_prev[1])
            d = math.hypot(dx, dy)
            if _finite(d):
                path += d
                steps += 1
            prev = (obs, j)
        if steps >= 1 and rdiag > 0:
            f.relative_motion_available = True
            f.relative_motion_steps = steps
            f.relative_motion_over_window_norm = path / rdiag

    # ---- OPTIONAL association evidence, provenance-marked and weightless by default.
    if event.associated_track_id is not None:
        f.association_available = True
        f.candidate_track_id = int(event.associated_track_id)
        f.candidate_track_provenance = event.associated_track_provenance
        if event.association_score is not None and _finite(event.association_score):
            f.association_support = min(1.0, max(0.0, float(event.association_score)))
    return f


def _nearest_racket_index(obs: Observation) -> Optional[int]:
    """Racket nearest this frame's shuttle centre. Deterministic tie-break."""
    if not obs.usable or not obs.racket_bboxes:
        return None
    sc = centre(obs.shuttle_bbox)
    best_i, best_key = None, None
    for i, rb in enumerate(obs.racket_bboxes):
        d = diag(rb)
        if d <= 0:
            continue
        key = (gap_to_box(sc, rb) / d, i)
        if best_key is None or key < best_key:
            best_i, best_key = i, key
    return best_i


# ============================================================================= the policy
class ContactPolicy:
    """
    Three states, and NO fallback threshold anywhere.

        DISABLED      nothing evaluated; the schema key is absent.
        NOT_MEASURED  enabled with a required parameter null -> every frame resolves to
                      NONE / R_POLICY_NOT_MEASURED, loudly, rather than a default deciding
                      what a contact is.
        CONFIGURED    enabled and fully specified.

    FAIL CLOSED means something specific here. `action` is `observe`: this layer adds a
    record and removes nothing, so the danger is not deletion but ASSERTION. A broken
    configuration must not be able to assert a contact - so an unusable policy evaluates
    nothing and says so, and `ConfigError` fires at config-load time so it cannot be missed.
    """

    REQUIRED = ("pre_frames", "post_frames", "max_gap_frames",
                "direction_change_threshold", "speed_change_threshold",
                "proximity_threshold", "dedup_window_frames")

    def __init__(self, cfg: Optional[dict] = None):
        c = dict(cfg or {})
        self.enabled = bool(c.get("enabled", False))
        self.mode = str(c.get("mode", "experimental"))
        self.action = str(c.get("action", "observe"))
        self.policy_version = str(c.get("policy_version", POLICY_VERSION))

        self.pre_frames = c.get("pre_frames")
        self.post_frames = c.get("post_frames")
        self.max_gap_frames = c.get("max_gap_frames")
        self.reset_gap_frames = int(c.get("reset_gap_frames", 30))
        self.proximity_window_frames = int(c.get("proximity_window_frames", 1))

        self.direction_change_threshold = c.get("direction_change_threshold")
        self.speed_change_threshold = c.get("speed_change_threshold")
        self.proximity_threshold = c.get("proximity_threshold")

        self.dedup_window_frames = c.get("dedup_window_frames")
        self.max_group_frames = int(c.get("max_group_frames", 64))

        # ---- ABLATION SWITCHES. They exist so an ablation runs the REAL decision path with
        # a term off, rather than a parallel reimplementation of it.
        self.use_proximity = bool(c.get("use_proximity", True))
        self.use_direction_change = bool(c.get("use_direction_change", True))
        self.use_speed_change = bool(c.get("use_speed_change", True))
        self.use_confounder_guard = bool(c.get("use_confounder_guard", True))
        self.confounder_containment_min = c.get("confounder_containment_min")
        self.confounder_max_relative_motion_norm = c.get(
            "confounder_max_relative_motion_norm")
        # Association evidence is RECORDED but carries no weight, and turning it on is a
        # separate decision that would need its own measurement.
        self.use_association_evidence = bool(c.get("use_association_evidence", False))

        self.missing = [k for k in self.REQUIRED if c.get(k) is None]
        # Proximity is the trigger the whole design rests on; a policy without it is not a
        # weaker version of this layer, it is a different layer.
        if not self.use_proximity:
            self.missing = self.missing + ["use_proximity"]
        if not (self.use_direction_change or self.use_speed_change):
            self.missing = self.missing + ["use_direction_change|use_speed_change"]
        if self.use_confounder_guard and (
                self.confounder_containment_min is None
                or self.confounder_max_relative_motion_norm is None):
            self.missing = self.missing + ["confounder_containment_min",
                                           "confounder_max_relative_motion_norm"]

    @property
    def state(self) -> str:
        if not self.enabled:
            return "DISABLED"
        return "NOT_MEASURED" if self.missing else "CONFIGURED"

    @property
    def usable(self) -> bool:
        return self.state == "CONFIGURED"

    # ---------------------------------------------------------------------- decision
    def decide(self, f: Optional[ContactWindowFeatures]
               ) -> Tuple[str, List[str], Optional[float]]:
        status, reasons, score, _terms = self.decide_verbose(f)
        return status, reasons, score

    def decide_verbose(self, f: Optional[ContactWindowFeatures]
                       ) -> Tuple[str, List[str], Optional[float], Dict[str, object]]:
        """
        `(status, reasons, score, terms_reached)` - ONE rule, in ONE place, shared by
        production and by the ablation harness.

        `terms_reached` names every term that was ENABLED and actually consumed a value. A
        term that is enabled but finds its evidence absent appears with value None, so
        "switched off", "switched on but starved" and "switched on and used" are three
        distinguishable states. That distinction is not decoration: the shuttle-validity
        ablation reported two arms as results before it was noticed they had received no
        input at all.

        ORDER IS DELIBERATE. Proximity gates the question. The confounder guard is consulted
        BEFORE the trajectory terms, because on this footage a racket-head false positive
        produces a large apparent direction change - the racket swings - and letting the
        trajectory terms answer first would convert the known upstream failure into a
        confident contact candidate.
        """
        terms: Dict[str, object] = {}
        if self.use_proximity:
            terms["proximity"] = None
        if self.use_confounder_guard:
            terms["confounder_guard"] = None
        if self.use_direction_change:
            terms["direction_change"] = None
        if self.use_speed_change:
            terms["speed_change"] = None
        if self.use_association_evidence:
            terms["association"] = None

        if not self.enabled:
            return NONE, [R_DISABLED], None, terms
        if not self.usable:
            return NONE, [R_POLICY_NOT_MEASURED], None, terms
        if f is None:
            return NONE, [R_WINDOW_INCOMPLETE], None, terms

        if f.event_state != OBS_DETECTED:
            return NONE, [R_NO_SHUTTLE_AT_EVENT_FRAME], None, terms
        if f.racket_count_in_window == 0:
            return NONE, [R_NO_RACKET_IN_WINDOW], None, terms

        # ---- PROXIMITY: opens the question, and can never close it.
        if not f.proximity_available:
            return NONE, [R_NO_RACKET_IN_WINDOW], None, terms
        gn = f.gap_over_racket_diagonal
        terms["proximity"] = float(gn)
        if gn > float(self.proximity_threshold):
            return NONE, [R_NOT_NEAR_ANY_RACKET], None, terms

        reasons: List[str] = []
        # Pose is not permitted at all (see `pose_support` in the record) and the reason is
        # recorded on every candidate so a consumer never has to wonder whether it was
        # simply forgotten.
        reasons.append(R_POSE_NOT_PERMITTED)
        if f.association_available:
            reasons.append(R_ASSOCIATION_EXPERIMENTAL)
            if self.use_association_evidence and f.association_support is not None:
                terms["association"] = float(f.association_support)
        else:
            reasons.append(R_ASSOCIATION_LAYER_DISABLED)

        score = self._score(f)

        # ---- CONFOUNDER GUARD, before the trajectory terms. Fires only on POSITIVE
        # evidence: high containment AND a measured relative motion small enough that the
        # detection travelled with the racket rather than through it.
        if self.use_confounder_guard:
            if f.relative_motion_available and f.containment is not None \
                    and f.relative_motion_over_window_norm is not None:
                terms["confounder_guard"] = float(f.relative_motion_over_window_norm)
                if (f.containment >= float(self.confounder_containment_min)
                        and f.relative_motion_over_window_norm
                        <= float(self.confounder_max_relative_motion_norm)):
                    return REJECTED, reasons + [R_CONFOUNDER_GEOMETRY], score, terms

        # ---- TEMPORAL SUPPORT. Missing POST-event observations resolve to AMBIGUOUS, never
        # to REJECTED and never to a contact: at the end of a rally there is genuinely no
        # post-event shuttle to observe, and calling that a refusal would be a claim.
        if not f.trajectory_available:
            return AMBIGUOUS, reasons + [R_INSUFFICIENT_TEMPORAL_SUPPORT], score, terms

        dir_score = f.direction_change_score()
        spd_score = f.speed_change_score()
        dir_ok = spd_ok = False
        if self.use_direction_change and dir_score is not None:
            terms["direction_change"] = float(dir_score)
            dir_ok = f.direction_change_deg >= float(self.direction_change_threshold)
        if self.use_speed_change and spd_score is not None:
            terms["speed_change"] = float(spd_score)
            spd_ok = spd_score >= float(self.speed_change_threshold)

        full_support = (f.pre_observations >= int(self.pre_frames)
                        and f.post_observations >= int(self.post_frames))
        if not full_support:
            reasons.append(R_PARTIAL_SUPPORT)

        if dir_ok and spd_ok:
            if full_support:
                return HIGH_EVIDENCE, reasons + [R_DIRECTION_AND_SPEED_CHANGE], score, terms
            return CANDIDATE, reasons + [R_DIRECTION_AND_SPEED_CHANGE], score, terms
        if dir_ok:
            return CANDIDATE, reasons + [R_DIRECTION_CHANGE], score, terms
        if spd_ok:
            return CANDIDATE, reasons + [R_SPEED_CHANGE], score, terms
        return NONE, [R_NO_TRAJECTORY_CHANGE], None, terms

    def _score(self, f: ContactWindowFeatures) -> Optional[float]:
        """
        Equally weighted mean of the ENABLED evidence terms that were actually present.

        NOT a calibrated probability of contact, and the schema forbids naming it one.
        Nothing has been calibrated to an outcome frequency because no contact ground truth
        exists to calibrate against. Terms that are absent are OMITTED, never substituted
        with zero: averaging in a zero for an unmeasured term would silently penalise a
        window for what could not be observed.
        """
        parts = []
        if self.use_proximity:
            parts.append(f.proximity_score())
        if self.use_direction_change:
            parts.append(f.direction_change_score())
        if self.use_speed_change:
            parts.append(f.speed_change_score())
        vals = [v for v in parts if v is not None and _finite(v)]
        if not vals:
            return None
        return min(1.0, max(0.0, sum(vals) / len(vals)))

    def evidence_terms(self, f: Optional[ContactWindowFeatures]) -> Tuple[dict, dict]:
        """
        `(evidence, provenance)` - the seven published terms and why each null is null.

        Built here rather than in the record writer so the value and the explanation for its
        absence cannot drift apart.
        """
        ev = {k: None for k in EVIDENCE_KEYS}
        pv = {k: EV_ABSENT for k in EVIDENCE_KEYS}
        # STRUCTURAL, not a configuration choice: `pose_quality.ALWAYS_RESTRICTED` contains
        # `shuttle_contact_determination` and `wrist_trajectory` at EVERY quality level,
        # including HIGH. The already-shipped pose policy therefore forbids exactly the
        # feature this layer would want, so pose evidence is never consumed.
        pv["pose_support"] = EV_NOT_PERMITTED
        if f is None:
            return ev, pv
        for key, value in (("proximity", f.proximity_score()),
                           ("trajectory_change", f.trajectory_change_score()),
                           ("direction_change", f.direction_change_score()),
                           ("speed_change", f.speed_change_score())):
            if value is not None:
                ev[key] = round(float(value), 4)
                pv[key] = EV_PRESENT
        if self.pre_frames is not None and self.post_frames is not None:
            ts = f.temporal_support_score(int(self.pre_frames), int(self.post_frames))
            if ts is not None:
                ev["temporal_support"] = round(float(ts), 4)
                pv["temporal_support"] = EV_PRESENT
        if f.association_available and f.association_support is not None:
            ev["association_support"] = round(float(f.association_support), 4)
            pv["association_support"] = EV_PRESENT
        else:
            pv["association_support"] = EV_LAYER_DISABLED
        return ev, pv

    def to_dict(self) -> dict:
        return {
            "enabled": self.enabled, "state": self.state, "mode": self.mode,
            "action": self.action, "policy_version": self.policy_version,
            "pre_frames": self.pre_frames, "post_frames": self.post_frames,
            "max_gap_frames": self.max_gap_frames,
            "reset_gap_frames": self.reset_gap_frames,
            "proximity_window_frames": self.proximity_window_frames,
            "direction_change_threshold": self.direction_change_threshold,
            "speed_change_threshold": self.speed_change_threshold,
            "proximity_threshold": self.proximity_threshold,
            "dedup_window_frames": self.dedup_window_frames,
            "max_group_frames": self.max_group_frames,
            "use_proximity": self.use_proximity,
            "use_direction_change": self.use_direction_change,
            "use_speed_change": self.use_speed_change,
            "use_confounder_guard": self.use_confounder_guard,
            "confounder_containment_min": self.confounder_containment_min,
            "confounder_max_relative_motion_norm":
                self.confounder_max_relative_motion_norm,
            "use_association_evidence": self.use_association_evidence,
            "evidence_space": "IMAGE_SPACE",
            "uses_court_evidence": False,
            "uses_pose_evidence": False,
            "unmeasured_parameters": list(self.missing),
        }


# ====================================================================== deduplication
class _Group:
    """
    One physical incident, not one frame.

    A contact spans several frames of a 30-60 fps stream, so neighbouring candidate frames
    are the SAME event and must not become several. The group keeps every member's
    `(frame_index, status, score)` - bounded by `max_group_frames` - and the full payload of
    only the best member PER STATUS, which is what keeps memory a function of the window
    rather than of the run.
    """

    def __init__(self, dedup_window_frames: int, max_group_frames: int):
        self.dedup_window = int(dedup_window_frames)
        self.max_members = max(1, int(max_group_frames))
        self.members: List[Tuple[int, str, Optional[float]]] = []
        # status -> (rank_key, frame_index, payload). One payload per status keeps memory a
        # function of the window rather than of the run.
        self.best: Dict[str, Tuple[tuple, int, dict]] = {}
        self.first_frame: Optional[int] = None
        self.last_frame: Optional[int] = None
        self.truncated = False

    def __len__(self) -> int:
        return len(self.members)

    def expired(self, frame_index: int) -> bool:
        """
        Has enough quiet time passed that `frame_index` is a DIFFERENT incident?

        This is the only rule that separates two contacts, and its window is selected from
        the MEASURED distribution of candidate spacing, not chosen for looking reasonable.
        """
        if self.last_frame is None:
            return False
        return (frame_index - self.last_frame) > self.dedup_window

    def full(self) -> bool:
        """
        Memory bound, and also a semantic one.

        A run of candidates longer than this is not one contact, so continuing to merge
        would join temporally distant incidents without evidence. Truncation is counted and
        published rather than silent.
        """
        return len(self.members) >= self.max_members

    @staticmethod
    def rank_key(frame_index: int, gap_over_racket_diagonal: Optional[float],
                 score: Optional[float]) -> tuple:
        """
        WHICH frame of the group is published as THE event. Smallest key wins.

        CLOSEST MEASURED APPROACH FIRST, not highest score. A contact happens at the instant
        of closest approach, and that is a directly measured quantity. Score is a blend of
        proximity with trajectory change, and trajectory change is unavoidably smeared across
        the window - every frame whose forward window contains a reversal reports one - so
        ranking by score would systematically misplace the event timing. Score breaks ties,
        then the lowest frame index, so the choice is fully deterministic and independent of
        arrival order.
        """
        gap = (float("inf") if gap_over_racket_diagonal is None
               else float(gap_over_racket_diagonal))
        sc = -1.0 if score is None else float(score)
        return (gap, -sc, int(frame_index))

    def add(self, frame_index: int, status: str, score: Optional[float],
            gap_over_racket_diagonal: Optional[float], payload: dict) -> None:
        self.members.append((int(frame_index), status, score))
        if self.first_frame is None:
            self.first_frame = int(frame_index)
        self.last_frame = int(frame_index)
        key = self.rank_key(frame_index, gap_over_racket_diagonal, score)
        prev = self.best.get(status)
        if prev is None or key < prev[0]:
            self.best[status] = (key, int(frame_index), payload)

    def status(self) -> str:
        """The best-ranked status present. A group is one incident, so it gets one verdict."""
        return max(self.best, key=lambda s: _STATUS_RANK.get(s, -1))

    def peak(self) -> Tuple[str, Optional[float], int, dict]:
        st = self.status()
        _key, frame_index, payload = self.best[st]
        return st, payload.get("score"), frame_index, payload

    def status_counts(self) -> Dict[str, int]:
        out: Dict[str, int] = {}
        for _fi, st, _sc in self.members:
            out[st] = out.get(st, 0) + 1
        return out

    def member_frames(self) -> List[int]:
        return [fi for fi, _st, _sc in self.members]

    def is_mixed(self) -> bool:
        return len({st for _fi, st, _sc in self.members}) > 1


# ========================================================================== the detector
# ============================================== the frame-level observation, exposed
# ADDITIVE AND READ-ONLY. This class publishes NOTHING new into the record and changes NO
# behaviour; it exposes the per-window decision this component already computes and then
# hands to its own de-duplicating grouper.
#
# WHY IT EXISTS
#     `system.contact_candidate` is already a DE-DUPLICATED GROUP - one record per group,
#     carrying the peak's evidence plus `member_frames`. The per-window decision that fed
#     that grouper was never observable from outside, so a downstream layer could only ever
#     re-group already-grouped output.
#
#     TEMPORAL_CONTACT_EVENT_SEGMENTATION needs the frame-level stream, so it is exposed
#     here rather than reconstructed. Reconstructing it downstream would mean a second
#     implementation of this component's rule, which is exactly the failure this project has
#     already paid for twice.
#
# WHAT IS DELIBERATELY NOT CHANGED
#     This component's own grouping, its peak selection, its published record and its stats
#     are untouched. With segmentation disabled nothing reads `last_observation` at all.
@dataclasses.dataclass(frozen=True)
class WindowObservation:
    """
    One frame-level contact decision, as this component made it.

    `frame_index` is the EVENT frame the decision is about, not the frame on which it became
    computable - those differ by `post_frames` and both are carried, because a downstream
    layer that reported the wrong one would misplace every event boundary.

    Every evidence field is Optional and None means UNMEASURABLE, never zero - the same rule
    the rest of this module follows. `gap_over_racket_diagonal` is singled out because it is
    the quantity this component's own peak selection uses, and a downstream layer must
    PRESERVE that choice rather than invent a different one.
    """
    frame_index: int
    timestamp: float
    status: str
    computed_on_frame_index: int
    score: Optional[float] = None
    gap_over_racket_diagonal: Optional[float] = None
    direction_change_deg: Optional[float] = None
    temporal_support: Optional[float] = None
    containment: Optional[float] = None
    relative_motion_over_window_norm: Optional[float] = None
    racket_bbox: Optional[Tuple[float, float, float, float]] = None
    racket_detection_index: Optional[int] = None
    racket_scope_frame_index: Optional[int] = None
    event_state: str = OBS_DETECTED
    reasons: Tuple[str, ...] = ()

    @property
    def is_event(self) -> bool:
        """Whether this observation asserts a candidate was formed at all."""
        return self.status in CONTACT_EVENT_STATUSES

    @property
    def is_positive(self) -> bool:
        return self.status in CONTACT_POSITIVE_STATUSES

    def to_dict(self) -> dict:
        return {
            "frame_index": int(self.frame_index),
            "timestamp_s": round(float(self.timestamp), 4),
            "status": self.status,
            "computed_on_frame_index": int(self.computed_on_frame_index),
            "score": _r(self.score),
            "gap_over_racket_diagonal": _r(self.gap_over_racket_diagonal),
            "direction_change_deg": _r(self.direction_change_deg, 2),
            "temporal_support": _r(self.temporal_support),
            "containment": _r(self.containment),
            "relative_motion_over_window_norm": _r(
                self.relative_motion_over_window_norm),
            "racket_detection_index": (None if self.racket_detection_index is None
                                       else int(self.racket_detection_index)),
            "racket_scope_frame_index": (None if self.racket_scope_frame_index is None
                                         else int(self.racket_scope_frame_index)),
            "event_state": self.event_state,
            "reasons": list(self.reasons),
        }


def empty_record(status: str = NONE, reasons: Optional[Sequence[str]] = None,
                 policy_version: str = POLICY_VERSION, enabled: bool = False,
                 mode: str = "experimental", action: str = "observe",
                 emitted_on_frame_index: Optional[int] = None) -> dict:
    """A record that asserts nothing. Every optional field present and null."""
    return {
        "enabled": bool(enabled),
        "mode": mode,
        "action": action,
        "policy_version": policy_version,
        "status": status,
        "event_id": None,
        "event_key": None,
        "frame_index": None,
        "timestamp_s": None,
        "emitted_on_frame_index": (None if emitted_on_frame_index is None
                                   else int(emitted_on_frame_index)),
        "latency_frames": None,
        "member_frames": [],
        "member_status_counts": {},
        "shuttle_track_window": {"frames": []},
        "candidate_racket": {"detection_index": None, "index_scope_frame": None,
                             "bbox": None},
        "candidate_player": {"track_id": None, "provenance": None,
                             "evidence_source": None},
        "evidence": {k: None for k in EVIDENCE_KEYS},
        "evidence_raw": {},
        # `pose_support` is NOT_PERMITTED even on a record that asserts nothing, because the
        # reason it is null is structural and does not depend on this frame.
        "evidence_provenance": {k: (EV_NOT_PERMITTED if k == "pose_support" else EV_ABSENT)
                                for k in EVIDENCE_KEYS},
        "score": None,
        "reasons": list(reasons or []),
    }


class ContactDetector:
    """
    One instance per video. Frame-synchronous, streaming, CPU-only, deterministic.

    It NEVER edits, moves, withholds or invents a detection. `observe()` returns the record
    to publish on THIS frame; whether anything downstream ever acts on it is a separate,
    unmade decision.
    """

    def __init__(self, cfg: Optional[dict] = None, video_id: str = "",
                 frame_wh: Tuple[int, int] = (0, 0)):
        self.policy = ContactPolicy(cfg)
        self.video_id = str(video_id)
        self.frame_wh = (int(frame_wh[0]), int(frame_wh[1]))
        self.buffer: Optional[ContactBuffer] = None
        if self.policy.usable:
            self.buffer = ContactBuffer(
                pre_frames=int(self.policy.pre_frames),
                post_frames=int(self.policy.post_frames),
                extra=int(self.policy.dedup_window_frames) + 1,
                reset_gap_frames=int(self.policy.reset_gap_frames))
        self._group: Optional[_Group] = None
        self._last_event_frame: Optional[int] = None
        # ADDITIVE, READ-ONLY. The frame-level decision from the most recent `observe()`, or
        # None when no window was evaluable. Declared here so the attribute always exists,
        # including before the first frame and when the policy is unusable.
        self.last_observation: Optional[WindowObservation] = None

        self.frames_seen = 0
        self.frames_with_shuttle = 0
        self.windows_evaluated = 0
        self.events_emitted = 0
        self.groups_dropped_on_reset = 0
        self.groups_truncated = 0
        self.frames_unevaluable_at_tail = 0
        self.max_observed_latency = 0
        self.status_counts = collections.Counter()
        self.frame_status_counts = collections.Counter()
        self.reason_counts = collections.Counter()
        self.observation_state_counts = collections.Counter()
        self.terms_enabled = collections.Counter()
        self.terms_reached = collections.Counter()
        self.evidence_available = collections.Counter()
        self.flushed_events: List[dict] = []

    # ------------------------------------------------------------------ latency bound
    @property
    def latency_bound_frames(self) -> Optional[int]:
        """
        Worst-case frames between an event and the record that names it.

        `post_frames` for the forward window, `dedup_window_frames + 1` for the group to
        close and be seen to have closed, and `max_group_frames - 1` for the case where the
        peak is the FIRST member of a long run. Independent of video length.
        """
        if not self.policy.usable:
            return None
        return (int(self.policy.post_frames) + int(self.policy.dedup_window_frames) + 1
                + max(0, int(self.policy.max_group_frames) - 1))

    @property
    def typical_latency_frames(self) -> Optional[int]:
        """Latency for a single-frame group, which is the common case."""
        if not self.policy.usable:
            return None
        return int(self.policy.post_frames) + int(self.policy.dedup_window_frames) + 1

    # ---------------------------------------------------------------------- the frame
    def observe(self, frame_index: int, timestamp: float,
                shuttle: Optional[dict], rackets: Sequence[dict],
                shuttle_status: str = COMPONENT_STATUS_OK,
                withheld_upstream: bool = False,
                shot_id: Optional[int] = None, is_shot_boundary: bool = False,
                players: Optional[Sequence[dict]] = None) -> dict:
        """
        One frame in, one record out. Never raises on data.

        The record published on this frame describes either NOTHING (`status: NONE`) or ONE
        de-duplicated event whose group closed here. It never describes the current frame's
        own candidacy, because that cannot be known until the forward window exists.
        """
        self.frames_seen += 1
        # CLEARED FIRST, EVERY FRAME. A downstream reader must never be able to pick up the
        # previous frame's decision: "no window was evaluable on this frame" and "a window was
        # evaluated and produced nothing" are different facts, and a stale value would make
        # them indistinguishable while silently duplicating an observation.
        self.last_observation: Optional[WindowObservation] = None
        base = empty_record(
            status=NONE, policy_version=self.policy.policy_version,
            enabled=self.policy.enabled, mode=self.policy.mode,
            action=self.policy.action, emitted_on_frame_index=frame_index)

        if not self.policy.enabled:
            return self._finish(base, [R_DISABLED])
        if not self.policy.usable or self.buffer is None:
            return self._finish(base, [R_POLICY_NOT_MEASURED])

        reset_reason, sequence_ok = self.buffer.begin_frame(
            frame_index, timestamp, shot_id, is_shot_boundary)
        if reset_reason is not None:
            self._drop_group()

        state = classify_observation(shuttle, shuttle_status, withheld_upstream,
                                     sequence_ok)
        self.observation_state_counts[state] += 1
        if state == OBS_DETECTED:
            self.frames_with_shuttle += 1

        self.buffer.push(self._observation(frame_index, timestamp, state, shuttle,
                                          rackets, shot_id, players))

        emitted, window_reasons = self._evaluate_and_group(frame_index)
        if emitted is not None:
            return emitted
        # A NONE record still has to say WHY nothing was published. That is an EXPLANATION,
        # not an assertion - it names no event, no racket, no player and no score - and
        # without it a consumer cannot tell "no racket in the window" from "the window is not
        # complete yet" from "the layer is broken".
        pending = list(window_reasons)
        if reset_reason is not None:
            pending.append(reset_reason)
        if not pending:
            pending.append(R_WINDOW_INCOMPLETE)
        return self._finish(base, pending)

    def _observation(self, frame_index, timestamp, state, shuttle, rackets, shot_id,
                     players) -> Observation:
        boxes = []
        for d in (rackets or []):
            if isinstance(d, dict) and valid_box(d.get("bbox")):
                boxes.append(tuple(float(v) for v in d["bbox"][:4]))
        sb = sconf = None
        if state == OBS_DETECTED and isinstance(shuttle, dict):
            sb = tuple(float(v) for v in shuttle["bbox"][:4])
            c = shuttle.get("confidence")
            sconf = float(c) if _finite(c) else None
        tid, prov, ascore = self._association_for(players)
        return Observation(
            frame_index=int(frame_index), timestamp=float(timestamp), state=state,
            shuttle_bbox=sb, shuttle_confidence=sconf, racket_bboxes=tuple(boxes),
            shot_id=shot_id, associated_track_id=tid,
            associated_track_provenance=prov, association_score=ascore)

    @staticmethod
    def _association_for(players) -> Tuple[Optional[int], Optional[str], Optional[float]]:
        """
        OPTIONAL, provenance-marked player evidence, read-only.

        Returns `(track_id, provenance, score)` and `(None, None, None)` when the racket
        association layer is off - which it is in production. A PREDICTED player is NEVER
        named: the detector did not see that player on that frame, so naming them would
        attribute a contact candidate to a box nobody observed.
        """
        best = None
        for p in (players or []):
            if not isinstance(p, dict):
                continue
            if p.get("provenance") == "predicted":
                continue
            ra = p.get("racket_association")
            if not isinstance(ra, dict) or ra.get("status") != "ASSOCIATED":
                continue
            sc = ra.get("association_score")
            sc = float(sc) if _finite(sc) else None
            key = (-(sc if sc is not None else -1.0), int(p.get("local_track_id", 0)))
            if best is None or key < best[0]:
                best = (key, int(p.get("local_track_id")), p.get("provenance"), sc)
        return (None, None, None) if best is None else (best[1], best[2], best[3])

    # ------------------------------------------------------------- evaluate + group
    def _evaluate_and_group(self, emitting_frame_index: int
                            ) -> Tuple[Optional[dict], List[str]]:
        """
        `(emitted_record_or_None, reasons_for_publishing_nothing)`.

        The second element exists so a NONE record can explain itself. It carries the WINDOW's
        reasons, which describe event frame `emitting_frame_index - post_frames`, not this
        frame - and that is why it is returned separately rather than written into the record
        here, where it could be mistaken for a claim about the emitting frame.
        """
        win = self.buffer.window()
        if win is None:
            return None, [R_WINDOW_INCOMPLETE]
        observations, event_position = win
        event = observations[event_position]
        self.windows_evaluated += 1

        f = extract_window_features(
            observations, event_position, self.frame_wh,
            pre_frames=int(self.policy.pre_frames),
            post_frames=int(self.policy.post_frames),
            max_gap_frames=int(self.policy.max_gap_frames),
            proximity_window_frames=int(self.policy.proximity_window_frames))
        status, reasons, score, terms = self.policy.decide_verbose(f)

        # ADDITIVE, READ-ONLY EXPOSURE. Set here and nowhere else, and cleared at the top of
        # every `observe()`, so it can never be read stale: a caller that finds it None knows
        # no window was evaluable on this frame, which is a different fact from "the window
        # was evaluated and found nothing".
        self.last_observation = WindowObservation(
            frame_index=int(f.event_frame_index),
            timestamp=float(f.event_timestamp),
            status=status,
            computed_on_frame_index=int(emitting_frame_index),
            score=score,
            gap_over_racket_diagonal=f.gap_over_racket_diagonal,
            direction_change_deg=f.direction_change_deg,
            temporal_support=f.temporal_support_score(int(self.policy.pre_frames),
                                                     int(self.policy.post_frames)),
            containment=f.containment,
            relative_motion_over_window_norm=f.relative_motion_over_window_norm,
            racket_bbox=(None if f.racket_bbox is None
                         else tuple(float(v) for v in f.racket_bbox)),
            racket_detection_index=f.racket_detection_index,
            racket_scope_frame_index=f.proximity_frame_index,
            event_state=f.event_state,
            reasons=tuple(reasons))

        for name, value in terms.items():
            self.terms_enabled[name] += 1
            if value is not None:
                self.terms_reached[name] += 1
        for name, present in (("shuttle_at_event", f.event_state == OBS_DETECTED),
                              ("racket_in_window", f.racket_count_in_window > 0),
                              ("proximity", f.proximity_available),
                              ("trajectory", f.trajectory_available),
                              ("relative_motion", f.relative_motion_available),
                              ("association", f.association_available)):
            if present:
                self.evidence_available[name] += 1
        self.frame_status_counts[status] += 1

        emitted = None
        if status in CONTACT_EVENT_STATUSES:
            if self._group is not None:
                if self._group.full() and not self._group.expired(event.frame_index):
                    # Still inside the dedup window but out of room: split, and SAY SO.
                    self._group.truncated = True
                    self.groups_truncated += 1
                    emitted = self._close_group(emitting_frame_index)
                elif self._group.expired(event.frame_index):
                    emitted = self._close_group(emitting_frame_index)
            if self._group is None:
                self._group = _Group(int(self.policy.dedup_window_frames),
                                     int(self.policy.max_group_frames))
            self._group.add(event.frame_index, status, score,
                            f.gap_over_racket_diagonal,
                            self._payload(f, status, reasons, score))
        elif self._group is not None and self._group.expired(event.frame_index):
            emitted = self._close_group(emitting_frame_index)
        return emitted, list(reasons)

    def _payload(self, f: ContactWindowFeatures, status: str, reasons: Sequence[str],
                 score: Optional[float]) -> dict:
        ev, pv = self.policy.evidence_terms(f)
        return {
            "frame_index": int(f.event_frame_index),
            "timestamp_s": round(float(f.event_timestamp), 4),
            "status": status,
            "score": _r(score),
            "reasons": list(reasons),
            "shuttle_track_window": f.window_dict(),
            "candidate_racket": {
                "detection_index": f.racket_detection_index,
                # SCOPED. The record is emitted on a LATER frame, so an unscoped
                # within-frame index would resolve against the wrong frame's `rackets`
                # array. The bbox is published too, so a consumer never has to resolve it.
                "index_scope_frame": f.proximity_frame_index,
                "bbox": f.racket_bbox,
            },
            "candidate_player": {
                "track_id": f.candidate_track_id,
                "provenance": f.candidate_track_provenance,
                "evidence_source": ("EXPERIMENTAL_ASSOCIATION" if f.association_available
                                    else "DISABLED"),
            },
            "evidence": ev,
            "evidence_raw": f.raw_dict(),
            "evidence_provenance": pv,
        }

    def _close_group(self, emitting_frame_index: int) -> Optional[dict]:
        g, self._group = self._group, None
        if g is None or not g.best:
            return None
        status, score, peak_frame, payload = g.peak()
        reasons = list(payload["reasons"])
        if g.is_mixed():
            reasons.append(R_MIXED_GROUP)
        if g.truncated:
            reasons.append(R_GROUP_TRUNCATED)

        rec = empty_record(status=status, policy_version=self.policy.policy_version,
                           enabled=True, mode=self.policy.mode, action=self.policy.action,
                           emitted_on_frame_index=emitting_frame_index)
        rec.update({
            "event_id": event_id_for(self.video_id, peak_frame),
            "event_key": event_key_for(self.video_id, peak_frame),
            "frame_index": int(peak_frame),
            "timestamp_s": payload["timestamp_s"],
            "latency_frames": int(emitting_frame_index) - int(peak_frame),
            "member_frames": g.member_frames(),
            "member_status_counts": g.status_counts(),
            "shuttle_track_window": payload["shuttle_track_window"],
            "candidate_racket": payload["candidate_racket"],
            "candidate_player": payload["candidate_player"],
            "evidence": payload["evidence"],
            "evidence_raw": payload["evidence_raw"],
            "evidence_provenance": payload["evidence_provenance"],
            "score": score if score is None else round(float(score), 4),
        })
        self.events_emitted += 1
        self._last_event_frame = int(peak_frame)
        self.max_observed_latency = max(self.max_observed_latency,
                                        int(rec["latency_frames"]))
        return self._finish(rec, reasons)

    def _drop_group(self) -> None:
        """
        A reset DISCARDS the pending group. It is never emitted.

        Emitting a group whose window straddles a cut would publish an event assembled from
        two different shots. The count is kept so the loss is measurable rather than
        invisible.
        """
        if self._group is not None and self._group.best:
            self.groups_dropped_on_reset += 1
        self._group = None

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
        Close the pending group at end of video.

        The JSONL is written once per frame and is never rewritten, so an event whose group
        is still open when the video ends has no later frame to be emitted on. It is
        returned here and published in the RUN MANIFEST instead - not injected into the last
        frame's record, which would attribute an event to a frame it did not occur on.

        The final `post_frames` frames also never acquire a forward window; they are counted
        as `frames_unevaluable_at_tail` rather than silently reported as NONE.
        """
        if self.policy.usable:
            self.frames_unevaluable_at_tail = min(int(self.policy.post_frames),
                                                 self.frames_seen)
        out = []
        if self._group is not None and self._group.best:
            status, score, peak_frame, payload = self._group.peak()
            out.append({
                "event_id": event_id_for(self.video_id, peak_frame),
                "event_key": event_key_for(self.video_id, peak_frame),
                "status": status,
                "frame_index": int(peak_frame),
                "timestamp_s": payload["timestamp_s"],
                "score": score if score is None else round(float(score), 4),
                "member_frames": self._group.member_frames(),
                "member_status_counts": self._group.status_counts(),
                "reasons": list(payload["reasons"]),
                "not_published_in_jsonl_because":
                    "the group was still open when the video ended and the JSONL is "
                    "written once per frame",
            })
        self._group = None
        self.flushed_events = out
        return out

    # ---------------------------------------------------------------------- reporting
    def stats(self) -> dict:
        return {
            **self.policy.to_dict(),
            "video_id": self.video_id,
            "frame_width": self.frame_wh[0],
            "frame_height": self.frame_wh[1],
            "frames_seen": int(self.frames_seen),
            "frames_with_shuttle": int(self.frames_with_shuttle),
            "windows_evaluated": int(self.windows_evaluated),
            "events_emitted": int(self.events_emitted),
            "groups_dropped_on_reset": int(self.groups_dropped_on_reset),
            "groups_truncated": int(self.groups_truncated),
            "frames_unevaluable_at_tail": int(self.frames_unevaluable_at_tail),
            "typical_latency_frames": self.typical_latency_frames,
            "latency_bound_frames": self.latency_bound_frames,
            "max_observed_latency_frames": int(self.max_observed_latency),
            # Per-EVENT statuses (what a consumer sees) and per-WINDOW statuses (what the
            # policy decided before de-duplication). Both, because the ratio between them
            # IS the de-duplication rate.
            "published_status_counts": {k: int(v) for k, v
                                        in sorted(self.status_counts.items())},
            "window_status_counts": {k: int(v) for k, v
                                     in sorted(self.frame_status_counts.items())},
            "reason_counts": {k: int(v) for k, v in sorted(self.reason_counts.items())},
            "observation_state_counts": {k: int(v) for k, v in
                                         sorted(self.observation_state_counts.items())},
            "terms_enabled": {k: int(v) for k, v in sorted(self.terms_enabled.items())},
            "terms_reached": {k: int(v) for k, v in sorted(self.terms_reached.items())},
            "starved_terms": sorted(k for k in self.terms_enabled
                                    if self.terms_reached[k] == 0),
            "evidence_available": {k: int(v) for k, v
                                   in sorted(self.evidence_available.items())},
            "buffer_held": (0 if self.buffer is None else self.buffer.held),
            "buffer_capacity": (None if self.buffer is None else self.buffer.capacity),
            "resets": ({} if self.buffer is None
                       else {k: int(v) for k, v in sorted(self.buffer.resets.items())}),
            "flushed_events": list(self.flushed_events),
            "contact_accuracy": "NOT_MEASURED",
            "contact_accuracy_note":
                "no contact/hit ground truth exists in this repository, so contact "
                "precision and recall are not measured and are not reported",
        }
