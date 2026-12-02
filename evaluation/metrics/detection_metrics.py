"""
Detection metrics.

`match_at_threshold` gives precision / recall / F1 / false positives / false negatives /
duplicates at one confidence threshold (greedy, highest confidence first, IoU >= iou_min).
`coco_ap` gives AP@50 and AP@[.50:.95] with the reference pycocotools implementation, so the
numbers are comparable with published COCO-style figures.

Boxes are [x1, y1, x2, y2] in pixels.
"""
from __future__ import annotations

import contextlib
import io
from typing import Dict, List, Sequence


def iou(a: Sequence[float], b: Sequence[float]) -> float:
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def match_at_threshold(gts: Dict[str, List[Sequence[float]]],
                       dets: Dict[str, List[Dict]], conf_min: float,
                       iou_min: float = 0.5) -> Dict[str, float]:
    """gts: image -> list of boxes; dets: image -> list of {box, score}.

    A detection that overlaps an ALREADY-matched ground truth at IoU >= iou_min is counted as a
    duplicate (and as a false positive), so duplicate boxes are visible rather than hidden in FP.
    """
    tp = fp = fn = dup = 0
    for img in set(gts) | set(dets):
        g = list(gts.get(img, []))
        d = sorted((x for x in dets.get(img, []) if x["score"] >= conf_min),
                   key=lambda x: -x["score"])
        used = [False] * len(g)
        for x in d:
            best, bi = 0.0, -1
            dup_hit = False
            for i, gb in enumerate(g):
                v = iou(x["box"], gb)
                if v >= iou_min and used[i]:
                    dup_hit = True
                if not used[i] and v > best:
                    best, bi = v, i
            if bi >= 0 and best >= iou_min:
                used[bi] = True
                tp += 1
            else:
                fp += 1
                dup += int(dup_hit)
        fn += used.count(False)
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    f1 = (2 * p * r / (p + r)) if p and r else (0.0 if p is not None and r is not None else None)
    return {"tp": tp, "fp": fp, "fn": fn, "duplicates": dup, "precision": p, "recall": r,
            "f1": f1, "conf_min": conf_min, "iou_min": iou_min}


def coco_ap(gts: Dict[str, List[Sequence[float]]], dets: Dict[str, List[Dict]],
            category: str = "object") -> Dict[str, float]:
    """AP@50 and AP@[.50:.95] (pycocotools, one category, maxDets 100)."""
    from pycocotools.coco import COCO
    from pycocotools.cocoeval import COCOeval
    images = sorted(set(gts) | set(dets))
    img_id = {n: i + 1 for i, n in enumerate(images)}
    anns, k = [], 1
    for n in images:
        for b in gts.get(n, []):
            w, h = b[2] - b[0], b[3] - b[1]
            anns.append({"id": k, "image_id": img_id[n], "category_id": 1,
                         "bbox": [b[0], b[1], w, h], "area": w * h, "iscrowd": 0})
            k += 1
    if not anns:
        return {"AP50": None, "AP50_95": None, "note": "no ground truth"}
    gt = COCO()
    gt.dataset = {"images": [{"id": i} for i in img_id.values()], "annotations": anns,
                  "categories": [{"id": 1, "name": category}]}
    with contextlib.redirect_stdout(io.StringIO()):
        gt.createIndex()
    res = [{"image_id": img_id[n], "category_id": 1,
            "bbox": [d["box"][0], d["box"][1], d["box"][2] - d["box"][0],
                     d["box"][3] - d["box"][1]], "score": float(d["score"])}
           for n in images for d in dets.get(n, [])]
    if not res:
        return {"AP50": 0.0, "AP50_95": 0.0}
    with contextlib.redirect_stdout(io.StringIO()):
        dt = gt.loadRes(res)
        ev = COCOeval(gt, dt, "bbox")
        ev.evaluate()
        ev.accumulate()
        ev.summarize()
    s = ev.stats
    return {"AP50_95": round(float(s[0]), 4), "AP50": round(float(s[1]), 4),
            "AP75": round(float(s[2]), 4), "AP_small": round(float(s[3]), 4),
            "AP_medium": round(float(s[4]), 4), "AP_large": round(float(s[5]), 4),
            "AR100": round(float(s[8]), 4)}
