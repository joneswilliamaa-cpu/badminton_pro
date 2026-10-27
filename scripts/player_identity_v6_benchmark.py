"""
Identity V6 benchmark: legacy / V4 / V5 / V5.1 and the V6 ablation (brief section 29), with the
camera-cut and same-kit metrics of sections 33-34.

    python scripts/player_identity_v6_benchmark.py --stage select
    python scripts/player_identity_v6_benchmark.py --stage freeze      # admissible + approved only
    python scripts/player_identity_v6_benchmark.py --stage final       # human GT only, once

ROLES as V5.1 (development: upload_85833c4c32, heldout_compilation_560; validation:
heldout_ashith_1000; regression: video5_s0, upload_acde4ff912, upload_0e46ae10d1; label-free:
the new development / validation segments; FINAL TEST v4_test_compilation_900 never read here).

ARMS (cumulative on the shipped V5.1)
    A  V5.1 (baseline)
    B  A + identity embedding  (person_detector_dinov2_backbone - benchmark-only candidate)
    C  A + jersey text         (qwen3_vl_8b_ollama - benchmark-only candidate)
    D  A + embedding + jersey
    E  D + adaptive body crops
B-E run with `v6.evaluation_only: true`: the providers are LICENCE_VERIFIED_NOT_APPROVED. No arm
that uses an unapproved provider can be frozen (gate DG7).

DEVELOPMENT / VALIDATION GATES (pre-declared). An arm is ADMISSIBLE when DG1-DG6 hold:
    DG1 F-V5-1 not reintroduced: 0 WRONG same-team cross-cut links (founder judge) and 0
        cross-cut false merges on both development clips
    DG2 0 cross-team merges and 0 cross-team WRONG links on every labelled clip
    DG3 no regression vs V5.1 on any labelled clip: IDF1 >= V5.1 - 0.02, participants <= V5.1,
        same-team merges <= V5.1
    DG4 validation: re-identifications >= V5.1's, 0 cross-cut false merges, 0 WRONG links
    DG5 regression clips: 0 WRONG links, 0 cross-cut false merges
    DG6 material cut recovery over V5.1: F-V5-1 clip coverage >= V5.1 + 0.10 AND new development
        segment unconfirmed share <= V5.1 - 0.05
    DG7 (freeze only) every provider of the arm is APPROVED in its registry
SELECTION: the simplest admissible arm in the order B, C, D, E. Admissible but unapproved:
PENDING_OWNER_APPROVAL (not frozen).
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import importlib.util
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity import player_identity as PI                    # noqa: E402
from src.identity import player_identity_io as IO                 # noqa: E402
from src.identity import player_identity_v6_crops as CR           # noqa: E402
from src.identity import player_identity_v6_evidence as EV        # noqa: E402


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B51 = _load("player_identity_v5_1_benchmark")
CAL51 = B51.CAL51
B5, VB, HB, CAL, BENCH = B51.B5, B51.VB, B51.HB, B51.CAL, B51.BENCH
OUT = B5.OUT
SELECTION = os.path.join(OUT, "v6_selection.json")
PREREG = os.path.join(OUT, "V6_PREREGISTRATION.json")
BENCHMARK_VERSION = "v6-benchmark/1"
ROLES = B51.ROLES
LABELLED, LABEL_FREE = B51.LABELLED, B51.LABEL_FREE
ORDER = ("B", "C", "D", "E")
REID, JERSEY = "person_detector_dinov2_backbone", "qwen3_vl_8b_ollama"
F_V5_1_CLIP, NEW_DEV = "heldout_compilation_560", "v4_dev_compilation_120"
DEV_GATES = {
    "DG1_F_V5_1_not_reintroduced": "0 WRONG same-team cross-cut links and 0 cross-cut false "
                                   "merges on both development clips",
    "DG2_no_cross_team": "0 cross-team merges and 0 cross-team WRONG links, every labelled clip",
    "DG3_no_regression_vs_V5_1": "every labelled clip: IDF1 >= V5.1 - 0.02, participants <= "
                                 "V5.1, same-team merges <= V5.1",
    "DG4_validation": "validation: re-identifications >= V5.1, 0 cut false merges, 0 WRONG",
    "DG5_regression_clean": "regression clips: 0 WRONG links, 0 cross-cut false merges",
    "DG6_material_cut_recovery": f"{F_V5_1_CLIP} coverage >= V5.1 + 0.10 AND {NEW_DEV} "
                                 "unconfirmed share <= V5.1 - 0.05",
}


def sha(p):
    return hashlib.sha256(open(os.path.join(ROOT, p), "rb").read()).hexdigest()


def configs():
    raw = HB.raw_section()
    out = {"A_legacy": CAL.deep(raw, {"mode": PI.MODE_LEGACY}),
           "V4": CAL.deep(raw, {"mode": PI.MODE_CANDIDATE}),
           "V5": CAL.deep(raw, {"mode": PI.MODE_V5}),
           "A_V5_1": CAL.deep(raw, {"mode": PI.MODE_V51})}
    arms = {"B": (True, False, False), "C": (False, True, False), "D": (True, True, False),
            "E": (True, True, True)}
    for arm, (reid, jersey, crops) in arms.items():
        out[arm] = CAL.deep(raw, {"mode": PI.MODE_V6,
                                  "v5_1": {"body_crops": {"adaptive_selection": crops}},
                                  "v6": {"evaluation_only": True,
                                         "reid": {"enabled": reid,
                                                  "provider": REID if reid else "none"},
                                         "jersey": {"enabled": jersey,
                                                    "provider": JERSEY if jersey else "none"}}})
    return out


def providers_status():
    out = {}
    for kind, name, reg, key in (("reid", REID, EV.REID_REGISTRY, "models"),
                                 ("jersey", JERSEY, EV.JERSEY_REGISTRY, "providers")):
        e = EV._entry(EV.load_registry(reg), key, name)
        out[kind] = {"name": name, "approval": (e or {}).get("approval"),
                     "approved_for_identity": EV.usable(e, "identity")[0] if e else False}
    return out


def load(name):
    """The clip once: V5's crops, V5.1's partial crops, V6 keyframes with the candidate
    embedding on obs.v6_reid (forks share them; non-V6 arms never read them)."""
    m, info = VB.load_clip(name)
    video = B51.video_of(name)
    info["partial_crops"] = {k: v for k, v in IO.add_partial_crops(m, video).items()
                             if k != "body_cfg"}
    reid = EV.make_reid_v6(REID, purpose="benchmark")
    info["v6_crops"] = CR.collect_identity_crops(m, video, PI.DEFAULTS["v6"]["crops"],
                                                 reid=reid)
    info["reid_status"] = reid.model_info()
    return m, info


def same_kit_metrics(doc, m, tab, gt, r, links):
    """Section 34: identity metrics over the labelled observations of players who HAVE a
    labelled teammate (same team = same kit in these clips), plus teammate swaps (WRONG
    same-team cross-cut links, founder judge) and same-team merges."""
    team_n = collections.Counter(v.get("team") for p, v in gt["persons"].items()
                                 if v.get("team"))
    sub = {k: v for k, v in tab.items() if v[2] == "PERSON" and v[3] == "PLAYER" and
           v[1] and team_n.get(v[1], 0) >= 2}
    out = {"observations": len(sub), "teammate_swaps": (links or {}).get("wrong_same_team"),
           "same_team_merges": r.get("same_team_merges")}
    if sub:
        pred = BENCH.predictions_from_doc(doc, m)[0]
        g = BENCH.metrics(pred, sub, gt)
        out.update({k: g.get(k) for k in ("IDF1", "IDP", "IDR", "coverage", "false_merges",
                                          "false_splits")})
    return out


def run_labelled(name, cfgs):
    meta = B5.CLIPS[name]
    m, info = load(name)
    gt = json.load(open(os.path.join(B5.GT_DIR, meta["gt"]), encoding="utf-8"))
    tab = BENCH.gt_table(gt, m)
    teams = {p: v.get("team") for p, v in gt["persons"].items()}
    events = B5.cut_events(m)
    labelled = {k: v for k, v in tab.items() if v[2] == "PERSON" and v[3] == "PLAYER"}
    cuts = sorted(e["frame"] for e in events)
    out = {"role": ROLES[name], "load": info, "camera_cuts": len(events), "results": {}}
    for arm, cfg in cfgs.items():
        t0 = time.perf_counter()
        doc = m.fork(cfg).finalize()
        dt = time.perf_counter() - t0
        r = VB.score(doc, m, gt, meta["format"], dt)
        r.update(B5.cross_cut_metrics(doc, m, tab, events, gt))
        if cuts:
            res = PI.Resolution(doc)
            post = {k: v for k, v in labelled.items() if k[0] >= cuts[0]}
            pred = {k: res.player_id(k[1], k[0]) for k in post}
            g = dict(BENCH.metrics(pred, post, gt, None, None))
            r.update(cross_cut_precision=g.get("IDP"), cross_cut_recall=g.get("IDR"),
                     cross_cut_coverage=g.get("coverage"))
        r["v5_decisions"] = doc["stats"].get("v5_decisions")
        r["v6"] = (doc.get("v5") or {}).get("v6")
        r["v5_timing"] = (doc.get("v5") or {}).get("timing")
        if doc.get("v5"):
            j = CAL51.judge(doc, m, tab, teams)
            r["links"] = {"verdicts": dict(collections.Counter(x["verdict"] for x in j)),
                          "wrong_same_team": sum(1 for x in j if x["relation"] == "SAME_TEAM"),
                          "wrong_cross_team": sum(1 for x in j if x["relation"] == "CROSS_TEAM"),
                          "judged": j}
        r["same_kit"] = same_kit_metrics(doc, m, tab, gt, r, r.get("links"))
        out["results"][arm] = r
        json.dump(doc, open(os.path.join(OUT, f"{name}_V6BENCH_{arm}_resolution.json"), "w"),
                  indent=1, default=str)
        lk = (r.get("links") or {}).get("verdicts")
        print("   %-8s IDF1=%s IDP=%s IDR=%s cov=%s merges=%s(team %s/cross %s) sw=%s frag=%s "
              "parts=%s reid=%s/%s ccfm=%s links=%s ocr=%s" % (
                  arm, r.get("IDF1"), r.get("IDP"), r.get("IDR"), r.get("coverage"),
                  r.get("false_merges"), r.get("same_team_merges"), r.get("cross_team_merges"),
                  r.get("id_switches"), r.get("fragmentation"),
                  r.get("predicted_participants"), r.get("successful_reidentifications"),
                  r.get("returning_with_prior_id"), r.get("cross_cut_false_merges"), lk,
                  ((r.get("v6") or {}).get("jersey") or {}).get("ocr_reads")), flush=True)
    return out


def run_label_free(name, cfgs):
    meta = B5.CLIPS[name]
    m, info = load(name)
    events = B5.cut_events(m)
    out = {"role": ROLES[name], "load": info, "results": {}}
    for arm, cfg in cfgs.items():
        doc = m.fork(cfg).finalize()
        r = B5.label_free_v5(doc, m, meta["format"], events)
        r["v6"] = (doc.get("v5") or {}).get("v6")
        out["results"][arm] = r
        print("   %-8s unconfirmed=%s participants=%s ocr=%s" % (
            arm, r.get("unconfirmed_share"), r.get("participants"),
            ((r.get("v6") or {}).get("jersey") or {}).get("ocr_reads")), flush=True)
    return out


def dev_gates(res, arm):
    why = collections.defaultdict(list)
    base = "A_V5_1"
    for name, c in res["clips"].items():
        if c["role"] == "LABEL_FREE":
            continue
        r, b = c["results"][arm], c["results"][base]
        lk = r.get("links") or {}
        nw = (lk.get("verdicts") or {}).get("WRONG", 0)
        if c["role"] == "DEVELOPMENT" and (lk.get("wrong_same_team") or
                                           r.get("cross_cut_false_merges")):
            why["DG1_F_V5_1_not_reintroduced"].append(
                f"{name}: {lk.get('wrong_same_team')} wrong same-team links, "
                f"{r.get('cross_cut_false_merges')} cut false merges")
        if r.get("cross_team_merges") or lk.get("wrong_cross_team"):
            why["DG2_no_cross_team"].append(name)
        if (r.get("IDF1") or 0) < (b.get("IDF1") or 0) - 0.02 or \
                r["predicted_participants"] > b["predicted_participants"] or \
                (r.get("same_team_merges") or 0) > (b.get("same_team_merges") or 0):
            why["DG3_no_regression_vs_V5_1"].append(
                f"{name}: IDF1 {r.get('IDF1')} vs {b.get('IDF1')}, parts "
                f"{r['predicted_participants']} vs {b['predicted_participants']}, team merges "
                f"{r.get('same_team_merges')} vs {b.get('same_team_merges')}")
        if c["role"] == "VALIDATION" and (
                (r.get("successful_reidentifications") or 0) <
                (b.get("successful_reidentifications") or 0) or
                r.get("cross_cut_false_merges") or nw):
            why["DG4_validation"].append(name)
        if c["role"] == "REGRESSION" and (nw or r.get("cross_cut_false_merges")):
            why["DG5_regression_clean"].append(name)
    comp = res["clips"].get(F_V5_1_CLIP, {}).get("results", {})
    nd = res["clips"].get(NEW_DEV, {}).get("results", {})
    if not comp or not nd or \
            (comp[arm].get("coverage") or 0) < (comp[base].get("coverage") or 0) + 0.10 or \
            (nd[arm].get("unconfirmed_share") or 1) > (nd[base].get("unconfirmed_share") or 1) \
            - 0.05:
        why["DG6_material_cut_recovery"].append(
            f"coverage {comp.get(arm, {}).get('coverage')} vs V5.1 "
            f"{comp.get(base, {}).get('coverage')}; new-dev unconfirmed "
            f"{nd.get(arm, {}).get('unconfirmed_share')} vs V5.1 "
            f"{nd.get(base, {}).get('unconfirmed_share')}")
    return {k: {"status": "FAIL" if why.get(k) else "PASS", "why": why.get(k) or []}
            for k in DEV_GATES}


def stage_select(cfgs):
    res = {"stage": "select", "benchmark_version": BENCHMARK_VERSION, "roles": ROLES,
           "providers": providers_status(),
           "configs": {k: v.get("v6") for k, v in cfgs.items()}, "clips": {}}
    for name in LABELLED:
        print(name, ROLES[name], flush=True)
        res["clips"][name] = run_labelled(name, cfgs)
    for name in LABEL_FREE:
        print(name, ROLES[name], flush=True)
        res["clips"][name] = run_label_free(name, cfgs)
    res["gates"] = {arm: dev_gates(res, arm) for arm in ORDER}
    adm = [a for a in ORDER if all(g["status"] == "PASS" for g in res["gates"][a].values())]
    approved = all(p["approved_for_identity"] for p in res["providers"].values())
    res["selection"] = {"rule": "the simplest admissible arm in the order B, C, D, E",
                        "admissible": adm, "selected": adm[0] if adm else None,
                        "status": ("NO_ADMISSIBLE_ARM" if not adm else
                                   "SELECTED" if approved else "PENDING_OWNER_APPROVAL")}
    for arm in ORDER:
        print("GATES", arm, {k: v["status"] for k, v in res["gates"][arm].items()})
    print("SELECTION", res["selection"])
    json.dump(res, open(SELECTION, "w", encoding="utf-8"), indent=1, default=str)
    print("written", SELECTION)


def stage_freeze():
    sel = json.load(open(SELECTION, encoding="utf-8"))
    if sel["selection"]["status"] != "SELECTED":
        raise SystemExit(f"REFUSED: selection status {sel['selection']['status']} (an arm must "
                         "be admissible AND use only owner-approved providers)")
    raise SystemExit("REFUSED: freezing V6 needs a shipped configuration equal to the selected "
                     "arm with approved providers - not reachable while nothing is approved")


def stage_final(cfgs):
    if not os.path.exists(PREREG):
        raise SystemExit("REFUSED: V6 is not frozen (run --stage freeze first)")
    fz, why = B5.human_gt_frozen()
    if fz is None:
        raise SystemExit(f"REFUSED: the final test needs the human ground truth: {why}")
    raise SystemExit("REFUSED: not reachable in this state")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=("select", "freeze", "final"), required=True)
    a = ap.parse_args()
    HB.check_gt_frozen()
    cfgs = configs()
    {"select": lambda: stage_select(cfgs), "freeze": stage_freeze,
     "final": lambda: stage_final(cfgs)}[a.stage]()


if __name__ == "__main__":
    main()
