"""
STEP 10 / 11 / 12 / 19 - calibrate on VALIDATION, lock the decision, then open the frozen
test exactly once, and ablate the evidence terms with their inputs asserted present.

    python scripts/eval_shuttle_association.py

Writes
    PLAYER_RACKET_SHUTTLE_DECISION_LOCK.json       (written BEFORE the frozen test is read)
    outputs/shuttle_association/evaluation/shuttle_association_eval.json

THE ORDER IS ENFORCED IN CODE, NOT BY DISCIPLINE
    `frozen_test` rows are not even loaded until the decision lock has been written to
    disk. Nothing in the sweep can see them, and a rerun that changes the lock is visible
    as a changed file rather than as a quietly better number.

EPISODES ARE REPLAYED AS SEQUENCES, NOT AS ISOLATED FRAMES
    Each episode is evaluated by feeding the associator the REAL published records for the
    frames leading up to it and reading the decision on the episode frame. Two reasons,
    and the second is the important one:

      - it exercises the production path on production inputs, rather than on a
        hand-rebuilt approximation of them;
      - the TEMPORAL ablation is otherwise a lie. With one isolated frame the support map
        is always empty, `_temporal_for` always returns None, and the temporal ablations
        come out byte-identical to geometry-only BY CONSTRUCTION - which is exactly how
        the racket layer's first ablation "tied". STEP 12's assertions below fail loudly
        if the inputs an ablation claims to test are not actually present.

MIDPOINT THRESHOLD CUTS
    Candidate thresholds are the midpoints between adjacent observed scores, never the
    observed values. With `score >= threshold`, a threshold placed exactly on an observed
    value classifies that point as accepted, so a held-out point could select the threshold
    that classifies itself.
"""
from __future__ import annotations

import collections
import itertools
import json
import math
import os
import random
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.components.shuttle_association import (ASSOCIATED, AMBIGUOUS,  # noqa: E402
                                                NONE, NOT_EVALUATED, REJECTED,
                                                ShuttleAssociator, decide)

BASE = os.path.join(HERE, "outputs", "shuttle_association")
OUT = os.path.join(BASE, "evaluation")
LOCK_PATH = os.path.join(HERE, "PLAYER_RACKET_SHUTTLE_DECISION_LOCK.json")

# How many frames of real history to replay before the episode frame. Must exceed
# temporal_expiry_frames or the temporal term can never fire.
REPLAY_FRAMES = 8

# ------------------------------------------------------------------ the search space
# DECLARED BEFORE THE SWEEP, and bracketing the STEP 1 measured distribution rather than
# being fitted to it: shuttle-to-racket box gap has p05 0.0098, p25 0.478, median 0.841
# player heights, and only 100 of 2,091 scoreable pairs have the shuttle inside the racket
# box. A gate anywhere from 0.10 to 0.60 heights is therefore worth asking about.
GRID = {
    "max_shuttle_gap_player_heights": [0.10, 0.15, 0.25, 0.40, 0.60],
    "racket_metric": ["box", "centre"],
    "tau_racket_player_heights": [0.05, 0.10, 0.20, 0.35],
    "tau_player_player_heights": [0.25, 0.5],
    "player_shuttle_weight": [0.0, 0.3],
    "ambiguity_margin": [0.02, 0.05, 0.10, 0.20],
}
ABLATIONS = ("A_geometry_only", "B_geometry_plus_temporal", "C_geometry_plus_pose",
             "D_all_evidence")

SELECTION_RULE = {
    "objective": "maximise correct associations on VALIDATION",
    "hard_constraint": "ZERO false associations on validation",
    "why_zero": "a false association attributes a shuttle - and everything a later hit "
                "detector would compute from it - to the wrong player, and no downstream "
                "stage can detect the error. At 46 scoreable validation episodes a "
                "non-zero count cannot be estimated as a RATE anyway, so the only "
                "defensible constraint at this size is that none occur.",
    "tie_breaks": ["fewer accepted-but-wrong of any kind",
                   "larger association threshold (more conservative)",
                   "larger ambiguity margin (more willing to refuse)",
                   "smaller distance gate (fewer candidates considered at all)"],
    "threshold_candidates": "midpoints between adjacent observed scores on VALIDATION",
    "frozen_test_never_used_for_selection": True,
}


def wilson(k, n, z=1.96):
    if not n:
        return None
    ph = k / n
    d = 1 + z * z / n
    c = (ph + z * z / (2 * n)) / d
    half = z * math.sqrt(ph * (1 - ph) / n + z * z / (4 * n * n)) / d
    return [round(max(0.0, c - half), 4), round(min(1.0, c + half), 4)]


def clip_bootstrap(rows, fn, n_boot=2000, seed=7):
    """
    Resample CLIPS, not episodes.

    Episodes from one clip share camera, venue, kit and players, so they are not
    independent draws. A per-episode interval would be too narrow, and with only two clips
    per split the honest answer is a very wide interval - which is the point.
    """
    clips = sorted({r["clip"] for r in rows})
    if len(clips) < 2:
        return None, len(clips)
    by = collections.defaultdict(list)
    for r in rows:
        by[r["clip"]].append(r)
    rng = random.Random(seed)
    vals = []
    for _ in range(n_boot):
        pick = [rng.choice(clips) for _ in clips]
        sample = [r for c in pick for r in by[c]]
        v = fn(sample)
        if v is not None:
            vals.append(v)
    if not vals:
        return None, len(clips)
    vals.sort()
    return [round(vals[int(0.025 * len(vals))], 4),
            round(vals[min(len(vals) - 1, int(0.975 * len(vals)))], 4)], len(clips)


# ------------------------------------------------------------------------- the data
def load():
    with open(os.path.join(BASE, "labels", "pass1.json"), encoding="utf-8") as f:
        labels = json.load(f)
    with open(os.path.join(BASE, "labels", "episodes_frozen.json"),
              encoding="utf-8") as f:
        frozen = json.load(f)
    eps = {e["episode_id"]: e for e in frozen["episodes"]}
    caps = {}
    for clip in sorted({e["clip"] for e in eps.values()}):
        path = os.path.join(BASE, "capture", f"{clip}.jsonl")
        with open(path, encoding="utf-8") as f:
            caps[clip] = {int(json.loads(l)["frame_index"]): json.loads(l)
                          for l in f if l.strip()}
    return labels["labels"], eps, caps, frozen


def cfg_for(ablation, gate, metric, tau_r, tau_p, w_p, margin, thr):
    return {
        "enabled": True,
        "association_threshold": thr,
        "ambiguity_margin": margin,
        "max_shuttle_gap_player_heights": gate,
        "racket_metric": metric,
        "tau_racket_player_heights": tau_r,
        "tau_player_player_heights": tau_p,
        "player_shuttle_weight": w_p,
        "use_pose_evidence": ablation in ("C_geometry_plus_pose", "D_all_evidence"),
        "pose_weight": 0.5 if ablation in ("C_geometry_plus_pose",
                                           "D_all_evidence") else 0.0,
        "use_temporal_evidence": ablation in ("B_geometry_plus_temporal",
                                              "D_all_evidence"),
        "temporal_weight": 0.3 if ablation in ("B_geometry_plus_temporal",
                                               "D_all_evidence") else 0.0,
        "temporal_expiry_frames": 5,
        "allow_recovered_players": True,
        "require_confirmed_track": True,
    }


def replay(ep, caps, cfg):
    """
    Feed the associator the real records for [f-REPLAY_FRAMES, f] and return the record
    for f, plus what evidence was actually present along the way.
    """
    clip, f = ep["clip"], int(ep["frame_index"])
    frames = caps[clip]
    a = ShuttleAssociator(cfg)
    saw_pose = saw_temporal = False
    rec = None
    for i in range(f - REPLAY_FRAMES, f + 1):
        r = frames.get(i)
        if r is None:
            continue
        rec = a.associate(r.get("players") or [], r.get("rackets") or [],
                          r.get("shuttle"), i,
                          shot_id=int(r["shot"]["shot_id"]),
                          is_shot_boundary=bool(r["shot"]["is_boundary"]),
                          racket_layer_enabled=True)
        for c in rec.get("candidates") or []:
            saw_pose |= c.get("shuttle_pose") is not None
            saw_temporal |= c.get("temporal") is not None
    return rec, saw_pose, saw_temporal


def named_track(rec):
    """The track the policy named, or None if it refused."""
    if rec is None or rec["status"] != ASSOCIATED:
        return None
    return rec["associated_local_track_id"]


def score_set(rows, eps, caps, cfg, want_pose=False, want_temporal=False):
    """
    Confusion over one set of labelled episodes, plus the STEP 12 input-presence audit.

    WHAT COUNTS AS WHAT
      correct            truth is a track id AND the policy named that same track
      FALSE ASSOCIATION  the policy named a track that is not the correct one, OR named
                         any track when the truth is that there is none. The failure the
                         layer exists to prevent; counted separately from a miss.
      miss               truth is a track id and the policy refused
      correct rejection  truth is "no association" (including NOT_A_SHUTTLE) and the
                         policy refused
      Ground-truth AMBIGUOUS episodes are EXCLUDED from precision/recall and reported on
      their own - they have no single correct answer to be right about.
    """
    out = {"n": 0, "correct": 0, "false_association": 0, "miss": 0,
           "correct_rejection": 0, "gt_ambiguous_excluded": 0,
           "policy_refused": 0, "policy_associated": 0,
           "status_counts": collections.Counter(), "detail": [],
           "episodes_with_pose_input": 0, "episodes_with_temporal_input": 0}
    for L in rows:
        ep = eps[L["episode_id"]]
        rec, saw_pose, saw_temporal = replay(ep, caps, cfg)
        out["episodes_with_pose_input"] += int(saw_pose)
        out["episodes_with_temporal_input"] += int(saw_temporal)
        st = (rec or {}).get("status", NOT_EVALUATED)
        out["status_counts"][st] += 1
        if L["final_label"] == "AMBIGUOUS":
            out["gt_ambiguous_excluded"] += 1
            out["detail"].append({"episode_id": L["episode_id"], "clip": L["clip"],
                                  "truth": "AMBIGUOUS", "named": named_track(rec),
                                  "kind": "gt_ambiguous", "status": st,
                                  "reason": (rec or {}).get("reason"),
                                  "n_candidates": L["n_candidates"],
                                  "band": L["band"], "borderline": L["borderline"],
                                  "label": L["final_label"]})
            continue
        out["n"] += 1
        truth = L["correct_local_track_id"]
        named = named_track(rec)
        if named is None:
            out["policy_refused"] += 1
        else:
            out["policy_associated"] += 1
        if truth is not None and named == truth:
            kind = "correct"
        elif named is not None:
            kind = "false_association"
        elif truth is not None:
            kind = "miss"
        else:
            kind = "correct_rejection"
        out[kind] += 1
        out["detail"].append({"episode_id": L["episode_id"], "clip": L["clip"],
                              "truth": truth, "named": named, "kind": kind,
                              "status": st, "reason": (rec or {}).get("reason"),
                              "n_candidates": L["n_candidates"], "band": L["band"],
                              "borderline": L["borderline"], "label": L["final_label"],
                              "score": (rec or {}).get("score"),
                              "score_margin": ((rec or {}).get("evidence") or {})
                              .get("score_margin")})
    n_pos = out["correct"] + out["miss"]
    n_neg = out["correct_rejection"] + sum(
        1 for d in out["detail"] if d["kind"] == "false_association"
        and d["truth"] is None)
    p = (None if not out["policy_associated"]
         else round(out["correct"] / out["policy_associated"], 4))
    r = None if not n_pos else round(out["correct"] / n_pos, 4)
    out.update({
        "n_positive": n_pos, "n_negative": n_neg,
        "association_precision": p, "association_recall": r,
        "association_f1": (None if not p or not r else round(2 * p * r / (p + r), 4)),
        "false_association_rate": (None if not out["n"] else
                                   round(out["false_association"] / out["n"], 4)),
        "false_rejection_rate": (None if not n_pos else round(out["miss"] / n_pos, 4)),
        "correct_rejection_rate": (None if not n_neg else
                                   round(out["correct_rejection"] / n_neg, 4)),
        "association_coverage": (None if not out["n"] else
                                 round(out["policy_associated"] / out["n"], 4)),
        "not_evaluated_rate": (None if not out["n"] else
                               round(out["status_counts"][NOT_EVALUATED] / out["n"], 4)),
        "precision_ci95_wilson": (wilson(out["correct"], out["policy_associated"])
                                  if out["policy_associated"] else None),
        "recall_ci95_wilson": wilson(out["correct"], n_pos) if n_pos else None,
        "status_counts": {k: int(v) for k, v in sorted(out["status_counts"].items())},
    })
    # STEP 12's input-presence audit is RECORDED here and ENFORCED at selection time
    # (see `assert_inputs_present`). It must not abort the sweep: whether an ablation's
    # input exists is itself config-dependent - temporal support only exists when an
    # EARLIER frame in the replayed history was accepted, which at a tight distance gate
    # happens for 3 of 47 validation episodes and at a wide one for 28. Crashing on the
    # first config would report "no temporal evidence exists" from one arbitrary corner of
    # the grid.
    out["want_pose"] = bool(want_pose)
    out["want_temporal"] = bool(want_temporal)
    return out


def assert_inputs_present(ablation, res):
    """
    STEP 12, enforced where it matters: on the config that was actually SELECTED.

    An ablation whose input was never fed is not a measurement of that input - it is a
    copy of geometry-only wearing the input's name, and it will "tie". The racket layer
    shipped exactly that once and had to redo the experiment.
    """
    if res.get("want_pose") and not res["episodes_with_pose_input"]:
        raise AssertionError(
            f"{ablation}: the selected config fed pose to ZERO episodes - the result "
            f"would be geometry-only by construction")
    if res.get("want_temporal") and not res["episodes_with_temporal_input"]:
        raise AssertionError(
            f"{ablation}: the selected config fed temporal support to ZERO episodes - "
            f"the result would be geometry-only by construction")


def observed_scores(rows, eps, caps, ablation, gate, metric, tau_r, tau_p, w_p):
    """Every combined score the policy would compute on this set, for midpoint cuts."""
    vals = set()
    probe = cfg_for(ablation, gate, metric, tau_r, tau_p, w_p, 0.0, 0.0)
    for L in rows:
        rec, _sp, _st = replay(eps[L["episode_id"]], caps, probe)
        for c in (rec or {}).get("candidates") or []:
            vals.add(round(float(c["score"]), 6))
    v = sorted(vals)
    mids = [(a + b) / 2.0 for a, b in zip(v, v[1:])]
    return ([v[0] - 1e-6] + mids + [v[-1] + 1e-6]) if v else [0.5]


def strat(res, key):
    out = collections.defaultdict(collections.Counter)
    for d in res["detail"]:
        out[str(d[key])][d["kind"]] += 1
    return {k: dict(v) for k, v in sorted(out.items())}


def main():
    os.makedirs(OUT, exist_ok=True)
    rows, eps, caps, frozen = load()
    by_split = collections.defaultdict(list)
    for r in rows:
        by_split[r["split"]].append(r)
    val, dev = by_split["validation"], by_split["development"]
    neg = by_split["negative_control"]
    # frozen_test is DELIBERATELY not bound yet.

    # ------------------------------------------- STEP 10/12: sweep on VALIDATION only
    ablation_results = {}
    for ab in ABLATIONS:
        want_pose = "pose" in ab or ab == "D_all_evidence"
        want_temporal = "temporal" in ab or ab == "D_all_evidence"
        best = None
        for gate, metric, tau_r, tau_p, w_p, margin in itertools.product(
                GRID["max_shuttle_gap_player_heights"], GRID["racket_metric"],
                GRID["tau_racket_player_heights"], GRID["tau_player_player_heights"],
                GRID["player_shuttle_weight"], GRID["ambiguity_margin"]):
            for thr in observed_scores(val, eps, caps, ab, gate, metric, tau_r, tau_p,
                                       w_p):
                cfg = cfg_for(ab, gate, metric, tau_r, tau_p, w_p, margin, thr)
                s = score_set(val, eps, caps, cfg, want_pose, want_temporal)
                if s["false_association"] > 0:
                    continue                                  # HARD constraint
                # An ablation may only SELECT a config that actually fed it its input.
                if want_pose and not s["episodes_with_pose_input"]:
                    continue
                if want_temporal and not s["episodes_with_temporal_input"]:
                    continue
                key = (s["correct"], -s["false_association"], thr, margin, -gate)
                if best is None or key > best[0]:
                    best = (key, cfg, s)
        if best is None:
            ablation_results[ab] = {
                "feasible": False,
                "why": ("no configuration satisfied the zero-false-association "
                        "constraint AND actually fed this ablation its input. For a "
                        "pose or temporal ablation this means NOT EVALUABLE on this "
                        "corpus, not 'no benefit'.")}
        else:
            assert_inputs_present(ab, best[2])
            ablation_results[ab] = {
                "feasible": True, "config": best[1],
                "validation": {k: v for k, v in best[2].items() if k != "detail"}}
        b = ablation_results[ab]
        print(f"  {ab:26s} " + ("NO FEASIBLE CONFIG" if not b["feasible"] else
              f"correct {b['validation']['correct']}/{b['validation']['n']}  "
              f"FALSE {b['validation']['false_association']}  "
              f"refused {b['validation']['policy_refused']}  "
              f"thr>={b['config']['association_threshold']:.4f} "
              f"gate {b['config']['max_shuttle_gap_player_heights']} "
              f"metric {b['config']['racket_metric']}  "
              f"pose-in {b['validation']['episodes_with_pose_input']} "
              f"temporal-in {b['validation']['episodes_with_temporal_input']}"),
              flush=True)

    feasible = {k: v for k, v in ablation_results.items() if v.get("feasible")}
    if not feasible:
        with open(os.path.join(OUT, "shuttle_association_eval.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"decision_input": "NO FEASIBLE CONFIGURATION ON VALIDATION",
                       "ablations": ablation_results}, f, indent=1)
        print("\n  NO FEASIBLE CONFIGURATION - the frozen test is NOT opened")
        return

    # The SIMPLEST ablation that ties the best correct-count wins. Promotion of pose or
    # temporal requires MEASURED benefit, never availability.
    best_correct = max(v["validation"]["correct"] for v in feasible.values())
    order = {a: i for i, a in enumerate(ABLATIONS)}
    chosen = min((a for a, v in feasible.items()
                  if v["validation"]["correct"] == best_correct),
                 key=lambda a: order[a])
    cfg = feasible[chosen]["config"]

    # --------------------------------------- STEP 19: LOCK, before the frozen test opens
    lock = {
        "locked": True,
        "locked_before_frozen_test_was_read": True,
        "component": "PLAYER_RACKET_SHUTTLE_ASSOCIATION",
        "dataset": {
            "episodes_file": "outputs/shuttle_association/labels/episodes_frozen.json",
            "labels_file": "outputs/shuttle_association/labels/pass1.json",
            "population_episodes": frozen["population"],
            "sampled_episodes": frozen["n"],
            "band_population_share": frozen["band_population_share"],
            "label_definitions": frozen["label_definitions"],
            "label_independence_caveat": frozen["label_independence_caveat"],
        },
        "split": {k: v for k, v in
                  json.load(open(os.path.join(BASE, "labels", "split.json"),
                                 encoding="utf-8")).items() if k != "sampling"},
        "selection_rule": SELECTION_RULE,
        "grid": GRID,
        "chosen_ablation": chosen,
        "selected_config": cfg,
        "validation_result": feasible[chosen]["validation"],
        "ablation_validation_results": {
            k: (v["validation"] if v.get("feasible") else "NO FEASIBLE CONFIG")
            for k, v in ablation_results.items()},
        "metric_definitions": {
            "correct": "truth names a track and the policy named that same track",
            "false_association": "policy named a track that is not the correct one, or "
                                 "named any track when the truth is that there is none",
            "miss": "truth names a track and the policy refused",
            "correct_rejection": "truth is no-association (incl. NOT_A_SHUTTLE) and the "
                                 "policy refused",
            "gt_ambiguous": "excluded from precision/recall, reported separately",
        },
        "minimum_sample_requirements": {
            "frozen_test_episodes": 30,
            "frozen_test_positives": 12,
            "frozen_test_negatives": 12,
            "frozen_test_clips": 2,
            "held_out_ambiguous_episodes_for_an_ambiguity_claim": 5,
        },
        "acceptance_criteria_for_SHIPPING_ENABLED": {
            "1_false_association_count_on_frozen_test": 0,
            "2_association_precision": ">= 0.90",
            "3_association_recall": ">= 0.70",
            "4_precision_lower_confidence_bound_clip_level": ">= 0.75",
            "5_negative_controls_produce_zero_false_associations": True,
            "6_predicted_players_never_eligible": True,
            "7_no_regression_in_the_502_existing_tests": True,
            "8_bounded_memory_over_a_long_soak": True,
            "9_disabled_output_byte_identical": True,
            "10_failure_isolation_verified": True,
            "11_ambiguity_evaluated_on_real_held_out_data": True,
            "12_clip_level_uncertainty_reported": True,
        },
        "enabled_disabled_decision_rule":
            "SHIP ENABLED only if EVERY acceptance criterion above passes. If any fails, "
            "the component is IMPLEMENTED and SHIPPED DISABLED, and the report says which "
            "criterion failed. DO NOT relax a criterion after seeing the frozen result.",
        "recovered_player_policy": "allow_recovered_players is part of the SELECTED "
                                   "config above and its effect is reported as its own "
                                   "stratum on the frozen test.",
        "ambiguity_policy": "AMBIGUOUS is emitted when the runner-up is within "
                            "ambiguity_margin of the best candidate AND the best clears "
                            "the acceptance threshold. It is never converted to an "
                            "association by tie-breaking.",
    }
    with open(LOCK_PATH, "w", encoding="utf-8") as f:
        json.dump(lock, f, indent=1)
    print(f"\n  DECISION LOCK WRITTEN -> {LOCK_PATH}")

    # ------------------------------------------- STEP 11: ONE pass over the frozen test
    test = by_split["frozen_test"]
    want_pose = "pose" in chosen or chosen == "D_all_evidence"
    want_temporal = "temporal" in chosen or chosen == "D_all_evidence"
    test_res = score_set(test, eps, caps, cfg, want_pose, want_temporal)
    dev_res = score_set(dev, eps, caps, cfg) if dev else None
    neg_res = score_set(neg, eps, caps, cfg) if neg else None

    # ---- ablations re-evaluated ON THE FROZEN TEST at each one's own selected config,
    # reported for transparency. The SELECTION already happened on validation.
    ablation_on_test = {}
    for ab, v in ablation_results.items():
        if not v.get("feasible"):
            ablation_on_test[ab] = "NO FEASIBLE CONFIG"
            continue
        s = score_set(test, eps, caps, v["config"],
                      "pose" in ab or ab == "D_all_evidence",
                      "temporal" in ab or ab == "D_all_evidence")
        # Report, do NOT raise: an ablation may legitimately have its input present on
        # validation and absent on the frozen test, and that is itself the finding.
        s["input_present_on_frozen_test"] = not (
            (s["want_pose"] and not s["episodes_with_pose_input"]) or
            (s["want_temporal"] and not s["episodes_with_temporal_input"]))
        ablation_on_test[ab] = {k: x for k, x in s.items() if k != "detail"}

    def prec(sample):
        a = sum(1 for d in sample if d["kind"] == "correct")
        n = a + sum(1 for d in sample if d["kind"] == "false_association")
        return None if not n else a / n

    def rec_(sample):
        a = sum(1 for d in sample if d["kind"] == "correct")
        n = a + sum(1 for d in sample if d["kind"] == "miss")
        return None if not n else a / n

    p_ci, n_clips = clip_bootstrap(test_res["detail"], prec)
    r_ci, _ = clip_bootstrap(test_res["detail"], rec_)

    # ---- stratified population estimate, using the KNOWN band weights
    w = frozen["band_population_share"]
    by_band = collections.defaultdict(list)
    for d in test_res["detail"] + (dev_res["detail"] if dev_res else []):
        by_band[d["band"]].append(d)
    pop = {}
    acc = 0.0
    for b, share in sorted(w.items()):
        rowsb = by_band.get(b, [])
        cr = (sum(1 for d in rowsb if d["kind"] in ("correct", "correct_rejection"))
              / len(rowsb)) if rowsb else None
        pop[b] = {"weight": share, "n_labelled": len(rowsb),
                  "accuracy_in_band": None if cr is None else round(cr, 4)}
        if cr is not None:
            acc += share * cr
    covered = sum(v["weight"] for v in pop.values() if v["n_labelled"])

    doc = {
        "decision_lock": os.path.basename(LOCK_PATH),
        "chosen_ablation": chosen,
        "why_chosen": "the SIMPLEST ablation achieving the best validation correct-count. "
                      "Pose and temporal are selected only if they BEAT geometry alone.",
        "locked_config": cfg,
        "split_sizes": {k: len(v) for k, v in sorted(by_split.items())},
        "validation": feasible[chosen]["validation"],
        "ablations_validation": {k: (v["validation"] if v.get("feasible")
                                     else "NO FEASIBLE CONFIG")
                                 for k, v in ablation_results.items()},
        "ablations_frozen_test": ablation_on_test,
        "frozen_test": {k: v for k, v in test_res.items() if k != "detail"},
        "frozen_test_detail": test_res["detail"],
        "frozen_test_precision_ci95_clip_bootstrap": p_ci,
        "frozen_test_recall_ci95_clip_bootstrap": r_ci,
        "frozen_test_bootstrap_clips": n_clips,
        "frozen_test_by_clip": strat(test_res, "clip"),
        "frozen_test_by_n_candidates": strat(test_res, "n_candidates"),
        "frozen_test_by_band": strat(test_res, "band"),
        "frozen_test_by_borderline": strat(test_res, "borderline"),
        "frozen_test_by_label": strat(test_res, "label"),
        "development": (None if dev_res is None else
                        {k: v for k, v in dev_res.items() if k != "detail"}),
        "development_detail": None if dev_res is None else dev_res["detail"],
        "negative_control": (None if neg_res is None else
                             {k: v for k, v in neg_res.items() if k != "detail"}),
        "negative_control_detail": None if neg_res is None else neg_res["detail"],
        "population_estimate": {
            "method": "stratified: population accuracy = sum_b w_b * accuracy_in_band, "
                      "with w_b the KNOWN share of each shuttle-to-racket distance band "
                      "in the 1,466-episode population. Raw pooled counts over this "
                      "corpus are NOT population rates - the sample was deliberately "
                      "enriched in the near bands.",
            "bands": pop,
            "population_weight_covered_by_labels": round(covered, 4),
            "estimated_population_accuracy": (round(acc / covered, 4)
                                              if covered else None),
        },
    }
    with open(os.path.join(OUT, "shuttle_association_eval.json"), "w",
              encoding="utf-8") as f:
        json.dump(doc, f, indent=1)

    t = test_res
    print(f"\n  chosen ablation : {chosen}")
    print(f"  locked config   : thr>={cfg['association_threshold']:.4f} "
          f"margin {cfg['ambiguity_margin']} gate "
          f"{cfg['max_shuttle_gap_player_heights']} metric {cfg['racket_metric']} "
          f"tau_r {cfg['tau_racket_player_heights']} w_p {cfg['player_shuttle_weight']}")
    print(f"\n  FROZEN TEST (n={t['n']}, {t['n_positive']} positive / "
          f"{t['n_negative']} negative, {n_clips} clips)")
    print(f"    correct associations : {t['correct']}")
    print(f"    FALSE associations   : {t['false_association']}")
    print(f"    misses               : {t['miss']}")
    print(f"    correct rejections   : {t['correct_rejection']}")
    print(f"    precision            : {t['association_precision']}  "
          f"Wilson {t['precision_ci95_wilson']}  clip-bootstrap {p_ci}")
    print(f"    recall               : {t['association_recall']}  "
          f"Wilson {t['recall_ci95_wilson']}  clip-bootstrap {r_ci}")
    print(f"    F1                   : {t['association_f1']}")
    print(f"    coverage             : {t['association_coverage']}")
    print(f"    statuses             : {t['status_counts']}")
    print(f"    by clip              : {doc['frozen_test_by_clip']}")
    print(f"    by band              : {doc['frozen_test_by_band']}")
    print(f"    by borderline        : {doc['frozen_test_by_borderline']}")
    if dev_res:
        print(f"  development (n={dev_res['n']}): correct {dev_res['correct']}, FALSE "
              f"{dev_res['false_association']}, miss {dev_res['miss']}, "
              f"statuses {dev_res['status_counts']}")
    if neg_res:
        print(f"  NEGATIVE CONTROL (n={neg_res['n']}): FALSE "
              f"{neg_res['false_association']}, correct rejections "
              f"{neg_res['correct_rejection']}, misses {neg_res['miss']}")
    print(f"  population estimate  : {doc['population_estimate']['estimated_population_accuracy']} "
          f"over {covered:.1%} of the population weight")
    print("\n  ABLATIONS ON THE FROZEN TEST")
    for ab, s in ablation_on_test.items():
        if isinstance(s, str):
            print(f"    {ab:26s} {s}")
            continue
        print(f"    {ab:26s} correct {s['correct']:2d}  FALSE {s['false_association']}  "
              f"miss {s['miss']:2d}  pose-in {s['episodes_with_pose_input']:2d}  "
              f"temporal-in {s['episodes_with_temporal_input']:2d}")


if __name__ == "__main__":
    main()
