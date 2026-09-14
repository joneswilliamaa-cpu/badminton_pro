"""
Regression tests for the Video 2 ID-switch fix. No GPU, synthetic detections only.

Each test pins one behaviour that the event audit showed was either broken or was
load-bearing and must not break. The two that pin the actual regression are
test_staleness_gate_matches_tracker_lifetime and
test_track_alive_but_unrecoverable_dead_zone_is_closed.
"""
from __future__ import annotations

import copy
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from player_tracking.config import load_config
from player_tracking.detection_recovery import RecoveryGate
from player_tracking.schemas import Detection, TrackState
from player_tracking.tracker import ByteTrackCourt


def cfg(**over):
    c = load_config()
    for k, v in over.items():
        sec, key = k.split(".", 1)
        c[sec][key] = v
    return c


def box(cx, cy, w=60.0, h=160.0, conf=0.9):
    return Detection(bbox_xyxy=(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2),
                     confidence=conf)


class FakeCourt:
    valid = True

    def __init__(self, scale=0.01, valid=True):
        self.scale = scale
        self.valid = valid

    def image_to_court(self, xy):
        if not self.valid:
            return None
        return (float(xy[0]) * self.scale, float(xy[1]) * self.scale)


def make_tracker(c=None, recovery=True):
    c = c or cfg()
    gate = RecoveryGate(c) if recovery else None
    tr = ByteTrackCourt(c, recovery=gate)
    tr.fps = 30.0
    return tr


def establish(tr, dets, frames=8, court=None, start=0, as_players=True):
    """Run frames of detections, then mark the tracks as confirmed players.

    The player-filter state has to be set explicitly: these tracks never pass through
    PlayerFilter, and the recovery gate correctly refuses a non-player before it looks
    at anything else. Without this the tests would all stop at `track_eligibility` and
    never exercise the gate under test.
    """
    for f in range(start, start + frames):
        tr.update(dets, f, court)
    if as_players:
        for t in tr.tracks:
            t._is_player = True
            t.player_score = 1.0
    return f + 1


# ------------------------------------------------------- 1-2 ambiguity rejection
def test_ambiguous_candidate_is_rejected():
    """A weak box sitting between two tracks must not be handed to either.

    Enables the gate explicitly: it ships DISABLED because the Video 2 audit found no
    ambiguity-caused switch and it costs measurable availability. The mechanism must
    still work for the day an audit does find one.
    """
    c = cfg()
    c["detection_recovery"]["ambiguity_rejection"] = True
    tr = make_tracker(c)
    nxt = establish(tr, [box(400, 400), box(470, 400)], 8)
    for t in tr.tracks:
        t.state = TrackState.CONFIRMED
    # candidate exactly between the two confirmed tracks, overlapping both
    tr.update([box(435, 400, conf=0.25)], nxt, None)
    amb = [r for r in tr.recovery_rejections if r["failed_gate"] == "ambiguity"]
    assert amb, "a candidate equidistant from two tracks must be refused"
    d = amb[0]["detail"]
    assert d["score_margin"] < c["detection_recovery"]["min_score_margin"]


def test_equal_score_candidates_do_not_force_a_recovery():
    c = cfg()
    c["detection_recovery"]["ambiguity_rejection"] = True
    tr = make_tracker(c)
    nxt = establish(tr, [box(400, 400), box(470, 400)], 8)
    for t in tr.tracks:
        t.state = TrackState.CONFIRMED
    before = len(tr.recovery_events)
    tr.update([box(435, 400, conf=0.25)], nxt, None)
    assert len(tr.recovery_events) == before, \
        "no recovery may be recorded when the assignment is a coin flip"


# ------------------------------------------------------ 3-4 one-to-one guarantees
def test_one_candidate_cannot_recover_two_tracks():
    tr = make_tracker()
    nxt = establish(tr, [box(400, 400), box(900, 400)], 8)
    for t in tr.tracks:
        t.state = TrackState.CONFIRMED
    for f in range(nxt, nxt + 25):
        tr.update([box(402, 400, conf=0.30)], f, None)
        per_frame = [e for e in tr.recovery_events if e["frame_index"] == f]
        assert len(per_frame) <= 1, "one candidate matched more than one track"
        assert len({e["track_id"] for e in per_frame}) == len(per_frame)


def test_one_track_cannot_receive_two_recoveries_in_a_frame():
    tr = make_tracker()
    nxt = establish(tr, [box(400, 400)], 8)
    tr.tracks[0].state = TrackState.CONFIRMED
    for f in range(nxt, nxt + 12):
        tr.update([box(404, 400, conf=0.28), box(408, 402, conf=0.26)], f, None)
        per = [e for e in tr.recovery_events if e["frame_index"] == f]
        ids = [e["track_id"] for e in per]
        assert len(ids) == len(set(ids)), "a track received two recoveries in one frame"


# ------------------------------------------------------------ 5-6 shot boundaries
def test_recovery_disabled_across_hard_cut():
    tr = make_tracker()
    nxt = establish(tr, [box(400, 400)], 8)
    tr.tracks[0].state = TrackState.CONFIRMED
    tr.update([], nxt, None, is_shot_boundary=True)          # the cut
    tr.update([box(404, 400, conf=0.30)], nxt + 1, None)
    blocked = [r for r in tr.recovery_rejections
               if r["failed_gate"] == "shot_boundary"]
    assert blocked, "recovery must not reach back across a hard cut"


def test_recovery_disabled_during_graphic_wipe():
    """A dissolve is signalled through the same boundary flag as a hard cut."""
    tr = make_tracker()
    nxt = establish(tr, [box(400, 400)], 8)
    tr.tracks[0].state = TrackState.CONFIRMED
    tr.update([], nxt, None, is_shot_boundary=True)          # dissolve boundary
    for f in range(nxt + 1, nxt + 4):
        tr.update([box(406, 400, conf=0.28)], f, None)
    assert any(r["failed_gate"] == "shot_boundary"
               for r in tr.recovery_rejections)


# ------------------------------------------------------------------- 7 court gate
def test_stale_court_coordinates_are_not_used_when_court_invalid():
    """An invalid homography must disable the court gate, not fail candidates on it."""
    c = cfg()
    gate = RecoveryGate(c)
    tr = make_tracker(c)
    nxt = establish(tr, [box(400, 400)], 8, court=FakeCourt())
    t = tr.tracks[0]
    t.state = TrackState.CONFIRMED
    t.court_xy = (4.0, 4.0)                      # stale, from when court was valid
    ok, why = gate._court(t, box(404, 400, conf=0.3), FakeCourt(valid=False))[0]
    assert ok, f"court gate must self-disable when the homography is invalid: {why}"
    ok2, _ = gate._court(t, box(404, 400, conf=0.3), None)[0]
    assert ok2, "no court object must also disable the gate"


# ------------------------------------------ 8-9 provenance / predicted-not-detected
def test_provenance_is_never_mixed():
    tr = make_tracker()
    nxt = establish(tr, [box(400, 400, conf=0.9)], 8)
    t = tr.tracks[0]
    assert t.detection_source == "high_confidence"
    assert t.detector_confidence is not None
    tr.update([], nxt, None)                                  # miss
    assert t.detection_source == "predicted"
    assert t.detector_confidence is None, \
        "a predicted row must not carry a stale detector confidence"
    assert t.recovery_confidence is None


def test_predicted_rows_carry_no_detector_evidence():
    tr = make_tracker()
    nxt = establish(tr, [box(400, 400)], 8)
    tr.tracks[0].state = TrackState.CONFIRMED
    for f in range(nxt, nxt + 5):
        tr.update([], f, None)
    t = tr.tracks[0]
    assert t.detection_source == "predicted"
    assert t.frames_since_real_detection == 5
    assert t.detector_confidence is None


# ------------------------------------------------------ 10 recovery never creates
def test_recovery_never_creates_a_new_player_track():
    tr = make_tracker()
    for f in range(60):
        tr.update([box(500, 400, conf=0.25)], f, None)       # low conf only, forever
    assert len(tr.tracks) == 0
    assert not tr.recovery_events


# --------------------------------------------------- THE REGRESSION ITSELF (fix 2)
def test_staleness_gate_matches_tracker_lifetime():
    """
    The Video 2 root cause: the recovery staleness limit was 12 while the tracker kept
    LOST tracks for 30, so frames 13-30 were alive-but-unrecoverable.
    """
    c = cfg()
    gate = RecoveryGate(c)
    assert gate._max_stale == c["tracker"]["max_lost_frames"], (
        f"staleness limit {gate._max_stale} must equal max_lost_frames "
        f"{c['tracker']['max_lost_frames']}; disagreeing values recreate the regression")


def test_track_alive_but_unrecoverable_dead_zone_is_closed():
    c = cfg()
    gate = RecoveryGate(c)
    tr = make_tracker(c)
    nxt = establish(tr, [box(400, 400)], 8)
    t = tr.tracks[0]
    t.state = TrackState.LOST
    for stale in range(1, c["tracker"]["max_lost_frames"] + 1):
        t.frames_since_real_detection = stale
        ok, _ = gate._staleness(t)
        assert ok, (f"a track {stale} frames stale is still alive "
                    f"(max_lost_frames={c['tracker']['max_lost_frames']}) "
                    "but recovery refused it - this is the dead zone")


def test_explicit_staleness_override_still_works():
    c = cfg()
    c["detection_recovery"]["max_frames_since_real_detection"] = 5
    gate = RecoveryGate(c)
    assert gate._max_stale == 5


def test_ambiguity_rejection_ships_disabled_on_evidence():
    """
    Pins the shipped default. The audit attributed every recovery-introduced episode to
    the staleness gate, none to ambiguity, and enabling it cost 1.4 pp (video 1) and
    2.2 pp (video 2) of evidenced availability. If this default is ever flipped it
    should be because a new audit found an ambiguity-caused switch.
    """
    c = load_config()
    assert c["detection_recovery"]["ambiguity_rejection"] is False
    assert c["detection_recovery"]["min_score_margin"] == 0.02


# ----------------------------------------------- heuristic correctness (fix 1)
def test_removed_track_can_only_be_claimed_once():
    """
    One death produced several flags before the fix: Video 2 flagged track 8 against
    both 10 and 12, and track 16 against both 17 and 18.
    """
    tr = make_tracker(recovery=False)
    tr._recently_removed = [(8, 0, [400.0, 300.0, 460.0, 460.0], (4.0, 4.0))]
    tr.frame_idx = 5

    class T:
        track_id = 10
        last_bbox = [402.0, 302.0, 462.0, 462.0]
        court_xy = (4.02, 4.02)
    tr._check_id_switch(T())
    first = [e for e in tr.events if e["event"] == "possible_id_switch"]
    assert len(first) == 1

    class T2(T):
        track_id = 12
    tr._check_id_switch(T2())
    second = [e for e in tr.events if e["event"] == "possible_id_switch"]
    assert len(second) == 1, \
        "the same removed track was claimed twice; one death is one episode"


def test_stale_court_position_cannot_alone_raise_a_flag():
    """
    A court position 40 frames old cannot constrain identity: a player covers metres in
    that time. Four of the seven Video 2 flags fired exactly this way.
    """
    tr = make_tracker(recovery=False)
    tr.fps = 60.0
    # far apart in the image (IoU 0), close in a STALE court reading
    tr._recently_removed = [(8, 0, [100.0, 300.0, 160.0, 460.0], (4.0, 4.0))]
    tr.frame_idx = 40

    class T:
        track_id = 10
        last_bbox = [900.0, 300.0, 960.0, 460.0]
        court_xy = (4.5, 4.2)
    tr._check_id_switch(T())
    assert not [e for e in tr.events if e["event"] == "possible_id_switch"], \
        "a 40-frame-old court position must not be treated as identity evidence"


if __name__ == "__main__":
    import _runner
    _runner.main(dict(globals()), "test_id_switch_regression")
