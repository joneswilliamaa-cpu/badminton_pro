"""
Rally boundary metrics and the ground-truth corpus (Phases 13, 14, 15).

THE TESTS THAT MATTER MOST
    - a DERIVED boundary may not be scored as ground truth
    - the matching tolerance and the IoU threshold have no defaults
    - `winner` never carries an inferred value
"""
from __future__ import annotations

import os
import sys

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.rally import (BOUNDARY_DERIVED, BOUNDARY_GROUND_TRUTH, BOUNDARY_PREDICTED,
                       BOUNDARY_SOURCES)
from src.rally import evaluate as EV
from src.rally import rally_corpus_loader as RC
from src.rally import segmenter as SEG


def iv(a, b, rid="r", src=BOUNDARY_GROUND_TRUTH):
    return {"rally_id": rid, "start_frame": a, "end_frame": b, "boundary_source": src}


# ============================================================ provenance vocabulary
def test_three_boundary_sources_exist_and_are_distinct():
    assert BOUNDARY_SOURCES == (BOUNDARY_GROUND_TRUTH, BOUNDARY_PREDICTED,
                                BOUNDARY_DERIVED)
    assert len(set(BOUNDARY_SOURCES)) == 3


def test_a_segmenter_record_is_always_predicted():
    rec = {"rally_id": "x", "video_id": "v", "start_frame": 1, "end_frame": 2,
           "start_timestamp_ms": 0.0, "end_timestamp_ms": 33.0, "duration_ms": 33.0,
           "stroke_count": 0, "contacts": [], "players": []}
    out = SEG.to_phase13(rec)
    assert out["boundary_source"] == BOUNDARY_PREDICTED


def test_phase13_record_has_every_required_field():
    rec = {"rally_id": "x", "video_id": "v", "start_frame": 1, "end_frame": 2,
           "start_timestamp_ms": 0.0, "end_timestamp_ms": 33.0, "duration_ms": 33.0,
           "stroke_count": 0, "contacts": [], "players": []}
    out = SEG.to_phase13(rec)
    for k in ("rally_id", "video_id", "start_frame", "end_frame", "start_timestamp_ms",
              "end_timestamp_ms", "duration_ms", "stroke_count", "contacts", "players",
              "winner", "ending_shot", "boundary_source"):
        assert k in out, k


# ============================================================ winner (Phase 15)
def test_winner_is_null_without_an_explicit_source_label():
    rec = {"rally_id": "x", "video_id": "v", "start_frame": 1, "end_frame": 2,
           "start_timestamp_ms": 0.0, "end_timestamp_ms": 1.0, "duration_ms": 1.0,
           "stroke_count": 3, "contacts": [{"player_id": "A"}, {"player_id": "B"}],
           "players": ["A", "B"]}
    out = SEG.to_phase13(rec, outcome=None)
    assert out["winner"] is None
    assert out["winner_ground_truth"] is None
    assert out["winner_predicted"] is None


def test_winner_predicted_is_always_null():
    """Nothing in this package infers a winner, and no outcome payload can set that field."""
    rec = {"rally_id": "x", "video_id": "v", "start_frame": 1, "end_frame": 2,
           "start_timestamp_ms": 0.0, "end_timestamp_ms": 1.0, "duration_ms": 1.0,
           "stroke_count": 0, "contacts": [], "players": []}
    out = SEG.to_phase13(rec, outcome={"winner_ground_truth": "A",
                                       "winner_predicted": "SHOULD_BE_IGNORED",
                                       "winner_derived": "B"})
    assert out["winner_predicted"] is None
    assert out["winner_ground_truth"] == "A"
    assert out["winner_derived"] == "B"


def test_the_short_winner_field_mirrors_ground_truth_only():
    """A consumer reading `winner` must not pick up a derived value."""
    rec = {"rally_id": "x", "video_id": "v", "start_frame": 1, "end_frame": 2,
           "start_timestamp_ms": 0.0, "end_timestamp_ms": 1.0, "duration_ms": 1.0,
           "stroke_count": 0, "contacts": [], "players": []}
    out = SEG.to_phase13(rec, outcome={"winner_ground_truth": None,
                                       "winner_derived": "DERIVED_ONLY"})
    assert out["winner"] is None
    assert out["winner_derived"] == "DERIVED_ONLY"


# ============================================================ refusals
def test_derived_truth_is_refused_for_boundary_evaluation():
    truth = [iv(0, 100, "a", BOUNDARY_DERIVED)]
    pred = [iv(0, 100, "p", BOUNDARY_PREDICTED)]
    with pytest.raises(EV.RallyEvaluationError) as exc:
        EV.evaluate_video(truth, pred, "v", 0.5, 15)
    assert "derived boundary is a computation" in str(exc.value)


def test_predicted_truth_is_also_refused():
    """Scoring predictions against predictions is the most circular failure available."""
    with pytest.raises(EV.RallyEvaluationError):
        EV.evaluate_video([iv(0, 100, "a", BOUNDARY_PREDICTED)],
                          [iv(0, 100)], "v", 0.5, 15)


def test_iou_threshold_has_no_default():
    with pytest.raises(EV.RallyEvaluationError) as exc:
        EV.match_rallies([iv(0, 10)], [iv(0, 10)], None)
    assert "no default exists" in str(exc.value).lower()


def test_boundary_tolerance_has_no_default():
    with pytest.raises(EV.RallyEvaluationError) as exc:
        EV.boundary_time_metrics([], None, 1, 1)
    assert "no default exists" in str(exc.value).lower()


# ============================================================ matching
def test_a_perfect_prediction_scores_one():
    truth = [iv(0, 100, "a"), iv(200, 300, "b")]
    pred = [iv(0, 100, "p1", BOUNDARY_PREDICTED), iv(200, 300, "p2", BOUNDARY_PREDICTED)]
    m = EV.evaluate_video(truth, pred, "v", 0.5, 15)
    assert m["rally_f1"] == 1.0
    assert m["matched"] == 2
    assert m["temporal_iou_mean"] == 1.0
    assert m["start_frame_error"]["mean_abs_frames"] == 0.0


def test_matching_is_one_to_one():
    """Two predictions cannot both claim the same annotated rally."""
    truth = [iv(0, 100, "a")]
    pred = [iv(0, 100, "p1"), iv(1, 99, "p2")]
    m = EV.match_rallies(truth, pred, 0.5)
    assert m["matched"] == 1
    assert m["false_positive"] == 1


def test_matching_does_not_depend_on_list_order():
    truth = [iv(0, 100, "a"), iv(200, 300, "b")]
    pred = [iv(200, 300, "p2"), iv(0, 100, "p1")]
    a = EV.match_rallies(truth, pred, 0.5)
    b = EV.match_rallies(truth, list(reversed(pred)), 0.5)
    assert a["matched"] == b["matched"] == 2
    assert a["rally_f1"] == b["rally_f1"]


def test_a_low_iou_overlap_is_not_a_match():
    truth = [iv(0, 100, "a")]
    pred = [iv(90, 400, "p")]
    m = EV.match_rallies(truth, pred, 0.5)
    assert m["matched"] == 0
    assert m["false_negative"] == 1
    assert m["false_positive"] == 1


def test_over_and_under_segmentation_are_reported_separately():
    truth = [iv(0, 100, "a"), iv(200, 300, "b")]
    split = [iv(0, 40, "p1"), iv(50, 100, "p2")]          # one rally cut in two
    m = EV.match_rallies(truth, split, 0.5)
    assert m["over_segmented_truth"] == 1
    assert m["under_segmented_truth"] == 1                # rally b was missed entirely


def test_missing_frames_are_ignored_rather_than_guessed():
    truth = [{"rally_id": "a", "start_frame": None, "end_frame": None,
              "boundary_source": BOUNDARY_GROUND_TRUTH}]
    m = EV.match_rallies(truth, [iv(0, 10)], 0.5)
    assert m["truth_count"] == 0


def test_interval_iou_is_symmetric_and_bounded():
    assert EV.interval_iou((0, 10), (0, 10)) == 1.0
    assert EV.interval_iou((0, 10), (20, 30)) == 0.0
    assert abs(EV.interval_iou((0, 10), (5, 15))
               - EV.interval_iou((5, 15), (0, 10))) < 1e-12


# ============================================================ aggregation
def test_aggregate_reports_spread_and_warns_on_too_few_videos():
    per = [EV.evaluate_video([iv(0, 100, "a")], [iv(0, 100, "p")], "v1", 0.5, 15),
           EV.evaluate_video([iv(0, 100, "a")], [iv(20, 130, "p")], "v2", 0.5, 15)]
    agg = EV.aggregate(per)
    assert agg["videos"] == 2
    assert agg["unit_of_independence"] == "video"
    assert "precision_warning" in agg
    assert agg["rally_f1_per_video"]["n"] == 2
    assert "std" in agg["rally_f1_per_video"]


def test_aggregate_of_nothing_is_not_a_score():
    agg = EV.aggregate([])
    assert agg["videos"] == 0
    assert "pooled_rally_f1" not in agg


# ============================================================ the corpus
def test_corpus_has_the_measured_rally_inventory():
    s = RC.corpus_summary()
    assert s["total_rallies"] == 6209
    assert s["datasets"]["BFMD"]["rallies"] == 1058
    assert s["datasets"]["ShuttleSet22"]["rallies"] == 4944
    assert s["datasets"]["S2"]["rallies"] == 207


def test_shuttleset22_boundaries_are_derived_and_unusable_for_evaluation():
    s = RC.corpus_summary()
    ss = s["datasets"]["ShuttleSet22"]
    assert ss["boundary_derived"] == 4944
    assert ss["boundary_ground_truth"] == 0
    assert ss["usable_for_boundary_evaluation"] is False


def test_bfmd_and_s2_boundaries_are_source_stated():
    s = RC.corpus_summary()
    assert s["datasets"]["BFMD"]["boundary_ground_truth"] == 1058
    assert s["datasets"]["S2"]["boundary_ground_truth"] == 207
    assert s["total_ground_truth"] == 1265


def test_bfmd_carries_millisecond_boundaries_and_the_others_do_not():
    s = RC.corpus_summary()
    assert s["datasets"]["BFMD"]["with_ms_boundaries"] == 1058
    assert s["datasets"]["S2"]["with_ms_boundaries"] == 0


# ============================================================ the id join bug
def test_bfmd_stroke_ids_normalise_into_the_rally_namespace():
    assert RC.normalise_rally_id("BFMD", "g1_r0") == "game1_r0"
    assert RC.normalise_rally_id("BFMD", "g3_r27") == "game3_r27"


def test_shuttleset22_ids_already_join():
    assert RC.normalise_rally_id("ShuttleSet22", "set1.csv::7") == "set1.csv::7"


def test_s2_has_no_id_rule_and_says_so_rather_than_guessing():
    """A guessed mapping would silently mis-bind every S2 stroke."""
    assert RC.normalise_rally_id("S2", "set1.csv::1") is None


def test_frame_containment_binds_every_bfmd_contact():
    """
    The measured replacement for the broken id join: 100% containment on a real video.
    """
    vid = "KAPAL-API-Indonesia-Open-2025-Anders-Antonsen-DEN-3-vs.-Chou-Tien-Chen-TPE-6-F"
    contacts = RC.load_contacts("BFMD", vid)
    intervals = RC.load_rally_intervals("BFMD", vid)
    b = RC.bind_contacts_to_rallies(contacts, intervals)
    assert b["join_method"] == "frame_containment"
    assert b["unbound_count"] == 0
    assert b["ambiguous_count"] == 0
    assert b["containment_rate"] == 1.0
    assert b["bound_contacts"] == len(contacts)


def test_the_id_rule_agrees_with_containment_on_bfmd():
    vid = "KAPAL-API-Indonesia-Open-2025-Anders-Antonsen-DEN-3-vs.-Chou-Tien-Chen-TPE-6-F"
    b = RC.bind_contacts_to_rallies(RC.load_contacts("BFMD", vid),
                                    RC.load_rally_intervals("BFMD", vid))
    x = b["id_rule_cross_check"]
    assert x["disagreements"] == 0
    assert x["agreements"] > 0


# ============================================================ splits
def test_splits_are_video_level_and_disjoint():
    splits = RC.load_splits()
    seen = {}
    for part, rows in splits.items():
        for ds, vid in rows:
            assert (ds, vid) not in seen or seen[(ds, vid)] == part
            seen[(ds, vid)] = part
    assert len(RC.videos_for("train", "BFMD")) == 8
    assert len(RC.videos_for("val", "BFMD")) == 2
    assert len(RC.videos_for("test", "BFMD")) == 1
    assert len(RC.videos_for("unseen_video_test", "BFMD")) == 1


if __name__ == "__main__":
    from _runner import main
    main(dict(globals()), "rally_boundaries")
