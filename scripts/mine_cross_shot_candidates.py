"""
STEP 3 / STEP 15 - mine every cross-shot candidate pair in the corpus and report what
the corpus can and cannot support.

    python scripts/mine_cross_shot_candidates.py

Reads the lifecycle artefacts that the same-shot ground-truth run already produced
(`outputs/identity_ground_truth/candidates/analysis/*.json` and the per-segment frame
index) so that no video is re-processed and no tracker state can drift between the two
datasets. Writes:

    outputs/cross_shot/candidates/all_cross_shot_pairs.json
    outputs/cross_shot/candidates/feasibility.json

FEASIBILITY IS THE POINT OF THIS SCRIPT, not just the candidate list. STEP 17 requires a
VIDEO-LEVEL development / validation / frozen_test split, and STEP 26 makes
"validation and frozen test are video-disjoint" a promotion precondition. Whether that
is arithmetically possible is a property of the corpus, and it is answered here, before
any labelling effort is spent.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from player_tracking.cross_shot_groundtruth import (   # noqa: E402
    CROSS_SHOT_AXES, MINING_RULE, mine_cross_shot, stratum_histogram)

ANALYSIS = os.path.join(HERE, "outputs", "identity_ground_truth", "candidates",
                        "analysis")
SEGMENTS = os.path.join(HERE, "outputs", "identity_ground_truth", "candidates",
                        "segments")
OUT = os.path.join(HERE, "outputs", "cross_shot", "candidates")

# STEP 26 precondition, stated here so it is checked rather than assumed.
MIN_VIDEOS_FOR_SPLIT = 3
MIN_EPISODES_PER_VIDEO = 5


def load_segment(tag):
    with open(os.path.join(ANALYSIS, f"{tag}_analysis.json"), encoding="utf-8") as f:
        analysis = json.load(f)
    with open(os.path.join(SEGMENTS, f"{tag}_frames.json"), encoding="utf-8") as f:
        frames = {int(fr["frame_index"]): fr for fr in json.load(f)["frames"]}
    return analysis, frames


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=OUT)
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)

    tags = sorted(f[:-len("_analysis.json")] for f in os.listdir(ANALYSIS)
                  if f.endswith("_analysis.json"))
    all_eps, all_excl, seg_rows = [], [], []

    for tag in tags:
        analysis, frames = load_segment(tag)
        meta = analysis.get("meta", {})
        video_id = meta.get("video_id") or tag.split("_")[0]
        eps, excl = mine_cross_shot(analysis, frames, video_id, tag)
        all_eps.extend(eps)
        all_excl.extend(excl)
        seg_rows.append({
            "segment_id": tag,
            "video_id": video_id,
            "frames": meta.get("frames_processed"),
            "shot_boundaries": len(analysis.get("shot_boundaries", [])),
            "dissolves": len(analysis.get("dissolves", [])),
            "lifecycle_records": len(analysis.get("lifecycle_records", [])),
            "cross_shot_candidates": len(eps),
        })
        print(f"  {tag:16s} cuts {len(analysis.get('shot_boundaries', [])):3d}  "
              f"dissolves {len(analysis.get('dissolves', [])):2d}  "
              f"candidates {len(eps):4d}", flush=True)

    by_video = collections.Counter(e.video_id for e in all_eps)
    by_segment = collections.Counter(e.segment_id for e in all_eps)
    excl_counts = collections.Counter(x["reason"] for x in all_excl)

    videos_with_enough = [v for v, n in by_video.items() if n >= MIN_EPISODES_PER_VIDEO]
    can_split = len(videos_with_enough) >= MIN_VIDEOS_FOR_SPLIT

    feasibility = {
        "mining_rule": MINING_RULE,
        "total_candidates": len(all_eps),
        "candidates_by_video": {k: int(v) for k, v in sorted(by_video.items())},
        "candidates_by_segment": {k: int(v) for k, v in sorted(by_segment.items())},
        "exclusion_counts": {k: int(v) for k, v in excl_counts.most_common()},
        "segments": seg_rows,
        "split_requirement": {
            "min_videos": MIN_VIDEOS_FOR_SPLIT,
            "min_episodes_per_video": MIN_EPISODES_PER_VIDEO,
            "videos_meeting_requirement": sorted(videos_with_enough),
            "video_disjoint_three_way_split_possible": bool(can_split),
        },
        "stratum_histogram": stratum_histogram(all_eps),
        "note": (
            "A cross-shot candidate requires a camera transition between two confirmed "
            "tracks. Videos that contain no detected transitions inside the mining "
            "window contribute zero candidates, and no amount of labelling effort "
            "changes that - it is a property of the footage, not of the sample."),
    }

    with open(os.path.join(a.out_dir, "all_cross_shot_pairs.json"), "w",
              encoding="utf-8") as f:
        json.dump({"n": len(all_eps), "mining_rule": MINING_RULE,
                   "episodes": [e.to_dict() for e in all_eps]}, f, indent=1)
    with open(os.path.join(a.out_dir, "feasibility.json"), "w", encoding="utf-8") as f:
        json.dump(feasibility, f, indent=1)

    print(f"\n  total cross-shot candidates : {len(all_eps)}")
    print(f"  by video                    : {dict(sorted(by_video.items()))}")
    print(f"  exclusions                  : {dict(excl_counts.most_common())}")
    print(f"  videos with >= {MIN_EPISODES_PER_VIDEO} episodes  : "
          f"{sorted(videos_with_enough)}")
    print(f"  VIDEO-DISJOINT 3-WAY SPLIT  : "
          f"{'POSSIBLE' if can_split else 'IMPOSSIBLE'}")
    for ax in CROSS_SHOT_AXES:
        print(f"    {ax:22s} {feasibility['stratum_histogram'][ax]}")


if __name__ == "__main__":
    main()
