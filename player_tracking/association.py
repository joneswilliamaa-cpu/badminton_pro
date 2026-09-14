"""
Association cost matrices and Hungarian matching.

The single most important design choice in this file is that IoU is NOT used alone.

Why IoU alone is not enough for badminton
    Two players crossing at the net produce boxes that overlap heavily for several
    frames. During that window IoU is nearly symmetric between the two candidate
    assignments, so the matching decision is close to a coin flip and an ID switch is
    likely. Court position breaks the tie: the players are metres apart on the ground
    plane even when their image boxes overlap, because one is far and one is near.

    That is only true when the homography is valid, so the court term is gated on the
    court model's own fit residual and silently contributes nothing when the court is
    rejected. The fallback is then plain IoU + motion, which is no worse than a
    conventional tracker.
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import linear_sum_assignment

INF_COST = 1e5


def iou_matrix(tracks_xyxy, dets_xyxy):
    """Pairwise IoU. Shapes (T,4) and (D,4) -> (T,D)."""
    T, D = len(tracks_xyxy), len(dets_xyxy)
    if T == 0 or D == 0:
        return np.zeros((T, D), float)
    t = np.asarray(tracks_xyxy, float)[:, None, :]
    d = np.asarray(dets_xyxy, float)[None, :, :]
    lt = np.maximum(t[..., :2], d[..., :2])
    rb = np.minimum(t[..., 2:], d[..., 2:])
    wh = np.clip(rb - lt, 0, None)
    inter = wh[..., 0] * wh[..., 1]
    area_t = np.clip(t[..., 2] - t[..., 0], 0, None) * np.clip(t[..., 3] - t[..., 1], 0, None)
    area_d = np.clip(d[..., 2] - d[..., 0], 0, None) * np.clip(d[..., 3] - d[..., 1], 0, None)
    union = area_t + area_d - inter
    return np.where(union > 0, inter / np.maximum(union, 1e-9), 0.0)


def court_distance_matrix(track_court_xy, det_court_xy):
    """
    Euclidean distance in court metres. Entries are NaN where either side has no court
    position, so the caller can decide what an unknown means rather than being handed a
    silently large or small number.
    """
    T, D = len(track_court_xy), len(det_court_xy)
    out = np.full((T, D), np.nan, float)
    for i, a in enumerate(track_court_xy):
        if a is None:
            continue
        for j, b in enumerate(det_court_xy):
            if b is None:
                continue
            out[i, j] = float(np.hypot(a[0] - b[0], a[1] - b[1]))
    return out


def build_cost(tracks_xyxy, dets_xyxy, track_court_xy, det_court_xy,
               court_weight, max_distance_m, iou_gate, use_court):
    """
    Fused cost in [0, INF_COST].

    base cost   = 1 - IoU
    court term  = min(1, court_distance / max_distance_m)
    fused       = (1 - w) * base + w * court_term      when court is usable
                = base                                  otherwise, per pair

    Pairs are gated to infinity when they fail BOTH the IoU floor and the court
    distance ceiling. Gating on the conjunction rather than on IoU alone is what lets a
    track survive a detector miss that moves the box further than iou_gate allows: if
    the ground position still agrees to within max_distance_m, the pair stays alive.
    """
    iou = iou_matrix(tracks_xyxy, dets_xyxy)
    base = 1.0 - iou
    if not use_court:
        cost = base.copy()
        cost[iou < iou_gate] = INF_COST
        return cost, iou, np.full_like(base, np.nan)

    dist = court_distance_matrix(track_court_xy, det_court_xy)
    known = np.isfinite(dist)
    court_term = np.clip(dist / max(max_distance_m, 1e-6), 0.0, 1.0)
    cost = base.copy()
    cost[known] = ((1.0 - court_weight) * base[known]
                   + court_weight * court_term[known])

    iou_fail = iou < iou_gate
    court_fail = np.where(known, dist > max_distance_m, True)
    cost[iou_fail & court_fail] = INF_COST
    return cost, iou, dist


def hungarian(cost, max_cost=INF_COST - 1.0):
    """
    Optimal assignment, then drop pairs at or above max_cost.

    linear_sum_assignment will happily return a gated pair if that is the only way to
    complete the assignment, so the threshold has to be applied AFTER solving, not by
    trusting the solver to avoid infinities.
    """
    if cost.size == 0:
        return [], list(range(cost.shape[0])), list(range(cost.shape[1]))
    rows, cols = linear_sum_assignment(cost)
    matches = [(int(r), int(c)) for r, c in zip(rows, cols) if cost[r, c] < max_cost]
    m_r = {r for r, _ in matches}
    m_c = {c for _, c in matches}
    un_t = [i for i in range(cost.shape[0]) if i not in m_r]
    un_d = [j for j in range(cost.shape[1]) if j not in m_c]
    return matches, un_t, un_d
