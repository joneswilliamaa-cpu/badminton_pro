"""
Physical plausibility of a measured value, as a flag rather than a correction.

WHY THIS EXISTS
    `peak_court_speed_mps` reached 414.53 m/s on a stored analysis - about 1,492 km/h.
    The pipeline already knew: the metric carries a note calling it "the most
    artifact-sensitive number in this record", and a sibling counter records how many
    samples exceeded 12.42 m/s, the fastest speed any human has been recorded running.
    None of that reached the reader, who was told "The highest measured court speed was
    414.53 m/s" in the same flat voice as every other number.

WHAT IT DOES NOT DO
    It does not clamp, cap, correct, or hide the value. 414.53 is what was measured, and
    a measurement the system quietly replaced with a plausible one would be worse than a
    visibly wrong one: the wrongness is the information. The raw value is returned
    unchanged, with a quality verdict attached to it.

    It also does not decide that a flagged number is false. `FLAGGED` means "this exceeds
    what the physical world allows, so treat it as a measurement artefact until something
    establishes otherwise" - which is a statement about confidence, not about the athlete.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

SERVICE_VERSION = "measurement_plausibility/1"

PLAUSIBLE = "PLAUSIBLE"
FLAGGED = "FLAGGED"
NOT_ASSESSED = "NOT_ASSESSED"
UNAVAILABLE = "UNAVAILABLE"
QUALITY_STATES = (PLAUSIBLE, FLAGGED, NOT_ASSESSED, UNAVAILABLE)

# The fastest speed any human has been recorded running, which the pipeline's own
# `court_speed_samples_above_human_sprint_record` counter already uses. Borrowed rather
# than re-chosen so the two cannot drift apart and disagree about the same sample.
HUMAN_SPRINT_RECORD_MPS = 12.42

# metric key -> (upper bound, unit, why exceeding it is implausible)
BOUNDS: Dict[str, Any] = {
    "peak_court_speed_mps": (
        HUMAN_SPRINT_RECORD_MPS,
        "meters_per_second",
        "exceeds %.2f m/s, the fastest speed any human has been recorded running. A "
        "single-sample maximum is set by one box jump between two frames, so a value "
        "above that bound is a movement-layer measurement artefact rather than an "
        "athletic result." % HUMAN_SPRINT_RECORD_MPS),
    "mean_court_speed_mps": (
        HUMAN_SPRINT_RECORD_MPS,
        "meters_per_second",
        "a mean above the human sprint record cannot be produced by a person moving on "
        "a court; it indicates the court-coordinate conversion, not the athlete."),
    "p95_court_speed_mps": (
        HUMAN_SPRINT_RECORD_MPS,
        "meters_per_second",
        "a 95th-percentile speed above the human sprint record indicates a systematic "
        "conversion artefact rather than a single bad frame."),
    "maximum_speed": (
        HUMAN_SPRINT_RECORD_MPS, "meters_per_second",
        "exceeds the fastest speed any human has been recorded running."),
    "average_speed": (
        HUMAN_SPRINT_RECORD_MPS, "meters_per_second",
        "exceeds the fastest speed any human has been recorded running."),
}

FLAG_SENTENCE = (
    "This value is flagged as a probable measurement artefact and should not be read as "
    "an athletic result.")


def _number(value) -> Optional[float]:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return None if result != result else result


def assess(metric_key: str, record: Any) -> Dict[str, Any]:
    """
    One metric, with a quality verdict attached.

    `record` is either the pipeline's metric dict (`{value, unit, status, ...}`) or a
    bare number. The returned shape is the same either way, so a caller never has to
    branch on which one it was handed.
    """
    if isinstance(record, dict):
        raw = record.get("value")
        unit = record.get("unit")
        status = record.get("status")
    else:
        raw = record
        unit = None
        status = None

    value = _number(raw)
    bound = BOUNDS.get(metric_key)
    out: Dict[str, Any] = {
        "metric": metric_key,
        "value": raw,
        "unit": unit or (bound[1] if bound else None),
        "quality": NOT_ASSESSED,
        "quality_reason": None,
        "measured_status": status,
        "bound": bound[0] if bound else None,
        "service_version": SERVICE_VERSION,
    }

    if value is None:
        out["quality"] = UNAVAILABLE
        out["quality_reason"] = (
            record.get("reason") if isinstance(record, dict) and record.get("reason")
            else "no numeric value was recorded for this metric")
        return out
    if bound is None:
        out["quality_reason"] = ("no plausibility bound is defined for this metric, so "
                                 "it is reported without a verdict")
        return out

    limit, _unit, why = bound
    if value > limit:
        out["quality"] = FLAGGED
        out["quality_reason"] = why
    else:
        out["quality"] = PLAUSIBLE
        out["quality_reason"] = "within the physical bound for this metric (%.2f %s)" % (
            limit, _unit)
    return out


def flagged(metric_key: str, record: Any) -> bool:
    return assess(metric_key, record)["quality"] == FLAGGED


def annotate_movement(movement: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Every bounded metric in one movement block, with its verdict."""
    out = {}
    for key in BOUNDS:
        if isinstance(movement, dict) and key in movement:
            out[key] = assess(key, movement[key])
    return out


def caption_for(assessment: Dict[str, Any]) -> Optional[str]:
    """The sentence to print beside a flagged value, or None when it is plausible."""
    if not assessment or assessment.get("quality") != FLAGGED:
        return None
    return "%s %s %s" % (FLAG_SENTENCE, "Reason:", assessment["quality_reason"])
