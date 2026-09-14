"""
The single public naming and formatting authority for reports.

ONE MAP, NOT SEVERAL
    Internal metric names are pipeline paths (`tracking_quality.track_duration_seconds`).
    A reader must never see one, and neither must the model. Every display name and unit
    symbol comes from `PUBLIC_METRICS` here; duplicating the mapping in a page or a chart
    is how two parts of the same screen end up calling the same measurement different
    things.

RAW AND DISPLAY ARE SEPARATE, ALWAYS
    `raw_value` is what the pipeline measured and what every validator checks against.
    `display_value` is the rounded, unit-suffixed string a person reads. They travel
    together in the same record and neither is derived from the other at read time, so a
    rounded figure can never be mistaken for the measurement or fed back into a check.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# Public metric identity: internal card key -> how it is named and formatted.
# `internal` records the pipeline path so the audit view can still show it; nothing in
# the reading layer ever prints it.
PUBLIC_METRICS: Dict[str, Dict[str, Any]] = {
    "tracking_duration": {
        "public_name": "tracking_duration_seconds",
        "display_name": "Tracking Duration",
        "unit": "seconds", "short_unit": "s", "places": 2,
        "internal": "tracking_quality.track_duration_seconds",
    },
    "frames_observed": {
        "public_name": "frames_observed",
        "display_name": "Frames Observed",
        "unit": "frames", "short_unit": "frames", "places": 0,
        "internal": "observation.frames_observed",
    },
    "visibility": {
        "public_name": "visibility_fraction",
        "display_name": "Visibility",
        "unit": "fraction", "format": "percent", "places": 2,
        "internal": "observation.visibility_fraction",
    },
    "movement_distance": {
        "public_name": "movement_distance_meters",
        "display_name": "Movement Distance",
        "unit": "meters", "short_unit": "m", "places": 2,
        "internal": "movement.cumulative_court_distance_m",
    },
    "average_speed": {
        "public_name": "average_court_speed",
        "display_name": "Average Speed",
        "unit": "meters_per_second", "short_unit": "m/s", "places": 2,
        "internal": "movement.mean_court_speed_mps",
    },
    "maximum_speed": {
        "public_name": "maximum_measured_speed",
        "display_name": "Maximum Measured Speed",
        "unit": "meters_per_second", "short_unit": "m/s", "places": 2,
        "internal": "movement.peak_court_speed_mps",
    },
    "court_coverage": {
        "public_name": "court_coverage_fraction",
        "display_name": "Court Coverage",
        "unit": "fraction", "format": "percent", "places": 2,
        "internal": "court_coverage.coverage_fraction",
    },
    "track_fragments": {
        "public_name": "track_fragments",
        "display_name": "Track Fragments",
        "unit": "count", "short_unit": "", "places": 0,
        "internal": "tracking_quality.fragmentation",
    },
    "detection_availability": {
        "public_name": "detection_availability",
        "display_name": "Detection Availability",
        "unit": "fraction", "format": "percent", "places": 2,
        "internal": "tracking_quality.observed_frame_fraction",
    },
    "predicted_share": {
        "public_name": "predicted_frame_share",
        "display_name": "Predicted Frame Share",
        "unit": "fraction", "format": "percent", "places": 2,
        "internal": "tracking_quality.predicted_frame_fraction",
    },
    "pose_availability": {
        "public_name": "pose_availability",
        "display_name": "Pose Availability",
        "unit": "fraction", "format": "percent", "places": 2,
        "internal": "pose_availability.pose_available_fraction",
    },
    "racket_availability": {
        "public_name": "racket_availability",
        "display_name": "Racket Availability",
        "unit": "frames", "short_unit": "frames", "places": 0,
        "internal": "experimental_evidence.racket_association_frames",
    },
    "shuttle_association": {
        "public_name": "shuttle_association",
        "display_name": "Shuttle Association Availability",
        "unit": "count", "short_unit": "", "places": 0,
        "internal": "experimental_evidence.attributed_contact_candidates",
    },
}

# The metrics the comparison engine will compare, in reading order.
COMPARABLE_METRICS = (
    "movement_distance", "average_speed", "maximum_speed", "court_coverage",
    "tracking_duration", "visibility", "frames_observed", "detection_availability",
    "pose_availability", "predicted_share", "track_fragments",
)


def meta(card_key: str) -> Dict[str, Any]:
    return PUBLIC_METRICS.get(card_key, {
        "public_name": card_key,
        "display_name": str(card_key).replace("_", " ").title(),
        "unit": None, "short_unit": "", "places": 2, "internal": card_key,
    })


def display_name(card_key: str) -> str:
    return meta(card_key)["display_name"]


def public_name(card_key: str) -> str:
    return meta(card_key)["public_name"]


def is_internal_name(text: Optional[str]) -> bool:
    """Whether a string looks like a pipeline path rather than a public name."""
    t = str(text or "")
    return "." in t and " " not in t


def format_value(value: Any, card_key: str) -> str:
    """
    A measurement as a person writes it. Never called for a value the status forbids.

    A fraction is the one unit whose MAGNITUDE changes on the way to the screen: 0.0139
    and 1.39% are the same measurement, and only one of them reads correctly. Zero is
    formatted like any other number - a measured 0 is a real value and must look like one.
    """
    m = meta(card_key)
    if isinstance(value, bool):
        return "yes" if value else "no"
    if not isinstance(value, (int, float)):
        return str(value)
    places = int(m.get("places", 2))
    if m.get("format") == "percent":
        return f"{float(value) * 100.0:,.{places}f}%"
    symbol = m.get("short_unit") or ""
    text = f"{float(value):,.{places}f}"
    return f"{text} {symbol}".strip()


def format_difference(a: float, b: float, card_key: str) -> str:
    """
    The absolute gap between two measured values, computed here and never by the model.

    A language model asked for a difference will produce a plausible number rather than
    a correct one, and it will be cited with the same confidence either way.
    """
    return format_value(abs(float(a) - float(b)), card_key)


def measurement(cell: Optional[Dict[str, Any]], card_key: str) -> Dict[str, Any]:
    """
    One metric as a report record: raw and display kept separate.

    `raw_value` is the number every validator checks. `display_value` exists only to be
    read. Nothing downstream recomputes one from the other.
    """
    from streamlit_app.services.report_service import missing_data as MD
    m = meta(card_key)
    status = str((cell or {}).get("evidence_status")
                 or (cell or {}).get("status") or "NOT_MEASURED").upper()
    available = MD.is_available(status) and (cell or {}).get("value") is not None
    return {
        "card_key": card_key,
        "display_name": m["display_name"],
        "public_name": m["public_name"],
        "unit": m.get("unit"),
        "status": status,
        "available": available,
        "raw_value": (cell or {}).get("value") if available else None,
        "display_value": (format_value(cell["value"], card_key) if available
                          else MD.NOT_AVAILABLE),
        "explanation": None if available else MD.explain(status),
        "evidence_id": (cell or {}).get("evidence_id"),
    }


def pretty_name(name: Optional[str]) -> str:
    """
    "Track track_1" -> "Track 1", for reading only.

    The resolved name itself is unchanged; `display_name` in the analytics layer still
    returns what it always returned, and an existing test pins that. This tidies the
    label at the point of display, and only when the redundancy is literally present.
    """
    text = str(name or "")
    if text.lower().startswith("track track_"):
        return "Track " + text.split("track_", 1)[1]
    return text


def player_name(bundle: Dict[str, Any]) -> str:
    return pretty_name((bundle.get("name") or {}).get("display")
                       or bundle.get("player_id"))
