"""
Make badminton-court-detection-corner.v6i.coco trainable and honestly measurable.

Reads  : dataset/badminton-court-detection-corner.v6i.coco
Writes : dataset_clean/court_corner/{train,valid,test}/   (source untouched)

Why this is needed
    The shipped splits are unusable for measurement: 25.4% of val+test images are
    PIXEL-IDENTICAL to a training image and the median val/test-to-train perceptual
    distance is 1 bit out of 256. Filenames are frameNNN-SINGLE with no clip prefix,
    so filename grouping cannot see it — the leakage is only visible by hashing.

    Perceptual clustering finds 14 real scenes behind the 748 images, one holding 478
    of them. Splits are therefore built on whole scenes, never on frames.

What it fixes
    1. RE-SPLIT   grouped by perceptual scene cluster, so no scene spans two splits.
    2. SCHEMA     drops the empty placeholder category, reindexes to a single class 0.
    3. EMPTIES    images with no court annotation are dropped; torchvision keypoint
                  training needs at least one box per sample.
    4. MULTI      the 2 frames carrying several court annotations keep the largest
                  box only — this model predicts one court per frame.

Labels themselves are left alone: the 4 corners are consistently ordered
(std 0.002-0.037 in normalised position) and 0 of 712 quads self-intersect.
"""
from __future__ import annotations

import collections
import json
import os
import shutil

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "dataset", "badminton-court-detection-corner.v6i.coco")
DST = os.path.join(HERE, "dataset_clean", "court_corner")
SPLITS = ["train", "valid", "test"]
NKP = 4
HASH_THR = 24          # bits/256; same threshold used to audit the other datasets
SEED = 20260812


def dhash(path, size=16):
    with Image.open(path) as im:
        g = np.asarray(im.convert("L").resize((size + 1, size)), dtype=np.int16)
    return (g[:, 1:] > g[:, :-1]).flatten()


def scene_clusters(records):
    """Union-find over perceptual hashes -> one group per visually distinct scene."""
    bits = np.array([dhash(r["path"]) for r in records], dtype=np.int8)
    n = len(bits)
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i0 in range(0, n, 256):
        chunk = bits[i0:i0 + 256]
        dist = (chunk[:, None, :] != bits[None, :, :]).sum(2)
        for r in range(chunk.shape[0]):
            for j in np.where(dist[r] <= HASH_THR)[0]:
                a, b = find(i0 + r), find(int(j))
                if a != b:
                    parent[b] = a
    roots = [find(i) for i in range(n)]
    canon = {r: k for k, r in enumerate(sorted(set(roots)))}
    return [canon[r] for r in roots]


def frame_number(fn):
    """frameNNN-SINGLE_jpeg.rf.<hash>.jpg -> NNN, for temporal ordering."""
    import re
    m = re.match(r"^frame(\d+)", fn)
    return int(m.group(1)) if m else -1


def assign_splits(records, clusters):
    """
    TEST is a whole scene, held out entirely. That is the only honest number here:
    the second-largest cluster is a different match from the training one, so the
    test split measures generalisation rather than memorisation.

    VALID cannot also be a whole scene — after clustering, only three scenes survive
    (478 / 228 / 3), and a 3-image validation set cannot select a checkpoint. So valid
    is carved out of the training scene as a TEMPORAL tail with a gap: frames are
    ordered by their frame number, the last 20% become valid, and a buffer is dropped
    between the two so adjacent frames do not straddle the boundary.

    Consequence, stated plainly: validation shares a match with training and will read
    optimistically. It is fit for choosing a checkpoint, NOT for reporting accuracy.
    Every reported number must come from test.
    """
    sizes = collections.Counter(clusters)
    order = sorted(sizes, key=lambda c: -sizes[c])
    train_scene = order[0]
    test_scene = order[1] if len(order) > 1 else None

    idx_train = [i for i, c in enumerate(clusters) if c == train_scene]
    idx_train.sort(key=lambda i: frame_number(records[i]["file_name"]))
    n = len(idx_train)
    n_val = max(20, int(0.20 * n))
    gap = 15
    val_idx = set(idx_train[n - n_val:])
    drop_idx = set(idx_train[n - n_val - gap: n - n_val])   # buffer, discarded

    out = {}
    for i, c in enumerate(clusters):
        if c == test_scene:
            out[i] = "test"
        elif i in val_idx:
            out[i] = "valid"
        elif i in drop_idx:
            out[i] = None                                   # dropped buffer
        else:
            out[i] = "train"
    return out, {"train_scene": int(train_scene),
                 "test_scene": None if test_scene is None else int(test_scene),
                 "valid": "temporal tail of train scene, %d frames, %d-frame buffer"
                          % (n_val, gap)}


def main():
    records = []
    for sp in SPLITS:
        p = os.path.join(SRC, sp, "_annotations.coco.json")
        with open(p, encoding="utf-8") as f:
            j = json.load(f)
        by = collections.defaultdict(list)
        for a in j["annotations"]:
            if a.get("keypoints"):
                by[a["image_id"]].append(a)
        for im in j["images"]:
            anns = by.get(im["id"], [])
            if not anns:
                continue                                   # fix 3: drop empties
            a = max(anns, key=lambda z: z["bbox"][2] * z["bbox"][3])   # fix 4
            k = np.asarray(a["keypoints"], float).reshape(-1, 3)
            if k.shape[0] != NKP or not (k[:, 2] > 0).all():
                continue
            records.append({
                "src_split": sp, "file_name": im["file_name"],
                "path": os.path.join(SRC, sp, im["file_name"]),
                "width": im["width"], "height": im["height"],
                "bbox": [float(v) for v in a["bbox"]],
                "keypoints": [float(v) for v in a["keypoints"]],
            })
    print(f"usable annotations: {len(records)} (from 748 images; empties and "
          f"extra-court boxes removed)")

    print("clustering by perceptual hash ...")
    cl = scene_clusters(records)
    sizes = collections.Counter(cl)
    print(f"  {len(sizes)} scenes, sizes {sorted(sizes.values(), reverse=True)}")
    assign, note = assign_splits(records, cl)
    print(f"  split policy: {note}")

    buckets = collections.defaultdict(list)
    dropped = 0
    for i, (r, c) in enumerate(zip(records, cl)):
        r["scene"] = int(c)
        sp = assign[i]
        if sp is None:
            dropped += 1
            continue
        buckets[sp].append(r)
    print(f"  buffer frames dropped between train and valid: {dropped}")

    for sp in SPLITS:
        d = os.path.join(DST, sp)
        os.makedirs(d, exist_ok=True)
        images, annotations = [], []
        for i, r in enumerate(sorted(buckets[sp], key=lambda z: z["file_name"])):
            dst = os.path.join(d, r["file_name"])
            if not os.path.exists(dst):
                try:
                    os.link(r["path"], dst)
                except OSError:
                    shutil.copy2(r["path"], dst)
            images.append({"id": i, "license": 1, "file_name": r["file_name"],
                           "height": r["height"], "width": r["width"],
                           "date_captured": ""})
            x, y, w, h = r["bbox"]
            annotations.append({"id": i, "image_id": i, "category_id": 0,
                                "bbox": [round(v, 3) for v in (x, y, w, h)],
                                "area": round(w * h, 3), "iscrowd": 0,
                                "segmentation": [], "num_keypoints": NKP,
                                "keypoints": [round(v, 3) for v in r["keypoints"]]})
        doc = {
            "info": {"description": "badminton court corners — scene-split, schema cleaned",
                     "version": "clean-1"},
            "licenses": [{"id": 1, "url": "https://creativecommons.org/licenses/by/4.0/",
                          "name": "CC BY 4.0"}],
            "categories": [{"id": 0, "name": "court", "supercategory": "badminton",
                            "keypoints": ["far-left", "near-left", "near-right", "far-right"],
                            "skeleton": [[1, 2], [2, 3], [3, 4], [4, 1]]}],
            "images": images, "annotations": annotations,
        }
        with open(os.path.join(d, "_annotations.coco.json"), "w", encoding="utf-8") as f:
            json.dump(doc, f)
        scenes = sorted({r["scene"] for r in buckets[sp]})
        print(f"  [{sp:<5}] {len(images):>4} images  scenes {scenes}")

    with open(os.path.join(DST, "scenes.json"), "w", encoding="utf-8") as f:
        json.dump({"scene_of_image": {r["file_name"]: r["scene"] for r in records},
                   "split_policy": note,
                   "warning": "valid shares a match with train and reads optimistically; "
                              "report accuracy from test only"}, f, indent=1)
    print(f"\n-> {DST}")


if __name__ == "__main__":
    main()
