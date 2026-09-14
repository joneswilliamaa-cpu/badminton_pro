"""
Geometric sanity check on a court quad, used on manual calibrations.

Why this exists
    It was written to contain two learned court models that have since been deleted,
    and the reason they were deleted is worth keeping: both agreed with themselves on
    footage they had never seen. On one tournament clip the 4-corner model returned
    34/36 frames in agreement on a quad collapsed onto the umpire's chair. The camera
    is static, so a model that fails identically on every frame scores near-perfect
    agreement — AGREEMENT IS NOT CORRECTNESS, and nothing downstream can tell the
    difference.

    A wrong homography does not look wrong in the output JSON. It silently relabels
    every player position, every metre of court coverage and every shot placement with
    plausible-looking numbers. That is worse than a missed detection, which is at
    least visible as an absence.

    The gate also proved it cannot substitute for a correct court: it accepted a large
    convex quad drawn across a FOOTBALL PITCH. It judges shape, and shape alone. Only
    keep it for what it can do — catching a degenerate quad.

What it is used for now
    Courts come from calibrate.py: four clicks, exact by construction. The remaining
    failure mode is a mis-click, and that is what this catches — a corner dropped in
    the wrong place collapses the quad or folds it into a bow-tie, both of which show
    up here before the homography reaches anything downstream.

Where the thresholds come from
    Measured, not chosen. Over all 694 ground-truth courts in dataset_clean/court_corner:

        metric          min      median     max      tournament failure
        area_pct      22.55      28.67    29.19       8.00
        width_pct     60.40      69.17    69.75      22.00
        height_pct    47.63      51.97    52.74         --
        side_ratio     1.64       1.66     2.00         --
        convex          all       true      all       true

    Each floor sits at roughly the geometric midpoint between the ground-truth
    minimum and the observed failure, e.g. sqrt(8.0 x 22.6) = 13.4 for area. That
    leaves ~1.7x headroom below the tightest real court while still rejecting the
    failure by a wide margin on two independent measurements.

    Caveat worth keeping in mind: those 694 courts come from only 3 camera setups,
    all framing the full court. The floors are deliberately well below what that data
    shows so an unseen-but-valid framing is not thrown away. Revisit them once frames
    from more camera positions are labelled.
"""
from __future__ import annotations

from collections import namedtuple

import numpy as np

try:
    import cv2
except ImportError:  # pragma: no cover
    cv2 = None

Check = namedtuple("Check", "ok reason metrics")

# floors set from the measured table above; see the module docstring for provenance
MIN_AREA_PCT = 13.0      # GT floor 22.6, tournament failure 8.0
MIN_WIDTH_PCT = 36.0     # GT floor 60.4, tournament failure 22.0
MIN_HEIGHT_PCT = 25.0    # GT floor 47.6, no failure reference — half the GT floor
MAX_SIDE_RATIO = 8.0     # GT max 2.0; kept loose, only 3 camera setups are represented


def _quad(pts, frame_size):
    W, H = frame_size
    p = np.asarray(pts, dtype=np.float64)
    x, y = p[:, 0], p[:, 1]

    # shoelace over the polygon in its given corner order — a self-intersecting
    # ordering shrinks the area, which is itself the signal we want
    area = 0.5 * abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))
    sides = np.linalg.norm(p - np.roll(p, -1, axis=0), axis=1)
    m = {
        "area_pct": 100.0 * area / float(W * H),
        "width_pct": 100.0 * float(np.ptp(x)) / W,
        "height_pct": 100.0 * float(np.ptp(y)) / H,
        "convex": bool(cv2.isContourConvex(p.astype(np.float32).reshape(-1, 1, 2))),
        "side_ratio": float(sides.max() / max(sides.min(), 1e-6)),
    }

    if m["area_pct"] < MIN_AREA_PCT:
        return Check(False, f"quad covers {m['area_pct']:.1f}% of the frame, "
                            f"expected >{MIN_AREA_PCT:.0f}%", m)
    if m["width_pct"] < MIN_WIDTH_PCT:
        return Check(False, f"quad spans {m['width_pct']:.0f}% of frame width, "
                            f"expected >{MIN_WIDTH_PCT:.0f}%", m)
    if m["height_pct"] < MIN_HEIGHT_PCT:
        return Check(False, f"quad spans {m['height_pct']:.0f}% of frame height, "
                            f"expected >{MIN_HEIGHT_PCT:.0f}%", m)
    if not m["convex"]:
        return Check(False, "quad is self-intersecting — corners are out of order "
                            "or one is misplaced", m)
    if m["side_ratio"] > MAX_SIDE_RATIO:
        return Check(False, f"quad sides differ {m['side_ratio']:.0f}x, "
                            f"too degenerate to be a court", m)
    return Check(True, "", m)


def check(pts, frame_size):
    """
    Args:
        pts: (4,2) court corners in image pixels, in click order.
        frame_size: (width, height) of the frame the points are in.

    Returns:
        Check(ok, reason, metrics). `reason` is empty when ok, and otherwise says
        what was measured and what was expected, so a rejection can be shown to a
        user rather than swallowed.
    """
    if cv2 is None:
        raise RuntimeError("opencv required")
    if pts is None:
        return Check(False, "no court given", {})
    p = np.asarray(pts, dtype=np.float64)
    if p.ndim != 2 or p.shape[1] != 2 or not np.all(np.isfinite(p)):
        return Check(False, "court points are malformed", {})
    if p.shape[0] != 4:
        return Check(False, f"expected 4 corners, got {p.shape[0]}", {})
    return _quad(p, frame_size)


def summary(chk):
    """One line for logs and overlays."""
    if not chk.metrics:
        return "REJECTED — " + chk.reason
    head = (f"area {chk.metrics['area_pct']:.0f}% "
            f"width {chk.metrics['width_pct']:.0f}%")
    return f"{head} | " + ("ACCEPTED" if chk.ok else "REJECTED — " + chk.reason)
