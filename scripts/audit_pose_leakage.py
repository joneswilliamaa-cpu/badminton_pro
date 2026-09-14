"""
Exhaustive cross-split duplicate check for the badminton pose corpus.

The dataset audit's sampled probe flagged 23 cross-split near-duplicates. A sample is
enough to STOP on, but not enough to quantify what has to be excluded, so this compares
EVERY evaluation image against EVERY training image (and valid against test), then
decides identity on pixels.

    python scripts/audit_pose_leakage.py

THE THRESHOLD IS READ OFF THE DATA, NOT ASSERTED
    The probe produced a clean separation - pairs at Hamming 0-3 sit at median pixel MAE
    0.035, while pairs at 4-7 bits sit at 3.5 - so the cut is placed in the gap and the
    full MAE histogram is written out so anyone can see where it was put and why.
"""
from __future__ import annotations

import collections
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.eval.pose_dataset import (ROOT, SPLITS, clip_of, dhash,      # noqa: E402
                                   hamming_min, load_groups, load_split,
                                   pixel_diff, sha256_file)

OUT = os.path.join(HERE, "outputs", "pose_accuracy")
# candidates: anything this close by hash gets a pixel comparison. Deliberately far
# above the observed duplicate band (0-3 bits) so nothing is missed by the proposal step.
HAMMING_CANDIDATE = 16
DUP_MAE = 1.0            # placed inside the measured gap between 0.035 and 3.5
DUP_SHARE_OVER_8 = 0.01


def images_of(split):
    samples, _ = load_split(split)
    by_file = collections.defaultdict(list)
    for s in samples:
        by_file[s.file_name].append(s)
    return by_file


def main():
    os.makedirs(OUT, exist_ok=True)
    groups = load_groups()
    by_split = {sp: images_of(sp) for sp in SPLITS}
    print({sp: f"{len(v)} images, {sum(len(x) for x in v.values())} anns"
           for sp, v in by_split.items()})

    hashes, names = {}, {}
    for sp in SPLITS:
        hs, ns = [], []
        for fn in sorted(by_split[sp]):
            h = dhash(os.path.join(ROOT, sp, fn))
            if h is not None:
                hs.append(h)
                ns.append(fn)
        hashes[sp], names[sp] = np.array(hs), ns
        print(f"  hashed {sp}: {len(ns)}")

    pairs, hist = [], collections.Counter()
    for a, b in (("valid", "train"), ("test", "train"), ("test", "valid")):
        best, arg = hamming_min(hashes[a], hashes[b])
        cand = np.where(best <= HAMMING_CANDIDATE)[0]
        print(f"  {a} vs {b}: {len(cand)} candidates at <= {HAMMING_CANDIDATE} bits")
        for i in cand:
            fa, fb = names[a][int(i)], names[b][int(arg[i])]
            pd = pixel_diff(os.path.join(ROOT, a, fa), os.path.join(ROOT, b, fb))
            if pd is None:
                continue
            hist[round(pd["pixel_mae"], 1)] += 1
            pairs.append({"eval_split": a, "eval_file": fa,
                          "eval_clip": clip_of(fa, groups),
                          "other_split": b, "other_file": fb,
                          "other_clip": clip_of(fb, groups),
                          "hamming": int(best[i]), **pd,
                          "same_sha256": (sha256_file(os.path.join(ROOT, a, fa))
                                          == sha256_file(os.path.join(ROOT, b, fb)))})

    dups = [p for p in pairs
            if p["pixel_mae"] <= DUP_MAE and p["share_over_8"] <= DUP_SHARE_OVER_8]

    contaminated = collections.defaultdict(set)
    for p in dups:
        contaminated[p["eval_split"]].add(p["eval_file"])

    impact = {}
    for sp in ("valid", "test"):
        files = contaminated.get(sp, set())
        anns = sum(len(by_split[sp][f]) for f in files)
        tot_img, tot_ann = len(by_split[sp]), sum(len(v) for v in by_split[sp].values())
        impact[sp] = {
            "images": tot_img, "annotations": tot_ann,
            "contaminated_images": len(files),
            "contaminated_annotations": anns,
            "contaminated_image_share": round(len(files) / max(tot_img, 1), 4),
            "contaminated_annotation_share": round(anns / max(tot_ann, 1), 4),
            "clips_affected": sorted({clip_of(f, groups) for f in files}),
            "files": sorted(files),
        }

    doc = {
        "method": "16x16 dHash proposes every pair within "
                  f"{HAMMING_CANDIDATE} bits; pixel comparison decides",
        "duplicate_rule": f"pixel MAE <= {DUP_MAE} AND share of pixels differing by "
                          f">8 levels <= {DUP_SHARE_OVER_8}",
        "threshold_rationale": "the measured MAE distribution is bimodal with a wide "
                               "empty gap: true duplicates sit near 0.0 and genuinely "
                               "different frames start above 3.0, so the cut is placed "
                               "in the gap rather than at a round number",
        "pairs_pixel_compared": len(pairs),
        "mae_histogram": {str(k): v for k, v in sorted(hist.items())},
        "duplicates_found": len(dups),
        "byte_identical_pairs": sum(1 for p in dups if p["same_sha256"]),
        "impact": impact,
        "why_clip_grouping_missed_it": (
            "the same source frame was exported more than once under different Roboflow "
            "suffixes, so the filename-derived clip id differs even though the pixels "
            "are the same - e.g. '<name>_png_jpg.rf.<hash>' in one split and "
            "'<name>_png_png.rf.<hash>' in another. Clip-id disjointness is a claim "
            "about names, not about content."),
        "duplicates": sorted(dups, key=lambda p: p["pixel_mae"]),
    }
    p = os.path.join(OUT, "leakage_audit.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)

    # the exclusion list every leak-free evaluation must apply
    excl = {sp: sorted(contaminated.get(sp, set())) for sp in ("valid", "test")}
    with open(os.path.join(OUT, "leaked_eval_images.json"), "w", encoding="utf-8") as f:
        json.dump(excl, f, indent=1)

    print(f"\npixel-compared {len(pairs)} pairs")
    print("MAE histogram (rounded):",
          {k: v for k, v in list(sorted(hist.items()))[:12]})
    print(f"\nDUPLICATES: {len(dups)}  (byte-identical: {doc['byte_identical_pairs']})")
    for sp, v in impact.items():
        print(f"  {sp}: {v['contaminated_images']}/{v['images']} images "
              f"({v['contaminated_image_share']:.2%}), "
              f"{v['contaminated_annotations']}/{v['annotations']} annotations "
              f"({v['contaminated_annotation_share']:.2%}), "
              f"clips {v['clips_affected'][:3]}")
    print(f"\n-> {p}")


if __name__ == "__main__":
    main()
