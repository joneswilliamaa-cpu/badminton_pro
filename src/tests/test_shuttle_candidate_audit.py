"""
Multi-candidate shuttle audit — the 16 mandatory tests. No GPU, no weights, no video.

This module tests the AUDIT machinery, not a production change: STEP 14A promotes
nothing. The most important tests are the two that guard that boundary —
`test_production_behaviour_unchanged_when_experimental_disabled` and
`test_keep_best_only_compatibility` — plus `test_benchmark_production_parity`, which
pins the reason the two recall figures legitimately differ so it can never again be
mistaken for a bug.
"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import yaml

from pipeline import nms, tile_origins
from shuttle_candidate_audit import (IOU_MATCH, NMS_IOU, ORIGINS, PROD_THRESHOLD,
                                     best_match_rank, iou, near_seam,
                                     production_candidates)
from _runner import main

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
NET, TILE = 640, 256


def cand(tile, ox, oy, x, y, score, s=7.0):
    """A raw per-tile detection, expressed the way the cache stores it."""
    return {"tile": tile, "origin": [ox, oy],
            "tile_bbox": [x - s / 2, y - s / 2, x + s / 2, y + s / 2],
            "bbox": [x - s / 2 + ox, y - s / 2 + oy,
                     x + s / 2 + ox, y + s / 2 + oy],
            "score": score}


def row(raw, gt=None):
    return {"file_name": "f.jpg", "image_id": 0, "clip": "c", "frame_number": 0,
            "raw": raw, "gt": gt or []}


def box(cx, cy, s=7.0):
    return [cx - s / 2, cy - s / 2, cx + s / 2, cy + s / 2]


# ------------------------------------------------------------------ 1
def test_single_candidate_frame():
    r = row([cand(0, 0, 0, 100, 100, 0.80)])
    ranked, st, sup = production_candidates(r)
    assert len(ranked) == 1 and ranked[0]["score"] == 0.80
    assert st["after_threshold"] == 1 and st["after_nms"] == 1
    assert st["production_emitted"] == 1
    assert st["discarded_by_keep_best_only"] == 0
    assert sup == []


# ------------------------------------------------------------------ 2
def test_multiple_candidates_sorted_by_confidence_descending():
    r = row([cand(0, 0, 0, 100, 100, 0.60),
             cand(4, 192, 192, 20, 20, 0.90),
             cand(8, 384, 384, 30, 30, 0.75)])
    ranked, st, _ = production_candidates(r)
    assert [c["score"] for c in ranked] == [0.90, 0.75, 0.60]
    assert st["after_nms"] == 3
    assert st["discarded_by_keep_best_only"] == 2, "only rank 1 reaches production"


# ------------------------------------------------------------------ 3
def test_true_candidate_ranked_below_a_false_candidate():
    gt = [box(500, 500)]
    r = row([cand(0, 0, 0, 100, 100, 0.90),        # false, higher confidence
             cand(8, 384, 384, 116, 116, 0.60)],   # true, lower confidence
            gt)
    ranked, _, _ = production_candidates(r)
    assert ranked[0]["score"] == 0.90
    rk, _v = best_match_rank(ranked, gt[0])
    assert rk == 2, f"the true shuttle should sit at rank 2, got {rk}"
    # production emits rank 1, which is the false positive
    assert iou(ranked[0]["bbox"], gt[0]) < IOU_MATCH


# ------------------------------------------------------------------ 4
def test_candidate_removed_by_nms_is_recorded_with_its_suppressor():
    r = row([cand(0, 0, 0, 100, 100, 0.90),
             cand(1, 192, 0, 100 - 192 + 2, 100, 0.70)])   # same frame spot, +2 px
    ranked, st, sup = production_candidates(r)
    assert st["after_threshold"] == 2 and st["after_nms"] == 1
    assert st["removed_by_nms"] == 1
    assert len(sup) == 1
    assert sup[0]["score"] == 0.70
    assert sup[0]["suppressed_by_score"] == 0.90
    assert sup[0]["iou_with_suppressor"] > 0.45


# ------------------------------------------------------------------ 5
def test_candidate_surviving_tile_merge_keeps_frame_coordinates():
    """Tile-local -> frame coordinates must be the tile-local box plus its origin."""
    c = cand(4, 192, 192, 40, 50, 0.80)
    ranked, _, _ = production_candidates(row([c]))
    b = ranked[0]["bbox"]
    assert b[0] == c["tile_bbox"][0] + 192 and b[1] == c["tile_bbox"][1] + 192
    assert b[2] == c["tile_bbox"][2] + 192 and b[3] == c["tile_bbox"][3] + 192
    assert ranked[0]["tile"] == 4, "tile provenance must survive the merge"


# ------------------------------------------------------------------ 6
def test_empty_candidate_frame():
    ranked, st, sup = production_candidates(row([]))
    assert ranked == [] and sup == []
    assert st["after_threshold"] == 0 and st["after_nms"] == 0
    assert st["production_emitted"] == 0
    assert best_match_rank(ranked, box(100, 100)) == (None, None)


def test_all_candidates_below_threshold_yields_nothing():
    r = row([cand(0, 0, 0, 100, 100, 0.54), cand(1, 192, 0, 10, 10, 0.10)])
    ranked, st, _ = production_candidates(r)
    assert ranked == []
    assert st["removed_by_threshold"] == 2, "0.54 must not survive a 0.55 threshold"


# ------------------------------------------------------------------ 7
def test_candidate_coordinate_transformation_for_every_tile():
    for t, (ox, oy) in enumerate(ORIGINS):
        ranked, _, _ = production_candidates(row([cand(t, ox, oy, 128, 128, 0.80)]))
        b = ranked[0]["bbox"]
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        assert abs(cx - (ox + 128)) < 1e-9 and abs(cy - (oy + 128)) < 1e-9
        assert 0 <= cx <= NET and 0 <= cy <= NET


# ------------------------------------------------------------------ 8 + 9
def test_stable_deterministic_ranking():
    raw = [cand(i, *ORIGINS[i], 30 + i, 40, 0.5 + 0.01 * i) for i in range(9)]
    a = [(c["tile"], c["score"]) for c in production_candidates(row(list(raw)))[0]]
    b = [(c["tile"], c["score"]) for c in production_candidates(row(list(reversed(raw))))[0]]
    assert a == b, "ranking depends on input order"


def test_tied_confidence_breaks_on_tile_index_deterministically():
    raw = [cand(8, 384, 384, 20, 20, 0.70), cand(2, 384, 0, 20, 200, 0.70)]
    ranked, _, _ = production_candidates(row(raw))
    assert [c["tile"] for c in ranked] == [2, 8], "ties must break on tile index"
    ranked2, _, _ = production_candidates(row(list(reversed(raw))))
    assert [c["tile"] for c in ranked2] == [2, 8]


# ------------------------------------------------------------------ 10
def test_top_k_greater_than_candidate_count():
    r = row([cand(0, 0, 0, 100, 100, 0.80)], [box(100, 100)])
    ranked, _, _ = production_candidates(r)
    for K in (1, 2, 3, 5, 10, 10_000):
        got = ranked[:K]
        assert len(got) == min(K, 1), f"K={K} produced {len(got)} candidates"
    rk, _ = best_match_rank(ranked, r["gt"][0])
    assert rk == 1


# ------------------------------------------------------------------ 11
def test_keep_best_only_compatibility():
    """The audit's rank-1 must be exactly what the production pipeline emits."""
    raw = [cand(0, 0, 0, 100, 100, 0.61), cand(4, 192, 192, 20, 20, 0.93),
           cand(8, 384, 384, 30, 30, 0.77)]
    ranked, _, _ = production_candidates(row(raw))
    # production: max by confidence, ties to earliest (src/unified_pipeline _process_one)
    prod = max(list(enumerate([(c["bbox"], c["score"]) for c in ranked])),
               key=lambda kv: kv[1][1])[1]
    assert prod[1] == ranked[0]["score"] == 0.93
    assert prod[0] == ranked[0]["bbox"]


# ------------------------------------------------------------------ 12
def test_benchmark_production_parity():
    """
    The two recall figures differ for a POLICY reason, not a bug, and this pins it.

    The benchmark scores every surviving candidate; production emits at most one. On a
    frame with two ground-truth shuttles and two correct candidates, the benchmark
    matches both and production can only match one.
    """
    gts = [box(100, 100), box(500, 500)]
    raw = [cand(0, 0, 0, 100, 100, 0.90), cand(8, 384, 384, 116, 116, 0.80)]
    ranked, st, _ = production_candidates(row(raw, gts))
    assert len(ranked) == 2

    benchmark_tp = sum(1 for g in gts
                       if any(iou(c["bbox"], g) >= IOU_MATCH for c in ranked))
    production_tp = sum(1 for g in gts if iou(ranked[0]["bbox"], g) >= IOU_MATCH)
    assert benchmark_tp == 2 and production_tp == 1
    assert st["discarded_by_keep_best_only"] == 1
    # and with ONE ground truth the two agree exactly - so the gap is confined to
    # multi-GT frames and to frames where rank 1 is a false positive
    ranked1, _, _ = production_candidates(row(raw, [gts[0]]))
    assert (sum(1 for c in ranked1 if iou(c["bbox"], gts[0]) >= IOU_MATCH)
            == (1 if iou(ranked1[0]["bbox"], gts[0]) >= IOU_MATCH else 0))


# ------------------------------------------------------------------ 13
def test_identical_raw_inputs_produce_identical_candidate_outputs():
    raw = [cand(i % 9, *ORIGINS[i % 9], 20 + i, 30 + i, 0.55 + 0.004 * i)
           for i in range(20)]
    a = production_candidates(row(list(raw)))
    b = production_candidates(row(list(raw)))
    assert json.dumps(a[0], sort_keys=True) == json.dumps(b[0], sort_keys=True)
    assert a[1] == b[1]


# ------------------------------------------------------------------ 14
def test_production_behaviour_unchanged_when_experimental_disabled():
    """
    STEP 14A promotes nothing. The shipped config must still be single-candidate, at the
    validated threshold, with the temporal filter off.
    """
    cfg = yaml.safe_load(open(os.path.join(ROOT, "config", "unified_pipeline.yaml"),
                              encoding="utf-8"))
    assert cfg["shuttle"]["keep_best_only"] is True, "keep_best_only was changed"
    assert cfg["shuttle"]["threshold"] == 0.55, "the validated threshold moved"
    assert cfg["shuttle"]["nms_iou"] == NMS_IOU
    assert cfg["shuttle"]["tile"] == 256 and cfg["shuttle"]["overlap"] == 64
    assert cfg["shuttle_temporal_filter"]["enabled"] is False
    assert "shuttle_top_k" not in cfg, "a Top-K policy must not be promoted by an audit"


def test_audit_constants_match_production_configuration():
    cfg = yaml.safe_load(open(os.path.join(ROOT, "config", "unified_pipeline.yaml"),
                              encoding="utf-8"))
    assert PROD_THRESHOLD == cfg["shuttle"]["threshold"]
    assert NMS_IOU == cfg["shuttle"]["nms_iou"]
    axis = tile_origins(NET, cfg["shuttle"]["tile"], cfg["shuttle"]["overlap"])
    assert ORIGINS == [(ox, oy) for oy in axis for ox in axis]
    assert len(ORIGINS) == 9


# ------------------------------------------------------------------ 15
def test_no_future_frame_dependency():
    """
    Ranking a frame must depend only on that frame. Feeding frames in reverse order
    must not change any per-frame result.
    """
    frames = [row([cand(0, 0, 0, 50 + 10 * i, 60, 0.6 + 0.01 * i)], [box(50 + 10 * i, 60)])
              for i in range(12)]
    fwd = [production_candidates(f)[0] for f in frames]
    rev = list(reversed([production_candidates(f)[0] for f in reversed(frames)]))
    assert json.dumps(fwd, sort_keys=True) == json.dumps(rev, sort_keys=True)


# ------------------------------------------------------------------ 16
def test_configuration_validation_still_enforced():
    from src.config_validation import (ConfigError, apply_validated_thresholds,
                                       validate_threshold)
    cfg = yaml.safe_load(open(os.path.join(ROOT, "config", "unified_pipeline.yaml"),
                              encoding="utf-8"))
    r = apply_validated_thresholds(cfg)
    assert r["shuttle"]["threshold"] == 0.55
    for bad in (-0.1, 1.5, float("nan"), "0.55", True, None):
        try:
            validate_threshold(bad, "shuttle")
        except ConfigError:
            continue
        raise AssertionError(f"invalid threshold accepted: {bad!r}")


# --------------------------------------------------------- supporting checks
def test_near_seam_matches_the_production_tile_geometry():
    assert near_seam(box(192, 300)) is True
    assert near_seam(box(320, 320)) is False


def test_stage_counts_are_internally_consistent():
    raw = [cand(0, 0, 0, 100, 100, 0.90), cand(1, 192, 0, 100 - 192 + 2, 100, 0.70),
           cand(4, 192, 192, 20, 20, 0.80), cand(8, 384, 384, 10, 10, 0.20)]
    _r, st, _s = production_candidates(row(raw))
    assert st["raw_tile_detections"] == 4
    assert st["after_threshold"] + st["removed_by_threshold"] == 4
    assert st["after_nms"] + st["removed_by_nms"] == st["after_threshold"]
    assert (st["production_emitted"] + st["discarded_by_keep_best_only"]
            == st["after_nms"])


if __name__ == "__main__":
    main(dict(globals()), "test_shuttle_candidate_audit")
