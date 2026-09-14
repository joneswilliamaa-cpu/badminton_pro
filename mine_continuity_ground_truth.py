"""
STEP 1-3 - mine candidate identity-continuity episodes across several video segments,
stratify them, and draw a balanced sample for manual review.

    python mine_continuity_ground_truth.py            # all segments in SEGMENTS
    python mine_continuity_ground_truth.py --only video3_s200

Runs the PRODUCTION configuration (recovery on, staleness gate bound to
tracker.max_lost_frames). Nothing here modifies the detector, the tracker or the
classifier: the pipeline is run exactly as it ships and only its outputs are read.

Two files are written per segment and they are kept strictly apart:

    candidates/segments/<tag>_episodes.json      ground truth candidates - NO scores
    candidates/analysis/<tag>_analysis.json      classifier output - joined on LATER

The packet generator and the labelling tool read the first and never the second.
"""
from __future__ import annotations

import argparse
import json
import os

import numpy as np

from player_tracking.config import load_config
from player_tracking.continuity_groundtruth import (
    Episode, STRATUM_AXES, mine_candidates, sample_balanced, stratum_histogram)
from player_tracking.perception_pipeline import PerceptionPipeline
from player_tracking.schemas import to_jsonable

HERE = os.path.dirname(os.path.abspath(__file__))
DESK = r"C:\Users\Welcome\Desktop"
DL = r"C:\Users\Welcome\Downloads"

# The two clips every previous report used, plus three genuinely unseen ones. Segments
# are spread across each source rather than taken as one long block, so a single unusual
# rally cannot dominate the dataset.
SEGMENTS = [
    # tag,              video_id,   path,                                start, secs
    ("video1_s180", "video1", os.path.join(DL, "KFF Singapore Badminton Open 2026  Rankireddy_Shetty (IND) [4] vs Lee_Yang (TPE)  R16 - BWF TV (1080p, h264) - Trim.mp4"), 180.0, 120.0),
    ("video1_s420", "video1", os.path.join(DL, "KFF Singapore Badminton Open 2026  Rankireddy_Shetty (IND) [4] vs Lee_Yang (TPE)  R16 - BWF TV (1080p, h264) - Trim.mp4"), 420.0, 120.0),
    ("video2_s300", "video2", os.path.join(DESK, "EDWIN JOY _ KERALA STATE SENIOR RANKING BADMINTON 2026.mp4"), 300.0, 120.0),
    ("video2_s540", "video2", os.path.join(DESK, "EDWIN JOY _ KERALA STATE SENIOR RANKING BADMINTON 2026.mp4"), 540.0, 120.0),
    ("video3_s200", "video3", os.path.join(DL, "YONEX US Open 2026  Su Li Yang (TPE) [8] vs Kidambi Srikanth (IND) [5]  F - BWF TV (1080p, h264) - Trim.mp4"), 200.0, 120.0),
    ("video3_s700", "video3", os.path.join(DL, "YONEX US Open 2026  Su Li Yang (TPE) [8] vs Kidambi Srikanth (IND) [5]  F - BWF TV (1080p, h264) - Trim.mp4"), 700.0, 120.0),
    ("video4_s40", "video4", os.path.join(DL, "s Ashith & Amrutha - ALL INDIA SENIOR RANKING TOURNAMENT - Trim.mp4"), 40.0, 120.0),
    ("video4_s165", "video4", os.path.join(DL, "s Ashith & Amrutha - ALL INDIA SENIOR RANKING TOURNAMENT - Trim.mp4"), 165.0, 70.0),
    ("video1_s600", "video1", os.path.join(DL, "KFF Singapore Badminton Open 2026  Rankireddy_Shetty (IND) [4] vs Lee_Yang (TPE)  R16 - BWF TV (1080p, h264) - Trim.mp4"), 600.0, 120.0),
    ("video2_s700", "video2", os.path.join(DESK, "EDWIN JOY _ KERALA STATE SENIOR RANKING BADMINTON 2026.mp4"), 700.0, 120.0),
    ("video5_s0", "video5", os.path.join(DL, "Lin Dan Vs. Lee Chong Wei - best rallies and highlights from Asian Championship - Trim.mp4"), 0.0, 25.0),
]

VIDEO_NOTES = {
    "video1": "KFF Singapore Open 2026 doubles - used in every previous report",
    "video2": "Edwin Joy Kerala State Ranking 2026 - used in every previous report",
    "video3": "YONEX US Open 2026 singles - UNSEEN by the tracker before this dataset",
    "video4": "All India Senior Ranking (Ashith/Amrutha) - UNSEEN by the tracker",
    "video5": "Lin Dan vs Lee Chong Wei highlight reel - UNSEEN, and the only source "
              "that is edited highlights rather than continuous match footage",
}


def production_config(cfg):
    """The shipped configuration. Only the detector floor is dropped so stage 2 has
    low-confidence boxes to work with, matching how every earlier run was measured."""
    c = json.loads(json.dumps(cfg))
    c["detector"]["min_confidence"] = 0.03
    c["detection_recovery"]["min_candidate_confidence"] = 0.03
    c["detection_recovery"]["max_frames_since_real_detection"] = None
    return c


def run_segment(cfg, tag, video_id, path, start, secs, chunk, out_dir):
    pipe = PerceptionPipeline(cfg, chunk=chunk, enable_recovery=True)
    meta, records, events, _raw = pipe.run(path, start=start, seconds=secs)
    analysis = pipe.continuity.analyse()

    eps, excl = mine_candidates(
        analysis, events, pipe.continuity, records, video_id, tag,
        int(cfg["identity_continuity"]["max_continuation_gap_frames"]))

    seg = {"tag": tag, "video_id": video_id, "video": os.path.abspath(path),
           "start_sec": start, "seconds": secs, "fps": meta["fps"],
           "frames_processed": meta["frames_processed"],
           "width": meta["width"], "height": meta["height"],
           "shot_boundaries": analysis["shot_boundaries"],
           "dissolves": analysis["dissolves"],
           "n_lifecycle_records": len(analysis["lifecycle_records"]),
           "n_confirmed_events": sum(1 for e in events
                                     if e.get("event") == "track_confirmed"),
           "episodes": [e.to_dict() for e in eps],
           "exclusions": excl}

    os.makedirs(os.path.join(out_dir, "candidates", "segments"), exist_ok=True)
    os.makedirs(os.path.join(out_dir, "candidates", "analysis"), exist_ok=True)
    with open(os.path.join(out_dir, "candidates", "segments", f"{tag}_episodes.json"),
              "w", encoding="utf-8") as f:
        json.dump(to_jsonable(seg), f, indent=1)
    # model output, quarantined from the annotation stage (STEP 8)
    with open(os.path.join(out_dir, "candidates", "analysis", f"{tag}_analysis.json"),
              "w", encoding="utf-8") as f:
        json.dump(to_jsonable({
            "tag": tag, "meta": meta,
            "lifecycle_records": analysis["lifecycle_records"],
            "candidate_pairs": analysis["candidate_pairs"],
            "events": analysis["events"],
            "shot_boundaries": analysis["shot_boundaries"],
            "dissolves": analysis["dissolves"],
            "tracker_events": events}), f, indent=1)
    # frames needed by the packet renderer, without the 5-11 MB of full perception JSON
    slim = [{"frame_index": fr["frame_index"],
             "court_valid": bool((fr.get("court") or {}).get("valid")),
             "players": [{"track_id": p["track_id"], "bbox_xyxy":
                          [round(v, 1) for v in p["bbox_xyxy"]],
                          "detection_source": p["detection_source"],
                          "detector_confidence": p["detector_confidence"],
                          "status": p["status"],
                          "court_position_m": p["court_position_m"]}
                         for p in fr["players"]]}
            for fr in records]
    with open(os.path.join(out_dir, "candidates", "segments", f"{tag}_frames.json"),
              "w", encoding="utf-8") as f:
        json.dump(to_jsonable({"tag": tag, "frames": slim}), f, indent=1)

    print(f"  {tag}: {len(eps)} episodes, {len(excl)} rejected pairs, "
          f"{len(analysis['lifecycle_records'])} lifecycle records, "
          f"{meta['frames_processed']} frames, {meta['fps_end_to_end']} fps", flush=True)
    return seg, eps


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=None, help="comma-separated segment tags")
    ap.add_argument("--target", type=int, default=52)
    ap.add_argument("--chunk", type=int, default=8)
    ap.add_argument("--merge-only", action="store_true",
                    help="skip inference; rebuild the merged candidate/sample/"
                         "distribution files from the per-segment JSON already on disk")
    ap.add_argument("--out-dir",
                    default=os.path.join(HERE, "outputs", "identity_ground_truth"))
    a = ap.parse_args()

    cfg = production_config(load_config())
    want = None if not a.only else set(a.only.split(","))
    segs = [s for s in SEGMENTS if want is None or s[0] in want]

    if not a.merge_only:
        for tag, vid, path, start, secs in segs:
            if not os.path.exists(path):
                print(f"  {tag}: SKIPPED, file missing: {path}", flush=True)
                continue
            print(f"=== {tag} ({vid})", flush=True)
            run_segment(cfg, tag, vid, path, start, secs, a.chunk, a.out_dir)

    # Merge EVERY segment on disk, not just the ones this invocation produced. The
    # dataset is built up over several runs, so reading the merged view from disk is the
    # only way the totals describe the whole corpus rather than the last batch.
    segdir = os.path.join(a.out_dir, "candidates", "segments")
    merged, seen, seg_meta, all_excl = [], set(), [], []
    for fn in sorted(os.listdir(segdir)):
        if not fn.endswith("_episodes.json"):
            continue
        d = json.load(open(os.path.join(segdir, fn), encoding="utf-8"))
        seg_meta.append({k: v for k, v in d.items()
                         if k not in ("episodes", "exclusions")})
        all_excl.extend(d["exclusions"])
        for e in d["episodes"]:
            ep = Episode(**e)
            if ep.key in seen:            # STEP 14.9
                continue
            seen.add(ep.key)
            merged.append(ep)

    hist = stratum_histogram(merged)
    sampled, sample_meta = sample_balanced(merged, a.target)

    out = os.path.join(a.out_dir, "candidates")
    with open(os.path.join(out, "all_candidate_pairs.json"), "w", encoding="utf-8") as f:
        json.dump(to_jsonable({
            "n_episodes": len(merged),
            "video_notes": VIDEO_NOTES,
            "segments": seg_meta,
            "stratum_histogram": hist,
            "exclusion_counts": _counts(all_excl),
            "episodes": [e.to_dict() for e in merged]}), f, indent=1)
    with open(os.path.join(out, "sampled_candidates.json"), "w", encoding="utf-8") as f:
        json.dump(to_jsonable({
            "sampling": sample_meta,
            "stratum_histogram": stratum_histogram(sampled),
            "episodes": [e.to_dict() for e in sampled]}), f, indent=1)

    dd = os.path.join(a.out_dir, "distributions")
    os.makedirs(dd, exist_ok=True)
    _dist(dd, "temporal_gap_distribution.json", merged, sampled,
          lambda e: e.geometry.get("gap_frames"))
    _dist(dd, "prediction_distance_distribution.json", merged, sampled,
          lambda e: e.geometry.get("prediction_distance_px"))

    print(f"\nmined {len(merged)} candidate episodes, sampled {len(sampled)}")
    for ax in STRATUM_AXES:
        print(f"  {ax:<20} " + "  ".join(
            f"{k}={v}" for k, v in stratum_histogram(sampled)[ax].items()))


def _counts(rows):
    import collections
    return {k: int(v) for k, v in
            collections.Counter(r["reason"] for r in rows).most_common()}


def _dist(dd, name, merged, sampled, fn):
    def desc(eps):
        v = np.array([x for x in (fn(e) for e in eps) if x is not None], float)
        if not len(v):
            return {"n": 0}
        return {"n": int(len(v)), "min": round(float(v.min()), 3),
                "p10": round(float(np.percentile(v, 10)), 3),
                "p25": round(float(np.percentile(v, 25)), 3),
                "median": round(float(np.median(v)), 3),
                "p75": round(float(np.percentile(v, 75)), 3),
                "p90": round(float(np.percentile(v, 90)), 3),
                "max": round(float(v.max()), 3),
                "values": sorted(round(float(x), 3) for x in v)}
    with open(os.path.join(dd, name), "w", encoding="utf-8") as f:
        json.dump({"all_candidates": desc(merged), "sampled": desc(sampled)}, f, indent=1)


if __name__ == "__main__":
    main()
