"""
What each metric shows, and what it does not.

THE SECOND HALF IS THE POINT
    "Court coverage: 16.67%" invites a reader to conclude something about court control.
    Stating what a metric does NOT show is the only place that inference gets stopped,
    and it has to travel with the number rather than living in a footnote nobody opens.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

INTERPRETATIONS: Dict[str, Dict[str, str]] = {
    "movement_distance": {
        "label": "Movement Distance",
        "icon": "🏃",
        "shows": ("The measured distance travelled by the tracked player on the mapped "
                  "court."),
        "does_not_show": "Skill, effort, fitness, tactics, or playing quality.",
        "caveat": ("Distance accumulates while the player is tracked. A longer track "
                   "can record more distance without the player having moved more."),
    },
    "average_speed": {
        "label": "Average Speed",
        "icon": "⚡",
        "shows": "Average measured movement speed while tracked.",
        "does_not_show": "Maximum athletic ability or overall speed.",
        "caveat": ("Averaged over tracked frames only. Time when the player was not "
                   "tracked is not included."),
    },
    "maximum_speed": {
        "label": "Maximum Measured Speed",
        "icon": "🚀",
        "shows": "The highest court speed measured between two tracked positions.",
        "does_not_show": "Sprint ability. A single tracking artefact can produce a peak.",
        "caveat": ("Values above the human sprint record are tracking or homography "
                   "artefacts and are shown rather than filtered."),
    },
    "court_coverage": {
        "label": "Court Coverage",
        "icon": "📍",
        "shows": "Measured court grid areas occupied by the tracked player.",
        "does_not_show": "Court control or tactical quality.",
        "caveat": "Coverage depends on how long and how well the player was tracked.",
    },
    "tracking_duration": {
        "label": "Tracking Duration",
        "icon": "⏱️",
        "shows": "How long the tracker followed this player in this video.",
        "does_not_show": "Time on court, or playing time.",
        "caveat": ("A track that breaks and re-acquires appears as separate tracks, "
                   "each with its own duration."),
    },
    "visibility": {
        "label": "Visibility",
        "icon": "👁️",
        "shows": "How much of the tracked duration the player was visible.",
        "does_not_show": "Player performance.",
        "caveat": "Measured within the tracked period, not across the whole video.",
    },
    "frames_observed": {
        "label": "Frames Observed",
        "icon": "🎞️",
        "shows": "The number of frames in which this player was detected.",
        "does_not_show": "Anything about how the player moved in them.",
        "caveat": None,
    },
    "detection_availability": {
        "label": "Detection Availability",
        "icon": "🔍",
        "shows": ("The share of the tracked period in which the player was actually "
                  "detected rather than predicted."),
        "does_not_show": "Measurement correctness.",
        "caveat": None,
    },
    "pose_availability": {
        "label": "Pose Availability",
        "icon": "🦵",
        "shows": "The share of tracked frames with an estimated pose.",
        "does_not_show": "Technique, posture quality or movement efficiency.",
        "caveat": None,
    },
}


def interpret(card_key: str) -> Dict[str, Any]:
    """One metric's public explanation, or a stated absence."""
    found = INTERPRETATIONS.get(card_key)
    if found:
        return {"card_key": card_key, **found, "known": True}
    return {"card_key": card_key, "label": str(card_key).replace("_", " ").title(),
            "icon": "•", "known": False,
            "shows": "No public explanation is declared for this metric.",
            "does_not_show": ("Nothing here should be inferred from it until an "
                              "explanation is declared."),
            "caveat": None}


def explain_status(status: Optional[str]) -> str:
    """What a measurement status means for a reader, in one sentence."""
    s = str(status or "NOT_MEASURED").upper()
    return {
        "MEASURED": "The system measured this from the current footage.",
        "VALIDATED": "Checked against declared independent ground truth.",
        "MISSING": "This could not be calculated for this track.",
        "UNAVAILABLE": "This metric is not currently available from the pipeline.",
        "NOT_MEASURED": "No measurement was attempted or possible.",
        "AMBIGUOUS": "The available evidence cannot resolve this reliably.",
        "CONFLICTED": "Conflicting evidence was found, so no value is reported.",
        "NOT_VALIDATED": ("Computed by the pipeline but not checked against independent "
                          "ground truth."),
    }.get(s, "No value is reported for this metric.")


def card(card_key: str, cell: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    An insight card: value, unit, status and the two-sided explanation.

    Built through the public metric map so the number here is the same string shown
    everywhere else for the same measurement.
    """
    from streamlit_app.services.report_service import formatters as F
    meta = interpret(card_key)
    measurement = F.measurement(cell, card_key)
    return {
        "card_key": card_key,
        "icon": meta["icon"],
        "label": measurement["display_name"],
        "value": (measurement["display_value"] if measurement["available"]
                  else "Not available"),
        "raw_value": measurement["raw_value"],
        "unit": measurement["unit"],
        "status": measurement["status"],
        "available": measurement["available"],
        "shows": meta["shows"],
        "does_not_show": meta["does_not_show"],
        "caveat": meta.get("caveat"),
        "status_explanation": explain_status(measurement["status"]),
    }
