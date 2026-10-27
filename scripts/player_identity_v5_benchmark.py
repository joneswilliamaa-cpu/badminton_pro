"""
Identity V5 benchmark: legacy (production) vs V4 (candidate) vs V5 without ReID vs V5 with
ReID (only if an approved model exists), with the camera-cut metrics of the V5 brief.

    python scripts/player_identity_v5_benchmark.py --stage select       # dev + regression
    python scripts/player_identity_v5_benchmark.py --stage freeze       # hash-register V5
    python scripts/player_identity_v5_benchmark.py --stage consumed     # once, after freeze
    python scripts/player_identity_v5_benchmark.py --stage newfootage   # label-free, dev/val
    python scripts/player_identity_v5_benchmark.py --stage final        # human GT only

DISCIPLINE (as the V4 benchmark)
    select      DEVELOPMENT + REGRESSION only (no held-out, consumed or new label is read)
    freeze      outputs/player_identity_benchmark/V5_PREREGISTRATION.json: code, config,
                ReID registry, this script, the selection records, the gates - before any
                consumed or new clip is scored by V5. Never rewritten (amend instead).
    consumed    the two V3 held-out clips: scored once, supporting evidence only (model-made
                labels, outcomes already studied)
    newfootage  the new development and validation segments: label-free (no human label)
    final       the new final test: refuses unless BOTH (a) two distinct ACTIVE reviewers in
                config/reviewer_registry.json hold the scope `player_identity_annotation`,
                and (b) ground_truth/FROZEN_HUMAN_VERIFIED_V2.json freezes their adjudicated
                labels. Scored once.

CAMERA-CUT METRICS (labelled clips)
    camera_cut_count, tracks_after_cut (tracklets born <= 2 s after a cut)
    per (cut, returning person) - a labelled player seen before the cut and in the scene after
    it with >= 15 labelled observations - the majority predicted id after the cut against the
    person's LAST KNOWN id before it (no id ever before it: returning_without_prior_id):
      successful_reidentification   the same, non-null id
      failed: false_merge           an id another labelled person carried before the cut
      failed: false_split           a non-null id nobody carried before the cut
      failed: uncertain             no id
    cross_cut_identity_accuracy     share of post-cut observations of returning persons that
                                    carry their pre-cut id
    cross_cut_IDF1                  IDF1 restricted to observations after the first cut
    cross_cut_uncertainty_rate      share of those observations without an id
    confirmed_identity_coverage     share of labelled player observations whose canonical state
                                    is CONFIRMED_PLAYER (overall and after the first cut)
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
from src.identity import player_identity_v5 as V5                 # noqa: E402
from src.identity import person_reid as PR                        # noqa: E402


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


VB = _load("player_identity_v4_benchmark")
HB, CAL, BENCH = VB.HB, VB.CAL, VB.BENCH
OUT, GT_DIR, PERC = VB.OUT, VB.GT_DIR, VB.PERC
PREREG = os.path.join(OUT, "V5_PREREGISTRATION.json")
HUMAN_FROZEN = os.path.join(GT_DIR, "FROZEN_HUMAN_VERIFIED_V2.json")
REVIEW_SCOPE = "player_identity_annotation"
BENCHMARK_VERSION = "v5-benchmark/1"
CLIPS = VB.CLIPS
STAGES = VB.STAGES
ARMS = ("A_legacy", "V4", "V5", "V5_ReID")

GATES = {
    "G01_two_independent_human_annotators": "two distinct ACTIVE reviewers labelled the new "
        "clips independently (annotator A, annotator B)",
    "G02_identity_annotation_scope": f"both hold the scope `{REVIEW_SCOPE}` in "
        "config/reviewer_registry.json",
    "G03_disagreements_resolved": "every A/B disagreement has a recorded resolution",
    "G04_ground_truth_hash_frozen": "FROZEN_HUMAN_VERIFIED_V2.json pins every label file",
    "G05_new_held_out_test_exists": "v4_test_compilation_900 perception exists and the identity "
        "layer has never run on it before the V5 freeze",
    "G06_v5_evaluated_once_on_held_out": "v5_results_final.json exists, written once after "
        "the freeze",
    "G07_no_tuning_after_final": "no V5-registered file changed after the final test was "
        "scored (V5_PREREGISTRATION hashes, no amendment after the final stage)",
    "G08_camera_cut_recovery_improves": "on the final test, successful re-identifications "
        "after cuts > V4's by at least 20% of the returning (cut, person) events, with no more "
        "cross-cut false merges than V4",
    "G09_same_kit_acceptable": "on the final test, every same-kit team IDF1 >= 0.70 and >= "
        "V4's, same-team merges <= V4's",
    "G10_cross_team_false_merges_zero": "0 cross-team merges on the final test",
    "G11_no_singles_regression": "no catastrophic regression on singles: on every singles "
        "clip IDF1 >= V4 - 0.02 and no more participants than V4 (the count itself is G13)",
    "G12_no_doubles_regression": "no catastrophic regression on doubles: on every labelled "
        "doubles clip IDF1 >= V4 - 0.02 and no more participants than V4",
    "G13_player_count_accuracy": "predicted participants == expected on the final test",
    "G14_background_not_promoted": "0 background observations with a participant id, 0 "
        "false player identities",
    "G15_idf1_acceptable": "final-test IDF1 >= 0.80 and >= V4's",
    "G16_coverage_materially_improves": "final-test confirmed-identity coverage >= V4's + 0.10 "
        "and >= 0.60",
    "G17_switches_acceptable": "final-test identity switches <= V4's",
    "G18_fragmentation_acceptable": "final-test fragmentation <= V4's",
    "G19_speed_validation": "kinematic validity tests pass; published peaks <= 12.42 m/s",
    "G20_stroke_ownership_player_id": "stroke ownership tests pass (layer test_17, V5 w23)",
    "G21_rally_ownership_player_id": "rally ownership tests pass (layer test_18, h21, w23)",
    "G22_dashboard_player_id": "dashboard tests pass (layer test_20, w24) + live check",
    "G23_ai_coach_validated_identity": "the coach states identity certainty / validity "
        "(w24, h22) AND the identities are human-validated (G01-G04)",
    "G24_performance_budget": "V5 identity <= 2x V4 ms/frame, end-to-end FPS drop <= 1%, no "
        "GPU unless a ReID model runs (then exact VRAM reported)",
    "G25_all_relevant_tests_pass": "every module of the suite passes",
    "G26_no_frozen_artifact_silently_changed": "every registration (V3, V4, V5) and frozen "
        "ground truth matches or carries a documented amendment",
}


# ------------------------------------------------------------------ configurations
def configs():
    raw = HB.raw_section()
    out = {"A_legacy": CAL.deep(raw, {"mode": PI.MODE_LEGACY}),
           "V4": CAL.deep(raw, {"mode": PI.MODE_CANDIDATE}),
           "V5": CAL.deep(raw, {"mode": PI.MODE_V5})}
    approved = PR.approved_names()
    if approved:
        out["V5_ReID"] = CAL.deep(raw, {"mode": PI.MODE_V5, "reid": True,
                                        "reid_provider": approved[0],
                                        "v5": {"cross_cut_reid": {"enabled": True,
                                                                  "provider": approved[0]}}})
    return out


def reid_status() -> dict:
    approved = PR.approved_names()
    return {"approved_models": approved,
            "V5_ReID": "RUN" if approved else "NOT_RUN: config/reid_models.json lists no "
                                              "approved person-ReID model"}


# ------------------------------------------------------------------ metrics
def cut_events(m) -> list:
    f = m.fork(dict(HB.raw_section(), mode=PI.MODE_V5))
    return V5.camera_cut_events(f)


def cross_cut_metrics(doc, m, tab, events, gt) -> dict:
    res = PI.Resolution(doc)
    cuts = sorted(e["frame"] for e in events)
    labelled = {k: v for k, v in tab.items() if v[2] == "PERSON" and v[3] == "PLAYER"}
    pred = {k: res.player_id(k[1], k[0]) for k in labelled}
    canon = {k: res.canonical_state(k[1], k[0]) for k in labelled}
    out = {"camera_cut_count": len(cuts)}
    window = int(2 * m.fps)
    out["tracks_after_cut"] = sum(1 for e in doc["track_map"]
                                  if any(0 <= e["start_frame"] - c <= window for c in cuts))
    n = len(labelled)
    out["confirmed_identity_coverage"] = (round(sum(1 for k in labelled if canon[k] ==
                                                    PI.CONFIRMED_PLAYER) / n, 4) if n else None)
    if not cuts:
        out.update(returning_events=0)
        return out
    first = cuts[0]
    post = {k: v for k, v in labelled.items() if k[0] >= first}
    if post:
        out["confirmed_identity_coverage_after_first_cut"] = round(
            sum(1 for k in post if canon[k] == PI.CONFIRMED_PLAYER) / len(post), 4)
        out["cross_cut_uncertainty_rate"] = round(
            sum(1 for k in post if pred[k] is None) / len(post), 4)
        g = dict(BENCH.metrics(pred, post, gt, None, None))
        out["cross_cut_IDF1"] = g.get("IDF1")
    # (cut, returning person): the person's LAST KNOWN id before the cut (its most recent
    # labelled observation that carried an id) against its majority id in the scene the cut
    # opens. Scenes with fewer than 15 labelled observations of the person are not judged (a
    # 3-frame transition scene says nothing). No id before the cut: counted apart.
    import bisect
    min_obs = 15
    scene_of = {k: bisect.bisect_right(cuts, k[0]) for k in labelled}
    by_person = collections.defaultdict(list)
    for k, v in sorted(labelled.items()):
        by_person[v[0]].append(k)
    events_out = collections.Counter()
    acc_n = acc_ok = 0
    for i, c in enumerate(cuts):
        sc_after = i + 1
        for person, keys in by_person.items():
            after = [k for k in keys if scene_of[k] == sc_after]
            if len(after) < min_obs:
                continue
            prior = [k for k in keys if k[0] < c]
            if not prior:
                continue
            known = [pred[k] for k in prior if pred[k] is not None]
            if not known:
                events_out["returning_without_prior_id"] += 1
                continue
            before = known[-1]
            others = set()
            for p2, keys2 in by_person.items():
                if p2 != person:
                    k2 = [pred[k] for k in keys2 if k[0] < c and pred[k] is not None]
                    if k2:
                        others.add(k2[-1])
            cnt = collections.Counter(pred[k] for k in after)
            ident = cnt.most_common(1)[0][0]
            if ident == before:
                events_out["successful_reidentifications"] += 1
            elif ident is None:
                events_out["failed_uncertain"] += 1
            elif ident in others:
                events_out["failed_false_merge"] += 1
            else:
                events_out["failed_false_split"] += 1
            acc_n += len(after)
            acc_ok += cnt.get(before, 0)
    judged = sum(v for k, v in events_out.items() if k != "returning_without_prior_id")
    out.update(returning_events=judged + events_out["returning_without_prior_id"],
               returning_with_prior_id=judged,
               returning_without_prior_id=events_out["returning_without_prior_id"],
               successful_reidentifications=events_out["successful_reidentifications"],
               failed_uncertain=events_out["failed_uncertain"],
               failed_reidentifications=judged - events_out["successful_reidentifications"],
               cross_cut_false_merges=events_out["failed_false_merge"],
               cross_cut_false_splits=events_out["failed_false_split"],
               cross_cut_identity_accuracy=round(acc_ok / acc_n, 4) if acc_n else None)
    return out


def label_free_v5(doc, m, fmt, events) -> dict:
    r = VB.label_free(doc, m, fmt)
    res = PI.Resolution(doc)
    cuts = sorted(e["frame"] for e in events)
    seen = conf = post_n = post_conf = 0
    for tid, obs in m.tracks.items():
        for o in obs:
            if o.real and VB.in_court(o.court):
                seen += 1
                ok = res.canonical_state(tid, o.frame) == PI.CONFIRMED_PLAYER and \
                    res.player_id(tid, o.frame) is not None
                conf += ok
                if cuts and o.frame >= cuts[0]:
                    post_n += 1
                    post_conf += ok
    window = int(2 * m.fps)
    r.update(camera_cut_count=len(cuts),
             tracks_after_cut=sum(1 for e in doc["track_map"]
                                  if any(0 <= e["start_frame"] - c <= window for c in cuts)),
             confirmed_identity_coverage=round(conf / seen, 4) if seen else None,
             unconfirmed_share=round(1 - conf / seen, 4) if seen else None,
             confirmed_identity_coverage_after_first_cut=(round(post_conf / post_n, 4)
                                                          if post_n else None),
             v5_decisions=doc["stats"].get("v5_decisions"),
             v5_decision_observations=doc["stats"].get("v5_decision_observations"))
    return r


KEYS = ("IDF1", "IDP", "IDR", "coverage", "false_merges", "same_team_merges",
        "cross_team_merges", "false_splits", "id_switches", "fragmentation",
        "predicted_participants")
CUT_KEYS = ("camera_cut_count", "returning_with_prior_id", "successful_reidentifications",
            "failed_reidentifications", "cross_cut_false_merges", "cross_cut_false_splits",
            "cross_cut_identity_accuracy", "cross_cut_IDF1", "cross_cut_uncertainty_rate",
            "confirmed_identity_coverage")


def run_labelled(name, cfgs, gt_path):
    meta = CLIPS[name]
    m, load = VB.load_clip(name)
    gt = json.load(open(gt_path, encoding="utf-8"))
    tab = BENCH.gt_table(gt, m)
    events = cut_events(m)
    out = {"meta": meta, "load": load, "gt": os.path.relpath(gt_path, ROOT),
           "camera_cuts": events, "results": {}}
    for cname, cfg in cfgs.items():
        t0 = time.perf_counter()
        doc = m.fork(cfg).finalize()
        dt = time.perf_counter() - t0
        r = VB.score(doc, m, gt, meta["format"], dt)
        r.update(cross_cut_metrics(doc, m, tab, events, gt))
        r["v5_decisions"] = doc["stats"].get("v5_decisions")
        r["v5_timing"] = (doc.get("v5") or {}).get("timing")
        out["results"][cname] = r
        json.dump(doc, open(os.path.join(OUT, f"{name}_V5BENCH_{cname}_resolution.json"), "w"),
                  indent=1, default=str)
        print("   %-9s" % cname, " ".join(f"{k}={r.get(k)}" for k in KEYS + CUT_KEYS))
    return out


# ------------------------------------------------------------------ guards
def sha(p):
    return hashlib.sha256(open(os.path.join(ROOT, p), "rb").read()).hexdigest()


FROZEN_FILES = ("src/identity/player_identity.py", "src/identity/player_identity_v5.py",
                "src/identity/person_reid.py", "src/identity/player_identity_io.py",
                "config/player_identity.yaml", "config/reid_models.json",
                "src/components/player_identity.py",
                "scripts/player_identity_v5_benchmark.py",
                "scripts/player_identity_v5_calibrate.py",
                "outputs/player_identity_benchmark/v5_dev_selection.json",
                "outputs/player_identity_benchmark/v5_selection.json")


def check_frozen():
    if not os.path.exists(PREREG):
        raise SystemExit("REFUSED: V5 is not frozen (run --stage freeze first)")
    reg = json.load(open(PREREG, encoding="utf-8"))
    allowed = {f: {h} for f, h in reg["hashes"].items()}
    for am in reg.get("amendments") or []:
        allowed.setdefault(am["file"], set()).add(am["to_sha256"])
    moved = [f for f in reg["hashes"] if sha(f) not in allowed[f]]
    if moved:
        raise SystemExit(f"REFUSED: V5 changed after it was frozen: {moved}")
    HB.check_gt_frozen()
    return reg


def reviewers_ready():
    reg = json.load(open(os.path.join(ROOT, "config", "reviewer_registry.json"),
                         encoding="utf-8"))
    active = [r for r in reg.get("reviewers") or [] if r.get("status") == "ACTIVE"]
    scoped = [r["reviewer_id"] for r in active if REVIEW_SCOPE in (r.get("scope") or [])]
    ok = len(set(scoped)) >= 2
    return ok, {"active_reviewers": len(active), "with_identity_annotation_scope": len(scoped),
                "status": "READY" if ok else "BLOCKED"}


def human_gt_frozen():
    ok, info = reviewers_ready()
    if not ok:
        return None, f"reviewer gate BLOCKED: {info}"
    if not os.path.exists(HUMAN_FROZEN):
        return None, "no ground_truth/FROZEN_HUMAN_VERIFIED_V2.json"
    fz = json.load(open(HUMAN_FROZEN, encoding="utf-8"))
    reg = json.load(open(os.path.join(ROOT, "config", "reviewer_registry.json"),
                         encoding="utf-8"))
    scoped = {r["reviewer_id"] for r in reg.get("reviewers") or []
              if r.get("status") == "ACTIVE" and REVIEW_SCOPE in (r.get("scope") or [])}
    a, b = fz.get("annotator_a"), fz.get("annotator_b")
    if not a or not b or a == b or a not in scoped or b not in scoped:
        return None, "annotators A and B must be two distinct scoped reviewers"
    for k in ("disagreements", "resolutions", "date", "footage", "version", "files",
              "files_by_clip", "frame_ranges"):
        if k not in fz:
            return None, f"FROZEN_HUMAN_VERIFIED_V2.json lacks {k}"
    for f, h in fz["files"].items():
        if hashlib.sha256(open(os.path.join(GT_DIR, f), "rb").read()).hexdigest() != h:
            return None, f"{f} changed after it was frozen"
    return fz, None


# ------------------------------------------------------------------ stages
def stage_select(cfgs):
    res = {"stage": "select", "benchmark_version": BENCHMARK_VERSION, "configs": cfgs,
           "reid": reid_status(), "clips": {}}
    for name in STAGES["select"]:
        print(name, CLIPS[name]["role"])
        res["clips"][name] = run_labelled(name, cfgs, os.path.join(GT_DIR, CLIPS[name]["gt"]))
    res["frozen_episodes"] = BENCH.run_episodes({k: cfgs[k] for k in cfgs})
    for k, v in res["frozen_episodes"].items():
        print("episodes", k, "dev", v["dev"], "test", v["test"])
    bad = []
    for name, c in res["clips"].items():
        r, v4 = c["results"]["V5"], c["results"]["V4"]
        if CLIPS[name]["role"] == "REGRESSION":
            if (r["IDF1"] or 0) < (v4["IDF1"] or 0) - 0.02:
                bad.append(f"{name}: IDF1 {r['IDF1']} < V4 {v4['IDF1']} - 0.02")
            if r["predicted_participants"] > v4["predicted_participants"]:
                bad.append(f"{name}: more participants than V4")
            if r["false_merges"] > v4["false_merges"]:
                bad.append(f"{name}: more false merges than V4")
        if r["cross_team_merges"] > 0:
            bad.append(f"{name}: cross-team merge")
    dev = res["clips"]["upload_85833c4c32"]["results"]
    if dev["V5"]["false_merges"] > dev["V4"]["false_merges"]:
        bad.append("dev: more false merges than V4")
    if res["frozen_episodes"]["V5"]["dev"].get("false_merges"):
        bad.append("dev episodes: a DIFFERENT_PLAYER merge")
    res["admissibility"] = {"rule": "on DEVELOPMENT + REGRESSION only: V5 must not lose more "
                                    "than 0.02 IDF1 to V4 on a regression clip, add "
                                    "participants or false merges there, merge across teams "
                                    "anywhere, add false merges on the dev clip, or merge a "
                                    "dev DIFFERENT_PLAYER episode",
                            "admissible": not bad, "violations": bad}
    print("ADMISSIBILITY", json.dumps(res["admissibility"], indent=1))
    json.dump(res, open(os.path.join(OUT, "v5_selection.json"), "w"), indent=1, default=str)
    print("written v5_selection.json")


def stage_freeze():
    if os.path.exists(PREREG):
        raise SystemExit("REFUSED: V5 is already registered; record an amendment instead")
    sel = json.load(open(os.path.join(OUT, "v5_selection.json"), encoding="utf-8"))
    if not sel["admissibility"]["admissible"]:
        raise SystemExit(f"REFUSED: V5 is not admissible on development / regression: "
                         f"{sel['admissibility']['violations']}")
    import subprocess
    try:
        code = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                              text=True).stdout.strip()
    except OSError:
        code = None
    c5 = PI.merge_config(dict(HB.raw_section(), mode=PI.MODE_V5))
    reviewer_reg = os.path.join(ROOT, "config", "reviewer_registry.json")
    reg = {"schema": "player_identity_v5_preregistration/1",
           "registered_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "what": "V5 (mode: v5) frozen after development + regression checks and before "
                   "any consumed or new clip was scored by V5",
           "code_version": {"git_head": code, "note": "uncommitted working tree: the file "
                            "hashes are the version"},
           "benchmark_version": BENCHMARK_VERSION,
           "hashes": {f: sha(f) for f in FROZEN_FILES},
           "reviewer_registry_sha256": hashlib.sha256(open(reviewer_reg, "rb").read())
           .hexdigest(),
           "reid": reid_status(), "reid_model_sha256": None,
           "v5_config": c5["v5"], "v4_config": c5["v4"],
           "splits": {name: {"role": c["role"], "gt": c["gt"]} for name, c in CLIPS.items()},
           "gates": GATES,
           "rules": ["the consumed clips are scored once, after this registration; supporting "
                     "evidence only",
                     "the new final test is scored once, only after the reviewer gate and "
                     "FROZEN_HUMAN_VERIFIED_V2.json exist",
                     "no threshold changes after a held-out number is seen"],
           "amendments": []}
    json.dump(reg, open(PREREG, "w"), indent=1, default=str)
    print("written", PREREG)


def stage_consumed(cfgs):
    reg = check_frozen()
    out_path = os.path.join(OUT, "v5_results_consumed.json")
    if os.path.exists(out_path):
        raise SystemExit(f"REFUSED: the consumed clips were already scored ({out_path})")
    res = {"stage": "consumed", "status": "CONSUMED_SUPPORTING_EVIDENCE",
           "registration": reg["hashes"], "clips": {}}
    for name in STAGES["consumed"]:
        print(name, CLIPS[name]["role"])
        res["clips"][name] = run_labelled(name, cfgs, os.path.join(GT_DIR, CLIPS[name]["gt"]))
    json.dump(res, open(out_path, "w"), indent=1, default=str)
    print("written", out_path)


def stage_newfootage(cfgs):
    reg = check_frozen()
    res = {"stage": "newfootage", "status": "LABEL_FREE_DIAGNOSTICS",
           "registration": reg["hashes"], "clips": {}}
    for name in STAGES["newfootage"]:
        meta = CLIPS[name]
        m, load = VB.load_clip(name)
        events = cut_events(m)
        out = {"meta": meta, "load": load, "camera_cuts": events, "results": {}}
        for cname, cfg in cfgs.items():
            t0 = time.perf_counter()
            doc = m.fork(cfg).finalize()
            r = label_free_v5(doc, m, meta["format"], events)
            r["resolver_ms_per_frame"] = round(1000 * (time.perf_counter() - t0) /
                                               max(1, m.frames_ingested), 3)
            out["results"][cname] = r
            print("  ", name, cname, json.dumps({k: r.get(k) for k in (
                "camera_cut_count", "tracks_after_cut", "confirmed_identity_coverage",
                "unconfirmed_share", "confirmed_identity_coverage_after_first_cut",
                "participants", "v5_decisions")}))
        res["clips"][name] = out
    json.dump(res, open(os.path.join(OUT, "v5_results_newfootage.json"), "w"), indent=1,
              default=str)
    print("written v5_results_newfootage.json")


def stage_final(cfgs):
    reg = check_frozen()
    fz, why = human_gt_frozen()
    if fz is None:
        raise SystemExit(f"REFUSED: the final test needs the human ground truth: {why}")
    out_path = os.path.join(OUT, "v5_results_final.json")
    if os.path.exists(out_path):
        raise SystemExit(f"REFUSED: the final test was already scored ({out_path})")
    res = {"stage": "final", "registration": reg["hashes"], "ground_truth": fz, "clips": {}}
    for name in STAGES["final"]:
        res["clips"][name] = run_labelled(name, cfgs, os.path.join(GT_DIR,
                                                                   fz["files_by_clip"][name]))
    json.dump(res, open(out_path, "w"), indent=1, default=str)
    print("written", out_path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=("select", "freeze", "consumed", "newfootage", "final"),
                    required=True)
    a = ap.parse_args()
    HB.check_gt_frozen()
    cfgs = configs()
    {"select": lambda: stage_select(cfgs), "freeze": stage_freeze,
     "consumed": lambda: stage_consumed(cfgs), "newfootage": lambda: stage_newfootage(cfgs),
     "final": lambda: stage_final(cfgs)}[a.stage]()


if __name__ == "__main__":
    main()
