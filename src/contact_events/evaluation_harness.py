"""
The contact evaluation harness (`contact_evaluation_harness/1`): the legacy baseline against each
experimental component, one factor at a time, with match-clustered intervals.

ARMS (frozen in `protocol()`; the same served detector and checkpoint in every arm)
    A  legacy               production first-valid court, served events
    B  court                per-shot validated court (court_shot_plan/1), served events per run
    C  trajectory           legacy court; a served event survives only with an OBSERVED shuttle
                            within +-2 frames (never an interpolated or predicted point)
    D  temporal             legacy court; contact_event_detector/1 CONFIRMED events, trajectory
                            evidence OFF (association + evidence-window rules only)
    E  court + trajectory   B then C's rule
    F  court + temporal     B then D
    G  full                 aligned per-shot courts (court_alignment/1) + detector with trajectory
                            evidence ON
    H  attribution          doubles_attribution on G's events - reported apart; its ACCURACY needs
                            hitter labels and is NOT_MEASURABLE where none exist

MATCHING AND METRICS (definitions frozen before any run)
    one-to-one, greedy by smallest time difference, tolerance from plan v1 (166.7 ms -> frames at
    the unit's fps), inside each unit's scored interval only.
    precision / recall / F1; false contacts and missed contacts per scored minute; timing error
    (frames and ms, from the unit's timeline); DUPLICATE rate (an unmatched prediction within the
    tolerance of an already-matched truth: a second report of one contact); abstention rate (for
    detector arms: events left CANDIDATE or UNVERIFIABLE / all detector-supported events).
    Strata (truth-side recall): discipline, camera cut within the detector window, shuttle
    coverage near the contact, plausible player count, source group.
    Intervals: whole-cluster bootstrap by MATCH / SOURCE GROUP (eval_plan.cluster_bootstrap, 10,000
    resamples, seed 20261010); paired arm-vs-A differences resample the same clusters.

WHAT THE HARNESS REFUSES
    the FINAL mode runs only with a valid frozen evaluation manifest and the owner's recorded
    authorisation (scripts/contact_evaluation_harness.py); development results are labelled
    DEVELOPMENT_DIAGNOSTIC and can never satisfy a release gate.
"""
from __future__ import annotations

import collections
import hashlib
import json
import random
from typing import Any, Dict, List, Optional, Sequence

HARNESS_VERSION = "contact_evaluation_harness/1"
ARMS = {
    "A_legacy": {"court": "legacy", "trajectory_gate": False, "temporal": False},
    "B_court": {"court": "shot", "trajectory_gate": False, "temporal": False},
    "C_trajectory": {"court": "legacy", "trajectory_gate": True, "temporal": False},
    "D_temporal": {"court": "legacy", "trajectory_gate": False, "temporal": True},
    "E_court_trajectory": {"court": "shot", "trajectory_gate": True, "temporal": False},
    "F_court_temporal": {"court": "shot", "trajectory_gate": False, "temporal": True},
    "G_full": {"court": "aligned", "trajectory_gate": True, "temporal": True},
}
SHUTTLE_GATE_FRAMES = 2
CUT_WINDOW_FRAMES = 15
COVERAGE_HALF_WINDOW = 8


def protocol(tolerance_ms: float, bootstrap: Dict[str, Any]) -> Dict[str, Any]:
    doc = {"harness_version": HARNESS_VERSION, "arms": ARMS,
           "matching": {"tolerance_ms": tolerance_ms, "one_to_one": True,
                        "greedy_by_smallest_time_difference": True,
                        "scored_interval_only": True},
           "trajectory_gate_frames": SHUTTLE_GATE_FRAMES,
           "strata": {"discipline": ["SINGLES", "DOUBLES"],
                      "camera_cut_within_frames": CUT_WINDOW_FRAMES,
                      "shuttle_coverage_half_window": COVERAGE_HALF_WINDOW,
                      "shuttle_coverage_bins": ["LOW(<0.5)", "HIGH(>=0.5)"],
                      "player_count_bins": ["<=2", "3-4", ">4"]},
           "bootstrap": dict(bootstrap), "clustered_by": "MATCH_OR_SOURCE_GROUP"}
    doc["protocol_sha256"] = hashlib.sha256(json.dumps(doc, sort_keys=True).encode()
                                            ).hexdigest()
    return doc


def tolerance_frames(tolerance_ms: float, fps: float) -> int:
    return int(round(tolerance_ms * fps / 1000.0))


def score(truth: Sequence[int], predicted: Sequence[int], tol: int,
          time_of=None) -> Dict[str, Any]:
    """Counts for one unit, duplicates and timing included."""
    from src.contact_events.evaluation import match
    m = match(list(truth), list(predicted), tol)
    matched_truth = {p["truth_frame"] for p in m["matches"]}
    dup = 0
    for j in m["unmatched_predicted_indices"]:
        pf = predicted[j]
        if any(abs(pf - t) <= tol for t in matched_truth):
            dup += 1
    errs_f = [p["signed_error"] for p in m["matches"]]
    errs_ms = []
    if time_of is not None:
        for p in m["matches"]:
            tp, tt = time_of(p["predicted_frame"]), time_of(p["truth_frame"])
            if tp is not None and tt is not None:
                errs_ms.append(1000.0 * (tp - tt))
    return {"tp": m["tp"], "fp": m["fp"], "fn": m["fn"], "duplicates": dup,
            "predicted": len(predicted), "truth": len(truth),
            "timing_abs_frames_sum": sum(abs(e) for e in errs_f), "timing_n": len(errs_f),
            "timing_abs_ms_sum": sum(abs(e) for e in errs_ms), "timing_ms_n": len(errs_ms),
            "matched_truth": sorted(matched_truth)}


def _ratio_ci(per_cluster, num, den, b, seed):
    from src.contact_events import eval_plan as EP
    return EP.cluster_bootstrap(per_cluster, num, den, b=b, seed=seed)


def aggregate(units: Sequence[Dict[str, Any]], arm: str, b: int = 10000,
              seed: int = 20261010) -> Dict[str, Any]:
    """One arm over many units, clustered by each unit's `group`."""
    per = collections.defaultdict(lambda: collections.Counter())
    for u in units:
        r = u["arms"].get(arm)
        if r is None:
            continue
        c = per[u["group"]]
        for k in ("tp", "fp", "fn", "duplicates", "predicted", "truth",
                  "timing_abs_frames_sum", "timing_n", "timing_abs_ms_sum", "timing_ms_n",
                  "abstained", "detector_events"):
            c[k] += r.get(k, 0) or 0
        c["minutes"] += u["minutes"]
    per = {g: dict(v) for g, v in per.items()}
    for v in per.values():
        v["tp_fp"] = v.get("tp", 0) + v.get("fp", 0)
        v["tp_fn"] = v.get("tp", 0) + v.get("fn", 0)
        v["minutes_x"] = v.get("minutes", 0.0)
    tot = collections.Counter()
    for v in per.values():
        tot.update(v)
    p = tot["tp"] / tot["tp_fp"] if tot["tp_fp"] else None
    r = tot["tp"] / tot["tp_fn"] if tot["tp_fn"] else None
    out = {"arm": arm, "clusters": len(per), "units": sum(1 for u in units if arm in u["arms"]),
           "tp": tot["tp"], "fp": tot["fp"], "fn": tot["fn"], "duplicates": tot["duplicates"],
           "scored_minutes": round(tot["minutes"], 3),
           "precision": _ratio_ci(per, "tp", "tp_fp", b, seed),
           "recall": _ratio_ci(per, "tp", "tp_fn", b, seed),
           "f1": round(2 * p * r / (p + r), 4) if p and r else None,
           "false_contacts_per_minute": _ratio_ci(per, "fp", "minutes_x", b, seed),
           "missed_contacts_per_minute": _ratio_ci(per, "fn", "minutes_x", b, seed),
           "duplicate_rate": _ratio_ci(per, "duplicates", "predicted", b, seed),
           "timing_mae_frames": _ratio_ci(per, "timing_abs_frames_sum", "timing_n", b, seed),
           "timing_mae_ms": _ratio_ci(per, "timing_abs_ms_sum", "timing_ms_n", b, seed)}
    if tot["detector_events"]:
        out["abstention_rate"] = _ratio_ci(per, "abstained", "detector_events", b, seed)
    return out


def paired_difference(units: Sequence[Dict[str, Any]], arm: str, base: str = "A_legacy",
                      b: int = 10000, seed: int = 20261010) -> Dict[str, Any]:
    """Recall and precision differences (arm - base), resampling the SAME clusters."""
    per = collections.defaultdict(lambda: collections.Counter())
    for u in units:
        if arm not in u["arms"] or base not in u["arms"]:
            continue
        for tag, a in (("x", arm), ("b", base)):
            r = u["arms"][a]
            per[u["group"]][f"{tag}_tp"] += r["tp"]
            per[u["group"]][f"{tag}_fp"] += r["fp"]
            per[u["group"]][f"{tag}_fn"] += r["fn"]
    keys = sorted(per)
    if not keys:
        return {"arm": arm, "base": base, "clusters": 0}

    def stat(sample):
        s = collections.Counter()
        for k in sample:
            s.update(per[k])
        rx = s["x_tp"] / (s["x_tp"] + s["x_fn"]) if s["x_tp"] + s["x_fn"] else None
        rb = s["b_tp"] / (s["b_tp"] + s["b_fn"]) if s["b_tp"] + s["b_fn"] else None
        px = s["x_tp"] / (s["x_tp"] + s["x_fp"]) if s["x_tp"] + s["x_fp"] else None
        pb = s["b_tp"] / (s["b_tp"] + s["b_fp"]) if s["b_tp"] + s["b_fp"] else None
        return (None if None in (rx, rb) else rx - rb, None if None in (px, pb) else px - pb)
    point = stat(keys)
    rnd = random.Random(seed)
    dr, dp = [], []
    for _ in range(int(b)):
        s = [keys[rnd.randrange(len(keys))] for _ in keys]
        a, c = stat(s)
        if a is not None:
            dr.append(a)
        if c is not None:
            dp.append(c)

    def ci(v):
        if not v:
            return None
        v.sort()
        return [round(v[int(0.025 * (len(v) - 1))], 4), round(v[int(0.975 * (len(v) - 1))], 4)]
    return {"arm": arm, "base": base, "clusters": len(keys),
            "recall_difference": None if point[0] is None else round(point[0], 4),
            "recall_difference_ci95": ci(dr),
            "precision_difference": None if point[1] is None else round(point[1], 4),
            "precision_difference_ci95": ci(dp)}


def strata_recall(units: Sequence[Dict[str, Any]], arm: str) -> Dict[str, Any]:
    """Recall per truth-side stratum (counts only; small strata are reported as such)."""
    out: Dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for u in units:
        r = u["arms"].get(arm)
        if r is None:
            continue
        hit = set(r["matched_truth"])
        for t in u["truth_meta"]:
            for key in ("discipline", "camera_cut", "shuttle_coverage", "player_count",
                        "group"):
                s = f"{key}={t.get(key)}" if key != "group" else f"group={u['group']}"
                out[s]["truth"] += 1
                out[s]["hit"] += int(t["frame"] in hit)
    return {k: {"truth": v["truth"], "hit": v["hit"],
                "recall": round(v["hit"] / v["truth"], 4) if v["truth"] else None}
            for k, v in sorted(out.items())}
