"""
Multi-object tracking metrics with ground truth: CLEAR-MOT (MOTA, MOTP, ID switches,
fragmentation), IDF1, and HOTA (DetA, AssA).

Input format, for both ground truth and prediction:
    frames: dict frame_index -> list of (id, [x1, y1, x2, y2])

Similarity is box IoU. Implementations follow the published definitions:
  - CLEAR-MOT: Bernardin & Stiefelhagen 2008 (matching keeps the previous frame's
    correspondences when still valid, then Hungarian on the rest);
  - IDF1: Ristani et al. 2016 (one global GT-id <-> predicted-id bijection maximising
    identity true positives);
  - HOTA: Luiten et al. 2021 (alpha = 0.05..0.95, alignment-score-weighted Hungarian matching).
`motmetrics`/TrackEval are not installed in this environment, so these are implemented here and
pinned by known-answer tests (tests/test_evaluation_framework.py).
"""
from __future__ import annotations

from collections import defaultdict
from typing import Dict, List, Sequence, Tuple

import numpy as np
from scipy.optimize import linear_sum_assignment

from evaluation.metrics.detection_metrics import iou

Frames = Dict[int, List[Tuple[int, Sequence[float]]]]


def _iou_matrix(g, p):
    m = np.zeros((len(g), len(p)))
    for i, (_, gb) in enumerate(g):
        for j, (_, pb) in enumerate(p):
            m[i, j] = iou(gb, pb)
    return m


def clear_mot(gt: Frames, pred: Frames, iou_min: float = 0.5) -> Dict[str, float]:
    frames = sorted(set(gt) | set(pred))
    n_gt = tp = fp = fn = idsw = 0
    iou_sum = 0.0
    last_match: Dict[int, int] = {}          # gt id -> pred id of its last match
    prev_tracked: Dict[int, bool] = {}       # gt id -> matched in its previous GT frame
    ever_tracked = set()
    frag = 0
    for f in frames:
        g = gt.get(f, [])
        p = pred.get(f, [])
        n_gt += len(g)
        m = _iou_matrix(g, p)
        matched_g, matched_p, pairs = set(), set(), []
        # keep correspondences from the previous frame when still valid
        for i, (gid, _) in enumerate(g):
            pid = last_match.get(gid)
            if pid is None:
                continue
            for j, (qid, _) in enumerate(p):
                if qid == pid and j not in matched_p and m[i, j] >= iou_min:
                    matched_g.add(i)
                    matched_p.add(j)
                    pairs.append((i, j))
                    break
        rest_g = [i for i in range(len(g)) if i not in matched_g]
        rest_p = [j for j in range(len(p)) if j not in matched_p]
        if rest_g and rest_p:
            sub = m[np.ix_(rest_g, rest_p)]
            cost = np.where(sub >= iou_min, 1.0 - sub, 1e6)
            r, c = linear_sum_assignment(cost)
            for a, b in zip(r, c):
                if cost[a, b] < 1e6:
                    pairs.append((rest_g[a], rest_p[b]))
                    matched_g.add(rest_g[a])
                    matched_p.add(rest_p[b])
        for i, j in pairs:
            gid, pid = g[i][0], p[j][0]
            if gid in last_match and last_match[gid] != pid:
                idsw += 1
            last_match[gid] = pid
            iou_sum += m[i, j]
        tp += len(pairs)
        fp += len(p) - len(pairs)
        fn += len(g) - len(pairs)
        for i, (gid, _) in enumerate(g):
            now = i in matched_g
            if now and gid in ever_tracked and not prev_tracked.get(gid, True):
                frag += 1                     # tracked again after an interruption
            prev_tracked[gid] = now
            if now:
                ever_tracked.add(gid)
    mota = 1.0 - (fn + fp + idsw) / n_gt if n_gt else None
    return {"MOTA": mota, "MOTP_iou": (iou_sum / tp) if tp else None, "id_switches": idsw,
            "fragmentations": frag, "tp": tp, "fp": fp, "fn": fn, "gt_boxes": n_gt,
            "coverage": tp / n_gt if n_gt else None}


def idf1(gt: Frames, pred: Frames, iou_min: float = 0.5) -> Dict[str, float]:
    gt_ids = sorted({i for v in gt.values() for i, _ in v})
    pr_ids = sorted({i for v in pred.values() for i, _ in v})
    if not gt_ids:
        return {"IDF1": None, "IDP": None, "IDR": None}
    gi = {g: k for k, g in enumerate(gt_ids)}
    pi = {p: k for k, p in enumerate(pr_ids)}
    co = np.zeros((len(gt_ids), len(pr_ids)))
    n_g = sum(len(v) for v in gt.values())
    n_p = sum(len(v) for v in pred.values())
    for f in set(gt) | set(pred):
        for gid, gb in gt.get(f, []):
            for pid, pb in pred.get(f, []):
                if iou(gb, pb) >= iou_min:
                    co[gi[gid], pi[pid]] += 1
    if pr_ids:
        r, c = linear_sum_assignment(-co)
        idtp = float(co[r, c].sum())
    else:
        idtp = 0.0
    idfn, idfp = n_g - idtp, n_p - idtp
    return {"IDF1": 2 * idtp / (2 * idtp + idfp + idfn) if (idtp + idfp + idfn) else None,
            "IDP": idtp / n_p if n_p else None, "IDR": idtp / n_g if n_g else None,
            "IDTP": idtp, "IDFP": idfp, "IDFN": idfn}


def hota(gt: Frames, pred: Frames) -> Dict[str, float]:
    frames = sorted(set(gt) | set(pred))
    gt_ids = sorted({i for v in gt.values() for i, _ in v})
    pr_ids = sorted({i for v in pred.values() for i, _ in v})
    if not gt_ids:
        return {"HOTA": None, "DetA": None, "AssA": None}
    gi = {g: k for k, g in enumerate(gt_ids)}
    pi = {p: k for k, p in enumerate(pr_ids)}
    n_gt_id = np.zeros(len(gt_ids))
    n_pr_id = np.zeros(len(pr_ids))
    potential = np.zeros((len(gt_ids), len(pr_ids)))
    sims = {}
    for f in frames:
        g, p = gt.get(f, []), pred.get(f, [])
        s = _iou_matrix(g, p)
        sims[f] = s
        for gid, _ in g:
            n_gt_id[gi[gid]] += 1
        for pid, _ in p:
            n_pr_id[pi[pid]] += 1
        if s.size:
            denom = s.sum(0)[None, :] + s.sum(1)[:, None] - s
            with np.errstate(divide="ignore", invalid="ignore"):
                frac = np.where(denom > 0, s / denom, 0.0)
            for a, (gid, _) in enumerate(g):
                for b, (pid, _) in enumerate(p):
                    potential[gi[gid], pi[pid]] += frac[a, b]
    with np.errstate(divide="ignore", invalid="ignore"):
        glob = potential / (n_gt_id[:, None] + n_pr_id[None, :] - potential)
    glob = np.nan_to_num(glob)
    alphas = np.arange(0.05, 0.99, 0.05)
    det_a, ass_a, hota_a = [], [], []
    # matches are found once per frame (score uses the global alignment), then thresholded
    matches = {}
    for f in frames:
        g, p = gt.get(f, []), pred.get(f, [])
        s = sims[f]
        if not s.size:
            matches[f] = []
            continue
        score = np.zeros_like(s)
        for a, (gid, _) in enumerate(g):
            for b, (pid, _) in enumerate(p):
                score[a, b] = glob[gi[gid], pi[pid]] * s[a, b]
        # one Hungarian matching per frame on alignment x similarity; alpha thresholds below
        r, c = linear_sum_assignment(-score)
        matches[f] = [(g[a][0], p[b][0], s[a, b]) for a, b in zip(r, c)]
    for al in alphas:
        tp = 0
        mat = defaultdict(float)
        n_g = sum(len(v) for v in gt.values())
        n_p = sum(len(v) for v in pred.values())
        for f in frames:
            for gid, pid, sv in matches[f]:
                if sv >= al - np.finfo(float).eps:
                    tp += 1
                    mat[(gid, pid)] += 1
        fn, fp = n_g - tp, n_p - tp
        deta = tp / (tp + fn + fp) if (tp + fn + fp) else 0.0
        if tp:
            ass = 0.0
            for (gid, pid), c in mat.items():
                ass += c * (c / (n_gt_id[gi[gid]] + n_pr_id[pi[pid]] - c))
            assa = ass / tp
        else:
            assa = 0.0
        det_a.append(deta)
        ass_a.append(assa)
        hota_a.append(np.sqrt(deta * assa))
    return {"HOTA": float(np.mean(hota_a)), "DetA": float(np.mean(det_a)),
            "AssA": float(np.mean(ass_a)), "HOTA_alpha_0.5": float(hota_a[9])}


def all_metrics(gt: Frames, pred: Frames) -> Dict[str, float]:
    out = clear_mot(gt, pred)
    out.update(idf1(gt, pred))
    out.update(hota(gt, pred))
    out["gt_identities"] = len({i for v in gt.values() for i, _ in v})
    out["pred_identities"] = len({i for v in pred.values() for i, _ in v})
    return out
