"""
STEP 18C - timeline validation over a real JSONL run.

Checks, over the whole file and over the first 100 consecutive frames specifically:

  frame_index is continuous with no gaps or repeats
  timestamp_seconds is strictly monotonic and equals frame_index / fps
  every component's output is present on the same record (no per-component drift)
  court coordinates appear ONLY when the court validated that frame
  every record passes schema validation as written to disk

    python scripts/validate_timeline.py outputs/perception/<video>.jsonl
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.schemas import perception_schema as S      # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("jsonl")
    ap.add_argument("--window", type=int, default=100)
    a = ap.parse_args()

    summary_path = a.jsonl.replace(".jsonl", ".summary.json")
    fps = None
    if os.path.exists(summary_path):
        fps = json.load(open(summary_path, encoding="utf-8")).get("fps")

    recs = [json.loads(line) for line in open(a.jsonl, encoding="utf-8")]
    print(f"records: {len(recs)}   fps from summary: {fps}")
    assert recs, "empty jsonl"

    problems = []

    # ---- every record must still validate as written to disk
    for r in recs:
        try:
            S.validate(r)
            S.assert_no_nan(r)
        except S.SchemaError as e:
            problems.append(f"schema: {e}")

    # ---- continuity and monotonicity
    idx = [r["frame_index"] for r in recs]
    ts = [r["timestamp_seconds"] for r in recs]
    if len(set(idx)) != len(idx):
        dup = [k for k, v in Counter(idx).items() if v > 1][:5]
        problems.append(f"duplicate frame_index: {dup}")
    gaps = [(a_, b_) for a_, b_ in zip(idx, idx[1:]) if b_ != a_ + 1]
    if gaps:
        problems.append(f"{len(gaps)} gaps in frame_index, first {gaps[:3]}")
    non_mono = [(a_, b_) for a_, b_ in zip(ts, ts[1:]) if b_ <= a_]
    if non_mono:
        problems.append(f"{len(non_mono)} non-monotonic timestamps, first {non_mono[:3]}")
    if fps:
        bad_t = [(i, t) for i, t in zip(idx, ts) if abs(t - i / fps) > 1e-3]
        if bad_t:
            problems.append(f"{len(bad_t)} timestamps != frame_index/fps, "
                            f"first {bad_t[:3]}")

    # ---- the 100-consecutive-frame window the brief asks for
    w = recs[:a.window]
    if len(w) < a.window:
        problems.append(f"fewer than {a.window} records to validate")
    widx = [r["frame_index"] for r in w]
    if widx != list(range(widx[0], widx[0] + len(widx))):
        problems.append("the first window is not consecutive")

    # ---- component synchronisation: all fields present on every record
    for r in w:
        for k in ("court", "players", "rackets", "shuttle", "diagnostics", "system"):
            if k not in r:
                problems.append(f"frame {r['frame_index']} missing {k}")

    # ---- geometry rule
    viol = [r["frame_index"] for r in recs
            if not r["court"]["valid"]
            and any(p["court_position"] is not None for p in r["players"])]
    if viol:
        problems.append(f"{len(viol)} frames have court coords with an invalid court, "
                        f"first {viol[:3]}")

    # ---- what the run actually produced
    n_court = sum(1 for r in recs if r["court"]["valid"])
    n_players = sum(len(r["players"]) for r in recs)
    n_rackets = sum(len(r["rackets"]) for r in recs)
    n_shuttle = sum(1 for r in recs if r["shuttle"] is not None)
    n_courtpos = sum(1 for r in recs for p in r["players"]
                     if p["court_position"] is not None)
    both = sum(1 for r in recs
               if r["players"] and (r["shuttle"] is not None or r["rackets"]))
    all_four = sum(1 for r in recs
                   if r["players"] and r["rackets"] and r["shuttle"] is not None
                   and r["court"]["valid"])
    prov = Counter(p["provenance"] for r in recs for p in r["players"])
    tracks = {p["local_track_id"] for r in recs for p in r["players"]}
    diag = Counter(f"{k}={v}" for r in recs for k, v in r["diagnostics"].items())

    print(f"\nframe_index  {idx[0]} .. {idx[-1]}   continuous={not gaps}")
    print(f"timestamps   {ts[0]:.3f} .. {ts[-1]:.3f}  monotonic={not non_mono}")
    print(f"court valid  {n_court}/{len(recs)} frames ({100*n_court/len(recs):.1f}%)")
    print(f"players      {n_players} rows, {len(tracks)} distinct local_track_id")
    print(f"  provenance {dict(prov)}")
    print(f"court coords {n_courtpos} rows (only on court-valid frames)")
    print(f"rackets      {n_rackets} boxes")
    print(f"shuttle      {n_shuttle}/{len(recs)} frames")
    print(f"frames with players AND (racket or shuttle): {both}")
    print(f"frames with players AND rackets AND shuttle AND valid court: {all_four}")
    print(f"diagnostics  {dict(diag)}")

    if problems:
        print("\nFAILED:")
        for p in problems:
            print("  -", p)
        sys.exit(1)
    print("\nTIMELINE VALIDATION PASSED")


if __name__ == "__main__":
    main()
