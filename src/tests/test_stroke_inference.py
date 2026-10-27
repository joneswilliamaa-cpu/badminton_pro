"""
Stroke inference contract (Phase 9).

The output shape is the contract the brief specifies, plus honesty fields. These tests pin
both the required keys and the refusals - particularly that no code path emits a unified
label while 0 mappings are approved.
"""
from __future__ import annotations

import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.stroke import feature_builder as FB
from src.stroke import labels as L
from src.stroke import stroke_inference as SI
from src.stroke.court_frame import KEYPOINT_NAMES, CourtFrame

CKPT_DIR = os.path.join(HERE, "outputs", "stroke_models")
OFFLINE = os.path.join(CKPT_DIR, "BFMD_offline_tcn.pt")
ONLINE = os.path.join(CKPT_DIR, "BFMD_online_tcn.pt")
def no_ckpt() -> bool:
    """
    True when the trained checkpoint is missing, so the test returns instead of
    failing. A plain early return rather than a pytest mark, because
    `src/tests/_runner.py` calls test functions directly and a mark would not stop it.
    """
    if not os.path.exists(OFFLINE):
        print("    SKIP: no trained checkpoint; run python -m src.stroke.train")
        return True
    return False

QUAD = [[400.0, 300.0], [880.0, 300.0], [980.0, 660.0], [300.0, 660.0]]
NET = {"left_base": [350.0, 480.0], "right_base": [930.0, 480.0]}
REQUIRED_KEYS = ("video_id", "contact_frame", "player_id", "source_dataset",
                 "stroke_label", "confidence", "model_version", "classification_mode")


def court():
    return CourtFrame("synthetic", QUAD, net=NET, width=1280, height=720)


def runtime_player(x, y, h=120.0, tid=1, conf=0.9):
    """A live perception player record, in the shape the schema declares."""
    kps = []
    for name in KEYPOINT_NAMES:
        if "ankle" in name:
            kps.append({"x": x, "y": y, "confidence": conf})
        elif "wrist" in name:
            kps.append({"x": x + 20, "y": y - h * 0.8, "confidence": conf})
        else:
            kps.append({"x": x, "y": y - h * 0.5, "confidence": conf})
    return {"bbox": [x - 25, y - h, x + 25, y], "local_track_id": tid,
            "pose": {"model": "synthetic", "keypoints": kps}}


def runtime_records(lo, hi, shuttle=True):
    out = []
    for f in range(lo, hi + 1):
        t = f - (lo + hi) // 2
        rec = {"frame_index": f, "timestamp_seconds": f / 30.0,
               "players": [runtime_player(640.0 + t, 380.0, tid=1),
                           runtime_player(640.0 - t, 640.0, tid=2)],
               "court": {"valid": True}, "rackets": []}
        if shuttle:
            rec["shuttle"] = {"bbox": [640.0 + t * 4, 500.0, 648.0 + t * 4, 508.0],
                              "confidence": 0.8}
        out.append(rec)
    return out


# ============================================================ adapters, no checkpoint
def test_runtime_pose_is_converted_into_the_training_shape():
    ev = SI.perception_pose_to_evidence(runtime_player(640.0, 600.0))
    assert ev is not None
    assert len(ev["keypoints_pixels"]) == len(KEYPOINT_NAMES)
    assert len(ev["visibility"]) == len(KEYPOINT_NAMES)
    assert all(len(p) == 2 for p in ev["keypoints_pixels"])
    assert len(ev["bbox"]) == 4


def test_a_player_without_a_box_yields_no_evidence():
    assert SI.perception_pose_to_evidence({"pose": None}) is None
    assert SI.perception_pose_to_evidence(None) is None


def test_a_player_without_pose_still_yields_a_box():
    ev = SI.perception_pose_to_evidence({"bbox": [1, 2, 3, 4], "local_track_id": 7})
    assert ev is not None
    assert ev["keypoints_pixels"] is None


def test_perception_to_evidence_indexes_by_frame():
    recs = runtime_records(100, 110)
    poses, shuttle, valid = SI.perception_to_evidence(recs)
    assert set(poses) == set(range(100, 111))
    assert all(len(v) == 2 for v in poses.values())
    assert set(shuttle) == set(range(100, 111))
    assert all(valid.values())


def test_shuttle_bbox_becomes_a_centre_point():
    recs = runtime_records(0, 0)
    _, shuttle, _ = SI.perception_to_evidence(recs)
    s = shuttle[0]
    assert abs(s["x"] - 644.0) < 1e-6
    assert abs(s["y"] - 504.0) < 1e-6


def test_records_without_a_frame_index_are_skipped_not_guessed():
    poses, shuttle, valid = SI.perception_to_evidence([{"players": []}, {"frame_index": 3}])
    assert 3 in valid
    assert len(valid) == 1


def test_a_court_frame_is_not_invented_when_none_was_published():
    assert SI.court_frame_from_perception("v", [{"court": {"valid": False}}]) is None
    assert SI.court_frame_from_perception("v", []) is None


# ============================================================ checkpoint contract
def test_a_checkpoint_loads_and_reports_itself_honestly():
    if no_ckpt():
        return
    clf = SI.StrokeClassifier.load(OFFLINE)
    d = clf.describe()
    assert d["source_dataset"] == "BFMD"
    assert d["classification_mode"] == "source_specific"
    assert d["emits_unified_label"] is False
    assert d["confidence_calibrated"] is False
    assert len(d["source_labels"]) == 12
    assert d["window_mode"] == "offline"
    assert d["causal_safe"] is False


def test_the_online_checkpoint_is_causal_safe():
    if no_ckpt():
        return
    if not os.path.exists(ONLINE):
        print("    SKIP: no online checkpoint")
        return
    clf = SI.StrokeClassifier.load(ONLINE)
    assert clf.describe()["causal_safe"] is True
    assert clf.window_mode == "online"


def test_serving_an_offline_model_causally_is_refused():
    if no_ckpt():
        return
    with pytest.raises(SI.StrokeInferenceError) as exc:
        SI.StrokeClassifier.load(OFFLINE, expect_mode="online")
    assert "cannot be served causally" in str(exc.value)


def test_serving_a_checkpoint_as_another_corpus_is_refused():
    if no_ckpt():
        return
    with pytest.raises(SI.StrokeInferenceError) as exc:
        SI.StrokeClassifier.load(OFFLINE, expect_dataset="ShuttleSet22")
    assert "not interchangeable" in str(exc.value)


def test_a_missing_checkpoint_is_refused():
    with pytest.raises(SI.StrokeInferenceError):
        SI.StrokeClassifier.load(os.path.join(CKPT_DIR, "does_not_exist.pt"))


# ============================================================ the output record
def test_a_classified_record_carries_every_required_key():
    if no_ckpt():
        return
    clf = SI.StrokeClassifier.load(OFFLINE)
    recs = runtime_records(1000 - 25, 1000 + 25)
    poses, shuttle, valid = SI.perception_to_evidence(recs)
    out = clf.classify_contact("vid", 1000, "top", court(), poses, shuttle, valid,
                               player_id="Player A")
    for k in REQUIRED_KEYS:
        assert k in out, k
    assert out["video_id"] == "vid"
    assert out["contact_frame"] == 1000
    assert out["player_id"] == "Player A"
    assert out["source_dataset"] == "BFMD"
    assert out["classification_mode"] == "source_specific"
    assert out["status"] == SI.S_CLASSIFIED
    assert out["stroke_label"] in clf.taxonomy.labels
    assert 0.0 <= out["confidence"] <= 1.0


def test_no_record_ever_carries_a_unified_label():
    if no_ckpt():
        return
    clf = SI.StrokeClassifier.load(OFFLINE)
    recs = runtime_records(975, 1025)
    poses, shuttle, valid = SI.perception_to_evidence(recs)
    for side in ("top", "bottom", None):
        out = clf.classify_contact("vid", 1000, side, court(), poses, shuttle, valid)
        assert out["unified_label"] is None
        assert out["classification_mode"] == "source_specific"
        assert "0 of 12" in out["unified_label_note"]


def test_confidence_is_never_claimed_to_be_calibrated():
    if no_ckpt():
        return
    clf = SI.StrokeClassifier.load(OFFLINE)
    recs = runtime_records(975, 1025)
    poses, shuttle, valid = SI.perception_to_evidence(recs)
    out = clf.classify_contact("vid", 1000, "top", court(), poses, shuttle, valid)
    assert out["confidence_calibrated"] is False


def test_an_unassociated_hitter_gives_a_null_label_and_a_null_confidence():
    if no_ckpt():
        return
    """
    A zero confidence would read as a measurement. Absent evidence must produce null.
    """
    clf = SI.StrokeClassifier.load(OFFLINE)
    recs = runtime_records(975, 1025)
    poses, shuttle, valid = SI.perception_to_evidence(recs)
    out = clf.classify_contact("vid", 1000, None, court(), poses, shuttle, valid)
    assert out["status"] == SI.S_NO_HITTER_ASSOCIATION
    assert out["stroke_label"] is None
    assert out["confidence"] is None


def test_a_window_before_frame_zero_is_refused():
    if no_ckpt():
        return
    clf = SI.StrokeClassifier.load(OFFLINE)
    out = clf.classify_contact("vid", 3, "top", court(), {}, {}, None)
    assert out["status"] == SI.S_WINDOW_UNAVAILABLE
    assert out["stroke_label"] is None
    assert out["confidence"] is None


def test_below_threshold_declines_rather_than_guessing():
    if no_ckpt():
        return
    clf = SI.StrokeClassifier.load(OFFLINE, confidence_threshold=1.01)
    recs = runtime_records(975, 1025)
    poses, shuttle, valid = SI.perception_to_evidence(recs)
    out = clf.classify_contact("vid", 1000, "top", court(), poses, shuttle, valid)
    assert out["status"] == SI.S_UNKNOWN_LOW_CONFIDENCE
    assert out["stroke_label"] is None
    # the ranking is still published so a consumer can see what was nearly said
    assert out["confidence"] is not None
    assert out["top_k"]


def test_top_k_labels_are_all_from_the_source_taxonomy():
    if no_ckpt():
        return
    clf = SI.StrokeClassifier.load(OFFLINE)
    recs = runtime_records(975, 1025)
    poses, shuttle, valid = SI.perception_to_evidence(recs)
    out = clf.classify_contact("vid", 1000, "top", court(), poses, shuttle, valid)
    for c in out["top_k"]:
        assert c["stroke_label"] in clf.taxonomy.labels


def test_status_is_always_from_the_declared_vocabulary():
    if no_ckpt():
        return
    clf = SI.StrokeClassifier.load(OFFLINE)
    recs = runtime_records(975, 1025)
    poses, shuttle, valid = SI.perception_to_evidence(recs)
    cases = [clf.classify_contact("v", 1000, "top", court(), poses, shuttle, valid),
             clf.classify_contact("v", 1000, None, court(), poses, shuttle, valid),
             clf.classify_contact("v", 2, "top", court(), {}, {}, None)]
    for out in cases:
        assert out["status"] in SI.STATUSES


def test_inference_does_not_modify_the_records_it_reads():
    if no_ckpt():
        return
    clf = SI.StrokeClassifier.load(OFFLINE)
    recs = runtime_records(975, 1025)
    import copy
    before = copy.deepcopy(recs)
    clf.classify_perception_run("v", recs, [{"contact_frame": 1000, "side": "top"}],
                                court())
    assert recs == before


def test_stats_account_for_every_record():
    if no_ckpt():
        return
    clf = SI.StrokeClassifier.load(OFFLINE)
    recs = runtime_records(975, 1025)
    contacts = [{"contact_frame": 1000, "side": "top", "player_id": "A"},
                {"contact_frame": 1002, "side": None, "player_id": None}]
    out = clf.classify_perception_run("v", recs, contacts, court())
    s = clf.stats_dict()
    assert s["records"] == len(out) == 2
    assert sum(s["by_status"].values()) == 2


def test_a_feature_order_mismatch_would_be_refused():
    """
    Serving weights against a reordered feature space would feed each weight a different
    quantity than it was trained on. That must fail loudly.

    Takes no fixture, so `src/tests/_runner.py` can call it too.
    """
    if no_ckpt():
        return
    import torch
    payload = torch.load(OFFLINE, map_location="cpu", weights_only=False)
    payload = dict(payload)
    payload["feature_names"] = list(reversed(FB.FEATURE_NAMES))
    import src.stroke.model as M
    tax = L.taxonomy_from_dict(payload["taxonomy"])
    net = M.build_model(payload["architecture"], payload["n_classes"],
                        payload["window_frames"], payload["features_per_frame"],
                        payload["source_dataset"], payload["window_mode"])
    with pytest.raises(SI.StrokeInferenceError) as exc:
        SI.StrokeClassifier(net, tax, payload, torch.device("cpu"))
    assert "feature order" in str(exc.value)


if __name__ == "__main__":
    from _runner import main
    main(dict(globals()), "stroke_inference")
