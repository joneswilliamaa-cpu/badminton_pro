"""
Doubles stroke acceptance criteria (`doubles_stroke_acceptance_criteria/1`): which metrics an
evaluation MUST report, per match format, and the thresholds they must meet - thresholds that
only the project owner sets, before any held-out result is seen.

    config/doubles_stroke_acceptance_criteria.json

STATES
    PROPOSED   the structure exists; at least one owner value (a threshold or the approval
               reference) is null. This is the state today: no value was invented.
    VALID      every threshold is set, in range, and an owner approval reference is recorded.
    The file's own `status` field is informational; the state is computed from its content.

check_report() FAILS CLOSED
    INCOMPLETE  a required metric is missing or None in the results, or the criteria are not
                VALID - no verdict is given;
    FAIL        a metric is on the wrong side of its threshold;
    PASS        only when nothing above applies. A PASS is VALIDATED_DISABLED at most: enabling
                is a separate owner approval.
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

SCHEMA = "doubles_stroke_acceptance_criteria/1"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PATH = os.path.join(ROOT, "config", "doubles_stroke_acceptance_criteria.json")
FORMATS = ("SINGLES", "DOUBLES")
OPS = (">=", "<=")
# every metric path the evaluation must report for each format (metrics.event_metrics keys)
REQUIRED_METRICS = (
    "hit_detection.precision", "hit_detection.recall", "hit_detection.missed_rate",
    "hit_detection.duplicate_rate", "timing.abs_median_frames",
    "hitter_attribution.accuracy_unknown_counted_wrong",
    "hitter_attribution.known_hitter_coverage", "stroke_given_hitter.accuracy",
    "end_to_end.rate", "abstention.no_stroke_class_rate", "classification.macro_f1",
    "classification.min_per_class_recall")
RATE_METRICS = tuple(m for m in REQUIRED_METRICS if m != "timing.abs_median_frames")


def load(path: str = PATH) -> Optional[Dict[str, Any]]:
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def problems(doc: Optional[Dict[str, Any]]) -> List[str]:
    """Structural problems (a malformed criteria file is never PROPOSED, it is invalid)."""
    if not isinstance(doc, dict):
        return ["CRITERIA_MISSING_OR_UNREADABLE"]
    out = []
    if doc.get("schema") != SCHEMA:
        out.append("SCHEMA_NOT_%s" % SCHEMA)
    for fmt in FORMATS:
        rows = (doc.get("thresholds") or {}).get(fmt)
        if not isinstance(rows, list):
            out.append("THRESHOLDS_MISSING:%s" % fmt)
            continue
        covered = {r.get("metric") for r in rows if isinstance(r, dict)}
        for m in REQUIRED_METRICS:
            if m not in covered:
                out.append("THRESHOLD_NOT_DEFINED:%s:%s" % (fmt, m))
        for r in rows:
            if r.get("metric") not in REQUIRED_METRICS:
                out.append("UNKNOWN_METRIC:%s:%s" % (fmt, r.get("metric")))
            if r.get("op") not in OPS:
                out.append("OPERATOR_INVALID:%s:%s" % (fmt, r.get("metric")))
            v = r.get("value")
            if v is not None:
                if not isinstance(v, (int, float)) or isinstance(v, bool):
                    out.append("VALUE_NOT_A_NUMBER:%s:%s" % (fmt, r.get("metric")))
                elif r.get("metric") in RATE_METRICS and not 0 <= v <= 1:
                    out.append("RATE_OUT_OF_RANGE:%s:%s" % (fmt, r.get("metric")))
                elif v < 0:
                    out.append("VALUE_NEGATIVE:%s:%s" % (fmt, r.get("metric")))
    return out


def missing_owner_values(doc: Dict[str, Any]) -> List[str]:
    out = ["%s:%s" % (fmt, r.get("metric")) for fmt in FORMATS
           for r in ((doc.get("thresholds") or {}).get(fmt) or []) if r.get("value") is None]
    if not doc.get("owner_approval_reference"):
        out.append("owner_approval_reference")
    return out


def state(doc: Optional[Dict[str, Any]]) -> str:
    if problems(doc):
        return "INVALID"
    return "PROPOSED" if missing_owner_values(doc) else "VALID"


def _get(results: Dict[str, Any], path: str):
    if path == "classification.min_per_class_recall":
        pc = ((results.get("classification") or {}).get("per_class") or {})
        vals = [v["recall"] for v in pc.values() if v.get("support")]
        return min(vals) if vals else None
    cur: Any = results
    for k in path.split("."):
        cur = cur.get(k) if isinstance(cur, dict) else None
    return cur


def check_report(results_by_format: Dict[str, Dict[str, Any]],
                 doc: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """`results_by_format`: {"SINGLES": metrics.event_metrics(...), "DOUBLES": ...}."""
    st = state(doc)
    if st != "VALID":
        return {"verdict": "INCOMPLETE", "criteria_state": st,
                "why": problems(doc) or missing_owner_values(doc), "failed": [], "missing": []}
    missing, failed = [], []
    for fmt in FORMATS:
        res = results_by_format.get(fmt)
        for r in doc["thresholds"][fmt]:
            v = _get(res or {}, r["metric"])
            if not isinstance(v, (int, float)) or isinstance(v, bool):
                missing.append("%s:%s" % (fmt, r["metric"]))
                continue
            ok = v >= r["value"] if r["op"] == ">=" else v <= r["value"]
            if not ok:
                failed.append({"format": fmt, "metric": r["metric"], "value": v,
                               "op": r["op"], "threshold": r["value"]})
    verdict = "INCOMPLETE" if missing else ("FAIL" if failed else "PASS")
    return {"verdict": verdict, "criteria_state": st, "missing": missing, "failed": failed}
