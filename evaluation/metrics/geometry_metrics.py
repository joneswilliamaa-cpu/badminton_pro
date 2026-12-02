"""Court geometry metrics: keypoint pixel error, error normalised by the court's image diagonal,
homography reprojection error in court metres, and frame-to-frame jitter."""
from __future__ import annotations

from typing import Dict, Optional, Sequence

import numpy as np


def project(H: np.ndarray, pts: np.ndarray) -> np.ndarray:
    p = np.c_[np.asarray(pts, float), np.ones(len(pts))] @ np.asarray(H, float).T
    return p[:, :2] / p[:, 2:3]


def keypoint_errors(pred_px: np.ndarray, gt_px: np.ndarray,
                    mask: Optional[np.ndarray] = None) -> Dict[str, float]:
    pred_px, gt_px = np.asarray(pred_px, float), np.asarray(gt_px, float)
    m = np.ones(len(gt_px), bool) if mask is None else np.asarray(mask, bool)
    if not m.any():
        return {"n": 0, "mean_px": None, "median_px": None, "p90_px": None,
                "mean_normalised": None}
    e = np.linalg.norm(pred_px[m] - gt_px[m], axis=1)
    diag = float(np.linalg.norm(gt_px.max(0) - gt_px.min(0)))
    return {"n": int(m.sum()), "mean_px": float(e.mean()), "median_px": float(np.median(e)),
            "p90_px": float(np.percentile(e, 90)),
            "mean_normalised": float(e.mean() / diag) if diag else None}


def reprojection_error_m(H_img_to_court: np.ndarray, gt_px: np.ndarray,
                         court_m: np.ndarray) -> Dict[str, float]:
    """Where the published image->court homography puts the TRUE image keypoints, versus where
    they are on the court: the error any downstream court coordinate inherits."""
    q = project(H_img_to_court, gt_px)
    e = np.linalg.norm(q - np.asarray(court_m, float), axis=1)
    return {"mean_m": float(e.mean()), "median_m": float(np.median(e)), "max_m": float(e.max())}


def jitter(series: Sequence[np.ndarray]) -> Optional[float]:
    """Mean frame-to-frame displacement of the same points (pixels or metres)."""
    s = [np.asarray(x, float) for x in series if x is not None]
    if len(s) < 2:
        return None
    return float(np.mean([np.linalg.norm(b - a, axis=1).mean() for a, b in zip(s, s[1:])]))
