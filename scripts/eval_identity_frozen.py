"""
STEP 14 - evaluate the LOCKED identity model on the frozen test video. ONE pass.

    python scripts/eval_identity_frozen.py

Nothing here is tuned. Every number the model uses comes from `identity_model.json`,
which was selected on video1 + video2 and carries a decision lock this script refuses to
run without. The promotion criteria were written into that same file BEFORE this
evaluation existed, and they are checked here rather than chosen here.

WHAT THE FROZEN TEST CAN AND CANNOT SETTLE
    It has 5 SAME and 9 DIFFERENT episodes. One episode is 20 percentage points of
    SAME_PLAYER recall. The bootstrap intervals are therefore wide by construction and
    are reported next to every point estimate rather than after it, because a reader who
    sees only the point estimate will over-read it.
"""
from __future__ import annotations

import collections
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from scripts.calibrate_identity import (DEV_VIDEOS, SAME, DIFF, UNC,   # noqa: E402
                                        TEST_VIDEO, evaluate, predict)
from scripts.identity_audit import joined                             # noqa: E402
from src.identity.manager import IdentityModel                        # noqa: E402

OUT = os.path.join(HERE, "outputs", "identity")
MODEL_PATH = os.path.join(HERE, "identity_model.json")


def bootstrap(rows, model, stat, n_boot=4000, seed=20260824):
    """
    Percentile CI, resampling EPISODES.

    The episode is the independent unit: two episodes from one segment share a tracker
    run and a scene, so resampling frames or candidate pairs would produce an interval
    several times too narrow.
    """
    rng = np.random.default_rng(seed)
    idx = np.arange(len(rows))
    vals = []
    for _ in range(n_boot):
        pick = rng.choice(idx, size=len(idx), replace=True)
        sub = [rows[i] for i in pick]
        v = stat(evaluate(sub, model))
        if v is not None:
            vals.append(v)
    if len(vals) < 50:
        return [None, None]
    return [round(float(np.percentile(vals, 2.5)), 4),
            round(float(np.percentile(vals, 97.5)), 4)]


def wilson(k, n, z=1.96):
    """
    Wilson score interval for a proportion.

    NEEDED BECAUSE THE BOOTSTRAP GOES DEGENERATE HERE. With 5 positives and 5 hits, every
    resample is 5/5, so the percentile interval is [1.0, 1.0] - which looks like certainty
    and is nothing of the kind. Wilson expresses what 5 out of 5 actually supports.
    """
    if n <= 0:
        return [None, None]
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    s = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5)
    return [round(max((c - s) / d, 0.0), 4), round(min((c + s) / d, 1.0), 4)]


def shipped_classifier_on(rows) -> dict:
    """The baseline, restricted to the same episodes, from the stored evaluation."""
    p = os.path.join(HERE, "outputs", "identity_ground_truth", "evaluation",
                     "classifier_vs_ground_truth.json")
    if not os.path.exists(p):
        return {"note": "stored baseline evaluation not found"}
    with open(p, encoding="utf-8") as f:
        d = json.load(f)
    recs = d if isinstance(d, list) else d.get("episodes") or d.get("rows") or []
    keep = {(r["segment_id"], r["old_track_id"], r["new_track_id"]) for r in rows}
    hit = [r for r in recs
           if (r.get("segment_id"), r.get("old_track_id"),
               r.get("new_track_id")) in keep]
    if not hit:
        return {"note": "the stored baseline could not be joined to these episodes",
                "n_joined": 0}
    tp = sum(1 for r in hit if r.get("final_label") == SAME
             and r.get("mapped_prediction") == SAME)
    fn = sum(1 for r in hit if r.get("final_label") == SAME
             and r.get("mapped_prediction") != SAME)
    fp = sum(1 for r in hit if r.get("final_label") == DIFF
             and r.get("mapped_prediction") == SAME)
    tn = sum(1 for r in hit if r.get("final_label") == DIFF
             and r.get("mapped_prediction") == DIFF)
    return {"n_joined": len(hit), "tp_same": tp, "fn_false_split": fn,
            "fp_false_merge": fp, "tn_different": tn,
            "same_player_recall": round(tp / max(tp + fn, 1), 4),
            "note": "recomputed from the stored per-episode baseline predictions"}


def main():
    os.makedirs(OUT, exist_ok=True)
    model_obj = IdentityModel.load(MODEL_PATH)
    with open(MODEL_PATH, encoding="utf-8") as f:
        doc = json.load(f)
    lock = doc["decision_lock"]
    if lock.get("frozen_test_video") != TEST_VIDEO:
        raise SystemExit("the model was not locked against this frozen test video")
    print(f"locked {lock['locked_at']} on {lock['development_videos']}; "
          f"frozen test = {lock['frozen_test_video']}", flush=True)
    print(f"profile {doc['weight_profile']}  weights {json.dumps(doc['weights'])}  "
          f"decision {json.dumps(doc['decision'])}", flush=True)

    model = {"temporal": doc["temporal"], "kernels": doc["kernels"],
             "weights": doc["weights"], "decision": doc["decision"]}
    rows = joined()
    test = [r for r in rows if r["video_id"] == TEST_VIDEO]
    dev = [r for r in rows if r["video_id"] in DEV_VIDEOS]
    scored = [r for r in test if r["final_label"] in (SAME, DIFF)]
    print(f"frozen test: {len(test)} episodes "
          f"{dict(collections.Counter(r['final_label'] for r in test))}", flush=True)

    res = evaluate(test, model)
    dev_res = evaluate(dev, model)

    c0 = res["confusion"]
    ci = {
        "same_player_recall": bootstrap(scored, model, lambda d: d[SAME]["recall"]),
        "same_player_f1": bootstrap(scored, model, lambda d: d[SAME]["f1"]),
        "different_player_recall": bootstrap(scored, model, lambda d: d[DIFF]["recall"]),
        "balanced_accuracy": bootstrap(scored, model, lambda d: d["balanced_accuracy"]),
        "wilson": {
            "same_player_recall": wilson(c0["tp_same"],
                                         c0["tp_same"] + c0["fn_false_split"]),
            "different_player_recall": wilson(c0["tn_different"],
                                              c0["tn_different"]
                                              + c0["fp_false_merge"]),
            "why": "the episode bootstrap is degenerate when a rate is 0 or 1 - every "
                   "resample reproduces it - so the Wilson interval is what a reader "
                   "should use for those cells",
        },
    }

    # ---- assignment-level rates the brief asks for
    n_same = sum(1 for r in scored if r["final_label"] == SAME)
    n_diff = sum(1 for r in scored if r["final_label"] == DIFF)
    c = res["confusion"]
    assignment = {
        "continuation_recall": res[SAME]["recall"],
        "false_merge_rate": round(c["fp_false_merge"] / max(n_diff, 1), 4),
        "false_split_rate": round(c["fn_false_split"] / max(n_same, 1), 4),
        "no_decision_rate": res["no_decision_rate"],
        "ambiguous_rate": 0.0,
        "ambiguity_note": "the offline episode evaluation scores one candidate pair at a "
                          "time, so the AMBIGUOUS outcome - which requires two candidates "
                          "competing within the margin - cannot arise here. It is "
                          "exercised in the live pipeline and in the test suite, and its "
                          "rate on this corpus is NOT_MEASURED.",
    }

    # ---- the pre-declared criteria, checked not chosen
    crit = doc["promotion_criteria"]["STABLE_IDENTITY"]
    checks = {
        "P1_same_player_recall_ge_0.40": ((res[SAME]["recall"] or 0) >= 0.40,
                                          res[SAME]["recall"]),
        "P2_false_merges_le_1": (c["fp_false_merge"] <= 1, c["fp_false_merge"]),
        "P3_different_player_recall_ge_0.80": ((res[DIFF]["recall"] or 0) >= 0.80,
                                               res[DIFF]["recall"]),
        "P4_replication_dev_and_test": (
            (dev_res[SAME]["recall"] or 0) > 0 and (res[SAME]["recall"] or 0) > 0,
            {"development": dev_res[SAME]["recall"], "frozen_test": res[SAME]["recall"]}),
        "P6_recall_ci_excludes_zero": (
            ci["same_player_recall"][0] is not None
            and ci["same_player_recall"][0] > 0.0, ci["same_player_recall"]),
    }
    passed = all(v[0] for v in checks.values())

    out = {
        "split": {"frozen_test_video": TEST_VIDEO,
                  "development_videos": list(DEV_VIDEOS),
                  "episodes": len(test), "scored": len(scored),
                  "same": n_same, "different": n_diff,
                  "uncertain": sum(1 for r in test if r["final_label"] == UNC)},
        "model": doc["weight_profile"],
        "decision_lock": lock,
        "frozen_test_result": {k: v for k, v in res.items() if k != "per_episode"},
        "development_result_for_reference": {k: v for k, v in dev_res.items()
                                             if k != "per_episode"},
        "confidence_intervals_by_episode": ci,
        "assignment_rates": assignment,
        "baseline_on_the_same_episodes": shipped_classifier_on(test),
        "promotion_criteria": crit,
        "criteria_checks": {k: {"passed": bool(v[0]), "value": v[1]}
                            for k, v in checks.items()},
        "P5_no_new_id_switches": "checked separately by the pipeline A/B regression, "
                                 "see outputs/identity/enablement_ab.json",
        "STABLE_IDENTITY_CRITERIA_PASSED": bool(passed),
        "per_episode": res["per_episode"],
        "coverage_caveat": {
            "no_decision_rate_frozen_test": res["no_decision_rate"],
            "no_decision_rate_development": dev_res["no_decision_rate"],
            "reading": "the selected model is COURT-GATED, so it can only decide when the "
                       "homography validated at BOTH ends. Every frozen-test episode "
                       "happens to satisfy that, while half the development episodes do "
                       "not. The frozen test therefore does NOT exercise the model's main "
                       "weakness, and its headline recall is measured on the favourable "
                       "half of the problem. On footage like video1 - where 16 of 24 "
                       "different-player episodes have no valid court at one end - the "
                       "model would abstain and every such track would get a new "
                       "identity.",
        },
        "limitations": [
            f"{n_same} SAME and {n_diff} DIFFERENT episodes: one episode moves "
            f"SAME_PLAYER recall by {round(100.0 / max(n_same, 1))} percentage points",
            "the frozen test contains no court-invalid episode, so the court-gated "
            "model's abstention behaviour is unmeasured there",
            "only video2 and video4 contain SAME_PLAYER episodes at all, so a three-way "
            "train/validation/test split was impossible and the split is two-way",
            "zero cross-shot episodes exist in the corpus, so GLOBAL identity is "
            "NOT_MEASURED rather than failing",
        ],
    }
    p = os.path.join(OUT, "frozen_test.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)

    print(f"\n=== FROZEN TEST ({TEST_VIDEO})")
    print(f"  confusion {json.dumps(c)}")
    for lab in (SAME, DIFF):
        print(f"  {lab:17s} P {res[lab]['precision']}  R {res[lab]['recall']}  "
              f"F1 {res[lab]['f1']}")
    print(f"  balanced accuracy {res['balanced_accuracy']}  "
          f"no-decision rate {res['no_decision_rate']}")
    print(f"  CI SAME recall {ci['same_player_recall']}  "
          f"F1 {ci['same_player_f1']}")
    print(f"  false merge rate {assignment['false_merge_rate']}  "
          f"false split rate {assignment['false_split_rate']}")
    print(f"\n=== PRE-DECLARED CRITERIA")
    for k, v in checks.items():
        print(f"  {'PASS' if v[0] else 'FAIL'}  {k} = {v[1]}")
    print(f"\nSTABLE IDENTITY CRITERIA PASSED: {passed}")
    print(f"-> {p}")


if __name__ == "__main__":
    main()
