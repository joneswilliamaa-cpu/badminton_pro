"""
Shuttle temporal consistency filter.

THIS IS NOT A TRACKER. It answers exactly one question per frame:

    given this detector candidate and the recent REAL detector observations,
    is this candidate temporally plausible?

It never predicts, interpolates, smooths, or invents a position. Every observation it
stores is a box the detector actually produced. When it rejects a candidate the
production shuttle field becomes null - it does not substitute anything.

THE CONSERVATIVE RULE THAT SHAPES THE DESIGN
    Absence of history is NOT evidence of a false positive. A shuttle travelling at
    100 m/s legitimately appears in one frame and is gone. So a candidate with no
    compatible history is INSUFFICIENT_HISTORY, not REJECTED_TEMPORAL, and
    INSUFFICIENT_HISTORY is emitted to production by default. Rejection requires
    POSITIVE evidence of inconsistency - a displacement faster than a shuttle can move,
    measured against a real prior observation in the same shot.

    That asymmetry is deliberate: the measured failure mode is isolated false positives,
    but the measured cost of over-rejecting is losing real high-speed shuttles, and only
    the second is unrecoverable downstream.

STATE
    A bounded deque of at most `history_size` accepted observations, each carrying frame
    index, timestamp, centre, confidence and shot id. Nothing else. State resets on a
    shot boundary, a backwards or repeated frame index, a non-monotonic timestamp, a gap
    longer than `reset_gap_frames`, or an explicit reset() call.

COORDINATE SPACE
    All evidence is IMAGE SPACE (source video pixels). Court geometry is deliberately not
    used: the shuttle is frequently above or outside the court polygon, and the court is
    invalid on 6-100% of frames depending on content, so a court-dependent filter would
    degrade exactly where it is needed most. `court_xy` is accepted and recorded for
    future analysis but takes no part in any decision - see `uses_court_evidence`.
"""
from __future__ import annotations

import collections
import dataclasses
import math
from typing import Deque, List, Optional, Sequence, Tuple

# ------------------------------------------------------------------ decision states
ACCEPTED = "ACCEPTED"
REJECTED_TEMPORAL = "REJECTED_TEMPORAL"
INSUFFICIENT_HISTORY = "INSUFFICIENT_HISTORY"
DECISIONS = (ACCEPTED, REJECTED_TEMPORAL, INSUFFICIENT_HISTORY)

# ------------------------------------------------------------------------- reasons
MOTION_CONSISTENT = "MOTION_CONSISTENT"
SHORT_GAP_RECOVERY = "SHORT_GAP_RECOVERY"
HIGH_CONFIDENCE_NO_HISTORY = "HIGH_CONFIDENCE_NO_HISTORY"
NO_HISTORY = "INSUFFICIENT_HISTORY"
IMPLAUSIBLE_DISPLACEMENT = "IMPLAUSIBLE_DISPLACEMENT"
DIRECTION_CONTRADICTION = "DIRECTION_CONTRADICTION"
SHOT_RESET = "SHOT_RESET"
GAP_RESET = "GAP_RESET"
SEQUENCE_RESET = "SEQUENCE_RESET"
FILTER_DISABLED = "FILTER_DISABLED"


@dataclasses.dataclass(frozen=True)
class Observation:
    """One REAL detector observation that was emitted to production."""
    frame_index: int
    timestamp: float
    cx: float
    cy: float
    confidence: float
    shot_id: int


@dataclasses.dataclass(frozen=True)
class Decision:
    status: str
    reason: str
    candidate_index: Optional[int]          # index into the candidate list, or None
    temporal_support: Optional[int]         # compatible prior observations, or None
    displacement_px: Optional[float] = None
    px_per_frame: Optional[float] = None
    px_per_second: Optional[float] = None
    gap_frames: Optional[int] = None
    direction_cos: Optional[float] = None

    @property
    def emit(self) -> bool:
        """Whether the candidate reaches the production shuttle field."""
        return self.status in (ACCEPTED, INSUFFICIENT_HISTORY)


def _centre(b: Sequence[float]) -> Tuple[float, float]:
    return ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0)


class ShuttleTemporalFilter:
    """
    Stateful, deterministic, CPU-only. One instance per video.

    Every threshold is supplied by configuration; none is hard-coded here, because each
    was selected from a measured distribution on the validation split and freezing them
    in code would hide that provenance.
    """

    def __init__(self, cfg: dict):
        c = cfg or {}
        self.enabled = bool(c.get("enabled", False))
        self.history_size = int(c.get("history_size", 8))
        self.max_gap_frames = int(c.get("max_gap_frames", 3))
        self.reset_gap_frames = int(c.get("reset_gap_frames", 30))
        self.max_px_per_frame = float(c.get("max_px_per_frame", 0.0))
        self.reject_min_confidence_margin = float(
            c.get("reject_below_confidence", 1.0))
        self.direction_cos_min = float(c.get("direction_cos_min", -1.0))
        self.reset_on_shot_boundary = bool(c.get("reset_on_shot_boundary", True))
        self.uses_court_evidence = False    # IMAGE_SPACE only, by design

        self._hist: Deque[Observation] = collections.deque(maxlen=self.history_size)
        self._last_frame: Optional[int] = None
        self._last_ts: Optional[float] = None
        self._shot_id: Optional[int] = None
        self.stats = collections.Counter()

    # ------------------------------------------------------------------ state
    def reset(self, reason: str = "explicit"):
        self._hist.clear()
        self._last_frame = None
        self._last_ts = None
        self.stats[f"reset:{reason}"] += 1

    @property
    def history(self) -> List[Observation]:
        return list(self._hist)

    def _maybe_reset(self, frame_index: int, timestamp: float, shot_id: int,
                     is_shot_boundary: bool) -> Optional[str]:
        """Returns the reset reason, or None. Checked BEFORE any candidate is judged."""
        if self.reset_on_shot_boundary and (
                is_shot_boundary or (self._shot_id is not None
                                     and shot_id != self._shot_id)):
            self.reset("shot_boundary")
            self._shot_id = shot_id
            return SHOT_RESET
        self._shot_id = shot_id
        if self._last_frame is not None:
            # a frame index that goes backwards or repeats means the sequence this state
            # describes no longer exists
            if frame_index <= self._last_frame:
                self.reset("frame_discontinuity")
                return SEQUENCE_RESET
            if self._last_ts is not None and timestamp <= self._last_ts:
                self.reset("non_monotonic_timestamp")
                return SEQUENCE_RESET
            if frame_index - self._last_frame > self.reset_gap_frames:
                self.reset("long_gap")
                return GAP_RESET
        return None

    # -------------------------------------------------------------- evaluation
    def _score_candidate(self, cx, cy, conf, frame_index, timestamp):
        """
        Compatibility of one candidate with the most recent observation.

        Returns (compatible, support, metrics). `support` counts prior observations in
        history that this candidate is kinematically compatible with, which is the
        "temporal support" the schema reports.
        """
        if not self._hist:
            return None, 0, {}
        prev = self._hist[-1]
        gap = frame_index - prev.frame_index
        dt = max(timestamp - prev.timestamp, 1e-9)
        d = math.hypot(cx - prev.cx, cy - prev.cy)
        ppf = d / max(gap, 1)
        pps = d / dt

        support = 0
        for o in self._hist:
            g = max(frame_index - o.frame_index, 1)
            if math.hypot(cx - o.cx, cy - o.cy) / g <= self.max_px_per_frame:
                support += 1

        cos = None
        if len(self._hist) >= 2:
            a, b = self._hist[-2], self._hist[-1]
            vx, vy = b.cx - a.cx, b.cy - a.cy
            dx, dy = cx - b.cx, cy - b.cy
            nv, nd = math.hypot(vx, vy), math.hypot(dx, dy)
            if nv > 1e-6 and nd > 1e-6:
                cos = (vx * dx + vy * dy) / (nv * nd)

        m = {"displacement_px": round(d, 2), "px_per_frame": round(ppf, 2),
             "px_per_second": round(pps, 2), "gap_frames": int(gap),
             "direction_cos": None if cos is None else round(cos, 3)}
        # `max_gap_frames` counts MISSING frames, not the frame delta. Frame 100 -> 103
        # has a delta of 3 and two missing frames (101, 102), so max_gap_frames = 2
        # admits it. Counting the delta instead made the parameter name mean one less
        # than an operator would expect, which a test caught.
        compatible = ((gap - 1) <= self.max_gap_frames
                      and ppf <= self.max_px_per_frame)
        return compatible, support, m

    def evaluate(self, candidates: Sequence[Tuple[Sequence[float], float]],
                 frame_index: int, timestamp: float, shot_id: int = 0,
                 is_shot_boundary: bool = False, court_xy=None) -> Decision:
        """
        Judge this frame's candidates. Returns exactly one Decision.

        `candidates` is the detector's post-NMS list at the production threshold, in
        SOURCE pixels: [(bbox_xyxy, confidence), ...]. No future information is used.
        """
        if not self.enabled:
            best = _argmax_conf(candidates)
            self.stats["disabled"] += 1
            return Decision(ACCEPTED, FILTER_DISABLED, best, None)

        reset_reason = self._maybe_reset(frame_index, timestamp, shot_id,
                                         is_shot_boundary)
        self._last_frame = frame_index
        self._last_ts = timestamp

        if not candidates:
            self.stats["no_candidate"] += 1
            return Decision(INSUFFICIENT_HISTORY, NO_HISTORY, None, None)

        # ---- CANDIDATE SELECTION (deterministic, no future information)
        # Prefer a candidate that is temporally compatible; among compatible ones take
        # the highest confidence; if none is compatible fall back to highest confidence.
        # Ties break on candidate order, which is the detector's deterministic NMS order.
        scored = []
        for i, (box, conf) in enumerate(candidates):
            cx, cy = _centre(box)
            compat, support, m = self._score_candidate(cx, cy, conf, frame_index,
                                                       timestamp)
            scored.append((i, cx, cy, float(conf), compat, support, m))
        compatible = [s for s in scored if s[4] is True]
        pool = compatible if compatible else scored
        pick = max(pool, key=lambda s: (s[3], -s[0]))
        i, cx, cy, conf, compat, support, m = pick

        # ---- DECISION
        if reset_reason is not None or not self._hist:
            # No usable history: emit, but say so. A reset is reported with its cause so
            # the first detection of a new shot is not mistaken for a weak one.
            reason = (reset_reason if reset_reason is not None
                      else (HIGH_CONFIDENCE_NO_HISTORY
                            if conf >= self.reject_min_confidence_margin else NO_HISTORY))
            self._remember(frame_index, timestamp, cx, cy, conf, shot_id)
            self.stats[INSUFFICIENT_HISTORY] += 1
            return Decision(INSUFFICIENT_HISTORY, reason, i, support, **m)

        if compat:
            reason = (SHORT_GAP_RECOVERY if m["gap_frames"] > 1 else MOTION_CONSISTENT)
            self._remember(frame_index, timestamp, cx, cy, conf, shot_id)
            self.stats[ACCEPTED] += 1
            return Decision(ACCEPTED, reason, i, support, **m)

        # Incompatible with the most recent observation. Rejection needs POSITIVE
        # evidence, so it applies only inside the gap window - beyond it the prior
        # observation is simply too old to constrain anything and the candidate is
        # unjudgeable rather than wrong.
        if (m["gap_frames"] - 1) > self.max_gap_frames:
            self._remember(frame_index, timestamp, cx, cy, conf, shot_id)
            self.stats[INSUFFICIENT_HISTORY] += 1
            return Decision(INSUFFICIENT_HISTORY, NO_HISTORY, i, support, **m)

        # A confident candidate is given the benefit of the doubt: confidence is an
        # evidence feature, never a modification of the detector's score.
        if conf >= self.reject_min_confidence_margin:
            self._remember(frame_index, timestamp, cx, cy, conf, shot_id)
            self.stats[INSUFFICIENT_HISTORY] += 1
            return Decision(INSUFFICIENT_HISTORY, HIGH_CONFIDENCE_NO_HISTORY, i,
                            support, **m)

        cos = m["direction_cos"]
        if (cos is not None and cos < self.direction_cos_min
                and m["px_per_frame"] > self.max_px_per_frame):
            self.stats[REJECTED_TEMPORAL] += 1
            return Decision(REJECTED_TEMPORAL, DIRECTION_CONTRADICTION, i, support, **m)
        self.stats[REJECTED_TEMPORAL] += 1
        return Decision(REJECTED_TEMPORAL, IMPLAUSIBLE_DISPLACEMENT, i, support, **m)

    def _remember(self, frame_index, timestamp, cx, cy, conf, shot_id):
        self._hist.append(Observation(int(frame_index), float(timestamp), float(cx),
                                      float(cy), float(conf), int(shot_id)))

    # ------------------------------------------------------------------ reporting
    def summary(self) -> dict:
        return {"enabled": self.enabled,
                "history_size": self.history_size,
                "max_gap_frames": self.max_gap_frames,
                "reset_gap_frames": self.reset_gap_frames,
                "max_px_per_frame": self.max_px_per_frame,
                "reject_below_confidence": self.reject_min_confidence_margin,
                "direction_cos_min": self.direction_cos_min,
                "reset_on_shot_boundary": self.reset_on_shot_boundary,
                "uses_court_evidence": self.uses_court_evidence,
                "evidence_space": "IMAGE_SPACE",
                "counts": {k: int(v) for k, v in sorted(self.stats.items())}}


def _argmax_conf(candidates) -> Optional[int]:
    if not candidates:
        return None
    return max(range(len(candidates)), key=lambda i: (candidates[i][1], -i))
