"""
STEP 7 - failure-stratified evaluation, baseline vs control vs candidate.

    python eval_shuttle_candidate.py --stage run  --model baseline  --split valid
    python eval_shuttle_candidate.py --stage run  --model candidate --split valid
    python eval_shuttle_candidate.py --stage compare --split valid
    python eval_shuttle_candidate.py --stage run --model candidate --split test  # ONCE

Every model is run through the EXACT production path - 640 frame, 9 tiles of 256 with 64
overlap, per-frame NMS across tiles at 0.45, threshold 0.55, one shuttle emitted - so the
numbers are comparable to the production figures and to each other.

THREE RECALLS ARE REPORTED AND THEY ARE NOT INTERCHANGEABLE
    detector_candidate_recall   any surviving candidate matches the ground truth.
                                This is DETECTION capability.
    production_emitted_recall   the rank-1 candidate matches it. This is what the
                                pipeline actually emits under keep_best_only.
    precision / FP per frame    computed on the emitted candidate, matching the way the
                                0.55 threshold promotion was measured.

STRATA ARE FIXED IN ADVANCE and include the one that matters most: the set of ground-truth
instances on which the BASELINE produced no response at all. If targeted data works, that
group is where it has to show up.
"""
from __future__ import annotations

import argparse
import collections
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

from shuttle_improvement import (CKPT, CLUTTER_HIGH, MERGED, OUT,     # noqa: E402
                                 clutter_band, detect_frame, load_baseline,
                                 verify_baseline)
from shuttle_candidate_audit import IOU_MATCH, NET, PROD_THRESHOLD, iou  # noqa: E402
from small_shuttle_audit import (BUCKET_NAMES, box_size, med,          # noqa: E402
                                 patch_metrics, size_bucket, wilson, write_csv)
from validation_dataset_audit import clip_and_frame                    # noqa: E402

# WHICH FILE IN A RUN DIRECTORY ACTUALLY HOLDS THE FINE-TUNED WEIGHTS
#
# This cost a wasted evaluation round and is worth spelling out. rfdetr writes four
# checkpoints per run, and two of them are traps:
#
#   checkpoint_best_total.pth    the "best" by total loss. On a fine-tune of an already
#                                converged model the initial evaluation is never beaten,
#                                so this file is BIT-IDENTICAL to the initialisation.
#   checkpoint_best_ema.pth      same trap: the EMA starts at the initialisation and its
#                                best was recorded at epoch 0, before training moved it.
#   checkpoint_best_regular.pth  the best non-EMA weights by validation mAP. Genuinely
#                                fine-tuned. Selected per arm, so the two arms may sit at
#                                different epochs - that is model selection working.
#   last_ema.pth                 the EMA after the full schedule. Genuinely fine-tuned and
#                                at the SAME epoch for both arms.
#
# Evaluating `best_total` compared three copies of the baseline and produced three
# identical metric tables. `test_candidate_weights_actually_differ_from_baseline` now
# fails loudly if that ever happens again.
CHECKPOINT_VARIANTS = {
    "reg": "checkpoint_best_regular.pth",     # per-arm validation-selected best
    "lastema": "last_ema.pth",                # identical schedule endpoint, both arms
}


def _ckpt(run_dir, variant):
    return os.path.join(HERE, "runs", run_dir, CHECKPOINT_VARIANTS[variant])


MODELS = {
    "baseline": CKPT,
    "control": _ckpt("shuttle_medium_1024_control", "reg"),
    "candidate": _ckpt("shuttle_medium_1024_targeted", "reg"),
    "control_lastema": _ckpt("shuttle_medium_1024_control", "lastema"),
    "candidate_lastema": _ckpt("shuttle_medium_1024_targeted", "lastema"),
}
SIZE_BANDS = (("0-4px", 0.0, 4.0), ("4-6px", 4.0, 6.0), ("6-8px", 6.0, 8.0),
              ("8-11px", 8.0, 11.0), (">11px", 11.0, 1e9))


def leaked_eval_frames(split):
    import csv
    p = os.path.join(OUT, "cross_split_duplicates.csv")
    if not os.path.exists(p):
        return set()
    with open(p, encoding="utf-8") as f:
        return {r["file_name"] for r in csv.DictReader(f) if r["split"] == split}


def clip_brightness(split):
    """Per-clip median frame brightness, for the low-light stratum."""
    root = os.path.join(MERGED, split)
    with open(os.path.join(root, "_annotations.coco.json"), encoding="utf-8") as f:
        coco = json.load(f)
    by = collections.defaultdict(list)
    for im in coco["images"]:
        g = cv2.imread(os.path.join(root, im["file_name"]), cv2.IMREAD_GRAYSCALE)
        if g is not None:
            by[clip_and_frame(im["file_name"])[0]].append(float(g.mean()))
    med_by = {c: float(np.median(v)) for c, v in by.items() if v}
    if not med_by:
        return {}, 0.0
    cut = float(np.percentile(list(med_by.values()), 33))
    return med_by, cut


def weights_digest(path):
    """SHA-256 over the model tensors only, ignoring optimizer state and metadata."""
    import hashlib
    d = torch.load(path, map_location="cpu", weights_only=False)
    w = d.get("model") or d.get("ema") or d.get("state_dict") or {}
    h = hashlib.sha256()
    for k in sorted(w):
        t = w[k]
        if hasattr(t, "detach"):
            h.update(k.encode())
            h.update(t.detach().cpu().float().numpy().tobytes())
    return h.hexdigest()


def run_model(name, split, threshold=PROD_THRESHOLD):
    path = MODELS[name]
    if not os.path.exists(path):
        raise SystemExit(f"{name}: missing {path}")
    if name == "baseline":
        verify_baseline()
    else:
        # Guard against the trap documented above: if a "trained" checkpoint carries the
        # baseline's weights, every metric below would be the baseline's and the whole
        # comparison would silently read as "no difference".
        if weights_digest(path) == weights_digest(CKPT):
            raise SystemExit(
                f"{name}: {os.path.relpath(path, HERE)} has weights BIT-IDENTICAL to the "
                f"baseline. This is not a trained model - see CHECKPOINT_VARIANTS.")
    root = os.path.join(MERGED, split)
    with open(os.path.join(root, "_annotations.coco.json"), encoding="utf-8") as f:
        coco = json.load(f)
    gt = collections.defaultdict(list)
    for a in coco["annotations"]:
        x, y, w, h = a["bbox"]
        gt[a["image_id"]].append([x, y, x + w, y + h])

    torch.cuda.empty_cache(); torch.cuda.reset_peak_memory_stats()
    t_load = time.perf_counter()
    from src.components.rfdetr_backend import load_rfdetr
    model = load_rfdetr(path, 1024, 10, fp16=True, batch_size=9)
    load_seconds = round(time.perf_counter() - t_load, 3)

    rows, frames, dets_for_coco = [], [], []
    t_inf, n_timed = 0.0, 0
    per_frame_ms = []
    with torch.inference_mode():
        for k, im in enumerate(coco["images"]):
            img = cv2.imread(os.path.join(root, im["file_name"]))
            if img is None:
                continue
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
            torch.cuda.synchronize()
            t0 = time.perf_counter()
            cand = detect_frame(model, rgb, threshold)
            torch.cuda.synchronize()
            dt = time.perf_counter() - t0
            if k >= 8:
                t_inf += dt; n_timed += 1; per_frame_ms.append(dt * 1000)

            # low-floor pass for the NO_RESPONSE definition
            low = detect_frame(model, rgb, 0.01)
            boxes = gt.get(im["id"], [])
            emitted_ok = set()
            for gi, g in enumerate(boxes):
                sz = box_size(g)
                pm = patch_metrics(gray, g)
                hits = [c for c in cand if iou(c["bbox"], g) >= IOU_MATCH]
                lowhit = [c for c in low if iou(c["bbox"], g) >= IOU_MATCH]
                emitted = bool(cand) and iou(cand[0]["bbox"], g) >= IOU_MATCH
                if emitted:
                    emitted_ok.add(gi)
                rows.append({
                    "model": name, "split": split, "file_name": im["file_name"],
                    "clip": clip_and_frame(im["file_name"])[0], "gt_index": gi,
                    "diameter": sz["diameter"], "size_bucket": size_bucket(sz["diameter"]),
                    "detected": bool(hits), "emitted": emitted,
                    "score": round(max((c["score"] for c in hits), default=0.0), 4),
                    "response": ("DETECTED" if hits else
                                 "SUB_THRESHOLD" if lowhit else "NO_RESPONSE"),
                    "clutter": None if pm is None else pm["background_ring_std"],
                    "clutter_band": clutter_band(None if pm is None
                                                 else pm["background_ring_std"])})
            fp = (1 if (cand and not emitted_ok and
                        not any(iou(cand[0]["bbox"], g) >= IOU_MATCH for g in boxes))
                  else 0)
            frames.append({"file_name": im["file_name"], "gt": len(boxes),
                           "candidates": len(cand), "emitted_fp": fp})
            for c in cand:
                x1, y1, x2, y2 = c["bbox"]
                dets_for_coco.append({"image_id": im["id"], "category_id": 0,
                                      "bbox": [x1, y1, x2 - x1, y2 - y1],
                                      "score": c["score"]})
            if (k + 1) % 400 == 0:
                print(f"   {name}/{split} {k+1}/{len(coco['images'])}", flush=True)

    peak = torch.cuda.max_memory_allocated() / 1e6
    reserved = torch.cuda.max_memory_reserved() / 1e6
    del model
    gc.collect(); torch.cuda.empty_cache()

    ap = coco_ap(coco, dets_for_coco)
    perf = {"model_load_seconds": load_seconds,
            "shuttle_inference_ms_per_frame": round(t_inf / max(n_timed, 1) * 1000, 3),
            "p50_ms_per_frame": round(float(np.percentile(per_frame_ms, 50)), 3),
            "p95_ms_per_frame": round(float(np.percentile(per_frame_ms, 95)), 3),
            "peak_vram_allocated_mb": round(peak, 1),
            "peak_vram_reserved_mb": round(reserved, 1),
            "timed_frames": n_timed,
            "note": "CUDA-synchronised around the shuttle stage only, per frame, "
                    "warm-up frames excluded"}
    doc = {"model": name, "checkpoint": os.path.relpath(MODELS[name], HERE)
           .replace("\\", "/"), "split": split, "threshold": threshold,
           "coco_ap": ap, "performance": perf}
    os.makedirs(OUT, exist_ok=True)
    write_csv(os.path.join(OUT, f"pergt_{name}_{split}.csv"), rows)
    with open(os.path.join(OUT, f"frames_{name}_{split}.json"), "w",
              encoding="utf-8") as f:
        json.dump({"meta": doc, "frames": frames}, f)
    return rows, frames, doc


def coco_ap(coco, dets):
    """AP50 and AP50-95 via pycocotools, on the emitted candidate set."""
    if not dets:
        return {"AP50": 0.0, "AP50_95": 0.0}
    try:
        from pycocotools.coco import COCO
        from pycocotools.cocoeval import COCOeval
    except ImportError:
        return {"AP50": None, "AP50_95": None, "note": "pycocotools unavailable"}
    import contextlib
    import io
    gt = {"info": {}, "licenses": [], "images": coco["images"],
          "categories": [{"id": 0, "name": "shuttle"}],
          "annotations": [{**a, "iscrowd": a.get("iscrowd", 0),
                           "area": a.get("area", a["bbox"][2] * a["bbox"][3])}
                          for a in coco["annotations"]]}
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        c = COCO()
        c.dataset = gt
        c.createIndex()
        d = c.loadRes([dict(x) for x in dets])
        e = COCOeval(c, d, "bbox")
        e.evaluate(); e.accumulate(); e.summarize()
    return {"AP50": round(float(e.stats[1]), 4), "AP50_95": round(float(e.stats[0]), 4)}


# ----------------------------------------------------------------------- scoring
def score(rows, frames, label, exclude=frozenset(), dark_clips=frozenset(),
          baseline_no_response=None):
    r = [x for x in rows if x["file_name"] not in exclude]
    f = [x for x in frames if x["file_name"] not in exclude]
    n = len(r)
    if not n:
        return {"stratum": label, "n": 0}
    tp = sum(x["detected"] for x in r)
    em = sum(x["emitted"] for x in r)
    fp = sum(x["emitted_fp"] for x in f)
    lo, hi = wilson(tp, n)
    return {
        "stratum": label, "n": n, "frames": len(f),
        "detector_candidate_recall": round(tp / n, 4),
        "recall_ci_lo": lo, "recall_ci_hi": hi,
        "production_emitted_recall": round(em / n, 4),
        "precision": round(em / max(em + fp, 1), 4),
        "f1": round(2 * em / max(2 * em + fp + (n - em), 1), 4),
        "false_positives_per_frame": round(fp / max(len(f), 1), 4),
        "no_response_share": round(sum(x["response"] == "NO_RESPONSE" for x in r) / n, 4),
        "median_confidence_of_tp": med([x["score"] for x in r if x["detected"]]),
    }


def strata(rows, frames, split, baseline_no_response=None):
    leaked = leaked_eval_frames(split)
    dark, cut = clip_brightness(split)
    dark_clips = {c for c, v in dark.items() if v <= cut}
    out = [score(rows, frames, "ALL"),
           score(rows, frames, "LEAK_FREE", exclude=leaked)]
    for name, lo, hi in SIZE_BANDS:
        sub = [x for x in rows if lo <= x["diameter"] < hi]
        s = score(sub, frames, f"size={name}")
        out.append(s)
    for b in ("low", "medium", "high"):
        out.append(score([x for x in rows if x["clutter_band"] == b], frames,
                         f"clutter={b}"))
    out.append(score([x for x in rows if x["clip"] in dark_clips], frames,
                     f"low_light_clip_tercile(<= {cut:.1f} mean grey)"))
    out.append(score([x for x in rows if x["clip"] not in dark_clips], frames,
                     "brighter_two_thirds"))
    if baseline_no_response:
        sub = [x for x in rows if (x["file_name"], x["gt_index"]) in baseline_no_response]
        s = score(sub, frames, "BASELINE_NO_RESPONSE_GROUP")
        s["definition"] = ("ground-truth instances on which the BASELINE produced no "
                           "candidate at all, even at a 0.01 floor")
        out.append(s)
    return out


def load_rows(name, split):
    import csv
    p = os.path.join(OUT, f"pergt_{name}_{split}.csv")
    with open(p, encoding="utf-8") as f:
        rows = [{**r, "diameter": float(r["diameter"]),
                 "detected": r["detected"] == "True", "emitted": r["emitted"] == "True",
                 "score": float(r["score"]),
                 "clutter": float(r["clutter"]) if r["clutter"] else None,
                 "gt_index": int(r["gt_index"])} for r in csv.DictReader(f)]
    with open(os.path.join(OUT, f"frames_{name}_{split}.json"), encoding="utf-8") as f:
        d = json.load(f)
    return rows, d["frames"], d["meta"]


def compare(split, models=("baseline", "control", "candidate",
                           "control_lastema", "candidate_lastema")):
    have = [m for m in models
            if os.path.exists(os.path.join(OUT, f"pergt_{m}_{split}.csv"))]
    base_rows, _bf, _bm = load_rows("baseline", split)
    bnr = {(x["file_name"], x["gt_index"]) for x in base_rows
           if x["response"] == "NO_RESPONSE"}
    doc = {"split": split, "threshold": PROD_THRESHOLD,
           "baseline_no_response_group_size": len(bnr), "models": {}}
    for m in have:
        rows, frames, meta = load_rows(m, split)
        doc["models"][m] = {"meta": meta, "strata": strata(rows, frames, split, bnr)}
    write_csv(os.path.join(OUT, f"stratified_{split}.csv"),
              [{"model": m, **s} for m in have for s in doc["models"][m]["strata"]])
    with open(os.path.join(OUT, f"stratified_metrics_{split}.json"), "w",
              encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    if split == "test":
        with open(os.path.join(OUT, "stratified_metrics.json"), "w",
                  encoding="utf-8") as f:
            json.dump(doc, f, indent=1)
    return doc, have


def show(doc, have):
    order = [s["stratum"] for s in doc["models"][have[0]]["strata"]]
    print(f"\n{'stratum':<44}" + "".join(f"{m[:9]:>11}" for m in have))
    for key, lab in (("detector_candidate_recall", "recall"),
                     ("production_emitted_recall", "emitted"),
                     ("precision", "precision"), ("f1", "F1"),
                     ("false_positives_per_frame", "FP/frame"),
                     ("no_response_share", "no-response")):
        print(f"\n-- {lab}")
        for st in order:
            vals = []
            for m in have:
                s = next(x for x in doc["models"][m]["strata"] if x["stratum"] == st)
                vals.append(s.get(key))
            if all(v is None for v in vals):
                continue
            n = next(x for x in doc["models"][have[0]]["strata"]
                     if x["stratum"] == st).get("n", 0)
            print(f"  {st[:38]:<38}n{n:>5}" +
                  "".join(f"{(v if v is not None else 0):>11.4f}" for v in vals))
    print("\n-- COCO AP and cost")
    for m in have:
        meta = doc["models"][m]["meta"]
        print(f"  {m:<11} AP50 {meta['coco_ap']['AP50']}  AP50-95 "
              f"{meta['coco_ap']['AP50_95']}  "
              f"{meta['performance']['shuttle_inference_ms_per_frame']} ms/frame  "
              f"p95 {meta['performance']['p95_ms_per_frame']}  "
              f"VRAM {meta['performance']['peak_vram_allocated_mb']} MB  "
              f"load {meta['performance']['model_load_seconds']}s")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", required=True, choices=["run", "compare"])
    ap.add_argument("--model", choices=list(MODELS))
    ap.add_argument("--split", default="valid")
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    if a.stage == "run":
        if not a.model:
            raise SystemExit("--model is required for --stage run")
        t0 = time.perf_counter()
        _r, _f, doc = run_model(a.model, a.split)
        print(json.dumps(doc, indent=1))
        print(f"({time.perf_counter()-t0:.0f}s)")
    else:
        show(*compare(a.split))


if __name__ == "__main__":
    main()
