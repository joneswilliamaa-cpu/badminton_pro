"""
Evidence for the V5.1 amendments of the V3 / V4 / V5 registrations: after the V5.1 changes to
the shared identity files, every earlier mode must reproduce its stored benchmark resolutions
exactly.

    python scripts/player_identity_v5_1_reproduce.py

For every labelled clip of the V5 benchmark (development, regression, consumed): legacy, V4
(candidate) and V5 against the stored V5-benchmark resolutions; v3_rejected against the stored
V4-benchmark resolution where the perception is the same (the V4 benchmark scored
heldout_compilation_560 on the first, shorter run; V5 on the verified full reprocess).
Compared: the full track map (track, segment range, player id, canonical state, method,
reason) and the participant set. Writes outputs/player_identity_benchmark/
v5_1_reproduction.json.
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


B5 = _load("player_identity_v5_benchmark")
VB, HB, CAL = B5.VB, B5.HB, B5.CAL
OUT = os.path.join(B5.OUT, "v5_1_reproduction.json")
CLIPS = ["upload_85833c4c32", "video5_s0", "upload_acde4ff912", "upload_0e46ae10d1",
         "heldout_compilation_560", "heldout_ashith_1000"]
FIELDS = ("track_id", "segment_id", "start_frame", "end_frame", "player_id",
          "canonical_state", "method", "reason")


def key(doc):
    return [tuple(e.get(k) for k in FIELDS) for e in doc["track_map"]]


def parts(doc):
    return sorted(p["player_id"] for p in PI.Resolution(doc).participants())


def main():
    t0 = time.time()
    raw = HB.raw_section()
    modes = {"A_legacy": ("V5BENCH", CAL.deep(raw, {"mode": PI.MODE_LEGACY})),
             "V4": ("V5BENCH", CAL.deep(raw, {"mode": PI.MODE_CANDIDATE})),
             "V5": ("V5BENCH", CAL.deep(raw, {"mode": PI.MODE_V5})),
             "V3_rejected": ("V4BENCH", CAL.deep(raw, {"mode": PI.MODE_V3}))}
    out = {"fields_compared": FIELDS, "clips": {}}
    ok_all = True
    for name in CLIPS:
        m, _ = VB.load_clip(name)
        res = {}
        for arm, (bench, cfg) in modes.items():
            if arm == "V3_rejected" and name == "heldout_compilation_560":
                res[arm] = {"status": "NOT_COMPARABLE", "why": "the V4 benchmark scored the "
                            "first 154 s run; V5 onwards use the verified full reprocess"}
                continue
            path = os.path.join(B5.OUT, f"{name}_{bench}_{arm}_resolution.json")
            stored = json.load(open(path, encoding="utf-8"))
            doc = m.fork(cfg).finalize()
            same = key(doc) == key(stored) and parts(doc) == parts(stored)
            ok_all &= same
            res[arm] = {"status": "IDENTICAL" if same else "DIFFERENT",
                        "stored": os.path.basename(path), "entries": len(doc["track_map"]),
                        "identity_version": doc.get("identity_version")}
            print(name, arm, res[arm]["status"])
        out["clips"][name] = res
    out["all_identical"] = ok_all
    out["seconds"] = round(time.time() - t0, 1)
    json.dump(out, open(OUT, "w", encoding="utf-8"), indent=1)
    print("ALL IDENTICAL" if ok_all else "DIFFERENCES FOUND", "->", OUT)


if __name__ == "__main__":
    main()
