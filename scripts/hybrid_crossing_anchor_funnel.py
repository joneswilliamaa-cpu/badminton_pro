"""
Why there are so few label-free calibration anchors: the candidate funnel per clip
(feasibility only - no evidence is scored, no label is read).

    python scripts/hybrid_crossing_anchor_funnel.py

Every 5th frame where two tracks are both visible is a candidate; it survives if both tracks
stay inside one tracker segment for the evidence windows, no encounter touches the windows, the
windows stay in one shot, and both court sides are measured (same half = teammates).
Writes outputs/hybrid_identity/resolution/anchor_funnel.json.
"""
import collections
import importlib.util
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location("cal", os.path.join(ROOT, "scripts", "hybrid_crossing_calibration.py"))
CAL = importlib.util.module_from_spec(spec)
spec.loader.exec_module(CAL)
from src.identity import player_identity as PI  # noqa: E402
from src.identity.hybrid import crossing_evidence as CE  # noqa: E402
from src.identity.hybrid import resolver as R  # noqa: E402

P = CE.PARAMS
OUT = {}
W, g = P["window_frames"], P["gap_frames"]
span = W + g
for name in ("upload_85833c4c32", "heldout_compilation_560", "v4_dev_compilation_120",
             "heldout_ashith_1000", "v4_val_ashith_140", "upload_acde4ff912"):
    m, _ = CAL.B6.load(name)
    res = R.HybridIdentityResolver(CAL.HBM.hybrid_cfg(), CAL.PB.HB.raw_section())
    doc, f = res.finalize(m, [])
    tracks = {tid: {o.frame: o for o in obs if o.real} for tid, obs in f.tracks.items()}
    seg = collections.defaultdict(list)
    for e in doc["track_map"]:
        seg[e["track_id"]].append((e["start_frame"], e["end_frame"], e["canonical_state"]))
    busy = collections.defaultdict(list)
    for grp in list(doc.get("v4_crossings") or []) + list(doc.get("encounters") or []):
        for tid in grp.get("tracks") or []:
            busy[tid].append((grp["f0"], grp["f1"]))
    cnt = collections.Counter()
    tids = sorted(tracks)
    for i, A in enumerate(tids):
        for B in tids[i + 1:]:
            common = sorted(set(tracks[A]) & set(tracks[B]))
            for t in common[::5]:
                cnt["covisible"] += 1
                lo, hi = t - span, t + span
                ins = all(any(a <= lo and hi <= b for a, b, _ in seg[X]) for X in (A, B))
                if not ins:
                    continue
                cnt["inside_one_segment_each"] += 1
                if any(any(a <= hi and lo <= b for a, b in busy[X]) for X in (A, B)):
                    cnt["window_touches_encounter"] += 1
                    continue
                cnt["no_encounter_in_windows"] += 1
                if f._shot_of(lo) != f._shot_of(hi):
                    continue
                sides = []
                for X in (A, B):
                    ys = [tracks[X][fr].court[1] for fr in range(lo, hi + 1)
                          if fr in tracks[X] and tracks[X][fr].court is not None]
                    sides.append(None if len(ys) < 3 else ("near" if np.median(ys) >= PI.NET_Y else "far"))
                if None in sides:
                    cnt["side_unknown"] += 1
                elif sides[0] == sides[1]:
                    cnt["same_half"] += 1
                else:
                    cnt["opposite_halves"] += 1
    print(name, dict(cnt), flush=True)
    OUT[name] = dict(cnt)

import json as _json
_json.dump({"schema": "anchor_funnel/1", "params": P, "clips": OUT},
           open(os.path.join(ROOT, "outputs", "hybrid_identity", "resolution",
                             "anchor_funnel.json"), "w"), indent=1)
