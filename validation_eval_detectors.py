"""
STEP 3/5/6/9 - accuracy evaluation of the racket and shuttle detectors.

NOTHING IS RETRAINED, REPLACED OR RE-THRESHOLDED. The shipped checkpoints are run in
their production configuration and only measured.

THREE EVALUATIONS, DELIBERATELY KEPT APART
    racket_frame   637 640x640 frames, full-frame inference   -> comparable to production
    shuttle_tile   4430 256x256 tiles, one forward pass each  -> DEBUG ONLY, see below
    shuttle_frame  1926 640x640 frames, 9-tile production inference + NMS -> production

WHY TILE-LEVEL SHUTTLE METRICS ARE NOT A PRODUCTION NUMBER
    build_shuttle_tiles.py keeps EVERY positive tile plus a capped sample of negatives
    (`chosen = positives + negatives[:n_neg]`). Production instead runs all 9 tiles of
    every frame, the overwhelming majority of which contain no shuttle. The tile test set
    is therefore enriched with positives relative to production, which inflates precision
    - a false positive has far fewer opportunities to occur. The ratio is measured and
    reported rather than asserted. Tile metrics are kept for debugging the detector; the
    frame-level run is the one that describes production.

HOW THE THRESHOLD SWEEP STAYS FAITHFUL
    Inference runs ONCE at a low floor (0.01). For each threshold T the raw boxes are
    filtered to score >= T and only then passed through NMS - the same order production
    uses (predict(threshold) filters inside, then run_tiled applies NMS). At T = the
    production threshold this reproduces production exactly, so the sweep and the
    headline number come from one pass and cannot disagree.

    The sweep is REPORTED, not applied. No config is written.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import re
import sys
import time

import cv2
import numpy as np
import torch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from pipeline import nms, tile_origins, unpack, as_list          # noqa: E402
from src.components.rfdetr_backend import load_rfdetr            # noqa: E402

OUT = os.path.join(HERE, "outputs", "racket_shuttle_validation")
LOW_FLOOR = 0.01          # inference floor; thresholds applied in post
NET, TILE, OVERLAP = 640, 256, 64

MODELS = {
    "racket": dict(weights="runs/racket_medium_1152/checkpoint_best_total.pth",
                   resolution=1152, queries=20, prod_threshold=0.45,
                   data="rfdetr_data/racket_clean", tiled=False, nms_iou=None),
    "shuttle_tile": dict(weights="runs/shuttle_medium_1024/checkpoint_best_total.pth",
                         resolution=1024, queries=10, prod_threshold=0.35,
                         data="rfdetr_data/shuttle_tiled", tiled=False, nms_iou=0.45),
    "shuttle_frame": dict(weights="runs/shuttle_medium_1024/checkpoint_best_total.pth",
                          resolution=1024, queries=10, prod_threshold=0.35,
                          data="rfdetr_data/shuttle_merged", tiled=True, nms_iou=0.45),
}


# ------------------------------------------------------------------ inference
def raw_detections(cfg, split, limit=None, batch=8):
    """
    Run the model once at LOW_FLOOR. Returns
        per_image[file_name] = (boxes_xyxy_in_image_space, scores)
    plus the COCO dict and a timing breakdown.
    """
    root = os.path.join(HERE, cfg["data"], split)
    coco = json.load(open(os.path.join(root, "_annotations.coco.json"),
                          encoding="utf-8"))
    images = coco["images"] if limit is None else coco["images"][:limit]

    axis = tile_origins(NET, TILE, OVERLAP)
    origins = [(ox, oy) for oy in axis for ox in axis]
    bs = len(origins) if cfg["tiled"] else batch
    model = load_rfdetr(os.path.join(HERE, cfg["weights"]), cfg["resolution"],
                        cfg["queries"], fp16=True, batch_size=bs)

    t = collections.Counter()
    out = {}
    t_all = time.perf_counter()
    with torch.inference_mode():
        if cfg["tiled"]:
            for im in images:
                p = os.path.join(root, im["file_name"])
                t0 = time.perf_counter()
                img = cv2.cvtColor(cv2.imread(p), cv2.COLOR_BGR2RGB)
                t["load"] += time.perf_counter() - t0
                t0 = time.perf_counter()
                crops = [img[oy:oy + TILE, ox:ox + TILE] for ox, oy in origins]
                t["tile_generation"] += time.perf_counter() - t0
                t0 = time.perf_counter()
                dets = as_list(model.predict(crops, threshold=LOW_FLOOR))
                torch.cuda.synchronize()
                t["gpu_inference"] += time.perf_counter() - t0
                t0 = time.perf_counter()
                bb, ss = [], []
                for k, (ox, oy) in enumerate(origins):
                    if k >= len(dets):
                        break
                    b, s = unpack(dets[k])
                    for (x1, y1, x2, y2), sc in zip(b, s):
                        bb.append([x1 + ox, y1 + oy, x2 + ox, y2 + oy])
                        ss.append(float(sc))
                t["box_restoration"] += time.perf_counter() - t0
                out[im["file_name"]] = (bb, ss)
        else:
            for i in range(0, len(images), batch):
                grp = images[i:i + batch]
                t0 = time.perf_counter()
                imgs = [cv2.cvtColor(cv2.imread(os.path.join(root, g["file_name"])),
                                     cv2.COLOR_BGR2RGB) for g in grp]
                t["load"] += time.perf_counter() - t0
                t0 = time.perf_counter()
                dets = as_list(model.predict(imgs, threshold=LOW_FLOOR))
                torch.cuda.synchronize()
                t["gpu_inference"] += time.perf_counter() - t0
                for k, g in enumerate(grp):
                    if k < len(dets):
                        b, s = unpack(dets[k])
                    else:
                        b, s = [], []
                    out[g["file_name"]] = ([list(map(float, x)) for x in b],
                                           [float(x) for x in s])
    t["wall_total"] = time.perf_counter() - t_all
    del model
    torch.cuda.empty_cache()
    return out, coco, images, dict(t)


# ----------------------------------------------------------------- evaluation
def apply_threshold(raw, thr, nms_iou):
    """Filter to score >= thr, then NMS. Same order production uses."""
    res = {}
    for fn, (bb, ss) in raw.items():
        keep = [i for i, s in enumerate(ss) if s >= thr]
        b = [bb[i] for i in keep]
        s = [ss[i] for i in keep]
        if nms_iou is not None and b:
            k = nms(b, s, nms_iou)
            b = [b[i] for i in k]
            s = [s[i] for i in k]
        res[fn] = (b, s)
    return res


def coco_eval(coco, images, dets, cat_id=0):
    """Standard COCO AP. Returns AP50-95, AP50, AP75 and the recall summary."""
    from pycocotools.coco import COCO
    from pycocotools.cocoeval import COCOeval
    import contextlib
    import io as _io

    keep_ids = {im["id"] for im in images}
    sub = {"images": images,
           "annotations": [a for a in coco["annotations"] if a["image_id"] in keep_ids],
           "categories": coco["categories"]}
    if not sub["annotations"]:
        return {"note": "no ground-truth annotations in this subset - AP not computed"}
    tmp = os.path.join(OUT, "_gt_tmp.json")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(sub, f)
    with contextlib.redirect_stdout(_io.StringIO()):
        gt = COCO(tmp)
    os.remove(tmp)

    by_name = {im["file_name"]: im["id"] for im in images}
    rows = []
    for fn, (bb, ss) in dets.items():
        iid = by_name.get(fn)
        if iid is None:
            continue
        for (x1, y1, x2, y2), s in zip(bb, ss):
            rows.append({"image_id": iid, "category_id": cat_id,
                         "bbox": [x1, y1, x2 - x1, y2 - y1], "score": float(s)})
    if not rows:
        return {"AP50_95": 0.0, "AP50": 0.0, "AP75": 0.0,
                "note": "model produced no detections at this threshold"}
    with contextlib.redirect_stdout(_io.StringIO()):
        dt = gt.loadRes(rows)
        E = COCOeval(gt, dt, "bbox")
        E.evaluate(); E.accumulate(); E.summarize()
    s = E.stats
    return {"AP50_95": round(float(s[0]), 4), "AP50": round(float(s[1]), 4),
            "AP75": round(float(s[2]), 4),
            "AR_maxdet100": round(float(s[8]), 4),
            "n_detections": len(rows)}


def pr_at(coco, images, dets, iou_thr=0.5):
    """
    Greedy IoU matching at one threshold -> TP/FP/FN, precision, recall, F1.

    Highest-confidence detection matches first; each ground-truth box may be matched
    once. Returns per-image error counts so the taxonomy in STEP 4 can be built from
    the same matching rather than a second, possibly inconsistent one.
    """
    gt_by_img = collections.defaultdict(list)
    for a in coco["annotations"]:
        x, y, w, h = a["bbox"]
        gt_by_img[a["image_id"]].append([x, y, x + w, y + h])
    tp = fp = fn = 0
    per_image = {}
    matched_scores, unmatched_scores = [], []
    for im in images:
        g = list(gt_by_img.get(im["id"], []))
        b, s = dets.get(im["file_name"], ([], []))
        order = np.argsort(s)[::-1] if s else []
        used = set()
        i_tp = i_fp = 0
        rec = {"tp": [], "fp": [], "fn": []}
        for i in order:
            best, best_iou = -1, 0.0
            for j, gb in enumerate(g):
                if j in used:
                    continue
                v = _iou(b[i], gb)
                if v > best_iou:
                    best, best_iou = j, v
            if best >= 0 and best_iou >= iou_thr:
                used.add(best); i_tp += 1
                matched_scores.append(s[i])
                rec["tp"].append({"box": b[i], "score": s[i], "iou": round(best_iou, 3)})
            else:
                i_fp += 1
                unmatched_scores.append(s[i])
                rec["fp"].append({"box": b[i], "score": s[i],
                                  "best_iou": round(best_iou, 3)})
        i_fn = len(g) - len(used)
        for j, gb in enumerate(g):
            if j not in used:
                rec["fn"].append({"box": gb})
        tp += i_tp; fp += i_fp; fn += i_fn
        per_image[im["file_name"]] = rec
    p = tp / (tp + fp) if (tp + fp) else None
    r = tp / (tp + fn) if (tp + fn) else None
    f1 = (2 * p * r / (p + r)) if (p and r) else (0.0 if p is not None and r is not None
                                                  else None)
    n = max(len(images), 1)
    return {
        "iou_threshold": iou_thr, "tp": tp, "fp": fp, "fn": fn,
        "precision": None if p is None else round(p, 4),
        "recall": None if r is None else round(r, 4),
        "f1": None if f1 is None else round(f1, 4),
        "false_positives_per_image": round(fp / n, 4),
        "false_negatives_per_image": round(fn / n, 4),
        "n_images": len(images),
        "n_ground_truth": sum(len(v) for v in gt_by_img.values()),
        "matched_score_stats": _stats(matched_scores),
        "unmatched_score_stats": _stats(unmatched_scores),
    }, per_image


def _iou(a, b):
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    w, h = max(0.0, x2 - x1), max(0.0, y2 - y1)
    inter = w * h
    ua = ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)
    return inter / ua if ua > 0 else 0.0


def _stats(v):
    if not v:
        return None
    a = np.array(v, float)
    return {"n": int(len(a)), "min": round(float(a.min()), 4),
            "p25": round(float(np.percentile(a, 25)), 4),
            "median": round(float(np.median(a)), 4),
            "p75": round(float(np.percentile(a, 75)), 4),
            "max": round(float(a.max()), 4), "mean": round(float(a.mean()), 4)}


def sweep(coco, images, raw, nms_iou, lo=0.05, hi=0.90, step=0.05):
    rows = []
    t = lo
    while t <= hi + 1e-9:
        d = apply_threshold(raw, t, nms_iou)
        m, _ = pr_at(coco, images, d)
        rows.append({"threshold": round(t, 2), "precision": m["precision"],
                     "recall": m["recall"], "f1": m["f1"], "tp": m["tp"],
                     "fp": m["fp"], "fn": m["fn"],
                     "fp_per_image": m["false_positives_per_image"]})
        t += step
    return rows


# ----------------------------------------------------------------------- main
def run(name, split="test", limit=None):
    cfg = MODELS[name]
    print(f"\n=== {name}  split={split}  ({cfg['data']})", flush=True)
    raw, coco, images, timing = raw_detections(cfg, split, limit)
    n = len(images)
    print(f"  {n} images, inference {timing['wall_total']:.1f}s "
          f"({1000*timing['wall_total']/n:.1f} ms/image incl. load)", flush=True)

    thr = cfg["prod_threshold"]
    dets = apply_threshold(raw, thr, cfg["nms_iou"])
    metrics, per_image = pr_at(coco, images, dets)
    ap = coco_eval(coco, images, dets)

    # detections BEFORE and AFTER nms, for the duplicate analysis STEP 6 asks for
    pre = sum(len([s for s in ss if s >= thr]) for _, ss in raw.values())
    post = sum(len(b) for b, _ in dets.values())

    gt_areas = [a["bbox"][2] * a["bbox"][3] for a in coco["annotations"]
                if a["image_id"] in {im["id"] for im in images}]
    det_areas = [(b[2] - b[0]) * (b[3] - b[1]) for bb, _ in dets.values() for b in bb]

    doc = {
        "evaluation": name,
        "checkpoint": cfg["weights"],
        "resolution": cfg["resolution"], "num_queries": cfg["queries"],
        "threshold": thr, "nms_iou": cfg["nms_iou"],
        "inference": ("9-tile 256px/64overlap + NMS (production path)" if cfg["tiled"]
                      else "single forward pass per image"),
        "dataset": cfg["data"], "split": split,
        "coordinate_space": "image pixels (640x640 frame)" if cfg["tiled"] or name == "racket"
                            else "tile pixels (256x256)",
        "n_images": n,
        "metrics_at_production_threshold": metrics,
        "coco_ap": ap,
        "detections_before_nms": pre, "detections_after_nms": post,
        "duplicates_removed_by_nms": pre - post,
        "gt_box_area_px": _stats(gt_areas),
        "detected_box_area_px": _stats(det_areas),
        "timing_seconds": {k: round(v, 3) for k, v in timing.items()},
        "threshold_sweep": sweep(coco, images, raw, cfg["nms_iou"]),
    }
    m = metrics
    print(f"  P {m['precision']}  R {m['recall']}  F1 {m['f1']}   "
          f"TP {m['tp']} FP {m['fp']} FN {m['fn']}")
    print(f"  AP50 {ap.get('AP50')}  AP50-95 {ap.get('AP50_95')}")
    print(f"  FP/image {m['false_positives_per_image']}  "
          f"FN/image {m['false_negatives_per_image']}")
    print(f"  NMS removed {pre - post} duplicate boxes ({pre} -> {post})")
    return doc, raw, coco, images, per_image, dets


def main():
    ap_ = argparse.ArgumentParser()
    ap_.add_argument("--only", default=None)
    ap_.add_argument("--limit", type=int, default=None)
    ap_.add_argument("--split", default="test")
    a = ap_.parse_args()
    os.makedirs(OUT, exist_ok=True)
    names = [a.only] if a.only else list(MODELS)
    for nm in names:
        doc, raw, coco, images, per_image, dets = run(nm, a.split, a.limit)
        sub = os.path.join(OUT, "racket" if nm == "racket" else "shuttle")
        os.makedirs(sub, exist_ok=True)
        fn = {"racket": "metrics.json", "shuttle_tile": "tile_level_metrics.json",
              "shuttle_frame": "frame_level_metrics.json"}[nm]
        with open(os.path.join(sub, fn), "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=1)
        # raw per-image matching, for the error taxonomy step
        with open(os.path.join(sub, f"_matching_{nm}.json"), "w", encoding="utf-8") as f:
            json.dump({"split": a.split, "threshold": MODELS[nm]["prod_threshold"],
                       "per_image": per_image}, f)
        # confidence csv
        with open(os.path.join(sub, f"confidence_{nm}.csv"), "w", encoding="utf-8") as f:
            f.write("file_name,score,x1,y1,x2,y2,area_px,matched\n")
            for name_, rec in per_image.items():
                for kind in ("tp", "fp"):
                    for d in rec[kind]:
                        b = d["box"]
                        f.write(f"{name_},{d['score']:.4f},{b[0]:.1f},{b[1]:.1f},"
                                f"{b[2]:.1f},{b[3]:.1f},"
                                f"{(b[2]-b[0])*(b[3]-b[1]):.1f},"
                                f"{1 if kind == 'tp' else 0}\n")
        print(f"  -> {os.path.join(sub, fn)}")


if __name__ == "__main__":
    main()
