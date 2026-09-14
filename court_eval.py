"""
Evaluate an existing checkpoint on its fold's held-out source. No training.

Exists so a decoder fix can be measured against the SAME weights that were already
trained, which is the only way to separate an arithmetic error from a learning one:
if the numbers move and the weights did not, the error was never in the model.

Usage
    python court_eval.py --fold fold_test_on_DOUBLE [--split test] [--tag fixed]
"""
from __future__ import annotations

import argparse
import json
import os

import numpy as np
import torch

import court_dataset as CD
from court_model import CourtHeatmapNet
from court_train_loso import evaluate, summarise

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fold", required=True)
    ap.add_argument("--data", default=os.path.join(
        HERE, "dataset", "badminton-court-detection-corner.v6i.coco"))
    ap.add_argument("--bench", default=os.path.join(HERE, "outputs", "court_benchmark"))
    ap.add_argument("--split", default="test", choices=["test", "valid", "train"])
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--tag", default="", help="suffix for the output files")
    a = ap.parse_args()

    folddir = os.path.join(a.bench, a.fold)
    man = json.load(open(os.path.join(folddir, "manifest.json"), encoding="utf-8"))
    ckpt = os.path.join(folddir, "model", "best.pt")
    ck = torch.load(ckpt, map_location="cpu", weights_only=True)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = CourtHeatmapNet(ck["arch"]).to(device)
    model.load_state_dict(ck["model"]); model.eval()

    recs = {r["file_name"]: r for r in CD.load_split(a.data)}
    items = [recs[n] for n in man[a.split] if n in recs]
    print(f"{a.fold}  checkpoint epoch {ck['epoch']} (val median "
          f"{ck['val_median_px']:.2f}px)  arch {ck['arch']}  size {ck['size']}")
    print(f"evaluating split '{a.split}': {len(items)} images "
          f"(source {man['test_source'] if a.split=='test' else 'train clip'})\n")

    errs, confs, preds = evaluate(model, items, ck["size"], device, a.batch,
                                  want_preds=True)
    # the validation confidence floor is needed to describe low-confidence keypoints;
    # recompute it here rather than trusting a value stored during training
    v_items = [recs[n] for n in man["valid"] if n in recs]
    _, v_conf, _ = evaluate(model, v_items, ck["size"], device, a.batch)
    thr = float(np.percentile(v_conf, 1))

    m = summarise(errs, confs, preds, thr)
    m.update({"fold": a.fold, "split": a.split, "test_source": man["test_source"],
              "train_sources": man["train_sources"], "counts": man["counts"],
              "checkpoint": {"path": os.path.relpath(ckpt, HERE),
                             "epoch": int(ck["epoch"]),
                             "val_median_px": float(ck["val_median_px"]),
                             "arch": ck["arch"], "input_size": int(ck["size"])},
              "decoder": "soft-argmax, x = cx * stride (exact inverse of encoder)",
              "court_template_m": {"width": CD.COURT_WIDTH_M,
                                   "length": CD.COURT_LENGTH_M,
                                   "origin": "net x left sideline"}})

    suf = f"_{a.tag}" if a.tag else ""
    mp = os.path.join(folddir, f"metrics{suf}.json")
    pp = os.path.join(folddir, f"predictions{suf}.json")
    with open(mp, "w", encoding="utf-8") as f:
        json.dump(m, f, indent=1)
    with open(pp, "w", encoding="utf-8") as f:
        json.dump({"fold": a.fold, "test_source": man["test_source"],
                   "keypoint_order": CD.COURT_KEYPOINT_ORDER,
                   "predictions": preds}, f, indent=1)

    o = m["overall"]
    print(f"median {o['median_px']:.2f}px  mean {o['mean_px']:.2f}px  "
          f"p90 {o['p90_px']:.2f}  p95 {o['p95_px']:.2f}  max {o['max_px']:.1f}")
    print("all-4 within: " + "  ".join(f"{k} {100*v:5.1f}%"
                                       for k, v in m["all4_within"].items()))
    for k, v in m["per_keypoint"].items():
        print(f"  {k:<11} med {v['median_px']:6.2f}  mean {v['mean_px']:6.2f}  "
              f"p95 {v['p95_px']:6.2f}  conf {v['median_confidence']:.3f}")
    if "geometry" in m:
        g = m["geometry"]
        print(f"valid quads {g['valid_quadrilaterals']}/{m['n_images']} "
              f"({100*g['valid_fraction']:.1f}%)")
    if "homography" in m:
        h = m["homography"]
        print(f"court error median {h['court_error_cm_median']:.2f} cm  "
              f"p95 {h['court_error_cm_p95']:.2f} cm")
    print(f"\n-> {mp}")


if __name__ == "__main__":
    main()
