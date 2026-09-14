"""
Contact sheets from the audit record, so the scene structure can be seen rather than
inferred from statistics.

Writes:
    <out>/scenes_overview.jpg      one representative image per perceptual scene
    <out>/scene_<n>_samples.jpg    spread of frames within each large scene
    <out>/unannotated_samples.jpg  what the images with no court annotation contain

Usage:
    python court_contact_sheet.py [--audit FILE] [--data DIR] [--out DIR]
"""
from __future__ import annotations

import argparse
import collections
import json
import os

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
CELL = 320


def find(data, fname):
    for sp in ("train", "valid", "test"):
        p = os.path.join(data, sp, fname)
        if os.path.exists(p):
            return p
    return None


def cell(path, label, kps=None, sub=""):
    im = cv2.imread(path)
    if im is None:
        im = np.zeros((CELL, CELL, 3), np.uint8)
    h, w = im.shape[:2]
    s = CELL / max(h, w)
    im = cv2.resize(im, (int(w * s), int(h * s)))
    canvas = np.full((CELL, CELL, 3), 24, np.uint8)
    y0, x0 = (CELL - im.shape[0]) // 2, (CELL - im.shape[1]) // 2
    canvas[y0:y0 + im.shape[0], x0:x0 + im.shape[1]] = im
    if kps:
        p = (np.asarray(kps, np.float64) * s).astype(int) + [x0, y0]
        for i in range(4):
            cv2.line(canvas, tuple(p[i]), tuple(p[(i + 1) % 4]), (90, 255, 120), 2,
                     cv2.LINE_AA)
        for i, c in enumerate(p):
            cv2.circle(canvas, tuple(c), 5, (40, 200, 255), -1, cv2.LINE_AA)
            cv2.putText(canvas, str(i), (c[0] + 6, c[1] - 6),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (40, 200, 255), 2, cv2.LINE_AA)
    cv2.rectangle(canvas, (0, 0), (CELL - 1, 26), (18, 18, 18), -1)
    cv2.putText(canvas, label[:44], (6, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                (255, 255, 255), 1, cv2.LINE_AA)
    if sub:
        cv2.rectangle(canvas, (0, CELL - 22), (CELL - 1, CELL), (18, 18, 18), -1)
        cv2.putText(canvas, sub[:46], (6, CELL - 7), cv2.FONT_HERSHEY_SIMPLEX, 0.42,
                    (170, 170, 170), 1, cv2.LINE_AA)
    return canvas


def grid(cells, cols):
    if not cells:
        return None
    rows = int(np.ceil(len(cells) / cols))
    out = np.full((rows * CELL, cols * CELL, 3), 12, np.uint8)
    for i, c in enumerate(cells):
        r, q = divmod(i, cols)
        out[r * CELL:(r + 1) * CELL, q * CELL:(q + 1) * CELL] = c
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--audit", default=os.path.join(
        HERE, "outputs", "court_benchmark", "court_dataset_audit.json"))
    ap.add_argument("--data", default=os.path.join(
        HERE, "dataset", "badminton-court-detection-corner.v6i.coco"))
    ap.add_argument("--out", default=os.path.join(HERE, "outputs", "court_benchmark",
                                                  "dataset_views"))
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    rec = json.load(open(a.audit, encoding="utf-8"))["images"]
    by_scene = collections.defaultdict(list)
    unann = []
    for r in rec:
        if "no_court_annotation" in r.get("issues", []):
            unann.append(r)
        if "scene" in r:
            by_scene[r["scene"]].append(r)

    # one representative per scene, largest scene first
    cells = []
    for sc, rs in sorted(by_scene.items(), key=lambda z: -len(z[1])):
        r = next((x for x in rs if x.get("keypoints")), rs[0])
        p = find(a.data, r["file_name"])
        if not p:
            continue
        ann = "annotated" if r.get("keypoints") else "NO ANNOTATION"
        cells.append(cell(p, f"scene {sc}  n={len(rs)}", r.get("keypoints"),
                          f"{ann}  bright {r.get('brightness',0):.0f}"))
    g = grid(cells, 5)
    if g is not None:
        cv2.imwrite(os.path.join(a.out, "scenes_overview.jpg"), g)
        print(f"-> scenes_overview.jpg  ({len(cells)} scenes)")

    # spread within each big scene
    for sc, rs in sorted(by_scene.items(), key=lambda z: -len(z[1]))[:2]:
        rs = [x for x in rs if x.get("keypoints")]
        if len(rs) < 4:
            continue
        picks = [rs[i] for i in np.linspace(0, len(rs) - 1, 10).astype(int)]
        cells = []
        for r in picks:
            p = find(a.data, r["file_name"])
            if p:
                cells.append(cell(p, f"scene {sc}", r["keypoints"],
                                  f"area {r.get('area_pct',0):.1f}%  "
                                  f"{r['shipped_split']}"))
        g = grid(cells, 5)
        if g is not None:
            cv2.imwrite(os.path.join(a.out, f"scene_{sc}_samples.jpg"), g)
            print(f"-> scene_{sc}_samples.jpg  (scene has {len(rs)} annotated)")

    if unann:
        picks = [unann[i] for i in
                 np.linspace(0, len(unann) - 1, min(10, len(unann))).astype(int)]
        cells = []
        for r in picks:
            p = find(a.data, r["file_name"])
            if p:
                cells.append(cell(p, "no annotation", None,
                                  f"scene {r.get('scene','?')}  {r['shipped_split']}"))
        g = grid(cells, 5)
        if g is not None:
            cv2.imwrite(os.path.join(a.out, "unannotated_samples.jpg"), g)
            print(f"-> unannotated_samples.jpg  ({len(unann)} total unannotated)")


if __name__ == "__main__":
    main()
