"""
Is a test video the source of the training frames?

The dataset ships Roboflow-renamed 640x640 crops with no provenance, so the only way to
know whether an "unseen" video is actually the clip the training frames were cut from
is to compare pixels. Frames are sampled from the video, resized the same way the
dataset was, hashed, and matched against the training images' hashes from the audit.

A low distance means the model has already seen that footage and any result on it is
memorisation, not generalisation.

Usage
    python court_video_leakage.py VIDEO [VIDEO ...] [--fold fold_test_on_DOUBLE]
                                  [--samples 60] [--threshold 24]
"""
from __future__ import annotations

import argparse
import json
import os

import cv2
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))


def dhash_bits(pil_img, size=16):
    g = np.asarray(pil_img.convert("L").resize((size + 1, size)), dtype=np.int16)
    return (g[:, 1:] > g[:, :-1]).flatten().astype(np.uint8)


def unpack(hex_str):
    return np.unpackbits(np.frombuffer(bytes.fromhex(hex_str), dtype=np.uint8))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("videos", nargs="+")
    ap.add_argument("--audit", default=os.path.join(
        HERE, "outputs", "court_benchmark", "court_dataset_audit.json"))
    ap.add_argument("--bench", default=os.path.join(HERE, "outputs", "court_benchmark"))
    ap.add_argument("--folds", nargs="*",
                    default=["fold_test_on_DOUBLE", "fold_test_on_SINGLE"])
    ap.add_argument("--samples", type=int, default=60)
    ap.add_argument("--threshold", type=int, default=24)
    ap.add_argument("--out", default=os.path.join(
        HERE, "outputs", "court_production_validation", "video_tests",
        "leakage_check.json"))
    a = ap.parse_args()

    audit = {r["file_name"]: r for r in
             json.load(open(a.audit, encoding="utf-8"))["images"]}
    pools = {}
    for fold in a.folds:
        man = json.load(open(os.path.join(a.bench, fold, "manifest.json"),
                             encoding="utf-8"))
        names = man["train"] + man["valid"]
        bits = np.array([unpack(audit[n]["dhash_hex"]) for n in names
                         if n in audit and "dhash_hex" in audit[n]], dtype=np.uint8)
        pools[fold] = {"names": names, "bits": bits,
                       "source": ", ".join(man["train_sources"])}

    report = {}
    for v in a.videos:
        cap = cv2.VideoCapture(v)
        if not cap.isOpened():
            print(f"cannot open {v}")
            continue
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        picks = np.linspace(0, max(total - 1, 0), a.samples).astype(int)
        vb = []
        for p in picks:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(p))
            ok, f = cap.read()
            if not ok:
                continue
            # match the dataset's own preprocessing: square resize to 640
            im = cv2.resize(f, (640, 640), interpolation=cv2.INTER_AREA)
            vb.append(dhash_bits(Image.fromarray(cv2.cvtColor(im, cv2.COLOR_BGR2RGB))))
        cap.release()
        if not vb:
            continue
        vb = np.array(vb, dtype=np.uint8)

        name = os.path.basename(v)
        report[name] = {"frames_sampled": len(vb), "folds": {}}
        print(f"\n{name}  ({len(vb)} frames sampled)")
        for fold, pool in pools.items():
            if not len(pool["bits"]):
                continue
            d = (vb[:, None, :] != pool["bits"][None, :, :]).sum(2)
            per = d.min(axis=1)
            hit = int((per <= a.threshold).sum())
            report[name]["folds"][fold] = {
                "train_source": pool["source"],
                "train_images": int(len(pool["bits"])),
                "min_distance_bits": int(per.min()),
                "median_distance_bits": float(np.median(per)),
                "frames_within_threshold": hit,
                "pct_frames_leaked": round(100.0 * hit / len(vb), 2),
                "leaked": bool(hit > 0),
            }
            r = report[name]["folds"][fold]
            flag = "  <-- LEAKED" if r["leaked"] else ""
            print(f"   vs {fold} (train {pool['source']}): "
                  f"closest {r['min_distance_bits']} bits, median "
                  f"{r['median_distance_bits']:.0f}, "
                  f"{r['pct_frames_leaked']:.0f}% of frames within "
                  f"{a.threshold} bits{flag}")

    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump({"threshold_bits": a.threshold, "videos": report}, f, indent=1)
    print(f"\n-> {a.out}")


if __name__ == "__main__":
    main()
