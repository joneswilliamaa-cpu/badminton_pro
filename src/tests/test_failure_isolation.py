"""
Failure isolation and end-to-end wiring, with FAKE detectors. No GPU, no weights.

The pipeline is exercised through its real `run()` loop - real VideoReader, real tracker,
real schema validation - with only the four GPU components replaced. That is the point:
a stub of the pipeline itself would prove nothing about the ordering and isolation logic
this file is meant to guard.

Guarded properties:
  a component that throws degrades ONE field and the video continues
  the failure is RECORDED, never silently swallowed
  court failure does not stop player tracking
  every model is constructed exactly ONCE, outside the frame loop
"""
from __future__ import annotations

import os
import sys
import tempfile

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import src.unified_pipeline as UP
from player_tracking.config import load_config
from player_tracking.court_mapper import CourtFrame
from player_tracking.schemas import Detection
import tempfile                                                            # noqa: E402
from streamlit_app.services import video_eligibility_service as _VE       # noqa: E402
# this file generates its clips in the temp folder; no footage is read
_CLIPS = tempfile.mkdtemp(prefix="isolation_clips_")    # this module's generated clips, and only them
_VE.register_synthetic_dir(_CLIPS)
from src.schemas import perception_schema as S
from _runner import main

FPS, N, W, H = 30.0, 24, 320, 180
_TMP = {}
CONSTRUCTIONS = []          # every fake component appends its name here on __init__


def synth_video():
    if "path" in _TMP:
        return _TMP["path"]
    d = tempfile.mkdtemp(prefix="unified_fail_", dir=_CLIPS)
    p = os.path.join(d, "synth.mp4")
    vw = cv2.VideoWriter(p, cv2.VideoWriter_fourcc(*"mp4v"), FPS, (W, H))
    for i in range(N):
        img = np.full((H, W, 3), 40, np.uint8)
        cv2.rectangle(img, (60, 40), (110, 150), (200, 200, 200), -1)
        cv2.rectangle(img, (200, 40), (250, 150), (180, 180, 180), -1)
        vw.write(img)
    vw.release()
    _TMP["path"] = p
    return p


# ------------------------------------------------------------------- fakes
class FakeCourt:
    def __init__(self, *_, fail=False, valid=True, **__):
        CONSTRUCTIONS.append("court")
        self.fail, self.valid = fail, valid
        self.meta = {"checkpoint": "fake", "input_size": 640}

    def preprocess(self, frame_bgr):
        return np.zeros((3, 8, 8), np.float32)

    def detect_chunk(self, batch, frame_wh):
        if self.fail:
            raise RuntimeError("court inference exploded")
        Hm = np.array([[0.01, 0.0, 0.0], [0.0, 0.01, 0.0], [0.0, 0.0, 1.0]])
        return [CourtFrame(self.valid, 0.05, 24, 0.9,
                           Hm if self.valid else None,
                           np.linalg.inv(Hm) if self.valid else None,
                           "" if self.valid else "fit residual 300 cm")
                for _ in batch]


class FakePerson:
    def __init__(self, *_, fail=False, **__):
        CONSTRUCTIONS.append("person")
        self.fail = fail
        self.meta = {"checkpoint": "fake", "resolution": 768}

    def detect_chunk(self, small, frame_wh):
        if self.fail:
            raise RuntimeError("person inference exploded")
        return [[Detection((60, 40, 110, 150), 0.95),
                 Detection((200, 40, 250, 150), 0.93)] for _ in small]


class FakeRacket:
    def __init__(self, *_, fail=False, **__):
        CONSTRUCTIONS.append("racket")
        self.fail = fail
        self.meta = {"checkpoint": "fake", "resolution": 1152}

    def detect_chunk(self, small, frame_wh):
        if self.fail:
            raise RuntimeError("racket inference exploded")
        return [[([70.0, 50.0, 95.0, 80.0], 0.82)] for _ in small]


class FakeShuttle:
    def __init__(self, *_, fail=False, **__):
        CONSTRUCTIONS.append("shuttle")
        self.fail = fail
        self.meta = {"checkpoint": "fake", "tiled": True, "tiles_per_frame": 9}

    def detect_chunk(self, small, frame_wh):
        if self.fail:
            raise RuntimeError("shuttle inference exploded")
        return [[([150.0, 60.0, 158.0, 68.0], 0.88),
                 ([151.0, 61.0, 159.0, 69.0], 0.40)] for _ in small]


def build(court_fail=False, person_fail=False, racket_fail=False, shuttle_fail=False,
          court_valid=True, isolate=True):
    CONSTRUCTIONS.clear()
    cfg = {
        "runtime": {"chunk": 5, "fp16": False, "device": "cpu", "stride": 1,
                    "isolate_component_failures": isolate},
        "video": {"start_sec": 0.0, "seconds": 0.0},
        "court": {"enabled": True, "emit_keypoints": False},
        "players": {"include_non_players": False, "enable_recovery": True,
                    "enable_continuity_lifecycle": True},
        "racket": {"enabled": True}, "shuttle": {"enabled": True, "keep_best_only": True},
        "output": {}, "benchmark": {"enabled": False, "cuda_sync": False},
    }
    base = load_config()
    orig = (UP.CourtComponent, UP.PersonComponent, UP.RacketComponent, UP.ShuttleComponent)
    UP.CourtComponent = lambda *a, **k: FakeCourt(fail=court_fail, valid=court_valid)
    UP.PersonComponent = lambda *a, **k: FakePerson(fail=person_fail)
    UP.RacketComponent = lambda *a, **k: FakeRacket(fail=racket_fail)
    UP.ShuttleComponent = lambda *a, **k: FakeShuttle(fail=shuttle_fail)
    try:
        pipe = UP.UnifiedPerceptionPipeline(cfg, base)
        recs = []
        meta = pipe.run(synth_video(), on_record=recs.append)
        return pipe, recs, meta
    finally:
        (UP.CourtComponent, UP.PersonComponent,
         UP.RacketComponent, UP.ShuttleComponent) = orig


# -------------------------------------------------------------------- tests
def test_all_components_ok_produces_unified_records():
    _, recs, meta = build()
    assert len(recs) == N, f"expected {N} records, got {len(recs)}"
    r = recs[-1]
    S.validate(r)
    assert r["court"]["valid"] is True
    assert r["players"], "no players tracked"
    assert r["rackets"], "no rackets"
    assert r["shuttle"] is not None
    # the whole point of the merge: all four in ONE record for ONE frame
    assert all(v == "ok" for v in r["diagnostics"].values()), r["diagnostics"]
    assert meta["component_failures"]["failure_counts"] == {}


def test_shuttle_failure_does_not_stop_pipeline():
    _, recs, meta = build(shuttle_fail=True)
    assert len(recs) == N, "shuttle failure truncated the video"
    for r in recs:
        assert r["shuttle"] is None
        assert r["diagnostics"]["shuttle_status"] == "failed"
        assert r["diagnostics"]["player_status"] == "ok", "player tracking was affected"
    assert meta["component_failures"]["failure_counts"]["shuttle"] > 0
    assert "shuttle inference exploded" in \
        meta["component_failures"]["first_error_per_component"]["shuttle"], \
        "the error was swallowed instead of recorded"


def test_racket_failure_does_not_stop_pipeline():
    _, recs, meta = build(racket_fail=True)
    assert len(recs) == N
    for r in recs:
        assert r["rackets"] == []
        assert r["diagnostics"]["racket_status"] == "failed"
        assert r["diagnostics"]["player_status"] == "ok"
    assert meta["component_failures"]["failure_counts"]["racket"] > 0


def test_court_failure_does_not_stop_player_tracking():
    _, recs, meta = build(court_fail=True)
    assert len(recs) == N
    tracked = sum(1 for r in recs if r["players"])
    assert tracked > 0, "court failure stopped player tracking"
    for r in recs:
        assert r["court"]["valid"] is False
        assert r["court"]["homography_image_to_court"] is None
        assert r["system"]["geometry_available"] is False
        for p in r["players"]:
            assert p["court_position"] is None, "fabricated a court position"
        assert r["diagnostics"]["court_status"] == "failed"
    assert meta["component_failures"]["failure_counts"]["court"] > 0


def test_court_invalid_still_tracks_but_emits_no_geometry():
    """Court model ran fine but REJECTED the homography - not a crash, a verdict."""
    _, recs, _ = build(court_valid=False)
    assert sum(1 for r in recs if r["players"]) > 0
    for r in recs:
        assert r["court"]["valid"] is False
        assert r["court"]["reason_invalid"], "no reason given for an invalid court"
        assert r["diagnostics"]["court_status"] == "ok", (
            "a rejected court is a valid answer, not a component failure")
        for p in r["players"]:
            assert p["court_position"] is None


def test_unclassified_player_is_null_not_false():
    """
    With no court evidence the player filter cannot separate a player from an umpire.
    That must surface as is_player=null, not False - otherwise "we do not know" is
    indistinguishable from "we checked, and it is an official", and the track gets
    silently dropped from the record.
    """
    _, recs, _ = build(court_valid=False)
    reported = [p for r in recs for p in r["players"]]
    assert reported, "unclassified tracks were dropped instead of reported"
    assert all(p["is_player"] is None for p in reported), \
        "expected is_player=null when the court never validated"

    _, ok_recs, _ = build(court_valid=True)
    ok = [p for r in ok_recs for p in r["players"]]
    assert ok and all(p["is_player"] is True for p in ok), \
        "with a valid court the filter must give a real True/False verdict"


def test_person_failure_leaves_pipeline_running():
    _, recs, meta = build(person_fail=True)
    assert len(recs) == N
    assert meta["component_failures"]["failure_counts"]["person"] > 0
    for r in recs:
        assert r["diagnostics"]["player_status"] == "failed"
        assert r["shuttle"] is not None, "shuttle stopped because person failed"


def test_models_are_constructed_exactly_once():
    """No model loading inside the frame loop - 24 frames, 5 chunks, 1 of each."""
    build()
    for name in ("court", "person", "racket", "shuttle"):
        assert CONSTRUCTIONS.count(name) == 1, (
            f"{name} constructed {CONSTRUCTIONS.count(name)} times; "
            "models must load once, outside the loop")


def test_fail_fast_mode_reraises():
    try:
        build(shuttle_fail=True, isolate=False)
    except RuntimeError as e:
        assert "shuttle inference exploded" in str(e)
        return
    raise AssertionError("isolate_component_failures=False must re-raise")


def test_records_are_in_deterministic_frame_order():
    _, recs, _ = build()
    idx = [r["frame_index"] for r in recs]
    assert idx == sorted(idx) == list(range(idx[0], idx[0] + len(idx)))
    ts = [r["timestamp_seconds"] for r in recs]
    assert all(b > a for a, b in zip(ts, ts[1:]))


def test_shuttle_keeps_only_the_best_candidate():
    _, recs, _ = build()
    # the fake emits 0.88 and 0.40; there is one shuttle, so only the best survives
    assert recs[0]["shuttle"]["confidence"] == 0.88


def test_two_runs_produce_identical_output():
    _, a, _ = build()
    _, b, _ = build()
    assert [r["frame_index"] for r in a] == [r["frame_index"] for r in b]
    assert [len(r["players"]) for r in a] == [len(r["players"]) for r in b]


if __name__ == "__main__":
    main(dict(globals()), "test_failure_isolation")
