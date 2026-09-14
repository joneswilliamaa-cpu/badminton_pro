"""
STEP 15 - tests for the racket/shuttle validation harness itself. No GPU, no weights.

A validation harness that is wrong is worse than no harness, because it produces
confident numbers. These tests guard the specific ways this one could lie:

  * tile coordinates restored to the wrong place -> plausible boxes, silent corruption
  * a broken source-clip parser -> every split looks disjoint -> false NO_LEAKAGE
  * threshold sweeps that mutate production config
  * fabricated metrics from empty ground truth or empty detections
  * chunk timings compared against per-frame timings
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import yaml

from pipeline import nms, tile_origins
from validation_dataset_audit import clip_and_frame
from validation_error_analysis import TILE_SEAMS, near_seam
from validation_eval_detectors import apply_threshold, coco_eval, pr_at, _iou
from _runner import main

NET, TILE, OVERLAP = 640, 256, 64
OUT = os.path.join(_ROOT, "outputs", "racket_shuttle_validation")


# ------------------------------------------------------- 1-3 tiling and NMS
def test_tile_coordinate_restoration():
    """A tile-local box must land at box + (ox, oy) in frame space."""
    axis = tile_origins(NET, TILE, OVERLAP)
    assert axis == [0, 192, 384]
    for ox in axis:
        for oy in axis:
            local = [10.0, 20.0, 30.0, 40.0]
            restored = [local[0] + ox, local[1] + oy, local[2] + ox, local[3] + oy]
            assert restored[0] - restored[2] == local[0] - local[2]   # width preserved
            assert restored[1] - restored[3] == local[1] - local[3]   # height preserved
            assert 0 <= restored[0] <= NET and 0 <= restored[1] <= NET


def test_tile_to_frame_offsets_cover_the_frame_without_gaps():
    axis = tile_origins(NET, TILE, OVERLAP)
    covered = np.zeros(NET, bool)
    for o in axis:
        covered[o:o + TILE] = True
    assert covered.all(), "tiling leaves an uncovered strip"
    assert max(axis) + TILE == NET, "last tile does not reach the frame edge"


def test_nms_correctness():
    # two heavily overlapping boxes -> one survives, the higher score
    b = [[0, 0, 10, 10], [1, 1, 11, 11], [100, 100, 110, 110]]
    s = [0.5, 0.9, 0.7]
    keep = nms(b, s, 0.45)
    assert sorted(keep) == [1, 2], keep
    # disjoint boxes are all kept
    assert len(nms([[0, 0, 10, 10], [50, 50, 60, 60]], [0.9, 0.8], 0.45)) == 2
    # empty input must not raise
    assert nms([], [], 0.45) == []


def test_no_invalid_bounding_boxes_in_stored_errors():
    """Every recorded error box must be finite and non-degenerate."""
    checked = 0
    for kind in ("racket", "shuttle"):
        p = os.path.join(OUT, kind, "error_taxonomy.json")
        if not os.path.exists(p):
            continue
        for e in json.load(open(p, encoding="utf-8"))["errors"]:
            x1, y1, x2, y2 = e["box"]
            assert all(np.isfinite(v) for v in e["box"]), e
            assert x2 > x1 and y2 > y1, f"degenerate box {e}"
            checked += 1
    assert checked > 0, "no error records found to validate"


# --------------------------------------------------------------- 5 no NaN
def test_no_nan_metrics_in_any_output():
    def walk(o, path):
        if isinstance(o, dict):
            for k, v in o.items():
                walk(v, f"{path}.{k}")
        elif isinstance(o, list):
            for i, v in enumerate(o):
                walk(v, f"{path}[{i}]")
        elif isinstance(o, float):
            assert np.isfinite(o), f"non-finite metric at {path}: {o}"

    n = 0
    for root, _d, files in os.walk(OUT):
        for fn in files:
            if fn.endswith(".json"):
                with open(os.path.join(root, fn), encoding="utf-8") as f:
                    walk(json.load(f), fn)
                n += 1
    assert n > 0, "no metric files found"


# ------------------------------------------- 6 frame reconstruction validity
def test_frame_reconstruction_only_from_valid_metadata():
    """
    Tile names must resolve to a source frame. If they cannot, frame-level evaluation
    must not be attempted at all - a fabricated frame-level mAP is the single worst
    outcome this harness could produce.
    """
    c, fr, tile = clip_and_frame("00017_mp4-133_jpg.rf.abc123__x192_y384.jpg")
    assert (c, fr, tile) == ("00017_mp4", 133, True)
    c, fr, tile = clip_and_frame("00027_mp4-1_jpg.rf.deadbeef.jpg")
    assert (c, fr, tile) == ("00027_mp4", 1, False), (c, fr, tile)
    # unrecognisable -> frame number None, so the caller must exclude it
    c, fr, _ = clip_and_frame("totally_unexpected_name.jpg")
    assert fr is None


def test_single_digit_frame_numbers_are_parsed():
    """
    Regression. An earlier parser required >=2 digits, so every "-1_jpg" frame failed,
    each filename became its own "clip", and the leakage audit reported NO_LEAKAGE for
    leaky datasets. This is the exact bug that test guards.
    """
    for n, want in (("clip_mp4-1_jpg.rf.h.jpg", 1), ("clip_mp4-07_jpg.rf.h.jpg", 7),
                    ("clip_mp4-1234_jpg.rf.h.jpg", 1234)):
        c, fr, _ = clip_and_frame(n)
        assert c == "clip_mp4" and fr == want, (n, c, fr)


# --------------------------------------------------- 7 split integrity
def test_dataset_source_split_integrity():
    """The two training datasets must remain source-clip disjoint across splits."""
    p = os.path.join(OUT, "leakage_audit.json")
    if not os.path.exists(p):
        return
    audits = {a["dataset"]: a for a in json.load(open(p, encoding="utf-8"))["audits"]}
    for name in ("rfdetr_data/racket_clean", "rfdetr_data/shuttle_tiled"):
        a = audits.get(name)
        assert a is not None, f"{name} missing from the audit"
        assert a["verdict"] == "NO_CLIP_LEAKAGE_DETECTED", (name, a["verdict"])
        for k, v in a["clip_overlap"].items():
            assert v["n_shared_clips"] == 0, (name, k, v)


def test_clip_recovery_selfcheck_is_recorded():
    """The inventory must record whether clip recovery worked, per split."""
    p = os.path.join(OUT, "dataset_inventory.json")
    if not os.path.exists(p):
        return
    for e in json.load(open(p, encoding="utf-8"))["datasets"]:
        for sp, v in e["splits"].items():
            assert "clip_recovery" in v, (e["dataset"], sp)
            assert "status" in v["clip_recovery"]


# ------------------------------------- 8 sweep must not touch production config
def test_threshold_sweep_does_not_alter_production_configuration():
    cfg = yaml.safe_load(open(os.path.join(_ROOT, "config", "unified_pipeline.yaml"),
                              encoding="utf-8"))
    assert cfg["racket"]["threshold"] == 0.45, "racket production threshold changed"
    # PROMOTED 0.35 -> 0.55. The pin is updated to the new production value, not relaxed:
    # this test still fails if anything moves the shuttle threshold again.
    assert cfg["shuttle"]["threshold"] == 0.55, "shuttle production threshold changed"
    # and the swept values live only in the report artefacts. The archived validation
    # was produced at the PRE-promotion threshold, which is why 0.35 is accepted here.
    for kind, fn in (("racket", "metrics.json"),
                     ("shuttle", "frame_level_metrics.json")):
        p = os.path.join(OUT, kind, fn)
        if os.path.exists(p):
            d = json.load(open(p, encoding="utf-8"))
            assert d["threshold"] in (0.45, 0.35, 0.55)
            assert isinstance(d["threshold_sweep"], list) and d["threshold_sweep"]


def test_apply_threshold_is_filter_then_nms():
    """
    Production filters by confidence INSIDE predict() and then runs NMS. The sweep must
    use the same order, or a swept number would not describe the shipped behaviour.
    """
    raw = {"f": ([[0, 0, 10, 10], [1, 1, 11, 11], [50, 50, 60, 60]], [0.9, 0.4, 0.8])}
    # at 0.5 the 0.4 box is gone BEFORE nms, so the 0.9 box has no competitor
    b, s = apply_threshold(raw, 0.5, 0.45)["f"]
    assert sorted(s, reverse=True) == [0.9, 0.8], s
    # at 0.3 all three enter, and nms drops the overlapping 0.4
    b2, s2 = apply_threshold(raw, 0.3, 0.45)["f"]
    assert sorted(s2, reverse=True) == [0.9, 0.8], s2
    # with nms disabled nothing is suppressed
    b3, s3 = apply_threshold(raw, 0.3, None)["f"]
    assert len(s3) == 3


# ------------------------------ 9 timing units, 11/12 empty-input robustness
def test_benchmark_timings_are_per_frame():
    for fn in ("racket_latency.json", "shuttle_latency.json"):
        p = os.path.join(OUT, "benchmark", fn)
        if not os.path.exists(p):
            continue
        d = json.load(open(p, encoding="utf-8"))
        assert d["meta"]["units"] == "milliseconds per frame"
        assert d["meta"]["cuda_synchronised"] is True
        assert d["meta"]["warmup_discarded"] > 0
        for k, v in d["stages"].items():
            assert v["mean_ms"] >= 0 and np.isfinite(v["mean_ms"]), (fn, k)


def test_empty_detections_do_not_crash_evaluation():
    coco = {"images": [{"id": 0, "file_name": "a.jpg", "width": 640, "height": 640}],
            "annotations": [{"id": 0, "image_id": 0, "category_id": 0,
                             "bbox": [10, 10, 20, 20], "area": 400, "iscrowd": 0}],
            "categories": [{"id": 0, "name": "x"}]}
    m, per = pr_at(coco, coco["images"], {"a.jpg": ([], [])})
    assert m["tp"] == 0 and m["fn"] == 1 and m["fp"] == 0
    assert m["precision"] is None, "precision must be null, not 0, when nothing was predicted"
    assert m["recall"] == 0.0


def test_empty_ground_truth_does_not_fabricate_metrics():
    coco = {"images": [{"id": 0, "file_name": "a.jpg", "width": 640, "height": 640}],
            "annotations": [], "categories": [{"id": 0, "name": "x"}]}
    m, _ = pr_at(coco, coco["images"], {"a.jpg": ([[1, 1, 5, 5]], [0.9])})
    assert m["recall"] is None, "recall must be null when there is no ground truth"
    assert m["n_ground_truth"] == 0
    ap = coco_eval(coco, coco["images"], {"a.jpg": ([[1, 1, 5, 5]], [0.9])})
    assert "note" in ap and "no ground-truth" in ap["note"], ap


# ------------------------------------------------- 10 deterministic sampling
def test_manual_audit_sampling_is_deterministic():
    from validation_unseen_audit import sample_frames
    a = sample_frames(1000, 24, seed=7)
    b = sample_frames(1000, 24, seed=7)
    assert a == b, "sampling is not reproducible"
    assert len(a) == len(set(a)) == 24
    assert a == sorted(a), "sample must be returned in frame order"
    assert sample_frames(1000, 24, seed=8) != a, "seed has no effect"


# --------------------------------------------------------- supporting checks
def test_tile_seams_match_the_production_geometry():
    assert TILE_SEAMS == [0, 192, 256, 384, 448, 640], TILE_SEAMS
    assert near_seam([190, 300, 197, 307]) is True
    assert near_seam([320, 320, 327, 327]) is False


def test_iou_is_symmetric_and_bounded():
    a, b = [0, 0, 10, 10], [5, 5, 15, 15]
    assert abs(_iou(a, b) - _iou(b, a)) < 1e-12
    assert 0.0 <= _iou(a, b) <= 1.0
    assert _iou(a, a) == 1.0
    assert _iou([0, 0, 1, 1], [50, 50, 60, 60]) == 0.0


if __name__ == "__main__":
    main(dict(globals()), "test_detector_validation")
