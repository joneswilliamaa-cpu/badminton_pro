"""
Tests for the shuttle detector improvement work.

    ../.venv313/Scripts/python.exe src/tests/test_shuttle_improvement.py

Two jobs. The first is the ordinary one: the new analysis code is correct. The second
matters more here - the guards that stop this work from fooling itself. The baseline
checkpoint must be untouched, hard negatives must never come from an evaluation split,
false-positive categories must never be invented automatically, and the promotion criteria
must have been written before any candidate existed.
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import shuttle_improvement as SI                                     # noqa: E402
from small_shuttle_audit import sha256                               # noqa: E402

FROZEN_SHA = "f26ba4eb87d5a1f44728396a0f324e3c351c8f7f06b58b0287ed7ce5484f92f2"
OUT = SI.OUT


def _has(name):
    return os.path.exists(os.path.join(OUT, name))


# ---------------------------------------------------------------- baseline integrity
def test_baseline_checkpoint_sha256_unchanged():
    assert os.path.exists(SI.CKPT), "the baseline checkpoint is missing"
    assert sha256(SI.CKPT) == FROZEN_SHA
    assert SI.verify_baseline() == FROZEN_SHA


def test_verify_baseline_refuses_a_changed_checkpoint():
    """The guard has to actually fire, or it is decoration."""
    real = SI.FROZEN_SHA
    try:
        SI.FROZEN_SHA = "0" * 64
        try:
            SI.verify_baseline()
            raise AssertionError("verify_baseline accepted a mismatched hash")
        except SystemExit as e:
            assert "CHANGED" in str(e)
    finally:
        SI.FROZEN_SHA = real
    assert SI.verify_baseline() == FROZEN_SHA


def test_candidate_never_writes_into_the_baseline_directory():
    import train_shuttle_targeted as T
    base_dir = os.path.abspath(os.path.dirname(SI.CKPT))
    for arm, (_data, out) in T.ARMS.items():
        assert os.path.abspath(os.path.join(HERE, out)) != base_dir, arm
    src = open(T.__file__, encoding="utf-8").read()
    assert "refusing to write into the baseline checkpoint directory" in src
    assert "pretrain_weights=CKPT" in src


def test_both_training_arms_share_one_schedule():
    """The control exists to isolate data from extra training. If the two arms could run
    different schedules, it would isolate nothing."""
    import train_shuttle_targeted as T
    assert set(T.ARMS) == {"control", "candidate"}
    assert T.ARMS["control"][0].endswith("shuttle_tiled")
    assert T.ARMS["candidate"][0].endswith("shuttle_targeted")
    src = open(T.__file__, encoding="utf-8").read()
    # exactly one schedule dict, referenced by both arms
    assert src.count("SCHEDULE = {") == 1
    assert T.SCHEDULE["epochs"] >= 1 and T.SCHEDULE["seed"] == 20260823
    assert T.SCHEDULE["run_test"] is False, "training must not touch the frozen test split"


def test_production_configuration_unchanged():
    m = SI.baseline_manifest(write=False)
    c = m["production_config"]
    assert c["threshold"] == 0.55 == c["threshold_source_of_truth"]
    assert (c["tile"], c["overlap"], c["tiles_per_frame"]) == (256, 64, 9)
    assert c["model_resolution"] == 1024 and c["num_queries"] == 10
    assert c["nms_iou"] == 0.45 and c["keep_best_only"] is True
    assert c["temporal_filter_enabled"] is False
    assert c["magnification"] == 4.0
    assert m["checkpoint"]["sha256"] == FROZEN_SHA
    assert m["checkpoint"]["must_not_be_overwritten"] is True


def test_baseline_manifest_records_a_reproducible_evaluation_set():
    import hashlib
    m = SI.baseline_manifest(write=False)
    e = m["evaluation"]
    assert e["frames"] == 1926
    p = os.path.join(OUT, "frozen_test_frame_ids.txt")
    if os.path.exists(p):
        ids = open(p, encoding="utf-8").read().split("\n")
        assert len(ids) == 1926
        assert hashlib.sha256("\n".join(ids).encode()).hexdigest() == e["frame_ids_sha256"]
    assert all(v for v in m["dataset_manifest_hashes"].values())


# ------------------------------------------------------------------- classification
def test_gt_outcome_classification_is_ordered_and_total():
    f = SI.classify_gt
    # degenerate beats everything
    assert f(1, 8.0, 10.0, 0.5, 0.25) == "INVALID_OR_UNCERTAIN"
    assert f(None, 8.0, 99.0, 0.5, 0.25) == "INVALID_OR_UNCERTAIN"
    assert f(1, 8.0, 10.0, 3.0, 40.0) == "DETECTED_TOP1"
    assert f(2, 8.0, 10.0, 3.0, 40.0) == "DETECTED_LOWER_RANK"
    assert f(7, 8.0, 10.0, 3.0, 40.0) == "DETECTED_LOWER_RANK"
    # size is checked before clutter: a 3px shuttle is below the resolution floor
    # regardless of what is behind it
    assert f(None, 3.0, 99.0, 2.0, 9.0) == "FALSE_NEGATIVE_SMALL"
    assert f(None, 8.0, 99.0, 3.0, 40.0) == "FALSE_NEGATIVE_CLUTTER"
    assert f(None, 8.0, 10.0, 3.0, 40.0) == "FALSE_NEGATIVE_OTHER"
    assert f(None, 8.0, None, 3.0, 40.0) == "FALSE_NEGATIVE_OTHER"
    # every result is one of the declared categories
    for rank in (None, 1, 2):
        for d in (0.5, 3.0, 6.0, 20.0):
            for c in (None, 5.0, 99.0):
                assert f(rank, d, c, d / 1.5, d * d) in SI.FN_CATEGORIES


def test_false_positive_categories_are_never_invented_automatically():
    """The brief allows UNKNOWN and forbids guessing. Nothing in the mining path may
    assign a named category."""
    src = open(SI.__file__, encoding="utf-8").read()
    assert '"fp_category": "UNKNOWN"' in src
    for cat in SI.FP_CATEGORIES:
        if cat == "UNKNOWN":
            continue
        # a named category may appear in the CATEGORIES tuple and in prose, but must
        # never be assigned to a record in this module
        assert f'"fp_category": "{cat}"' not in src, cat
    if _has("failure_summary.json"):
        with open(os.path.join(OUT, "failure_summary.json"), encoding="utf-8") as f:
            s = json.load(f)
        assert set(s["fp_category_counts"]) <= {"UNKNOWN"}


def test_clutter_bands_partition_the_range():
    assert SI.clutter_band(None) == "UNKNOWN"
    assert SI.clutter_band(0.0) == "low"
    assert SI.clutter_band(SI.CLUTTER_MED - 1e-9) == "low"
    assert SI.clutter_band(SI.CLUTTER_MED) == "medium"
    assert SI.clutter_band(SI.CLUTTER_HIGH - 1e-9) == "medium"
    assert SI.clutter_band(SI.CLUTTER_HIGH) == "high"
    assert SI.clutter_band(1e6) == "high"
    seen = {SI.clutter_band(v) for v in np.arange(0, 200, 0.25)}
    assert seen == {"low", "medium", "high"}


# ------------------------------------------------------------- duplicate detection
def test_hamming_matrix_matches_a_brute_force_reference():
    rng = np.random.default_rng(0)
    a = rng.integers(0, 256, size=(7, 4), dtype=np.uint8)
    b = rng.integers(0, 256, size=(11, 4), dtype=np.uint8)
    best, arg = SI.hamming_matrix(a, b, chunk=3)
    for i in range(len(a)):
        d = [sum(bin(int(p) ^ int(q)).count("1") for p, q in zip(a[i], b[j]))
             for j in range(len(b))]
        assert best[i] == min(d)
        assert d[arg[i]] == min(d)


def test_hamming_matrix_finds_an_exact_copy():
    rng = np.random.default_rng(1)
    b = rng.integers(0, 256, size=(20, 32), dtype=np.uint8)
    a = b[[3, 17]].copy()
    best, arg = SI.hamming_matrix(a, b)
    assert list(best) == [0, 0]
    assert list(arg) == [3, 17]


def test_phash_is_deterministic_and_not_degenerate(tmp=None):
    import cv2
    import tempfile
    rng = np.random.default_rng(2)
    with tempfile.TemporaryDirectory() as d:
        p1 = os.path.join(d, "a.png")
        p2 = os.path.join(d, "b.png")
        img = rng.integers(0, 255, size=(640, 640), dtype=np.uint8)
        cv2.imwrite(p1, img)
        cv2.imwrite(p2, np.roll(img, 200, axis=1))
        h1a, h1b, h2 = SI.phash(p1), SI.phash(p1), SI.phash(p2)
        assert np.array_equal(h1a, h1b), "phash must be deterministic"
        assert len(h1a) == 32, "16x16 dHash packs to 32 bytes"
        # a genuinely different image must be far away
        d12 = SI.hamming_matrix(np.array([h1a]), np.array([h2]))[0][0]
        assert d12 > 40, d12
        # and a flat image must not silently produce an all-zero hash that collides
        flat = os.path.join(d, "flat.png")
        cv2.imwrite(flat, np.full((640, 640), 128, np.uint8))
        assert SI.phash(flat) is not None
    assert SI.phash(os.path.join("does", "not", "exist.png")) is None


def test_leakage_duplicate_rule_uses_pixels_not_only_a_hash():
    """The hash proposes; pixels decide. A 0-bit hash distance was measured on pairs that
    were NOT duplicates, so the rule must not stop at the hash."""
    import shuttle_leakage_verify as LV
    src = open(LV.__file__, encoding="utf-8").read()
    assert "pixel_mae" in src and "share_pixels_over_8" in src
    assert LV.DUP_MAE > 0 and 0 < LV.DUP_PIXEL_SHARE < 1
    if _has("leakage_verification.json"):
        with open(os.path.join(OUT, "leakage_verification.json"), encoding="utf-8") as f:
            v = json.load(f)
        bands = {b["hamming_band"]: b for b in v["mae_by_hamming_band"]}
        # the calibration that justifies the cut must be present in the record
        assert "0-0" in bands and "25-999" in bands
        assert bands["25-999"]["median_pixel_mae"] > bands["0-0"]["median_pixel_mae"] * 5


# ------------------------------------------------------------------ targeted dataset
def test_hard_negatives_come_from_train_only():
    import build_shuttle_targeted as B
    src = open(B.__file__, encoding="utf-8").read()
    assert 'os.path.join(MERGED, "train")' in src
    assert "TRAIN split only" in src
    if _has("hard_negatives_summary.json"):
        with open(os.path.join(OUT, "hard_negatives_summary.json"), encoding="utf-8") as f:
            s = json.load(f)
        assert s["source"].startswith("TRAIN split only")
        assert s["checkpoint_sha256"] == FROZEN_SHA
    if _has("hard_negative_candidates.csv"):
        import csv
        with open(os.path.join(OUT, "hard_negative_candidates.csv"),
                  encoding="utf-8") as f:
            names = {r["file_name"] for r in csv.DictReader(f)}
        train_dir = os.path.join(SI.MERGED, "train")
        missing = [n for n in list(names)[:200]
                   if not os.path.exists(os.path.join(train_dir, n))]
        assert not missing, f"hard negatives not found in train/: {missing[:3]}"


def test_targeted_build_holds_the_tiling_geometry_fixed():
    import build_shuttle_targeted as B
    from build_shuttle_tiles import MIN_VISIBLE, OVERLAP, TILE
    assert (B.TILE, B.OVERLAP, B.MIN_VISIBLE) == (TILE, OVERLAP, MIN_VISIBLE)
    assert (TILE, OVERLAP) == (256, 64)
    assert B.TARGET.replace("\\", "/").endswith("rfdetr_data/shuttle_targeted")
    assert os.path.abspath(B.TARGET) != os.path.abspath(SI.TILED)


def test_targeted_build_rebuilds_valid_and_test_unchanged():
    """Only the training arm may differ. If valid or test were rebalanced too, the two
    models would be scored on different data."""
    import build_shuttle_targeted as B
    src = open(B.__file__, encoding="utf-8").read()
    assert "valid and test are rebuilt UNCHANGED" in src
    assert "random.Random(20260807)" in src, "must reuse the original negative-sampling seed"


def test_targeted_manifest_records_every_change():
    if not _has("targeted_dataset_manifest.json"):
        return
    with open(os.path.join(OUT, "targeted_dataset_manifest.json"), encoding="utf-8") as f:
        m = json.load(f)
    c = m["changes"]
    for k in ("train_frames_removed_as_leaked_twins", "base_positive_tiles",
              "high_clutter_tiles_duplicated", "small_4_to_5px_tiles_duplicated",
              "contaminated_empty_tiles_excluded", "hard_negative_tiles_used",
              "negative_to_positive_ratio"):
        assert k in c, k
    assert c["negative_to_positive_ratio"] == 0.35, (
        "the positive/negative prior must match the baseline, or it becomes a second "
        "uncontrolled variable")
    assert m["splits"]["valid"]["tiles"] > 0 and m["splits"]["test"]["tiles"] > 0


# ---------------------------------------------------------------------- evaluation
def test_evaluation_uses_the_production_path_constants():
    import eval_shuttle_candidate as E
    from shuttle_candidate_audit import IOU_MATCH, NMS_IOU, PROD_THRESHOLD
    assert E.PROD_THRESHOLD == 0.55 and E.IOU_MATCH == 0.5
    assert PROD_THRESHOLD == 0.55 and NMS_IOU == 0.45
    src = open(E.__file__, encoding="utf-8").read()
    assert "detect_frame(model, rgb, threshold)" in src
    assert set(E.MODELS) == {"baseline", "control", "candidate",
                             "control_lastema", "candidate_lastema"}
    assert E.MODELS["baseline"] == SI.CKPT
    # control and candidate must resolve to the SAME checkpoint kind, or the two arms
    # would be compared across different selection rules
    assert (os.path.basename(E.MODELS["control"])
            == os.path.basename(E.MODELS["candidate"]))
    assert (os.path.basename(E.MODELS["control_lastema"])
            == os.path.basename(E.MODELS["candidate_lastema"]))


def test_candidate_weights_actually_differ_from_baseline():
    """
    The failure mode this exists for actually happened. rfdetr's
    `checkpoint_best_total.pth` on a fine-tune of an already-converged model is
    BIT-IDENTICAL to the initialisation, because the initial evaluation is never beaten.
    Evaluating it compared three copies of the baseline and produced three identical
    metric tables - which reads exactly like a legitimate "targeted data changed nothing"
    result. It is not; it is a plumbing bug, and it must fail loudly.
    """
    import eval_shuttle_candidate as E
    assert set(E.CHECKPOINT_VARIANTS) == {"reg", "lastema"}
    assert E.CHECKPOINT_VARIANTS["reg"] == "checkpoint_best_regular.pth"
    assert E.CHECKPOINT_VARIANTS["lastema"] == "last_ema.pth"
    for trap in ("checkpoint_best_total.pth", "checkpoint_best_ema.pth"):
        assert trap not in E.CHECKPOINT_VARIANTS.values(), trap
    src = open(E.__file__, encoding="utf-8").read()
    assert "has weights BIT-IDENTICAL to the" in src, "the runtime guard was removed"

    base = E.MODELS["baseline"]
    for name in ("control", "candidate", "control_lastema", "candidate_lastema"):
        p = E.MODELS[name]
        if not os.path.exists(p):
            continue
        assert E.weights_digest(p) != E.weights_digest(base), (
            f"{name} carries the baseline's weights")


def test_evaluation_size_bands_partition_without_overlap():
    import eval_shuttle_candidate as E
    edges = E.SIZE_BANDS
    for (_n1, _l1, h1), (_n2, l2, _h2) in zip(edges, edges[1:]):
        assert h1 == l2, "bands must be contiguous"
    assert edges[0][1] == 0.0 and edges[-1][2] > 1e8
    for d in (0.0, 3.9, 4.0, 5.99, 6.0, 10.99, 11.0, 500.0):
        hits = [n for n, lo, hi in edges if lo <= d < hi]
        assert len(hits) == 1, (d, hits)


def test_scoring_is_order_independent_and_counts_each_gt_once():
    import eval_shuttle_candidate as E
    rows = [{"file_name": f"f{i}.jpg", "gt_index": 0, "diameter": 5.0 + i % 7,
             "size_bucket": "6-8px", "detected": i % 3 != 0, "emitted": i % 3 != 0,
             "score": 0.6, "response": "DETECTED" if i % 3 else "NO_RESPONSE",
             "clutter": 30.0, "clutter_band": "medium", "clip": "c",
             "model": "m", "split": "valid"} for i in range(120)]
    frames = [{"file_name": f"f{i}.jpg", "gt": 1, "candidates": 1,
               "emitted_fp": int(i % 10 == 0)} for i in range(120)]
    a = E.score(rows, frames, "ALL")
    b = E.score(list(reversed(rows)), list(reversed(frames)), "ALL")
    assert a == b
    assert a["n"] == 120 and a["frames"] == 120
    # score() rounds to 4 dp, so compare at that precision
    assert abs(a["detector_candidate_recall"]
               - sum(r["detected"] for r in rows) / 120) < 1e-4
    assert E.score([], [], "EMPTY")["n"] == 0


def test_baseline_no_response_group_is_defined_from_the_baseline():
    """The sharpest targeted metric is recall on the instances the BASELINE could not see.
    It must be defined from the baseline's own output, not the candidate's."""
    import eval_shuttle_candidate as E
    src = open(E.__file__, encoding="utf-8").read()
    assert 'load_rows("baseline", split)' in src
    assert 'x["response"] == "NO_RESPONSE"' in src
    assert "BASELINE_NO_RESPONSE_GROUP" in src


# ------------------------------------------------------------- methodology guards
def test_promotion_criteria_were_locked_before_any_candidate_existed():
    p = os.path.join(OUT, "promotion_criteria.json")
    assert os.path.exists(p), "STEP 10 requires criteria written in advance"
    with open(p, encoding="utf-8") as f:
        c = json.load(f)
    assert "locked_before" in c and "no candidate" in c["locked_before"].lower()
    ids = {x["id"] for x in c["criteria"]}
    assert {"C1_RECALL", "C2_PRECISION", "C3_FALSE_POSITIVES", "C4_UNSEEN_ROBUSTNESS",
            "C5_LATENCY", "C6_VRAM", "C7_PIPELINE_REGRESSION"} <= ids
    assert set(c["outcomes"]) == {"PROMOTE_TO_PRODUCTION", "CONDITIONALLY_READY",
                                  "NEEDS_IMPROVEMENT", "DO_NOT_SHIP"}
    assert any("CONTROL model is trained" in s for s in c["commitments"])
    assert c["decision_split"]["frozen_test"].startswith("ONE pass")


def test_collection_spec_sizes_every_ask_from_a_measurement():
    p = os.path.join(OUT, "collection_spec.md")
    assert os.path.exists(p)
    t = open(p, encoding="utf-8").read()
    assert "exposure ratio" in t
    assert "0.644" in t and "0.576" in t          # the two driving ratios
    assert "Do NOT collect below 4 px" in t       # the measured floor
    assert "UNKNOWN" in t                          # venue/camera honestly unmeasurable
    # the brief forbids a round arbitrary target
    assert "10,000 images" not in t.replace("10,000 image", "10,000 images")


def test_failure_records_cover_every_ground_truth_instance():
    if not _has("failure_summary_test.json"):
        return
    with open(os.path.join(OUT, "failure_summary_test.json"), encoding="utf-8") as f:
        s = json.load(f)
    assert s["ground_truth_instances"] == 1853
    assert sum(s["outcome_counts"].values()) == 1853
    assert abs(sum(s["outcome_shares"].values()) - 1.0) < 1e-3
    assert set(s["outcome_counts"]) == set(SI.FN_CATEGORIES)
    # the harness must reproduce the declared production numbers
    assert abs(s["recall_top1"] - 0.6087) < 1e-3
    assert abs(s["recall_any_rank"] - 0.6767) < 1e-3
    assert abs(s["false_positives_per_frame"] - 0.243) < 1e-3


if __name__ == "__main__":
    from _runner import main
    main(dict(globals()), "test_shuttle_improvement")
