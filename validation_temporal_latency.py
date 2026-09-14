"""
STEP 7 (detection temporal consistency) and STEP 10 (latency attribution).

TEMPORAL CONSISTENCY IS NOT TRACKING ACCURACY.
    No tracker is built or used here. The question asked is narrower: given the SAME
    physical shuttle visible on two consecutive annotated frames, does the DETECTOR find
    it on both? A miss is reported as a detection dropout, never as a tracking failure.

    The test split is a set of frames sampled from clips, so consecutive pairs must be
    recovered from the filenames (clip id + frame number) and only pairs whose frame
    numbers differ by exactly 1 are used. Everything else is excluded rather than
    interpolated.

LATENCY IS MEASURED PER FRAME, CUDA-SYNCHRONISED.
    Each sub-stage is timed separately with an explicit torch.cuda.synchronize() so GPU
    work cannot be attributed to whatever ran next. Warm-up iterations are discarded.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import sys
import time

import cv2
import numpy as np
import torch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from pipeline import as_list, nms, tile_origins, unpack             # noqa: E402
from src.components.rfdetr_backend import load_rfdetr               # noqa: E402
from src.config_validation import resolve_threshold                 # noqa: E402


def _prod_thresholds():
    import yaml
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
              encoding="utf-8") as f:
        c = yaml.safe_load(f)
    return resolve_threshold(c, "racket")[0], resolve_threshold(c, "shuttle")[0]
from validation_dataset_audit import clip_and_frame                 # noqa: E402

OUT = os.path.join(HERE, "outputs", "racket_shuttle_validation")
NET, TILE, OVERLAP = 640, 256, 64
AXIS = tile_origins(NET, TILE, OVERLAP)
ORIGINS = [(ox, oy) for oy in AXIS for ox in AXIS]


def _iou(a, b):
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    w, h = max(0.0, x2 - x1), max(0.0, y2 - y1)
    inter = w * h
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


# ------------------------------------------------------------------- STEP 7
def temporal(matching_file, coco_file, out_file, kind="shuttle"):
    M = json.load(open(matching_file, encoding="utf-8"))["per_image"]
    coco = json.load(open(coco_file, encoding="utf-8"))
    gt_by_img = collections.defaultdict(list)
    for a in coco["annotations"]:
        x, y, w, h = a["bbox"]
        gt_by_img[a["image_id"]].append([x, y, x + w, y + h])
    name_of = {i["id"]: i["file_name"] for i in coco["images"]}
    gt_by_name = {name_of[k]: v for k, v in gt_by_img.items()}

    # index frames by (clip, frame_number)
    seq = {}
    for im in coco["images"]:
        c, fr, _ = clip_and_frame(im["file_name"])
        if c is None or fr is None:
            continue
        seq[(c, fr)] = im["file_name"]

    pairs = [(k, (k[0], k[1] + 1)) for k in seq if (k[0], k[1] + 1) in seq]
    pairs.sort()

    detected = lambda fn: bool(M.get(fn, {}).get("tp"))
    has_gt = lambda fn: bool(gt_by_name.get(fn))

    both_gt = [p for p in pairs if has_gt(seq[p[0]]) and has_gt(seq[p[1]])]
    persist = sum(1 for a, b in both_gt if detected(seq[a]) and detected(seq[b]))
    dropout = sum(1 for a, b in both_gt if detected(seq[a]) and not detected(seq[b]))
    recover = sum(1 for a, b in both_gt if not detected(seq[a]) and detected(seq[b]))
    neither = sum(1 for a, b in both_gt if not detected(seq[a]) and not detected(seq[b]))

    # false-positive persistence: does a spurious box survive to the next frame?
    fp_pairs = 0
    fp_persist = 0
    for a, b in pairs:
        fa = M.get(seq[a], {}).get("fp", [])
        fb = M.get(seq[b], {}).get("fp", [])
        for d in fa:
            fp_pairs += 1
            if any(_iou(d["box"], e["box"]) > 0.1 for e in fb):
                fp_persist += 1

    # confidence stability and centre displacement on consecutive TRUE positives
    dconf, ddist = [], []
    for a, b in both_gt:
        ta = M.get(seq[a], {}).get("tp", [])
        tb = M.get(seq[b], {}).get("tp", [])
        if not ta or not tb:
            continue
        pa = max(ta, key=lambda d: d["score"])
        pb = max(tb, key=lambda d: d["score"])
        dconf.append(abs(pa["score"] - pb["score"]))
        ca = ((pa["box"][0] + pa["box"][2]) / 2, (pa["box"][1] + pa["box"][3]) / 2)
        cb = ((pb["box"][0] + pb["box"][2]) / 2, (pb["box"][1] + pb["box"][3]) / 2)
        ddist.append(float(np.hypot(cb[0] - ca[0], cb[1] - ca[1])))

    n = max(len(both_gt), 1)
    doc = {
        "note": "DETECTION temporal consistency. No tracker is involved; a miss is a "
                "detector dropout, not a tracking failure.",
        "pair_definition": "two frames of the SAME clip whose frame numbers differ by 1, "
                           "both carrying ground truth",
        "n_consecutive_pairs_found": len(pairs),
        "n_pairs_with_gt_on_both": len(both_gt),
        "both_detected": persist, "dropout_after_detection": dropout,
        "recovered_after_miss": recover, "missed_on_both": neither,
        "detection_persistence_rate": round(persist / n, 4),
        "single_frame_dropout_rate": round(dropout / n, 4),
        "missed_on_both_rate": round(neither / n, 4),
        "false_positive_persistence": {
            "n_fp_observed_with_a_next_frame": fp_pairs,
            "n_persisting_to_next_frame": fp_persist,
            "rate": round(fp_persist / max(fp_pairs, 1), 4),
            "interpretation": "a LOW rate means false positives flicker frame to frame, "
                              "which a future temporal filter could suppress; a HIGH "
                              "rate means they are stable and would survive one"},
        "confidence_delta_between_consecutive_detections": _stats(dconf),
        "centre_displacement_px_between_consecutive_detections": _stats(ddist),
    }
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    print(f"\n=== {kind} detection temporal consistency")
    print(f"  consecutive pairs with GT on both: {len(both_gt)} "
          f"(of {len(pairs)} consecutive pairs)")
    print(f"  both detected     {persist:>5}  ({persist/n:6.1%})")
    print(f"  dropout           {dropout:>5}  ({dropout/n:6.1%})")
    print(f"  recovered         {recover:>5}  ({recover/n:6.1%})")
    print(f"  missed on both    {neither:>5}  ({neither/n:6.1%})")
    print(f"  FP persistence    {fp_persist}/{fp_pairs} = "
          f"{fp_persist/max(fp_pairs,1):.1%}")
    if ddist:
        print(f"  centre displacement median {np.median(ddist):.1f}px  "
              f"p95 {np.percentile(ddist,95):.1f}px")
    return doc


def _stats(v):
    if not v:
        return None
    a = np.array(v, float)
    return {"n": int(len(a)), "median": round(float(np.median(a)), 4),
            "p90": round(float(np.percentile(a, 90)), 4),
            "p95": round(float(np.percentile(a, 95)), 4),
            "max": round(float(a.max()), 4), "mean": round(float(a.mean()), 4)}


# ------------------------------------------------------------------ STEP 10
def latency(video, start=300.0, n_frames=120, warmup=16):
    cap = cv2.VideoCapture(video)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(start * fps))
    frames = []
    for _ in range(n_frames + warmup):
        ok, f = cap.read()
        if not ok:
            break
        frames.append(f)
    cap.release()
    W, H = frames[0].shape[1], frames[0].shape[0]

    racket = load_rfdetr(os.path.join(HERE, "runs/racket_medium_1152/checkpoint_best_total.pth"),
                         1152, 20, True, 1)
    shuttle = load_rfdetr(os.path.join(HERE, "runs/shuttle_medium_1024/checkpoint_best_total.pth"),
                          1024, 10, True, len(ORIGINS))
    torch.cuda.reset_peak_memory_stats()
    RTHR, STHR = _prod_thresholds()

    R = collections.defaultdict(list)
    S = collections.defaultdict(list)
    with torch.inference_mode():
        for i, fr in enumerate(frames):
            rec = i >= warmup
            t0 = time.perf_counter()
            small = cv2.cvtColor(cv2.resize(fr, (NET, NET), interpolation=cv2.INTER_AREA),
                                 cv2.COLOR_BGR2RGB)
            torch.cuda.synchronize(); dt_pre = time.perf_counter() - t0

            # ---- racket
            t0 = time.perf_counter()
            d = as_list(racket.predict([small], threshold=RTHR))
            torch.cuda.synchronize(); dt_rgpu = time.perf_counter() - t0
            t0 = time.perf_counter()
            b, s = unpack(d[0]) if d else ([], [])
            _ = [[x1 * W / NET, y1 * H / NET, x2 * W / NET, y2 * H / NET]
                 for x1, y1, x2, y2 in b]
            dt_rpost = time.perf_counter() - t0

            # ---- shuttle
            t0 = time.perf_counter()
            crops = [small[oy:oy + TILE, ox:ox + TILE] for ox, oy in ORIGINS]
            dt_tile = time.perf_counter() - t0
            t0 = time.perf_counter()
            dets = as_list(shuttle.predict(crops, threshold=STHR))
            torch.cuda.synchronize(); dt_sgpu = time.perf_counter() - t0
            t0 = time.perf_counter()
            bb, ss = [], []
            for k, (ox, oy) in enumerate(ORIGINS):
                if k >= len(dets):
                    break
                bx, sc = unpack(dets[k])
                for (x1, y1, x2, y2), c in zip(bx, sc):
                    bb.append([x1 + ox, y1 + oy, x2 + ox, y2 + oy]); ss.append(float(c))
            dt_restore = time.perf_counter() - t0
            t0 = time.perf_counter()
            keep = nms(bb, ss, 0.45)
            _ = [[bb[k][0] * W / NET, bb[k][1] * H / NET,
                  bb[k][2] * W / NET, bb[k][3] * H / NET] for k in keep]
            dt_nms = time.perf_counter() - t0

            if rec:
                R["preprocess"].append(dt_pre * 1000)
                R["gpu_inference"].append(dt_rgpu * 1000)
                R["postprocess"].append(dt_rpost * 1000)
                R["total"].append((dt_pre + dt_rgpu + dt_rpost) * 1000)
                S["preprocess"].append(dt_pre * 1000)
                S["tile_generation"].append(dt_tile * 1000)
                S["gpu_inference"].append(dt_sgpu * 1000)
                S["box_restoration"].append(dt_restore * 1000)
                S["nms"].append(dt_nms * 1000)
                S["total"].append((dt_pre + dt_tile + dt_sgpu + dt_restore + dt_nms) * 1000)

    peak = torch.cuda.max_memory_allocated() / 1e6
    del racket, shuttle
    torch.cuda.empty_cache()

    def summ(d):
        o = {}
        for k, v in d.items():
            a = np.array(v)
            o[k] = {"mean_ms": round(float(a.mean()), 3),
                    "median_ms": round(float(np.median(a)), 3),
                    "p95_ms": round(float(np.percentile(a, 95)), 3),
                    "fps_equivalent": round(1000.0 / max(a.mean(), 1e-9), 2)}
        return o
    meta = {"video": os.path.basename(video), "resolution": f"{W}x{H}",
            "frames_timed": len(R["total"]), "warmup_discarded": warmup,
            "cuda_synchronised": True, "units": "milliseconds per frame",
            "peak_vram_mb_both_models": round(peak, 1),
            "note": "preprocess is the SHARED 640x640 resize, counted in both models' "
                    "totals; it is paid once per frame in the unified pipeline, so the "
                    "two totals must not simply be added."}
    return {"meta": meta, "racket": summ(R), "shuttle": summ(S)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", required=True, choices=["temporal", "latency"])
    ap.add_argument("--video", default=r"C:\Users\Welcome\Desktop\EDWIN JOY _ KERALA STATE SENIOR RANKING BADMINTON 2026.mp4")
    a = ap.parse_args()
    os.makedirs(os.path.join(OUT, "benchmark"), exist_ok=True)
    if a.stage == "temporal":
        temporal(os.path.join(OUT, "shuttle", "_matching_shuttle_frame.json"),
                 os.path.join(HERE, "rfdetr_data", "shuttle_merged", "test",
                              "_annotations.coco.json"),
                 os.path.join(OUT, "shuttle", "temporal_consistency.json"), "shuttle")
        temporal(os.path.join(OUT, "racket", "_matching_racket.json"),
                 os.path.join(HERE, "rfdetr_data", "racket_clean", "test",
                              "_annotations.coco.json"),
                 os.path.join(OUT, "racket", "temporal_consistency.json"), "racket")
    else:
        doc = latency(a.video)
        with open(os.path.join(OUT, "benchmark", "racket_latency.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"meta": doc["meta"], "stages": doc["racket"]}, f, indent=1)
        with open(os.path.join(OUT, "benchmark", "shuttle_latency.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"meta": doc["meta"], "stages": doc["shuttle"]}, f, indent=1)
        print(f"\n=== latency  {doc['meta']['resolution']}  "
              f"{doc['meta']['frames_timed']} frames, CUDA-synchronised")
        for nm in ("racket", "shuttle"):
            print(f"  --- {nm}")
            for k, v in doc[nm].items():
                print(f"    {k:<18}{v['mean_ms']:>9.3f} ms  median {v['median_ms']:>8.3f}"
                      f"  p95 {v['p95_ms']:>8.3f}  = {v['fps_equivalent']:>7.2f} fps")
        print(f"  peak VRAM (both models) {doc['meta']['peak_vram_mb_both_models']} MB")


if __name__ == "__main__":
    main()
