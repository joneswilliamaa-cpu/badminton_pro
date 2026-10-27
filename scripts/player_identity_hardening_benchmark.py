"""
Identity HARDENING (v3) benchmark: legacy (= BASELINE v1) vs candidate (v3), ablation A-F.

    python scripts/player_identity_hardening_benchmark.py --stage validation
    python scripts/player_identity_hardening_benchmark.py --stage test
    python scripts/player_identity_hardening_benchmark.py --stage regression

DISCIPLINE (outputs/player_identity_benchmark/V3_PREREGISTRATION.json)
    No parameter is chosen here. v3 code and config were hash-registered before any held-out
    label existed; this script refuses to run if those hashes moved, or if a frozen ground truth
    changed. `validation` is scored first and fixes the DEFAULT mode by the pre-registered rule;
    `test` refuses to run before that decision exists, and is meant to be run once.

ROLES
    DEVELOPMENT          upload_85833c4c32 (labels v1.1 after the documented self-review; v1
                         numbers are reported beside them)
    HELD_OUT_VALIDATION  heldout_compilation_560
    FINAL_FROZEN_TEST    heldout_ashith_1000
    REGRESSION           video5_s0, upload_acde4ff912, upload_0e46ae10d1 (+ the frozen
                         SAME/DIFFERENT episode corpus, dev and video4 test splits)

METRICS (beyond scripts/player_identity_benchmark.py::metrics)
    same_team_merges     false merges whose GT players are teammates (the same-kit failure)
    per_team             IDF1 / IDP / IDR / coverage / merges restricted to one team's PERSON
                         observations - the same-kit teammate result, reported per pair
    uncertainty_rate     share of tracklets in IDENTITY_UNCERTAIN / CONFLICT / RECOVERY_PENDING
    background_fp        non-player observations carrying a participant id + participants that
                         are mostly non-players
"""
from __future__ import annotations

import argparse
import collections
import copy
import hashlib
import importlib.util
import itertools
import json
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity import player_identity as PI                    # noqa: E402
from src.identity import player_identity_io as IO                 # noqa: E402


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BENCH = _load("player_identity_benchmark")
CAL = _load("player_identity_calibrate")
OUT = os.path.join(ROOT, "outputs", "player_identity_benchmark")
GT_DIR = os.path.join(OUT, "ground_truth")
PERC = os.path.join(OUT, "perception")
PREREG = os.path.join(OUT, "V3_PREREGISTRATION.json")

CLIPS = {
    "upload_85833c4c32": {"kind": "analysis", "role": "DEVELOPMENT", "format": "doubles",
                          "gt": "reviews/upload_85833c4c32.v1_1.json",
                          "gt_also": "upload_85833c4c32.json"},
    "heldout_compilation_560": {"kind": "perception", "role": "HELD_OUT_VALIDATION",
                                "format": "doubles", "gt": "heldout_compilation_560.json"},
    "heldout_ashith_1000": {"kind": "perception", "role": "FINAL_FROZEN_TEST",
                            "format": "doubles", "gt": "heldout_ashith_1000.json"},
    "video5_s0": {"kind": "segment", "role": "REGRESSION", "format": "singles",
                  "gt": "video5_s0.json"},
    "upload_acde4ff912": {"kind": "analysis", "role": "REGRESSION", "format": "doubles",
                          "gt": "upload_acde4ff912.json"},
    "upload_0e46ae10d1": {"kind": "analysis", "role": "REGRESSION", "format": "singles",
                          "gt": "upload_0e46ae10d1.json"},
}
STAGES = {"validation": ["heldout_compilation_560"],
          "test": ["heldout_ashith_1000"],
          "regression": ["upload_85833c4c32", "video5_s0", "upload_acde4ff912",
                         "upload_0e46ae10d1"]}


# ------------------------------------------------------------------ guards
def check_registration():
    reg = json.load(open(PREREG, encoding="utf-8"))
    # a documented amendment (default mode / comments only, see its `change`) is admitted
    allowed = {f: {h} for f, h in reg["hashes"].items()}
    for am in reg.get("amendments") or []:
        allowed.setdefault(am["file"], set()).add(am["to_sha256"])
    moved = [f for f in reg["hashes"] if f.startswith(("src/", "config/")) and
             hashlib.sha256(open(os.path.join(ROOT, f), "rb").read()).hexdigest()
             not in allowed[f]]
    if moved:
        raise SystemExit(f"REFUSED: v3 code/config changed after pre-registration: {moved}")
    return reg


def check_gt_frozen():
    for fz in ("FROZEN.json", "FROZEN_V3_HELDOUT.json"):
        d = json.load(open(os.path.join(GT_DIR, fz), encoding="utf-8"))
        for f, h in d["files"].items():
            got = hashlib.sha256(open(os.path.join(GT_DIR, f), "rb").read()).hexdigest()
            if got != h:
                raise SystemExit(f"REFUSED: ground truth {f} changed after it was frozen")


# ------------------------------------------------------------------ configurations
def raw_section():
    """The yaml section as WRITTEN. Never the resolved config: resolution applies the
    mode's forced values (legacy switches every v3 key off), and switching the mode of an
    already-resolved dict would silently keep them off. (The validation / test / regression
    stages ran while the yaml default was candidate, so their configs were unaffected; this
    makes a re-run correct after the default moved to legacy.)"""
    import yaml
    sec = yaml.safe_load(open(os.path.join(ROOT, "config", "player_identity.yaml"),
                              encoding="utf-8"))["player_identity"]
    return {k: v for k, v in sec.items() if k != "enabled"}


def configs():
    prod = raw_section()
    # V3 is `v3_rejected` since V4 took the name `candidate` (identical behaviour: the stored
    # V3 resolutions are reproduced exactly; see V3_PREREGISTRATION.json amendments)
    cand = CAL.deep(prod, {"mode": PI.MODE_V3})
    out = {"LEGACY_v1": CAL.deep(prod, {"mode": PI.MODE_LEGACY}), "CANDIDATE_v3": cand}
    off = {"lower_body": False, "temporal": {"enabled": False}}
    # A-D: the v2 ablation signal sets, under the v3 structure (kinematic split + encounter
    # hypotheses are structural and present in every arm). A has no court: the encounter
    # court-side test is disabled through its distance (no window is "clearly on a side").
    for name, ab in CAL.ABLATIONS.items():
        extra = {"swap": {"court_side_min_distance_m": 100.0}} if name == "A_motion" else {}
        out[name] = CAL.deep(CAL.deep(CAL.deep(cand, ab), off), extra)
    out["E_plus_lower_body"] = CAL.deep(CAL.deep(cand, CAL.ABLATIONS[
        "D_motion_court_pose_appearance"]), {"temporal": {"enabled": False}})
    out["F_plus_temporal_history"] = CAL.deep(cand, CAL.ABLATIONS[
        "D_motion_court_pose_appearance"])
    return out


# ------------------------------------------------------------------ inputs
# The INGEST manager computes every piece of evidence any mode may use (shirt AND lower-body
# crops, pixel cuts); each scored configuration is then a fork. Its own mode must not be
# legacy: legacy forces lower_body off, which would silently skip the lower-body crops in the
# video pass for every candidate fork (a re-run after the default moved to legacy did exactly
# that; the scored V3 stages predate the move and are unaffected).
INGEST_CFG = {"appearance": True, "lower_body": True, "mode": PI.MODE_V3}


def load_clip(name):
    meta = CLIPS[name]
    t0 = time.perf_counter()
    if meta["kind"] == "perception":
        pm = json.load(open(os.path.join(PERC, f"{name}.meta.json"), encoding="utf-8"))
        video = pm["video"] if os.path.isabs(pm["video"]) else os.path.join(ROOT, pm["video"])
        m = PI.PlayerIdentityManager(INGEST_CFG, video_id=name,
                                     fps=IO.cap_fps(video))
        for rec in IO.iter_jsonl(os.path.join(PERC, f"{name}.jsonl")):
            m.update(rec)
    elif meta["kind"] == "analysis":
        a = json.load(open(os.path.join(ROOT, "outputs", "analysis", f"{name}.json"),
                           encoding="utf-8"))
        video = a["video"]
        m = PI.PlayerIdentityManager(INGEST_CFG, video_id=name,
                                     fps=IO.cap_fps(video))
        for rec in IO.iter_jsonl(a["jsonl"]):
            m.update(rec)
    else:
        m, smeta = IO.manager_from_segment(name, INGEST_CFG)
        video = smeta["video"]
    t1 = time.perf_counter()
    info = IO.add_appearance(m, video)
    t2 = time.perf_counter()
    return m, {"ingest_seconds": round(t1 - t0, 3), "video_pass_seconds": round(t2 - t1, 3),
               "frames": m.frames_ingested, "appearance_crops": info.get("crops_embedded"),
               "lower_body_crops": info.get("lower_body_crops"),
               "lower_body_seconds": info.get("lower_body_seconds"),
               "scene_cuts": info.get("scene_cuts")}


# ------------------------------------------------------------------ metrics
def extra_metrics(pred, tab, gt, parts):
    persons = gt["persons"]
    team_of = {p: v.get("team") for p, v in persons.items()}
    players = {k: v for k, v in tab.items() if v[2] == "PERSON" and v[3] == "PLAYER"}
    by_pid = collections.defaultdict(collections.Counter)
    for k, (person, _t, _l, _r) in players.items():
        pid = pred.get(k)
        if pid is not None:
            by_pid[pid][person] += 1
    unresolved = {frozenset(p) for p in gt.get("unresolved_same_person") or []}
    same_team = []
    for pid, cnt in by_pid.items():
        total = sum(cnt.values())
        heavy = [p for p, c in cnt.items() if c >= 15 and c >= 0.05 * total]
        for a, b in itertools.combinations(heavy, 2):
            if frozenset((a, b)) not in unresolved and team_of.get(a) == team_of.get(b):
                same_team.append({"predicted_id": pid, "gt_players": dict(cnt)})
                break
    per_team = {}
    for team, members in (gt.get("teams") or {}).items():
        members = [m for m in members if m in persons]
        if len(members) < 1:
            continue
        sub = {k: v for k, v in tab.items() if v[0] in members}
        if not sub:
            continue
        g = dict(gt, persons={m: persons[m] for m in members})
        r = BENCH.metrics(pred, sub, g, None, None)
        per_team[team] = {k: r[k] for k in ("IDF1", "IDP", "IDR", "coverage", "false_merges",
                                             "id_switches", "fragmentation",
                                             "gt_player_observations")}
    nonplayer_fp = sum(1 for k, v in tab.items() if v[3] == "NON_PLAYER" and
                       pred.get(k) is not None)
    return {"same_team_merges": len(same_team), "same_team_merge_detail": same_team,
            "per_team": per_team, "background_fp_observations": nonplayer_fp}


def score(doc, m, gt, fmt, dt):
    tab = BENCH.gt_table(gt, m)
    pred, parts, tls = BENCH.predictions_from_doc(doc, m)
    r = BENCH.metrics(pred, tab, gt, parts, tls)
    r.update(extra_metrics(pred, tab, gt, parts))
    st = doc["stats"]
    expected = PI.EXPECTED_PLAYERS.get(fmt)
    r.update({
        "uncertainty_rate": st.get("uncertainty_rate"),
        "canonical_states": st.get("canonical_states"),
        "encounter_decisions": st.get("encounter_decisions"),
        "kinematic_jumps": st.get("kinematic_jumps"),
        "reanchored_lineages": st.get("reanchored_lineages"),
        "player_count": doc["player_count"],
        "player_count_accuracy": {"expected": expected,
                                  "predicted_participants": len(parts),
                                  "exact": len(parts) == expected},
        "identities": st.get("identities"), "tracklets": st.get("tracklets"),
        "resolver_seconds": round(dt, 3),
        "resolver_ms_per_frame": round(1000.0 * dt / max(1, m.frames_ingested), 3),
    })
    return r


KEYS = ("IDF1", "IDP", "IDR", "coverage", "false_merges", "same_team_merges",
        "cross_team_merges", "false_splits", "id_switches", "fragmentation",
        "predicted_participants", "false_player_identities", "uncertainty_rate",
        "resolver_ms_per_frame")


def run_clip(name, cfgs):
    meta = CLIPS[name]
    m, load = load_clip(name)
    gts = {"labels": json.load(open(os.path.join(GT_DIR, meta["gt"]), encoding="utf-8"))}
    if meta.get("gt_also"):
        gts["labels_frozen_v1"] = json.load(open(os.path.join(GT_DIR, meta["gt_also"]),
                                                 encoding="utf-8"))
    out = {"meta": meta, "load": load, "results": {}}
    for gname, gt in gts.items():
        tab = BENCH.gt_table(gt, m)
        pred, parts, tls = BENCH.baseline_raw(m)
        raw = BENCH.metrics(pred, tab, gt, parts, tls)
        raw.update(extra_metrics(pred, tab, gt, parts))
        out["results"].setdefault(gname, {})["RAW_TRACKER_IDS"] = raw
    docs = {}
    for cname, cfg in cfgs.items():
        t0 = time.perf_counter()
        doc = m.fork(cfg).finalize()
        dt = time.perf_counter() - t0
        docs[cname] = doc
        for gname, gt in gts.items():
            out["results"][gname][cname] = score(doc, m, gt, meta["format"], dt)
        if cname in ("LEGACY_v1", "CANDIDATE_v3"):
            json.dump(doc, open(os.path.join(OUT, f"{name}_{cname}_resolution.json"), "w"),
                      indent=1, default=str)
    return out


def summary_table(res):
    lines = []
    for gname, by_cfg in res["results"].items():
        lines.append(f"  [{gname}]")
        for c, r in by_cfg.items():
            lines.append("    %-34s " % c + "  ".join(
                f"{k}={r.get(k)}" for k in KEYS if k in r))
    return "\n".join(lines)


def default_mode_rule(val):
    """The pre-registered rule (V3_PREREGISTRATION.json)."""
    r = val["results"]["labels"]
    leg, cand = r["LEGACY_v1"], r["CANDIDATE_v3"]
    ok = cand["cross_team_merges"] == 0 and (
        cand["false_merges"] < leg["false_merges"] or
        (cand["false_merges"] == leg["false_merges"] and
         (cand["IDF1"] or 0) >= (leg["IDF1"] or 0)))
    return {"default_mode": PI.MODE_V3 if ok else PI.MODE_LEGACY,
            "legacy": {k: leg[k] for k in ("false_merges", "cross_team_merges", "IDF1")},
            "candidate": {k: cand[k] for k in ("false_merges", "cross_team_merges", "IDF1")},
            "rule": json.load(open(PREREG, encoding="utf-8"))["rules"][2]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=sorted(STAGES), required=True)
    a = ap.parse_args()
    reg = check_registration()
    check_gt_frozen()
    dec_path = os.path.join(OUT, "hardening_default_mode_decision.json")
    if a.stage == "test" and not os.path.exists(dec_path):
        raise SystemExit("REFUSED: the validation stage (default-mode decision) must run first")
    out_path = os.path.join(OUT, f"hardening_results_{a.stage}.json")
    if a.stage == "test" and os.path.exists(out_path):
        raise SystemExit(f"REFUSED: the final test was already scored ({out_path})")
    cfgs = configs()
    results = {"stage": a.stage, "preregistration": reg["hashes"], "configs": cfgs,
               "clips": {}}
    for name in STAGES[a.stage]:
        t0 = time.time()
        results["clips"][name] = run_clip(name, cfgs)
        print(name, CLIPS[name]["role"], f"{time.time() - t0:.0f}s")
        print(summary_table(results["clips"][name]))
    if a.stage == "regression":
        results["frozen_episodes"] = BENCH.run_episodes(
            {k: cfgs[k] for k in ("LEGACY_v1", "CANDIDATE_v3")})
        for k, v in results["frozen_episodes"].items():
            print("episodes", k, "dev", v["dev"], "test", v["test"])
    if a.stage == "validation":
        dec = default_mode_rule(results["clips"]["heldout_compilation_560"])
        json.dump(dec, open(dec_path, "w"), indent=1)
        results["default_mode_decision"] = dec
        print("DEFAULT MODE:", dec)
    json.dump(results, open(out_path, "w"), indent=1, default=str)
    print("written", out_path)


if __name__ == "__main__":
    main()
