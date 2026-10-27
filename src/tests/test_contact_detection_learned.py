"""
Tests for the LEARNED contact detector: features, windows, model, NMS, thresholds, matching.

ADDITIVE ONLY. No existing assertion is modified or weakened, and nothing here touches
`src/components/contact_detection.py` - the rule-based layer is a separate, governed component
and its own tests continue to describe it.

WHAT THESE TESTS ARE FOR
    Most of them exist to prove the layer cannot quietly claim something it has not measured:
    that a checkpoint cannot be served under the wrong causality regime or the wrong feature
    order, that an EVENT-level threshold can never be confused with a FRAME-level one, that a
    causal window never reads a future frame, and that the ablation arms differ only in what the
    model can see. The rest pin down the two pieces of real logic - temporal NMS and event
    matching - against cases that were actually got wrong during development.

NOTHING HERE LOADS A CORPUS AT IMPORT TIME. Several existing modules in this suite hang during
pytest COLLECTION because they scan annotation corpora while being imported; every fixture here
is synthetic and built inside the test that needs it.
"""
from __future__ import annotations

import json
import math
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import numpy as np                                                       # noqa: E402
import pytest                                                            # noqa: E402

from src.contact import detect as CDET                                   # noqa: E402
from src.contact import evaluate as CE                                    # noqa: E402
from src.contact import features as CF                                    # noqa: E402
from src.contact import model as CM                                       # noqa: E402
from src.stroke.court_frame import KEYPOINT_NAMES                         # noqa: E402


# ============================================================== 01 feature schema
def test_01_feature_count_and_names_agree():
    assert len(CF.FEATURE_NAMES) == CF.FEATURE_COUNT
    assert len(set(CF.FEATURE_NAMES)) == CF.FEATURE_COUNT, "duplicate feature name"
    assert CF.FEATURE_COUNT == 96


def test_02_every_feature_belongs_to_exactly_one_ablation_group():
    """A feature in two groups would be double-counted; in none it would be unablatable."""
    seen = {}
    for group, names in CF.FEATURE_GROUPS.items():
        for n in names:
            assert n not in seen, f"{n} is in both {seen.get(n)} and {group}"
            seen[n] = group
    missing = set(CF.FEATURE_NAMES) - set(seen)
    assert not missing, f"features in no ablation group: {sorted(missing)}"


def test_03_no_racket_feature_exists_anywhere():
    """
    The corpus carries zero racket annotations, so the detector must be structurally incapable
    of depending on racket detection. This is the assertion that keeps it that way.
    """
    assert "racket" not in CF.FEATURE_GROUPS
    offenders = [n for n in CF.FEATURE_NAMES if "racket" in n.lower()]
    assert offenders == [], f"racket-derived features present: {offenders}"
    for arm, groups in CF.ABLATION_ARMS.items():
        assert "racket" not in groups, f"arm {arm} names a racket group"


def test_04_arm_masks_are_nested_and_full_arm_keeps_everything():
    prev = None
    for arm in ("A_shuttle_only", "B_shuttle_interaction", "C_player_shuttle", "E_full"):
        m = CF.arm_mask(arm)
        assert m.shape == (CF.FEATURE_COUNT,)
        assert set(np.unique(m)).issubset({0.0, 1.0})
        if prev is not None:
            # each rung must be a superset of the one before it
            assert np.all(m >= prev), f"{arm} drops a feature an earlier arm kept"
        prev = m
    assert CF.arm_mask("E_full").sum() == CF.FEATURE_COUNT


def test_05_D_and_E_are_the_same_arm_because_there_is_no_racket_group():
    """Recorded as an identity rather than trained twice and reported as two results."""
    assert (list(CF.ABLATION_ARMS["D_pose_player_shuttle"])
            == list(CF.ABLATION_ARMS["E_full"]))
    assert np.array_equal(CF.arm_mask("D_pose_player_shuttle"), CF.arm_mask("E_full"))


def test_06_unknown_arm_raises_rather_than_returning_a_default_mask():
    with pytest.raises(CF.FeatureError):
        CF.arm_mask("Z_not_an_arm")


# ============================================================== 07 window causality
def test_07_causal_window_never_reads_a_future_frame():
    """The whole point of the online mode. A single future frame would invalidate it."""
    f = CF.window_frames(1000, CF.MODE_ONLINE, 15)
    assert max(f) == 1000, "causal window reads a frame after the anchor"
    assert len(f) == 31
    assert f == sorted(f)


def test_08_offline_window_is_centred_on_the_anchor():
    f = CF.window_frames(1000, CF.MODE_OFFLINE, 15)
    assert len(f) == 31
    assert min(f) == 985 and max(f) == 1015
    assert f[len(f) // 2] == 1000, "anchor is not the centre of the offline window"


@pytest.mark.parametrize("half", [10, 15, 20])
def test_09_window_length_is_two_half_plus_one(half):
    assert len(CF.window_frames(500, CF.MODE_OFFLINE, half)) == 2 * half + 1
    assert len(CF.window_frames(500, CF.MODE_ONLINE, half)) == 2 * half + 1


# ============================================================== 10 the model
def test_10_masking_happens_after_standardisation_so_removed_means_the_mean():
    """
    Zeroing a RAW signed feature sets it to a real, informative value. Zeroing a STANDARDISED
    one sets it to the training mean, which is the neutral value. This distinguishes the two.
    """
    net = CM.build_model("tcn", 31, CF.FEATURE_COUNT, "offline")
    x = torch_randn(8, 31, CF.FEATURE_COUNT)
    net.norm.fit(x)
    mask = CF.arm_mask("A_shuttle_only")
    net.norm.set_mask(mask)
    out = net.norm(x)
    dropped = np.where(mask == 0.0)[0]
    assert len(dropped) > 0
    got = out.detach().cpu().numpy()[:, :, dropped]
    assert np.allclose(got, 0.0, atol=1e-6), \
        "a masked channel is not the post-standardisation neutral value"


def test_11_every_architecture_emits_one_logit_per_window():
    for arch in CM.LEARNED_ARCHITECTURES:
        net = CM.build_model(arch, 31, CF.FEATURE_COUNT, "offline")
        y = net(torch_randn(4, 31, CF.FEATURE_COUNT))
        assert tuple(y.shape) == (4,), f"{arch} emitted {tuple(y.shape)}"


def test_12_describe_states_causality_and_the_absence_of_racket_features():
    off = CM.build_model("tcn", 31, CF.FEATURE_COUNT, "offline").describe()
    on = CM.build_model("tcn", 31, CF.FEATURE_COUNT, "online").describe()
    assert off["causal_safe"] is False
    assert on["causal_safe"] is True
    for d in (off, on):
        assert d["racket_features"] is False


# ============================================================== 13 temporal NMS
def test_13_nms_collapses_a_run_into_one_event_at_the_argmax():
    frames = [100, 101, 102, 103, 104]
    probs = [0.85, 0.90, 0.99, 0.91, 0.86]
    ev = CDET.temporal_nms(frames, probs, 0.8, window=6)
    assert len(ev) == 1
    assert ev[0]["frame"] == 102, "NMS did not pick the argmax"
    assert ev[0]["support"] == 5
    assert ev[0]["span"] == [100, 104]
    assert ev[0]["member_frames"] == frames


def test_14_nms_separates_two_events_further_apart_than_the_window():
    frames = [100, 101, 200, 201]
    probs = [0.9, 0.95, 0.91, 0.99]
    ev = CDET.temporal_nms(frames, probs, 0.8, window=6)
    assert [e["frame"] for e in ev] == [101, 201]


def test_15_nms_is_order_independent():
    frames = [10, 11, 12, 40, 41]
    probs = [0.81, 0.99, 0.82, 0.95, 0.90]
    a = CDET.temporal_nms(frames, probs, 0.8, 6)
    idx = [3, 1, 4, 0, 2]
    b = CDET.temporal_nms([frames[i] for i in idx], [probs[i] for i in idx], 0.8, 6)
    assert [e["frame"] for e in a] == [e["frame"] for e in b]


def test_16_nms_drops_everything_below_the_threshold():
    assert CDET.temporal_nms([1, 2, 3], [0.1, 0.2, 0.3], 0.8, 6) == []


def test_17_nms_output_is_sorted_by_frame():
    frames = list(range(0, 200, 20))
    probs = [0.9] * len(frames)
    ev = CDET.temporal_nms(frames, probs, 0.5, 6)
    got = [e["frame"] for e in ev]
    assert got == sorted(got)


# ============================================================== 18 event matching
def test_18_matching_is_one_to_one():
    """Two predictions near one contact must not both count as correct."""
    m = CE.match_events([100], [99, 101], tolerance=5)
    assert m["tp"] == 1 and m["fp"] == 1 and m["fn"] == 0


def test_19_matching_respects_the_tolerance_exactly():
    assert CE.match_events([100], [105], 5)["tp"] == 1
    assert CE.match_events([100], [106], 5)["tp"] == 0
    assert CE.match_events([100], [106], 5)["fn"] == 1


def test_20_matching_prefers_the_closer_prediction():
    m = CE.match_events([100], [98, 100], 5)
    assert m["tp"] == 1
    assert m["matches"][0]["abs_error"] == 0


def test_21_perfect_and_empty_cases():
    m = CE.match_events([10, 20, 30], [10, 20, 30], 5)
    assert (m["tp"], m["fp"], m["fn"]) == (3, 0, 0)
    assert m["precision"] == 1.0 and m["recall"] == 1.0 and m["f1"] == 1.0
    z = CE.match_events([10, 20], [], 5)
    assert (z["tp"], z["fp"], z["fn"]) == (0, 0, 2)
    assert z["recall"] == 0.0


def test_22_temporal_error_stats_report_signed_and_absolute_separately():
    m = CE.match_events([100, 200], [102, 198], 5)
    st = CE.temporal_error_stats(m["matches"], 30.0)
    assert st["n"] == 2
    assert st["mean_abs_frames"] == 2.0
    # +2 and -2 cancel in the signed mean; the absolute mean does not
    assert abs(st["mean_signed_frames"]) < 1e-9
    assert st["within_2_frames"] == 1.0


def test_23_tolerance_has_no_silent_default():
    """The single most outcome-determining parameter must be passed explicitly."""
    with pytest.raises(TypeError):
        CE.match_events([1], [1])                       # noqa - missing tolerance


# ============================================================== 24 threshold levels
def test_24_event_threshold_sidecar_round_trips_and_is_preferred():
    with tempfile.TemporaryDirectory() as d:
        ckpt = os.path.join(d, "contact_offline_h15_tcn_E_full.pt")
        open(ckpt, "wb").close()
        assert CDET.load_event_threshold(ckpt) is None, \
            "an uncalibrated checkpoint must report no event threshold, not a default"
        p = CDET.save_event_threshold(
            ckpt, 0.8, {"selection_rule": "declared rule", "selected": {"f1": 0.9}}, 5, 6)
        assert os.path.exists(p)
        doc = CDET.load_event_threshold(ckpt)
        assert doc["threshold"] == 0.8
        assert doc["threshold_level"] == "event"
        assert doc["threshold_selected_on"] == "validation"
        assert doc["tolerance_frames"] == 5 and doc["nms_window_frames"] == 6


def test_25_event_threshold_path_is_derived_from_the_checkpoint_name():
    p = CDET.event_threshold_path(os.path.join("a", "b", "m.pt"))
    assert p.endswith(CDET.EVENT_THRESHOLD_SUFFIX)
    assert "m" in os.path.basename(p)


def test_26_a_corrupt_sidecar_is_ignored_rather_than_crashing_the_load():
    with tempfile.TemporaryDirectory() as d:
        ckpt = os.path.join(d, "m.pt")
        open(ckpt, "wb").close()
        with open(CDET.event_threshold_path(ckpt), "w", encoding="utf-8") as fh:
            fh.write("{not json")
        assert CDET.load_event_threshold(ckpt) is None
        with open(CDET.event_threshold_path(ckpt), "w", encoding="utf-8") as fh:
            json.dump({"threshold": "not a number"}, fh)
        assert CDET.load_event_threshold(ckpt) is None


def test_27_served_detector_reports_which_threshold_level_is_in_force():
    """
    An event-level number produced at a frame-level operating point would be wrong and
    invisible. The level must travel with the detector.
    """
    det = _fake_detector(threshold_doc=None)
    assert det.threshold_level == "frame"
    assert "NO event-level calibration" in det.threshold_source

    det = _fake_detector(threshold_doc={"threshold": 0.8, "threshold_level": "event"})
    assert det.threshold == 0.8
    assert det.threshold_level == "event"

    det = _fake_detector(threshold_doc={"threshold": 0.8}, threshold=0.55)
    assert det.threshold == 0.55
    assert det.threshold_level == "supplied", "an explicit override must win"


# ============================================================== 28 serving guards
def test_28_feature_order_mismatch_is_refused():
    """Serving a checkpoint under a different feature order feeds every weight wrong data."""
    with pytest.raises(CDET.DetectionError, match="feature order"):
        _fake_detector(feature_names=list(CF.FEATURE_NAMES)[::-1])


def test_29_describe_publishes_the_association_space_and_the_non_claims():
    d = _fake_detector().describe()
    assert d["player_association_space"] == "image_pixels"
    assert d["confidence_calibrated"] is False
    assert d["racket_features"] is False
    assert "never nearest box centre" in d["player_association_rule"]


# ============================================================== 30 runtime adapter
def test_30_perception_adapter_reads_only_published_fields():
    rec = {
        "frame_index": 7,
        "players": [{"bbox": [0.0, 0.0, 10.0, 20.0],
                     "local_track_id": 3,
                     "pose": {"keypoints": [{"x": float(i), "y": float(i),
                                             "confidence": 0.9}
                                            for i in range(len(KEYPOINT_NAMES))]}}],
        "shuttle": {"bbox": [4.0, 4.0, 6.0, 6.0]},
        "court": {"valid": True},
    }
    poses, shuttle, valid = CDET.perception_to_evidence([rec])
    assert list(poses) == [7]
    row = poses[7][0]
    assert len(row["keypoints_pixels"]) == len(KEYPOINT_NAMES)
    assert row["local_track_id"] == 3
    assert shuttle[7]["x"] == pytest.approx(5.0)
    assert shuttle[7]["y"] == pytest.approx(5.0)
    assert valid[7] is True


def test_31_adapter_skips_records_without_an_integer_frame_index():
    poses, shuttle, valid = CDET.perception_to_evidence(
        [{"frame_index": None}, {"frame_index": "3"}, {}, None])
    assert poses == {} and shuttle == {} and valid == {}


def test_32_adapter_tolerates_a_missing_shuttle_and_a_missing_pose():
    poses, shuttle, valid = CDET.perception_to_evidence(
        [{"frame_index": 1, "players": [], "shuttle": None, "court": {"valid": False}}])
    assert 1 not in shuttle
    assert valid[1] is False


# ============================================================== 33 candidate bound
def test_33_candidate_frames_are_bounded_by_shuttle_presence_and_reported():
    det = _fake_detector()
    det.candidate_reach = 3
    det.half = 15
    shuttle = {100: {"x": 1.0, "y": 1.0}, 500: {"x": 1.0, "y": 1.0}}
    cands = det.candidate_frames(shuttle, {}, (0, 1000))
    assert set(cands) == set(range(97, 104)) | set(range(497, 504))
    # a frame with no shuttle anywhere near it is never scored, by design
    assert 300 not in cands


def test_34_candidate_frames_never_start_before_a_full_window_exists():
    det = _fake_detector()
    det.candidate_reach = 3
    det.half = 15
    cands = det.candidate_frames({2: {"x": 0.0, "y": 0.0}}, {}, None)
    assert all(f >= det.half for f in cands)


# ============================================================== helpers
def torch_randn(*shape):
    import torch
    return torch.randn(*shape)


def _fake_detector(threshold=None, threshold_doc=None, feature_names=None):
    """A detector with a real model and a synthetic payload. No checkpoint on disk."""
    net = CM.build_model("tcn", 31, CF.FEATURE_COUNT, "offline")
    payload = {
        "architecture": "tcn", "window_mode": "offline", "half": 15,
        "window_frames": 31, "features_per_frame": CF.FEATURE_COUNT,
        "threshold": 0.7, "threshold_selected_on": "validation",
        "threshold_selection_rule": "frame-level rule",
        "feature_names": list(CF.FEATURE_NAMES) if feature_names is None
        else feature_names,
        "model_version": CM.MODEL_VERSION, "ablation_arm": "E_full",
    }
    import torch
    return CDET.ContactDetector(net, payload, torch.device("cpu"), threshold,
                                event_threshold_doc=threshold_doc)
