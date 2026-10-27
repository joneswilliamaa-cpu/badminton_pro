"""
Identity V4 benchmark: legacy (= BASELINE v1, production) vs V3 (v3_rejected) vs V4
(candidate), with the V4 ablation B-G.

    python scripts/player_identity_v4_benchmark.py --stage select       # dev + regression
    python scripts/player_identity_v4_benchmark.py --stage freeze       # hash-register V4
    python scripts/player_identity_v4_benchmark.py --stage consumed     # once, after freeze
    python scripts/player_identity_v4_benchmark.py --stage newfootage   # label-free, dev/val
    python scripts/player_identity_v4_benchmark.py --stage final        # human GT only

ORDER AND DISCIPLINE
    select      DEVELOPMENT + REGRESSION only: every arm, the ablation, and the pre-declared
                simplest-arm rule (SELECTION_RULE). Nothing held out is read.
    freeze      writes outputs/player_identity_benchmark/V4_PREREGISTRATION.json: hashes of
                the V4 code, config, this script, the selection record, plus the gate
                thresholds (GATES). Refuses if a registration exists (amend, never rewrite).
    consumed    the two clips V3 was validated / tested on. Their outcome was seen during the
                V3 work and their labels are model-made, so they are CONSUMED: scored once,
                reported as supporting evidence, never a held-out result. Refuses before
                freeze or if V4 moved since.
    newfootage  the new development and validation segments: no human label exists, so only
                label-free diagnostics (counts, coverage, continuity, decisions).
    final       the new final held-out test. Refuses unless V4 is frozen and an independently
                double-annotated, adjudicated ground truth is frozen
                (ground_truth/FROZEN_V4_HUMAN.json). Scored once.

ARMS (brief section 29)
    A_legacy            mode legacy
    V3_rejected         mode v3_rejected (reference only; V3 is rejected)
    B_tracker_only      V4, no evidence channel at all: motion association only, no court,
                        no pose, no appearance, no lower body, no temporal reassociation
    C_plus_court        + court geometry (court-side crossing test, court association)
    D_plus_pose         + pose
    E_plus_appearance   + shirt appearance
    F_plus_lower_body   + lower-body appearance
    G_plus_temporal     + temporal reassociation over the long window
    H_plus_reid         NOT RUN: no approved person-ReID model exists (brief section 16)
    V4                  config/player_identity.yaml AS WRITTEN with mode candidate: the
                        configuration that ships as the candidate. `select` checks which arm it
                        reproduces exactly (resolution documents equal), and `freeze` refuses
                        unless that arm is the one the selection rule chose.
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


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


HB = _load("player_identity_hardening_benchmark")
CAL = HB.CAL
BENCH = HB.BENCH
V4CAL = _load("player_identity_v4_calibrate")
OUT = HB.OUT
GT_DIR = HB.GT_DIR
PERC = HB.PERC
PREREG = os.path.join(OUT, "V4_PREREGISTRATION.json")
HUMAN_FROZEN = os.path.join(GT_DIR, "FROZEN_V4_HUMAN.json")
BENCHMARK_VERSION = "v4-benchmark/1"

CLIPS = {
    # name: kind, role, format, gt (None = no label), note
    "upload_85833c4c32": {"kind": "analysis", "role": "DEVELOPMENT", "format": "doubles",
                          "gt": "reviews/upload_85833c4c32.v1_1.json"},
    "video5_s0": {"kind": "segment", "role": "REGRESSION", "format": "singles",
                  "gt": "video5_s0.json"},
    "upload_acde4ff912": {"kind": "analysis", "role": "REGRESSION", "format": "doubles",
                          "gt": "upload_acde4ff912.json"},
    "upload_0e46ae10d1": {"kind": "analysis", "role": "REGRESSION", "format": "singles",
                          "gt": "upload_0e46ae10d1.json"},
    "heldout_compilation_560": {"kind": "perception", "role": "CONSUMED_VALIDATION",
                                "format": "doubles", "gt": "heldout_compilation_560.json",
                                "perception": "heldout_compilation_560_full"},
    "heldout_ashith_1000": {"kind": "perception", "role": "CONSUMED_TEST", "format": "doubles",
                            "gt": "heldout_ashith_1000.json"},
    "v4_dev_compilation_120": {"kind": "perception", "role": "NEW_DEVELOPMENT",
                               "format": "doubles", "gt": None},
    "v4_val_ashith_140": {"kind": "perception", "role": "NEW_VALIDATION", "format": "doubles",
                          "gt": None},
    "v4_test_compilation_900": {"kind": "perception", "role": "NEW_FINAL_TEST",
                                "format": "doubles", "gt": None},
}
STAGES = {"select": ["upload_85833c4c32", "video5_s0", "upload_acde4ff912",
                     "upload_0e46ae10d1"],
          "consumed": ["heldout_compilation_560", "heldout_ashith_1000"],
          "newfootage": ["v4_dev_compilation_120", "v4_val_ashith_140"],
          "final": ["v4_test_compilation_900"]}

# ------------------------------------------------------------------ pre-declared rules
SELECTION_RULE = (
    "Among the V4 arms B-G, on DEVELOPMENT + REGRESSION data only: an arm is admissible if "
    "(1) on every regression clip its IDF1 >= legacy IDF1 - 0.02, its participants equal "
    "legacy's, and it has no more false merges than legacy; (2) on the development clip it "
    "has no cross-team merge and no more false merges than legacy. The chosen arm is the "
    "SIMPLEST admissible arm (B < C < ... < G) whose development IDF1 is within 0.01 of the "
    "best admissible development IDF1. If no arm is admissible, none is chosen.")

GATES = {
    "G01_independent_human_ground_truth": "a frozen V4 ground truth exists with annotator A and "
        "annotator B (both from config/reviewer_registry.json, neither the system), recorded "
        "disagreements and resolutions, reviewer, date, footage and version",
    "G02_new_held_out_footage_evaluated": "the NEW_FINAL_TEST clip was scored once on that "
        "frozen human ground truth, after the V4 freeze",
    "G03_same_kit_teammates": "on the final test, every team's (same-kit) IDF1 >= 0.70 and "
        ">= legacy's, and same-team merges <= legacy's",
    "G04_no_cross_team_merges": "0 cross-team merges on every evaluated clip",
    "G05_idf1_not_regressed": "IDF1 >= legacy IDF1 - 0.02 on the final test and on every "
        "regression clip",
    "G06_coverage_not_collapsed": "coverage >= legacy coverage - 0.05 on the final test and on "
        "every regression clip",
    "G07_singles": "on every singles clip: IDF1 >= legacy - 0.02 and exactly 2 participants",
    "G08_doubles": "on every doubles clip with labels: IDF1 >= legacy - 0.02 and exactly 4 "
        "participants",
    "G09_player_count": "predicted participants == expected on every evaluated clip",
    "G10_background_not_promoted": "0 non-player observations with a participant id and 0 "
        "false player identities on every evaluated clip",
    "G11_switches_not_regressed": "identity switches <= legacy on the final test and every "
        "regression clip",
    "G12_fragmentation_not_regressed": "fragmentation <= legacy * 1.10 + 1 on the final test "
        "and every regression clip",
    "G13_speed_validation": "kinematic validity tests pass and every published peak speed is "
        "<= 12.42 m/s",
    "G14_invalid_kinematics_excluded": "published analytics count no INVALID step "
        "(hardening h18/h19, V4 v20/v21)",
    "G15_stroke_ownership_player_id": "downstream stroke ownership test passes "
        "(layer test_17)",
    "G16_rally_ownership_player_id": "rally ownership tests pass (layer test_18, hardening h21)",
    "G17_dashboard_player_id": "dashboard tests pass and the live dashboard shows persistent "
        "players (layer test_20, V4 v23, live check)",
    "G18_ai_coach_validated_identities": "AI Coach context states identity status and validity "
        "(hardening h22) and the live coach answers from persistent players",
    "G19_performance_budget": "V4 identity post-pass <= 2x legacy ms/frame, end-to-end FPS "
        "drop <= 1%, no GPU use by the identity layer",
    "G20_regression_tests": "every identity / analytics / downstream suite passes",
    "G21_frozen_artifacts": "every pinned / frozen hash matches (or carries a documented "
        "amendment)",
    "G22_labels_independently_reviewed": "the benchmark labels used for G02-G12 are the "
        "independently double-annotated ones, not model-made",
}


# ------------------------------------------------------------------ configurations
def configs():
    raw = HB.raw_section()
    v4 = CAL.deep(raw, {"mode": PI.MODE_CANDIDATE})
    no_extra = {"lower_body": False, "v4": {"temporal_reassociation": False},
                "temporal": {"enabled": False}}
    out = {"A_legacy": CAL.deep(raw, {"mode": PI.MODE_LEGACY}),
           "V3_rejected": CAL.deep(raw, {"mode": PI.MODE_V3})}
    steps = [("B_tracker_only", CAL.ABLATIONS["A_motion"]),
             ("C_plus_court", CAL.ABLATIONS["B_motion_court"]),
             ("D_plus_pose", CAL.ABLATIONS["C_motion_court_pose"]),
             ("E_plus_appearance", CAL.ABLATIONS["D_motion_court_pose_appearance"])]
    for name, ab in steps:
        out[name] = CAL.deep(CAL.deep(v4, ab), no_extra)
    out["F_plus_lower_body"] = CAL.deep(CAL.deep(v4, CAL.ABLATIONS[
        "D_motion_court_pose_appearance"]), {"v4": {"temporal_reassociation": False},
                                             "temporal": {"enabled": False}})
    out["G_plus_temporal"] = CAL.deep(CAL.deep(v4, CAL.ABLATIONS[
        "D_motion_court_pose_appearance"]), {"v4": {"temporal_reassociation": True},
                                             "temporal": {"enabled": True}})
    out["V4"] = v4
    return out


V4_ARMS = ("B_tracker_only", "C_plus_court", "D_plus_pose", "E_plus_appearance",
           "F_plus_lower_body", "G_plus_temporal")
MAIN_ARMS = ("A_legacy", "V3_rejected", "V4")


# ------------------------------------------------------------------ inputs
def load_clip(name):
    meta = CLIPS[name]
    if meta["kind"] != "perception":
        if name not in HB.CLIPS:
            raise SystemExit(f"unknown clip {name}")
        return HB.load_clip(name)
    perc = meta.get("perception", name)
    if perc != name:
        # a reprocessed clip is used only after scripts/player_identity_verify_reprocess.py
        # showed its labelled prefix is identical to the run the labels were written on
        ver = os.path.join(PERC, f"{perc}.verification.json")
        if not os.path.exists(ver) or json.load(open(ver, encoding="utf-8"))[
                "verdict"] != "VERIFIED":
            raise SystemExit(f"REFUSED: {perc} is not VERIFIED ({ver})")
    pm = json.load(open(os.path.join(PERC, f"{perc}.meta.json"), encoding="utf-8"))
    video = pm["video"] if os.path.isabs(pm["video"]) else os.path.join(ROOT, pm["video"])
    t0 = time.perf_counter()
    m = PI.PlayerIdentityManager(HB.INGEST_CFG, video_id=name, fps=IO.cap_fps(video))
    for rec in IO.iter_jsonl(os.path.join(PERC, f"{perc}.jsonl")):
        m.update(rec)
    t1 = time.perf_counter()
    info = IO.add_appearance(m, video)
    return m, {"perception": perc, "perception_meta": pm,
               "ingest_seconds": round(t1 - t0, 3),
               "video_pass_seconds": round(time.perf_counter() - t1, 3),
               "frames": m.frames_ingested, "appearance_crops": info.get("crops_embedded"),
               "lower_body_crops": info.get("lower_body_crops"),
               "scene_cuts": info.get("scene_cuts")}


# ------------------------------------------------------------------ V4 metrics
NOT_CERTAIN = (PI.IDENTITY_UNCERTAIN, PI.RECOVERY_PENDING)


def continuity(pred, tab, m, min_run=15):
    """Tracker-consistent intervals: maximal runs of one raw track over which the labelled
    person does not change (the tracker was right there). PRESERVED when the run carries one
    non-null predicted id throughout; every id change inside a run is an UNNECESSARY split."""
    runs = preserved = splits = split_runs = 0
    covered = total = 0
    for tid, obs in m.tracks.items():
        cur, seq = None, []

        def close():
            nonlocal runs, preserved, splits, split_runs, covered, total
            if len(seq) < min_run:
                return
            runs += 1
            ids = [pred.get(k) for k in seq]
            ch = sum(1 for a, b in zip(ids, ids[1:]) if a != b)
            splits += ch
            split_runs += ch > 0
            preserved += (ch == 0 and ids[0] is not None)
            covered += sum(1 for x in ids if x is not None)
            total += len(ids)
        for o in obs:
            if not o.real:
                continue
            lab = tab.get((o.frame, tid))
            person = lab[0] if lab and lab[2] == "PERSON" and lab[3] == "PLAYER" else None
            if person != cur:
                close()
                cur, seq = person, []
            if person is not None:
                seq.append((o.frame, tid))
        close()
    return {"tracker_consistent_intervals": runs,
            "tracker_consistent_intervals_preserved": preserved,
            "preserved_rate": round(preserved / runs, 4) if runs else None,
            "tracklets_unnecessarily_split": split_runs,
            "unnecessary_id_changes": splits,
            "coverage_inside_tracker_consistent_intervals":
                round(covered / total, 4) if total else None}


def frame_states(doc, tab):
    res = PI.Resolution(doc)
    c = collections.Counter()
    for (f, tid), lab in tab.items():
        if lab[2] == "PERSON" and lab[3] == "PLAYER":
            c[res.canonical_state(tid, f)] += 1
    n = sum(c.values())
    return {"frame_states": dict(c),
            "identity_uncertainty_rate_frames":
                round(sum(c[s] for s in NOT_CERTAIN) / n, 4) if n else None,
            "identity_conflict_rate_frames":
                round(c[PI.IDENTITY_CONFLICT] / n, 4) if n else None,
            "identity_conflict_tracklets": sum(
                1 for e in doc["track_map"] if e.get("canonical_state") == PI.IDENTITY_CONFLICT)}


def reassociation(doc, m, tab):
    """V4 only: reassociations judged against the labels (SWAP/SWITCH = success)."""
    if doc.get("identity_version") != "v4":
        return None
    ctx = int(PI.merge_config(dict(HB.raw_section(), mode=PI.MODE_CANDIDATE))["v4"][
        "context_frames"])
    pairs = V4CAL.label_v4_pairs(m, doc, tab, ctx)
    out = collections.Counter()
    for p in pairs.values():
        conflict = p["verdict"] == PI.TRACKER_CONFLICT
        if p["gt"] in ("SWAP", "SWITCH"):
            out["tracker_swaps_labelled"] += 1
            out["swaps_reassociated" if conflict else
                "swaps_preserved_uncertain" if p["uncertain"] else
                "swaps_preserved_confident"] += 1
        elif p["gt"] == "CONTINUE":
            out["continues_labelled"] += 1
            if conflict:
                out["false_reassociations"] += 1
        elif conflict:
            out["reassociations_unverifiable"] += 1
    return dict(out)


def score(doc, m, gt, fmt, dt):
    r = HB.score(doc, m, gt, fmt, dt)
    tab = BENCH.gt_table(gt, m)
    pred, _parts, _tls = BENCH.predictions_from_doc(doc, m)
    r.update(continuity(pred, tab, m))
    r.update(frame_states(doc, tab))
    r["reassociation"] = reassociation(doc, m, tab)
    r["v4_crossing_decisions"] = doc["stats"].get("v4_crossing_decisions")
    r["identity_version"] = doc.get("identity_version")
    return r


# ------------------------------------------------------------------ label-free diagnostics
def in_court(c, margin=0.5):
    return c is not None and -margin <= c[0] <= 6.1 + margin and -margin <= c[1] <= 13.4 + margin


def label_free(doc, m, fmt):
    """No ground truth: what can be said without one. The denominator (real in-court
    observations of the raw tracks) is the same for every arm."""
    res = PI.Resolution(doc)
    seen = covered = 0
    states = collections.Counter()
    changes = long_tracks = kept = 0
    for tid, obs in m.tracks.items():
        ids = []
        for o in obs:
            if o.real and in_court(o.court):
                seen += 1
                pid = res.player_id(tid, o.frame)
                covered += pid is not None
                states[res.canonical_state(tid, o.frame)] += 1
                ids.append(pid)
        if len(ids) >= 15:
            long_tracks += 1
            changes += sum(1 for a, b in zip(ids, ids[1:]) if a != b)
            top = collections.Counter(x for x in ids if x is not None).most_common(1)
            kept += (top[0][1] if top else 0)
    n_long = sum(len([o for o in obs if o.real and in_court(o.court)])
                 for obs in m.tracks.values()
                 if len([o for o in obs if o.real and in_court(o.court)]) >= 15)
    return {"in_court_observations": seen,
            "participant_id_coverage": round(covered / seen, 4) if seen else None,
            "frame_states": dict(states),
            "uncertainty_rate": round(sum(states[s] for s in NOT_CERTAIN) / seen, 4)
            if seen else None,
            "conflict_rate": round(states[PI.IDENTITY_CONFLICT] / seen, 4) if seen else None,
            "raw_tracks_ge_15_obs": long_tracks,
            "id_changes_within_raw_tracks": changes,
            "majority_id_share_within_raw_tracks": round(kept / n_long, 4) if n_long else None,
            "participants": len(res.participants()),
            "expected_participants": PI.EXPECTED_PLAYERS.get(fmt),
            "player_count": doc["player_count"],
            "v4_crossing_decisions": doc["stats"].get("v4_crossing_decisions"),
            "kinematic_jumps": doc["stats"].get("kinematic_jumps"),
            "identity_version": doc.get("identity_version")}


# ------------------------------------------------------------------ guards
def sha(path):
    return hashlib.sha256(open(os.path.join(ROOT, path), "rb").read()).hexdigest()


FROZEN_FILES = ("src/identity/player_identity.py", "src/identity/player_identity_io.py",
                "config/player_identity.yaml", "src/components/kinematic_validity.py",
                "src/components/player_identity.py",
                "scripts/player_identity_v4_benchmark.py",
                "scripts/player_identity_v4_calibrate.py",
                "outputs/player_identity_benchmark/v4_dev_selection.json",
                "outputs/player_identity_benchmark/v4_selection.json")


def check_frozen():
    if not os.path.exists(PREREG):
        raise SystemExit("REFUSED: V4 is not frozen (run --stage freeze first)")
    reg = json.load(open(PREREG, encoding="utf-8"))
    allowed = {f: {h} for f, h in reg["hashes"].items()}
    for am in reg.get("amendments") or []:
        allowed.setdefault(am["file"], set()).add(am["to_sha256"])
    moved = [f for f in reg["hashes"] if sha(f) not in allowed[f]]
    if moved:
        raise SystemExit(f"REFUSED: V4 changed after it was frozen: {moved}")
    HB.check_gt_frozen()
    return reg


def human_gt_frozen():
    """The final stage needs a frozen, independently double-annotated ground truth."""
    if not os.path.exists(HUMAN_FROZEN):
        return None, "no ground_truth/FROZEN_V4_HUMAN.json"
    fz = json.load(open(HUMAN_FROZEN, encoding="utf-8"))
    reg = json.load(open(os.path.join(ROOT, "config", "reviewer_registry.json"),
                         encoding="utf-8"))
    known = {r.get("reviewer_id") for r in reg.get("reviewers") or []
             if r.get("status") == "ACTIVE"}
    a, b = fz.get("annotator_a"), fz.get("annotator_b")
    if not a or not b or a == b or a not in known or b not in known:
        return None, "annotators A and B must be two distinct registered reviewers"
    for k in ("disagreements", "resolutions", "date", "footage", "version", "files",
              "files_by_clip"):
        if k not in fz:
            return None, f"FROZEN_V4_HUMAN.json lacks {k}"
    for f, h in fz["files"].items():
        if hashlib.sha256(open(os.path.join(GT_DIR, f), "rb").read()).hexdigest() != h:
            return None, f"{f} changed after it was frozen"
    return fz, None


# ------------------------------------------------------------------ stages
KEYS = ("IDF1", "IDP", "IDR", "coverage", "false_merges", "same_team_merges",
        "cross_team_merges", "false_splits", "id_switches", "fragmentation",
        "predicted_participants", "preserved_rate", "tracklets_unnecessarily_split",
        "identity_uncertainty_rate_frames", "identity_conflict_tracklets")


def run_labelled(name, cfgs, gt_path):
    meta = CLIPS[name]
    m, load = load_clip(name)
    gt = json.load(open(gt_path, encoding="utf-8"))
    out = {"meta": meta, "load": load, "gt": os.path.relpath(gt_path, ROOT),
           "results": {}}
    docs = {}
    for cname, cfg in cfgs.items():
        t0 = time.perf_counter()
        doc = m.fork(cfg).finalize()
        dt = time.perf_counter() - t0
        docs[cname] = json.dumps(doc["track_map"], sort_keys=True, default=str)
        out["results"][cname] = score(doc, m, gt, meta["format"], dt)
        if cname in MAIN_ARMS:
            json.dump(doc, open(os.path.join(OUT, f"{name}_V4BENCH_{cname}_resolution.json"),
                                "w"), indent=1, default=str)
        r = out["results"][cname]
        print("   %-20s" % cname, " ".join(f"{k}={r.get(k)}" for k in KEYS))
    if "V4" in docs:
        out["v4_configuration_equals"] = [a for a in V4_ARMS if docs.get(a) == docs["V4"]]
    return out


def admissible(sel_results):
    clips = sel_results["clips"]
    dev = clips["upload_85833c4c32"]["results"]
    why = {}
    for arm in V4_ARMS:
        bad = []
        for name, c in clips.items():
            r, leg = c["results"][arm], c["results"]["A_legacy"]
            if CLIPS[name]["role"] == "REGRESSION":
                if (r["IDF1"] or 0) < (leg["IDF1"] or 0) - 0.02:
                    bad.append(f"{name}: IDF1 {r['IDF1']} < legacy {leg['IDF1']} - 0.02")
                if r["predicted_participants"] != leg["predicted_participants"]:
                    bad.append(f"{name}: participants {r['predicted_participants']} != "
                               f"{leg['predicted_participants']}")
                if r["false_merges"] > leg["false_merges"]:
                    bad.append(f"{name}: false merges {r['false_merges']} > "
                               f"{leg['false_merges']}")
        if dev[arm]["cross_team_merges"] > 0:
            bad.append("dev: cross-team merge")
        if dev[arm]["false_merges"] > dev["A_legacy"]["false_merges"]:
            bad.append("dev: more false merges than legacy")
        why[arm] = bad
    ok = [a for a in V4_ARMS if not why[a]]
    if not ok:
        return None, why
    best = max(dev[a]["IDF1"] or 0 for a in ok)
    chosen = next(a for a in ok if (dev[a]["IDF1"] or 0) >= best - 0.01)
    return chosen, why


def stage_select(cfgs):
    res = {"stage": "select", "benchmark_version": BENCHMARK_VERSION, "configs": cfgs,
           "clips": {}}
    for name in STAGES["select"]:
        print(name, CLIPS[name]["role"])
        res["clips"][name] = run_labelled(name, cfgs, os.path.join(GT_DIR, CLIPS[name]["gt"]))
    res["frozen_episodes"] = BENCH.run_episodes({k: cfgs[k] for k in MAIN_ARMS})
    for k, v in res["frozen_episodes"].items():
        print("episodes", k, "dev", v["dev"], "test", v["test"])
    chosen, why = admissible(res)
    # the arms the shipped V4 configuration reproduces exactly on EVERY selection clip
    equal = set(V4_ARMS)
    for c in res["clips"].values():
        equal &= set(c.get("v4_configuration_equals") or [])
    res["selection"] = {"rule": SELECTION_RULE, "chosen_arm": chosen, "inadmissible_because": why,
                        "configuration_reproduces_arms": sorted(equal),
                        "matches_configuration": chosen in equal}
    print("SELECTION", json.dumps(res["selection"], indent=1))
    json.dump(res, open(os.path.join(OUT, "v4_selection.json"), "w"), indent=1, default=str)
    print("written v4_selection.json")


def stage_freeze():
    if os.path.exists(PREREG):
        raise SystemExit("REFUSED: V4 is already registered; record an amendment instead")
    sel = json.load(open(os.path.join(OUT, "v4_selection.json"), encoding="utf-8"))
    if not sel["selection"]["matches_configuration"]:
        raise SystemExit(f"REFUSED: the selection rule chose {sel['selection']['chosen_arm']}, "
                         "but config/player_identity.yaml reproduces "
                         f"{sel['selection']['configuration_reproduces_arms']}: set the "
                         "configuration from the selection record, re-run select, then freeze")
    import subprocess
    try:
        code = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                              text=True).stdout.strip()
    except OSError:
        code = None
    c4 = PI.merge_config(dict(HB.raw_section(), mode=PI.MODE_CANDIDATE))
    reg = {"schema": "player_identity_v4_preregistration/1",
           "registered_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "what": "V4 (mode: candidate) frozen after development + regression selection and "
                   "before any consumed or new held-out clip was scored by V4",
           "code_version": {"git_head": code, "note": "the working tree is uncommitted; the "
                            "file hashes below are the version"},
           "benchmark_version": BENCHMARK_VERSION,
           "hashes": {f: sha(f) for f in FROZEN_FILES},
           "v4_config": c4["v4"],
           "evidence_weights": {k: c4["swap"][k] for k in (
               "appearance_weight", "lower_body_weight", "pose_weight", "motion_weight",
               "reid_weight", "require_appearance_channel")},
           "feature_configuration": {k: c4[k] for k in ("court_geometry", "motion", "pose",
                                                         "appearance", "lower_body", "reid")},
           "reid_model": None,
           "selection": sel["selection"],
           "splits": {name: {"role": c["role"], "gt": c["gt"]} for name, c in CLIPS.items()},
           "gates": GATES,
           "rules": ["the consumed clips are scored once, after this registration, and are "
                     "supporting evidence only",
                     "the new final test is scored once, only on a frozen human ground truth "
                     "(FROZEN_V4_HUMAN.json), after this registration",
                     "no threshold may be changed after a held-out number is seen; a change is "
                     "an amendment that voids every later held-out claim"],
           "amendments": []}
    json.dump(reg, open(PREREG, "w"), indent=1)
    print("written", PREREG)


def stage_consumed(cfgs):
    reg = check_frozen()
    out_path = os.path.join(OUT, "v4_results_consumed.json")
    if os.path.exists(out_path):
        raise SystemExit(f"REFUSED: the consumed clips were already scored ({out_path})")
    res = {"stage": "consumed", "status": "CONSUMED_SUPPORTING_EVIDENCE",
           "note": "V3 was validated and tested on these clips and their labels are "
                   "model-made: not a held-out result", "registration": reg["hashes"],
           "clips": {}}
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
        if not os.path.exists(os.path.join(PERC, f"{name}.meta.json")):
            res["clips"][name] = {"status": "PERCEPTION_NOT_AVAILABLE"}
            print(name, "perception not available")
            continue
        m, load = load_clip(name)
        out = {"meta": meta, "load": load, "results": {}}
        for cname in MAIN_ARMS:
            doc = m.fork(cfgs[cname]).finalize()
            out["results"][cname] = label_free(doc, m, meta["format"])
            print("  ", name, cname, json.dumps({k: out["results"][cname][k] for k in (
                "participant_id_coverage", "uncertainty_rate", "conflict_rate",
                "id_changes_within_raw_tracks", "majority_id_share_within_raw_tracks",
                "participants", "v4_crossing_decisions")}))
        res["clips"][name] = out
    json.dump(res, open(os.path.join(OUT, "v4_results_newfootage.json"), "w"), indent=1,
              default=str)
    print("written v4_results_newfootage.json")


def stage_final(cfgs):
    reg = check_frozen()
    fz, why = human_gt_frozen()
    if fz is None:
        raise SystemExit(f"REFUSED: the final test needs a frozen human ground truth: {why}")
    out_path = os.path.join(OUT, "v4_results_final.json")
    if os.path.exists(out_path):
        raise SystemExit(f"REFUSED: the final test was already scored ({out_path})")
    res = {"stage": "final", "registration": reg["hashes"], "ground_truth": fz, "clips": {}}
    for name in STAGES["final"]:
        res["clips"][name] = run_labelled(name, {k: cfgs[k] for k in MAIN_ARMS},
                                          os.path.join(GT_DIR, fz["files_by_clip"][name]))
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
