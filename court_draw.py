"""
Court overlay.

The 32-keypoint skeleton renderer that used to live here went with the learned court
models. What remains draws a court from a known homography — the one four clicks in
calibrate.py produce — so the lines on screen are the regulation court, not whatever
a model happened to predict.
"""
from __future__ import annotations

import numpy as np

try:
    import cv2
except ImportError:  # pragma: no cover
    cv2 = None

LINE = (90, 255, 120)      # court lines
NODE = (40, 200, 255)      # clicked corners
SHADOW = (15, 15, 15)


def _project(H, pts_m):
    p = np.hstack([np.asarray(pts_m, dtype=np.float64), np.ones((len(pts_m), 1))])
    q = (H @ p.T).T
    return q[:, :2] / q[:, 2:3]


def draw_lines(img, H, lines_m, alpha=0.85, thickness=2, colour=LINE):
    """
    Args:
        img: BGR frame, drawn on a copy.
        H: homography mapping court metres -> image pixels.
        lines_m: list of ([x0,y0], [x1,y1]) segments in court metres, e.g. from
            calibrate.template_lines(template_name).

    Returns:
        New BGR frame with the court drawn.
    """
    if cv2 is None:
        raise RuntimeError("opencv required")
    if H is None:
        return img
    layer = img.copy()
    h, w = img.shape[:2]
    lim = 1.5 * float(np.hypot(w, h))
    for a, b in lines_m:
        q = _project(H, np.array([a, b], dtype=np.float64))
        if not np.all(np.isfinite(q)) or np.linalg.norm(q[0] - q[1]) > lim:
            continue
        A = tuple(np.round(q[0]).astype(int)); B = tuple(np.round(q[1]).astype(int))
        cv2.line(layer, A, B, SHADOW, thickness + 2, cv2.LINE_AA)
        cv2.line(layer, A, B, colour, thickness, cv2.LINE_AA)
    return cv2.addWeighted(layer, alpha, img, 1.0 - alpha, 0)


def draw_quad(img, pts, alpha=0.85, thickness=3, radius=6, colour=LINE, labels=False):
    """The four corners themselves, closed in click order. A mis-ordered corner shows
    up as a bow-tie rather than hiding inside a plausible-looking box."""
    if cv2 is None:
        raise RuntimeError("opencv required")
    p = np.round(np.asarray(pts, dtype=np.float64)).astype(int)
    layer = img.copy()
    for i in range(len(p)):
        a, b = tuple(p[i]), tuple(p[(i + 1) % len(p)])
        cv2.line(layer, a, b, SHADOW, thickness + 2, cv2.LINE_AA)
        cv2.line(layer, a, b, colour, thickness, cv2.LINE_AA)
    for i, c in enumerate(p):
        cv2.circle(layer, tuple(c), radius + 2, SHADOW, -1, cv2.LINE_AA)
        cv2.circle(layer, tuple(c), radius, NODE, -1, cv2.LINE_AA)
        if labels:
            cv2.putText(layer, str(i), (c[0] + 9, c[1] - 9),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, NODE, 2, cv2.LINE_AA)
    return cv2.addWeighted(layer, alpha, img, 1.0 - alpha, 0)
