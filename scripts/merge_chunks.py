"""
Merge the outputs of a chunked parallel run into one video's JSONL and summary.

    # from a plan file (what the splitter writes)
    python scripts/merge_chunks.py --plan outputs/jobs/abc/plan.json \
        --out-dir outputs/jobs/abc/merged

    # or describe fixed-length chunks inline
    python scripts/merge_chunks.py --video-id match123 --mode seek \
        --chunk-seconds 60 --lead-in 5 \
        --chunks outputs/jobs/abc/chunk_0 outputs/jobs/abc/chunk_1 ... \
        --out-dir outputs/jobs/abc/merged

Each chunk directory is one run of scripts/run_unified_pipeline.py with its own --out-dir.
In seek mode chunk i ran with `--start max(0, 60*i - lead_in) --seconds 60 + lead_in`
on the SAME source file; in split mode it ran on its own cut file that begins at
max(0, 60*i - lead_in). See src/chunk_merge.py for what is stitched, replayed and kept.

Outputs
    <out-dir>/<video_id>.jsonl          one validated record per source frame, in order
    <out-dir>/<video_id>.summary.json   merge report (per-boundary stitching, coverage
                                        gaps, per-chunk timings) + replayed aggregates
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src import chunk_merge as CM                         # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", default=None, help="plan JSON written by the splitter")
    ap.add_argument("--video-id", default=None)
    ap.add_argument("--video", default=None, help="source video path (for the manifest)")
    ap.add_argument("--mode", choices=CM.MODES, default="seek")
    ap.add_argument("--chunks", nargs="*", default=None, help="chunk dirs, in order")
    ap.add_argument("--chunk-seconds", type=float, default=60.0)
    ap.add_argument("--lead-in", type=float, default=5.0)
    ap.add_argument("--config", default=None,
                    help="pipeline config the chunks ran with; only needed when rally / "
                         "player / match analytics were enabled")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--match-iou", type=float, default=CM.DEFAULT_MATCH_IOU)
    ap.add_argument("--match-window", type=float, default=CM.DEFAULT_MATCH_WINDOW_SEC,
                    help="seconds at the end of each overlap used to stitch track ids")
    ap.add_argument("--no-validate", action="store_true",
                    help="skip per-record schema validation (faster, not recommended)")
    a = ap.parse_args()

    if a.plan:
        plan = CM.load_plan(a.plan)
    else:
        if not (a.video_id and a.chunks):
            ap.error("give --plan, or --video-id with --chunks")
        plan = CM.make_plan(a.video_id, a.mode, a.chunks, a.chunk_seconds, a.lead_in,
                            video_path=a.video, config=a.config)

    cfg = CM.load_config(a.config) if a.config else None
    os.makedirs(a.out_dir, exist_ok=True)
    out_jsonl = os.path.join(a.out_dir, f"{plan['video_id']}.jsonl")
    out_summary = os.path.join(a.out_dir, f"{plan['video_id']}.summary.json")
    try:
        meta = CM.merge(plan, out_jsonl, out_summary, cfg=cfg, iou_thr=a.match_iou,
                        match_window_sec=a.match_window, validate=not a.no_validate)
    except CM.MergeError as exc:
        sys.exit(f"merge refused: {exc}")

    m = meta["merge"]
    print(f"merged  {m['chunks']} chunks ({m['mode']}) -> {meta['records_written']} frames "
          f"[{meta['first_frame']}..{meta['last_frame']}]")
    for b in m["boundaries"]:
        print(f"  @ {b['boundary_sec']:>7.1f}s  matched {len(b['pairs'])} track(s) over "
              f"{b['overlap_frames_used']} frames; unmatched prev "
              f"{b['unmatched_prev_track_ids']} next {b['unmatched_next_local_track_ids']}"
              + (f"  WARNING: {b['warning']}" if b.get("warning") else ""))
    if m["coverage_gaps"]:
        print(f"  COVERAGE GAPS: {json.dumps(m['coverage_gaps'])}")
    if m["replayed_layers"]:
        print(f"  replayed over the merged timeline: {', '.join(m['replayed_layers'])}")
    print(f"wall    {meta['wall_seconds_slowest_chunk']}s (slowest chunk), "
          f"{meta['gpu_seconds_total']}s GPU in total")
    print(f"jsonl   -> {out_jsonl}\nsummary -> {out_summary}")
    if m["coverage_gaps"]:
        sys.exit(2)


if __name__ == "__main__":
    main()
