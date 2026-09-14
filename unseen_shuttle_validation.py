"""
STEP 7/10 (criterion C4) - unseen-video behaviour, baseline vs control vs candidate.

    python unseen_shuttle_validation.py

NO GROUND TRUTH EXISTS FOR THESE CLIPS. Nothing below is an accuracy measurement.
Recall, precision and false-negative rate are UNKNOWN and are not computed. What is
reported is what can be counted: how often each model fires, how confidently, on what
size of object, and how persistent the detections are in time.

The point of the criterion is stability, not accuracy: a model that gained corpus recall
by becoming trigger-happy shows up here as a candidate-count explosion on footage it has
never seen, and a model that gained precision by going quiet shows up as coverage
collapse.
"""
from __future__ import annotations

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

from eval_shuttle_candidate import MODELS, weights_digest                # noqa: E402
from shuttle_improvement import CKPT, OUT, detect_frame, verify_baseline  # noqa: E402
from shuttle_candidate_audit import NET, PROD_THRESHOLD                  # noqa: E402
from small_shuttle_audit import box_size, size_bucket                    # noqa: E402

CLIPS = [("night", os.path.join(HERE, "runs", "night.mp4")),
         ("smoke", os.path.join(HERE, "runs", "smoke.mp4"))]
ARMS = ("baseline", "control", "candidate")


def frames_of(path, limit=None):
    cap = cv2.VideoCapture(path)
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    out = []
    while True:
        ok, f = cap.read()
        if not ok or (limit and len(out) >= limit):
            break
        out.append(cv2.cvtColor(cv2.resize(f, (NET, NET), interpolation=cv2.INTER_AREA),
                                cv2.COLOR_BGR2RGB))
    cap.release()
    return out, (W, H), fps


def runs_of(flags):
    runs, cur = [], 0
    for f in flags:
        if f:
            cur += 1
        elif cur:
            runs.append(cur); cur = 0
    if cur:
        runs.append(cur)
    return runs


def main():
    verify_baseline()
    from src.components.rfdetr_backend import load_rfdetr
    doc = {"GROUND_TRUTH": "NONE for either clip",
           "UNKNOWN": ["true recall", "true precision", "actual false-negative rate",
                       "whether any individual detection is a shuttle"],
           "threshold": PROD_THRESHOLD, "clips": {}}

    for tag, path in CLIPS:
        if not os.path.exists(path):
            doc["clips"][tag] = {"status": "NOT_AVAILABLE"}
            continue
        imgs, wh, fps = frames_of(path)
        entry = {"path": os.path.relpath(path, HERE).replace("\\", "/"),
                 "source_resolution": list(wh), "fps": round(fps, 2),
                 "frames": len(imgs), "MEASURED": {}}
        for arm in ARMS:
            p = MODELS[arm]
            if not os.path.exists(p):
                continue
            if arm != "baseline" and weights_digest(p) == weights_digest(CKPT):
                raise SystemExit(f"{arm} carries the baseline's weights")
            torch.cuda.empty_cache(); torch.cuda.reset_peak_memory_stats()
            model = load_rfdetr(p, 1024, 10, fp16=True, batch_size=9)
            counts, sizes, scores, t = [], [], [], 0.0
            with torch.inference_mode():
                for i, im in enumerate(imgs):
                    torch.cuda.synchronize(); t0 = time.perf_counter()
                    cand = detect_frame(model, im, PROD_THRESHOLD)
                    torch.cuda.synchronize()
                    if i >= 8:
                        t += time.perf_counter() - t0
                    counts.append(len(cand))
                    for c in cand:
                        sizes.append(box_size(c["bbox"])["diameter"])
                        scores.append(c["score"])
            peak = torch.cuda.max_memory_allocated() / 1e6
            del model
            gc.collect(); torch.cuda.empty_cache()
            r = runs_of([c > 0 for c in counts])
            entry["MEASURED"][arm] = {
                "frames_with_at_least_one_candidate": sum(1 for c in counts if c),
                "frame_coverage": round(sum(1 for c in counts if c) / len(counts), 4),
                "candidates_per_frame": round(sum(counts) / len(counts), 4),
                "max_candidates_on_one_frame": max(counts),
                "frames_with_more_than_one_candidate": sum(1 for c in counts if c > 1),
                "detection_runs": len(r),
                "single_frame_runs": sum(1 for x in r if x == 1),
                "mean_run_frames": round(sum(r) / max(len(r), 1), 3),
                "median_detection_size_640px": (round(float(np.median(sizes)), 3)
                                                if sizes else None),
                "size_bucket_counts": {b: sum(1 for s in sizes if size_bucket(s) == b)
                                       for b in
                                       ("<4px", "4-6px", "6-8px", "8-10px", "10-15px")},
                "median_confidence": (round(float(np.median(scores)), 4)
                                      if scores else None),
                "ms_per_frame": round(t / max(len(imgs) - 8, 1) * 1000, 3),
                "peak_vram_allocated_mb": round(peak, 1)}
            m = entry["MEASURED"][arm]
            print(f"  {tag}/{arm:<10} coverage {m['frame_coverage']:.4f} "
                  f"({m['frames_with_at_least_one_candidate']}/{len(imgs)})  "
                  f"cand/frame {m['candidates_per_frame']:.4f}  "
                  f"median size {m['median_detection_size_640px']}  "
                  f"{m['ms_per_frame']:.1f} ms", flush=True)
        b = entry["MEASURED"].get("baseline")
        for arm in ("control", "candidate"):
            a = entry["MEASURED"].get(arm)
            if not (a and b):
                continue
            n = b["frames_with_at_least_one_candidate"]
            entry.setdefault("relative_to_baseline", {})[arm] = {
                "coverage_relative_change": (round(a["frame_coverage"]
                                                   / b["frame_coverage"] - 1, 4)
                                             if b["frame_coverage"] else None),
                "candidates_per_frame_relative_change":
                    (round(a["candidates_per_frame"] / b["candidates_per_frame"] - 1, 4)
                     if b["candidates_per_frame"] else None),
                "baseline_firing_frames": n,
                "resolvable": n >= 20,
                "note": ("comparable" if n >= 20 else
                         f"NOT RESOLVABLE - the baseline fires on only {n} frames here, "
                         f"so a 25% relative change is {0.25*n:.1f} frames and the "
                         f"comparison cannot support the criterion")}
        doc["clips"][tag] = entry

    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "unseen_video_validation.json"), "w",
              encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    print("\n" + json.dumps({t: e.get("relative_to_baseline")
                             for t, e in doc["clips"].items()}, indent=1))


if __name__ == "__main__":
    main()
