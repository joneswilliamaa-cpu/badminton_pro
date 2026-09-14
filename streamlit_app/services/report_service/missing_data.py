"""
Absence, said in words, and never said as zero.

WHY EACH STATUS GETS ITS OWN SENTENCE
    "Not measured", "not produced by this pipeline" and "measured but unchecked" tell a
    reader three different things about what to do next: wait for better footage, enable
    a component, or treat the number as provisional. Collapsing them into one message
    throws away the only part that is actionable.

WHY ZERO IS THE DANGEROUS DEFAULT
    A zero in a metrics table reads as an observation - "this player did not move" -
    rather than as an absence of observation. It is the single most convincing way for
    this system to be wrong, because nothing on screen distinguishes a measured 0 from a
    missing one. So no status ever maps to a number here, and a measured 0 is preserved
    exactly as the real value it is.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

NOT_AVAILABLE = "Not available"

# Statuses that carry a value a reader may be shown.
AVAILABLE_STATUSES = frozenset({"MEASURED", "VALIDATED"})

# Every absence this system can produce, with the sentence a user reads.
STATUS_MESSAGES: Dict[str, str] = {
    "MISSING": "Not measured in the available video data.",
    "UNAVAILABLE": "Not available from the current pipeline.",
    "NOT_VALIDATED": ("Computed by the pipeline but not validated against independent "
                      "ground truth."),
    "NOT_MEASURED": "This metric has not been measured.",
    "AMBIGUOUS": "The available evidence cannot resolve this measurement reliably.",
    "CONFLICTED": "Conflicting evidence was found, so no value is reported.",
    "DATA_UNAVAILABLE": "Not available from the current pipeline.",
    "NOT_COMPARABLE": "These two measurements cannot be validly compared.",
    "REJECTED": "A guard refused this observation, so no value is reported.",
    "REFUSED": "This measurement could not legally be produced.",
    "CANDIDATE": ("Proposed by an experimental component and not confirmed, so it is "
                  "not reported as a measurement."),
    "HIGH_EVIDENCE": ("A strong candidate that is still unconfirmed, so it is not "
                      "reported as a measurement."),
    "NOT_PROMOTED": ("Produced by a component that has not been promoted to production "
                     "semantics."),
    "MODEL_ABSENT": "The declared model is not present, so nothing was generated.",
    "DISABLED": "This component does not run in the current configuration.",
}

FALLBACK_MESSAGE = "Insufficient measurement data for this metric."


def is_available(status: Optional[str]) -> bool:
    """Whether this status permits a value on screen. The only gate; never bypassed."""
    return str(status or "").upper() in AVAILABLE_STATUSES


def explain(status: Optional[str]) -> str:
    """The user-facing sentence for an absence. Never a number, never blank."""
    return STATUS_MESSAGES.get(str(status or "NOT_MEASURED").upper(), FALLBACK_MESSAGE)


def display_or_absence(cell: Optional[Dict[str, Any]], card_key: str) -> str:
    """
    The value, or "Not available". The one path a report uses to print a metric.

    Deliberately has no `default=` parameter. A default is how a zero gets in: the caller
    that supplies one is always the caller that has not thought about what the zero will
    mean to a reader.
    """
    from streamlit_app.services.report_service import formatters as F
    status = str((cell or {}).get("evidence_status")
                 or (cell or {}).get("status") or "NOT_MEASURED")
    if not cell or not is_available(status) or cell.get("value") is None:
        return NOT_AVAILABLE
    return F.format_value(cell["value"], card_key)


def is_measured_zero(cell: Optional[Dict[str, Any]]) -> bool:
    """
    A real measurement that happens to be 0.

    It is plotted, compared and printed like any other value. Treating it as missing
    would be the mirror of the bug this module exists to prevent: a player who genuinely
    did not move is a finding, not a gap.
    """
    if not cell:
        return False
    return (is_available(cell.get("evidence_status") or cell.get("status"))
            and isinstance(cell.get("value"), (int, float))
            and not isinstance(cell.get("value"), bool)
            and float(cell["value"]) == 0.0)


def summarise(cells, card_keys=None) -> Dict[str, Any]:
    """Which metrics are available and which are not, with reasons."""
    available, absent = [], []
    for key, cell in (cells or {}).items():
        if card_keys and key not in card_keys:
            continue
        status = str((cell or {}).get("evidence_status") or "NOT_MEASURED")
        if is_available(status) and (cell or {}).get("value") is not None:
            available.append(key)
        else:
            absent.append({"card_key": key, "status": status,
                           "explanation": explain(status)})
    return {"available": available, "absent": absent,
            "available_count": len(available), "absent_count": len(absent)}
