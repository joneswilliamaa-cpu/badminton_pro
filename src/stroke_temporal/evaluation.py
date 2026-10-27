"""
Nine-class stroke evaluation harness (`stroke_evaluation_harness/1`). It SCORES predictions
against human labels; it trains nothing, fits nothing and chooses no threshold.

ONE SCORED ITEM = ONE CONTACT EVENT
    {"item_id", "group" (match / source - the unit of independence), "truth" (one of the nine,
     or a review state such as UNCERTAIN / NOT_A_STROKE / AMBIGUOUS, or None),
     "prediction" (a `stroke_inference_result/1` dict, or a baseline record through
     `baseline_prediction`), "contact_verified" (bool), "conditions" ({name: value})}
    Items whose truth is not one of the nine are EXCLUDED and counted, never scored as a class.

WHAT IS REPORTED (definitions frozen in `protocol()`)
    macro-F1 over the classes WITH truth support (classes with none are listed as missing and
        the all-nine macro-F1 is NOT_MEASURABLE - an absent class is never scored as 0 or 1)
    per-class precision / recall / F1 / support; the 9 x (9 + ABSTAIN + OUTSIDE_TAXONOMY)
        confusion matrix; class imbalance
    abstention rate, and accuracy on ACCEPTED predictions (selective accuracy)
    overall accuracy (abstention counted wrong) - supplementary only
    the same by group, by condition, and SEPARATELY for verified and provisional contacts
    intervals: whole-group (cluster) bootstrap, so correlated strokes of one match do not
        overstate precision
    calibration only when the caller asserts the probabilities were calibrated AND supplies
        them; otherwise NOT_EVALUATED

THE BASELINE (the served 12-class BFMD model) IS SCORED BY NAME, NEVER REMAPPED
    smash drop clear drive lift net_shot flick_serve are the same names; block, push, press,
    net_kill and an undifferentiated `serve` are OUTSIDE_TAXONOMY predictions - always wrong
    against a nine-class truth, never converted to a neighbour.
"""
from __future__ import annotations

import collections
import hashlib
import json
import math
import random
from typing import Any, Callable, Dict, List, Optional, Sequence

from src.stroke_temporal import labels as LB

HARNESS_VERSION = "stroke_evaluation_harness/1"
ABSTAIN = "ABSTAIN"
OUTSIDE = "OUTSIDE_TAXONOMY"
BASELINE_SAME_NAME = ("smash", "drop", "clear", "drive", "lift", "net_shot", "flick_serve")
LOW_SUPPORT = 30            # a REPORTING flag, never a gate: below it a class result is flagged
EVENT_TOLERANCE_MS = 5000.0 / 30.0


def protocol(resamples: int = 10000, seed: int = 20261011) -> Dict[str, Any]:
    body = {"harness_version": HARNESS_VERSION, "taxonomy": LB.TAXONOMY_VERSION,
            "class_order": LB.classes(),
            "class_mapping_sha256": hashlib.sha256(json.dumps(LB.classes()).encode())
            .hexdigest(),
            "scored_truth": "one of the nine; review states excluded and counted",
            "event_association": {"policy": "ONE_STROKE_PER_CONTACT_EVENT",
                                  "match_by": "contact event id; when only times exist, "
                                              "one-to-one nearest within the tolerance",
                                  "tolerance_ms": EVENT_TOLERANCE_MS},
            "abstention": "an ABSTAINED / REJECTED_INPUT / ERROR result is ABSTAIN: a miss for "
                          "recall and accuracy, excluded from precision and selective accuracy",
            "baseline": {"same_name": list(BASELINE_SAME_NAME), "other": OUTSIDE},
            "macro_f1": "over classes with truth support; all-nine NOT_MEASURABLE if any missing",
            "intervals": {"method": "cluster bootstrap by group", "resamples": int(resamples),
                          "seed": int(seed), "level": 0.95},
            "strata": ["contact_verified", "group", "conditions"],
            "calibration": "only for probabilities asserted calibrated",
            "low_support_flag": LOW_SUPPORT}
    body["protocol_sha256"] = hashlib.sha256(json.dumps(body, sort_keys=True).encode()) \
        .hexdigest()
    return body


def predicted_label(prediction: Optional[Dict[str, Any]]) -> str:
    """A `stroke_inference_result/1` dict -> a nine-class name, or ABSTAIN."""
    if not isinstance(prediction, dict) or prediction.get("status") != "CLASSIFIED":
        return ABSTAIN
    pc = prediction.get("predicted_class") or {}
    name = pc.get("name")
    return name if name in LB.classes() else OUTSIDE


def baseline_prediction(record: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """A served `stroke_inference/1` record -> the same result shape, by name only."""
    if not isinstance(record, dict) or record.get("status") != "CLASSIFIED" \
            or not record.get("stroke_label"):
        return {"status": "ABSTAINED", "predicted_class": None}
    lab = record["stroke_label"]
    if lab in BASELINE_SAME_NAME:
        return {"status": "CLASSIFIED", "predicted_class": {"name": lab}}
    return {"status": "CLASSIFIED", "predicted_class": {"name": OUTSIDE + ":" + lab}}


def _scored(items: Sequence[Dict[str, Any]]):
    nine = set(LB.classes())
    kept, excluded = [], collections.Counter()
    for it in items:
        t = it.get("truth")
        if t in nine:
            p = predicted_label(it.get("prediction"))
            kept.append({**it, "_t": t, "_p": p if (p in nine or p == ABSTAIN) else OUTSIDE})
        else:
            excluded[str(t)] += 1
    return kept, excluded


def _point(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    classes = LB.classes()
    n = len(rows)
    if not n:
        return {"n": 0}
    acc = sum(r["_t"] == r["_p"] for r in rows) / n
    accepted = [r for r in rows if r["_p"] != ABSTAIN]
    sel = (sum(r["_t"] == r["_p"] for r in accepted) / len(accepted)) if accepted else None
    per = {}
    f1s = []
    for c in classes:
        support = sum(r["_t"] == c for r in rows)
        pred_c = sum(r["_p"] == c for r in rows)
        tp = sum(r["_t"] == c and r["_p"] == c for r in rows)
        p = tp / pred_c if pred_c else None
        rc = tp / support if support else None
        f1 = (2 * p * rc / (p + rc) if p and rc else 0.0) if (p is not None and rc is not None) \
            else (0.0 if support and pred_c == 0 else None)
        per[c] = {"support": support, "predicted": pred_c, "tp": tp, "precision": p,
                  "recall": rc, "f1": f1, "low_support": 0 < support < LOW_SUPPORT}
        if support:
            f1s.append(f1 or 0.0)
    missing = [c for c in classes if per[c]["support"] == 0]
    return {"n": n, "accuracy_supplementary": acc,
            "abstention_rate": 1 - len(accepted) / n,
            "selective_accuracy": sel,
            "macro_f1_supported": (sum(f1s) / len(f1s)) if f1s else None,
            "macro_f1_all_nine": "NOT_MEASURABLE" if missing else (sum(f1s) / len(f1s)),
            "classes_missing": missing, "per_class": per}


def confusion(rows: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, int]]:
    cols = LB.classes() + [ABSTAIN, OUTSIDE]
    m = {t: {c: 0 for c in cols} for t in LB.classes()}
    for r in rows:
        m[r["_t"]][r["_p"] if r["_p"] in cols else OUTSIDE] += 1
    return m


def _bootstrap(rows, metric: Callable[[Sequence[Dict[str, Any]]], Optional[float]],
               resamples: int, seed: int) -> Optional[List[float]]:
    groups = collections.defaultdict(list)
    for r in rows:
        groups[r.get("group")].append(r)
    keys = sorted(groups, key=str)
    if len(keys) < 2:
        return None
    rng = random.Random(seed)
    vals = []
    for _ in range(resamples):
        sample = [r for k in (rng.choice(keys) for _ in keys) for r in groups[k]]
        v = metric(sample)
        if v is not None and not (isinstance(v, float) and math.isnan(v)):
            vals.append(v)
    if not vals:
        return None
    vals.sort()
    lo = vals[int(0.025 * (len(vals) - 1))]
    hi = vals[int(0.975 * (len(vals) - 1))]
    return [round(lo, 4), round(hi, 4)]


def _r(v):
    return round(v, 4) if isinstance(v, float) else v


def evaluate(items: Sequence[Dict[str, Any]], *, resamples: int = 2000, seed: int = 20261011,
             calibrated: bool = False) -> Dict[str, Any]:
    rows, excluded = _scored(items)
    point = _point(rows)
    out: Dict[str, Any] = {"harness_version": HARNESS_VERSION, "items": len(items),
                           "scored": len(rows), "excluded_truth_states": dict(excluded),
                           "groups": len({r.get("group") for r in rows})}
    if not rows:
        out["state"] = "NOTHING_TO_SCORE"
        return out
    out["state"] = "SCORED"
    out["metrics"] = {k: (_r(v) if not isinstance(v, dict) else v) for k, v in point.items()}
    for c, v in out["metrics"]["per_class"].items():
        out["metrics"]["per_class"][c] = {k: _r(x) for k, x in v.items()}
    out["confusion"] = confusion(rows)
    support = {c: point["per_class"][c]["support"] for c in LB.classes()}
    nonzero = [s for s in support.values() if s]
    out["class_imbalance"] = {"support": support,
                              "max_over_min_nonzero": (max(nonzero) / min(nonzero))
                              if nonzero else None}
    ci = {}
    for name, fn in (("macro_f1_supported", lambda s: _point(s)["macro_f1_supported"]),
                     ("accuracy_supplementary", lambda s: _point(s)["accuracy_supplementary"]),
                     ("selective_accuracy", lambda s: _point(s)["selective_accuracy"]),
                     ("abstention_rate", lambda s: _point(s)["abstention_rate"])):
        ci[name] = _bootstrap(rows, fn, resamples, seed)
    out["intervals"] = {"method": "cluster bootstrap by group", "resamples": resamples,
                        "seed": seed, "ci95": ci,
                        "note": None if out["groups"] >= 2 else
                        "fewer than 2 groups: no interval is possible"}
    out["by_contact_verification"] = {
        "verified": _summary([r for r in rows if r.get("contact_verified")]),
        "provisional": _summary([r for r in rows if not r.get("contact_verified")])}
    out["by_group"] = {str(g): _summary([r for r in rows if r.get("group") == g])
                       for g in sorted({r.get("group") for r in rows}, key=str)}
    conds = collections.defaultdict(lambda: collections.defaultdict(list))
    for r in rows:
        for k, v in (r.get("conditions") or {}).items():
            conds[k][str(v)].append(r)
    out["by_condition"] = {k: {v: _summary(rs) for v, rs in d.items()} for k, d in conds.items()}
    out["calibration"] = _calibration(rows) if calibrated else \
        "NOT_EVALUATED: the probabilities are not calibrated"
    return out


def _summary(rows) -> Dict[str, Any]:
    if not rows:
        return {"n": 0}
    p = _point(rows)
    return {"n": p["n"], "macro_f1_supported": _r(p["macro_f1_supported"]),
            "selective_accuracy": _r(p["selective_accuracy"]),
            "abstention_rate": _r(p["abstention_rate"]),
            "accuracy_supplementary": _r(p["accuracy_supplementary"]),
            "classes_missing": p["classes_missing"]}


def _calibration(rows, bins: int = 10) -> Dict[str, Any]:
    pts = []
    for r in rows:
        pred = r.get("prediction") or {}
        probs = pred.get("probabilities")
        if r["_p"] == ABSTAIN or not probs:
            continue
        conf = max(probs)
        pts.append((conf, 1.0 if r["_t"] == r["_p"] else 0.0))
    if not pts:
        return {"state": "NO_PROBABILITIES"}
    ece = 0.0
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        sel = [p for p in pts if lo < p[0] <= hi or (b == 0 and p[0] == 0)]
        if sel:
            ece += len(sel) / len(pts) * abs(sum(c for c, _ in sel) / len(sel)
                                             - sum(a for _, a in sel) / len(sel))
    return {"state": "EVALUATED", "expected_calibration_error": round(ece, 4), "n": len(pts)}


def compare(baseline_items: Sequence[Dict[str, Any]], candidate_items: Sequence[Dict[str, Any]],
            *, resamples: int = 2000, seed: int = 20261011) -> Dict[str, Any]:
    """Paired by item id: candidate minus baseline, cluster-bootstrapped together."""
    b = {it["item_id"]: it for it in baseline_items}
    pairs = [(b[it["item_id"]], it) for it in candidate_items if it["item_id"] in b]
    if not pairs:
        return {"state": "NO_PAIRED_ITEMS"}
    br, _ = _scored([p[0] for p in pairs])
    cr, _ = _scored([p[1] for p in pairs])
    ids = {r["item_id"] for r in br} & {r["item_id"] for r in cr}
    br = [r for r in br if r["item_id"] in ids]
    cr = {r["item_id"]: r for r in cr if r["item_id"] in ids}
    joined = [{**r, "_c": cr[r["item_id"]]} for r in br]

    def diff(s):
        a = _point(s)["macro_f1_supported"]
        c = _point([x["_c"] for x in s])["macro_f1_supported"]
        return None if a is None or c is None else c - a
    return {"state": "COMPARED", "paired_items": len(joined),
            "macro_f1_difference": _r(diff(joined)),
            "macro_f1_difference_ci95": _bootstrap(joined, diff, resamples, seed),
            "baseline": _summary(br), "candidate": _summary(list(cr.values()))}
