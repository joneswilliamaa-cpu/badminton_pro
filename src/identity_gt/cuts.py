"""
Camera cuts from the pixels, for splitting tracker segments in the manifest.

Why: the perception records' `shot` field can be constant over a whole highlights compilation
(v4_dev_compilation_120 and v4_test_compilation_900 each carry one shot id and zero boundaries),
while the compilation cuts between rallies every few seconds. A tracker id that survives a cut
usually lands on someone else, so a segment must not span one.

The rule is the documented one the identity layer uses (`player_identity_io.scene_cuts`): an
ISOLATED spike in the mean absolute change of a 64x36 grey thumbnail, at least FLOOR grey levels
and RATIO times the median change over the surrounding second; a run of flagged frames is one
transition with a boundary at each end. It is re-implemented here, not imported: the
ground-truth layer imports no identity module, and building the final-test clip's manifest must
not run any part of an identity layer on it. It reads pixels only - no tracker, no detector, no
identity - and it only ever ADDS boundaries (smaller, purer segments).
"""
from __future__ import annotations

from typing import List, Sequence, Tuple

import numpy as np

FLOOR = 5.0
RATIO = 4.0


def thumbnail_diffs(video_path: str, first: int, last: int) -> List[Tuple[int, float]]:
    """(frame, mean absolute grey change from the previous frame) for first+1..last, read
    sequentially once."""
    import cv2
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise FileNotFoundError(video_path)
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(first))
    prev = None
    out: List[Tuple[int, float]] = []
    try:
        for f in range(int(first), int(last) + 1):
            ok, img = cap.read()
            if not ok or img is None:
                break
            g = cv2.resize(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (64, 36),
                           interpolation=cv2.INTER_AREA).astype(np.float32)
            if prev is not None:
                out.append((f, float(np.mean(np.abs(g - prev)))))
            prev = g
    finally:
        cap.release()
    return out


def scene_cuts(diffs: Sequence[Tuple[int, float]], fps: float, floor: float = FLOOR,
               ratio: float = RATIO) -> List[int]:
    if not diffs:
        return []
    vals = np.array([d for _, d in diffs], np.float64)
    half = max(5, int(round(fps)))
    flagged = []
    for i, (f, d) in enumerate(diffs):
        if d < floor:
            continue
        lo, hi = max(0, i - half), min(len(vals), i + half + 1)
        ctx = np.concatenate([vals[lo:i], vals[i + 1:hi]])
        med = float(np.median(ctx)) if ctx.size else 0.0
        if d >= ratio * max(med, 0.25):
            flagged.append(int(f))
    out: List[int] = []
    join = max(3, int(round(0.25 * fps)))
    run: List[int] = []
    for f in flagged:
        if run and f - run[-1] > join:
            out.append(run[0])
            if len(run) > 1:
                out.append(run[-1] + 1)
            run = []
        run.append(f)
    if run:
        out.append(run[0])
        if len(run) > 1:
            out.append(run[-1] + 1)
    return sorted(set(out))
