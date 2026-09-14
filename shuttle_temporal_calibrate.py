"""
STEP 14 calibration - measure the distributions, then select thresholds. VALIDATION ONLY.

    python shuttle_temporal_calibrate.py --stage measure     # distributions
    python shuttle_temporal_calibrate.py --stage sweep       # parameter sweep
    python shuttle_temporal_calibrate.py --stage evaluate --split test   # FROZEN, once

THE SPLIT DISCIPLINE
    `measure` and `sweep` read `candidates_valid.json` and nothing else. The test cache
    is opened exactly once, by `evaluate`, after the configuration is written and frozen.
    The script refuses to sweep on test.

NO THRESHOLD IS INVENTED
    `max_px_per_frame` is taken from the measured displacement distribution of
    consecutive TRUE-POSITIVE detections - i.e. how fast a real shuttle actually moves
    between frames in this corpus - not from a guess about shuttle speed.
"""
from __future__ import annotations

import argparse
import collections
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from pipeline import nms                                                # noqa: E402
from src.components.shuttle_temporal_filter import (ACCEPTED,           # noqa: E402
                                                    INSUFFICIENT_HISTORY,
                                                    REJECTED_TEMPORAL,
                                                    ShuttleTemporalFilter)

OUT = os.path.join(HERE, "outputs", "shuttle_temporal_filter")
PROD_THRESHOLD = 0.55
NMS_IOU = 0.45
ASSUMED_FPS = 30.0
IOU_MATCH = 0.5


def load(split):
    with open(os.path.join(OUT, f"candidates_{split}.json"), encoding="utf-8") as f:
        return json.load(f)


def iou(a, b):
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    w, h = max(0.0, x2 - x1), max(0.0, y2 - y1)
    inter = w * h
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def at_threshold(row, thr):
    """Production behaviour: filter to >= thr, then NMS. Returns [(box, score), ...]."""
    b = [bb for bb, s in zip(row["candidates_bbox"], row["candidates_score"]) if s >= thr]
    s = [x for x in row["candidates_score"] if x >= thr]
    if not b:
        return []
    k = nms(b, s, NMS_IOU)
    return [(b[i], s[i]) for i in k]


def sequences(doc):
    """Group frames into per-clip sequences ordered by frame number."""
    by_clip = collections.defaultdict(list)
    for r in doc["frames"]:
        by_clip[r["clip"]].append(r)
    out = []
    for clip, rows in sorted(by_clip.items()):
        rows.sort(key=lambda r: r["frame_number"])
        out.append((clip, rows))
    return out


def centre(b):
    return ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0)


def is_tp(box, gts):
    return any(iou(box, g) >= IOU_MATCH for g in gts)


# ------------------------------------------------------------------- measurement
def measure(split="valid"):
    doc = load(split)
    seqs = sequences(doc)
    per_frame_counts, tp_disp, fp_disp, gaps, tp_scores, fp_scores = [], [], [], [], [], []
    consecutive_pairs = 0

    for clip, rows in seqs:
        prev_tp = None      # (frame_number, cx, cy) of the last TRUE positive
        last_det_frame = None
        for r in rows:
            dets = at_threshold(r, PROD_THRESHOLD)
            per_frame_counts.append(len(dets))
            gts = r["gt"]
            for box, sc in dets:
                cx, cy = centre(box)
                t = is_tp(box, gts)
                (tp_scores if t else fp_scores).append(sc)
                if prev_tp is not None:
                    g = r["frame_number"] - prev_tp[0]
                    if 1 <= g <= 5:
                        d = math.hypot(cx - prev_tp[1], cy - prev_tp[2])
                        (tp_disp if t else fp_disp).append((d / g, g, d))
                if t:
                    prev_tp = (r["frame_number"], cx, cy)
            if dets:
                if last_det_frame is not None:
                    gp = r["frame_number"] - last_det_frame
                    if gp >= 1:
                        gaps.append(gp)
                    if gp == 1:
                        consecutive_pairs += 1
                last_det_frame = r["frame_number"]

    def pct(v, ps=(50, 75, 90, 95, 98, 99, 99.5, 100)):
        if not v:
            return {}
        a = np.array(v, float)
        return {f"p{p}": round(float(np.percentile(a, p)), 2) for p in ps}

    tp_ppf = [x[0] for x in tp_disp]
    fp_ppf = [x[0] for x in fp_disp]
    cc = collections.Counter(per_frame_counts)

    doc_out = {
        "split": split, "threshold": PROD_THRESHOLD,
        "assumed_fps_for_seconds": ASSUMED_FPS,
        "frames": len(doc["frames"]), "clips": len(seqs),
        "candidates_per_frame_after_nms": {
            "histogram": {str(k): int(v) for k, v in sorted(cc.items())},
            "mean": round(float(np.mean(per_frame_counts)), 4),
            "frames_with_more_than_one": int(sum(v for k, v in cc.items() if k > 1)),
            "share_multi_candidate": round(
                sum(v for k, v in cc.items() if k > 1) / max(len(per_frame_counts), 1), 4),
        },
        "displacement_px_per_frame_TRUE_POSITIVE": {
            "n": len(tp_ppf), **pct(tp_ppf),
            "note": "consecutive TRUE-POSITIVE detections within 5 frames; this is how "
                    "fast a REAL shuttle actually moves between frames in this corpus"},
        "displacement_px_per_frame_FALSE_POSITIVE": {"n": len(fp_ppf), **pct(fp_ppf)},
        "gap_frames_between_detections": {
            "n": len(gaps), **pct(gaps, (50, 75, 90, 95, 99, 100)),
            "histogram": {str(k): int(v) for k, v in
                          sorted(collections.Counter(gaps).items())[:12]}},
        "consecutive_detection_pairs": consecutive_pairs,
        "confidence_TRUE_POSITIVE": {"n": len(tp_scores), **pct(tp_scores, (5, 25, 50, 75, 95))},
        "confidence_FALSE_POSITIVE": {"n": len(fp_scores), **pct(fp_scores, (5, 25, 50, 75, 95))},
    }
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, f"distributions_{split}.json"), "w",
              encoding="utf-8") as f:
        json.dump(doc_out, f, indent=1)

    print(f"=== measured distributions on {split.upper()} (threshold {PROD_THRESHOLD})")
    print(f"  frames {doc_out['frames']}  clips {doc_out['clips']}")
    c = doc_out["candidates_per_frame_after_nms"]
    print(f"  candidates/frame histogram {c['histogram']}  "
          f"multi-candidate share {c['share_multi_candidate']:.4f}")
    print(f"  TP displacement px/frame  n={len(tp_ppf)}  "
          + "  ".join(f"{k} {v}" for k, v in pct(tp_ppf).items()))
    print(f"  FP displacement px/frame  n={len(fp_ppf)}  "
          + "  ".join(f"{k} {v}" for k, v in pct(fp_ppf).items()))
    print(f"  gap frames  " + "  ".join(
        f"{k} {v}" for k, v in pct(gaps, (50, 75, 90, 95, 99, 100)).items()))
    print(f"  TP conf median {doc_out['confidence_TRUE_POSITIVE'].get('p50')}  "
          f"FP conf median {doc_out['confidence_FALSE_POSITIVE'].get('p50')}")
    return doc_out


# ------------------------------------------------------------------ simulation
def simulate(doc, params, threshold=PROD_THRESHOLD):
    """Run the filter over every sequence and score the emitted detections."""
    # Respect the caller's `enabled`. Forcing it True here silently turned the BASELINE
    # into a filter run with default parameters (max_px_per_frame 0.0 -> reject almost
    # everything), which reported recall 0.198 against a known 0.677.
    f_cfg = dict(params)
    f_cfg.setdefault("enabled", True)
    tp = fp = fn = 0
    status_counts = collections.Counter()
    reason_counts = collections.Counter()
    removed_tp = removed_fp = 0
    emitted_frames = []
    per_clip_emitted = collections.defaultdict(list)

    for clip, rows in sequences(doc):
        filt = ShuttleTemporalFilter(f_cfg)
        for r in rows:
            dets = at_threshold(r, threshold)
            ts = r["frame_number"] / ASSUMED_FPS
            d = filt.evaluate(dets, r["frame_number"], ts, shot_id=0,
                              is_shot_boundary=False)
            status_counts[d.status] += 1
            reason_counts[d.reason] += 1
            gts = r["gt"]
            emitted = None
            if d.emit and d.candidate_index is not None:
                emitted = dets[d.candidate_index]
            matched = False
            if emitted is not None:
                matched = is_tp(emitted[0], gts)
                if matched:
                    tp += 1
                else:
                    fp += 1
                per_clip_emitted[clip].append(r["frame_number"])
            # what the filter suppressed
            if not d.emit and d.candidate_index is not None:
                box = dets[d.candidate_index][0]
                if is_tp(box, gts):
                    removed_tp += 1
                else:
                    removed_fp += 1
            # every ground-truth box the emitted detection did not match is a miss.
            # At most one detection is emitted per frame, so a frame carrying two
            # ground-truth shuttles contributes at least one FN by construction.
            fn += max(len(gts) - (1 if matched else 0), 0)
            emitted_frames.append(emitted is not None)

    # continuity: how many emitted detections are isolated
    single = runs = total = 0
    for clip, frames in per_clip_emitted.items():
        frames.sort()
        cur = 1
        for a, b in zip(frames, frames[1:]):
            if b - a == 1:
                cur += 1
            else:
                runs += 1; total += cur
                if cur == 1:
                    single += 1
                cur = 1
        runs += 1; total += cur
        if cur == 1:
            single += 1

    n = max(len(emitted_frames), 1)
    p = tp / (tp + fp) if (tp + fp) else None
    r_ = tp / (tp + fn) if (tp + fn) else None
    f1 = (2 * p * r_ / (p + r_)) if (p and r_) else 0.0
    return {
        "precision": None if p is None else round(p, 4),
        "recall": None if r_ is None else round(r_, 4),
        "f1": round(f1, 4), "tp": tp, "fp": fp, "fn": fn,
        "fp_per_frame": round(fp / n, 4),
        "fp_per_minute": round(fp / n * ASSUMED_FPS * 60, 1),
        "true_positives_removed_by_filter": removed_tp,
        "false_positives_removed_by_filter": removed_fp,
        "status_counts": {k: int(v) for k, v in status_counts.most_common()},
        "reason_counts": {k: int(v) for k, v in reason_counts.most_common()},
        "emitted_frames": sum(emitted_frames),
        "detection_runs": runs, "single_frame_runs": single,
        "single_frame_share": round(single / max(runs, 1), 4),
        "mean_run_frames": round(total / max(runs, 1), 3),
    }


def baseline(doc, threshold=PROD_THRESHOLD):
    """Detector @0.55 with argmax-confidence selection - the current production path."""
    return simulate(doc, {"enabled": False}, threshold)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", required=True,
                    choices=["measure", "sweep", "evaluate"])
    ap.add_argument("--split", default="valid")
    ap.add_argument("--config", default=None)
    a = ap.parse_args()

    if a.stage in ("measure", "sweep") and a.split != "valid":
        raise SystemExit("calibration runs on VALID only - the test split is frozen "
                         "until `evaluate`")

    if a.stage == "measure":
        measure("valid")
        return

    doc = load(a.split)
    base = baseline(doc)
    print(f"BASELINE detector @0.55, argmax selection, split={a.split}")
    print(f"  P {base['precision']}  R {base['recall']}  F1 {base['f1']}  "
          f"FP/frame {base['fp_per_frame']}  single-frame share "
          f"{base['single_frame_share']}")

    if a.stage == "sweep":
        d = json.load(open(os.path.join(OUT, "distributions_valid.json"),
                           encoding="utf-8"))
        tp = d["displacement_px_per_frame_TRUE_POSITIVE"]
        grid = []
        for ppf in (tp["p90"], tp["p95"], tp["p98"], tp["p99"], tp["p99.5"]):
            for gap in (2, 3, 5):
                for conf in (0.60, 0.70, 0.80, 1.01):
                    grid.append({"history_size": 8, "max_gap_frames": gap,
                                 "reset_gap_frames": 30,
                                 "max_px_per_frame": float(ppf),
                                 "reject_below_confidence": conf,
                                 "direction_cos_min": -1.0,
                                 "reset_on_shot_boundary": True})
        rows = []
        for g in grid:
            m = simulate(doc, g)
            rows.append({"params": g, **m})
        rows.sort(key=lambda r: -r["f1"])
        with open(os.path.join(OUT, "sweep_valid.json"), "w", encoding="utf-8") as f:
            json.dump({"baseline": base, "n_configs": len(rows), "results": rows},
                      f, indent=1)
        print(f"\n{'ppf':>8}{'gap':>5}{'conf':>6}{'P':>8}{'R':>8}{'F1':>8}"
              f"{'FP/f':>8}{'remTP':>7}{'remFP':>7}{'1frm':>7}")
        for r in rows[:14]:
            g = r["params"]
            print(f"{g['max_px_per_frame']:>8.1f}{g['max_gap_frames']:>5}"
                  f"{g['reject_below_confidence']:>6.2f}{r['precision']:>8.4f}"
                  f"{r['recall']:>8.4f}{r['f1']:>8.4f}{r['fp_per_frame']:>8.4f}"
                  f"{r['true_positives_removed_by_filter']:>7}"
                  f"{r['false_positives_removed_by_filter']:>7}"
                  f"{r['single_frame_share']:>7.3f}")
        return

    # ---- evaluate: FROZEN config, one pass
    cfg = json.load(open(a.config, encoding="utf-8"))
    params = cfg["shuttle_temporal_filter"]
    m = simulate(doc, params)
    out = {"split": a.split, "frozen_config": params,
           "baseline_detector_055": base, "with_temporal_filter": m,
           "delta": {k: (None if base[k] is None or m[k] is None
                         else round(m[k] - base[k], 4))
                     for k in ("precision", "recall", "f1", "fp_per_frame",
                               "single_frame_share")}}
    with open(os.path.join(OUT, f"frozen_evaluation_{a.split}.json"), "w",
              encoding="utf-8") as f:
        json.dump(out, f, indent=1)
    print(f"\nWITH FILTER  P {m['precision']}  R {m['recall']}  F1 {m['f1']}  "
          f"FP/frame {m['fp_per_frame']}  single-frame share {m['single_frame_share']}")
    print(f"DELTA        {out['delta']}")
    print(f"removed: {m['true_positives_removed_by_filter']} TP, "
          f"{m['false_positives_removed_by_filter']} FP")
    print(f"status: {m['status_counts']}")


if __name__ == "__main__":
    main()
