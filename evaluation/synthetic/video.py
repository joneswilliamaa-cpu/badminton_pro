"""
A rendered synthetic badminton video with per-frame ground truth, for end-to-end and performance
runs. Nothing here is footage.

The court comes from court_scene; players are articulated figures (head, torso in a shirt colour,
shorts, legs, arms, a racket) standing on their generated court paths
(evaluation/synthetic/players.py), scaled by the local image scale; the shuttle flies between the
players' racket heads on parabolic arcs. The writer is cv2.VideoWriter (mp4v). Detection models were
trained on real players, so how much of this they detect is itself a measured outcome, not an
assumption.
"""
from __future__ import annotations

from typing import Dict, Tuple

import cv2
import numpy as np

from evaluation.synthetic import court_scene as CS
from evaluation.synthetic import players as SP

GENERATOR_VERSION = "match_video/1"
SHIRTS = [(40, 40, 200), (200, 120, 30), (30, 160, 30), (160, 40, 160)]


def _figure(img, foot, scale, shirt, phase, swing):
    """Draw one player; returns its box and racket-head point."""
    x, y = foot
    h = 1.75 * scale * 0.95
    head_r = 0.065 * h
    hip = (x, y - 0.50 * h)
    neck = (x, y - 0.82 * h)
    skin = (150, 180, 220)
    stride = 0.10 * h * np.sin(phase)
    lw = max(2, int(0.045 * h))
    for dx in (-stride, stride):                        # legs
        cv2.line(img, (int(hip[0]), int(hip[1])), (int(x + dx), int(y)), skin, lw, cv2.LINE_AA)
    cv2.rectangle(img, (int(x - 0.11 * h), int(y - 0.55 * h)), (int(x + 0.11 * h), int(y - 0.42 * h)),
                  (20, 20, 20), -1)                     # shorts
    cv2.rectangle(img, (int(x - 0.12 * h), int(neck[1])), (int(x + 0.12 * h), int(y - 0.50 * h)),
                  shirt, -1)                            # torso
    cv2.circle(img, (int(neck[0]), int(neck[1] - head_r)), int(head_r), skin, -1, cv2.LINE_AA)
    sh_r = (x + 0.12 * h, neck[1] + 0.03 * h)
    ang = -1.2 + 1.6 * swing
    hand = (sh_r[0] + 0.30 * h * np.cos(ang), sh_r[1] + 0.30 * h * np.sin(ang))
    cv2.line(img, (int(sh_r[0]), int(sh_r[1])), (int(hand[0]), int(hand[1])), skin, lw, cv2.LINE_AA)
    sh_l = (x - 0.12 * h, neck[1] + 0.03 * h)
    cv2.line(img, (int(sh_l[0]), int(sh_l[1])), (int(sh_l[0] - 0.08 * h), int(sh_l[1] + 0.25 * h)),
             skin, lw, cv2.LINE_AA)
    head = (hand[0] + 0.28 * h * np.cos(ang), hand[1] + 0.28 * h * np.sin(ang))
    cv2.line(img, (int(hand[0]), int(hand[1])), (int(head[0]), int(head[1])), (60, 60, 60),
             max(1, lw // 2), cv2.LINE_AA)
    cv2.ellipse(img, (int(head[0]), int(head[1])), (int(0.07 * h), int(0.09 * h)),
                float(np.degrees(ang)), 0, 360, (230, 230, 230), max(1, lw // 3), cv2.LINE_AA)
    box = [x - 0.21 * h, y - h, x + 0.21 * h, y]
    return box, head


def render(path: str, *, seconds: float = 4.0, fps: float = 30.0,
           frame_wh: Tuple[int, int] = (1280, 720), doubles: bool = False, seed: int = 0,
           fourcc: str = "mp4v") -> Dict:
    rng = np.random.default_rng(seed)
    n = int(round(seconds * fps))
    sc = SP.scenario("doubles_clean" if doubles else "singles_clean", rng, frames=n, fps=fps,
                     frame_wh=frame_wh)
    H = CS.camera_homography(frame_wh)
    vw = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*fourcc), fps, frame_wh)
    if not vw.isOpened():
        raise RuntimeError("VideoWriter could not open %s" % path)
    background = CS.render(frame_wh, H, rng=rng, noise_sigma=0, jpeg_quality=None)
    players = [p for p in sc["people"] if p.kind == "player"]
    flight = 24
    truth = {"generator": GENERATOR_VERSION, "fps": fps, "frame_wh": list(frame_wh),
             "frames": n, "players": {}, "shuttle": [], "court_keypoints_px":
             CS.keypoints_px(H).tolist(), "contacts": []}
    hitters = [p for p in players if p.half == "far"] + [p for p in players if p.half == "near"]
    for i in range(n):
        img = background.copy()
        img = np.clip(img.astype(np.int16) + rng.integers(-3, 4, img.shape), 0, 255).astype(np.uint8)
        heads, boxes = {}, {}
        order = sorted(players, key=lambda p: p.xy[i][1])          # far first (painter's order)
        k, u = divmod(i, flight)
        for p in order:
            foot = cv2.perspectiveTransform(np.array([[p.xy[i]]], float), H).reshape(2)
            side = cv2.perspectiveTransform(np.array([[[p.xy[i][0] - .5, p.xy[i][1]]],
                                                      [[p.xy[i][0] + .5, p.xy[i][1]]]], float),
                                            H).reshape(2, 2)
            scale = float(np.linalg.norm(side[1] - side[0]))
            swing = max(0.0, 1 - abs(u - 0) / 6) if hitters[k % len(hitters)] is p else 0.0
            box, head = _figure(img, foot, scale, SHIRTS[(p.pid - 1) % 4], i / 4 + p.pid, swing)
            heads[p.pid], boxes[p.pid] = head, box
        a = heads[hitters[k % len(hitters)].pid]
        b = heads[hitters[(k + 1) % len(hitters)].pid]
        t = u / flight
        sx = a[0] + (b[0] - a[0]) * t
        sy = a[1] + (b[1] - a[1]) * t - 4 * 0.25 * frame_wh[1] * t * (1 - t)
        cv2.circle(img, (int(sx), int(sy)), max(2, frame_wh[1] // 240), (250, 250, 250), -1,
                   cv2.LINE_AA)
        if u == 0:
            truth["contacts"].append({"frame": i, "pid": hitters[k % len(hitters)].pid})
        truth["shuttle"].append([float(sx), float(sy)])
        for pid, bx in boxes.items():
            truth["players"].setdefault(str(pid), []).append([float(v) for v in bx])
        vw.write(img)
    vw.release()
    return truth
