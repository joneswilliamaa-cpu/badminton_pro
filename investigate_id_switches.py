"""
STEP 1-2 — capture every ID-switch event on Video 2 with full frame-level context.

Investigation only. This script changes NO production logic; it runs both pipelines on
identical frames and records what happened around every heuristic flag so the events can
be classified from evidence rather than assumed.

Why a separate frame log rather than richer tracker events
    The tracker's event log is deliberately small - it ships in production. Everything
    needed to diagnose a switch (per-track Kalman box, provenance, court position,
    recovery candidates and their scores) is recoverable from the per-frame track state,
    which this script snapshots through the existing on_frame callback. No production
    code path is altered to support debugging.
"""
from __future__ import annotations

import argparse
import json
import os

import numpy as np

from player_tracking.association import iou_matrix
from player_tracking.config import load_config
from player_tracking.perception_pipeline import PerceptionPipeline
from player_tracking.player_filter import is_player
from player_tracking.schemas import to_jsonable

HERE = os.path.dirname(os.path.abspath(__file__))


def run_pipeline(cfg, video, start, seconds, enable_recovery, chunk=8, floor=None):
    run_cfg = cfg
    if enable_recovery and floor is not None:
        run_cfg = json.loads(json.dumps(cfg))
        run_cfg["detector"]["min_confidence"] = floor
        run_cfg["detection_recovery"]["min_candidate_confidence"] = floor

    pipe = PerceptionPipeline(run_cfg, chunk=chunk, enable_recovery=enable_recovery)
    frame_log = {}

    def on_frame(frame, idx, rec, court_frame, tracks):
        frame_log[int(idx)] = {
            "court_valid": bool(court_frame.valid),
            "court_residual_m": court_frame.fit_residual_m,
            "shot_id": int(pipe.tracker.shot_id),
            "tracks": [{
                "track_id": int(t.track_id),
                "state": t.state.value,
                "bbox": [round(float(v), 1) for v in t.bbox],
                "kalman_prediction": [round(float(v), 1) for v in t.bbox],
                "detection_source": t.detection_source,
                "detector_confidence": t.detector_confidence,
                "recovery_confidence": t.recovery_confidence,
                "frames_since_real_detection": int(t.frames_since_real_detection),
                "frames_since_seen": int(t.time_since_update),
                "court_xy": (None if t.court_xy is None
                             else [round(float(v), 3) for v in t.court_xy]),
                "player_score": round(float(t.player_score), 3),
                "is_player": bool(is_player(t)),
                "hits": int(t.hits),
                "age": int(t.age),
            } for t in tracks],
        }

    meta, records, events, raw = pipe.run(video, start=start, seconds=seconds,
                                          on_frame=on_frame)
    return {
        "meta": meta, "records": records, "events": events,
        "frame_log": frame_log,
        "recovery_accepted": pipe.tracker.recovery_events,
        "recovery_rejected": pipe.tracker.recovery_rejections,
        "shot_boundaries": pipe.shots.cuts,
        "dissolves": pipe.shots.dissolves,
        "cut_distances": pipe.shots.distances,
    }


def build_events(res, pipeline_name, fps):
    """Expand each possible_id_switch into the full record the brief requires."""
    flog = res["frame_log"]
    acc_by_frame = {}
    for r in res["recovery_accepted"]:
        acc_by_frame.setdefault(r["frame_index"], []).append(r)
    cuts = set(res["shot_boundaries"])
    dissolves = set(res["dissolves"])
    dists = res["cut_distances"]

    out = []
    for i, e in enumerate(res["events"]):
        if e["event"] != "possible_id_switch":
            continue
        fi = int(e["frame_index"])
        snap = flog.get(fi, {})
        prev = flog.get(fi - 1, {})
        new_id = e["track_id"]
        old_id = e.get("replaced_track_id")

        def find(sn, tid):
            for t in sn.get("tracks", []):
                if t["track_id"] == tid:
                    return t
            return None

        after = find(snap, new_id)
        before = None
        # the replaced track's last known state, searched backwards
        for back in range(1, 60):
            b = find(flog.get(fi - back, {}), old_id)
            if b is not None:
                before = b
                before["_frames_back"] = back
                break

        cand = acc_by_frame.get(fi, [])
        cand_for_new = [c for c in cand if c["track_id"] == new_id]

        # local cut evidence: was ANY frame within +-4 elevated?
        lo = max(0, fi - 4 - min(flog) if flog else 0)
        near_dists = []
        base = min(flog) if flog else 0
        for d in range(-4, 5):
            j = fi - base + d
            if 0 <= j < len(dists):
                near_dists.append(round(float(dists[j]), 3))

        motion = None
        cand_iou = None
        court_d = None
        if before and after:
            b_c = ((before["bbox"][0] + before["bbox"][2]) / 2,
                   (before["bbox"][1] + before["bbox"][3]) / 2)
            a_c = ((after["bbox"][0] + after["bbox"][2]) / 2,
                   (after["bbox"][1] + after["bbox"][3]) / 2)
            motion = round(float(np.hypot(b_c[0] - a_c[0], b_c[1] - a_c[1])), 2)
            cand_iou = round(float(iou_matrix([before["bbox"]], [after["bbox"]])[0, 0]), 4)
            if before.get("court_xy") and after.get("court_xy"):
                court_d = round(float(np.hypot(
                    before["court_xy"][0] - after["court_xy"][0],
                    before["court_xy"][1] - after["court_xy"][1])), 3)

        out.append({
            "event_id": f"{pipeline_name}_{i:03d}",
            "frame_index": fi,
            "timestamp": round(fi / fps, 3),
            "pipeline": pipeline_name,
            "track_id_before": old_id,
            "track_id_after": new_id,
            "player_bbox_before": None if before is None else before["bbox"],
            "player_bbox_after": None if after is None else after["bbox"],
            "frames_since_before_track_seen": (None if before is None
                                               else before.get("_frames_back")),
            "detection_source_before": (None if before is None
                                        else before["detection_source"]),
            "detection_source_after": (None if after is None
                                       else after["detection_source"]),
            "detector_confidence": (None if after is None
                                    else after["detector_confidence"]),
            "recovery_confidence": (None if after is None
                                    else after["recovery_confidence"]),
            "frames_since_real_detection": (None if after is None
                                            else after["frames_since_real_detection"]),
            "kalman_prediction": None if before is None else before["kalman_prediction"],
            "candidate_bbox": (cand_for_new[0]["bbox_xyxy"] if cand_for_new else None),
            "candidate_iou": cand_iou,
            "heuristic_iou": e.get("iou"),
            "motion_distance": motion,
            "court_distance_if_available": court_d,
            "court_valid": snap.get("court_valid"),
            "shot_id": snap.get("shot_id"),
            "camera_cut": fi in cuts,
            "graphic_wipe": fi in dissolves,
            "cut_distance_window": near_dists,
            "gap_frames": e.get("gap_frames"),
            "before_is_player": None if before is None else before["is_player"],
            "after_is_player": None if after is None else after["is_player"],
            "before_hits": None if before is None else before["hits"],
            "after_hits": None if after is None else after["hits"],
            "recovery_candidates_this_frame": len(cand),
        })
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--start", type=float, default=300.0)
    ap.add_argument("--seconds", type=float, default=60.0)
    ap.add_argument("--floor", type=float, default=0.03)
    ap.add_argument("--chunk", type=int, default=8)
    ap.add_argument("--out-dir",
                    default=os.path.join(HERE, "outputs", "id_switch_fix"))
    a = ap.parse_args()

    cfg = load_config()
    os.makedirs(os.path.join(a.out_dir, "events"), exist_ok=True)

    runs = {}
    for name, enable, floor in (("baseline", False, None),
                                ("recovery", True, a.floor)):
        print(f"=== {name} ===", flush=True)
        runs[name] = run_pipeline(cfg, a.video, a.start, a.seconds, enable,
                                  a.chunk, floor)

    fps = runs["baseline"]["meta"]["fps"]
    all_events = []
    for name in ("baseline", "recovery"):
        all_events += build_events(runs[name], name, fps)

    doc = {
        "video": os.path.abspath(a.video),
        "start_sec": a.start, "seconds": a.seconds,
        "identical_frames": (runs["baseline"]["meta"]["frames_processed"]
                             == runs["recovery"]["meta"]["frames_processed"]),
        "identical_shot_boundaries": (runs["baseline"]["shot_boundaries"]
                                      == runs["recovery"]["shot_boundaries"]),
        "shot_boundaries": runs["recovery"]["shot_boundaries"],
        "dissolves": runs["recovery"]["dissolves"],
        "counts": {n: sum(1 for e in all_events if e["pipeline"] == n)
                   for n in ("baseline", "recovery")},
        "events": all_events,
    }
    with open(os.path.join(a.out_dir, "events", "video2_all_events.json"),
              "w", encoding="utf-8") as f:
        json.dump(to_jsonable(doc), f, indent=1)

    # frame logs are large; keep only windows around events for the visualiser
    windows = {}
    for e in all_events:
        for d in range(-12, 13):
            fi = e["frame_index"] + d
            for name in ("baseline", "recovery"):
                snap = runs[name]["frame_log"].get(fi)
                if snap is not None:
                    windows.setdefault(name, {})[str(fi)] = snap
    with open(os.path.join(a.out_dir, "events", "event_windows.json"),
              "w", encoding="utf-8") as f:
        json.dump(to_jsonable(windows), f, indent=1)

    print(f"\nidentical frames: {doc['identical_frames']}   "
          f"identical shot boundaries: {doc['identical_shot_boundaries']}")
    print(f"shot boundaries: {doc['shot_boundaries']}  dissolves: {doc['dissolves']}")
    print(f"events: baseline {doc['counts']['baseline']}  "
          f"recovery {doc['counts']['recovery']}")
    print()
    for e in all_events:
        print(f"  {e['event_id']}  f{e['frame_index']}  "
              f"{e['track_id_before']}->{e['track_id_after']}  "
              f"src_after={e['detection_source_after']}  "
              f"iou={e['heuristic_iou']}  gap={e['gap_frames']}  "
              f"court_valid={e['court_valid']}  cut={e['camera_cut']}")


if __name__ == "__main__":
    main()
