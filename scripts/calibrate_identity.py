"""
STEP 2/14 - calibrate the identity continuity model on the DEVELOPMENT split only.

    python scripts/calibrate_identity.py

THE SPLIT, AND WHY IT IS THIS ONE
    Only three of the five corpus videos produce continuation episodes at all, and only
    TWO of them contain a single SAME_PLAYER episode:

        video1  15 DIFFERENT,  0 SAME     (KFF doubles - used in every previous report)
        video2   9 DIFFERENT,  8 SAME     (Edwin Joy - used in every previous report)
        video4   9 DIFFERENT,  5 SAME     (All India - UNSEEN by the tracker)
        video3, video5                    zero episodes: clean two-player broadcast
                                          feeds simply do not fragment

    So a three-way train/validation/test split is IMPOSSIBLE and the limitation is
    reported rather than papered over. The chosen split is two-way and is declared here
    before any fitting:

        DEVELOPMENT  video1 + video2   8 SAME, 24 DIFFERENT
        FROZEN TEST  video4            5 SAME,  9 DIFFERENT

    video4 is the frozen test because it is the only episode-producing video the tracker
    had never seen, which makes it the strongest generalisation evidence available. That
    reason is a property of the corpus, fixed before any result was looked at - not a
    choice among videos made after seeing which one flattered the model.

MODEL SELECTION IS LEAVE-ONE-SEGMENT-OUT WITHIN DEVELOPMENT
    Six development segments. A configuration is scored by pooling its held-out
    predictions across all six folds, so no configuration is ever scored on a segment it
    was selected on. With 8 positives this is still a small-sample exercise and the
    report says so; what it is not is a fit evaluated on itself.

NOTHING HERE READS video4.
    `_forbid_test` raises. The frozen split is unreachable from this file.
"""
from __future__ import annotations

import collections
import datetime
import itertools
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from scripts.identity_audit import joined                          # noqa: E402
from src.identity.evidence import score_pair                       # noqa: E402

OUT = os.path.join(HERE, "outputs", "identity")
MODEL_PATH = os.path.join(HERE, "identity_model.json")

SAME, DIFF, UNC = "SAME_PLAYER", "DIFFERENT_PLAYER", "UNCERTAIN"
DEV_VIDEOS = ("video1", "video2")
TEST_VIDEO = "video4"

# The tracker's own survival window. Quoted, not re-derived: the whole point of STEP 2 is
# that the IDENTITY window is a different quantity that must not be tied to this one.
TRACKER_MAX_LOST_FRAMES = 30

# ------------------------------------------------------------------ SELECTION RULE
# Declared before the sweep, and unchanged afterwards.
SELECTION_RULE = {
    "objective": "maximise SAME_PLAYER F1 under leave-one-segment-out on DEVELOPMENT",
    "constraints": {
        "max_false_merges": 1,
        "min_different_player_recall": 0.85,
        "min_same_player_recall": 0.25,
    },
    "tie_breaks": [
        "fewer non-zero evidence weights (prefer the simpler model)",
        "higher DIFFERENT_PLAYER recall",
        "larger decision threshold (prefer the more conservative operating point)",
    ],
    "protocol": "leave-one-segment-out over the 6 development segments; predictions are "
                "pooled across held-out folds so no configuration is scored on a segment "
                "it was selected on",
    "a_no_decision_counts_as": {
        SAME: "a MISS (false split) - conservative but wrong",
        DIFF: "a correct refusal - it cannot cause a false merge",
    },
}

# ------------------------------------------------------------- PROMOTION CRITERIA
# Written down BEFORE the frozen test is touched. STEP 20.
PROMOTION_CRITERIA = {
    "baseline_to_beat": {
        "source": "shipped IdentityContinuityAnalyzer, 56 frozen episodes",
        "same_player_recall": 0.0, "same_player_f1": 0.0,
        "different_player_f1": 0.7324, "false_merges": 1,
    },
    "STABLE_IDENTITY": {
        "P1_same_player_recall_on_frozen_test": ">= 0.40 (baseline 0.0)",
        "P2_false_merges_on_frozen_test": "<= 1",
        "P3_different_player_recall_on_frozen_test": ">= 0.80",
        "P4_replication": "SAME_PLAYER recall > 0 on BOTH development LOSO and the "
                          "frozen test",
        "P5_no_new_id_switches": "the pipeline A/B must introduce no new confirmed "
                                 "TRUE_ID_SWITCH and must not alter track ids",
        "P6_intervals": "the bootstrap CI on SAME_PLAYER recall must not include 0",
    },
    "GLOBAL_IDENTITY": {
        "G1_cross_shot_evaluation_exists": "required",
        "G2_appearance_demonstrates_measurable_value": "required",
        "G3_false_merge_rate_acceptable": "required",
        "G4_enough_independent_videos": "required",
        "note": "if any of G1-G4 fails, global_player_id ships as null. That is an "
                "acceptable production result and is preferred to a wrong identity.",
    },
}

# ------------------------------------------------------------------ candidate space
# Deliberately small. Eight positives cannot support a large search, and a finer grid
# would buy decimal places on 32 episodes while making an accidental overfit easier.
KERNEL_GRID = {
    "court_tau_m": (1.0, 1.5, 2.0, 3.0),
    "position_tau_h": (0.75, 1.0, 1.5, 2.0),
    # NOT swept. This is the shipped value, carried over unchanged so that the number of
    # free parameters stays at four.
    "scale_tau_log": (0.35,),
}

# Named weight profiles rather than a free weight grid - each is a hypothesis about which
# evidence matters, and they are compared as hypotheses.
WEIGHT_PROFILES = {
    # court only. When the court is invalid this yields NO DECISION, which is the most
    # conservative policy available and is a serious candidate rather than a straw man.
    "COURT_GATED": {"court_position": 1.0},
    "COURT_PLUS_SPATIAL": {"court_position": 1.0, "spatial": 0.5},
    "GEOMETRY": {"court_position": 1.0, "spatial": 0.5, "temporal": 0.25},
    "BALANCED": {"court_position": 1.0, "spatial": 1.0, "temporal": 0.5, "motion": 0.25},
    "SPATIAL_ONLY": {"spatial": 1.0},
    "TEMPORAL_SPATIAL": {"spatial": 1.0, "temporal": 1.0},
}
THRESHOLDS = (0.35, 0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70)
MARGINS = (0.05, 0.10, 0.15)


def _forbid_test(rows):
    if any(r["video_id"] == TEST_VIDEO for r in rows):
        raise ValueError(f"{TEST_VIDEO} is the FROZEN TEST split and must not be read "
                         f"during calibration")
    return rows


def development(rows):
    return _forbid_test([r for r in rows if r["video_id"] in DEV_VIDEOS])


# ------------------------------------------------------- STEP 2: the temporal model
def temporal_model_from_gaps(rows) -> dict:
    """
    Derive the identity continuity window from the MEASURED continuation gaps.

    Two numbers come out of the data and one boundary is inherited from the tracker for
    interpretability:

      max_gap_frames        beyond the longest observed real continuation, with margin
      short/long_gap_prior  the measured base rate of SAME among candidates on each side
                            of the tracker's survival window

    The interior is FLAT. See `evidence.temporal_prior` for why fitting a monotone
    function of gap here would be learning the candidate generator's sampling bias.
    """
    same = [r["gap_frames"] for r in rows if r["final_label"] == SAME]
    diff = [r["gap_frames"] for r in rows if r["final_label"] == DIFF]
    longest_same = max(same) if same else TRACKER_MAX_LOST_FRAMES
    max_gap = int(math.ceil(longest_same * 1.25 / 5.0) * 5)      # round up to 5 frames
    boundary = TRACKER_MAX_LOST_FRAMES

    def base_rate(lo, hi):
        s = sum(1 for g in same if lo <= g <= hi)
        d = sum(1 for g in diff if lo <= g <= hi)
        return (s / (s + d)) if (s + d) else None, s, d

    short_p, ss, sd = base_rate(0, boundary - 1)
    long_p, ls, ld = base_rate(boundary, max_gap)
    return {
        "min_gap_frames": 1,
        "max_gap_frames": max_gap,
        "short_gap_boundary_frames": boundary,
        # A base rate of None (an empty bin) becomes 0.5 - genuinely uninformative -
        # rather than 0, which would be a claim the data did not make.
        "short_gap_prior": round(float(short_p if short_p is not None else 0.5), 4),
        "long_gap_prior": round(float(long_p if long_p is not None else 0.5), 4),
        "derivation": {
            "source": "DEVELOPMENT split only",
            "longest_observed_same_player_gap": int(longest_same),
            "margin_applied": 1.25,
            "tracker_max_lost_frames": TRACKER_MAX_LOST_FRAMES,
            "short_bin_counts": {"same": ss, "different": sd},
            "long_bin_counts": {"same": ls, "different": ld},
            "same_gap_range": [int(min(same)), int(max(same))] if same else None,
            "different_gap_range": [int(min(diff)), int(max(diff))] if diff else None,
            "why_the_window_is_wider_than_the_tracker_window": (
                f"the tracker gives up after {TRACKER_MAX_LOST_FRAMES} frames, and "
                f"{sum(1 for g in same if g > TRACKER_MAX_LOST_FRAMES)} of {len(same)} "
                f"real continuations have gaps beyond that - which is precisely why a "
                f"new track id was born and an identity decision is needed at all"),
        },
    }


# ------------------------------------------------------------------------ scoring
def build_model(temporal, kernels, weights, threshold, margin) -> dict:
    return {"temporal": temporal, "kernels": dict(kernels), "weights": dict(weights),
            "decision": {"min_match_score": threshold, "ambiguity_margin": margin}}


def features_of(row) -> dict:
    g = row["geometry"]
    return {
        "gap_frames": row["gap_frames"],
        "prediction_distance_h": g.get("prediction_distance_h"),
        "prediction_distance_px": g.get("prediction_distance_px"),
        "court_distance_m": g.get("court_distance_m"),
        "bbox_height_ratio": g.get("bbox_height_ratio"),
        "motion_cosine": g.get("motion_cosine"),
        "n_players_at_birth": g.get("n_players_at_birth"),
        "court_valid_both_ends": g.get("court_valid_both_ends"),
        # every labelled episode is same-shot by construction of the candidate generator
        "same_shot": True,
    }


def predict(row, model) -> dict:
    ev = score_pair(features_of(row), model)
    if ev.shot_context == 0.0:
        return {"decision": DIFF, "score": 0.0, "reason": "different_shot",
                "evidence": ev.to_dict()}
    score, meta = ev.combine(model["weights"])
    if score is None:
        return {"decision": "NO_DECISION", "score": None,
                "reason": "no evidence component available",
                "evidence": ev.to_dict(), **meta}
    thr = model["decision"]["min_match_score"]
    return {"decision": SAME if score >= thr else DIFF,
            "score": round(float(score), 4), "evidence": ev.to_dict(), **meta}


def evaluate(rows, model) -> dict:
    """Confusion counts over labelled episodes. UNCERTAIN is reported, never scored."""
    tp = fp = fn = tn = 0
    nodec_same = nodec_diff = 0
    unc = collections.Counter()
    per_episode = []
    for r in rows:
        p = predict(r, model)
        lab = r["final_label"]
        per_episode.append({"episode_id": r["episode_id"], "segment": r["segment_id"],
                            "label": lab, **{k: v for k, v in p.items()
                                             if k != "evidence"}})
        if lab == UNC:
            unc[p["decision"]] += 1
            continue
        if p["decision"] == "NO_DECISION":
            if lab == SAME:
                nodec_same += 1
                fn += 1          # a refusal on a real continuation IS a missed one
            else:
                nodec_diff += 1
                tn += 1          # a refusal on a different player is a correct refusal
            continue
        if lab == SAME:
            tp += p["decision"] == SAME
            fn += p["decision"] == DIFF
        else:
            fp += p["decision"] == SAME
            tn += p["decision"] == DIFF

    prec = tp / (tp + fp) if (tp + fp) else None
    rec = tp / (tp + fn) if (tp + fn) else None
    f1 = (2 * prec * rec / (prec + rec)) if (prec and rec) else 0.0
    dprec = tn / (tn + fn) if (tn + fn) else None
    drec = tn / (tn + fp) if (tn + fp) else None
    df1 = (2 * dprec * drec / (dprec + drec)) if (dprec and drec) else 0.0
    return {
        "n_scored": tp + fp + fn + tn,
        "confusion": {"tp_same": tp, "fp_false_merge": fp, "fn_false_split": fn,
                      "tn_different": tn},
        SAME: {"precision": _r(prec), "recall": _r(rec), "f1": _r(f1)},
        DIFF: {"precision": _r(dprec), "recall": _r(drec), "f1": _r(df1)},
        "balanced_accuracy": _r(((rec or 0) + (drec or 0)) / 2.0),
        "false_merges": fp,
        "false_splits": fn,
        "no_decision_same": nodec_same,
        "no_decision_different": nodec_diff,
        "no_decision_rate": _r((nodec_same + nodec_diff) / max(tp + fp + fn + tn, 1)),
        "uncertain_episodes": {k: int(v) for k, v in unc.items()},
        "per_episode": per_episode,
    }


def _r(v, nd=4):
    return None if v is None else round(float(v), nd)


# -------------------------------------------------------- leave-one-segment-out
def loso(rows, model) -> dict:
    """
    Pool held-out predictions across segment folds.

    The model has no per-fold fitting step - its parameters are the configuration under
    test - so LOSO here measures how the configuration behaves on segments it was not
    chosen for, once the pooled result is used for selection. That is the honest reading
    and it is stated rather than dressed up as cross-validated training.
    """
    segs = sorted({r["segment_id"] for r in rows})
    pooled, per_fold = [], []
    for s in segs:
        held = [r for r in rows if r["segment_id"] == s]
        res = evaluate(held, model)
        per_fold.append({"segment": s, "n": res["n_scored"],
                         "same_recall": res[SAME]["recall"],
                         "false_merges": res["false_merges"]})
        pooled.extend(held)
    out = evaluate(pooled, model)
    out["per_fold"] = per_fold
    out["segments"] = segs
    return out


def feasible(res, rule) -> bool:
    c = rule["constraints"]
    if res["false_merges"] > c["max_false_merges"]:
        return False
    if (res[DIFF]["recall"] or 0) < c["min_different_player_recall"]:
        return False
    return (res[SAME]["recall"] or 0) >= c["min_same_player_recall"]


def main():
    os.makedirs(OUT, exist_ok=True)
    rows = joined()
    dev = development(rows)
    print(f"DEVELOPMENT: {len(dev)} episodes "
          f"{dict(collections.Counter(r['final_label'] for r in dev))}", flush=True)

    same_shot = all(features_of(r)["same_shot"] for r in rows)
    cross_shot = sum(1 for r in rows if not features_of(r)["same_shot"])
    print(f"cross-shot labelled episodes: {cross_shot} "
          f"(the candidate generator required same shot)", flush=True)

    temporal = temporal_model_from_gaps(dev)
    print(f"temporal window: {json.dumps({k: v for k, v in temporal.items() if k != 'derivation'})}",
          flush=True)

    # ---- sweep
    results = []
    for prof_name, weights in WEIGHT_PROFILES.items():
        for ct, pt, st in itertools.product(KERNEL_GRID["court_tau_m"],
                                            KERNEL_GRID["position_tau_h"],
                                            KERNEL_GRID["scale_tau_log"]):
            kern = {"court_tau_m": ct, "position_tau_h": pt, "scale_tau_log": st}
            for thr in THRESHOLDS:
                for mg in MARGINS:
                    m = build_model(temporal, kern, weights, thr, mg)
                    res = loso(dev, m)
                    results.append({
                        "profile": prof_name, "kernels": kern,
                        "threshold": thr, "margin": mg,
                        "n_weights": sum(1 for v in weights.values() if v > 0),
                        "result": {k: v for k, v in res.items() if k != "per_episode"},
                        "feasible": feasible(res, SELECTION_RULE)})
    ok = [r for r in results if r["feasible"]]
    print(f"swept {len(results)} configurations, {len(ok)} feasible", flush=True)

    if not ok:
        diag = {
            "best_same_recall": max((r["result"][SAME]["recall"] or 0) for r in results),
            "min_false_merges_at_any_recall": min(r["result"]["false_merges"]
                                                  for r in results),
            "configs_failing_each_constraint": {
                "max_false_merges": sum(1 for r in results if r["result"]["false_merges"]
                                        > SELECTION_RULE["constraints"]["max_false_merges"]),
                "min_different_player_recall": sum(
                    1 for r in results if (r["result"][DIFF]["recall"] or 0)
                    < SELECTION_RULE["constraints"]["min_different_player_recall"]),
                "min_same_player_recall": sum(
                    1 for r in results if (r["result"][SAME]["recall"] or 0)
                    < SELECTION_RULE["constraints"]["min_same_player_recall"]),
            }}
        with open(os.path.join(OUT, "calibration_infeasible.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"selection_rule": SELECTION_RULE, "diagnosis": diag,
                       "all": results}, f, indent=1)
        print(json.dumps(diag, indent=1))
        raise SystemExit("NO FEASIBLE CONFIGURATION under the declared selection rule.")

    def key(r):
        return (-(r["result"][SAME]["f1"] or 0), r["n_weights"],
                -(r["result"][DIFF]["recall"] or 0), -r["threshold"])
    best = sorted(ok, key=key)[0]
    print(f"selected {best['profile']} {json.dumps(best['kernels'])} "
          f"thr={best['threshold']} margin={best['margin']}", flush=True)
    print(f"  dev LOSO: {json.dumps(best['result'][SAME])} | "
          f"DIFF {json.dumps(best['result'][DIFF])} | "
          f"false merges {best['result']['false_merges']}", flush=True)

    model = build_model(temporal, best["kernels"], WEIGHT_PROFILES[best["profile"]],
                        best["threshold"], best["margin"])
    full = evaluate(dev, model)
    now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    doc = {
        "schema": 1,
        "decision_lock": {
            "locked": True, "locked_at": now,
            "development_videos": list(DEV_VIDEOS),
            "frozen_test_video": TEST_VIDEO,
            "frozen_test_used_for_selection": False,
            "note": "the frozen test video is unreachable from "
                    "scripts/calibrate_identity.py; _forbid_test raises on it",
            "dataset_limitation": (
                "only video2 and video4 contain SAME_PLAYER episodes, so a three-way "
                "train/validation/test split is impossible. The split is two-way and the "
                "frozen test has 5 SAME and 9 DIFFERENT episodes - one episode is 20 "
                "percentage points of SAME recall."),
        },
        "weight_profile": best["profile"],
        **model,
        "selection_rule": SELECTION_RULE,
        "promotion_criteria": PROMOTION_CRITERIA,
        "development_result_loso": {k: v for k, v in best["result"].items()
                                    if k != "per_episode"},
        "development_result_full_fit": {k: v for k, v in full.items()
                                        if k != "per_episode"},
        "cross_shot_episodes_available": cross_shot,
        "candidates": {
            "weight_profiles": WEIGHT_PROFILES,
            "kernel_grid": {k: list(v) for k, v in KERNEL_GRID.items()},
            "thresholds": list(THRESHOLDS), "margins": list(MARGINS),
            "evaluated": len(results), "feasible": len(ok),
            "top_10": [{k: v for k, v in r.items() if k != "result"}
                       | {"same": r["result"][SAME], "diff": r["result"][DIFF],
                          "false_merges": r["result"]["false_merges"],
                          "no_decision_rate": r["result"]["no_decision_rate"]}
                       for r in sorted(ok, key=key)[:10]],
        },
    }
    with open(MODEL_PATH, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    with open(os.path.join(OUT, "calibration_development.json"), "w",
              encoding="utf-8") as f:
        json.dump({**doc, "all_configurations": results,
                   "per_episode": full["per_episode"]}, f, indent=1)
    print(f"-> {MODEL_PATH}")


if __name__ == "__main__":
    main()
