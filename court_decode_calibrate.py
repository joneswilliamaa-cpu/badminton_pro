"""
Select the soft-argmax window on VALIDATION data only — TASK 4/5 follow-up.

The window is a decoder hyper-parameter, so it is chosen the same way a checkpoint is:
on the validation tail of the training clip, never on the held-out source. The held-out
source is then evaluated once with the chosen value.

Reports the ideal-target (model-free) residual alongside the measured validation error,
so the two effects can be told apart: the model-free column is pure arithmetic, the
validation column includes whatever the network actually predicts.

Usage
    python court_decode_calibrate.py [--folds ...] [--windows 2 3 4 5 6]
"""
from __future__ import annotations

import argparse
import json
import os

import numpy as np
import torch

import court_dataset as CD
import court_model as CM
from court_model import CourtHeatmapNet
from court_train_loso import evaluate

HERE = os.path.dirname(os.path.abspath(__file__))


def ideal_residual(window, n=600, size=640, seed=0):
    rng = np.random.default_rng(seed)
    P = rng.uniform(40, size - 40, (n, 2))
    hm, _ = CM.make_targets(P[None], (size // CM.STRIDE, size // CM.STRIDE),
                            CM.STRIDE, CM.TARGET_SIGMA)
    got, _ = CM.decode(torch.from_numpy(hm), window=window)
    return float(np.linalg.norm(got[0] - P, axis=1).mean())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=os.path.join(
        HERE, "dataset", "badminton-court-detection-corner.v6i.coco"))
    ap.add_argument("--bench", default=os.path.join(HERE, "outputs", "court_benchmark"))
    ap.add_argument("--out", default=os.path.join(
        HERE, "outputs", "court_production_validation", "bias"))
    ap.add_argument("--folds", nargs="*",
                    default=["fold_test_on_DOUBLE", "fold_test_on_SINGLE"])
    ap.add_argument("--windows", nargs="*", type=int, default=[2, 3, 4, 5, 6])
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    recs = {r["file_name"]: r for r in CD.load_split(a.data)}
    report = {"windows": a.windows, "model_free_mean_px": {}, "folds": {}}

    print("model-free residual against ideal targets "
          f"(sigma {CM.TARGET_SIGMA}, stride {CM.STRIDE}):")
    for w in a.windows:
        r = ideal_residual(w)
        report["model_free_mean_px"][str(w)] = r
        print(f"   window {w} ({2*w+1}x{2*w+1}) : {r:.4f} px")

    for fold in a.folds:
        folddir = os.path.join(a.bench, fold)
        man = json.load(open(os.path.join(folddir, "manifest.json"), encoding="utf-8"))
        ck = torch.load(os.path.join(folddir, "model", "best.pt"),
                        map_location="cpu", weights_only=True)
        model = CourtHeatmapNet(ck["arch"]).to(device)
        model.load_state_dict(ck["model"]); model.eval()
        va = [recs[n] for n in man["valid"] if n in recs]

        print(f"\n{fold}: selecting on {len(va)} VALIDATION frames "
              f"(held-out source {man['test_source']} untouched)")
        rows = {}
        for w in a.windows:
            errs, _, _ = evaluate(model, va, ck["size"], device, 8, window=w)
            flat = errs.ravel()
            rows[w] = {"median_px": float(np.median(flat)),
                       "mean_px": float(flat.mean()),
                       "p95_px": float(np.percentile(flat, 95)),
                       "all4_within_5px": float((errs.max(axis=1) <= 5).mean())}
            print(f"   window {w}: val median {rows[w]['median_px']:6.3f}px  "
                  f"mean {rows[w]['mean_px']:6.3f}  "
                  f"all4<5px {100*rows[w]['all4_within_5px']:5.1f}%")
        best = min(rows, key=lambda w: rows[w]["median_px"])
        report["folds"][fold] = {"validation_frames": len(va),
                                 "by_window": rows, "selected_window": best,
                                 "selected_on": "validation median pixel error"}
        print(f"   -> selected window {best}")

    sel = [v["selected_window"] for v in report["folds"].values()]
    report["agreed_window"] = int(max(set(sel), key=sel.count)) if sel else None
    report["note"] = ("window chosen on validation only; the held-out source was not "
                      "consulted during selection")
    with open(os.path.join(a.out, "decode_window_calibration.json"), "w",
              encoding="utf-8") as f:
        json.dump(report, f, indent=1)
    print(f"\nagreed window across folds: {report['agreed_window']}")
    print(f"-> {os.path.join(a.out, 'decode_window_calibration.json')}")


if __name__ == "__main__":
    main()
