"""
Build a trainable racket dataset by filtering at FRAME level.

The problem
    Racket labels are ~half complete. Filtering by clip failed — no clip exceeds 80%
    completeness (p50 = 0.49), so there is no clean clip subset.

The fix
    Completeness is decidable per FRAME, not per clip. A frame where
    #racket >= #person had every visible racket boxed; a frame with fewer rackets
    than players is missing at least one. Keeping only the former removes the false
    negatives entirely:

        fully-labelled frames  4,240 of 9,900 (42.8%)
        racket instances       8,481 of 12,298 (69%)
        clips represented         57 of 58

    RF-DETR matches predictions to ground truth with a Hungarian assignment and
    pushes everything unmatched to an explicit no-object class, so a single
    unlabelled-but-visible racket is a hard negative on every epoch. Dropping those
    frames costs 31% of the boxes and buys a clean training signal.

KNOWN BIAS
    Frames survive this filter partly because their rackets were easy to see. The
    resulting test mAP is therefore optimistic relative to production frames where
    rackets are occluded, motion-blurred, or behind the body. Treat the number as
    "racket detection when the racket is visible", not as end-to-end recall.

Usage:
    python build_racket.py
"""
import collections
import json
import os
import re
import shutil

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "dataset_clean", "badminton.v1i.coco")
OUT = os.path.join(HERE, "rfdetr_data", "racket_clean")
SPLITS = ["train", "valid", "test"]
RATIOS = (0.70, 0.15, 0.15)
SEED = 20260807


def clip_of(fn):
    return re.sub(r"[-_]\d+$", "", fn.split("_jpg.rf.")[0])


def load(sp):
    with open(os.path.join(SRC, sp, "_annotations.coco.json"), encoding="utf-8") as f:
        return json.load(f)


def link_or_copy(src, dst):
    if os.path.exists(dst):
        return
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def split_groups(groups, weights):
    weight = collections.Counter()
    for g, w in zip(groups, weights):
        weight[g] += max(w, 1)
    total = sum(weight.values())
    targets = {sp: r * total for sp, r in zip(SPLITS, RATIOS)}
    current = {sp: 0.0 for sp in SPLITS}
    rng = np.random.default_rng(SEED)
    assign = {}
    for g in sorted(weight, key=lambda g: (-weight[g], rng.random())):
        sp = min(SPLITS, key=lambda s: (current[s] - targets[s]) / max(targets[s], 1))
        assign[g] = sp
        current[sp] += weight[g]
    return assign


def main():
    kept = []
    for sp in SPLITS:
        j = load(sp)
        cm = {c["id"]: c["name"] for c in j["categories"]}
        by = collections.defaultdict(list)
        for a in j["annotations"]:
            by[a["image_id"]].append(a)
        for im in j["images"]:
            anns = by.get(im["id"], [])
            n_p = sum(1 for a in anns if cm[a["category_id"]] == "person")
            rk = [a for a in anns if cm[a["category_id"]] == "racket"]
            if n_p > 0 and len(rk) >= n_p:
                kept.append({
                    "src_split": sp, "file_name": im["file_name"],
                    "width": im["width"], "height": im["height"],
                    "clip": clip_of(im["file_name"]),
                    "boxes": [a["bbox"] for a in rk],
                })
    print(f"frames passing the completeness filter: {len(kept)}")
    print(f"racket instances kept                 : {sum(len(k['boxes']) for k in kept)}")

    groups = [k["clip"] for k in kept]
    assign = split_groups(groups, [len(k["boxes"]) for k in kept])
    print(f"clips: {len(set(groups))}")

    buckets = collections.defaultdict(list)
    for k in kept:
        buckets[assign[k["clip"]]].append(k)

    os.makedirs(OUT, exist_ok=True)
    for sp in SPLITS:
        d = os.path.join(OUT, sp)
        os.makedirs(d, exist_ok=True)
        images, annotations = [], []
        ni = na = 0
        for k in sorted(buckets[sp], key=lambda z: z["file_name"]):
            link_or_copy(os.path.join(SRC, k["src_split"], k["file_name"]),
                         os.path.join(d, k["file_name"]))
            images.append({"id": ni, "license": 1, "file_name": k["file_name"],
                           "height": k["height"], "width": k["width"], "date_captured": ""})
            for x, y, w, h in k["boxes"]:
                annotations.append({"id": na, "image_id": ni, "category_id": 0,
                                    "bbox": [round(float(v), 3) for v in (x, y, w, h)],
                                    "area": round(float(w) * float(h), 3),
                                    "iscrowd": 0, "segmentation": []})
                na += 1
            ni += 1
        doc = {"info": {"description": "racket — frame-level completeness filtered, clip-split",
                        "version": "1"},
               "licenses": [{"id": 1, "url": "https://creativecommons.org/licenses/by/4.0/",
                             "name": "CC BY 4.0"}],
               "categories": [{"id": 0, "name": "racket", "supercategory": "badminton"}],
               "images": images, "annotations": annotations}
        with open(os.path.join(d, "_annotations.coco.json"), "w", encoding="utf-8") as f:
            json.dump(doc, f)
        print(f"  [{sp:<5}] {len(images):>5} frames  {len(annotations):>6} rackets")

    with open(os.path.join(OUT, "groups.json"), "w", encoding="utf-8") as f:
        json.dump({"clip_of_frame": {k["file_name"]: k["clip"] for k in kept},
                   "split_of_clip": assign}, f, indent=1)

    px = np.array([np.sqrt(w * h) for k in kept for _, _, w, h in k["boxes"]])
    print(f"\nracket size p25={np.percentile(px,25):.1f} p50={np.median(px):.1f} "
          f"p95={np.percentile(px,95):.1f} px")
    for r in (1024, 1152, 1216):
        print(f"  at resolution {r}: {np.median(px)*(r/640)/16:.2f} feature cells")
    print(f"\n-> {OUT}")


if __name__ == "__main__":
    main()
