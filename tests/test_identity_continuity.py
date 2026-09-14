"""
Identity continuity classification on synthetic track sequences. No GPU, no video.

The tests that matter most are the two that pin the DEFINITION:
test_true_id_switch_requires_a_live_track_to_teleport and
test_fragmentation_is_never_counted_as_an_id_switch. Everything else in this module is
downstream of getting that distinction right.
"""
from __future__ import annotations

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from player_tracking.config import load_config
from player_tracking.identity_continuity import (AMBIGUOUS, CAMERA_CUT_RESET,
                                                 GRAPHIC_WIPE_TRANSITION,
                                                 IdentityContinuityAnalyzer,
                                                 PLAYER_REENTERED_FRAME,
                                                 TRACK_FRAGMENTATION,
                                                 TRUE_ID_SWITCH,
                                                 summarise_events)
from player_tracking.kalman import KalmanBoxFilter, xyxy_to_xyah
from player_tracking.schemas import TrackState

W, H = 1280, 720
FPS = 30.0


class FakeTrack:
    """Minimal stand-in carrying exactly what the analyser reads."""

    def __init__(self, tid, bbox, source="high_confidence", court=None,
                 vel=None, state=TrackState.CONFIRMED, since_real=0):
        self.track_id = tid
        self._bbox = [float(v) for v in bbox]
        self.state = state
        self.detection_source = source
        self.court_xy = court
        self.frames_since_real_detection = since_real
        self._vel = vel
        kf = KalmanBoxFilter()
        self.mean, self.cov = kf.initiate(xyxy_to_xyah(self._bbox))

    @property
    def bbox(self):
        return np.array(self._bbox, float)

    def velocity_mps(self, fps, window=5):
        return self._vel


def analyzer(**over):
    c = load_config()
    for k, v in over.items():
        c["identity_continuity"]["thresholds"][k] = v
    return IdentityContinuityAnalyzer(c, (W, H), FPS)


def box(cx, cy, w=60, h=160):
    return [cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2]


def feed(a, frames):
    """frames: list of (frame_idx, [FakeTrack...], court_valid, shot_id, is_cut, wipe)"""
    for fi, tracks, cv, sid, cut, wipe in frames:
        a.observe(fi, tracks, cv, sid, is_shot_boundary=cut, is_dissolve=wipe,
                  is_player_fn=lambda t: True)


def seq(a, tid, start, end, cx_fn, cy=400, court_fn=None, source="high_confidence",
        shot=0, cv=True, offset=0):
    out = []
    for f in range(start, end + 1):
        c = None if court_fn is None else court_fn(f)
        out.append((f, [FakeTrack(tid, box(cx_fn(f), cy), source, c)], cv, shot,
                    False, False))
    return out


def merge(*streams):
    """Interleave per-frame streams that may share frames."""
    byf = {}
    meta = {}
    for st in streams:
        for fi, tracks, cv, sid, cut, wipe in st:
            byf.setdefault(fi, []).extend(tracks)
            meta[fi] = (cv, sid, cut or meta.get(fi, (0, 0, False, False))[2],
                        wipe or meta.get(fi, (0, 0, False, False))[3])
    return [(fi, byf[fi], meta[fi][0], meta[fi][1], meta[fi][2], meta[fi][3])
            for fi in sorted(byf)]


def classify(a):
    res = a.analyse()
    return {e["new_track_id"]: e for e in res["events"]}, res


# ------------------------------------------------------------------ 1 fragmentation
def test_same_player_fragmentation_is_detected():
    a = analyzer()
    s1 = seq(a, 1, 0, 40, lambda f: 400 + 2 * f, court_fn=lambda f: (3.0, 6.0))
    # 4-frame gap, resumes exactly where the motion model would put it
    s2 = seq(a, 2, 45, 80, lambda f: 400 + 2 * f, court_fn=lambda f: (3.0, 6.0))
    feed(a, s1 + s2)
    ev, _ = classify(a)
    assert ev[2]["classification"] == TRACK_FRAGMENTATION, ev[2]
    assert ev[2]["old_track_id"] == 1
    assert ev[2]["fragmentation_score"] >= 0.65


def test_genuine_different_player_is_not_fragmentation():
    a = analyzer()
    s1 = seq(a, 1, 0, 40, lambda f: 300, court_fn=lambda f: (1.0, 3.0))
    # new track appears on the far side of the frame, nowhere near the prediction
    s2 = seq(a, 2, 45, 80, lambda f: 1150, cy=300, court_fn=lambda f: (5.5, 11.0))
    feed(a, s1 + s2)
    ev, _ = classify(a)
    assert ev[2]["classification"] != TRACK_FRAGMENTATION, ev[2]
    assert ev[2]["fragmentation_score"] < 0.65


# ------------------------------------------------------------ 3-4 exit and re-entry
def test_player_leaving_and_reentering_frame():
    a = analyzer()
    s1 = seq(a, 1, 0, 30, lambda f: max(20, 400 - 14 * f))       # walks off left edge
    s2 = seq(a, 2, 60, 90, lambda f: 25 + (f - 60) * 8)          # re-enters at left
    feed(a, s1 + s2)
    ev, _ = classify(a)
    assert ev[2]["classification"] == PLAYER_REENTERED_FRAME, ev[2]


def test_track_ending_mid_frame_is_not_an_exit():
    a = analyzer()
    s1 = seq(a, 1, 0, 30, lambda f: 640)
    s2 = seq(a, 2, 60, 90, lambda f: 640)
    feed(a, s1 + s2)
    ev, _ = classify(a)
    assert ev[2]["classification"] != PLAYER_REENTERED_FRAME, ev[2]


# ------------------------------------------------------------- 5-6 shot boundaries
def test_hard_camera_cut_is_not_fragmentation():
    a = analyzer()
    s1 = seq(a, 1, 0, 30, lambda f: 400)
    cut = [(31, [], True, 1, True, False)]
    s2 = seq(a, 2, 33, 60, lambda f: 400, shot=1)
    feed(a, s1 + cut + s2)
    ev, _ = classify(a)
    assert ev[2]["classification"] in (CAMERA_CUT_RESET, GRAPHIC_WIPE_TRANSITION), ev[2]
    assert ev[2]["classification"] != TRACK_FRAGMENTATION


def test_graphic_wipe_is_classified_as_wipe_not_fragmentation():
    a = analyzer()
    s1 = seq(a, 1, 0, 30, lambda f: 400)
    wipe = [(31, [], True, 1, True, True)]
    s2 = seq(a, 2, 33, 60, lambda f: 400, shot=1)
    feed(a, s1 + wipe + s2)
    ev, _ = classify(a)
    assert ev[2]["classification"] == GRAPHIC_WIPE_TRANSITION, ev[2]


# --------------------------------------------------------- 7-8 detector loss length
def test_short_detector_loss_scores_higher_than_long_loss():
    short = analyzer()
    feed(short, seq(short, 1, 0, 40, lambda f: 400)
         + seq(short, 2, 43, 70, lambda f: 400))
    long_ = analyzer()
    feed(long_, seq(long_, 1, 0, 40, lambda f: 400)
         + seq(long_, 2, 85, 120, lambda f: 400))
    es, _ = classify(short)
    el, _ = classify(long_)
    assert es[2]["fragmentation_score"] > el.get(2, {"fragmentation_score": 0})[
        "fragmentation_score"], "a shorter gap must be stronger evidence"


def test_gap_beyond_search_window_produces_no_candidate():
    a = analyzer()
    feed(a, seq(a, 1, 0, 30, lambda f: 400) + seq(a, 2, 200, 230, lambda f: 400))
    ev, res = classify(a)
    assert not any(p["new_track"] == 2 for p in res["candidate_pairs"]), \
        "a gap far beyond max_continuation_gap_frames must not be a candidate"


# ---------------------------------------------------------------- 9-10 ambiguity
def test_two_equally_plausible_old_tracks_are_ambiguous():
    a = analyzer()
    # two tracks end at the same place and time; one new track follows
    s1 = seq(a, 1, 0, 40, lambda f: 400)
    s2 = seq(a, 2, 0, 40, lambda f: 404)
    s3 = seq(a, 3, 44, 70, lambda f: 402)
    feed(a, merge(s1, s2) + s3)
    ev, _ = classify(a)
    assert ev[3]["classification"] == AMBIGUOUS, ev[3]
    assert ev[3]["score_margin"] < 0.10


def test_one_strong_one_weak_candidate_is_not_ambiguous():
    a = analyzer()
    s1 = seq(a, 1, 0, 40, lambda f: 400)
    s2 = seq(a, 2, 0, 40, lambda f: 1150)
    s3 = seq(a, 3, 44, 70, lambda f: 400)
    feed(a, merge(s1, s2) + s3)
    ev, _ = classify(a)
    assert ev[3]["classification"] == TRACK_FRAGMENTATION, ev[3]
    assert ev[3]["old_track_id"] == 1
    assert ev[3]["score_margin"] >= 0.10


# ------------------------------------------------------------------ 11-12 court
def test_stale_court_is_not_used_when_court_invalid_at_either_end():
    a = analyzer()
    # court marked INVALID at the end of track 1, so the court component must be absent
    s1 = [(f, [FakeTrack(1, box(400, 400), court=(3.0, 6.0))], False, 0, False, False)
          for f in range(0, 41)]
    s2 = seq(a, 2, 44, 70, lambda f: 400, court_fn=lambda f: (3.0, 6.0))
    feed(a, s1 + s2)
    _, res = classify(a)
    pair = [p for p in res["candidate_pairs"] if p["new_track"] == 2][0]
    assert "court_score" not in pair, "court must not contribute when it was invalid"
    assert pair["evidence"]["court_valid"] is False


def test_valid_court_contributes_a_component():
    a = analyzer()
    s1 = seq(a, 1, 0, 40, lambda f: 400, court_fn=lambda f: (3.0, 6.0))
    s2 = seq(a, 2, 44, 70, lambda f: 400, court_fn=lambda f: (3.1, 6.1))
    feed(a, s1 + s2)
    _, res = classify(a)
    pair = [p for p in res["candidate_pairs"] if p["new_track"] == 2][0]
    assert "court_score" in pair and pair["court_score"] > 0.8


# ------------------------------------------------------- 13 no candidate at all
def test_no_candidate_continuation_is_not_forced():
    a = analyzer()
    s1 = seq(a, 1, 0, 200, lambda f: 400)
    s2 = seq(a, 2, 0, 200, lambda f: 800)
    feed(a, merge(s1, s2))
    _, res = classify(a)
    assert res["candidate_pairs"] == [], "no track ended, so nothing may be paired"
    assert all(e["classification"] != TRACK_FRAGMENTATION for e in res["events"])


# ------------------------------------------------- 14-15 THE DEFINITION ITSELF
def test_true_id_switch_requires_a_live_track_to_teleport():
    """
    A switch is a LIVE id jumping onto another player's position. Track 2 tracks its own
    player, track 1 dies, and track 2 then teleports onto track 1's last position.
    """
    a = analyzer()
    frames = []
    for f in range(0, 30):                       # both alive, far apart
        frames.append((f, [FakeTrack(1, box(300, 400)),
                           FakeTrack(2, box(1000, 400))], True, 0, False, False))
    for f in range(30, 40):                      # track 2 teleports onto track 1's spot
        frames.append((f, [FakeTrack(2, box(302, 400))], True, 0, False, False))
    feed(a, frames)
    res = a.analyse()
    switches = [e for e in res["events"]
                if e["classification"] == TRUE_ID_SWITCH]
    assert switches, f"expected a TRUE_ID_SWITCH, got {[e['classification'] for e in res['events']]}"
    assert switches[0]["new_track_id"] == 2
    assert switches[0]["old_track_id"] == 1


def test_fragmentation_is_never_counted_as_an_id_switch():
    """The pattern from the Video 2 audit: one track ends, a NEW id starts. No teleport."""
    a = analyzer()
    s1 = seq(a, 1, 0, 40, lambda f: 400, court_fn=lambda f: (3.0, 6.0))
    s2 = seq(a, 2, 45, 80, lambda f: 400, court_fn=lambda f: (3.0, 6.0))
    feed(a, s1 + s2)
    res = a.analyse()
    kinds = [e["classification"] for e in res["events"]]
    assert TRUE_ID_SWITCH not in kinds, \
        f"fragmentation must never be reported as an identity switch: {kinds}"
    assert TRACK_FRAGMENTATION in kinds
    m = summarise_events(res, FPS, 81)
    assert m["true_id_switches"] == 0
    assert m["fragmentation_events"] == 1


def test_track_count_change_alone_is_not_evidence_of_a_switch():
    """Two players become three. More tracks, no switch."""
    a = analyzer()
    s1 = seq(a, 1, 0, 80, lambda f: 300)
    s2 = seq(a, 2, 0, 80, lambda f: 700)
    s3 = seq(a, 3, 40, 80, lambda f: 1100)
    feed(a, merge(s1, s2, s3))
    res = a.analyse()
    assert summarise_events(res, FPS, 81)["true_id_switches"] == 0


def test_analysis_never_rewrites_track_ids():
    a = analyzer()
    s1 = seq(a, 1, 0, 40, lambda f: 400)
    s2 = seq(a, 2, 45, 80, lambda f: 400)
    feed(a, s1 + s2)
    res = a.analyse()
    ids = {r["track_id"] for r in res["lifecycle_records"]}
    assert ids == {1, 2}, "the analyser must observe, never merge or relabel"


if __name__ == "__main__":
    import _runner
    _runner.main(dict(globals()), "test_identity_continuity")
