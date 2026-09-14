"""
The player a person explicitly chose, and the rules for forgetting them.

THE SYSTEM NEVER CHOOSES. A PERSON DOES.
    When a description matches two tracks, the resolver refuses and the interface offers
    cards. Only an explicit selection creates a context, so a later "how fast was this
    player?" is answering about someone the user picked - not someone the system guessed
    and then quietly kept using.

CONTEXT IS SCOPED TO ONE VIDEO AND EXPIRES WITH IT
    A selection is stored with the video it was made in. Loading a different analysis
    clears it, because the same descriptor in different footage refers to a different
    tracked object - and silently carrying it over would answer about the wrong player
    while looking entirely normal.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

SERVICE_VERSION = "selection_context/1"
STATE_KEY = "visual_selected_player"

CLEARED_VIDEO_CHANGED = "CLEARED_VIDEO_CHANGED"
CLEARED_ANALYSIS_CHANGED = "CLEARED_ANALYSIS_CHANGED"
NO_SELECTION = "NO_SELECTION"
ACTIVE = "ACTIVE"


def video_scope(analysis: Optional[Dict[str, Any]]) -> str:
    """The identity of the footage a selection belongs to."""
    a = analysis or {}
    return str(a.get("session_id") or a.get("video") or "")


def select(analysis: Optional[Dict[str, Any]], player_key: str,
           label: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Record an explicit choice, stamped with the video and analysis it was made in."""
    return {
        "service_version": SERVICE_VERSION,
        "player_key": player_key,
        "label": label,
        "video_scope": video_scope(analysis),
        "session_id": (analysis or {}).get("session_id"),
        "chosen_by": "USER",
        "note": ("selected explicitly by the user. The system did not choose between "
                 "the candidates."),
    }


def current(state: Optional[Dict[str, Any]],
            analysis: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    The active selection, or the reason there is none.

    Both the video scope and the session are checked. Either changing invalidates the
    selection: a descriptor that was unique in one video is not a reference in another.
    """
    if not state or not state.get("player_key"):
        return {"status": NO_SELECTION, "player_key": None,
                "message": "No player has been selected."}

    if state.get("video_scope") != video_scope(analysis):
        return {"status": CLEARED_VIDEO_CHANGED, "player_key": None,
                "previous": state,
                "message": ("The selected player was chosen in different footage, so it "
                            "no longer applies. Select a player in this video.")}

    session = (analysis or {}).get("session_id")
    if state.get("session_id") and session and state["session_id"] != session:
        return {"status": CLEARED_ANALYSIS_CHANGED, "player_key": None,
                "previous": state,
                "message": ("The selected player was chosen in a different analysis, so "
                            "it no longer applies.")}

    return {"status": ACTIVE, "player_key": state["player_key"],
            "label": state.get("label"), "chosen_by": state.get("chosen_by"),
            "video_scope": state["video_scope"]}


def clear() -> None:
    return None


def resolve_with_selection(analysis: Optional[Dict[str, Any]],
                           state: Optional[Dict[str, Any]],
                           question: str) -> Dict[str, Any]:
    """
    A follow-up answered from an explicit selection, or a refusal.

    Only a live, same-video selection is used. Nothing is inherited from a resolver
    guess - if the system never resolved a single player, a follow-up has nothing
    legitimate to refer to.
    """
    from streamlit_app.services import player_reference as PR
    active = current(state, analysis)
    if active["status"] != ACTIVE:
        return {"service_version": SERVICE_VERSION, "status": PR.AMBIGUOUS_REFERENCE,
                "source": "DETERMINISTIC_REPORT", "model_used": False,
                "message": active["message"], "selection_state": active["status"]}
    return {"service_version": SERVICE_VERSION, "status": PR.RESOLVED,
            "source": "DETERMINISTIC_REPORT", "model_used": False,
            "player_key": active["player_key"], "label": active.get("label"),
            "from_selection": True,
            "note": ("answered about the player the user explicitly selected in this "
                     "video.")}
