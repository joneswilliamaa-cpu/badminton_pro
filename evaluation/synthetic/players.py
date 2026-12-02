"""
Synthetic singles and doubles scenes as DETECTOR OUTPUT with exact ground-truth identities.

Players move on the court in metres (smooth random motion inside their half, speeds up to about
4 m/s); spectators, a seated umpire and a passer-by can be added. Each person is projected
through a known camera homography to a box whose height follows the local image scale. A
detection is DROPPED when a closer box (larger foot y) covers more than `occlusion_cut` of it, or
when it is mostly outside the frame, so occlusion and crossing happen in image space exactly as a
detector would see them. Detector noise: Gaussian box jitter, random misses and occasional
low-confidence detections (which exercise the tracker's low-confidence recovery stage).

Ground truth per frame lists only VISIBLE persons; whether a person is a player, their team
(court half) and their canonical slot are recorded alongside.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np

from evaluation.synthetic import court_scene as CS

GENERATOR_VERSION = "players/1"
W_M, L_M = CS.W_M, CS.L_M
NET = L_M / 2


@dataclass
class Person:
    pid: int
    kind: str                      # player | spectator | umpire | passerby
    half: Optional[str]            # far | near for players
    xy: np.ndarray                 # (frames, 2) court metres (passer-by: image px of its foot)
    height_m: float = 1.75
    in_image_space: bool = False   # passer-by walks in front of the camera
    missing: set = field(default_factory=set)   # frames with no detection (forced)


def _wander(rng, n, x_rng, y_rng, fps, max_speed=4.0):
    """Smooth bounded motion: a sum of three sinusoids per axis, speed-limited."""
    t = np.arange(n) / fps
    out = np.zeros((n, 2))
    for k, (lo, hi) in enumerate((x_rng, y_rng)):
        c, a = (lo + hi) / 2, (hi - lo) / 2
        s = np.zeros(n)
        for _ in range(3):
            f = rng.uniform(0.08, 0.45)
            s += rng.uniform(0.2, 0.45) * np.sin(2 * np.pi * f * t + rng.uniform(0, 2 * np.pi))
        out[:, k] = c + a * np.clip(s, -1, 1)
    v = np.linalg.norm(np.diff(out, axis=0), axis=1) * fps
    if v.max() > max_speed:                          # slow down uniformly if needed
        out = out[0] + (out - out[0]) * (max_speed / v.max())
    return out


def scenario(name: str, rng, frames=240, fps=30, frame_wh=(1280, 720)) -> Dict:
    doubles = name.startswith("doubles")
    people: List[Person] = []
    if doubles:
        layout = [("far", (0.6, 2.8), (0.8, 5.6)), ("far", (3.3, 5.5), (0.8, 5.6)),
                  ("near", (0.6, 2.8), (7.8, 12.6)), ("near", (3.3, 5.5), (7.8, 12.6))]
    else:
        layout = [("far", (0.8, 5.3), (0.8, 5.8)), ("near", (0.8, 5.3), (7.6, 12.6))]
    for i, (half, xr, yr) in enumerate(layout):
        people.append(Person(i + 1, "player", half, _wander(rng, frames, xr, yr, fps)))
    near = [p for p in people if p.half == "near"]
    if name.endswith("_crossing"):
        if doubles:                                   # near partners swap sides of the court
            a, b = near
            s, e = frames // 3, frames // 3 + 30
            xa, xb = a.xy[s].copy(), b.xy[s].copy()
            for f in range(s, frames):
                u = min(1.0, (f - s) / (e - s))
                a.xy[f] = (1 - u) * xa + u * np.array([xb[0], xa[1]]) + (a.xy[f] - a.xy[s]) * 0.2
                b.xy[f] = (1 - u) * xb + u * np.array([xa[0], xb[1]]) + (b.xy[f] - b.xy[s]) * 0.2
        else:                                         # far player at the net, near player too:
            f0 = frames // 3                          # their image boxes overlap
            for f in range(f0, f0 + 40):
                people[0].xy[f] = [3.0 + 0.3 * np.sin(f / 4), 5.9]
                people[1].xy[f] = [3.1 + 0.3 * np.sin(f / 5), 7.4]
    if name.endswith("_overlap") and doubles:         # near partners aligned in depth
        a, b = near
        f0 = frames // 3
        for f in range(f0, f0 + 40):
            a.xy[f] = [3.0, 9.0]
            b.xy[f] = [3.1 + 0.1 * np.sin(f / 3), 11.0]
    if name.endswith("_occlusion"):
        victim = near[0]
        victim.missing |= set(range(frames // 2, frames // 2 + 25))
    if name.endswith("_leave_reenter"):
        p = near[0]
        f0 = frames // 3
        for f in range(f0, f0 + 60):                  # walks off the left side and back
            u = (f - f0) / 59
            p.xy[f] = [p.xy[f0][0] - 6.0 * np.sin(np.pi * u), p.xy[f0][1]]
    if name.endswith("_spectators") or name.endswith("_passerby"):
        nxt = len(people) + 1
        for x, y in ((-1.6, 3.0), (7.7, 10.5), (-1.2, 6.7)):
            kind = "umpire" if y == 6.7 else "spectator"
            xy = np.tile([x, y], (frames, 1)) + rng.normal(0, 0.03, (frames, 2))
            people.append(Person(nxt, kind, None, xy, height_m=1.2 if kind == "umpire" else 1.75))
            nxt += 1
    if name.endswith("_passerby"):
        w, h = frame_wh
        f0 = frames // 2
        xs = np.full((frames, 2), np.nan)
        for f in range(f0, f0 + 40):
            xs[f] = [-200 + (w + 400) * (f - f0) / 39, h + 30]
        people.append(Person(len(people) + 1, "passerby", None, xs, in_image_space=True))
    return {"name": name, "doubles": doubles, "people": people, "frames": frames, "fps": fps,
            "frame_wh": frame_wh, "shake": name.endswith("_camera_shake")}


def _box(H, xy, height_m, frame_wh):
    x, y = xy
    foot = CS.cv2.perspectiveTransform(np.array([[[x, y]]], float), H).reshape(2)
    side = CS.cv2.perspectiveTransform(np.array([[[x - 0.5, y]], [[x + 0.5, y]]], float),
                                       H).reshape(2, 2)
    scale = float(np.linalg.norm(side[1] - side[0]))          # px per metre at the feet
    hpx = height_m * scale * 0.95
    wpx = 0.42 * hpx
    return [foot[0] - wpx / 2, foot[1] - hpx, foot[0] + wpx / 2, foot[1]]


def _covered(a, b):
    """Fraction of box a covered by box b."""
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    area = (a[2] - a[0]) * (a[3] - a[1])
    return ix * iy / area if area > 0 else 0.0


def frames(sc: Dict, rng, box_noise_px=2.0, miss_rate=0.02, low_conf_rate=0.05,
           occlusion_cut=0.6):
    """Yield (frame, H_court_to_img, detections, ground_truth) per frame.

    detections: list of (box, confidence); ground_truth: list of dicts for VISIBLE persons
    {pid, kind, half, box}."""
    w, h = sc["frame_wh"]
    for f in range(sc["frames"]):
        cam = {}
        if sc["shake"]:
            cam = {"pan_px": rng.normal(0, 6), "tilt_px": rng.normal(0, 4)}
        H = CS.camera_homography(sc["frame_wh"], **cam)
        boxes = []
        for p in sc["people"]:
            if p.in_image_space:
                if np.isnan(p.xy[f][0]):
                    continue
                cx, by = p.xy[f]
                bh = 0.95 * h
                boxes.append((p, [cx - 0.21 * bh, by - bh, cx + 0.21 * bh, by]))
            else:
                boxes.append((p, _box(H, p.xy[f], p.height_m, sc["frame_wh"])))
        gt, dets = [], []
        for p, b in boxes:
            inside = _covered(b, [0, 0, w, h])
            occl = max((_covered(b, q) for o, q in boxes if o is not p and q[3] > b[3]),
                       default=0.0)
            visible = inside >= 0.5 and occl < occlusion_cut
            if visible:
                gt.append({"pid": p.pid, "kind": p.kind, "half": p.half,
                           "box": [max(0, b[0]), max(0, b[1]), min(w, b[2]), min(h, b[3])]})
            if not visible or f in p.missing or rng.random() < miss_rate:
                continue
            nb = [v + rng.normal(0, box_noise_px) for v in b]
            nb = [max(0, nb[0]), max(0, nb[1]), min(w, nb[2]), min(h, nb[3])]
            conf = (rng.uniform(0.3, 0.55) if rng.random() < low_conf_rate
                    else rng.uniform(0.72, 0.95))
            dets.append((nb, float(conf)))
        yield f, H, dets, gt
