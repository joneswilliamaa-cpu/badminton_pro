"""
Build the two Leave-One-Source-Out manifests, and prove they are leakage-free.

Manifests only: no image is copied, moved or modified, and the source COCO files are
never written to. Each manifest is a list of file names per split.

Why LOSO and not 70/15/15
    The audit measured 221 of 224 shipped val+test images as perceptual matches of a
    training image (median nearest-neighbour distance 1 bit of 256). The 709 usable
    images are two contiguous frame runs — about 25 seconds of video from two matches —
    so any frame-level split puts consecutive frames of one rally on both sides of the
    boundary and measures memorisation.

    The grouping unit is therefore the source clip, and there are exactly two:

        SINGLE   frames 1-501    Wuhan / VICTOR broadcast, singles
        DOUBLE   frames 562-813  Rio 2016 Olympic broadcast, doubles

    Two sources cannot yield three disjoint groups, so validation is carved from the
    training clip as a temporal tail with a dropped buffer, and is used for checkpoint
    selection only. The held-out source is the only generalisation number.

Leakage verification
    Perceptual distance is recomputed between every test image and every train/valid
    image from the hashes the audit stored, so this check and the audit cannot
    disagree. A fold passes only if the closest train/test pair is further apart than
    the threshold that defined a scene.

Usage
    python court_split.py [--audit FILE] [--order-report FILE] [--out DIR]
                          [--val-frac 0.2] [--gap 15] [--hash-threshold 24]
"""
from __future__ import annotations

import argparse
import collections
import json
import os

import numpy as np

import court_dataset as CD

HERE = os.path.dirname(os.path.abspath(__file__))


def unpack_hash(hex_str):
    return np.unpackbits(np.frombuffer(bytes.fromhex(hex_str), dtype=np.uint8))


def temporal_tail(items, val_frac, gap):
    """Last val_frac of a clip becomes validation; `gap` frames between the two are
    dropped so adjacent frames cannot straddle the boundary."""
    items = sorted(items, key=lambda r: r["frame"])
    n = len(items)
    n_val = max(1, int(round(val_frac * n)))
    cut = n - n_val
    return items[:max(0, cut - gap)], items[cut:], items[max(0, cut - gap):cut]


def min_cross_distance(a_bits, b_bits):
    """Smallest Hamming distance between any pair, plus the per-test-image minimum."""
    best = 10 ** 9
    per = []
    for i0 in range(0, len(a_bits), 128):
        chunk = a_bits[i0:i0 + 128]
        d = (chunk[:, None, :] != b_bits[None, :, :]).sum(2)
        per.extend(d.min(axis=1).tolist())
        best = min(best, int(d.min()))
    return best, np.array(per)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=os.path.join(
        HERE, "dataset", "badminton-court-detection-corner.v6i.coco"))
    ap.add_argument("--audit", default=os.path.join(
        HERE, "outputs", "court_benchmark", "court_dataset_audit.json"))
    ap.add_argument("--order-report", default=os.path.join(
        HERE, "outputs", "court_benchmark", "audit", "annotation_order_report.json"))
    ap.add_argument("--out", default=os.path.join(HERE, "outputs", "court_benchmark"))
    ap.add_argument("--val-frac", type=float, default=0.20)
    ap.add_argument("--gap", type=int, default=15)
    ap.add_argument("--hash-threshold", type=int, default=24)
    a = ap.parse_args()

    recs = CD.load_split(a.data)
    audit = {r["file_name"]: r
             for r in json.load(open(a.audit, encoding="utf-8"))["images"]}
    order = json.load(open(a.order_report, encoding="utf-8"))["summary"]
    excluded = {o["file_name"]: o["issues"] for o in order["offenders"]}

    kept = []
    for r in recs:
        if r["file_name"] in excluded:
            continue
        h = audit.get(r["file_name"], {}).get("dhash_hex")
        if not h:
            continue
        r["bits"] = unpack_hash(h)
        r["scene"] = audit[r["file_name"]].get("scene")
        kept.append(r)

    print(f"usable annotations            : {len(recs)}")
    print(f"excluded by order audit       : {len(excluded)} "
          f"{list(excluded)[:1]}")
    print(f"entering the LOSO manifests   : {len(kept)}\n")

    by_src = collections.defaultdict(list)
    for r in kept:
        by_src[r["source"]].append(r)
    sources = sorted(by_src, key=lambda s: -len(by_src[s]))

    folds, plan_folds = [], []
    for held in sources:
        train_src = [s for s in sources if s != held]
        tr, va, dropped = [], [], []
        for s in train_src:
            x, y, d = temporal_tail(by_src[s], a.val_frac, a.gap)
            tr += x; va += y; dropped += d
        folds.append({"name": f"fold_test_on_{held}", "test_source": held,
                      "train_sources": train_src, "train": tr, "valid": va,
                      "test": by_src[held], "dropped": dropped})

    L = ["# LOSO Split Manifests\n",
         "Manifests only — no image was copied, moved or modified and the source COCO "
         "files were not written to.\n",
         "## Grouping unit\n",
         "| source clip | annotated | frame range | venue |", "|---|---:|---|---|"]
    venue = {"SINGLE": "Wuhan / VICTOR broadcast (singles)",
             "DOUBLE": "Rio 2016 Olympic broadcast (doubles)"}
    for s in sources:
        fr = sorted(r["frame"] for r in by_src[s])
        L.append(f"| {s} | {len(by_src[s])} | {fr[0]}–{fr[-1]} | {venue.get(s,'?')} |")
    L += ["", f"Excluded before splitting: **{len(excluded)}** "
              f"(`{', '.join(excluded)}` — corner order mirrored; see "
              "`audit/annotation_order_report.md`). The source file is untouched.\n"]

    all_pass = True
    for f in folds:
        tr_b = np.array([r["bits"] for r in f["train"] + f["valid"]], dtype=np.uint8)
        te_b = np.array([r["bits"] for r in f["test"]], dtype=np.uint8)
        best, per = min_cross_distance(te_b, tr_b)
        leaked = int((per <= a.hash_threshold).sum())
        ok = leaked == 0
        all_pass &= ok

        # in-clip train/valid separation, the other place leakage could hide
        trb = np.array([r["bits"] for r in f["train"]], dtype=np.uint8)
        vab = np.array([r["bits"] for r in f["valid"]], dtype=np.uint8)
        v_best, v_per = min_cross_distance(vab, trb)

        counts = {k: len(f[k]) for k in ("train", "valid", "test", "dropped")}
        tot = counts["train"] + counts["valid"] + counts["test"]
        outdir = os.path.join(a.out, f["name"])
        os.makedirs(outdir, exist_ok=True)
        manifest = {
            "fold": f["name"], "test_source": f["test_source"],
            "train_sources": f["train_sources"],
            "counts": counts,
            "val_frac": a.val_frac, "gap_frames": a.gap,
            "keypoint_order": CD.COURT_KEYPOINT_ORDER,
            "remap_dataset_to_canonical": CD.DATASET_TO_CANONICAL,
            "court_template_m": {"width": CD.COURT_WIDTH_M,
                                 "length": CD.COURT_LENGTH_M,
                                 "origin": "net x left sideline"},
            "excluded_files": excluded,
            "leakage_check": {
                "metric": "dHash 16x16, Hamming distance in bits of 256",
                "threshold_bits": a.hash_threshold,
                "test_vs_train_min_bits": best,
                "test_images_within_threshold": leaked,
                "test_vs_train_median_bits": float(np.median(per)),
                "valid_vs_train_min_bits": v_best,
                "passed": bool(ok),
            },
            "train": sorted(r["file_name"] for r in f["train"]),
            "valid": sorted(r["file_name"] for r in f["valid"]),
            "test": sorted(r["file_name"] for r in f["test"]),
            "dropped_buffer": sorted(r["file_name"] for r in f["dropped"]),
        }
        with open(os.path.join(outdir, "manifest.json"), "w", encoding="utf-8") as fh:
            json.dump(manifest, fh, indent=1)
        plan_folds.append(manifest)

        print(f"{f['name']}")
        print(f"   train {counts['train']:>4} ({', '.join(f['train_sources'])})   "
              f"valid {counts['valid']:>4} (temporal tail)   "
              f"test {counts['test']:>4} ({f['test_source']})   "
              f"dropped {counts['dropped']}")
        print(f"   leakage: closest test<->train {best} bits, "
              f"median {np.median(per):.0f}, within-threshold {leaked}  "
              f"-> {'PASS' if ok else 'FAIL'}")
        print(f"   valid<->train closest {v_best} bits (expected small: same clip)\n")

        L += [f"## `{f['name']}`\n",
              "| split | images | share | source |", "|---|---:|---:|---|",
              f"| train | {counts['train']} | {100*counts['train']/tot:.0f}% | "
              f"{', '.join(f['train_sources'])} |",
              f"| valid | {counts['valid']} | {100*counts['valid']/tot:.0f}% | "
              f"{', '.join(f['train_sources'])}, temporal tail |",
              f"| **test** | **{counts['test']}** | {100*counts['test']/tot:.0f}% | "
              f"**{f['test_source']}** — held-out source |",
              f"| dropped buffer | {counts['dropped']} | | {a.gap} frames between "
              "train and valid |", "",
              "**Leakage check** (dHash 16x16, Hamming bits of 256):\n", "```",
              f"closest test <-> train/valid pair   {best} bits",
              f"median test -> nearest train        {np.median(per):.0f} bits",
              f"test images within {a.hash_threshold} bits of train    {leaked}",
              f"verdict                             {'PASS' if ok else 'FAIL'}",
              "```", "",
              f"For contrast the shipped split had 221 of 224 val+test images inside "
              f"that threshold.\n",
              f"Validation sits {v_best} bits from training at its closest — small by "
              "design, because it is the same clip. That is why validation selects a "
              "checkpoint and never reports accuracy.\n"]

    final = os.path.join(a.out, "final")
    os.makedirs(final, exist_ok=True)
    with open(os.path.join(final, "split_plan.json"), "w", encoding="utf-8") as fh:
        json.dump({"strategy": "leave-one-source-out",
                   "sources": {s: len(by_src[s]) for s in sources},
                   "excluded": excluded,
                   "all_folds_leakage_free": bool(all_pass),
                   "folds": [{k: v for k, v in m.items()
                              if k not in ("train", "valid", "test",
                                           "dropped_buffer")}
                             for m in plan_folds]}, fh, indent=1)
    with open(os.path.join(final, "split_plan.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(L))

    print(f"all folds leakage-free: {all_pass}")
    print(f"-> {os.path.join(a.out, 'fold_test_on_*/manifest.json')}")
    print(f"-> {os.path.join(final, 'split_plan.md')}")


if __name__ == "__main__":
    main()
