"""
Human-readable presentation of evidence cells.

WHY THIS IS A SEPARATE LAYER FROM `render_value`
    `evidence_service.render_value()` is the auditable form: full measured precision,
    6 decimal places, nothing hidden. It stays exactly as it is and remains what the
    Advanced Evidence page and every table show.

    This module is the READING form: "17.31 m" instead of "17.3087 meters". A dashboard
    that shows six decimal places to a coach is not more honest, it is less readable, and
    a reader who cannot scan the number does not check it either.

THE ROUNDING NEVER CHANGES WHAT IS PERMITTED
    Every function here asks `evidence_service` whether a value may be shown at all, and
    a status that forbids a value still renders as the STATUS. Rounding is applied to
    numbers that were already cleared for display; it can never turn an UNAVAILABLE into
    a number, and it never converts a missing measurement into 0.

    The exact value stays reachable one click away in the evidence drawer, so nothing
    that rounding drops is lost - it is relocated.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import evidence_service as EV                 # noqa: E402

SERVICE_VERSION = "display_service/1"

# Unit -> (short symbol, decimal places, is_percentage).
# `fraction` is the only unit that changes MAGNITUDE on the way to the screen, and it is
# the one most likely to mislead: 0.0556 and 5.56% are the same measurement, and a reader
# shown the first will read it as 0.06 of something rather than as 5.6% of the court.
UNIT_DISPLAY: Dict[str, Any] = {
    "meters": ("m", 2, False),
    "meters_per_second": ("m/s", 2, False),
    "seconds": ("s", 1, False),
    "frames": ("frames", 0, False),
    "count": ("", 0, False),
    "fraction": ("%", 2, True),
    "percent": ("%", 2, False),
    "degrees": ("°", 1, False),
    "pixels": ("px", 0, False),
    "pixels_per_second": ("px/s", 1, False),
}

# Metrics whose "count" unit reads better with a word beside it.
COUNT_NOUNS: Dict[str, str] = {
    "track_fragments": "fragment",
    "fragmentation": "fragment",
    "players_detected": "player",
    "player_tracks": "track",
    "rally_candidates": "candidate",
    "contact_candidates": "candidate",
    "contact_events": "event",
    "shot_candidates": "candidate",
}


def unit_symbol(unit: Optional[str]) -> str:
    return UNIT_DISPLAY.get(str(unit or "").lower(), (str(unit or ""), 2, False))[0]


def format_number(value: Any, unit: Optional[str],
                  metric_name: Optional[str] = None) -> str:
    """
    A number as a person would write it. Callers must have checked status first.

    Trailing zeros are kept: 17.30 m and 17.3 m are the same quantity, but a column of
    values that all carry the same precision is far easier to compare down.
    """
    symbol, places, is_fraction = UNIT_DISPLAY.get(
        str(unit or "").lower(), ("", 2, False))
    if isinstance(value, bool):
        return "yes" if value else "no"
    if not isinstance(value, (int, float)):
        return str(value)

    shown = float(value) * 100.0 if is_fraction else float(value)
    text = f"{shown:,.{places}f}"

    if symbol == "%":
        return f"{text}%"
    if not symbol:
        noun = COUNT_NOUNS.get(str(metric_name or "").lower())
        if noun:
            plural = "" if abs(shown) == 1 else "s"
            return f"{text} {noun}{plural}"
        return text
    return f"{text} {symbol}"


def display_value(cell: Optional[Dict[str, Any]]) -> str:
    """
    THE reading-form display rule. Status is checked before any formatting happens.

    A cell whose status forbids a value returns the STATUS word, exactly as the auditable
    rule does. There is no argument to this function that makes it print a zero instead.
    """
    if not cell:
        return "NOT_MEASURED"
    status = (cell.get("evidence_status") or cell.get("status")
              or "NOT_MEASURED").upper()
    if status not in EV.VALUE_BEARING:
        return status
    value = cell.get("value")
    if value is None:
        return f"{status}_BUT_NO_VALUE"
    return format_number(value, cell.get("unit"), cell.get("metric_name"))


def exact_value(cell: Optional[Dict[str, Any]]) -> str:
    """The auditable form, for the evidence drawer. Never rounded."""
    if not cell:
        return "NOT_MEASURED"
    return EV.render_value(cell.get("value"),
                           cell.get("evidence_status") or cell.get("status"),
                           cell.get("unit"))


def is_showable(cell: Optional[Dict[str, Any]]) -> bool:
    """Whether this cell carries a number a reader may be shown."""
    if not cell:
        return False
    status = (cell.get("evidence_status") or cell.get("status") or "").upper()
    return status in EV.VALUE_BEARING and cell.get("value") is not None


def empty_state(status: Optional[str]) -> str:
    """
    What to say instead of a number, in words rather than in vocabulary.

    Three different absences, three different sentences. Collapsing them to one message
    would tell the reader nothing about whether to wait, enable something, or stop asking.
    """
    st = (status or "NOT_MEASURED").upper()
    if st == "MISSING":
        # Distinct from UNAVAILABLE: the pipeline tried to measure this track and got
        # nothing, rather than the metric not existing here at all. Saying "0" would
        # claim the player did not move.
        return "Not available for this track."
    if st in ("UNAVAILABLE", "DATA_UNAVAILABLE", "NOT_MEASURED"):
        return "Not available from the current pipeline."
    if st in ("NOT_VALIDATED", "CANDIDATE", "HIGH_EVIDENCE", "NOT_PROMOTED"):
        return "Available as experimental evidence but not validated."
    if st == "AMBIGUOUS":
        return "The footage does not settle this."
    if st in ("REJECTED", "REFUSED"):
        return "A guard refused this observation."
    if st in ("MODEL_ABSENT", "DISABLED"):
        return "This component does not run in the current configuration."
    return "No measured data available."


# ============================================================ summary card
def performance_summary(bundles: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """
    The headline card: how many tracks, and which recorded the highest measured value.

    "HIGHEST MEASURED" is the whole point of the wording. It is a statement about a
    number this pipeline produced, not about who played better - and the two are not the
    same claim even when the same track wins both. A player can record more distance
    because the tracker fragmented and re-acquired them, which is a fact about tracking.
    """
    leaders: List[Dict[str, Any]] = []
    for key, label, unit in (("movement_distance", "Highest measured movement", "meters"),
                             ("average_speed", "Highest measured average speed",
                              "meters_per_second")):
        best = None
        for b in bundles:
            cell = (b.get("cells") or {}).get(key)
            if not is_showable(cell):
                continue
            if best is None or cell["value"] > best[1]["value"]:
                best = ((b.get("name") or {}).get("display", b.get("player_id")), cell)
        if best is None:
            leaders.append({"metric_key": key, "label": label, "player": None,
                            "display": None, "status": "DATA_UNAVAILABLE",
                            "note": "no track recorded a measured value for this metric"})
        else:
            leaders.append({"metric_key": key, "label": label, "player": best[0],
                            "display": display_value(best[1]),
                            "exact": exact_value(best[1]),
                            "evidence_id": best[1].get("evidence_id"),
                            "status": best[1].get("evidence_status")})
    return {
        "service_version": SERVICE_VERSION,
        "tracks": len(bundles),
        "leaders": leaders,
        "claim_wording": "HIGHEST MEASURED",
        "wording_rule": ("the superlative describes a measurement, never a player. "
                         "'Best player' is a judgement this pipeline has no evidence "
                         "for, and recording more distance can also mean the tracker "
                         "fragmented and re-acquired the same person."),
    }


# ============================================================ detail groups
# The order a person reads a player in: who, then how well they were tracked, then what
# they did, then what the experimental layers could say.
DETAIL_GROUPS: Sequence[Any] = (
    ("identity", "Identity", ()),
    ("tracking", "Tracking", ("tracking_duration", "frames_observed", "visibility",
                              "track_fragments", "detection_availability",
                              "predicted_share")),
    ("movement", "Movement", ("movement_distance", "average_speed", "maximum_speed")),
    ("court", "Court", ("court_coverage",)),
    ("pose", "Pose", ("pose_availability",)),
    ("availability", "Availability", ("racket_availability", "shuttle_association")),
    ("appearance", "Appearance", ()),
)


def detail_sections(bundle: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The player's cells arranged into the reading groups, statuses preserved."""
    cells = bundle.get("cells") or {}
    out: List[Dict[str, Any]] = []
    for key, title, metric_keys in DETAIL_GROUPS:
        items = [cells[k] for k in metric_keys if k in cells]
        out.append({"key": key, "title": title, "cells": items,
                    "showable": sum(1 for c in items if is_showable(c)),
                    "total": len(items)})
    return out


# ============================================================ LLM payload
def llm_summary(bundles: Sequence[Dict[str, Any]],
                metric_keys: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """
    A structured, readable summary of exactly what the UI is showing.

    The model gets metric names, values, units, statuses and player identity - the same
    figures on screen - rather than a wall of evidence ids. Ids remain attached as
    provenance so every number stays traceable, but they are not the content: a prompt
    made mostly of hex strings spends the model's attention on tokens that carry no
    meaning, and the numbers it is supposed to reason about get lost among them.
    """
    keys = list(metric_keys) if metric_keys else [
        "movement_distance", "average_speed", "maximum_speed", "court_coverage",
        "visibility", "tracking_duration", "track_fragments"]
    players = []
    for b in bundles:
        cells = b.get("cells") or {}
        metrics, unavailable = [], []
        for k in keys:
            c = cells.get(k)
            if not c:
                continue
            if is_showable(c):
                metrics.append({
                    "metric": c.get("label") or c.get("metric_name"),
                    "value": c.get("value"),
                    "display": display_value(c),
                    "unit": c.get("unit"),
                    "status": c.get("evidence_status"),
                    "evidence_id": c.get("evidence_id"),
                })
            else:
                unavailable.append({"metric": c.get("label") or c.get("metric_name"),
                                    "status": c.get("evidence_status")})
        players.append({
            "player": (b.get("name") or {}).get("display", b.get("player_id")),
            "track": (b.get("name") or {}).get("track_id"),
            "name_source": (b.get("name") or {}).get("source"),
            "metrics": metrics,
            "not_measured": unavailable,
        })
    return {
        "service_version": SERVICE_VERSION,
        "players": players,
        "comparison": performance_summary(bundles),
        "instruction_context": (
            "these are measured tracking metrics. They do not by themselves establish "
            "playing ability, skill, effort or match outcome."),
    }


def render_emitted(cell):
    """
    The count a component EMITTED, or the reason there is not one.

    Lives here as well as in `evidence_service` on purpose: this module is new, so a
    running Streamlit server imports it fresh, while a function added to an
    already-imported module stays invisible until the server restarts.

    `cell.get("emitted_count", 0)` printed "0 emitted" whenever the field was missing.
    Zero emissions and no record of emissions are different facts, and the reader cannot
    tell them apart once both print as 0.
    """
    n = (cell or {}).get("emitted_count")
    if n is None:
        return "NOT_RECORDED"
    return "{:,} emitted".format(n)
