"""
Production badminton video pipeline.

Runs the trained detectors over a video and emits structured per-frame results
(JSON) plus an optional annotated render.

Design notes
    SEQUENTIAL MODELS. Holding person + racket + shuttle resident at once peaks near
    12 GB on a 12 GB card and stalls. Each model is loaded, run over every frame, and
    freed before the next. Costs one extra pass over decoded frames, saves ~7 GB.

    BATCHED INFERENCE. Frames are pushed through in batches rather than one at a time.
    The shuttle model dominates cost (9 tiles per frame at 1024) and batching tiles
    across several frames keeps the GPU saturated instead of round-tripping Python
    per tile.

    FP16, NO torch.compile. Half precision is a 2-3x win measured on this hardware
    (person 29->61 fps, tiled shuttle 1.6->5.0 fps) and needs no compilation.
    torch.compile is left off: its warmup costs minutes per model and only pays back
    over very long runs.

    COURT MASK. Shuttle false positives on unseen venues cluster in the crowd at the
    frame edges — measured 72% outside the court on one tournament clip. The court
    region is inferred from person detections and used to reject them. See court_mask.

Output JSON
    {
      "video": ..., "fps": ..., "frames": N, "stride": S,
      "court_region": {...} | null,
      "detections": [ {"frame": i, "t": seconds,
                       "person":  [[x1,y1,x2,y2,score], ...],
                       "racket":  [...], "shuttle": [...]}, ... ]
    }
    Coordinates are in SOURCE video pixels.

Usage
    python pipeline.py VIDEO [--out-json r.json] [--out-video r.mp4]
                             [--seconds N] [--start S] [--stride K]
                             [--skip shuttle] [--batch 8]
"""
from __future__ import annotations

import argparse
import gc
import json
import os
import sys
import time

import cv2
import numpy as np

import calibrate
import court_mask
import court_draw
import court_validate

HERE = os.path.dirname(os.path.abspath(__file__))
NET = 640           # models were trained on 640x640 stretched frames
TILE, OVERLAP = 256, 64

MODELS = {
    # name: (weights, resolution, num_queries, default threshold)
    "person":  (os.path.join(HERE, "runs", "person_medium_768",   "checkpoint_best_total.pth"), 768,  30, 0.50),
    "racket":  (os.path.join(HERE, "runs", "racket_medium_1152",  "checkpoint_best_total.pth"), 1152, 20, 0.45),
    "shuttle": (os.path.join(HERE, "runs", "shuttle_medium_1024", "checkpoint_best_total.pth"), 1024, 10, 0.35),
}
COLOR = {"person": (255, 200, 0), "racket": (0, 220, 255), "shuttle": (255, 0, 200)}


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


def as_list(res):
    return res if isinstance(res, list) else [res]


def decode(path, start, seconds, stride):
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        sys.exit(f"cannot open {path}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)); H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(start * fps))
    want = int(seconds * fps) if seconds else total
    frames, small, index = [], [], []
    for i in range(want):
        ok, f = cap.read()
        if not ok:
            break
        if i % stride:
            continue
        frames.append(f)
        small.append(cv2.cvtColor(cv2.resize(f, (NET, NET), interpolation=cv2.INTER_AREA),
                                  cv2.COLOR_BGR2RGB))
        index.append(int(start * fps) + i)
    cap.release()
    return frames, small, index, fps, W, H


def run_plain(model, small, thr, batch):
    out = []
    for i in range(0, len(small), batch):
        chunk = small[i:i + batch]
        for det in as_list(model.predict(chunk, threshold=thr)):
            b, s = unpack(det)
            out.append(list(zip(b, s)))
    return out


def run_tiled(model, small, thr, origins, frames_per_batch):
    """Batch tiles across several frames so the GPU stays saturated."""
    out = []
    per = len(origins)
    for i in range(0, len(small), frames_per_batch):
        chunk = small[i:i + frames_per_batch]
        crops = [f[oy:oy + TILE, ox:ox + TILE] for f in chunk for ox, oy in origins]
        dets = as_list(model.predict(crops, threshold=thr))
        for fi in range(len(chunk)):
            bb, ss = [], []
            for k, (ox, oy) in enumerate(origins):
                b, s = unpack(dets[fi * per + k])
                for (x1, y1, x2, y2), sc in zip(b, s):
                    bb.append([x1 + ox, y1 + oy, x2 + ox, y2 + oy]); ss.append(sc)
            keep = nms(bb, ss)
            out.append([(bb[k], ss[k]) for k in keep])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--out-json", default=None)
    ap.add_argument("--out-video", default=None)
    ap.add_argument("--seconds", type=float, default=0.0, help="0 = whole video")
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--stride", type=int, default=1)
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--tile-frames", type=int, default=1,
                    help="frames per shuttle batch; each contributes 9 tiles")
    ap.add_argument("--skip", nargs="*", default=[], choices=list(MODELS))
    ap.add_argument("--no-court-mask", action="store_true")
    ap.add_argument("--fp32", action="store_true", help="disable FP16 (2-3x slower)")
    ap.add_argument("--court", action="store_true",
                    help="overlay the court from a stored manual calibration "
                         "(see calibrate.py); no court model is used")
    ap.add_argument("--calib", default=os.path.join(HERE, "calibration.json"))
    ap.add_argument("--court-force", action="store_true",
                    help="use the calibration even if it fails the geometry check")
    for name, (_, _, _, thr) in MODELS.items():
        ap.add_argument(f"--thr-{name}", type=float, default=thr)
    a = ap.parse_args()

    import torch
    from rfdetr import RFDETRMedium
    if not torch.cuda.is_available():
        sys.exit("No CUDA device.")

    t_start = time.time()
    frames, small, index, fps, W, H = decode(a.video, a.start, a.seconds, a.stride)
    n = len(frames)
    if not n:
        sys.exit("no frames decoded")
    print(f"video   {os.path.basename(a.video)}  {W}x{H} @ {fps:.1f}fps")
    print(f"frames  {n} (stride {a.stride})  decode {time.time()-t_start:.1f}s\n")

    origins = [(ox, oy) for oy in tile_origins(NET, TILE, OVERLAP)
                        for ox in tile_origins(NET, TILE, OVERLAP)]
    results = {k: [[] for _ in range(n)] for k in MODELS}
    court = None
    timing = {}

    for name, (path, res, nq, _) in MODELS.items():
        if name in a.skip:
            print(f"[{name}] skipped"); continue
        if not os.path.exists(path):
            print(f"[{name}] MISSING WEIGHTS {path}"); continue
        thr = getattr(a, f"thr_{name}")
        print(f"[{name}] res={res} thr={thr} loading ...", flush=True)
        model = RFDETRMedium(pretrain_weights=path, resolution=res, num_queries=nq,
                             num_classes=1, trust_checkpoint=True)
        if not a.fp32:
            # batch_size must match what predict() is handed: shuttle gets one frame's
            # worth of tiles at a time, the others get a plain frame batch
            model.optimize_for_inference(
                compile=False, dtype=torch.float16,
                batch_size=len(origins) if name == "shuttle" else a.batch)
        t0 = time.time()
        if name == "shuttle":
            got = run_tiled(model, small, thr, origins, a.tile_frames)
            if court is not None:
                rejected = 0
                for i, cand in enumerate(got):
                    keep = court.filter([b for b, _ in cand], None)
                    rejected += len(cand) - len(keep)
                    got[i] = [cand[k] for k in keep]
                print(f"    court mask rejected {rejected}")
        else:
            got = run_plain(model, small, thr, a.batch)
        results[name] = got
        el = time.time() - t0
        timing[name] = el
        tot = sum(len(x) for x in got)
        print(f"    {tot} detections, {tot/n:.2f}/frame, {n/el:.2f} fps\n", flush=True)
        del model; gc.collect(); torch.cuda.empty_cache()
        if name == "person" and not a.no_court_mask:
            court = court_mask.build(results["person"], NET)
            print(f"    court region: {court}\n" if court else
                  "    court region: too few person detections — mask disabled\n", flush=True)

    # ---- court: from manual calibration, not from a model --------------------
    # The learned court models were removed. Both of them produced plausible-looking
    # courts on footage outside their 3 training scenes -- one drew a court across a
    # football pitch -- and a wrong homography silently corrupts every court
    # coordinate downstream. Four clicks in calibrate.py are exact, and the camera is
    # static within a clip, so this is once per camera position rather than per frame.
    court_pts, court_note, court_H, court_lines = None, None, None, []
    if a.court:
        calib = calibrate.load_calib(a.calib).get(os.path.abspath(a.video))
        if not calib:
            court_note = (f"no calibration for this video — run: "
                          f"python calibrate.py \"{os.path.basename(a.video)}\" "
                          f"--template half")
            print(f"[court] {court_note}", flush=True)
        else:
            court_pts = np.asarray(calib["corners_px"], dtype=np.float64)
            court_tpl = calib.get("template", "full")
            chk = court_validate.check(court_pts, (W, H))
            print(f"[court] calibrated '{court_tpl}' from {a.calib}", flush=True)
            print(f"    geometry: {court_validate.summary(chk)}", flush=True)
            if not chk.ok and not a.court_force:
                # a mis-click is the only failure mode left, and it is worth catching
                court_note, court_pts = chk.reason, None
                print("    calibration rejected — re-run calibrate.py", flush=True)
            else:
                court_H = np.asarray(calib["H_court_to_image"], dtype=np.float64)
                court_lines = calibrate.template_lines(court_tpl)

    sx, sy = W / NET, H / NET
    if a.out_json:
        recs = []
        for i in range(n):
            r = {"frame": index[i], "t": round(index[i] / fps, 3)}
            for name in MODELS:
                r[name] = [[round(x1 * sx, 1), round(y1 * sy, 1),
                            round(x2 * sx, 1), round(y2 * sy, 1), round(float(s), 3)]
                           for (x1, y1, x2, y2), s in results[name][i]]
            recs.append(r)
        doc = {"video": os.path.abspath(a.video), "fps": fps, "width": W, "height": H,
               "frames": n, "stride": a.stride,
               "court_source": ("manual calibration" if court_pts is not None
                                else None),
               "court_corners": (None if court_pts is None else
                                 [[round(float(x), 1), round(float(y), 1)]
                                  for x, y in court_pts]),
               # null corners alone are ambiguous — this says whether the court was
               # never asked for, never calibrated, or calibrated and then rejected
               "court_rejected_reason": court_note,
               "court_region": (None if court is None else
                                {"x0": court.x0 * sx, "x1": court.x1 * sx,
                                 "y_bottom": court.y_bottom * sy}),
               "thresholds": {k: getattr(a, f"thr_{k}") for k in MODELS},
               "detections": recs}
        os.makedirs(os.path.dirname(os.path.abspath(a.out_json)), exist_ok=True)
        with open(a.out_json, "w", encoding="utf-8") as f:
            json.dump(doc, f)
        print(f"json  -> {a.out_json}")

    if a.out_video:
        os.makedirs(os.path.dirname(os.path.abspath(a.out_video)), exist_ok=True)
        vw = cv2.VideoWriter(a.out_video, cv2.VideoWriter_fourcc(*"mp4v"),
                             fps / a.stride, (W, H))
        for i, frame in enumerate(frames):
            d = frame.copy()
            if court_pts is not None:
                # the regulation lines projected through the calibrated homography,
                # plus the four clicked corners so a mis-click is visible
                d = court_draw.draw_lines(d, court_H, court_lines)
                d = court_draw.draw_quad(d, court_pts, alpha=0.9, thickness=2)
            elif court_note:
                # say why there is no court, rather than leaving the viewer to guess
                cv2.putText(d, f"court: {court_note}", (12, H - 14),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (80, 80, 255), 1, cv2.LINE_AA)
            for name in MODELS:
                pad = 6 if name == "shuttle" else 0
                for (x1, y1, x2, y2), s in results[name][i]:
                    p1 = (int(x1 * sx) - pad, int(y1 * sy) - pad)
                    p2 = (int(x2 * sx) + pad, int(y2 * sy) + pad)
                    cv2.rectangle(d, p1, p2, COLOR[name], 2)
                    cv2.putText(d, f"{name} {s:.2f}", (p1[0], max(12, p1[1] - 5)),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.45, COLOR[name], 1, cv2.LINE_AA)
            vw.write(d)
        vw.release()
        print(f"video -> {a.out_video}")

    wall = time.time() - t_start
    print(f"\nper frame: " +
          "  ".join(f"{k}={sum(len(x) for x in v)/n:.2f}" for k, v in results.items()))
    print(f"gpu time : " + "  ".join(f"{k}={v:.0f}s" for k, v in timing.items()))
    print(f"wall     : {wall/60:.1f} min for {n} frames ({n/wall:.2f} fps end-to-end)")


if __name__ == "__main__":
    main()
