"""
Identity V5.1 benchmark: legacy / V4 / V5 / the V5.1 ablation arms B-F (G = + ReID only if an
approved person-ReID model exists), on development, validation and regression clips, plus
label-free diagnostics on the new footage.

    python scripts/player_identity_v5_1_benchmark.py --stage select      # all arms, gates, choice
    python scripts/player_identity_v5_1_benchmark.py --stage freeze      # hash-register V5.1
    python scripts/player_identity_v5_1_benchmark.py --stage final       # human GT only, once

ROLES (V5.1)
    DEVELOPMENT   upload_85833c4c32, heldout_compilation_560 (the F-V5-1 clip; consumed by
                  V3/V4/V5, so no V5.1 number on it is held-out evidence)
    VALIDATION    heldout_ashith_1000 (consumed by V5 once; no V5.1 parameter is fitted on it)
    REGRESSION    video5_s0, upload_acde4ff912, upload_0e46ae10d1
    LABEL_FREE    v4_dev_compilation_120, v4_val_ashith_140 (no labels exist)
    FINAL_TEST    v4_test_compilation_900 - never read before FROZEN_HUMAN_VERIFIED_V2.json and the
                  reviewer gate; scored once
ARMS (cumulative)
    A_legacy, V4, V5          the frozen baselines
    B  V5 + identity inertia (switch margin)          C  B + switch cost in the assignment
    D  C + temporal confirmation                      E  D + same-kit conflict protection
    F  E + adaptive body crops                        G  F + ReID (only with an approved model)
    B-F use the dev-selected values (v5_1_dev_selection.json = config/player_identity.yaml).

DEVELOPMENT / VALIDATION GATES (pre-declared; on development, validation, regression and the
label-free footage only - never the final test). An arm is ADMISSIBLE when all hold:
    DG1 F-V5-1 fixed: 0 WRONG cross-cut links (founder judge) on both development clips, and
        cross_cut_false_merges == 0 on both
    DG2 0 cross-team merges and 0 cross-team WRONG links on every labelled clip
    DG3 every labelled clip: IDF1 >= V4 IDF1 - 0.02, participants <= V4's, same-team merges <=
        V4's
    DG4 validation: successful re-identifications >= V4's, 0 cross-cut false merges, 0 WRONG
        links
    DG5 regression clips: 0 WRONG links, 0 cross-cut false merges
    DG6 label-free footage: unconfirmed share < V4's on both segments (cut recovery is still
        better than not linking across cuts at all)
SELECTION: the SIMPLEST admissible arm in the order B, C, D, E, F (G); none admissible -> none
is selected and V5.1 is not frozen.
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
from src.identity import player_identity_v5 as V5                 # noqa: E402
from src.identity import player_identity_v5_1 as V51              # noqa: E402
from src.identity import person_reid as PR                        # noqa: E402


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B5 = _load("player_identity_v5_benchmark")
CAL51 = _load("player_identity_v5_1_calibrate")
VB, HB, CAL, BENCH = B5.VB, B5.HB, B5.CAL, B5.BENCH
OUT, GT_DIR = B5.OUT, B5.GT_DIR
PREREG = os.path.join(OUT, "V5_1_PREREGISTRATION.json")
SELECTION = os.path.join(OUT, "v5_1_selection.json")
BENCHMARK_VERSION = "v5_1-benchmark/1"
ROLES = {"upload_85833c4c32": "DEVELOPMENT", "heldout_compilation_560": "DEVELOPMENT",
         "heldout_ashith_1000": "VALIDATION", "video5_s0": "REGRESSION",
         "upload_acde4ff912": "REGRESSION", "upload_0e46ae10d1": "REGRESSION",
         "v4_dev_compilation_120": "LABEL_FREE", "v4_val_ashith_140": "LABEL_FREE",
         "v4_test_compilation_900": "FINAL_TEST"}
LABELLED = [k for k, v in ROLES.items() if v in ("DEVELOPMENT", "VALIDATION", "REGRESSION")]
LABEL_FREE = [k for k, v in ROLES.items() if v == "LABEL_FREE"]
ORDER = ("B", "C", "D", "E", "F", "G_ReID")
DEV_GATES = {
    "DG1_F_V5_1_fixed": "0 WRONG cross-cut links (founder judge) and 0 cross_cut_false_merges on "
                        "both development clips",
    "DG2_no_cross_team": "0 cross-team merges and 0 cross-team WRONG links on every labelled "
                         "clip",
    "DG3_no_regression_vs_V4": "every labelled clip: IDF1 >= V4 - 0.02, participants <= V4, "
                               "same-team merges <= V4",
    "DG4_validation": "validation: successful re-identifications >= V4, 0 cross-cut false "
                      "merges, 0 WRONG links",
    "DG5_regression_clean": "regression clips: 0 WRONG links, 0 cross-cut false merges",
    "DG6_cut_recovery_retained": "label-free footage: unconfirmed share < V4's on both segments",
}


def sha(p):
    return hashlib.sha256(open(os.path.join(ROOT, p), "rb").read()).hexdigest()


# ------------------------------------------------------------------ configurations
def configs():
    raw = HB.raw_section()
    c51 = PI.merge_config(dict(raw, mode=PI.MODE_V51))["v5_1"]
    ii, sk = c51["identity_inertia"], c51["same_kit"]
    out = {"A_legacy": CAL.deep(raw, {"mode": PI.MODE_LEGACY}),
           "V4": CAL.deep(raw, {"mode": PI.MODE_CANDIDATE}),
           "V5": CAL.deep(raw, {"mode": PI.MODE_V5})}
    for arm in "BCDEF":
        out[arm] = CAL51.arm_cfg(arm, ii["switch_margin"], ii["switch_cost"],
                                 sk["appearance_dominance_limit"], raw=raw)
    approved = PR.approved_names()
    if approved:
        out["G_ReID"] = CAL.deep(out["F"], {"reid": True, "reid_provider": approved[0],
                                            "v5": {"cross_cut_reid": {"enabled": True,
                                                                      "provider": approved[0]}}})
    return out


def reid_status():
    a = PR.approved_names()
    return {"approved_models": a,
            "G_ReID": "RUN" if a else "NOT_RUN: config/reid_models.json lists no approved model"}


# ------------------------------------------------------------------ one clip
def video_of(name: str) -> str:
    """The source video, resolved exactly as the clip loaders resolve it."""
    meta = B5.CLIPS[name]
    if meta["kind"] == "perception":
        pm = json.load(open(os.path.join(B5.PERC, f"{meta.get('perception', name)}.meta.json"),
                            encoding="utf-8"))
        return pm["video"] if os.path.isabs(pm["video"]) else os.path.join(ROOT, pm["video"])
    hb = HB.CLIPS[name]
    if hb["kind"] == "analysis":
        return json.load(open(os.path.join(ROOT, "outputs", "analysis", f"{name}.json"),
                              encoding="utf-8"))["video"]
    return json.load(open(IO.segment_paths(name)[1], encoding="utf-8"))["video"]


def load(name):
    """The clip once (V5's crops), plus the V5.1 adaptive crops on `obs.partial` only."""
    m, info = VB.load_clip(name)
    pinfo = IO.add_partial_crops(m, video_of(name))
    info["partial_crops"] = {k: v for k, v in pinfo.items() if k != "body_cfg"}
    return m, info


def run_labelled(name, cfgs):
    meta = B5.CLIPS[name]
    m, info = load(name)
    gt = json.load(open(os.path.join(GT_DIR, meta["gt"]), encoding="utf-8"))
    tab = BENCH.gt_table(gt, m)
    teams = {p: v.get("team") for p, v in gt["persons"].items()}
    events = B5.cut_events(m)
    out = {"role": ROLES[name], "meta": meta, "load": info, "camera_cuts": len(events),
           "results": {}}
    for arm, cfg in cfgs.items():
        t0 = time.perf_counter()
        doc = m.fork(cfg).finalize()
        dt = time.perf_counter() - t0
        r = VB.score(doc, m, gt, meta["format"], dt)
        r.update(B5.cross_cut_metrics(doc, m, tab, events, gt))
        r["v5_decisions"] = doc["stats"].get("v5_decisions")
        r["v5_decision_observations"] = doc["stats"].get("v5_decision_observations")
        r["v5_timing"] = (doc.get("v5") or {}).get("timing")
        r["v5_1"] = (doc.get("v5") or {}).get("v5_1")
        if doc.get("v5"):
            j = CAL51.judge(doc, m, tab, teams)
            r["links"] = {"judged": j,
                          "verdicts": dict(collections.Counter(x["verdict"] for x in j)),
                          "wrong_same_team": sum(1 for x in j if x["relation"] == "SAME_TEAM"),
                          "wrong_cross_team": sum(1 for x in j if x["relation"] == "CROSS_TEAM")}
        out["results"][arm] = r
        json.dump(doc, open(os.path.join(OUT, f"{name}_V51BENCH_{arm}_resolution.json"), "w"),
                  indent=1, default=str)
        lk = (r.get("links") or {}).get("verdicts")
        print("   %-8s IDF1=%s cov=%s merges=%s (team %s/cross %s) switches=%s frag=%s "
              "parts=%s reid=%s/%s ccfm=%s links=%s" % (
                  arm, r.get("IDF1"), r.get("coverage"), r.get("false_merges"),
                  r.get("same_team_merges"), r.get("cross_team_merges"), r.get("id_switches"),
                  r.get("fragmentation"), r.get("predicted_participants"),
                  r.get("successful_reidentifications"), r.get("returning_with_prior_id"),
                  r.get("cross_cut_false_merges"), lk))
    return out


def run_label_free(name, cfgs):
    meta = B5.CLIPS[name]
    m, info = load(name)
    events = B5.cut_events(m)
    out = {"role": ROLES[name], "meta": meta, "load": info, "results": {}}
    for arm, cfg in cfgs.items():
        doc = m.fork(cfg).finalize()
        r = B5.label_free_v5(doc, m, meta["format"], events)
        r["v5_1"] = (doc.get("v5") or {}).get("v5_1")
        out["results"][arm] = r
        print("   %-8s unconfirmed=%s any_id=%s participants=%s" % (
            arm, r.get("unconfirmed_share"), r.get("coverage"), r.get("participants")))
    return out


# ------------------------------------------------------------------ gates
def dev_gates(res, arm):
    g, why = {}, collections.defaultdict(list)
    for name, c in res["clips"].items():
        if c["role"] == "LABEL_FREE":
            continue
        r, v4 = c["results"][arm], c["results"]["V4"]
        lk = r.get("links") or {}
        nwrong = (lk.get("verdicts") or {}).get("WRONG", 0)
        if c["role"] == "DEVELOPMENT" and (nwrong or r.get("cross_cut_false_merges")):
            why["DG1_F_V5_1_fixed"].append(f"{name}: {nwrong} WRONG links, "
                                           f"{r.get('cross_cut_false_merges')} cross-cut merges")
        if r.get("cross_team_merges") or lk.get("wrong_cross_team"):
            why["DG2_no_cross_team"].append(name)
        if (r.get("IDF1") or 0) < (v4.get("IDF1") or 0) - 0.02:
            why["DG3_no_regression_vs_V4"].append(f"{name}: IDF1 {r.get('IDF1')} < V4 "
                                                  f"{v4.get('IDF1')} - 0.02")
        if r["predicted_participants"] > v4["predicted_participants"]:
            why["DG3_no_regression_vs_V4"].append(f"{name}: more participants than V4")
        if (r.get("same_team_merges") or 0) > (v4.get("same_team_merges") or 0):
            why["DG3_no_regression_vs_V4"].append(f"{name}: more same-team merges than V4")
        if c["role"] == "VALIDATION":
            if (r.get("successful_reidentifications") or 0) < \
                    (v4.get("successful_reidentifications") or 0) or \
                    r.get("cross_cut_false_merges") or nwrong:
                why["DG4_validation"].append(f"{name}: reid {r.get('successful_reidentifications')}"
                                             f" vs V4 {v4.get('successful_reidentifications')}, "
                                             f"ccfm {r.get('cross_cut_false_merges')}, "
                                             f"wrong {nwrong}")
        if c["role"] == "REGRESSION" and (nwrong or r.get("cross_cut_false_merges")):
            why["DG5_regression_clean"].append(f"{name}: wrong {nwrong}, ccfm "
                                               f"{r.get('cross_cut_false_merges')}")
    for name, c in res["clips"].items():
        if c["role"] != "LABEL_FREE":
            continue
        r, v4 = c["results"][arm], c["results"]["V4"]
        if (r.get("unconfirmed_share") or 1) >= (v4.get("unconfirmed_share") or 1):
            why["DG6_cut_recovery_retained"].append(f"{name}: {r.get('unconfirmed_share')} vs "
                                                    f"V4 {v4.get('unconfirmed_share')}")
    for k in DEV_GATES:
        g[k] = {"status": "FAIL" if why.get(k) else "PASS", "why": why.get(k) or []}
    return g


# ------------------------------------------------------------------ stages
def stage_select(cfgs):
    if not os.path.exists(CAL51.OUT):
        raise SystemExit("REFUSED: run scripts/player_identity_v5_1_calibrate.py first")
    cal = json.load(open(CAL51.OUT, encoding="utf-8"))
    if not cal.get("matches"):
        raise SystemExit("REFUSED: the configuration does not hold the dev-selected values")
    res = {"stage": "select", "benchmark_version": BENCHMARK_VERSION, "roles": ROLES,
           "reid": reid_status(), "dev_selection": cal["rule_values"],
           "configs": {k: v.get("v5_1") for k, v in cfgs.items()}, "clips": {}}
    for name in LABELLED:
        print(name, ROLES[name])
        res["clips"][name] = run_labelled(name, cfgs)
    for name in LABEL_FREE:
        print(name, ROLES[name])
        res["clips"][name] = run_label_free(name, cfgs)
    res["frozen_episodes"] = BENCH.run_episodes({k: cfgs[k] for k in ("V4", "V5", "E")})
    res["gates"] = {arm: dev_gates(res, arm) for arm in ORDER if arm in cfgs}
    admissible = [a for a in ORDER if a in res["gates"]
                  and all(g["status"] == "PASS" for g in res["gates"][a].values())]
    res["selection"] = {"rule": "the simplest admissible arm in the order B, C, D, E, F, G",
                        "admissible": admissible,
                        "selected": admissible[0] if admissible else None}
    for arm in res["gates"]:
        print("GATES", arm, {k: v["status"] for k, v in res["gates"][arm].items()})
    print("SELECTION", res["selection"])
    json.dump(res, open(SELECTION, "w", encoding="utf-8"), indent=1, default=str)
    print("written", SELECTION)


FROZEN_FILES = ("src/identity/player_identity.py", "src/identity/player_identity_v5.py",
                "src/identity/player_identity_v5_1.py", "src/identity/person_reid.py",
                "src/identity/player_identity_io.py", "config/player_identity.yaml",
                "config/reid_models.json", "src/components/player_identity.py",
                "scripts/player_identity_v5_1_benchmark.py",
                "scripts/player_identity_v5_1_calibrate.py",
                "outputs/player_identity_benchmark/v5_1_dev_selection.json",
                "outputs/player_identity_benchmark/v5_1_selection.json")


def stage_freeze():
    if os.path.exists(PREREG):
        raise SystemExit("REFUSED: V5.1 is already registered; record an amendment instead")
    sel = json.load(open(SELECTION, encoding="utf-8"))
    chosen = sel["selection"]["selected"]
    if chosen is None:
        raise SystemExit("REFUSED: no V5.1 arm is admissible on development / validation")
    shipped = PI.merge_config(dict(HB.raw_section(), mode=PI.MODE_V51))["v5_1"]
    if sel["configs"].get(chosen) != shipped:
        raise SystemExit(f"REFUSED: the shipped v5_1 configuration is not arm {chosen}'s")
    import subprocess
    try:
        code = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                              text=True).stdout.strip()
    except OSError:
        code = None
    reg = {"schema": "player_identity_v5_1_preregistration/1",
           "registered_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "what": f"V5.1 (mode: v5_1) = arm {chosen}, frozen after development / validation "
                   "selection and before the final test",
           "code_version": {"git_head": code, "note": "uncommitted working tree: the file "
                            "hashes are the version"},
           "benchmark_version": BENCHMARK_VERSION, "selected_arm": chosen,
           "hashes": {f: sha(f) for f in FROZEN_FILES},
           "reviewer_registry_sha256": sha("config/reviewer_registry.json"),
           "reid": reid_status(), "reid_model_sha256": None,
           "v5_1_config": shipped, "roles": ROLES, "dev_gates": DEV_GATES,
           "rules": ["the final test is scored once, only after the reviewer gate and "
                     "FROZEN_HUMAN_VERIFIED_V2.json exist",
                     "no parameter changes after the final test is seen; a failure starts V5.2 "
                     "on new development / validation evidence"],
           "amendments": []}
    json.dump(reg, open(PREREG, "w", encoding="utf-8"), indent=1, default=str)
    print("written", PREREG)


def check_frozen():
    if not os.path.exists(PREREG):
        raise SystemExit("REFUSED: V5.1 is not frozen (run --stage freeze first)")
    reg = json.load(open(PREREG, encoding="utf-8"))
    allowed = {f: {h} for f, h in reg["hashes"].items()}
    for am in reg.get("amendments") or []:
        allowed.setdefault(am["file"], set()).add(am["to_sha256"])
    moved = [f for f in reg["hashes"] if sha(f) not in allowed[f]]
    if moved:
        raise SystemExit(f"REFUSED: V5.1 changed after it was frozen: {moved}")
    return reg


def stage_final(cfgs):
    reg = check_frozen()
    fz, why = B5.human_gt_frozen()
    if fz is None:
        raise SystemExit(f"REFUSED: the final test needs the human ground truth: {why}")
    out_path = os.path.join(OUT, "v5_1_results_final.json")
    if os.path.exists(out_path):
        raise SystemExit(f"REFUSED: the final test was already scored ({out_path})")
    keep = {k: cfgs[k] for k in ("A_legacy", "V4", "V5", reg["selected_arm"])}
    res = {"stage": "final", "registration": reg["hashes"], "ground_truth": fz, "clips": {}}
    for name in [k for k, v in ROLES.items() if v == "FINAL_TEST"]:
        meta = B5.CLIPS[name]
        m, info = load(name)
        gt = json.load(open(os.path.join(GT_DIR, fz["files_by_clip"][name]), encoding="utf-8"))
        tab = BENCH.gt_table(gt, m)
        events = B5.cut_events(m)
        res["clips"][name] = {}
        for arm, cfg in keep.items():
            doc = m.fork(cfg).finalize()
            r = VB.score(doc, m, gt, meta["format"], 0.0)
            r.update(B5.cross_cut_metrics(doc, m, tab, events, gt))
            res["clips"][name][arm] = r
    json.dump(res, open(out_path, "w", encoding="utf-8"), indent=1, default=str)
    print("written", out_path)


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
