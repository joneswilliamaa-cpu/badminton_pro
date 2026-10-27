"""
Evidence for the V6 amendments of the V3 / V4 / V5 registrations (and the V5.1 protocol): after
the V6 changes to the shared identity files, every earlier mode must reproduce its stored
benchmark resolutions exactly.

    python scripts/player_identity_v6_reproduce.py

For every labelled clip: legacy, V4 and V5 against the stored V5-benchmark resolutions; every
V5.1 ablation arm (A_legacy, V4, V5, B-F; E = V5.1 as shipped) against the stored
V5.1-benchmark resolutions; v3_rejected against the stored V4-benchmark resolution where the
perception is the same. Compared: the full track map (track, segment, range, player id,
canonical state, method, reason) and the participant set. Writes
outputs/player_identity_benchmark/v6_reproduction.json.
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity import player_identity as PI                    # noqa: E402


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B51 = _load("player_identity_v5_1_benchmark")
R51 = _load("player_identity_v5_1_reproduce")
B5, HB, CAL = B51.B5, B51.HB, B51.CAL
OUT = os.path.join(B5.OUT, "v6_reproduction.json")
CLIPS = R51.CLIPS


def main():
    t0 = time.time()
    raw = HB.raw_section()
    runs = {("V5BENCH", "A_legacy"): CAL.deep(raw, {"mode": PI.MODE_LEGACY}),
            ("V5BENCH", "V4"): CAL.deep(raw, {"mode": PI.MODE_CANDIDATE}),
            ("V5BENCH", "V5"): CAL.deep(raw, {"mode": PI.MODE_V5}),
            ("V4BENCH", "V3_rejected"): CAL.deep(raw, {"mode": PI.MODE_V3})}
    for arm, cfg in B51.configs().items():
        runs[("V51BENCH", arm)] = cfg
    out = {"fields_compared": R51.FIELDS, "clips": {}}
    ok_all = True
    for name in CLIPS:
        m, _ = B51.load(name)
        res = {}
        for (bench, arm), cfg in runs.items():
            tag = f"{bench}_{arm}"
            if arm == "V3_rejected" and name == "heldout_compilation_560":
                res[tag] = {"status": "NOT_COMPARABLE", "why": "the V4 benchmark scored the "
                            "first 154 s run; V5 onwards use the verified full reprocess"}
                continue
            path = os.path.join(B5.OUT, f"{name}_{bench}_{arm}_resolution.json")
            if not os.path.exists(path):
                res[tag] = {"status": "NO_STORED_RESOLUTION"}
                continue
            stored = json.load(open(path, encoding="utf-8"))
            doc = m.fork(cfg).finalize()
            same = R51.key(doc) == R51.key(stored) and R51.parts(doc) == R51.parts(stored)
            ok_all &= same
            res[tag] = {"status": "IDENTICAL" if same else "DIFFERENT",
                        "stored": os.path.basename(path), "entries": len(doc["track_map"]),
                        "identity_version": doc.get("identity_version")}
            print(name, tag, res[tag]["status"], flush=True)
        out["clips"][name] = res
    out["all_identical"] = ok_all
    out["seconds"] = round(time.time() - t0, 1)
    json.dump(out, open(OUT, "w", encoding="utf-8"), indent=1)
    print("ALL IDENTICAL" if ok_all else "DIFFERENCES FOUND", "->", OUT)


if __name__ == "__main__":
    main()
