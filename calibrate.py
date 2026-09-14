"""
Manual court calibration: click the four doubles-court corners once per camera
position, get an exact homography for every frame of that video.

Why manual
    This is now the only source of court geometry in the project. Two learned court
    models were trained and both were removed: measured on 6 real badminton videos
    they produced 0 correct courts, and on 3 of those they produced a confident,
    geometrically plausible court in the wrong place. See benchmark/court_readiness.md
    for the evidence. The cause was data, not architecture — after perceptual-hash
    clustering the source dataset held 3 distinct camera setups.

    Four clicks give sub-pixel correspondences with no failure mode, at any venue, in
    any lighting. The camera is static within a clip, so this is once per camera
    position, not per frame.

Requires a GUI-capable OpenCV
    The main venv has opencv-python-headless (GUI: NONE) and cv2.imshow silently does
    nothing there. Use .venv-gui:
        .venv-gui\\Scripts\\python.exe calibrate.py VIDEO --template half

Controls
    left click     place a corner (4 needed, in the printed order)
    u / backspace  undo last corner
    r              reset all
    arrow keys     nudge the last corner by 1px (fine adjustment)
    +/-            zoom the magnifier
    enter / s      save calibration (only once 4 corners are placed)
    q / esc        quit without saving

Output
    calibration.json, keyed by absolute video path:
        {"<video>": {"corners_px": [[x,y] x4], "frame_size": [W,H],
                     "H_court_to_image": [[...]], "clicked_at": "..."}}

Usage
    python calibrate.py VIDEO [--frame 0] [--calib calibration.json]
    python calibrate.py --show VIDEO      # verify an existing calibration
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CALIB = os.path.join(HERE, "calibration.json")

WIN = "court calibration"

# Which rectangle you click. Broadcast cameras often cut off the far baseline, so
# calibrating the full court is not always possible — pick the largest rectangle whose
# four corners you can actually see. Bigger is better conditioned: a shallow rectangle
# (like net->service) extrapolates poorly to the rest of the court.
#
# Each entry: (width_m, length_m, corner labels in click order, description)
TEMPLATES = {
    "full": (6.10, 13.40,
             ["FAR-LEFT baseline x sideline", "FAR-RIGHT baseline x sideline",
              "NEAR-RIGHT baseline x sideline", "NEAR-LEFT baseline x sideline"],
             "whole doubles court, both baselines visible"),
    "half": (6.10, 6.70,
             ["NET x LEFT sideline", "NET x RIGHT sideline",
              "NEAR baseline x RIGHT sideline", "NEAR baseline x LEFT sideline"],
             "near half: net to near baseline (use when the far end is hidden)"),
    "service": (6.10, 1.98,
                ["NET x LEFT sideline", "NET x RIGHT sideline",
                 "SHORT SERVICE LINE x RIGHT sideline", "SHORT SERVICE LINE x LEFT sideline"],
                "net to short service line — last resort, shallow and ill-conditioned"),
}


def template_pts(name):
    w, l, _, _ = TEMPLATES[name]
    return np.array([[0.0, 0.0], [w, 0.0], [w, l], [0.0, l]], dtype=np.float64)


def template_lines(name):
    """Regulation lines that lie inside the chosen rectangle, in its local metres."""
    w, l, _, _ = TEMPLATES[name]
    single = (w - 5.18) / 2
    out = [([0, 0], [w, 0]), ([0, l], [w, l]), ([0, 0], [0, l]), ([w, 0], [w, l]),
           ([single, 0], [single, l]), ([w - single, 0], [w - single, l])]
    if name == "full":
        net = l / 2
        out += [([0, net], [w, net]),
                ([0, net - 1.98], [w, net - 1.98]), ([0, net + 1.98], [w, net + 1.98]),
                ([0, 0.76], [w, 0.76]), ([0, l - 0.76], [w, l - 0.76]),
                ([w / 2, 0], [w / 2, net - 1.98]), ([w / 2, net + 1.98], [w / 2, l])]
    elif name == "half":
        out += [([0, 1.98], [w, 1.98]), ([0, l - 0.76], [w, l - 0.76]),
                ([w / 2, 1.98], [w / 2, l])]
    return out


def load_calib(path):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return {}


def homography(corners, tname="full"):
    H, _ = cv2.findHomography(template_pts(tname),
                              np.asarray(corners, dtype=np.float64), method=0)
    return H


def project(H, pts_m):
    p = np.hstack([np.asarray(pts_m, dtype=np.float64), np.ones((len(pts_m), 1))])
    q = (H @ p.T).T
    return q[:, :2] / q[:, 2:3]


def draw_overlay(base, corners, H, zoom_at=None, zoom=4, tname="full"):
    d = base.copy()
    h, w = d.shape[:2]
    if H is not None:
        for a, b in template_lines(tname):
            p = project(H, np.array([a, b], dtype=np.float64))
            if np.all(np.isfinite(p)):
                cv2.line(d, tuple(p[0].astype(int)), tuple(p[1].astype(int)),
                         (0, 210, 255), 2, cv2.LINE_AA)
    for i, (x, y) in enumerate(corners):
        cv2.circle(d, (int(x), int(y)), 7, (0, 255, 0), -1)
        cv2.circle(d, (int(x), int(y)), 7, (0, 0, 0), 2)
        cv2.putText(d, str(i + 1), (int(x) + 10, int(y) - 8),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2, cv2.LINE_AA)
    if len(corners) >= 2:
        pts = np.array(corners, dtype=np.int32)
        cv2.polylines(d, [pts], len(corners) == 4, (0, 255, 0), 2)

    labels = TEMPLATES[tname][2]
    msg = (f"{len(corners)+1}/4  {labels[len(corners)]}" if len(corners) < 4
           else "4/4 placed — check the amber lines, then ENTER to save (u=undo r=reset)")
    cv2.rectangle(d, (0, 0), (w, 40), (0, 0, 0), -1)
    cv2.putText(d, msg, (12, 27), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2, cv2.LINE_AA)

    # magnifier so corners can be placed precisely on the line intersection
    if zoom_at is not None:
        mx, my = zoom_at
        r = 60
        x0, y0 = max(0, mx - r), max(0, my - r)
        x1, y1 = min(w, mx + r), min(h, my + r)
        if x1 > x0 and y1 > y0:
            patch = cv2.resize(base[y0:y1, x0:x1], None, fx=zoom, fy=zoom,
                               interpolation=cv2.INTER_NEAREST)
            ph, pw = patch.shape[:2]
            cv2.line(patch, (pw // 2, 0), (pw // 2, ph), (0, 255, 0), 1)
            cv2.line(patch, (0, ph // 2), (pw, ph // 2), (0, 255, 0), 1)
            cv2.rectangle(patch, (0, 0), (pw - 1, ph - 1), (255, 255, 255), 2)
            py, px = 46, w - pw - 10
            if py + ph < h and px > 0:
                d[py:py + ph, px:px + pw] = patch
    return d


def calibrate(video, frame_idx, calib_path, tname):
    cap = cv2.VideoCapture(video)
    if not cap.isOpened():
        sys.exit(f"cannot open {video}")
    cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
    ok, base = cap.read()
    cap.release()
    if not ok:
        sys.exit(f"cannot read frame {frame_idx}")
    h, w = base.shape[:2]

    state = {"corners": [], "mouse": None, "zoom": 4}

    def on_mouse(event, x, y, flags, _):
        state["mouse"] = (x, y)
        if event == cv2.EVENT_LBUTTONDOWN and len(state["corners"]) < 4:
            state["corners"].append([float(x), float(y)])

    cv2.namedWindow(WIN, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(WIN, min(1600, w), min(900, h))
    cv2.setMouseCallback(WIN, on_mouse)
    w_m, l_m, labels, desc = TEMPLATES[tname]
    print("\n".join(["", f"template '{tname}': {desc}  ({w_m} x {l_m} m)",
                     "click these four corners in order:"] +
                    [f"   {i+1}. {s}" for i, s in enumerate(labels)] +
                    ["", "u=undo  r=reset  arrows=nudge  +/-=zoom  ENTER=save  q=quit", ""]))

    while True:
        H = homography(state["corners"], tname) if len(state["corners"]) == 4 else None
        cv2.imshow(WIN, draw_overlay(base, state["corners"], H,
                                     state["mouse"], state["zoom"], tname))
        k = cv2.waitKey(20) & 0xFF
        if k in (ord("q"), 27):
            cv2.destroyAllWindows(); print("quit without saving"); return None
        if k in (ord("u"), 8) and state["corners"]:
            state["corners"].pop()
        if k == ord("r"):
            state["corners"].clear()
        if k in (ord("+"), ord("=")):
            state["zoom"] = min(10, state["zoom"] + 1)
        if k == ord("-"):
            state["zoom"] = max(2, state["zoom"] - 1)
        if state["corners"]:
            dx = dy = 0
            if k == 81: dx = -1
            elif k == 83: dx = 1
            elif k == 82: dy = -1
            elif k == 84: dy = 1
            if dx or dy:
                state["corners"][-1][0] += dx
                state["corners"][-1][1] += dy
        if k in (13, 10, ord("s")) and len(state["corners"]) == 4:
            break

    cv2.destroyAllWindows()
    H = homography(state["corners"], tname)
    calib = load_calib(calib_path)
    calib[os.path.abspath(video)] = {
        "template": tname,
        "template_size_m": [TEMPLATES[tname][0], TEMPLATES[tname][1]],
        "corners_px": state["corners"],
        "frame_size": [w, h],
        "frame_index": frame_idx,
        "H_court_to_image": np.asarray(H, dtype=float).tolist(),
        "clicked_at": dt.datetime.now().isoformat(timespec="seconds"),
    }
    with open(calib_path, "w", encoding="utf-8") as f:
        json.dump(calib, f, indent=1)
    print(f"saved -> {calib_path}")
    print("corners:", [[round(x, 1), round(y, 1)] for x, y in state["corners"]])
    return H


def show(video, calib_path, frame_idx):
    calib = load_calib(calib_path).get(os.path.abspath(video))
    if not calib:
        sys.exit(f"no calibration stored for {video}")
    cap = cv2.VideoCapture(video)
    cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
    ok, base = cap.read(); cap.release()
    if not ok:
        sys.exit("cannot read frame")
    H = np.asarray(calib["H_court_to_image"], dtype=np.float64)
    out = draw_overlay(base, calib["corners_px"], H, tname=calib.get("template", "full"))
    p = os.path.join(HERE, "runs", "calibration_check.jpg")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    cv2.imwrite(p, out)
    print(f"overlay -> {p}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--frame", type=int, default=0)
    ap.add_argument("--calib", default=DEFAULT_CALIB)
    ap.add_argument("--template", choices=list(TEMPLATES), default="half",
                    help="which rectangle you can see; 'half' suits most broadcast angles")
    ap.add_argument("--show", action="store_true", help="render stored calibration and exit")
    a = ap.parse_args()
    if a.show:
        show(a.video, a.calib, a.frame)
    else:
        calibrate(a.video, a.frame, a.calib, a.template)


if __name__ == "__main__":
    main()
