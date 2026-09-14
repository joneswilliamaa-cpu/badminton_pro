"""
Linking a coach answer to the charts, without touching a single value.

HIGHLIGHTING IS NOT FILTERING
    A highlight dims the other players; it does not remove them. Removing them would
    change what the chart is a comparison of, and a reader who arrived from a sentence
    about two players would see a chart that appears to contain only two.

NO CHART VALUE IS EVER CHANGED HERE
    This module returns instructions - which metric, which players to emphasise. The
    series itself is produced by the analytics layer and passed through untouched.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

HIGHLIGHT_PLAYERS = "HIGHLIGHT_PLAYERS"
HIGHLIGHT_METRIC = "HIGHLIGHT_METRIC"
HIGHLIGHT_COMPARISON = "HIGHLIGHT_COMPARISON"
HIGHLIGHT_COURT = "HIGHLIGHT_COURT_POSITIONS"

ACTIONS = (HIGHLIGHT_PLAYERS, HIGHLIGHT_METRIC, HIGHLIGHT_COMPARISON,
           HIGHLIGHT_COURT)

VALUES_UNCHANGED = ("a chart action selects what to emphasise. It never changes a value, "
                    "a unit, a status or which players are plotted.")


def highlight_players(labels: Sequence[str],
                      metric: Optional[str] = None) -> Dict[str, Any]:
    return {"action": HIGHLIGHT_PLAYERS, "players": list(labels),
            "metric": metric, "values_unchanged": VALUES_UNCHANGED}


def highlight_metric(metric: str) -> Dict[str, Any]:
    return {"action": HIGHLIGHT_METRIC, "metric": metric,
            "values_unchanged": VALUES_UNCHANGED}


def highlight_comparison(label_a: str, label_b: str, metric: str) -> Dict[str, Any]:
    return {"action": HIGHLIGHT_COMPARISON, "players": [label_a, label_b],
            "metric": metric, "values_unchanged": VALUES_UNCHANGED}


def highlight_court_positions(labels: Sequence[str]) -> Dict[str, Any]:
    return {"action": HIGHLIGHT_COURT, "players": list(labels),
            "values_unchanged": VALUES_UNCHANGED}


def from_answer(mode: str, labels: Sequence[str],
                metrics_used: Sequence[str]) -> Optional[Dict[str, Any]]:
    """
    The chart action an answer implies, or None.

    Returns None rather than a default: an answer that implies no particular chart should
    not silently focus one, because the focus would look like part of the answer.
    """
    from streamlit_app.services.ai_coach import coaching_modes as MODES

    metric = next((m for m in metrics_used or []
                   if m in ("movement_distance", "average_speed", "maximum_speed",
                            "court_coverage")), None)
    if mode == MODES.PLAYER_COMPARISON_COACH and len(labels) >= 2 and metric:
        return highlight_comparison(labels[0], labels[1], metric)
    if mode == MODES.COURT_MOVEMENT_COACH and labels:
        return highlight_court_positions(labels)
    if metric and labels:
        return highlight_players(labels, metric)
    return None


def button_label(action: Optional[Dict[str, Any]]) -> Optional[str]:
    """What the button beside an answer should say."""
    if not action:
        return None
    if action["action"] == HIGHLIGHT_COURT:
        return "📊 Show Court Heatmap"
    metric = str(action.get("metric") or "").replace("_", " ").title()
    return f"📊 Show {metric} Chart" if metric else "📊 Show Chart"
