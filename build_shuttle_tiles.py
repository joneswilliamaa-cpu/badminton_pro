"""
Build a tiled shuttle dataset so RF-DETR can actually resolve a 7px shuttlecock.

The problem
-----------
RF-DETR is single-scale at stride 16. A shuttle is ~6.9px in a 640x640 frame,
so even at resolution 1344 it covers 0.91 feature cells — below the ~2 cells a
transformer detector needs to localise anything.

The fix
-------
Slice each frame into TILE x TILE crops and train at RESOLUTION. The crop is
upscaled by RESOLUTION/TILE, so the shuttle grows by the same factor:

    magnification = RESOLUTION / TILE = 1344 / 256 = 5.25x
    shuttle       = 6.9px -> 36.2px  -> 2.26 feature cells   (was 0.91)

This is the standard slicing approach (SAHI). Cost is real: ~9 forward passes
per frame at inference. Use it only for the shuttle head.

Training tiles keep every positive plus a capped sample of negatives, so the
set stays balanced and small. Tiles inherit their source image's split, so the
group discipline established by remediate.py is preserved.

Usage:
    python build_shuttle_tiles.py
"""
import collections
import json
import os
import random

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "rfdetr_data", "shuttle_merged")
OUT = os.path.join(HERE, "rfdetr_data", "shuttle_tiled")
SPLITS = ["train", "valid", "test"]

TILE = 256          # crop size in source pixels
OVERLAP = 64        # so a shuttle on a seam still lands whole in one tile
RESOLUTION = 1344   # train RF-DETR at this -> 5.25x magnification
MIN_VISIBLE = 0.6   # keep a box only if this fraction of its area is inside the tile
NEG_PER_POS = 0.35  # negatives sampled per positive tile; 1.0 gave 50% empty tiles,
                    # which spends half the compute on nothing. 10-30% empties is the
                    # usual range for small-object detection.
SEED = 20260807


def load(sp):
    with open(os.path.join(SRC, sp, "_annotations.coco.json"), encoding="utf-8") as f:
        return json.load(f)


def tile_origins(size, tile, overlap):
    step = tile - overlap
    xs = list(range(0, max(size - tile, 0) + 1, step))
    if not xs or xs[-1] != size - tile:
        xs.append(max(size - tile, 0))
    return sorted(set(xs))


def clip_box(bbox, ox, oy, tile):
    x, y, w, h = bbox
    x0, y0, x1, y1 = x, y, x + w, y + h
    cx0, cy0 = max(x0, ox), max(y0, oy)
    cx1, cy1 = min(x1, ox + tile), min(y1, oy + tile)
    if cx1 <= cx0 or cy1 <= cy0:
        return None
    inter = (cx1 - cx0) * (cy1 - cy0)
    if inter / max(w * h, 1e-9) < MIN_VISIBLE:
        return None
    return [cx0 - ox, cy0 - oy, cx1 - cx0, cy1 - cy0]


def build_split(sp, rng):
    j = load(sp)
    cm = {c["id"]: c["name"] for c in j["categories"]}
    shuttle_ids = {cid for cid, n in cm.items() if n == "shuttle"} or {0}
    dims = {i["id"]: i for i in j["images"]}

    by_img = collections.defaultdict(list)
    for a in j["annotations"]:
        if a["category_id"] in shuttle_ids:
            by_img[a["image_id"]].append(a["bbox"])

    out_dir = os.path.join(OUT, sp)
    os.makedirs(out_dir, exist_ok=True)

    positives, negatives = [], []
    for im in j["images"]:
        boxes = by_img.get(im["id"], [])
        W, H = im["width"], im["height"]
        for oy in tile_origins(H, TILE, OVERLAP):
            for ox in tile_origins(W, TILE, OVERLAP):
                kept = [b for b in (clip_box(bb, ox, oy, TILE) for bb in boxes) if b]
                rec = (im["file_name"], ox, oy, kept)
                (positives if kept else negatives).append(rec)

    rng.shuffle(negatives)
    n_neg = int(len(positives) * NEG_PER_POS)
    chosen = positives + negatives[:n_neg]
    rng.shuffle(chosen)

    images, annotations = [], []
    next_img = next_ann = 0
    src_cache = {}
    for fname, ox, oy, boxes in chosen:
        if fname not in src_cache:
            if len(src_cache) > 24:
                src_cache.clear()
            src_cache[fname] = Image.open(os.path.join(SRC, sp, fname)).convert("RGB")
        crop = src_cache[fname].crop((ox, oy, ox + TILE, oy + TILE))
        stem = os.path.splitext(fname)[0]
        tile_name = f"{stem}__x{ox}_y{oy}.jpg"
        crop.save(os.path.join(out_dir, tile_name), quality=95)

        images.append({
            "id": next_img, "license": 1, "file_name": tile_name,
            "height": TILE, "width": TILE, "date_captured": "",
        })
        for b in boxes:
            annotations.append({
                "id": next_ann, "image_id": next_img, "category_id": 0,
                "bbox": [round(v, 3) for v in b],
                "area": round(b[2] * b[3], 3), "iscrowd": 0, "segmentation": [],
            })
            next_ann += 1
        next_img += 1

    doc = {
        "info": {"description": f"shuttle tiles {TILE}px, train at {RESOLUTION}", "version": "1"},
        "licenses": [{"id": 1, "url": "https://creativecommons.org/licenses/by/4.0/",
                      "name": "CC BY 4.0"}],
        "categories": [{"id": 0, "name": "shuttle", "supercategory": "badminton"}],
        "images": images, "annotations": annotations,
    }
    with open(os.path.join(out_dir, "_annotations.coco.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f)
    print(f"    [{sp:<5}] tiles={len(images):>6}  shuttle boxes={len(annotations):>6}  "
          f"(pos={len(positives)} neg_kept={min(n_neg, len(negatives))})")
    return len(images), len(annotations)


def main():
    if not os.path.isdir(SRC):
        raise SystemExit(f"{SRC} not found — run remediate.py first.")
    rng = random.Random(SEED)
    os.makedirs(OUT, exist_ok=True)
    mag = RESOLUTION / TILE
    print(f"tiling {TILE}px crops, overlap {OVERLAP}px, train resolution {RESOLUTION}")
    print(f"magnification {mag:.2f}x  ->  6.9px shuttle becomes {6.9*mag:.1f}px "
          f"= {6.9*mag/16:.2f} feature cells at stride 16\n")
    ti = ta = 0
    for sp in SPLITS:
        a, b = build_split(sp, rng)
        ti += a; ta += b
    print(f"\n  total: {ti} tiles, {ta} shuttle boxes")
    print(f"""
{'=' * 74}
TRAIN
{'=' * 74}

    from rfdetr import RFDETRLarge
    m = RFDETRLarge(resolution={RESOLUTION}, num_queries=10)
    m.train(dataset_dir="rfdetr_data/shuttle_tiled",
            epochs=120, batch_size=4, grad_accum_steps=4,
            lr=1e-4, lr_encoder=1.5e-5, early_stopping=True)

INFERENCE — you must tile at inference too, or the model sees the wrong scale:

    slice the frame into {TILE}px crops with {OVERLAP}px overlap, run each,
    map boxes back by adding (ox, oy), then NMS across tiles.
    The `sahi` package does this for you if you'd rather not hand-roll it.
""")


if __name__ == "__main__":
    main()
