"""
Error analysis for the pose evaluation: diagnose, on VALIDATION, before the test split.

Each question here was raised by a measurement, not by intuition, and each is answered
with a counted rule rather than an impression.

    python scripts/pose_error_analysis.py --split valid

QUESTION 1 - is the 11% left/right "swap rate" the model, or the labels?
    The swap rate came out near-uniform across all eight pairs, eyes and ears included.
    Genuine model confusion is joint-specific: wrists and ankles get confused far more
    than eyes. A uniform rate looks instead like whole PERSONS being mirrored. If the
    ground truth flips a person's sides, every pair of that person swaps at once, so the
    per-person swap count should be bimodal - near 0 or near all-8 - rather than
    scattered. That is a decisive, cheap test.

QUESTION 2 - why is COCO APM so far below APL?
    COCO splits medium/large by AREA at 96^2 = 9216 px^2. A 200 px tall badminton player
    is already far above that, so APM may rest on a handful of samples. Reporting a
    weak APM without saying how many persons it covers would be misleading.

QUESTION 3 - which failure categories actually carry the error?
    Rules are defined first, then counted, then compared. A category that does not
    separate is reported as not separating.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import sys

import cv2
import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.eval.pose_dataset import (COCO17_HYPHEN, CRITICAL, LR_PAIRS,  # noqa: E402
                                   N_KP, ROOT, load_split)
from src.eval.pose_metrics import (_r, keypoint_errors, norm_size,      # noqa: E402
                                   pck_per_keypoint)

OUT = os.path.join(HERE, "outputs", "pose_accuracy")


def load_predictions(split, include_leaked=False):
    """Re-run the production component so the analysis uses the same numbers as the
    evaluation, rather than a second inference path that might differ."""
    from src.components.pose_estimator import PoseEstimator
    import yaml
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
              encoding="utf-8") as f:
        pcfg = dict(yaml.safe_load(f)["pose"])
    pcfg["enabled"] = True
    est = PoseEstimator(pcfg, device="cuda", fp16=True)

    leak = set()
    p = os.path.join(OUT, "leaked_eval_images.json")
    if os.path.exists(p) and not include_leaked:
        with open(p, encoding="utf-8") as f:
            leak = set(json.load(f).get(split, []))
    samples = [s for s in load_split(split)[0] if s.file_name not in leak]

    by_image = collections.defaultdict(list)
    for i, s in enumerate(samples):
        by_image[s.file_name].append(i)
    pred = np.full((len(samples), N_KP, 2), np.nan)
    conf = np.full((len(samples), N_KP), np.nan)
    for fn, idxs in by_image.items():
        img = cv2.imread(os.path.join(ROOT, split, fn))
        if img is None:
            continue
        res = est.estimate_frame(img, [samples[i].bbox_xyxy for i in idxs],
                                 ["detected"] * len(idxs))
        for i, r in zip(idxs, res):
            if r.ok:
                pred[i] = np.array([[x, y] for x, y, _ in r.keypoints])
                conf[i] = np.array([c for _, _, c in r.keypoints])
    del est
    import torch
    torch.cuda.empty_cache()
    return samples, pred, conf


def swap_clustering(samples, gt, pred, norms, min_sep=0.10, max_err=0.20):
    """
    Per-person swap counts. Bimodal => whole-person mirroring; scattered => per-joint.
    """
    per_person_swaps, per_person_eval = [], []
    for i in range(len(samples)):
        sw = ev = 0
        for li, ri in LR_PAIRS:
            gL, gR, pL, pR = gt[i, li], gt[i, ri], pred[i, li], pred[i, ri]
            if not np.isfinite([gL, gR, pL, pR]).all():
                continue
            sep = np.linalg.norm(gL - gR)
            if sep < min_sep * norms[i]:
                continue
            ev += 1
            direct = np.linalg.norm(pL - gL) + np.linalg.norm(pR - gR)
            cross = np.linalg.norm(pL - gR) + np.linalg.norm(pR - gL)
            if cross < direct and cross / 2.0 <= max_err * norms[i]:
                sw += 1
        per_person_swaps.append(sw)
        per_person_eval.append(ev)

    sw = np.array(per_person_swaps)
    ev = np.array(per_person_eval)
    usable = ev >= 6            # persons where most pairs could be judged
    frac = np.where(ev > 0, sw / np.maximum(ev, 1), np.nan)
    hist = collections.Counter(sw[usable].tolist())
    mostly_flipped = int((frac[usable] >= 0.75).sum())
    mostly_clean = int((frac[usable] <= 0.125).sum())
    middling = int(usable.sum()) - mostly_flipped - mostly_clean
    return {
        "persons_with_at_least_6_evaluable_pairs": int(usable.sum()),
        "swap_count_histogram": {str(k): int(v) for k, v in sorted(hist.items())},
        "persons_mostly_flipped_ge_75pct": mostly_flipped,
        "persons_mostly_clean_le_12.5pct": mostly_clean,
        "persons_in_between": middling,
        "bimodal": bool(middling <= 0.25 * max(usable.sum(), 1)),
        "interpretation": (
            "A whole-person mirror shows up as a person with nearly ALL pairs swapped. "
            "Scattered per-joint confusion shows up as persons with one or two. The "
            "histogram distinguishes them."),
    }


def flip_test(samples, gt, pred, norms):
    """
    If the ground truth for a person is mirrored, then MIRRORING THE GROUND-TRUTH SIDES
    should reduce that person's error dramatically. This measures exactly that, which is
    a stronger statement than the swap heuristic.
    """
    swapped_gt = gt.copy()
    for li, ri in LR_PAIRS:
        swapped_gt[:, [li, ri]] = gt[:, [ri, li]]
    d_direct = np.linalg.norm(pred - gt, axis=2)
    d_flip = np.linalg.norm(pred - swapped_gt, axis=2)
    md, mf = np.nanmean(d_direct, axis=1), np.nanmean(d_flip, axis=1)
    better_flipped = mf < md
    n = np.asarray(norms, float)
    # only count it when the flipped version is not merely better but GOOD
    strong = better_flipped & (mf <= 0.10 * n) & (md > 0.10 * n)
    return {
        "persons": int(np.isfinite(md).sum()),
        "persons_where_flipping_gt_reduces_error": int(better_flipped.sum()),
        "share": _r(better_flipped.mean()),
        "persons_where_flipped_is_good_and_direct_is_not": int(strong.sum()),
        "strong_share": _r(strong.mean()),
        "median_error_direct_px": _r(np.nanmedian(md)),
        "median_error_flipped_px": _r(np.nanmedian(mf)),
        "interpretation": (
            "`strong` counts persons whose keypoints are accurate ONLY after mirroring "
            "the ground-truth sides - the signature of a mirrored label, not of a "
            "model that simply missed the limb."),
    }


def coco_area_bands(samples):
    a = np.array([s.area for s in samples], float)
    return {
        "coco_medium_1024_to_9216_px2": int(((a >= 32 ** 2) & (a < 96 ** 2)).sum()),
        "coco_large_over_9216_px2": int((a >= 96 ** 2).sum()),
        "coco_small_under_1024_px2": int((a < 32 ** 2).sum()),
        "area_p10_p50_p90": [_r(np.percentile(a, q)) for q in (10, 50, 90)],
        "note": "COCO keypoint AP splits medium/large by AREA at 96^2 = 9216 px^2. "
                "Badminton player boxes are mostly far above that, so APM rests on a "
                "small subset and APL carries the result.",
    }


def failure_categories(samples, gt, pred, conf, norms):
    """
    Defined rules, counted, compared. Nothing is attributed on appearance alone.
    """
    d, dn = keypoint_errors(gt, pred, norms)
    per_person = np.nanmedian(dn, axis=1)
    ok = np.isfinite(per_person)
    heights = np.array([s.box_height for s in samples], float)
    areas = np.array([s.area for s in samples], float)

    # crop truncation: a GT keypoint outside the annotated box
    trunc = np.zeros(len(samples), bool)
    for i, s in enumerate(samples):
        x1, y1, x2, y2 = s.bbox_xyxy
        k = gt[i]
        trunc[i] = bool(((k[:, 0] < x1 - 2) | (k[:, 0] > x2 + 2)
                         | (k[:, 1] < y1 - 2) | (k[:, 1] > y2 + 2)).any())

    # blur: variance of Laplacian inside the player box, per image
    blur = np.full(len(samples), np.nan)
    cache = {}
    for i, s in enumerate(samples):
        if s.file_name not in cache:
            cache[s.file_name] = cv2.imread(os.path.join(ROOT, s.split, s.file_name),
                                            cv2.IMREAD_GRAYSCALE)
            if len(cache) > 64:
                cache = {s.file_name: cache[s.file_name]}
        g = cache.get(s.file_name)
        if g is None:
            continue
        x1, y1, x2, y2 = [int(round(v)) for v in s.bbox_xyxy]
        x1, y1 = max(0, x1), max(0, y1)
        x2, y2 = min(g.shape[1], x2), min(g.shape[0], y2)
        if x2 - x1 > 4 and y2 - y1 > 4:
            blur[i] = float(cv2.Laplacian(g[y1:y2, x1:x2].astype(np.float32),
                                          cv2.CV_32F).var())

    # player overlap: another annotated person's box overlapping this one
    by_img = collections.defaultdict(list)
    for i, s in enumerate(samples):
        by_img[s.file_name].append(i)
    overlap = np.zeros(len(samples), bool)
    for _fn, idxs in by_img.items():
        for i in idxs:
            for j in idxs:
                if i == j:
                    continue
                a1 = samples[i].bbox_xyxy
                b1 = samples[j].bbox_xyxy
                ix = max(0.0, min(a1[2], b1[2]) - max(a1[0], b1[0]))
                iy = max(0.0, min(a1[3], b1[3]) - max(a1[1], b1[1]))
                if ix * iy > 0.1 * (a1[2] - a1[0]) * (a1[3] - a1[1]):
                    overlap[i] = True

    blur_cut = np.nanpercentile(blur, 25)
    cats = {
        "small_player_box_height_under_p25": heights < np.percentile(heights, 25),
        "coco_medium_area_under_9216px2": areas < 96 ** 2,
        "gt_keypoint_outside_its_own_box": trunc,
        "low_sharpness_laplacian_under_p25": blur < blur_cut,
        "overlapping_annotated_player": overlap,
        "low_mean_confidence_under_0.5": np.nanmean(conf, axis=1) < 0.5,
    }
    base = float(np.nanmedian(per_person[ok]))
    rows = []
    for name, mask in cats.items():
        m = mask & ok
        inv = (~mask) & ok
        rows.append({
            "category": name,
            "n": int(m.sum()),
            "share_of_persons": _r(m.sum() / max(ok.sum(), 1)),
            "median_normalised_error": _r(np.nanmedian(per_person[m]))
            if m.any() else None,
            "median_normalised_error_of_the_rest": _r(np.nanmedian(per_person[inv]))
            if inv.any() else None,
            "ratio_vs_rest": (_r(np.nanmedian(per_person[m])
                                 / max(np.nanmedian(per_person[inv]), 1e-9))
                              if m.any() and inv.any() else None),
        })
    rows.sort(key=lambda r: -(r["ratio_vs_rest"] or 0))
    return {"overall_median_normalised_error": _r(base),
            "definitions": {
                "small_player_box_height_under_p25":
                    f"box height < {np.percentile(heights, 25):.1f} px (p25 of this split)",
                "coco_medium_area_under_9216px2": "COCO 'medium' area band",
                "gt_keypoint_outside_its_own_box":
                    "at least one GT keypoint lies outside the annotated bbox",
                "low_sharpness_laplacian_under_p25":
                    f"Laplacian variance in the crop < {blur_cut:.1f} (p25 of this split)",
                "overlapping_annotated_player":
                    "another annotated person's box covers >10% of this one",
                "low_mean_confidence_under_0.5":
                    "mean predicted keypoint confidence < 0.5"},
            "categories": rows}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="valid")
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)

    samples, pred, conf = load_predictions(a.split)
    gt = np.stack([s.kp for s in samples])
    norms = np.array([norm_size(s.bbox_xywh) for s in samples], float)
    ok = np.array([np.isfinite(pred[i]).all() for i in range(len(samples))])
    samples = [s for i, s in enumerate(samples) if ok[i]]
    gt, pred, conf, norms = gt[ok], pred[ok], conf[ok], norms[ok]
    print(f"{a.split}: {len(samples)} persons with a pose", flush=True)

    doc = {
        "split": a.split,
        "persons": len(samples),
        "Q1_swap_clustering": swap_clustering(samples, gt, pred, norms),
        "Q1b_ground_truth_mirror_test": flip_test(samples, gt, pred, norms),
        "Q2_coco_area_bands": coco_area_bands(samples),
        "Q3_failure_categories": failure_categories(samples, gt, pred, conf, norms),
    }
    p = os.path.join(OUT, f"error_analysis_{a.split}.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1, default=str)

    q1 = doc["Q1_swap_clustering"]
    print("\nQ1 per-person swap counts (persons with >=6 evaluable pairs):")
    print("  histogram", q1["swap_count_histogram"])
    print(f"  mostly flipped (>=75% of pairs): {q1['persons_mostly_flipped_ge_75pct']}")
    print(f"  mostly clean   (<=12.5%):        {q1['persons_mostly_clean_le_12.5pct']}")
    print(f"  in between:                      {q1['persons_in_between']}")
    print(f"  bimodal: {q1['bimodal']}")
    q1b = doc["Q1b_ground_truth_mirror_test"]
    print(f"\nQ1b mirroring the GT sides helps {q1b['persons_where_flipping_gt_reduces_error']}"
          f"/{q1b['persons']} persons ({q1b['share']}); strongly for "
          f"{q1b['persons_where_flipped_is_good_and_direct_is_not']} "
          f"({q1b['strong_share']})")
    print(f"\nQ2 COCO area bands: {doc['Q2_coco_area_bands']}")
    print("\nQ3 failure categories (median normalised error vs the rest):")
    for r in doc["Q3_failure_categories"]["categories"]:
        print(f"  {r['category']:<42}n={r['n']:>4} err={r['median_normalised_error']} "
              f"rest={r['median_normalised_error_of_the_rest']} ratio={r['ratio_vs_rest']}")
    print(f"\n-> {p}")


if __name__ == "__main__":
    main()
