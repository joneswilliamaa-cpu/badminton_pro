"""
Is the TRACKER's own id continuity across a camera cut a usable "current identity"?

    python scripts/player_identity_v5_1_cut_continuity.py

For every labelled DEVELOPMENT / VALIDATION / REGRESSION clip (never the final test, which has
no labels and stays untouched): for every raw track id observed with a labelled person on both
sides of a scene boundary, compare the last labelled person before the boundary with the first
labelled person after it.
    SAME      the tracker carried the same person across the cut
    SWAPPED   the tracker handed the id to someone else (teammate / opponent)
Also counted per kit relation (same team / other team) and per cut confidence.

Labels are model-made. Writes outputs/player_identity_benchmark/v5_1_cut_continuity.json
"""
from __future__ import annotations

import bisect
import collections
import importlib.util
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B5 = _load("player_identity_v5_benchmark")
VB, BENCH = B5.VB, B5.BENCH
CLIPS = ["upload_85833c4c32", "heldout_compilation_560", "heldout_ashith_1000", "video5_s0",
         "upload_acde4ff912", "upload_0e46ae10d1"]


def main():
    out = {"labels_status": "MODEL_MADE", "clips": {}}
    tot = collections.Counter()
    for name in CLIPS:
        meta = B5.CLIPS[name]
        m, _ = VB.load_clip(name)
        gt = json.load(open(os.path.join(B5.GT_DIR, meta["gt"]), encoding="utf-8"))
        tab = BENCH.gt_table(gt, m)
        team = {p: v.get("team") for p, v in gt["persons"].items()}
        events = B5.cut_events(m)
        cuts = sorted(e["frame"] for e in events)
        conf = {e["frame"]: e["confidence"] for e in events}
        rows = []
        for tid, obs in m.tracks.items():
            lab = [(o.frame, tab[(o.frame, tid)][0]) for o in obs if o.real
                   and (o.frame, tid) in tab and tab[(o.frame, tid)][2] == "PERSON"
                   and tab[(o.frame, tid)][3] == "PLAYER"]
            for (f0, p0), (f1, p1) in zip(lab, lab[1:]):
                s0, s1 = bisect.bisect_right(cuts, f0), bisect.bisect_right(cuts, f1)
                if s0 == s1:
                    continue
                c = cuts[s1 - 1]
                rel = ("SAME" if p0 == p1 else
                       "SWAPPED_TEAMMATE" if team.get(p0) == team.get(p1) else
                       "SWAPPED_OPPONENT")
                rows.append({"track_id": tid, "cut": c, "cut_confidence": conf.get(c),
                             "before": [f0, p0], "after": [f1, p1], "gap_frames": f1 - f0,
                             "result": rel})
        cnt = collections.Counter(r["result"] for r in rows)
        out["clips"][name] = {"cuts": len(cuts), "crossings": len(rows), "results": dict(cnt),
                              "rows": rows}
        tot.update(cnt)
        print(name, len(cuts), "cuts", dict(cnt))
    out["total"] = dict(tot)
    n = sum(tot.values())
    out["same_share"] = round(tot["SAME"] / n, 4) if n else None
    json.dump(out, open(os.path.join(B5.OUT, "v5_1_cut_continuity.json"), "w",
                        encoding="utf-8"), indent=1, default=str)
    print("TOTAL", dict(tot), "same share", out["same_share"])


if __name__ == "__main__":
    main()
