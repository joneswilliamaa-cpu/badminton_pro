"""
Tracker behaviour on synthetic detections — no GPU, no video, no detector.

These encode the requirements as executable checks rather than prose: stable IDs under
normal motion, recovery after a detector miss, and the ByteTrack asymmetry that a
low-confidence box may revive a track but may never create one.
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


def cfg():
    return load_config()


def box(cx, cy, w=60.0, h=160.0, conf=0.9):
    return Detection(bbox_xyxy=(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2),
                     confidence=conf)


def confirmed(tracker):
    return [t for t in tracker.tracks if t.state == TrackState.CONFIRMED]


def test_stable_ids_under_linear_motion():
    tr = ByteTrackCourt(cfg())
    ids = set()
    for f in range(40):
        tr.update([box(300 + 4 * f, 400), box(900 - 4 * f, 400)], f, None)
        for t in confirmed(tr):
            ids.add(t.track_id)
    assert len(confirmed(tr)) == 2
    assert ids == {1, 2}, f"expected exactly two IDs, saw {sorted(ids)}"


def test_recovers_same_id_after_detector_miss():
    tr = ByteTrackCourt(cfg())
    for f in range(10):
        tr.update([box(300 + 4 * f, 400)], f, None)
    tid = confirmed(tr)[0].track_id

    for f in range(10, 15):                    # detector misses 5 frames
        tr.update([], f, None)
    assert all(t.state == TrackState.LOST for t in tr.tracks)

    tr.update([box(300 + 4 * 15, 400)], 15, None)
    live = confirmed(tr)
    assert len(live) == 1
    assert live[0].track_id == tid, "track should recover its ORIGINAL id, not a new one"
    assert any(e["event"] == "track_recovered" for e in tr.events)


def test_low_confidence_never_creates_a_track():
    tr = ByteTrackCourt(cfg())
    for f in range(20):
        tr.update([box(500, 400, conf=0.25)], f, None)   # below new-track threshold
    assert len(tr.tracks) == 0, "a low-confidence box must not spawn a player track"


def test_low_confidence_can_revive_an_existing_track():
    c = cfg()
    tr = ByteTrackCourt(c)
    for f in range(10):
        tr.update([box(400, 400, conf=0.95)], f, None)
    tid = confirmed(tr)[0].track_id
    # the player is now partially occluded: same place, weak score
    for f in range(10, 20):
        tr.update([box(404, 400, conf=0.25)], f, None)
    live = [t for t in tr.tracks if t.state in (TrackState.CONFIRMED, TrackState.LOST)]
    assert len(live) == 1
    assert live[0].track_id == tid
    assert live[0].time_since_update == 0, "low-confidence box should update the track"


def test_track_removed_after_max_lost_frames():
    c = cfg()
    tr = ByteTrackCourt(c)
    for f in range(10):
        tr.update([box(400, 400)], f, None)
    n = c["tracker"]["max_lost_frames"]
    for f in range(10, 10 + n + 5):
        tr.update([], f, None)
    assert len(tr.tracks) == 0
    assert any(e["event"] == "track_removed" for e in tr.events)


def test_new_player_entering_gets_a_new_id():
    tr = ByteTrackCourt(cfg())
    for f in range(10):
        tr.update([box(300, 400)], f, None)
    for f in range(10, 25):
        tr.update([box(300, 400), box(900, 400)], f, None)
    live = confirmed(tr)
    assert len(live) == 2
    assert len({t.track_id for t in live}) == 2


def test_json_output_has_no_numpy_scalars():
    import json

    from player_tracking.schemas import to_jsonable
    payload = {"a": np.float32(1.5), "b": np.int64(3),
               "c": np.array([1.0, 2.0]), "d": (np.float64(4.0),),
               "e": np.float32("nan")}
    out = to_jsonable(payload)
    json.dumps(out)                      # must not raise
    assert isinstance(out["a"], float) and not isinstance(out["a"], np.floating)
    assert isinstance(out["b"], int)
    assert out["c"] == [1.0, 2.0]
    assert out["e"] is None, "non-finite must serialise as null, not NaN"


if __name__ == "__main__":
    import _runner
    _runner.main(dict(globals()), "test_tracking")
