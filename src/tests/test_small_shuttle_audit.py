"""
STEP 15A tests - small-shuttle failure audit.

    ../.venv313/Scripts/python.exe src/tests/test_small_shuttle_audit.py

Covers the fifteen cases the brief lists, plus the guards that keep this audit honest:
the blind sheet must not leak the outcome, the test-split calibration must be the one
frozen on validation, and no production setting may have moved.
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import small_shuttle_audit as A                                      # noqa: E402
import small_shuttle_intervention as I                               # noqa: E402
from pipeline import nms, tile_origins                               # noqa: E402
from shuttle_candidate_audit import production_candidates            # noqa: E402

FROZEN_SHA256 = "f26ba4eb87d5a1f44728396a0f324e3c351c8f7f06b58b0287ed7ce5484f92f2"


def _row(gt, raw):
    return {"raw": raw, "gt": gt}


def _cand(tile, x1, y1, x2, y2, score):
    return {"tile": tile, "origin": [0, 0], "tile_bbox": [x1, y1, x2, y2],
            "bbox": [x1, y1, x2, y2], "score": score}


# ---------------------------------------------------------------- 1. object size
def test_object_size_calculation():
    s = A.box_size([100.0, 200.0, 105.0, 210.0])
    assert s["width"] == 5.0 and s["height"] == 10.0
    assert s["area"] == 50.0
    # box_size rounds to 3 dp, so compare at that precision
    assert abs(s["diameter"] - np.sqrt(50.0)) < 1e-3
    assert s["max_side"] == 10.0 and s["min_side"] == 5.0
    assert s["aspect_h_over_w"] == 2.0
    # a degenerate box must not raise and must not produce a negative side
    z = A.box_size([10, 10, 9, 9])
    assert z["width"] == 0.0 and z["height"] == 0.0 and z["diameter"] == 0.0
    assert z["aspect_h_over_w"] is None


# ------------------------------------------------- 2. source -> model size transform
def test_source_to_model_size_transformation():
    # production: a 256px tile is resized to 1024 inside predict(), so 4x
    assert A.to_model_scale(7.6, tile=256, model_res=1024) == 30.4
    assert A.to_model_scale(7.6, tile=128, model_res=1024) == 60.8
    assert A.to_model_scale(7.6, tile=640, model_res=1024) == 12.16
    # the audit default must be the production geometry
    assert A.to_model_scale(1.0) == 4.0
    assert A.MODEL_RES / A.TILE == 4.0
    try:
        A.to_model_scale(5.0, tile=0)
        raise AssertionError("tile=0 must be rejected, not divided by")
    except ValueError:
        pass


def test_intervention_magnification_matches_the_size_transform():
    """The intervention harness and the audit must agree on what magnification means."""
    for _name, tile, _ov, res, _interp, _why in I.CONFIGS:
        assert A.to_model_scale(1.0, tile, res) == res / tile


# ---------------------------------------------------------- 3/4. bucket assignment
def test_size_bucket_assignment():
    assert A.size_bucket(1.0) == "<4px"
    assert A.size_bucket(5.0) == "4-6px"
    assert A.size_bucket(7.6) == "6-8px"
    assert A.size_bucket(9.9) == "8-10px"
    assert A.size_bucket(12.0) == "10-15px"
    assert A.size_bucket(20.0) == "15-25px"
    assert A.size_bucket(100.0) == "25px+"


def test_size_bucket_boundaries_are_half_open():
    """A diameter that lands exactly on an edge belongs to the UPPER bucket, once."""
    for edge, upper in zip(A.BUCKET_EDGES, A.BUCKET_NAMES[1:]):
        assert A.size_bucket(edge) == upper, edge
        assert A.size_bucket(edge - 1e-9) != upper, edge
    assert A.size_bucket(0.0) == "<4px"
    # every bucket name is reachable and no diameter falls outside the scheme
    seen = {A.size_bucket(d) for d in np.arange(0.0, 60.0, 0.05)}
    assert seen == set(A.BUCKET_NAMES)


# ------------------------------------------------------------ 5. seam distance
def test_tile_seam_distance_calculation():
    # production grid: origins 0/192/384, tile 256 -> interior seams at 192,256,384,448
    g = A.seam_geometry([190.0, 300.0, 194.0, 310.0])
    assert g["distance_to_nearest_seam"] == 0.0        # centre x=192 sits on a seam
    g = A.seam_geometry([318.0, 318.0, 322.0, 322.0])  # centre 320, seams 256 and 384
    assert g["distance_to_nearest_seam"] == 64.0
    # the frame border is NOT a seam: a box in the corner must not read as seam-adjacent
    g = A.seam_geometry([0.0, 0.0, 4.0, 4.0])
    assert g["distance_to_nearest_seam"] == 190.0
    # full-frame inference has no interior seams at all
    g = A.seam_geometry([300.0, 300.0, 306.0, 310.0], origins=[(0, 0)], tile=640)
    assert g["distance_to_nearest_seam"] == float("inf")


# ------------------------------------------------------- 6. multiple-tile exposure
def test_multiple_tile_exposure():
    # deep inside the first tile: one tile, whole, no overlap
    g = A.seam_geometry([20.0, 20.0, 26.0, 30.0])
    assert g["n_tiles_containing"] == 1
    assert g["fully_inside_some_tile"] and not g["appears_in_overlapping_tiles"]
    assert not g["cut_by_every_tile_boundary"]
    # in the x-overlap band [192, 256): two tiles hold it, both hold it whole
    g = A.seam_geometry([200.0, 20.0, 206.0, 30.0])
    assert g["n_tiles_containing"] == 2 and g["appears_in_overlapping_tiles"]
    assert len(g["tiles_containing_whole"]) == 2
    # straddling x=256, the right edge of tile 0 and inside tile 1
    g = A.seam_geometry([252.0, 20.0, 262.0, 30.0])
    assert 0 in g["tiles_containing"] and g["fully_inside_some_tile"]
    # a box wider than the tile can be held whole by nothing
    g = A.seam_geometry([100.0, 100.0, 500.0, 140.0])
    assert g["cut_by_every_tile_boundary"] and not g["fully_inside_some_tile"]
    assert g["tiles_containing"] and g["tiles_containing_whole"] == []


def test_tile_exposure_matches_the_grid_used_by_production():
    assert tile_origins(A.NET, A.TILE, A.OVERLAP) == [0, 192, 384]
    assert len(A.ORIGINS) == 9
    assert I.origins_for(256, 64) == A.ORIGINS
    assert len(I.origins_for(128, 32)) == 49
    assert I.origins_for(640, 0) == [(0, 0)]


# --------------------------------------------------------- 7/8/9. taxonomy accounting
def _synthetic_rows():
    """Rows spanning every taxonomy branch, built by hand so the expected label is known."""
    def r(diam, detected, **kw):
        w = diam / 1.4142
        base = {"detected": detected, "diameter": round(diam, 4),
                "diameter_model_px": round(diam * 4, 4), "min_side": round(w, 4),
                "area": round(diam * diam, 4), "outcome":
                    "DETECTED" if detected else "NO_RESPONSE",
                "tile_cut_by_every_tile_boundary": False,
                "tile_distance_to_nearest_seam": 50.0,
                "background_ring_std": 20.0, "contrast_snr": 5.0,
                "grad_peak_ratio": 5.0, "file_name": "x.jpg", "size_bucket":
                    A.size_bucket(diam)}
        base.update(kw)
        return base
    return [
        r(8.0, True),                                            # TP, excluded
        r(9.0, True),                                            # TP, excluded
        r(0.5, False, min_side=0.5, area=0.25),                  # ANNOTATION_UNCERTAIN
        r(30.0, False, tile_cut_by_every_tile_boundary=True),    # TILE_EFFECT
        r(3.0, False),                                           # TINY
        r(4.5, False),                                           # SMALL
        r(9.0, False, background_ring_std=99.0),                 # CLUTTERED_BACKGROUND
        r(9.0, False, contrast_snr=0.01),                        # LOW_CONTRAST
        r(9.0, False, grad_peak_ratio=0.01),                     # BLURRED
        r(9.0, False),                                           # OTHER
        r(9.0, False, contrast_snr=None, grad_peak_ratio=None),  # UNKNOWN
    ]


CAL = {"tiny_px": 4.0, "collapse_px": 5.0, "contrast_snr_p10": 0.5,
       "grad_peak_ratio_p10": 0.5, "background_ring_std_p90": 40.0}


def test_miss_taxonomy_accounting():
    rows = _synthetic_rows()
    lab = A.build_taxonomy(rows, CAL)
    got = [x["miss_category"] for x in lab]
    assert got == ["FALSE_NEGATIVE_ANNOTATION_UNCERTAIN",
                   "FALSE_NEGATIVE_TILE_EFFECT",
                   "FALSE_NEGATIVE_TINY",
                   "FALSE_NEGATIVE_SMALL",
                   "FALSE_NEGATIVE_CLUTTERED_BACKGROUND",
                   "FALSE_NEGATIVE_LOW_CONTRAST",
                   "FALSE_NEGATIVE_BLURRED",
                   "FALSE_NEGATIVE_OTHER",
                   "UNKNOWN"], got
    # every category carries the evidence that produced it
    assert all(x["miss_evidence"] for x in lab)
    summ = A.taxonomy_summary(lab, len(lab))
    assert sum(t["count"] for t in summ) == len(lab)
    # nine shares each rounded to 4 dp cannot sum to exactly 1.0
    assert abs(sum(t["share_of_misses"] for t in summ) - 1.0) < 1e-3


def test_every_false_negative_is_counted_exactly_once():
    rows = _synthetic_rows()
    lab = A.build_taxonomy(rows, CAL)
    n_fn = sum(1 for r in rows if not r["detected"])
    assert len(lab) == n_fn
    keys = [(x["file_name"], x["diameter"], x["miss_category"]) for x in lab]
    assert len(keys) == len(set(keys))
    # one label per row, never two
    assert all(isinstance(x["miss_category"], str) for x in lab)
    assert sum(t["count"] for t in A.taxonomy_summary(lab, n_fn)) == n_fn


def test_true_positives_never_enter_the_miss_taxonomy():
    rows = _synthetic_rows()
    lab = A.build_taxonomy(rows, CAL)
    assert not any(x["detected"] for x in lab)
    assert len(lab) == len(rows) - sum(r["detected"] for r in rows)
    # a split where everything is detected produces an empty taxonomy, not a crash
    allhit = [dict(r, detected=True) for r in rows]
    assert A.build_taxonomy(allhit, CAL) == []
    assert A.taxonomy_summary([], 0) == []


def test_cooccurrence_reports_what_the_ordering_absorbed():
    """A miss can satisfy several conditions; the co-occurrence table must show all of
    them even though the primary label shows only the winner."""
    rows = [{"detected": False, "diameter": 3.0, "min_side": 2.0, "area": 9.0,
             "outcome": "NO_RESPONSE", "tile_cut_by_every_tile_boundary": False,
             "tile_distance_to_nearest_seam": 2.0, "background_ring_std": 99.0,
             "contrast_snr": 0.01, "grad_peak_ratio": 0.01, "file_name": "x.jpg",
             "diameter_model_px": 12.0, "size_bucket": "<4px"}]
    lab = A.build_taxonomy(rows, CAL)
    assert lab[0]["miss_category"] == "FALSE_NEGATIVE_TINY"
    got = {c["condition"]: c["n_misses_satisfying"] for c in A.cooccurrence(lab, CAL)}
    assert got["within_8px_of_seam"] == 1
    assert got["clutter_above_tp_p90"] == 1
    assert got["contrast_below_tp_p10"] == 1
    assert got["object_blur_below_tp_p10"] == 1
    assert got["detector_gave_no_response_at_0.01"] == 1


# ------------------------------------------------ 10/11/12. production is untouched
def test_production_configuration_unchanged():
    m = A.manifest(write=False)
    assert m["baseline_verified"], m["problems"]
    g = m["input_geometry"]
    assert (g["tile"], g["overlap"]) == (256, 64)
    assert g["tiles_per_frame"] == 9 and g["tile_origins_per_axis"] == [0, 192, 384]
    assert g["network_frame"] == [640, 640]
    assert g["interpolation"] == "cv2.INTER_AREA"
    assert g["effective_magnification"] == 4.0
    p = m["postprocess"]
    assert p["keep_best_only"] is True
    assert p["nms_iou"] == 0.45 and p["frames_per_batch"] == 1
    assert p["temporal_filter_enabled"] is False
    assert m["model"]["resolution"] == 1024 and m["model"]["num_queries"] == 10


def test_checkpoint_sha256_unchanged():
    m = A.manifest(write=False)
    assert m["checkpoint"]["exists"], "shuttle checkpoint is missing"
    assert m["checkpoint"]["sha256"] == FROZEN_SHA256, (
        "the shuttle checkpoint changed; every number in this audit refers to the old one")


def test_threshold_remains_055():
    t = A.manifest(write=False)["confidence_threshold"]
    assert t["config_yaml"] == 0.55
    assert t["config_validation_default"] == 0.55
    assert t["audit_constant"] == 0.55
    assert A.PROD_THRESHOLD == 0.55
    # the intervention harness must not quietly use a different one
    assert I.PROD_THRESHOLD == 0.55 and I.NMS_IOU == 0.45 and I.IOU_MATCH == 0.5


def test_legacy_production_inference_unchanged():
    """
    The audit imports the production helpers rather than copying them. If someone
    reimplements one, this fails.
    """
    from src.components import rfdetr_backend as B
    assert B.NET == 640
    assert B.nms is nms and B.tile_origins is tile_origins
    assert A.NET == 640 and A.TILE == 256 and A.OVERLAP == 64
    assert tile_origins(640, 256, 64) == [0, 192, 384]
    # NMS still suppresses the lower-scoring of two heavily overlapping boxes
    keep = nms([[0, 0, 10, 10], [1, 1, 11, 11], [100, 100, 110, 110]],
               [0.9, 0.8, 0.7], 0.45)
    assert sorted(keep) == [0, 2]
    # and the audit's candidate path is still the production one, threshold then NMS
    ranked, st, _ = production_candidates(
        _row([[0, 0, 10, 10]],
             [_cand(0, 0, 0, 10, 10, 0.90), _cand(1, 1, 1, 11, 11, 0.80),
              _cand(2, 300, 300, 310, 310, 0.20)]))
    assert st["removed_by_threshold"] == 1 and st["removed_by_nms"] == 1
    assert st["production_emitted"] == 1 and len(ranked) == 1


# --------------------------------------- 14/15. determinism and reproducibility
def test_identical_baseline_input_produces_identical_baseline_output():
    row = _row([[100.0, 100.0, 105.0, 110.0]],
               [_cand(0, 100, 100, 105, 110, 0.91), _cand(4, 300, 300, 306, 312, 0.60)])
    a = production_candidates(row)
    b = production_candidates(row)
    assert a[0] == b[0] and a[1] == b[1] and a[2] == b[2]
    assert A.box_size(row["gt"][0]) == A.box_size(row["gt"][0])
    assert A.seam_geometry(row["gt"][0]) == A.seam_geometry(row["gt"][0])


def test_size_analysis_is_reproducible():
    rows = []
    for i in range(400):
        d = 3.0 + (i % 40) * 0.35
        rows.append({"diameter": round(d, 4), "diameter_model_px": round(d * 4, 4),
                     "size_bucket": A.size_bucket(d), "detected": (i % 3) != 0,
                     "emitted_by_production": (i % 3) != 0,
                     "outcome": "DETECTED" if (i % 3) != 0 else "NO_RESPONSE",
                     "best_score": 0.7, "localisation_error_px": 1.0,
                     "contrast_snr": 1.0})
    b1, c1 = A.size_metrics(rows)
    b2, c2 = A.size_metrics(list(reversed(rows)))
    assert b1 == b2, "bucket metrics must not depend on row order"
    assert c1 == c2, "the continuous curve must not depend on row order"
    assert A.logistic_fit(rows) == A.logistic_fit(list(reversed(rows)))
    assert sum(x["gt"] for x in b1 if x.get("gt")) == len(rows)


def test_deterministic_sample_is_stable_and_spans_the_key():
    rows = [{"diameter": float(i), "file_name": f"{i:03d}.jpg", "gt_index": 0}
            for i in range(100)]
    a = A.deterministic_sample(rows, 10, lambda r: r["diameter"])
    b = A.deterministic_sample(list(reversed(rows)), 10, lambda r: r["diameter"])
    assert [x["file_name"] for x in a] == [x["file_name"] for x in b]
    assert len(a) == 10
    assert a[0]["diameter"] < a[-1]["diameter"]
    # asking for more than exists returns everything, not a padded list
    assert len(A.deterministic_sample(rows, 500, lambda r: r["diameter"])) == 100


# ------------------------------------------------------- audit-integrity guards
def test_test_split_uses_the_calibration_frozen_on_validation():
    """
    The frozen run must not re-derive its own cuts. If it did, the taxonomy boundaries
    would be fitted to the held-out split and the leakage control would be gone.
    """
    src = A.__file__
    with open(src, encoding="utf-8") as f:
        text = f.read()
    assert 'run_analysis(a.split, calib=load_calibration())' in text
    assert 'raise SystemExit("calibration runs on valid' in text
    if os.path.exists(A.CALIB_PATH):
        with open(A.CALIB_PATH, encoding="utf-8") as f:
            cal = json.load(f)
        assert cal["derived_on"] == "valid"
        for k in ("collapse_px", "tiny_px", "contrast_snr_p10", "grad_peak_ratio_p10",
                  "background_ring_std_p90"):
            assert k in cal, k


def test_blind_contact_sheet_does_not_leak_the_outcome():
    """
    The visibility sample is only worth something if the evaluator could not see which
    shuttles were found. Colour-coding the box by `detected` would hand over the answer.
    """
    import inspect
    src = inspect.getsource(A.contact_sheet)
    assert "colour=(0, 220, 255) if blind else None" in src
    lab = inspect.getsource(A.contact_sheet).split("labels.append")[1]
    assert "if blind else" in lab and "outcome" in lab
    # the blind branch prints the diameter only
    assert 'f"{r[\'diameter\']:.1f}px" if blind' in src


def test_wilson_interval_and_normal_quantile():
    lo, hi = A.wilson(0, 67)
    assert lo == 0.0 and 0.0 < hi < 0.10
    lo, hi = A.wilson(50, 100)
    assert lo < 0.5 < hi and abs((lo + hi) / 2 - 0.5) < 1e-9
    assert A.wilson(0, 0) == (None, None)
    assert abs(A._z_for(0.05) - 1.959964) < 1e-4
    assert abs(A._z_for(0.05 / 6) - 2.638) < 1e-2
    assert A._z_for(0.05 / 6) > A._z_for(0.05)


def test_mann_whitney_detects_a_shift_and_refuses_tiny_samples():
    a = [float(x) for x in range(40)]
    b = [float(x) + 25 for x in range(40)]
    st = A.mannwhitney_u(a, b)
    assert st["p_two_sided"] < 1e-6 and st["rank_biserial"] < -0.5
    same = A.mannwhitney_u(a, list(a))
    assert same["p_two_sided"] > 0.9 and abs(same["rank_biserial"]) < 1e-9
    assert A.mannwhitney_u([1.0, 2.0], [3.0, 4.0])["p_two_sided"] is None


def test_patch_metrics_separate_object_contrast_from_background_clutter():
    """
    grad_peak_ratio must be an OBJECT property and laplacian_var a CONTEXT property.
    Conflating them is what made an earlier draft label busy crowds as motion blur.
    """
    import cv2
    plain = np.full((64, 64), 100, np.uint8)
    cv2.rectangle(plain, (30, 28), (34, 38), 220, -1)
    clean = A.patch_metrics(plain, [30, 28, 35, 39])
    busy = plain.copy()
    rng = np.random.default_rng(0)
    busy = np.clip(busy.astype(np.int16)
                   + rng.integers(-60, 60, busy.shape), 0, 255).astype(np.uint8)
    cv2.rectangle(busy, (30, 28), (34, 38), 220, -1)
    noisy = A.patch_metrics(busy, [30, 28, 35, 39])
    assert clean["background_ring_std"] < noisy["background_ring_std"]
    assert clean["contrast_snr"] > noisy["contrast_snr"]
    assert clean["laplacian_var"] < noisy["laplacian_var"]
    # a flat patch with no object has no contrast and no gradient peak
    flat = A.patch_metrics(np.full((64, 64), 100, np.uint8), [30, 28, 35, 39])
    assert flat["contrast_abs"] == 0.0 and flat["grad_peak_object"] == 0.0


def test_collapse_point_returns_none_when_the_curve_never_crosses():
    good = [{"diameter_px": d, "recall": 0.9} for d in (4, 5, 6, 7)]
    assert A.collapse_point(good) is None
    bad = [{"diameter_px": 4, "recall": 0.1}, {"diameter_px": 5, "recall": 0.3},
           {"diameter_px": 6, "recall": 0.8}]
    cp = A.collapse_point(bad)
    assert cp["diameter_px"] == 5 and cp["monotone"] is True
    ragged = [{"diameter_px": 4, "recall": 0.9}, {"diameter_px": 5, "recall": 0.1}]
    assert A.collapse_point(ragged)["monotone"] is False


def test_intervention_gpu_batch_always_divides_the_tile_count():
    """A predict() call that has to be padded would score phantom tiles."""
    for _n, tile, ov, _res, _i, _w in I.CONFIGS:
        nt = len(I.origins_for(tile, ov))
        gb = I.gpu_batch_for(nt)
        assert nt % gb == 0, (tile, ov, nt, gb)
        assert 1 <= gb <= 16
    assert I.gpu_batch_for(49) == 7 and I.gpu_batch_for(9) == 9
    assert I.gpu_batch_for(25) == 5 and I.gpu_batch_for(1) == 1


def test_intervention_never_moves_the_checkpoint_or_the_threshold():
    import inspect
    src = inspect.getsource(I)
    assert "threshold=PROD_THRESHOLD" in src
    assert I.CKPT.endswith("checkpoint_best_total.pth")
    assert "shuttle_medium_1024" in I.CKPT.replace("\\", "/")
    assert I.CONFIGS[0][0] == "A_BASELINE_TILE256"
    assert I.CONFIGS[0][1:4] == (256, 64, 1024), "config A must be production exactly"


if __name__ == "__main__":
    from _runner import main
    main(dict(globals()), "test_small_shuttle_audit")
