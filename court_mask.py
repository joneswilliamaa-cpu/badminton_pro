"""
Derive a court region from person detections and use it to reject shuttle false
positives.

Why
    On unseen venues the shuttle model fires on small bright objects in the crowd.
    Measured on a tournament clip: 3.50 detections/frame against one real shuttle,
    with 72.4% outside any plausible court area — 30.5% on the far-left edge and
    38.1% on the far-right, i.e. in the stands.

    Confidence does not separate them (edge p50 0.52 vs in-court 0.50), so raising
    the threshold discards real shuttles at nearly the same rate as false ones.
    Position does separate them cleanly.

How
    Players stand on the court, so aggregated person detections bound it. The
    horizontal extent is the discriminating axis: the court occupies the middle of a
    broadcast frame while the stands sit at the edges. Vertically the region is left
    generous — a clear or lift sends the shuttle far above the players, so only a
    band below the lowest foot is excluded.

    The region is computed once per clip from robust percentiles rather than per
    frame, so a single missed player cannot collapse it.
"""
from __future__ import annotations

import numpy as np


class CourtRegion:
    """Axis-aligned court region inferred from person boxes across a clip."""

    def __init__(self, x0: float, x1: float, y_bottom: float, frame: int):
        self.x0, self.x1, self.y_bottom, self.frame = x0, x1, y_bottom, frame

    def __repr__(self) -> str:
        f = self.frame
        return (f"CourtRegion(x {self.x0:.0f}-{self.x1:.0f} of {f}, "
                f"below y={self.y_bottom:.0f} rejected)")

    def contains(self, x: float, y: float) -> bool:
        return self.x0 <= x <= self.x1 and y <= self.y_bottom

    def filter(self, boxes, scores):
        keep = []
        for i, (x1, y1, x2, y2) in enumerate(boxes):
            if self.contains((x1 + x2) / 2, (y1 + y2) / 2):
                keep.append(i)
        return keep


def build(person_boxes_per_frame, frame_size: int,
          x_margin: float = 0.08, y_margin: float = 0.10,
          max_height_ratio: float = 1.6) -> CourtRegion | None:
    """
    Args:
        person_boxes_per_frame: iterable of per-frame lists of (xyxy, score).
        frame_size: side length of the square working frame (models run at 640).
        x_margin: horizontal padding as a fraction of frame width. Players do not
            reach the sidelines, and a wide smash carries the shuttle past them.
        y_margin: vertical padding below the lowest detected foot.
        max_height_ratio: reject person boxes taller than this multiple of the median.
            Umpires and line judges sit nearer the camera than the players, so they
            appear far larger — measured at 388-461px against a 226px player median on
            one tournament clip. Left in, those 7% of detections widened the court by
            ~11% of frame width and let the edge false positives straight through.

    Returns:
        CourtRegion, or None when too few detections exist to trust the estimate.
    """
    boxes = [b for frame in person_boxes_per_frame for b, _ in frame]
    if len(boxes) < 30:
        return None
    arr = np.asarray(boxes, dtype=np.float64)
    heights = arr[:, 3] - arr[:, 1]

    # drop officials before they define the court
    keep = heights <= max_height_ratio * np.median(heights)
    if keep.sum() >= 20:
        arr = arr[keep]

    cx = (arr[:, 0] + arr[:, 2]) / 2
    feet = arr[:, 3]
    # p5/p95, not p2/p98: the tails are where the remaining non-players sit, and the
    # court only needs to cover where the rally actually happens
    x0 = np.percentile(cx, 5) - x_margin * frame_size
    x1 = np.percentile(cx, 95) + x_margin * frame_size
    y_bottom = np.percentile(feet, 95) + y_margin * frame_size
    return CourtRegion(max(0.0, x0), min(float(frame_size), x1),
                       min(float(frame_size), y_bottom), frame_size)
