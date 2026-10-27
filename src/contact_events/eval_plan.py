"""
The pre-registered NEXT contact evaluation: loading, enforcement, and the interval method.

WHAT IS ENFORCED, NOT JUST WRITTEN DOWN
    - the plan file must match its recorded sha256 (`load`)
    - its acceptance block must equal the project's existing bar
      (CONTACT_GROUND_TRUTH_FINAL.json `acceptance_criteria`) unless an owner-approved policy
      change is recorded (`check_acceptance`); no such record exists today
    - no evaluation unit may appear in the data-usage registry (`check_dataset`): training,
      consumed final-test and development data can never be the next final test
    - intervals are CLIP-LEVEL (match-cluster bootstrap), because the bar says "the LOWER bound
      of the clip-level 95% interval" and contacts inside one match are not independent
    - `decide` returns PASS only when every primary criterion holds on its declared bound
"""
from __future__ import annotations

import hashlib
import json
import os
import random
from typing import Any, Dict, List, Optional, Sequence

from src.contact_events import data_usage as DU

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PLAN_PATH = os.path.join(ROOT, "outputs", "contact_stroke", "next_eval",
                         "contact_evaluation_plan.v1.json")
BAR_PATH = os.path.join(ROOT, "CONTACT_GROUND_TRUTH_FINAL.json")
POLICY_CHANGES = os.path.join(ROOT, "config", "contact_acceptance_policy_changes.json")


class PlanError(ValueError):
    pass


def sha_file(p: str) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def existing_bar(path: str = BAR_PATH) -> Dict[str, Any]:
    return json.load(open(path, encoding="utf-8"))["acceptance_criteria"]


def load(path: str = PLAN_PATH) -> Dict[str, Any]:
    want = open(path + ".sha256", encoding="utf-8").read().strip()
    if sha_file(path) != want:
        raise PlanError("the evaluation plan changed after it was pre-registered")
    return json.load(open(path, encoding="utf-8"))


def approved_policy_change(path: str = POLICY_CHANGES) -> Optional[Dict[str, Any]]:
    """An owner-approved change to the acceptance bar, if one is recorded. None today."""
    if not os.path.exists(path):
        return None
    doc = json.load(open(path, encoding="utf-8"))
    for ch in reversed(doc.get("changes") or []):
        if ch.get("approved_by") and ch.get("approved_at") and ch.get("new_acceptance"):
            return ch
    return None


def check_acceptance(plan: Dict[str, Any], bar: Optional[Dict[str, Any]] = None,
                     change: Optional[Dict[str, Any]] = None) -> None:
    bar = existing_bar() if bar is None else bar
    want = (change or {}).get("new_acceptance") or bar
    if plan.get("acceptance", {}).get("criteria") != want:
        raise PlanError("the plan's acceptance criteria differ from the project's bar and no "
                        "owner-approved policy change is recorded")


def check_dataset(units: Sequence[str], table=None) -> List[Dict[str, Any]]:
    """Refuse (return) every unit already used for training, a final test or development."""
    table = DU.used() if table is None else table
    bad = []
    for u in units:
        uses = DU.usages_of(u, table)
        if uses:
            bad.append({"unit": u, "usages": sorted(uses)})
    return bad


def cluster_bootstrap(per_cluster: Dict[str, Dict[str, float]], numerator: str,
                      denominator: str, b: int = 10000, seed: int = 20261010,
                      alpha: float = 0.05) -> Dict[str, Any]:
    """Ratio of sums, resampling whole clusters (matches) with replacement."""
    keys = sorted(per_cluster)
    if not keys:
        return {"value": None, "ci95": None, "clusters": 0}
    num = sum(per_cluster[k][numerator] for k in keys)
    den = sum(per_cluster[k][denominator] for k in keys)
    rnd = random.Random(seed)
    stats = []
    for _ in range(int(b)):
        s = [keys[rnd.randrange(len(keys))] for _ in keys]
        n = sum(per_cluster[k][numerator] for k in s)
        d = sum(per_cluster[k][denominator] for k in s)
        if d > 0:
            stats.append(n / d)
    stats.sort()
    if not stats:
        return {"value": None, "ci95": None, "clusters": len(keys)}
    lo = stats[int((alpha / 2) * (len(stats) - 1))]
    hi = stats[int((1 - alpha / 2) * (len(stats) - 1))]
    return {"value": round(num / den, 4) if den else None,
            "ci95": [round(lo, 4), round(hi, 4)], "clusters": len(keys),
            "resamples": len(stats), "seed": seed}


def decide(results: Dict[str, Any], plan: Dict[str, Any]) -> Dict[str, Any]:
    """
    `results`: {"precision": {"ci95": [lo, hi]}, "recall": {...},
    "false_contacts_per_minute": {"value": v}, "timing": {"median_abs_frames": m,
    "p90_abs_frames": p}, "clips": n, "max_clip_share": s, "contact_labels": c,
    "no_contact_labels": z, "independent_reviewers": r, "adjudication_complete": bool,
    "abstained_share": a, "forced_decisions_on_uncertain_truth": k}.
    """
    c = plan["acceptance"]["criteria"]
    checks = {}

    def lo(k):
        return ((results.get(k) or {}).get("ci95") or [None])[0]

    checks["precision_lower_bound"] = (lo("precision") is not None and
                                       lo("precision") >= c["event_level_precision"]["minimum"])
    checks["recall_lower_bound"] = (lo("recall") is not None and
                                    lo("recall") >= c["event_level_recall"]["minimum"])
    fp = (results.get("false_contacts_per_minute") or {}).get("value")
    checks["false_contacts_per_minute"] = (fp is not None and
                                           fp <= c["false_contact_rate"]["maximum_per_minute"])
    rv = (results.get("recall") or {}).get("value")
    checks["missed_contact_rate"] = (rv is not None and
                                     (1 - rv) <= c["missed_contact_rate"]["maximum"])
    t = results.get("timing") or {}
    checks["timing"] = (t.get("median_abs_frames") is not None and
                        t["median_abs_frames"] <= c["timing_accuracy"][
                            "median_abs_frame_error_maximum"] and
                        t.get("p90_abs_frames") is not None and
                        t["p90_abs_frames"] <= c["timing_accuracy"]["p90_abs_frame_error_maximum"])
    checks["clip_generalisation"] = (
        (results.get("clips") or 0) >= c["clip_level_generalisation"][
            "minimum_clips_in_frozen_test"] and (results.get("max_clip_share") or 1.0) <= 0.5)
    amb = c["ambiguity_behaviour"]
    share = results.get("abstained_share")
    checks["ambiguity_behaviour"] = (
        share is not None and share <= amb["predicted_ambiguous_share_maximum"] and
        results.get("forced_decisions_on_uncertain_truth") ==
        amb["forced_decisions_on_uncertain_truth"])
    dm = c["dataset_minimum"]
    checks["dataset_minimum"] = (
        (results.get("contact_labels") or 0) >= dm["contact_labels"] and
        (results.get("no_contact_labels") or 0) >= dm["no_contact_labels"] and
        (results.get("clips") or 0) >= dm["clips"] and
        (results.get("independent_reviewers") or 0) >= dm["independent_reviewers"] and
        bool(results.get("adjudication_complete")))
    return {"checks": checks, "verdict": "PASS" if all(checks.values()) else "FAIL",
            "failed": sorted(k for k, v in checks.items() if not v)}
