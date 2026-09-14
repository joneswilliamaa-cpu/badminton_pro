"""
Unified perception schema. No GPU, no video, no model weights.

The tests that carry the most weight are the two encoding rules that a downstream
consumer cannot recover from if they are broken:
  test_court_position_rejected_when_court_invalid   - no fabricated geometry
  test_global_player_id_must_be_null                - a track id is not a person
"""
from __future__ import annotations

import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.schemas import perception_schema as S
from _runner import main

H_OK = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
DIAG = {"court_status": "ok", "player_status": "ok",
        "racket_status": "ok", "shuttle_status": "ok"}


def rec(court=None, players=None, rackets=None, shuttle=None, diag=None, **kw):
    return S.make_frame_record(
        video_id=kw.get("video_id", "vid"),
        frame_index=kw.get("frame_index", 1250),
        timestamp_seconds=kw.get("timestamp_seconds", 41.6667),
        court=court if court is not None else S.make_court(True, 0.95, homography=H_OK),
        players=players if players is not None else [],
        rackets=rackets if rackets is not None else [],
        shuttle=shuttle, diagnostics=diag or dict(DIAG))


def player(**kw):
    d = dict(local_track_id=7, bbox=(100, 200, 180, 450), confidence=0.91,
             provenance=S.DETECTED, confirmed=True)
    d.update(kw)
    return S.make_player(**d)


def expect_error(fn, contains):
    try:
        fn()
    except S.SchemaError as e:
        assert contains in str(e), f"wrong error: {e}"
        return
    raise AssertionError(f"expected SchemaError containing {contains!r}")


# ------------------------------------------------------------------ happy path
def test_valid_record_passes_and_serialises():
    r = rec(players=[player(court_position=(2.4, 5.8))],
            rackets=[S.make_object((120, 180, 170, 250), 0.82)],
            shuttle=S.make_object((400, 300, 408, 308), 0.88))
    S.validate(r)
    S.assert_no_nan(r)
    blob = json.loads(json.dumps(r))
    assert blob["schema_version"] == "1.0"
    assert blob["players"][0]["court_position"] == {"x": 2.4, "y": 5.8}
    assert blob["system"]["geometry_available"] is True


def test_schema_version_pinned():
    r = rec()
    r["schema_version"] = "0.9"
    expect_error(lambda: S.validate(r), "schema_version")


# ---------------------------------------------------- the two load-bearing rules
def test_court_position_rejected_when_court_invalid():
    """No court coordinate may exist without a court validated THIS frame."""
    bad = rec(court=S.make_court(False, reason_invalid="fit residual 210 cm"),
              players=[player(court_position=(2.4, 5.8))])
    expect_error(lambda: S.validate(bad), "court_position while court.valid is false")

    ok = rec(court=S.make_court(False, reason_invalid="fit residual 210 cm"),
             players=[player(court_position=None)])
    S.validate(ok)
    assert ok["system"]["geometry_available"] is False


def test_global_player_id_must_be_null():
    r = rec(players=[player()])
    assert r["players"][0]["global_player_id"] is None
    r["players"][0]["global_player_id"] = 3
    expect_error(lambda: S.validate(r), "global_player_id must be null")


# ------------------------------------------------------------------- court rules
def test_valid_court_must_publish_a_homography():
    r = rec(court=S.make_court(True, 0.9, homography=None))
    expect_error(lambda: S.validate(r), "no homography")


def test_invalid_court_must_not_publish_a_homography():
    r = rec(court=S.make_court(False, 0.2, homography=H_OK,
                               reason_invalid="residual"))
    expect_error(lambda: S.validate(r), "false but a homography is published")


def test_non_finite_homography_rejected():
    bad = [[1.0, 0.0, 0.0], [0.0, float("nan"), 0.0], [0.0, 0.0, 1.0]]
    r = rec(court=S.make_court(True, 0.9, homography=bad))
    expect_error(lambda: S.validate(r), "non-finite")


# ------------------------------------------------------------------- NaN / null
def test_nan_becomes_null_not_nan():
    c = S.make_court(True, float("nan"), homography=H_OK)
    assert c["confidence"] is None, "NaN confidence must become null"
    p = player(confidence=float("inf"))
    assert p["confidence"] is None
    r = rec(court=c, players=[p])
    S.assert_no_nan(r)
    assert "NaN" not in json.dumps(r)


def test_assert_no_nan_catches_injected_nan():
    r = rec()
    r["players"] = [{"x": float("nan")}]
    try:
        S.assert_no_nan(r)
        raise SystemExit("assert_no_nan missed a NaN")
    except S.SchemaError:
        pass


# ------------------------------------------------------------------ player rules
def test_predicted_player_carries_no_detector_confidence():
    """A Kalman prediction is not detector evidence and must not look like one."""
    r = rec(players=[player(provenance=S.PREDICTED, confidence=0.77)])
    expect_error(lambda: S.validate(r), "Kalman prediction but carries")
    ok = rec(players=[player(provenance=S.PREDICTED, confidence=None)])
    S.validate(ok)


def test_provenance_vocabulary_and_mapping():
    assert set(S.PROVENANCE) == {"detected", "recovered", "predicted"}
    assert S.TRACKER_PROVENANCE["high_confidence"] == "detected"
    assert S.TRACKER_PROVENANCE["recovered_low_confidence"] == "recovered"
    assert S.TRACKER_PROVENANCE["predicted"] == "predicted"
    r = rec(players=[player(provenance="guessed")])
    expect_error(lambda: S.validate(r), "unknown provenance")


def test_duplicate_track_ids_rejected():
    r = rec(players=[player(local_track_id=4), player(local_track_id=4)])
    expect_error(lambda: S.validate(r), "duplicate local_track_id")


def test_degenerate_bbox_rejected():
    r = rec(players=[player(bbox=(100, 200, 100, 450))])
    expect_error(lambda: S.validate(r), "degenerate")


def test_negative_frame_index_rejected():
    r = rec(frame_index=-1)
    expect_error(lambda: S.validate(r), "non-negative")


def test_diagnostics_required():
    r = rec(diag={"court_status": "ok"})
    expect_error(lambda: S.validate(r), "diagnostics missing")


def test_shuttle_null_is_valid():
    r = rec(shuttle=None)
    S.validate(r)
    assert r["shuttle"] is None


if __name__ == "__main__":
    main(dict(globals()), "test_perception_schema")
