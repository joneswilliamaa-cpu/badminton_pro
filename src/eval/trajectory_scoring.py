"""
Scoring predictions against ground truth for stable single-camera doubles (`trajectory_scoring/1`).

It runs no model, reads no file and decides no eligibility: the caller supplies rows. A number from
here is only as good as where the rows came from, so every report carries the caller's
`evidence_class`, and synthetic rows can never read as production accuracy.

DEFINITIONS (fixed before any real result exists)
  abstention     a prediction of None, or the literal UNKNOWN, is an abstention: it is not wrong and
                 it is not right. It lowers coverage and overall accuracy, never decided accuracy.
  undefined      a figure with no denominator is null, never 0 or 1.
  stroke F1      2TP / (2TP + FP + FN) per class, null without support. Macro-F1 is the mean over the
                 classes, null if any is null. An abstention counts against recall only.
  landing error  distance in metres over the landings both sides have. A landing the truth marks as
                 not observable (truth None) is not scored.
  line call      accuracy over the landings with an observable call where the prediction is IN or
                 OUT. UNCERTAIN is counted apart, like an abstention.
  end to end     predicted and true contacts are paired one-to-one, nearest first, within
                 `tolerance_frames`. An event is right only if it is paired AND both its hitter and
                 stroke are right.
"""
from __future__ import annotations

import math
import statistics
from typing import Any, Dict, List, Optional, Sequence, Tuple

VERSION = "trajectory_scoring/1"
UNKNOWN = "UNKNOWN"
EVIDENCE_SYNTHETIC = "SYNTHETIC_KNOWN_ANSWERS_NOT_PRODUCTION_ACCURACY"
EVIDENCE_REAL = "REAL_ELIGIBLE_ANNOTATED_FOOTAGE"


def _abstained(pred: Any) -> bool:
    return pred is None or pred == UNKNOWN


def _ratio(a: int, b: int) -> Optional[float]:
    return round(a / float(b), 4) if b else None


def hitter_metrics(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """rows: {"truth": hitter id, "pred": hitter id, None or UNKNOWN}."""
    n = len(rows)
    decided = [r for r in rows if not _abstained(r["pred"])]
    right = sum(1 for r in decided if r["pred"] == r["truth"])
    return {"contacts": n, "attributed": len(decided), "abstained": n - len(decided),
            "abstention_rate": _ratio(n - len(decided), n), "correct": right,
            "wrong": len(decided) - right,
            "accuracy_when_attributed": _ratio(right, len(decided)),
            "accuracy_overall": _ratio(right, n)}


def stroke_metrics(rows: Sequence[Dict[str, Any]], classes: Sequence[str]) -> Dict[str, Any]:
    """rows: {"truth": class, "pred": class, None or UNKNOWN}. Truths must be in `classes`."""
    unknown_truths = sorted({r["truth"] for r in rows if r["truth"] not in classes})
    if unknown_truths:
        raise ValueError("truth labels outside the declared classes: %s" % unknown_truths)
    columns = list(classes) + [UNKNOWN]
    conf = {t: {p: 0 for p in columns} for t in classes}
    for r in rows:
        p = UNKNOWN if _abstained(r["pred"]) else r["pred"]
        if p not in columns:
            raise ValueError("a prediction outside the declared classes: %s" % p)
        conf[r["truth"]][p] += 1
    per = {}
    for c in classes:
        tp = conf[c][c]
        fp = sum(conf[t][c] for t in classes if t != c)
        fn = sum(conf[c][p] for p in columns if p != c)
        per[c] = {"support": tp + fn, "precision": _ratio(tp, tp + fp), "recall": _ratio(tp, tp + fn),
                  "f1": _ratio(2 * tp, 2 * tp + fp + fn) if tp + fn else None}
    f1s = [per[c]["f1"] for c in classes]
    n = len(rows)
    decided = sum(1 for r in rows if not _abstained(r["pred"]))
    right = sum(conf[c][c] for c in classes)
    return {"contacts": n, "named": decided, "abstained": n - decided,
            "abstention_rate": _ratio(n - decided, n),
            "accuracy_when_named": _ratio(right, decided), "accuracy_overall": _ratio(right, n),
            "per_class": per, "confusion": conf, "confusion_columns": columns,
            "macro_f1": (round(sum(f1s) / len(f1s), 4)
                         if f1s and all(f is not None for f in f1s) else None)}


def _percentile(values: Sequence[float], q: float) -> Optional[float]:
    if not values:
        return None
    s = sorted(values)
    return round(s[min(len(s) - 1, int(q * len(s)))], 3)


def landing_metrics(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """rows: {"truth_m": [x, y] or None, "pred_m": [x, y] or None, "uncertainty_m": float or None,
    "truth_call": IN/OUT or None, "pred_call": IN/OUT/UNCERTAIN or None}."""
    observable = [r for r in rows if r.get("truth_m") is not None]
    paired = [r for r in observable if r.get("pred_m") is not None]
    errors = [math.hypot(r["pred_m"][0] - r["truth_m"][0], r["pred_m"][1] - r["truth_m"][1])
              for r in paired]
    inside = sum(1 for r, e in zip(paired, errors) if r.get("uncertainty_m") is not None
                 and e <= r["uncertainty_m"])
    called = [r for r in rows if r.get("truth_call") in ("IN", "OUT")]
    decided = [r for r in called if r.get("pred_call") in ("IN", "OUT")]
    right = sum(1 for r in decided if r["pred_call"] == r["truth_call"])
    return {"observable_landings": len(observable), "estimated": len(paired),
            "abstained": len(observable) - len(paired),
            "abstention_rate": _ratio(len(observable) - len(paired), len(observable)),
            "error_m": {"median": round(statistics.median(errors), 3) if errors else None,
                        "p90": _percentile(errors, 0.9),
                        "max": round(max(errors), 3) if errors else None},
            "within_stated_uncertainty": _ratio(inside, len(paired)),
            "line_calls": {"observable": len(called), "decided": len(decided),
                           "uncertain_or_none": len(called) - len(decided), "correct": right,
                           "wrong": len(decided) - right,
                           "accuracy_when_decided": _ratio(right, len(decided))}}


def uncertainty_calibration(rows: Sequence[Dict[str, Any]],
                            multiples: Sequence[float] = (1.0, 2.0)) -> Dict[str, Any]:
    """How often the true landing lies within k times the stated uncertainty. A stated figure that
    covers far less than it implies is overconfident; null without a denominator."""
    paired = [r for r in rows if r.get("truth_m") is not None and r.get("pred_m") is not None
              and r.get("uncertainty_m")]
    out: Dict[str, Any] = {"landings": len(paired), "coverage": {}}
    ratios = []
    for r in paired:
        e = math.hypot(r["pred_m"][0] - r["truth_m"][0], r["pred_m"][1] - r["truth_m"][1])
        ratios.append(e / float(r["uncertainty_m"]))
    for k in multiples:
        out["coverage"]["%gx" % k] = _ratio(sum(1 for x in ratios if x <= k), len(ratios))
    out["median_error_over_stated"] = round(statistics.median(ratios), 3) if ratios else None
    return out


def grouped(rows: Sequence[Dict[str, Any]], keys: Sequence[str],
            score: Any) -> Dict[str, Dict[str, Any]]:
    """score(rows) per value of each key, e.g. match_id, camera_view, condition. A row without the
    key goes under NOT_RECORDED, so a missing condition is visible rather than dropped."""
    out: Dict[str, Dict[str, Any]] = {}
    for key in keys:
        parts: Dict[str, List[Dict[str, Any]]] = {}
        for r in rows:
            parts.setdefault(str(r.get(key) or "NOT_RECORDED"), []).append(r)
        out[key] = {value: score(part) for value, part in sorted(parts.items())}
    return out


def label_counts(rows: Sequence[Dict[str, Any]], classes: Sequence[str]) -> Dict[str, Any]:
    """Labelled events per class and per match, from rows {"truth", "match_id"}."""
    per_class = {c: 0 for c in classes}
    per_match: Dict[str, Dict[str, int]] = {}
    for r in rows:
        per_class[r["truth"]] += 1
        row = per_match.setdefault(str(r.get("match_id") or "NOT_RECORDED"),
                                   {c: 0 for c in classes})
        row[r["truth"]] += 1
    return {"per_class": per_class, "per_match": per_match}


def pair_contacts(truth: Sequence[Dict[str, Any]], pred: Sequence[Dict[str, Any]],
                  tolerance_frames: int) -> List[Tuple[int, int]]:
    """One-to-one (truth index, prediction index), nearest first, within the tolerance."""
    cand = sorted((abs(int(t["frame"]) - int(p["frame"])), i, j)
                  for i, t in enumerate(truth) for j, p in enumerate(pred)
                  if abs(int(t["frame"]) - int(p["frame"])) <= tolerance_frames)
    used_t, used_p, out = set(), set(), []
    for _, i, j in cand:
        if i not in used_t and j not in used_p:
            used_t.add(i)
            used_p.add(j)
            out.append((i, j))
    return sorted(out)


def end_to_end(truth: Sequence[Dict[str, Any]], pred: Sequence[Dict[str, Any]],
               tolerance_frames: int) -> Dict[str, Any]:
    """truth / pred rows: {"frame", "hitter", "stroke"}."""
    pairs = pair_contacts(truth, pred, tolerance_frames)
    both = sum(1 for i, j in pairs if pred[j].get("hitter") == truth[i].get("hitter")
               and pred[j].get("stroke") == truth[i].get("stroke")
               and not _abstained(pred[j].get("hitter")) and not _abstained(pred[j].get("stroke")))
    return {"true_contacts": len(truth), "predicted_contacts": len(pred), "matched": len(pairs),
            "contact_recall": _ratio(len(pairs), len(truth)),
            "contact_precision": _ratio(len(pairs), len(pred)),
            "false_contacts": len(pred) - len(pairs), "missed_contacts": len(truth) - len(pairs),
            "tolerance_frames": int(tolerance_frames), "fully_correct_events": both,
            "end_to_end_accuracy": _ratio(both, len(truth))}


def report(evidence_class: str, **parts: Any) -> Dict[str, Any]:
    """The report wrapper. `production_accuracy` is true only for real, eligible, annotated rows."""
    if evidence_class not in (EVIDENCE_SYNTHETIC, EVIDENCE_REAL):
        raise ValueError("evidence_class must be declared: %s" % evidence_class)
    return {"version": VERSION, "evidence_class": evidence_class,
            "production_accuracy": evidence_class == EVIDENCE_REAL, **parts}
