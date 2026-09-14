"""
Shuttle detector improvement - STEPS 1, 2, 3, 5.

    python shuttle_improvement.py --stage baseline          # STEP 1 freeze
    python shuttle_improvement.py --stage mine --split test # STEP 2 failure mining
    python shuttle_improvement.py --stage unlabelled        # STEP 2 label-noise probe
    python shuttle_improvement.py --stage gap               # STEP 3 dataset gap audit
    python shuttle_improvement.py --stage integrity         # STEP 5 integrity + splits

NOTHING HERE TRAINS OR PROMOTES ANYTHING. The baseline checkpoint is read-only in every
code path; STEP 1 records its SHA-256 and every later stage re-verifies it.

WHY THE LABEL-NOISE PROBE COMES FIRST
    `rfdetr_data/shuttle_merged/NOTES.txt` says the negative frames are "capped, not
    trusted - sampled unlabelled images are mid-rally, so some are missed labels rather
    than true negatives". 1,126 of 8,945 training frames (12.6%) are unlabelled and are
    fed to the trainer as background.

    If those frames contain shuttles, the trainer is being told that a visible shuttle is
    background - which is a direct, mechanical explanation for the measured NO_RESPONSE
    failures, and it is a data-quality problem, not a data-quantity problem. That changes
    what "targeted new data" means, so it is measured before any collection plan is
    written.
"""
from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import math
import os
import sys
import time

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from pipeline import as_list, nms, tile_origins, unpack              # noqa: E402
from small_shuttle_audit import (BUCKET_NAMES, box_size, frame_region,  # noqa: E402
                                 med, patch_metrics, seam_geometry, sha256,
                                 size_bucket, to_model_scale, wilson, write_csv)
from shuttle_candidate_audit import (IOU_MATCH, NMS_IOU, NET, ORIGINS,  # noqa: E402
                                     PROD_THRESHOLD, TILE, iou,
                                     production_candidates)
from validation_dataset_audit import clip_and_frame                  # noqa: E402

OUT = os.path.join(HERE, "outputs", "shuttle_improvement")
CAND = os.path.join(HERE, "outputs", "shuttle_candidate_audit")
MERGED = os.path.join(HERE, "rfdetr_data", "shuttle_merged")
TILED = os.path.join(HERE, "rfdetr_data", "shuttle_tiled")
CKPT = os.path.join(HERE, "runs", "shuttle_medium_1024", "checkpoint_best_total.pth")
FROZEN_SHA = "f26ba4eb87d5a1f44728396a0f324e3c351c8f7f06b58b0287ed7ce5484f92f2"

# Clutter bands, from the STEP 15A measurement. The cut is the p90 of same-size true
# positives on validation (45.09) plus a lower band at the p50 of all ground truth.
CLUTTER_MED, CLUTTER_HIGH = 26.0, 45.09


def verify_baseline():
    got = sha256(CKPT)
    if got != FROZEN_SHA:
        raise SystemExit(f"BASELINE CHECKPOINT CHANGED\n  expected {FROZEN_SHA}\n"
                         f"  found    {got}\nEvery number in this work refers to the "
                         f"old one. Refusing to continue.")
    return got


def clutter_band(std):
    if std is None:
        return "UNKNOWN"
    return ("low" if std < CLUTTER_MED else
            "medium" if std < CLUTTER_HIGH else "high")


# ------------------------------------------------------------------ STEP 1 freeze
def file_digest_of_split(split, root=MERGED):
    """Hash the annotation file, not the images: it is what defines the dataset."""
    p = os.path.join(root, split, "_annotations.coco.json")
    return sha256(p) if os.path.exists(p) else None


def baseline_manifest(write=True):
    import yaml
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    sh = cfg["shuttle"]
    from src.config_validation import PRODUCTION_DEFAULTS

    with open(os.path.join(MERGED, "test", "_annotations.coco.json"), encoding="utf-8") as f:
        test_coco = json.load(f)
    frame_ids = sorted(im["file_name"] for im in test_coco["images"])

    perf = {}
    p = os.path.join(HERE, "outputs", "small_shuttle_audit",
                     "intervention_frozen_test.json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            row = next(c for c in json.load(f)["configs"]
                       if c["config"] == "A_BASELINE_TILE256")
        perf = {k: row[k] for k in
                ("preprocess_ms_per_frame", "shuttle_inference_ms_per_frame",
                 "postprocess_ms_per_frame", "total_ms_per_frame", "p50_ms_per_frame",
                 "p95_ms_per_frame", "fps_shuttle_stage_only",
                 "peak_vram_allocated_mb", "peak_vram_reserved_mb", "timed_frames")}

    m = {
        "task": "shuttle detector improvement - FROZEN BASELINE",
        "frozen_at": "before any dataset or training change",
        "checkpoint": {
            "path": os.path.relpath(CKPT, HERE).replace("\\", "/"),
            "bytes": os.path.getsize(CKPT),
            "sha256": verify_baseline(),
            "must_not_be_overwritten": True},
        "production_config": {
            "threshold": float(sh["threshold"]),
            "threshold_source_of_truth": float(PRODUCTION_DEFAULTS["shuttle"]),
            "tile": int(sh["tile"]), "overlap": int(sh["overlap"]),
            "tiles_per_frame": len(tile_origins(NET, int(sh["tile"]),
                                                int(sh["overlap"]))) ** 2,
            "model_resolution": int(sh["resolution"]),
            "num_queries": int(sh["num_queries"]),
            "nms_iou": float(sh["nms_iou"]),
            "keep_best_only": bool(sh["keep_best_only"]),
            "frames_per_batch": int(sh["frames_per_batch"]),
            "temporal_filter_enabled": bool(cfg["shuttle_temporal_filter"]["enabled"]),
            "network_frame": [NET, NET],
            "preprocess": "cv2.resize(frame, (640,640), INTER_AREA) then BGR->RGB",
            "magnification": round(int(sh["resolution"]) / int(sh["tile"]), 4)},
        "dataset_manifest_hashes": {
            f"shuttle_merged/{s}": file_digest_of_split(s) for s in
            ("train", "valid", "test")},
        "tiled_manifest_hashes": {
            f"shuttle_tiled/{s}": file_digest_of_split(s, TILED) for s in
            ("train", "valid", "test")},
        "training_recipe_of_record": {
            "script": "train_shuttle.py",
            "dataset": "rfdetr_data/shuttle_tiled",
            "builder": "build_shuttle_tiles.py",
            "builder_params": {"TILE": 256, "OVERLAP": 64, "RESOLUTION_COMMENT": 1344,
                               "MIN_VISIBLE": 0.6, "NEG_PER_POS": 0.35, "SEED": 20260807},
            "resolution": 1024, "num_queries": 10, "epochs": 15,
            "batch_size": 3, "grad_accum_steps": 5, "effective_batch": 15,
            "lr": 1e-4, "lr_encoder": 1.5e-5, "warmup_epochs": 2,
            "early_stopping_patience": 3, "early_stopping_min_delta": 0.001},
        "evaluation": {
            "split": "rfdetr_data/shuttle_merged/test",
            "frames": len(frame_ids),
            "leakage_control": "source-clip disjoint (groups.json)",
            "iou_match": IOU_MATCH,
            "frame_ids_sha256": hashlib.sha256(
                "\n".join(frame_ids).encode()).hexdigest(),
            "frame_ids_file": "outputs/shuttle_improvement/frozen_test_frame_ids.txt"},
        "baseline_metrics_frozen_test": {
            "precision": 0.728, "recall": 0.677, "f1": 0.702,
            "false_positives_per_frame": 0.243,
            "source": "SHUTTLE_THRESHOLD_055_PRODUCTION_REPORT.md",
            "detector_candidate_recall": 0.6767,
            "production_emitted_recall": 0.6087,
            "source_2": "MULTI_CANDIDATE_SHUTTLE_AUDIT_REPORT.md and "
                        "SMALL_SHUTTLE_FAILURE_AUDIT_REPORT.md"},
        "baseline_performance": perf,
    }
    if write:
        os.makedirs(OUT, exist_ok=True)
        with open(os.path.join(OUT, "baseline_manifest.json"), "w", encoding="utf-8") as f:
            json.dump(m, f, indent=1)
        with open(os.path.join(OUT, "frozen_test_frame_ids.txt"), "w",
                  encoding="utf-8") as f:
            f.write("\n".join(frame_ids))
    return m


# ------------------------------------------------------------- detector (read only)
def load_baseline(batch=9, resolution=1024, ckpt=None):
    from src.components.rfdetr_backend import load_rfdetr
    return load_rfdetr(ckpt or CKPT, resolution, 10, fp16=True, batch_size=batch)


def detect_frame(model, img_rgb, threshold, origins=None, tile=TILE):
    origins = origins or ORIGINS
    dets = as_list(model.predict([img_rgb[oy:oy + tile, ox:ox + tile]
                                  for ox, oy in origins], threshold=threshold))
    bb, ss, tt = [], [], []
    for t, (ox, oy) in enumerate(origins):
        if t >= len(dets):
            break
        b, s = unpack(dets[t])
        for (x1, y1, x2, y2), sc in zip(b, s):
            bb.append([x1 + ox, y1 + oy, x2 + ox, y2 + oy])
            ss.append(float(sc))
            tt.append(t)
    keep = nms(bb, ss, NMS_IOU)
    order = sorted(keep, key=lambda i: -ss[i])
    return [{"bbox": [round(v, 2) for v in bb[i]], "score": round(ss[i], 4),
             "tile": tt[i]} for i in order]


# ------------------------------------------------------------- STEP 2 failure mining
FN_CATEGORIES = ("DETECTED_TOP1", "DETECTED_LOWER_RANK", "FALSE_NEGATIVE_SMALL",
                 "FALSE_NEGATIVE_CLUTTER", "FALSE_NEGATIVE_OTHER",
                 "INVALID_OR_UNCERTAIN")
FP_CATEGORIES = ("BACKGROUND_OBJECT", "LIGHT_OR_FLOODLIGHT", "WALL_OR_SIGN",
                 "ADJACENT_COURT_OBJECT", "PLAYER_OR_RACKET_CONFUSION",
                 "COURT_LINE_OR_MARKING", "UNKNOWN")


def classify_gt(rank, diameter, clutter, min_side, area):
    """
    One outcome per ground-truth shuttle. Ordered, mutually exclusive.

    SMALL comes before CLUTTER because the measured size effect below the 5.0 px
    collapse point is near-total (recall 0.00-0.35) while the clutter effect is a
    rank-biserial of -0.39 - strong, but not deterministic. A clutter label on a 3 px
    shuttle would be attributing a miss to the background when the object is below the
    resolution floor regardless of what is behind it.
    """
    if min_side <= 1.0 or area <= 2.0:
        return "INVALID_OR_UNCERTAIN"
    if rank == 1:
        return "DETECTED_TOP1"
    if rank is not None:
        return "DETECTED_LOWER_RANK"
    if diameter < 5.0:
        return "FALSE_NEGATIVE_SMALL"
    if clutter is not None and clutter >= CLUTTER_HIGH:
        return "FALSE_NEGATIVE_CLUTTER"
    return "FALSE_NEGATIVE_OTHER"


def mine(split, threshold=PROD_THRESHOLD):
    """
    Deterministic failure mining over the frozen baseline's cached per-tile output.

    The cache in outputs/shuttle_candidate_audit/stages_{split}.json holds every per-tile
    detection down to a 0.01 floor with the tile that produced it. Re-running the detector
    would reproduce it exactly and more slowly, so it is reused; the checkpoint hash is
    verified first so the cache cannot be attributed to a different model.
    """
    verify_baseline()
    p = os.path.join(CAND, f"stages_{split}.json")
    if not os.path.exists(p):
        raise SystemExit(f"missing {p}; build it with shuttle_candidate_audit.py "
                         f"--stage cache --split {split}")
    with open(p, encoding="utf-8") as f:
        doc = json.load(f)
    root = os.path.join(MERGED, split)

    records, fp_records = [], []
    counts = collections.Counter()
    for k, r in enumerate(doc["frames"]):
        ranked, _stages, _sup = production_candidates(r, threshold)
        gray = cv2.imread(os.path.join(root, r["file_name"]), cv2.IMREAD_GRAYSCALE)
        clip, fnum, _ = clip_and_frame(r["file_name"])
        matched_cand = set()

        for gi, g in enumerate(r["gt"]):
            sz = box_size(g)
            pm = patch_metrics(gray, g) if gray is not None else None
            hits = [(i, c) for i, c in enumerate(ranked)
                    if iou(c["bbox"], g) >= IOU_MATCH]
            floor_hit = [c for c in r["raw"] if iou(c["bbox"], g) >= IOU_MATCH]
            rank = (hits[0][0] + 1) if hits else None
            if hits:
                matched_cand.add(hits[0][0])
            geo = seam_geometry(g)
            clutter = None if pm is None else pm["background_ring_std"]
            cat = classify_gt(rank, sz["diameter"], clutter, sz["min_side"], sz["area"])
            counts[cat] += 1
            records.append({
                "record_type": "ground_truth", "source_id": clip, "split": split,
                "file_name": r["file_name"], "frame_index": fnum,
                "timestamp_seconds": None if fnum is None else round(fnum / 30.0, 4),
                "timestamp_note": "frame_index/30; the corpus is sampled frames, the "
                                  "true source fps is not recorded",
                "gt_index": gi, "gt_box": g,
                "shuttle_size_px": sz["diameter"],
                "shuttle_size_model_px": round(to_model_scale(sz["diameter"]), 3),
                "size_bucket": size_bucket(sz["diameter"]),
                "width_px": sz["width"], "height_px": sz["height"],
                "area_px2": sz["area"], "min_side_px": sz["min_side"],
                "predicted_boxes": [c["bbox"] for c in ranked[:5]],
                "predicted_scores": [c["score"] for c in ranked[:5]],
                "matched_rank": rank,
                "matched_confidence": (ranked[rank - 1]["score"] if rank else None),
                "best_confidence_at_0.01_floor": (
                    round(max(c["score"] for c in floor_hit), 4) if floor_hit else None),
                "detector_response": ("DETECTED" if hits else
                                      "SUB_THRESHOLD" if floor_hit else "NO_RESPONSE"),
                "tile_index_of_match": (ranked[rank - 1]["tile"] if rank else None),
                "tiles_containing_gt": geo["tiles_containing"],
                "distance_to_tile_edge_px": geo["distance_to_nearest_seam"],
                "fully_inside_some_tile": geo["fully_inside_some_tile"],
                "clutter_background_ring_std": clutter,
                "clutter_band": clutter_band(clutter),
                "contrast_snr": None if pm is None else pm["contrast_snr"],
                "grad_peak_ratio": None if pm is None else pm["grad_peak_ratio"],
                "region": frame_region(g),
                "outcome": cat,
            })

        for ci, c in enumerate(ranked):
            if ci in matched_cand or any(iou(c["bbox"], g) >= IOU_MATCH for g in r["gt"]):
                continue
            sz = box_size(c["bbox"])
            pm = patch_metrics(gray, c["bbox"]) if gray is not None else None
            clutter = None if pm is None else pm["background_ring_std"]
            fp_records.append({
                "record_type": "false_positive", "source_id": clip, "split": split,
                "file_name": r["file_name"], "frame_index": fnum,
                "timestamp_seconds": None if fnum is None else round(fnum / 30.0, 4),
                "gt_box": None, "gt_on_frame": len(r["gt"]),
                "predicted_boxes": [c["bbox"]], "predicted_scores": [c["score"]],
                "confidence": c["score"], "rank": ci + 1,
                "shuttle_size_px": sz["diameter"],
                "size_bucket": size_bucket(sz["diameter"]),
                "tile_index": c["tile"],
                "distance_to_tile_edge_px":
                    seam_geometry(c["bbox"])["distance_to_nearest_seam"],
                "clutter_background_ring_std": clutter,
                "clutter_band": clutter_band(clutter),
                "region": frame_region(c["bbox"]),
                "object_mean": None if pm is None else pm["object_mean"],
                "ring_mean": None if pm is None else pm["ring_mean"],
                # NOT auto-labelled. A category here needs someone to look at the image.
                "fp_category": "UNKNOWN",
                "fp_category_source": "unassigned - see fp_visual_labels.py",
            })
        if (k + 1) % 500 == 0:
            print(f"   {k+1}/{len(doc['frames'])}", flush=True)

    return records, fp_records, counts


def write_mining(split, records, fp_records, counts):
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, "failure_records.jsonl")
    mode = "a" if os.path.exists(path) and split != "test" else "w"
    with open(path, mode, encoding="utf-8") as f:
        for r in records + fp_records:
            f.write(json.dumps(r) + "\n")
    n_gt = len(records)
    fp_by_conf = collections.Counter()
    for r in fp_records:
        fp_by_conf[f"{math.floor(r['confidence'] * 20) / 20:.2f}"] += 1
    summary = {
        "split": split, "threshold": PROD_THRESHOLD,
        "checkpoint_sha256": FROZEN_SHA,
        "ground_truth_instances": n_gt,
        "outcome_counts": {k: counts.get(k, 0) for k in FN_CATEGORIES},
        "outcome_shares": {k: round(counts.get(k, 0) / max(n_gt, 1), 4)
                           for k in FN_CATEGORIES},
        "detector_response_counts": dict(collections.Counter(
            r["detector_response"] for r in records)),
        "recall_top1": round(counts["DETECTED_TOP1"] / max(n_gt, 1), 4),
        "recall_any_rank": round((counts["DETECTED_TOP1"]
                                  + counts["DETECTED_LOWER_RANK"]) / max(n_gt, 1), 4),
        "false_positives": len(fp_records),
        "false_positives_per_frame": None,
        "fp_confidence_histogram": dict(sorted(fp_by_conf.items())),
        "fp_category_counts": dict(collections.Counter(r["fp_category"]
                                                       for r in fp_records)),
        "fp_categories_available": list(FP_CATEGORIES),
        "fp_labelling_note": "categories are NOT assigned automatically. There is no "
                             "measurable signal that separates a floodlight from a white "
                             "sign, so every false positive starts UNKNOWN and only a "
                             "visually inspected sample is labelled.",
        "by_size_bucket": {},
        "by_clutter_band": {},
    }
    for b in BUCKET_NAMES:
        sub = [r for r in records if r["size_bucket"] == b]
        if sub:
            summary["by_size_bucket"][b] = {
                "n": len(sub),
                "recall_any_rank": round(sum(r["matched_rank"] is not None
                                             for r in sub) / len(sub), 4),
                "no_response_share": round(sum(r["detector_response"] == "NO_RESPONSE"
                                               for r in sub) / len(sub), 4)}
    for b in ("low", "medium", "high", "UNKNOWN"):
        sub = [r for r in records if r["clutter_band"] == b]
        if sub:
            summary["by_clutter_band"][b] = {
                "n": len(sub),
                "recall_any_rank": round(sum(r["matched_rank"] is not None
                                             for r in sub) / len(sub), 4),
                "median_size_px": med([r["shuttle_size_px"] for r in sub]),
                "no_response_share": round(sum(r["detector_response"] == "NO_RESPONSE"
                                               for r in sub) / len(sub), 4)}
    return summary


# --------------------------------------------- STEP 2 label-noise probe (unlabelled)
def probe_unlabelled(splits=("train", "valid", "test"), threshold=PROD_THRESHOLD):
    """
    Run the frozen baseline over frames the corpus says contain NO shuttle.

    This is the highest-value measurement in the whole task, because the two possible
    answers point at opposite work:

      - the detections are real shuttles  -> the corpus mislabels positives as background.
        The trainer has been shown a visible shuttle and told it is nothing, which is a
        mechanical cause of NO_RESPONSE, and the fix is relabelling, not collection.
      - the detections are not shuttles   -> they are genuine false positives and this
        pool is a free, perfectly targeted hard-negative mine.

    Either answer is useful. Neither is assumed: the counts below are automatic, the
    adjudication is a separate visual pass over a deterministic sample.
    """
    verify_baseline()
    model = load_baseline()
    import torch
    out = {}
    rows = []
    for sp in splits:
        root = os.path.join(MERGED, sp)
        with open(os.path.join(root, "_annotations.coco.json"), encoding="utf-8") as f:
            coco = json.load(f)
        labelled = {a["image_id"] for a in coco["annotations"]}
        unl = [i for i in coco["images"] if i["id"] not in labelled]
        hits = 0
        with torch.inference_mode():
            for im in unl:
                img = cv2.imread(os.path.join(root, im["file_name"]))
                if img is None:
                    continue
                gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
                cand = detect_frame(model, cv2.cvtColor(img, cv2.COLOR_BGR2RGB),
                                    threshold)
                if not cand:
                    continue
                hits += 1
                c = cand[0]
                sz = box_size(c["bbox"])
                pm = patch_metrics(gray, c["bbox"])
                clip, fnum, _ = clip_and_frame(im["file_name"])
                rows.append({
                    "record_type": "unlabelled_frame_detection",
                    "split": sp, "source_id": clip, "file_name": im["file_name"],
                    "frame_index": fnum, "bbox": c["bbox"], "confidence": c["score"],
                    "n_candidates": len(cand), "tile_index": c["tile"],
                    "shuttle_size_px": sz["diameter"],
                    "size_bucket": size_bucket(sz["diameter"]),
                    "clutter_background_ring_std":
                        None if pm is None else pm["background_ring_std"],
                    "contrast_snr": None if pm is None else pm["contrast_snr"],
                    "adjudication": "UNREVIEWED",
                })
        out[sp] = {
            "frames_in_split": len(coco["images"]),
            "unlabelled_frames": len(unl),
            "unlabelled_share": round(len(unl) / max(len(coco["images"]), 1), 4),
            "frames_where_baseline_fires": hits,
            "fire_rate_on_unlabelled": round(hits / max(len(unl), 1), 4)}
        print(f"  {sp:6s} unlabelled {len(unl):5d}  baseline fires >= {threshold}: "
              f"{hits:5d} ({out[sp]['fire_rate_on_unlabelled']:.1%})", flush=True)
    del model
    import gc
    gc.collect(); torch.cuda.empty_cache()

    os.makedirs(OUT, exist_ok=True)
    write_csv(os.path.join(OUT, "unlabelled_frame_detections.csv"), rows)
    doc = {"threshold": threshold, "checkpoint_sha256": FROZEN_SHA, "per_split": out,
           "total_detections": len(rows),
           "interpretation": "COUNTS ONLY. Whether these are missed labels or false "
                             "positives is not decided here - see "
                             "unlabelled_adjudication.json for the reviewed sample.",
           "note_from_corpus": "rfdetr_data/shuttle_merged/NOTES.txt already warns that "
                               "negative frames are 'capped, not trusted' and that "
                               "'some are missed labels rather than true negatives'."}
    with open(os.path.join(OUT, "unlabelled_probe.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    return doc, rows


# --------------------------------------------------------------- STEP 3 gap audit
def size_hist(diams, edges=(2, 4, 5, 6, 7, 8, 10, 12, 15, 25)):
    h = collections.Counter()
    for d in diams:
        lab = f"<{edges[0]}"
        for a, b in zip(edges, edges[1:]):
            if a <= d < b:
                lab = f"{a}-{b}"
                break
        else:
            if d >= edges[-1]:
                lab = f"{edges[-1]}+"
        h[lab] += 1
    order = [f"<{edges[0]}"] + [f"{a}-{b}" for a, b in zip(edges, edges[1:])] \
        + [f"{edges[-1]}+"]
    n = max(sum(h.values()), 1)
    return [{"band": k, "n": h.get(k, 0), "share": round(h.get(k, 0) / n, 4)}
            for k in order]


def split_profile(split, sample_images=True):
    """Measured distribution of one split of shuttle_merged."""
    root = os.path.join(MERGED, split)
    with open(os.path.join(root, "_annotations.coco.json"), encoding="utf-8") as f:
        coco = json.load(f)
    by_img = collections.defaultdict(list)
    for a in coco["annotations"]:
        x, y, w, h = a["bbox"]
        by_img[a["image_id"]].append([x, y, x + w, y + h])
    diams, clutters, brights, per_clip = [], [], [], collections.Counter()
    for im in coco["images"]:
        clip, _f, _ = clip_and_frame(im["file_name"])
        per_clip[clip] += 1
        boxes = by_img.get(im["id"], [])
        if not boxes or not sample_images:
            continue
        gray = cv2.imread(os.path.join(root, im["file_name"]), cv2.IMREAD_GRAYSCALE)
        if gray is None:
            continue
        brights.append(float(gray.mean()))
        for b in boxes:
            diams.append(box_size(b)["diameter"])
            pm = patch_metrics(gray, b)
            if pm:
                clutters.append(pm["background_ring_std"])
    labelled = {a["image_id"] for a in coco["annotations"]}
    return {
        "split": split, "images": len(coco["images"]),
        "annotations": len(coco["annotations"]),
        "unlabelled_frames": len(coco["images"]) - len(labelled),
        "unlabelled_share": round(1 - len(labelled) / max(len(coco["images"]), 1), 4),
        "positive_density_boxes_per_labelled_frame": round(
            len(coco["annotations"]) / max(len(labelled), 1), 4),
        "source_clips": len(per_clip),
        "frames_per_clip_median": med(list(per_clip.values())),
        "frames_per_clip_max": max(per_clip.values()) if per_clip else 0,
        "size_histogram": size_hist(diams),
        "size_percentiles": ({str(q): round(float(np.percentile(diams, q)), 2)
                              for q in (5, 25, 50, 75, 95)} if diams else {}),
        "share_under_6px": (round(sum(1 for d in diams if d < 6) / len(diams), 4)
                            if diams else None),
        "clutter_bands": ({b: round(sum(1 for c in clutters
                                        if clutter_band(c) == b) / len(clutters), 4)
                           for b in ("low", "medium", "high")} if clutters else {}),
        "clutter_median": med(clutters),
        "frame_brightness_median": med(brights),
        "frame_brightness_p10_p90": ([round(float(np.percentile(brights, 10)), 2),
                                      round(float(np.percentile(brights, 90)), 2)]
                                     if brights else None),
        "venue_labels": "UNKNOWN - not recorded in the corpus",
        "camera_angle_labels": "UNKNOWN - not recorded in the corpus",
        "camera_distance_labels": "UNKNOWN - shuttle size is the only available proxy",
        "indoor_outdoor_labels": "UNKNOWN - not recorded in the corpus",
    }


def gap_audit():
    """
    STEP 3. Train vs frozen test vs the measured failure set.

    The question is not "is there enough data", it is "which part of the input space is
    the training set missing relative to where the model fails". Anything the corpus does
    not record - venue, camera, indoor/outdoor - is reported as UNKNOWN rather than
    guessed from filenames.
    """
    verify_baseline()
    profiles = {sp: split_profile(sp) for sp in ("train", "valid", "test")}

    fails = []
    path = os.path.join(OUT, "failure_records.jsonl")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                if (r["record_type"] == "ground_truth"
                        and r["outcome"].startswith("FALSE_NEGATIVE")):
                    fails.append(r)

    fail_prof = {
        "n": len(fails),
        "size_histogram": size_hist([r["shuttle_size_px"] for r in fails]),
        "share_under_6px": (round(sum(1 for r in fails
                                      if r["shuttle_size_px"] < 6) / len(fails), 4)
                            if fails else None),
        "clutter_bands": ({b: round(sum(1 for r in fails
                                        if r["clutter_band"] == b) / len(fails), 4)
                           for b in ("low", "medium", "high")} if fails else {}),
        "clutter_median": med([r["clutter_background_ring_std"] for r in fails]),
        "no_response_share": (round(sum(r["detector_response"] == "NO_RESPONSE"
                                        for r in fails) / len(fails), 4)
                              if fails else None),
    }

    # exposure ratio: share of TRAINING boxes in a band / share of FAILURES in that band.
    # < 1 means the band is under-represented in training relative to where it fails.
    tr = {b["band"]: b["share"] for b in profiles["train"]["size_histogram"]}
    fl = {b["band"]: b["share"] for b in fail_prof["size_histogram"]}
    size_gap = [{"band": k, "train_share": tr.get(k, 0.0),
                 "failure_share": fl.get(k, 0.0),
                 "exposure_ratio": (round(tr.get(k, 0.0) / fl[k], 3)
                                    if fl.get(k) else None)}
                for k in tr]
    trc = profiles["train"]["clutter_bands"]
    flc = fail_prof["clutter_bands"]
    clutter_gap = [{"band": k, "train_share": trc.get(k),
                    "failure_share": flc.get(k),
                    "exposure_ratio": (round(trc[k] / flc[k], 3)
                                       if (trc.get(k) and flc.get(k)) else None)}
                   for k in ("low", "medium", "high")]
    return {"profiles": profiles, "failure_profile": fail_prof,
            "size_exposure_gap": size_gap, "clutter_exposure_gap": clutter_gap,
            "exposure_ratio_definition":
                "share of TRAINING boxes in the band / share of FAILURES in the band. "
                "Below 1.0 means training under-covers the band relative to where the "
                "model actually fails; above 1.0 means it over-covers it."}


# ------------------------------------------------------- STEP 5 integrity + splits
def phash(path, size=16):
    """
    16x16 difference hash -> 256 bits, packed to 32 bytes.

    An 8x8 AVERAGE hash was tried first and is useless on this corpus: the camera is
    static within a clip and the scene is a green court, so every frame of a rally
    collapses to the same 64-bit value and the check reported 29 "cross-split
    near-duplicate groups" that were really just whole clips. A dHash encodes horizontal
    gradient structure rather than global brightness, at 4x the bit depth, and is
    compared by HAMMING DISTANCE rather than exact bucket equality.
    """
    img = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
    if img is None:
        return None
    small = cv2.resize(img, (size + 1, size), interpolation=cv2.INTER_AREA)
    bits = (small[:, 1:] > small[:, :-1]).flatten()
    return np.packbits(bits)


_POPCOUNT = np.array([bin(i).count("1") for i in range(256)], dtype=np.uint8)


def hamming_matrix(a, b, chunk=512):
    """Min Hamming distance from every row of `a` to any row of `b`, plus the argmin."""
    best = np.full(len(a), 1 << 20, dtype=np.int32)
    arg = np.full(len(a), -1, dtype=np.int64)
    for i in range(0, len(a), chunk):
        blk = a[i:i + chunk]
        d = _POPCOUNT[np.bitwise_xor(blk[:, None, :], b[None, :, :])].sum(axis=2)
        j = d.argmin(axis=1)
        best[i:i + chunk] = d[np.arange(len(blk)), j]
        arg[i:i + chunk] = j
    return best, arg


def integrity(root=MERGED, splits=("train", "valid", "test"), hash_images=True):
    """
    STEP 5. Duplicates, near-duplicates, annotation validity, and split leakage.

    Near-duplicate detection uses an 8x8 average hash with an exact-bucket match. That
    finds re-encodes and near-identical frames; it will not find a frame shifted by two
    pixels, and that limitation is reported rather than papered over.
    """
    per_split, exact, near, clip_map = {}, collections.defaultdict(list), \
        collections.defaultdict(list), collections.defaultdict(set)
    problems = collections.Counter()
    bad_rows = []
    for sp in splits:
        d = os.path.join(root, sp)
        with open(os.path.join(d, "_annotations.coco.json"), encoding="utf-8") as f:
            coco = json.load(f)
        dims = {i["id"]: (i["width"], i["height"]) for i in coco["images"]}
        names = {i["id"]: i["file_name"] for i in coco["images"]}
        n_oob = n_tiny = n_zero = n_big = 0
        for a in coco["annotations"]:
            x, y, w, h = a["bbox"]
            W, H = dims.get(a["image_id"], (NET, NET))
            if w <= 0 or h <= 0:
                n_zero += 1
                bad_rows.append({"split": sp, "file_name": names[a["image_id"]],
                                 "problem": "non_positive_box", "bbox": [x, y, w, h]})
            elif x < -0.5 or y < -0.5 or x + w > W + 0.5 or y + h > H + 0.5:
                n_oob += 1
                bad_rows.append({"split": sp, "file_name": names[a["image_id"]],
                                 "problem": "out_of_bounds", "bbox": [x, y, w, h]})
            if 0 < w * h <= 2.0 or min(w, h) <= 1.0:
                n_tiny += 1
                bad_rows.append({"split": sp, "file_name": names[a["image_id"]],
                                 "problem": "degenerate_small", "bbox": [x, y, w, h]})
            if w * h > 0.05 * W * H:
                n_big += 1
                bad_rows.append({"split": sp, "file_name": names[a["image_id"]],
                                 "problem": "implausibly_large", "bbox": [x, y, w, h]})
        corrupt = []
        for im in coco["images"]:
            p = os.path.join(d, im["file_name"])
            clip, _f, _ = clip_and_frame(im["file_name"])
            clip_map[clip].add(sp)
            if not hash_images:
                continue
            fh = sha256(p) if os.path.exists(p) else None
            if fh is None:
                corrupt.append(im["file_name"]); continue
            exact[fh].append((sp, im["file_name"]))
            ph = phash(p)
            if ph is None:
                corrupt.append(im["file_name"])
            else:
                near[sp].append((im["file_name"], ph))
        per_split[sp] = {
            "images": len(coco["images"]), "annotations": len(coco["annotations"]),
            "categories": [c["name"] for c in coco["categories"]],
            "corrupt_images": len(corrupt),
            "boxes_non_positive": n_zero, "boxes_out_of_bounds": n_oob,
            "boxes_degenerate_small": n_tiny, "boxes_implausibly_large": n_big,
            "source_clips": len({clip_and_frame(i["file_name"])[0]
                                 for i in coco["images"]})}
        problems["corrupt"] += len(corrupt)

    def cross_exact(groups):
        same, xsplit = 0, []
        for _h, items in groups.items():
            if len(items) < 2:
                continue
            if len({s for s, _ in items}) > 1:
                xsplit.append([f"{s}/{n}" for s, n in items])
            else:
                same += 1
        return same, xsplit

    ex_same, ex_cross = cross_exact(exact) if hash_images else (0, [])

    # Near duplicates ACROSS splits, by Hamming distance. The distance distribution is
    # reported so the cut is chosen from the data rather than asserted; a threshold with
    # no distribution behind it is how the 8x8 version produced 29 phantom leaks.
    nd = {"pairs_at_or_below_threshold": 0, "threshold_bits": 12, "examples": [],
          "min_distance_percentiles": {}, "compared": 0}
    if hash_images and all(near.get(s) for s in splits):
        train_h = np.array([h for _n, h in near["train"]])
        worst = []
        for sp in [s for s in splits if s != "train"]:
            other = np.array([h for _n, h in near[sp]])
            best, arg = hamming_matrix(other, train_h)
            nd["compared"] += len(other) * len(train_h)
            nd["min_distance_percentiles"][f"{sp}_vs_train"] = {
                str(q): int(np.percentile(best, q)) for q in (0, 1, 5, 25, 50)}
            for i in np.argsort(best)[:20]:
                worst.append({"split": sp, "file": near[sp][i][0],
                              "nearest_train_file": near["train"][arg[i]][0],
                              "hamming_bits_of_256": int(best[i])})
            nd["pairs_at_or_below_threshold"] += int((best <= nd["threshold_bits"]).sum())
        nd["examples"] = sorted(worst, key=lambda d: d["hamming_bits_of_256"])[:15]
    nr_cross = nd["examples"]
    leaky_clips = {c: sorted(s) for c, s in clip_map.items() if len(s) > 1}

    return {
        "root": os.path.relpath(root, HERE).replace("\\", "/"),
        "per_split": per_split,
        "exact_duplicates": {
            "method": "SHA-256 of the image file",
            "groups_within_one_split": ex_same,
            "groups_spanning_splits": len(ex_cross),
            "examples": ex_cross[:10]},
        "near_duplicates": {
            "method": "16x16 dHash (256 bits), min Hamming distance from every "
                      "valid/test image to every train image",
            "why_not_average_hash": "an 8x8 average hash collapses every frame of a "
                                    "static-camera rally to one value and reported 29 "
                                    "phantom cross-split groups",
            "limitation": "robust to re-encoding and small brightness shifts; will NOT "
                          "match a frame that is cropped or rescaled differently",
            **nd},
        "split_leakage": {
            "grouping": "source clip, parsed by validation_dataset_audit.clip_and_frame",
            "clips_total": len(clip_map),
            "clips_appearing_in_more_than_one_split": len(leaky_clips),
            "leaky_clips": leaky_clips,
            "source_clip_disjoint": len(leaky_clips) == 0},
        "annotation_problem_rows": bad_rows[:200],
        "annotation_problem_total": len(bad_rows),
    }


# ---------------------------------------------------------------- contact sheets
def sheet(rows, title, path, root_of, box_of, cols=6, half=32, scale=6,
          label_of=None, colour=(0, 220, 255)):
    panels, labels = [], []
    for r in rows:
        img = cv2.imread(os.path.join(root_of(r), r["file_name"]))
        if img is None:
            continue
        H, W = img.shape[:2]
        b = box_of(r)
        cx, cy = int(round((b[0] + b[2]) / 2)), int(round((b[1] + b[3]) / 2))
        x1, y1, x2, y2 = cx - half, cy - half, cx + half, cy + half
        pad = np.zeros((2 * half, 2 * half, 3), np.uint8)
        sx1, sy1, sx2, sy2 = max(0, x1), max(0, y1), min(W, x2), min(H, y2)
        if sx2 > sx1 and sy2 > sy1:
            pad[sy1 - y1:sy2 - y1, sx1 - x1:sx2 - x1] = img[sy1:sy2, sx1:sx2]
        crop = cv2.resize(pad, None, fx=scale, fy=scale,
                          interpolation=cv2.INTER_NEAREST)
        cv2.rectangle(crop, (int((b[0] - x1) * scale), int((b[1] - y1) * scale)),
                      (int((b[2] - x1) * scale), int((b[3] - y1) * scale)), colour, 1)
        panels.append(crop)
        labels.append(label_of(r) if label_of else "")
    if not panels:
        return None
    ph, pw = panels[0].shape[:2]
    padp, bar = 6, 16
    rows_n = (len(panels) + cols - 1) // cols
    canvas = np.full((rows_n * (ph + bar + padp) + 34,
                      cols * (pw + padp) + padp, 3), 28, np.uint8)
    cv2.putText(canvas, title, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                (235, 235, 235), 1, cv2.LINE_AA)
    for i, (p, lab) in enumerate(zip(panels, labels)):
        rr, cc = divmod(i, cols)
        y, x = 34 + rr * (ph + bar + padp), padp + cc * (pw + padp)
        canvas[y:y + ph, x:x + pw] = p
        cv2.putText(canvas, f"{i:02d} {lab}", (x, y + ph + 12),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.34, (200, 200, 200), 1, cv2.LINE_AA)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    cv2.imwrite(path, canvas)
    return os.path.relpath(path, HERE).replace("\\", "/")


def spaced(rows, n, key):
    pool = sorted(rows, key=lambda r: (key(r), r["file_name"]))
    if len(pool) <= n:
        return pool
    step = len(pool) / float(n)
    return [pool[min(len(pool) - 1, int(i * step + step / 2))] for i in range(n)]


def failure_sheets(split="test"):
    path = os.path.join(OUT, "failure_records.jsonl")
    with open(path, encoding="utf-8") as f:
        recs = [json.loads(l) for l in f]
    gts = [r for r in recs if r["record_type"] == "ground_truth"
           and r["split"] == split]
    fps = [r for r in recs if r["record_type"] == "false_positive"
           and r["split"] == split]
    d = os.path.join(OUT, "failure_contact_sheets")
    root = lambda r: os.path.join(MERGED, r["split"])                # noqa: E731
    made = []
    for cat in ("FALSE_NEGATIVE_SMALL", "FALSE_NEGATIVE_CLUTTER",
                "FALSE_NEGATIVE_OTHER", "INVALID_OR_UNCERTAIN",
                "DETECTED_LOWER_RANK"):
        sel = spaced([r for r in gts if r["outcome"] == cat], 24,
                     lambda r: r["shuttle_size_px"])
        p = sheet(sel, f"{split}: {cat} (n={len(sel)}, evenly spaced by size)",
                  os.path.join(d, f"{split}_{cat.lower()}.png"),
                  root, lambda r: r["gt_box"],
                  label_of=lambda r: f"{r['shuttle_size_px']:.1f}px "
                                     f"{r['detector_response'][:4]} "
                                     f"cl{r['clutter_background_ring_std'] or 0:.0f}")
        if p:
            made.append(p)
    # false positives, by confidence - this is the hard-negative mine
    sel = sorted(fps, key=lambda r: -r["confidence"])[:24]
    p = sheet(sel, f"{split}: highest-confidence FALSE POSITIVES (n={len(sel)})",
              os.path.join(d, f"{split}_false_positives_top_confidence.png"),
              root, lambda r: r["predicted_boxes"][0],
              label_of=lambda r: f"{r['confidence']:.2f} {r['region'][:6]} "
                                 f"cl{r['clutter_background_ring_std'] or 0:.0f}",
              colour=(0, 80, 255))
    if p:
        made.append(p)
    sel = spaced(fps, 24, lambda r: -r["confidence"])
    p = sheet(sel, f"{split}: FALSE POSITIVES evenly spaced by confidence (n={len(sel)})",
              os.path.join(d, f"{split}_false_positives_spaced.png"),
              root, lambda r: r["predicted_boxes"][0],
              label_of=lambda r: f"{r['confidence']:.2f} {r['region'][:6]}",
              colour=(0, 80, 255))
    if p:
        made.append(p)
    return made


def unlabelled_sheets(limit=48):
    p = os.path.join(OUT, "unlabelled_frame_detections.csv")
    with open(p, encoding="utf-8") as f:
        rows = [dict(r, confidence=float(r["confidence"]),
                     bbox=json.loads(r["bbox"].replace("'", '"')),
                     shuttle_size_px=float(r["shuttle_size_px"]))
                for r in csv.DictReader(f)]
    made = []
    for sp in ("train", "test"):
        sub = [r for r in rows if r["split"] == sp]
        sel = spaced(sub, limit, lambda r: -r["confidence"])
        made.append(sheet(
            sel, f"{sp}: baseline fires on frames labelled EMPTY (n={len(sel)}) - "
                 f"missed label or false positive?",
            os.path.join(OUT, "failure_contact_sheets",
                         f"{sp}_unlabelled_frame_detections.png"),
            lambda r: os.path.join(MERGED, r["split"]), lambda r: r["bbox"],
            label_of=lambda r: f"{r['confidence']:.2f} {r['shuttle_size_px']:.1f}px",
            colour=(0, 255, 255)))
        write_csv(os.path.join(OUT, f"unlabelled_review_sample_{sp}.csv"),
                  [{"panel": i, "file_name": r["file_name"], "split": r["split"],
                    "confidence": r["confidence"], "bbox": json.dumps(r["bbox"]),
                    "shuttle_size_px": r["shuttle_size_px"]}
                   for i, r in enumerate(sel)])
    return [m for m in made if m]


# ------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", required=True,
                    choices=["baseline", "mine", "unlabelled", "sheets", "gap",
                             "integrity"])
    ap.add_argument("--split", default="test")
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)

    if a.stage == "baseline":
        m = baseline_manifest()
        print(json.dumps(m, indent=1))
    elif a.stage == "mine":
        t0 = time.perf_counter()
        recs, fps, counts = mine(a.split)
        s = write_mining(a.split, recs, fps, counts)
        frames = len({r["file_name"] for r in recs} | {r["file_name"] for r in fps})
        with open(os.path.join(MERGED, a.split, "_annotations.coco.json"),
                  encoding="utf-8") as f:
            n_frames = len(json.load(f)["images"])
        s["frames"] = n_frames
        s["false_positives_per_frame"] = round(len(fps) / max(n_frames, 1), 4)
        p = os.path.join(OUT, f"failure_summary_{a.split}.json")
        with open(p, encoding="utf-8", mode="w") as f:
            json.dump(s, f, indent=1)
        if a.split == "test":
            with open(os.path.join(OUT, "failure_summary.json"), "w",
                      encoding="utf-8") as f:
                json.dump(s, f, indent=1)
        print(f"\n[{a.split}] {s['ground_truth_instances']} GT, {s['false_positives']} FP "
              f"over {n_frames} frames  ({time.perf_counter()-t0:.0f}s)")
        for k, v in s["outcome_counts"].items():
            print(f"  {k:<28}{v:>6}{s['outcome_shares'][k]:>9.2%}")
        print(f"  recall top1 {s['recall_top1']}  any rank {s['recall_any_rank']}  "
              f"FP/frame {s['false_positives_per_frame']}")
        print(f"  by clutter: {json.dumps(s['by_clutter_band'])}")
    elif a.stage == "unlabelled":
        doc, rows = probe_unlabelled()
        print(json.dumps(doc["per_split"], indent=1))
    elif a.stage == "sheets":
        for p in failure_sheets(a.split) + unlabelled_sheets():
            print(" ", p)
    elif a.stage == "gap":
        g = gap_audit()
        with open(os.path.join(OUT, "dataset_gap.json"), "w", encoding="utf-8") as f:
            json.dump(g, f, indent=1)
        print(json.dumps({"size_exposure_gap": g["size_exposure_gap"],
                          "clutter_exposure_gap": g["clutter_exposure_gap"]}, indent=1))
        for sp, p in g["profiles"].items():
            print(f"{sp:6s} imgs {p['images']:5d} clips {p['source_clips']:4d} "
                  f"unlabelled {p['unlabelled_share']:.1%} "
                  f"<6px {p['share_under_6px']} clutter {p['clutter_bands']} "
                  f"bright {p['frame_brightness_median']}")
    else:
        g = integrity()
        with open(os.path.join(OUT, "integrity_merged.json"), "w", encoding="utf-8") as f:
            json.dump(g, f, indent=1)
        print(json.dumps({k: v for k, v in g.items()
                          if k != "annotation_problem_rows"}, indent=1)[:4000])


if __name__ == "__main__":
    main()
