"""
Conversational context for the AI analysis page.

WHAT CARRIES OVER, AND WHAT DOES NOT
    A follow-up inherits the SUBJECT of the previous turn - which players were being
    discussed, and which metric. It never inherits the previous ANSWER. "Why?" re-reads
    the same evidence and is validated from scratch; it does not elaborate on text that
    already passed a gate, because elaboration is exactly where a model adds the
    unsupported sentence that the first answer did not contain.

WHY RESOLUTION IS EXPLICIT RATHER THAN A CHAT TRANSCRIPT
    Passing the whole conversation to the model would let turn 3 quote a number that turn
    1 mentioned but the current evidence bundle does not contain. Each turn is grounded
    against the bundle alone, so a stale number cannot survive by being repeated.
"""
from __future__ import annotations

import os
import re
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

SERVICE_VERSION = "conversation_service/1"
MAX_TURNS = 12

# Questions that carry no subject of their own and must borrow the previous turn's.
_FOLLOW_UP = re.compile(
    r"^\s*(?:why|why\?|why is that|how come|what about (?:it|that|them)|"
    r"and\?|so\?|explain|tell me more|go on|elaborate|more detail|details)\b",
    re.I)

# A reference to something already named rather than to a new entity.
_ANAPHORA = re.compile(r"\b(?:them|they|those|these|that one|the same|both of them)\b",
                       re.I)

_SHOW_ME = re.compile(r"^\s*(?:show me|show|open|display|view)\b", re.I)


def new_history() -> List[Dict[str, Any]]:
    return []


def is_follow_up(question: str) -> bool:
    """Whether this question needs the previous turn to mean anything."""
    q = str(question or "")
    return bool(_FOLLOW_UP.match(q) or _ANAPHORA.search(q))


def is_show_request(question: str) -> bool:
    """'Show me Player 5' asks the UI to focus, not the model to speak."""
    return bool(_SHOW_ME.match(str(question or "")))


def resolve(question: str,
            history: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """
    The question to actually answer, plus what it inherited and from where.

    A follow-up with no previous turn is NOT silently answered as a fresh question: the
    user asked "why" about something, and answering a different question would look like
    an answer.
    """
    q = str(question or "").strip()
    out: Dict[str, Any] = {
        "service_version": SERVICE_VERSION,
        "asked": q,
        "effective_question": q,
        "is_follow_up": is_follow_up(q),
        "is_show_request": is_show_request(q),
        "inherited": None,
        "inherited_from": None,
    }
    if not out["is_follow_up"]:
        return out

    previous = next((t for t in reversed(list(history))
                     if t.get("resolved_subject")), None)
    if previous is None:
        out["status"] = "NO_CONTEXT"
        out["reason"] = ("this question refers to a previous answer, and there is no "
                         "previous answer in this conversation to refer to.")
        return out

    subject = previous["resolved_subject"]
    out["inherited"] = subject
    out["inherited_from"] = previous.get("question")
    out["effective_question"] = _rewrite(q, subject)
    out["status"] = "RESOLVED"
    out["note"] = (f"read as a follow-up about {subject.get('label')}. The evidence is "
                   f"re-read and re-validated; the previous answer is not extended.")
    return out


def _rewrite(question: str, subject: Dict[str, Any]) -> str:
    """
    Turn a context-free follow-up into a standalone question.

    Rewriting rather than appending history keeps every turn independently groundable:
    the resulting question is answered against the current bundle and nothing else.
    """
    label = subject.get("label") or "the players"
    metric = subject.get("metric_label")
    if _FOLLOW_UP.match(question):
        if metric:
            return f"What is the measured {metric} for {label}?"
        return f"What is the measured performance of {label}?"
    return re.sub(_ANAPHORA, label, question)


def record(history: List[Dict[str, Any]], turn: Dict[str, Any]
           ) -> List[Dict[str, Any]]:
    """Append a turn and keep the history bounded."""
    out = list(history or [])
    out.append(turn)
    return out[-MAX_TURNS:]


def subject_from(intent: str, entity: Dict[str, Any],
                 metric_label: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """
    What a later 'why?' would be about. None when the turn resolved to nobody, so a
    follow-up after a refusal inherits nothing rather than inheriting the refusal.
    """
    status = str((entity or {}).get("status") or "")
    if status == "RESOLVED":
        label = (entity.get("display")
                 or (entity.get("player_ids") or [None])[0]
                 or "that player")
        return {"label": label, "player_ids": [entity.get("player_id")],
                "intent": intent, "metric_label": metric_label}
    if status in ("ALL_PLAYERS", "MATCH"):
        return {"label": "the players" if status == "ALL_PLAYERS" else "this match",
                "player_ids": list(entity.get("player_ids") or []),
                "intent": intent, "metric_label": metric_label}
    return None
