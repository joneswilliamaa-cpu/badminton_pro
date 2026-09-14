"""
Evidence service: the single gate through which a number reaches the screen.

WHY THIS IS A SERVICE AND NOT A UI HELPER
    A dashboard is where evidence discipline usually dies. The pipeline is careful to keep
    MEASURED apart from NOT_VALIDATED and to refuse a value where no measurement exists.
    A UI then renders every metric in an identical box with a `0` where the value was
    null, and the care is gone.

    So `render_value()` lives here, next to the vocabulary it enforces, and every page
    calls it. A page that formats a number itself is a bug, and the tests check for it.
"""
from __future__ import annotations

import hashlib
import json
import os
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# ---- statuses that may carry a number. Everything else renders as the status word.
VALUE_BEARING: frozenset = frozenset({"MEASURED", "VALIDATED", "CANDIDATE",
                                      "HIGH_EVIDENCE"})

# ---- the full vocabulary, with the badge glyph and the plain-English meaning.
# The glyph is a hint. The WORD is the information, and it is never dropped.
STATUS_VOCABULARY: Dict[str, Tuple[str, str, str]] = {
    "VALIDATED":     ("🔵", "#0969da", "checked against independent human ground truth"),
    "ENABLED":       ("🟢", "#1a7f37", "this component executes; it says nothing about correctness"),
    "MEASURED":      ("🟢", "#1a7f37", "observed from pixels; not checked against a label"),
    "CANDIDATE":     ("🟡", "#9a6700", "the component proposed this; nothing confirmed it"),
    "HIGH_EVIDENCE": ("🟡", "#9a6700", "a strong candidate, still unconfirmed"),
    "NOT_VALIDATED": ("🟡", "#9a6700", "emitted by a running component, never compared to a label"),
    "AMBIGUOUS":     ("🟠", "#bc4c00", "the footage does not settle this"),
    "UNAVAILABLE":   ("⚪", "#57606a", "the evidence needed is absent. This is not zero"),
    "NOT_MEASURED":  ("⚪", "#57606a", "no measurement was attempted or possible. Not a score of 0"),
    "NOT_COMPARABLE": ("⚪", "#57606a", "these two things cannot be validly compared"),
    "DATA_UNAVAILABLE": ("⚪", "#57606a", "the data needed for this answer is absent"),
    "REJECTED":      ("🔴", "#cf222e", "a guard refused this observation"),
    "REFUSED":       ("🔴", "#cf222e", "the operation could not legally run"),
    "MODEL_ABSENT":  ("⚫", "#24292f", "the declared model is not present; generation is disabled"),
    "DISABLED":      ("⚫", "#24292f", "this component does not execute in the current configuration"),
    "NOT_PROMOTED":  ("🟡", "#9a6700", "not promoted to production semantics; it may still run"),
    "BLOCKED":       ("🔴", "#cf222e", "blocked by a precondition that has not been met"),
    "MISSING":       ("⚪", "#57606a", "this does not exist yet; it is absent, not empty"),
    "NOT_RUN":       ("⚪", "#57606a", "this has not been run; no result exists either way"),
}
UNKNOWN = ("⚪", "#57606a", "status not recognised by this dashboard")


def status_meta(status: Optional[str]) -> Tuple[str, str, str]:
    return STATUS_VOCABULARY.get((status or "").upper(), UNKNOWN)


def render_value(value: Any, status: Optional[str], unit: Optional[str] = None) -> str:
    """
    THE display rule. The only way a metric reaches the screen.

    A value renders only when its status permits one. Otherwise the STATUS renders -
    never a dash, never an empty cell, and never 0, because a 0 in a metrics table reads
    as a count of none observed rather than as an absence of observation.
    """
    st = (status or "NOT_MEASURED").upper()
    if st not in VALUE_BEARING:
        return st
    if value is None:
        # A value-bearing status with no value is an upstream defect. Naming it on screen
        # is more useful than printing a blank that reads as nothing.
        return f"{st}_BUT_NO_VALUE"
    if isinstance(value, bool):
        text = str(value)
    elif isinstance(value, float):
        # Never `:.4g`: that rendered a measured 1234.5 as "1,234", silently dropping
        # precision from a number the pipeline actually observed.
        text = f"{value:,.6f}".rstrip("0").rstrip(".")
        if text in ("", "-"):
            text = "0"
    elif isinstance(value, int):
        text = f"{value:,}"
    elif isinstance(value, dict):
        text = ", ".join(f"{k} {v}" for k, v in value.items())
    else:
        text = str(value)
    return f"{text} {unit}" if unit else text


def digest(obj: Any, n: int = 16) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:n]


# ============================================================ evidence cells
def cell(metric: str, raw: Optional[dict], source_component: str,
         source_clip: str, source_event: Optional[str] = None) -> Dict[str, Any]:
    """
    Wrap one pipeline metric as an evidence cell with everything a reader needs to audit it.

    `raw` is the pipeline's own {value, unit, status} block. It is never rewritten: a cell
    whose status is UNAVAILABLE keeps its null, and this function will not invent one.
    """
    raw = raw or {}
    status = str(raw.get("status") or "NOT_MEASURED").upper()
    value = raw.get("value") if status in VALUE_BEARING else None
    return {
        "metric_name": metric,
        "value": value,
        "unit": raw.get("unit"),
        "evidence_status": status,
        "evidence_id": "ev_" + digest({"c": source_component, "clip": source_clip,
                                       "e": source_event, "m": metric}, 12),
        "source_component": source_component,
        "source_clip": source_clip,
        "source_event": source_event,
        "provenance": {"pipeline": "unified_pipeline/1", "component": source_component,
                       "validated": False},
        "note": raw.get("note") or raw.get("reason"),
    }


def bundle(cells: Sequence[dict]) -> Dict[str, Any]:
    """
    Group cells by status. The groups are returned separately and never concatenated.

    Flattening them is the single most damaging thing a dashboard can do with this data:
    a measured distance and an unvalidated rally count would sit in one table looking
    equally authoritative.
    """
    groups: Dict[str, List[dict]] = {}
    for c in cells:
        groups.setdefault(c["evidence_status"], []).append(c)
    return {
        "bundle_version": "evidence_bundle/1",
        "by_status": groups,
        "counts": {k: len(v) for k, v in sorted(groups.items())},
        "value_bearing": [c for c in cells if c["evidence_status"] in VALUE_BEARING],
        "non_value_bearing": [c for c in cells
                              if c["evidence_status"] not in VALUE_BEARING],
        "validated_count": len(groups.get("VALIDATED", [])),
        "bundle_digest": digest([c["evidence_id"] for c in cells]),
        "sections_never_flattened":
            "these groups are separate. Merging them would present a measured value and "
            "an unvalidated one as equally authoritative.",
    }


def llm_permitted(cells: Sequence[dict]) -> Tuple[List[dict], List[dict]]:
    """
    Split cells into what the LLM may see and what it may not.

    Only value-bearing cells go to the model. An UNAVAILABLE metric is reported to the
    user as unavailable by the dashboard itself; handing it to a language model invites
    it to fill the gap, which is exactly the failure the grounding layer exists to
    prevent.
    """
    permitted = [c for c in cells if c["evidence_status"] in VALUE_BEARING
                 and c["value"] is not None]
    withheld = [c for c in cells if c not in permitted]
    return permitted, withheld


# ============================================================ export
def export_payload(kind: str, body: Dict[str, Any],
                   provenance: Dict[str, Any]) -> Dict[str, Any]:
    """
    Everything exported carries its evidence status and provenance.

    An export is the most likely thing to be read months later, out of context, by
    someone who never saw the dashboard. A NOT_VALIDATED number that loses its label on
    the way out becomes a fact.
    """
    return {
        "export_kind": kind,
        "export_version": "dashboard_export/1",
        "generated_at": None,
        "body": body,
        "provenance": provenance,
        "validated_metrics": 0,
        "accuracy": "NOT_MEASURED",
        "reading_rule":
            "every metric here carries an evidence_status. MEASURED means observed from "
            "pixels. NOT_VALIDATED means a component emitted it and nobody has compared "
            "it to a human label. UNAVAILABLE carries no value and is not zero.",
    }


def to_csv(cells: Sequence[dict]) -> str:
    """CSV that keeps the status column. A CSV of bare numbers loses the whole contract."""
    import csv
    import io as _io
    buf = _io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["metric_name", "value", "unit", "evidence_status", "source_component",
                "evidence_id", "validated"])
    for c in cells:
        w.writerow([c.get("metric_name"),
                    "" if c.get("value") is None else c.get("value"),
                    c.get("unit") or "", c.get("evidence_status"),
                    c.get("source_component"), c.get("evidence_id"), "false"])
    return buf.getvalue()


def render_emitted(cell):
    """
    The count a component EMITTED, or the reason there is not one.

    `cell.get("emitted_count", 0)` printed "0 emitted" whenever the field was missing.
    Zero emissions and no record of emissions are different facts, and the reader cannot
    tell them apart once both print as 0.
    """
    n = (cell or {}).get("emitted_count")
    if n is None:
        return "NOT_RECORDED"
    return "{:,} emitted".format(n)
