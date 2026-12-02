"""
Suggested questions, gated on what this video can actually answer.

WHY A SUGGESTION IS A PROMISE
    A button that reads "How far did Aarav move?" tells the reader the system knows how
    far Aarav moved. Pressing it and being told the metric is missing is worse than never
    offering it: the reader now has to work out whether the data is absent or the system
    is broken, and the button implied the first was not the case.

    So every suggestion is checked against the bundle before it is offered. A metric with
    no value produces no question about that metric.

WHAT IS NEVER SUGGESTED
    "Who is the better player?" · "Who is fitter?" · "Who has better technique?"

    Not because the coach would answer them badly - it refuses them correctly, and
    `coaching_modes` has held that line for a while. They are not suggested because a
    suggested question is an offer, and offering a question the system exists to refuse
    teaches the reader the system is evasive rather than that the measurement does not
    exist.

WHERE THE QUESTIONS COME FROM
    `ai_coach.coach_questions`, which already owns the metric-to-question templates and
    already consults the formatter for availability. This module adds the comparison
    shapes, the court and availability shapes, and the ban - it does not restate the
    templates, because two lists of suggested questions would drift and the drift would
    show as a button that no longer matches its answer.
"""
from __future__ import annotations

import os
import re
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import coach_intelligence as CINT              # noqa: E402
from streamlit_app.services import report_service as RS                    # noqa: E402
from streamlit_app.services.ai_coach import coach_questions as CQ          # noqa: E402
from streamlit_app.services.ai_coach import coaching_modes as CM           # noqa: E402

SERVICE_VERSION = "coach_suggestions/1"

PLAYER = "PLAYER"
COMPARISON = "COMPARISON"
COURT = "COURT"
AVAILABILITY = "AVAILABILITY"
RALLY = "RALLY"
STROKE = "STROKE"

NEVER_SUGGESTED = (
    "The coach refuses questions about ability, fitness, technique and tactics because "
    "nothing in this pipeline measures them. They are also never SUGGESTED: an offered "
    "question is a promise that an answer exists.")


def _available(bundle: Optional[Dict[str, Any]], card_key: str) -> bool:
    """Whether this metric carries a value, decided by the report layer's own formatter."""
    from streamlit_app.services.report_service import formatters as F

    cells = (bundle or {}).get("cells") or {}
    return bool(F.measurement(cells.get(card_key), card_key)["available"])


def available_metrics(bundle: Optional[Dict[str, Any]],
                      metrics: Sequence[str] = CINT.MOVEMENT_METRICS) -> List[str]:
    return [key for key in metrics if _available(bundle, key)]


def is_refused(question: str) -> bool:
    """Whether the coach would refuse this question. Asked before it is ever offered."""
    # the same classification and registry step the coach's router applies
    from streamlit_app.services.ai_coach import capabilities as CAPS
    return CAPS.apply_registry(question, CM.classify(question))["mode"] == CM.REFUSED


def _keep(items: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Drop anything the coach would refuse.

    Checked against `coaching_modes` rather than against a word list of this module's
    own: one definition of "unsupported", so a topic that becomes refusable later stops
    being suggested at the same moment.
    """
    return [item for item in items if not is_refused(item["question"])]


# ==================================================== one player
def for_player(label: str, bundle: Optional[Dict[str, Any]] = None,
               position: Optional[Dict[str, Any]] = None,
               appearance_label: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    What can be asked about this player, given what was measured for them.

    The court question appears only when court positions exist, and the movement
    questions only for metrics that carry a value.
    """
    out: List[Dict[str, Any]] = []
    for item in CQ.suggest(label, bundle, appearance_label=appearance_label):
        if item.get("card_key") is None:
            continue                      # the generic ones are added below, in order
        out.append({"kind": PLAYER, "icon": item["icon"], "category": item["category"],
                    "question": item["question"], "card_key": item["card_key"],
                    "player": label})

    if _available(bundle, "movement_distance"):
        out.append({"kind": PLAYER, "icon": "🏃", "category": "Movement",
                    "question": f"Show {label}'s movement.",
                    "card_key": "movement_distance", "player": label})

    if position and position.get("samples"):
        out.append({"kind": COURT, "icon": "📍", "category": "Court",
                    "question": f"Where did {label} spend most of the time on court?",
                    "card_key": "court_coverage", "player": label})
        out.append({"kind": COURT, "icon": "🗺", "category": "Court",
                    "question": f"Show {label}'s court heatmap.",
                    "card_key": "court_coverage", "player": label})

    out.append({"kind": AVAILABILITY, "icon": "📋", "category": "Data",
                "question": f"What measurements are available for {label}?",
                "card_key": None, "player": label})
    return _keep(out)


# ==================================================== two players
def for_comparison(label_a: str, label_b: str,
                   bundle_a: Optional[Dict[str, Any]] = None,
                   bundle_b: Optional[Dict[str, Any]] = None
                   ) -> List[Dict[str, Any]]:
    """
    What can be compared, which is only what BOTH players have.

    A metric one player is missing produces no comparison question. Offering it would
    promise a comparison whose only possible answer is that it cannot be made.
    """
    out: List[Dict[str, Any]] = [
        {"kind": COMPARISON, "icon": "⚖️", "category": "Compare",
         "question": f"Compare {label_a} and {label_b}.", "card_key": None,
         "players": [label_a, label_b]}]

    for card_key in CINT.MOVEMENT_METRICS:
        if not (_available(bundle_a, card_key) and _available(bundle_b, card_key)):
            continue
        out.append({"kind": COMPARISON, "icon": "📊", "category": "Compare",
                    "question": f"Compare their {RS.display_name(card_key).lower()}.",
                    "card_key": card_key, "players": [label_a, label_b]})

    out.append({"kind": AVAILABILITY, "icon": "📋", "category": "Data",
                "question": "What measurements are available for both players?",
                "card_key": None, "players": [label_a, label_b]})
    return _keep(out)


# ==================================================== the whole panel
def for_events(records: Optional[Sequence[dict]] = None) -> List[Dict[str, Any]]:
    """
    Rally and stroke questions, offered only where the capability exists.

    A stroke question is NEVER offered while classification is inactive, and a rally
    winner question is never offered at all — the winner is not a thin measurement, it is
    one this pipeline does not observe, so no footage would make the question answerable.
    """
    from streamlit_app.services import analysis_capability as CAP

    out: List[Dict[str, Any]] = []
    rally = CAP.rally_capability(records)
    if rally["countable"] and rally["rallies"]:
        out.append({"kind": RALLY, "icon": "🔄", "category": "Rally",
                    "question": "What happened in Rally 1?", "card_key": None,
                    "reason": "rally_available"})
        out.append({"kind": RALLY, "icon": "🏆", "category": "Rally",
                    "question": "Show me the longest rally.", "card_key": None,
                    "reason": "rally_duration_measured"})

    stroke = CAP.stroke_capability(records)
    if stroke["named_strokes_available"]:
        out.append({"kind": STROKE, "icon": "🏸", "category": "Stroke",
                    "question": "What strokes were played?", "card_key": None,
                    "reason": "stroke_classification_active"})
    return _keep(out)


def build(label: Optional[str] = None,
          bundle: Optional[Dict[str, Any]] = None,
          position: Optional[Dict[str, Any]] = None,
          compare_label: Optional[str] = None,
          compare_bundle: Optional[Dict[str, Any]] = None,
          appearance_label: Optional[str] = None,
          records: Optional[Sequence[dict]] = None,
          limit: int = 8) -> Dict[str, Any]:
    """Every suggestion this data supports, capped so the panel stays readable."""
    suggestions: List[Dict[str, Any]] = []
    if label:
        suggestions += for_player(label, bundle, position, appearance_label)
    if label and compare_label and compare_label != label:
        suggestions += for_comparison(label, compare_label, bundle, compare_bundle)
    suggestions += for_events(records)

    seen, unique = set(), []
    for item in suggestions:
        if item["question"] in seen:
            continue
        seen.add(item["question"])
        unique.append(item)

    return {
        "service_version": SERVICE_VERSION,
        "suggestions": unique[:limit],
        "all": unique,
        "available_metrics": available_metrics(bundle),
        "never_suggested": NEVER_SUGGESTED,
    }
