"""
Pose accuracy evaluation against the badminton COCO-17 ground truth.

    python scripts/eval_pose_accuracy.py --split valid                 # diagnostics
    python scripts/eval_pose_accuracy.py --split test                  # ONE pass
    python scripts/eval_pose_accuracy.py --split test --end-to-end     # detected boxes
    python scripts/eval_pose_accuracy.py --split test --sheets

INFERENCE PARITY
    The production `PoseEstimator` is used unmodified - same checkpoint and revision,
    same FP16 forward, same FP32 post-processing, same processor, same crop logic, same
    batch size 4, same source-coordinate mapping. There is no evaluation-only
    preprocessing path, because the point is to measure what production actually does.
    The checkpoint digest is recorded before AND after the run.

TWO BOX POLICIES, NEVER MIXED
    A. CONTROLLED  - ground-truth boxes. Answers "how well does the pose model localise
                     keypoints when handed a correct player crop".
    B. END-TO-END  - the production person detector's boxes, matched to ground truth by
                     IoU. Answers "what does the deployed chain deliver".
    The difference between them belongs to detection and cropping, not to ViTPose, and
    the two are reported as separate numbers throughout.

LEAKAGE
    Twelve validation and twelve test images are pixel-level duplicates of training
    images (see scripts/audit_pose_leakage.py). Every metric is computed on the LEAK-FREE
    subset by default; `--include-leaked` reproduces the contaminated figure so the size
    of the effect is visible rather than assumed.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import sys
import time

import cv2
import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import torch                                                          # noqa: E402
import yaml                                                           # noqa: E402

from src.eval.pose_dataset import (COCO17_HYPHEN, N_KP, ROOT,          # noqa: E402
                                   load_split, sha256_file)
from src.eval.pose_metrics import (bootstrap_ci, bucket_by,            # noqa: E402
                                   coco_keypoint_ap, confidence_calibration,
                                   keypoint_errors, left_right_swaps,
                                   per_keypoint_table, side_agnostic_sensitivity,
                                   stratified, summarise_pck,
                                   PCK_ALPHAS, PCK_NORMALISATION, norm_size)

OUT = os.path.join(HERE, "outputs", "pose_accuracy")
LEAK_FILE = os.path.join(OUT, "leaked_eval_images.json")
SIZE_LABELS = ("SMALL", "MEDIUM", "LARGE")


def pose_config():
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
              encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    # Resolved through the same validator production uses, so the evaluated component is
    # constructed from the same numbers - model, revision, batch size, expert count - and
    # cannot drift from production by reading the YAML a second, slightly different way.
    from src.config_validation import resolve_pose_config
    p = resolve_pose_config(cfg)
    p["enabled"] = True                    # the component is built directly here
    return p, cfg


def checkpoint_digest(est) -> dict:
    """
    Digest of the weight file actually loaded, from the HF cache snapshot.

    Recorded before and after evaluation. `revision` alone is a claim; the file hash is
    the evidence.
    """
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


def leaked_files(split):
    if not os.path.exists(LEAK_FILE):
        return set()
    with open(LEAK_FILE, encoding="utf-8") as f:
        return set(json.load(f).get(split, []))


def size_edges_from_train():
    """
    SMALL/MEDIUM/LARGE boundaries, derived from the TRAIN split only.

    Fixed before any evaluation number is looked at, and taken from a split that is never
    evaluated, so the buckets cannot have been shaped by the results they organise.
    """
    tr, _ = load_split("train")
    h = np.array([s.box_height for s in tr], float)
    return [float(np.percentile(h, 33)), float(np.percentile(h, 67))], {
        "source": "train split box heights only",
        "n_train_boxes": int(h.size),
        "percentiles_used": [33, 67],
        "edges_px": [round(float(np.percentile(h, 33)), 1),
                     round(float(np.percentile(h, 67)), 1)],
        "train_height_p10_p50_p90": [round(float(np.percentile(h, q)), 1)
                                     for q in (10, 50, 90)],
    }


# ------------------------------------------------------------------ pose inference
def run_pose(est, samples, boxes=None, batch_note=""):
    """
    Production pose over one box per sample, grouped by image so each frame is one call.

    `boxes` overrides the ground-truth boxes (used by the end-to-end arm). Returns
    predictions aligned to `samples` by index; a sample whose pose failed gets NaN and is
    counted, never silently dropped.
    """
    by_image = collections.defaultdict(list)
    for i, s in enumerate(samples):
        by_image[(s.split, s.file_name)].append(i)

    pred = np.full((len(samples), N_KP, 2), np.nan)
    conf = np.full((len(samples), N_KP), np.nan)
    status = ["missing"] * len(samples)
    t_pose = 0.0
    for (split, fn), idxs in by_image.items():
        img = cv2.imread(os.path.join(ROOT, split, fn))
        if img is None:
            continue
        bxs = [(boxes[i] if boxes is not None else samples[i].bbox_xyxy) for i in idxs]
        keep = [j for j, b in enumerate(bxs) if b is not None]
        if not keep:
            for i in idxs:
                status[i] = "no_box"
            continue
        t0 = time.perf_counter()
        res = est.estimate_frame(img, [bxs[j] for j in keep],
                                 ["detected"] * len(keep))
        t_pose += time.perf_counter() - t0
        for j, r in zip(keep, res):
            i = idxs[j]
            status[i] = r.status
            if r.ok:
                pred[i] = np.array([[x, y] for x, y, _ in r.keypoints])
                conf[i] = np.array([c for _, _, c in r.keypoints])
        for j, b in enumerate(bxs):
            if b is None:
                status[idxs[j]] = "no_box"
    return pred, conf, status, t_pose


# ------------------------------------------------------------------ detected boxes
def detected_boxes(samples, iou_min=0.5):
    """
    Match the production person detector's output to each ground-truth person.

    A GT person with no detector box above `iou_min` gets None - a MISS, which is the
    detector's contribution to end-to-end accuracy and must be counted as such rather
    than quietly replaced with the ground-truth box.
    """
    from player_tracking.config import load_config
    from src.components.detectors import PersonComponent
    from src.components.rfdetr_backend import preprocess_detect

    base = load_config()
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
              encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    base["detector"]["min_confidence"] = cfg["detector_overrides"][
        "person_min_confidence"]
    det = PersonComponent(base, fp16=True, batch=8)

    by_image = collections.defaultdict(list)
    for i, s in enumerate(samples):
        by_image[(s.split, s.file_name)].append(i)

    out = [None] * len(samples)
    stats = collections.Counter()
    for (split, fn), idxs in by_image.items():
        img = cv2.imread(os.path.join(ROOT, split, fn))
        if img is None:
            continue
        h, w = img.shape[:2]
        dets = det.detect_chunk([preprocess_detect(img)], (w, h))[0]
        cand = [list(d.bbox_xyxy) for d in dets]
        stats["images"] += 1
        stats["detections"] += len(cand)
        used = set()
        for i in idxs:
            g = samples[i].bbox_xyxy
            best, best_iou = None, iou_min
            for k, c in enumerate(cand):
                if k in used:
                    continue
                v = _iou(g, c)
                if v >= best_iou:
                    best, best_iou = k, v
            if best is None:
                stats["gt_unmatched"] += 1
            else:
                used.add(best)
                out[i] = cand[best]
                stats["gt_matched"] += 1
                stats["iou_sum"] += best_iou
    del det
    torch.cuda.empty_cache()
    stats["mean_matched_iou"] = (round(stats["iou_sum"] / max(stats["gt_matched"], 1), 4)
                                 if stats["gt_matched"] else 0)
    return out, dict(stats)


def _iou(a, b):
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    iw, ih = max(0.0, x2 - x1), max(0.0, y2 - y1)
    inter = iw * ih
    ua = ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)
    return inter / ua if ua > 0 else 0.0


# ------------------------------------------------------------------ court regions
def court_regions(samples):
    """
    Near/far court from the VALIDATED court model, never inferred from box size.

    Most of this corpus is stills and clips the court model has never seen, so it is
    expected to decline on many of them. A sample without a valid homography is reported
    as UNKNOWN rather than being assigned a region on a guess.
    """
    from player_tracking.config import load_config
    from src.components.detectors import CourtComponent

    base = load_config()
    court = CourtComponent(base, device="cuda")
    by_image = collections.defaultdict(list)
    for i, s in enumerate(samples):
        by_image[(s.split, s.file_name)].append(i)

    region = ["UNKNOWN"] * len(samples)
    court_y = [None] * len(samples)
    stats = collections.Counter()
    for (split, fn), idxs in by_image.items():
        img = cv2.imread(os.path.join(ROOT, split, fn))
        if img is None:
            continue
        h, w = img.shape[:2]
        cf = court.detect_chunk([court.preprocess(img)], (w, h))[0]
        stats["images"] += 1
        if cf is None or not cf.valid:
            stats["court_invalid"] += 1
            continue
        stats["court_valid"] += 1
        for i in idxs:
            x1, y1, x2, y2 = samples[i].bbox_xyxy
            xy = cf.image_to_court(((x1 + x2) / 2.0, y2))
            if xy is None or not all(np.isfinite(v) for v in xy):
                continue
            court_y[i] = float(xy[1])
            # the net is at y = 6.70 m on the 13.40 m full-court template
            region[i] = "NEAR_COURT" if xy[1] < 6.70 else "FAR_COURT"
            stats[region[i]] += 1
    del court
    torch.cuda.empty_cache()
    return region, court_y, dict(stats)


# ------------------------------------------------------------------------ evaluate
def evaluate(split, arm, samples, pred, conf, status, size_edges, size_meta,
             regions=None, det_stats=None):
    gt = np.stack([s.kp for s in samples])
    norms = np.array([norm_size(s.bbox_xywh) for s in samples], float)
    ok = np.array([np.isfinite(pred[i]).all() for i in range(len(samples))])

    # AP is computed on the poses that exist. A missing pose cannot have keypoints, so
    # it is excluded here and reported separately as coverage - folding it in as a
    # zero-score detection would conflate "wrong keypoints" with "no keypoints".
    idx = np.where(ok)[0]
    scores = [float(np.nanmean(conf[i])) for i in idx]
    ap = coco_keypoint_ap([samples[i] for i in idx], pred[idx], scores)

    clips = np.array([s.clip for s in samples])
    d, dn = keypoint_errors(gt[idx], pred[idx], norms[idx])
    pck_rows = {}
    for a in PCK_ALPHAS:
        flat_ok = (d <= (norms[idx][:, None] * a)).ravel()
        grp = np.repeat(clips[idx], N_KP)
        lo, hi = bootstrap_ci(flat_ok.astype(float), grp)
        pck_rows[f"PCK@{a:.2f}"] = {"value": round(float(flat_ok.mean()), 4),
                                    "ci95": [lo, hi]}

    heights = [s.box_height for s in samples]
    size_keys = bucket_by(heights, size_edges, SIZE_LABELS)

    doc = {
        "split": split, "arm": arm,
        "persons_in_split": len(samples),
        "poses_produced": int(ok.sum()),
        "pose_coverage": round(float(ok.mean()), 4),
        "status_counts": dict(collections.Counter(status)),
        "overall": summarise_pck(gt[idx], pred[idx], norms[idx]),
        "pck_with_ci": pck_rows,
        "coco_ap": ap,
        "per_keypoint": per_keypoint_table(gt[idx], pred[idx], norms[idx]),
        "by_size": stratified(gt[idx], pred[idx], norms[idx],
                              [size_keys[i] for i in idx]),
        "size_buckets": {**size_meta, "labels": list(SIZE_LABELS)},
        "left_right": left_right_swaps(gt[idx], pred[idx], norms[idx]),
        "side_agnostic_sensitivity": side_agnostic_sensitivity(
            gt[idx], pred[idx], norms[idx]),
        "confidence_calibration": confidence_calibration(gt[idx], pred[idx],
                                                         conf[idx], norms[idx]),
        "occlusion_status": "NOT_MEASURED - every ground-truth visibility flag is v=2, "
                            "so there is no label distinguishing a visible joint from "
                            "an occluded one",
    }
    if regions is not None:
        doc["by_court_region"] = stratified(gt[idx], pred[idx], norms[idx],
                                            [regions[i] for i in idx])
    if det_stats is not None:
        doc["detector"] = det_stats
    return doc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="valid", choices=["valid", "test"])
    ap.add_argument("--include-leaked", action="store_true")
    ap.add_argument("--end-to-end", action="store_true")
    ap.add_argument("--court", action="store_true")
    ap.add_argument("--tag", default=None)
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)

    from src.components.pose_estimator import PoseEstimator
    pcfg, _ = pose_config()
    est = PoseEstimator(pcfg, device="cuda", fp16=True)
    digest_before = checkpoint_digest(est)

    samples, _ = load_split(a.split)
    leaked = set() if a.include_leaked else leaked_files(a.split)
    kept = [s for s in samples if s.file_name not in leaked]
    print(f"{a.split}: {len(samples)} persons, excluding {len(samples) - len(kept)} "
          f"from {len(leaked)} leaked images -> {len(kept)} evaluated", flush=True)

    size_edges, size_meta = size_edges_from_train()
    print(f"size buckets from TRAIN: edges {size_meta['edges_px']} px", flush=True)

    regions = None
    court_stats = None
    if a.court:
        print("court regions ...", flush=True)
        regions, _cy, court_stats = court_regions(kept)

    print("controlled-box pose ...", flush=True)
    pred, conf, status, t_pose = run_pose(est, kept)
    controlled = evaluate(a.split, "A_CONTROLLED_GT_BOXES", kept, pred, conf, status,
                          size_edges, size_meta, regions)
    controlled["pose_seconds"] = round(t_pose, 2)
    if court_stats:
        controlled["court_coverage"] = court_stats

    doc = {
        "split": a.split,
        "leak_policy": ("INCLUDES leaked images" if a.include_leaked
                        else "leak-free: cross-split pixel duplicates excluded"),
        "excluded_images": sorted(leaked),
        "model": {"repo": est.repo, "revision": est.revision,
                  "input_size_hw": est.meta["input_size_hw"],
                  "dtype": est.meta["dtype"],
                  "post_processing_dtype": est.meta["post_processing_dtype"],
                  "batch_size": est.batch_size,
                  "provenance_allowlist": list(est.allowlist)},
        "checkpoint_sha256_before": digest_before,
        "inference_parity": "production src.components.pose_estimator.PoseEstimator, "
                            "unmodified; no evaluation-only preprocessing",
        "A_controlled": controlled,
    }

    if a.end_to_end:
        print("end-to-end: person detector boxes ...", flush=True)
        boxes, dstats = detected_boxes(kept)
        pred2, conf2, status2, t2 = run_pose(est, kept, boxes=boxes)
        doc["B_end_to_end"] = evaluate(a.split, "B_END_TO_END_DETECTED_BOXES", kept,
                                       pred2, conf2, status2, size_edges, size_meta,
                                       regions, dstats)
        doc["B_end_to_end"]["pose_seconds"] = round(t2, 2)

        # LIKE FOR LIKE. Arm B can only score the persons the detector found, and the
        # ones it misses are the hard ones - so B's AP is computed on an easier subset
        # and comparing it directly against A on the FULL set flatters the pipeline.
        # This restricts A to exactly the persons B could score.
        matched = [i for i, b in enumerate(boxes) if b is not None]
        sub = [kept[i] for i in matched]
        doc["A_controlled_on_matched_subset"] = evaluate(
            a.split, "A_CONTROLLED_RESTRICTED_TO_DETECTOR_MATCHED_PERSONS", sub,
            pred[matched], conf[matched], [status[i] for i in matched],
            size_edges, size_meta,
            [regions[i] for i in matched] if regions else None)
        doc["A_controlled_on_matched_subset"]["why"] = (
            "the only fair comparison against arm B: same persons, ground-truth boxes "
            "instead of detected ones. The gap between this and arm B is the cost of "
            "the detector's BOX QUALITY; the persons arm B cannot score at all are "
            "reported separately as detector MISSES.")
        doc["end_to_end_attribution"] = {
            "gt_persons_evaluated": len(kept),
            "detector_matched": len(matched),
            "detector_missed": len(kept) - len(matched),
            "detector_miss_rate": round(1 - len(matched) / max(len(kept), 1), 4),
            "mean_iou_of_matched_boxes": dstats.get("mean_matched_iou"),
            "note": "a missed person yields NO pose in production - that is a detection "
                    "failure, not a ViTPose failure, and it is counted here rather than "
                    "folded into either AP",
        }

    doc["checkpoint_sha256_after"] = checkpoint_digest(est)
    doc["checkpoint_unchanged"] = (doc["checkpoint_sha256_before"]["sha256"]
                                   == doc["checkpoint_sha256_after"]["sha256"])
    tag = a.tag or (f"{a.split}" + ("_withleak" if a.include_leaked else ""))
    p = os.path.join(OUT, f"eval_{tag}.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1, default=str)

    c = controlled
    print(f"\n=== {a.split}  A. CONTROLLED (ground-truth boxes)")
    print(f"  persons {c['persons_in_split']}  poses {c['poses_produced']} "
          f"(coverage {c['pose_coverage']:.3f})")
    k = c["coco_ap"]
    print(f"  AP {k['AP']}  AP50 {k['AP50']}  AP75 {k['AP75']}  "
          f"APM {k['APM']}  APL {k['APL']}")
    for a_ in PCK_ALPHAS:
        r = c["pck_with_ci"][f"PCK@{a_:.2f}"]
        print(f"  PCK@{a_:.2f} {r['value']:.4f}  95% CI {r['ci95']}")
    print(f"  median pixel error {c['overall']['median_pixel_error']}  "
          f"median normalised {c['overall']['median_normalised_error']}")
    print(f"  left/right swap rate {c['left_right']['swap_rate']} "
          f"over {c['left_right']['evaluated_pairs']} evaluable pairs")
    if "B_end_to_end" in doc:
        b = doc["B_end_to_end"]
        print(f"\n=== {a.split}  B. END-TO-END (detected boxes)")
        print(f"  coverage {b['pose_coverage']:.3f}  AP {b['coco_ap']['AP']}  "
              f"PCK@0.10 {b['overall']['PCK@0.10']}")
        print(f"  detector: {b['detector']}")
    print(f"\ncheckpoint unchanged: {doc['checkpoint_unchanged']}")
    print(f"-> {p}")


if __name__ == "__main__":
    main()
