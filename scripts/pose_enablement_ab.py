"""
STEP 11/12 - the controlled production-enablement experiment.

    python scripts/pose_enablement_ab.py                     # all clips
    python scripts/pose_enablement_ab.py --clips edwin_720p

THREE CONFIGURATIONS ON IDENTICAL FRAMES
    A   pose disabled                            (today's production)
    B   pose enabled + quality gate enabled      (the candidate)
    C   pose enabled, quality gate disabled      (isolates the gate's own cost)

WHAT IS BEING TESTED IS NOT "DOES POSE WORK"
    It is whether enabling pose changes ANYTHING ELSE. Court geometry, track ids, racket
    boxes, shuttle boxes, frame indices and timestamps are compared FIELD BY FIELD between
    A and B; the only permitted differences are the additive `pose` key inside each player
    and the additive `pose_status` diagnostic. Anything else is a regression, and the
    comparison reports the first offending frame rather than a pass/fail count.

    A record-level diff is deliberately chosen over spot checks: an ID switch introduced
    by a timing change would pass every spot check and fail this.

FAILURE ISOLATION IS EXERCISED, NOT ASSUMED
    `--inject-failure` replaces the pose forward pass with one that raises, and the run
    must still produce every frame, every player, every racket and every shuttle, with
    pose MISSING / POSE_INFERENCE_FAILED on the affected players.
"""
from __future__ import annotations

import argparse
import collections
import copy
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import torch                                                       # noqa: E402
import yaml                                                        # noqa: E402

from src.benchmarks.benchmark_pose import CLIPS                    # noqa: E402
from src.schemas import perception_schema as S                     # noqa: E402
from src.unified_pipeline import UnifiedPerceptionPipeline         # noqa: E402

OUT = os.path.join(HERE, "outputs", "pose_quality")

# The only two keys enabling pose is permitted to introduce anywhere in a record.
ALLOWED_NEW = {("players", "pose"), ("diagnostics", "pose_status")}


def load_cfg():
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    with open(os.path.join(HERE, cfg["base_config"]), encoding="utf-8") as f:
        base = yaml.safe_load(f)
    base["detector"]["min_confidence"] = cfg["detector_overrides"]["person_min_confidence"]
    cfg["output"]["annotated_video"] = False
    cfg["benchmark"] = {"enabled": True, "cuda_sync": True, "warmup_frames": 0}
    return cfg, base


def configure(cfg, pose_on, gate_on):
    c = copy.deepcopy(cfg)
    c["pose"]["enabled"] = bool(pose_on)
    c["pose"]["quality_gate"]["enabled"] = bool(gate_on)
    return c


def run(label, video, start, seconds, cfg, base, inject_failure=False):
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()
    c = copy.deepcopy(cfg)
    c["video"] = {"start_sec": float(start), "seconds": float(seconds)}
    pipe = UnifiedPerceptionPipeline(c, base)
    if inject_failure and pipe.pose is not None:
        def boom(*_a, **_k):
            raise RuntimeError("injected pose failure")
        pipe.pose._forward = boom
    recs = []
    t0 = time.perf_counter()
    meta = pipe.run(video, on_record=recs.append)
    meta["wall_seconds_measured_here"] = round(time.perf_counter() - t0, 3)
    meta["label"] = label
    del pipe
    torch.cuda.empty_cache()
    return recs, meta


# ------------------------------------------------------------------------ comparison
def strip_pose(rec):
    """A copy of the record with every additive pose field removed."""
    r = json.loads(json.dumps(rec, default=str))
    for p in r.get("players", []):
        p.pop("pose", None)
    r.get("diagnostics", {}).pop("pose_status", None)
    return r


def compare(a_recs, b_recs) -> dict:
    """Field-by-field, first difference wins. Nothing is summarised away."""
    diffs = []
    if len(a_recs) != len(b_recs):
        diffs.append({"where": "record_count", "a": len(a_recs), "b": len(b_recs)})
    for i, (ra, rb) in enumerate(zip(a_recs, b_recs)):
        sa, sb = strip_pose(ra), strip_pose(rb)
        if sa != sb:
            # narrow it down so the report names a field, not a frame
            for k in sorted(set(sa) | set(sb)):
                if sa.get(k) != sb.get(k):
                    diffs.append({"where": f"record[{i}].{k}",
                                  "frame_index": ra.get("frame_index"),
                                  "a": sa.get(k), "b": sb.get(k)})
            if len(diffs) > 20:
                break
    # the additive keys must actually be additive
    extra = []
    for i, (ra, rb) in enumerate(zip(a_recs, b_recs)):
        for pa, pb in zip(ra.get("players", []), rb.get("players", [])):
            new = set(pb) - set(pa)
            if new - {"pose"}:
                extra.append({"frame": ra.get("frame_index"),
                              "unexpected_player_keys": sorted(new - {"pose"})})
        new_d = set(rb.get("diagnostics", {})) - set(ra.get("diagnostics", {}))
        if new_d - {"pose_status"}:
            extra.append({"frame": ra.get("frame_index"),
                          "unexpected_diagnostics_keys": sorted(new_d - {"pose_status"})})
    return {"identical_ignoring_pose": not diffs and not extra,
            "differences": diffs[:20], "unexpected_new_keys": extra[:20],
            "allowed_new_keys": sorted(f"{a}.{b}" for a, b in ALLOWED_NEW)}


def invariants(recs) -> dict:
    """The safety properties, checked on the records themselves."""
    seen_ids, stale, pred_posed, statuses = set(), [], 0, collections.Counter()
    reasons = collections.Counter()
    prev_by_track = {}
    for r in recs:
        for p in r["players"]:
            pose = p.get("pose")
            if pose is None:
                continue
            if isinstance(pose, dict) and "status" in pose:
                statuses[pose["status"]] += 1
                for x in (pose.get("quality") or {}).get("reasons", []):
                    reasons[x] += 1
                kps = pose.get("keypoints")
            else:
                kps = pose.get("keypoints")
                statuses["LEGACY_OBJECT"] += 1
            if kps is None:
                continue
            if p["provenance"] == "predicted":
                pred_posed += 1
            # STALENESS: the exact same 17 coordinates appearing again for the same track
            # on a later frame is what a carried-forward pose would look like.
            sig = tuple((round(k["x"], 3), round(k["y"], 3)) for k in kps)
            tid = p["local_track_id"]
            if prev_by_track.get(tid) == sig:
                stale.append({"frame": r["frame_index"], "track": tid})
            prev_by_track[tid] = sig
            seen_ids.add(tid)
    return {"status_counts": dict(statuses),
            "reason_counts": dict(sorted(reasons.items())),
            "poses_on_predicted_players": pred_posed,
            "repeated_identical_pose_for_same_track": len(stale),
            "repeated_examples": stale[:5],
            "tracks_with_a_pose": len(seen_ids)}


def json_clean(recs) -> dict:
    txt = json.dumps(recs, default=str)
    bad = [t for t in ("NaN", "Infinity", "-Infinity") if t in txt]
    n = 0
    for r in recs:
        S.assert_no_nan(r)
        n += 1
    return {"records_checked": n, "forbidden_tokens_found": bad,
            "clean": not bad}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clips", nargs="*", default=None)
    ap.add_argument("--seconds", type=float, default=None)
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    cfg, base = load_cfg()

    clips = [c for c in CLIPS if a.clips is None or c[0] in a.clips]
    results = []
    for name, path, start, secs, desc in clips:
        if not os.path.exists(path):
            print(f"SKIP {name}: file not found", flush=True)
            continue
        secs = a.seconds or secs
        print(f"\n=== {name}  ({desc})", flush=True)

        print("  A: pose disabled ...", flush=True)
        a_recs, a_meta = run("A_pose_off", path, start, secs,
                             configure(cfg, False, False), base)
        print("  B: pose + quality gate ...", flush=True)
        b_recs, b_meta = run("B_pose_on_gate_on", path, start, secs,
                             configure(cfg, True, True), base)
        print("  C: pose, gate off ...", flush=True)
        c_recs, c_meta = run("C_pose_on_gate_off", path, start, secs,
                             configure(cfg, True, False), base)
        print("  D: pose with an injected failure ...", flush=True)
        d_recs, d_meta = run("D_pose_failure_injected", path, start, secs,
                             configure(cfg, True, True), base, inject_failure=True)

        cmp_ab = compare(a_recs, b_recs)
        cmp_ad = compare(a_recs, d_recs)
        row = {
            "clip": name, "description": desc,
            "frames": {"A": len(a_recs), "B": len(b_recs), "C": len(c_recs),
                       "D": len(d_recs)},
            "frame_indices_identical": (
                [r["frame_index"] for r in a_recs] == [r["frame_index"] for r in b_recs]
                == [r["frame_index"] for r in d_recs]),
            "timestamps_identical": (
                [r["timestamp_seconds"] for r in a_recs]
                == [r["timestamp_seconds"] for r in b_recs]),
            "A_vs_B_everything_except_pose": cmp_ab,
            "A_vs_D_everything_except_pose_under_injected_failure": cmp_ad,
            "invariants_B": invariants(b_recs),
            "invariants_D": invariants(d_recs),
            "json_clean_B": json_clean(b_recs),
            "quality_gate_stats_B": b_meta.get("pose_quality_gate"),
            "pose_stats_B": b_meta.get("pose"),
            "pose_stats_D": d_meta.get("pose"),
            "component_failures_D": d_meta.get("component_failures"),
            "timing_ms_per_frame": {
                m["label"]: {
                    "end_to_end": m["stage_timing"]["end_to_end_frame"]["ms_per_frame"],
                    "pose": (m["stage_timing"].get("pose") or {}).get("ms_per_frame"),
                    "pose_quality_gate": (m["stage_timing"].get("pose_quality_gate")
                                          or {}).get("ms_per_frame"),
                    "fps": m["fps_end_to_end"], "peak_vram_mb": m["peak_vram_mb"]}
                for m in (a_meta, b_meta, c_meta, d_meta)},
        }
        results.append(row)
        ok = cmp_ab["identical_ignoring_pose"]
        print(f"  A vs B identical apart from pose: {ok}", flush=True)
        print(f"  gate: {json.dumps(row['invariants_B']['status_counts'])}", flush=True)
        print(f"  injected failure: frames {len(d_recs)} (A had {len(a_recs)}), "
              f"statuses {json.dumps(row['invariants_D']['status_counts'])}", flush=True)

    doc = {"configurations": {
               "A": "pose.enabled=false (current production)",
               "B": "pose.enabled=true, quality_gate.enabled=true (candidate)",
               "C": "pose.enabled=true, quality_gate.enabled=false",
               "D": "as B, with the pose forward pass replaced by one that raises"},
           "allowed_additive_keys": sorted(f"{x}.{y}" for x, y in ALLOWED_NEW),
           "clips": results,
           "overall": {
               "all_clips_identical_apart_from_pose": all(
                   r["A_vs_B_everything_except_pose"]["identical_ignoring_pose"]
                   for r in results),
               "no_pose_on_predicted_players": all(
                   r["invariants_B"]["poses_on_predicted_players"] == 0
                   for r in results),
               "no_stale_pose": all(
                   r["invariants_B"]["repeated_identical_pose_for_same_track"] == 0
                   for r in results),
               "failure_never_lost_a_frame": all(
                   r["frames"]["A"] == r["frames"]["D"] for r in results),
               "json_clean": all(r["json_clean_B"]["clean"] for r in results)}}
    p = os.path.join(OUT, "enablement_ab.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1, default=str)
    print(f"\n{json.dumps(doc['overall'], indent=1)}\n-> {p}")


if __name__ == "__main__":
    main()
