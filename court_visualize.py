"""
Visual evaluation and failure classification — TASKS 6 and 9.

Renders contact sheets from the stored predictions (never re-inferring, so the pictures
cannot disagree with the metrics) and classifies every failing frame by cause.

Failure classes:
    A correct_court        all 4 within the tight threshold
    B wrong_quadrilateral  geometrically valid quad that is not on the court
    C partial_court        court partly outside the frame
    D occluded_court       a corner hidden by a player or object
    F poor_visibility      transition/dissolve, motion blur, extreme darkness
    G localization_error   right court, corners a few px out
    H geometry_invalid     ordering wrong or self-intersecting

Writes:
    <out>/visualization/{best,worst,random,failures}/*.jpg
    <out>/visualization/failure_classification.json
"""
from __future__ import annotations

import argparse
import json
import os

import cv2
import numpy as np

import court_dataset as CD

HERE = os.path.dirname(os.path.abspath(__file__))
FOLDS = {"fold_single_to_double": "fold_test_on_DOUBLE",
         "fold_double_to_single": "fold_test_on_SINGLE"}
GT_C, PR_C = (90, 255, 120), (60, 90, 255)
TIGHT, LOOSE = 5.0, 20.0


def find(data, fn):
    for sp in ("train", "valid", "test"):
        p = os.path.join(data, sp, fn)
        if os.path.exists(p):
            return p


def sharpness(img):
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    return float(cv2.Laplacian(g, cv2.CV_32F).var())


def classify(p, img):
    """Why did this frame fail? Ordered from most specific to most generic."""
    err = np.array(p["per_keypoint_error_px"])
    gt = np.array(p["gt_px"]); pr = np.array(p["pred_px"])
    H, W = img.shape[:2]
    if err.max() <= TIGHT:
        return "A_correct_court"
    if not p["quad_valid"]:
        d = p["quad_detail"]
        if not d["order_ok"] or not d["convex"]:
            return "H_geometry_invalid"
    # centroid far from the true court -> locked onto something else entirely
    if np.linalg.norm(pr.mean(0) - gt.mean(0)) > 0.25 * max(W, H):
        return "B_wrong_quadrilateral"
    if ((gt[:, 0] < 2) | (gt[:, 0] > W - 2) | (gt[:, 1] < 2) |
            (gt[:, 1] > H - 2)).any():
        return "C_partial_court"
    if sharpness(img) < 250:
        return "F_poor_visibility"
    if err.max() > LOOSE:
        return "D_occluded_or_ambiguous"
    return "G_localization_error"


def panel(path, p, cell=420):
    img = cv2.imread(path)
    if img is None:
        return None, None
    cls = classify(p, img)
    d = img.copy()
    gt = np.asarray(p["gt_px"], float)
    pr = np.asarray(p["pred_px"], float)
    err = np.asarray(p["per_keypoint_error_px"], float)
    conf = np.asarray(p["confidence"], float)

    for arr, col, th in ((gt, GT_C, 2), (pr, PR_C, 2)):
        q = np.round(arr).astype(int)
        for i in range(4):
            cv2.line(d, tuple(q[i]), tuple(q[(i + 1) % 4]), col, th, cv2.LINE_AA)
    for i in range(4):
        g = tuple(np.round(gt[i]).astype(int))
        q = tuple(np.round(pr[i]).astype(int))
        cv2.circle(d, g, 5, GT_C, -1, cv2.LINE_AA)
        cv2.circle(d, q, 5, PR_C, -1, cv2.LINE_AA)
        cv2.arrowedLine(d, g, q, (255, 255, 255), 1, cv2.LINE_AA, tipLength=0.3)
        cv2.putText(d, f"{i} {err[i]:.1f}px c{conf[i]:.2f}",
                    (q[0] + 7, q[1] - 7), cv2.FONT_HERSHEY_SIMPLEX, 0.42,
                    (255, 255, 255), 1, cv2.LINE_AA)
    cv2.rectangle(d, (0, 0), (d.shape[1], 46), (18, 18, 18), -1)
    cv2.putText(d, f"{p['file_name'][:34]}  max {err.max():.1f}px  med "
                   f"{np.median(err):.1f}px", (6, 17),
                cv2.FONT_HERSHEY_SIMPLEX, 0.44, (255, 255, 255), 1, cv2.LINE_AA)
    cv2.putText(d, f"{cls}   green=GT  red=pred   quad_valid={p['quad_valid']}",
                (6, 37), cv2.FONT_HERSHEY_SIMPLEX, 0.42,
                (90, 255, 120) if cls == "A_correct_court" else (80, 160, 255), 1,
                cv2.LINE_AA)
    h, w = d.shape[:2]
    s = cell / max(h, w)
    return cv2.resize(d, (int(w * s), int(h * s))), cls


def sheet(paths, preds, out, cols=5, cell=420):
    cells = []
    for path, p in zip(paths, preds):
        c, _ = panel(path, p, cell)
        if c is not None:
            cells.append(c)
    if not cells:
        return 0
    hgt = max(c.shape[0] for c in cells); wid = max(c.shape[1] for c in cells)
    rows = int(np.ceil(len(cells) / cols))
    canvas = np.full((rows * hgt, cols * wid, 3), 12, np.uint8)
    for i, c in enumerate(cells):
        r, q = divmod(i, cols)
        canvas[r * hgt:r * hgt + c.shape[0], q * wid:q * wid + c.shape[1]] = c
    cv2.imwrite(out, canvas)
    return len(cells)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=os.path.join(
        HERE, "dataset", "badminton-court-detection-corner.v6i.coco"))
    ap.add_argument("--bench", default=os.path.join(HERE, "outputs", "court_benchmark"))
    ap.add_argument("--out", default=os.path.join(
        HERE, "outputs", "court_production_validation", "visualization"))
    a = ap.parse_args()

    summary = {}
    for label, folddir in FOLDS.items():
        pf = os.path.join(a.bench, folddir, "predictions.json")
        if not os.path.exists(pf):
            continue
        preds = json.load(open(pf, encoding="utf-8"))["predictions"]
        for p in preds:
            p["_max"] = float(np.max(p["per_keypoint_error_px"]))
        order = sorted(preds, key=lambda p: p["_max"])
        out = os.path.join(a.out, label)
        for sub in ("best", "worst", "random", "failures"):
            os.makedirs(os.path.join(out, sub), exist_ok=True)

        rng = np.random.default_rng(7)
        groups = {
            "best/best_20.jpg": order[:20],
            "worst/worst_20.jpg": order[-20:][::-1],
            "random/random_50.jpg": [preds[i] for i in
                                     rng.choice(len(preds), min(50, len(preds)),
                                                replace=False)],
            "failures/all4_over_5px.jpg": [p for p in order if p["_max"] > TIGHT][:20],
            "failures/all4_within_10px.jpg": [p for p in order if p["_max"] <= 10][:20],
            "failures/largest_offset.jpg": sorted(
                preds, key=lambda p: -abs(np.mean(np.array(p["pred_px"])[:, 1] -
                                                  np.array(p["gt_px"])[:, 1])))[:20],
        }
        counts = {}
        for name, sel in groups.items():
            paths = [find(a.data, p["file_name"]) for p in sel]
            keep = [(pt, p) for pt, p in zip(paths, sel) if pt]
            if keep:
                counts[name] = sheet([k[0] for k in keep], [k[1] for k in keep],
                                     os.path.join(out, name))

        # classify every frame
        cls_counts, examples = {}, {}
        for p in preds:
            pt = find(a.data, p["file_name"])
            if not pt:
                continue
            img = cv2.imread(pt)
            if img is None:
                continue
            c = classify(p, img)
            cls_counts[c] = cls_counts.get(c, 0) + 1
            examples.setdefault(c, []).append(
                {"file_name": p["file_name"], "max_error_px": round(p["_max"], 2),
                 "quad_valid": p["quad_valid"],
                 "confidence": [round(x, 3) for x in p["confidence"]]})
        for c, items in examples.items():
            sel = sorted(items, key=lambda z: -z["max_error_px"])[:20]
            paths, ps = [], []
            for it in sel:
                pt = find(a.data, it["file_name"])
                pp = next(x for x in preds if x["file_name"] == it["file_name"])
                if pt:
                    paths.append(pt); ps.append(pp)
            if paths:
                sheet(paths, ps, os.path.join(out, "failures", f"class_{c}.jpg"))

        n = sum(cls_counts.values())
        summary[label] = {
            "n": n,
            "classes": {k: {"count": v, "pct": round(100 * v / n, 2)}
                        for k, v in sorted(cls_counts.items())},
            "examples": {k: v[:5] for k, v in examples.items()},
            "sheets": counts,
        }
        print(f"\n{label}  ({n} test frames)")
        for k, v in sorted(cls_counts.items()):
            print(f"   {k:<26} {v:>4}  {100*v/n:5.1f}%")

    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "failure_classification.json"), "w",
              encoding="utf-8") as f:
        json.dump(summary, f, indent=1)
    print(f"\n-> {os.path.join(a.out, 'failure_classification.json')}")


if __name__ == "__main__":
    main()
