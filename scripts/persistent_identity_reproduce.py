"""
Evidence for the persistent-identity amendments: after the `persistent` changes to the shared
identity files, EVERY earlier mode must reproduce its stored benchmark resolutions exactly -
including every V6-P arm.

    python scripts/persistent_identity_reproduce.py [--clips video5_s0 ...]

The modes and stored resolutions of `player_identity_production_reproduce.py` (V3, legacy, V4,
V5, every V5.1 arm, every V6 arm), PLUS every V6-P arm against the resolutions the V6-P
benchmark stored (`*_PRODBENCH_*`). An arm whose model provider is not reachable is recorded
PROVIDER_UNAVAILABLE and does not count as reproduced. Writes
outputs/player_identity_benchmark/persistent_reproduction.json (the V6-P evidence file
`production_reproduction.json` is not touched).
"""
from __future__ import annotations

import argparse
import importlib.util
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


R = _load("player_identity_production_reproduce")
PB = _load("player_identity_production_benchmark")
B5, B6, R51 = R.B5, R.B6, R.R51
OUT = os.path.join(B5.OUT, "persistent_reproduction.json")
SHARED = ("src/identity/player_identity.py", "config/player_identity.yaml",
          "src/components/player_identity.py", "src/identity/player_identity_io.py",
          "src/identity/player_identity_overlay.py")


def _sha(rel):
    import hashlib
    with open(os.path.join(ROOT, rel), "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()
PROVIDER_ARMS = {("V6BENCH", a) for a in ("B", "C", "D", "E")} | \
    {("PRODBENCH", a) for a in ("P1", "P2", "P3", "V6_D")}


def runs():
    out = dict(R.runs())
    for arm, cfg in PB.configs().items():
        out[("PRODBENCH", arm)] = cfg
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--clips", nargs="*", default=None)
    ap.add_argument("--out", default=OUT)
    a = ap.parse_args(argv)
    t0 = time.time()
    cfgs = runs()
    doc = {"schema": "persistent_identity_reproduction/1",
           "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "fields_compared": R51.FIELDS, "providers": B6.providers_status(), "clips": {}}
    ok_all, compared, diffs, unverified = True, 0, [], 0
    for name in (a.clips or R.CLIPS):
        m, _info = B6.load(name)
        res = {}
        for (bench, arm), cfg in cfgs.items():
            tag = f"{bench}_{arm}"
            if arm == "V3_rejected" and name == "heldout_compilation_560":
                res[tag] = {"status": "NOT_COMPARABLE", "why": "the V4 benchmark scored the "
                            "first 154 s run; V5 onwards use the verified full reprocess"}
                continue
            path = os.path.join(B5.OUT, f"{name}_{bench}_{arm}_resolution.json")
            if not os.path.exists(path):
                res[tag] = {"status": "NO_STORED_RESOLUTION"}
                continue
            with io.open(path, encoding="utf-8") as fh:
                stored = json.load(fh)
            try:
                got = m.fork(cfg).finalize()
            except Exception as exc:                                   # noqa: BLE001
                res[tag] = {"status": "ERROR", "why": f"{type(exc).__name__}: {exc}"[:200]}
                ok_all = False
                diffs.append(f"{name}/{tag}")
                continue
            same = (R51.key(got) == R51.key(stored) and R51.parts(got) == R51.parts(stored))
            v6 = (got.get("v5") or {}).get("v6") or {}
            if (bench, arm) in PROVIDER_ARMS and not (
                    (v6.get("jersey") or {}).get("available") or
                    (v6.get("reid") or {}).get("available")):
                res[tag] = {"status": "PROVIDER_UNAVAILABLE", "would_have_matched": same}
                unverified += 1
                continue
            compared += 1
            ok_all &= same
            if not same:
                diffs.append(f"{name}/{tag}")
            res[tag] = {"status": "IDENTICAL" if same else "DIFFERENT",
                        "stored": os.path.basename(path), "entries": len(got["track_map"]),
                        "identity_version": got.get("identity_version")}
            print(f"{name} {tag} {res[tag]['status']}", flush=True)
        doc["clips"][name] = res
    doc.update(all_identical=bool(ok_all), comparisons=compared, differences=diffs,
               provider_unavailable=unverified, seconds=round(time.time() - t0, 1),
               # the files this evidence is evidence FOR: an amendment for any other hash is
               # refused by persistent_identity_amend.py
               file_hashes={f: _sha(f) for f in SHARED})
    with io.open(a.out, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1)
    print(("ALL IDENTICAL" if ok_all else f"DIFFERENCES FOUND: {diffs}") +
          f"  ({compared} comparisons, {unverified} provider-unavailable)")
    return 0 if ok_all else 1


if __name__ == "__main__":
    raise SystemExit(main())
