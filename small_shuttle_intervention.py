"""
STEP 12/13/16 - controlled diagnostic interventions for the small-shuttle audit.

    python small_shuttle_intervention.py --stage run    --split valid   # selection
    python small_shuttle_intervention.py --stage frozen --split test    # ONE pass
    python small_shuttle_intervention.py --stage night

DIAGNOSTIC ONLY. Nothing here is promoted. The checkpoint, the 0.55 threshold, the NMS
IoU and the IoU matching rule are identical in every configuration; the ONLY things that
move are how the frame is cut into tiles and at what scale each tile reaches the model.

WHAT THE SEVEN CONFIGURATIONS ARE FOR
    The question is not "does a bigger number help", it is "is this model resolution
    limited or representation limited". Those are separated by holding one factor fixed
    while moving the other:

        MAGNIFICATION  A -> B -> C           4.0x -> 5.33x -> 8.0x   by shrinking the tile
                       F -> A                1.6x -> 4.0x            full frame vs tiled
                       A -> E                4.0x -> 6.0x            by raising model res
        TILE GEOMETRY  A -> D                same 4.0x, 9 vs 16 tiles, 64 vs 128 overlap
        INTERPOLATION  A -> G                same 4.0x, INTER_CUBIC instead of the
                                             model's own internal resize

    If recall tracks magnification and is flat across D and G, the limit is scale.
    If recall barely moves while magnification doubles, the limit is representation and
    no amount of upsampling will fix it - that is a data or capacity problem.

COST
    C_TILE128 puts 49 tiles through the detector per frame, 5.4x the production 9. This
    is a measurement, not a proposal; the latency and VRAM columns exist so that a
    configuration that "wins" on recall can still be seen to be unaffordable.
"""
from __future__ import annotations

import argparse
import gc
import json
import os
import sys
import time

import cv2
import numpy as np
import torch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from pipeline import as_list, nms, tile_origins, unpack           # noqa: E402
from small_shuttle_audit import (BUCKET_NAMES, DATA, MODEL_RES, OUT,  # noqa: E402
                                 box_size, med, size_bucket, to_model_scale,
                                 wilson, write_csv)
from shuttle_candidate_audit import IOU_MATCH, NMS_IOU, NET, PROD_THRESHOLD, iou
from src.components.rfdetr_backend import load_rfdetr             # noqa: E402

CKPT = os.path.join(HERE, "runs", "shuttle_medium_1024", "checkpoint_best_total.pth")

# (id, tile, overlap, model_resolution, upscale_filter_or_None, what it isolates)
CONFIGS = [
    ("A_BASELINE_TILE256", 256, 64, 1024, None, "production, unchanged"),
    ("B_TILE192", 192, 48, 1024, None, "magnification 5.33x via smaller tile"),
    ("C_TILE128", 128, 32, 1024, None, "magnification 8.0x via smaller tile"),
    ("D_OVERLAP128", 256, 128, 1024, None, "tile geometry only: 4.0x, 16 tiles"),
    ("E_RES1536", 256, 64, 1536, None, "magnification 6.0x via model resolution"),
    ("F_FULLFRAME", 640, 0, 1024, None, "no tiling: 1.6x, one pass"),
    ("G_UPSCALE_CUBIC", 256, 64, 1024, cv2.INTER_CUBIC,
     "interpolation only: 4.0x, cubic pre-upscale instead of the internal resize"),
]


def origins_for(tile, overlap, net=NET):
    if tile >= net:
        return [(0, 0)]
    ax = tile_origins(net, tile, overlap)
    return [(ox, oy) for oy in ax for ox in ax]


def gpu_batch_for(n_tiles, cap=16):
    """Largest divisor of n_tiles at or below `cap`, so no predict() call is padded."""
    return max(d for d in range(1, min(n_tiles, cap) + 1) if n_tiles % d == 0)


def frame_list(split, every):
    """
    Deterministic subsample: every Nth image of the split in sorted file order.

    Sorted order, not a random draw, and the SAME list for all seven configurations.
    The subsample is disclosed in the output and its ground-truth count is reported next
    to the full-split count so the reader can see what was left out.
    """
    with open(os.path.join(DATA, split, "_annotations.coco.json"), encoding="utf-8") as f:
        coco = json.load(f)
    gt = {}
    for a in coco["annotations"]:
        x, y, w, h = a["bbox"]
        gt.setdefault(a["image_id"], []).append([x, y, x + w, y + h])
    imgs = sorted(coco["images"], key=lambda i: i["file_name"])
    sel = imgs[::max(1, int(every))]
    return ([{"file_name": i["file_name"], "gt": gt.get(i["id"], [])} for i in sel],
            len(imgs), sum(len(v) for v in gt.values()))


def run_config(cfg, rows, split, warmup=8):
    """One configuration over the frame list. Returns per-GT outcomes plus timings."""
    name, tile, overlap, res, interp, _why = cfg
    origins = origins_for(tile, overlap)
    nt = len(origins)
    gb = gpu_batch_for(nt)
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()
    model = load_rfdetr(CKPT, res, 10, fp16=True, batch_size=gb)

    t_pre, t_inf, t_post, n_frames = 0.0, 0.0, 0.0, 0
    per_frame_ms = []
    out = []
    root = os.path.join(DATA, split)
    with torch.inference_mode():
        for k, r in enumerate(rows):
            img = cv2.cvtColor(cv2.imread(os.path.join(root, r["file_name"])),
                               cv2.COLOR_BGR2RGB)
            t0 = time.perf_counter()
            crops = [img[oy:oy + tile, ox:ox + tile] for ox, oy in origins]
            if interp is not None:
                crops = [cv2.resize(c, (res, res), interpolation=interp) for c in crops]
            torch.cuda.synchronize()
            t1 = time.perf_counter()
            dets = []
            for i in range(0, nt, gb):
                dets.extend(as_list(model.predict(crops[i:i + gb],
                                                  threshold=PROD_THRESHOLD)))
            torch.cuda.synchronize()
            t2 = time.perf_counter()
            bb, ss = [], []
            # a pre-upscaled crop comes back in `res` coordinates, not tile coordinates
            back = (tile / float(res)) if interp is not None else 1.0
            for j, (ox, oy) in enumerate(origins):
                if j >= len(dets):
                    break
                b, s = unpack(dets[j])
                for (x1, y1, x2, y2), sc in zip(b, s):
                    bb.append([x1 * back + ox, y1 * back + oy,
                               x2 * back + ox, y2 * back + oy])
                    ss.append(float(sc))
            keep = nms(bb, ss, NMS_IOU)
            cand = sorted(((bb[i], ss[i]) for i in keep), key=lambda t: -t[1])
            t3 = time.perf_counter()

            if k >= warmup:
                t_pre += t1 - t0; t_inf += t2 - t1; t_post += t3 - t2
                per_frame_ms.append((t3 - t0) * 1000.0)
                n_frames += 1
            for gi, g in enumerate(r["gt"]):
                sz = box_size(g)
                hits = [c for c in cand if iou(c[0], g) >= IOU_MATCH]
                out.append({
                    "config": name, "file_name": r["file_name"], "gt_index": gi,
                    "diameter": sz["diameter"],
                    "diameter_model_px": round(to_model_scale(sz["diameter"], tile, res), 3),
                    "size_bucket": size_bucket(sz["diameter"]),
                    "detected": bool(hits),
                    "emitted_by_production_policy": bool(cand)
                                                    and iou(cand[0][0], g) >= IOU_MATCH,
                    "best_score": round(max((h[1] for h in hits), default=0.0), 4)})
            matched = set()
            for c in cand:
                for gi, g in enumerate(r["gt"]):
                    if gi not in matched and iou(c[0], g) >= IOU_MATCH:
                        matched.add(gi)
                        break
            out.append({"config": name, "file_name": r["file_name"], "gt_index": -1,
                        "n_candidates": len(cand), "n_matched": len(matched)})
            if (k + 1) % 200 == 0:
                print(f"    {name} {k+1}/{len(rows)}", flush=True)

    peak = torch.cuda.max_memory_allocated() / 1e6
    reserved = torch.cuda.max_memory_reserved() / 1e6
    del model
    gc.collect(); torch.cuda.empty_cache()
    n = max(n_frames, 1)
    timing = {
        "tiles_per_frame": nt, "gpu_batch": gb,
        "magnification": round(res / float(tile), 4),
        "preprocess_ms_per_frame": round(t_pre / n * 1000, 3),
        "shuttle_inference_ms_per_frame": round(t_inf / n * 1000, 3),
        "postprocess_ms_per_frame": round(t_post / n * 1000, 3),
        "total_ms_per_frame": round((t_pre + t_inf + t_post) / n * 1000, 3),
        "p50_ms_per_frame": round(float(np.percentile(per_frame_ms, 50)), 3),
        "p95_ms_per_frame": round(float(np.percentile(per_frame_ms, 95)), 3),
        "fps_shuttle_stage_only": round(n / max(t_pre + t_inf + t_post, 1e-9), 3),
        "peak_vram_allocated_mb": round(peak, 1),
        "peak_vram_reserved_mb": round(reserved, 1),
        "timed_frames": n, "warmup_frames_excluded": min(warmup, len(rows)),
        "note": "per-frame amortised, CUDA-synchronised around every stage",
    }
    return out, timing


def score(out, name, timing, n_frames):
    gts = [r for r in out if r["gt_index"] >= 0]
    frames = [r for r in out if r["gt_index"] == -1]
    n = len(gts)
    tp = sum(r["detected"] for r in gts)
    lo, hi = wilson(tp, n)
    cand = sum(f["n_candidates"] for f in frames)
    matched = sum(f["n_matched"] for f in frames)
    fp = cand - matched
    row = {"config": name, "gt": n, "tp": tp, "fn": n - tp,
           "recall": round(tp / max(n, 1), 4), "recall_ci_lo": lo, "recall_ci_hi": hi,
           "production_policy_recall": round(
               sum(r["emitted_by_production_policy"] for r in gts) / max(n, 1), 4),
           "candidates_per_frame": round(cand / max(n_frames, 1), 4),
           "false_positives_per_frame": round(fp / max(n_frames, 1), 4),
           "candidate_precision": round(matched / cand, 4) if cand else None,
           **{k: v for k, v in timing.items() if k != "note"}}
    for b in BUCKET_NAMES:
        sub = [r for r in gts if r["size_bucket"] == b]
        row[f"recall_{b}"] = (round(sum(r["detected"] for r in sub) / len(sub), 4)
                              if sub else None)
        row[f"n_{b}"] = len(sub)
    row["median_confidence_of_tp"] = med([r["best_score"] for r in gts if r["detected"]])
    return row


def verdict(table):
    """
    STEP 13. RESOLUTION_LIMITED or LIKELY_REPRESENTATION_OR_DATA_LIMITED, from the
    measured magnification response - not from which row has the biggest number.

    The test is the SLOPE across the magnification ladder in the size band where the
    model is failing, because a model that is resolution limited must improve when the
    same object arrives twice as large. A model that does not is failing on something
    other than pixels.
    """
    by = {r["config"]: r for r in table}
    ladder = [("F_FULLFRAME", 1.6), ("A_BASELINE_TILE256", 4.0), ("B_TILE192", 5.333),
              ("E_RES1536", 6.0), ("C_TILE128", 8.0)]
    pts = [(m, by[c]["recall"], by[c].get("recall_4-6px"), by[c].get("recall_6-8px"))
           for c, m in ladder if c in by]
    base = by.get("A_BASELINE_TILE256")
    best = max((r for r in table), key=lambda r: r["recall"]) if table else None
    gain = (best["recall"] - base["recall"]) if (best and base) else None
    # response between the production point and double its magnification
    hi = by.get("C_TILE128")
    doubling = (round(hi["recall"] - base["recall"], 4)
                if (hi and base) else None)
    small_doubling = (round((hi.get("recall_4-6px") or 0)
                            - (base.get("recall_4-6px") or 0), 4)
                      if (hi and base) else None)
    if doubling is None:
        call = "INCONCLUSIVE"
    elif doubling >= 0.05:
        call = "RESOLUTION_LIMITED"
    elif doubling >= 0.02:
        call = "PARTIALLY_RESOLUTION_LIMITED"
    else:
        call = "LIKELY_REPRESENTATION_OR_DATA_LIMITED"
    return {
        "magnification_ladder": [{"magnification": m, "recall": r,
                                  "recall_4_6px": s, "recall_6_8px": t}
                                 for m, r, s, t in pts],
        "recall_change_from_4x_to_8x": doubling,
        "recall_change_from_4x_to_8x_in_4_6px_band": small_doubling,
        "best_config": None if best is None else best["config"],
        "best_config_gain_over_baseline": None if gain is None else round(gain, 4),
        "tile_geometry_only_delta_A_to_D": (
            round(by["D_OVERLAP128"]["recall"] - base["recall"], 4)
            if ("D_OVERLAP128" in by and base) else None),
        "interpolation_only_delta_A_to_G": (
            round(by["G_UPSCALE_CUBIC"]["recall"] - base["recall"], 4)
            if ("G_UPSCALE_CUBIC" in by and base) else None),
        "decision_rule": "RESOLUTION_LIMITED if doubling the magnification from the "
                         "production 4.0x to 8.0x moves overall recall by >= 5 pp; "
                         "PARTIALLY if >= 2 pp; otherwise the limit is not scale",
        "call": call,
        "caveat": "the checkpoint was trained at tile 256 / resolution 1024. B, C and E "
                  "move the object scale AND the train/test scale statistics at the same "
                  "time, so a null result is stronger evidence than a positive one: an "
                  "improvement could be scale, a non-improvement cannot be blamed on "
                  "insufficient scale.",
    }


# --------------------------------------------------------------- STEP 15 unseen video
def night(video, seconds=20.0, start=0.0, configs=("A_BASELINE_TILE256", "C_TILE128")):
    """
    Unlabelled footage. COUNTS AND SIZES ONLY.

    There is no ground truth for this clip, so recall, precision and false-negative rate
    are all UNKNOWN and none of them is computed here. A detection that appears only
    under C_TILE128 is a new detection, not a recovered shuttle; calling it a recovery
    would be inventing the label this section exists to say we do not have.
    """
    cap = cv2.VideoCapture(video)
    if not cap.isOpened():
        raise SystemExit(f"cannot open {video}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(start * fps))
    frames = []
    for _ in range(int(seconds * fps)):
        ok, f = cap.read()
        if not ok:
            break
        frames.append(cv2.cvtColor(cv2.resize(f, (NET, NET), interpolation=cv2.INTER_AREA),
                                   cv2.COLOR_BGR2RGB))
    cap.release()
    if not frames:
        raise SystemExit("no frames decoded")

    out = {"video": os.path.abspath(video), "source_resolution": [W, H], "fps": round(fps, 3),
           "frames": len(frames), "start_sec": start,
           "GROUND_TRUTH": "NONE - this clip is unlabelled",
           "UNKNOWN": ["true recall", "true precision", "actual false-negative rate",
                       "whether any additional detection is a real shuttle"],
           "MEASURED": {}}
    for cname in configs:
        cfg = next(c for c in CONFIGS if c[0] == cname)
        _n, tile, overlap, res, interp, _w = cfg
        origins = origins_for(tile, overlap)
        nt, gb = len(origins), gpu_batch_for(len(origins))
        torch.cuda.empty_cache(); torch.cuda.reset_peak_memory_stats()
        model = load_rfdetr(CKPT, res, 10, fp16=True, batch_size=gb)
        per_frame, sizes, t_all = [], [], 0.0
        with torch.inference_mode():
            for i, img in enumerate(frames):
                t0 = time.perf_counter()
                crops = [img[oy:oy + tile, ox:ox + tile] for ox, oy in origins]
                if interp is not None:
                    crops = [cv2.resize(c, (res, res), interpolation=interp) for c in crops]
                dets = []
                for j in range(0, nt, gb):
                    dets.extend(as_list(model.predict(crops[j:j + gb],
                                                      threshold=PROD_THRESHOLD)))
                torch.cuda.synchronize()
                bb, ss = [], []
                back = (tile / float(res)) if interp is not None else 1.0
                for j, (ox, oy) in enumerate(origins):
                    if j >= len(dets):
                        break
                    b, s = unpack(dets[j])
                    for (x1, y1, x2, y2), sc in zip(b, s):
                        bb.append([x1 * back + ox, y1 * back + oy,
                                   x2 * back + ox, y2 * back + oy])
                        ss.append(float(sc))
                keep = nms(bb, ss, NMS_IOU)
                if i >= 8:
                    t_all += time.perf_counter() - t0
                per_frame.append(len(keep))
                for k in keep:
                    sz = box_size(bb[k])
                    sizes.append({"frame": i, "diameter": sz["diameter"],
                                  "diameter_model_px": round(
                                      to_model_scale(sz["diameter"], tile, res), 3),
                                  "bucket": size_bucket(sz["diameter"]),
                                  "score": round(ss[k], 4)})
        peak = torch.cuda.max_memory_allocated() / 1e6
        del model; gc.collect(); torch.cuda.empty_cache()

        # temporal persistence of the emitted-one-per-frame production policy
        hit = [i for i, c in enumerate(per_frame) if c]
        runs, cur = [], 0
        for i in range(len(per_frame)):
            if per_frame[i]:
                cur += 1
            elif cur:
                runs.append(cur); cur = 0
        if cur:
            runs.append(cur)
        d = [s["diameter"] for s in sizes]
        n_timed = max(len(frames) - 8, 1)
        out["MEASURED"][cname] = {
            "tiles_per_frame": nt, "magnification": round(res / tile, 4),
            "frames_with_at_least_one_candidate": len(hit),
            "frame_coverage": round(len(hit) / len(frames), 4),
            "candidates_per_frame": round(sum(per_frame) / len(frames), 4),
            "max_candidates_on_one_frame": max(per_frame),
            "frames_with_more_than_one_candidate": sum(1 for c in per_frame if c > 1),
            "detection_runs": len(runs),
            "single_frame_runs": sum(1 for r in runs if r == 1),
            "mean_run_frames": round(sum(runs) / max(len(runs), 1), 3),
            "detection_size_640px": ({
                "n": len(d), "median": round(float(np.median(d)), 3),
                "p10": round(float(np.percentile(d, 10)), 3),
                "p90": round(float(np.percentile(d, 90)), 3),
                "min": round(min(d), 3), "max": round(max(d), 3)} if d else None),
            "detection_size_model_px_median": (
                round(float(np.median([s["diameter_model_px"] for s in sizes])), 3)
                if sizes else None),
            "size_bucket_counts": {b: sum(1 for s in sizes if s["bucket"] == b)
                                   for b in BUCKET_NAMES},
            "median_confidence": (round(float(np.median([s["score"] for s in sizes])), 4)
                                  if sizes else None),
            "ms_per_frame": round(t_all / n_timed * 1000, 3),
            "peak_vram_allocated_mb": round(peak, 1),
        }
        print(f"  {cname}: coverage {out['MEASURED'][cname]['frame_coverage']:.3f}  "
              f"cand/frame {out['MEASURED'][cname]['candidates_per_frame']:.3f}  "
              f"median size {out['MEASURED'][cname]['detection_size_640px']}", flush=True)

    a, b = configs[0], configs[-1]
    out["comparison"] = {
        "note": f"{b} produces this many more candidates per frame than {a}. Without "
                f"labels it is NOT known how many are shuttles.",
        "extra_candidates_per_frame": round(
            out["MEASURED"][b]["candidates_per_frame"]
            - out["MEASURED"][a]["candidates_per_frame"], 4),
        "extra_frame_coverage": round(out["MEASURED"][b]["frame_coverage"]
                                      - out["MEASURED"][a]["frame_coverage"], 4),
        "cost_ms_per_frame": round(out["MEASURED"][b]["ms_per_frame"]
                                   - out["MEASURED"][a]["ms_per_frame"], 3)}
    with open(os.path.join(OUT, "night_measured.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)
    print(json.dumps(out["comparison"], indent=1))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", required=True, choices=["run", "frozen", "night"])
    ap.add_argument("--video", default=os.path.join(HERE, "runs", "night.mp4"))
    ap.add_argument("--seconds", type=float, default=20.0)
    ap.add_argument("--split", default="valid")
    ap.add_argument("--every", type=int, default=2,
                    help="deterministic subsample stride over the split")
    ap.add_argument("--only", nargs="*", default=None)
    ap.add_argument("--tag", default=None,
                    help="override the output tag; used for side experiments so they "
                         "cannot overwrite the main valid/test results")
    a = ap.parse_args()
    if a.stage == "night":
        os.makedirs(OUT, exist_ok=True)
        print(f"unseen video, NO GROUND TRUTH: {os.path.basename(a.video)}", flush=True)
        night(a.video, a.seconds)
        return
    if a.stage == "run" and a.split == "test":
        raise SystemExit("selection runs on valid; use --stage frozen for the test split")
    os.makedirs(OUT, exist_ok=True)

    rows, n_all, gt_all = frame_list(a.split, a.every)
    gt_sel = sum(len(r["gt"]) for r in rows)
    print(f"{a.split}: {len(rows)}/{n_all} frames (every {a.every}th, sorted), "
          f"{gt_sel}/{gt_all} ground-truth shuttles\n")

    cfgs = [c for c in CONFIGS if not a.only or c[0] in a.only]
    table, raw = [], []
    for c in cfgs:
        origins = origins_for(c[1], c[2])
        print(f"[{c[0]}] tile {c[1]} overlap {c[2]} res {c[3]} "
              f"-> {len(origins)} tiles/frame, magnification {c[3]/c[1]:.2f}x", flush=True)
        out, timing = run_config(c, rows, a.split)
        raw.extend(out)
        r = score(out, c[0], timing, len(rows))
        r["isolates"] = c[5]
        table.append(r)
        print(f"    recall {r['recall']:.4f}  4-6px {r['recall_4-6px']}  "
              f"6-8px {r['recall_6-8px']}  fp/frame {r['false_positives_per_frame']}  "
              f"{r['total_ms_per_frame']} ms/frame  {r['peak_vram_allocated_mb']} MB\n",
              flush=True)

    v = verdict(table)
    tag = a.tag or ("frozen_test" if a.split == "test" else a.split)
    write_csv(os.path.join(OUT, f"controlled_intervention_results_{tag}.csv"), table)
    # per-GT outcomes, so that two configurations landing on the same recall can be
    # checked for whether they found the SAME shuttles or merely the same number
    write_csv(os.path.join(OUT, f"intervention_per_gt_{tag}.csv"),
              [r for r in raw if r["gt_index"] >= 0],
              ["config", "file_name", "gt_index", "diameter", "diameter_model_px",
               "size_bucket", "detected", "emitted_by_production_policy", "best_score"])
    with open(os.path.join(OUT, f"intervention_{tag}.json"), "w", encoding="utf-8") as f:
        json.dump({"split": a.split, "subsample_stride": a.every,
                   "frames_used": len(rows), "frames_in_split": n_all,
                   "gt_used": gt_sel, "gt_in_split": gt_all,
                   "checkpoint": os.path.relpath(CKPT, HERE).replace("\\", "/"),
                   "threshold": PROD_THRESHOLD, "nms_iou": NMS_IOU,
                   "iou_match": IOU_MATCH, "configs": table, "step13_verdict": v}, f,
                  indent=1)

    print("=" * 108)
    print(f"{'config':<20}{'recall':>8}{'<4':>7}{'4-6':>7}{'6-8':>7}{'8-10':>7}"
          f"{'10-15':>7}{'fp/f':>8}{'ms/f':>9}{'p95':>8}{'VRAM':>9}{'tiles':>7}")
    for r in table:
        def g(k):
            v2 = r.get(k)
            return "  -  " if v2 is None else f"{v2:.3f}"
        print(f"{r['config']:<20}{r['recall']:>8.4f}{g('recall_<4px'):>7}"
              f"{g('recall_4-6px'):>7}{g('recall_6-8px'):>7}{g('recall_8-10px'):>7}"
              f"{g('recall_10-15px'):>7}{r['false_positives_per_frame']:>8.3f}"
              f"{r['total_ms_per_frame']:>9.1f}{r['p95_ms_per_frame']:>8.1f}"
              f"{r['peak_vram_allocated_mb']:>9.1f}{r['tiles_per_frame']:>7}")
    print("=" * 108)
    def d(x):
        return "  n/a  " if x is None else f"{x:+.4f}"

    print(f"\nSTEP 13 verdict: {v['call']}")
    print(f"  4.0x -> 8.0x magnification: overall {d(v['recall_change_from_4x_to_8x'])}"
          f"   in the 4-6px band "
          f"{d(v['recall_change_from_4x_to_8x_in_4_6px_band'])}")
    print(f"  tile geometry only (A->D):  {d(v['tile_geometry_only_delta_A_to_D'])}")
    print(f"  interpolation only (A->G):  {d(v['interpolation_only_delta_A_to_G'])}")
    for p in v["magnification_ladder"]:
        print(f"    {p['magnification']:>6.2f}x  recall {p['recall']:.4f}  "
              f"4-6px {p['recall_4_6px']}  6-8px {p['recall_6_8px']}")


if __name__ == "__main__":
    main()
