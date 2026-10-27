"""
Which purity gate caused which effect?

    python scripts/player_identity_production_attribution.py
    python scripts/player_identity_production_attribution.py --clips heldout_compilation_560

The production benchmark measured that arm P0 contains F-V6-1 and, on the same clip, produces
10 WRONG same-team cross-cut links where V5.1 produces 0 and V6_D produces 2. "Purity" is
three independent mechanisms, so attributing that to "purity" would be a guess. This turns
each gate off in turn and measures the difference.

This is attribution, not tuning: no declared threshold moves, and the arms the benchmark
scored are not re-scored. The output is evidence for
reports/PLAYER_IDENTITY_V6P_FAILURE_ANALYSIS.md (archived V6-P report).
"""
from __future__ import annotations

import argparse
import collections
import importlib.util
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity import player_identity as PI                      # noqa: E402


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


PB = _load("player_identity_production_benchmark")
B6, B5, HB, CAL = PB.B6, PB.B5, PB.HB, PB.CAL
OUT = os.path.join(B5.OUT, "production_attribution.json")
CLIPS = ["heldout_compilation_560", "upload_85833c4c32", "heldout_ashith_1000"]
GATES = ("purity_gates_gallery", "purity_gates_naming", "purity_gates_exclusion")


def configs():
    raw = HB.raw_section()
    out = {"A_V5_1": CAL.deep(raw, {"mode": PI.MODE_V51}),
           "P0_all_gates": CAL.deep(raw, {"mode": PI.MODE_V6P})}
    for g in GATES:
        out[f"P0_no_{g.replace('purity_gates_', '')}"] = CAL.deep(
            raw, {"mode": PI.MODE_V6P, "v6_production": {"privileges": {g: False}}})
    out["P0_no_gates"] = CAL.deep(raw, {"mode": PI.MODE_V6P, "v6_production": {
        "privileges": {g: False for g in GATES}}})
    return out


KEEP = ("IDF1", "IDP", "IDR", "coverage", "predicted_participants", "false_merges",
        "false_splits", "id_switches", "fragmentation", "same_team_merges",
        "cross_team_merges", "successful_reidentifications", "cross_cut_false_merges",
        "background_fp_observations", "tracklets")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--clips", nargs="*", default=None)
    ap.add_argument("--out", default=OUT)
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    HB.check_gt_frozen()
    cfgs = configs()
    doc = {"schema": "player_identity_production_attribution/1",
           "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "labels": "MODEL_MADE", "arms": list(cfgs), "clips": {}}
    for name in (a.clips or CLIPS):
        print(f"-- {name}", flush=True)
        res = PB.run_labelled(name, cfgs)
        rows = {}
        for arm, r in res["results"].items():
            lk = r.get("links") or {}
            rows[arm] = {k: r.get(k) for k in KEEP}
            rows[arm].update(
                wrong_same_team=lk.get("wrong_same_team"),
                wrong_cross_team=lk.get("wrong_cross_team"),
                wrong_total=(lk.get("verdicts") or {}).get("WRONG", 0),
                withheld=(r.get("purity") or {}).get("withheld"),
                chain_states=(r.get("purity") or {}).get("chain_states"))
            print(f"   {arm:<24} IDF1={rows[arm]['IDF1']} parts="
                  f"{rows[arm]['predicted_participants']} wrong_same_team="
                  f"{rows[arm]['wrong_same_team']} team_merges="
                  f"{rows[arm]['same_team_merges']} ccfm="
                  f"{rows[arm]['cross_cut_false_merges']}", flush=True)
        doc["clips"][name] = rows
    with io.open(a.out, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1, default=str)
    print("\nwritten " + os.path.relpath(a.out, ROOT).replace("\\", "/"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
