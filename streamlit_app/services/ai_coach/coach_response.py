"""
The structured coach response, and the deterministic answer that replaces a bad one.

A FAILED GENERATION IS NOT AN ERROR SCREEN
    Earlier in this project a rejected model answer produced "The AI response could not
    be verified" - technically honest and useless. The measurements were sitting there
    the whole time. So when validation fails, the reader gets the deterministic report
    instead: the same numbers, written by a template that cannot make a claim.

    The rejection is still recorded, still visible in Advanced Details, and still counted.
    What changes is that the reader gets an answer.
"""
from __future__ import annotations

import os
import re
import sys
from typing import Any, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services.ai_coach import limitations as LIM              # noqa: E402

SOURCE_MODEL = "QWEN_NARRATION"
SOURCE_FALLBACK = "DETERMINISTIC_FALLBACK"


def structure(text: str, context: Dict[str, Any], source: str) -> Dict[str, Any]:
    """
    A response in the shape the interface renders.

    Sentences are split rather than asked of the model: a model told to emit JSON emits
    JSON with a stray key or an unescaped quote often enough to matter, and the
    formatting is not the part worth risking.
    """
    body = " ".join(str(text or "").split())
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", body) if s.strip()]
    summary = " ".join(sentences[:2]) if sentences else ""
    observations = sentences[2:5]

    comparison = context.get("comparison") or {}
    explanation = comparison.get("deterministic_sentence") if comparison else None

    return {
        "summary": summary,
        "key_observations": observations,
        "comparison_explanation": explanation,
        "limitations": list(context.get("limitations") or []),
        "coaching_note": LIM.NOT_ABILITY,
        "source": source,
        "model_used": source == SOURCE_MODEL,
        "text": body,
    }


def deterministic(context: Dict[str, Any],
                  report: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    The answer built from measurements alone, with no model involved.

    Used when generation fails validation, when the model is absent, and whenever the
    question is a comparison - a comparison is computable, and asking a model to phrase
    one only adds a way to rank.
    """
    lines: List[str] = []
    comparison = context.get("comparison") or {}

    if comparison:
        if comparison.get("comparable"):
            lines.append(
                f"Based on the available measurements, {comparison['player_a']} recorded "
                f"{comparison['player_a_value']} of measured "
                f"{comparison['metric'].lower()}, and {comparison['player_b']} recorded "
                f"{comparison['player_b_value']}.")
            if comparison.get("difference"):
                lines.append(f"The measured difference was "
                             f"{comparison['difference']}.")
        else:
            lines.append(comparison.get("deterministic_sentence") or
                         (f"A complete comparison of {comparison['metric'].lower()} "
                          f"cannot be made from this video."))
    else:
        for player in context.get("players") or []:
            available = [m for m in player.get("metrics") or [] if m["available"]]
            absent = [m for m in player.get("metrics") or [] if not m["available"]]
            if available:
                lines.append(
                    f"Based on the available measurements, {player['label']} recorded "
                    + ", ".join(f"{m['display_value']} of {m['name'].lower()}"
                                for m in available[:3]) + ".")
            if absent:
                lines.append(f"{', '.join(m['name'] for m in absent)} "
                             f"{'is' if len(absent) == 1 else 'are'} not available for "
                             f"{player['label']} in this video, and "
                             f"{'is' if len(absent) == 1 else 'are'} not treated as "
                             f"zero.")

    if not lines:
        lines.append("The available measurements are limited for this question, so no "
                     "measured description can be given.")

    lines.append("These measurements describe this video only and do not establish "
                 "overall playing ability.")

    return {
        "summary": " ".join(lines[:2]),
        "key_observations": lines[2:],
        "comparison_explanation": comparison.get("deterministic_sentence"),
        "limitations": list(context.get("limitations") or []),
        "coaching_note": LIM.NOT_ABILITY,
        "source": SOURCE_FALLBACK,
        "model_used": False,
        "text": " ".join(lines),
    }
