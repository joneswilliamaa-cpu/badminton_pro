"""
Does batch size change the ANSWER, not just the speed?

WHY THIS EXISTS
    A latency comparison between batch sizes is only meaningful if every configuration
    computes the same thing. It turned out they do not: in FP16 the keypoints move
    slightly between batch sizes, because cuBLAS selects different GEMM kernels for
    different batch shapes and the heatmap argmax occasionally resolves a near-tie the
    other way. This script measures how large that effect is on REAL player crops, and
    separates three causes that are easy to confuse:

        batching        FP32, batch 1 vs N  - isolates the chunking logic itself
        precision       batch 1, FP16 vs FP32 - isolates the dtype
        determinism     the same config twice - isolates the harness

    Run after the main sweep so the two do not contend for the GPU.

    python scripts/pose_batch_invariance.py
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import yaml                                                                # noqa: E402

from src.benchmarks.benchmark_pose import CLIPS, percentiles, write_json  # noqa: E402
from src.components.pose_estimator import PoseEstimator                   # noqa: E402
from src.unified_pipeline import UnifiedPerceptionPipeline                # noqa: E402

OUT = os.path.join(HERE, "outputs", "pose_benchmark", "batch_invariance.json")


def real_boxes(clip_label, max_frames):
    """
    Real tracker boxes for real frames, produced by the CURRENT pipeline.

    The boxes are generated here rather than read from a stored run so they cannot
    drift from the code under test. Pose is disabled for this pass - it is only the
    boxes that are wanted - and only `detected` records are kept, because those are the
    only ones production would ever pose.
    """
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    with open(os.path.join(HERE, cfg["base_config"]), encoding="utf-8") as f:
        base = yaml.safe_load(f)
    base["detector"]["min_confidence"] = cfg["detector_overrides"]["person_min_confidence"]
    label, video, start, seconds, _ = [c for c in CLIPS if c[0] == clip_label][0]
    cfg["pose"] = {"enabled": False}
    cfg["video"] = {"start_sec": start, "seconds": seconds * 2}
    cfg["output"]["annotated_video"] = False

    out, frames = [], {}
    pipe = UnifiedPerceptionPipeline(cfg, base)

    def keep(fr, rec):
        if len(out) >= max_frames:
            return
        boxes = [p["bbox"] for p in rec["players"] if p["provenance"] == "detected"]
        if boxes:
            out.append((rec["frame_index"], fr.image.copy(), boxes))

    pipe.run(video, on_record=lambda r: None, on_frame=keep)
    del pipe
    import torch
    torch.cuda.empty_cache()
    return out[:max_frames]


def keypoints_for(est, samples):
    xy, conf = [], []
    for _, img, boxes in samples:
        for r in est.estimate_frame(img, boxes, ["detected"] * len(boxes)):
            if not r.ok:
                xy.append(np.full((17, 2), np.nan))
                conf.append(np.full(17, np.nan))
            else:
                xy.append(np.array([[x, y] for x, y, _ in r.keypoints]))
                conf.append(np.array([c for _, _, c in r.keypoints]))
    return np.concatenate(xy, 0), np.concatenate(conf, 0)


def compare(a, b, conf, label):
    """Per-keypoint displacement, plus the confidence of whatever moved."""
    d = np.linalg.norm(a - b, axis=1)
    d = d[np.isfinite(d)]
    moved = d > 2.0
    return {
        "comparison": label,
        "keypoints": int(d.size),
        "displacement_px": percentiles(d),
        "n_moved_over_2px": int(moved.sum()),
        "pct_moved_over_2px": round(100.0 * float(moved.mean()), 4) if d.size else None,
        "confidence_of_moved": (percentiles(conf[:len(d)][moved])
                                if moved.any() else None),
        "confidence_of_all": percentiles(conf[:len(d)]),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames", type=int, default=60)
    ap.add_argument("--clip", default="edwin_720p")
    a = ap.parse_args()

    samples = real_boxes(a.clip, a.frames)
    n_players = sum(len(b) for _, _, b in samples)
    print(f"{len(samples)} real frames, {n_players} detected player boxes")

    res = {"frames": len(samples), "player_boxes": n_players,
           "source": f"live pipeline run, clip={a.clip}, detected records only",
           "comparisons": []}

    fp16 = {bs: PoseEstimator({"batch_size": bs}, "cuda", True) for bs in (1, 2, 4, 8)}
    k16 = {}
    for bs, est in fp16.items():
        k16[bs], c16 = keypoints_for(est, samples)
        print(f"  fp16 batch {bs} done")
    ref16, conf = k16[1], c16

    # determinism of one configuration
    again, _ = keypoints_for(fp16[1], samples)
    res["comparisons"].append(compare(again, ref16, conf, "fp16 batch1 repeated"))

    for bs in (2, 4, 8):
        res["comparisons"].append(
            compare(k16[bs], ref16, conf, f"fp16 batch{bs} vs batch1"))
    del fp16

    import torch
    torch.cuda.empty_cache()
    fp32 = {bs: PoseEstimator({"batch_size": bs}, "cuda", False) for bs in (1, 4, 8)}
    k32 = {}
    for bs, est in fp32.items():
        k32[bs], c32 = keypoints_for(est, samples)
        print(f"  fp32 batch {bs} done")
    for bs in (4, 8):
        res["comparisons"].append(
            compare(k32[bs], k32[1], c32, f"fp32 batch{bs} vs batch1 (chunking only)"))
    res["comparisons"].append(
        compare(ref16, k32[1], conf, "fp16 vs fp32 at batch1 (precision only)"))

    write_json(OUT, res)
    print(f"\n{'comparison':<46}{'n':>7}{'p50':>8}{'p95':>8}{'max':>9}{'>2px':>8}")
    for c in res["comparisons"]:
        d = c["displacement_px"]
        print(f"{c['comparison']:<46}{c['keypoints']:>7}{d['p50']:>8.3f}"
              f"{d['p95']:>8.3f}{d['max']:>9.3f}{c['pct_moved_over_2px']:>7.2f}%")
    print(f"\n-> {OUT}")


if __name__ == "__main__":
    main()
