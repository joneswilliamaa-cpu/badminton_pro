"""
Run the three trained detectors over a badminton video and write an annotated clip.

Structure
    Frames are decoded once into memory, then each model runs over all of them in its
    own pass and is freed before the next loads. Holding all three resident at once
    peaks near 12 GB on a 3060 and OOMs; sequential passes stay under 5 GB.
    torch.compile is off — its warmup costs minutes per model and buys nothing on a
    few hundred frames.

Preprocessing
    Every frame is resized to 640x640 STRETCH. The training data was Roboflow-exported
    at 640x640 stretch, so letterboxing or native resolution would show the models a
    scale they never saw.

Shuttle is tiled
    256px crops, 64px overlap (9 tiles per frame), boxes offset back to frame space and
    NMS'd across tiles. Run whole-frame, a ~7px shuttle sits at 0.9 feature cells and
    the model detects nothing — tiling is what makes it work.

Usage:
    python infer_video.py <video> [--seconds 20] [--start 180] [--stride 1]
"""
import argparse
import gc
import os
import sys
import time

import cv2
import numpy as np

import court_mask

HERE = os.path.dirname(os.path.abspath(__file__))
WEIGHTS = {
    "person":  (os.path.join(HERE, "runs", "person_medium_768",   "checkpoint_best_total.pth"), 768,  30),
    "racket":  (os.path.join(HERE, "runs", "racket_medium_1152",  "checkpoint_best_total.pth"), 1152, 20),
    "shuttle": (os.path.join(HERE, "runs", "shuttle_medium_1024", "checkpoint_best_total.pth"), 1024, 10),
}
COLOR = {"person": (255, 200, 0), "racket": (0, 220, 255), "shuttle": (255, 0, 200)}
NET = 640
TILE, OVERLAP = 256, 64


def tile_origins(size, tile, overlap):
    step = tile - overlap
    xs = list(range(0, max(size - tile, 0) + 1, step))
    if not xs or xs[-1] != size - tile:
        xs.append(max(size - tile, 0))
    return sorted(set(xs))


def nms(boxes, scores, iou_thr=0.45):
    if not boxes:
        return []
    b = np.asarray(boxes, dtype=np.float32); s = np.asarray(scores, dtype=np.float32)
    x1, y1, x2, y2 = b[:, 0], b[:, 1], b[:, 2], b[:, 3]
    area = (x2 - x1) * (y2 - y1)
    order = s.argsort()[::-1]
    keep = []
    while order.size:
        i = order[0]; keep.append(int(i))
        xx1 = np.maximum(x1[i], x1[order[1:]]); yy1 = np.maximum(y1[i], y1[order[1:]])
        xx2 = np.minimum(x2[i], x2[order[1:]]); yy2 = np.minimum(y2[i], y2[order[1:]])
        inter = np.maximum(0, xx2 - xx1) * np.maximum(0, yy2 - yy1)
        iou = inter / np.maximum(area[i] + area[order[1:]] - inter, 1e-9)
        order = order[1:][iou <= iou_thr]
    return keep


def unpack(det):
    if det is None or len(det) == 0:
        return [], []
    return det.xyxy.tolist(), det.confidence.tolist()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--seconds", type=float, default=20.0)
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--stride", type=int, default=1)
    ap.add_argument("--out", default=os.path.join(HERE, "runs", "demo.mp4"))
    ap.add_argument("--thr-person", type=float, default=0.5)
    ap.add_argument("--thr-racket", type=float, default=0.4)
    ap.add_argument("--thr-shuttle", type=float, default=0.3)
    ap.add_argument("--no-court-mask", action="store_true",
                    help="disable rejecting shuttle detections outside the inferred court")
    a = ap.parse_args()

    import torch
    from rfdetr import RFDETRMedium
    if not torch.cuda.is_available():
        sys.exit("No CUDA device.")

    # ---- decode once -------------------------------------------------------
    cap = cv2.VideoCapture(a.video)
    if not cap.isOpened():
        sys.exit(f"cannot open {a.video}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)); H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(a.start * fps))
    frames, small = [], []
    for i in range(int(a.seconds * fps)):
        ok, f = cap.read()
        if not ok:
            break
        if i % a.stride:
            continue
        frames.append(f)
        small.append(cv2.cvtColor(cv2.resize(f, (NET, NET), interpolation=cv2.INTER_AREA),
                                  cv2.COLOR_BGR2RGB))
    cap.release()
    n = len(frames)
    print(f"decoded {n} frames  ({W}x{H} @ {fps:.1f} fps, stride {a.stride})\n")
    if not n:
        sys.exit("no frames decoded")

    origins = [(ox, oy) for oy in tile_origins(NET, TILE, OVERLAP)
                        for ox in tile_origins(NET, TILE, OVERLAP)]
    results = {k: [[] for _ in range(n)] for k in WEIGHTS}
    court = None
    rejected = [0]

    # ---- one model at a time ----------------------------------------------
    # person runs first so its boxes can bound the court before shuttle runs
    for name, (path, res, nq) in WEIGHTS.items():
        if not os.path.exists(path):
            print(f"  !! missing weights: {path}"); continue
        thr = getattr(a, f"thr_{name}")
        print(f"[{name}] res={res} thr={thr}  loading ...", flush=True)
        model = RFDETRMedium(pretrain_weights=path, resolution=res,
                             num_queries=nq, num_classes=1, trust_checkpoint=True)
        t0 = time.time(); total = 0
        for i in range(n):
            if name == "shuttle":
                crops = [small[i][oy:oy + TILE, ox:ox + TILE] for ox, oy in origins]
                dets = model.predict(crops, threshold=thr)
                if not isinstance(dets, list):
                    dets = [dets]
                bb, ss = [], []
                for (ox, oy), d in zip(origins, dets):
                    b_, s_ = unpack(d)
                    for (x1, y1, x2, y2), sc in zip(b_, s_):
                        bb.append([x1 + ox, y1 + oy, x2 + ox, y2 + oy]); ss.append(sc)
                keep = nms(bb, ss)
                cand = [(bb[k], ss[k]) for k in keep]
                if court is not None:
                    idx = court.filter([b for b, _ in cand], [s for _, s in cand])
                    rejected[0] += len(cand) - len(idx)
                    cand = [cand[k] for k in idx]
                results[name][i] = cand
            else:
                b_, s_ = unpack(model.predict(small[i], threshold=thr))
                results[name][i] = list(zip(b_, s_))
            total += len(results[name][i])
            if (i + 1) % 50 == 0:
                print(f"    {i+1}/{n}  {(i+1)/(time.time()-t0):.2f} fps  dets={total}", flush=True)
        el = time.time() - t0
        print(f"    done: {total} detections, {total/n:.2f}/frame, {n/el:.2f} fps", flush=True)
        if name == "shuttle" and court is not None:
            print(f"    court mask rejected {rejected[0]} detections "
                  f"({rejected[0]/max(total+rejected[0],1)*100:.0f}% of raw)", flush=True)
        print(flush=True)
        del model
        gc.collect(); torch.cuda.empty_cache()

        if name == "person" and not a.no_court_mask:
            court = court_mask.build(results["person"], NET)
            print(f"    court region: {court}\n" if court
                  else "    court region: too few person detections — mask disabled\n",
                  flush=True)

    # ---- draw --------------------------------------------------------------
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    vw = cv2.VideoWriter(a.out, cv2.VideoWriter_fourcc(*"mp4v"), fps / a.stride, (W, H))
    sx, sy = W / NET, H / NET
    for i, frame in enumerate(frames):
        d = frame.copy()
        for name in ("person", "racket", "shuttle"):
            pad = 6 if name == "shuttle" else 0
            for (x1, y1, x2, y2), sc in results[name][i]:
                p1 = (int(x1 * sx) - pad, int(y1 * sy) - pad)
                p2 = (int(x2 * sx) + pad, int(y2 * sy) + pad)
                cv2.rectangle(d, p1, p2, COLOR[name], 2)
                cv2.putText(d, f"{name} {sc:.2f}", (p1[0], max(12, p1[1] - 5)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.45, COLOR[name], 1, cv2.LINE_AA)
        vw.write(d)
    vw.release()

    print("detections per frame:",
          {k: round(sum(len(x) for x in v) / n, 2) for k, v in results.items()})
    print("->", a.out)


if __name__ == "__main__":
    main()
