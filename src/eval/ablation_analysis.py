"""
The pre-registered analysis of the opponent-feature ablation (`ablation_analysis/1`, 2026-10-26).

Two predictions for the SAME eligible ground-truth events are compared:
    A (baseline)  the classifier with its opponent feature group as built;
    B (ablation)  the same classifier and events with only that group blanked.
This module scores them. It never runs a model, reads a file or decides eligibility: the caller
(the opponent-masking compatibility experiment, protocol opponent_masking_compatibility/1, or a
test) supplies predictions.

DEFINITIONS (fixed before any result exists)
  class order       the checkpoint's class order, passed explicitly; confusion matrices and
                    per-class results use it. Predictions and labels must be names in it.
  declared classes  the classes the owner-approved mapping makes reportable. Only these can be
                    reported; events of other classes still count (as false positives of a
                    declared class when predicted as one).
  low-support rule  REQUIRED, no default (the registered protocol is ambiguous; see the report):
                    "BLOCK"           any declared class with fewer than the minimum events blocks
                                      the analysis;
                    "LIST_NOT_SCORE"  declared classes below the minimum are listed with their
                                      counts but not scored; if none reaches it, blocked.
  per-class F1      2TP / (2TP + FP + FN). UNDEFINED when the class has no ground-truth support
                    (never replaced by 0 or 1). Precision is undefined without predictions of the
                    class, recall without support; both are reported as null, never as 0.
  macro-F1          the mean F1 over the REPORTED classes; undefined if any of them is undefined.
  change            macro-F1(B) - macro-F1(A): negative = the ablation is worse.
  degradation       macro-F1(A) - macro-F1(B) = -change: positive = the ablation is worse.
  per-class loss    F1_c(A) - F1_c(B): positive = the class got worse when blanked.
  bootstrap         paired, over WHOLE MATCHES: each replicate draws as many matches as there are,
                    with replacement, and takes every event of each drawn match (as often as the
                    match is drawn) under BOTH conditions. Seed and replicate count from the
                    configuration (numpy.random.default_rng(seed)).
  interval          two-sided 95 % percentile interval (numpy.percentile, method "linear") of the
                    replicate values. A replicate in which any reported class has no support has
                    undefined metrics; if ANY replicate is undefined the result is INCONCLUSIVE
                    (no tolerance is assumed).
  decision          MEETS only if the upper end of the degradation interval <= the registered
                    macro limit AND every reported class's point-estimate loss <= the registered
                    per-class limit. Comparisons use values rounded to 12 decimals.
STATUSES  INVALID_INPUT, BLOCKED_INSUFFICIENT_SAMPLE, INCONCLUSIVE,
          MEETS_PREREGISTERED_CRITERIA, FAILS_PREREGISTERED_CRITERIA
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

VERSION = "ablation_analysis/1"
INVALID, BLOCKED, INCONCLUSIVE = "INVALID_INPUT", "BLOCKED_INSUFFICIENT_SAMPLE", "INCONCLUSIVE"
MEETS, FAILS = "MEETS_PREREGISTERED_CRITERIA", "FAILS_PREREGISTERED_CRITERIA"
POLICIES = ("BLOCK", "LIST_NOT_SCORE")
REQUIRED_SETTINGS = ("min_matches", "min_events_per_reported_class", "max_macro_f1_degradation",
                     "max_per_class_f1_loss", "bootstrap_replicates", "seed", "low_support_policy")
DIGITS = 12


def f1_from_counts(tp: int, fp: int, fn: int) -> Optional[float]:
    """The project's single F1 definition; None when undefined (no support and no predictions)."""
    den = 2 * tp + fp + fn
    return None if den == 0 else 2.0 * tp / den


def settings_from_config(config: Dict[str, Any], low_support_policy: Optional[str]
                         ) -> Dict[str, Any]:
    """The analysis settings, read from the registered ablation configuration. The low-support
    policy is NOT in the configuration (see the module docstring) and must be passed."""
    ms, acc, unc = config["minimum_sample"], config["acceptance"], config["metrics"]["uncertainty"]
    return {"min_matches": ms["matches"], "min_events_per_reported_class":
            ms["events_per_reported_class"],
            "max_macro_f1_degradation": acc["max_acceptable_macro_f1_drop"],
            "max_per_class_f1_loss": acc["max_per_class_f1_loss"],
            "bootstrap_replicates": unc["resamples"], "seed": unc["seed"],
            "low_support_policy": low_support_policy}


def _validate(condition_a: Dict[str, Any], condition_b: Dict[str, Any],
              class_order: Sequence[str], declared: Sequence[str],
              settings: Dict[str, Any]) -> List[str]:
    out = []
    missing = [k for k in REQUIRED_SETTINGS if settings.get(k) is None]
    if missing:
        out += ["SETTING_MISSING:%s" % k for k in missing]
    elif settings["low_support_policy"] not in POLICIES:
        out.append("LOW_SUPPORT_POLICY_UNKNOWN")
    order = list(class_order)
    if not order or len(set(order)) != len(order):
        out.append("CLASS_ORDER_EMPTY_OR_DUPLICATED")
    if not declared or len(set(declared)) != len(declared) or \
            any(c not in order for c in declared):
        out.append("DECLARED_CLASSES_INVALID")
    for name, cond in (("A", condition_a), ("B", condition_b)):
        if list(cond.get("class_order") or []) != order:
            out.append("CLASS_ORDER_MISMATCH:%s" % name)
        n = len(cond.get("event_ids") or [])
        for key in ("match_ids", "labels", "predictions"):
            if len(cond.get(key) or []) != n:
                out.append("LENGTH_MISMATCH:%s:%s" % (name, key))
        ids = list(cond.get("event_ids") or [])
        if not ids:
            out.append("NO_EVENTS:%s" % name)
        if len(set(ids)) != len(ids):
            out.append("DUPLICATE_EVENT_IDS:%s" % name)
        if any(v is None or v not in order for v in cond.get("labels") or []):
            out.append("LABEL_MISSING_OR_OUTSIDE_CLASS_ORDER:%s" % name)
        if any(v is None or v not in order for v in cond.get("predictions") or []):
            out.append("PREDICTION_MISSING_OR_OUTSIDE_CLASS_ORDER:%s" % name)
        if any(v is None or str(v) == "" for v in cond.get("match_ids") or []):
            out.append("MATCH_ID_MISSING:%s" % name)
    if out:
        return out
    for key in ("event_ids", "match_ids", "labels"):
        if list(condition_a[key]) != list(condition_b[key]):
            out.append("PAIRING_MISMATCH:%s" % key)
    return out


def _counts(np, truth, pred, k):
    """Confusion counts of one match: [k, k], truth rows, prediction columns."""
    return np.bincount(truth * k + pred, minlength=k * k).reshape(k, k)


def _per_class(cm) -> Dict[int, Dict[str, Optional[float]]]:
    out = {}
    for c in range(cm.shape[0]):
        tp = int(cm[c, c])
        fn = int(cm[c, :].sum()) - tp
        fp = int(cm[:, c].sum()) - tp
        support = tp + fn
        out[c] = {"support": support, "tp": tp, "fp": fp, "fn": fn,
                  "precision": None if tp + fp == 0 else tp / float(tp + fp),
                  "recall": None if support == 0 else tp / float(support),
                  "f1": None if support == 0 else f1_from_counts(tp, fp, fn)}
    return out


def _macro(per_class, reported_idx) -> Optional[float]:
    vals = [per_class[c]["f1"] for c in reported_idx]
    if not vals or any(v is None for v in vals):
        return None
    return sum(vals) / len(vals)


def _r(v):
    return None if v is None else round(float(v), DIGITS)


def match_bootstrap(n_matches: int, replicates: int, seed: int):
    """Replicate draws over WHOLE matches: an array [replicates, n_matches] of match indices."""
    import numpy as np
    rng = np.random.default_rng(seed)
    return rng.integers(0, n_matches, size=(replicates, n_matches))


def analyse(condition_a: Dict[str, Any], condition_b: Dict[str, Any], *,
            class_order: Sequence[str], declared_classes: Sequence[str],
            settings: Dict[str, Any]) -> Dict[str, Any]:
    """Score the paired comparison. Each condition: {"event_ids", "match_ids", "labels",
    "predictions", "class_order"} with one entry per event, in the same event order."""
    import numpy as np
    order, declared = list(class_order), list(declared_classes)
    base = {"version": VERSION, "class_order": order, "declared_classes": declared,
            "settings": dict(settings),
            "definitions": {"change": "macro_f1(B) - macro_f1(A)",
                            "degradation": "macro_f1(A) - macro_f1(B)",
                            "per_class_loss": "f1_c(A) - f1_c(B)",
                            "f1": "2TP/(2TP+FP+FN); undefined without ground-truth support",
                            "macro_f1": "mean F1 over reported classes",
                            "bootstrap": "paired, whole matches with replacement, both conditions",
                            "interval": "95% percentile, numpy method 'linear'"}}
    problems = _validate(condition_a, condition_b, order, declared, settings)
    if problems:
        return {**base, "status": INVALID, "reasons": problems}
    k = len(order)
    idx = {c: i for i, c in enumerate(order)}
    truth = np.asarray([idx[v] for v in condition_a["labels"]])
    pa = np.asarray([idx[v] for v in condition_a["predictions"]])
    pb = np.asarray([idx[v] for v in condition_b["predictions"]])
    matches = sorted({str(m) for m in condition_a["match_ids"]})
    m_of = np.asarray([matches.index(str(m)) for m in condition_a["match_ids"]])
    support = {c: int((truth == idx[c]).sum()) for c in order}
    events_per_match = {m: int((m_of == i).sum()) for i, m in enumerate(matches)}
    base["sample"] = {"events": int(len(truth)), "matches": len(matches),
                      "events_per_match": events_per_match,
                      "support_per_class": support}
    minimum = settings["min_events_per_reported_class"]
    low = [c for c in declared if support[c] < minimum]
    reported = [c for c in declared if support[c] >= minimum]
    base["reported_classes"], base["listed_not_scored"] = reported, \
        [{"class": c, "support": support[c]} for c in low]
    blocks = []
    if len(matches) < settings["min_matches"]:
        blocks.append("FEWER_THAN_%d_MATCHES:%d" % (settings["min_matches"], len(matches)))
    if settings["low_support_policy"] == "BLOCK" and low:
        blocks += ["CLASS_BELOW_%d_EVENTS:%s:%d" % (minimum, c, support[c]) for c in low]
    if not reported:
        blocks.append("NO_DECLARED_CLASS_REACHES_%d_EVENTS" % minimum)
    if blocks:
        return {**base, "status": BLOCKED, "reasons": blocks}
    rep_idx = [idx[c] for c in reported]
    per_match_a = np.stack([_counts(np, truth[m_of == i], pa[m_of == i], k)
                            for i in range(len(matches))])
    per_match_b = np.stack([_counts(np, truth[m_of == i], pb[m_of == i], k)
                            for i in range(len(matches))])
    cm_a, cm_b = per_match_a.sum(0), per_match_b.sum(0)
    pc_a, pc_b = _per_class(cm_a), _per_class(cm_b)
    mac_a, mac_b = _macro(pc_a, rep_idx), _macro(pc_b, rep_idx)
    point = {"macro_f1_A": _r(mac_a), "macro_f1_B": _r(mac_b),
             "change": _r(None if None in (mac_a, mac_b) else mac_b - mac_a),
             "degradation": _r(None if None in (mac_a, mac_b) else mac_a - mac_b),
             "accuracy_A": _r((pa == truth).mean()), "accuracy_B": _r((pb == truth).mean()),
             "predictions_changed": int((pa != pb).sum())}
    per_class = {order[c]: {"reported": c in rep_idx,
                            "A": {k2: _r(v) if isinstance(v, float) else v
                                  for k2, v in pc_a[c].items()},
                            "B": {k2: _r(v) if isinstance(v, float) else v
                                  for k2, v in pc_b[c].items()},
                            "loss": _r(None if pc_a[c]["f1"] is None or pc_b[c]["f1"] is None
                                       else pc_a[c]["f1"] - pc_b[c]["f1"])}
                 for c in range(k)}
    out = {**base, "point_estimates": point, "per_class": per_class,
           "confusion_matrix_A": cm_a.tolist(), "confusion_matrix_B": cm_b.tolist(),
           "confusion_axes": "rows = ground truth, columns = prediction, both in class_order"}
    if mac_a is None or mac_b is None or any(per_class[c]["loss"] is None for c in reported):
        return {**out, "status": INCONCLUSIVE, "reasons": ["FULL_SAMPLE_METRIC_UNDEFINED"]}
    draws = match_bootstrap(len(matches), settings["bootstrap_replicates"], settings["seed"])
    deg, losses, undefined = [], {c: [] for c in reported}, 0
    for row in draws:
        mult = np.bincount(row, minlength=len(matches))
        ca = (per_match_a * mult[:, None, None]).sum(0)
        cb = (per_match_b * mult[:, None, None]).sum(0)
        qa, qb = _per_class(ca), _per_class(cb)
        ma, mb = _macro(qa, rep_idx), _macro(qb, rep_idx)
        if ma is None or mb is None:
            undefined += 1
            continue
        deg.append(ma - mb)
        for c in reported:
            losses[c].append(qa[idx[c]]["f1"] - qb[idx[c]]["f1"])
    out["bootstrap"] = {"method": "paired match-level percentile bootstrap",
                        "replicates": settings["bootstrap_replicates"], "seed": settings["seed"],
                        "undefined_replicates": undefined, "rng": "numpy.random.default_rng"}
    if undefined:
        return {**out, "status": INCONCLUSIVE,
                "reasons": ["BOOTSTRAP_REPLICATES_WITHOUT_SUPPORT_FOR_A_REPORTED_CLASS:%d"
                            % undefined]}
    lo, hi = np.percentile(np.asarray(deg), [2.5, 97.5], method="linear")
    out["interval_95"] = {"degradation": [_r(lo), _r(hi)],
                          "change": [_r(-hi), _r(-lo)],
                          "per_class_loss": {c: [_r(v) for v in np.percentile(
                              np.asarray(losses[c]), [2.5, 97.5], method="linear")]
                              for c in reported}}
    failed = []
    if _r(hi) > _r(settings["max_macro_f1_degradation"]):
        failed.append("MACRO_F1_DEGRADATION_UPPER_BOUND_ABOVE_LIMIT")
    over = [c for c in reported if per_class[c]["loss"] > _r(settings["max_per_class_f1_loss"])]
    if over:
        failed += ["CLASS_F1_LOSS_ABOVE_LIMIT:%s" % c for c in over]
    return {**out, "status": FAILS if failed else MEETS, "reasons": failed}
