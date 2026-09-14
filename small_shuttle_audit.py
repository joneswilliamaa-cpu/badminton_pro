"""
STEP 15A - small-shuttle detection failure audit.

    python small_shuttle_audit.py --stage manifest
    python small_shuttle_audit.py --stage sizes
    python small_shuttle_audit.py --stage analyze --split valid      # calibration
    python small_shuttle_audit.py --stage frozen  --split test       # ONE pass
    python small_shuttle_audit.py --stage sheets  --split valid
    python small_shuttle_audit.py --stage night

AUDIT ONLY. Nothing here runs in production. No threshold, checkpoint, tile setting or
schema is changed by any code path in this file; `--stage manifest` re-verifies that and
fails loudly if something drifted.

WHY THE STAGE CACHE IS REUSED
    `outputs/shuttle_candidate_audit/stages_{split}.json` already holds, for every image
    in a split, every per-tile detection down to a 0.01 inference floor with the tile
    that produced it, plus the ground-truth boxes. That is exactly what this audit needs
    and re-running the detector to regenerate it would produce the same numbers more
    slowly. The controlled interventions in STEP 12 DO re-run the detector, because they
    change the tiling and the inference resolution - see small_shuttle_intervention.py.

THE THREE-LEVEL DETECTION OUTCOME IS THE POINT OF THIS FILE
    Every ground-truth shuttle is placed in exactly one of

        DETECTED       a post-NMS candidate at the production threshold matches it
        SUB_THRESHOLD  nothing at 0.55, but the detector DID fire on it above the 0.01
                       inference floor - the object was found and then scored away
        NO_RESPONSE    no candidate anywhere near it even at 0.01 - the detector never
                       produced a box for this object at all

    "recall is low because shuttles are small" is compatible with both of the last two
    and they imply completely different fixes, so they are never merged here.
"""
from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import math
import os
import sys

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from pipeline import nms, tile_origins                          # noqa: E402
from shuttle_candidate_audit import (IOU_MATCH, NMS_IOU, NET,   # noqa: E402
                                     OVERLAP, PROD_THRESHOLD, TILE,
                                     iou, production_candidates)
from validation_dataset_audit import clip_and_frame             # noqa: E402

OUT = os.path.join(HERE, "outputs", "small_shuttle_audit")
CAND = os.path.join(HERE, "outputs", "shuttle_candidate_audit")
DATA = os.path.join(HERE, "rfdetr_data", "shuttle_merged")
CKPT = os.path.join(HERE, "runs", "shuttle_medium_1024", "checkpoint_best_total.pth")
MODEL_RES = 1024
FLOOR = 0.01                    # the inference floor the stage cache was built at

# The production tile grid, in 640-space.
AXIS = tile_origins(NET, TILE, OVERLAP)
ORIGINS = [(ox, oy) for oy in AXIS for ox in AXIS]

# Fixed interpretable buckets on equivalent diameter, in 640-space source pixels.
# Chosen AFTER inspecting the distribution (STEP 2): p5 4.2, p50 7.3, p95 10.6 on valid,
# so the mass lands in 4-10 px and the brief's suggested edges resolve it without
# leaving an empty bucket.
BUCKET_EDGES = (4.0, 6.0, 8.0, 10.0, 15.0, 25.0)
BUCKET_NAMES = ("<4px", "4-6px", "6-8px", "8-10px", "10-15px", "15-25px", "25px+")


# ------------------------------------------------------------------ STEP 2 geometry
def box_size(bbox):
    """Every size descriptor the brief asks for, from one xyxy box."""
    w = max(0.0, float(bbox[2]) - float(bbox[0]))
    h = max(0.0, float(bbox[3]) - float(bbox[1]))
    return {"width": round(w, 3), "height": round(h, 3),
            "area": round(w * h, 3),
            "diameter": round(math.sqrt(w * h), 3),
            "max_side": round(max(w, h), 3),
            "min_side": round(min(w, h), 3),
            "aspect_h_over_w": round(h / w, 3) if w > 0 else None}


def to_model_scale(size_px, tile=TILE, model_res=MODEL_RES):
    """
    640-space pixels -> pixels in the detector's own input.

    A tile is CROPPED from the 640 frame (no resampling), then RF-DETR resizes the whole
    tile to `resolution` before the backbone sees it, so the magnification is exactly
    model_res / tile and applies to every tile identically. Full-frame inference is the
    same formula with tile = NET.
    """
    if tile <= 0:
        raise ValueError("tile must be positive")
    return float(size_px) * (float(model_res) / float(tile))


def size_bucket(diameter, edges=BUCKET_EDGES, names=BUCKET_NAMES):
    """Half-open [lo, hi) buckets: a diameter of exactly 4.0 is '4-6px', not '<4px'."""
    if len(names) != len(edges) + 1:
        raise ValueError("names must be one longer than edges")
    for i, e in enumerate(edges):
        if diameter < e:
            return names[i]
    return names[-1]


def seam_geometry(bbox, origins=None, tile=TILE, net=NET):
    """
    Tile exposure for one box: which tiles hold it, whether any holds it WHOLE, and how
    close it comes to a cut.

    `distance_to_nearest_seam` is measured to interior tile edges only. The frame border
    is not a seam - nothing is lost there, the image simply ends - and counting it as one
    is how a tiling audit talks itself into a seam effect that is really a
    frame-edge effect.
    """
    origins = ORIGINS if origins is None else origins
    x1, y1, x2, y2 = (float(v) for v in bbox)
    containing, whole = [], []
    for t, (ox, oy) in enumerate(origins):
        if x2 <= ox or x1 >= ox + tile or y2 <= oy or y1 >= oy + tile:
            continue
        containing.append(t)
        if x1 >= ox and y1 >= oy and x2 <= ox + tile and y2 <= oy + tile:
            whole.append(t)
    # x and y seams are kept apart: the intervention configs are square today but a
    # non-square grid would silently measure the wrong axis if they were merged
    xs = [s for o in {ox for ox, _ in origins} for s in (o, o + tile) if 0 < s < net]
    ys = [s for o in {oy for _, oy in origins} for s in (o, o + tile) if 0 < s < net]
    cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
    dist = min(min((abs(cx - s) for s in xs), default=float("inf")),
               min((abs(cy - s) for s in ys), default=float("inf")))
    return {"tiles_containing": containing,
            "n_tiles_containing": len(containing),
            "tiles_containing_whole": whole,
            "fully_inside_some_tile": bool(whole),
            "cut_by_every_tile_boundary": bool(containing) and not whole,
            "appears_in_overlapping_tiles": len(containing) > 1,
            "distance_to_nearest_seam": round(float(dist), 3)}


def frame_region(bbox, net=NET, grid=3):
    """3x3 named region of the box centre, in 640-space."""
    cx = (float(bbox[0]) + float(bbox[2])) / 2.0
    cy = (float(bbox[1]) + float(bbox[3])) / 2.0
    col = min(grid - 1, max(0, int(cx / (net / grid))))
    row = min(grid - 1, max(0, int(cy / (net / grid))))
    return f"{('top', 'middle', 'bottom')[row]}_{('left', 'centre', 'right')[col]}"


# --------------------------------------------------------------- appearance metrics
def patch_metrics(gray, bbox, context=3.0, min_ctx=24):
    """
    Local appearance around one ground-truth box.

    `contrast_snr` is the quantity that actually matters for a 7 px object: how far the
    object's mean intensity sits from the surrounding ring, in units of the ring's own
    variation. A dark shuttle on a bright floor and a bright shuttle on a dark crowd both
    score high; a shuttle the same brightness as its background scores near zero however
    sharp the image is.
    """
    H, W = gray.shape[:2]
    x1, y1, x2, y2 = (float(v) for v in bbox)
    cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
    side = max(min_ctx, context * max(x2 - x1, y2 - y1))
    ax1, ay1 = int(max(0, round(cx - side / 2))), int(max(0, round(cy - side / 2)))
    ax2, ay2 = int(min(W, round(cx + side / 2))), int(min(H, round(cy + side / 2)))
    ctx = gray[ay1:ay2, ax1:ax2]
    ix1, iy1 = int(max(0, math.floor(x1))), int(max(0, math.floor(y1)))
    ix2, iy2 = int(min(W, math.ceil(x2))), int(min(H, math.ceil(y2)))
    inner = gray[iy1:iy2, ix1:ix2]
    if ctx.size < 9 or inner.size < 1:
        return None
    mask = np.ones(ctx.shape, dtype=bool)
    mask[max(0, iy1 - ay1):max(0, iy2 - ay1), max(0, ix1 - ax1):max(0, ix2 - ax1)] = False
    ring = ctx[mask]
    if ring.size < 4:
        return None
    ctxf = ctx.astype(np.float32)
    lap = cv2.Laplacian(ctxf, cv2.CV_32F)
    # OBJECT sharpness, separate from context texture. `laplacian_var` below is a
    # property of the SURROUNDINGS - a busy crowd scores high on it and a smooth floor
    # scores low - so it measures clutter, not whether this shuttle is motion-blurred.
    # A blurred 7px object shows up as a weak gradient peak on its own outline relative
    # to the gradients already present around it, which is what grad_peak_ratio is.
    gx = cv2.Sobel(ctxf, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(ctxf, cv2.CV_32F, 0, 1, ksize=3)
    mag = cv2.magnitude(gx, gy)
    inner_mag = mag[max(0, iy1 - ay1):max(1, iy2 - ay1),
                    max(0, ix1 - ax1):max(1, ix2 - ax1)]
    ring_mag = mag[mask]
    obj_mu, ring_mu, ring_sd = (float(inner.mean()), float(ring.mean()),
                                float(ring.std()))
    return {
        "grad_peak_object": round(float(inner_mag.max()) if inner_mag.size else 0.0, 3),
        "grad_peak_ratio": round(
            (float(inner_mag.max()) if inner_mag.size else 0.0)
            / max(float(np.percentile(ring_mag, 95)), 1e-6), 4),
        "laplacian_var": round(float(lap.var()), 3),
        "context_std": round(float(ctx.std()), 3),
        "background_ring_std": round(ring_sd, 3),
        "object_mean": round(obj_mu, 2),
        "ring_mean": round(ring_mu, 2),
        "contrast_abs": round(abs(obj_mu - ring_mu), 3),
        "contrast_snr": round(abs(obj_mu - ring_mu) / max(ring_sd, 1e-6), 4),
        "michelson": round(abs(obj_mu - ring_mu) / max(obj_mu + ring_mu, 1e-6), 4),
        "context_px": [ax1, ay1, ax2, ay2],
    }


# -------------------------------------------------------------------- STEP 1 freeze
def sha256(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for blk in iter(lambda: f.read(chunk), b""):
            h.update(blk)
    return h.hexdigest()


def manifest(write=True):
    """
    STEP 1. Every production setting is READ BACK from the file that owns it and
    cross-checked, never restated from memory.
    """
    import yaml
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    sh = cfg["shuttle"]
    from src.config_validation import PRODUCTION_DEFAULTS

    axis = tile_origins(NET, int(sh["tile"]), int(sh["overlap"]))
    m = {
        "task": "STEP 15A small-shuttle failure audit - frozen production baseline",
        "checkpoint": {
            "path": os.path.relpath(CKPT, HERE).replace("\\", "/"),
            "exists": os.path.exists(CKPT),
            "bytes": os.path.getsize(CKPT) if os.path.exists(CKPT) else None,
            "sha256": sha256(CKPT) if os.path.exists(CKPT) else None},
        "confidence_threshold": {
            "config_yaml": float(sh["threshold"]),
            "config_validation_default": float(PRODUCTION_DEFAULTS["shuttle"]),
            "audit_constant": float(PROD_THRESHOLD)},
        "model": {"resolution": int(sh["resolution"]),
                  "num_queries": int(sh["num_queries"]),
                  "architecture": "RF-DETR Medium, single class",
                  "precision": "fp16" if cfg["runtime"]["fp16"] else "fp32"},
        "input_geometry": {
            "source_frame": "native video resolution (variable)",
            "preprocess": "cv2.resize(frame_bgr, (640, 640), INTER_AREA) then BGR->RGB",
            "interpolation": "cv2.INTER_AREA",
            "aspect_ratio_preserved": False,
            "network_frame": [NET, NET],
            "tile": int(sh["tile"]), "overlap": int(sh["overlap"]),
            "tile_origins_per_axis": axis,
            "tiles_per_frame": len(axis) ** 2,
            "tile_resampling": "none - tiles are crops of the 640 frame",
            "model_input_resize": f"tile {sh['tile']}px -> {sh['resolution']}px "
                                  f"inside RF-DETR.predict()",
            "effective_magnification": round(float(sh["resolution"]) / float(sh["tile"]), 4)},
        "postprocess": {"nms_iou": float(sh["nms_iou"]),
                        "nms_scope": "across tiles, per frame",
                        "keep_best_only": bool(sh["keep_best_only"]),
                        "frames_per_batch": int(sh["frames_per_batch"]),
                        "temporal_filter_enabled":
                            bool(cfg["shuttle_temporal_filter"]["enabled"])},
        "evaluation": {"iou_match": IOU_MATCH, "inference_floor_in_stage_cache": FLOOR},
        "declared_production_metrics_on_frozen_test": {
            "precision": 0.728, "recall": 0.677, "f1": 0.702,
            "false_positives_per_frame": 0.243,
            "source": "SHUTTLE_THRESHOLD_055_PRODUCTION_REPORT.md"},
    }
    # cross-checks: any drift here invalidates everything downstream, so it is fatal
    problems = []
    thr = m["confidence_threshold"]
    if not (thr["config_yaml"] == thr["config_validation_default"] == thr["audit_constant"]
            == 0.55):
        problems.append(f"threshold drift: {thr}")
    if (int(sh["tile"]), int(sh["overlap"])) != (TILE, OVERLAP):
        problems.append("tile geometry drift")
    if int(sh["resolution"]) != MODEL_RES:
        problems.append("model resolution drift")
    if not sh["keep_best_only"]:
        problems.append("keep_best_only is no longer true")
    if float(sh["nms_iou"]) != NMS_IOU:
        problems.append("nms_iou drift")
    if not m["checkpoint"]["exists"]:
        problems.append("checkpoint missing")
    m["baseline_verified"] = not problems
    m["problems"] = problems
    if write:
        os.makedirs(OUT, exist_ok=True)
        for p in (os.path.join(OUT, "baseline_manifest.json"),
                  os.path.join(HERE, "SMALL_SHUTTLE_BASELINE_MANIFEST.json")):
            with open(p, "w", encoding="utf-8") as f:
                json.dump(m, f, indent=1)
    return m


# --------------------------------------------------------------- per-GT record build
def load_split(split):
    p = os.path.join(CAND, f"stages_{split}.json")
    if not os.path.exists(p):
        raise SystemExit(f"missing stage cache {p}\n"
                         f"  build it with: python shuttle_candidate_audit.py "
                         f"--stage cache --split {split}")
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def gt_records(split, with_images=True, progress=True):
    """
    One row per ground-truth shuttle, with geometry, detection outcome and (optionally)
    appearance. This is the table every later step aggregates.
    """
    doc = load_split(split)
    root = os.path.join(DATA, split)
    rows = []
    for k, r in enumerate(doc["frames"]):
        ranked, stages, _sup = production_candidates(r)
        raw = r["raw"]
        gray = None
        if with_images:
            img = cv2.imread(os.path.join(root, r["file_name"]), cv2.IMREAD_GRAYSCALE)
            gray = img if img is not None else None
        for gi, g in enumerate(r["gt"]):
            sz = box_size(g)
            # --- three-level outcome
            hit = [(i, c) for i, c in enumerate(ranked) if iou(c["bbox"], g) >= IOU_MATCH]
            floor_hit = [c for c in raw if iou(c["bbox"], g) >= IOU_MATCH]
            if hit:
                outcome = "DETECTED"
                rank, best = hit[0][0] + 1, max(hit, key=lambda t: t[1]["score"])[1]
                score, loc = best["score"], iou(best["bbox"], g)
            elif floor_hit:
                outcome = "SUB_THRESHOLD"
                best = max(floor_hit, key=lambda c: c["score"])
                rank, score, loc = None, best["score"], iou(best["bbox"], g)
            else:
                outcome = "NO_RESPONSE"
                rank, score, loc, best = None, None, None, None
            emitted = bool(ranked) and iou(ranked[0]["bbox"], g) >= IOU_MATCH
            geo = seam_geometry(g)
            row = {
                "split": split, "file_name": r["file_name"], "clip": r["clip"],
                "frame_number": r["frame_number"], "gt_index": gi,
                "bbox": g, **sz,
                "diameter_model_px": round(to_model_scale(sz["diameter"]), 3),
                "max_side_model_px": round(to_model_scale(sz["max_side"]), 3),
                "size_bucket": size_bucket(sz["diameter"]),
                "region": frame_region(g),
                "outcome": outcome, "detected": outcome == "DETECTED",
                "emitted_by_production": emitted,
                "candidate_rank": rank,
                "best_score": score,
                "localisation_iou": None if loc is None else round(loc, 4),
                "localisation_error_px": (
                    None if best is None else
                    round(math.hypot((best["bbox"][0] + best["bbox"][2]) / 2
                                     - (g[0] + g[2]) / 2,
                                     (best["bbox"][1] + best["bbox"][3]) / 2
                                     - (g[1] + g[3]) / 2), 3)),
                "gt_on_frame": len(r["gt"]),
                "candidates_on_frame": len(ranked),
                **{f"tile_{k2}": v for k2, v in geo.items()
                   if k2 not in ("tiles_containing", "tiles_containing_whole")},
            }
            if gray is not None:
                pm = patch_metrics(gray, g)
                if pm:
                    row.update({k2: v for k2, v in pm.items() if k2 != "context_px"})
            rows.append(row)
        if progress and (k + 1) % 500 == 0:
            print(f"   {k+1}/{len(doc['frames'])} frames", flush=True)
    _add_motion(rows)
    return rows, doc


def _add_motion(rows):
    """
    Frame-to-frame displacement, where the corpus actually contains the neighbour.

    The corpus is sampled frames, not contiguous video, so most rows have no usable
    neighbour. Those get null rather than an interpolated guess, and the motion analysis
    reports how many rows it could use.
    """
    by_clip = collections.defaultdict(dict)
    for r in rows:
        if r["gt_on_frame"] == 1:          # unambiguous correspondence only
            by_clip[r["clip"]][r["frame_number"]] = r
    for _clip, d in by_clip.items():
        for fn, r in d.items():
            best = None
            for step in (1, 2, 3):
                for nb in (fn - step, fn + step):
                    o = d.get(nb)
                    if o is None:
                        continue
                    px = math.hypot((o["bbox"][0] + o["bbox"][2]) / 2
                                    - (r["bbox"][0] + r["bbox"][2]) / 2,
                                    (o["bbox"][1] + o["bbox"][3]) / 2
                                    - (r["bbox"][1] + r["bbox"][3]) / 2) / step
                    if best is None or px < best[0]:
                        best = (px, step)
                if best:
                    break
            if best:
                r["displacement_px_per_frame"] = round(best[0], 3)
                r["displacement_gap_frames"] = best[1]


# ------------------------------------------------------------------ stats helpers
def wilson(k, n, z=1.96):
    if n == 0:
        return (None, None)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    hw = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (round(max(0.0, c - hw), 4), round(min(1.0, c + hw), 4))


def _z_for(alpha_two_sided):
    """Normal quantile at 1 - alpha/2, by bisection on erfc. Avoids a scipy dependency."""
    target = alpha_two_sided
    lo, hi = 0.0, 8.0
    for _ in range(80):
        mid = (lo + hi) / 2.0
        if math.erfc(mid / math.sqrt(2)) > target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def med(xs):
    xs = [x for x in xs if x is not None]
    return round(float(np.median(xs)), 4) if xs else None


def mannwhitney_u(a, b):
    """
    Rank-sum with a normal approximation and tie correction. Written out rather than
    imported because scipy is not in these venvs, and a t-test on Laplacian variance
    would be wrong - the distributions are heavily skewed.
    """
    a = [x for x in a if x is not None]
    b = [x for x in b if x is not None]
    n1, n2 = len(a), len(b)
    if n1 < 8 or n2 < 8:
        return {"n1": n1, "n2": n2, "u": None, "z": None, "p_two_sided": None,
                "rank_biserial": None, "note": "too few samples"}
    allv = np.array(a + b, dtype=float)
    order = allv.argsort(kind="mergesort")
    ranks = np.empty(len(allv), dtype=float)
    i = 0
    while i < len(allv):
        j = i
        while j + 1 < len(allv) and allv[order[j + 1]] == allv[order[i]]:
            j += 1
        ranks[order[i:j + 1]] = (i + j) / 2.0 + 1.0
        i = j + 1
    r1 = float(ranks[:n1].sum())
    u1 = r1 - n1 * (n1 + 1) / 2.0
    mu = n1 * n2 / 2.0
    _, counts = np.unique(allv, return_counts=True)
    tie = float(sum(c ** 3 - c for c in counts))
    n = n1 + n2
    var = n1 * n2 / 12.0 * ((n + 1) - tie / (n * (n - 1)))
    if var <= 0:
        return {"n1": n1, "n2": n2, "u": u1, "z": None, "p_two_sided": None,
                "rank_biserial": None, "note": "zero variance"}
    z = (u1 - mu) / math.sqrt(var)
    p = math.erfc(abs(z) / math.sqrt(2))
    return {"n1": n1, "n2": n2, "u": round(u1, 1), "z": round(z, 3),
            "p_two_sided": float(f"{p:.3g}"),
            "rank_biserial": round(2 * u1 / (n1 * n2) - 1, 4)}


def write_csv(path, rows, cols=None):
    if not rows:
        return
    cols = cols or list(rows[0])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


# ------------------------------------------------------------------ STEP 3/4 curves
def size_metrics(rows):
    """Per-bucket recall plus the continuous curve, both with Wilson intervals."""
    buckets = []
    for name in BUCKET_NAMES:
        sub = [r for r in rows if r["size_bucket"] == name]
        if not sub:
            buckets.append({"bucket": name, "gt": 0})
            continue
        tp = [r for r in sub if r["detected"]]
        lo, hi = wilson(len(tp), len(sub))
        buckets.append({
            "bucket": name, "gt": len(sub), "tp": len(tp), "fn": len(sub) - len(tp),
            "recall": round(len(tp) / len(sub), 4), "recall_ci_lo": lo, "recall_ci_hi": hi,
            "production_emitted_recall": round(
                sum(r["emitted_by_production"] for r in sub) / len(sub), 4),
            "sub_threshold": sum(r["outcome"] == "SUB_THRESHOLD" for r in sub),
            "no_response": sum(r["outcome"] == "NO_RESPONSE" for r in sub),
            "no_response_share": round(
                sum(r["outcome"] == "NO_RESPONSE" for r in sub) / len(sub), 4),
            "median_diameter_px": med([r["diameter"] for r in sub]),
            "median_diameter_model_px": med([r["diameter_model_px"] for r in sub]),
            "median_confidence_of_tp": med([r["best_score"] for r in tp]),
            "median_localisation_error_px": med([r["localisation_error_px"] for r in tp]),
            "median_contrast_snr": med([r.get("contrast_snr") for r in sub]),
        })
    # continuous: 1 px sliding window at 0.5 px steps
    diam = sorted(r["diameter"] for r in rows)
    curve = []
    if diam:
        lo_d, hi_d = max(1.0, diam[0]), min(20.0, diam[-1])
        x = lo_d
        while x <= hi_d + 1e-9:
            sub = [r for r in rows if abs(r["diameter"] - x) <= 0.75]
            if len(sub) >= 25:
                k = sum(r["detected"] for r in sub)
                cl, ch = wilson(k, len(sub))
                curve.append({"diameter_px": round(x, 2), "n": len(sub),
                              "recall": round(k / len(sub), 4),
                              "ci_lo": cl, "ci_hi": ch,
                              "diameter_model_px": round(to_model_scale(x), 2)})
            x += 0.5
    return buckets, curve


def collapse_point(curve, target=0.5):
    """
    Largest diameter at which the local recall curve is still below `target` and stays
    below for every smaller diameter measured. Returns None when the curve never crosses,
    which is a real answer and is reported as such.
    """
    below = [c for c in curve if c["recall"] < target]
    if not below or not curve:
        return None
    cut = max(c["diameter_px"] for c in below)
    if any(c["recall"] >= target for c in curve if c["diameter_px"] < cut):
        return {"diameter_px": round(cut, 2), "monotone": False,
                "note": "curve crosses the target more than once; treat as indicative"}
    return {"diameter_px": round(cut, 2), "monotone": True,
            "diameter_model_px": round(to_model_scale(cut), 2)}


def logistic_fit(rows, iters=200):
    """
    Plain Newton IRLS on detected ~ diameter. Two parameters, no regularisation, no
    feature engineering - the brief explicitly does not want a complex model here. The
    only quantity read off it is the diameter at p = 0.5.
    """
    x = np.array([r["diameter"] for r in rows], dtype=float)
    y = np.array([1.0 if r["detected"] else 0.0 for r in rows])
    if len(x) < 30 or y.min() == y.max():
        return None
    X = np.column_stack([np.ones_like(x), x])
    b = np.zeros(2)
    for _ in range(iters):
        p = 1.0 / (1.0 + np.exp(-np.clip(X @ b, -30, 30)))
        w = np.clip(p * (1 - p), 1e-9, None)
        try:
            step = np.linalg.solve((X * w[:, None]).T @ X, X.T @ (y - p))
        except np.linalg.LinAlgError:
            return None
        b = b + step
        if np.abs(step).max() < 1e-9:
            break
    if abs(b[1]) < 1e-9:
        return None
    p50 = -b[0] / b[1]
    return {"intercept": round(float(b[0]), 4), "slope_per_px": round(float(b[1]), 4),
            "diameter_at_p50_px": round(float(p50), 3),
            "diameter_at_p50_model_px": round(to_model_scale(float(p50)), 2),
            "odds_ratio_per_px": round(float(math.exp(b[1])), 4),
            "note": "two-parameter fit on diameter alone; descriptive, not causal"}


# --------------------------------------------------------------- STEP 5 tile geometry
def tile_analysis(rows, band=None, n_comparisons=6):
    """
    Seam exposure of misses against seam exposure of the ground truth as a whole.

    The control is the point. A seam effect only exists if a shuttle NEAR a seam fails
    more often than a shuttle of the SAME SIZE away from one, so every comparison here is
    run inside a size band as well as over the pool.
    """
    def block(sub, label):
        if not sub:
            return {"stratum": label, "n": 0}
        near = [r for r in sub if r["tile_distance_to_nearest_seam"] <= 8]
        cut = [r for r in sub if r["tile_cut_by_every_tile_boundary"]]
        multi = [r for r in sub if r["tile_appears_in_overlapping_tiles"]]
        def rec(s):
            return round(sum(x["detected"] for x in s) / len(s), 4) if s else None
        far = [r for r in sub if r["tile_distance_to_nearest_seam"] > 8]
        r_near, r_far = rec(near), rec(far)
        # Newcombe's hybrid-score interval on the DIFFERENCE of two proportions. A point
        # estimate of "excess miss probability" with no interval is how a 3 pp wobble on
        # 168 samples gets written up as a tiling defect.
        # The strata below are six comparisons of the same hypothesis, so the interval is
        # also reported Bonferroni-adjusted. Without it, one stratum in six crossing zero
        # at 95% is the expected outcome under no effect at all, not evidence.
        def diff_ci(z):
            l1, u1 = wilson(len(near) - sum(x["detected"] for x in near), len(near), z)
            l2, u2 = wilson(len(far) - sum(x["detected"] for x in far), len(far), z)
            m1, m2 = 1 - r_near, 1 - r_far
            return (round(m1 - m2 - math.sqrt((m1 - l1) ** 2 + (u2 - m2) ** 2), 4),
                    round(m1 - m2 + math.sqrt((u1 - m1) ** 2 + (m2 - l2) ** 2), 4))

        d_lo = d_hi = b_lo = b_hi = None
        if near and far:
            d_lo, d_hi = diff_ci(1.96)
            # two-sided alpha 0.05 / n_comparisons -> z from the normal quantile
            zb = _z_for(0.05 / max(n_comparisons, 1))
            b_lo, b_hi = diff_ci(zb)
        return {"stratum": label, "n": len(sub),
                "recall_overall": rec(sub),
                "n_within_8px_of_seam": len(near),
                "seam_exposure_share": round(len(near) / len(sub), 4),
                "recall_near_seam": r_near, "recall_away_from_seam": r_far,
                "excess_miss_probability_near_seam": (
                    None if (r_near is None or r_far is None)
                    else round((1 - r_near) - (1 - r_far), 4)),
                "excess_miss_ci_lo": d_lo, "excess_miss_ci_hi": d_hi,
                "excess_miss_significant_95": (None if d_lo is None
                                               else bool(d_lo > 0 or d_hi < 0)),
                "excess_miss_bonf_lo": b_lo, "excess_miss_bonf_hi": b_hi,
                "excess_miss_significant_bonferroni": (
                    None if b_lo is None else bool(b_lo > 0 or b_hi < 0)),
                "n_cut_by_every_tile": len(cut),
                "recall_when_cut_by_every_tile": rec(cut),
                "n_in_overlapping_tiles": len(multi),
                "recall_in_overlapping_tiles": rec(multi),
                "median_diameter_near_seam": med([r["diameter"] for r in near]),
                "median_diameter_away": med([r["diameter"] for r in far])}
    out = [block(rows, "ALL")]
    for name in BUCKET_NAMES:
        sub = [r for r in rows if r["size_bucket"] == name]
        if len(sub) >= 30:
            out.append(block(sub, f"size={name}"))
    if band:
        out.append(block([r for r in rows if band[0] <= r["diameter"] < band[1]],
                         f"size={band[0]}-{band[1]}px"))
    return out


# ------------------------------------------------------------- STEP 6 frame location
def location_analysis(rows):
    out = []
    for reg in sorted({r["region"] for r in rows}):
        sub = [r for r in rows if r["region"] == reg]
        k = sum(r["detected"] for r in sub)
        lo, hi = wilson(k, len(sub))
        # size-controlled: recall inside the 6-8 px band only
        band = [r for r in sub if 6.0 <= r["diameter"] < 8.0]
        out.append({"region": reg, "gt": len(sub), "tp": k, "fn": len(sub) - k,
                    "recall": round(k / len(sub), 4), "ci_lo": lo, "ci_hi": hi,
                    "false_negative_rate": round(1 - k / len(sub), 4),
                    "median_diameter_px": med([r["diameter"] for r in sub]),
                    "median_contrast_snr": med([r.get("contrast_snr") for r in sub]),
                    "median_background_ring_std": med([r.get("background_ring_std")
                                                       for r in sub]),
                    "n_in_6_8px_band": len(band),
                    "recall_in_6_8px_band": (round(sum(r["detected"] for r in band)
                                                   / len(band), 4) if band else None)})
    return out


# --------------------------------------------------- STEP 7/9 appearance, size-controlled
def appearance_analysis(rows, bands=((4, 6), (6, 8), (8, 10), (4, 10))):
    """
    Does anything about the IMAGE predict failure once size is held fixed?

    Comparing all TPs with all FNs would only re-discover that FNs are smaller. Every
    comparison below is inside a diameter band, and the effect size reported is the
    rank-biserial correlation, which does not care about the shape of the distribution.
    """
    metrics = ("contrast_snr", "contrast_abs", "grad_peak_ratio", "grad_peak_object",
               "laplacian_var", "background_ring_std", "michelson", "aspect_h_over_w",
               "displacement_px_per_frame")
    out = []
    for lo, hi in bands:
        sub = [r for r in rows if lo <= r["diameter"] < hi]
        tp = [r for r in sub if r["detected"]]
        fn = [r for r in sub if not r["detected"]]
        for m in metrics:
            a = [r.get(m) for r in tp if r.get(m) is not None]
            b = [r.get(m) for r in fn if r.get(m) is not None]
            st = mannwhitney_u(a, b)
            out.append({"band": f"{lo}-{hi}px", "metric": m,
                        "n_tp": len(a), "n_fn": len(b),
                        "median_tp": med(a), "median_fn": med(b),
                        "rank_biserial": st["rank_biserial"],
                        "p_two_sided": st["p_two_sided"],
                        "z": st["z"],
                        "note": st.get("note", "")})
    return out


# ------------------------------------------------------------------ STEP 11 taxonomy
def build_taxonomy(rows, thresholds):
    """
    One primary label per false negative, assigned by the ORDERED rules below.

    Ordering is not cosmetic - it decides which cause gets the credit when two apply, and
    a bad order manufactured a "tile boundary" finding in an earlier audit. The order here
    is by strength of the measured evidence, hardest first:

      1 ANNOTATION_UNCERTAIN  a degenerate box. Not a detector failure at all.
      2 TILE_EFFECT           no tile contains the whole object. A mechanism, verified per
                              box, not a distance-to-seam heuristic.
      3 TINY / SMALL          below the measured recall-collapse diameter. Size is placed
                              above the appearance rules because it is the factor with the
                              largest measured effect; the co-occurrence table below
                              reports the overlap so the reader can see what the ordering
                              absorbed.
      5 CLUTTERED_BACKGROUND  background variation above the p90 of same-size true
                              positives. Placed ahead of contrast and blur because it has
                              the strongest SIZE-CONTROLLED effect of the three
                              (rank-biserial -0.34 to -0.45, p < 1e-13 on validation).
      6 LOW_CONTRAST          object-to-background separation below the p10 of same-size
                              true positives.
      7 BLURRED               object gradient peak below the p10 of same-size true
                              positives. This uses grad_peak_ratio, an OBJECT property.
                              `laplacian_var` is not used here: it measures the texture of
                              the surroundings, and false negatives score HIGHER on it,
                              so using it as a blur rule would label busy backgrounds as
                              motion blur.
      8 OTHER                 above collapse, whole inside a tile, sharp, in contrast and
                              on a clean background - unexplained by anything measured.
      - UNKNOWN               appearance metrics unavailable for the row.

    Occlusion is deliberately NOT in the automatic order: this corpus has no occlusion
    annotation and no person boxes, so it cannot be measured at population scale. It is
    estimated from the blind visibility sample instead and reported separately.
    """
    tiny, collapse = thresholds["tiny_px"], thresholds["collapse_px"]
    snr_cut = thresholds["contrast_snr_p10"]
    blur_cut = thresholds["grad_peak_ratio_p10"]
    clutter_cut = thresholds["background_ring_std_p90"]
    labelled = []
    for r in rows:
        if r["detected"]:
            continue
        has_app = r.get("contrast_snr") is not None
        if r["min_side"] <= 1.0 or r["area"] <= 2.0:
            lab, why = ("FALSE_NEGATIVE_ANNOTATION_UNCERTAIN",
                        f"min_side {r['min_side']}px, area {r['area']}px^2 - "
                        f"a box this degenerate cannot be a shuttle outline")
        elif r["tile_cut_by_every_tile_boundary"]:
            lab, why = ("FALSE_NEGATIVE_TILE_EFFECT",
                        "no tile contains the whole box")
        elif r["diameter"] < tiny:
            lab, why = ("FALSE_NEGATIVE_TINY",
                        f"diameter {r['diameter']}px < {tiny}px "
                        f"({r['diameter_model_px']}px in model input)")
        elif r["diameter"] < collapse:
            lab, why = ("FALSE_NEGATIVE_SMALL",
                        f"diameter {r['diameter']}px < collapse point {collapse}px")
        elif not has_app:
            lab, why = ("UNKNOWN", "appearance metrics unavailable for this row")
        elif r["background_ring_std"] > clutter_cut:
            lab, why = ("FALSE_NEGATIVE_CLUTTERED_BACKGROUND",
                        f"background_ring_std {r['background_ring_std']} > p90 of "
                        f"same-size TPs ({clutter_cut})")
        elif r["contrast_snr"] < snr_cut:
            lab, why = ("FALSE_NEGATIVE_LOW_CONTRAST",
                        f"contrast_snr {r['contrast_snr']} < p10 of same-size TPs "
                        f"({snr_cut})")
        elif r["grad_peak_ratio"] < blur_cut:
            lab, why = ("FALSE_NEGATIVE_BLURRED",
                        f"grad_peak_ratio {r['grad_peak_ratio']} < p10 of same-size TPs "
                        f"({blur_cut})")
        else:
            lab, why = ("FALSE_NEGATIVE_OTHER",
                        "above collapse diameter, whole inside a tile, sharp and in "
                        "contrast - unexplained by any measured factor")
        labelled.append({**r, "miss_category": lab, "miss_evidence": why})
    return labelled


def taxonomy_summary(labelled, n_fn):
    c = collections.Counter(x["miss_category"] for x in labelled)
    rows = []
    for k, v in c.most_common():
        sub = [x for x in labelled if x["miss_category"] == k]
        rows.append({
            "category": k, "count": v, "share_of_misses": round(v / max(n_fn, 1), 4),
            "median_diameter_px": med([x["diameter"] for x in sub]),
            "median_diameter_model_px": med([x["diameter_model_px"] for x in sub]),
            "share_no_response": round(sum(x["outcome"] == "NO_RESPONSE" for x in sub)
                                       / len(sub), 4),
            "median_contrast_snr": med([x.get("contrast_snr") for x in sub]),
            "example": sub[0]["file_name"],
            "evidence": sub[0]["miss_evidence"]})
    return rows


def cooccurrence(labelled, thresholds):
    """What the ordering absorbed: how many misses satisfy each condition regardless of
    which label finally won."""
    def n(pred):
        return sum(1 for x in labelled if pred(x))
    t, c = thresholds["tiny_px"], thresholds["collapse_px"]
    s = thresholds["contrast_snr_p10"]
    b = thresholds["grad_peak_ratio_p10"]
    k = thresholds["background_ring_std_p90"]
    tot = max(len(labelled), 1)
    conds = {
        "degenerate_annotation": lambda x: x["min_side"] <= 1.0 or x["area"] <= 2.0,
        "cut_by_every_tile": lambda x: x["tile_cut_by_every_tile_boundary"],
        "within_8px_of_seam": lambda x: x["tile_distance_to_nearest_seam"] <= 8,
        f"diameter_under_{t}px": lambda x: x["diameter"] < t,
        f"diameter_under_{c}px": lambda x: x["diameter"] < c,
        "clutter_above_tp_p90": lambda x: (x.get("background_ring_std") is not None
                                           and x["background_ring_std"] > k),
        "contrast_below_tp_p10": lambda x: (x.get("contrast_snr") is not None
                                            and x["contrast_snr"] < s),
        "object_blur_below_tp_p10": lambda x: (x.get("grad_peak_ratio") is not None
                                               and x["grad_peak_ratio"] < b),
        "detector_gave_no_response_at_0.01": lambda x: x["outcome"] == "NO_RESPONSE",
    }
    return [{"condition": k, "n_misses_satisfying": n(v),
             "share_of_misses": round(n(v) / tot, 4)} for k, v in conds.items()]


# ------------------------------------------------------------------- STEP 10 domain
def domain_analysis(rows):
    """
    Per-clip brightness with recall beside it. Clips are the only domain label this
    corpus carries; venue and camera are not recorded, so anything stronger than
    "brighter clips vs darker clips" would be invented.
    """
    by = collections.defaultdict(list)
    for r in rows:
        by[r["clip"]].append(r)
    per = []
    for clip, sub in by.items():
        if len(sub) < 10:
            continue
        k = sum(x["detected"] for x in sub)
        per.append({"clip": clip, "gt": len(sub), "recall": round(k / len(sub), 4),
                    "median_ring_mean": med([x.get("ring_mean") for x in sub]),
                    "median_diameter_px": med([x["diameter"] for x in sub]),
                    "median_contrast_snr": med([x.get("contrast_snr") for x in sub])})
    per.sort(key=lambda d: (d["median_ring_mean"] is None, d["median_ring_mean"] or 0.0))
    covered = sum(p["gt"] for p in per)
    tercile = max(1, len(per) // 3)

    def agg(chunk, label):
        gt = sum(c["gt"] for c in chunk)
        if not gt:
            return {"stratum": label, "clips": 0}
        tp = sum(c["recall"] * c["gt"] for c in chunk)
        return {"stratum": label, "clips": len(chunk), "gt": gt,
                "recall": round(tp / gt, 4),
                "median_clip_brightness": med([c["median_ring_mean"] for c in chunk]),
                "median_diameter_px": med([c["median_diameter_px"] for c in chunk]),
                "status": "MEASURED"}

    return {"per_clip": per,
            "brightness_terciles": [agg(per[:tercile], "darkest_third"),
                                    agg(per[tercile:-tercile] or [], "middle_third"),
                                    agg(per[-tercile:], "brightest_third")],
            "clips_with_at_least_10_gt": len(per),
            "gt_covered_by_those_clips": covered,
            "venue_camera_labels": "UNKNOWN - not recorded in the corpus",
            "indoor_outdoor_labels": "UNKNOWN - not recorded in the corpus"}


# ---------------------------------------------------------------- STEP 8/9 sampling
def deterministic_sample(rows, n, key):
    """
    Evenly spaced picks from a list sorted by (key, file_name, gt_index).

    Even spacing over a sort key, not a random draw: it is reproducible without carrying
    a seed, and it spans the range of the key instead of clustering in its mode.
    """
    pool = sorted(rows, key=lambda r: (key(r), r["file_name"], r["gt_index"]))
    if not pool:
        return []
    if len(pool) <= n:
        return pool
    step = len(pool) / float(n)
    return [pool[min(len(pool) - 1, int(i * step + step / 2))] for i in range(n)]


def crop_panel(split, r, half=32, scale=6, colour=None):
    """One magnified crop with the ground-truth box drawn, for a contact sheet."""
    img = cv2.imread(os.path.join(DATA, split, r["file_name"]))
    if img is None:
        return None
    H, W = img.shape[:2]
    cx = int(round((r["bbox"][0] + r["bbox"][2]) / 2))
    cy = int(round((r["bbox"][1] + r["bbox"][3]) / 2))
    # pad rather than clip: a shuttle near the frame edge would otherwise yield a
    # smaller panel and every panel must tile into a fixed grid
    x1, y1, x2, y2 = cx - half, cy - half, cx + half, cy + half
    pad = np.zeros((2 * half, 2 * half, 3), np.uint8)
    sx1, sy1, sx2, sy2 = max(0, x1), max(0, y1), min(W, x2), min(H, y2)
    if sx2 > sx1 and sy2 > sy1:
        pad[sy1 - y1:sy2 - y1, sx1 - x1:sx2 - x1] = img[sy1:sy2, sx1:sx2]
    crop = cv2.resize(pad, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST)
    b = [(r["bbox"][0] - x1) * scale, (r["bbox"][1] - y1) * scale,
         (r["bbox"][2] - x1) * scale, (r["bbox"][3] - y1) * scale]
    cv2.rectangle(crop, (int(b[0]), int(b[1])), (int(b[2]), int(b[3])),
                  colour or ((0, 255, 0) if r["detected"] else (0, 0, 255)), 1)
    return crop


def contact_sheet(split, rows, title, path, cols=6, blind=False):
    panels, labels = [], []
    for r in rows:
        # on a blind sheet the box is drawn in ONE colour. Colour-coding it by outcome,
        # which is what the non-blind sheets do, would hand the evaluator the answer.
        c = crop_panel(split, r, colour=(0, 220, 255) if blind else None)
        if c is None:
            continue
        panels.append(c)
        labels.append(f"{r['diameter']:.1f}px" if blind else
                      f"{r['diameter']:.1f}px {r['outcome'][:4]} "
                      f"snr{(r.get('contrast_snr') or 0):.1f}")
    if not panels:
        return None
    ph, pw = panels[0].shape[:2]
    pad, bar = 6, 16
    rows_n = (len(panels) + cols - 1) // cols
    sheet = np.full((rows_n * (ph + bar + pad) + 34, cols * (pw + pad) + pad, 3),
                    28, np.uint8)
    cv2.putText(sheet, title, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                (235, 235, 235), 1, cv2.LINE_AA)
    for i, (p, lab) in enumerate(zip(panels, labels)):
        rr, cc = divmod(i, cols)
        y = 34 + rr * (ph + bar + pad)
        x = pad + cc * (pw + pad)
        sheet[y:y + p.shape[0], x:x + p.shape[1]] = p
        cv2.putText(sheet, f"{i:02d} {lab}", (x, y + ph + 12),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.34, (200, 200, 200), 1, cv2.LINE_AA)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    cv2.imwrite(path, sheet)
    return path


def sheets(split, rows):
    """
    STEP 9. Selection is by measurable extremum only - no image was opened before it was
    chosen, so these are not hand-picked illustrations.
    """
    d = os.path.join(OUT, "contact_sheets")
    tp = [r for r in rows if r["detected"]]
    fn = [r for r in rows if not r["detected"]]
    small_fn = [r for r in fn if r["diameter"] < 8]
    made = []
    specs = [
        ("smallest_detected", sorted(tp, key=lambda r: r["diameter"])[:24],
         "smallest DETECTED shuttles"),
        ("median_detected_small",
         deterministic_sample([r for r in tp if r["diameter"] < 8], 24,
                              lambda r: r["diameter"]),
         "detected shuttles under 8px, evenly spaced by diameter"),
        ("largest_missed", sorted(fn, key=lambda r: -r["diameter"])[:24],
         "LARGEST MISSED shuttles - size cannot explain these"),
        ("smallest_missed", sorted(fn, key=lambda r: r["diameter"])[:24],
         "smallest MISSED shuttles"),
        ("missed_small_lowest_contrast",
         sorted([r for r in small_fn if r.get("contrast_snr") is not None],
                key=lambda r: r["contrast_snr"])[:24],
         "missed <8px, lowest contrast_snr"),
        ("missed_small_highest_contrast",
         sorted([r for r in small_fn if r.get("contrast_snr") is not None],
                key=lambda r: -r["contrast_snr"])[:24],
         "missed <8px, HIGHEST contrast_snr - visible and still missed"),
        ("worst_localisation",
         sorted([r for r in tp if r["localisation_error_px"] is not None],
                key=lambda r: -r["localisation_error_px"])[:24],
         "detected but worst centre error"),
        ("no_response_at_floor",
         deterministic_sample([r for r in fn if r["outcome"] == "NO_RESPONSE"], 24,
                              lambda r: r["diameter"]),
         "NO_RESPONSE: no candidate even at the 0.01 inference floor"),
        ("sub_threshold",
         deterministic_sample([r for r in fn if r["outcome"] == "SUB_THRESHOLD"], 24,
                              lambda r: -(r["best_score"] or 0)),
         "SUB_THRESHOLD: detector fired, score below 0.55"),
    ]
    for name, sel, title in specs:
        if not sel:
            continue
        p = contact_sheet(split, sel, f"{split}: {title}  (n={len(sel)})",
                          os.path.join(d, f"{split}_{name}.png"))
        if p:
            made.append(os.path.relpath(p, HERE).replace("\\", "/"))
    # blind visibility sample (STEP 8): the panel labels do not show the outcome
    blind = deterministic_sample([r for r in rows if r["diameter"] < 10], 48,
                                 lambda r: (r["clip"], r["frame_number"]))
    p = contact_sheet(split, blind,
                      f"{split}: BLIND visibility sample, <10px (n={len(blind)})",
                      os.path.join(d, f"{split}_blind_visibility_sample.png"), blind=True)
    if p:
        made.append(os.path.relpath(p, HERE).replace("\\", "/"))
        write_csv(os.path.join(OUT, f"blind_visibility_sample_{split}.csv"),
                  [{"panel": i, "file_name": r["file_name"], "gt_index": r["gt_index"],
                    "diameter": r["diameter"], "contrast_snr": r.get("contrast_snr"),
                    "outcome": r["outcome"], "detected": r["detected"]}
                   for i, r in enumerate(blind)])
    return made


# ------------------------------------------------------------------------- plots
def plot_curve(path, series, title, xlabel, ylabel, extra_lines=()):
    """
    Matplotlib-free plotting. These are diagnostic curves, not publication figures, and
    adding a plotting dependency to a version-pinned venv for six charts is not worth it.
    """
    W, H, M = 900, 470, 70
    img = np.full((H, W, 3), 250, np.uint8)
    xs = [p[0] for s in series for p in s["points"]]
    ys = [p[1] for s in series for p in s["points"]]
    if not xs:
        return None
    x0, x1 = min(xs), max(xs)
    y1 = max(1.0, max(ys))

    def px(x):
        return int(M + (x - x0) / max(x1 - x0, 1e-9) * (W - M - 30))

    def py(y):
        return int(H - M - y / max(y1, 1e-9) * (H - M - 46))

    for gy in np.linspace(0, y1, 6):
        yy = py(gy)
        cv2.line(img, (M, yy), (W - 30, yy), (225, 225, 225), 1)
        cv2.putText(img, f"{gy:.2f}", (6, yy + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.4,
                    (90, 90, 90), 1, cv2.LINE_AA)
    for gx in np.linspace(x0, x1, 8):
        xx = px(gx)
        cv2.line(img, (xx, 46), (xx, H - M), (240, 240, 240), 1)
        cv2.putText(img, f"{gx:.1f}", (xx - 12, H - M + 18), cv2.FONT_HERSHEY_SIMPLEX,
                    0.4, (90, 90, 90), 1, cv2.LINE_AA)
    for s in series:
        col = s.get("color", (200, 60, 40))
        for (bx, blo, bhi) in s.get("band", []):
            cv2.line(img, (px(bx), py(blo)), (px(bx), py(bhi)),
                     tuple(int(c * 0.3 + 205 * 0.7) for c in col), 1)
        pts = [(px(a), py(b)) for a, b in s["points"]]
        for p, q in zip(pts, pts[1:]):
            cv2.line(img, p, q, col, 2, cv2.LINE_AA)
        for p in pts:
            cv2.circle(img, p, 2, col, -1, cv2.LINE_AA)
    for i, s in enumerate(series):
        cv2.putText(img, s.get("label", ""), (W - 320, 62 + i * 16),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.42, s.get("color", (200, 60, 40)), 1,
                    cv2.LINE_AA)
    for xv, lab, col in extra_lines:
        cv2.line(img, (px(xv), 46), (px(xv), H - M), col, 1, cv2.LINE_AA)
        cv2.putText(img, lab, (px(xv) + 4, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.42, col, 1,
                    cv2.LINE_AA)
    cv2.putText(img, title, (M - 55, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (30, 30, 30), 1,
                cv2.LINE_AA)
    cv2.putText(img, xlabel, (W // 2 - 70, H - 14), cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                (60, 60, 60), 1, cv2.LINE_AA)
    cv2.putText(img, ylabel, (6, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (60, 60, 60), 1,
                cv2.LINE_AA)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    cv2.imwrite(path, img)
    return os.path.relpath(path, HERE).replace("\\", "/")


def make_plots(split, buckets, curve, fit, collapse):
    d = os.path.join(OUT, "plots")
    made = []
    cut = [] if not collapse else [(collapse["diameter_px"],
                                    f"collapse {collapse['diameter_px']}px",
                                    (150, 40, 190))]
    if fit:
        cut.append((fit["diameter_at_p50_px"], f"logistic p50 "
                    f"{fit['diameter_at_p50_px']}px", (40, 130, 40)))
    if curve:
        made.append(plot_curve(
            os.path.join(d, f"{split}_recall_vs_size.png"),
            [{"label": "recall (1px window)", "color": (200, 60, 40),
              "points": [(c["diameter_px"], c["recall"]) for c in curve],
              "band": [(c["diameter_px"], c["ci_lo"], c["ci_hi"]) for c in curve]}],
            f"{split}: shuttle recall vs equivalent diameter (95% Wilson)",
            "equivalent diameter in 640-space pixels", "recall", cut))
        made.append(plot_curve(
            os.path.join(d, f"{split}_missrate_vs_size.png"),
            [{"label": "miss rate", "color": (60, 60, 200),
              "points": [(c["diameter_px"], round(1 - c["recall"], 4)) for c in curve]},
             {"label": "share with NO detector response", "color": (150, 90, 30),
              "points": [(c["diameter_px"], 0.0) for c in curve]}],
            f"{split}: miss rate vs equivalent diameter",
            "equivalent diameter in 640-space pixels", "miss rate", cut))
    b = [x for x in buckets if x.get("gt")]
    if b:
        idx = {n: i for i, n in enumerate(BUCKET_NAMES)}
        made.append(plot_curve(
            os.path.join(d, f"{split}_recall_by_bucket.png"),
            [{"label": "recall (detector candidate)", "color": (200, 60, 40),
              "points": [(idx[x["bucket"]], x["recall"]) for x in b]},
             {"label": "recall (production emitted)", "color": (40, 140, 200),
              "points": [(idx[x["bucket"]], x["production_emitted_recall"]) for x in b]},
             {"label": "share with NO response at 0.01", "color": (150, 90, 30),
              "points": [(idx[x["bucket"]], x["no_response_share"]) for x in b]}],
            f"{split}: recall by size bucket  "
            f"[{'  '.join(f'{i}={n}' for i, n in enumerate(BUCKET_NAMES))}]",
            "size bucket index", "rate"))
    return [m for m in made if m]


# ------------------------------------------------------------ STEP 14 calibration
CALIB_PATH = os.path.join(OUT, "calibration_from_valid.json")


def derive_calibration(rows, curve, fit):
    """
    Every cut used by the taxonomy, derived ONCE on validation and written to disk.

    The frozen test run loads this file and never recomputes it. That is the whole
    leakage control: a taxonomy whose category boundaries are re-fitted on the test split
    would report whatever the test split happens to look like.
    """
    cp = collapse_point(curve)
    collapse = (cp or {}).get("diameter_px") or (fit or {}).get("diameter_at_p50_px") or 6.0
    band = [r for r in rows if r["detected"] and collapse <= r["diameter"] < collapse + 6]

    def pct(field, q, default):
        vals = [r[field] for r in band if r.get(field) is not None]
        return (round(float(np.percentile(vals, q)), 4) if len(vals) >= 30 else default)

    return {
        "derived_on": "valid",
        "collapse_px": round(float(collapse), 2),
        "collapse_rule": "largest diameter whose 1px-window recall is still below 0.50",
        "tiny_px": 4.0,
        "tiny_rule": "fixed interpretable edge, the lowest bucket boundary",
        "contrast_snr_p10": pct("contrast_snr", 10, 0.0),
        "grad_peak_ratio_p10": pct("grad_peak_ratio", 10, 0.0),
        # p90, not p10: clutter is a failure when there is MORE of it
        "background_ring_std_p90": pct("background_ring_std", 90, 1e9),
        "appearance_cut_rule": f"percentile of TRUE POSITIVES with diameter in "
                               f"[{round(collapse, 2)}, {round(collapse + 6, 2)}) px on "
                               f"validation; n={len(band)}",
        "n_reference_true_positives": len(band),
    }


def load_calibration():
    if not os.path.exists(CALIB_PATH):
        raise SystemExit("no calibration: run --stage analyze --split valid first")
    with open(CALIB_PATH, encoding="utf-8") as f:
        return json.load(f)


# ------------------------------------------------------------------ the whole audit
def run_analysis(split, calib=None, do_sheets=True, do_plots=True):
    print(f"[{split}] building per-GT records ...", flush=True)
    rows, doc = gt_records(split)
    n = len(rows)
    tp = sum(r["detected"] for r in rows)
    emitted = sum(r["emitted_by_production"] for r in rows)
    outcome = collections.Counter(r["outcome"] for r in rows)

    buckets, curve = size_metrics(rows)
    fit = logistic_fit(rows)
    cp = collapse_point(curve)
    if calib is None:
        calib = derive_calibration(rows, curve, fit)
        os.makedirs(OUT, exist_ok=True)
        with open(CALIB_PATH, "w", encoding="utf-8") as f:
            json.dump(calib, f, indent=1)
        print(f"  calibration derived on {split} -> {CALIB_PATH}")
    else:
        print(f"  calibration LOADED from {calib['derived_on']} (frozen)")

    tiles = tile_analysis(rows)
    loc = location_analysis(rows)
    app = appearance_analysis(rows)
    dom = domain_analysis(rows)
    labelled = build_taxonomy(rows, calib)
    tax = taxonomy_summary(labelled, n - tp)
    cooc = cooccurrence(labelled, calib)

    # ---- accounting: every false negative labelled exactly once
    assert len(labelled) == n - tp, (len(labelled), n - tp)
    assert sum(t["count"] for t in tax) == n - tp
    assert not any(x["detected"] for x in labelled)

    files = {}
    write_csv(os.path.join(OUT, f"size_distribution_{split}.csv"), rows,
              ["split", "file_name", "clip", "frame_number", "gt_index", "width",
               "height", "area", "diameter", "max_side", "min_side", "aspect_h_over_w",
               "diameter_model_px", "max_side_model_px", "size_bucket", "region",
               "outcome", "detected", "emitted_by_production", "candidate_rank",
               "best_score", "localisation_iou", "localisation_error_px",
               "gt_on_frame", "candidates_on_frame",
               "tile_n_tiles_containing", "tile_fully_inside_some_tile",
               "tile_cut_by_every_tile_boundary", "tile_appears_in_overlapping_tiles",
               "tile_distance_to_nearest_seam", "laplacian_var", "context_std",
               "background_ring_std", "object_mean", "ring_mean", "contrast_abs",
               "contrast_snr", "michelson", "grad_peak_object", "grad_peak_ratio",
               "displacement_px_per_frame", "displacement_gap_frames"])
    write_csv(os.path.join(OUT, f"size_stratified_metrics_{split}.csv"), buckets)
    write_csv(os.path.join(OUT, f"size_curve_{split}.csv"), curve)
    write_csv(os.path.join(OUT, f"tile_geometry_metrics_{split}.csv"), tiles)
    write_csv(os.path.join(OUT, f"location_metrics_{split}.csv"), loc)
    write_csv(os.path.join(OUT, f"appearance_metrics_{split}.csv"), app)
    write_csv(os.path.join(OUT, f"miss_taxonomy_{split}.csv"), tax)
    write_csv(os.path.join(OUT, f"miss_taxonomy_cooccurrence_{split}.csv"), cooc)
    write_csv(os.path.join(OUT, f"miss_rows_{split}.csv"), labelled,
              ["file_name", "clip", "frame_number", "gt_index", "diameter",
               "diameter_model_px", "size_bucket", "region", "outcome",
               "tile_cut_by_every_tile_boundary", "tile_distance_to_nearest_seam",
               "background_ring_std", "contrast_snr", "grad_peak_ratio",
               "miss_category", "miss_evidence"])
    write_csv(os.path.join(OUT, f"domain_per_clip_{split}.csv"), dom["per_clip"])
    if do_plots:
        files["plots"] = make_plots(split, buckets, curve, fit, cp)
    if do_sheets:
        files["contact_sheets"] = sheets(split, rows)

    summary = {
        "split": split, "frames": len(doc["frames"]), "gt_instances": n,
        "detector_candidate_recall": round(tp / n, 4),
        "production_emitted_recall": round(emitted / n, 4),
        "outcome_counts": dict(outcome),
        "outcome_shares": {k: round(v / n, 4) for k, v in outcome.items()},
        "size_summary": {
            "definition": "equivalent diameter = sqrt(w*h) of the ground-truth box",
            "coordinate_space": "640x640 network frame - the corpus ships at this "
                                "resolution and it is exactly what production feeds the "
                                "detector",
            "model_effective_magnification": MODEL_RES / TILE,
            "median_diameter_px": med([r["diameter"] for r in rows]),
            "median_diameter_model_px": med([r["diameter_model_px"] for r in rows]),
            "median_width_px": med([r["width"] for r in rows]),
            "median_height_px": med([r["height"] for r in rows]),
            "median_area_px2": med([r["area"] for r in rows]),
            "percentiles_diameter_px": {
                str(p): round(float(np.percentile([r["diameter"] for r in rows], p)), 2)
                for p in (1, 5, 10, 25, 50, 75, 90, 95, 99)},
        },
        "size_buckets": buckets,
        "small_object_recall_collapse_point": cp,
        "logistic_fit": fit,
        "calibration": calib,
        "tile_geometry": tiles,
        "location": loc,
        "appearance_size_controlled": app,
        "domain": {k: v for k, v in dom.items() if k != "per_clip"},
        "miss_taxonomy": tax,
        "miss_cooccurrence": cooc,
        "files": files,
    }
    tag = "frozen_test" if split == "test" else split
    with open(os.path.join(OUT, f"audit_{tag}.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=1)
    return summary, rows, labelled


def show(s):
    print(f"\n=== small-shuttle audit  split={s['split']}  frames {s['frames']}  "
          f"GT {s['gt_instances']}")
    z = s["size_summary"]
    print(f"\nSTEP 2 - size, {z['coordinate_space']}")
    print(f"  median  w {z['median_width_px']}  h {z['median_height_px']}  "
          f"area {z['median_area_px2']}  diameter {z['median_diameter_px']} px")
    print(f"  model-effective diameter (x{z['model_effective_magnification']:.1f}) "
          f"= {z['median_diameter_model_px']} px")
    print(f"  diameter percentiles: {z['percentiles_diameter_px']}")
    print(f"\nOUTCOME  {s['outcome_shares']}")
    print(f"  detector-candidate recall {s['detector_candidate_recall']:.4f}   "
          f"production-emitted recall {s['production_emitted_recall']:.4f}")
    print(f"\nSTEP 3 - recall by size bucket")
    hdr = ("bucket", "gt", "tp", "fn", "recall", "95% CI", "noresp", "conf", "locerr")
    print("  {:<9}{:>6}{:>6}{:>6}{:>9}{:>18}{:>9}{:>7}{:>8}".format(*hdr))
    for b in s["size_buckets"]:
        if not b.get("gt"):
            print(f"  {b['bucket']:<9}{0:>6}")
            continue
        ci = "[{}, {}]".format(b["recall_ci_lo"], b["recall_ci_hi"])
        print("  {:<9}{:>6}{:>6}{:>6}{:>9.4f}{:>18}{:>9.3f}{:>7.2f}{:>8.2f}".format(
            b["bucket"], b["gt"], b["tp"], b["fn"], b["recall"], ci,
            b["no_response_share"], b["median_confidence_of_tp"] or 0.0,
            b["median_localisation_error_px"] or 0.0))
    cp = s["small_object_recall_collapse_point"]
    print(f"\nSTEP 3 - SMALL_OBJECT_RECALL_COLLAPSE_POINT: {cp}")
    print(f"STEP 4 - logistic: {s['logistic_fit']}")
    print(f"\nSTEP 5 - tile geometry")
    for t in s["tile_geometry"]:
        if not t.get("n"):
            continue
        print(f"  {t['stratum']:<16} n {t['n']:>5}  seam-exposed "
              f"{t['seam_exposure_share']:.3f}  recall near {t['recall_near_seam']}  "
              f"far {t['recall_away_from_seam']}  excess miss "
              f"{t['excess_miss_probability_near_seam']}")
    print(f"\nSTEP 6 - location")
    for t in s["location"]:
        print(f"  {t['region']:<15} gt {t['gt']:>5}  recall {t['recall']:.4f}  "
              f"median diam {t['median_diameter_px']}  "
              f"recall in 6-8px band {t['recall_in_6_8px_band']}")
    print(f"\nSTEP 7/9 - appearance, SIZE-CONTROLLED (rank-biserial, p)")
    for a in s["appearance_size_controlled"]:
        if a["rank_biserial"] is None:
            continue
        print(f"  {a['band']:<9}{a['metric']:<26} tp {a['n_tp']:>5} fn {a['n_fn']:>5}  "
              f"med {a['median_tp']} vs {a['median_fn']}  rb {a['rank_biserial']:+.3f}  "
              f"p {a['p_two_sided']}")
    print(f"\nSTEP 11 - miss taxonomy ({sum(t['count'] for t in s['miss_taxonomy'])} "
          f"misses)")
    for t in s["miss_taxonomy"]:
        print(f"  {t['category']:<42}{t['count']:>6}{t['share_of_misses']:>9.2%}"
              f"   med {t['median_diameter_px']}px  no-response "
              f"{t['share_no_response']:.2f}")
    print(f"\n  co-occurrence (what the ordering absorbed)")
    for c in s["miss_cooccurrence"]:
        print(f"    {c['condition']:<40}{c['n_misses_satisfying']:>6}"
              f"{c['share_of_misses']:>9.2%}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", required=True,
                    choices=["manifest", "sizes", "analyze", "frozen", "sheets"])
    ap.add_argument("--split", default="valid")
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    if a.stage == "manifest":
        m = manifest()
        print(json.dumps(m, indent=1))
        if not m["baseline_verified"]:
            raise SystemExit("BASELINE DRIFT - audit aborted")
    elif a.stage == "sizes":
        for sp in ("train", "valid", "test"):
            p = os.path.join(DATA, sp, "_annotations.coco.json")
            with open(p, encoding="utf-8") as f:
                c = json.load(f)
            d = np.array([math.sqrt(x["bbox"][2] * x["bbox"][3])
                          for x in c["annotations"]])
            print(f"{sp:6s} n {len(d):5d}  "
                  + "  ".join(f"p{q}={np.percentile(d, q):.2f}"
                              for q in (1, 5, 25, 50, 75, 95, 99))
                  + f"  model-effective p50 = {to_model_scale(np.percentile(d, 50)):.1f}px")
    elif a.stage == "analyze":
        if a.split == "test":
            raise SystemExit("calibration runs on valid; use --stage frozen for test")
        show(run_analysis(a.split)[0])
    elif a.stage == "frozen":
        print("FROZEN held-out evaluation - one pass, calibration loaded from valid\n")
        show(run_analysis(a.split, calib=load_calibration())[0])
    else:
        rows, _ = gt_records(a.split)
        for p in sheets(a.split, rows):
            print(" ", p)


if __name__ == "__main__":
    main()
