"""
Verify - or refute - cross-split near-duplicate leakage in rfdetr_data/shuttle_merged.

    python shuttle_leakage_verify.py

WHY THIS EXISTS
    The integrity audit found test images whose 256-bit dHash distance to a TRAIN image
    is 0, across clip ids the merge believed were different. A hash collision is a cheap
    claim; this script settles it on PIXELS.

    For every valid/test image the nearest train image is found by dHash, and then the
    two are compared directly:

        pixel MAE            mean |a-b| over the 640x640 grey image, 0-255
        share of pixels      fraction differing by more than 8 levels

    A JPEG re-encode of the same frame lands near MAE 2 with almost no pixels over 8.
    Two genuinely different frames of the same static-camera rally still differ wherever
    the players are. The cut is therefore chosen from the measured MAE distribution, not
    asserted in advance.

WHY THE CLIP-ID GROUPING MISSED IT
    Both source corpora name frames `000NN_mp4-K`. They are INDEPENDENT numbering
    schemes over overlapping footage, so `00013_mp4` in one and `00044_mp4` in the other
    can be the same match. Grouping by the parsed clip id cannot see that, and
    build_shuttle.py only ever pinned the one clip whose NAME collided.
"""
from __future__ import annotations

import collections
import json
import os
import sys

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from shuttle_improvement import MERGED, OUT, hamming_matrix, phash   # noqa: E402
from small_shuttle_audit import med, write_csv                       # noqa: E402
from validation_dataset_audit import clip_and_frame                  # noqa: E402

DUP_MAE = 6.0          # chosen from the measured distribution; see report
DUP_PIXEL_SHARE = 0.02


def load_split(sp):
    with open(os.path.join(MERGED, sp, "_annotations.coco.json"), encoding="utf-8") as f:
        coco = json.load(f)
    names = sorted(im["file_name"] for im in coco["images"])
    labelled = collections.Counter()
    for a in coco["annotations"]:
        labelled[a["image_id"]] += 1
    n_ann = {im["file_name"]: labelled.get(im["id"], 0) for im in coco["images"]}
    return names, n_ann


def compare(a_path, b_path):
    a = cv2.imread(a_path, cv2.IMREAD_GRAYSCALE)
    b = cv2.imread(b_path, cv2.IMREAD_GRAYSCALE)
    if a is None or b is None or a.shape != b.shape:
        return None
    d = np.abs(a.astype(np.int16) - b.astype(np.int16))
    return {"pixel_mae": round(float(d.mean()), 4),
            "share_pixels_over_8": round(float((d > 8).mean()), 5),
            "max_abs_diff": int(d.max())}


def main():
    print("hashing ...", flush=True)
    hashes, order, ann = {}, {}, {}
    for sp in ("train", "valid", "test"):
        names, n_ann = load_split(sp)
        ann.update({(sp, n): v for n, v in n_ann.items()})
        hs, keep = [], []
        for n in names:
            h = phash(os.path.join(MERGED, sp, n))
            if h is not None:
                hs.append(h); keep.append(n)
        hashes[sp] = np.array(hs)
        order[sp] = keep
        print(f"  {sp}: {len(keep)}", flush=True)

    rows = []
    for sp in ("valid", "test"):
        print(f"nearest-train search for {sp} ...", flush=True)
        best, arg = hamming_matrix(hashes[sp], hashes["train"])
        for i, name in enumerate(order[sp]):
            tname = order["train"][arg[i]]
            rows.append({"split": sp, "file_name": name,
                         "clip": clip_and_frame(name)[0],
                         "nearest_train_file": tname,
                         "nearest_train_clip": clip_and_frame(tname)[0],
                         "hamming_bits": int(best[i]),
                         "gt_boxes": ann[(sp, name)]})

    # pixel comparison for everything plausibly close, plus a control sample of far pairs
    close = [r for r in rows if r["hamming_bits"] <= 24]
    far = sorted([r for r in rows if r["hamming_bits"] > 24],
                 key=lambda r: r["hamming_bits"])[::max(1, len(rows) // 150)][:150]
    print(f"pixel-comparing {len(close)} close pairs + {len(far)} far controls ...",
          flush=True)
    for r in close + far:
        c = compare(os.path.join(MERGED, r["split"], r["file_name"]),
                    os.path.join(MERGED, "train", r["nearest_train_file"]))
        if c:
            r.update(c)

    scored = [r for r in rows if "pixel_mae" in r]
    dups = [r for r in scored
            if r["pixel_mae"] <= DUP_MAE and r["share_pixels_over_8"] <= DUP_PIXEL_SHARE]

    # MAE by Hamming band, so the reader can see where the cut belongs
    bands = []
    for lo, hi in ((0, 0), (1, 2), (3, 4), (5, 8), (9, 12), (13, 24), (25, 999)):
        sub = [r for r in scored if lo <= r["hamming_bits"] <= hi]
        if sub:
            bands.append({"hamming_band": f"{lo}-{hi}", "n": len(sub),
                          "median_pixel_mae": med([r["pixel_mae"] for r in sub]),
                          "p90_pixel_mae": round(float(np.percentile(
                              [r["pixel_mae"] for r in sub], 90)), 3),
                          "median_share_pixels_over_8": med(
                              [r["share_pixels_over_8"] for r in sub]),
                          "share_meeting_duplicate_rule": round(
                              sum(1 for r in sub
                                  if r["pixel_mae"] <= DUP_MAE
                                  and r["share_pixels_over_8"] <= DUP_PIXEL_SHARE)
                              / len(sub), 4)})

    per_split = {}
    for sp in ("valid", "test"):
        n = sum(1 for r in rows if r["split"] == sp)
        d = [r for r in dups if r["split"] == sp]
        with_gt = [r for r in d if r["gt_boxes"] > 0]
        per_split[sp] = {
            "images": n, "duplicate_of_a_train_image": len(d),
            "duplicate_share": round(len(d) / max(n, 1), 4),
            "duplicates_carrying_ground_truth": len(with_gt),
            "gt_boxes_on_duplicated_images": sum(r["gt_boxes"] for r in d),
            "distinct_clips_affected": len({r["clip"] for r in d}),
            "clips_in_split": len({r["clip"] for r in rows if r["split"] == sp}),
            "cross_clip_id_pairs": sum(1 for r in d
                                       if r["clip"] != r["nearest_train_clip"]),
        }

    doc = {
        "duplicate_rule": {
            "pixel_mae_at_or_below": DUP_MAE,
            "share_pixels_differing_by_more_than_8_at_or_below": DUP_PIXEL_SHARE,
            "rationale": "chosen from the measured MAE-by-Hamming-band table below: "
                         "pairs at 0-4 bits sit near MAE 2 with almost no pixels over 8 "
                         "(a JPEG re-encode of one frame), and MAE rises steeply beyond "
                         "that"},
        "mae_by_hamming_band": bands,
        "per_split": per_split,
        "why_clip_grouping_missed_this":
            "both source corpora name frames 000NN_mp4-K under INDEPENDENT numbering "
            "schemes over overlapping footage, so the same match appears as two different "
            "clip ids. Grouping by the parsed clip id cannot detect that.",
        "examples": sorted(dups, key=lambda r: r["pixel_mae"])[:20],
    }
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "leakage_verification.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    write_csv(os.path.join(OUT, "cross_split_duplicates.csv"), dups)
    write_csv(os.path.join(OUT, "nearest_train_all.csv"), rows)

    print("\nMAE by Hamming band")
    print(f"  {'band':<10}{'n':>6}{'med MAE':>10}{'p90 MAE':>10}{'>8 share':>11}"
          f"{'meets dup rule':>16}")
    for b in bands:
        print(f"  {b['hamming_band']:<10}{b['n']:>6}{b['median_pixel_mae']:>10.3f}"
              f"{b['p90_pixel_mae']:>10.3f}{b['median_share_pixels_over_8']:>11.5f}"
              f"{b['share_meeting_duplicate_rule']:>16.2%}")
    print("\nper split")
    for sp, v in per_split.items():
        print(f"  {sp}: {v['duplicate_of_a_train_image']}/{v['images']} "
              f"({v['duplicate_share']:.2%}) are duplicates of a TRAIN image; "
              f"{v['duplicates_carrying_ground_truth']} carry ground truth "
              f"({v['gt_boxes_on_duplicated_images']} boxes); "
              f"{v['distinct_clips_affected']}/{v['clips_in_split']} clips affected; "
              f"{v['cross_clip_id_pairs']} pairs cross a clip-id boundary")


if __name__ == "__main__":
    main()
