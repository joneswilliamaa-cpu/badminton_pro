"""
Filter OFF vs ON through the real unified pipeline, on identical frames.

Used for (a) the night/unseen evaluation, where there is NO ground truth and only counts
are reported, and (b) the per-frame cost of the filter itself.

NO ACCURACY IS CLAIMED HERE. Without labels, a detection removed by the filter cannot be
called a false positive. Everything in the output is a count, a rate or a timing.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import sys
import time

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from player_tracking.schemas import to_jsonable                        # noqa: E402
from src.config_validation import apply_validated_thresholds           # noqa: E402
from src.unified_pipeline import UnifiedPerceptionPipeline             # noqa: E402

OUT = os.path.join(HERE, "outputs", "shuttle_temporal_filter")


def load():
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
              encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    with open(os.path.join(HERE, cfg["base_config"]), encoding="utf-8") as f:
        base = yaml.safe_load(f)
    base["detector"]["min_confidence"] = cfg["detector_overrides"]["person_min_confidence"]
    apply_validated_thresholds(cfg)
    return cfg, base


def run(cfg, base, video, enabled, start, seconds):
    c = json.loads(json.dumps(cfg))
    c["shuttle_temporal_filter"]["enabled"] = bool(enabled)
    c["video"] = {"start_sec": start, "seconds": seconds}
    c["benchmark"] = {"enabled": True, "cuda_sync": True}
    c["output"]["annotated_video"] = False
    pipe = UnifiedPerceptionPipeline(c, base)
    recs = []
    meta = pipe.run(video, on_record=recs.append)
    return recs, meta, pipe


def continuity(recs):
    idx = [r["frame_index"] for r in recs if r["shuttle"] is not None]
    runs, single, total, cur = 0, 0, 0, 0
    for a, b in zip(idx, idx[1:]):
        cur = cur or 1
        if b - a == 1:
            cur += 1
        else:
            runs += 1; total += cur
            single += int(cur == 1); cur = 0
    if idx:
        cur = cur or 1
        runs += 1; total += cur; single += int(cur == 1)
    return {"frames_with_shuttle": len(idx), "detection_runs": runs,
            "single_frame_runs": single,
            "single_frame_share": round(single / max(runs, 1), 4),
            "mean_run_frames": round(total / max(runs, 1), 3)}


def summarise(recs, meta):
    st = collections.Counter()
    rs = collections.Counter()
    rejected = 0
    for r in recs:
        t = (r["system"] or {}).get("shuttle_temporal") or {}
        if t.get("status"):
            st[t["status"]] += 1
        if t.get("reason"):
            rs[t["reason"]] += 1
        if t.get("rejected_candidate") is not None:
            rejected += 1
    filt = meta["stage_timing"].get("shuttle_temporal_filter", {})
    return {
        "frames": len(recs),
        **continuity(recs),
        "temporal_status_counts": dict(st.most_common()),
        "temporal_reason_counts": dict(rs.most_common()),
        "frames_with_a_rejected_candidate": rejected,
        "racket_detections": sum(len(r["rackets"]) for r in recs),
        "player_rows": sum(len(r["players"]) for r in recs),
        "distinct_track_ids": len({p["local_track_id"] for r in recs
                                   for p in r["players"]}),
        "court_valid_frames": sum(1 for r in recs if r["court"]["valid"]),
        "filter_ms_per_frame": filt.get("ms_per_frame"),
        "filter_p95_ms": filt.get("p95_ms"),
        "total_ms_per_frame": round(sum(v["ms_per_frame"]
                                        for v in meta["stage_timing"].values()), 3),
        "fps_end_to_end": meta["fps_end_to_end"],
        "peak_vram_mb": meta["peak_vram_mb"],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--seconds", type=float, default=10.0)
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    cfg, base = load()

    print(f"A/B temporal filter on identical frames: {os.path.basename(a.video)}",
          flush=True)
    off_r, off_m, off_p = run(cfg, base, a.video, False, a.start, a.seconds)
    print(f"  OFF done ({len(off_r)} frames)", flush=True)
    import gc, torch
    del off_p; gc.collect(); torch.cuda.empty_cache(); torch.cuda.reset_peak_memory_stats()
    on_r, on_m, on_p = run(cfg, base, a.video, True, a.start, a.seconds)
    print(f"  ON  done ({len(on_r)} frames)", flush=True)

    A, B = summarise(off_r, off_m), summarise(on_r, on_m)
    removed = [r["frame_index"] for r in on_r
               if ((r["system"] or {}).get("shuttle_temporal") or {})
               .get("rejected_candidate") is not None]
    doc = {
        "tag": a.tag, "video": os.path.abspath(a.video),
        "ground_truth": "NONE - this clip is unlabelled. No precision, recall or "
                        "false-positive claim is made. Counts only.",
        "identical_inputs": {
            "frames": A["frames"] == B["frames"],
            "racket": A["racket_detections"] == B["racket_detections"],
            "players": A["player_rows"] == B["player_rows"],
            "tracks": A["distinct_track_ids"] == B["distinct_track_ids"],
            "court": A["court_valid_frames"] == B["court_valid_frames"]},
        "filter_off": A, "filter_on": B,
        "frames_where_the_filter_suppressed_a_candidate": removed,
        "delta": {k: (round(B[k] - A[k], 4)
                      if isinstance(A.get(k), (int, float)) and A.get(k) is not None
                      and B.get(k) is not None else None)
                  for k in ("frames_with_shuttle", "single_frame_share",
                            "detection_runs", "total_ms_per_frame", "fps_end_to_end")},
        "filter_config": on_m["shuttle_temporal_filter"],
    }
    with open(os.path.join(OUT, f"ab_filter_{a.tag}.json"), "w", encoding="utf-8") as f:
        json.dump(to_jsonable(doc), f, indent=1)

    print(f"\n{'metric':<34}{'OFF':>12}{'ON':>12}")
    for k in ("frames", "frames_with_shuttle", "detection_runs", "single_frame_runs",
              "single_frame_share", "racket_detections", "player_rows",
              "court_valid_frames"):
        print(f"{k:<34}{A[k]:>12}{B[k]:>12}")
    print(f"\nfilter cost   {B['filter_ms_per_frame']} ms/frame  "
          f"p95 {B['filter_p95_ms']} ms")
    print(f"total         {A['total_ms_per_frame']} -> {B['total_ms_per_frame']} ms/frame")
    print(f"fps           {A['fps_end_to_end']} -> {B['fps_end_to_end']}")
    print(f"vram          {A['peak_vram_mb']} -> {B['peak_vram_mb']} MB")
    print(f"status counts ON: {B['temporal_status_counts']}")
    print(f"suppressed on {len(removed)} frame(s): {removed[:10]}")
    print(f"-> {os.path.join(OUT, f'ab_filter_{a.tag}.json')}")


if __name__ == "__main__":
    main()
