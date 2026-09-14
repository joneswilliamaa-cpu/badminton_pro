"""
Full-court model on video — the qualitative check the 24-point schema makes possible.

The full-court counterpart of court_video_infer.py, which runs the 4-point near-half
model. Same discipline: no ground truth exists for an unseen clip, so NO accuracy number
is produced here. Every figure is a self-consistency measure or a confidence.

What is different, and why it matters
    The four-corner script can only report confidence and quad shape. Neither can tell
    you the court is in the WRONG PLACE — any four points form a plausible quad, which
    is how the previous model came to draw a court across a football pitch and pass its
    own geometry gate (benchmark/court_readiness.md).

    With 24 points the frame carries its own falsification test. The points are
    massively over-determined against an 8-DOF homography, so a fit residual near the
    label noise floor (4-6 cm) means they really are lying on the intersections of a
    regulation court, and a large residual means they are not. That is a real reject
    signal computed per frame, with no ground truth and no human in the loop.

Read the overlay, not just the numbers
    The court is drawn as all 12 regulation lines through the fitted homography, BOTH
    halves. A correct court puts every line on painted paint. A wrong-but-plausible
    court cannot — it will miss the far half even when the near half looks passable.

Usage
    python court_video_infer_full.py VIDEO --ckpt PATH [--seconds 30] [--start 0]
                                     [--stride 2] [--out-dir DIR]
"""
from __future__ import annotations

import argparse
import json
import os
import time

import cv2
import numpy as np
import torch

import court_dataset_full as CF
from court_model import CourtHeatmapNet, decode

HERE = os.path.dirname(os.path.abspath(__file__))
MEAN = np.array([0.485, 0.456, 0.406], np.float32)
STD = np.array([0.229, 0.224, 0.225], np.float32)

GOOD, BAD = (90, 255, 120), (60, 90, 255)

# Per-keypoint confidence below which a point is not used in the fit. Matches the
# threshold court_train_full.evaluate() reports its gate numbers at.
CONF_FLOOR = 0.15
# Fit residual above which the frame's court is rejected. See court_train_full.
GATE_RESIDUAL_M = 0.50


def load_model(ckpt_path, device):
    ck = torch.load(ckpt_path, map_location=device, weights_only=True)
    if ck.get("nkp") != CF.NKP:
        raise SystemExit(f"checkpoint has {ck.get('nkp')} keypoints, expected {CF.NKP} "
                         f"— is this a near-half 4-point checkpoint?")
    model = CourtHeatmapNet(arch=ck.get("arch", "resnet18"), nkp=CF.NKP,
                            pretrained=False).to(device)
    model.load_state_dict(ck["model"])
    model.eval()
    return model, ck


def draw_court(frame, H_court_to_img, colour, thickness=2):
    """Project every regulation line through the homography and draw it."""
    for a, b in CF.canonical_lines_m():
        pts = np.array([a, b], np.float64).reshape(-1, 1, 2)
        q = cv2.perspectiveTransform(pts, H_court_to_img).reshape(-1, 2)
        if not np.all(np.isfinite(q)):
            continue
        p0, p1 = tuple(np.round(q[0]).astype(int)), tuple(np.round(q[1]).astype(int))
        cv2.line(frame, p0, p1, colour, thickness, cv2.LINE_AA)


@torch.no_grad()
def run(video, ckpt, seconds, start, stride, out_dir, size, batch):
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model, ck = load_model(ckpt, device)
    os.makedirs(out_dir, exist_ok=True)

    cap = cv2.VideoCapture(video)
    if not cap.isOpened():
        raise SystemExit(f"cannot open {video}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    if start > 0:
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(start * fps))
    want = int(seconds * fps) if seconds > 0 else total

    base = os.path.splitext(os.path.basename(video))[0][:48]
    vw = cv2.VideoWriter(os.path.join(out_dir, f"{base}_court.mp4"),
                         cv2.VideoWriter_fourcc(*"mp4v"), fps / max(stride, 1), (W, H))

    rows, buf, meta = [], [], []
    t0 = time.time()
    read = 0

    def flush():
        if not buf:
            return
        x = torch.from_numpy(np.stack(buf)).to(device)
        prob = torch.sigmoid(model(x))
        coords, conf = decode(prob)
        for j, (frame, idx) in enumerate(meta):
            # model space (size x size) -> source pixels
            pts = coords[j] * [W / size, H / size]
            c = conf[j]
            used = c > CONF_FLOOR
            res, n = CF.court_fit_residual(pts, used)
            ok = res is not None and res <= GATE_RESIDUAL_M
            rows.append({"frame": int(idx), "t": float(idx / fps),
                         "n_points": int(n),
                         "median_conf": float(np.median(c)),
                         "fit_residual_m": (None if res is None else float(res)),
                         "accepted": bool(ok)})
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
            label = ("ACCEPT" if ok else "REJECT")
            txt = f"{label}  fit {'--' if res is None else f'{res * 100:.0f} cm'}  {n} pts"
            cv2.rectangle(frame, (8, 8), (8 + 330, 44), (0, 0, 0), -1)
            cv2.putText(frame, txt, (16, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.7,
                        colour, 2, cv2.LINE_AA)
            vw.write(frame)
        buf.clear()
        meta.clear()

    while read < want:
        ok, frame = cap.read()
        if not ok:
            break
        idx = read
        read += 1
        if stride > 1 and (idx % stride):
            continue
        img = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        img = cv2.resize(img, (size, size), interpolation=cv2.INTER_LINEAR)
        x = (img.astype(np.float32) / 255.0 - MEAN) / STD
        buf.append(x.transpose(2, 0, 1).copy())
        meta.append((frame, int(start * fps) + idx))
        if len(buf) >= batch:
            flush()
    flush()
    cap.release()
    vw.release()

    acc = np.array([r["accepted"] for r in rows], bool)
    res = np.array([r["fit_residual_m"] for r in rows if r["fit_residual_m"] is not None])
    conf = np.array([r["median_conf"] for r in rows])
    summary = {
        "video": video, "checkpoint": ckpt,
        "held_out_clip": ck.get("test_source"),
        "frames_scored": len(rows),
        "accept_rate": float(acc.mean()) if len(acc) else 0.0,
        "median_fit_residual_m": float(np.median(res)) if len(res) else None,
        "p90_fit_residual_m": float(np.percentile(res, 90)) if len(res) else None,
        "median_confidence": float(np.median(conf)) if len(conf) else None,
        "seconds": time.time() - t0,
        "note": "QUALITATIVE. No ground truth for this clip; every figure is a "
                "self-consistency measure, not an accuracy.",
    }
    with open(os.path.join(out_dir, f"{base}_court.json"), "w", encoding="utf-8") as f:
        json.dump({"summary": summary, "frames": rows}, f, indent=2)
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--ckpt", required=True)
    ap.add_argument("--seconds", type=float, default=30.0)
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--stride", type=int, default=2)
    ap.add_argument("--size", type=int, default=640)
    ap.add_argument("--batch", type=int, default=4)
    ap.add_argument("--out-dir", default=os.path.join(HERE, "outputs", "court_video_full"))
    a = ap.parse_args()
    s = run(a.video, a.ckpt, a.seconds, a.start, a.stride, a.out_dir, a.size, a.batch)
    print(f"frames scored      {s['frames_scored']}")
    print(f"accept rate        {s['accept_rate'] * 100:.1f}%")
    print(f"fit residual       median {s['median_fit_residual_m'] * 100:.1f} cm   "
          f"p90 {s['p90_fit_residual_m'] * 100:.1f} cm")
    print(f"median confidence  {s['median_confidence']:.3f}")
    print(f"elapsed            {s['seconds']:.0f}s")
    print(f"\n{s['note']}")


if __name__ == "__main__":
    main()
