"""
Conversation context for the coach: what "he" means, and nothing more.

WHAT THIS REMEMBERS
    Which TRACKS the previous turn resolved to, which metric it was about, and what kind
    of question it was. Four fields, scoped to one video and one analysis.

WHAT IT DELIBERATELY DOES NOT REMEMBER
    A name, as an identity. "Aarav" is a label somebody typed onto a track in this video;
    it is not a person the system knows. Storing the name and re-resolving it later would
    silently change who "he" means the moment a second track was given the same name — so
    the context stores `{video_id, analysis_id, track_id}` and the name is looked up for
    display each time.

WHY A PRONOUN IS EXPANDED RATHER THAN PASSED THROUGH
    "What about his movement?" is rewritten to "What about Aarav's movement?" BEFORE the
    resolver sees it, so the one resolver still decides who is meant. The alternative —
    teaching the resolver about pronouns — would give it two jobs and one of them would
    have no evidence behind it.

WHEN CONTEXT IS REFUSED
    A pronoun with nothing to refer to is not answered about somebody plausible. It
    returns NO_CONTEXT and says so. Answering a question the reader did not ask, under a
    heading that says they did, is the failure this whole layer is arranged to avoid.
"""
from __future__ import annotations

import os
import re
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import conversation_service as CV              # noqa: E402
from streamlit_app.services import player_display_service as PDS           # noqa: E402

SERVICE_VERSION = "coach_conversation_service/1"

CONTEXT_KEY = "cd_context"
HISTORY_KEY = "cd_history"
MAX_TURNS = 12

RESOLVED = "RESOLVED"
NO_CONTEXT = "NO_CONTEXT"
NOT_A_FOLLOW_UP = "NOT_A_FOLLOW_UP"
STALE_CONTEXT = "STALE_CONTEXT"

# Singular pronouns standing in for ONE previously resolved player. Deliberately
# gender-neutral in what it accepts and what it writes: the system does not know, and
# does not need to know, anything about the person behind a track.
_SINGULAR = re.compile(
    r"(?<!\w)(?:his|him|he|her|hers|she|their|them|they|its)(?!\w)", re.I)

# Possessive forms need an apostrophe-s when they are replaced by a name.
_POSSESSIVE = re.compile(r"(?<!\w)(?:his|her|hers|their|its)(?!\w)", re.I)

_PLURAL = re.compile(r"(?<!\w)(?:both|them both|the two|these two|both players)(?!\w)",
                     re.I)

NAMES_ARE_NOT_IDENTITY = (
    "A stored context holds track ids scoped to this video and analysis. It never holds "
    "a name as an identity: a name is a label on a track, two tracks may share one, and "
    "re-resolving a stored name would quietly change who the conversation is about.")


# ==================================================== the context record
def new_context() -> Dict[str, Any]:
    return {"service_version": SERVICE_VERSION, "video_id": None, "analysis_id": None,
            "selected_player_ids": [], "last_resolved_players": [],
            "last_metric": None, "last_question_type": None}


def remember(analysis: Optional[Dict[str, Any]],
             track_ids: Sequence[str],
             metric: Optional[str] = None,
             question_type: Optional[str] = None) -> Dict[str, Any]:
    """
    What the last turn resolved to, stamped with the footage it belongs to.

    `selected_player_ids` are the scoped analytics keys; `last_resolved_players` are the
    bare tracks the dashboard filters on. Both are ids. Neither is a name.
    """
    video = PDS.video_id(analysis)
    tracks = [str(track) for track in track_ids or [] if track]
    return {
        "service_version": SERVICE_VERSION,
        "video_id": video,
        "analysis_id": PDS.analysis_id(analysis),
        "selected_player_ids": [f"{video}:{track}" for track in tracks],
        "last_resolved_players": tracks,
        "last_metric": metric,
        "last_question_type": question_type,
    }


def is_current(context: Optional[Dict[str, Any]],
               analysis: Optional[Dict[str, Any]]) -> bool:
    """Both scope parts must match. A context from other footage is not context."""
    if not context:
        return False
    return (context.get("video_id") == PDS.video_id(analysis)
            and context.get("analysis_id") == PDS.analysis_id(analysis))


def validate(context: Optional[Dict[str, Any]],
             analysis: Optional[Dict[str, Any]],
             player_labels: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Check the stored context against the analysis on screen, on every render.

    A stale context is DISCARDED, not re-pointed at whichever track now carries that id:
    `track_1` in another video is a different person, and a pronoun resolved through it
    would name the wrong one with no sign on screen.
    """
    if not context or not context.get("last_resolved_players"):
        return {"status": None, "current": False, "tracks": [], "message": ""}
    if not is_current(context, analysis):
        return {"status": STALE_CONTEXT, "current": False, "tracks": [],
                "message": ("The earlier part of this conversation refers to different "
                            "footage, so it is no longer used.")}
    tracks = list(context["last_resolved_players"])
    if player_labels is not None:
        tracks = [track for track in tracks if track in player_labels]
        if not tracks:
            return {"status": STALE_CONTEXT, "current": False, "tracks": [],
                    "message": ("The players this conversation referred to are not in "
                                "this analysis, so the context is no longer used.")}
    return {"status": RESOLVED, "current": True, "tracks": tracks, "message": ""}


# ==================================================== pronouns
def has_pronoun(question: str) -> bool:
    text = str(question or "")
    return bool(_SINGULAR.search(text) or _PLURAL.search(text))


def expand(question: str,
           context: Optional[Dict[str, Any]] = None,
           analysis: Optional[Dict[str, Any]] = None,
           player_labels: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Replace pronouns with the labels the previous turn resolved to.

    Rewriting BEFORE resolution keeps one resolver: the expanded question goes through
    exactly the path a typed question does, so "What about his movement?" and "What about
    Aarav's movement?" cannot resolve differently.

    A pronoun with no context returns NO_CONTEXT and the question is not answered. The
    reader asked about somebody; answering about a plausible substitute would look
    exactly like a correct answer.
    """
    text = str(question or "").strip()
    out = {
        "service_version": SERVICE_VERSION,
        "asked": text,
        "question": text,
        "expanded": False,
        "status": NOT_A_FOLLOW_UP,
        "inherited": [],
        "labels": [],
        "message": "",
        "names_are_not_identity": NAMES_ARE_NOT_IDENTITY,
    }
    if not has_pronoun(text):
        return out

    checked = validate(context, analysis, player_labels)
    if not checked["current"]:
        out["status"] = checked["status"] or NO_CONTEXT
        out["message"] = checked["message"] or (
            "That question refers to a player named earlier, and this conversation has "
            "not named one yet. Ask about a player by name, or choose one.")
        return out

    tracks = checked["tracks"]
    labels = [(player_labels or {}).get(track, {}).get("label") or track
              for track in tracks]
    if not labels:
        out["status"] = NO_CONTEXT
        out["message"] = "The earlier player could not be identified in this analysis."
        return out

    joined = " and ".join(labels)
    rewritten = _PLURAL.sub(joined, text)
    # Possessives become "Aarav's"; the plain object and subject forms become the name.
    rewritten = _POSSESSIVE.sub(f"{labels[0]}'s", rewritten)
    rewritten = _SINGULAR.sub(labels[0], rewritten)

    out.update({"question": rewritten, "expanded": rewritten != text,
                "status": RESOLVED, "inherited": tracks, "labels": labels,
                "message": (f"Read as a question about {joined}, from the previous "
                            f"turn.")})
    return out


# ==================================================== history
def new_history() -> List[Dict[str, Any]]:
    return []


def record(history: Optional[Sequence[Dict[str, Any]]],
           turn: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Append a turn and keep the history bounded, reusing the existing rule."""
    return CV.record(list(history or []), turn)


def turn(question: str, sentences: Sequence[str], tracks: Sequence[str],
         labels: Sequence[str], model_used: bool = False,
         source: str = "MEASUREMENT", refused: bool = False) -> Dict[str, Any]:
    """
    One exchange, as the history stores it.

    `model_used` is recorded so the transcript can say an answer was rephrased. It is
    recorded, not decided, here: the coach service is the only thing that knows whether a
    rewrite survived validation.
    """
    return {
        "question": str(question or ""),
        "sentences": [str(s) for s in sentences or []],
        "tracks": [str(t) for t in tracks or []],
        "labels": [str(label) for label in labels or []],
        "model_used": bool(model_used),
        "source": source,
        "refused": bool(refused),
    }
