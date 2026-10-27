"""
Evidence for the production candidate's amendments: after the V6-P changes to the shared
identity files, EVERY earlier mode must reproduce its stored benchmark resolutions exactly.

    python scripts/player_identity_production_reproduce.py
    python scripts/player_identity_production_reproduce.py --clips video5_s0

Per labelled clip, against the resolutions each phase stored at the time:

    V4BENCH    v3_rejected
    V5BENCH    legacy, V4, V5
    V51BENCH   every V5.1 ablation arm (A_legacy, V4, V5, B-F; E = V5.1 as shipped)
    V6BENCH    A_legacy, V4, V5, A_V5_1 (the provider-free V6 arms)
    V6BENCH    B, C, D, E - attempted; recorded PROVIDER_UNAVAILABLE rather than skipped when
               the embedding or the Ollama OCR server is not reachable, because "we did not
               check" and "it is unchanged" are different claims

Compared: the full track map (track, segment, frame range, player id, canonical state, method,
reason) and the participant set. Writes
outputs/player_identity_benchmark/production_reproduction.json.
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

from src.identity import player_identity as PI                    # noqa: E402


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B51 = _load("player_identity_v5_1_benchmark")
R51 = _load("player_identity_v5_1_reproduce")
B6 = _load("player_identity_v6_benchmark")
B5, HB, CAL = B51.B5, B51.HB, B51.CAL
OUT = os.path.join(B5.OUT, "production_reproduction.json")
CLIPS = R51.CLIPS
PROVIDER_ARMS = ("B", "C", "D", "E")


def runs():
    """(benchmark tag, arm) -> configuration, for every mode that existed before V6-P."""
    raw = HB.raw_section()
    out = {("V5BENCH", "A_legacy"): CAL.deep(raw, {"mode": PI.MODE_LEGACY}),
           ("V5BENCH", "V4"): CAL.deep(raw, {"mode": PI.MODE_CANDIDATE}),
           ("V5BENCH", "V5"): CAL.deep(raw, {"mode": PI.MODE_V5}),
           ("V4BENCH", "V3_rejected"): CAL.deep(raw, {"mode": PI.MODE_V3})}
    for arm, cfg in B51.configs().items():
        out[("V51BENCH", arm)] = cfg
    for arm, cfg in B6.configs().items():
        out[("V6BENCH", arm)] = cfg
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--clips", nargs="*", default=None)
    ap.add_argument("--out", default=OUT)
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    t0 = time.time()
    cfgs = runs()
    prov = B6.providers_status()
    doc = {"schema": "player_identity_production_reproduction/1",
           "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "fields_compared": R51.FIELDS, "providers": prov, "clips": {}}
    ok_all, compared, diffs = True, 0, []
    for name in (a.clips or CLIPS):
        # V6 arms need the V6 keyframe crops on the shared observations, so load as the V6
        # benchmark loads; the earlier arms never read them.
        m, _info = B6.load(name)
        res = {}
        for (bench, arm), cfg in cfgs.items():
            tag = f"{bench}_{arm}"
            if arm == "V3_rejected" and name == "heldout_compilation_560":
                res[tag] = {"status": "NOT_COMPARABLE",
                            "why": "the V4 benchmark scored the first 154 s run; V5 onwards "
                                   "use the verified full reprocess"}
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
                diffs.append(f"{name}/{tag}: {res[tag]['why']}")
                print(f"{name} {tag} ERROR", flush=True)
                continue
            same = (R51.key(got) == R51.key(stored) and
                    R51.parts(got) == R51.parts(stored))
            # An arm whose provider is unavailable cannot be claimed unchanged: it is
            # recorded as unverified, and it does not count towards `all_identical`.
            v6 = (got.get("v5") or {}).get("v6") or {}
            unavailable = (bench == "V6BENCH" and arm in PROVIDER_ARMS and
                           not ((v6.get("jersey") or {}).get("available") or
                                (v6.get("reid") or {}).get("available")))
            if unavailable:
                res[tag] = {"status": "PROVIDER_UNAVAILABLE",
                            "why": ((v6.get("jersey") or {}).get("provider") or {}).get(
                                "reason") or "no provider reachable",
                            "would_have_matched": same}
                print(f"{name} {tag} PROVIDER_UNAVAILABLE", flush=True)
                continue
            compared += 1
            ok_all &= same
            if not same:
                diffs.append(f"{name}/{tag}")
            res[tag] = {"status": "IDENTICAL" if same else "DIFFERENT",
                        "stored": os.path.basename(path),
                        "entries": len(got["track_map"]),
                        "identity_version": got.get("identity_version")}
            print(f"{name} {tag} {res[tag]['status']}", flush=True)
        doc["clips"][name] = res
    doc["all_identical"] = bool(ok_all)
    doc["comparisons"] = compared
    doc["differences"] = diffs
    doc["seconds"] = round(time.time() - t0, 1)
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with io.open(a.out, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1)
    print(("ALL IDENTICAL" if ok_all else f"DIFFERENCES FOUND: {diffs}") +
          f"  ({compared} comparisons) -> " +
          os.path.relpath(a.out, ROOT).replace("\\", "/"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
