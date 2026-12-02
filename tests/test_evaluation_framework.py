"""
Known-answer tests for the benchmark framework (evaluation/). Each metric is checked on inputs
whose correct value is worked out by hand in the test, and the recorder's guarantees are
checked directly: no overwrite, no PASS on synthetic data, no target that can be met without
an owner-approved number.
"""
from __future__ import annotations

import json
import math
import os
import sys
import tempfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from evaluation import core as C                                         # noqa: E402
from evaluation.metrics import classification_metrics as CM               # noqa: E402
from evaluation.metrics import detection_metrics as DM                    # noqa: E402
from evaluation.metrics import geometry_metrics as GM                     # noqa: E402
from evaluation.metrics import performance_metrics as PM                  # noqa: E402
from evaluation.metrics import temporal_metrics as TM                     # noqa: E402
from evaluation.metrics import tracking_metrics as TR                     # noqa: E402


def _box(x, y, w=20, h=40):
    return [x, y, x + w, y + h]


# ------------------------------------------------------------------------- detection
def test_01_detection_perfect_and_duplicate_and_miss():
    gts = {"a": [_box(0, 0), _box(100, 0)], "b": [_box(50, 50)]}
    dets = {"a": [{"box": _box(0, 0), "score": .9}, {"box": _box(1, 0), "score": .8}],
            "b": []}
    m = DM.match_at_threshold(gts, dets, conf_min=0.5)
    # one TP, the near-identical second box is a duplicate FP, two GT unmatched
    assert (m["tp"], m["fp"], m["duplicates"], m["fn"]) == (1, 1, 1, 2)
    assert m["precision"] == 0.5 and m["recall"] == pytest.approx(1 / 3)
    perfect = DM.coco_ap(gts, {k: [{"box": b, "score": 1.0} for b in v] for k, v in gts.items()})
    assert perfect["AP50"] == 1.0 and perfect["AP50_95"] == 1.0


def test_02_iou_known_values():
    assert DM.iou([0, 0, 10, 10], [0, 0, 10, 10]) == 1.0
    assert DM.iou([0, 0, 10, 10], [5, 0, 15, 10]) == pytest.approx(50 / 150)
    assert DM.iou([0, 0, 10, 10], [20, 20, 30, 30]) == 0.0


# -------------------------------------------------------------------------- tracking
def _two_objects(frames=10, swap_at=None):
    gt, pr = {}, {}
    for f in range(frames):
        a, b = _box(10 * f, 0), _box(10 * f, 200)
        gt[f] = [(1, a), (2, b)]
        if swap_at is not None and f >= swap_at:
            pr[f] = [(11, b), (12, a)]
        else:
            pr[f] = [(11, a), (12, b)]
    return gt, pr


def test_03_tracking_perfect():
    gt, pr = _two_objects()
    m = TR.all_metrics(gt, pr)
    assert m["MOTA"] == 1.0 and m["IDF1"] == 1.0 and m["id_switches"] == 0
    assert m["HOTA"] == pytest.approx(1.0) and m["fragmentations"] == 0


def test_04_tracking_identity_swap_known_values():
    # the predicted ids swap at frame 5 of 10: two ID switches, MOTA 1 - 2/20, IDF1 0.5,
    # DetA 1 and AssA 1/3 (each pair co-occurs 5 times; 5 / (10 + 10 - 5)), HOTA sqrt(1/3)
    gt, pr = _two_objects(swap_at=5)
    m = TR.all_metrics(gt, pr)
    assert m["id_switches"] == 2
    assert m["MOTA"] == pytest.approx(0.9)
    assert m["IDF1"] == pytest.approx(0.5)
    assert m["DetA"] == pytest.approx(1.0)
    assert m["AssA"] == pytest.approx(1 / 3)
    assert m["HOTA"] == pytest.approx(math.sqrt(1 / 3))


def test_05_tracking_fragmentation_and_misses():
    gt, pr = _two_objects()
    for f in (3, 4):                       # object 1 lost for two frames, then re-acquired
        pr[f] = [x for x in pr[f] if x[0] != 11]
    m = TR.all_metrics(gt, pr)
    assert m["fn"] == 2 and m["fragmentations"] == 1 and m["id_switches"] == 0
    # an extra (false) track is an FP and lowers IDP, not IDR
    gt2, pr2 = _two_objects()
    for f in range(10):
        pr2[f] = pr2[f] + [(99, _box(500, 500))]
    m2 = TR.all_metrics(gt2, pr2)
    assert m2["fp"] == 10 and m2["IDR"] == 1.0 and m2["IDP"] == pytest.approx(20 / 30)


# --------------------------------------------------------------------- classification
def test_06_classification_known_confusion():
    y = ["a", "a", "a", "b", "b", "c"]
    p = ["a", "a", "b", "b", "b", "a"]
    r = CM.classification_report(y, p, ["a", "b", "c"])
    assert r["confusion_matrix"] == [[2, 1, 0], [0, 2, 0], [1, 0, 0]]
    assert r["per_class"]["a"]["precision"] == pytest.approx(2 / 3)
    assert r["per_class"]["a"]["recall"] == pytest.approx(2 / 3)
    assert r["per_class"]["c"]["recall"] == 0.0
    assert r["top1_accuracy"] == pytest.approx(4 / 6)
    assert r["balanced_accuracy"] == pytest.approx((2 / 3 + 1 + 0) / 3)
    assert CM.expected_calibration_error([True, False], [1.0, 1.0]) == pytest.approx(0.5)


# --------------------------------------------------------------------------- temporal
def test_07_event_matching_with_tolerance():
    m = TM.match_events([10, 50, 90], [11, 48, 200], tolerance=3)
    assert (m["tp"], m["fp"], m["fn"]) == (2, 1, 1)
    assert m["mean_abs_error"] == pytest.approx(1.5)
    s = TM.match_segments([(0, 10), (20, 30)], [(0, 9), (40, 50)], tiou_min=0.5)
    assert (s["tp"], s["fp"], s["fn"]) == (1, 1, 1) and s["mean_tiou"] == pytest.approx(0.9)


# --------------------------------------------------------------------------- geometry
def test_08_geometry_projection_and_errors():
    import numpy as np
    H = np.array([[2.0, 0, 10], [0, 2.0, 20], [0, 0, 1]])
    pts = np.array([[0, 0], [1, 1]])
    assert GM.project(H, pts).tolist() == [[10, 20], [12, 22]]
    e = GM.keypoint_errors(np.array([[0, 0], [3, 4]]), np.array([[0, 0], [0, 0]]))
    assert e["mean_px"] == 2.5 and e["median_px"] == 2.5
    assert GM.jitter([np.zeros((2, 2)), np.ones((2, 2))]) == pytest.approx(math.sqrt(2))


# ------------------------------------------------------------------------ performance
def test_09_percentiles_need_enough_samples():
    s = PM.latency_summary(list(range(12)))
    assert s["p50_ms"] is not None and s["p95_ms"] is None and s["p99_ms"] is None
    assert any("p99" in w for w in s["why_missing"])
    assert PM.latency_summary(list(range(100)))["p99_ms"] is not None


# ---------------------------------------------------------------------------- records
def _rec(kind="SYNTHETIC"):
    return C.new_record("unit-test", model_id=None, model_sha256=None, config={"k": 1},
                        dataset_id="synthetic:unit", dataset_provenance="SYNTHETIC_GENERATED",
                        data_kind=kind, ground_truth_version="gen/1", include_torch=False)


def test_10_synthetic_results_can_never_pass():
    r = _rec()
    r["metrics"] = {"x": 1}
    r["acceptance"] = {"verdict": "MET"}
    with pytest.raises(ValueError):
        C.decide(r, "PASS")
    C.decide(r, "SYNTHETIC_ONLY")
    with pytest.raises(ValueError):
        C.decide(_rec("REAL_ELIGIBLE"), "SYNTHETIC_ONLY")
    with pytest.raises(ValueError):                 # measured data is not "not evaluated"
        C.decide(_rec("REAL_ELIGIBLE"), "NOT_EVALUATED_NO_ELIGIBLE_DATA")
    real = _rec("REAL_ELIGIBLE")
    real["metrics"] = {"x": 1}
    real["acceptance"] = {"verdict": "TARGET_PENDING_OWNER_APPROVAL"}
    with pytest.raises(ValueError):                 # no owner-approved target: never PASS
        C.decide(real, "PASS")


def test_11_history_is_append_only_and_schema_checked():
    d = tempfile.mkdtemp()
    r = C.decide(_rec(), "SYNTHETIC_ONLY")
    p = C.save_record(r, d)
    with pytest.raises(FileExistsError):
        C.save_record(r, d)
    assert json.load(open(p, encoding="utf-8"))["benchmark_id"] == r["benchmark_id"]
    bad = dict(r, benchmark_id="x")
    with pytest.raises(Exception):
        C.save_record(bad, d)
    assert len(C.load_history(d)) == 1


def test_12_pending_targets_are_never_met_and_invariants_are_compared():
    a = C.acceptance({"coco_ap": 0.99, "pck_010": 0.99}, "pose_estimation")
    assert a["verdict"] == "TARGET_PENDING_OWNER_APPROVAL"
    assert all(r["status"] == "TARGET_PENDING_OWNER_APPROVAL" for r in a["rows"])
    ok = C.acceptance({"confidently_wrong_reads": 0}, "scoreboard_ocr")
    bad = C.acceptance({"confidently_wrong_reads": 1}, "scoreboard_ocr")
    assert ok["verdict"] == "MET" and bad["verdict"] == "NOT_MET"
    missing = C.acceptance({}, "scoreboard_ocr")
    assert missing["verdict"] == "NOT_MET"


def test_13_records_carry_reproducibility_fields():
    r = _rec()
    for k in ("benchmark_id", "timestamp_utc", "git", "model_sha256", "config_hash",
              "dataset_id", "dataset_provenance", "ground_truth_version", "environment",
              "resolution", "frame_count", "processing_seconds", "metrics", "failure_count",
              "limitations"):
        assert k in r
    assert r["config_hash"] == C.config_hash({"k": 1})
    for k in ("python", "cpu", "ram_gb"):
        assert r["environment"][k]


def test_14_the_framework_never_names_the_synthetic_video_switch():
    # tests/test_video_eligibility_routes.py test 09 allows only tests and the demo to name it;
    # video-reading benchmarks therefore live in tests/, never in evaluation/
    word = "register_" + "synthetic"
    for dp, dn, fn in os.walk(os.path.join(ROOT, "evaluation")):
        dn[:] = [d for d in dn if d not in ("__pycache__", "results")]
        for f in fn:
            if f.endswith((".py", ".json", ".yaml")):
                assert word not in open(os.path.join(dp, f), encoding="utf-8").read(), f
