"""
Ground-truth construction and evaluation. No GPU, no video, no model weights.

The load-bearing tests are the three that pin the failures which invalidated the
PREVIOUS validation round:

    test_tentative_tracks_are_excluded          tracks 10 and 17 were never confirmed
    test_review_packet_contains_no_classifier_result   the blind-annotation guarantee
    test_uncertain_excluded_from_precision_recall      UNCERTAIN is not a wrong answer

Everything else guards the mining rules those three depend on.
"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from make_continuity_review_packets import BANNED, assert_blind
from player_tracking.continuity_groundtruth import (
    DIFFERENT_PLAYER, EXCL_DIFFERENT_SHOT, EXCL_HARD_CUT_BETWEEN,
    EXCL_NOT_CONFIRMED_NEW, EXCL_NOT_CONFIRMED_OLD, Episode, SAME_PLAYER, UNCERTAIN,
    confirmed_track_ids, evaluate, mine_candidates, resolve_passes, sample_balanced,
    sweep_threshold, wilson)
from _runner import main


# ------------------------------------------------------------------ fixtures
def rec(tid, start, end, shot=0, bbox=(500, 300, 560, 460), court=(3.0, 5.0),
        valid=True):
    return {"track_id": tid, "start_frame": start, "end_frame": end,
            "duration_frames": end - start + 1,
            "start_bbox": list(bbox), "end_bbox": list(bbox),
            "first_velocity": [0.1, 0.1], "last_velocity": [0.1, 0.1],
            "first_court_position": list(court), "last_court_position": list(court),
            "court_valid_at_start": valid, "court_valid_at_end": valid,
            "first_detection_source": "high_confidence",
            "last_detection_source": "high_confidence",
            "max_prediction_gap": 0, "shot_id_at_start": shot, "shot_id_at_end": shot,
            "n_high_confidence": 10, "n_recovered": 0, "n_predicted": 0,
            "was_player": True, "tail_sources": [], "tail_court_valid": [],
            "ended_at_shot_boundary": False, "termination_reason": None}


def confirmed(*ids):
    return [{"event": "track_confirmed", "track_id": i, "frame_index": 0} for i in ids]


def analysis(records, boundaries=(), dissolves=()):
    return {"lifecycle_records": list(records),
            "shot_boundaries": list(boundaries), "dissolves": list(dissolves)}


def frames_for(records):
    out = []
    for i in range(0, 400):
        ps = [{"track_id": r["track_id"], "bbox_xyxy": r["end_bbox"],
               "detection_source": "high_confidence", "detector_confidence": 0.9,
               "status": "confirmed", "court_position_m": r["last_court_position"]}
              for r in records if r["start_frame"] <= i <= r["end_frame"]]
        out.append({"frame_index": i, "court": {"valid": True}, "players": ps})
    return out


class NoKalman:
    """Analyzer stand-in: no forward prediction, so mining is tested in isolation."""
    records: dict = {}

    def predict_forward(self, rec_, n):
        return None, 0


def mine(records, events, boundaries=(), dissolves=(), max_gap=60):
    return mine_candidates(analysis(records, boundaries, dissolves), events,
                           NoKalman(), frames_for(records), "vidX", "segA", max_gap)


# ------------------------------------------------------------------ 1 + 2
def test_tentative_tracks_are_excluded():
    """
    THE defect that produced two unusable rows last round.

    Track 9 ends, track 10 begins 5 frames later - a perfect-looking episode. But the
    tracker never emitted track_confirmed for 10, so 10 was a TENTATIVE track that died
    without ever holding an identity. It must not become ground truth.
    """
    recs = [rec(9, 0, 100), rec(10, 105, 200)]
    eps, excl = mine(recs, confirmed(9))          # 10 deliberately NOT confirmed
    assert eps == [], f"tentative track 10 leaked into ground truth: {eps}"
    reasons = {e["reason"] for e in excl}
    assert EXCL_NOT_CONFIRMED_NEW in reasons, reasons

    # ...and symmetrically when it is the OLD track that never confirmed
    eps2, excl2 = mine(recs, confirmed(10))
    assert eps2 == []
    assert EXCL_NOT_CONFIRMED_OLD in {e["reason"] for e in excl2}


def test_confirmed_tracks_are_included():
    recs = [rec(9, 0, 100), rec(10, 105, 200)]
    eps, _ = mine(recs, confirmed(9, 10))
    assert len(eps) == 1, eps
    e = eps[0]
    assert (e.old_track_id, e.new_track_id) == (9, 10)
    assert e.gap_frames == 5
    assert e.frame_range_valid()


def test_confirmed_track_ids_reads_the_tracker_event_log():
    ev = confirmed(3, 7) + [{"event": "track_created", "track_id": 99, "frame_index": 1},
                            {"event": "track_lost", "track_id": 3, "frame_index": 9}]
    assert confirmed_track_ids(ev) == {3, 7}


# ------------------------------------------------------------------ 3 + 4
def test_hard_cuts_are_excluded():
    recs = [rec(1, 0, 100), rec(2, 110, 200)]
    eps, excl = mine(recs, confirmed(1, 2), boundaries=(105,))
    assert eps == [], "an episode spanning a hard camera cut is not a continuation"
    assert EXCL_HARD_CUT_BETWEEN in {e["reason"] for e in excl}
    # the same pair with the cut moved outside the span survives
    eps2, _ = mine(recs, confirmed(1, 2), boundaries=(300,))
    assert len(eps2) == 1


def test_same_shot_candidate_validation():
    recs = [rec(1, 0, 100, shot=0), rec(2, 110, 200, shot=1)]
    eps, excl = mine(recs, confirmed(1, 2))
    assert eps == []
    assert EXCL_DIFFERENT_SHOT in {e["reason"] for e in excl}


def test_overlapping_tracks_are_not_episodes():
    """Two tracks alive at the same time cannot be one player resuming."""
    recs = [rec(1, 0, 150), rec(2, 100, 200)]
    eps, _ = mine(recs, confirmed(1, 2))
    assert eps == [], "tracks that coexist in time must not form an episode"


# ------------------------------------------------------------------ 5
def test_review_packet_contains_no_classifier_result():
    ep = Episode(episode_id="episode_001", video_id="v", segment_id="s", shot_id=0,
                 old_track_id=1, new_track_id=2, old_track_start=0, old_track_end=100,
                 new_track_start=108, new_track_end=200, gap_frames=8,
                 strata={"temporal_gap": "6-15"},
                 geometry={"prediction_distance_px": 12.5, "predicted_bbox": [1, 2, 3, 4]})
    p = assert_blind(ep.blind())
    blob = json.dumps(p).lower()
    for b in BANNED:
        assert b not in blob, f"blind packet leaked {b}"
    assert p["question"].startswith("Are the old track")
    # and the guard actually fires when something leaks
    try:
        assert_blind({**p, "fragmentation_score": 0.81})
        raise SystemExit("assert_blind failed to catch a leaked score")
    except AssertionError:
        pass


# ------------------------------------------------------------------ 6
def test_uncertain_excluded_from_precision_recall():
    labels = [
        _lab("e1", 1, 2, SAME_PLAYER), _lab("e2", 3, 4, DIFFERENT_PLAYER),
        _lab("e3", 5, 6, UNCERTAIN),   _lab("e4", 7, 8, UNCERTAIN),
    ]
    preds = {("v", "s", 1, 2): SAME_PLAYER, ("v", "s", 3, 4): DIFFERENT_PLAYER,
             ("v", "s", 5, 6): SAME_PLAYER, ("v", "s", 7, 8): DIFFERENT_PLAYER}
    m = evaluate(labels, preds)
    assert m["n_scored"] == 2, m["n_scored"]
    assert m["n_excluded_ground_truth_uncertain"] == 2
    assert m["accuracy"] == 1.0, "UNCERTAIN rows must not be counted as right OR wrong"


def test_classifier_ambiguous_excluded_and_reported():
    labels = [_lab("e1", 1, 2, SAME_PLAYER), _lab("e2", 3, 4, DIFFERENT_PLAYER)]
    preds = {("v", "s", 1, 2): "AMBIGUOUS", ("v", "s", 3, 4): DIFFERENT_PLAYER}
    m = evaluate(labels, preds)
    assert m["n_scored"] == 1
    assert m["n_excluded_classifier_ambiguous"] == 1
    assert m["ambiguous_rate"] == 0.5


# ------------------------------------------------------------------ 7 + 8
def test_same_player_ground_truth_evaluation():
    labels = [_lab(f"e{i}", i, i + 100, SAME_PLAYER) for i in range(4)]
    preds = {("v", "s", i, i + 100): (SAME_PLAYER if i < 3 else DIFFERENT_PLAYER)
             for i in range(4)}
    m = evaluate(labels, preds)["same_player"]
    assert (m["tp"], m["fp"], m["fn"]) == (3, 0, 1), m
    assert m["precision"] == 1.0 and m["recall"] == 0.75
    assert m["recall_ci95"][0] < 0.75 < m["recall_ci95"][1]


def test_different_player_evaluation():
    labels = ([_lab(f"d{i}", i, i + 100, DIFFERENT_PLAYER) for i in range(4)]
              + [_lab("s0", 50, 150, SAME_PLAYER)])
    preds = {("v", "s", i, i + 100): (DIFFERENT_PLAYER if i < 2 else SAME_PLAYER)
             for i in range(4)}
    preds[("v", "s", 50, 150)] = SAME_PLAYER
    m = evaluate(labels, preds)
    d = m["different_player"]
    assert (d["tp"], d["fp"], d["fn"]) == (2, 0, 2), d
    s = m["same_player"]
    assert (s["tp"], s["fp"], s["fn"]) == (1, 2, 0), s
    assert s["precision"] == round(1 / 3, 4)


# ------------------------------------------------------------------ 9
def test_duplicate_episodes_prevented():
    """The same (old, new) pair must appear once, however many times it is mined."""
    recs = [rec(1, 0, 100), rec(2, 105, 200)]
    eps, _ = mine(recs, confirmed(1, 2))
    keys = [e.key for e in eps]
    assert len(keys) == len(set(keys)) == 1

    # duplicated lifecycle rows must not produce duplicated episodes either
    eps2, _ = mine(recs + [rec(2, 105, 200)], confirmed(1, 2))
    keys2 = [e.key for e in eps2]
    assert len(keys2) == len(set(keys2)), keys2

    # and sampling never returns the same episode twice
    many = [Episode(episode_id=f"e{i}", video_id="v", segment_id="s", shot_id=0,
                    old_track_id=i, new_track_id=i + 1, old_track_start=0,
                    old_track_end=10 * i + 10, new_track_start=10 * i + 20,
                    new_track_end=10 * i + 90, gap_frames=10,
                    strata={"temporal_gap": "6-15" if i % 2 else "0-5",
                            "prediction_distance": "close",
                            "court_distance": "near", "motion_similarity": "high",
                            "scale_change": "small",
                            "player_proximity": "near" if i % 3 else "isolated"})
            for i in range(30)]
    picked, _ = sample_balanced(many, 12)
    pk = [e.key for e in picked]
    assert len(pk) == len(set(pk)) == 12, pk


# ------------------------------------------------------------------ 10
def test_episode_frame_ranges_valid():
    ok = Episode(episode_id="e", video_id="v", segment_id="s", shot_id=0,
                 old_track_id=1, new_track_id=2, old_track_start=10, old_track_end=100,
                 new_track_start=108, new_track_end=200, gap_frames=8)
    assert ok.frame_range_valid()

    bad_overlap = Episode(**{**ok.to_dict(), "new_track_start": 90, "gap_frames": -10})
    assert not bad_overlap.frame_range_valid()

    bad_gap = Episode(**{**ok.to_dict(), "gap_frames": 99})
    assert not bad_gap.frame_range_valid(), "gap must equal new_start - old_end"

    bad_order = Episode(**{**ok.to_dict(), "old_track_start": 200})
    assert not bad_order.frame_range_valid()

    # and mining refuses to emit an invalid range
    eps, _ = mine([rec(1, 0, 100), rec(2, 105, 200)], confirmed(1, 2))
    assert all(e.frame_range_valid() for e in eps)


# ------------------------------------------------- two-pass + calibration guards
def test_pass_disagreement_resolves_to_uncertain():
    assert resolve_passes(SAME_PLAYER, SAME_PLAYER) == (SAME_PLAYER, "CONFIRMED", True)
    final, status, agreed = resolve_passes(SAME_PLAYER, DIFFERENT_PLAYER)
    assert final == UNCERTAIN and agreed is False, (final, agreed)
    assert status == "CONFIRMED"


def test_threshold_sweep_reports_leave_one_out_not_in_sample():
    labels = ([_lab(f"s{i}", i, i + 100, SAME_PLAYER) for i in range(5)]
              + [_lab(f"d{i}", i + 200, i + 300, DIFFERENT_PLAYER) for i in range(5)])
    scores = {("v", "s", i, i + 100): {"fragmentation_score": 0.80 + 0.01 * i}
              for i in range(5)}
    scores.update({("v", "s", i + 200, i + 300): {"fragmentation_score": 0.20 + 0.01 * i}
                   for i in range(5)})
    sw = sweep_threshold(labels, scores)
    assert sw["n"] == 10 and sw["n_same"] == 5
    assert sw["best_in_sample_f1"] == 1.0
    assert sw["leave_one_out_accuracy"] == 1.0, "cleanly separable data must generalise"


def test_wilson_interval_widens_at_small_n():
    narrow = wilson(90, 100)
    wide = wilson(9, 10)
    assert (wide[1] - wide[0]) > (narrow[1] - narrow[0])
    assert 0.0 <= wide[0] <= wide[1] <= 1.0


def _lab(eid, old, new, label, status="CONFIRMED"):
    return {"episode_id": eid, "video_id": "v", "segment_id": "s",
            "old_track_id": old, "new_track_id": new, "final_label": label,
            "review_status": status, "passes_run": 1, "passes_agreed": None}


if __name__ == "__main__":
    main(dict(globals()), "test_continuity_ground_truth")
