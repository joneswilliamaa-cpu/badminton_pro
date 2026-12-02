"""
Technical wording turned into sentences a coach reads without translating.

WHAT THIS LAYER MAY AND MAY NOT DO
    It may RENAME and REPHRASE. It may not restate a value: every number it prints comes
    from `display_service.display_value`, which is the single gate deciding whether a cell
    may show a value at all. A second opinion on that question is how a card and a chart
    start disagreeing.

    It may not weaken a status either. "MISSING" becomes "This measurement is not
    available for the current video" — a longer way of saying the same thing, not a
    softer one. The exact status stays available to the badge and the advanced section.

WHY RENAME AT ALL
    "Track track_1 has visibility 1 fraction" is accurate and unreadable, and a reader who
    cannot parse a sentence does not check it. The renames below are one-to-one: each
    names the same metric the display layer names, in words.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import display_service as DS                  # noqa: E402
from streamlit_app.services import report_service as RS                   # noqa: E402

# Reader-facing name per metric. A key absent here keeps `report_service`'s own display
# name, so this table can only ever RENAME a metric, never introduce one.
PLAIN_NAMES = {
    "tracking_duration": "Time tracked",
    "frames_observed": "Frames the player was seen in",
    "visibility": "Share of the tracked period the player was visible",
    "movement_distance": "Measured movement",
    "average_speed": "Average measured speed",
    "maximum_speed": "Highest measured speed",
    "court_coverage": "Court area covered",
    "track_fragments": "Times the track restarted",
    "predicted_share": "Share of frames that were predicted rather than detected",
    "detection_availability": "Detection availability",
    "pose_availability": "Pose availability",
    "racket_availability": "Racket availability",
    "shuttle_association": "Shuttle association availability",
}

# What an absent measurement means, in the reader's terms. Each is the same claim as the
# status it replaces; none of them is weaker, and none of them is a zero.
ABSENCE = {
    "MISSING": "This measurement is not available for the current video.",
    "NOT_RUN": "This measurement was not produced for the current video.",
    "UNAVAILABLE": "This metric is not produced by the current analysis pipeline.",
    "NOT_MEASURED": "This metric is not produced by the current analysis pipeline.",
    "DATA_UNAVAILABLE": "The data needed for this measurement is not present.",
    "DISABLED": "The component that would produce this does not run in this "
                "configuration.",
    "NOT_COMPARABLE": "These two measurements cannot be validly compared.",
    "AMBIGUOUS": "The footage does not settle this.",
    "REJECTED": "A safety check refused this observation.",
    "REFUSED": "This could not be produced.",
    "BLOCKED": "A precondition for this has not been met.",
    "MODEL_ABSENT": "The language model is not installed, so no rewrite was produced.",
}
ABSENCE_DEFAULT = "This measurement is not available for the current video."

# The same distinctions in card-sized words. A card has no room for a sentence, but it
# still must not collapse "the pipeline never measures this" into "we did not measure it
# here" — they are different absences and a reader acts differently on each.
SHORT_ABSENCE = {
    "MISSING": "Not measured",
    "NOT_RUN": "Not measured",
    "UNAVAILABLE": "Not available in this analysis",
    "NOT_MEASURED": "Not available in this analysis",
    "DATA_UNAVAILABLE": "Data not present",
    "DISABLED": "Not available in this analysis",
    "NOT_COMPARABLE": "Not comparable",
    "AMBIGUOUS": "Not settled by the footage",
    "REJECTED": "Refused by a check",
    "REFUSED": "Could not be produced",
    "BLOCKED": "Blocked",
    "MODEL_ABSENT": "Model not installed",
}
SHORT_ABSENCE_DEFAULT = "Not measured"

NOT_A_ZERO = ("An unavailable measurement is not a zero: it means nothing was observed, "
              "not that nothing happened.")


def name(card_key: str) -> str:
    """The reader-facing metric name, falling back to the naming authority's own."""
    return PLAIN_NAMES.get(card_key) or RS.display_name(card_key)


def absence(status: Optional[str]) -> str:
    return ABSENCE.get(str(status or "").upper(), ABSENCE_DEFAULT)


def short_absence(status: Optional[str]) -> str:
    """The card-sized form. Never "0", never a raw status code."""
    return SHORT_ABSENCE.get(str(status or "").upper(), SHORT_ABSENCE_DEFAULT)


def value_or_absence(cell: Optional[Dict[str, Any]]) -> str:
    """The measurement, or a sentence saying why there is not one. Never "0"."""
    if DS.is_showable(cell):
        return DS.display_value(cell)
    return absence((cell or {}).get("evidence_status"))


def measurement(card_key: str, cell: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Name, value, unit and status together — the three the brief requires, plus why."""
    available = DS.is_showable(cell)
    return {
        "card_key": card_key,
        "name": name(card_key),
        "value": DS.display_value(cell) if available else None,
        "unit": (cell or {}).get("unit"),
        "status": (cell or {}).get("evidence_status") or "NOT_MEASURED",
        "available": available,
        "absence": None if available else absence((cell or {}).get("evidence_status")),
        # distance and speed are experimental estimates (movement_reliability); the screens
        # that draw this measurement show the label beside the value
        "reliability": _reliability(card_key),
        "reliability_note": _reliability_note(card_key) if available else None,
    }


def _reliability(card_key: str) -> str:
    from streamlit_app.services import movement_reliability as MR
    return MR.status_for(card_key)


def _reliability_note(card_key: str) -> Optional[str]:
    from streamlit_app.services import movement_reliability as MR
    return MR.SHORT_NOTE if MR.is_experimental(card_key) else None


def sentence(card_key: str, cell: Optional[Dict[str, Any]], label: str) -> str:
    """
    One measurement as a sentence about one player.

    `visibility` is special-cased because the literal reading — "visibility 1 fraction" —
    is the example the brief gives of wording nobody should have to decode.
    """
    if not DS.is_showable(cell):
        return f"{label}: {absence((cell or {}).get('evidence_status'))}"

    shown = DS.display_value(cell)
    if card_key == "visibility":
        raw = (cell or {}).get("value")
        if isinstance(raw, (int, float)) and float(raw) >= 1.0:
            return (f"{label} was visible for the whole of the tracked period "
                    f"({shown}).")
        return f"{label} was visible for {shown} of the tracked period."
    if card_key == "tracking_duration":
        return f"{label} was tracked for {shown}."
    if card_key == "movement_distance":
        return f"{label} recorded {shown} of measured movement."
    if card_key == "average_speed":
        return f"{label} moved at an average measured speed of {shown}."
    if card_key == "maximum_speed":
        return f"The highest measured speed for {label} was {shown}."
    if card_key == "court_coverage":
        return f"{label} was measured across {shown} of the court area."
    return f"{name(card_key)} for {label}: {shown}."


def availability_sentence(available: int, total: int, label: str) -> str:
    """How much of the picture exists for one player, without grading it."""
    if total and available == total:
        return f"Every measurement this report uses is available for {label}."
    if available:
        return (f"{available} of {total} measurements are available for {label}. "
                f"The rest are shown as unavailable rather than as zero.")
    return (f"No measurement in this report is available for {label}. "
            "That is an absence of data, not a score of zero.")


def court_zone_sentence(position: Optional[Dict[str, Any]], label: str) -> str:
    """
    Where the track was measured, in the descriptor service's own terms.

    Falls back to naming the ambiguity rather than picking a side: an unqualified "played
    on the left" that the samples do not support is the whole failure this avoids.
    """
    if not position or not position.get("samples"):
        return f"No measured court positions are available for {label}."
    side = (position.get("side") or {}).get("position")
    depth = (position.get("depth") or {}).get("position")
    parts = []
    if side and side != "AMBIGUOUS":
        parts.append(f"mostly on the {side.lower()} side")
    if depth and depth != "AMBIGUOUS":
        parts.append(f"mostly toward the {depth.lower()} of the court")
    if not parts:
        return (f"{label} was measured across the court without settling on one area, "
                f"so no single position is named.")
    return f"{label} was measured " + " and ".join(parts) + "."
