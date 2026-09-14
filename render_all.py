"""
One video with all four components: person, racket, shuttle and court.

pipeline.py renders the three detectors but draws the court only from a stored manual
calibration; court_video_infer_full.py renders the learned full-court model but nothing
else. This composes both into a single annotated video.

Why it reads a detection JSON rather than re-running the detectors
    The detectors and the court model want different resolutions, different weights and
    (historically) different rfdetr versions, and pipeline.py already frees each model
    before loading the next to stay inside 12 GB. Re-running them here would duplicate
    that logic and double the GPU cost. Instead pipeline.py runs once with --out-json,
    and this script joins on the SOURCE FRAME NUMBER that the JSON records, so a stride
    or a start offset on either side cannot silently misalign the two overlays.

Court honesty
    The banner reports the fit residual and the ACCEPT/REJECT verdict per frame, which
    is a self-consistency measure, not an accuracy. If the clip is one the court model
    trained on, the overlay proves the wiring works and nothing more; pass
    --court-note to stamp that on the render so a screenshot cannot be misread later.

Usage
    python pipeline.py VIDEO --out-json det.json
    python render_all.py VIDEO --det-json det.json --ckpt court.pt --out out.mp4
"""
from __future__ import annotations

import argparse
import json
import os

import cv2
import numpy as np
import torch

import court_dataset_full as CF
from court_model import CourtHeatmapNet, decode
from court_video_infer_full import (CONF_FLOOR, GATE_RESIDUAL_M, draw_court,
                                    load_model, MEAN, STD)

COLOR = {"person": (255, 200, 0), "racket": (0, 220, 255), "shuttle": (255, 0, 200)}
GOOD, BAD = (90, 255, 120), (60, 90, 255)


def draw_boxes(frame, rec):
    for name, colour in COLOR.items():
        for b in rec.get(name, []):
            x1, y1, x2, y2, s = b
            p0 = (int(round(x1)), int(round(y1)))
            p1 = (int(round(x2)), int(round(y2)))
            # the shuttle is a few pixels across; a bare box round it is invisible at
            # playback size, so mark it with a ring that survives scaling
            if name == "shuttle":
                c = ((p0[0] + p1[0]) // 2, (p0[1] + p1[1]) // 2)
                cv2.circle(frame, c, 16, colour, 2, cv2.LINE_AA)
                cv2.circle(frame, c, 2, colour, -1, cv2.LINE_AA)
                cv2.putText(frame, f"shuttle {s:.2f}", (c[0] + 20, c[1] - 8),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.45, colour, 1, cv2.LINE_AA)
                continue
            cv2.rectangle(frame, p0, p1, colour, 2)
            cv2.putText(frame, f"{name} {s:.2f}", (p0[0], max(12, p0[1] - 5)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, colour, 1, cv2.LINE_AA)


def banner(frame, lines, colour):
    h = 22 * len(lines) + 12
    cv2.rectangle(frame, (8, 8), (8 + 430, 8 + h), (0, 0, 0), -1)
    for i, t in enumerate(lines):
        cv2.putText(frame, t, (16, 30 + 22 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                    colour if i == 0 else (235, 235, 235), 2 if i == 0 else 1,
                    cv2.LINE_AA)


@torch.no_grad()
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--det-json", required=True, help="output of pipeline.py --out-json")
    ap.add_argument("--ckpt", required=True, help="full-court 24-point checkpoint")
    ap.add_argument("--out", required=True)
    ap.add_argument("--size", type=int, default=640)
    ap.add_argument("--batch", type=int, default=4)
    ap.add_argument("--court-note", default=None,
                    help="stamped on every frame, e.g. 'court: TRAIN-ON-TEST clip'")
    a = ap.parse_args()

    with open(a.det_json, encoding="utf-8") as f:
        det = json.load(f)
    by_frame = {int(r["frame"]): r for r in det["detections"]}
    wanted = sorted(by_frame)
    print(f"detections for {len(wanted)} frames "
          f"({det.get('width')}x{det.get('height')} @ {det.get('fps')})")

    device = "cuda" if torch.cuda.is_available() else "cpu"
    model, ck = load_model(a.ckpt, device)

    cap = cv2.VideoCapture(a.video)
    if not cap.isOpened():
        raise SystemExit(f"cannot open {a.video}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    out_fps = fps / max(det.get("stride", 1), 1)
    vw = cv2.VideoWriter(a.out, cv2.VideoWriter_fourcc(*"mp4v"), out_fps, (W, H))

    buf, meta, stats = [], [], []

    def flush():
        if not buf:
            return
        x = torch.from_numpy(np.stack(buf)).to(device)
        coords, conf = decode(torch.sigmoid(model(x)))
        for j, (frame, idx) in enumerate(meta):
            pts = coords[j] * [W / a.size, H / a.size]
            used = conf[j] > CONF_FLOOR
            res, n = CF.court_fit_residual(pts, used)
            ok = res is not None and res <= GATE_RESIDUAL_M
            colour = GOOD if ok else BAD
            if res is not None and used.sum() >= 6:
                Hm, _ = cv2.findHomography(CF.TEMPLATE_M[used], pts[used],
                                           cv2.RANSAC, 3.0)
                if Hm is not None:
                    draw_court(frame, Hm, colour)
            for k in range(CF.NKP):
                if used[k]:
                    cv2.circle(frame, tuple(np.round(pts[k]).astype(int)), 3,
                               colour, -1, cv2.LINE_AA)
            rec = by_frame.get(idx, {})
            draw_boxes(frame, rec)
            lines = [
                f"court {'ACCEPT' if ok else 'REJECT'}  "
                f"fit {'--' if res is None else f'{res * 100:.0f} cm'}  {n}/24 pts",
                f"person {len(rec.get('person', []))}   "
                f"racket {len(rec.get('racket', []))}   "
                f"shuttle {len(rec.get('shuttle', []))}",
            ]
            if a.court_note:
                lines.append(a.court_note)
            banner(frame, lines, colour)
            vw.write(frame)
            stats.append({"frame": idx, "accepted": bool(ok),
                          "fit_residual_m": None if res is None else float(res),
                          "n_points": int(n),
                          "person": len(rec.get("person", [])),
                          "racket": len(rec.get("racket", [])),
                          "shuttle": len(rec.get("shuttle", []))})
        buf.clear()
        meta.clear()

    idx = 0
    want = set(wanted)
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if idx in want:
            img = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            img = cv2.resize(img, (a.size, a.size), interpolation=cv2.INTER_LINEAR)
            buf.append(((img.astype(np.float32) / 255.0 - MEAN) / STD)
                       .transpose(2, 0, 1).copy())
            meta.append((frame, idx))
            if len(buf) >= a.batch:
                flush()
        idx += 1
    flush()
    cap.release()
    vw.release()

    acc = np.array([s["accepted"] for s in stats], bool)
    res = np.array([s["fit_residual_m"] for s in stats
                    if s["fit_residual_m"] is not None])
    print(f"\nrendered {len(stats)} frames -> {a.out}")
    print(f"court accept rate   {acc.mean() * 100:.1f}%")
    if len(res):
        print(f"court fit residual  median {np.median(res) * 100:.1f} cm   "
              f"p90 {np.percentile(res, 90) * 100:.1f} cm")
    for k in ("person", "racket", "shuttle"):
        v = np.array([s[k] for s in stats])
        print(f"{k:8s} {v.sum():5d} detections   {v.mean():.2f}/frame   "
              f"present in {(v > 0).mean() * 100:.0f}% of frames")
    with open(os.path.splitext(a.out)[0] + "_stats.json", "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)


if __name__ == "__main__":
    main()
