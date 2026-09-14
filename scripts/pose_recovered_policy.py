"""
STEP 3 - measure what a RECOVERED detection's pose is actually worth.

    python scripts/pose_recovered_policy.py

THE QUESTION
    `detected` and `predicted` are settled: a real detector observation may be posed, a
    Kalman prediction may not. `recovered` is the one that needs evidence. It IS a real
    detector observation - `detection_recovery` accepts a box only in the confidence band
    [0.10, 0.60) that also passes IoU, geometry, staleness and court gates against an
    existing confirmed track - but it is a WEAK one, and treating it as equivalent to a
    stage-1 detection without measuring is exactly the assumption the brief forbids.

HOW IT IS MEASURED, AND WHAT THAT MEASUREMENT CANNOT SEE
    The pose ground truth is a still-image corpus with no tracker and therefore no
    provenance. What it does have is the production person detector, so each annotated
    person can be matched to the detector's own box and the pose can be scored on
    RECOVERY-BAND boxes (detector confidence in [0.10, 0.60)) against STAGE-1 boxes
    (>= 0.60), with the ground-truth box as a common control.

    That isolates the part of `recovered` that pose actually cares about - the BOX - and
    it is the only part this corpus can speak to. It cannot model the tracker gates a
    production recovery must also pass, which constrain WHICH PERSON the box is, not how
    tightly it frames them. So this is evidence about box quality, stated as such.

THE DECISION RULE IS DECLARED BEFORE THE RUN
    `DECISION_RULE` below. The default stays NOT_ATTEMPTED unless the measurement clears
    the bar; "no evidence" resolves to "not allowed", never to "probably fine".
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

import torch                                                          # noqa: E402
import yaml                                                           # noqa: E402

from scripts.eval_pose_accuracy import (_iou, leaked_files,           # noqa: E402
                                        pose_config, run_pose)
from src.eval.pose_dataset import N_KP, ROOT, load_split              # noqa: E402
from src.eval.pose_metrics import norm_size                           # noqa: E402

OUT = os.path.join(HERE, "outputs", "pose_quality")
SPLIT = "valid"
PCK_ALPHA = 0.10

# Read from configs/tracking.yaml at runtime; these are the documented values and are
# asserted against the file so a config change cannot silently invalidate this analysis.
EXPECTED_BAND = (0.10, 0.60)

DECISION_RULE = {
    "default": "RECOVERED -> NOT_ATTEMPTED",
    "promote_to": "RECOVERED -> allowed, capped at MEDIUM",
    "conditions_all_required": {
        "min_persons_in_recovery_band": 20,
        "max_pck_gap_vs_stage1_band": 0.05,
        "max_pck_gap_vs_ground_truth_boxes": 0.05,
    },
    "note": "the cap is MEDIUM even on success: a weak detection is not evidence for a "
            "HIGH-quality claim, and nothing in this corpus can measure the tracker "
            "gates a production recovery also passes",
}


def recovery_band():
    with open(os.path.join(HERE, "configs", "tracking.yaml"), encoding="utf-8") as f:
        base = yaml.safe_load(f)
    r = base["detection_recovery"]
    lo = float(r["min_candidate_confidence"])
    hi = float(r["max_candidate_confidence"])
    if (round(lo, 4), round(hi, 4)) != EXPECTED_BAND:
        raise SystemExit(f"detection_recovery band moved to [{lo}, {hi}); this analysis "
                         f"was written for {EXPECTED_BAND}. Re-derive before trusting it.")
    return lo, hi


def detected_boxes_with_confidence(samples, iou_min=0.5):
    """Match each ground-truth person to the production detector's box, keeping its score."""
    from player_tracking.config import load_config
    from src.components.detectors import PersonComponent
    from src.components.rfdetr_backend import preprocess_detect

    base = load_config()
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    base["detector"]["min_confidence"] = cfg["detector_overrides"]["person_min_confidence"]
    det = PersonComponent(base, fp16=True, batch=8)

    by_image = collections.defaultdict(list)
    for i, s in enumerate(samples):
        by_image[(s.split, s.file_name)].append(i)

    boxes = [None] * len(samples)
    confs = [None] * len(samples)
    ious = [None] * len(samples)
    for (split, fn), idxs in by_image.items():
        img = cv2.imread(os.path.join(ROOT, split, fn))
        if img is None:
            continue
        h, w = img.shape[:2]
        dets = det.detect_chunk([preprocess_detect(img)], (w, h))[0]
        cand = [(list(d.bbox_xyxy), float(d.confidence)) for d in dets]
        used = set()
        for i in idxs:
            g = samples[i].bbox_xyxy
            best, best_iou = None, iou_min
            for k, (c, _) in enumerate(cand):
                if k in used:
                    continue
                v = _iou(g, c)
                if v >= best_iou:
                    best, best_iou = k, v
            if best is not None:
                used.add(best)
                boxes[i], confs[i] = cand[best][0], cand[best][1]
                ious[i] = best_iou
    del det
    torch.cuda.empty_cache()
    return boxes, confs, ious


def per_person_pck(samples, pred, idx):
    out = []
    for i in idx:
        if not np.isfinite(pred[i]).all():
            out.append(np.nan)
            continue
        d = np.linalg.norm(pred[i] - samples[i].kp, axis=1)
        out.append(float((d <= PCK_ALPHA * norm_size(samples[i].bbox_xywh)).mean()))
    return np.array(out, float)


def summarise(name, pck, extra=None) -> dict:
    v = pck[np.isfinite(pck)]
    d = {"arm": name, "persons": int(v.size),
         "mean_per_person_pck": round(float(v.mean()), 4) if v.size else None,
         "median_per_person_pck": round(float(np.median(v)), 4) if v.size else None,
         "share_below_0.5": round(float((v < 0.5).mean()), 4) if v.size else None}
    if extra:
        d.update(extra)
    return d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default=SPLIT, choices=["valid"])
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    lo, hi = recovery_band()

    samples, _ = load_split(a.split)
    leaked = leaked_files(a.split)
    kept = [s for s in samples if s.file_name not in leaked]
    print(f"{a.split}: {len(kept)} persons (leak-free)", flush=True)

    print("production person detector ...", flush=True)
    boxes, confs, ious = detected_boxes_with_confidence(kept)
    matched = [i for i, b in enumerate(boxes) if b is not None]
    band = [i for i in matched if lo <= confs[i] < hi]
    stage1 = [i for i in matched if confs[i] >= hi]
    print(f"  matched {len(matched)}/{len(kept)}; recovery band [{lo}, {hi}) "
          f"= {len(band)}; stage-1 >= {hi} = {len(stage1)}", flush=True)

    from src.components.pose_estimator import PoseEstimator
    pcfg, _ = pose_config()
    est = PoseEstimator(pcfg, device="cuda", fp16=True)

    print("pose over DETECTOR boxes ...", flush=True)
    pred_det, _c, _s, _t = run_pose(est, kept, boxes=boxes)
    print("pose over GROUND-TRUTH boxes (control) ...", flush=True)
    pred_gt, _c2, _s2, _t2 = run_pose(est, kept)

    arms = {
        "recovery_band_detector_boxes": summarise(
            "recovery_band_detector_boxes", per_person_pck(kept, pred_det, band),
            {"detector_confidence_band": [lo, hi],
             "mean_matched_iou": round(float(np.mean([ious[i] for i in band])), 4)
             if band else None}),
        "stage1_detector_boxes": summarise(
            "stage1_detector_boxes", per_person_pck(kept, pred_det, stage1),
            {"detector_confidence_band": [hi, 1.0],
             "mean_matched_iou": round(float(np.mean([ious[i] for i in stage1])), 4)
             if stage1 else None}),
        "ground_truth_boxes_same_recovery_band_persons": summarise(
            "ground_truth_boxes_same_recovery_band_persons",
            per_person_pck(kept, pred_gt, band)),
        "ground_truth_boxes_same_stage1_persons": summarise(
            "ground_truth_boxes_same_stage1_persons",
            per_person_pck(kept, pred_gt, stage1)),
    }

    rb = arms["recovery_band_detector_boxes"]
    s1 = arms["stage1_detector_boxes"]
    gt_rb = arms["ground_truth_boxes_same_recovery_band_persons"]
    cond = DECISION_RULE["conditions_all_required"]
    checks = {
        "min_persons_in_recovery_band": (rb["persons"] >= cond[
            "min_persons_in_recovery_band"], rb["persons"]),
    }
    if rb["mean_per_person_pck"] is not None and s1["mean_per_person_pck"] is not None:
        gap1 = round(s1["mean_per_person_pck"] - rb["mean_per_person_pck"], 4)
        checks["max_pck_gap_vs_stage1_band"] = (
            gap1 <= cond["max_pck_gap_vs_stage1_band"], gap1)
    else:
        checks["max_pck_gap_vs_stage1_band"] = (False, None)
    if rb["mean_per_person_pck"] is not None and gt_rb["mean_per_person_pck"] is not None:
        gap2 = round(gt_rb["mean_per_person_pck"] - rb["mean_per_person_pck"], 4)
        checks["max_pck_gap_vs_ground_truth_boxes"] = (
            gap2 <= cond["max_pck_gap_vs_ground_truth_boxes"], gap2)
    else:
        checks["max_pck_gap_vs_ground_truth_boxes"] = (False, None)

    passed = all(v[0] for v in checks.values())
    decision = ("RECOVERED_ALLOWED_MAX_MEDIUM" if passed else "RECOVERED_NOT_ATTEMPTED")

    # The declared rule is a POINT-ESTIMATE rule. With 24 persons in the band the point
    # estimate carries real uncertainty, so the interval is published next to the verdict
    # rather than left for a reader to wonder about. It does NOT change the verdict -
    # moving a bar after seeing the number it was written to judge is the failure mode
    # this whole file is arranged to avoid.
    rng = np.random.default_rng(20260824)
    a_v = per_person_pck(kept, pred_det, band)
    b_v = per_person_pck(kept, pred_det, stage1)
    a_v, b_v = a_v[np.isfinite(a_v)], b_v[np.isfinite(b_v)]
    gaps = np.array([b_v[rng.integers(0, b_v.size, b_v.size)].mean()
                     - a_v[rng.integers(0, a_v.size, a_v.size)].mean()
                     for _ in range(4000)])
    ci = [round(float(np.percentile(gaps, 2.5)), 4),
          round(float(np.percentile(gaps, 97.5)), 4)]

    doc = {
        "split": a.split,
        "question": "may a RECOVERED detection be posed, and if so at what maximum "
                    "quality",
        "decision_rule": DECISION_RULE,
        "recovery_band_from_config": [lo, hi],
        "persons_leak_free": len(kept),
        "detector_matched": len(matched),
        "detector_missed": len(kept) - len(matched),
        "arms": arms,
        "checks": {k: {"passed": bool(v[0]), "value": v[1]} for k, v in checks.items()},
        "uncertainty": {
            "statistic": "stage-1 mean per-person PCK minus recovery-band mean",
            "point_estimate": checks["max_pck_gap_vs_stage1_band"][1],
            "bootstrap_95ci": ci,
            "n_recovery_band": int(a_v.size),
            "reading": (f"the declared 0.05 bar is inside the interval {ci}, so the "
                        f"measurement is consistent with a gap larger than the bar as "
                        f"well as with no gap at all. The verdict follows the rule as "
                        f"declared; the interval is what a reader needs to judge how "
                        f"much weight it carries."
                        if ci[1] > cond["max_pck_gap_vs_stage1_band"] else
                        f"the whole interval {ci} sits below the declared 0.05 bar"),
        },
        "decision": decision,
        "what_this_cannot_measure": [
            "the tracker gates a production recovery must also pass (IoU against the "
            "Kalman prediction, box geometry ratios, staleness, court distance) - this "
            "corpus has no tracker, so the analysis speaks to BOX QUALITY only",
            "identity: a recovered box is asserted to be the SAME PLAYER as an existing "
            "track, and nothing here tests that claim",
        ],
    }
    p = os.path.join(OUT, "recovered_policy.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)

    print()
    for k, v in arms.items():
        print(f"  {k:48s} n={v['persons']:4d} PCK={v['mean_per_person_pck']}")
    print()
    for k, v in checks.items():
        print(f"  {'PASS' if v[0] else 'FAIL'}  {k} = {v[1]}")
    print(f"\nDECISION: {decision}\n-> {p}")


if __name__ == "__main__":
    main()
