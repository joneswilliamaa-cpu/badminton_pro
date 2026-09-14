"""
STEP 9 - side-by-side 0.35 vs 0.55 visualisation on deterministically sampled frames.

FRAME SELECTION IS DECLARED AND REPRODUCIBLE
    Five fixed positions across the timeline (start, quarter, middle, three-quarter, end)
    PLUS automatically selected frames of three kinds, chosen by measured score, never by
    eye:
        highest-confidence shuttle detection
        lowest-confidence shuttle detection that survives 0.55
        a detection that exists at 0.35 and is REMOVED at 0.55
        a frame with no detection at either threshold
    Nothing is cherry-picked.

WHAT THE COLOURS MEAN - AND WHAT THEY DO NOT
    green   detection retained at 0.55
    red     detection present at 0.35 and REMOVED at 0.55
    A red box is NOT labelled a false positive. Whether a removed detection was a false
    positive requires ground truth or manual verification; the panel states the score and
    leaves the verdict to the reviewer.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import cv2
import numpy as np
import torch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from pipeline import as_list, nms, tile_origins, unpack        # noqa: E402
from src.components.rfdetr_backend import load_rfdetr          # noqa: E402
from src.config_validation import PREVIOUS_SHUTTLE_THRESHOLD   # noqa: E402

OUT = os.path.join(HERE, "outputs", "shuttle_threshold_055_validation")
NET, TILE, OVERLAP = 640, 256, 64
AXIS = tile_origins(NET, TILE, OVERLAP)
ORIGINS = [(ox, oy) for oy in AXIS for ox in AXIS]
LOW, HIGH = PREVIOUS_SHUTTLE_THRESHOLD, 0.55
KEEP_C, DROP_C = (110, 240, 120), (60, 60, 255)


def shuttle_raw(model, frame_bgr, floor=0.01):
    """All candidate boxes above a low floor, in SOURCE pixels, before thresholding."""
    H, W = frame_bgr.shape[:2]
    small = cv2.cvtColor(cv2.resize(frame_bgr, (NET, NET), interpolation=cv2.INTER_AREA),
                         cv2.COLOR_BGR2RGB)
    dets = as_list(model.predict([small[oy:oy + TILE, ox:ox + TILE]
                                  for ox, oy in ORIGINS], threshold=floor))
    bb, ss = [], []
    for k, (ox, oy) in enumerate(ORIGINS):
        if k >= len(dets):
            break
        b, s = unpack(dets[k])
        for (x1, y1, x2, y2), c in zip(b, s):
            bb.append([x1 + ox, y1 + oy, x2 + ox, y2 + oy]); ss.append(float(c))
    sx, sy = W / NET, H / NET
    return [[b[0] * sx, b[1] * sy, b[2] * sx, b[3] * sy] for b in bb], ss


def at(bb, ss, thr):
    """Production behaviour: filter by threshold, then NMS."""
    idx = [i for i, s in enumerate(ss) if s >= thr]
    b = [bb[i] for i in idx]; s = [ss[i] for i in idx]
    if not b:
        return [], []
    k = nms(b, s, 0.45)
    return [b[i] for i in k], [s[i] for i in k]


def panel(frame, kept, dropped, title, sub):
    img = frame.copy()
    H, W = img.shape[:2]
    for (b, s) in dropped:
        x1, y1, x2, y2 = [int(round(v)) for v in b]
        cv2.rectangle(img, (x1 - 6, y1 - 6), (x2 + 6, y2 + 6), DROP_C, 2)
        cv2.putText(img, f"{s:.2f} REMOVED", (x1 - 6, max(14, y1 - 12)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, DROP_C, 2, cv2.LINE_AA)
    for (b, s) in kept:
        x1, y1, x2, y2 = [int(round(v)) for v in b]
        cv2.rectangle(img, (x1 - 6, y1 - 6), (x2 + 6, y2 + 6), KEEP_C, 2)
        cv2.putText(img, f"{s:.2f} KEPT", (x1 - 6, max(14, y1 - 12)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, KEEP_C, 2, cv2.LINE_AA)
    cv2.rectangle(img, (0, 0), (W, 46), (0, 0, 0), -1)
    cv2.putText(img, title, (8, 19), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                (255, 255, 255), 2, cv2.LINE_AA)
    cv2.putText(img, sub, (8, 39), cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                (200, 215, 255), 1, cv2.LINE_AA)
    return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--seconds", type=float, default=0.0)
    a = ap.parse_args()
    d = os.path.join(OUT, "visualizations")
    os.makedirs(d, exist_ok=True)

    cap = cv2.VideoCapture(a.video)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    first = int(a.start * fps)
    span = (int(a.seconds * fps) if a.seconds > 0 else total - first)

    model = load_rfdetr(os.path.join(HERE,
                        "runs/shuttle_medium_1024/checkpoint_best_total.pth"),
                        1024, 10, True, len(ORIGINS))

    # ---- pass 1: score every frame in the span so selection is measured, not visual
    # Seek to the start of the span FIRST. Without this the scan reads from frame 0 while
    # labelling the results `first + i`, and the render pass then seeks to frames that
    # were never scored - the panels stop matching their own selection criteria.
    if first:
        cap.set(cv2.CAP_PROP_POS_FRAMES, first)
    scan = []
    with torch.inference_mode():
        for i in range(span):
            ok, fr = cap.read()
            if not ok:
                break
            bb, ss = shuttle_raw(model, fr)
            kb, ks = at(bb, ss, LOW)
            hb, hs = at(bb, ss, HIGH)
            scan.append({"idx": first + i, "n_low": len(kb), "n_high": len(hb),
                         "max_low": max(ks) if ks else None,
                         "min_high": min(hs) if hs else None})
    cap.release()

    fixed = [("start", 0), ("quarter", len(scan) // 4), ("middle", len(scan) // 2),
             ("three_quarter", 3 * len(scan) // 4), ("end", len(scan) - 1)]
    picks = {}
    for name, k in fixed:
        if 0 <= k < len(scan):
            picks[f"fixed_{name}"] = scan[k]["idx"]
    with_low = [s for s in scan if s["max_low"] is not None]
    if with_low:
        picks["auto_highest_confidence"] = max(
            with_low, key=lambda s: s["max_low"])["idx"]
    surv = [s for s in scan if s["min_high"] is not None]
    if surv:
        picks["auto_lowest_surviving_055"] = min(
            surv, key=lambda s: s["min_high"])["idx"]
    removed = [s for s in scan if s["n_low"] > s["n_high"]]
    if removed:
        picks["auto_detection_removed_by_055"] = max(
            removed, key=lambda s: s["n_low"] - s["n_high"])["idx"]
    empty = [s for s in scan if s["n_low"] == 0]
    if empty:
        picks["auto_empty_at_both"] = empty[len(empty) // 2]["idx"]

    # ---- pass 2: render only the selected frames
    cap = cv2.VideoCapture(a.video)
    made = []
    with torch.inference_mode():
        for name, idx in picks.items():
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ok, fr = cap.read()
            if not ok:
                continue
            bb, ss = shuttle_raw(model, fr)
            lb, ls = at(bb, ss, LOW)
            hb, hs = at(bb, ss, HIGH)
            hset = {tuple(round(v, 2) for v in b) for b in hb}
            kept_a = [(b, s) for b, s in zip(lb, ls)]
            kept_b = [(b, s) for b, s in zip(hb, hs)]
            drop_b = [(b, s) for b, s in zip(lb, ls)
                      if tuple(round(v, 2) for v in b) not in hset]
            left = panel(fr, kept_a, [], f"A  threshold {LOW}",
                         f"f{idx}  {len(kept_a)} detection(s)  [{name}]")
            right = panel(fr, kept_b, drop_b, f"B  threshold {HIGH}",
                          f"f{idx}  {len(kept_b)} kept, {len(drop_b)} removed  "
                          f"(red = removed, NOT verified as a false positive)")
            h = 520
            sc = h / left.shape[0]
            L = cv2.resize(left, (int(left.shape[1] * sc), h))
            R = cv2.resize(right, (int(right.shape[1] * sc), h))
            sep = np.full((h, 6, 3), 60, np.uint8)
            cv2.imwrite(os.path.join(d, f"{a.tag}_{name}_f{idx}.jpg"),
                        np.hstack([L, sep, R]), [cv2.IMWRITE_JPEG_QUALITY, 90])
            made.append({"selector": name, "frame_index": idx,
                         "n_at_035": len(kept_a), "n_at_055": len(kept_b),
                         "n_removed": len(drop_b),
                         "scores_at_035": [round(s, 4) for s in ls],
                         "scores_at_055": [round(s, 4) for s in hs]})
    cap.release()
    del model
    torch.cuda.empty_cache()

    doc = {"tag": a.tag, "video": os.path.abspath(a.video),
           "thresholds": {"A": LOW, "B": HIGH},
           "frames_scanned": len(scan),
           "selection_rule": "5 fixed timeline positions + 4 automatically selected by "
                             "measured score (highest confidence, lowest surviving 0.55, "
                             "most detections removed, empty at both). No cherry-picking.",
           "colour_key": {"green": "retained at 0.55",
                          "red": "present at 0.35, removed at 0.55 - NOT verified as a "
                                 "false positive"},
           "aggregate_over_scanned_span": {
               "frames_with_detection_at_035": sum(1 for s in scan if s["n_low"]),
               "frames_with_detection_at_055": sum(1 for s in scan if s["n_high"]),
               "total_detections_at_035": sum(s["n_low"] for s in scan),
               "total_detections_at_055": sum(s["n_high"] for s in scan)},
           "panels": made}
    p = os.path.join(OUT, f"visual_selection_{a.tag}.json")
    json.dump(doc, open(p, "w", encoding="utf-8"), indent=1)
    ag = doc["aggregate_over_scanned_span"]
    print(f"{a.tag}: scanned {len(scan)} frames")
    print(f"  frames with a detection: {ag['frames_with_detection_at_035']} @0.35 "
          f"-> {ag['frames_with_detection_at_055']} @0.55")
    print(f"  total detections:        {ag['total_detections_at_035']} @0.35 "
          f"-> {ag['total_detections_at_055']} @0.55")
    print(f"  {len(made)} side-by-side panels -> {d}")


if __name__ == "__main__":
    main()
