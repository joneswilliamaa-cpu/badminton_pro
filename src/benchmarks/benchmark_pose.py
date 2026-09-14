"""
STEP 3 - measurement logic for the production pose benchmark.

WHAT IS BEING MEASURED, AND WHY IT IS NOT A MICROBENCHMARK
    Every number here comes from the real pipeline running real video: real decode,
    the real court/person/racket/shuttle stages, the real tracker, real player counts
    and the real boxes those produce. A synthetic tensor benchmark would measure the
    transformer and nothing else, and the transformer is not what decides whether this
    ships - the crop preprocessing, the varying player count per frame, and the share
    of records that are ineligible for pose all move the answer more than the GPU does.

TIMING UNIT
    Everything is MILLISECONDS PER FRAME. The GPU detector stages run once per chunk of
    8 frames, so a raw wall clock would charge one frame for the entire batch and report
    zero for the other seven. `Stopwatch.add` divides each measurement by the frames it
    covered, and `end_to_end_frame` does the same for the whole chunk, so every row in
    the output is directly comparable. Pose is timed once per frame because it runs
    inside the sequential per-frame block.

BATCH SELECTION
    `select_batch` implements the stated production rule: primary criterion is lowest
    stable end-to-end latency, NOT highest GPU throughput. A configuration is only
    considered faster than another when the gap exceeds the measured run-to-run noise
    band, which is estimated by repeating one configuration rather than assumed. Where
    two configurations are indistinguishable, the smaller batch wins on memory.
"""
from __future__ import annotations

import json
import os
import sys
import time
from typing import Dict, List, Optional

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

BATCH_SIZES = (1, 2, 4, 8)

# Four production clips, chosen for what they contain rather than for convenience.
# `seconds` is set per clip to yield a comparable frame count despite differing source
# frame rates - EDWIN is 60 fps, the rest are 30 fps.
CLIPS = [
    ("edwin_720p",
     r"C:\Users\Welcome\Desktop\EDWIN JOY _ KERALA STATE SENIOR RANKING BADMINTON 2026.mp4",
     300.0, 3.0,
     "in-domain 720p60, court valid throughout, highest player counts (3-5/frame)"),
    ("kff_1080p",
     r"C:\Users\Welcome\Downloads\KFF Singapore Badminton Open 2026  Rankireddy_Shetty (IND) [4] vs Lee_Yang (TPE)  R16 - BWF TV (1080p, h264) - Trim.mp4",
     200.0, 5.0,
     "broadcast 1080p, camera cuts, mostly court-INVALID, 6-player frames"),
    ("video21_1080p",
     r"C:\Users\Welcome\Downloads\21_ Video.mp4",
     30.0, 5.0,
     "1080p amateur, camera cuts, almost entirely court-invalid"),
    ("night_portrait",
     r"C:\Users\Welcome\Downloads\Pixel 6 Night video test Badminton Gameplay.mp4",
     0.0, 5.0,
     "the difficult unseen night clip, PORTRAIT 720x1280, 75% predicted records"),
]


def percentiles(vals) -> Dict[str, Optional[float]]:
    v = np.asarray([x for x in vals if x is not None], dtype=float)
    if v.size == 0:
        return {"n": 0, "mean": None, "p50": None, "p95": None, "p99": None, "max": None}
    return {"n": int(v.size),
            "mean": round(float(v.mean()), 4),
            "p50": round(float(np.percentile(v, 50)), 4),
            "p95": round(float(np.percentile(v, 95)), 4),
            "p99": round(float(np.percentile(v, 99)), 4),
            "max": round(float(v.max()), 4)}


def coverage(detected: int, recovered: int, predicted: int, posed: int) -> dict:
    """
    Both coverage metrics the brief requires, plus the split that explains the gap.

    They answer different questions and neither is sufficient alone: coverage over ALL
    records says how much of the output carries a skeleton, coverage over DETECTED says
    whether the pose module is doing its job on the records it is allowed to touch.
    """
    total = detected + recovered + predicted
    return {
        "reportable_player_records": total,
        "detected_player_records": detected,
        "recovered_player_records": recovered,
        "predicted_player_records": predicted,
        "players_sent_to_pose": posed,
        "players_skipped_predicted": predicted,
        "players_skipped_recovered": recovered,
        "pose_coverage_over_all_records": (round(posed / total, 4) if total else None),
        "pose_coverage_over_detected_players": (round(posed / detected, 4)
                                                if detected else None),
    }


class FrameCollector:
    """
    Per-frame facts, gathered from the validated records as they stream past.

    Reads the record rather than the pipeline's internals, so what is measured is what
    a consumer would actually receive.
    """

    def __init__(self):
        self.rows: List[dict] = []

    def on_record(self, rec: dict):
        ps = rec["players"]
        prov = [p["provenance"] for p in ps]
        posed = sum(1 for p in ps if p.get("pose") is not None)
        # every keypoint of every emitted pose, checked here rather than trusted
        n_kp_bad = 0
        n_kp_total = 0
        confs: List[float] = []
        for p in ps:
            po = p.get("pose")
            if not po:
                continue
            kps = po.get("keypoints") or []
            n_kp_total += len(kps)
            if len(kps) != 17:
                n_kp_bad += 1
            for k in kps:
                for f in ("x", "y", "confidence"):
                    val = k.get(f)
                    if not isinstance(val, (int, float)) or not np.isfinite(val):
                        n_kp_bad += 1
                confs.append(float(k.get("confidence", float("nan"))))
        self.rows.append({
            "frame_index": rec["frame_index"],
            "n_players": len(ps),
            "n_detected": prov.count("detected"),
            "n_recovered": prov.count("recovered"),
            "n_predicted": prov.count("predicted"),
            "n_posed": posed,
            "court_valid": bool(rec["court"]["valid"]),
            "is_boundary": bool(rec.get("shot", {}).get("is_boundary", False)),
            "n_keypoints_emitted": n_kp_total,
            "n_keypoint_defects": n_kp_bad,
            "kp_confidences": confs,
            # THE invariant, checked on the serialised record: no predicted player may
            # carry a pose. Counted rather than asserted so a violation is reported as
            # a measurement instead of crashing the benchmark that would reveal it.
            "predicted_with_pose": sum(1 for p in ps if p["provenance"] == "predicted"
                                       and p.get("pose") is not None),
            "recovered_with_pose": sum(1 for p in ps if p["provenance"] == "recovered"
                                       and p.get("pose") is not None),
            "pose_key_present": any("pose" in p for p in ps),
        })


def by_player_count(rows: List[dict], pose_ms: List[Optional[float]]) -> dict:
    """
    Latency and coverage bucketed by how many players the frame actually contained.

    An average over a workload whose player count swings from 0 to 6 hides the shape of
    the cost, and the shape is the point: pose is per-player work.
    """
    buckets: Dict[str, dict] = {}
    for i, r in enumerate(rows):
        n = r["n_players"]
        key = "5+" if n >= 5 else str(n)
        b = buckets.setdefault(key, {"frames": 0, "ms": [], "posed": 0, "detected": 0})
        b["frames"] += 1
        b["posed"] += r["n_posed"]
        b["detected"] += r["n_detected"]
        if i < len(pose_ms) and pose_ms[i] is not None:
            b["ms"].append(pose_ms[i])
    out = {}
    for k in sorted(buckets, key=lambda s: (s == "5+", s)):
        b = buckets[k]
        out[k] = {"frames": b["frames"], "players_posed": b["posed"],
                  "detected_records": b["detected"],
                  "pose_ms_per_frame": percentiles(b["ms"])}
    return out


def by_court_validity(rows: List[dict], pose_ms: List[Optional[float]]) -> dict:
    """
    Pose must not depend on court geometry. This is where that is checked.

    Players are still reported when the court fails - across these clips the majority
    of frames - so if pose quietly required a valid court the coverage would collapse
    on exactly those frames and nothing else would show it.
    """
    out = {}
    for label, want in (("court_valid", True), ("court_invalid", False)):
        idx = [i for i, r in enumerate(rows) if r["court_valid"] is want]
        det = sum(rows[i]["n_detected"] for i in idx)
        pos = sum(rows[i]["n_posed"] for i in idx)
        ms = [pose_ms[i] for i in idx if i < len(pose_ms) and pose_ms[i] is not None]
        out[label] = {
            "frames": len(idx),
            "detected_records": det,
            "players_posed": pos,
            "coverage_over_detected": (round(pos / det, 4) if det else None),
            "pose_ms_per_frame": percentiles(ms),
        }
    return out


def correctness(rows: List[dict]) -> dict:
    confs = [c for r in rows for c in r["kp_confidences"]]
    posed = sum(r["n_posed"] for r in rows)
    return {
        "poses_emitted": posed,
        "keypoints_emitted": sum(r["n_keypoints_emitted"] for r in rows),
        "expected_keypoints": posed * 17,
        "keypoint_defects": sum(r["n_keypoint_defects"] for r in rows),
        "predicted_records_carrying_pose": sum(r["predicted_with_pose"] for r in rows),
        "recovered_records_carrying_pose": sum(r["recovered_with_pose"] for r in rows),
        "keypoint_confidence": percentiles(confs),
    }


# ------------------------------------------------------------------ batch selection
def select_batch(runs: Dict[int, dict], noise_band_pct: float) -> dict:
    """
    Pick a production batch size from measured end-to-end latency.

    THE RULE, in order:
      1. A configuration is INELIGIBLE if it produced any incorrect output - a
         keypoint defect, or a pose on a predicted record. Speed cannot buy that back.
      2. PRIMARY: rank by MEAN END-TO-END ms per frame. Not by pose throughput: a batch
         that processes more crops per second while making the frame slower has made
         the product worse.
      3. Two configurations whose end-to-end means differ by less than the measured
         run-to-run noise band are treated as EQUAL. The band is measured by repeating
         a configuration, not assumed, because declaring a 0.5% win real when the
         harness itself varies by 3% would be picking noise.
      4. SECONDARY, applied only among equals, in the order the brief states them:
         p95 end-to-end latency, then peak VRAM, then the pose stage's own cost, then
         the smaller batch.

    An earlier version of this function broke ties by "prefer the smaller batch, it uses
    less memory". The measurement refuted the premise - peak VRAM did not track batch
    size at all - so the assumption was removed and the tie is now broken on the
    measured secondary criteria instead of on a plausible-sounding story.
    """
    eligible, rejected = {}, {}
    for b, r in runs.items():
        c = r["correctness"]
        bad = (c["keypoint_defects"] > 0
               or c["predicted_records_carrying_pose"] > 0
               or c["keypoints_emitted"] != c["expected_keypoints"])
        (rejected if bad else eligible)[b] = r
    if not eligible:
        return {"selected": None, "reason": "no configuration produced correct output",
                "rejected_for_incorrect_output": sorted(rejected)}

    def e2e(b):
        return eligible[b]["end_to_end_ms_per_frame"]["mean"]

    best = min(eligible, key=e2e)
    band = e2e(best) * noise_band_pct / 100.0
    equals = sorted(b for b in eligible if e2e(b) - e2e(best) <= band)

    # secondary criteria, in the brief's order; each is a measured quantity
    def rank(b):
        r = eligible[b]
        return (r["end_to_end_ms_per_frame"]["p95"],
                r.get("peak_allocated_mb", 0.0),
                r.get("pose_ms_per_frame_mean", 0.0),
                b)

    chosen = min(equals, key=rank)
    return {
        "selected": chosen,
        "fastest_on_mean": best,
        "statistically_equivalent": equals,
        "noise_band_pct": noise_band_pct,
        "noise_band_ms": round(band, 3),
        "decided_on": ("primary latency" if len(equals) == 1
                       else "secondary criteria (p95, VRAM, pose cost)"),
        "secondary_ranking": {b: {"p95_ms": eligible[b]["end_to_end_ms_per_frame"]["p95"],
                                  "peak_allocated_mb": eligible[b].get(
                                      "peak_allocated_mb"),
                                  "pose_ms_per_frame": eligible[b].get(
                                      "pose_ms_per_frame_mean")}
                              for b in equals},
        "rejected_for_incorrect_output": sorted(rejected),
        "reason": (
            f"batches {equals} are indistinguishable on mean end-to-end latency "
            f"(fastest batch {best} at {e2e(best):.2f} ms/frame; measured run-to-run "
            f"noise band {noise_band_pct:.2f}% = {band:.2f} ms). Among those, batch "
            f"{chosen} wins on the secondary criteria in the order p95 latency, peak "
            f"VRAM, pose-stage cost."),
    }


def noise_band_from_repeats(repeats: List[float]) -> float:
    """
    Run-to-run spread of the same configuration, as a percentage of the mean.

    This is the resolution of the measurement. Any latency difference smaller than it
    is not evidence of anything.
    """
    v = np.asarray(repeats, dtype=float)
    if v.size < 2:
        return 0.0
    return round(float(100.0 * (v.max() - v.min()) / v.mean()), 3)


def write_json(path: str, obj) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1, default=str)
    return os.path.abspath(path)
