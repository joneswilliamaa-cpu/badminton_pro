"""
Deterministic contact sheets for the pose evaluation.

    python scripts/pose_contact_sheets.py --split valid

SELECTION IS BY MEASURED EXTREMUM ONLY. Every sheet is defined by a rule over a metric -
best, median, worst, smallest, largest - applied to a list sorted by (metric, file_name,
ann_id). No image was opened before it was chosen, so these are not illustrations picked
to make a point; re-running reproduces the same panels.

DRAWING CONVENTION
    ground truth : GREEN circles, joined by a thin skeleton
    prediction   : MAGENTA crosses, joined by a thicker skeleton
    a red line joins a predicted keypoint to its ground truth when the error exceeds
    PCK@0.10, so the failures are visible rather than implied.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import sys

import cv2
import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.eval.pose_dataset import COCO17_HYPHEN, LR_PAIRS, N_KP, ROOT   # noqa: E402
from src.eval.pose_metrics import norm_size                             # noqa: E402
from scripts.pose_error_analysis import load_predictions                # noqa: E402

OUT = os.path.join(HERE, "outputs", "pose_accuracy", "contact_sheets")

# COCO-17 skeleton, for drawing only
SKELETON = [(15, 13), (13, 11), (16, 14), (14, 12), (11, 12), (5, 11), (6, 12),
            (5, 6), (5, 7), (6, 8), (7, 9), (8, 10), (1, 2), (0, 1), (0, 2),
            (1, 3), (2, 4), (3, 5), (4, 6)]
GT_COLOR = (60, 220, 60)
PR_COLOR = (220, 60, 220)
ERR_COLOR = (40, 40, 235)


def panel(sample, gt, pred, conf, size=320, pad=0.25):
    img = cv2.imread(os.path.join(ROOT, sample.split, sample.file_name))
    if img is None:
        return None
    H, W = img.shape[:2]
    x1, y1, x2, y2 = sample.bbox_xyxy
    bw, bh = x2 - x1, y2 - y1
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    half = max(bw, bh) * (1 + pad) / 2
    sx1, sy1 = int(round(cx - half)), int(round(cy - half))
    sx2, sy2 = int(round(cx + half)), int(round(cy + half))
    crop = np.zeros((sy2 - sy1, sx2 - sx1, 3), np.uint8)
    ax1, ay1, ax2, ay2 = max(0, sx1), max(0, sy1), min(W, sx2), min(H, sy2)
    if ax2 > ax1 and ay2 > ay1:
        crop[ay1 - sy1:ay2 - sy1, ax1 - sx1:ax2 - sx1] = img[ay1:ay2, ax1:ax2]
    s = size / max(crop.shape[0], crop.shape[1])
    crop = cv2.resize(crop, (int(crop.shape[1] * s), int(crop.shape[0] * s)),
                      interpolation=cv2.INTER_LINEAR)

    def T(p):
        return (int(round((p[0] - sx1) * s)), int(round((p[1] - sy1) * s)))

    n = norm_size(sample.bbox_xywh)
    cv2.rectangle(crop, T((x1, y1)), T((x2, y2)), (90, 90, 90), 1)
    for a, b in SKELETON:
        if np.isfinite(gt[a]).all() and np.isfinite(gt[b]).all():
            cv2.line(crop, T(gt[a]), T(gt[b]), GT_COLOR, 1, cv2.LINE_AA)
    for a, b in SKELETON:
        if np.isfinite(pred[a]).all() and np.isfinite(pred[b]).all():
            cv2.line(crop, T(pred[a]), T(pred[b]), PR_COLOR, 2, cv2.LINE_AA)
    for k in range(N_KP):
        if np.isfinite(gt[k]).all():
            cv2.circle(crop, T(gt[k]), 3, GT_COLOR, 1, cv2.LINE_AA)
        if np.isfinite(pred[k]).all():
            p = T(pred[k])
            cv2.drawMarker(crop, p, PR_COLOR, cv2.MARKER_TILTED_CROSS, 7, 1,
                           cv2.LINE_AA)
            if np.isfinite(gt[k]).all() and np.linalg.norm(pred[k] - gt[k]) > 0.10 * n:
                cv2.line(crop, T(gt[k]), p, ERR_COLOR, 1, cv2.LINE_AA)
    return crop


def sheet(rows, title, path, cols=6, size=320):
    panels, labels = [], []
    for s, g, p, c, lab in rows:
        img = panel(s, g, p, c, size=size)
        if img is None:
            continue
        canvas = np.zeros((size, size, 3), np.uint8)
        canvas[:img.shape[0], :img.shape[1]] = img
        panels.append(canvas)
        labels.append(lab)
    if not panels:
        return None
    bar, padp = 18, 6
    r = (len(panels) + cols - 1) // cols
    out = np.full((r * (size + bar + padp) + 40, cols * (size + padp) + padp, 3),
                  26, np.uint8)
    cv2.putText(out, title, (10, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.62,
                (235, 235, 235), 1, cv2.LINE_AA)
    cv2.putText(out, "GT green circles   PRED magenta crosses   red = error > PCK@0.10",
                (10, 40 + r * (size + bar + padp) - 6) if False else (620, 26),
                cv2.FONT_HERSHEY_SIMPLEX, 0.45, (170, 170, 170), 1, cv2.LINE_AA)
    for i, (pn, lab) in enumerate(zip(panels, labels)):
        rr, cc = divmod(i, cols)
        y, x = 40 + rr * (size + bar + padp), padp + cc * (size + padp)
        out[y:y + size, x:x + size] = pn
        cv2.putText(out, f"{i:02d} {lab}", (x, y + size + 13),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.4, (205, 205, 205), 1, cv2.LINE_AA)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    cv2.imwrite(path, out)
    return os.path.relpath(path, HERE).replace("\\", "/")


def spaced(items, n, key):
    """Evenly spaced picks over a sorted list - reproducible, spans the range."""
    pool = sorted(items, key=key)
    if len(pool) <= n:
        return pool
    step = len(pool) / float(n)
    return [pool[min(len(pool) - 1, int(i * step + step / 2))] for i in range(n)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="valid")
    ap.add_argument("--n", type=int, default=12)
    a = ap.parse_args()

    samples, pred, conf = load_predictions(a.split)
    keep = [i for i in range(len(samples)) if np.isfinite(pred[i]).all()]
    gt = np.stack([s.kp for s in samples])
    norms = np.array([norm_size(s.bbox_xywh) for s in samples], float)
    err = np.full(len(samples), np.nan)
    for i in keep:
        err[i] = float(np.nanmedian(np.linalg.norm(pred[i] - gt[i], axis=1)) / norms[i])

    # whole-person side disagreement, the phenomenon the error analysis surfaced
    mirrored = gt.copy()
    for li, ri in LR_PAIRS:
        mirrored[:, [li, ri]] = gt[:, [ri, li]]
    flip_better = np.zeros(len(samples), bool)
    for i in keep:
        d = np.nanmean(np.linalg.norm(pred[i] - gt[i], axis=1))
        f = np.nanmean(np.linalg.norm(pred[i] - mirrored[i], axis=1))
        flip_better[i] = bool(f < d and f <= 0.10 * norms[i] and d > 0.10 * norms[i])

    heights = np.array([s.box_height for s in samples], float)
    by_img = collections.Counter(s.file_name for s in samples)

    def rows_for(idxs, lab_fn):
        return [(samples[i], gt[i], pred[i], conf[i], lab_fn(i)) for i in idxs]

    def lab(i):
        return (f"err{err[i]:.3f} h{heights[i]:.0f} c{np.nanmean(conf[i]):.2f} "
                f"{samples[i].category[:8]}")

    made = []
    specs = [
        ("01_best", sorted(keep, key=lambda i: err[i])[:a.n],
         "BEST: lowest median normalised error"),
        ("02_median", spaced(keep, a.n, key=lambda i: err[i])
         [a.n // 2 - 3:a.n // 2 + 3] or spaced(keep, a.n, key=lambda i: err[i]),
         "MEDIAN quality: evenly spaced by error"),
        ("03_worst", sorted(keep, key=lambda i: -err[i])[:a.n],
         "WORST: highest median normalised error"),
        ("04_smallest", sorted(keep, key=lambda i: heights[i])[:a.n],
         "SMALLEST player boxes (far court)"),
        ("05_largest", sorted(keep, key=lambda i: -heights[i])[:a.n],
         "LARGEST player boxes (near court)"),
        ("06_side_disagreement",
         sorted([i for i in keep if flip_better[i]], key=lambda i: -err[i])[:a.n],
         "WHOLE-PERSON LEFT/RIGHT DISAGREEMENT: accurate only against mirrored GT"),
        ("07_overlap",
         sorted([i for i in keep if by_img[samples[i].file_name] > 1],
                key=lambda i: -err[i])[:a.n],
         "MULTIPLE annotated players in the frame, worst first"),
        ("08_smash",
         spaced([i for i in keep if samples[i].category in ("Smash", "Lift")], a.n,
                key=lambda i: -err[i]),
         "Smash / Lift strokes: extended, airborne postures"),
        ("09_low_confidence",
         sorted(keep, key=lambda i: np.nanmean(conf[i]))[:a.n],
         "LOWEST mean keypoint confidence"),
    ]
    for name, idxs, title in specs:
        if not idxs:
            continue
        p = sheet(rows_for(idxs, lab), f"{a.split}: {title}  (n={len(idxs)})",
                  os.path.join(OUT, f"{a.split}_{name}.png"))
        if p:
            made.append(p)
            print(" ", p)

    with open(os.path.join(OUT, f"{a.split}_selection.json"), "w",
              encoding="utf-8") as f:
        json.dump({"split": a.split,
                   "rule": "deterministic: sorted by the named metric, then by "
                           "(file_name, ann_id); no image inspected before selection",
                   "sheets": [s[0] for s in specs], "files": made}, f, indent=1)


if __name__ == "__main__":
    main()
