"""
Shuttle temporal consistency filter — the 19 mandatory failure cases. No GPU, no weights.

The filter ships DISABLED on measured evidence (see
SHUTTLE_TEMPORAL_FILTER_IMPLEMENTATION_REPORT.md). These tests still exercise it
ENABLED, because a component that is off today must be correct before anyone turns it on,
and because `test_filter_disabled_is_a_passthrough` is only meaningful if the enabled
path is known to differ.

The load-bearing tests are the two that pin the conservative rule:
`test_single_high_confidence_detection` and `test_no_synthetic_detections` — absence of
history must never become a rejection, and nothing may ever be invented.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import yaml

from src.config_validation import (ConfigError, TEMPORAL_FILTER_DEFAULTS,
                                   validate_temporal_filter)
from src.components.shuttle_temporal_filter import (ACCEPTED, DIRECTION_CONTRADICTION,
                                                    FILTER_DISABLED, GAP_RESET,
                                                    HIGH_CONFIDENCE_NO_HISTORY,
                                                    IMPLAUSIBLE_DISPLACEMENT,
                                                    INSUFFICIENT_HISTORY,
                                                    MOTION_CONSISTENT, NO_HISTORY,
                                                    REJECTED_TEMPORAL, SEQUENCE_RESET,
                                                    SHORT_GAP_RECOVERY, SHOT_RESET,
                                                    ShuttleTemporalFilter)
from src.schemas import perception_schema as S
from _runner import main

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FPS = 30.0

# A deliberately TIGHT motion bound so the enabled path can be exercised. The frozen
# production value is 498.63 px/frame, measured from real shuttle motion; using it here
# would make almost every synthetic case "plausible" and test nothing.
CFG = {"enabled": True, "history_size": 8, "max_gap_frames": 2, "reset_gap_frames": 30,
       "max_px_per_frame": 50.0, "reject_below_confidence": 0.90,
       "direction_cos_min": -1.0, "reset_on_shot_boundary": True}


def f(**over):
    c = dict(CFG); c.update(over)
    return ShuttleTemporalFilter(c)


def box(cx, cy, s=7.0):
    return [cx - s / 2, cy - s / 2, cx + s / 2, cy + s / 2]


def ts(i):
    return i / FPS


# ------------------------------------------------------------------ 1
def test_first_frame_detection():
    d = f().evaluate([(box(100, 100), 0.7)], 0, ts(0))
    assert d.status == INSUFFICIENT_HISTORY, d
    assert d.emit is True, "the first detection of a video must still be emitted"
    assert d.candidate_index == 0


# ------------------------------------------------------------------ 2 + 3
def test_single_high_confidence_detection():
    """Absence of history is NOT evidence of a false positive."""
    d = f().evaluate([(box(300, 300), 0.95)], 10, ts(10))
    assert d.status == INSUFFICIENT_HISTORY
    assert d.reason == HIGH_CONFIDENCE_NO_HISTORY
    assert d.emit is True


def test_single_low_confidence_detection():
    d = f().evaluate([(box(300, 300), 0.56)], 10, ts(10))
    assert d.status == INSUFFICIENT_HISTORY, "a lone detection must not be REJECTED"
    assert d.reason == NO_HISTORY
    assert d.emit is True, "conservative by design: it is emitted, flagged"


# ------------------------------------------------------------------ 4
def test_two_consistent_consecutive_detections():
    ff = f()
    ff.evaluate([(box(100, 100), 0.8)], 0, ts(0))
    d = ff.evaluate([(box(120, 110), 0.8)], 1, ts(1))     # 22 px in 1 frame
    assert d.status == ACCEPTED, d
    assert d.reason == MOTION_CONSISTENT
    assert d.temporal_support >= 1
    assert d.px_per_frame is not None and d.px_per_frame < 50.0


# ------------------------------------------------------------------ 5
def test_physically_implausible_candidate_is_rejected():
    ff = f()
    ff.evaluate([(box(100, 100), 0.8)], 0, ts(0))
    ff.evaluate([(box(110, 105), 0.8)], 1, ts(1))
    d = ff.evaluate([(box(600, 600), 0.6)], 2, ts(2))     # ~690 px in 1 frame
    assert d.status == REJECTED_TEMPORAL, d
    assert d.reason == IMPLAUSIBLE_DISPLACEMENT
    assert d.emit is False, "a rejected candidate must not reach production"
    assert d.px_per_frame > 50.0


def test_rejection_requires_positive_evidence_not_just_absence():
    """With no prior observation the same wild candidate is UNJUDGEABLE, not wrong."""
    d = f().evaluate([(box(600, 600), 0.6)], 2, ts(2))
    assert d.status == INSUFFICIENT_HISTORY and d.emit is True


# ------------------------------------------------------------------ 6
def test_short_valid_detection_gap_is_recovered():
    ff = f()
    ff.evaluate([(box(100, 100), 0.8)], 100, ts(100))
    ff.evaluate([], 101, ts(101))          # detector miss
    ff.evaluate([], 102, ts(102))          # detector miss
    d = ff.evaluate([(box(140, 130), 0.8)], 103, ts(103))   # 50 px over 3 frames
    assert d.status == ACCEPTED, d
    assert d.reason == SHORT_GAP_RECOVERY
    assert d.gap_frames == 3


def test_no_synthetic_detection_is_emitted_during_a_gap():
    ff = f()
    ff.evaluate([(box(100, 100), 0.8)], 100, ts(100))
    for i in (101, 102):
        d = ff.evaluate([], i, ts(i))
        assert d.candidate_index is None, "invented a detection during a gap"
        assert d.status == INSUFFICIENT_HISTORY
    assert len(ff.history) == 1, "an empty frame must not enter the observation history"


# ------------------------------------------------------------------ 7
def test_gap_exceeding_reset_threshold_clears_state():
    ff = f(reset_gap_frames=10)
    ff.evaluate([(box(100, 100), 0.8)], 0, ts(0))
    d = ff.evaluate([(box(600, 600), 0.6)], 50, ts(50))
    assert ff.stats["reset:long_gap"] == 1
    assert d.status == INSUFFICIENT_HISTORY and d.reason == GAP_RESET
    assert d.emit is True, "a stale observation must not be used to reject"


# ------------------------------------------------------------------ 8
def test_hard_shot_boundary_resets_and_does_not_reject_the_new_shot():
    ff = f()
    ff.evaluate([(box(100, 100), 0.8)], 0, ts(0))
    ff.evaluate([(box(110, 105), 0.8)], 1, ts(1))
    # first detection of a new shot, far away - must NOT be rejected
    d = ff.evaluate([(box(620, 40), 0.6)], 2, ts(2), shot_id=1, is_shot_boundary=True)
    assert d.status == INSUFFICIENT_HISTORY, d
    assert d.reason == SHOT_RESET
    assert d.emit is True
    assert len(ff.history) == 1, "history must be cleared across the cut"


def test_shot_id_change_alone_also_resets():
    ff = f()
    ff.evaluate([(box(100, 100), 0.8)], 0, ts(0), shot_id=0)
    d = ff.evaluate([(box(600, 600), 0.6)], 1, ts(1), shot_id=1)
    assert d.reason == SHOT_RESET and d.emit is True


def test_reset_on_shot_boundary_can_be_disabled():
    ff = f(reset_on_shot_boundary=False)
    ff.evaluate([(box(100, 100), 0.8)], 0, ts(0), shot_id=0)
    d = ff.evaluate([(box(600, 600), 0.6)], 1, ts(1), shot_id=1, is_shot_boundary=True)
    assert d.status == REJECTED_TEMPORAL, "with resets off the cut is not special-cased"


# ------------------------------------------------------------------ 9 + 10
def test_frame_index_discontinuity_resets():
    for idx in (5, 10):                       # backwards, then repeated
        ff = f()
        ff.evaluate([(box(100, 100), 0.8)], 10, ts(10))
        d = ff.evaluate([(box(600, 600), 0.6)], idx, ts(idx) + 1.0)
        assert d.reason == SEQUENCE_RESET, (idx, d)
        assert d.emit is True


def test_non_monotonic_timestamp_resets():
    ff = f()
    ff.evaluate([(box(100, 100), 0.8)], 10, 10.0)
    d = ff.evaluate([(box(600, 600), 0.6)], 11, 9.0)     # time went backwards
    assert d.reason == SEQUENCE_RESET
    assert d.emit is True


# ------------------------------------------------------------------ 11
def test_missing_shuttle_frames_are_handled():
    ff = f()
    for i in range(5):
        d = ff.evaluate([], i, ts(i))
        assert d.candidate_index is None and d.status == INSUFFICIENT_HISTORY
    assert not ff.history


# ------------------------------------------------------------------ 12
def test_multiple_candidates_prefers_the_temporally_compatible_one():
    """Not simply the highest confidence: compatibility wins, deterministically."""
    ff = f()
    ff.evaluate([(box(100, 100), 0.8)], 0, ts(0))
    ff.evaluate([(box(110, 100), 0.8)], 1, ts(1))
    d = ff.evaluate([(box(600, 600), 0.95),        # far, confident
                     (box(125, 100), 0.60)],       # near, less confident
                    2, ts(2))
    assert d.status == ACCEPTED
    assert d.candidate_index == 1, "picked the confident-but-implausible candidate"


def test_multiple_candidates_fall_back_to_confidence_when_none_is_compatible():
    ff = f()
    d = ff.evaluate([(box(10, 10), 0.60), (box(500, 500), 0.90)], 0, ts(0))
    assert d.candidate_index == 1


def test_candidate_selection_is_deterministic_on_ties():
    ff1, ff2 = f(), f()
    cands = [(box(10, 10), 0.70), (box(500, 500), 0.70)]
    a = ff1.evaluate(list(cands), 0, ts(0))
    b = ff2.evaluate(list(cands), 0, ts(0))
    assert a.candidate_index == b.candidate_index == 0, "ties must break on order"


# ------------------------------------------------------------------ 13 + 14
def test_invalid_or_unavailable_court_does_not_affect_the_decision():
    """Evidence is IMAGE_SPACE only; the court must not gate the shuttle."""
    ff = f()
    ff.evaluate([(box(100, 100), 0.8)], 0, ts(0), court_xy=None)
    a = ff.evaluate([(box(120, 110), 0.8)], 1, ts(1), court_xy=None)
    ff2 = f()
    ff2.evaluate([(box(100, 100), 0.8)], 0, ts(0), court_xy=(3.0, 5.0))
    b = ff2.evaluate([(box(120, 110), 0.8)], 1, ts(1), court_xy=(3.1, 5.1))
    assert a.status == b.status == ACCEPTED
    assert f().uses_court_evidence is False


# ------------------------------------------------------------------ 15
def test_filter_disabled_is_a_passthrough():
    ff = f(enabled=False)
    d = ff.evaluate([(box(10, 10), 0.6), (box(600, 600), 0.9)], 0, ts(0))
    assert d.status == ACCEPTED and d.reason == FILTER_DISABLED
    assert d.candidate_index == 1, "disabled must reproduce argmax-confidence selection"
    # and it never rejects, however wild the motion
    ff.evaluate([(box(0, 0), 0.9)], 1, ts(1))
    d2 = ff.evaluate([(box(639, 639), 0.9)], 2, ts(2))
    assert d2.status == ACCEPTED and d2.emit is True


def test_production_config_ships_disabled():
    cfg = yaml.safe_load(open(os.path.join(ROOT, "config", "unified_pipeline.yaml"),
                              encoding="utf-8"))
    assert cfg["shuttle_temporal_filter"]["enabled"] is False, (
        "the filter must ship disabled - the held-out evidence does not support it")
    assert TEMPORAL_FILTER_DEFAULTS["enabled"] is False


# ------------------------------------------------------------------ 16
def test_configuration_validation():
    bad = [({"enabled": "yes"}, "bool"), ({"history_size": True}, "bool"),
           ({"max_px_per_frame": float("nan")}, "NaN"),
           ({"max_px_per_frame": float("inf")}, "inf"),
           ({"max_gap_frames": -1}, "negative"),
           ({"direction_cos_min": 2.0}, "out of range"),
           ({"reject_below_confidence": "0.6"}, "string"),
           ({"typo_key": 1}, "unknown key")]
    for section, why in bad:
        try:
            validate_temporal_filter({"shuttle_temporal_filter": section})
        except ConfigError:
            continue
        raise AssertionError(f"{why} was accepted: {section}")
    # missing section -> documented safe default, which is DISABLED
    assert validate_temporal_filter({}) == TEMPORAL_FILTER_DEFAULTS
    assert validate_temporal_filter({})["enabled"] is False


# ------------------------------------------------------------------ 17 + 18
def test_no_synthetic_detections_ever():
    """Every emitted candidate index must point into the caller's own candidate list."""
    ff = f()
    seqs = [[(box(100, 100), 0.8)], [], [(box(130, 120), 0.8)], [],
            [(box(600, 600), 0.6)], []]
    for i, c in enumerate(seqs):
        d = ff.evaluate(c, i, ts(i))
        if d.candidate_index is None:
            assert not c or not d.emit
        else:
            assert 0 <= d.candidate_index < len(c), "index outside the candidate list"
    for o in ff.history:
        assert any(abs(o.cx - (b[0][0] + b[0][2]) / 2) < 1e-9
                   for c in seqs for b in c), "history holds a position no detector produced"


def test_no_stale_carry_forward():
    ff = f()
    ff.evaluate([(box(100, 100), 0.9)], 0, ts(0))
    for i in range(1, 6):
        d = ff.evaluate([], i, ts(i))
        assert d.candidate_index is None, "carried a previous detection forward"
    assert len(ff.history) == 1


def test_rejected_candidate_never_reaches_the_production_shuttle_field():
    rec = S.make_frame_record(
        video_id="v", frame_index=1, timestamp_seconds=0.03,
        court=S.make_court(False), players=[], rackets=[], shuttle=None,
        diagnostics={"court_status": "ok", "player_status": "ok",
                     "racket_status": "ok", "shuttle_status": "ok"})
    rec["system"]["shuttle_temporal"] = S.make_shuttle_temporal(
        REJECTED_TEMPORAL, IMPLAUSIBLE_DISPLACEMENT, 0,
        S.make_object((1, 1, 8, 8), 0.6), enabled=True)
    S.validate(rec)
    assert rec["shuttle"] is None
    # and the schema refuses the contradiction
    rec["shuttle"] = S.make_shuttle((1, 1, 8, 8), 0.6)
    try:
        S.validate(rec)
        raise SystemExit("schema allowed a suppressed candidate to also be emitted")
    except S.SchemaError:
        pass


def test_schema_refuses_a_rejected_status_on_the_production_shuttle():
    rec = S.make_frame_record(
        video_id="v", frame_index=1, timestamp_seconds=0.03,
        court=S.make_court(False), players=[], rackets=[],
        shuttle=S.make_shuttle((1, 1, 8, 8), 0.6, temporal_status=REJECTED_TEMPORAL),
        diagnostics={"court_status": "ok", "player_status": "ok",
                     "racket_status": "ok", "shuttle_status": "ok"})
    try:
        S.validate(rec)
        raise SystemExit("REJECTED_TEMPORAL was emitted as a production shuttle")
    except S.SchemaError:
        pass


# ------------------------------------------------------------------ 19
def test_deterministic_output_for_identical_input():
    seq = [([(box(100 + 9 * i, 100), 0.6 + 0.001 * i)] if i % 3 else []) for i in range(40)]
    def run():
        ff = f()
        return [(d.status, d.reason, d.candidate_index, d.temporal_support)
                for i, c in enumerate(seq) for d in [ff.evaluate(c, i, ts(i))]]
    assert run() == run()


def test_state_is_bounded():
    ff = f(history_size=4)
    for i in range(500):
        ff.evaluate([(box(100 + (i % 3), 100), 0.8)], i, ts(i))
    assert len(ff.history) == 4, "history is not bounded"


def test_summary_reports_configuration_and_counts():
    ff = f()
    ff.evaluate([(box(100, 100), 0.8)], 0, ts(0))
    s = ff.summary()
    assert s["enabled"] is True and s["evidence_space"] == "IMAGE_SPACE"
    assert s["uses_court_evidence"] is False
    assert s["max_px_per_frame"] == 50.0
    assert INSUFFICIENT_HISTORY in s["counts"]


if __name__ == "__main__":
    main(dict(globals()), "test_shuttle_temporal_filter")
