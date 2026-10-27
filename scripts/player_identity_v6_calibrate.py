"""
DEVELOPMENT-ONLY calibration of the V6 jersey thresholds.

    python scripts/player_identity_v6_calibrate.py [--provider qwen3_vl_8b_ollama]

DATA: the unit-level reads of scripts/player_identity_v6_jersey_benchmark.py on the two
DEVELOPMENT clips only (upload_85833c4c32, heldout_compilation_560): per person-scene unit, the
reads of its 3 best keyframes. Validation and regression units are reported, never fitted.

RULES (pre-declared; same thresholds for clustering reads and for chain-vs-player matching)
    match_similarity = cluster_similarity   the SMALLEST value in {0.60, 0.65, ..., 0.90} at which
                     no development unit consensus (min_reads 2, min_agreement 0.66) names ANOTHER
                     labelled player of its clip (false recognition 0); fewer false recognitions
                     cannot be bought with a lower bar
    mismatch_similarity  the LARGEST value in {0.30, 0.35, ..., match - 0.10} at which no
                     development unit consensus of a person with a known printed name falls at or
                     below it against that own name (a correct read is never called a mismatch)
    DECLARED   min_reads 2, min_agreement 0.66, max_reads_per_chain 4, name_weight 2.0
Writes outputs/player_identity_benchmark/v6_dev_selection.json; it never writes the
configuration and fails if the configuration disagrees with the rule.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity import player_identity as PI                    # noqa: E402
from src.identity import player_identity_v6_evidence as EV        # noqa: E402

B = os.path.join(ROOT, "outputs", "player_identity_benchmark")
DEV = ("upload_85833c4c32", "heldout_compilation_560")
PRINTED = None


def units_of(bench, provider):
    p = (bench.get("providers") or {}).get(provider)
    if not p:
        raise SystemExit(f"no {provider} results in v6_jersey_benchmark.json")
    return p["units"]


def evaluate(units, printed, match, clips):
    cfg = {"cluster_similarity": match, "min_reads": 2, "min_agreement": 0.66}
    fr, correct, measured, own_sims = 0, 0, 0, []
    for key, u in units.items():
        clip, person, _ = key.split("|")
        if clip not in clips:
            continue
        reads = [{"state": EV.MEASURED, "name": n, "number": None} if n else
                 {"state": EV.NOT_DETECTED, "name": None, "number": None} for n in u["reads"]]
        c = EV.jersey_consensus(reads, cfg)
        if c["state"] != EV.MEASURED:
            continue
        measured += 1
        names = printed.get(clip, {})
        others = [v for pp, v in names.items() if pp != person]
        if any((EV.name_similarity(c["name"], o) or 0) >= match for o in others):
            fr += 1
        own = names.get(person)
        if own:
            s = EV.name_similarity(c["name"], own) or 0
            own_sims.append(s)
            correct += s >= match
    return {"measured_units": measured, "false_recognitions": fr, "correct": correct,
            "own_similarities": sorted(round(x, 3) for x in own_sims)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default="qwen3_vl_8b_ollama")
    a = ap.parse_args()
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "c", os.path.join(ROOT, "scripts", "player_identity_v6_common.py"))
    c = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(c)
    printed = c.PRINTED_NAMES
    bench = json.load(open(os.path.join(B, "v6_jersey_benchmark.json"), encoding="utf-8"))
    units = units_of(bench, a.provider)
    grid = [round(0.60 + 0.05 * i, 2) for i in range(7)]
    rows = {m: evaluate(units, printed, m, DEV) for m in grid}
    ok = [m for m in grid if rows[m]["false_recognitions"] == 0]
    match = min(ok) if ok else None
    mism = None
    if match is not None:
        own = rows[match]["own_similarities"]
        cand = [round(0.30 + 0.05 * i, 2) for i in range(20)
                if 0.30 + 0.05 * i <= match - 0.10 + 1e-9]
        good = [x for x in cand if all(s > x for s in own)]
        mism = max(good) if good else None
    cfg = PI.merge_config({"mode": "v6"})["v6"]["jersey"]
    rule = {"match_similarity": match, "cluster_similarity": match,
            "mismatch_similarity": mism}
    conf = {"match_similarity": cfg["match_similarity"],
            "cluster_similarity": cfg["consensus"]["cluster_similarity"],
            "mismatch_similarity": cfg["mismatch_similarity"]}
    # a false recognition present at EVERY grid value is threshold-independent: no bar removes
    # it, and the rule then yields no value. The configuration keeps its declared (a priori)
    # values and the status says so - the rule is never relaxed to produce a number.
    always = None
    if match is None:
        always = [k for k, u in units_of(bench, a.provider).items()
                  if k.split("|")[0] in DEV and u["verdict"] == "FALSE_RECOGNITION"]
    status = ("CALIBRATED" if match is not None and rule == conf else
              "RULE_UNSATISFIABLE_DECLARED_VALUES_KEPT" if match is None else
              "CONFIG_DISAGREES_WITH_RULE")
    out = {"rules": __doc__.split("RULES")[1].split("Writes")[0].strip(),
           "provider": a.provider, "development_clips": list(DEV), "labels": "MODEL_MADE",
           "status": status, "threshold_independent_false_recognitions": always,
           "grid": rows, "rule_values": rule, "config_values": conf,
           "matches": rule == conf,
           "validation_report": {m: evaluate(units, printed, m,
                                             ("heldout_ashith_1000", "video5_s0",
                                              "upload_acde4ff912", "upload_0e46ae10d1"))
                                 for m in grid}}
    json.dump(out, open(os.path.join(B, "v6_dev_selection.json"), "w", encoding="utf-8"),
              indent=1)
    print(json.dumps({k: out[k] for k in ("status", "threshold_independent_false_recognitions",
                                          "rule_values", "config_values")}, indent=1))
    for m in grid:
        print(m, rows[m])
    if status == "CONFIG_DISAGREES_WITH_RULE":
        raise SystemExit("the rule gives other values than the configuration: update "
                         "player_identity.py DEFAULTS[v6] and config/player_identity.yaml")


if __name__ == "__main__":
    main()
