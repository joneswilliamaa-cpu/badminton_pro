"""
How far movement distance and speed can be trusted, declared once.

No estimator met all four accuracy criteria set before the benchmark
(reports/MOVEMENT_METRICS_FINAL_STATUS.md): the path the product computes overstates distance
by 57% to 267% on generated paths and reports about 80 m for a player standing still for ten
seconds. The stored values are therefore EXPERIMENTAL. They are still shown, because hiding
them would also hide that the player was tracked, but no page and no coach answer may present
them as an established physical distance or speed.

This module changes no measurement. It is the label, read by the pages and by the coach.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

EXPERIMENTAL, NOT_AFFECTED = "EXPERIMENTAL", "NOT_AFFECTED"
EXPERIMENTAL_KEYS = ("movement_distance", "average_speed", "maximum_speed")
CRITERIA_MET = False
ESTIMATOR_IN_USE = "raw frame-to-frame path length (unchanged)"

LABEL = "Experimental estimate"
SHORT_NOTE = "Experimental: tracking noise is known to inflate this value."
LIMITATION = ("Movement distance and speed are experimental estimates. Tracking noise is "
              "known to inflate them, and no estimator has met the accuracy criteria, so "
              "they are not reliable physical distances or speeds and small differences "
              "between players mean nothing.")


def status_for(card_key: Optional[str]) -> str:
    return EXPERIMENTAL if card_key in EXPERIMENTAL_KEYS else NOT_AFFECTED


def is_experimental(card_key: Optional[str]) -> bool:
    return card_key in EXPERIMENTAL_KEYS


def applies_to(bundles) -> bool:
    """Does any of these player bundles carry a movement distance or speed value?"""
    for bundle in bundles or []:
        cells = (bundle or {}).get("cells") or {}
        for key in EXPERIMENTAL_KEYS:
            cell = cells.get(key)
            if isinstance(cell, dict) and cell.get("value") is not None:
                return True
    return False


def describe() -> Dict[str, Any]:
    return {"status": EXPERIMENTAL, "metrics": list(EXPERIMENTAL_KEYS),
            "criteria_met": CRITERIA_MET, "estimator_in_use": ESTIMATOR_IN_USE,
            "label": LABEL, "limitation": LIMITATION,
            "validated_on_real_footage": False}
