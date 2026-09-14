"""
STEP 14A - multi-candidate shuttle recall and candidate-selection audit.

    python shuttle_candidate_audit.py --stage cache    --split valid   # instrumented
    python shuttle_candidate_audit.py --stage audit    --split valid
    python shuttle_candidate_audit.py --stage frozen   --split test    # once

AUDIT ONLY. Nothing here runs in production, nothing changes production behaviour, and
no policy is promoted. `keep_best_only` is untouched.

WHY THE CACHE IS REBUILT WITH INSTRUMENTATION
    The existing cache stores frame-space candidates after tile-offset restoration but
    before NMS, with no record of WHICH tile produced each box. STEP 1 requires per-stage
    accounting including tile provenance and the reason a candidate disappears, so the
    detector is re-run with every stage recorded:

        per-tile raw -> threshold -> offset to frame space -> NMS -> rank -> keep_best

ORACLE RESULTS ARE UPPER BOUNDS AND ARE LABELLED AS SUCH. They use ground truth to pick
a candidate and are not deployable.
"""
from __future__ import annotations

import argparse
import collections
import json
import math
import os
import sys
import time

import cv2
import numpy as np
import torch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from pipeline import as_list, nms, tile_origins, unpack        # noqa: E402
from src.components.rfdetr_backend import load_rfdetr          # noqa: E402
from validation_dataset_audit import clip_and_frame            # noqa: E402

OUT = os.path.join(HERE, "outputs", "shuttle_candidate_audit")
DATA = os.path.join(HERE, "rfdetr_data", "shuttle_merged")
NET, TILE, OVERLAP = 640, 256, 64
AXIS = tile_origins(NET, TILE, OVERLAP)
ORIGINS = [(ox, oy) for oy in AXIS for ox in AXIS]
PROD_THRESHOLD = 0.55
NMS_IOU = 0.45
IOU_MATCH = 0.5
LOW_FLOOR = 0.01
SEAMS = sorted({0, NET} | set(AXIS) | {o + TILE for o in AXIS})


def iou(a, b):
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    w, h = max(0.0, x2 - x1), max(0.0, y2 - y1)
    inter = w * h
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def near_seam(b, tol=8):
    dx = min(min(abs(v - s) for s in SEAMS) for v in (b[0], b[2]))
    dy = min(min(abs(v - s) for s in SEAMS) for v in (b[1], b[3]))
    return bool(min(dx, dy) <= tol)


# ------------------------------------------------------------------- STEP 1 cache
def cache(split):
    root = os.path.join(DATA, split)
    coco = json.load(open(os.path.join(root, "_annotations.coco.json"),
                          encoding="utf-8"))
    gt = collections.defaultdict(list)
    for a in coco["annotations"]:
        x, y, w, h = a["bbox"]
        gt[a["image_id"]].append([x, y, x + w, y + h])

    model = load_rfdetr(os.path.join(HERE,
                        "runs/shuttle_medium_1024/checkpoint_best_total.pth"),
                        1024, 10, fp16=True, batch_size=len(ORIGINS))
    rows = []
    t0 = time.perf_counter()
    with torch.inference_mode():
        for k, im in enumerate(coco["images"]):
            img = cv2.cvtColor(cv2.imread(os.path.join(root, im["file_name"])),
                               cv2.COLOR_BGR2RGB)
            dets = as_list(model.predict([img[oy:oy + TILE, ox:ox + TILE]
                                          for ox, oy in ORIGINS], threshold=LOW_FLOOR))
            # ---- STAGE 1/2/3: per-tile raw -> threshold -> frame coordinates
            raw = []
            for t, (ox, oy) in enumerate(ORIGINS):
                if t >= len(dets):
                    break
                b, s = unpack(dets[t])
                for (x1, y1, x2, y2), c in zip(b, s):
                    raw.append({"tile": t, "origin": [ox, oy],
                                "tile_bbox": [round(x1, 2), round(y1, 2),
                                              round(x2, 2), round(y2, 2)],
                                "bbox": [round(x1 + ox, 2), round(y1 + oy, 2),
                                         round(x2 + ox, 2), round(y2 + oy, 2)],
                                "score": round(float(c), 4)})
            clip, fnum, _ = clip_and_frame(im["file_name"])
            rows.append({"file_name": im["file_name"], "image_id": im["id"],
                         "clip": clip, "frame_number": fnum,
                         "raw": raw,
                         "gt": [[round(v, 2) for v in g] for g in gt.get(im["id"], [])]})
            if (k + 1) % 400 == 0:
                print(f"   {k+1}/{len(coco['images'])} "
                      f"{(k+1)/(time.perf_counter()-t0):.1f} img/s", flush=True)
    del model
    torch.cuda.empty_cache()
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, f"stages_{split}.json")
    json.dump({"split": split, "threshold": PROD_THRESHOLD, "nms_iou": NMS_IOU,
               "inference_floor": LOW_FLOOR, "tile_origins": ORIGINS,
               "frames": rows}, open(p, "w", encoding="utf-8"))
    print(f"  {split}: {len(rows)} frames, "
          f"{sum(len(r['raw']) for r in rows)} raw tile detections -> {p}")


# ------------------------------------------------------- production candidate path
def production_candidates(row, thr=PROD_THRESHOLD):
    """
    The EXACT production path, with per-stage bookkeeping.

    Returns (ranked_candidates, stage_counts, suppressed) where ranked_candidates is the
    post-NMS list ordered by confidence descending - the order `keep_best_only` sees.
    """
    raw = row["raw"]
    kept = [c for c in raw if c["score"] >= thr]
    boxes = [c["bbox"] for c in kept]
    scores = [c["score"] for c in kept]
    keep_idx = nms(boxes, scores, NMS_IOU) if boxes else []
    survivors = [kept[i] for i in keep_idx]

    # which thresholded candidate suppressed each removed one, and by how much
    suppressed = []
    kept_set = set(keep_idx)
    for i, c in enumerate(kept):
        if i in kept_set:
            continue
        best_j, best_v = None, 0.0
        for j in keep_idx:
            v = iou(c["bbox"], kept[j]["bbox"])
            if v > best_v:
                best_v, best_j = v, j
        suppressed.append({**c, "suppressed_by_tile": (kept[best_j]["tile"]
                                                       if best_j is not None else None),
                           "suppressed_by_score": (kept[best_j]["score"]
                                                   if best_j is not None else None),
                           "iou_with_suppressor": round(best_v, 3)})

    ranked = sorted(survivors, key=lambda c: (-c["score"], c["tile"]))
    stages = {
        "raw_tile_detections": len(raw),
        "after_threshold": len(kept),
        "removed_by_threshold": len(raw) - len(kept),
        "after_nms": len(survivors),
        "removed_by_nms": len(kept) - len(survivors),
        "production_emitted": 1 if ranked else 0,
        "discarded_by_keep_best_only": max(len(ranked) - 1, 0),
    }
    return ranked, stages, suppressed


def best_match_rank(ranked, g):
    """1-based rank of the best candidate matching this GT box, or None."""
    best_r, best_v = None, IOU_MATCH
    for i, c in enumerate(ranked):
        v = iou(c["bbox"], g)
        if v >= best_v:
            best_v, best_r = v, i + 1
    return best_r, (best_v if best_r else None)


# ---------------------------------------------------------------------- STEP 2-7
def audit(split, write=True, tag=None):
    doc = json.load(open(os.path.join(OUT, f"stages_{split}.json"), encoding="utf-8"))
    rows = doc["frames"]
    ngt = sum(len(r["gt"]) for r in rows)

    stage_tot = collections.Counter()
    cand_hist = collections.Counter()
    rank_hist = collections.Counter()
    topk_tp = collections.Counter()
    oracle_tp = 0
    prod_tp = prod_fp = 0
    gt_per_frame = collections.Counter()
    losers = []
    nms_killed_a_true_gt = 0
    seam_suppressed = 0

    KS = (1, 2, 3, 5, 10, 10_000)
    for r in rows:
        ranked, stages, suppressed = production_candidates(r)
        for k, v in stages.items():
            stage_tot[k] += v
        cand_hist[len(ranked)] += 1
        gts = r["gt"]
        gt_per_frame[len(gts)] += 1

        # --- production top-1
        if ranked:
            ok = any(iou(ranked[0]["bbox"], g) >= IOU_MATCH for g in gts)
            prod_tp += int(ok)
            prod_fp += int(not ok)

        # --- per-GT rank + Top-K + oracle
        for g in gts:
            rk, _v = best_match_rank(ranked, g)
            if rk is None:
                rank_hist["NO_MATCHING_CANDIDATE"] += 1
                # was a true match removed by NMS?
                if any(iou(c["bbox"], g) >= IOU_MATCH for c in suppressed):
                    nms_killed_a_true_gt += 1
                    s = next(c for c in suppressed if iou(c["bbox"], g) >= IOU_MATCH)
                    if near_seam(s["bbox"]):
                        seam_suppressed += 1
            else:
                key = ("RANK_1" if rk == 1 else "RANK_2" if rk == 2 else
                       "RANK_3" if rk == 3 else "RANK_4_TO_5" if rk <= 5 else
                       "RANK_6_PLUS")
                rank_hist[key] += 1
                for K in KS:
                    if rk <= K:
                        topk_tp[K] += 1
                oracle_tp += 1

        # --- STEP 4: why did a true candidate lose to rank 1?
        if ranked and gts:
            top = ranked[0]
            top_is_tp = any(iou(top["bbox"], g) >= IOU_MATCH for g in gts)
            if not top_is_tp:
                true_below = [(i + 1, c) for i, c in enumerate(ranked[1:], start=1)
                              if any(iou(c["bbox"], g) >= IOU_MATCH for g in gts)]
                if true_below:
                    rk, c = true_below[0]
                    g = max(gts, key=lambda gg: iou(c["bbox"], gg))
                    losers.append({
                        "file_name": r["file_name"], "rank_of_true": rk,
                        "true_score": c["score"], "selected_score": top["score"],
                        "confidence_gap": round(top["score"] - c["score"], 4),
                        "true_iou_with_gt": round(iou(c["bbox"], g), 3),
                        "selected_iou_with_gt": round(
                            max(iou(top["bbox"], gg) for gg in gts), 3),
                        "distance_px": round(math.hypot(
                            (c["bbox"][0] + c["bbox"][2]) / 2 - (g[0] + g[2]) / 2,
                            (c["bbox"][1] + c["bbox"][3]) / 2 - (g[1] + g[3]) / 2), 2),
                        "true_tile": c["tile"], "selected_tile": top["tile"],
                        "true_area_px": round((c["bbox"][2] - c["bbox"][0])
                                              * (c["bbox"][3] - c["bbox"][1]), 1),
                        "true_near_seam": near_seam(c["bbox"]),
                        "selected_near_seam": near_seam(top["bbox"]),
                        "mechanism": "LOWER_CONFIDENCE_THAN_FALSE_POSITIVE"})

    def rec(tp):
        return round(tp / ngt, 4) if ngt else None

    topk = {("all" if K == 10_000 else f"top_{K}"): rec(topk_tp[K]) for K in KS}
    inc = {}
    order = [1, 2, 3, 5, 10, 10_000]
    for a, b in zip(order, order[1:]):
        ka = "all" if a == 10_000 else f"top_{a}"
        kb = "all" if b == 10_000 else f"top_{b}"
        inc[f"{ka}->{kb}"] = round((topk[kb] or 0) - (topk[ka] or 0), 4)

    # --- STEP 7: Top-K precision / FP cost
    trade = {}
    for K in (1, 2, 3, 5):
        tp = fp = 0
        for r in rows:
            ranked, _s, _u = production_candidates(r)
            gts = list(r["gt"])
            used = set()
            for c in ranked[:K]:
                hit = None
                for j, g in enumerate(gts):
                    if j in used:
                        continue
                    if iou(c["bbox"], g) >= IOU_MATCH:
                        hit = j
                        break
                if hit is None:
                    fp += 1
                else:
                    used.add(hit)
                    tp += 1
        p = tp / (tp + fp) if (tp + fp) else None
        rr = tp / ngt if ngt else None
        trade[f"top_{K}"] = {
            "recall": round(rr, 4), "precision": None if p is None else round(p, 4),
            "f1": (round(2 * p * rr / (p + rr), 4) if (p and rr) else 0.0),
            "tp": tp, "fp": fp,
            "candidates_per_frame": round((tp + fp) / len(rows), 4),
            "fp_per_frame": round(fp / len(rows), 4),
            "fp_per_minute_at_30fps": round(fp / len(rows) * 30 * 60, 1)}

    n_multi = sum(v for k, v in gt_per_frame.items() if k > 1)
    unreachable = sum((k - 1) * v for k, v in gt_per_frame.items() if k > 1)

    out = {
        "split": split, "frames": len(rows), "gt_instances": ngt,
        "threshold": PROD_THRESHOLD, "nms_iou": NMS_IOU, "iou_match": IOU_MATCH,
        "stage_totals": dict(stage_tot),
        "candidates_per_frame_after_nms": {str(k): int(v)
                                           for k, v in sorted(cand_hist.items())},
        "gt_per_frame": {str(k): int(v) for k, v in sorted(gt_per_frame.items())},
        "frames_with_multiple_gt": n_multi,
        "gt_instances_unreachable_under_one_per_frame": unreachable,
        "unreachable_share_of_all_gt": round(unreachable / max(ngt, 1), 4),
        "rank_distribution": {k: int(v) for k, v in rank_hist.most_common()},
        "topk_recall": topk, "topk_incremental_gain": inc,
        "production_top1": {"tp": prod_tp, "fp": prod_fp,
                            "recall": rec(prod_tp),
                            "precision": (round(prod_tp / (prod_tp + prod_fp), 4)
                                          if (prod_tp + prod_fp) else None)},
        "oracle_UPPER_BOUND_NOT_DEPLOYABLE": {
            "recall": rec(oracle_tp),
            "note": "picks the best candidate per GT using ground truth; evaluation "
                    "only, never deployable",
            "gain_over_production_top1": round((rec(oracle_tp) or 0)
                                               - (rec(prod_tp) or 0), 4)},
        "nms_removed_a_candidate_that_matched_gt": nms_killed_a_true_gt,
        "of_which_near_a_tile_seam": seam_suppressed,
        "topk_tradeoff": trade,
        "true_candidate_lost_to_rank1": {
            "n": len(losers),
            "mechanism_counts": dict(collections.Counter(x["mechanism"]
                                                         for x in losers)),
            "confidence_gap": (
                {"median": round(float(np.median([x["confidence_gap"]
                                                  for x in losers])), 4),
                 "p90": round(float(np.percentile([x["confidence_gap"]
                                                   for x in losers], 90)), 4)}
                if losers else None),
            "examples": sorted(losers, key=lambda x: -x["confidence_gap"])[:12]},
    }
    if write:
        p = os.path.join(OUT, f"audit_{tag or split}.json")
        json.dump(out, open(p, "w", encoding="utf-8"), indent=1)
    return out


def show(a):
    print(f"=== candidate audit  split={a['split']}  frames {a['frames']}  "
          f"GT {a['gt_instances']}")
    s = a["stage_totals"]
    print("\nSTAGE 1 - production candidate pipeline (totals over the split)")
    for k in ("raw_tile_detections", "removed_by_threshold", "after_threshold",
              "removed_by_nms", "after_nms", "discarded_by_keep_best_only",
              "production_emitted"):
        print(f"  {k:<32}{s[k]:>9}")
    print(f"\ncandidates/frame after NMS: {a['candidates_per_frame_after_nms']}")
    print(f"GT per frame              : {a['gt_per_frame']}")
    print(f"  frames with >1 GT: {a['frames_with_multiple_gt']}   "
          f"GT unreachable under one-per-frame: "
          f"{a['gt_instances_unreachable_under_one_per_frame']} "
          f"({a['unreachable_share_of_all_gt']:.2%})")
    print("\nSTEP 3 - GT candidate rank distribution")
    tot = a["gt_instances"]
    for k in ("RANK_1", "RANK_2", "RANK_3", "RANK_4_TO_5", "RANK_6_PLUS",
              "NO_MATCHING_CANDIDATE"):
        v = a["rank_distribution"].get(k, 0)
        print(f"  {k:<24}{v:>6}  {v/max(tot,1):7.2%}")
    print("\nSTEP 2 - Top-K recall")
    for k, v in a["topk_recall"].items():
        print(f"  {k:<10}{v:.4f}  ({v:.2%})")
    print("  incremental: " + "  ".join(f"{k} {v:+.4f}"
                                        for k, v in a["topk_incremental_gain"].items()))
    o = a["oracle_UPPER_BOUND_NOT_DEPLOYABLE"]
    print(f"\nSTEP 6 - ORACLE (UPPER_BOUND_NOT_DEPLOYABLE)")
    print(f"  production top-1 recall {a['production_top1']['recall']:.4f}")
    print(f"  oracle recall           {o['recall']:.4f}")
    print(f"  gain                    {o['gain_over_production_top1']:+.4f}")
    print(f"\nNMS removed a GT-matching candidate: "
          f"{a['nms_removed_a_candidate_that_matched_gt']} "
          f"(near a tile seam: {a['of_which_near_a_tile_seam']})")
    L = a["true_candidate_lost_to_rank1"]
    print(f"\nSTEP 4 - true candidate present but NOT rank 1: {L['n']} frames")
    if L["confidence_gap"]:
        print(f"  confidence gap to the selected FP: median "
              f"{L['confidence_gap']['median']}  p90 {L['confidence_gap']['p90']}")
    print("\nSTEP 7 - Top-K trade-off")
    print(f"  {'strategy':<10}{'recall':>9}{'prec':>9}{'F1':>9}{'cand/f':>9}"
          f"{'FP/f':>9}{'FP/min':>10}")
    for k, v in a["topk_tradeoff"].items():
        print(f"  {k:<10}{v['recall']:>9.4f}{v['precision']:>9.4f}{v['f1']:>9.4f}"
              f"{v['candidates_per_frame']:>9.3f}{v['fp_per_frame']:>9.4f}"
              f"{v['fp_per_minute_at_30fps']:>10.1f}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", required=True, choices=["cache", "audit", "frozen"])
    ap.add_argument("--split", default="valid")
    a = ap.parse_args()
    if a.stage == "cache":
        cache(a.split)
    elif a.stage == "audit":
        if a.split != "valid":
            raise SystemExit("audit/calibration runs on VALID; use --stage frozen for "
                             "the held-out split")
        show(audit("valid"))
    else:
        print("FROZEN held-out evaluation - test split, one pass\n")
        show(audit(a.split, tag=f"frozen_{a.split}"))


if __name__ == "__main__":
    main()
