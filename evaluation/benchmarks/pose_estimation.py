"""
Pose (ViTPose-B) and person-detector benchmark on the one eligible real dataset.

DATASET
    roboflow:badminton-pose-estimation-keypoints v1, leak-free test split. Provenance registry
    status LICENSED_DATASET (CC BY 4.0, licence VERIFIED on 2026-11-10); content rights of the
    frames are NEEDS_REVIEW and the set is used for EVALUATION only, never training. The
    results therefore say how the models behave on these frames, not that they may be sold.

REUSE, NOT REWRITE
    Inference and scoring come from scripts/eval_pose_accuracy.py (production PoseEstimator,
    unmodified; src/eval/pose_metrics.py for COCO AP / PCK / left-right swaps), loaded by file
    path. This module only adds the per-posture breakdown and the benchmark records.

PERSON DETECTOR
    The production person detector's boxes are matched to the annotated persons (arm B of the
    evaluator). The set does not box every person in a frame, so unmatched detections are not
    necessarily false positives: recall is measured, precision is NOT.
"""
from __future__ import annotations

import importlib.util
import json
import os
import time
from typing import Dict, List

import numpy as np

from evaluation import core as C

ROOT = C.ROOT
DATASET_ID = "roboflow:badminton-pose-estimation-keypoints/v1"
PROVENANCE = ("LICENSED_DATASET: CC BY 4.0 (licence VERIFIED 2026-11-10); frame content rights "
              "NEEDS_REVIEW; evaluation-only use")
GT_VERSION = "pose-keypoints-v1 test split, leak-free (outputs/pose_accuracy/leaked_eval_images.json)"
# posture labels in the dataset -> the actions the brief asks about
ACTION_MAP = {"Smash": "smash", "NetShot": "net shot", "Service": "serve",
              "ReadyPosition": "defensive/ready stance", "Lift": "lift (not in the brief's list)",
              "BackHand": "backhand (not in the brief's list)",
              "ForeHand": "forehand (not in the brief's list)"}
NOT_LABELLED = ["clear", "drop", "lunging", "jumping", "recovery movement"]


def _evaluator():
    p = os.path.join(ROOT, "scripts", "eval_pose_accuracy.py")
    spec = importlib.util.spec_from_file_location("_eval_pose_accuracy_fullval", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run(cfg: Dict) -> List[Dict]:
    E = _evaluator()
    from src.components.pose_estimator import PoseEstimator
    pc = cfg["pose"]
    pcfg, _ = E.pose_config()
    t0 = time.perf_counter()
    est = PoseEstimator(pcfg, device="cuda", fp16=True)
    load_s = time.perf_counter() - t0
    digest = E.checkpoint_digest(est)
    samples, _ = E.load_split(pc["split"])
    leaked = E.leaked_files(pc["split"])
    kept = [s for s in samples if s.file_name not in leaked]
    edges, edges_meta = E.size_edges_from_train()
    pred, conf, status, t_pose = E.run_pose(est, kept)
    overall = E.evaluate(pc["split"], "A_CONTROLLED_GT_BOXES", kept, pred, conf, status,
                         edges, edges_meta, None)
    by_cat = {}
    for cat in sorted({s.category for s in kept}):
        idx = [i for i, s in enumerate(kept) if s.category == cat]
        sub = E.evaluate(pc["split"], "A_by_posture:" + cat, [kept[i] for i in idx], pred[idx],
                         conf[idx], [status[i] for i in idx], edges, edges_meta, None)
        by_cat[cat] = {"brief_action": ACTION_MAP.get(cat, cat), "persons": len(idx),
                       "low_support": len(idx) < 50,
                       "AP": sub["coco_ap"]["AP"], "AP50": sub["coco_ap"]["AP50"],
                       "PCK@0.05": sub["overall"]["PCK@0.05"],
                       "PCK@0.10": sub["overall"]["PCK@0.10"],
                       "median_pixel_error": sub["overall"]["median_pixel_error"],
                       "left_right_swap_rate": sub["left_right"]["swap_rate"],
                       "wrist_PCK@0.10": _wrists(sub)}
    digest_after = E.checkpoint_digest(est)
    per_kp = {r["keypoint"]: {"PCK@0.10": r["PCK@0.10"], "median_px": r["median_pixel_error"],
                              "p90_px": r["p90_pixel_error"]} for r in overall["per_keypoint"]}
    missing_rate = 1.0 - overall["pose_coverage"]
    m = {"persons": overall["persons_in_split"], "poses": overall["poses_produced"],
         "coco_ap": overall["coco_ap"]["AP"], "coco_ap50": overall["coco_ap"]["AP50"],
         "coco_ap75": overall["coco_ap"]["AP75"],
         "pck_005": overall["overall"]["PCK@0.05"], "pck_010": overall["overall"]["PCK@0.10"],
         "pck_020": overall["overall"]["PCK@0.20"],
         "median_pixel_error": overall["overall"]["median_pixel_error"],
         "median_normalised_error": overall["overall"]["median_normalised_error"],
         "pose_missing_rate": round(missing_rate, 4),
         "left_right_swap_rate": overall["left_right"]["swap_rate"],
         "side_agnostic_pck_010": overall["side_agnostic_sensitivity"],
         "per_keypoint": per_kp, "by_posture": by_cat,
         "actions_not_labelled_in_dataset": NOT_LABELLED,
         "temporal_jitter": "NOT_EVALUATED_NO_ELIGIBLE_DATA (still images, no sequences)",
         "pose_seconds": round(t_pose, 2), "model_load_seconds": round(load_s, 2),
         "ms_per_person": round(1000 * t_pose / max(1, overall["poses_produced"]), 2)}
    rec = C.new_record("pose_estimation", model_id="rt.pose-vitpose-b",
                       model_sha256=digest["sha256"], config=pc, dataset_id=DATASET_ID,
                       dataset_provenance=PROVENANCE, data_kind="REAL_ELIGIBLE",
                       ground_truth_version=GT_VERSION)
    rec["metrics"] = m
    rec["frame_count"] = len({s.file_name for s in kept})
    rec["resolution"] = "mixed (dataset images)"
    rec["processing_seconds"] = round(t_pose, 2)
    rec["failure_count"] = int(overall["persons_in_split"] - overall["poses_produced"])
    m["status_counts"] = overall.get("status_counts")
    rec["acceptance"] = C.acceptance({"coco_ap": m["coco_ap"], "pck_010": m["pck_010"]},
                                     "pose_estimation")
    rec["limitations"] = [
        "ground-truth boxes (controlled arm): pose accuracy only; detection is reported separately",
        "about 13.5% of persons are whole-body left/right mirrored relative to the model; "
        "attribution of that mirroring is unresolved (POSE_ACCURACY_VALIDATION_REPORT.md)",
        "still images: temporal jitter and stability during fast movement cannot be measured",
        "clear, drop, lunge, jump and recovery are not labelled in this dataset",
        "frame content rights NEEDS_REVIEW; technical evaluation only, no commercial evidence",
        "checkpoint unchanged during the run: %s" % (digest["sha256"] == digest_after["sha256"]),
    ]
    rec["evidence"] = ["outputs/pose_accuracy/eval_%s.json" % pc["tag"],
                       "evaluation/results/logs/pose_eval_%s.log" % pc["tag"]]
    C.decide(rec, "PARTIAL")
    out = [rec]
    e2e = os.path.join(ROOT, "outputs", "pose_accuracy", "eval_%s.json" % pc["tag"])
    if os.path.isfile(e2e):
        out.append(_person_record(e2e))
    return out


def _wrists(sub):
    vals = [r["PCK@0.10"] for r in sub["per_keypoint"] if "wrist" in r["keypoint"]]
    return round(float(np.mean(vals)), 4) if vals else None


def _person_record(path: str) -> Dict:
    d = json.load(open(path, encoding="utf-8"))
    b = d["B_end_to_end"]["detector"]
    att = d["end_to_end_attribution"]
    ck = C.checkpoint_sha("rt.person-detector")
    rec = C.new_record("person_detection", model_id="rt.person-detector",
                       model_sha256=ck["disk_sha256"],
                       config={"threshold": "config/unified_pipeline.yaml "
                                            "detector_overrides.person_min_confidence",
                               "iou_min": 0.5, "source": path.replace(ROOT, "").lstrip("\\/")},
                       dataset_id=DATASET_ID, dataset_provenance=PROVENANCE,
                       data_kind="REAL_ELIGIBLE", ground_truth_version=GT_VERSION)
    rec["metrics"] = {
        "annotated_persons": att["gt_persons_evaluated"],
        "matched_iou50": att["detector_matched"], "missed": att["detector_missed"],
        "recall_iou50": round(att["detector_matched"] / att["gt_persons_evaluated"], 4),
        "mean_iou_of_matches": b.get("mean_matched_iou"),
        "images": b.get("images"), "detections": b.get("detections"),
        "detections_without_annotation": b.get("detections", 0) - att["detector_matched"],
        "precision_iou50": None,
        "precision_note": "NOT MEASURABLE: the dataset does not box every person in a frame",
        "registry_hash_matches_disk": ck["matches_registry"],
        "pose_ap_on_detected_boxes": d["B_end_to_end"]["coco_ap"]["AP"],
        "pose_ap_gt_boxes_same_persons": d["A_controlled_on_matched_subset"]["coco_ap"]["AP"],
    }
    rec["frame_count"] = b.get("images")
    rec["resolution"] = "mixed (dataset images)"
    rec["acceptance"] = C.acceptance({"recall_iou50": rec["metrics"]["recall_iou50"]},
                                     "person_detection")
    rec["limitations"] = [
        "precision, mAP and duplicate counts are not measurable: persons are not exhaustively boxed",
        "two-player / four-player, occlusion, crossing and camera-movement strata do not exist in "
        "this set (single-pose stills); those scenarios are NOT_EVALUATED_NO_ELIGIBLE_DATA",
        "train/evaluation overlap with the detector's training set (badminton-crsqf) was not "
        "checked: the training set is not cleared for evaluation use, so it was not opened",
        "frame content rights NEEDS_REVIEW; technical evaluation only",
    ]
    rec["evidence"] = [path.replace(ROOT, "").lstrip("\\/")]
    C.decide(rec, "PARTIAL")
    return rec
