"""
The deterministic rally state machine (Phase 12), with hysteresis and failure isolation.

    IDLE
     |  contact observed
     v
    RALLY_ACTIVE  <----------------+
     |  no contact AND no shuttle  |  contact or shuttle returns
     |  for longer than the gaps   |  (HYSTERESIS - recovery, not a new rally)
     v                             |
    RALLY_END_CANDIDATE -----------+
     |  the quiet period persists past the confirmation window
     v
    RALLY_COMPLETE   (terminal; auto-resets to IDLE on the same frame)

WHAT ANCHORS A RALLY
    A CONTACT EVENT. Not shuttle visibility. The existing rally layer's own report records
    a football clip yielding three rally candidates - the same count as real badminton -
    because a shuttle-like detection and a valid court do not discriminate the sport. A
    contact is a much stronger badminton prior, so a rally here OPENS on a contact and
    never on shuttle presence alone.

FAILURE ISOLATION (Phase 17), and how each requirement is met structurally

    A missed SHUTTLE detection must not end a rally.
        Ending requires the shuttle to have been absent for longer than
        `shuttle_gap_seconds` AND no contact for longer than `contact_gap_seconds`. The two
        conditions are ANDed, so a single dropped frame - or a whole second of them - cannot
        end anything. Shuttle recall in this repository plateaus near 0.68, so a rule that
        ended a rally on the first missing detection would end roughly a third of all
        rallies mid-flight.

    A missed CONTACT event must not end a rally.
        Same AND. While the shuttle is still being tracked, a contact gap alone never
        reaches RALLY_END_CANDIDATE.

    A bad STROKE classification must not destroy segmentation.
        Stroke labels are recorded as metadata and are read by NO transition. `observe`
        accepts `stroke_label=None` and behaves identically. This is enforced by a test that
        runs a whole video twice - once with real labels, once with every label replaced by
        None - and asserts the boundaries are byte-identical.

    Reaching RALLY_END_CANDIDATE is not ending.
        Recovery is a first-class edge. A rally that dips into END_CANDIDATE and comes back
        is ONE rally, and `end_candidate_entries` counts how often that happened so the
        behaviour is visible rather than assumed.

WHY RALLY_COMPLETE AUTO-RESETS
    A completed rally's object is released on the frame it completes, and the machine
    carries IDLE into the next frame. Reopening a closed rally is therefore structurally
    impossible: by the time the next frame arrives there is no state that could lead back
    to it, and a new rally can only be created by `_open`, which always mints a fresh
    sequence number.

TIME IS IN SECONDS
    Every threshold is seconds, converted with the source frame rate. A 60 fps clip and a
    30 fps clip disagree about what a fifteen-frame gap means; they agree about half a
    second.
"""
from __future__ import annotations

import dataclasses
import hashlib
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

POLICY_VERSION = "rally_state_machine/1"

# ---------------------------------------------------------------- states
IDLE = "IDLE"
RALLY_ACTIVE = "RALLY_ACTIVE"
RALLY_END_CANDIDATE = "RALLY_END_CANDIDATE"
RALLY_COMPLETE = "RALLY_COMPLETE"
STATES = (IDLE, RALLY_ACTIVE, RALLY_END_CANDIDATE, RALLY_COMPLETE)
OPEN_STATES = (RALLY_ACTIVE, RALLY_END_CANDIDATE)

# The legal graph, declared. A move outside it is a bug and raises rather than degrading.
LEGAL_TRANSITIONS = {
    IDLE: (IDLE, RALLY_ACTIVE),
    RALLY_ACTIVE: (RALLY_ACTIVE, RALLY_END_CANDIDATE, RALLY_COMPLETE),
    RALLY_END_CANDIDATE: (RALLY_END_CANDIDATE, RALLY_ACTIVE, RALLY_COMPLETE),
    RALLY_COMPLETE: (IDLE,),
}

# ---------------------------------------------------------------- end reasons
END_QUIET_CONFIRMED = "QUIET_PERIOD_CONFIRMED"
END_CAMERA_CUT = "CAMERA_CUT_CONFIRMED"
END_OF_VIDEO = "END_OF_VIDEO"
END_REASONS = (END_QUIET_CONFIRMED, END_CAMERA_CUT, END_OF_VIDEO)

# ---------------------------------------------------------------- reason codes
R_NO_EVIDENCE = "NO_EVIDENCE_ON_FRAME"
R_CONTACT = "CONTACT_OBSERVED"
R_SHUTTLE_PRESENT = "SHUTTLE_PRESENT"
R_SHUTTLE_GAP = "SHUTTLE_ABSENT_BEYOND_GAP"
R_CONTACT_GAP = "NO_CONTACT_BEYOND_GAP"
R_RECOVERED = "RECOVERED_FROM_END_CANDIDATE"
R_CAMERA_CUT = "CAMERA_CUT"
R_TOO_SHORT = "SHORTER_THAN_MINIMUM_DURATION"
R_TOO_FEW_CONTACTS = "FEWER_CONTACTS_THAN_MINIMUM"
R_OUT_OF_ORDER = "FRAME_OUT_OF_ORDER_REFUSED"
R_DUPLICATE = "DUPLICATE_FRAME"
R_NON_FINITE = "NON_FINITE_INPUT"


class RallyStateMachineError(ValueError):
    """A machine invariant was violated."""


class IllegalTransition(RallyStateMachineError):
    """A move outside LEGAL_TRANSITIONS. A bug, never a degraded input."""


def _finite(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def rally_id_for(video_id: str, start_frame: int, sequence: int,
                 policy_version: str = POLICY_VERSION) -> str:
    """
    Deterministic id, scoped to one video, one policy version and one sequence number.

    The sequence is part of the key, not just the start frame, so an id can never be
    reissued even if two rallies somehow began on the same frame across a reset.
    """
    key = f"{video_id}|{policy_version}|{int(start_frame)}|{int(sequence)}"
    return f"rally_{int(sequence):04d}_{hashlib.sha1(key.encode()).hexdigest()[:10]}"


@dataclasses.dataclass
class RallyPolicy:
    """
    Resolved temporal policy. Every threshold is CALIBRATED against annotated boundaries
    by `src.rally.calibrate` on TRAIN videos only, and the fitted values are recorded in
    the artefact rather than hard-coded here as if someone had chosen them.
    """
    # seconds without a shuttle detection before the shuttle clock is considered quiet
    shuttle_gap_seconds: float = 1.0
    # seconds without a contact event before the contact clock is considered quiet
    contact_gap_seconds: float = 1.5
    # how long BOTH must stay quiet before RALLY_END_CANDIDATE becomes RALLY_COMPLETE
    end_confirm_seconds: float = 0.7
    # a completed rally shorter than this is emitted with R_TOO_SHORT attached, never
    # silently dropped: a dropped segment is invisible and an annotated one is auditable
    minimum_duration_seconds: float = 0.5
    minimum_contacts: int = 1
    # a broadcast cut mid-rally is possible, so a cut opens the END_CANDIDATE window rather
    # than completing immediately. It still has to survive confirmation.
    end_on_camera_cut: bool = True
    # back-date a rally's start to the earliest shuttle observation within this many seconds
    # before the opening contact. A serve's contact is not the rally's first frame, and an
    # annotated boundary starts a little before the serve.
    start_backdate_seconds: float = 0.5
    max_retained_contacts: int = 512

    REQUIRED = ("shuttle_gap_seconds", "contact_gap_seconds", "end_confirm_seconds",
                "minimum_duration_seconds")

    @classmethod
    def from_dict(cls, cfg: Optional[dict]) -> "RallyPolicy":
        p = cls()
        for k, v in (cfg or {}).items():
            if not hasattr(p, k):
                raise RallyStateMachineError(f"unknown rally policy key {k!r}")
            setattr(p, k, v)
        for k in p.REQUIRED:
            v = getattr(p, k)
            if v is None:
                raise RallyStateMachineError(
                    f"rally policy {k} is null. It is a CALIBRATED value; run "
                    f"src.rally.calibrate against annotated boundaries rather than "
                    f"letting a default decide where a rally ends.")
            if not _finite(v) or float(v) < 0:
                raise RallyStateMachineError(
                    f"rally policy {k} must be a finite non-negative number, got {v!r}")
        return p

    def to_dict(self) -> dict:
        return {f.name: getattr(self, f.name) for f in dataclasses.fields(self)}


@dataclasses.dataclass(frozen=True)
class FrameEvidence:
    """
    One frame of evidence. Immutable, and deliberately small.

    `contact` is the anchor. `stroke_label` is carried for the RECORD only - no transition
    reads it, which is what makes a misclassified stroke harmless to segmentation.
    """
    frame_index: int
    timestamp_seconds: float
    contact: bool = False
    shuttle_present: bool = False
    players_present: int = 0
    camera_cut: bool = False
    court_valid: bool = False
    player_id: Optional[str] = None
    stroke_label: Optional[str] = None
    stroke_confidence: Optional[float] = None
    side: Optional[str] = None


class _OpenRally:
    """One rally under construction. Bounded: the contact list has a cap."""

    def __init__(self, rally_id: str, sequence: int, start_frame: int,
                 start_time: float, max_contacts: int):
        self.rally_id = rally_id
        self.sequence = int(sequence)
        self.start_frame = int(start_frame)
        self.start_time = float(start_time)
        self.end_frame = int(start_frame)
        self.end_time = float(start_time)
        self.contacts: List[dict] = []
        self.contacts_dropped = 0
        self.max_contacts = max(1, int(max_contacts))
        self.last_contact_time: Optional[float] = None
        self.last_shuttle_time: Optional[float] = None
        self.frames_seen = 0
        self.shuttle_frames = 0
        self.end_candidate_since: Optional[float] = None
        self.end_candidate_entries = 0
        self.recoveries = 0
        self.pending_end_reason: Optional[str] = None
        self.players: List[str] = []

    def add_contact(self, ev: FrameEvidence) -> None:
        if len(self.contacts) >= self.max_contacts:
            self.contacts_dropped += 1
            return
        self.contacts.append({
            "contact_frame": ev.frame_index,
            "timestamp_ms": round(ev.timestamp_seconds * 1000.0, 1),
            "player_id": ev.player_id,
            "side": ev.side,
            "stroke_label": ev.stroke_label,
            "stroke_confidence": ev.stroke_confidence,
        })
        if ev.player_id and ev.player_id not in self.players:
            self.players.append(ev.player_id)

    def touch(self, ev: FrameEvidence) -> None:
        self.frames_seen += 1
        self.end_frame = ev.frame_index
        self.end_time = ev.timestamp_seconds
        if ev.shuttle_present:
            self.shuttle_frames += 1
            self.last_shuttle_time = ev.timestamp_seconds
        if ev.contact:
            self.last_contact_time = ev.timestamp_seconds

    def shuttle_quiet_for(self, now: float) -> float:
        base = self.last_shuttle_time if self.last_shuttle_time is not None \
            else self.start_time
        return max(0.0, now - base)

    def contact_quiet_for(self, now: float) -> float:
        base = self.last_contact_time if self.last_contact_time is not None \
            else self.start_time
        return max(0.0, now - base)


class RallyStateMachine:
    """
    One instance per video. Streaming, deterministic, CPU-only, bounded.

    `observe` never raises on ordinary bad input; it returns a per-frame record. The one
    exception it does propagate is `IllegalTransition`, because that is a bug in the graph
    and hiding it inside a tidy record would make it permanent.
    """

    def __init__(self, policy: Optional[dict] = None, video_id: str = "",
                 fps: float = 30.0):
        self.policy = RallyPolicy.from_dict(policy)
        self.video_id = str(video_id)
        self.fps = float(fps) if _finite(fps) and fps and fps > 0 else 30.0
        self.state = IDLE
        self.sequence = 0
        self.open: Optional[_OpenRally] = None
        self.completed: List[dict] = []
        self._issued: set = set()
        self._last_frame: Optional[int] = None
        # a small trailing shuttle history, used only to back-date a rally start
        self._recent_shuttle: List[Tuple[int, float]] = []
        # counters
        self.frames_seen = 0
        self.out_of_order = 0
        self.duplicate_frames = 0
        self.non_finite = 0
        self.state_counts = {s: 0 for s in STATES}
        self.transition_counts: Dict[str, int] = {}
        self.contacts_seen = 0
        self.contacts_outside_rally = 0

    # ---------------------------------------------------------------- one frame
    def observe(self, ev: FrameEvidence) -> Dict[str, Any]:
        self.frames_seen += 1
        if not isinstance(ev.frame_index, int) or ev.frame_index < 0 \
                or not _finite(ev.timestamp_seconds):
            self.non_finite += 1
            return self._record(self.state, [R_NON_FINITE], ev)

        if self._last_frame is not None:
            if ev.frame_index == self._last_frame:
                # One physical frame delivered twice. The state is held rather than
                # advanced, so a duplicate cannot inflate a quiet period or a support count.
                self.duplicate_frames += 1
                return self._record(self.state, [R_DUPLICATE], ev)
            if ev.frame_index < self._last_frame:
                # Refused. Reordering the timeline would change boundaries already emitted.
                self.out_of_order += 1
                return self._record(self.state, [R_OUT_OF_ORDER], ev)

        if ev.shuttle_present:
            self._recent_shuttle.append((ev.frame_index, ev.timestamp_seconds))
            horizon = ev.timestamp_seconds - max(0.0, self.policy.start_backdate_seconds)
            self._recent_shuttle = [t for t in self._recent_shuttle if t[1] >= horizon]

        if ev.contact:
            self.contacts_seen += 1

        prev = self.state
        nxt, reasons = self._decide(ev)
        published = self._apply(prev, nxt, ev, reasons)
        self._last_frame = ev.frame_index
        self.state_counts[published] = self.state_counts.get(published, 0) + 1
        return self._record(published, reasons, ev)

    # ---------------------------------------------------------------- the decision
    def _decide(self, ev: FrameEvidence) -> Tuple[str, List[str]]:
        """
        Pure. Reads only `ev`, `self.state` and `self.open`; writes nothing.

        Keeping it pure is what makes the transition table testable in isolation, and it is
        why the failure-isolation tests can assert on transitions without running a video.
        """
        p = self.policy
        reasons: List[str] = []
        if ev.contact:
            reasons.append(R_CONTACT)
        if ev.shuttle_present:
            reasons.append(R_SHUTTLE_PRESENT)
        if not (ev.contact or ev.shuttle_present or ev.players_present):
            reasons.append(R_NO_EVIDENCE)

        # ---- closed
        if self.state in (IDLE, RALLY_COMPLETE):
            if ev.contact:
                return RALLY_ACTIVE, reasons
            # Shuttle presence alone does NOT open a rally. This is the discrimination the
            # existing layer lacked: a shuttle-like detection is not evidence of play.
            return IDLE, reasons

        rally = self.open
        if rally is None:                       # pragma: no cover - guarded by _apply
            return IDLE, reasons

        # ---- a contact always keeps the rally alive, whatever the shuttle is doing
        if ev.contact:
            if self.state == RALLY_END_CANDIDATE:
                reasons.append(R_RECOVERED)
            return RALLY_ACTIVE, reasons

        now = ev.timestamp_seconds
        shuttle_quiet = rally.shuttle_quiet_for(now)
        contact_quiet = rally.contact_quiet_for(now)
        shuttle_gone = shuttle_quiet > float(p.shuttle_gap_seconds)
        contact_gone = contact_quiet > float(p.contact_gap_seconds)

        if ev.camera_cut and p.end_on_camera_cut:
            reasons.append(R_CAMERA_CUT)
            if self.state == RALLY_END_CANDIDATE \
                    and rally.end_candidate_since is not None \
                    and (now - rally.end_candidate_since) >= float(p.end_confirm_seconds):
                rally.pending_end_reason = END_CAMERA_CUT
                return RALLY_COMPLETE, reasons
            rally.pending_end_reason = END_CAMERA_CUT
            return RALLY_END_CANDIDATE, reasons

        # ---- BOTH clocks must be quiet. This AND is the failure isolation.
        if shuttle_gone and contact_gone:
            reasons += [R_SHUTTLE_GAP, R_CONTACT_GAP]
            if self.state == RALLY_END_CANDIDATE:
                since = rally.end_candidate_since
                if since is not None and (now - since) >= float(p.end_confirm_seconds):
                    rally.pending_end_reason = END_QUIET_CONFIRMED
                    return RALLY_COMPLETE, reasons
                return RALLY_END_CANDIDATE, reasons
            rally.pending_end_reason = END_QUIET_CONFIRMED
            return RALLY_END_CANDIDATE, reasons

        # ---- at least one clock is still live: the rally continues, or recovers
        if self.state == RALLY_END_CANDIDATE:
            reasons.append(R_RECOVERED)
            return RALLY_ACTIVE, reasons
        if shuttle_gone:
            reasons.append(R_SHUTTLE_GAP)
        if contact_gone:
            reasons.append(R_CONTACT_GAP)
        return RALLY_ACTIVE, reasons

    # ---------------------------------------------------------------- apply
    def _apply(self, prev: str, nxt: str, ev: FrameEvidence,
               reasons: List[str]) -> str:
        if nxt not in LEGAL_TRANSITIONS[prev]:
            raise IllegalTransition(
                f"{prev} -> {nxt} is not a legal transition. The graph is declared in "
                f"LEGAL_TRANSITIONS and a move outside it is a bug, not a degraded input.")
        self.transition_counts[f"{prev}->{nxt}"] = \
            self.transition_counts.get(f"{prev}->{nxt}", 0) + 1

        if prev in (IDLE, RALLY_COMPLETE) and nxt == RALLY_ACTIVE:
            self._open_rally(ev)
        elif nxt == RALLY_COMPLETE:
            self._complete(ev)
        elif self.open is not None and nxt in OPEN_STATES:
            self.open.touch(ev)
            if ev.contact:
                self.open.add_contact(ev)
            if nxt == RALLY_END_CANDIDATE:
                if prev != RALLY_END_CANDIDATE:
                    self.open.end_candidate_since = ev.timestamp_seconds
                    self.open.end_candidate_entries += 1
            else:
                if prev == RALLY_END_CANDIDATE:
                    self.open.recoveries += 1
                self.open.end_candidate_since = None
                self.open.pending_end_reason = None
        elif nxt == IDLE and ev.contact:
            self.contacts_outside_rally += 1

        if nxt == RALLY_COMPLETE:
            # Terminal, and it auto-resets. See the module docstring: this is what makes
            # reopening a closed rally structurally impossible.
            self.transition_counts[f"{RALLY_COMPLETE}->{IDLE}"] = \
                self.transition_counts.get(f"{RALLY_COMPLETE}->{IDLE}", 0) + 1
            self.state = IDLE
        else:
            self.state = nxt
        return nxt

    def _open_rally(self, ev: FrameEvidence) -> None:
        self.sequence += 1
        # Back-date the start to the earliest shuttle observation shortly before the opening
        # contact. A serve's contact is not the rally's first frame; the annotated boundary
        # starts a little earlier, and this is measured against ground truth in calibration
        # rather than assumed.
        start_frame, start_time = ev.frame_index, ev.timestamp_seconds
        horizon = ev.timestamp_seconds - max(0.0, self.policy.start_backdate_seconds)
        earlier = [t for t in self._recent_shuttle if t[1] >= horizon]
        if earlier:
            start_frame, start_time = min(earlier, key=lambda t: t[1])
        rid = rally_id_for(self.video_id, start_frame, self.sequence,
                           POLICY_VERSION)
        if rid in self._issued:                 # pragma: no cover - sequence is monotonic
            raise RallyStateMachineError(f"rally id {rid} would be reused")
        self._issued.add(rid)
        self.open = _OpenRally(rid, self.sequence, start_frame, start_time,
                               self.policy.max_retained_contacts)
        self.open.touch(ev)
        if ev.contact:
            self.open.add_contact(ev)

    def _complete(self, ev: Optional[FrameEvidence],
                  reason: Optional[str] = None) -> Optional[dict]:
        rally = self.open
        if rally is None:
            return None
        if ev is not None:
            rally.end_frame = ev.frame_index
            rally.end_time = ev.timestamp_seconds
        cause = reason or rally.pending_end_reason or END_QUIET_CONFIRMED
        # The emitted end is the last frame that still carried evidence, not the frame the
        # confirmation happened to land on: the quiet period is not part of the rally.
        end_frame = rally.end_frame
        end_time = rally.end_time
        if cause == END_QUIET_CONFIRMED:
            last = rally.last_shuttle_time if rally.last_shuttle_time is not None \
                else rally.last_contact_time
            if last is not None and last < end_time:
                end_time = last
                end_frame = max(rally.start_frame,
                                int(round(rally.start_frame
                                          + (last - rally.start_time) * self.fps)))
        duration = max(0.0, end_time - rally.start_time)
        reasons = [cause]
        if duration < float(self.policy.minimum_duration_seconds):
            reasons.append(R_TOO_SHORT)
        if len(rally.contacts) < int(self.policy.minimum_contacts):
            reasons.append(R_TOO_FEW_CONTACTS)
        rec = {
            "rally_id": rally.rally_id,
            "sequence": rally.sequence,
            "video_id": self.video_id,
            "start_frame": int(rally.start_frame),
            "end_frame": int(end_frame),
            "start_timestamp_ms": round(rally.start_time * 1000.0, 1),
            "end_timestamp_ms": round(end_time * 1000.0, 1),
            "duration_ms": round(duration * 1000.0, 1),
            "stroke_count": len(rally.contacts),
            "contacts": list(rally.contacts),
            "players": list(rally.players),
            "end_reason": cause,
            "reason_codes": sorted(set(reasons)),
            "frames_seen": rally.frames_seen,
            "shuttle_frames": rally.shuttle_frames,
            "end_candidate_entries": rally.end_candidate_entries,
            "recoveries": rally.recoveries,
            "contacts_dropped": rally.contacts_dropped,
            "below_minimum_duration": duration < float(
                self.policy.minimum_duration_seconds),
        }
        self.completed.append(rec)
        self.open = None
        return rec

    def flush(self) -> Optional[dict]:
        """
        Close any rally still open at end of video.

        The end reason is END_OF_VIDEO and never a confirmed quiet period: the video running
        out is not evidence that a rally finished.
        """
        if self.open is None:
            return None
        rec = self._complete(None, END_OF_VIDEO)
        self.state = IDLE
        return rec

    # ---------------------------------------------------------------- per-frame record
    def _record(self, state: str, reasons: Sequence[str],
                ev: FrameEvidence) -> Dict[str, Any]:
        rally = self.open
        return {
            "policy_version": POLICY_VERSION,
            "frame_index": ev.frame_index,
            "timestamp_ms": round(ev.timestamp_seconds * 1000.0, 1)
            if _finite(ev.timestamp_seconds) else None,
            "state": state,
            "in_rally": state in OPEN_STATES,
            "rally_id": rally.rally_id if rally is not None else None,
            "rally_sequence": rally.sequence if rally is not None else None,
            "rally_elapsed_ms": (round((ev.timestamp_seconds - rally.start_time) * 1000.0,
                                       1) if rally is not None
                                 and _finite(ev.timestamp_seconds) else None),
            "stroke_count_so_far": len(rally.contacts) if rally is not None else 0,
            "reason_codes": sorted(set(reasons)),
            "validation_status": "NOT_VALIDATED",
        }

    # ---------------------------------------------------------------- stats
    def stats(self) -> Dict[str, Any]:
        return {
            "policy_version": POLICY_VERSION,
            "video_id": self.video_id,
            "fps": self.fps,
            "policy": self.policy.to_dict(),
            "frames_seen": self.frames_seen,
            "rallies_completed": len(self.completed),
            "contacts_seen": self.contacts_seen,
            "contacts_outside_rally": self.contacts_outside_rally,
            "state_counts": dict(self.state_counts),
            "transition_counts": dict(sorted(self.transition_counts.items())),
            "out_of_order_frames": self.out_of_order,
            "duplicate_frames": self.duplicate_frames,
            "non_finite_frames": self.non_finite,
            "end_candidate_entries": sum(r["end_candidate_entries"]
                                         for r in self.completed),
            "recoveries": sum(r["recoveries"] for r in self.completed),
            "ids_reused": 0,
        }
