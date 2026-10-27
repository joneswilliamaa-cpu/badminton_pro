"""
STEP 9 / 10 / 11 - measure the baseline, ablate its components, select thresholds on
VALIDATION only, then evaluate ONCE on the frozen test.

    python scripts/eval_racket_association.py

Writes outputs/racket_association/evaluation/racket_association_eval.json

THRESHOLD SELECTION USES MIDPOINT CUTS, DELIBERATELY
    Candidate thresholds are the MIDPOINTS between adjacent observed scores, never the
    observed scores themselves. With `score >= threshold`, a threshold placed exactly on
    an observed value classifies that point as accepted, so a held-out point can select
    the threshold that classifies itself - an artefact of the sweep rather than a
    property of the data. The same correction the shuttle and identity sweeps use.

WHAT COUNTS AS WHAT
    An episode's ground truth is either a correct track id (SAME_PLAYER_ASSOCIATION), or
    NO_VALID_PLAYER, or AMBIGUOUS. The policy's answer for that racket is either a track
    id (ASSOCIATED), or a refusal (NONE / REJECTED / AMBIGUOUS).

    correct association   truth is a track id AND the policy named that same track
    FALSE ASSOCIATION     the policy named a track that is not the correct one, OR named
                          any track when the truth is NO_VALID_PLAYER. This is the
                          failure the whole layer is built to avoid and it is counted
                          separately from a miss.
    miss                  truth is a track id and the policy refused
    correct rejection     truth is NO_VALID_PLAYER and the policy refused
    Ground-truth AMBIGUOUS episodes are excluded from precision/recall and reported
    separately - they have no correct answer to be right about.
"""
from __future__ import annotations

import collections
import itertools
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from src.components.racket_association import (ASSOCIATED, RacketAssociator)  # noqa: E402

BASE = os.path.join(HERE, "outputs", "racket_association")
OUT = os.path.join(BASE, "evaluation")

# ------------------------------------------------------------------ the search space
# DECLARED BEFORE THE SWEEP. Every value is a plain number a human can reason about, and
# the ranges bracket the geometry rather than being fitted: a racket is held within
# roughly half a player-height of the body, so a gate anywhere from 0.25 to 1.5 heights
# is worth asking about, and an acceptance threshold spans "almost anything" to "must
# nearly overlap".
GRID = {
    "max_gap_player_heights": [0.25, 0.4, 0.5, 0.75, 1.0, 1.5],
    "tau_player_heights": [0.15, 0.25, 0.4, 0.6],
    "containment_weight": [0.0, 0.3, 0.5],
    "ambiguity_margin": [0.02, 0.05, 0.10, 0.20],
}
ABLATIONS = ("A_geometry_only", "B_geometry_plus_pose", "C_geometry_plus_temporal",
             "D_all_evidence")

SELECTION_RULE = {
    "objective": "maximise correct associations on VALIDATION",
    "hard_constraint": "ZERO false associations on validation",
    "why_zero": "a false association attributes one player's equipment to another and "
                "corrupts everything computed downstream from it. On 8 validation "
                "episodes a non-zero count cannot be estimated as a RATE anyway, so the "
                "only defensible constraint at this sample size is that none occur.",
    "tie_breaks": ["fewer accepted-but-wrong of any kind",
                   "larger acceptance threshold (more conservative)",
                   "larger ambiguity margin (more willing to refuse)",
                   "smaller distance gate (fewer candidates considered at all)"],
    "threshold_candidates": "midpoints between adjacent observed scores",
}


def wilson(k, n, z=1.96):
    if not n:
        return None
    ph = k / n
    d = 1 + z * z / n
    c = (ph + z * z / (2 * n)) / d
    half = z * math.sqrt(ph * (1 - ph) / n + z * z / (4 * n * n)) / d
    return [round(max(0.0, c - half), 4), round(min(1.0, c + half), 4)]


def load():
    with open(os.path.join(BASE, "labels", "pass1.json"), encoding="utf-8") as f:
        labels = json.load(f)
    with open(os.path.join(BASE, "labels", "episodes_frozen.json"),
              encoding="utf-8") as f:
        frozen = {e["episode_id"]: e for e in json.load(f)["episodes"]}
    return labels, frozen


def players_of(ep):
    """Reconstruct the player records the associator would have seen for this frame,
    from the candidate set the miner recorded. The miner's gate (3.0 heights) is far
    wider than any policy gate, so nothing a policy could accept is missing."""
    return [{"local_track_id": c["local_track_id"], "bbox": c["bbox"],
             "provenance": c["provenance"], "confirmed": c["confirmed"],
             # The REAL keypoints, not a placeholder. Passing `keypoints: None` here made
             # `pose_score` return None for every pair, which silently turned the pose
             # ablation into a copy of the geometry-only one.
             "pose": ({"status": c["pose_status"],
                       "keypoints": c.get("keypoints")}
                      if c["pose_status"] else None)}
            for c in ep["candidates"]]


def run_one(ep, cfg):
    """Associate this episode's racket against its candidates, returning the decision
    for the racket under test."""
    a = RacketAssociator(cfg)
    players = players_of(ep)
    recs = a.associate(players, [{"bbox": ep["racket_bbox"],
                                  "confidence": ep["racket_confidence"]}],
                       ep["frame_index"], shot_id=ep["shot_id"])
    for p, r in zip(players, recs):
        if r["status"] == ASSOCIATED:
            return int(p["local_track_id"]), r
    return None, (recs[0] if recs else None)


def denominators(detail):
    """(positives, negatives) of a scored set. A positive is an episode whose truth is a
    track: correct, missed, OR answered with the WRONG track (a false association whose truth
    is a player). Corrected 2026-10-22: the wrong-player case was left out of the positives,
    which overstated recall whenever it occurred (the broader revalidation's 11/19 = 0.579 is
    11/20 = 0.55). A negative is an episode whose truth is NO_VALID_PLAYER."""
    pos = sum(1 for d in detail if d["truth"] is not None)
    neg = sum(1 for d in detail if d["truth"] is None)
    return pos, neg


def score_set(rows, frozen, cfg):
    """Confusion over one set of labelled episodes."""
    out = {"n": 0, "correct": 0, "false_association": 0, "miss": 0,
           "correct_rejection": 0, "gt_ambiguous_excluded": 0,
           "policy_refused": 0, "policy_associated": 0, "detail": []}
    for L in rows:
        ep = frozen[L["episode_id"]]
        named, rec = run_one(ep, cfg)
        if L["final_label"] == "AMBIGUOUS":
            out["gt_ambiguous_excluded"] += 1
            continue
        out["n"] += 1
        truth = L["correct_local_track_id"]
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
                              "n_candidates": L["n_candidates"],
                              "status": (rec or {}).get("status"),
                              "reason": (rec or {}).get("reason")})
    n_pos, n_neg = denominators(out["detail"])
    out["wrong_player_association"] = sum(1 for d in out["detail"]
                                          if d["kind"] == "false_association"
                                          and d["truth"] is not None)
    out["association_precision"] = (None if not out["policy_associated"] else
                                    round(out["correct"] / out["policy_associated"], 4))
    out["association_recall"] = (None if not n_pos else
                                 round(out["correct"] / n_pos, 4))
    p, r = out["association_precision"], out["association_recall"]
    out["association_f1"] = (None if not p or not r else round(2 * p * r / (p + r), 4))
    out["unassigned_rate"] = (None if not out["n"] else
                              round(out["policy_refused"] / out["n"], 4))
    out["false_association_rate"] = (None if not out["n"] else
                                     round(out["false_association"] / out["n"], 4))
    out["correct_rejection_rate"] = (None if not n_neg else
                                     round(out["correct_rejection"] / n_neg, 4))
    out["n_positive"] = n_pos
    out["n_negative"] = n_neg
    out["recall_ci95"] = wilson(out["correct"], n_pos) if n_pos else None
    out["precision_ci95"] = (wilson(out["correct"], out["policy_associated"])
                             if out["policy_associated"] else None)
    return out


def cfg_for(ablation, gate, tau, cw, margin, accept):
    return {
        "enabled": True, "acceptance_threshold": accept, "ambiguity_margin": margin,
        "max_gap_player_heights": gate, "tau_player_heights": tau,
        "containment_weight": cw,
        "use_pose": ablation in ("B_geometry_plus_pose", "D_all_evidence"),
        "pose_weight": 0.5 if ablation in ("B_geometry_plus_pose",
                                           "D_all_evidence") else 0.0,
        "use_temporal": ablation in ("C_geometry_plus_temporal", "D_all_evidence"),
        "temporal_weight": 0.3 if ablation in ("C_geometry_plus_temporal",
                                               "D_all_evidence") else 0.0,
    }


def observed_scores(rows, frozen, ablation, gate, tau, cw):
    """Every combined score the policy would compute on this set, for midpoint cuts."""
    vals = set()
    probe = cfg_for(ablation, gate, tau, cw, 0.0, 0.0)
    for L in rows:
        ep = frozen[L["episode_id"]]
        a = RacketAssociator(probe)
        players = players_of(ep)
        recs = a.associate(players, [{"bbox": ep["racket_bbox"],
                                      "confidence": ep["racket_confidence"]}],
                           ep["frame_index"], shot_id=ep["shot_id"])
        for r in recs:
            g = (r["evidence"] or {}).get("bbox_geometry")
            if r.get("association_score") is not None:
                vals.add(round(float(r["association_score"]), 6))
            elif g and g.get("score") is not None:
                vals.add(round(float(g["score"]), 6))
    v = sorted(vals)
    mids = [(a + b) / 2.0 for a, b in zip(v, v[1:])]
    return ([v[0] - 1e-6] + mids + [v[-1] + 1e-6]) if v else [0.5]


def main():
    os.makedirs(OUT, exist_ok=True)
    labels, frozen = load()
    rows = labels["labels"]
    by_split = collections.defaultdict(list)
    for r in rows:
        by_split[r["split"]].append(r)
    val, test = by_split["validation"], by_split["frozen_test"]
    dev, neg = by_split["development"], by_split["negative_control"]

    # ---------------------------------------------- STEP 10/11: sweep on VALIDATION only
    ablation_results = {}
    for ab in ABLATIONS:
        best = None
        for gate, tau, cw, margin in itertools.product(
                GRID["max_gap_player_heights"], GRID["tau_player_heights"],
                GRID["containment_weight"], GRID["ambiguity_margin"]):
            for accept in observed_scores(val, frozen, ab, gate, tau, cw):
                cfg = cfg_for(ab, gate, tau, cw, margin, accept)
                s = score_set(val, frozen, cfg)
                if s["false_association"] > 0:
                    continue                      # HARD constraint
                key = (s["correct"], -s["false_association"], accept, margin, -gate)
                if best is None or key > best[0]:
                    best = (key, cfg, s)
        ablation_results[ab] = ({"feasible": False} if best is None else
                                {"feasible": True, "config": best[1],
                                 "validation": {k: v for k, v in best[2].items()
                                                if k != "detail"}})
        b = ablation_results[ab]
        print(f"  {ab:26s} " + ("NO FEASIBLE CONFIG" if not b["feasible"] else
              f"correct {b['validation']['correct']}/{b['validation']['n']}  "
              f"false-assoc {b['validation']['false_association']}  "
              f"refused {b['validation']['policy_refused']}  "
              f"accept>={b['config']['acceptance_threshold']:.4f} "
              f"gate {b['config']['max_gap_player_heights']}"))

    feasible = {k: v for k, v in ablation_results.items() if v.get("feasible")}
    if not feasible:
        doc = {"decision_input": "NO FEASIBLE CONFIGURATION ON VALIDATION",
               "ablations": ablation_results}
        with open(os.path.join(OUT, "racket_association_eval.json"), "w",
                  encoding="utf-8") as f:
            json.dump(doc, f, indent=1)
        print("\n  NO FEASIBLE CONFIGURATION - nothing to evaluate on the frozen test")
        return

    # Simplest ablation that ties the best correct-count wins: promotion requires
    # MEASURED benefit, so pose or temporal must beat geometry to be selected.
    best_correct = max(v["validation"]["correct"] for v in feasible.values())
    order = {a: i for i, a in enumerate(ABLATIONS)}
    chosen = min((a for a, v in feasible.items()
                  if v["validation"]["correct"] == best_correct), key=lambda a: order[a])
    cfg = feasible[chosen]["config"]

    # ------------------------------------------------- ONE pass over the frozen test
    test_res = score_set(test, frozen, cfg)
    dev_res = score_set(dev, frozen, cfg) if dev else None
    neg_res = score_set(neg, frozen, cfg) if neg else None

    def strat(res, key):
        out = collections.defaultdict(lambda: collections.Counter())
        for d in res["detail"]:
            out[str(d[key])][d["kind"]] += 1
        return {k: dict(v) for k, v in sorted(out.items())}

    doc = {
        "selection_rule": SELECTION_RULE,
        "grid": GRID,
        "ablations": ablation_results,
        "chosen_ablation": chosen,
        "why_chosen": ("the simplest ablation achieving the best validation "
                       "correct-count. Pose and temporal are only selected if they "
                       "beat geometry alone - measured benefit, not availability."),
        "locked_config": cfg,
        "split_sizes": {k: len(v) for k, v in sorted(by_split.items())},
        "frozen_test": {k: v for k, v in test_res.items() if k != "detail"},
        "frozen_test_detail": test_res["detail"],
        "frozen_test_by_clip": strat(test_res, "clip"),
        "frozen_test_by_n_candidates": strat(test_res, "n_candidates"),
        "development": (None if dev_res is None else
                        {k: v for k, v in dev_res.items() if k != "detail"}),
        "negative_control": (None if neg_res is None else
                             {k: v for k, v in neg_res.items() if k != "detail"}),
    }
    with open(os.path.join(OUT, "racket_association_eval.json"), "w",
              encoding="utf-8") as f:
        json.dump(doc, f, indent=1)

    t = test_res
    print(f"\n  chosen ablation : {chosen}")
    print(f"  locked config   : accept>={cfg['acceptance_threshold']:.4f} "
          f"margin {cfg['ambiguity_margin']} gate {cfg['max_gap_player_heights']} "
          f"tau {cfg['tau_player_heights']} cw {cfg['containment_weight']}")
    print(f"\n  FROZEN TEST (n={t['n']}, {t['n_positive']} positive / "
          f"{t['n_negative']} negative)")
    print(f"    correct associations : {t['correct']}")
    print(f"    FALSE associations   : {t['false_association']}")
    print(f"    misses               : {t['miss']}")
    print(f"    correct rejections   : {t['correct_rejection']}")
    print(f"    precision            : {t['association_precision']}  CI {t['precision_ci95']}")
    print(f"    recall               : {t['association_recall']}  CI {t['recall_ci95']}")
    print(f"    F1                   : {t['association_f1']}")
    print(f"    unassigned rate      : {t['unassigned_rate']}")
    print(f"    by clip              : {doc['frozen_test_by_clip']}")
    print(f"    by n_candidates      : {doc['frozen_test_by_n_candidates']}")
    if dev_res:
        print(f"  development (n={dev_res['n']}): correct {dev_res['correct']}, "
              f"false {dev_res['false_association']}, miss {dev_res['miss']}")
    if neg_res:
        print(f"  NEGATIVE CONTROL (n={neg_res['n']}): false associations "
              f"{neg_res['false_association']}, correct rejections "
              f"{neg_res['correct_rejection']}")


if __name__ == "__main__":
    main()
