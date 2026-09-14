"""
STEP 14 calibration substrate: cache raw shuttle candidates once, then calibrate offline.

WHY A CACHE
    Calibrating a temporal filter means trying many parameter combinations. Re-running
    the 9-tile detector for each one would cost ~210 ms/frame and make a real sweep
    impossible. The detector is run ONCE at a low floor (0.01) and every candidate is
    stored with its frame identity; thresholding and filtering are then pure functions
    applied offline. At threshold 0.55 the cached path reproduces production exactly,
    because production also filters-then-NMS.

WHAT IS STORED
    For each labelled frame: clip id, frame number within the clip, and every candidate
    box (SOURCE pixels of the 640x640 frame) with its score, plus the ground-truth boxes.
    Sequences are reconstructed by (clip, frame_number) so the temporal filter sees the
    same ordering it would see on video.

TIMESTAMPS - AN HONEST LIMITATION
    The COCO datasets carry no frame rate, so an offline timestamp has to be synthesised.
    30 fps is assumed and RECORDED in the cache. The filter therefore gates primarily on
    frame deltas, which are exact here, and treats seconds as derived. In the live
    pipeline real timestamps are used. Any threshold expressed per-second is calibrated
    under this assumption and is flagged as such in the report.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import sys
import time

import cv2
import numpy as np
import torch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from pipeline import as_list, nms, tile_origins, unpack        # noqa: E402
from src.components.rfdetr_backend import load_rfdetr          # noqa: E402
from validation_dataset_audit import clip_and_frame            # noqa: E402

OUT = os.path.join(HERE, "outputs", "shuttle_temporal_filter")
NET, TILE, OVERLAP = 640, 256, 64
AXIS = tile_origins(NET, TILE, OVERLAP)
ORIGINS = [(ox, oy) for oy in AXIS for ox in AXIS]
LOW_FLOOR = 0.01
ASSUMED_FPS = 30.0
DATA = os.path.join(HERE, "rfdetr_data", "shuttle_merged")


def build(split, limit=None):
    root = os.path.join(DATA, split)
    coco = json.load(open(os.path.join(root, "_annotations.coco.json"),
                          encoding="utf-8"))
    images = coco["images"] if limit is None else coco["images"][:limit]
    gt = collections.defaultdict(list)
    for a in coco["annotations"]:
        x, y, w, h = a["bbox"]
        gt[a["image_id"]].append([x, y, x + w, y + h])

    model = load_rfdetr(os.path.join(HERE,
                        "runs/shuttle_medium_1024/checkpoint_best_total.pth"),
                        1024, 10, fp16=True, batch_size=len(ORIGINS))
    rows = []
    t0 = time.perf_counter()
    with torch.inference_mode():
        for k, im in enumerate(images):
            img = cv2.cvtColor(cv2.imread(os.path.join(root, im["file_name"])),
                               cv2.COLOR_BGR2RGB)
            dets = as_list(model.predict([img[oy:oy + TILE, ox:ox + TILE]
                                          for ox, oy in ORIGINS], threshold=LOW_FLOOR))
            bb, ss = [], []
            for t, (ox, oy) in enumerate(ORIGINS):
                if t >= len(dets):
                    break
                b, s = unpack(dets[t])
                for (x1, y1, x2, y2), c in zip(b, s):
                    bb.append([round(x1 + ox, 2), round(y1 + oy, 2),
                               round(x2 + ox, 2), round(y2 + oy, 2)])
                    ss.append(round(float(c), 4))
            clip, fnum, _ = clip_and_frame(im["file_name"])
            rows.append({"file_name": im["file_name"], "image_id": im["id"],
                         "clip": clip, "frame_number": fnum,
                         "candidates_bbox": bb, "candidates_score": ss,
                         "gt": [[round(v, 2) for v in g] for g in gt.get(im["id"], [])]})
            if (k + 1) % 400 == 0:
                print(f"   {k+1}/{len(images)}  "
                      f"{(k+1)/(time.perf_counter()-t0):.1f} img/s", flush=True)
    del model
    torch.cuda.empty_cache()

    unparsed = sum(1 for r in rows if r["clip"] is None or r["frame_number"] is None)
    doc = {
        "split": split, "dataset": "rfdetr_data/shuttle_merged",
        "inference_floor": LOW_FLOOR,
        "note": "candidates are pre-threshold and pre-NMS; apply filter-then-NMS "
                "offline to reproduce production at any threshold",
        "assumed_fps_for_offline_timestamps": ASSUMED_FPS,
        "n_frames": len(rows), "n_unparsed_frame_identity": unparsed,
        "frames": rows,
    }
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, f"candidates_{split}.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(doc, f)
    print(f"  {split}: {len(rows)} frames, "
          f"{sum(len(r['candidates_score']) for r in rows)} raw candidates, "
          f"{unparsed} unparsed -> {p}")
    return doc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--splits", default="valid,test")
    ap.add_argument("--limit", type=int, default=None)
    a = ap.parse_args()
    for s in a.splits.split(","):
        print(f"=== caching {s}", flush=True)
        build(s, a.limit)


if __name__ == "__main__":
    main()
