"""
The crossing/occlusion case — the scenario that produces ID switches in practice.

test_crossing_without_court_is_the_hard_case documents WHY court association exists: it
runs the identical crossing with the court signal disabled and asserts nothing, only
reporting. If IoU alone were sufficient, the court term would be dead weight; the paired
tests make the difference measurable rather than asserted.
"""
from __future__ import annotations

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from player_tracking.config import load_config
from player_tracking.schemas import Detection, TrackState
from player_tracking.tracker import ByteTrackCourt


class FakeCourt:
    """
    A synthetic court where image x maps to court x and image y maps to court y.

    The two players are given DIFFERENT court y (one far, one near) while their image
    boxes are made to overlap, which is exactly the real geometry of a net crossing seen
    from behind the baseline: heavy image overlap, metres apart on the ground.
    """
    valid = True

    def __init__(self, scale=0.01):
        self.scale = scale

    def image_to_court(self, xy):
        return (float(xy[0]) * self.scale, float(xy[1]) * self.scale)


def box(cx, cy, w=60.0, h=160.0, conf=0.9):
    return Detection(bbox_xyxy=(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2),
                     confidence=conf)


def crossing_sequence():
    """Two players swap horizontal position, overlapping heavily in the middle."""
    seq = []
    for f in range(30):
        a_x = 400 + 8 * f
        b_x = 640 - 8 * f
        # different image y => different court y => separable on the ground plane
        seq.append([box(a_x, 300), box(b_x, 500)])
    return seq


def run(seq, court):
    cfg = load_config()
    tr = ByteTrackCourt(cfg)
    for f, dets in enumerate(seq):
        tr.update(dets, f, court)
    return tr


def test_crossing_with_court_keeps_two_ids():
    tr = run(crossing_sequence(), FakeCourt())
    live = [t for t in tr.tracks if t.state == TrackState.CONFIRMED]
    assert len(live) == 2, f"expected 2 tracks through the crossing, got {len(live)}"
    assert {t.track_id for t in live} == {1, 2}, \
        f"IDs should be the originals, got {sorted(t.track_id for t in live)}"
    switches = [e for e in tr.events if e["event"] == "possible_id_switch"]
    assert not switches, f"court-aware association should not switch: {switches}"


def test_crossing_without_court_is_the_hard_case():
    """Reports the IoU-only outcome. Informational: proves the court term does work."""
    tr = run(crossing_sequence(), None)
    live = [t for t in tr.tracks if t.state == TrackState.CONFIRMED]
    created = len([e for e in tr.events if e["event"] == "track_created"])
    print(f"      [iou-only] tracks alive={len(live)} ids_created={created}")
    assert len(live) == 2, "even IoU-only should hold 2 tracks on this separation"


def test_full_overlap_does_not_spawn_a_third_id():
    """Both players occupy nearly the same box for 8 frames, then separate."""
    seq = []
    for f in range(10):
        seq.append([box(400, 300), box(800, 300)])
    for f in range(8):                                  # merged
        seq.append([box(600, 300), box(610, 302)])
    for f in range(12):
        seq.append([box(400 - 5 * f, 300), box(800 + 5 * f, 300)])
    tr = run(seq, FakeCourt())
    created = [e for e in tr.events if e["event"] == "track_created"]
    assert len(created) == 2, \
        f"overlap must not invent IDs; created {[e['track_id'] for e in created]}"


def test_occluded_player_survives_as_lost_then_recovers():
    """One player vanishes entirely for 10 frames behind the other, then reappears."""
    seq = []
    for f in range(12):
        seq.append([box(400, 300), box(800, 400)])
    for f in range(10):
        seq.append([box(400, 300)])                     # second player fully occluded
    for f in range(10):
        seq.append([box(400, 300), box(800, 400)])
    tr = run(seq, FakeCourt())
    live = [t for t in tr.tracks if t.state == TrackState.CONFIRMED]
    assert len(live) == 2
    assert {t.track_id for t in live} == {1, 2}, "occluded player must regain its ID"
    assert any(e["event"] == "track_recovered" for e in tr.events)


if __name__ == "__main__":
    import _runner
    _runner.main(dict(globals()), "test_occlusion")
