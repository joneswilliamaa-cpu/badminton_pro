"""
End-to-end wiring on unseen material (Phase 16).

TWO KINDS OF TEST HERE
    1. Wiring tests that need NO video: synthetic perception records are pushed through the
       new stroke classifier and the new rally segmenter together, proving the two components
       compose and that neither corrupts the other's input.
    2. Artefact tests that check the real integration run when it exists, including the
       guarantee that the video used was genuinely held out.

The video-free tests run in under a second, so the composition guarantee is protected even
when the 1 GB match file and the GPU are unavailable.
"""
from __future__ import annotations

import io
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.rally import BOUNDARY_GROUND_TRUTH, BOUNDARY_PREDICTED
from src.rally import rally_corpus_loader as RC
from src.rally import segmenter as SEG
from src.rally import state_machine as SM
from src.stroke import stroke_inference as SI

from src.tests.test_stroke_inference import (OFFLINE, court, runtime_records,
                                            runtime_player)

INTEGRATION_DIR = os.path.join(HERE, "outputs", "integration")
UNSEEN = "YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-6-SF"
REPORT = os.path.join(INTEGRATION_DIR,
                      "".join(c if c.isalnum() or c in "-_." else "_"
                              for c in UNSEEN)[:70] + "_integration.json")

POLICY = {"shuttle_gap_seconds": 1.0, "contact_gap_seconds": 1.6,
          "end_confirm_seconds": 0.4, "minimum_duration_seconds": 0.5,
          "minimum_contacts": 1, "start_backdate_seconds": 0.5,
          "end_on_camera_cut": True}

def no_ckpt() -> bool:
    """Early return instead of a pytest mark, so `_runner.py` honours it too."""
    if not os.path.exists(OFFLINE):
        print("    SKIP: no trained stroke checkpoint")
        return True
    return False


def no_run() -> bool:
    """Same, for the integration artefact."""
    if not os.path.exists(REPORT):
        print("    SKIP: integration run absent; run "
              "scripts/run_stroke_rally_integration.py")
        return True
    return False


# ============================================================ the split guarantee
def test_the_unseen_video_is_not_in_train_or_val_or_test():
    splits = RC.load_splits()
    for part in ("train", "val", "test"):
        assert UNSEEN not in {v for _, v in splits[part]}, f"leaked into {part}"
    assert UNSEEN in {v for _, v in splits["unseen_video_test"]}


def test_the_unseen_video_has_annotated_rallies_to_score_against():
    ivs = RC.load_rally_intervals("BFMD", UNSEEN)
    assert len(ivs) == 112
    assert all(i.boundary_source == BOUNDARY_GROUND_TRUTH for i in ivs)
    assert all(i.frames for i in ivs)


# ============================================================ composition, no video
def test_stroke_then_rally_compose_on_synthetic_perception_records():
    if no_ckpt():
        return
    """
    The Phase 16 chain, minus the detectors: perception records -> stroke classifier ->
    rally segmenter, in one pass, with both components' real code.
    """
    clf = SI.StrokeClassifier.load(OFFLINE)
    c = court()
    lo, hi = 900, 1400
    records = runtime_records(lo, hi)
    contacts = [{"contact_frame": f, "side": "top" if i % 2 == 0 else "bottom",
                 "player_id": "A" if i % 2 == 0 else "B"}
                for i, f in enumerate(range(1000, 1200, 25))]

    strokes = clf.classify_perception_run("v", records, contacts, c)
    assert len(strokes) == len(contacts)

    labels = {s["contact_frame"]: {"stroke_label": s["stroke_label"],
                                   "confidence": s["confidence"]} for s in strokes}
    stream, meta = SEG.evidence_from_perception(records, contacts, 30.0, labels)
    assert meta["evidence_source"] == "live_perception"
    assert meta["contacts"] == len(contacts)

    out = SEG.segment(stream, "v", POLICY, 30.0)
    assert out["rally_count"] >= 1
    r = out["rallies"][0]
    assert r["boundary_source"] == BOUNDARY_PREDICTED
    assert r["stroke_count"] >= 1
    assert r["start_frame"] <= r["end_frame"]


def test_the_rally_record_carries_the_stroke_labels_it_was_given():
    if no_ckpt():
        return
    clf = SI.StrokeClassifier.load(OFFLINE)
    c = court()
    records = runtime_records(900, 1400)
    contacts = [{"contact_frame": f, "side": "top", "player_id": "A"}
                for f in range(1000, 1150, 25)]
    strokes = clf.classify_perception_run("v", records, contacts, c)
    labels = {s["contact_frame"]: {"stroke_label": s["stroke_label"],
                                   "confidence": s["confidence"]} for s in strokes}
    stream, _ = SEG.evidence_from_perception(records, contacts, 30.0, labels)
    out = SEG.segment(stream, "v", POLICY, 30.0)
    got = [cc["stroke_label"] for r in out["rallies"] for cc in r["contacts"]]
    assert got
    # every carried label is either a real source label or None (declined)
    for g in got:
        assert g is None or g in clf.taxonomy.labels


def test_evidence_from_perception_reads_camera_cuts_which_the_corpus_cannot_supply():
    recs = runtime_records(0, 10)
    recs[5]["shot"] = {"is_boundary": True}
    stream, meta = SEG.evidence_from_perception(recs, [], 30.0)
    assert meta["camera_cut_available"] is True
    assert meta["camera_cuts"] == 1
    assert any(e.camera_cut for e in stream)


def test_a_run_with_no_contacts_yields_no_rally_rather_than_a_guess():
    recs = runtime_records(0, 300)
    stream, _ = SEG.evidence_from_perception(recs, [], 30.0)
    out = SEG.segment(stream, "v", POLICY, 30.0)
    assert out["rally_count"] == 0


def test_missing_shuttle_across_the_whole_run_does_not_invent_a_rally():
    recs = runtime_records(0, 300, shuttle=False)
    stream, _ = SEG.evidence_from_perception(recs, [], 30.0)
    assert SEG.segment(stream, "v", POLICY, 30.0)["rally_count"] == 0


# ============================================================ the real run
def report():
    with io.open(REPORT, encoding="utf-8") as fh:
        return json.load(fh)


def test_the_run_used_a_held_out_video():
    if no_run():
        return
    r = report()
    assert r["video_id"] == UNSEEN
    assert r["video_is_in_unseen_split"] is True
    assert r["video_in_train_split"] is False


def test_no_perception_component_was_modified():
    if no_run():
        return
    r = report()
    assert r["perception"]["components_modified"] == "none"
    assert r["perception"]["frames"] > 0


def test_both_contact_arms_are_reported_separately():
    if no_run():
        return
    """Pooling a detected-contact run with an annotated-contact one would hide which failed."""
    r = report()
    assert set(r["arms"]) == {"detected", "annotated"}
    for arm in r["arms"].values():
        assert "stroke_status_counts" in arm
        assert "rally_count" in arm


def test_every_stroke_record_in_the_run_matches_the_phase9_contract():
    if no_run():
        return
    r = report()
    for arm in r["arms"].values():
        for s in arm["stroke_records"]:
            for k in ("video_id", "contact_frame", "player_id", "source_dataset",
                      "stroke_label", "confidence", "model_version",
                      "classification_mode"):
                assert k in s, k
            assert s["classification_mode"] == "source_specific"
            assert s["source_dataset"] == "BFMD"
            assert s["unified_label"] is None
            assert s["confidence_calibrated"] is False
            assert s["status"] in SI.STATUSES
            if s["status"] != SI.S_CLASSIFIED:
                assert s["stroke_label"] is None


def test_every_rally_record_in_the_run_matches_the_phase13_contract():
    if no_run():
        return
    r = report()
    for arm in r["arms"].values():
        for ry in arm["rallies"]:
            for k in ("rally_id", "video_id", "start_frame", "end_frame",
                      "start_timestamp_ms", "end_timestamp_ms", "duration_ms",
                      "stroke_count", "contacts", "players", "winner", "ending_shot",
                      "boundary_source"):
                assert k in ry, k
            assert ry["boundary_source"] == BOUNDARY_PREDICTED
            assert ry["winner_predicted"] is None
            assert ry["start_frame"] <= ry["end_frame"]
            assert ry["validation_status"] == "NOT_VALIDATED"


def test_rally_ids_are_unique_within_each_arm():
    if no_run():
        return
    r = report()
    for arm in r["arms"].values():
        ids = [ry["rally_id"] for ry in arm["rallies"]]
        assert len(ids) == len(set(ids))


def test_failure_isolation_holds_on_the_real_end_to_end_stream():
    if no_run():
        return
    r = report()
    fi = r["failure_isolation_end_to_end"]
    assert fi["boundaries_identical"] is True
    assert fi["rallies_with_stroke_labels"] == fi["rallies_without_stroke_labels"]


def test_the_annotated_video_was_written_with_the_required_overlays():
    if no_run():
        return
    r = report()
    av = r.get("annotated_video")
    if av is None:
        print("    SKIP: rendered without --render")
        return
    assert av["frames_written"] > 0
    assert av["bytes"] > 0
    assert os.path.exists(os.path.join(HERE, av["path"]))
    for item in ("player id", "player box", "racket", "shuttle", "court",
                 "contact event", "stroke label", "stroke confidence", "rally id",
                 "rally timer"):
        assert item in av["overlay_contents"], item


def test_the_run_never_claims_validation():
    if no_run():
        return
    r = report()
    assert r["validation_status"] == "NOT_VALIDATED"


if __name__ == "__main__":
    from _runner import main
    main(dict(globals()), "unseen_video_pipeline")
