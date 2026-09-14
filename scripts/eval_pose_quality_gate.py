"""
STEP 10 - evaluate the LOCKED quality gate on the leak-free frozen test split.

    python scripts/eval_pose_quality_gate.py --split test

ONE PASS, AFTER THE POLICY IS FROZEN
    Every number the gate uses comes from `pose_quality_thresholds.json`, which was
    selected on the validation split and carries a decision lock this script refuses to
    run without. Nothing here is tuned; this measures a fixed policy.

THE PROPERTY BEING TESTED
    A quality gate that cannot separate quality is decorative metadata. So the headline
    result is not "the gate ran" - it is whether HIGH poses are MEASURABLY better than
    LOW ones, on the same split, by the same metric, with the bucket sizes stated so a
    two-person LOW bucket cannot masquerade as a finding.

THE GATE ITSELF IS THE PRODUCTION OBJECT
    `PoseQualityGate.evaluate` is called on real `PoseResult`s, exactly as
    `unified_pipeline._pose_for` calls it. There is no evaluation-only reimplementation of
    the grading rule, because a reimplementation is a second thing that can be right while
    production is wrong.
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

from scripts.eval_pose_accuracy import (court_regions, leaked_files,  # noqa: E402
                                        pose_config)
from scripts.pose_recovered_policy import (detected_boxes_with_confidence,  # noqa: E402
                                           recovery_band)
from src.components.pose_quality import (HIGH, LOW, MEDIUM, MISSING,  # noqa: E402
                                         NOT_ATTEMPTED, PoseQualityGate,
                                         THRESHOLDS_PATH, Thresholds,
                                         court_distance_from_position)
from src.eval.pose_dataset import LR_PAIRS, N_KP, ROOT, load_split, sha256_file  # noqa: E402
from src.eval.pose_metrics import (bootstrap_ci, coco_keypoint_ap,    # noqa: E402
                                   per_keypoint_table, norm_size)

OUT = os.path.join(HERE, "outputs", "pose_quality")
PCK_ALPHA = 0.10
WRISTS = (9, 10)


def run_pose_results(est, samples, boxes=None):
    """Production pose, keeping the `PoseResult` objects the gate consumes."""
    by_image = collections.defaultdict(list)
    for i, s in enumerate(samples):
        by_image[(s.split, s.file_name)].append(i)
    out = [None] * len(samples)
    for (split, fn), idxs in by_image.items():
        img = cv2.imread(os.path.join(ROOT, split, fn))
        if img is None:
            continue
        bxs = {i: (boxes[i] if boxes is not None else samples[i].bbox_xyxy)
               for i in idxs}
        keep = [i for i in idxs if bxs[i] is not None]
        if not keep:
            continue
        res = est.estimate_frame(img, [bxs[i] for i in keep], ["detected"] * len(keep))
        for i, r in zip(keep, res):
            out[i] = r
    return out


def bucket_metrics(samples, results, gated, label, idx) -> dict:
    """PCK, AP and error for one quality bucket, on the persons it contains."""
    idx = [i for i in idx if results[i] is not None and results[i].ok]
    if not idx:
        return {"quality": label, "persons": 0}
    gt = np.stack([samples[i].kp for i in idx])
    pred = np.stack([np.array([[x, y] for x, y, _ in results[i].keypoints])
                     for i in idx])
    conf = np.stack([np.array([c for _, _, c in results[i].keypoints]) for i in idx])
    norms = np.array([norm_size(samples[i].bbox_xywh) for i in idx], float)
    d = np.linalg.norm(pred - gt, axis=2)
    thr = norms[:, None] * PCK_ALPHA

    mirrored = gt.copy()
    for li, ri in LR_PAIRS:
        mirrored[:, [li, ri]] = gt[:, [ri, li]]
    dm = np.linalg.norm(pred - mirrored, axis=2)
    use_m = dm.mean(1) < d.mean(1)
    d_sa = np.where(use_m[:, None], dm, d)

    clips = np.array([samples[i].clip for i in idx])
    lo, hi = bootstrap_ci((d <= thr).ravel().astype(float), np.repeat(clips, N_KP))
    ap = coco_keypoint_ap([samples[i] for i in idx], pred,
                          [float(np.nanmean(conf[k])) for k in range(len(idx))])
    return {
        "quality": label,
        "persons": len(idx),
        "distinct_clips": int(len(set(clips))),
        "PCK@0.10": round(float((d <= thr).mean()), 4),
        "PCK@0.10_ci95": [lo, hi],
        "PCK@0.10_side_agnostic": round(float((d_sa <= thr).mean()), 4),
        "PCK@0.05": round(float((d <= norms[:, None] * 0.05).mean()), 4),
        "PCK@0.20": round(float((d <= norms[:, None] * 0.20).mean()), 4),
        "per_person_PCK@0.10": round(float((d <= thr).mean(1).mean()), 4),
        "median_pixel_error": round(float(np.median(d)), 4),
        "p90_pixel_error": round(float(np.percentile(d, 90)), 4),
        "wrist_PCK@0.10": round(float((d[:, list(WRISTS)]
                                       <= thr[:, [0, 0]]).mean()), 4),
        "wrist_p90_pixel_error": round(float(np.percentile(d[:, list(WRISTS)], 90)), 4),
        "whole_person_mirrored_share": round(float(use_m.mean()), 4),
        "AP": ap.get("AP"), "AP50": ap.get("AP50"), "AP75": ap.get("AP75"),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="test", choices=["valid", "test"])
    ap.add_argument("--no-court", action="store_true")
    ap.add_argument("--no-recovered", action="store_true")
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)

    th = Thresholds.load(THRESHOLDS_PATH)
    print(f"locked thresholds: {json.dumps(th.confidence)}", flush=True)
    print(f"locked at {th.lock['locked_at']} on split "
          f"{th.lock['selection_split']!r}", flush=True)

    samples, _ = load_split(a.split)
    leaked = leaked_files(a.split)
    kept = [s for s in samples if s.file_name not in leaked]
    print(f"{a.split}: {len(kept)} persons (leak-free; {len(samples) - len(kept)} "
          f"excluded from {len(leaked)} leaked images)", flush=True)

    court_y = [None] * len(kept)
    court_stats = {}
    if not a.no_court:
        print("court regions ...", flush=True)
        _r, court_y, court_stats = court_regions(kept)

    from src.components.pose_estimator import PoseEstimator
    pcfg, _ = pose_config()
    est = PoseEstimator(pcfg, device="cuda", fp16=True)
    digest_before = sha256_digest(est)

    print("pose over ground-truth boxes ...", flush=True)
    results = run_pose_results(est, kept)

    gate = PoseQualityGate(th, enabled=True, emit_low_quality_keypoints=False,
                           include_quality_metadata=True,
                           recovered_max_status="MEDIUM")
    gated = [gate.evaluate(results[i], "detected", kept[i].bbox_xyxy,
                           court_distance_from_position(court_y[i]))
             for i in range(len(kept))]
    by_status = collections.defaultdict(list)
    for i, g in enumerate(gated):
        by_status[g["status"]].append(i)

    levels = [bucket_metrics(kept, results, gated, lab, by_status.get(lab, []))
              for lab in (HIGH, MEDIUM, LOW)]
    overall = bucket_metrics(kept, results, gated, "ALL", list(range(len(kept))))

    # ---- THE ACCEPTANCE PROPERTY
    got = {r["quality"]: r for r in levels}
    sep = None
    if got[HIGH].get("persons") and got[LOW].get("persons"):
        sep = round(got[HIGH]["PCK@0.10"] - got[LOW]["PCK@0.10"], 4)
    monotone = all(x is not None for x in
                   (got[HIGH].get("PCK@0.10"), got[MEDIUM].get("PCK@0.10"),
                    got[LOW].get("PCK@0.10"))) and (
        got[LOW]["PCK@0.10"] < got[MEDIUM]["PCK@0.10"] < got[HIGH]["PCK@0.10"])

    # ---- court region, within the gate's own labels
    cd = [g["quality"]["court_distance"] for g in gated]
    by_region = {}
    med_box = {}
    for reg in ("NEAR", "FAR", "UNKNOWN"):
        idx = [i for i, v in enumerate(cd) if v == reg]
        if idx:
            by_region[reg] = bucket_metrics(kept, results, gated, reg, idx)
            by_region[reg]["median_box_norm_px"] = round(float(np.median(
                [norm_size(kept[i].bbox_xywh) for i in idx])), 1)
            med_box[reg] = by_region[reg]["median_box_norm_px"]
            hi_idx = [i for i in idx if gated[i]["status"] == HIGH]
            by_region[reg]["HIGH_only"] = bucket_metrics(
                kept, results, gated, f"{reg}_HIGH", hi_idx)
    # THE SAME PERSPECTIVE SANITY CHECK THE CALIBRATION APPLIES. A far-court player is
    # farther from the camera and must appear SMALLER. If that fails, the near/far labels
    # on this corpus contradict the optics that produced them, and every number stratified
    # by them - including any claim that one half of the court is harder - is unsupported.
    trustworthy = (med_box.get("NEAR") is not None and med_box.get("FAR") is not None
                   and med_box["FAR"] < med_box["NEAR"])
    court_label_sanity = {
        "check": "median box size FAR < NEAR",
        "median_box_norm_px": med_box,
        "passed": bool(trustworthy),
        "consequence": ("court-stratified results below are reportable"
                        if trustworthy else
                        "COURT-STRATIFIED RESULTS BELOW ARE NOT SUPPORTED. The FAR group "
                        "has LARGER boxes than the NEAR group, so the labels contradict "
                        "perspective. No near/far accuracy claim may be drawn from them, "
                        "and none is."),
    }

    # ---- provenance arm: does the gate behave on recovery-band boxes
    recovered_arm = None
    if not a.no_recovered:
        print("recovery-band detector boxes ...", flush=True)
        lo, hi = recovery_band()
        boxes, confs, _ious = detected_boxes_with_confidence(kept)
        band = [i for i, b in enumerate(boxes)
                if b is not None and lo <= confs[i] < hi]
        stage1 = [i for i, b in enumerate(boxes)
                  if b is not None and confs[i] >= hi]
        res_det = run_pose_results(est, kept, boxes=boxes)
        # Each box is graded under the provenance it would ACTUALLY carry in production:
        # a recovery-band box is what the tracker calls `recovered`, a stage-1 box is
        # `detected`. Grading both as `recovered` would apply the MEDIUM cap to the
        # control arm and make the two look alike for the wrong reason.
        in_band = set(band)
        g_rec = [gate.evaluate(res_det[i],
                               "recovered" if i in in_band else "detected",
                               boxes[i], court_distance_from_position(court_y[i]))
                 if boxes[i] is not None else None for i in range(len(kept))]
        recovered_arm = {
            "recovery_band": [lo, hi],
            "persons_in_band": len(band),
            "persons_stage1": len(stage1),
            "band_metrics": bucket_metrics(kept, res_det, g_rec,
                                           "recovery_band", band),
            "stage1_metrics": bucket_metrics(kept, res_det, g_rec, "stage1", stage1),
            "band_status_counts": dict(collections.Counter(
                g_rec[i]["status"] for i in band)),
            "stage1_status_counts": dict(collections.Counter(
                g_rec[i]["status"] for i in stage1)),
            "cap_effect": "recovered poses are capped at MEDIUM, so no band pose can be "
                          "HIGH regardless of its confidence",
        }

    doc = {
        "split": a.split,
        "leak_policy": "leak-free: cross-split pixel duplicates excluded",
        "thresholds": th.digest(),
        "decision_lock": th.lock,
        "checkpoint_sha256_before": digest_before,
        "persons": len(kept),
        "coverage": {
            "eligible_players": len(kept),
            "attempted": sum(1 for g in gated if g["attempted"]),
            "poses_produced": sum(1 for r in results if r is not None and r.ok),
            "status_counts": {k: len(v) for k, v in sorted(by_status.items())},
            "status_shares": {k: round(len(v) / max(len(kept), 1), 4)
                              for k, v in sorted(by_status.items())},
            "missing_or_failed": len(by_status.get(MISSING, [])),
            "not_attempted": len(by_status.get(NOT_ATTEMPTED, [])),
        },
        "overall": overall,
        "by_quality_level": levels,
        "separation": {
            "HIGH_minus_LOW_PCK@0.10": sep,
            "monotone_HIGH_gt_MEDIUM_gt_LOW": bool(monotone),
            "acceptance": ("PASS" if (monotone and sep is not None and sep > 0)
                           else "FAIL"),
            "note": "a quality gate whose labels do not track measured accuracy is "
                    "decorative metadata and must not ship",
        },
        "court_label_sanity_check": court_label_sanity,
        "by_court_region": by_region,
        "court_coverage": court_stats,
        "per_keypoint_HIGH": (per_keypoint_table(
            np.stack([kept[i].kp for i in by_status.get(HIGH, [])]),
            np.stack([np.array([[x, y] for x, y, _ in results[i].keypoints])
                      for i in by_status.get(HIGH, [])]),
            np.array([norm_size(kept[i].bbox_xywh)
                      for i in by_status.get(HIGH, [])], float))
            if by_status.get(HIGH) else []),
        "reason_counts": dict(sorted(gate.reason_counts.items())),
        "gate_stats": gate.stats(),
        "recovered_arm": recovered_arm,
        "occlusion_status": "NOT_MEASURED - every ground-truth visibility flag in this "
                            "corpus is v=2, so occlusion correctness has no label to be "
                            "right or wrong about",
        "left_right_status": "RESTRICTED at every quality level; left_right_reliable is "
                             "false in every record by construction",
    }
    doc["checkpoint_sha256_after"] = sha256_digest(est)
    doc["checkpoint_unchanged"] = (doc["checkpoint_sha256_before"]["sha256"]
                                   == doc["checkpoint_sha256_after"]["sha256"])

    p = os.path.join(OUT, f"gate_eval_{a.split}.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1, default=str)

    print(f"\ncoverage: {json.dumps(doc['coverage']['status_counts'])}")
    for r in levels:
        if r.get("persons"):
            print(f"  {r['quality']:7s} n={r['persons']:4d} PCK@0.10={r['PCK@0.10']} "
                  f"CI={r['PCK@0.10_ci95']} AP={r['AP']} "
                  f"median_err={r['median_pixel_error']} "
                  f"wrist_PCK={r['wrist_PCK@0.10']}")
        else:
            print(f"  {r['quality']:7s} n=0")
    print(f"\nseparation HIGH-LOW = {sep}, monotone = {monotone} -> "
          f"{doc['separation']['acceptance']}")
    print(f"court label sanity: {court_label_sanity['passed']} "
          f"{court_label_sanity['median_box_norm_px']}")
    print(f"checkpoint unchanged: {doc['checkpoint_unchanged']}")
    print(f"-> {p}")


def sha256_digest(est) -> dict:
    import glob
    pat = os.path.expanduser(
        f"~/.cache/huggingface/hub/models--{est.repo.replace('/', '--')}"
        f"/snapshots/*/model.safetensors")
    hits = glob.glob(pat)
    if not hits:
        return {"path": None, "sha256": None}
    real = os.path.realpath(hits[0])
    return {"path": os.path.basename(real), "bytes": os.path.getsize(real),
            "sha256": sha256_file(real), "revision": est.revision, "repo": est.repo}


if __name__ == "__main__":
    main()
