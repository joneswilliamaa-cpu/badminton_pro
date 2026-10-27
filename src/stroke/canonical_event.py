"""
The canonical production stroke event, and the wall that keeps dataset labels out of it.

WHY THIS MODULE IS THE WALL
    The hierarchy's whole value is that different corpora can contribute different parts
    of the taxonomy. That only works if there is exactly one place where a dataset-specific
    label becomes a production label, and that place refuses everything it has not been
    told to accept. Without it, "multi-dataset" becomes "several vocabularies leaking into
    the dashboard", which is the failure the 12-class checkpoint already demonstrated.

    So: `canonical_event()` raises on a legacy label. It does not warn, coerce or drop.

WHAT MAY NEVER REACH PRODUCTION
    block, net_kill, press, push, a bare `serve`, and any dataset-native string such as
    a ShuttleSet22 Chinese label. These stay in the adapter layer with their provenance.

UNCERTAINTY IS A VALUE, NOT AN ABSENCE
    `stroke_class` may be None when the hierarchy declined. That is a real outcome and is
    carried explicitly, with the stage that declined and why.
"""
from __future__ import annotations

import datetime
import os
import sys
from typing import Any, Dict, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

SCHEMA_VERSION = "canonical_stroke_event/1"

# The nine, in production order.
CANONICAL_CLASSES = ("Smash", "Drop", "Clear", "Drive", "Lift", "Net Shot",
                     "High Serve", "Flick Serve", "Low Serve")

SERVE_CLASSES = ("High Serve", "Flick Serve", "Low Serve")
NON_SERVE_CLASSES = ("Smash", "Drop", "Clear", "Drive", "Lift", "Net Shot")

SERVE = "SERVE"
NON_SERVE = "NON_SERVE"
FAMILIES = (SERVE, NON_SERVE)

# Declined outcomes. Each names the stage that declined, so a reader knows whether the
# hierarchy could not tell serve from rally, or could not tell one serve from another.
UNCERTAIN_FAMILY = "UNCERTAIN_FAMILY"
UNCERTAIN_SERVE_SUBTYPE = "UNCERTAIN_SERVE_SUBTYPE"
UNCERTAIN_NON_SERVE = "UNCERTAIN_NON_SERVE"
UNCERTAIN_STATES = (UNCERTAIN_FAMILY, UNCERTAIN_SERVE_SUBTYPE, UNCERTAIN_NON_SERVE)

# Labels that exist in some corpus and must never become a production class.
FORBIDDEN_LABELS = frozenset({
    "block", "net_kill", "press", "push", "serve",
    "Block", "Net Kill", "Press", "Push", "Serve",
    "Serve (undifferentiated)", "legacy_serve", "smash_v2",
})

PROVENANCE_STATES = ("GROUND_TRUTH", "PREDICTED", "DERIVED", "UNVERIFIED")

REQUIRED_FIELDS = (
    "event_id", "match_id", "video_id", "frame_start", "contact_frame", "frame_end",
    "timestamp", "player_id", "player_role", "court_position", "stroke_family",
    "stroke_class", "confidence", "model_version", "source_dataset",
    "provenance_status",
)


class CanonicalEventError(ValueError):
    """A label or shape that must not reach production. Never caught and defaulted."""


def _reject_legacy(value: Optional[str], field: str) -> None:
    if value is None:
        return
    if value in FORBIDDEN_LABELS:
        raise CanonicalEventError(
            "%s=%r is a dataset-specific label and may not reach the canonical event "
            "layer. Legacy and off-taxonomy labels stay in the adapter with their "
            "provenance; they are never renamed into a production class." % (field, value))


def canonical_event(*, event_id: str, match_id: str, video_id: str,
                    frame_start: int, contact_frame: int, frame_end: int,
                    timestamp: float, player_id: Optional[str],
                    player_role: Optional[str], court_position: Optional[Any],
                    stroke_family: Optional[str], stroke_class: Optional[str],
                    confidence: Optional[float], model_version: str,
                    source_dataset: str, provenance_status: str,
                    uncertain_state: Optional[str] = None,
                    family_confidence: Optional[float] = None,
                    **extra) -> Dict[str, Any]:
    """
    Build one canonical event, or refuse.

    `stroke_class` None is legal and means the hierarchy declined; `uncertain_state` must
    then say which stage declined. A class WITHOUT a family, or a serve class under
    NON_SERVE, is a contradiction and is refused rather than repaired.
    """
    _reject_legacy(stroke_class, "stroke_class")

    if stroke_class is not None and stroke_class not in CANONICAL_CLASSES:
        raise CanonicalEventError(
            "stroke_class=%r is not one of the nine canonical classes: %s"
            % (stroke_class, list(CANONICAL_CLASSES)))

    if stroke_family is not None and stroke_family not in FAMILIES:
        raise CanonicalEventError(
            "stroke_family=%r must be %s or None" % (stroke_family, list(FAMILIES)))

    # the hierarchy must not contradict itself
    if stroke_class in SERVE_CLASSES and stroke_family != SERVE:
        raise CanonicalEventError(
            "%s is a serve class but stroke_family=%r" % (stroke_class, stroke_family))
    if stroke_class in NON_SERVE_CLASSES and stroke_family != NON_SERVE:
        raise CanonicalEventError(
            "%s is a non-serve class but stroke_family=%r"
            % (stroke_class, stroke_family))

    if stroke_class is None:
        if uncertain_state not in UNCERTAIN_STATES:
            raise CanonicalEventError(
                "an event with no stroke_class must name the stage that declined; "
                "uncertain_state=%r is not one of %s"
                % (uncertain_state, list(UNCERTAIN_STATES)))
    elif uncertain_state is not None:
        raise CanonicalEventError(
            "stroke_class=%r was produced but uncertain_state=%r is also set"
            % (stroke_class, uncertain_state))

    if provenance_status not in PROVENANCE_STATES:
        raise CanonicalEventError(
            "provenance_status=%r must be one of %s"
            % (provenance_status, list(PROVENANCE_STATES)))

    if not (frame_start <= contact_frame <= frame_end):
        raise CanonicalEventError(
            "frame window is not ordered: %s <= %s <= %s"
            % (frame_start, contact_frame, frame_end))

    event = {
        "schema_version": SCHEMA_VERSION,
        "event_id": event_id,
        "match_id": match_id,
        "video_id": video_id,
        "frame_start": int(frame_start),
        "contact_frame": int(contact_frame),
        "frame_end": int(frame_end),
        "timestamp": float(timestamp),
        "player_id": player_id,
        "player_role": player_role,
        "court_position": court_position,
        "stroke_family": stroke_family,
        "stroke_class": stroke_class,
        "confidence": confidence,
        "family_confidence": family_confidence,
        "uncertain_state": uncertain_state,
        "model_version": model_version,
        # Kept for provenance and audit. NOT the production taxonomy, and the dashboard
        # and AI Coach must never surface it as a stroke name.
        "source_dataset": source_dataset,
        "provenance_status": provenance_status,
    }
    event.update(extra)
    missing = [f for f in REQUIRED_FIELDS if f not in event]
    if missing:
        raise CanonicalEventError("canonical event is missing %s" % missing)
    return event


def display_class(event: Dict[str, Any]) -> str:
    """What a reader is shown. Never a dataset label, never a bare None."""
    if event.get("stroke_class"):
        return event["stroke_class"]
    return {
        UNCERTAIN_FAMILY: "Unknown (serve or rally stroke could not be determined)",
        UNCERTAIN_SERVE_SUBTYPE: "Serve (subtype uncertain)",
        UNCERTAIN_NON_SERVE: "Unknown (stroke type uncertain)",
    }.get(event.get("uncertain_state"), "Unknown")


def is_production_safe(event: Dict[str, Any]) -> bool:
    """True when nothing in this event would leak a dataset vocabulary to a reader."""
    if event.get("stroke_class") in FORBIDDEN_LABELS:
        return False
    if event.get("stroke_class") is not None and \
            event["stroke_class"] not in CANONICAL_CLASSES:
        return False
    return True
