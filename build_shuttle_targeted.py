"""
STEP 4/6 - build the TARGETED training set from the measured failure distribution.

    python build_shuttle_targeted.py --stage mine     # hard negatives, TRAIN ONLY
    python build_shuttle_targeted.py --stage build    # write rfdetr_data/shuttle_targeted

WHAT "TARGETED DATA" MEANS HERE, AND WHAT IT DOES NOT
    No new footage was collected. Everything below is a re-derivation of the EXISTING
    corpus driven by the STEP 3 exposure gaps, plus hard negatives mined from the frozen
    baseline's own mistakes on TRAIN frames only.

    That is a real, testable intervention - the training distribution changes in exactly
    the places the model measurably fails - but it is NOT the same thing as the new
    venues, cameras and lighting the collection spec asks for. Those cannot be
    manufactured from this repo, and pretending otherwise would be the fabrication the
    brief forbids. See collection_spec.md for what still has to be filmed.

THE FIVE CHANGES, EACH TIED TO A MEASUREMENT
    1. HIGH-CLUTTER OVERSAMPLING     exposure ratio 0.644 -> ~1.0
       Training carries 11.6% of its boxes on high-clutter backgrounds; 18.0% of failures
       are there, and recall drops 0.750 -> 0.508 from low to high clutter.
    2. SMALL-SHUTTLE OVERSAMPLING    4-5px exposure ratio 0.576 -> ~1.0
       The 4-5 px band is 9.7% of training boxes and 16.8% of failures.
    3. LABEL-NOISE REMOVAL           52 empty tiles the baseline fires on at >= 0.55
       Measured, and measured to be SMALL - 1.0% of empty tiles. Removed because it is
       free, not because it is expected to matter.
    4. HARD NEGATIVES                the baseline's own false positives on TRAIN frames
       Raising recall costs precision; these are the exact tiles that cost it.
    5. LEAKED TRAIN TWINS REMOVED    44 train frames that are pixel duplicates of a
       valid/test frame. Keeping them would hand the candidate the same leak the baseline
       had and make the comparison meaningless.

EVERYTHING ELSE IS HELD FIXED: tile 256, overlap 64, MIN_VISIBLE 0.6, the same source
frames, the same clip-grouped split. Architecture and optimiser are unchanged in
train_shuttle_targeted.py.
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import os
import random
import shutil
import sys

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from build_shuttle_tiles import MIN_VISIBLE, OVERLAP, TILE, clip_box, tile_origins
from pipeline import as_list, unpack                                  # noqa: E402
from shuttle_improvement import (CLUTTER_HIGH, MERGED, OUT, TILED,     # noqa: E402
                                 clutter_band, load_baseline, verify_baseline)
from small_shuttle_audit import box_size, patch_metrics, write_csv     # noqa: E402
from validation_dataset_audit import clip_and_frame                    # noqa: E402

TARGET = os.path.join(HERE, "rfdetr_data", "shuttle_targeted")
SEED = 20260823
HARD_NEG_THRESHOLD = 0.45      # below production 0.55: catch near-misses too
CLUTTER_REPEAT = 2             # duplication factor for high-clutter positive tiles
SMALL_REPEAT = 2               # duplication factor for 4-5 px positive tiles
SMALL_LO, SMALL_HI = 4.0, 5.0


# ------------------------------------------------------- hard negatives, TRAIN ONLY
def mine_hard_negatives(threshold=HARD_NEG_THRESHOLD):
    """
    Tiles of TRAIN frames where the frozen baseline fires and no ground-truth box is
    anywhere near. Mined from train and nowhere else - a hard negative taken from valid
    or test would be training on the evaluation set.
    """
    verify_baseline()
    import torch
    root = os.path.join(MERGED, "train")
    with open(os.path.join(root, "_annotations.coco.json"), encoding="utf-8") as f:
        coco = json.load(f)
    gt = collections.defaultdict(list)
    for a in coco["annotations"]:
        x, y, w, h = a["bbox"]
        gt[a["image_id"]].append([x, y, x + w, y + h])
    labelled = set(gt)
    origins = [(ox, oy) for oy in tile_origins(640, TILE, OVERLAP)
               for ox in tile_origins(640, TILE, OVERLAP)]

    model = load_baseline(batch=len(origins))
    rows = []
    with torch.inference_mode():
        for k, im in enumerate(coco["images"]):
            # only annotated frames: on an UNLABELLED frame a detection may be a missed
            # label, and training on it as a negative is the very defect being removed
            if im["id"] not in labelled:
                continue
            img = cv2.imread(os.path.join(root, im["file_name"]))
            if img is None:
                continue
            rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            dets = as_list(model.predict([rgb[oy:oy + TILE, ox:ox + TILE]
                                          for ox, oy in origins], threshold=threshold))
            boxes = gt[im["id"]]
            for t, (ox, oy) in enumerate(origins):
                if t >= len(dets):
                    break
                b, s = unpack(dets[t])
                for (x1, y1, x2, y2), sc in zip(b, s):
                    fb = [x1 + ox, y1 + oy, x2 + ox, y2 + oy]
                    cx, cy = (fb[0] + fb[2]) / 2, (fb[1] + fb[3]) / 2
                    # "no shuttle anywhere near" - 24 px in 640-space is ~3 shuttle
                    # widths, well beyond any localisation error measured (median 0.85 px)
                    if any(abs(cx - (g[0] + g[2]) / 2) < 24 and
                           abs(cy - (g[1] + g[3]) / 2) < 24 for g in boxes):
                        continue
                    pm = patch_metrics(gray, fb)
                    rows.append({
                        "file_name": im["file_name"], "tile": t,
                        "origin_x": ox, "origin_y": oy,
                        "bbox_640": [round(v, 2) for v in fb],
                        "score": round(float(sc), 4),
                        "size_px": box_size(fb)["diameter"],
                        "clutter": None if pm is None else pm["background_ring_std"],
                        "clip": clip_and_frame(im["file_name"])[0]})
            if (k + 1) % 1000 == 0:
                print(f"   {k+1}/{len(coco['images'])}  {len(rows)} hard negatives",
                      flush=True)
    del model
    import gc
    gc.collect(); torch.cuda.empty_cache()

    # one tile can carry several detections; the tile is the unit
    per_tile = {}
    for r in rows:
        key = (r["file_name"], r["tile"])
        if key not in per_tile or r["score"] > per_tile[key]["score"]:
            per_tile[key] = r
    out = sorted(per_tile.values(), key=lambda r: -r["score"])
    os.makedirs(OUT, exist_ok=True)
    write_csv(os.path.join(OUT, "hard_negative_candidates.csv"), out)
    with open(os.path.join(OUT, "hard_negatives_summary.json"), "w",
              encoding="utf-8") as f:
        json.dump({
            "source": "TRAIN split only, annotated frames only",
            "threshold": threshold,
            "checkpoint_sha256": verify_baseline(),
            "detections": len(rows), "distinct_tiles": len(out),
            "distinct_frames": len({r["file_name"] for r in out}),
            "distinct_clips": len({r["clip"] for r in out}),
            "score_percentiles": {str(q): round(float(np.percentile(
                [r["score"] for r in out], q)), 4) for q in (50, 75, 90, 99)},
            "at_or_above_production_threshold": sum(1 for r in out if r["score"] >= 0.55),
            "clutter_bands": dict(collections.Counter(
                clutter_band(r["clutter"]) for r in out)),
        }, f, indent=1)
    print(f"\nhard negatives: {len(out)} distinct tiles from "
          f"{len({r['file_name'] for r in out})} frames, "
          f"{sum(1 for r in out if r['score'] >= 0.55)} at or above 0.55")
    return out


# ------------------------------------------------------------------- tile profiling
def profile_positive_tiles(split):
    """Size and clutter of every positive tile, so oversampling can be targeted."""
    root = os.path.join(MERGED, split)
    with open(os.path.join(root, "_annotations.coco.json"), encoding="utf-8") as f:
        coco = json.load(f)
    by = collections.defaultdict(list)
    for a in coco["annotations"]:
        by[a["image_id"]].append(a["bbox"])
    origins = tile_origins(640, TILE, OVERLAP)
    pos, neg = [], []
    for im in coco["images"]:
        boxes = by.get(im["id"], [])
        gray = None
        for oy in origins:
            for ox in origins:
                kept = [b for b in (clip_box(bb, ox, oy, TILE) for bb in boxes) if b]
                if not kept:
                    neg.append((im["file_name"], ox, oy, []))
                    continue
                if gray is None:
                    gray = cv2.imread(os.path.join(root, im["file_name"]),
                                      cv2.IMREAD_GRAYSCALE)
                diam, clut = [], []
                for b in kept:
                    diam.append(box_size([b[0], b[1], b[0] + b[2], b[1] + b[3]])["diameter"])
                    if gray is not None:
                        pm = patch_metrics(gray, [ox + b[0], oy + b[1],
                                                  ox + b[0] + b[2], oy + b[1] + b[3]])
                        if pm:
                            clut.append(pm["background_ring_std"])
                pos.append((im["file_name"], ox, oy, kept,
                            float(np.median(diam)),
                            float(np.median(clut)) if clut else None))
    return pos, neg


def build(dry=False):
    verify_baseline()
    rng = random.Random(SEED)
    os.makedirs(TARGET, exist_ok=True)

    # --- inputs measured elsewhere
    with open(os.path.join(OUT, "contaminated_empty_tiles_train.json"),
              encoding="utf-8") as f:
        contaminated = {t[0] for t in json.load(f)}
    leaked_train = set()
    p = os.path.join(OUT, "cross_split_duplicates.csv")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            leaked_train = {r["nearest_train_file"] for r in csv.DictReader(f)}
    hard = []
    p = os.path.join(OUT, "hard_negative_candidates.csv")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            hard = [{**r, "score": float(r["score"]),
                     "origin_x": int(r["origin_x"]), "origin_y": int(r["origin_y"])}
                    for r in csv.DictReader(f)]

    stats = {"seed": SEED, "splits": {}, "changes": {}}
    for split in ("train", "valid", "test"):
        pos, neg = profile_positive_tiles(split)
        if split == "train":
            n_leak = sum(1 for r in pos if r[0] in leaked_train)
            pos = [r for r in pos if r[0] not in leaked_train]
            neg = [r for r in neg if r[0] not in leaked_train]
            chosen = list(pos)
            # 1. high-clutter oversampling
            hi = [r for r in pos if r[5] is not None and r[5] >= CLUTTER_HIGH]
            chosen += hi * (CLUTTER_REPEAT - 1)
            # 2. small-shuttle oversampling
            sm = [r for r in pos if SMALL_LO <= r[4] < SMALL_HI]
            chosen += sm * (SMALL_REPEAT - 1)
            # 3/4. negatives: drop the contaminated ones, prefer the hard ones
            hard_keys = {(h["file_name"], h["origin_x"], h["origin_y"]): h["score"]
                         for h in hard if h["file_name"] not in leaked_train}
            clean_neg = [r for r in neg
                         if f"{os.path.splitext(r[0])[0]}__x{r[1]}_y{r[2]}.jpg"
                         not in contaminated]
            n_contaminated = len(neg) - len(clean_neg)
            hard_neg = [r for r in clean_neg if (r[0], r[1], r[2]) in hard_keys]
            plain_neg = [r for r in clean_neg if (r[0], r[1], r[2]) not in hard_keys]
            rng.shuffle(plain_neg)
            # keep the SAME negative-to-positive ratio the baseline used, so the
            # positive/negative prior is not a second uncontrolled variable
            n_neg = int(len(chosen) * 0.35)
            neg_sel = hard_neg[:n_neg] + plain_neg[:max(0, n_neg - len(hard_neg))]
            stats["changes"] = {
                "train_frames_removed_as_leaked_twins": len(leaked_train),
                "positive_tiles_removed_with_them": n_leak,
                "base_positive_tiles": len(pos),
                "high_clutter_tiles_duplicated": len(hi),
                "small_4_to_5px_tiles_duplicated": len(sm),
                "positive_tiles_after_oversampling": len(chosen),
                "contaminated_empty_tiles_excluded": n_contaminated,
                "hard_negative_tiles_available": len(hard_neg),
                "hard_negative_tiles_used": min(len(hard_neg), n_neg),
                "plain_negative_tiles_used": max(0, n_neg - len(hard_neg)),
                "negative_to_positive_ratio": 0.35}
            selection = chosen + neg_sel
        else:
            # valid and test are rebuilt UNCHANGED - identical recipe to the baseline, so
            # the two models are scored on exactly the same tiles
            rng2 = random.Random(20260807)
            rng2.shuffle(neg)
            selection = pos + neg[:int(len(pos) * 0.35)]
        rng.shuffle(selection)
        stats["splits"][split] = {"tiles": len(selection),
                                  "positive_tiles": sum(1 for r in selection if r[3]),
                                  "empty_tiles": sum(1 for r in selection if not r[3])}
        if not dry:
            write_tiles(split, selection)
        print(f"  [{split:<5}] {len(selection)} tiles "
              f"({stats['splits'][split]['positive_tiles']} positive)", flush=True)

    with open(os.path.join(OUT, "targeted_dataset_manifest.json"), "w",
              encoding="utf-8") as f:
        json.dump(stats, f, indent=1)
    return stats


def write_tiles(split, selection):
    out_dir = os.path.join(TARGET, split)
    if os.path.isdir(out_dir):
        shutil.rmtree(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    src_dir = os.path.join(MERGED, split)
    images, annotations = [], []
    cache, seen = {}, collections.Counter()
    for rec in selection:
        fname, ox, oy, boxes = rec[0], rec[1], rec[2], rec[3]
        if fname not in cache:
            if len(cache) > 24:
                cache.clear()
            cache[fname] = cv2.imread(os.path.join(src_dir, fname))
        img = cache[fname]
        if img is None:
            continue
        stem = os.path.splitext(fname)[0]
        key = f"{stem}__x{ox}_y{oy}"
        seen[key] += 1
        # a duplicated tile needs a distinct filename, but must be byte-identical content
        name = f"{key}.jpg" if seen[key] == 1 else f"{key}__r{seen[key]}.jpg"
        cv2.imwrite(os.path.join(out_dir, name),
                    img[oy:oy + TILE, ox:ox + TILE],
                    [int(cv2.IMWRITE_JPEG_QUALITY), 95])
        iid = len(images)
        images.append({"id": iid, "license": 1, "file_name": name,
                       "height": TILE, "width": TILE, "date_captured": ""})
        for b in boxes:
            annotations.append({"id": len(annotations), "image_id": iid,
                                "category_id": 0,
                                "bbox": [round(v, 3) for v in b],
                                "area": round(b[2] * b[3], 3),
                                "iscrowd": 0, "segmentation": []})
    with open(os.path.join(out_dir, "_annotations.coco.json"), "w",
              encoding="utf-8") as f:
        json.dump({"info": {"description": "shuttle tiles, TARGETED rebalance",
                            "version": "2"},
                   "licenses": [{"id": 1, "url": "", "name": "CC BY 4.0"}],
                   "categories": [{"id": 0, "name": "shuttle",
                                   "supercategory": "badminton"}],
                   "images": images, "annotations": annotations}, f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", required=True, choices=["mine", "build", "dry"])
    a = ap.parse_args()
    if a.stage == "mine":
        mine_hard_negatives()
    else:
        s = build(dry=(a.stage == "dry"))
        print(json.dumps(s, indent=1))


if __name__ == "__main__":
    main()
