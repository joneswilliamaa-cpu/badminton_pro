"""
Build one clean shuttle corpus from both sources.

Inputs
    dataset/Shuttle.v2i.coco              10,750 files / 4,478 source frames / 386 clips
    dataset_clean/badminton.v1i.coco      shuttle labels only / 58 clips

Fixes applied
    1. DE-AUGMENT   Shuttle.v2i ships 3 baked-in variants per training frame. Keeping
                    them would scatter copies of one frame across splits, and would put
                    augmented images in valid/test where they do not belong. One copy
                    per source frame is kept, preferring an original (unaugmented) one.
    2. MERGE        Both sources use the same annotation convention (5x10px, aspect 0.50,
                    ~44% tall boxes), so they combine without remapping. The single
                    overlapping clip (00045_mp4) is pinned to one split.
    3. RE-SPLIT     70/15/15 grouped by source clip, so no rally spans two splits.
    4. SCHEMA       Placeholder category dropped; one class, id 0.
    5. NEGATIVES    Unlabelled frames are capped rather than kept wholesale — their
                    status is unverified (see WARNING in the output).

Augment at training time instead of baking it in.

Usage:
    python build_shuttle.py [--neg-ratio 0.15]
"""
import collections
import json
import os
import re
import shutil
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SRC_SHUTTLE = os.path.join(HERE, "dataset", "Shuttle.v2i.coco")
SRC_BADMINTON = os.path.join(HERE, "dataset_clean", "badminton.v1i.coco")
OUT = os.path.join(HERE, "rfdetr_data", "shuttle_merged")
SPLITS = ["train", "valid", "test"]
RATIOS = (0.70, 0.15, 0.15)
SEED = 20260807
DEFAULT_NEG_RATIO = 0.15   # unlabelled frames kept, as a fraction of positives


def base_name(fn):
    m = re.match(r"^(.*)_jpg\.rf\.[0-9a-f]+\.(jpg|jpeg|png)$", fn, re.I)
    return m.group(1) if m else os.path.splitext(fn)[0]


def clip_name(fn):
    return re.sub(r"[-_]\d+$", "", base_name(fn))


def collect(root, only_class="shuttle"):
    """-> {source_frame: {clip, split, file_name, root, boxes:[...]}} , one entry per frame."""
    picked = {}
    for sp in SPLITS:
        p = os.path.join(root, sp, "_annotations.coco.json")
        if not os.path.exists(p):
            continue
        with open(p, encoding="utf-8") as f:
            j = json.load(f)
        cm = {c["id"]: c["name"] for c in j["categories"]}
        want = {cid for cid, n in cm.items() if n == only_class}
        by_img = collections.defaultdict(list)
        for a in j["annotations"]:
            if a["category_id"] in want:
                by_img[a["image_id"]].append([float(v) for v in a["bbox"]])
        for im in j["images"]:
            b = base_name(im["file_name"])
            cand = {
                "clip": clip_name(im["file_name"]),
                "split": sp,
                "file_name": im["file_name"],
                "root": os.path.join(root, sp),
                "width": im["width"],
                "height": im["height"],
                "boxes": by_img.get(im["id"], []),
            }
            prev = picked.get(b)
            # prefer an unaugmented copy: valid/test are 1.00x in Shuttle.v2i
            if prev is None or (prev["split"] == "train" and sp != "train"):
                picked[b] = cand
    return picked


def split_by_group(groups, weights):
    weight = collections.Counter()
    for g, w in zip(groups, weights):
        weight[g] += max(w, 1)
    total = sum(weight.values())
    targets = {sp: r * total for sp, r in zip(SPLITS, RATIOS)}
    current = {sp: 0.0 for sp in SPLITS}
    rng = np.random.default_rng(SEED)
    ordered = sorted(weight, key=lambda g: (-weight[g], rng.random()))
    assign = {}
    for g in ordered:
        sp = min(SPLITS, key=lambda s: (current[s] - targets[s]) / max(targets[s], 1))
        assign[g] = sp
        current[sp] += weight[g]
    return assign


def link_or_copy(src, dst):
    if os.path.exists(dst):
        return
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def main():
    neg_ratio = DEFAULT_NEG_RATIO
    if "--neg-ratio" in sys.argv:
        neg_ratio = float(sys.argv[sys.argv.index("--neg-ratio") + 1])

    print("collecting sources ...")
    a = collect(SRC_SHUTTLE)
    b = collect(SRC_BADMINTON)
    print(f"  Shuttle.v2i    {len(a):>6} source frames (de-augmented from 10,750 files)")
    print(f"  badminton.v1i  {len(b):>6} source frames")

    merged = dict(b)
    dup = 0
    for k, v in a.items():
        if k in merged:
            dup += 1
            continue
        merged[k] = v
    print(f"  overlapping frames skipped: {dup}")

    pos = {k: v for k, v in merged.items() if v["boxes"]}
    neg = {k: v for k, v in merged.items() if not v["boxes"]}
    rng = np.random.default_rng(SEED)
    neg_keys = list(neg)
    rng.shuffle(neg_keys)
    keep_neg = set(neg_keys[: int(len(pos) * neg_ratio)])
    kept = {**pos, **{k: neg[k] for k in keep_neg}}
    print(f"  positives {len(pos)}  |  negatives {len(neg)} -> keeping {len(keep_neg)} "
          f"({neg_ratio:.0%} of positives)")

    keys = sorted(kept)
    groups = [kept[k]["clip"] for k in keys]
    weights = [max(len(kept[k]["boxes"]), 1) for k in keys]
    print(f"  clips: {len(set(groups))}")
    assign = split_by_group(groups, weights)

    buckets = collections.defaultdict(list)
    for k, g in zip(keys, groups):
        buckets[assign[g]].append(k)

    os.makedirs(OUT, exist_ok=True)
    for sp in SPLITS:
        out_dir = os.path.join(OUT, sp)
        os.makedirs(out_dir, exist_ok=True)
        images, annotations = [], []
        ni = na = 0
        for k in sorted(buckets[sp]):
            r = kept[k]
            link_or_copy(os.path.join(r["root"], r["file_name"]),
                         os.path.join(out_dir, r["file_name"]))
            images.append({"id": ni, "license": 1, "file_name": r["file_name"],
                           "height": r["height"], "width": r["width"], "date_captured": ""})
            for x, y, w, h in r["boxes"]:
                annotations.append({"id": na, "image_id": ni, "category_id": 0,
                                    "bbox": [round(v, 3) for v in (x, y, w, h)],
                                    "area": round(w * h, 3), "iscrowd": 0, "segmentation": []})
                na += 1
            ni += 1
        doc = {"info": {"description": "badminton shuttle — merged, de-augmented, clip-split",
                        "version": "1"},
               "licenses": [{"id": 1, "url": "https://creativecommons.org/licenses/by/4.0/",
                             "name": "CC BY 4.0"}],
               "categories": [{"id": 0, "name": "shuttle", "supercategory": "badminton"}],
               "images": images, "annotations": annotations}
        with open(os.path.join(out_dir, "_annotations.coco.json"), "w", encoding="utf-8") as f:
            json.dump(doc, f)
        empt = sum(1 for i in images if not any(x["image_id"] == i["id"] for x in annotations[:0]))
        print(f"    [{sp:<5}] {len(images):>5} images  {len(annotations):>6} shuttle boxes")

    with open(os.path.join(OUT, "groups.json"), "w", encoding="utf-8") as f:
        json.dump({"clip_of_frame": {kept[k]["file_name"]: kept[k]["clip"] for k in keys},
                   "split_of_clip": assign}, f, indent=1)

    with open(os.path.join(OUT, "NOTES.txt"), "w", encoding="utf-8") as f:
        f.write(
            "Shuttle corpus — merged from Shuttle.v2i.coco and badminton.v1i.coco.\n\n"
            "FIXED\n"
            "  de-augmented   one copy per source frame (Shuttle.v2i shipped 3x baked-in)\n"
            "  clip-split     70/15/15 grouped by source clip; no rally spans two splits\n"
            "  schema         placeholder category dropped; single class id 0\n\n"
            "NOT FIXED — these are not dataset problems\n"
            "  SIZE. Median shuttle is 7.2px. On RF-DETR (single-scale, stride 16) that is\n"
            "  0.95 feature cells at resolution 1344. Below the ~2 cells needed to localise.\n"
            "  Train this corpus TILED (256px crops at resolution 1344 = 5.25x magnification\n"
            "  -> ~2.3 cells) or with a heatmap model that has no stride bottleneck.\n"
            "  Feeding it to plain RF-DETR will not work regardless of data quality.\n\n"
            "UNVERIFIED\n"
            "  Negative frames are capped, not trusted. Sampled unlabelled images are\n"
            "  mid-rally, so some are missed labels rather than true negatives. Spot-check\n"
            "  ~50 before raising --neg-ratio.\n"
        )
    print(f"\n  -> {OUT}")


if __name__ == "__main__":
    main()
