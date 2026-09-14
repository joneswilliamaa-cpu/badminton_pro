"""
Suggested questions, offered only when the data can answer them.

A SUGGESTION IS A PROMISE
    Offering "How much of the court did the player cover?" when coverage is unavailable
    teaches a user that the tool is broken. Every suggestion here is generated from a
    metric that is actually measured for the selected player, so pressing one always
    produces an answer.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# (card key, category, icon, question). "perform" appears only in the sense of measured
# movement performance, and the answer says so explicitly.
METRIC_QUESTIONS: Sequence[Any] = (
    ("movement_distance", "Movement", "🏃", "How far did {player} move?"),
    ("average_speed", "Movement", "⚡", "What was {player}'s average measured speed?"),
    ("maximum_speed", "Movement", "🚀",
     "What was the highest measured speed for {player}?"),
    ("court_coverage", "Court Position", "📍",
     "How much of the court did {player} cover?"),
    ("tracking_duration", "Tracking Reliability", "⏱️",
     "How long was {player} tracked?"),
    ("visibility", "Tracking Reliability", "👁️",
     "How visible was {player} while tracked?"),
)

ALWAYS = (
    ("Match Summary", "📈", "Give me a match summary."),
    ("Tracking Reliability", "🔍", "How reliable is this analysis?"),
)


def suggest(player_label: Optional[str] = None,
            bundle: Optional[Dict[str, Any]] = None,
            comparable_with: Optional[str] = None,
            appearance_label: Optional[str] = None) -> List[Dict[str, str]]:
    """
    Questions this data can actually answer, for this player.

    A metric that is not measured produces no suggestion - the alternative is a button
    whose only possible answer is that the metric is missing.
    """
    from streamlit_app.services.report_service import formatters as F

    label = player_label or "this player"
    out: List[Dict[str, str]] = []
    cells = (bundle or {}).get("cells") or {}

    for card_key, category, icon, template in METRIC_QUESTIONS:
        if bundle is not None:
            if not F.measurement(cells.get(card_key), card_key)["available"]:
                continue
        out.append({"category": category, "icon": icon,
                    "question": template.format(player=label),
                    "card_key": card_key})

    if comparable_with:
        out.append({"category": "Compare Players", "icon": "📊",
                    "question": f"Compare {label} and {comparable_with}.",
                    "card_key": "movement_distance"})

    if appearance_label:
        out.append({"category": "Movement", "icon": "🎽",
                    "question": (f"How did the {appearance_label.lower()} move during "
                                 f"this video?"),
                    "card_key": "movement_distance"})

    for category, icon, question in ALWAYS:
        out.append({"category": category, "icon": icon, "question": question,
                    "card_key": None})
    return out


def by_category(suggestions: Sequence[Dict[str, str]]) -> Dict[str, List[Dict[str, str]]]:
    grouped: Dict[str, List[Dict[str, str]]] = {}
    for item in suggestions or []:
        grouped.setdefault(item["category"], []).append(item)
    return grouped
