"""
The production candidate's benchmark and ablation.

    python scripts/player_identity_production_benchmark.py --stage select
    python scripts/player_identity_production_benchmark.py --stage freeze    (refuses)
    python scripts/player_identity_production_benchmark.py --stage final     (refuses)

ARMS (cumulative; A_V5_1 and V6 are the two baselines the candidate must not damage)

    A_V5_1  V5.1 as shipped
    V6      V6 as shipped (both evidence sources off, so == V5.1): the second baseline
    V6_D    V6 with BOTH evidence sources on, benchmark-only - the arm that failed F-V6-1,
            kept so the fix is measured against the failure and not against V5.1 alone
    P0      v6_production with the purity gates ON and both sources off
    P1      P0 + jersey text (benchmark-only provider)
    P2      P1 + identity embedding (benchmark-only provider)
    P3      P2 with purity SPLITTING on - the fragmentation ablation section 8 asks for

WHY V6_D IS IN THE TABLE
    The question this phase has to answer is not "is the candidate better than V5.1" but "does
    the purity gate remove F-V6-1 without removing what V6 bought". Only P1 vs V6_D answers
    that, so both are scored on the same loaded clips.

GATES are declared below, BEFORE any run, and are not edited afterwards. All labels are
MODEL-MADE; `v4_test_compilation_900` (the final test) is never read here.

Metric machinery is the V6 benchmark's, unchanged (`run_labelled` / `run_label_free`), so the
numbers are comparable with the V5.1 and V6 tables rather than a new measurement of the same
thing.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import importlib.util
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity import player_identity as PI                      # noqa: E402
from src.identity import track_purity as TP                         # noqa: E402


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B6 = _load("player_identity_v6_benchmark")
B51, B5, VB, HB, CAL, BENCH = B6.B51, B6.B5, B6.VB, B6.HB, B6.CAL, B6.BENCH
OUT = B5.OUT
SELECTION = os.path.join(OUT, "production_selection.json")
PREREG = os.path.join(OUT, "PRODUCTION_PREREGISTRATION.json")
BENCHMARK_VERSION = "production-benchmark/1"
ROLES, LABELLED, LABEL_FREE = B6.ROLES, B6.LABELLED, B6.LABEL_FREE
REID, JERSEY = B6.REID, B6.JERSEY
F_V5_1_CLIP, NEW_DEV = B6.F_V5_1_CLIP, B6.NEW_DEV
ORDER = ("P0", "P1", "P2", "P3")
BASE, V6BASE, V6FULL = "A_V5_1", "V6", "V6_D"

# The F-V6-1 unit, named so a regression in it cannot pass unnoticed.
F_V6_1 = {"clip": F_V5_1_CLIP, "track_id": 33, "frame": 20770, "chain": "C15.P63"}

GATES = {
    "PG1_F_V6_1_contained":
        f"on {F_V5_1_CLIP} the F-V6-1 chain is NOT confirmed to a player: its purity is not "
        "established, so it may not name a player nor anchor an exclusion",
    "PG2_F_V5_1_not_reintroduced":
        "0 WRONG same-team cross-cut links and 0 cross-cut false merges on both development "
        "clips",
    "PG3_no_cross_team":
        "0 cross-team merges and 0 cross-team WRONG links, every labelled clip",
    "PG4_no_regression_vs_V5_1":
        "every labelled clip: IDF1 >= V5.1 - 0.02, participants <= V5.1, same-team merges <= "
        "V5.1",
    "PG5_no_regression_vs_V6_shipped":
        "every labelled clip: IDF1 >= shipped V6 - 0.02 (the gate that catches damage done by "
        "the purity gates themselves, which are active even with both sources off)",
    "PG6_validation":
        "validation: re-identifications >= V5.1, 0 cut false merges, 0 WRONG links",
    "PG7_regression_clean":
        "regression clips: 0 WRONG links, 0 cross-cut false merges",
    "PG8_fragmentation_acceptable":
        "tracklets <= V5.1 + 5% on every labelled clip (a purity improvement must not shatter "
        "the tracks)",
    "PG9_background_false_players_zero":
        "0 background observations carrying a participant id, every labelled clip",
    "PG10_material_cut_recovery":
        f"{F_V5_1_CLIP} coverage >= V5.1 + 0.10 AND {NEW_DEV} unconfirmed share <= V5.1 - 0.05",
    "PG11_ocr_cost_reduced":
        f"on the development clips the arm's OCR reads <= {V6FULL}'s (the cost rules must "
        "actually reduce cost, not merely be present)",
}


def sha(p):
    with io.open(os.path.join(ROOT, p), "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def configs():
    """Every arm. Declared here so the ablation is a configuration difference, not a code one."""
    raw = HB.raw_section()
    out = {"A_legacy": CAL.deep(raw, {"mode": PI.MODE_LEGACY}),
           "V4": CAL.deep(raw, {"mode": PI.MODE_CANDIDATE}),
           "V5": CAL.deep(raw, {"mode": PI.MODE_V5}),
           BASE: CAL.deep(raw, {"mode": PI.MODE_V51}),
           V6BASE: CAL.deep(raw, {"mode": PI.MODE_V6})}
    ev = {"evaluation_only": True}
    out[V6FULL] = CAL.deep(raw, {"mode": PI.MODE_V6, "v6": dict(
        ev, reid={"enabled": True, "provider": REID},
        jersey={"enabled": True, "provider": JERSEY})})
    arms = {"P0": (False, False, False), "P1": (False, True, False),
            "P2": (True, True, False), "P3": (True, True, True)}
    for arm, (reid, jersey, split) in arms.items():
        out[arm] = CAL.deep(raw, {
            "mode": PI.MODE_V6P,
            "v6": dict(ev, reid={"enabled": reid, "provider": REID if reid else "none"},
                       jersey={"enabled": jersey,
                               "provider": JERSEY if jersey else "none"}),
            "v6_production": {"purity": {"split": split}}})
    return out


def purity_of(doc) -> dict:
    return ((doc.get("v5") or {}).get("purity") or {})


def f_v6_1_state(doc) -> dict:
    """What the candidate did with the chain that broke V6."""
    res = PI.Resolution(doc)
    m = res.entry(F_V6_1["track_id"], F_V6_1["frame"])
    if m is None:
        return {"status": "NO_SEGMENT_AT_THAT_FRAME"}
    pur = (m.get("purity") or {})
    cc = m.get("cross_cut") or {}
    return {"segment_id": m.get("segment_id"), "chain": cc.get("chain"),
            "decision": cc.get("decision"), "player_id": m.get("player_id"),
            "canonical_state": m.get("canonical_state"),
            "purity_state": (pur.get("chain") or {}).get("purity_state"),
            "purity_score": (pur.get("chain") or {}).get("purity_score"),
            "privileges": pur.get("privileges"),
            "confirmed_to_a_player": bool(m.get("player_id")) and
            m.get("canonical_state") == PI.CONFIRMED_PLAYER}


def run_labelled(name, cfgs):
    """The V6 benchmark's scoring, plus the purity record and the F-V6-1 verdict."""
    out = B6.run_labelled(name, cfgs)
    # re-read each stored resolution the V6 scorer just wrote, for the extra fields
    for arm in cfgs:
        path = os.path.join(OUT, f"{name}_V6BENCH_{arm}_resolution.json")
        if not os.path.exists(path):
            continue
        with io.open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        r = out["results"][arm]
        r["purity"] = purity_of(doc)
        r["tracklets"] = doc["stats"]["tracklets"]
        r["tracks_split_for_purity"] = doc["stats"]["tracks_split_for_purity"]
        r["uncertainty_rate"] = doc["stats"].get("uncertainty_rate")
        r["production"] = ((doc.get("v5") or {}).get("v6_production") or {})
        if name == F_V6_1["clip"]:
            r["f_v6_1"] = f_v6_1_state(doc)
        # the resolutions of this phase are kept under their own name
        with io.open(os.path.join(OUT, f"{name}_PRODBENCH_{arm}_resolution.json"), "w",
                     encoding="utf-8") as fh:
            json.dump(doc, fh, indent=1, default=str)
    return out


def gates(res, arm) -> dict:
    """Every gate, evaluated from the stored results. `why` carries the failing evidence."""
    why = collections.defaultdict(list)
    for name, c in res["clips"].items():
        if c["role"] == "LABEL_FREE":
            continue
        r = c["results"][arm]
        b = c["results"][BASE]
        v6 = c["results"][V6BASE]
        lk = r.get("links") or {}
        nw = (lk.get("verdicts") or {}).get("WRONG", 0)
        if c["role"] == "DEVELOPMENT" and (lk.get("wrong_same_team") or
                                           r.get("cross_cut_false_merges")):
            why["PG2_F_V5_1_not_reintroduced"].append(
                f"{name}: {lk.get('wrong_same_team')} wrong same-team links, "
                f"{r.get('cross_cut_false_merges')} cut false merges")
        if r.get("cross_team_merges") or lk.get("wrong_cross_team"):
            why["PG3_no_cross_team"].append(name)
        if (r.get("IDF1") or 0) < (b.get("IDF1") or 0) - 0.02 or \
                r["predicted_participants"] > b["predicted_participants"] or \
                (r.get("same_team_merges") or 0) > (b.get("same_team_merges") or 0):
            why["PG4_no_regression_vs_V5_1"].append(
                f"{name}: IDF1 {r.get('IDF1')} vs {b.get('IDF1')}, parts "
                f"{r['predicted_participants']} vs {b['predicted_participants']}, team merges "
                f"{r.get('same_team_merges')} vs {b.get('same_team_merges')}")
        if (r.get("IDF1") or 0) < (v6.get("IDF1") or 0) - 0.02:
            why["PG5_no_regression_vs_V6_shipped"].append(
                f"{name}: IDF1 {r.get('IDF1')} vs shipped V6 {v6.get('IDF1')}")
        if c["role"] == "VALIDATION" and (
                (r.get("successful_reidentifications") or 0) <
                (b.get("successful_reidentifications") or 0) or
                r.get("cross_cut_false_merges") or nw):
            why["PG6_validation"].append(name)
        if c["role"] == "REGRESSION" and (nw or r.get("cross_cut_false_merges")):
            why["PG7_regression_clean"].append(name)
        if (r.get("tracklets") or 0) > (b.get("tracklets") or 0) * 1.05:
            why["PG8_fragmentation_acceptable"].append(
                f"{name}: {r.get('tracklets')} tracklets vs V5.1 {b.get('tracklets')}")
        if r.get("background_fp_observations"):
            why["PG9_background_false_players_zero"].append(
                f"{name}: {r.get('background_fp_observations')}")
        if c["role"] == "DEVELOPMENT":
            mine = ((r.get("v6") or {}).get("jersey") or {}).get("ocr_reads")
            full = ((c["results"][V6FULL].get("v6") or {}).get("jersey") or {}).get(
                "ocr_reads")
            if mine is not None and full is not None and mine > full:
                why["PG11_ocr_cost_reduced"].append(f"{name}: {mine} reads vs {full}")
    # ---- PG1: the F-V6-1 chain
    comp = res["clips"].get(F_V5_1_CLIP, {}).get("results", {})
    f = (comp.get(arm) or {}).get("f_v6_1") or {}
    if not f:
        why["PG1_F_V6_1_contained"].append("not measured")
    elif f.get("confirmed_to_a_player"):
        why["PG1_F_V6_1_contained"].append(
            f"confirmed to {f.get('player_id')} with purity {f.get('purity_state')}")
    elif (f.get("privileges") or {}).get("may_name_player"):
        why["PG1_F_V6_1_contained"].append("may still name a player")
    # ---- PG10: material cut recovery
    nd = res["clips"].get(NEW_DEV, {}).get("results", {})
    if not comp or not nd or arm not in comp or arm not in nd:
        why["PG10_material_cut_recovery"].append("not measured")
    else:
        cov, cov_b = comp[arm].get("coverage") or 0.0, comp[BASE].get("coverage") or 0.0
        un = nd[arm].get("unconfirmed_share")
        un_b = nd[BASE].get("unconfirmed_share")
        if cov < cov_b + 0.10:
            why["PG10_material_cut_recovery"].append(
                f"{F_V5_1_CLIP} coverage {cov} vs V5.1 {cov_b} (+0.10 required)")
        if un is not None and un_b is not None and un > un_b - 0.05:
            why["PG10_material_cut_recovery"].append(
                f"{NEW_DEV} unconfirmed {un} vs V5.1 {un_b} (-0.05 required)")
    return {g: {"status": "PASS" if not why.get(g) else "FAIL", "criterion": GATES[g],
                "why": why.get(g) or None} for g in GATES}


def stage_select(cfgs):
    res = {"schema": "player_identity_production_selection/1",
           "benchmark_version": BENCHMARK_VERSION,
           "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "labels": "MODEL_MADE",
           "final_test": "v4_test_compilation_900 NOT read",
           "arms": {a: "see configs()" for a in cfgs},
           "declared_gates": GATES,
           "providers": B6.providers_status(),
           "purity_thresholds": TP.validate(
               PI.DEFAULTS["v6_production"]["purity"]),
           "hashes": {f: sha(f) for f in (
               "src/identity/player_identity.py",
               "src/identity/player_identity_production.py",
               "src/identity/track_purity.py",
               "src/identity/player_identity_v6.py",
               "config/player_identity.yaml",
               "scripts/player_identity_production_benchmark.py")},
           "clips": {}}
    for name in LABELLED:
        print(f"-- {name} ({ROLES[name]})", flush=True)
        res["clips"][name] = run_labelled(name, cfgs)
    for name in LABEL_FREE:
        print(f"-- {name} ({ROLES[name]}) label-free", flush=True)
        res["clips"][name] = B6.run_label_free(name, cfgs)
    res["gates"] = {a: gates(res, a) for a in ORDER}
    adm = [a for a in ORDER
           if all(v["status"] == "PASS" for v in res["gates"][a].values())]
    approved = all(p.get("approved_for_identity") for p in res["providers"].values())
    res["selection"] = {
        "rule": "the simplest admissible arm in the order P0, P1, P2, P3",
        "admissible": adm, "selected": adm[0] if adm else None,
        "status": ("NO_ADMISSIBLE_ARM" if not adm else
                   "SELECTED" if approved or adm[0] == "P0" else
                   "PENDING_OWNER_APPROVAL"),
        "note": ("P0 uses no new model, so it needs no model approval; P1-P3 do and cannot "
                 "be selected while nothing is approved"),
    }
    for arm in ORDER:
        print("GATES", arm, {k: v["status"] for k, v in res["gates"][arm].items()},
              flush=True)
    print("SELECTION", res["selection"])
    with io.open(SELECTION, "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1, default=str)
    print("written", os.path.relpath(SELECTION, ROOT).replace("\\", "/"))


def stage_freeze():
    with io.open(SELECTION, encoding="utf-8") as fh:
        sel = json.load(fh)
    st = sel["selection"]["status"]
    if st != "SELECTED":
        raise SystemExit(f"REFUSED: selection status {st}")
    fz, why = B5.human_gt_frozen()
    if fz is None:
        raise SystemExit(f"REFUSED: freezing needs the human ground truth: {why}")
    raise SystemExit("REFUSED: freezing also needs the shipped configuration to equal the "
                     "selected arm and two scoped human reviewers")


def stage_final(cfgs):
    if not os.path.exists(PREREG):
        raise SystemExit("REFUSED: the candidate is not frozen (run --stage freeze first)")
    fz, why = B5.human_gt_frozen()
    if fz is None:
        raise SystemExit(f"REFUSED: the final test needs the human ground truth: {why}")
    raise SystemExit("REFUSED: not reachable in this state")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--stage", choices=("select", "freeze", "final"), required=True)
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    HB.check_gt_frozen()
    cfgs = configs()
    {"select": lambda: stage_select(cfgs), "freeze": stage_freeze,
     "final": lambda: stage_final(cfgs)}[a.stage]()


if __name__ == "__main__":
    main()
