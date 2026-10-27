"""
Track-purity benchmark (brief section 8): what the analyzer finds, and what it costs.

    python scripts/player_identity_purity_benchmark.py
    python scripts/player_identity_purity_benchmark.py --clips heldout_compilation_560

Measures, per clip, against the model-made labels:

    purity precision     firing spans that contain a labelled identity change
    purity recall        labelled identity changes that a firing span contains
    false segmentations  firing spans containing no labelled change
    missed changes       labelled changes no span covers, split by same-team
    fragmentation        splits made and the segment-count change (0 when `split` is off)
    per-state counts     TRACK_PURE / SUSPECT / IMPURE / SEGMENTED / UNCERTAIN
    latency              the purity pass, per clip and per 1000 frames

AND it answers the one question the component exists for: on `heldout_compilation_560`, is the
span of chain C15.P63 - raw track 33, frames 20590-20948, which the labels record as NAVEEN
then VISHWANATHAN - marked as something other than pure? If it is not, the component does not
fix F-V6-1 and must not be claimed to.

Note on comparability: `scripts/player_identity_purity_probe.py` swept thresholds over EVERY
boundary. The analyzer tests every `stride`-th boundary and requires `persistence` adjacent
firing candidates, so it marks less than the sweep. The numbers here are the analyzer's; the
sweep was the design basis.
"""
from __future__ import annotations

import argparse
import importlib.util
import io
import json
import os
import sys
import time
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity import player_identity as PI                      # noqa: E402
from src.identity import track_purity as TP                         # noqa: E402

OUT = os.path.join(ROOT, "outputs", "player_identity_benchmark", "purity_benchmark.json")


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B6 = _load("player_identity_v6_common")
B5, VB, BENCH = B6.B5, B6.VB, B6.BENCH
GT_DIR = B5.GT_DIR
CLIPS = ["heldout_compilation_560", "upload_85833c4c32", "heldout_ashith_1000",
         "video5_s0", "upload_acde4ff912", "upload_0e46ae10d1"]

# The F-V6-1 unit, named explicitly so a regression in it cannot pass unnoticed.
F_V6_1 = {"clip": "heldout_compilation_560", "track_id": 33, "start": 20590, "end": 20948,
          "chain": "C15.P63", "labels": "NAVEEN f20373-20768, VISHWANATHAN f20770-20945"}


def labelled_changes(gt: dict, teams: dict) -> List[dict]:
    segs: Dict[int, List[dict]] = defaultdict(list)
    for s in gt["segments"]:
        segs[s["track_id"]].append(s)
    out = []
    for tid, ss in segs.items():
        ss.sort(key=lambda s: s["start"])
        for a, b in zip(ss, ss[1:]):
            if a.get("person") and b.get("person") and a["person"] != b["person"]:
                out.append({"track_id": tid, "frame": b["start"],
                            "from": a["person"], "to": b["person"],
                            "same_team": (teams.get(a["person"]) == teams.get(b["person"])
                                          if teams.get(a["person"]) and
                                          teams.get(b["person"]) else None)})
    return out


def run_clip(name: str, cfg: Optional[dict], tol: int) -> dict:
    t0 = time.perf_counter()
    meta = B5.CLIPS[name]
    m, info = VB.load_clip(name)
    load_s = time.perf_counter() - t0

    gt, teams, changes = None, {}, []
    if meta.get("gt"):
        with io.open(os.path.join(GT_DIR, meta["gt"]), encoding="utf-8") as fh:
            gt = json.load(fh)
        teams = {p: v.get("team") for p, v in gt["persons"].items()}
        changes = labelled_changes(gt, teams)

    an = TP.TrackPurityAnalyzer(cfg, fps=m.fps)
    t1 = time.perf_counter()
    reports, spans = {}, []
    for tid in sorted(m.tracks):
        obs = m.tracks[tid]
        rep = an.analyze(f"T{tid}", obs, track_id=tid)
        reports[tid] = rep
        for kind in ("impure_runs", "suspect_runs"):
            for run in rep["evidence"].get(kind) or []:
                spans.append({"track_id": tid, "kind": kind, "first": run[0],
                              "last": run[-1]})
    purity_s = time.perf_counter() - t1

    # ---- marking precision / recall against the labelled within-track changes
    covered, matched = [], set()
    for c in changes:
        hit = next((i for i, s in enumerate(spans)
                    if s["track_id"] == c["track_id"]
                    and s["first"] - tol <= c["frame"] <= s["last"] + tol), None)
        if hit is not None:
            covered.append(c)
            matched.add(hit)
    missed = [c for c in changes if c not in covered]
    states = Counter(r["purity_state"] for r in reports.values())

    # ---- the F-V6-1 unit
    fv61 = None
    if name == F_V6_1["clip"]:
        tid = F_V6_1["track_id"]
        obs = [o for o in m.tracks.get(tid, [])
               if F_V6_1["start"] <= o.frame <= F_V6_1["end"]]
        if obs:
            r = an.analyze(F_V6_1["chain"], obs, track_id=tid)
            fv61 = {**F_V6_1, "purity_state": r["purity_state"],
                    "purity_score": r["purity_score"], "trusted": r["trusted"],
                    "why": r["why"],
                    "may_name_a_player": TP.may_name_player(r["purity_state"]),
                    "may_write_a_gallery": TP.may_write_gallery(r["purity_state"]),
                    "may_anchor_an_exclusion": TP.may_anchor_exclusion(r["purity_state"]),
                    "worst_boundaries": r["evidence"]["worst_boundaries"],
                    "suspect_runs": r["evidence"]["suspect_runs"],
                    "impure_runs": r["evidence"]["impure_runs"]}
        else:
            fv61 = {**F_V6_1, "error": "no observations of that track in that range"}

    return {
        "clip": name, "role": meta.get("role"), "format": meta.get("format"),
        "labelled": bool(gt), "frames": m.frames_ingested, "raw_tracks": len(m.tracks),
        "labelled_changes": len(changes),
        "labelled_changes_same_team": sum(1 for c in changes if c["same_team"]),
        "purity_states_over_raw_tracks": dict(states),
        "firing_spans": len(spans),
        "purity_recall": round(len(covered) / len(changes), 4) if changes else None,
        "purity_precision": round(len(matched) / len(spans), 4) if spans else None,
        "false_segmentations": len(spans) - len(matched),
        "missed_changes": len(missed),
        "missed_changes_same_team": sum(1 for c in missed if c["same_team"]),
        "missed_detail": missed,
        "fragmentation": {
            "split_enabled": bool(an.cfg["split"]),
            "splits_made": int(an.stats["splits"]),
            "note": ("0 splits with `split: false` is the designed behaviour, not a failure: "
                     "the analyzer withholds privileges instead of cutting"),
        },
        "unverifiable": {
            "boundaries_examined": int(an.stats["boundaries_examined"]),
            "boundaries_unmeasurable": int(an.stats["boundaries_unmeasurable"]),
            "tracks_unverifiable": int(states.get(TP.TRACK_UNCERTAIN, 0)),
        },
        "f_v6_1": fv61,
        "latency": {"purity_seconds": round(purity_s, 3),
                    "purity_seconds_per_1000_frames": round(
                        purity_s * 1000.0 / max(1, m.frames_ingested), 3),
                    "clip_load_seconds": round(load_s, 1)},
        "analyzer": an.summary(),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--clips", nargs="*", default=None)
    ap.add_argument("--tolerance", type=int, default=45,
                    help="frames; a firing span covers a change this far outside it")
    ap.add_argument("--split", action="store_true",
                    help="the ablation arm: let the analyzer actually cut tracks")
    ap.add_argument("--out", default=OUT)
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    cfg = {"split": True} if a.split else None
    rows = []
    for name in (a.clips or CLIPS):
        print(f"-- {name}", flush=True)
        try:
            r = run_clip(name, cfg, a.tolerance)
        except (SystemExit, OSError, KeyError, ValueError) as exc:
            r = {"clip": name, "error": f"{type(exc).__name__}: {exc}"}
        rows.append(r)
        if "error" in r:
            print(f"   ERROR {r['error']}", flush=True)
            continue
        print(f"   tracks {r['raw_tracks']} states {r['purity_states_over_raw_tracks']}",
              flush=True)
        print(f"   labelled changes {r['labelled_changes']} "
              f"({r['labelled_changes_same_team']} same-team); spans {r['firing_spans']}; "
              f"recall {r['purity_recall']} precision {r['purity_precision']}; "
              f"missed {r['missed_changes']}", flush=True)
        print(f"   purity {r['latency']['purity_seconds']}s "
              f"({r['latency']['purity_seconds_per_1000_frames']}s / 1000 frames)",
              flush=True)
        if r.get("f_v6_1"):
            f = r["f_v6_1"]
            print(f"   F-V6-1 {f.get('chain')}: {f.get('purity_state')} "
                  f"score={f.get('purity_score')} may_name={f.get('may_name_a_player')}",
                  flush=True)
    doc = {"schema": "player_identity_purity_benchmark/1",
           "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "labels": "MODEL_MADE",
           "tolerance_frames": a.tolerance,
           "thresholds": TP.validate(cfg),
           "clips": rows}
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with io.open(a.out, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1, default=float)
    print("\nwritten " + os.path.relpath(a.out, ROOT).replace("\\", "/"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
