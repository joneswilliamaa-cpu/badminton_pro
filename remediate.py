"""
Make the badminton datasets trainable and honestly measurable.

Reads  : ./dataset/<name>/{train,valid,test}/_annotations.coco.json
Writes : ./dataset_clean/<name>/{train,valid,test}/...   (originals untouched)

Four fixes:
  1. SCHEMA    drop the unused placeholder category, reindex ids from 0
  2. KEYPOINTS remap every category onto one canonical joint order; add num_keypoints
  3. DEGENERATE drop annotations with zero/negative width or height
  4. SPLITS    regroup train/valid/test by SOURCE GROUP so no scene spans two splits
               - filename-derived clip id where filenames carry one
               - perceptual-hash scene clusters where they do not (Court.v1i)

Usage:
    python remediate.py            # run everything
    python remediate.py --verify   # re-check the output only
"""
import collections
import hashlib
import json
import os
import re
import shutil
import sys

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
SRC_ROOT = os.path.join(HERE, "dataset")
DST_ROOT = os.path.join(HERE, "dataset_clean")
SPLITS = ["train", "valid", "test"]
RATIOS = (0.70, 0.15, 0.15)
SEED = 20260806

# Canonical 17-joint order. Every pose category is permuted onto this.
COCO17 = [
    "nose", "left-eye", "right-eye", "left-ear", "right-ear",
    "left-shoulder", "right-shoulder", "left-elbow", "right-elbow",
    "left-wrist", "right-wrist", "left-hip", "right-hip",
    "left-knee", "right-knee", "left-ankle", "right-ankle",
]
COCO17_SKELETON = [
    [16, 14], [14, 12], [17, 15], [15, 13], [12, 13], [6, 12], [7, 13], [6, 7],
    [6, 8], [7, 9], [8, 10], [9, 11], [2, 3], [1, 2], [1, 3], [2, 4], [3, 5], [4, 6], [5, 7],
]


# --------------------------------------------------------------------------- io

def load_split(ds, sp):
    p = os.path.join(SRC_ROOT, ds, sp, "_annotations.coco.json")
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def pool(ds):
    """Merge all three splits into one pool with globally unique ids."""
    images, annotations, categories = [], [], None
    next_img, next_ann = 0, 0
    for sp in SPLITS:
        j = load_split(ds, sp)
        if categories is None:
            categories = j["categories"]
        remap = {}
        for im in j["images"]:
            im = dict(im)
            remap[im["id"]] = next_img
            im["id"] = next_img
            im["_src_split"] = sp
            images.append(im)
            next_img += 1
        for an in j["annotations"]:
            an = dict(an)
            an["id"] = next_ann
            an["image_id"] = remap[an["image_id"]]
            annotations.append(an)
            next_ann += 1
    return images, annotations, categories


# ------------------------------------------------------------------- grouping

def clip_id(file_name):
    """Strip the roboflow hash suffix and the trailing frame number."""
    m = re.match(r"^(.*)_jpg\.rf\.[0-9a-f]+\.(jpg|jpeg|png)$", file_name, re.I)
    base = m.group(1) if m else os.path.splitext(file_name)[0]
    return re.sub(r"[-_]\d+$", "", base)


def filenames_are_informative(images):
    """Court.v1i is all 'frame_0001' — clip ids collapse to nothing useful."""
    ids = {clip_id(i["file_name"]) for i in images}
    return len(ids) >= max(4, 0.002 * len(images))


def dhash(path, size=16):
    with Image.open(path) as im:
        g = np.asarray(im.convert("L").resize((size + 1, size)), dtype=np.int16)
    return (g[:, 1:] > g[:, :-1]).flatten()


def scene_clusters(ds, images, threshold=24, block=256):
    """Union-find over perceptual hashes -> one group per visually distinct scene."""
    print(f"    hashing {len(images)} images to recover scene groups ...")
    bits = np.array(
        [dhash(os.path.join(SRC_ROOT, ds, im["_src_split"], im["file_name"])) for im in images],
        dtype=np.int8,
    )
    n = len(bits)
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i0 in range(0, n, block):
        chunk = bits[i0:i0 + block]
        dist = (chunk[:, None, :] != bits[None, :, :]).sum(2)
        for r in range(chunk.shape[0]):
            for j in np.where(dist[r] <= threshold)[0]:
                a, b = find(i0 + r), find(int(j))
                if a != b:
                    parent[b] = a
    roots = [find(i) for i in range(n)]
    canon = {r: f"scene_{k:03d}" for k, r in enumerate(sorted(set(roots)))}
    return [canon[r] for r in roots]


def assign_groups(ds, images):
    if filenames_are_informative(images):
        groups = [clip_id(i["file_name"]) for i in images]
        how = "filename clip id"
    else:
        groups = scene_clusters(ds, images)
        how = "perceptual-hash scene cluster"
    print(f"    grouping by {how}: {len(set(groups))} groups over {len(images)} images")
    return groups


def split_groups(groups, ann_per_image):
    """Greedy largest-first bin packing so each split lands near its target share."""
    weight = collections.Counter()
    for g, w in zip(groups, ann_per_image):
        weight[g] += max(w, 1)
    total = sum(weight.values())
    targets = {sp: r * total for sp, r in zip(SPLITS, RATIOS)}
    current = {sp: 0.0 for sp in SPLITS}
    assign = {}
    rng = np.random.default_rng(SEED)
    ordered = sorted(weight, key=lambda g: (-weight[g], g))
    # jitter equal-weight groups so the result is not alphabetical
    ordered = sorted(ordered, key=lambda g: (-weight[g], rng.random()))
    for g in ordered:
        sp = min(SPLITS, key=lambda s: (current[s] - targets[s]) / max(targets[s], 1))
        assign[g] = sp
        current[sp] += weight[g]
    return assign


# -------------------------------------------------------------------- fixes

def build_categories(categories):
    """Drop the placeholder supercategory=='none' entry; reindex from 0."""
    real = [c for c in categories if c.get("supercategory") != "none"]
    dropped = [c for c in categories if c.get("supercategory") == "none"]
    has_kp = any(c.get("keypoints") for c in real)

    out, id_map = [], {}
    for new_id, c in enumerate(sorted(real, key=lambda c: c["id"])):
        id_map[c["id"]] = new_id
        entry = {"id": new_id, "name": c["name"], "supercategory": c.get("supercategory", "")}
        if has_kp and c.get("keypoints"):
            if len(c["keypoints"]) == 17:
                entry["keypoints"] = list(COCO17)
                entry["skeleton"] = [list(e) for e in COCO17_SKELETON]
            else:
                entry["keypoints"] = list(c["keypoints"])
                entry["skeleton"] = [list(e) for e in c.get("skeleton", [])]
        out.append(entry)
    return out, id_map, dropped


def keypoint_permutations(categories):
    """old_category_id -> index list that reorders its keypoints into COCO17."""
    perms = {}
    for c in categories:
        names = c.get("keypoints")
        if not names or len(names) != 17:
            continue
        if sorted(names) != sorted(COCO17):
            raise SystemExit(
                f"category {c['id']} ({c['name']}) has 17 keypoints but unrecognised names: {names}"
            )
        perms[c["id"]] = [names.index(n) for n in COCO17]
    return perms


def fix_annotation(an, perms):
    """Returns a corrected annotation, or None if it must be dropped."""
    x, y, w, h = an["bbox"]
    if w <= 0 or h <= 0:
        return None

    out = {
        "id": an["id"],
        "image_id": an["image_id"],
        "category_id": an["category_id"],
        "bbox": [round(float(v), 3) for v in (x, y, w, h)],
        "area": round(float(w) * float(h), 3),
        "iscrowd": int(an.get("iscrowd", 0)),
        "segmentation": an.get("segmentation", []),
    }

    kps = an.get("keypoints")
    if kps:
        perm = perms.get(an["_old_cat"])
        if perm is not None:
            triples = [(kps[3 * i], kps[3 * i + 1], kps[3 * i + 2]) for i in perm]
        else:
            triples = [(kps[i], kps[i + 1], kps[i + 2]) for i in range(0, len(kps), 3)]
        flat = []
        for px, py, v in triples:
            flat += [round(float(px), 3), round(float(py), 3), int(v)]
        out["keypoints"] = flat
        out["num_keypoints"] = sum(1 for t in triples if t[2] > 0)
    return out


# --------------------------------------------------------------------- write

def link_or_copy(src, dst):
    if os.path.exists(dst):
        return
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def remediate(ds):
    print(f"\n{'=' * 84}\n{ds}\n{'=' * 84}")
    images, annotations, categories = pool(ds)
    print(f"    pooled: {len(images)} images, {len(annotations)} annotations")

    perms = keypoint_permutations(categories)
    if perms:
        distinct = len({tuple(p) for p in perms.values()})
        print(f"    keypoint orders found: {distinct} across {len(perms)} categories -> unifying to COCO-17")

    new_cats, id_map, dropped = build_categories(categories)
    if dropped:
        print(f"    dropping placeholder categor{'y' if len(dropped) == 1 else 'ies'}: "
              f"{[c['name'] for c in dropped]}  (nc {len(categories)} -> {len(new_cats)})")

    kept, removed = [], 0
    for an in annotations:
        if an["category_id"] not in id_map:
            removed += 1
            continue
        an = dict(an)
        an["_old_cat"] = an["category_id"]
        an["category_id"] = id_map[an["category_id"]]
        fixed = fix_annotation(an, perms)
        if fixed is None:
            removed += 1
            continue
        kept.append(fixed)
    if removed:
        print(f"    dropped {removed} degenerate/placeholder annotations")

    groups = assign_groups(ds, images)
    ann_count = collections.Counter(a["image_id"] for a in kept)
    per_image_w = [ann_count.get(im["id"], 0) for im in images]
    group_split = split_groups(groups, per_image_w)

    img_split = {im["id"]: group_split[g] for im, g in zip(images, groups)}
    by_split = {sp: {"images": [], "annotations": []} for sp in SPLITS}
    for im in images:
        by_split[img_split[im["id"]]]["images"].append(im)
    for an in kept:
        by_split[img_split[an["image_id"]]]["annotations"].append(an)

    for sp in SPLITS:
        out_dir = os.path.join(DST_ROOT, ds, sp)
        os.makedirs(out_dir, exist_ok=True)
        imgs_out, anns_out = [], []
        local_img, local_ann = {}, 0
        for new_id, im in enumerate(sorted(by_split[sp]["images"], key=lambda i: i["file_name"])):
            local_img[im["id"]] = new_id
            imgs_out.append({
                "id": new_id,
                "license": im.get("license", 1),
                "file_name": im["file_name"],
                "height": im["height"],
                "width": im["width"],
                "date_captured": im.get("date_captured", ""),
            })
            link_or_copy(
                os.path.join(SRC_ROOT, ds, im["_src_split"], im["file_name"]),
                os.path.join(out_dir, im["file_name"]),
            )
        for an in sorted(by_split[sp]["annotations"], key=lambda a: a["id"]):
            an = dict(an)
            an["image_id"] = local_img[an["image_id"]]
            an["id"] = local_ann
            local_ann += 1
            anns_out.append(an)

        doc = {
            "info": {
                "description": f"{ds} — remediated (schema unified, splits regrouped by source scene)",
                "version": "clean-1",
                "year": "2026",
            },
            "licenses": [{"id": 1, "url": "https://creativecommons.org/licenses/by/4.0/", "name": "CC BY 4.0"}],
            "categories": new_cats,
            "images": imgs_out,
            "annotations": anns_out,
        }
        with open(os.path.join(out_dir, "_annotations.coco.json"), "w", encoding="utf-8") as f:
            json.dump(doc, f)
        print(f"    [{sp:<5}] {len(imgs_out):>5} images  {len(anns_out):>6} annotations")

    with open(os.path.join(DST_ROOT, ds, "groups.json"), "w", encoding="utf-8") as f:
        json.dump({"group_of_image": {im["file_name"]: g for im, g in zip(images, groups)},
                   "split_of_group": group_split}, f, indent=1)
    return new_cats


# -------------------------------------------------------------------- verify

def verify(ds):
    print(f"\n{'-' * 84}\nVERIFY  {ds}")
    groups = json.load(open(os.path.join(DST_ROOT, ds, "groups.json"), encoding="utf-8"))["group_of_image"]
    seen = collections.defaultdict(set)
    stats = {}
    for sp in SPLITS:
        j = json.load(open(os.path.join(DST_ROOT, ds, sp, "_annotations.coco.json"), encoding="utf-8"))
        cm = {c["id"]: c["name"] for c in j["categories"]}
        for im in j["images"]:
            seen[groups[im["file_name"]]].add(sp)
        cls = collections.Counter(cm[a["category_id"]] for a in j["annotations"])
        bad_area = sum(1 for a in j["annotations"] if a["area"] <= 0)
        no_nk = sum(1 for a in j["annotations"] if "keypoints" in a and "num_keypoints" not in a)
        stats[sp] = (len(j["images"]), len(j["annotations"]), dict(cls), bad_area, no_nk)
        orders = {tuple(c["keypoints"]) for c in j["categories"] if c.get("keypoints")}
        n_orders = len(orders)
    leaked = [g for g, s in seen.items() if len(s) > 1]
    print(f"  groups spanning >1 split : {len(leaked)}  {'<-- LEAK' if leaked else '(none — splits are clean)'}")
    print(f"  distinct keypoint orders : {n_orders if n_orders else 'n/a (detection only)'}")
    for sp in SPLITS:
        n_i, n_a, cls, ba, nk = stats[sp]
        print(f"  [{sp:<5}] imgs={n_i:>5} anns={n_a:>6} area<=0={ba} missing_num_kp={nk}  {cls}")


def main():
    datasets = sorted(d for d in os.listdir(SRC_ROOT) if os.path.isdir(os.path.join(SRC_ROOT, d)))
    if "--verify" not in sys.argv:
        os.makedirs(DST_ROOT, exist_ok=True)
        for ds in datasets:
            remediate(ds)
    print(f"\n{'#' * 84}\n#  VERIFICATION\n{'#' * 84}")
    for ds in datasets:
        verify(ds)
    print(f"\nOutput: {DST_ROOT}")


if __name__ == "__main__":
    main()
