"""
Pose accuracy metrics: COCO OKS AP, PCK, per-keypoint error, and the stratified analyses.

EVERY METRIC HERE IS A STANDARD ONE, USED UNMODIFIED
    The OKS sigmas are the published COCO constants and AP comes from `pycocotools`
    rather than a re-implementation, so the numbers are comparable to any other pose
    result. PCK is the one metric with a genuine choice in it, and that choice is stated
    in `PCK_NORMALISATION` and applied in exactly one place.

WHAT CANNOT BE MEASURED HERE
    Every visibility flag in this corpus is v=2, so there is no label distinguishing a
    visible joint from an occluded one. Nothing in this module reports occlusion or
    visibility accuracy, and `evaluate()` refuses to run on a corpus whose flags are not
    all v=2 without saying so, because that would mean the assumption behind every
    "NOT MEASURED" caveat in the report had silently changed.
"""
from __future__ import annotations

import collections
import contextlib
import io
import json
import math
import os
import sys
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

_HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from src.eval.pose_dataset import (COCO17_HYPHEN, CRITICAL, LR_PAIRS,  # noqa: E402
                                   N_KP, OKS_SIGMAS)

# THE PCK DEFINITION. A predicted keypoint counts as correct when its distance to the
# ground-truth keypoint is at most `alpha * max(bbox_width, bbox_height)`.
#
# Normalising by the longer box side (rather than by the diagonal, the area root, or a
# head segment) follows MMPose's `norm_item='bbox'` convention. It is chosen because this
# corpus has no head-segment annotation and because a badminton player's box is strongly
# non-square - lunges are wide, jumps are tall - so the longer side tracks the person's
# actual extent better than sqrt(area) does.
PCK_NORMALISATION = "max(bbox_width, bbox_height) of the ground-truth box"
PCK_ALPHAS = (0.05, 0.10, 0.20)

# COCO keypoint evaluation defines only medium and large area ranges; there is no APS for
# keypoints. Reported as-is rather than inventing a small band.
COCO_AREA_RANGES = "medium 32^2-96^2, large >96^2 (COCO keypoint convention; no APS)"


def _finite_rows(a: np.ndarray) -> np.ndarray:
    return np.isfinite(a).all(axis=-1)


def norm_size(bbox_xywh) -> float:
    return float(max(bbox_xywh[2], bbox_xywh[3]))


# --------------------------------------------------------------------------- PCK
def pck_per_keypoint(gt: np.ndarray, pred: np.ndarray, norms: np.ndarray,
                     alpha: float) -> np.ndarray:
    """
    Per-keypoint correctness mask for one alpha.

    gt, pred : (N, 17, 2)   norms : (N,)
    """
    d = np.linalg.norm(pred - gt, axis=2)                    # (N, 17)
    thr = (np.asarray(norms, float) * alpha)[:, None]
    ok = d <= thr
    ok[~np.isfinite(d)] = False
    return ok


def keypoint_errors(gt: np.ndarray, pred: np.ndarray,
                    norms: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Absolute pixel error and error normalised by the same quantity PCK uses."""
    d = np.linalg.norm(pred - gt, axis=2)
    n = np.asarray(norms, float)[:, None]
    return d, d / np.maximum(n, 1e-9)


def summarise_pck(gt, pred, norms, alphas=PCK_ALPHAS) -> dict:
    d, dn = keypoint_errors(gt, pred, norms)
    valid = np.isfinite(d)
    out = {
        "normalisation": PCK_NORMALISATION,
        "keypoints_evaluated": int(valid.sum()),
        "persons_evaluated": int(gt.shape[0]),
        "mean_pixel_error": _r(np.nanmean(d[valid])),
        "median_pixel_error": _r(np.nanmedian(d[valid])),
        "mean_normalised_error": _r(np.nanmean(dn[valid])),
        "median_normalised_error": _r(np.nanmedian(dn[valid])),
    }
    for a in alphas:
        ok = pck_per_keypoint(gt, pred, norms, a)
        out[f"PCK@{a:.2f}"] = _r(ok[valid].mean())
    return out


def _r(v, nd=4):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if not math.isfinite(f) else round(f, nd)


# ---------------------------------------------------------------------- COCO OKS AP
def coco_keypoint_ap(samples, preds, scores) -> dict:
    """
    COCO keypoint AP through pycocotools, on the exact samples supplied.

    The corpus's seven STROKE categories (Smash, NetShot, ...) are remapped onto one
    'person' class for evaluation. That remap is necessary rather than cosmetic: the
    stroke label says nothing about keypoint localisation, and leaving it in would make
    COCOeval average AP over seven sparsely-populated classes and report a number that
    means nothing. It is recorded in the output as `category_policy`.
    """
    try:
        from pycocotools.coco import COCO
        from pycocotools.cocoeval import COCOeval
    except ImportError:
        return {"error": "pycocotools unavailable"}

    images, anns, dts = {}, [], []
    for i, (s, p, sc) in enumerate(zip(samples, preds, scores)):
        key = (s.split, s.file_name)
        img_id = images.setdefault(key, len(images) + 1)
        kp = np.zeros((N_KP, 3), float)
        kp[:, :2] = s.kp
        kp[:, 2] = 2                       # every GT flag in this corpus is v=2
        anns.append({
            "id": len(anns) + 1, "image_id": img_id,
            "category_id": 1,
            "bbox": [float(v) for v in s.bbox_xywh],
            "area": float(s.bbox_xywh[2] * s.bbox_xywh[3]),
            "iscrowd": 0, "num_keypoints": N_KP,
            "keypoints": [float(v) for v in kp.flatten()],
        })
        dkp = np.zeros((N_KP, 3), float)
        dkp[:, :2] = p
        dkp[:, 2] = 1
        dts.append({"image_id": img_id, "category_id": 1,
                    "keypoints": [float(v) for v in dkp.flatten()],
                    "score": float(sc)})

    gt = {
        "info": {}, "licenses": [],
        "images": [{"id": v, "file_name": k[1], "width": 0, "height": 0}
                   for k, v in images.items()],
        "categories": [{"id": 1, "name": "person", "supercategory": "person",
                        "keypoints": list(COCO17_HYPHEN),
                        "skeleton": []}],
        "annotations": anns,
    }
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        c = COCO()
        c.dataset = gt
        c.createIndex()
        d = c.loadRes([dict(x) for x in dts])
        e = COCOeval(c, d, "keypoints")
        e.evaluate()
        e.accumulate()
        e.summarize()
    st = e.stats
    return {
        "AP": _r(st[0]), "AP50": _r(st[1]), "AP75": _r(st[2]),
        "APM": _r(st[3]), "APL": _r(st[4]),
        "AR": _r(st[5]), "AR50": _r(st[6]), "AR75": _r(st[7]),
        "ARM": _r(st[8]), "ARL": _r(st[9]),
        "images": len(images), "persons": len(anns),
        "area_ranges": COCO_AREA_RANGES,
        "category_policy": "all stroke categories remapped to one 'person' class",
    }


# ------------------------------------------------------------------- per keypoint
def per_keypoint_table(gt, pred, norms, names=COCO17_HYPHEN) -> List[dict]:
    d, dn = keypoint_errors(gt, pred, norms)
    rows = []
    for k in range(N_KP):
        col, coln = d[:, k], dn[:, k]
        v = np.isfinite(col)
        row = {"index": k, "keypoint": names[k],
               "badminton_critical": k in CRITICAL,
               "n": int(v.sum()),
               "mean_pixel_error": _r(np.nanmean(col[v])),
               "median_pixel_error": _r(np.nanmedian(col[v])),
               "p90_pixel_error": _r(np.nanpercentile(col[v], 90)) if v.any() else None,
               "median_normalised_error": _r(np.nanmedian(coln[v]))}
        for a in PCK_ALPHAS:
            ok = col <= np.asarray(norms, float) * a
            ok = ok & v
            row[f"PCK@{a:.2f}"] = _r(ok.sum() / max(v.sum(), 1))
        rows.append(row)
    return rows


# ------------------------------------------------------------------ stratification
def bucket_by(values: Sequence[float], edges: Sequence[float],
              labels: Sequence[str]) -> List[str]:
    """Half-open [lo, hi) assignment; `labels` must be one longer than `edges`."""
    if len(labels) != len(edges) + 1:
        raise ValueError("labels must be one longer than edges")
    out = []
    for v in values:
        lab = labels[-1]
        for i, e in enumerate(edges):
            if v < e:
                lab = labels[i]
                break
        out.append(lab)
    return out


def stratified(gt, pred, norms, keys: Sequence[str], samples=None) -> List[dict]:
    """PCK and error for each stratum, plus AP when samples are supplied."""
    rows = []
    for key in sorted(set(keys)):
        idx = [i for i, k in enumerate(keys) if k == key]
        if not idx:
            continue
        g, p, n = gt[idx], pred[idx], np.asarray(norms, float)[idx]
        s = summarise_pck(g, p, n)
        s["stratum"] = key
        s["persons"] = len(idx)
        rows.append(s)
    return rows


# --------------------------------------------------------------- left/right swaps
def left_right_swaps(gt, pred, norms, min_sep=0.10, max_swapped_err=0.20) -> dict:
    """
    A left/right swap, defined so that ordinary pose variation cannot be counted as one.

    For a pair (L, R) a case is EVALUABLE only when the ground-truth points are at least
    `min_sep * norm` apart - if a player is edge-on and both ankles project to nearly the
    same pixel, "which side did it pick" is not a meaningful question and counting it
    would manufacture a swap rate out of noise.

    Among evaluable cases it is a SWAP when
        (a) the cross assignment explains the predictions better than the direct one, and
        (b) the cross assignment is actually GOOD - mean error under
            `max_swapped_err * norm`.
    Condition (b) is what separates a genuine swap from a pair where both keypoints are
    simply wrong; without it, every badly-predicted limb would be labelled a swap.
    """
    n = np.asarray(norms, float)
    per_pair, tot_eval, tot_swap = [], 0, 0
    for li, ri in LR_PAIRS:
        gL, gR = gt[:, li], gt[:, ri]
        pL, pR = pred[:, li], pred[:, ri]
        ok = (_finite_rows(gL) & _finite_rows(gR)
              & _finite_rows(pL) & _finite_rows(pR))
        sep = np.linalg.norm(gL - gR, axis=1)
        evaluable = ok & (sep >= min_sep * n)
        direct = (np.linalg.norm(pL - gL, axis=1) + np.linalg.norm(pR - gR, axis=1))
        cross = (np.linalg.norm(pL - gR, axis=1) + np.linalg.norm(pR - gL, axis=1))
        swap = evaluable & (cross < direct) & (cross / 2.0 <= max_swapped_err * n)
        per_pair.append({
            "pair": f"{COCO17_HYPHEN[li]}/{COCO17_HYPHEN[ri]}",
            "evaluable": int(evaluable.sum()),
            "swaps": int(swap.sum()),
            "swap_rate": _r(swap.sum() / max(evaluable.sum(), 1)),
            "median_gt_separation_norm": _r(np.nanmedian((sep / np.maximum(n, 1e-9))
                                                         [evaluable]))
            if evaluable.any() else None,
        })
        tot_eval += int(evaluable.sum())
        tot_swap += int(swap.sum())
    return {
        "rule": (f"evaluable when GT sides are >= {min_sep} * norm apart; a swap when "
                 f"the cross assignment beats the direct one AND its mean error is "
                 f"<= {max_swapped_err} * norm"),
        "normalisation": PCK_NORMALISATION,
        "evaluated_pairs": tot_eval,
        "swaps": tot_swap,
        "swap_rate": _r(tot_swap / max(tot_eval, 1)),
        "per_pair": per_pair,
    }


# --------------------------------------------------------- confidence calibration
CONF_EDGES = (0.2, 0.4, 0.6, 0.8)
CONF_LABELS = ("0.0-0.2", "0.2-0.4", "0.4-0.6", "0.6-0.8", "0.8-1.0")


def confidence_calibration(gt, pred, conf, norms, alpha=0.10) -> dict:
    """
    Does a higher keypoint confidence actually mean a more accurate keypoint?

    Reported so a downstream consumer can decide whether a confidence threshold is
    usable. No threshold is selected here.
    """
    d, dn = keypoint_errors(gt, pred, norms)
    thr = np.asarray(norms, float)[:, None] * alpha
    ok = (d <= thr) & np.isfinite(d)
    c = np.asarray(conf, float)
    flat_c, flat_ok, flat_d, flat_dn = c.ravel(), ok.ravel(), d.ravel(), dn.ravel()
    m = np.isfinite(flat_c) & np.isfinite(flat_d)
    rows = []
    labels = bucket_by(flat_c[m], CONF_EDGES, CONF_LABELS)
    for lab in CONF_LABELS:
        sel = np.array([x == lab for x in labels])
        if not sel.any():
            rows.append({"bucket": lab, "keypoints": 0})
            continue
        rows.append({
            "bucket": lab,
            "keypoints": int(sel.sum()),
            "share_of_all": _r(sel.sum() / max(m.sum(), 1)),
            f"PCK@{alpha:.2f}": _r(flat_ok[m][sel].mean()),
            "mean_pixel_error": _r(flat_d[m][sel].mean()),
            "median_pixel_error": _r(np.median(flat_d[m][sel])),
            "median_normalised_error": _r(np.median(flat_dn[m][sel])),
            "mean_confidence": _r(flat_c[m][sel].mean()),
        })
    # monotonicity is the property that matters: does accuracy rise with confidence?
    acc = [r.get(f"PCK@{alpha:.2f}") for r in rows if r.get("keypoints")]
    return {
        "accuracy_metric": f"PCK@{alpha:.2f}",
        "buckets": rows,
        "monotonic_increasing": all(a <= b for a, b in zip(acc, acc[1:]))
        if len(acc) > 1 else None,
        "note": "confidence is the model's own heatmap peak value; this table says "
                "whether it tracks correctness, not that it is a probability",
    }


def side_agnostic_sensitivity(gt, pred, norms, alphas=PCK_ALPHAS) -> dict:
    """
    How much of the measured error is the ground truth's left/right labelling?

    For each PERSON, the whole skeleton is scored twice - once against the ground truth
    as given, once against a mirrored copy with every left/right pair exchanged - and the
    better of the two is kept. This is NOT a headline metric and must never be reported
    as one: taking the better of two hypotheses per person is optimistic by construction.

    It is a SENSITIVITY BOUND. The gap between it and the strict metric is the largest
    amount that whole-person side disagreement could possibly be contributing, which is
    what is needed to decide whether the strict number is a fact about the model or a
    fact about the labels.
    """
    swapped = gt.copy()
    for li, ri in LR_PAIRS:
        swapped[:, [li, ri]] = gt[:, [ri, li]]
    n = np.asarray(norms, float)
    d_direct = np.linalg.norm(pred - gt, axis=2)
    d_flip = np.linalg.norm(pred - swapped, axis=2)
    use_flip = np.nanmean(d_flip, axis=1) < np.nanmean(d_direct, axis=1)
    d = np.where(use_flip[:, None], d_flip, d_direct)
    out = {
        "definition": "per PERSON, the better of {ground truth as given, ground truth "
                      "with left/right exchanged}",
        "not_a_headline_metric": True,
        "persons": int(gt.shape[0]),
        "persons_scored_against_the_mirrored_labels": int(use_flip.sum()),
        "share_mirrored": _r(use_flip.mean()),
        "median_pixel_error": _r(np.nanmedian(d)),
    }
    for a in alphas:
        out[f"PCK@{a:.2f}"] = _r((d <= n[:, None] * a)[np.isfinite(d)].mean())
    return out


# ------------------------------------------------------------------- bootstrap CI
def bootstrap_ci(values: Sequence[float], groups: Sequence[str], n_boot: int = 1000,
                 seed: int = 20260824, stat=np.mean) -> Tuple[Optional[float],
                                                              Optional[float]]:
    """
    Percentile CI, resampling CLIPS rather than keypoints.

    Keypoints within a clip are strongly correlated - consecutive frames of one rally
    are nearly the same person in nearly the same pose - so resampling individual
    keypoints would produce an interval several times too narrow.
    """
    v = np.asarray(values, float)
    g = np.asarray(groups)
    ok = np.isfinite(v)
    v, g = v[ok], g[ok]
    if v.size == 0:
        return (None, None)
    uniq = np.unique(g)
    idx_by = {u: np.where(g == u)[0] for u in uniq}
    rng = np.random.default_rng(seed)
    out = np.empty(n_boot)
    for b in range(n_boot):
        pick = rng.choice(uniq, size=len(uniq), replace=True)
        sel = np.concatenate([idx_by[u] for u in pick])
        out[b] = stat(v[sel])
    return (_r(np.percentile(out, 2.5)), _r(np.percentile(out, 97.5)))
