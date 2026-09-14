"""
Systematic bias analysis — TASK 4.

Measures the SIGNED error (pred - gt) per keypoint on the held-out source of each
fold, and tests whether the residual is a fixed offset, a scale error, or genuine
model error. Pairs with court_coord_test.py, which isolates the same chain without a
model: anything that appears in both is arithmetic, anything that appears only here is
learned behaviour.

Writes:
    <out>/bias/keypoint_bias.json
    <out>/bias/error_vectors.png
"""
from __future__ import annotations

import argparse
import json
import os

import numpy as np

import court_dataset as CD

HERE = os.path.dirname(os.path.abspath(__file__))
FOLDS = {"fold_single_to_double": "fold_test_on_DOUBLE",
         "fold_double_to_single": "fold_test_on_SINGLE"}


def load(bench, folddir):
    p = os.path.join(bench, folddir, "predictions.json")
    if not os.path.exists(p):
        return None
    return json.load(open(p, encoding="utf-8"))["predictions"]


def analyse(preds):
    pred = np.array([p["pred_px"] for p in preds], float)      # (N,4,2)
    gt = np.array([p["gt_px"] for p in preds], float)
    d = pred - gt
    err = np.linalg.norm(d, axis=2)                            # (N,4)

    # exclude catastrophic frames when characterising the OFFSET: a handful of
    # complete failures would swamp a few-pixel systematic shift. They are reported
    # separately rather than hidden.
    good = err.max(axis=1) < 30.0
    out = {"n": int(len(preds)), "n_used_for_offset": int(good.sum()),
           "n_excluded_gt_30px": int((~good).sum()),
           "per_keypoint": {}, "overall": {}}

    for i, name in enumerate(CD.COURT_KEYPOINT_ORDER):
        dx, dy = d[good, i, 0], d[good, i, 1]
        e = err[:, i]
        out["per_keypoint"][name] = {
            "mean_px": float(e.mean()), "median_px": float(np.median(e)),
            "p95_px": float(np.percentile(e, 95)),
            "mean_dx": float(dx.mean()), "median_dx": float(np.median(dx)),
            "std_dx": float(dx.std()),
            "mean_dy": float(dy.mean()), "median_dy": float(np.median(dy)),
            "std_dy": float(dy.std()),
        }
    dxg, dyg = d[good, :, 0].ravel(), d[good, :, 1].ravel()
    out["overall"] = {
        "mean_dx": float(dxg.mean()), "median_dx": float(np.median(dxg)),
        "std_dx": float(dxg.std()),
        "mean_dy": float(dyg.mean()), "median_dy": float(np.median(dyg)),
        "std_dy": float(dyg.std()),
        "mean_error_px": float(err.mean()), "median_error_px": float(np.median(err)),
    }

    # 1. same shift on all four points?
    mdx = np.array([out["per_keypoint"][n]["median_dx"]
                    for n in CD.COURT_KEYPOINT_ORDER])
    mdy = np.array([out["per_keypoint"][n]["median_dy"]
                    for n in CD.COURT_KEYPOINT_ORDER])
    out["tests"] = {
        "shift_consistent_across_keypoints": bool(np.ptp(mdx) < 1.5 and
                                                  np.ptp(mdy) < 1.5),
        "dx_spread_px": float(np.ptp(mdx)), "dy_spread_px": float(np.ptp(mdy)),
        # 2. do far (net) and near (baseline) points differ?
        "far_median_dy": float(np.mean(mdy[:2])),
        "near_median_dy": float(np.mean(mdy[2:])),
        "far_vs_near_dy_gap": float(np.mean(mdy[:2]) - np.mean(mdy[2:])),
    }

    # 3. how much of the error would removing the global offset remove?
    off = np.array([np.median(dxg), np.median(dyg)])
    corrected = np.linalg.norm(d - off, axis=2)
    worst_raw, worst_cor = err.max(axis=1), corrected.max(axis=1)
    out["offset_removal_simulation"] = {
        "offset_px": off.round(4).tolist(),
        "median_error_before": float(np.median(err)),
        "median_error_after": float(np.median(corrected)),
        "all4_within_5px_before": float((worst_raw <= 5).mean()),
        "all4_within_5px_after": float((worst_cor <= 5).mean()),
        "all4_within_2px_after": float((worst_cor <= 2).mean()),
        "note": "simulation only — the real fix is to make the decoder the exact "
                "inverse of the encoder, not to subtract a constant",
    }
    return out, d, err, good


def plot(data, out_png):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    n = len(data)
    fig, axes = plt.subplots(2, n, figsize=(7 * n, 11))
    if n == 1:
        axes = axes.reshape(2, 1)
    for c, (fold, (res, d, err, good)) in enumerate(data.items()):
        # scatter of signed errors, per keypoint
        ax = axes[0, c]
        colours = ["#e6194b", "#3cb44b", "#4363d8", "#f58231"]
        for i, name in enumerate(CD.COURT_KEYPOINT_ORDER):
            ax.scatter(d[good, i, 0], d[good, i, 1], s=6, alpha=0.35,
                       c=colours[i], label=name)
            ax.scatter([res["per_keypoint"][name]["median_dx"]],
                       [res["per_keypoint"][name]["median_dy"]],
                       s=200, marker="X", c=colours[i], edgecolors="k", zorder=5)
        ax.axhline(0, c="k", lw=0.8); ax.axvline(0, c="k", lw=0.8)
        o = res["offset_removal_simulation"]["offset_px"]
        ax.plot(o[0], o[1], "k*", ms=18, zorder=6,
                label=f"global median ({o[0]:+.2f},{o[1]:+.2f})")
        ax.add_patch(plt.Circle((0, 0), 5, fill=False, ls="--", ec="grey"))
        ax.add_patch(plt.Circle((0, 0), 2, fill=False, ls=":", ec="grey"))
        ax.set_xlim(-12, 12); ax.set_ylim(-12, 12); ax.set_aspect("equal")
        ax.set_xlabel("dx = pred_x - gt_x  (px)")
        ax.set_ylabel("dy = pred_y - gt_y  (px)")
        ax.set_title(f"{fold}\nsigned error, X = per-keypoint median\n"
                     f"dashed circles = 2 px and 5 px")
        ax.legend(fontsize=7, loc="upper left")
        ax.grid(alpha=0.25)

        # per-keypoint bars
        ax = axes[1, c]
        x = np.arange(4); w = 0.35
        mdx = [res["per_keypoint"][k]["median_dx"] for k in CD.COURT_KEYPOINT_ORDER]
        mdy = [res["per_keypoint"][k]["median_dy"] for k in CD.COURT_KEYPOINT_ORDER]
        ax.bar(x - w / 2, mdx, w, label="median dx", color="#4363d8")
        ax.bar(x + w / 2, mdy, w, label="median dy", color="#f58231")
        ax.axhline(2.0, c="r", ls="--", lw=1.2, label="stride/2 = 2.0 px")
        ax.axhline(0, c="k", lw=0.8)
        ax.set_xticks(x); ax.set_xticklabels(CD.COURT_KEYPOINT_ORDER, rotation=15)
        ax.set_ylabel("median signed error (px)")
        ax.set_title("Is the shift the same on every corner?")
        ax.legend(fontsize=8); ax.grid(alpha=0.25, axis="y")
    fig.tight_layout()
    fig.savefig(out_png, dpi=130)
    print(f"-> {out_png}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bench", default=os.path.join(HERE, "outputs", "court_benchmark"))
    ap.add_argument("--out", default=os.path.join(
        HERE, "outputs", "court_production_validation"))
    a = ap.parse_args()
    outdir = os.path.join(a.out, "bias"); os.makedirs(outdir, exist_ok=True)

    data, report = {}, {}
    for label, folddir in FOLDS.items():
        preds = load(a.bench, folddir)
        if not preds:
            print(f"{label}: no predictions yet, skipped")
            continue
        res, d, err, good = analyse(preds)
        data[label] = (res, d, err, good)
        report[label] = res

        print(f"\n=== {label}  (n={res['n']}, offset from "
              f"{res['n_used_for_offset']} frames under 30px) ===")
        print(f"{'keypoint':<12} {'med err':>8} {'med dx':>8} {'med dy':>8} "
              f"{'std dx':>8} {'std dy':>8}")
        for k in CD.COURT_KEYPOINT_ORDER:
            v = res["per_keypoint"][k]
            print(f"{k:<12} {v['median_px']:8.2f} {v['median_dx']:+8.2f} "
                  f"{v['median_dy']:+8.2f} {v['std_dx']:8.2f} {v['std_dy']:8.2f}")
        o = res["overall"]
        print(f"{'GLOBAL':<12} {o['median_error_px']:8.2f} {o['median_dx']:+8.2f} "
              f"{o['median_dy']:+8.2f} {o['std_dx']:8.2f} {o['std_dy']:8.2f}")
        t = res["tests"]
        print(f"  same shift on all 4 corners : {t['shift_consistent_across_keypoints']}"
              f"  (dx spread {t['dx_spread_px']:.2f}, dy spread {t['dy_spread_px']:.2f})")
        print(f"  far dy {t['far_median_dy']:+.2f} vs near dy {t['near_median_dy']:+.2f}"
              f"  gap {t['far_vs_near_dy_gap']:+.2f}")
        s = res["offset_removal_simulation"]
        print(f"  removing the offset: median {s['median_error_before']:.2f} -> "
              f"{s['median_error_after']:.2f} px, "
              f"all-4<5px {100*s['all4_within_5px_before']:.1f}% -> "
              f"{100*s['all4_within_5px_after']:.1f}%")

    if data:
        with open(os.path.join(outdir, "keypoint_bias.json"), "w",
                  encoding="utf-8") as f:
            json.dump(report, f, indent=1)
        plot(data, os.path.join(outdir, "error_vectors.png"))
        print(f"-> {os.path.join(outdir, 'keypoint_bias.json')}")


if __name__ == "__main__":
    main()
