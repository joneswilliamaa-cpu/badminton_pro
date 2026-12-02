"""
A rendered badminton court with an exactly known homography and 24 ground-truth keypoints.

The court lines are drawn as 4 cm wide strips in COURT METRES and projected through the camera
homography, so line thickness shrinks with distance the way it does on a real camera. The camera
is the behind-the-baseline, elevated view the project's court checks assume (far baseline at the
top of the image). Nothing here is footage: every pixel is generated.
"""
from __future__ import annotations

import os
import sys
from typing import Dict, Optional, Sequence, Tuple

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import court_dataset_full as CF                                          # noqa: E402

W_M, L_M = CF.COURT_WIDTH_M, CF.COURT_LENGTH_M
LINE_M = 0.04
GENERATOR_VERSION = "court_scene/1"


def camera_homography(frame_wh: Tuple[int, int], *, far_halfwidth=0.155, near_halfwidth=0.33,
                      far_y=0.28, near_y=0.90, pan_px: float = 0.0, tilt_px: float = 0.0
                      ) -> np.ndarray:
    """court metres -> image pixels for a behind-baseline camera. The doubles outer corners land
    on a trapezoid given as fractions of the frame; pan/tilt shift it in pixels."""
    w, h = frame_wh
    cx = w / 2 + pan_px
    quad = np.array([[cx - far_halfwidth * w, far_y * h + tilt_px],
                     [cx + far_halfwidth * w, far_y * h + tilt_px],
                     [cx + near_halfwidth * w, near_y * h + tilt_px],
                     [cx - near_halfwidth * w, near_y * h + tilt_px]], np.float64)
    corners = np.array([[0, 0], [W_M, 0], [W_M, L_M], [0, L_M]], np.float64)
    return cv2.getPerspectiveTransform(corners.astype(np.float32), quad.astype(np.float32))


def _lines_m():
    """Each court line as a segment in metres (start, end)."""
    xs_full = [0.0, CF.SINGLES_INSET_M, W_M - CF.SINGLES_INSET_M, W_M]
    ys = [0.0, CF.LONG_SERVICE_FROM_BASELINE_M, CF.NET_Y_M - CF.SHORT_SERVICE_FROM_NET_M,
          CF.NET_Y_M + CF.SHORT_SERVICE_FROM_NET_M, L_M - CF.LONG_SERVICE_FROM_BASELINE_M, L_M]
    seg = [((x, 0.0), (x, L_M)) for x in xs_full]
    seg += [((0.0, y), (W_M, y)) for y in ys]
    c = W_M / 2
    seg += [((c, 0.0), (c, CF.NET_Y_M - CF.SHORT_SERVICE_FROM_NET_M)),
            ((c, CF.NET_Y_M + CF.SHORT_SERVICE_FROM_NET_M), (c, L_M))]
    return seg


def _strip(a, b, width):
    a, b = np.asarray(a, float), np.asarray(b, float)
    d = b - a
    n = np.array([-d[1], d[0]]) / (np.linalg.norm(d) + 1e-12) * width / 2
    t = d / (np.linalg.norm(d) + 1e-12) * width / 2
    return np.array([a - n - t, b - n + t, b + n + t, a + n - t])


def render(frame_wh: Tuple[int, int], H: np.ndarray, *, rng: np.random.Generator,
           floor_bgr=(70, 120, 60), surround_bgr=(55, 60, 70), line_bgr=(235, 235, 235),
           noise_sigma: float = 4.0, blur: int = 3, jpeg_quality: Optional[int] = 85,
           draw_court: bool = True, occlude: Optional[Sequence[float]] = None,
           draw_net: bool = True) -> np.ndarray:
    w, h = frame_wh
    img = np.empty((h, w, 3), np.uint8)
    img[:] = surround_bgr
    # a lighter wall band above the far end
    cv2.rectangle(img, (0, 0), (w, int(0.18 * h)), (110, 105, 100), -1)
    margin = np.array([[-2.0, -2.0], [W_M + 2.0, -2.0], [W_M + 2.0, L_M + 2.0], [-2.0, L_M + 2.0]])
    poly = cv2.perspectiveTransform(margin.reshape(-1, 1, 2), H).reshape(-1, 2)
    cv2.fillConvexPoly(img, np.round(poly).astype(np.int32), floor_bgr, cv2.LINE_AA)
    if draw_court:
        for a, b in _lines_m():
            q = cv2.perspectiveTransform(_strip(a, b, LINE_M).reshape(-1, 1, 2), H).reshape(-1, 2)
            cv2.fillConvexPoly(img, np.round(q * 16).astype(np.int32), line_bgr, cv2.LINE_AA, 4)
        if draw_net:
            l = cv2.perspectiveTransform(np.array([[[-0.3, CF.NET_Y_M]], [[W_M + 0.3, CF.NET_Y_M]]]),
                                         H).reshape(-1, 2)
            top = l.copy()
            top[:, 1] -= 0.11 * h
            net = np.array([l[0], l[1], top[1], top[0]])
            overlay = img.copy()
            cv2.fillConvexPoly(overlay, np.round(net).astype(np.int32), (40, 40, 40), cv2.LINE_AA)
            img = cv2.addWeighted(overlay, 0.45, img, 0.55, 0)
            cv2.line(img, tuple(np.round(top[0]).astype(int)), tuple(np.round(top[1]).astype(int)),
                     (240, 240, 240), max(1, h // 240), cv2.LINE_AA)
    if occlude is not None:
        x1, y1, x2, y2 = [int(v) for v in occlude]
        cv2.rectangle(img, (x1, y1), (x2, y2), (30, 30, 30), -1)
    if blur and blur > 1:
        img = cv2.GaussianBlur(img, (blur | 1, blur | 1), 0)
    if noise_sigma:
        img = np.clip(img.astype(np.float32) + rng.normal(0, noise_sigma, img.shape), 0,
                      255).astype(np.uint8)
    if jpeg_quality:
        ok, enc = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, int(jpeg_quality)])
        img = cv2.imdecode(enc, cv2.IMREAD_COLOR)
    return img


def keypoints_px(H: np.ndarray) -> np.ndarray:
    """The 24 ground-truth keypoints in image pixels, in COURT_KEYPOINT_ORDER."""
    return cv2.perspectiveTransform(CF.TEMPLATE_M.reshape(-1, 1, 2), H).reshape(-1, 2)


def scene(frame_wh, rng, **cam) -> Dict:
    H = camera_homography(frame_wh, **cam)
    return {"H_court_to_img": H, "H_img_to_court": np.linalg.inv(H),
            "keypoints_px": keypoints_px(H), "frame_wh": tuple(frame_wh)}
