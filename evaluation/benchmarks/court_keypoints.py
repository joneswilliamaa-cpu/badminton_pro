"""
Court geometry benchmark (SYNTHETIC_ONLY).

PART A - THE VALIDATION/PUBLICATION INVARIANT (code, no model)
    player_tracking/court_mapper.py:CourtMapper.infer_batch decides validity from
    court_dataset_full.court_fit_residual (an image->court RANSAC fit, 0.25 m threshold, MEDIAN
    residual in metres), but PUBLISHES a different homography: a court->image RANSAC fit with a
    3 px threshold, inverted. This part feeds infer_batch keypoint sets with known truth (noise
    plus k shifted outliers) by replacing ONLY the heatmap decode, so every decision after the
    network is the production code, and measures the published homography's error over the
    court area on frames marked valid. Invariant: a frame marked valid must not publish a
    homography that misplaces the court by more than the validation bound (max_fit_residual_m).

PART B - THE COURT MODEL ON RENDERED COURTS
    The production checkpoint (rt.court-keypoints, REPLACEMENT_REQUIRED for commercial use; run
    here in development mode for technical evaluation only) on generated court images with an
    exact homography: valid rate, keypoint pixel error, reprojection error in metres, jitter on
    a static and a panning camera, and safe failure when there are no court lines or half the
    court is hidden. Rendered courts are not real venues: this measures behaviour, not accuracy
    on matches.
"""
from __future__ import annotations

import os
import time
from typing import Dict, List

import cv2
import numpy as np

from evaluation import core as C
from evaluation.metrics import geometry_metrics as GM
from evaluation.synthetic import court_scene as CS

ROOT = C.ROOT


def _grid_m():
    xs = np.linspace(0.2, CS.W_M - 0.2, 9)
    ys = np.linspace(0.3, CS.L_M - 0.3, 17)
    return np.array([[x, y] for y in ys for x in xs])


def _published_error(cf, H_true_c2i):
    """Median and max court-metre error of the published image->court homography over a grid
    of points on the court (the error every player court position inherits)."""
    if cf.H_img_to_court is None:
        return None
    g = _grid_m()
    img = GM.project(H_true_c2i, g)
    back = GM.project(cf.H_img_to_court, img)
    e = np.linalg.norm(back - g, axis=1)
    return float(np.median(e)), float(e.max())


def _mapper_with_points(base_cfg):
    """A CourtMapper whose network is replaced by `decode` returning the points we choose."""
    import player_tracking.court_mapper as CMM
    m = CMM.CourtMapper.__new__(CMM.CourtMapper)
    m.cfg = base_cfg
    m.device = "cpu"
    m.size = 640
    m.model = lambda x: x
    return CMM, m


def part_a(cfg: Dict, base_cfg: Dict, rng) -> Dict:
    import torch
    CMM, mapper = _mapper_with_points(base_cfg)
    real_decode = CMM.decode
    wh = (1280, 720)
    s = CS.scene(wh, rng)
    gt = s["keypoints_px"]
    bound = float(base_cfg["court"]["max_fit_residual_m"])
    rows = []
    try:
        for noise in cfg["keypoint_noise_px"]:
            for k in cfg["outlier_counts"]:
                for shift in cfg["outlier_shift_px"]:
                    n_trials = cfg["synthetic_keypoint_trials"] // (
                        len(cfg["keypoint_noise_px"]) * len(cfg["outlier_counts"]) *
                        len(cfg["outlier_shift_px"]))
                    stats = {"trials": 0, "valid": 0, "violations": 0, "published_none": 0,
                             "valid_errors": [], "rejected_but_publishable": 0}
                    for _ in range(max(n_trials, 10)):
                        pts = gt + rng.normal(0, noise, gt.shape)
                        out_idx = rng.choice(len(gt), size=k, replace=False) if k else []
                        for i in out_idx:
                            ang = rng.uniform(0, 2 * np.pi)
                            pts[i] += shift * np.array([np.cos(ang), np.sin(ang)])
                        coords = (pts * [mapper.size / wh[0], mapper.size / wh[1]])[None]
                        conf = np.full((1, len(gt)), 0.9)
                        CMM.decode = lambda heat, _c=coords, _f=conf: (_c, _f)
                        cf = mapper.infer_batch([np.zeros((3, 2, 2), np.float32)], wh)[0]
                        stats["trials"] += 1
                        err = _published_error(cf, s["H_court_to_img"])
                        if err is None:
                            stats["published_none"] += 1
                        if cf.valid:
                            stats["valid"] += 1
                            stats["valid_errors"].append(err[0])
                            if err[0] > bound:
                                stats["violations"] += 1
                        elif err is not None and err[0] <= bound:
                            stats["rejected_but_publishable"] += 1
                    ve = stats.pop("valid_errors")
                    stats.update({"noise_px": noise, "outliers": int(k), "shift_px": shift,
                                  "valid_rate": stats["valid"] / stats["trials"],
                                  "median_published_error_valid_m":
                                      float(np.median(ve)) if ve else None,
                                  "max_published_error_valid_m": float(np.max(ve)) if ve else None})
                    rows.append(stats)
    finally:
        CMM.decode = real_decode
    _ = torch
    total_valid = sum(r["valid"] for r in rows)
    viol = sum(r["violations"] for r in rows)
    worst = max((r["max_published_error_valid_m"] or 0) for r in rows)
    return {"rows": rows, "validation_bound_m": bound, "valid_frames": total_valid,
            "invariant_violations": viol,
            "published_homography_error_on_valid_frames_m": worst,
            "trials": sum(r["trials"] for r in rows)}


def part_b(cfg: Dict, base_cfg: Dict, rng) -> Dict:
    import torch
    from court_model import decode
    from src.components.detectors import CourtComponent
    t0 = time.perf_counter()
    comp = CourtComponent(base_cfg, device="cuda" if torch.cuda.is_available() else "cpu")
    load_s = time.perf_counter() - t0
    floor = float(base_cfg["court"]["keypoint_confidence_floor"])
    conditions = {}

    def infer(img, wh):
        chw = comp.preprocess(img)
        with torch.no_grad():
            x = torch.from_numpy(chw[None]).to(comp.impl.device)
            coords, conf = decode(torch.sigmoid(comp.impl.model(x)))
        pts = coords[0] * [wh[0] / comp.impl.size, wh[1] / comp.impl.size]
        cf = comp.detect_chunk([chw], wh)[0]
        return pts, conf[0], cf

    def evaluate(name, frames):
        res = {"frames": len(frames), "valid": 0, "kp_errors": [], "reproj": [],
               "pred_series": [], "err_series": [], "ms": []}
        for img, s in frames:
            t = time.perf_counter()
            pts, conf, cf = infer(img, s["frame_wh"])
            res["ms"].append(1000 * (time.perf_counter() - t))
            used = conf > floor
            res["valid"] += int(cf.valid)
            ke = GM.keypoint_errors(pts, s["keypoints_px"], used)
            if ke["n"]:
                res["kp_errors"].append(ke["median_px"])
            if cf.valid:
                res["reproj"].append(GM.reprojection_error_m(
                    cf.H_img_to_court, s["keypoints_px"], CS.CF.TEMPLATE_M)["median_m"])
            res["pred_series"].append(pts)
            res["err_series"].append(pts - s["keypoints_px"])
        conditions[name] = {
            "frames": res["frames"], "valid_rate": res["valid"] / res["frames"],
            "median_keypoint_error_px": (float(np.median(res["kp_errors"]))
                                         if res["kp_errors"] else None),
            "median_reprojection_error_m_valid": (float(np.median(res["reproj"]))
                                                  if res["reproj"] else None),
            "max_reprojection_error_m_valid": (float(np.max(res["reproj"]))
                                               if res["reproj"] else None),
            "prediction_jitter_px": GM.jitter(res["pred_series"]),
            "error_jitter_px": GM.jitter(res["err_series"]),
            "ms_per_frame_two_passes": float(np.median(res["ms"]))}

    n = int(cfg["rendered_frames"])
    for wh in [tuple(x) for x in cfg["rendered_resolutions"]]:
        s = CS.scene(wh, rng)
        static = [(CS.render(wh, s["H_court_to_img"], rng=rng), s) for _ in range(n)]
        evaluate("static_%dp" % wh[1], static)
    wh = (1280, 720)
    pan = []
    for i in range(n):
        s = CS.scene(wh, rng, pan_px=-80 + 160 * i / (n - 1), tilt_px=6 * np.sin(i / 5))
        pan.append((CS.render(wh, s["H_court_to_img"], rng=rng), s))
    evaluate("pan_tilt_720p", pan)
    s = CS.scene(wh, rng)
    hard = [(CS.render(wh, s["H_court_to_img"], rng=rng, noise_sigma=10, blur=7,
                       jpeg_quality=40), s) for _ in range(n // 2)]
    evaluate("noise_blur_jpeg40_720p", hard)
    occl = [(CS.render(wh, s["H_court_to_img"], rng=rng,
                       occlude=(0, 360, 1280, 720)), s) for _ in range(n // 2)]
    evaluate("near_half_hidden_720p", occl)
    blank = [(CS.render(wh, s["H_court_to_img"], rng=rng, draw_court=False), s)
             for _ in range(n // 2)]
    evaluate("no_court_lines_720p", blank)
    return {"conditions": conditions, "model_load_seconds": round(load_s, 2),
            "keypoint_confidence_floor": floor}


def run(cfg: Dict) -> List[Dict]:
    from player_tracking.config import load_config
    base = load_config()
    rng = np.random.default_rng(int(cfg.get("seed", 0)))
    cc = cfg["court"]
    out = []
    t0 = time.perf_counter()
    a = part_a(cc, base, rng)
    ra = C.new_record("court_geometry_invariant", model_id=None, model_sha256=None,
                      config=dict(cc, part="A", scenario="validation_vs_published"),
                      dataset_id="synthetic:court_keypoint_sets",
                      dataset_provenance="SYNTHETIC_GENERATED (evaluation/synthetic/court_scene.py)",
                      data_kind="SYNTHETIC", ground_truth_version=CS.GENERATOR_VERSION,
                      include_torch=True)
    ra["metrics"] = a
    ra["frame_count"] = a["trials"]
    ra["processing_seconds"] = round(time.perf_counter() - t0, 2)
    ra["failure_count"] = a["invariant_violations"]
    ra["acceptance"] = C.acceptance(
        {"published_homography_error_on_valid_frames_m":
         a["published_homography_error_on_valid_frames_m"]}, "court_geometry")
    ra["limitations"] = ["code invariant on generated keypoint sets; says nothing about the "
                         "court model's accuracy on real venues"]
    ra["evidence"] = ["player_tracking/court_mapper.py:CourtMapper.infer_batch",
                      "court_dataset_full.py:court_fit_residual"]
    C.decide(ra, "SYNTHETIC_ONLY")
    out.append(ra)
    t0 = time.perf_counter()
    b = part_b(cc, base, rng)
    ck = C.checkpoint_sha("rt.court-keypoints")
    rb = C.new_record("court_keypoints", model_id="rt.court-keypoints",
                      model_sha256=ck["disk_sha256"], config=dict(cc, part="B"),
                      dataset_id="synthetic:rendered_courts",
                      dataset_provenance="SYNTHETIC_GENERATED (evaluation/synthetic/court_scene.py)",
                      data_kind="SYNTHETIC", ground_truth_version=CS.GENERATOR_VERSION)
    rb["metrics"] = b
    rb["metrics"]["registry_hash_matches_disk"] = ck["matches_registry"]
    rb["frame_count"] = sum(v["frames"] for v in b["conditions"].values())
    rb["resolution"] = [list(x) for x in cc["rendered_resolutions"]]
    rb["processing_seconds"] = round(time.perf_counter() - t0, 2)
    rb["limitations"] = [
        "rendered courts (flat colours, no players, no crowd): not real venues",
        "the model is REPLACEMENT_REQUIRED for commercial use (trained partly on broadcast "
        "frames); this is a technical measurement only",
        "real-venue accuracy: NOT_EVALUATED_NO_ELIGIBLE_DATA (no cleared annotated court frames)"]
    rb["evidence"] = ["player_tracking/court_mapper.py", "evaluation/synthetic/court_scene.py"]
    C.decide(rb, "SYNTHETIC_ONLY")
    out.append(rb)
    return out
