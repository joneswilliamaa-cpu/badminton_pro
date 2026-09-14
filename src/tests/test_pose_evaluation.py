"""
Tests for the pose ACCURACY evaluation.

Two kinds live here. Most are pure-function tests on synthetic data where the right
answer is known by construction - a metric you cannot check against a hand-computed
case is a metric you are trusting, not testing. The rest assert properties of the
artefacts the evaluation produced, so a silently changed dataset or a moved checkpoint
fails here rather than in a report nobody re-derives.

Nothing in this file touches the GPU.
"""
from __future__ import annotations

import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.eval import pose_dataset as PD                              # noqa: E402
from src.eval import pose_metrics as PM                              # noqa: E402
from src.components.pose_estimator import COCO17_KEYPOINT_NAMES      # noqa: E402
from _runner import main                                             # noqa: E402

OUT = os.path.join(HERE, "outputs", "pose_accuracy")
POSE_WEIGHTS_SHA = ("85375373893ddd3641f3912821073e53f5435f9e966e1dca59d004454bfe4fdf")


def _artefact(name):
    p = os.path.join(OUT, name)
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        return json.load(f)


# ------------------------------------------------------- 1. keypoint ordering
def test_dataset_keypoint_ordering_is_canonical_coco17():
    """
    The raw Roboflow export declared a DIFFERENT keypoint order per category; using it
    would permute joints between strokes. The remediated corpus must declare exactly one
    canonical order, and it must be the COCO-17 one.
    """
    assert len(PD.COCO17_HYPHEN) == 17
    assert PD.COCO17_HYPHEN[0] == "nose"
    assert PD.COCO17_HYPHEN[5:11] == ("left-shoulder", "right-shoulder",
                                      "left-elbow", "right-elbow",
                                      "left-wrist", "right-wrist")
    assert PD.COCO17_HYPHEN[11:] == ("left-hip", "right-hip", "left-knee",
                                     "right-knee", "left-ankle", "right-ankle")
    orders = set()
    for sp in PD.SPLITS:
        p = os.path.join(PD.ROOT, sp, "_annotations.coco.json")
        if not os.path.exists(p):
            continue
        with open(p, encoding="utf-8") as f:
            for c in json.load(f)["categories"]:
                if c.get("keypoints"):
                    orders.add(tuple(c["keypoints"]))
    assert len(orders) == 1, f"{len(orders)} distinct keypoint orders in the corpus"
    assert next(iter(orders)) == PD.COCO17_HYPHEN


def test_dataset_and_component_keypoint_names_agree():
    """The corpus uses hyphens, the production component underscores. One mapping, and
    a permutation between them would silently mislabel every joint."""
    assert PD.to_component_names() == COCO17_KEYPOINT_NAMES
    assert len(set(COCO17_KEYPOINT_NAMES)) == 17


# ---------------------------------------------------------- 2. exactly 17 keypoints
def test_every_loaded_sample_has_exactly_17_keypoints():
    for sp in ("valid", "test"):
        samples, _ = PD.load_split(sp)
        assert samples, f"{sp} loaded no samples"
        for s in samples[:400]:
            assert s.kp.shape == (17, 2), s.kp.shape
            assert s.vis.shape == (17,)
            assert np.isfinite(s.kp).all()


def test_left_right_pairs_cover_every_sided_joint():
    flat = [i for p in PD.LR_PAIRS for i in p]
    assert len(flat) == len(set(flat)) == 16      # everything except the nose
    assert 0 not in flat
    for li, ri in PD.LR_PAIRS:
        assert PD.COCO17_HYPHEN[li].startswith("left-")
        assert PD.COCO17_HYPHEN[ri].startswith("right-")
        assert PD.COCO17_HYPHEN[li][5:] == PD.COCO17_HYPHEN[ri][6:]


# ------------------------------------------------------ 3. clip-group isolation
def test_split_clips_are_disjoint():
    sets = {}
    for sp in PD.SPLITS:
        samples, _ = PD.load_split(sp)
        sets[sp] = {s.clip for s in samples}
    for a, b in (("train", "valid"), ("train", "test"), ("valid", "test")):
        assert not (sets[a] & sets[b]), f"clip overlap {a}/{b}: {sorted(sets[a] & sets[b])[:3]}"


def test_clip_parser_normalises_every_roboflow_export_format():
    """
    The original parser stripped only "_jpg.rf.", leaving "_png_png.rf." and
    "_webp_webp.rf." files with their entire filename as their clip - and those are
    precisely the files that turned out to be cross-split duplicates. Two exports of one
    source frame must now resolve to the SAME clip.
    """
    assert PD.clip_of("videoplayback-12-_mp4-0551_jpg.rf.abc.jpg") == \
        "videoplayback-12-_mp4"
    assert PD.clip_of("some-clip_mp4-0010_jpg.rf.deadbeef.jpg") == "some-clip_mp4"
    a = PD.clip_of("Screenshot-2024-06-20-095857_png_jpg.rf.0829.jpg")
    b = PD.clip_of("Screenshot-2024-06-20-095857_png_png.rf.a12f.jpg")
    assert a == b, "two exports of one frame must share a clip"
    assert PD.clip_of("Badminton-Lady-Jump-Smash_webp_webp.rf.6b1a.jpg") == \
        PD.clip_of("Badminton-Lady-Jump-Smash_webp_jpg.rf.33ab.jpg")
    # groups.json wins when it has an opinion - and for this corpus it always does,
    # which is why fixing the fallback does not by itself repair the leak
    assert PD.clip_of("x_jpg.rf.a.jpg", {"x_jpg.rf.a.jpg": "GROUP"}) == "GROUP"


# --------------------------------------------------- 4. duplicate / leakage detection
def test_leakage_was_detected_and_is_quantified():
    """
    The corpus IS contaminated: 24 cross-split pixel-duplicate pairs that clip grouping
    cannot see because the same frame was exported under different filenames. This test
    pins that the audit finds it - a future 'fix' that makes the audit silent would
    otherwise look like the leak had been repaired.
    """
    a = _artefact("leakage_audit.json")
    if a is None:
        return
    assert a["duplicates_found"] > 0
    assert a["byte_identical_pairs"] == 0, (
        "if these ever become byte-identical, a SHA-256 check would suffice and the "
        "pixel comparison could be simplified")
    for sp in ("valid", "test"):
        assert a["impact"][sp]["contaminated_images"] > 0
    excl = _artefact("leaked_eval_images.json")
    assert excl and set(excl) >= {"valid", "test"}
    assert len(excl["test"]) == a["impact"]["test"]["contaminated_images"]


def test_evaluation_excluded_the_leaked_images():
    for tag in ("valid", "test"):
        d = _artefact(f"eval_{tag}.json")
        if d is None:
            continue
        assert "leak-free" in d["leak_policy"]
        assert d["excluded_images"], "no images were excluded"
        excl = set(_artefact("leaked_eval_images.json")[tag])
        assert set(d["excluded_images"]) == excl


def test_pixel_comparison_decides_identity_not_the_hash():
    """A hash proposes; pixels decide. Two different images must not be called
    duplicates just because their hashes collide."""
    import cv2
    import tempfile
    rng = np.random.default_rng(0)
    with tempfile.TemporaryDirectory() as d:
        a = os.path.join(d, "a.png")
        b = os.path.join(d, "b.png")
        img = rng.integers(0, 255, (200, 200), dtype=np.uint8)
        cv2.imwrite(a, img)
        cv2.imwrite(b, img)
        same = PD.pixel_diff(a, b)
        assert same["pixel_mae"] == 0.0 and same["max_abs"] == 0
        cv2.imwrite(b, rng.integers(0, 255, (200, 200), dtype=np.uint8))
        diff = PD.pixel_diff(a, b)
        assert diff["pixel_mae"] > 20
        # differing resolutions must still be comparable, not crash
        cv2.imwrite(b, cv2.resize(img, (100, 100)))
        assert PD.pixel_diff(a, b) is not None


# ------------------------------------------------------------ 5. invalid GT rejection
def test_loader_rejects_annotations_that_are_not_17_keypoints():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        sp = os.path.join(d, "valid")
        os.makedirs(sp)
        doc = {
            "images": [{"id": 1, "file_name": "a.jpg", "width": 100, "height": 100}],
            "categories": [{"id": 0, "name": "x", "keypoints": list(PD.COCO17_HYPHEN)}],
            "annotations": [
                {"id": 1, "image_id": 1, "category_id": 0, "bbox": [0, 0, 50, 90],
                 "keypoints": [1, 2, 2] * 17},          # good
                {"id": 2, "image_id": 1, "category_id": 0, "bbox": [0, 0, 50, 90],
                 "keypoints": [1, 2, 2] * 13},          # too few -> dropped
                {"id": 3, "image_id": 99, "category_id": 0, "bbox": [0, 0, 5, 9],
                 "keypoints": [1, 2, 2] * 17},          # dangling image -> dropped
            ]}
        with open(os.path.join(sp, "_annotations.coco.json"), "w",
                  encoding="utf-8") as f:
            json.dump(doc, f)
        samples, _ = PD.load_split("valid", root=d)
    assert len(samples) == 1 and samples[0].ann_id == 1


def test_audit_reports_the_visibility_limitation():
    a = _artefact("dataset_audit.json")
    if a is None:
        return
    v = a["visibility_flags"]
    assert v["all_v2"] is True
    assert set(v["counts"]) == {"2"}, (
        "a v=0 or v=1 flag has appeared; the 'occlusion NOT MEASURED' caveat that every "
        "report rests on would no longer be justified and must be revisited")
    assert "CANNOT be measured" in v["consequence"]


# ------------------------------------------------------ 6. source-coordinate mapping
def test_ground_truth_keypoints_are_in_source_image_pixels():
    """
    GT keypoints must lie in the image, in image pixels - not normalised, not in crop
    space. Normalised coordinates would all fall inside [0, 1] and be invisible to a
    naive bounds check, so that case is tested explicitly.
    """
    samples, _ = PD.load_split("test")
    inside = 0
    for s in samples[:300]:
        W, H = s.img_wh
        assert (s.kp[:, 0] >= -2).all() and (s.kp[:, 0] <= W + 2).all()
        assert (s.kp[:, 1] >= -2).all() and (s.kp[:, 1] <= H + 2).all()
        if (s.kp > 1.5).any():
            inside += 1
    assert inside > 250, "keypoints look normalised, not in source pixels"


def test_bbox_conventions_round_trip():
    s = PD.PoseSample("valid", "f.jpg", 1, 1, "c", "Smash", [10.0, 20.0, 30.0, 40.0],
                      np.zeros((17, 2)), np.full(17, 2), (100, 100))
    assert s.bbox_xyxy == [10.0, 20.0, 40.0, 60.0]
    assert s.box_height == 40.0 and s.area == 1200.0
    assert PM.norm_size(s.bbox_xywh) == 40.0


# ------------------------------------------------------------ 7. PCK calculation
def test_pck_matches_a_hand_computed_case():
    gt = np.zeros((1, 17, 2))
    pred = np.zeros((1, 17, 2))
    norms = np.array([100.0])
    # errors of 1, 6 and 30 px against a norm of 100
    pred[0, 0] = [1.0, 0.0]
    pred[0, 1] = [6.0, 0.0]
    pred[0, 2] = [30.0, 0.0]
    ok05 = PM.pck_per_keypoint(gt, pred, norms, 0.05)[0]
    assert ok05[0] and not ok05[1] and not ok05[2]      # 1<=5, 6>5, 30>5
    ok10 = PM.pck_per_keypoint(gt, pred, norms, 0.10)[0]
    assert ok10[0] and ok10[1] and not ok10[2]          # 1,6 <=10; 30>10
    assert PM.pck_per_keypoint(gt, pred, norms, 0.20)[0][2] is np.False_ or \
        not PM.pck_per_keypoint(gt, pred, norms, 0.20)[0][2]   # 30 > 20
    # exactly on the boundary counts as correct
    pred[0, 3] = [5.0, 0.0]
    assert PM.pck_per_keypoint(gt, pred, norms, 0.05)[0][3]
    s = PM.summarise_pck(gt, pred, norms)
    assert s["persons_evaluated"] == 1 and s["keypoints_evaluated"] == 17
    assert "max(bbox_width, bbox_height)" in s["normalisation"]


def test_pck_normalisation_is_the_documented_one():
    assert PM.PCK_NORMALISATION == \
        "max(bbox_width, bbox_height) of the ground-truth box"
    assert PM.PCK_ALPHAS == (0.05, 0.10, 0.20)
    # a wide lunge box and a tall jump box must normalise by their LONGER side
    assert PM.norm_size([0, 0, 300, 100]) == 300
    assert PM.norm_size([0, 0, 100, 300]) == 300


def test_non_finite_predictions_never_count_as_correct():
    gt = np.zeros((1, 17, 2))
    pred = np.full((1, 17, 2), np.nan)
    ok = PM.pck_per_keypoint(gt, pred, np.array([100.0]), 0.20)
    assert not ok.any()


# ------------------------------------------------- 8. per-keypoint metric calculation
def test_per_keypoint_table_is_complete_and_flags_critical_joints():
    rng = np.random.default_rng(1)
    gt = rng.random((40, 17, 2)) * 200
    pred = gt + rng.normal(0, 2, gt.shape)
    norms = np.full(40, 200.0)
    rows = PM.per_keypoint_table(gt, pred, norms)
    assert len(rows) == 17
    assert [r["keypoint"] for r in rows] == list(PD.COCO17_HYPHEN)
    crit = {r["keypoint"] for r in rows if r["badminton_critical"]}
    for j in ("left-wrist", "right-wrist", "left-elbow", "right-elbow",
              "left-knee", "right-knee", "left-ankle", "right-ankle",
              "left-shoulder", "right-shoulder", "left-hip", "right-hip"):
        assert j in crit, f"{j} must be flagged badminton-critical"
    assert not any(r["badminton_critical"] for r in rows
                   if r["keypoint"] in ("nose", "left-eye", "right-ear"))
    for r in rows:
        assert r["n"] == 40
        for a in PM.PCK_ALPHAS:
            assert 0.0 <= r[f"PCK@{a:.2f}"] <= 1.0


def test_a_single_bad_keypoint_is_not_hidden_by_the_global_average():
    gt = np.zeros((100, 17, 2))
    pred = np.zeros((100, 17, 2))
    pred[:, 9] = [500.0, 0.0]                  # left-wrist catastrophically wrong
    norms = np.full(100, 100.0)
    rows = PM.per_keypoint_table(gt, pred, norms)
    overall = PM.summarise_pck(gt, pred, norms)["PCK@0.10"]
    assert overall > 0.9, "the global metric should still look healthy"
    assert rows[9]["PCK@0.10"] == 0.0, "the broken keypoint must show as 0"


# ------------------------------------------------------------ 9. size bucket assignment
def test_size_bucket_assignment_is_half_open_and_total():
    labels = ("SMALL", "MEDIUM", "LARGE")
    edges = [100.0, 200.0]
    got = PM.bucket_by([0, 99.9, 100.0, 150, 199.9, 200.0, 10_000], edges, labels)
    assert got == ["SMALL", "SMALL", "MEDIUM", "MEDIUM", "MEDIUM", "LARGE", "LARGE"]
    assert set(PM.bucket_by(np.arange(0, 500, 0.5), edges, labels)) == set(labels)
    try:
        PM.bucket_by([1], [1.0, 2.0], ("A", "B"))
        raised = False
    except ValueError:
        raised = True
    assert raised, "label/edge mismatch must be rejected, not silently truncated"


def test_size_bucket_edges_come_from_train_only():
    """Bucket boundaries must not have been shaped by the results they organise."""
    import scripts.eval_pose_accuracy as E
    src = open(E.__file__, encoding="utf-8").read()
    assert 'load_split("train")' in src
    for tag in ("valid", "test"):
        d = _artefact(f"eval_{tag}.json")
        if d is None:
            continue
        meta = d["A_controlled"]["size_buckets"]
        assert meta["source"] == "train split box heights only"
        assert meta["percentiles_used"] == [33, 67]


# ---------------------------------------------------- 10. court-region assignment
def test_court_region_uses_geometry_and_marks_unknown_when_absent():
    """
    Near/far must come from the validated homography. A sample without one is UNKNOWN -
    never inferred from box size, which would make the region and the accuracy it is
    meant to explain the same variable.
    """
    import scripts.eval_pose_accuracy as E
    src = open(E.__file__, encoding="utf-8").read()
    assert "image_to_court" in src
    assert 'region = ["UNKNOWN"] * len(samples)' in src
    assert "6.70" in src, "the net line must be the documented court midpoint"
    d = _artefact("eval_test.json")
    if d is None:
        return
    strata = {r["stratum"] for r in d["A_controlled"].get("by_court_region", [])}
    assert strata <= {"NEAR_COURT", "FAR_COURT", "UNKNOWN"}
    cov = d["A_controlled"].get("court_coverage")
    assert cov and cov["court_invalid"] > 0, (
        "if every image now yields a valid court, the UNKNOWN stratum needs revisiting")


# ------------------------------------------------------- 11. left/right swap detection
def test_left_right_swap_detection_finds_a_planted_swap():
    gt = np.zeros((1, 17, 2))
    gt[0, 9] = [0.0, 0.0]        # left wrist
    gt[0, 10] = [50.0, 0.0]      # right wrist, well separated
    pred = gt.copy()
    norms = np.array([100.0])
    clean = PM.left_right_swaps(gt, pred, norms)
    assert clean["swaps"] == 0
    pred[0, [9, 10]] = gt[0, [10, 9]]          # exchange the two predictions
    swapped = PM.left_right_swaps(gt, pred, norms)
    assert swapped["swaps"] == 1
    assert swapped["evaluated_pairs"] == clean["evaluated_pairs"] == 1


def test_swap_rule_ignores_pairs_the_ground_truth_cannot_separate():
    """A player seen edge-on projects both sides to nearly the same pixel; 'which side
    did it pick' is not a meaningful question there and must not be counted."""
    gt = np.zeros((1, 17, 2))
    gt[0, 9] = [0.0, 0.0]
    gt[0, 10] = [1.0, 0.0]        # 1 px apart against a norm of 100 -> not separable
    pred = gt[:, ::1].copy()
    pred[0, [9, 10]] = gt[0, [10, 9]]
    r = PM.left_right_swaps(gt, pred, np.array([100.0]))
    assert r["evaluated_pairs"] == 0 and r["swaps"] == 0


def test_both_keypoints_merely_wrong_is_not_counted_as_a_swap():
    gt = np.zeros((1, 17, 2))
    gt[0, 9] = [0.0, 0.0]
    gt[0, 10] = [50.0, 0.0]
    pred = gt.copy()
    pred[0, 9] = [400.0, 400.0]     # both far away; the cross fit is not GOOD
    pred[0, 10] = [420.0, 400.0]
    r = PM.left_right_swaps(gt, pred, np.array([100.0]))
    assert r["swaps"] == 0, "gross localisation failure must not be labelled a swap"


def test_side_agnostic_sensitivity_is_marked_as_not_a_headline():
    gt = np.zeros((2, 17, 2))
    gt[:, 9] = [0.0, 0.0]
    gt[:, 10] = [50.0, 0.0]
    pred = gt.copy()
    pred[1, [9, 10]] = gt[1, [10, 9]]
    s = PM.side_agnostic_sensitivity(gt, pred, np.array([100.0, 100.0]))
    assert s["not_a_headline_metric"] is True
    assert s["persons_scored_against_the_mirrored_labels"] >= 1
    assert s["PCK@0.10"] >= PM.summarise_pck(gt, pred,
                                             np.array([100.0, 100.0]))["PCK@0.10"]


# ------------------------------------------------- 12. confidence bucket assignment
def test_confidence_buckets_partition_and_track_accuracy():
    assert PM.CONF_LABELS == ("0.0-0.2", "0.2-0.4", "0.4-0.6", "0.6-0.8", "0.8-1.0")
    assert PM.bucket_by([0.0, 0.19, 0.2, 0.55, 0.8, 1.0],
                        PM.CONF_EDGES, PM.CONF_LABELS) == \
        ["0.0-0.2", "0.0-0.2", "0.2-0.4", "0.4-0.6", "0.8-1.0", "0.8-1.0"]
    # planted: high-confidence keypoints accurate, low-confidence ones not
    rng = np.random.default_rng(3)
    n = 200
    gt = np.zeros((n, 17, 2))
    pred = np.zeros((n, 17, 2))
    conf = np.full((n, 17), 0.9)
    pred[: n // 2] = 60.0                       # far, against a norm of 100
    conf[: n // 2] = 0.1
    c = PM.confidence_calibration(gt, pred, conf, np.full(n, 100.0))
    lo = next(b for b in c["buckets"] if b["bucket"] == "0.0-0.2")
    hi = next(b for b in c["buckets"] if b["bucket"] == "0.8-1.0")
    assert lo["PCK@0.10"] == 0.0 and hi["PCK@0.10"] == 1.0
    assert c["monotonic_increasing"] is True
    assert sum(b["keypoints"] for b in c["buckets"]) == n * 17


def test_measured_calibration_is_monotonic_on_both_splits():
    for tag in ("valid", "test"):
        d = _artefact(f"eval_{tag}.json")
        if d is None:
            continue
        c = d["A_controlled"]["confidence_calibration"]
        acc = [b["PCK@0.10"] for b in c["buckets"] if b["keypoints"]]
        assert acc == sorted(acc), f"{tag} calibration is no longer monotonic: {acc}"


# ------------------------------------------------- 13. checkpoint integrity
def test_evaluation_recorded_an_unchanged_checkpoint():
    for tag in ("valid", "test"):
        d = _artefact(f"eval_{tag}.json")
        if d is None:
            continue
        before = d["checkpoint_sha256_before"]
        after = d["checkpoint_sha256_after"]
        assert before["sha256"] == after["sha256"] == POSE_WEIGHTS_SHA, (
            "the pose weights differ from the benchmarked ones; every accuracy number "
            "refers to a different model")
        assert d["checkpoint_unchanged"] is True
        assert before["revision"] == "a93ac0c67e0b7e2c55287d21d4c460c8f3c54d45"


def test_evaluation_used_the_production_inference_path():
    d = _artefact("eval_test.json")
    if d is None:
        return
    assert "production" in d["inference_parity"]
    m = d["model"]
    assert m["dtype"] == "float16" and m["post_processing_dtype"] == "float32"
    assert m["input_size_hw"] == [256, 192]
    assert m["batch_size"] == 4
    assert m["provenance_allowlist"] == ["detected"]


# ------------------------------------------------------ 14. evaluation reproducibility
def test_metrics_are_deterministic_and_order_independent():
    rng = np.random.default_rng(7)
    gt = rng.random((60, 17, 2)) * 300
    pred = gt + rng.normal(0, 4, gt.shape)
    norms = np.full(60, 300.0)
    a = PM.summarise_pck(gt, pred, norms)
    b = PM.summarise_pck(gt, pred, norms)
    assert a == b
    order = rng.permutation(60)
    c = PM.summarise_pck(gt[order], pred[order], norms[order])
    assert a["PCK@0.10"] == c["PCK@0.10"]
    assert PM.per_keypoint_table(gt, pred, norms) == \
        PM.per_keypoint_table(gt, pred, norms)


def test_bootstrap_is_seeded_and_resamples_clips_not_keypoints():
    v = np.concatenate([np.ones(50), np.zeros(50)])
    g = np.array(["A"] * 50 + ["B"] * 50)
    assert PM.bootstrap_ci(v, g) == PM.bootstrap_ci(v, g)
    lo, hi = PM.bootstrap_ci(v, g)
    # resampling two clips can only ever give 0.0, 0.5 or 1.0 - a keypoint-level
    # bootstrap would give a tight band around 0.5 and hide the real uncertainty
    assert lo == 0.0 and hi == 1.0
    src = open(PM.__file__, encoding="utf-8").read()
    assert "resampling CLIPS rather than keypoints" in src


def test_the_frozen_test_rerun_reproduced_the_first_pass():
    """
    The frozen test was accessed twice: once for the primary numbers, once after adding
    a like-for-like reporting view. That is only defensible if the second pass reproduced
    the first exactly, which is what this asserts.
    """
    first = _artefact("eval_test_firstpass.json")
    second = _artefact("eval_test.json")
    if first is None or second is None:
        return
    for key in ("coco_ap", "overall", "per_keypoint", "left_right"):
        assert first["A_controlled"][key] == second["A_controlled"][key], key
    assert first["B_end_to_end"]["coco_ap"] == second["B_end_to_end"]["coco_ap"]


def test_pure_pose_and_end_to_end_are_reported_separately():
    d = _artefact("eval_test.json")
    if d is None:
        return
    assert "A_controlled" in d and "B_end_to_end" in d
    assert d["A_controlled"]["arm"] == "A_CONTROLLED_GT_BOXES"
    assert d["B_end_to_end"]["arm"] == "B_END_TO_END_DETECTED_BOXES"
    # and the like-for-like view, without which arm B is scored on an easier subset
    sub = d["A_controlled_on_matched_subset"]
    assert sub["coco_ap"]["persons"] == d["B_end_to_end"]["coco_ap"]["persons"]
    att = d["end_to_end_attribution"]
    assert att["detector_missed"] > 0
    assert att["detector_matched"] + att["detector_missed"] == \
        att["gt_persons_evaluated"]


def test_occlusion_is_marked_not_measured_everywhere_it_could_be_claimed():
    for tag in ("valid", "test"):
        d = _artefact(f"eval_{tag}.json")
        if d is None:
            continue
        for arm in ("A_controlled", "B_end_to_end"):
            if arm in d:
                assert "NOT_MEASURED" in d[arm]["occlusion_status"]
                assert "v=2" in d[arm]["occlusion_status"]


if __name__ == "__main__":
    main(dict(globals()), "test_pose_evaluation")
