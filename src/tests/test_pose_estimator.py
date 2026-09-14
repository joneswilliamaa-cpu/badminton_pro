"""
Pose component tests. These load the real ViTPose weights and run on the real GPU.

WHY NOT MOCKS
    Three of the properties under test are properties of the MODEL STACK, not of this
    code: that FP16 inference works while numpy post-processing needs FP32, that the
    processor's inverse affine transform really returns SOURCE pixels, and that the
    result is really 17 keypoints. A mock would assert my own assumptions back at me
    and pass on a day the stack broke. The schema-level and wiring-level rules, which
    do not need a GPU, live in test_pose_integration_contract.py.

The model is loaded once for the whole module - it is ~86 M parameters and reloading it
per test would dominate the runtime.
"""
from __future__ import annotations

import os
import sys

import cv2
import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.components.pose_estimator import (COCO17_KEYPOINT_NAMES,  # noqa: E402
                                           FAIL_INFERENCE, FAIL_INVALID_OUTPUT,
                                           MIN_BOX_SIDE_PX, N_KEYPOINTS, POSE_MEASURED,
                                           POSE_OK, SKIP_DEGENERATE_BOX,
                                           SKIP_PROVENANCE, PoseEstimator, PoseResult,
                                           box_is_usable, xyxy_to_xywh)

_CACHE = {}
VIDEO = os.path.join(HERE, "runs", "smoke.mp4")


def frame():
    if "frame" not in _CACHE:
        cap = cv2.VideoCapture(VIDEO)
        ok, f = cap.read()
        cap.release()
        if not ok:
            raise RuntimeError(f"cannot read {VIDEO}")
        _CACHE["frame"] = f
    return _CACHE["frame"].copy()


def estimator(batch_size=4):
    key = f"est{batch_size}"
    if key not in _CACHE:
        _CACHE[key] = PoseEstimator({"batch_size": batch_size}, "cuda", True)
    return _CACHE[key]


def player_boxes(f, n=4):
    """Boxes at the measured production scale (p50 player height ~200-250 px)."""
    h, w = f.shape[:2]
    b = [[w * .30, h * .25, w * .30 + 110, h * .25 + 245],
         [w * .55, h * .35, w * .55 + 120, h * .35 + 260],
         [w * .20, h * .55, w * .20 + 130, h * .55 + 280],
         [w * .65, h * .15, w * .65 + 100, h * .15 + 200]]
    return b[:n]


# --------------------------------------------------------------- provenance gating
def test_pose_runs_for_detected_provenance():
    f = frame()
    out = estimator().estimate_frame(f, player_boxes(f, 2), ["detected"] * 2)
    assert len(out) == 2
    for r in out:
        assert r.ok, f"detected box produced no pose: {r.status}"
        assert r.status == POSE_OK


def test_pose_skipped_for_predicted_provenance():
    """
    THE production rule. 7-75% of reportable records are Kalman predictions; posing
    them would emit a skeleton for a player the detector never saw this frame.
    """
    f = frame()
    boxes = player_boxes(f, 3)
    out = estimator().estimate_frame(f, boxes, ["detected", "predicted", "predicted"])
    assert out[0].ok
    for r in out[1:]:
        assert not r.ok
        assert r.keypoints is None
        assert r.status == SKIP_PROVENANCE
        assert r.to_record() is None


def test_recovered_is_excluded_by_the_default_allowlist():
    """
    `recovered` is a real low-confidence detection, so this is a judgement call rather
    than a safety property - the default follows the stated rule literally and this
    test pins that default so a change to it has to be deliberate.
    """
    f = frame()
    est = estimator()
    assert est.allowlist == ("detected",)
    out = est.estimate_frame(f, player_boxes(f, 1), ["recovered"])
    assert out[0].status == SKIP_PROVENANCE

    widened = PoseEstimator({"batch_size": 2,
                             "provenance_allowlist": ["detected", "recovered"]},
                            "cuda", True)
    assert widened.eligible("recovered") and widened.eligible("detected")
    assert not widened.eligible("predicted")


# ------------------------------------------------------------------- output shape
def test_exactly_seventeen_finite_coco_keypoints():
    f = frame()
    out = estimator().estimate_frame(f, player_boxes(f, 4), ["detected"] * 4)
    assert len(COCO17_KEYPOINT_NAMES) == N_KEYPOINTS == 17
    assert len(set(COCO17_KEYPOINT_NAMES)) == 17
    for r in out:
        assert r.ok
        assert len(r.keypoints) == 17
        for x, y, c in r.keypoints:
            assert np.isfinite(x) and np.isfinite(y) and np.isfinite(c)
            assert 0.0 <= c <= 1.0, f"confidence out of range: {c}"
        rec = r.to_record()
        assert len(rec["keypoints"]) == 17
        assert rec["source"] == POSE_MEASURED
        assert set(rec["keypoints"][0]) == {"x", "y", "confidence"}


# ---------------------------------------------------------------- FP16 / FP32 seam
def test_fp16_inference_with_fp32_post_processing():
    """
    REGRESSION for the exact failure found during the STEP 1 probe: the HF
    post-processor is numpy-based and raises

        RuntimeError: array type dtype('float16') not supported

    when handed FP16 heatmaps. The fix must be a cast at the post-processing boundary,
    NOT disabling FP16 for the model - so this asserts both halves: the model really is
    FP16, and the heatmaps handed to numpy really are FP32.
    """
    import torch
    from transformers.models.vitpose.modeling_vitpose import VitPoseEstimatorOutput

    est = estimator()
    assert est.fp16 is True
    assert next(est.model.parameters()).dtype == torch.float16, "model is not FP16"

    f = frame()
    boxes = [xyxy_to_xywh(b) for b in player_boxes(f, 1)]
    rgb = cv2.cvtColor(f, cv2.COLOR_BGR2RGB)

    heat = est._forward(rgb, boxes)
    assert heat.dtype == torch.float32, "heatmaps were not cast to FP32"

    # the raw FP16 path must still be broken - if this ever stops raising, the cast is
    # no longer load-bearing and this test should be revisited rather than deleted
    inputs = est.processor(rgb, boxes=[boxes], return_tensors="pt")
    with torch.inference_mode():
        raw = est.model(pixel_values=inputs["pixel_values"].cuda().half())
    assert raw.heatmaps.dtype == torch.float16
    try:
        est.processor.post_process_pose_estimation(
            VitPoseEstimatorOutput(loss=None, heatmaps=raw.heatmaps), boxes=[boxes])
        raised = False
    except Exception:                                        # noqa: BLE001
        raised = True
    assert raised, "FP16 post-processing no longer fails; the FP32 cast may be dead code"

    # and the guarded path produces a real result
    out = est.estimate_frame(f, player_boxes(f, 1), ["detected"])
    assert out[0].ok and len(out[0].keypoints) == 17


# ------------------------------------------------------------- coordinate contract
def test_keypoints_are_in_source_image_coordinates():
    """
    Verified by TRANSLATION EQUIVARIANCE rather than by eyeballing plausible numbers.

    The same pixels, moved by a known offset with the box moved to match, must produce
    keypoints moved by that same offset. A result reported in crop space, or in a
    256x192 model space, or with the affine inverse applied wrongly, cannot satisfy
    this. It also confirms nothing is silently clamped to the frame.
    """
    f = frame()
    h, w = f.shape[:2]
    box = player_boxes(f, 1)[0]
    est = estimator()

    a = est.estimate_frame(f, [box], ["detected"])[0]
    assert a.ok

    dx, dy = 60, -40
    shifted = cv2.warpAffine(f, np.float32([[1, 0, dx], [0, 1, dy]]), (w, h))
    box2 = [box[0] + dx, box[1] + dy, box[2] + dx, box[3] + dy]
    b = est.estimate_frame(shifted, [box2], ["detected"])[0]
    assert b.ok

    A = np.array([(x, y) for x, y, _ in a.keypoints])
    B = np.array([(x, y) for x, y, _ in b.keypoints])
    residual = np.abs(B - A - np.array([dx, dy])).max()
    # sub-pixel: the only sources of error are the warp's interpolation and the
    # heatmap argmax quantisation
    assert residual < 2.0, f"keypoints are not source-space equivariant: {residual} px"

    # and they land on the player, not somewhere else in the frame
    inside = ((A[:, 0] >= box[0] - 40) & (A[:, 0] <= box[2] + 40)
              & (A[:, 1] >= box[1] - 40) & (A[:, 1] <= box[3] + 40)).sum()
    assert inside >= 15, f"only {inside}/17 keypoints fall near their own box"


# ----------------------------------------------------------------- batch behaviour
def test_batch_sizes_1_2_4_8_all_produce_complete_output():
    f = frame()
    boxes = player_boxes(f, 4)
    for bs in (1, 2, 4, 8):
        est = estimator(bs)
        assert est.batch_size == bs
        out = est.estimate_frame(f, boxes, ["detected"] * 4)
        assert len(out) == 4 and all(r.ok for r in out)
        for r in out:
            assert len(r.keypoints) == 17
            assert all(np.isfinite(v) for k in r.keypoints for v in k)


def test_chunking_is_exact_in_fp32():
    """
    THE test that the batching logic is correct.

    In FP32 the maths is reproducible across GEMM shapes, so splitting N crops into
    chunks of 1, 4 or 8 must give bit-comparable results. If the chunking mis-sliced or
    mis-concatenated the batch, this is where it would show - as a large, structural
    disagreement rather than a numerical one.
    """
    f = frame()
    boxes = player_boxes(f, 4)
    ref = None
    for bs in (1, 4, 8):
        est = PoseEstimator({"batch_size": bs}, "cuda", False)
        got = np.array([[x, y] for r in est.estimate_frame(f, boxes, ["detected"] * 4)
                        for x, y, _ in r.keypoints])
        if ref is None:
            ref = got
        else:
            assert np.abs(got - ref).max() < 0.01, \
                f"fp32 batch {bs} disagrees with batch 1 - chunking is wrong"


def test_each_configuration_is_deterministic():
    """Same input, same config, same answer - exactly, not approximately."""
    f = frame()
    boxes = player_boxes(f, 4)
    for bs in (1, 4):
        est = estimator(bs)
        a = np.array([[x, y] for r in est.estimate_frame(f, boxes, ["detected"] * 4)
                      for x, y, _ in r.keypoints])
        b = np.array([[x, y] for r in est.estimate_frame(f, boxes, ["detected"] * 4)
                      for x, y, _ in r.keypoints])
        assert np.array_equal(a, b), f"batch {bs} is not reproducible run-to-run"


def test_fp16_batch_variance_is_small_and_confined():
    """
    MEASURED, not assumed: in FP16 batch size DOES perturb the output slightly.

    cuBLAS picks different kernels for different batch shapes, and where two heatmap
    peaks are nearly tied the argmax can resolve the other way - which moves that one
    keypoint by a lot while everything else moves by a fraction of a pixel. FP32 shows
    none of this (see test_chunking_is_exact_in_fp32), so it is a precision effect and
    not a chunking bug.

    The bounds here are loose enough to survive kernel-selection changes and tight
    enough that a genuine chunking regression - which would move nearly every keypoint -
    still fails. `outputs/pose_benchmark/batch_invariance.json` carries the measurement
    on real player crops.
    """
    f = frame()
    boxes = player_boxes(f, 4)
    ref = np.array([[x, y] for r in estimator(1).estimate_frame(f, boxes,
                                                                ["detected"] * 4)
                    for x, y, _ in r.keypoints])
    for bs in (2, 4, 8):
        got = np.array([[x, y] for r in estimator(bs).estimate_frame(f, boxes,
                                                                     ["detected"] * 4)
                        for x, y, _ in r.keypoints])
        d = np.linalg.norm(got - ref, axis=1)
        assert np.median(d) < 0.5, \
            f"fp16 batch {bs} median displacement {np.median(d):.3f} px is too large " \
            f"to be kernel noise - suspect the chunking"
        assert (d > 2.0).mean() < 0.05, \
            f"fp16 batch {bs} moved {(d > 2.0).mean():.1%} of keypoints by >2 px"


def test_fewer_players_than_batch_size():
    """2 players at batch 4 must yield exactly 2 results - no padding, no phantoms."""
    f = frame()
    for n in (0, 1, 2, 3):
        out = estimator(8).estimate_frame(f, player_boxes(f, n), ["detected"] * n)
        assert len(out) == n, f"{n} boxes produced {len(out)} results"
        assert all(r.ok for r in out)


def test_more_players_than_batch_size_is_chunked_not_truncated():
    f = frame()
    boxes = player_boxes(f, 4)
    out = estimator(1).estimate_frame(f, boxes, ["detected"] * 4)
    assert len(out) == 4 and all(r.ok for r in out)


# ------------------------------------------------------------- failure containment
def test_degenerate_box_does_not_kill_the_frame():
    """
    A zero-area box makes box_to_center_and_scale produce scale 0, which turns the
    inverse transform into NaN. That must cost one pose, not the frame.
    """
    f = frame()
    good = player_boxes(f, 2)
    boxes = [good[0], [10.0, 10.0, 10.0, 10.0], good[1], [5.0, 5.0, 5.5, 400.0]]
    out = estimator().estimate_frame(f, boxes, ["detected"] * 4)
    assert len(out) == 4
    assert out[0].ok and out[2].ok, "a bad neighbour destroyed a valid player's pose"
    assert out[1].status == SKIP_DEGENERATE_BOX and out[1].keypoints is None
    assert out[3].status == SKIP_DEGENERATE_BOX


def test_box_validity_rules():
    wh = (1280, 720)
    assert box_is_usable([10, 10, 110, 300], wh)
    assert box_is_usable([-50, -20, 60, 300], wh)          # partly outside: croppable
    assert not box_is_usable([10, 10, 10, 300], wh)        # zero width
    assert not box_is_usable([10, 300, 110, 10], wh)       # inverted
    assert not box_is_usable([float("nan"), 1, 100, 200], wh)
    assert not box_is_usable([float("inf"), 1, 100, 200], wh)
    assert not box_is_usable([1300, 10, 1400, 300], wh)    # entirely right of frame
    assert not box_is_usable([10, 800, 110, 900], wh)      # entirely below frame
    assert not box_is_usable([10, 10, 10 + MIN_BOX_SIDE_PX / 2, 300], wh)
    assert not box_is_usable(None, wh)
    assert not box_is_usable([1, 2, 3], wh)


def test_inference_failure_degrades_only_this_frame():
    """A throwing model must produce nulls, not propagate and end the video."""
    f = frame()
    est = PoseEstimator({"batch_size": 4}, "cuda", True)
    boom = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("CUDA go boom"))  # noqa: E731
    real, est._forward = est._forward, boom
    try:
        out = est.estimate_frame(f, player_boxes(f, 3), ["detected"] * 3)
    finally:
        est._forward = real
    assert len(out) == 3
    assert all((not r.ok) and r.status == FAIL_INFERENCE and r.to_record() is None
               for r in out)
    # and it recovers on the very next frame
    ok = est.estimate_frame(f, player_boxes(f, 2), ["detected"] * 2)
    assert all(r.ok for r in ok)


def test_non_finite_model_output_becomes_null_not_a_repaired_pose():
    f = frame()
    est = PoseEstimator({"batch_size": 4}, "cuda", True)
    import torch

    def nan_post(heat, boxes):
        n = len(boxes)
        return [{"keypoints": torch.full((17, 2), float("nan")),
                 "scores": torch.zeros(17)} for _ in range(n)]

    real, est._post_process = est._post_process, nan_post
    try:
        out = est.estimate_frame(f, player_boxes(f, 2), ["detected"] * 2)
    finally:
        est._post_process = real
    assert all(r.keypoints is None and r.status == FAIL_INVALID_OUTPUT for r in out)


def test_wrong_keypoint_count_is_rejected():
    f = frame()
    est = PoseEstimator({"batch_size": 4}, "cuda", True)
    import torch

    def short_post(heat, boxes):
        return [{"keypoints": torch.zeros((13, 2)), "scores": torch.zeros(13)}
                for _ in boxes]

    real, est._post_process = est._post_process, short_post
    try:
        out = est.estimate_frame(f, player_boxes(f, 1), ["detected"])
    finally:
        est._post_process = real
    assert out[0].keypoints is None and out[0].status == FAIL_INVALID_OUTPUT


def test_result_count_mismatch_discards_rather_than_misassigns():
    """
    If the model returns a different number of results than boxes sent, positional
    assignment could hand one player another player's body. Discarding is the only
    safe response, and it must be a null pose - never a shuffled one.
    """
    f = frame()
    est = PoseEstimator({"batch_size": 4}, "cuda", True)
    real = est._post_process
    est._post_process = lambda heat, boxes: real(heat, boxes)[:1]
    try:
        out = est.estimate_frame(f, player_boxes(f, 3), ["detected"] * 3)
    finally:
        est._post_process = real
    assert all(r.keypoints is None and r.status == FAIL_INVALID_OUTPUT for r in out)


def test_no_stale_pose_carried_into_the_next_frame():
    """
    The estimator holds no pose state. A frame that fails must yield null, never the
    previous frame's skeleton - a carried-forward pose presented as `measured` would be
    a fabricated observation.
    """
    f = frame()
    est = PoseEstimator({"batch_size": 4}, "cuda", True)
    first = est.estimate_frame(f, player_boxes(f, 2), ["detected"] * 2)
    assert all(r.ok for r in first)
    kept = [list(r.keypoints) for r in first]

    second = est.estimate_frame(f, [[1.0, 1.0, 1.2, 1.2]] * 2, ["detected"] * 2)
    assert all(r.keypoints is None for r in second)
    third = est.estimate_frame(f, player_boxes(f, 2), ["predicted"] * 2)
    assert all(r.keypoints is None for r in third)

    # nothing anywhere on the component is holding the earlier keypoints
    blob = repr(est.__dict__)
    assert "keypoints" not in blob
    assert str(round(kept[0][0][0], 2)) not in blob


def test_index_alignment_is_preserved_through_mixed_eligibility():
    """
    out[i] must belong to boxes[i] even when the batch that reached the model skipped
    entries. This is the property that stops one player being given another's pose.
    """
    f = frame()
    boxes4 = player_boxes(f, 4)
    provs = ["predicted", "detected", "predicted", "detected"]
    est = estimator()
    mixed = est.estimate_frame(f, boxes4, provs)
    assert [r.status for r in mixed] == [SKIP_PROVENANCE, POSE_OK,
                                         SKIP_PROVENANCE, POSE_OK]
    # the same two boxes posed alone must give the same answers
    alone = est.estimate_frame(f, [boxes4[1], boxes4[3]], ["detected"] * 2)
    for got, want in ((mixed[1], alone[0]), (mixed[3], alone[1])):
        a = np.array([[x, y] for x, y, _ in got.keypoints])
        b = np.array([[x, y] for x, y, _ in want.keypoints])
        assert np.abs(a - b).max() < 1e-6


def test_estimator_never_proposes_a_box():
    """It is not a detector: no output slot can exist without an input box."""
    f = frame()
    est = estimator()
    assert est.meta["uses_own_person_detector"] is False
    assert est.estimate_frame(f, [], []) == []
    for n in (1, 2, 3, 4):
        assert len(est.estimate_frame(f, player_boxes(f, n), ["detected"] * n)) == n


def test_mismatched_boxes_and_provenances_is_a_hard_error():
    """Silently zipping to the shorter list would misassign every pose after the gap."""
    f = frame()
    try:
        estimator().estimate_frame(f, player_boxes(f, 3), ["detected", "detected"])
        raised = False
    except ValueError:
        raised = True
    assert raised


def test_pose_result_record_shape():
    r = PoseResult([(1.0, 2.0, 0.5)] * 17, POSE_OK, "m")
    rec = r.to_record()
    assert rec["source"] == POSE_MEASURED and rec["model"] == "m"
    assert len(rec["keypoints"]) == 17
    assert PoseResult(None, SKIP_PROVENANCE, "m").to_record() is None


def test_stats_report_both_coverage_denominators():
    est = PoseEstimator({"batch_size": 4}, "cuda", True)
    f = frame()
    est.estimate_frame(f, player_boxes(f, 4), ["detected", "detected",
                                               "predicted", "predicted"])
    s = est.stats()
    assert s["records_seen"] == 4 and s["pose_ok"] == 2 and s["pose_attempted"] == 2
    assert s["coverage_over_all_records"] == 0.5
    assert s["coverage_over_attempted"] == 1.0


if __name__ == "__main__":
    from _runner import main
    main(dict(globals()), "test_pose_estimator")
