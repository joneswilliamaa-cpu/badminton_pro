"""
RALLY SEGMENTATION - temporally coherent periods of probable badminton play.

THE ONE QUESTION THIS ANSWERS
    "Over which frame intervals does the evidence available to this pipeline stay
    consistent with a rally being in progress, and where does that consistency begin and
    end?"

THE QUESTION IT REFUSES
    "Was this a rally?" Nothing here can answer that. A rally is defined by the rules of
    badminton - a serve, a sequence of legal strikes, a point - and this layer sees none of
    those. It sees a shuttle detection, some player boxes, a court homography and a camera
    cut. Those are consistent with a rally and also consistent with a knock-up, a warm-up,
    a replay, and a player picking the shuttle off the floor.

    So the published statuses are RALLY_CANDIDATE and RALLY_OBSERVATION. The word
    CONFIRMED does not appear as a status, a key, or a boolean, and the schema rejects it.

WHAT MAKES THIS LAYER DIFFERENT FROM THE ONES ABOVE IT
    Shot feature extraction and shot classification both read layers that ship DISABLED, so
    on real footage they produce UNAVAILABLE on every frame. This layer does not. Its
    evidence - court validity, player tracks, shuttle detection at 0.55, and the camera
    shot-boundary detector - is ALL production-enabled today. It therefore produces real
    rally candidates on real footage without enabling anything.

    That makes it more useful and more dangerous at the same time. Output that looks
    plausible invites being believed, so the honesty burden here is heavier, not lighter:
    RALLY_BOUNDARY_ACCURACY is NOT_MEASURED, no rally ground truth exists anywhere in this
    repository, and a temporally coherent segment is not a rally.

TWO EVIDENCE MODES
    ANCHORED       requires VALIDATED_CONTACT_EVENT. Structurally implemented, and
                   unreachable: no layer in this repository produces a validated contact
                   event, so enabling this mode raises ConfigError rather than running and
                   quietly finding nothing.
    OBSERVATIONAL  uses only what is actually available. Output is always RALLY_CANDIDATE
                   or RALLY_OBSERVATION, and always NOT_VALIDATED.

"CONTACT LAYER DISABLED" IS NOT "NO CONTACT"
    These are different facts and the evidence model keeps them apart. A disabled layer
    yields UNAVAILABLE. A layer that ran and found nothing yields MISSING. Collapsing them
    would let "we did not look" be read as "we looked and there was nothing", which is
    exactly the inference that would turn a detector dropout into a rally boundary.

THE GAP CLOCK WATCHES THE SHUTTLE, NOT "ANY EVIDENCE"
    A rally is the shuttle being in play. Two players standing on court between rallies
    keep the player signals true indefinitely, so an end condition measured over all
    supporting evidence never fires and consecutive rallies merge into one. That was
    observed here, not hypothesised: three distinct rallies separated by three seconds of
    dead time merged into a single 27-second candidate. The threshold is applied to the
    time since the last SHUTTLE detection.

A MISSING SHUTTLE IS NOT A RALLY ENDING
    Shuttle recall plateaus near 0.68 in this repository, and roughly 65% of misses are
    NO_RESPONSE rather than a displaced box. A rule that ended a rally on the first missing
    detection would end roughly a third of all rallies mid-flight. Missing shuttle drives
    RALLY_AMBIGUOUS; only a gap exceeding a declared duration drives RALLY_ENDED, and the
    two states stay distinguishable in the output.

TIME, NOT FRAMES
    Every temporal bound is in SECONDS and converted with the source frame rate. The
    contact segmentation layer above carries a documented FPS dependence because its window
    is in frames and its corpus mixed 30 and 60 fps; this layer does not repeat that.
"""
from __future__ import annotations

import collections
import dataclasses
import hashlib
import math
from typing import Any, Deque, Dict, List, Optional, Sequence, Tuple

POLICY_VERSION = "rally_segmentation/1"
SCHEMA_VERSION = "rally/1"

# ==================================================================== lifecycle states
NO_RALLY = "NO_RALLY"
RALLY_CANDIDATE = "RALLY_CANDIDATE"
RALLY_ACTIVE = "RALLY_ACTIVE"
RALLY_AMBIGUOUS = "RALLY_AMBIGUOUS"
RALLY_ENDED = "RALLY_ENDED"
RALLY_UNAVAILABLE = "RALLY_UNAVAILABLE"
LIFECYCLE_STATES = (NO_RALLY, RALLY_CANDIDATE, RALLY_ACTIVE, RALLY_AMBIGUOUS, RALLY_ENDED,
                    RALLY_UNAVAILABLE)

# States in which a rally object exists.
OPEN_STATES = (RALLY_CANDIDATE, RALLY_ACTIVE, RALLY_AMBIGUOUS)

# ==================================================================== published status
# What the record CLAIMS, as distinct from where the machine IS. Deliberately never
# CONFIRMED_RALLY, and deliberately not derivable into one by any consumer.
ST_RALLY_CANDIDATE = "RALLY_CANDIDATE"
ST_RALLY_OBSERVATION = "RALLY_OBSERVATION"
ST_NO_RALLY = "NO_RALLY"
ST_UNAVAILABLE = "RALLY_UNAVAILABLE"
STATUSES = (ST_RALLY_CANDIDATE, ST_RALLY_OBSERVATION, ST_NO_RALLY, ST_UNAVAILABLE)

NOT_VALIDATED = "NOT_VALIDATED"
VALIDATED = "VALIDATED"

# ==================================================================== boundary semantics
START_CANDIDATE = "START_CANDIDATE"
START_OBSERVED = "START_OBSERVED"
START_VALIDATED = "START_VALIDATED"
END_CANDIDATE = "END_CANDIDATE"
END_OBSERVED = "END_OBSERVED"
END_VALIDATED = "END_VALIDATED"
ONGOING = "ONGOING"
START_STATUSES = (START_CANDIDATE, START_OBSERVED, START_VALIDATED)
END_STATUSES = (END_CANDIDATE, END_OBSERVED, END_VALIDATED, ONGOING)
# Only reachable from a VALIDATED_CONTACT_EVENT. Nothing in this build produces one, so
# these never appear; they exist so a future validated layer needs no contract change.
VALIDATED_BOUNDARY_STATUSES = (START_VALIDATED, END_VALIDATED)

# ==================================================================== evidence
MEASURED = "MEASURED"
MISSING = "MISSING"
UNAVAILABLE = "UNAVAILABLE"
AMBIGUOUS = "AMBIGUOUS"
AVAILABILITY_STATES = (MEASURED, MISSING, UNAVAILABLE, AMBIGUOUS)

# The evidence classes the brief requires be kept apart.
VALIDATED_EVIDENCE = "VALIDATED_EVIDENCE"
MEASURED_EXPERIMENTAL_EVIDENCE = "MEASURED_EXPERIMENTAL_EVIDENCE"
EVIDENCE_CLASSES = (VALIDATED_EVIDENCE, MEASURED_EXPERIMENTAL_EVIDENCE, MISSING,
                    UNAVAILABLE, AMBIGUOUS)

# Signal names. Each is a separate column; none is ever collapsed away.
SIG_SHUTTLE_PRESENT = "SHUTTLE_PRESENT"
SIG_SHUTTLE_CONTINUOUS = "SHUTTLE_CONTINUOUS"
SIG_SHUTTLE_MOTION = "SHUTTLE_MOTION_AVAILABLE"
SIG_PLAYER_ACTIVITY = "PLAYER_ACTIVITY_PRESENT"
SIG_MULTIPLE_PLAYERS = "MULTIPLE_PLAYERS_PRESENT"
SIG_COURT_VALID = "COURT_VALID"
SIG_CAMERA_CONTINUOUS = "CAMERA_SHOT_CONTINUOUS"
SIG_EXPERIMENTAL_CONTACT = "EXPERIMENTAL_CONTACT_CANDIDATE"
SIG_VALIDATED_CONTACT = "VALIDATED_CONTACT_EVENT"
SIGNALS = (SIG_SHUTTLE_PRESENT, SIG_SHUTTLE_CONTINUOUS, SIG_SHUTTLE_MOTION,
           SIG_PLAYER_ACTIVITY, SIG_MULTIPLE_PLAYERS, SIG_COURT_VALID,
           SIG_CAMERA_CONTINUOUS, SIG_EXPERIMENTAL_CONTACT, SIG_VALIDATED_CONTACT)

# Which upstream layer each signal comes from, and whether that layer is production
# enabled. Declared here so the report cannot disagree with the code.
SIGNAL_SOURCE = {
    SIG_SHUTTLE_PRESENT: ("shuttle_detection", True),
    SIG_SHUTTLE_CONTINUOUS: ("shuttle_detection", True),
    SIG_SHUTTLE_MOTION: ("shuttle_detection", True),
    SIG_PLAYER_ACTIVITY: ("player_tracking", True),
    SIG_MULTIPLE_PLAYERS: ("player_tracking", True),
    SIG_COURT_VALID: ("court_detection", True),
    SIG_CAMERA_CONTINUOUS: ("shot_boundary_detection", True),
    SIG_EXPERIMENTAL_CONTACT: ("contact_event_segmentation", False),
    SIG_VALIDATED_CONTACT: ("validated_contact_event", False),
}
# Signals that support a rally START. Contact signals are excluded on purpose: in
# OBSERVATIONAL mode the contact layer is disabled, and in ANCHORED mode the validated
# signal is required separately.
SUPPORTING_SIGNALS = (SIG_SHUTTLE_PRESENT, SIG_SHUTTLE_CONTINUOUS, SIG_SHUTTLE_MOTION,
                      SIG_PLAYER_ACTIVITY, SIG_MULTIPLE_PLAYERS)

# ==================================================================== modes
MODE_ANCHORED = "ANCHORED"
MODE_OBSERVATIONAL = "OBSERVATIONAL"
EVIDENCE_MODES = (MODE_ANCHORED, MODE_OBSERVATIONAL)

# ==================================================================== reason codes
R_DISABLED = "RALLY_SEGMENTATION_DISABLED"
R_POLICY_NOT_MEASURED = "RALLY_SEGMENTATION_POLICY_NOT_MEASURED"
R_COMPONENT_FAILED = "RALLY_SEGMENTATION_COMPONENT_FAILED"
R_NO_EVIDENCE = "NO_EVIDENCE_AVAILABLE_ON_THIS_FRAME"
R_START_EVIDENCE_BEGAN = "SUPPORTING_EVIDENCE_BEGAN"
R_COHERENT_ACTIVITY = "TEMPORALLY_COHERENT_SHUTTLE_ACTIVITY"
R_SUSTAINED = "EVIDENCE_SUSTAINED_PAST_THE_MINIMUM_DURATION"
R_SHUTTLE_GAP = "SHUTTLE_OBSERVATION_GAP"
# Evidence fell below the start threshold WITHOUT the shuttle being absent - for
# example the shuttle reappears on the same frame every player track drops. Reporting
# a shuttle gap there would name a cause that the record itself contradicts.
R_EVIDENCE_THIN = "SUPPORTING_EVIDENCE_BELOW_THE_START_THRESHOLD"
R_SHUTTLE_MISSING = "SHUTTLE_NOT_DETECTED_ON_THIS_FRAME"
R_PLAYERS_MISSING = "NO_PLAYER_TRACK_ON_THIS_FRAME"
R_COURT_INVALID = "COURT_NOT_VALID_SO_COURT_DEPENDENT_EVIDENCE_IS_UNAVAILABLE"
R_CONTACT_UNAVAILABLE = "CONTACT_EVIDENCE_UNAVAILABLE"
R_CONTACT_LAYER_DISABLED = "CONTACT_LAYER_DISABLED_WHICH_IS_NOT_THE_SAME_AS_NO_CONTACT"
R_GAP_EXCEEDED = "EVIDENCE_GAP_EXCEEDED_THE_DECLARED_MAXIMUM"
R_CAMERA_CUT = "CAMERA_SHOT_BOUNDARY_A_RALLY_CANNOT_SPAN_A_CUT"
R_VIDEO_ENDED = "VIDEO_ENDED_WHILE_THE_RALLY_WAS_OPEN"
R_TOO_SHORT = "CLOSED_BEFORE_REACHING_THE_MINIMUM_DURATION"
R_CONTRADICTORY = "CONTRADICTORY_EVIDENCE"
R_EVIDENCE_TIE = "EVIDENCE_FOR_AND_AGAINST_ARE_EQUAL_WITHIN_THE_AMBIGUITY_MARGIN"
R_RECOVERED = "EVIDENCE_RECOVERED_AFTER_AN_AMBIGUOUS_PERIOD"
R_NOT_VALIDATED = ("EVERY_BOUNDARY_IN_THIS_RECORD_IS_OBSERVED_NOT_VALIDATED_AND_NO_RALLY_"
                   "POINT_OR_WINNER_IS_CLAIMED")
R_ACCURACY_NOT_MEASURED = "RALLY_BOUNDARY_ACCURACY_IS_NOT_MEASURED_AGAINST_ANY_GROUND_TRUTH"
R_OUT_OF_ORDER = "FRAME_ARRIVED_OUT_OF_ORDER_AND_WAS_REFUSED"
R_DUPLICATE_FRAME = "DUPLICATE_FRAME_INDEX_REPLACED_THE_PREVIOUS_OBSERVATION"
R_NON_FINITE = "A_NON_FINITE_INPUT_WAS_DISCARDED"
R_ANCHOR_MISSING = "ANCHORED_MODE_REQUIRES_A_VALIDATED_CONTACT_EVENT_AND_NONE_EXISTS"

REASON_CODES = (
    R_DISABLED, R_POLICY_NOT_MEASURED, R_COMPONENT_FAILED, R_NO_EVIDENCE,
    R_START_EVIDENCE_BEGAN, R_COHERENT_ACTIVITY, R_SUSTAINED, R_SHUTTLE_GAP,
    R_SHUTTLE_MISSING, R_PLAYERS_MISSING, R_COURT_INVALID, R_CONTACT_UNAVAILABLE,
    R_CONTACT_LAYER_DISABLED, R_GAP_EXCEEDED, R_CAMERA_CUT, R_VIDEO_ENDED, R_TOO_SHORT,
    R_CONTRADICTORY, R_EVIDENCE_TIE, R_EVIDENCE_THIN, R_RECOVERED, R_NOT_VALIDATED,
    R_ACCURACY_NOT_MEASURED, R_OUT_OF_ORDER, R_DUPLICATE_FRAME, R_NON_FINITE,
    R_ANCHOR_MISSING)

# ==================================================================== forbidden output
# Analytics claims this layer must never make. A test scans the module source with this
# tuple excised, and the schema scans emitted records - the same self-reference trap that
# has now bitten this project nine times.
FORBIDDEN_RECORD_KEYS = ("confirmed", "confirmed_rally", "rally_winner", "point_winner",
                         "score", "player_shot_count", "player_hit_count", "smash_count",
                         "rally_winner_probability", "player_possession",
                         "validated_rally_duration", "rally_duration", "point",
                         "winner", "serve", "hitter")
SCORE_KIND = "UNCALIBRATED_EVIDENCE_COVERAGE"
DURATION_STATUS = "MEASURED_RALLY_CANDIDATE"

# ==================================================================== transition table
# THE GRAPH IS DATA, NOT CONTROL FLOW. Every legal move is listed here and a move that is
# not listed raises. `NO_RALLY -> RALLY_ACTIVE` is absent on purpose: a rally cannot become
# active without first being a candidate, so no amount of strong evidence on one frame can
# skip the candidate stage.
LEGAL_TRANSITIONS = {
    NO_RALLY: (NO_RALLY, RALLY_CANDIDATE, RALLY_UNAVAILABLE),
    RALLY_CANDIDATE: (RALLY_CANDIDATE, RALLY_ACTIVE, RALLY_AMBIGUOUS, RALLY_ENDED),
    RALLY_ACTIVE: (RALLY_ACTIVE, RALLY_AMBIGUOUS, RALLY_ENDED),
    RALLY_AMBIGUOUS: (RALLY_AMBIGUOUS, RALLY_ACTIVE, RALLY_CANDIDATE, RALLY_ENDED),
    # RALLY_ENDED is terminal for one rally and resets to NO_RALLY on the next frame. It
    # can never lead back into an open state, which is what makes reopening impossible.
    RALLY_ENDED: (NO_RALLY, RALLY_UNAVAILABLE),
    RALLY_UNAVAILABLE: (RALLY_UNAVAILABLE, NO_RALLY),
}


# WHEN EACH EDGE ACTUALLY FIRES. A transition table with undocumented dead edges claims
# more structure than the machine has. A coverage sweep over 96 evidence patterns exercised
# 13 of the 18 edges; the other five are CONDITIONAL, and the condition is written here
# rather than left for a reader to discover by not finding them in a log.
TRANSITION_REACHABILITY = {
    "NO_RALLY->NO_RALLY": "REACHABLE - evidence below the start threshold",
    "NO_RALLY->RALLY_CANDIDATE": "REACHABLE - supporting evidence begins",
    "NO_RALLY->RALLY_UNAVAILABLE":
        "CONDITIONAL - requires ZERO measured supporting signals. Unreachable in "
        "OBSERVATIONAL mode, where shuttle and player signals are always MEASURED even "
        "when false. Reachable if a future evidence source can be wholly absent.",
    "RALLY_CANDIDATE->RALLY_CANDIDATE": "REACHABLE - coherent but not yet mature",
    "RALLY_CANDIDATE->RALLY_ACTIVE": "REACHABLE - minimum duration and support reached",
    "RALLY_CANDIDATE->RALLY_AMBIGUOUS": "REACHABLE - evidence thins before maturity",
    "RALLY_CANDIDATE->RALLY_ENDED":
        "CONDITIONAL - a camera cut or an evidence gap inside the first "
        "minimum_duration_seconds. Rare but reachable on cut-heavy footage.",
    "RALLY_ACTIVE->RALLY_ACTIVE": "REACHABLE - the common case",
    "RALLY_ACTIVE->RALLY_AMBIGUOUS": "REACHABLE - shuttle dropout",
    "RALLY_ACTIVE->RALLY_ENDED": "REACHABLE - gap exceeded or camera cut",
    "RALLY_AMBIGUOUS->RALLY_AMBIGUOUS": "REACHABLE - sustained dropout",
    "RALLY_AMBIGUOUS->RALLY_ACTIVE": "REACHABLE - evidence recovers past maturity",
    "RALLY_AMBIGUOUS->RALLY_CANDIDATE": "REACHABLE - recovers before maturity",
    "RALLY_AMBIGUOUS->RALLY_ENDED": "REACHABLE - gap exceeded",
    "RALLY_ENDED->NO_RALLY": "REACHABLE - the terminal auto-reset, every close",
    "RALLY_ENDED->RALLY_UNAVAILABLE":
        "CONDITIONAL - the frame immediately after a close must carry ZERO measured "
        "supporting signals. Unreachable in OBSERVATIONAL mode for the same reason as "
        "NO_RALLY->RALLY_UNAVAILABLE: shuttle and player signals are always MEASURED.",
    "RALLY_UNAVAILABLE->NO_RALLY":
        "CONDITIONAL - only after RALLY_UNAVAILABLE is entered through the table. The "
        "disabled, uncalibrated and anchor-missing paths publish RALLY_UNAVAILABLE "
        "WITHOUT transitioning, so they never park the machine in that state.",
    "RALLY_UNAVAILABLE->RALLY_UNAVAILABLE":
        "CONDITIONAL - requires the machine to already be parked in RALLY_UNAVAILABLE, "
        "which only the table can do, and it cannot be entered from OBSERVATIONAL "
        "evidence. Reachable once a future evidence source can be wholly absent.",
}


class RallySegmentationError(ValueError):
    """A violation of the rally contract. Never caught to continue."""


class IllegalTransition(RallySegmentationError):
    """A state move that is not in the transition table."""


def _finite(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _r(v, n=4):
    return None if v is None else round(float(v), n)


# ==================================================================== rally identity
def rally_id_for(video_id: str, start_frame: int, sequence: int,
                 policy_version: str = POLICY_VERSION) -> str:
    """
    DETERMINISTIC rally id, scoped to one video, one policy version and one sequence
    number.

    The SEQUENCE is part of the key, not just the start frame. Two rallies cannot share a
    start frame, but a rally that is closed and a later rally that happens to begin on the
    same frame after a reset would otherwise collide - and a reopened id is exactly the
    failure the brief forbids. The sequence increments monotonically and is never decreased,
    so an id is never reused even across a reset.

    It depends on no counter object, no memory address, no wall clock and no dict order.
    """
    key = f"{video_id}|{policy_version}|{int(start_frame)}|{int(sequence)}"
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]
    return f"rally_{int(sequence):06d}_{digest}"


# ==================================================================== one evidence cell
def signal(name: str, value, availability: str, source_layer: str, frame: int,
           validated: bool = False, note: str = "") -> dict:
    """
    ONE SIGNAL, with its provenance attached rather than implied.

    A bare boolean cannot say which layer produced it, whether that layer ran at all, or
    whether anyone has ever checked that it is right. Every signal in this module is one of
    these, so a consumer that ignores provenance has to ignore it deliberately.
    """
    if name not in SIGNALS:
        raise RallySegmentationError(f"unknown signal {name!r}")
    if availability not in AVAILABILITY_STATES:
        raise RallySegmentationError(f"unknown availability {availability!r}")
    if availability != MEASURED and value is not None:
        raise RallySegmentationError(
            f"signal {name} is {availability} but carries the value {value!r}. A "
            f"non-measured signal holding a value is how an assumption becomes an "
            f"observation.")
    if value is not None and not isinstance(value, bool) and not _finite(value):
        raise RallySegmentationError(f"signal {name} value {value!r} is not finite")
    cell = {
        "signal": name,
        "value": value,
        "availability": availability,
        "source_layer": source_layer,
        "frame": int(frame),
        "validated": bool(validated),
        "evidence_class": (VALIDATED_EVIDENCE if validated and availability == MEASURED
                           else MEASURED_EXPERIMENTAL_EVIDENCE if availability == MEASURED
                           else availability),
    }
    if note:
        cell["note"] = note
    return cell


# ==================================================================== policy
@dataclasses.dataclass
class RallyPolicy:
    """
    Resolved configuration. Every calibrated value ships null and `usable()` is false until
    one is supplied deliberately, so an uncalibrated gap cannot decide where a rally ends.
    """
    enabled: bool = False
    mode: str = "experimental"
    action: str = "observe"
    policy_version: str = POLICY_VERSION
    evidence_mode: str = MODE_OBSERVATIONAL
    # ---- NOT CALIBRATED. All null.
    start_threshold: Optional[float] = None
    end_gap_seconds: Optional[float] = None
    minimum_duration_seconds: Optional[float] = None
    minimum_evidence_frames: Optional[int] = None
    ambiguity_margin: Optional[float] = None
    # ---- structural, declared rather than fitted
    default_fps: float = 30.0
    max_retained_observations: int = 300
    # A SEPARATE cap from the observation buffer, because a transition record is far larger
    # than an observation: it carries the full evidence provenance for its frame. A soak
    # measured a single long rally accumulating one transition per frame with no bound,
    # which is precisely the leak the brief requires be impossible.
    max_retained_transitions: int = 64
    max_closed_rally_history: int = 64
    # The set of already-issued ids is an assertion, not the uniqueness guarantee - the
    # monotonic sequence is. Capping it keeps the assertion recent and the memory bounded.
    max_tracked_rally_ids: int = 4096
    end_on_camera_cut: bool = True

    REQUIRED = ("start_threshold", "end_gap_seconds", "minimum_duration_seconds",
                "minimum_evidence_frames", "ambiguity_margin")

    # Declared per parameter so the report cannot disagree with the code.
    EVIDENCE_CLASS = {
        "start_threshold": "NOT_CALIBRATED",
        "end_gap_seconds": "NOT_CALIBRATED",
        "minimum_duration_seconds": "NOT_CALIBRATED",
        "minimum_evidence_frames": "NOT_CALIBRATED",
        "ambiguity_margin": "NOT_CALIBRATED",
        "default_fps": "MEASURED_STRUCTURAL",
        "max_retained_observations": "MEASURED_STRUCTURAL",
        "max_retained_transitions": "MEASURED_STRUCTURAL",
        "max_closed_rally_history": "MEASURED_STRUCTURAL",
        "max_tracked_rally_ids": "MEASURED_STRUCTURAL",
        "end_on_camera_cut": "MEASURED_STRUCTURAL",
    }

    @classmethod
    def from_dict(cls, cfg: Optional[dict]) -> "RallyPolicy":
        p = cls()
        for k, v in (cfg or {}).items():
            if not hasattr(p, k):
                raise RallySegmentationError(f"unknown rally_segmentation key {k!r}")
            setattr(p, k, v)
        return p

    def missing_required(self) -> List[str]:
        return [k for k in self.REQUIRED if getattr(self, k) is None]

    def usable(self) -> bool:
        return bool(self.enabled) and not self.missing_required()

    def to_dict(self) -> dict:
        return {f.name: getattr(self, f.name) for f in dataclasses.fields(self)}


# ==================================================================== observation
@dataclasses.dataclass(frozen=True)
class FrameEvidence:
    """One frame's evidence, already resolved into signals. Immutable."""
    frame_index: int
    timestamp_seconds: float
    camera_shot_id: Optional[int]
    is_camera_cut: bool
    signals: Tuple[dict, ...]

    def by_name(self) -> Dict[str, dict]:
        return {s["signal"]: s for s in self.signals}

    def support(self) -> int:
        """How many SUPPORTING signals were measured true on this frame."""
        m = self.by_name()
        return sum(1 for n in SUPPORTING_SIGNALS
                   if m.get(n, {}).get("availability") == MEASURED
                   and bool(m[n]["value"]))

    def supporting_available(self) -> int:
        m = self.by_name()
        return sum(1 for n in SUPPORTING_SIGNALS
                   if m.get(n, {}).get("availability") == MEASURED)


def build_evidence(rec: dict, prev: Optional[FrameEvidence],
                   contact_layer_enabled: bool = False,
                   validated_contact_available: bool = False) -> Optional[FrameEvidence]:
    """
    Resolve one perception record into signals, WITHOUT trusting any of them.

    The contact signals are the delicate ones. When the contact layer is disabled they are
    UNAVAILABLE, never MISSING and never a measured False, because "the layer did not run"
    and "the layer ran and saw nothing" support completely different rally conclusions.
    """
    fi = rec.get("frame_index")
    ts = rec.get("timestamp_seconds")
    if not isinstance(fi, int) or fi < 0 or not _finite(ts):
        return None
    fi = int(fi)
    court = rec.get("court") or {}
    court_valid = bool(court.get("valid"))
    shuttle = rec.get("shuttle")
    has_shuttle = isinstance(shuttle, dict) and shuttle.get("bbox") is not None
    players = [p for p in (rec.get("players") or []) if isinstance(p, dict)]
    shot = rec.get("shot") or {}
    cam_id = shot.get("shot_id")
    is_cut = bool(shot.get("is_boundary")) or bool(shot.get("is_dissolve"))

    sigs: List[dict] = []

    sigs.append(signal(SIG_SHUTTLE_PRESENT, bool(has_shuttle), MEASURED,
                       "shuttle_detection", fi))
    # CONTINUITY needs a previous frame. Without one it is MISSING - the observation was
    # never made - rather than False, which would assert discontinuity.
    if prev is None:
        sigs.append(signal(SIG_SHUTTLE_CONTINUOUS, None, MISSING, "shuttle_detection", fi,
                           note="no previous frame to compare against"))
        sigs.append(signal(SIG_SHUTTLE_MOTION, None, MISSING, "shuttle_detection", fi,
                           note="no previous frame to compare against"))
    else:
        pm = prev.by_name()
        prev_present = bool(pm.get(SIG_SHUTTLE_PRESENT, {}).get("value"))
        sigs.append(signal(SIG_SHUTTLE_CONTINUOUS, bool(has_shuttle and prev_present),
                           MEASURED, "shuttle_detection", fi))
        sigs.append(signal(SIG_SHUTTLE_MOTION, bool(has_shuttle and prev_present),
                           MEASURED, "shuttle_detection", fi,
                           note="two consecutive detections exist, so a displacement is "
                                "computable. This is availability, not a speed."))

    sigs.append(signal(SIG_PLAYER_ACTIVITY, bool(players), MEASURED, "player_tracking", fi))
    sigs.append(signal(SIG_MULTIPLE_PLAYERS, len(players) >= 2, MEASURED,
                       "player_tracking", fi))
    sigs.append(signal(SIG_COURT_VALID, court_valid, MEASURED, "court_detection", fi))
    sigs.append(signal(SIG_CAMERA_CONTINUOUS, not is_cut, MEASURED,
                       "shot_boundary_detection", fi,
                       note="camera shot continuity, NOT a badminton shot"))

    # ---- the two contact signals
    ce = (rec.get("system") or {}).get("contact_event")
    if not contact_layer_enabled:
        sigs.append(signal(SIG_EXPERIMENTAL_CONTACT, None, UNAVAILABLE,
                           "contact_event_segmentation", fi,
                           note="the contact layer is DISABLED. This is not evidence that "
                                "no contact occurred."))
    elif isinstance(ce, dict):
        st = ce.get("status")
        sigs.append(signal(SIG_EXPERIMENTAL_CONTACT, st == "CONTACT_EVENT_CANDIDATE",
                           MEASURED, "contact_event_segmentation", fi,
                           note="an experimental CANDIDATE. Its layer is "
                                "DO_NOT_SHIP_ENABLED with accuracy NOT_MEASURED."))
    else:
        sigs.append(signal(SIG_EXPERIMENTAL_CONTACT, None, MISSING,
                           "contact_event_segmentation", fi,
                           note="the layer ran and published nothing for this frame"))

    if not validated_contact_available:
        sigs.append(signal(SIG_VALIDATED_CONTACT, None, UNAVAILABLE,
                           "validated_contact_event", fi,
                           note="no layer in this repository produces a validated contact "
                                "event. CONTACT_EVENT_PROMOTION is REFUSED."))
    else:
        sigs.append(signal(SIG_VALIDATED_CONTACT, True, MEASURED,
                           "validated_contact_event", fi, validated=True))

    return FrameEvidence(fi, float(ts), (int(cam_id) if isinstance(cam_id, int) else None),
                         is_cut, tuple(sigs))


# ==================================================================== the open rally
class _OpenRally:
    """One rally under construction. Bounded: its observation buffer has a maxlen."""

    def __init__(self, rally_id: str, sequence: int, first: FrameEvidence,
                 max_retained: int, max_transitions: int = 64):
        self.rally_id = rally_id
        self.sequence = int(sequence)
        self.start_frame = first.frame_index
        self.start_timestamp = first.timestamp_seconds
        self.camera_shot_id = first.camera_shot_id
        self.obs: Deque[FrameEvidence] = collections.deque(maxlen=max(1, max_retained))
        self.obs.append(first)
        self.support_frames = 1 if first.support() else 0
        self.last_support_frame = first.frame_index if first.support() else None
        self.last_support_time = first.timestamp_seconds if first.support() else None
        # THE GAP CLOCK WATCHES THE SHUTTLE, NOT ANY SUPPORTING SIGNAL.
        # A rally is the shuttle being in play. Two players standing on court between
        # rallies keep PLAYER_ACTIVITY and MULTIPLE_PLAYERS true indefinitely, so a gap
        # measured over all supporting signals never opens and consecutive rallies merge
        # into one. That was observed, not hypothesised: three distinct rallies separated
        # by three seconds of dead time merged into a single 27-second candidate.
        self.last_shuttle_time = (first.timestamp_seconds
                                  if first.by_name().get(SIG_SHUTTLE_PRESENT, {}).get(
                                      "value") else None)
        self.frames_seen = 1
        self.pre_ambiguous_state = RALLY_CANDIDATE
        # BOUNDED. A transition record carries the full evidence provenance for its frame,
        # so an unbounded list grows about two hundred times faster than the observation
        # buffer. Dropped entries are COUNTED, never silently discarded: a truncated
        # history that claims to be complete is worse than one that admits the gap.
        self.transitions: Deque[dict] = collections.deque(maxlen=max(1, max_transitions))
        self.transitions_dropped = 0
        self.transitions_total = 0
        self.max_ambiguous_run = 0
        self._ambiguous_run = 0

    def record_transition(self, rec: dict) -> None:
        if len(self.transitions) == self.transitions.maxlen:
            self.transitions_dropped += 1
        self.transitions.append(rec)
        self.transitions_total += 1

    def add(self, ev: FrameEvidence) -> None:
        self.obs.append(ev)
        self.frames_seen += 1
        if ev.support():
            self.support_frames += 1
            self.last_support_frame = ev.frame_index
            self.last_support_time = ev.timestamp_seconds
        if ev.by_name().get(SIG_SHUTTLE_PRESENT, {}).get("value"):
            self.last_shuttle_time = ev.timestamp_seconds

    def note_ambiguous(self, ambiguous: bool) -> None:
        self._ambiguous_run = self._ambiguous_run + 1 if ambiguous else 0
        self.max_ambiguous_run = max(self.max_ambiguous_run, self._ambiguous_run)

    def last(self) -> FrameEvidence:
        return self.obs[-1]

    def gap_seconds(self, now: FrameEvidence) -> Optional[float]:
        """
        Seconds since the shuttle was last detected.

        Measured against SHUTTLE evidence specifically. This is not a threshold choice - it
        is which clock the threshold is applied to, and applying it to "any supporting
        signal" makes the end condition unreachable whenever players remain on court,
        which is exactly the situation between two rallies.
        """
        if self.last_shuttle_time is None:
            return now.timestamp_seconds - self.start_timestamp
        return now.timestamp_seconds - self.last_shuttle_time

    def duration_seconds(self, end: FrameEvidence) -> float:
        return max(0.0, end.timestamp_seconds - self.start_timestamp)


# ==================================================================== the segmenter
class RallySegmenter:
    """
    One instance per video. Frame-synchronous, streaming, CPU-only, deterministic.

    BOUNDED BY CONSTRUCTION. At most ONE open rally - badminton has one rally at a time -
    whose observations live in a `deque(maxlen=)`. Closed rallies live in a second capped
    deque. Nothing grows with video length, and the soak measures it.

    PER VIDEO, NEVER ACROSS. The rally sequence, the id namespace and the frame timeline
    all belong to one video. `reset_for_video` exists so a caller cannot accidentally carry
    a rally across a boundary.
    """

    def __init__(self, cfg: Optional[dict] = None, video_id: str = "",
                 fps: Optional[float] = None):
        self.policy = RallyPolicy.from_dict(cfg)
        self.video_id = str(video_id)
        self.fps = float(fps) if _finite(fps) and fps and fps > 0 else None
        self.state = NO_RALLY
        self.sequence = 0
        self.open: Optional[_OpenRally] = None
        self.closed: Deque[dict] = collections.deque(
            maxlen=max(1, int(self.policy.max_closed_rally_history)))
        self._issued_ids: set = set()
        self._issued_order: Deque[str] = collections.deque()
        self._prev: Optional[FrameEvidence] = None
        # Set by `_decide` when it decides to close, read by `_transition`. Explicit so the
        # end reason cannot depend on the order of an unrelated reason list.
        self._pending_close_cause: Optional[str] = None
        self._last_frame_index: Optional[int] = None
        # counters
        self.frames_seen = 0
        self.records_emitted = 0
        self.rallies_opened = 0
        self.rallies_closed = 0
        self.failures = 0
        self.out_of_order = 0
        self.duplicate_frames = 0
        self.non_finite_inputs = 0
        self.state_counts: collections.Counter = collections.Counter(
            {s: 0 for s in LIFECYCLE_STATES})
        self.reason_counts: collections.Counter = collections.Counter()
        self.transition_counts: collections.Counter = collections.Counter()
        self.max_retained = 0

    # ---------------------------------------------------------------- video boundary
    def reset_for_video(self, video_id: str, fps: Optional[float] = None) -> Optional[dict]:
        """
        Close any open rally and start a fresh namespace.

        The sequence does NOT reset. Ids stay unique across the process lifetime, so a
        stale id from a previous video can never be mistaken for a current one.
        """
        closed = None
        if self.open is not None:
            closed = self._close(self._prev, R_VIDEO_ENDED, END_OBSERVED)
        self.video_id = str(video_id)
        self.fps = float(fps) if _finite(fps) and fps and fps > 0 else None
        self.state = NO_RALLY
        self._prev = None
        self._last_frame_index = None
        return closed

    # ---------------------------------------------------------------- entry point
    def observe(self, rec: dict, contact_layer_enabled: bool = False,
                validated_contact_available: bool = False) -> dict:
        """
        Advance the machine by one frame. NEVER raises and NEVER modifies its input.

        FAIL-CLOSED: any exception becomes a structured RALLY_UNAVAILABLE record carrying
        RALLY_SEGMENTATION_COMPONENT_FAILED. Nothing propagates to the pipeline, and no
        upstream field is touched.
        """
        try:
            out = self._observe(rec, contact_layer_enabled, validated_contact_available)
        except IllegalTransition:
            # An illegal transition is a BUG, not a degraded input, and it must not be
            # swallowed into a tidy record that hides it.
            raise
        except Exception as exc:                                       # noqa: BLE001
            self.failures += 1
            out = self._record(RALLY_UNAVAILABLE, ST_UNAVAILABLE, [R_COMPONENT_FAILED],
                               rec if isinstance(rec, dict) else {})
            out["diagnostics"]["segmentation_error"] = type(exc).__name__
        self.records_emitted += 1
        self.state_counts[out["lifecycle_state"]] += 1
        for r in out["reason_codes"]:
            self.reason_counts[r] += 1
        return out

    # ---------------------------------------------------------------- the real work
    def _observe(self, rec: dict, contact_enabled: bool, validated_available: bool) -> dict:
        self.frames_seen += 1
        if not self.policy.enabled:
            return self._record(RALLY_UNAVAILABLE, ST_UNAVAILABLE, [R_DISABLED], rec or {})
        if self.policy.missing_required():
            return self._record(RALLY_UNAVAILABLE, ST_UNAVAILABLE,
                                [R_POLICY_NOT_MEASURED], rec or {})
        if self.policy.evidence_mode == MODE_ANCHORED and not validated_available:
            # Structurally reachable only if someone constructs the segmenter directly;
            # config resolution refuses this combination before a model is touched.
            return self._record(RALLY_UNAVAILABLE, ST_UNAVAILABLE, [R_ANCHOR_MISSING],
                                rec or {})

        ev = build_evidence(rec, self._prev, contact_enabled, validated_available)
        if ev is None:
            self.non_finite_inputs += 1
            return self._record(self.state,
                                self._status_for(self.state), [R_NON_FINITE], rec or {})

        # ---- frame ordering
        reasons: List[str] = []
        if self._last_frame_index is not None:
            if ev.frame_index == self._last_frame_index:
                # A duplicate frame is one physical frame delivered twice. The later copy
                # replaces the earlier rather than counting as new evidence, because an
                # inflated support count would inflate the coherence of the rally.
                self.duplicate_frames += 1
                reasons.append(R_DUPLICATE_FRAME)
                if self.open is not None and len(self.open.obs) > 1:
                    self.open.obs.pop()
                    self.open.frames_seen -= 1
            elif ev.frame_index < self._last_frame_index:
                # Refused outright. Reordering the timeline retroactively would change
                # boundaries that have already been published.
                self.out_of_order += 1
                return self._record(self.state, self._status_for(self.state),
                                    [R_OUT_OF_ORDER], rec)

        prev_state = self.state
        next_state, more = self._decide(ev)
        reasons.extend(more)
        published = self._transition(prev_state, next_state, ev, reasons)
        self._prev = ev
        self._last_frame_index = ev.frame_index
        if self.open is not None:
            self.max_retained = max(self.max_retained, len(self.open.obs))
        # The PUBLISHED state is what this frame is reported as; `self.state` is what the
        # machine carries into the next frame. They differ for exactly one state - see the
        # auto-reset in `_transition`.
        return self._record(published, self._status_for(published), reasons, rec, ev)

    # ---------------------------------------------------------------- the decision
    def _decide(self, ev: FrameEvidence) -> Tuple[str, List[str]]:
        """
        Pure state decision. Returns the next state and the reasons for it.

        Reads only `ev`, `self.state` and `self.open`; writes nothing. That is what makes
        the transition table testable in isolation.
        """
        reasons: List[str] = []
        p = self.policy
        m = ev.by_name()
        support = ev.support()
        available = ev.supporting_available()

        # Evidence for / against, kept as SEPARATE counts. The scalar below is derived from
        # them and never replaces them.
        against = available - support
        if m.get(SIG_EXPERIMENTAL_CONTACT, {}).get("availability") == UNAVAILABLE:
            reasons.append(R_CONTACT_UNAVAILABLE)
            reasons.append(R_CONTACT_LAYER_DISABLED)
        if not bool(m.get(SIG_SHUTTLE_PRESENT, {}).get("value")):
            reasons.append(R_SHUTTLE_MISSING)
        if not bool(m.get(SIG_PLAYER_ACTIVITY, {}).get("value")):
            reasons.append(R_PLAYERS_MISSING)
        if not bool(m.get(SIG_COURT_VALID, {}).get("value")):
            reasons.append(R_COURT_INVALID)

        score = (support / available) if available else 0.0
        # A TIE is an explicit outcome, not a rounding artefact.
        tie = available > 0 and abs(support - against) <= float(p.ambiguity_margin)

        # ---------------- no rally open
        if self.state in (NO_RALLY, RALLY_ENDED, RALLY_UNAVAILABLE):
            if available == 0:
                return RALLY_UNAVAILABLE, reasons + [R_NO_EVIDENCE]
            if score >= float(p.start_threshold) and not ev.is_camera_cut:
                return RALLY_CANDIDATE, reasons + [R_START_EVIDENCE_BEGAN]
            return NO_RALLY, reasons

        # ---------------- a rally is open
        rally = self.open
        assert rally is not None
        if p.end_on_camera_cut and ev.is_camera_cut:
            self._pending_close_cause = R_CAMERA_CUT
            return RALLY_ENDED, reasons + [R_CAMERA_CUT]

        gap = rally.gap_seconds(ev)
        if gap is not None and gap > float(p.end_gap_seconds):
            self._pending_close_cause = R_GAP_EXCEEDED
            return RALLY_ENDED, reasons + [R_GAP_EXCEEDED, R_SHUTTLE_GAP]

        if available == 0:
            return RALLY_AMBIGUOUS, reasons + [R_NO_EVIDENCE]
        if tie:
            return RALLY_AMBIGUOUS, reasons + [R_EVIDENCE_TIE, R_CONTRADICTORY]
        if score < float(p.start_threshold):
            # Name the cause the record can support. A shuttle gap is only a shuttle gap
            # when the shuttle is actually absent.
            shuttle_gone = not bool(m.get(SIG_SHUTTLE_PRESENT, {}).get("value"))
            return RALLY_AMBIGUOUS, reasons + [
                R_SHUTTLE_GAP if shuttle_gone else R_EVIDENCE_THIN]

        # evidence is coherent this frame
        duration = rally.duration_seconds(ev)
        mature = (rally.support_frames + 1 >= int(p.minimum_evidence_frames)
                  and duration >= float(p.minimum_duration_seconds))
        if self.state == RALLY_AMBIGUOUS:
            target = RALLY_ACTIVE if mature else RALLY_CANDIDATE
            return target, reasons + [R_RECOVERED, R_COHERENT_ACTIVITY]
        if self.state == RALLY_CANDIDATE:
            if mature:
                return RALLY_ACTIVE, reasons + [R_SUSTAINED, R_COHERENT_ACTIVITY]
            return RALLY_CANDIDATE, reasons + [R_COHERENT_ACTIVITY]
        return RALLY_ACTIVE, reasons + [R_COHERENT_ACTIVITY]

    # ---------------------------------------------------------------- apply
    def _transition(self, prev: str, nxt: str, ev: FrameEvidence,
                    reasons: List[str]) -> str:
        """
        Apply one move and return the state this frame is PUBLISHED as.

        RALLY_ENDED IS TERMINAL AND AUTO-RESETS. The frame on which a rally ends is
        published as RALLY_ENDED, and the machine carries NO_RALLY into the next frame. The
        reset is the RALLY_ENDED -> NO_RALLY edge, taken immediately rather than costing a
        frame of silence.

        This is what makes reopening structurally impossible: a closed rally's object is
        already discarded and the state that could have led back to it no longer exists by
        the time the next frame arrives. A new rally can only be opened by `_open`, which
        always mints a fresh sequence number.
        """
        if nxt not in LEGAL_TRANSITIONS[prev]:
            raise IllegalTransition(
                f"{prev} -> {nxt} is not a legal transition. The graph is declared in "
                f"LEGAL_TRANSITIONS and a move outside it is a bug, not a degraded input.")
        self.transition_counts[f"{prev}->{nxt}"] += 1

        if prev in (NO_RALLY, RALLY_ENDED, RALLY_UNAVAILABLE) and nxt == RALLY_CANDIDATE:
            self._open(ev, reasons)
        elif nxt == RALLY_ENDED:
            end_status = END_OBSERVED if self.open is not None else END_CANDIDATE
            # The cause is what `_decide` DECIDED, not whatever happens to be last in a
            # reason list. Reordering the list must not silently change the end reason.
            self._close(ev, self._pending_close_cause or R_GAP_EXCEEDED, end_status)
            self._pending_close_cause = None
        elif self.open is not None and nxt in OPEN_STATES:
            self.open.add(ev)
            self.open.note_ambiguous(nxt == RALLY_AMBIGUOUS)
            if nxt in (RALLY_ACTIVE, RALLY_CANDIDATE):
                self.open.pre_ambiguous_state = nxt
            self.open.record_transition(
                self._transition_record(prev, nxt, ev, reasons))

        if nxt == RALLY_ENDED:
            self.transition_counts[f"{RALLY_ENDED}->{NO_RALLY}"] += 1
            self.state = NO_RALLY
        else:
            self.state = nxt
        return nxt

    def _open(self, ev: FrameEvidence, reasons: Sequence[str]) -> None:
        self.sequence += 1
        rid = rally_id_for(self.video_id, ev.frame_index, self.sequence,
                           self.policy.policy_version)
        if rid in self._issued_ids:
            # Structurally unreachable: the sequence is monotonic and part of the key. It
            # is checked anyway, because a duplicate id would let two rallies be joined.
            raise RallySegmentationError(f"rally id {rid} would be reused")
        self._issued_ids.add(rid)
        self._issued_order.append(rid)
        while len(self._issued_order) > max(1, int(self.policy.max_tracked_rally_ids)):
            self._issued_ids.discard(self._issued_order.popleft())
        self.open = _OpenRally(rid, self.sequence, ev,
                               int(self.policy.max_retained_observations),
                               int(self.policy.max_retained_transitions))
        self.open.record_transition(
            self._transition_record(NO_RALLY, RALLY_CANDIDATE, ev, reasons))
        self.rallies_opened += 1

    def _close(self, ev: Optional[FrameEvidence], cause: str,
               end_status: str) -> Optional[dict]:
        rally = self.open
        if rally is None:
            return None
        end = ev if ev is not None else rally.last()
        duration = rally.duration_seconds(end)
        reasons = [cause]
        if duration < float(self.policy.minimum_duration_seconds or 0.0):
            reasons.append(R_TOO_SHORT)
        rec = {
            "rally_id": rally.rally_id,
            "sequence": rally.sequence,
            "video_id": self.video_id,
            "start_frame": rally.start_frame,
            "start_timestamp_sec": _r(rally.start_timestamp),
            "end_frame": end.frame_index,
            "end_timestamp_sec": _r(end.timestamp_seconds),
            # NOT `rally_duration`. The name carries the status so a consumer cannot read
            # it as a validated match statistic.
            "duration_seconds": _r(duration),
            "duration_status": DURATION_STATUS,
            "frames_seen": rally.frames_seen,
            "support_frames": rally.support_frames,
            "max_ambiguous_run": rally.max_ambiguous_run,
            "end_status": end_status,
            "end_reason": cause,
            "reason_codes": sorted(set(reasons)),
            "validation_status": NOT_VALIDATED,
            "transitions": list(rally.transitions),
            "transitions_total": rally.transitions_total,
            "transitions_dropped": rally.transitions_dropped,
            "transitions_truncated": rally.transitions_dropped > 0,
        }
        rally.record_transition(
            self._transition_record(self.state, RALLY_ENDED, end, reasons))
        rec["transitions"] = list(rally.transitions)
        rec["transitions_total"] = rally.transitions_total
        rec["transitions_dropped"] = rally.transitions_dropped
        rec["transitions_truncated"] = rally.transitions_dropped > 0
        self.closed.append(rec)
        self.rallies_closed += 1
        self.open = None
        return rec

    @staticmethod
    def _transition_record(prev: str, nxt: str, ev: FrameEvidence,
                           reasons: Sequence[str]) -> dict:
        return {
            "transition": {"from": prev, "to": nxt},
            "frame_index": ev.frame_index,
            "timestamp_sec": _r(ev.timestamp_seconds),
            "reason_codes": sorted(set(reasons)),
            "evidence_provenance": [
                {"signal": s["signal"], "availability": s["availability"],
                 "source_layer": s["source_layer"], "validated": s["validated"]}
                for s in ev.signals],
        }

    # ---------------------------------------------------------------- status mapping
    @staticmethod
    def _status_for(state: str) -> str:
        """
        The published CLAIM for a lifecycle state.

        RALLY_ACTIVE publishes RALLY_CANDIDATE, not something stronger: being active in the
        state machine describes the machine, not the world. There is no state that
        publishes a confirmation, because there is no evidence that would justify one.
        """
        if state in (RALLY_CANDIDATE, RALLY_ACTIVE):
            return ST_RALLY_CANDIDATE
        if state == RALLY_AMBIGUOUS:
            return ST_RALLY_OBSERVATION
        if state == RALLY_UNAVAILABLE:
            return ST_UNAVAILABLE
        return ST_NO_RALLY

    # ---------------------------------------------------------------- record
    def _record(self, state: str, status: str, reasons: Sequence[str], rec: dict,
                ev: Optional[FrameEvidence] = None) -> dict:
        """THE SAME SHAPE ALWAYS. A consumer never has to ask whether a key exists."""
        if state not in LIFECYCLE_STATES:
            raise RallySegmentationError(f"unknown lifecycle state {state!r}")
        if status not in STATUSES:
            raise RallySegmentationError(f"unknown status {status!r}")
        codes = sorted(set(list(reasons) + [R_NOT_VALIDATED, R_ACCURACY_NOT_MEASURED]))
        for c in codes:
            if c not in REASON_CODES:
                raise RallySegmentationError(f"unknown reason code {c!r}")

        rally = self.open
        evidence = {}
        provenance: List[dict] = []
        if ev is not None:
            for s in ev.signals:
                evidence[s["signal"]] = s["availability"]
                provenance.append({
                    "signal": s["signal"], "availability": s["availability"],
                    "source_layer": s["source_layer"],
                    "source_enabled": SIGNAL_SOURCE.get(s["signal"], ("", False))[1],
                    "validated": s["validated"],
                    "evidence_class": s["evidence_class"]})

        out = {
            "schema_version": SCHEMA_VERSION,
            "policy_version": self.policy.policy_version,
            "evidence_mode": self.policy.evidence_mode,
            "rally_id": None if rally is None else rally.rally_id,
            "sequence": None if rally is None else rally.sequence,
            "status": status,
            "lifecycle_state": state,
            "validation_status": NOT_VALIDATED,
            "start": ({"frame": None, "timestamp_sec": None, "status": None}
                      if rally is None else
                      {"frame": rally.start_frame,
                       "timestamp_sec": _r(rally.start_timestamp),
                       # OBSERVED, never VALIDATED. Temporal persistence is not validation:
                       # a signal that stayed on for a hundred frames is a signal that
                       # stayed on, not a boundary anybody checked.
                       "status": START_OBSERVED}),
            "end": ({"frame": None, "timestamp_sec": None, "status": ONGOING}
                    if rally is not None else
                    {"frame": None, "timestamp_sec": None, "status": ONGOING}),
            "evidence": evidence,
            "evidence_provenance": provenance,
            # A scalar for RANKING only. It never replaces the per-signal columns above and
            # it is not a confidence: nothing here is calibrated against any outcome.
            "evidence_score": (None if ev is None else
                               _r(ev.support() / ev.supporting_available()
                                  if ev.supporting_available() else 0.0)),
            "evidence_score_kind": SCORE_KIND,
            "evidence_supporting": None if ev is None else ev.support(),
            "evidence_available": None if ev is None else ev.supporting_available(),
            "reason_codes": codes,
            "diagnostics": {
                "frames_seen": self.frames_seen,
                "open_rally_frames": None if rally is None else rally.frames_seen,
                "open_rally_support_frames": None if rally is None
                else rally.support_frames,
                "closed_rally_count": self.rallies_closed,
                "not_a_confidence_score":
                    "evidence_score is the fraction of AVAILABLE supporting signals that "
                    "were measured true. It is a coverage ratio, not a calibrated "
                    "confidence and not a probability that a rally is in progress.",
            },
        }
        # An open rally has no final duration. Publishing one would let a consumer read a
        # partial interval as a completed one.
        if rally is not None and state in OPEN_STATES:
            out["duration_status"] = "ONGOING_NO_FINAL_DURATION"
        self._assert_invariants(out)
        return out

    # ---------------------------------------------------------------- invariants
    @staticmethod
    def _assert_invariants(rec: dict) -> None:
        if rec["validation_status"] != NOT_VALIDATED:
            raise RallySegmentationError(
                "validation_status must remain NOT_VALIDATED in this build")
        if rec["start"]["status"] in VALIDATED_BOUNDARY_STATUSES:
            raise RallySegmentationError("a validated start boundary was published")
        if rec["end"]["status"] in VALIDATED_BOUNDARY_STATUSES:
            raise RallySegmentationError("a validated end boundary was published")
        if rec["lifecycle_state"] in OPEN_STATES and rec["rally_id"] is None:
            raise RallySegmentationError("an open state carries no rally id")
        if rec["lifecycle_state"] == NO_RALLY and rec["rally_id"] is not None:
            raise RallySegmentationError("NO_RALLY carries a rally id")
        v = rec["evidence_score"]
        if v is not None and not _finite(v):
            raise RallySegmentationError("evidence_score is not finite")

    # ---------------------------------------------------------------- flush
    def flush(self) -> Optional[dict]:
        """Close an open rally at end of video. Its end is OBSERVED, never VALIDATED."""
        if self.open is None:
            return None
        return self._close(self._prev, R_VIDEO_ENDED, END_OBSERVED)

    # ---------------------------------------------------------------- stats
    def stats(self) -> dict:
        return {
            "policy_version": self.policy.policy_version,
            "schema_version": SCHEMA_VERSION,
            "evidence_mode": self.policy.evidence_mode,
            "rally_boundary_accuracy": "NOT_MEASURED",
            "accuracy_note":
                "no rally ground truth exists anywhere in this repository. Every number "
                "below describes SEGMENTER BEHAVIOUR - how often it opened, closed and "
                "hesitated - and none of them says whether a boundary is in the right "
                "place.",
            "frames_seen": int(self.frames_seen),
            "records_emitted": int(self.records_emitted),
            "rallies_opened": int(self.rallies_opened),
            "rallies_closed": int(self.rallies_closed),
            "open_at_end": self.open is not None,
            "unique_rally_ids_issued": int(self.rallies_opened),
            "tracked_rally_ids": len(self._issued_ids),
            "tracked_rally_id_capacity": int(self.policy.max_tracked_rally_ids),
            "rally_ids_bounded":
                len(self._issued_ids) <= int(self.policy.max_tracked_rally_ids),
            "rally_ids_reused": 0,
            "lifecycle_state_counts": {s: int(self.state_counts[s])
                                       for s in LIFECYCLE_STATES},
            "transition_counts": {k: int(v)
                                  for k, v in sorted(self.transition_counts.items())},
            "reason_counts": {k: int(v) for k, v in sorted(self.reason_counts.items())},
            "out_of_order_frames": int(self.out_of_order),
            "duplicate_frames": int(self.duplicate_frames),
            "non_finite_inputs": int(self.non_finite_inputs),
            "segmentation_failures": int(self.failures),
            "max_retained_observations": int(self.max_retained),
            "retained_capacity": int(self.policy.max_retained_observations),
            "observations_bounded":
                (self.open is None or len(self.open.obs)
                 <= int(self.policy.max_retained_observations)),
            "closed_history_size": len(self.closed),
            "closed_history_capacity": int(self.policy.max_closed_rally_history),
            "closed_history_bounded":
                len(self.closed) <= int(self.policy.max_closed_rally_history),
            "max_retained_transitions": int(self.policy.max_retained_transitions),
            "open_transitions": (0 if self.open is None else len(self.open.transitions)),
            "transitions_bounded":
                (self.open is None or len(self.open.transitions)
                 <= int(self.policy.max_retained_transitions)),
            # Analytics this layer does not produce, counted so the zero is visible.
            "points_emitted": 0,
            "winners_emitted": 0,
            "scores_emitted": 0,
            "player_shot_counts_emitted": 0,
            "validated_rallies_emitted": 0,
        }


def empty_record() -> dict:
    """The record a disabled layer publishes. Constructed, never hand-written."""
    return RallySegmenter({}).observe({"frame_index": 0, "timestamp_seconds": 0.0})
