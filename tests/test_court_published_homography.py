"""
Regression test: the court homography a frame PUBLISHES is the one that was VALIDATED.

Defect (BADMINTON-FULL-VALIDATION-001, D1): player_tracking/court_mapper.py decided validity from
an image->court RANSAC fit (0.25 m, median residual) but published a second, independent
court->image RANSAC fit (3 px), inverted, that nothing checked. On keypoint sets with ~45%
corrupted points a frame could be marked valid (validation residual ~0.16 m) while the published
homography misplaced the court by 0.52-0.63 m, beyond the 0.5 m bound
(evaluation/benchmarks/court_keypoints.py found 3 of 840 trials).

The real CourtMapper.infer_batch runs here; only the network's heatmap decode is replaced so the
keypoints are known.
"""
from __future__ import annotations

import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import court_dataset_full as CF                                           # noqa: E402
from evaluation.benchmarks import court_keypoints as CK                   # noqa: E402
from evaluation.synthetic import court_scene as CS                        # noqa: E402

WH = (1280, 720)
DEFECT_SEEDS = (5, 102, 338, 355)       # each published > 0.5 m on a "valid" frame before the fix


@pytest.fixture(scope="module")
def mapper():
    from player_tracking.config import load_config
    base = load_config()
    CMM, m = CK._mapper_with_points(base)
    real = CMM.decode
    yield CMM, m, float(base["court"]["max_fit_residual_m"])
    CMM.decode = real


def _frame(mapper, pts):
    CMM, m, _ = mapper
    coords = (pts * [m.size / WH[0], m.size / WH[1]])[None]
    conf = np.full((1, len(pts)), 0.9)
    CMM.decode = lambda heat, _c=coords, _f=conf: (_c, _f)
    return m.infer_batch([np.zeros((3, 2, 2), np.float32)], WH)[0]


def _corrupted(gt, seed, noise=3.0, k=11, shift=20.0):
    rng = np.random.default_rng(seed)
    pts = gt + rng.normal(0, noise, gt.shape)
    for i in rng.choice(len(gt), size=k, replace=False):
        a = rng.uniform(0, 2 * np.pi)
        pts[i] += shift * np.array([np.cos(a), np.sin(a)])
    return pts


@pytest.fixture(scope="module")
def scene():
    return CS.scene(WH, np.random.default_rng(0))


def test_01_no_valid_frame_publishes_a_homography_beyond_the_bound(mapper, scene):
    bound = mapper[2]
    for seed in DEFECT_SEEDS:
        cf = _frame(mapper, _corrupted(scene["keypoints_px"], seed))
        if cf.valid:
            err = CK._published_error(cf, scene["H_court_to_img"])[0]
            assert err <= bound, (seed, err)


def test_02_the_reported_residual_is_the_published_homographys_own(mapper, scene):
    for seed in DEFECT_SEEDS + (1, 2, 3):
        pts = _corrupted(scene["keypoints_px"], seed, k=4)
        cf = _frame(mapper, pts)
        assert cf.H_img_to_court is not None
        proj = CS.cv2.perspectiveTransform(pts.reshape(-1, 1, 2), cf.H_img_to_court).reshape(-1, 2)
        med = float(np.median(np.linalg.norm(proj - CF.TEMPLATE_M, axis=1)))
        assert abs(med - cf.fit_residual_m) < 1e-6, (seed, med, cf.fit_residual_m)
        assert np.allclose(cf.H_court_to_img @ cf.H_img_to_court / (cf.H_court_to_img @
                           cf.H_img_to_court)[2, 2], np.eye(3), atol=1e-6)


def test_03_clean_keypoints_stay_valid_and_accurate(mapper, scene):
    rng = np.random.default_rng(7)
    cf = _frame(mapper, scene["keypoints_px"] + rng.normal(0, 0.5, (24, 2)))
    assert cf.valid and cf.reason == ""
    assert CK._published_error(cf, scene["H_court_to_img"])[0] < 0.02


def test_04_too_few_keypoints_still_fail_safe(mapper, scene):
    CMM, m, _ = mapper
    pts = scene["keypoints_px"].copy()
    coords = (pts * [m.size / WH[0], m.size / WH[1]])[None]
    conf = np.full((1, 24), 0.9)
    conf[0, 5:] = 0.01                         # only five confident keypoints
    CMM.decode = lambda heat, _c=coords, _f=conf: (_c, _f)
    cf = m.infer_batch([np.zeros((3, 2, 2), np.float32)], WH)[0]
    assert not cf.valid and cf.H_img_to_court is None


def test_05_the_residual_helper_is_unchanged_for_its_other_callers(scene):
    rng = np.random.default_rng(9)
    pts = scene["keypoints_px"] + rng.normal(0, 1.0, (24, 2))
    res, n = CF.court_fit_residual(pts)
    assert n == 24 and res is not None and res < 0.05
    assert CF.court_fit_residual(pts[:5]) == (None, 5)
