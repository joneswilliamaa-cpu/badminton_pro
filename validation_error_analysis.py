"""
STEP 4 + 6 - structured error taxonomy for the racket and shuttle detectors.

EVERY CATEGORY IS ASSIGNED FROM A MEASURED PROPERTY, not from an impression. Where a
category cannot be decided from available signal it is reported as *_OTHER rather than
guessed at, and categories that do not occur are reported as zero rather than omitted.

Signals used
    person boxes      joined from dataset_clean/badminton.v1i.coco by file name, so
                      "false positive on a player body" is an overlap test, not a look
    blur              variance of the Laplacian inside the box; low variance = smeared
    brightness        mean luminance inside the box, and the box's percentile against
                      the frame, so "bright object" and "low light" are measured
    edge contact      box touches the frame border -> partial object
    crowding          IoU against other ground-truth boxes -> occlusion/overlap
    tile boundary     distance of the box to the nearest 256px tile seam, for shuttle

Contact sheets are sampled DETERMINISTICALLY (sorted by confidence, fixed stride), never
hand-picked, so the examples cannot be chosen to flatter or damn the model.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import sys

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from pipeline import tile_origins                                  # noqa: E402

OUT = os.path.join(HERE, "outputs", "racket_shuttle_validation")
NET, TILE, OVERLAP = 640, 256, 64
TILE_SEAMS = sorted({0, NET} | {o for o in tile_origins(NET, TILE, OVERLAP)}
                    | {o + TILE for o in tile_origins(NET, TILE, OVERLAP)})

FP_CATS = ["FALSE_POSITIVE_PLAYER_BODY", "FALSE_POSITIVE_BACKGROUND",
           "FALSE_POSITIVE_BRIGHT_OBJECT", "FALSE_POSITIVE_NEAR_TRUE_BOX",
           "FALSE_POSITIVE_DUPLICATE", "FALSE_POSITIVE_TILE_BOUNDARY",
           "FALSE_POSITIVE_OTHER"]
FN_CATS = ["FALSE_NEGATIVE_SMALL", "FALSE_NEGATIVE_MOTION_BLUR",
           "FALSE_NEGATIVE_OCCLUDED", "FALSE_NEGATIVE_PARTIAL",
           "FALSE_NEGATIVE_LOW_LIGHT", "FALSE_NEGATIVE_TILE_BOUNDARY",
           "FALSE_NEGATIVE_OTHER"]


def _iou(a, b):
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    w, h = max(0.0, x2 - x1), max(0.0, y2 - y1)
    inter = w * h
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def _contained(inner, outer, frac=0.6):
    x1, y1 = max(inner[0], outer[0]), max(inner[1], outer[1])
    x2, y2 = min(inner[2], outer[2]), min(inner[3], outer[3])
    w, h = max(0.0, x2 - x1), max(0.0, y2 - y1)
    ai = max((inner[2] - inner[0]) * (inner[3] - inner[1]), 1e-9)
    return (w * h) / ai >= frac


def patch_stats(img, box, pad=2):
    h, w = img.shape[:2]
    x1 = max(0, int(box[0]) - pad); y1 = max(0, int(box[1]) - pad)
    x2 = min(w, int(box[2]) + pad); y2 = min(h, int(box[3]) + pad)
    if x2 - x1 < 3 or y2 - y1 < 3:
        return None
    p = img[y1:y2, x1:x2]
    g = cv2.cvtColor(p, cv2.COLOR_BGR2GRAY)
    frame_g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return {"blur_var": float(cv2.Laplacian(g, cv2.CV_64F).var()),
            "mean_luma": float(g.mean()),
            "frame_mean_luma": float(frame_g.mean()),
            "luma_percentile": float((frame_g < g.mean()).mean())}


def near_seam(box, tol=8):
    """Distance from any box edge to the nearest tile seam, in pixels."""
    d = min(min(abs(v - s) for s in TILE_SEAMS) for v in (box[0], box[2]))
    dy = min(min(abs(v - s) for s in TILE_SEAMS) for v in (box[1], box[3]))
    return min(d, dy) <= tol


def classify(kind, which, box, ctx):
    """kind: 'racket'|'shuttle'; which: 'fp'|'fn'. Returns a category string."""
    st = ctx.get("stats")
    if which == "fp":
        if ctx.get("best_iou", 0) >= 0.1:
            return "FALSE_POSITIVE_NEAR_TRUE_BOX"      # localisation, not hallucination
        if ctx.get("dup_iou", 0) >= 0.3:
            return "FALSE_POSITIVE_DUPLICATE"
        if any(_contained(box, pb) for pb in ctx.get("person_boxes", [])):
            return "FALSE_POSITIVE_PLAYER_BODY"
        if st and st["mean_luma"] >= 200 and st["mean_luma"] > st["frame_mean_luma"] + 60:
            return "FALSE_POSITIVE_BRIGHT_OBJECT"
        if kind == "shuttle" and near_seam(box):
            return "FALSE_POSITIVE_TILE_BOUNDARY"
        if st is not None:
            return "FALSE_POSITIVE_BACKGROUND"
        return "FALSE_POSITIVE_OTHER"
    # false negatives
    area = (box[2] - box[0]) * (box[3] - box[1])
    if ctx.get("touches_edge"):
        return "FALSE_NEGATIVE_PARTIAL"
    if area <= ctx.get("small_area_thr", 0):
        return "FALSE_NEGATIVE_SMALL"
    if st and st["blur_var"] < 25.0:
        return "FALSE_NEGATIVE_MOTION_BLUR"
    if ctx.get("max_gt_iou", 0) >= 0.2 or ctx.get("in_person", False):
        return "FALSE_NEGATIVE_OCCLUDED"
    if st and st["mean_luma"] < 60:
        return "FALSE_NEGATIVE_LOW_LIGHT"
    if kind == "shuttle" and near_seam(box):
        return "FALSE_NEGATIVE_TILE_BOUNDARY"
    return "FALSE_NEGATIVE_OTHER"


def person_index():
    """file_name -> [person boxes], from the upstream multi-class dataset."""
    idx = {}
    for sp in ("train", "valid", "test"):
        p = os.path.join(HERE, "dataset_clean", "badminton.v1i.coco", sp,
                         "_annotations.coco.json")
        if not os.path.exists(p):
            continue
        d = json.load(open(p, encoding="utf-8"))
        cats = {c["id"]: c["name"] for c in d["categories"]}
        by_id = {i["id"]: i["file_name"] for i in d["images"]}
        for a in d["annotations"]:
            if cats.get(a["category_id"]) != "person":
                continue
            x, y, w, h = a["bbox"]
            idx.setdefault(by_id[a["image_id"]], []).append([x, y, x + w, y + h])
    return idx


def run(kind, matching_file, image_root, sheets_dir, max_sheets=24):
    M = json.load(open(matching_file, encoding="utf-8"))
    per_image = M["per_image"]
    persons = person_index() if kind == "racket" else {}

    # small-object threshold from the measured GT distribution (25th percentile)
    all_fn_area = [ (b["box"][2]-b["box"][0])*(b["box"][3]-b["box"][1])
                    for r in per_image.values() for b in r["fn"] ]
    all_tp_area = [ (d["box"][2]-d["box"][0])*(d["box"][3]-d["box"][1])
                    for r in per_image.values() for d in r["tp"] ]
    pool = all_fn_area + all_tp_area
    small_thr = float(np.percentile(pool, 25)) if pool else 0.0

    counts = collections.Counter()
    rows = []
    for fname, rec in per_image.items():
        if not rec["fp"] and not rec["fn"]:
            continue
        path = os.path.join(image_root, fname)
        img = cv2.imread(path)
        if img is None:
            continue
        h, w = img.shape[:2]
        gt = [d["box"] for d in rec["fn"]] + [d["box"] for d in rec["tp"]]
        pboxes = persons.get(fname, [])
        for d in rec["fp"]:
            b = d["box"]
            dup = max([_iou(b, o["box"]) for o in rec["fp"] if o is not d] or [0])
            cat = classify(kind, "fp", b, {
                "stats": patch_stats(img, b), "best_iou": d.get("best_iou", 0),
                "dup_iou": dup, "person_boxes": pboxes})
            counts[cat] += 1
            rows.append({"file_name": fname, "type": "FP", "category": cat,
                         "box": [round(v, 1) for v in b], "score": d["score"],
                         "best_iou_with_gt": d.get("best_iou", 0)})
        for d in rec["fn"]:
            b = d["box"]
            others = [g for g in gt if g is not b]
            cat = classify(kind, "fn", b, {
                "stats": patch_stats(img, b),
                "touches_edge": (b[0] <= 1 or b[1] <= 1 or b[2] >= w - 1 or b[3] >= h - 1),
                "small_area_thr": small_thr,
                "max_gt_iou": max([_iou(b, o) for o in others] or [0]),
                "in_person": any(_contained(b, pb, 0.8) for pb in pboxes)})
            counts[cat] += 1
            rows.append({"file_name": fname, "type": "FN", "category": cat,
                         "box": [round(v, 1) for v in b], "score": None})

    total_fp = sum(v for k, v in counts.items() if k.startswith("FALSE_POSITIVE"))
    total_fn = sum(v for k, v in counts.items() if k.startswith("FALSE_NEGATIVE"))

    # ---- CONTROL for the tile-boundary categories.
    # "44% of false positives are near a tile seam" means nothing on its own: seams cover
    # a large share of a 640px frame, so a lot of everything is near one. The honest
    # question is whether errors are near seams MORE OFTEN THAN CORRECT DETECTIONS ARE.
    # Without this control the taxonomy would report a tiling failure that is partly just
    # geometry.
    control = None
    if kind == "shuttle":
        tp_boxes = [d["box"] for r in per_image.values() for d in r["tp"]]
        fp_boxes = [d["box"] for r in per_image.values() for d in r["fp"]]
        fn_boxes = [d["box"] for r in per_image.values() for d in r["fn"]]
        rng = np.random.RandomState(0)
        rand = sum(1 for _ in range(20000)
                   if near_seam([(x := rng.uniform(0, 633)), (y := rng.uniform(0, 633)),
                                 x + 7, y + 7])) / 20000.0
        rate = lambda S: (sum(1 for b in S if near_seam(b)) / len(S)) if S else None
        r_tp, r_fp, r_fn = rate(tp_boxes), rate(fp_boxes), rate(fn_boxes)
        excess_fp = (None if (r_tp is None or r_fp is None)
                     else int(round((r_fp - r_tp) * len(fp_boxes))))
        control = {
            "question": "are errors nearer tile seams than correct detections are?",
            "seam_tolerance_px": 8, "tile_seams": TILE_SEAMS,
            "near_seam_rate_true_positives": None if r_tp is None else round(r_tp, 4),
            "near_seam_rate_false_positives": None if r_fp is None else round(r_fp, 4),
            "near_seam_rate_false_negatives": None if r_fn is None else round(r_fn, 4),
            "near_seam_rate_random_7px_box": round(rand, 4),
            "false_positives_in_excess_of_tp_baseline": excess_fp,
            "excess_share_of_all_false_positives": (
                None if excess_fp is None or not total_fp
                else round(excess_fp / total_fp, 4)),
            "verdict_false_positives": (
                "ELEVATED - tile seams generate false positives beyond the base rate"
                if r_tp is not None and r_fp is not None and r_fp > r_tp + 0.05
                else "NOT elevated above the true-positive base rate"),
            "verdict_false_negatives": (
                "ELEVATED" if r_tp is not None and r_fn is not None
                and r_fn > r_tp + 0.05
                else "NOT elevated above the true-positive base rate - the "
                     "FALSE_NEGATIVE_TILE_BOUNDARY count below is an artefact of rule "
                     "ordering, NOT evidence of a seam effect"),
        }
    doc = {
        "kind": kind, "source_matching": os.path.basename(matching_file),
        "threshold": M["threshold"],
        "small_object_area_threshold_px": round(small_thr, 1),
        "small_object_rule": "GT area <= 25th percentile of all GT areas in this split",
        "blur_rule": "variance of Laplacian inside the box < 25",
        "low_light_rule": "mean luma inside the box < 60",
        "bright_object_rule": "mean luma >= 200 and >= frame mean + 60",
        "false_positive_counts": {c: int(counts.get(c, 0)) for c in FP_CATS},
        "false_negative_counts": {c: int(counts.get(c, 0)) for c in FN_CATS},
        "total_false_positives": total_fp, "total_false_negatives": total_fn,
        "false_positive_share": {c: (round(counts.get(c, 0) / total_fp, 4)
                                     if total_fp else 0.0) for c in FP_CATS},
        "false_negative_share": {c: (round(counts.get(c, 0) / total_fn, 4)
                                     if total_fn else 0.0) for c in FN_CATS},
        "tile_boundary_control": control,
        "errors": rows,
    }
    sub = os.path.join(OUT, "racket" if kind == "racket" else "shuttle")
    os.makedirs(sub, exist_ok=True)
    with open(os.path.join(sub, "error_taxonomy.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)

    print(f"\n=== {kind} error taxonomy  (FP {total_fp}, FN {total_fn})")
    for c in FP_CATS:
        if counts.get(c):
            print(f"  {c:<34} {counts[c]:>5}  {counts[c]/max(total_fp,1):6.1%}")
    for c in FN_CATS:
        if counts.get(c):
            print(f"  {c:<34} {counts[c]:>5}  {counts[c]/max(total_fn,1):6.1%}")
    zero = [c for c in FP_CATS + FN_CATS if not counts.get(c)]
    print(f"  categories with zero occurrences: {', '.join(zero) if zero else 'none'}")
    if control:
        print("  --- tile-boundary CONTROL")
        print(f"      near-seam rate  TP {control['near_seam_rate_true_positives']:.3f}"
              f"  FP {control['near_seam_rate_false_positives']:.3f}"
              f"  FN {control['near_seam_rate_false_negatives']:.3f}"
              f"  random {control['near_seam_rate_random_7px_box']:.3f}")
        print(f"      FP: {control['verdict_false_positives']}")
        print(f"      excess FPs attributable to seams: "
              f"{control['false_positives_in_excess_of_tp_baseline']} "
              f"({control['excess_share_of_all_false_positives']:.1%} of all FPs)")
        print(f"      FN: {control['verdict_false_negatives']}")

    contact_sheets(kind, rows, image_root, sheets_dir, max_sheets)
    return doc


def contact_sheets(kind, rows, image_root, sheets_dir, max_sheets):
    """Deterministic sampling: sort by (category, file, box), fixed stride per category."""
    os.makedirs(sheets_dir, exist_ok=True)
    by_cat = collections.defaultdict(list)
    for r in rows:
        by_cat[r["category"]].append(r)
    made = 0
    for cat, items in sorted(by_cat.items()):
        items.sort(key=lambda r: (r["file_name"], r["box"]))
        stride = max(1, len(items) // 9)
        pick = items[::stride][:9]
        tiles = []
        for r in pick:
            img = cv2.imread(os.path.join(image_root, r["file_name"]))
            if img is None:
                continue
            b = r["box"]
            cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
            half = max(60, (b[2] - b[0]), (b[3] - b[1])) * 1.6
            x1 = int(max(0, cx - half)); y1 = int(max(0, cy - half))
            x2 = int(min(img.shape[1], cx + half)); y2 = int(min(img.shape[0], cy + half))
            crop = img[y1:y2, x1:x2].copy()
            if crop.size == 0:
                continue
            col = (60, 60, 255) if r["type"] == "FP" else (0, 200, 255)
            cv2.rectangle(crop, (int(b[0] - x1), int(b[1] - y1)),
                          (int(b[2] - x1), int(b[3] - y1)), col, 2)
            crop = cv2.resize(crop, (240, 240))
            lab = f"{r['type']}" + (f" {r['score']:.2f}" if r["score"] else "")
            cv2.rectangle(crop, (0, 0), (240, 18), (0, 0, 0), -1)
            cv2.putText(crop, lab, (4, 13), cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                        (255, 255, 255), 1, cv2.LINE_AA)
            tiles.append(crop)
        if not tiles:
            continue
        cols = 3
        rows_n = (len(tiles) + cols - 1) // cols
        sheet = np.zeros((240 * rows_n + 26, 240 * cols, 3), np.uint8)
        cv2.putText(sheet, f"{kind}  {cat}  (n={len(items)}, showing {len(tiles)})",
                    (6, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (220, 230, 255), 1,
                    cv2.LINE_AA)
        for i, t in enumerate(tiles):
            y = 26 + 240 * (i // cols); x = 240 * (i % cols)
            sheet[y:y + 240, x:x + 240] = t
        cv2.imwrite(os.path.join(sheets_dir, f"{cat}.jpg"), sheet,
                    [cv2.IMWRITE_JPEG_QUALITY, 88])
        made += 1
        if made >= max_sheets:
            break
    print(f"  contact sheets -> {sheets_dir}  ({made} categories)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kind", required=True, choices=["racket", "shuttle_tile",
                                                      "shuttle_frame"])
    a = ap.parse_args()
    cfg = {
        "racket": ("racket", os.path.join(OUT, "racket", "_matching_racket.json"),
                   os.path.join(HERE, "rfdetr_data", "racket_clean", "test"),
                   os.path.join(OUT, "racket", "error_examples")),
        "shuttle_tile": ("shuttle",
                         os.path.join(OUT, "shuttle", "_matching_shuttle_tile.json"),
                         os.path.join(HERE, "rfdetr_data", "shuttle_tiled", "test"),
                         os.path.join(OUT, "shuttle", "error_examples_tile")),
        "shuttle_frame": ("shuttle",
                          os.path.join(OUT, "shuttle", "_matching_shuttle_frame.json"),
                          os.path.join(HERE, "rfdetr_data", "shuttle_merged", "test"),
                          os.path.join(OUT, "shuttle", "error_examples")),
    }[a.kind]
    run(*cfg)


if __name__ == "__main__":
    main()
