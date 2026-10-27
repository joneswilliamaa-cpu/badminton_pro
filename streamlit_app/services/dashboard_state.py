"""
Dashboard state, scoped to one video and cleared when the video changes.

WHY EVERY SELECTION IS STAMPED WITH ITS VIDEO
    A selected player, an appearance choice, a comparison pair and a coach answer all
    refer to tracks inside one video. Carrying any of them into a different analysis
    would answer about the wrong player while looking entirely normal - the label is
    real, the numbers are real, and only the join is false.

    So state is stamped on write and checked on read. Nothing is trusted because it is
    still in session; it is trusted because its scope still matches.

CLEARING IS TOTAL, NOT SELECTIVE
    When the video changes, every scoped key is dropped together. A partial reset leaves
    a comparison whose second player belongs to the previous match, which is worse than
    no state at all because it looks deliberate.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

SERVICE_VERSION = "dashboard_state/1"

SCOPE_KEY = "dashboard_video_scope"

# Everything that refers to a track, a metric or an answer inside ONE video.
SCOPED_KEYS = (
    "selected_players",
    "selected_tracks",
    "selected_metric",
    "selected_chart",
    "ai_coach_question",
    "ai_coach_response",
    "comparison_a",
    "comparison_b",
    "appearance_selection",
    "coach_result",
    "coach_show_chart",
    "visual_selected_player",
    "pp_detail",
    # The redesigned coach dashboard's own selections. Registered here rather than
    # cleared separately, so there is one list of what a video change invalidates.
    "bd_player",
    "bd_compare_a",
    "bd_compare_b",
    "bd_chat",
    # The unified dashboard's question and the player the reader confirmed for it. Both
    # name tracks inside one video, so a video change must drop them with the rest.
    "cd_question",
    "cd_confirmed",
    # The coach conversation: what the last turn resolved to, and the transcript. A
    # pronoun resolved through a context belonging to other footage would name the wrong
    # player with nothing on screen to say so, so both are cleared with everything else.
    "cd_context",
    "cd_history",
    # The Contact & Stroke screen's filters and selections. Every one of them names a
    # player, a rally, a stroke or an event INSIDE one video, so all of them must die with
    # the video. The confidence slider is included deliberately: it defaults to the
    # detector's own operating point, and a value carried over from other footage would
    # silently hide events on the new one with nothing on screen to say why.
    "cs_minconf",
    "cs_player",
    "cs_rally",
    "cs_stroke",
    "cs_timeline",
    "cs_tl_pick",
    "cs_rally_pick",
    # The rendered overlay's path. Scoped because showing another video's render beside
    # this video's event table is the worst available failure on this screen.
    "cs_overlay_path",
)

# Preferences that belong to the person, not the footage, and survive a video change.
UNSCOPED_KEYS = ("advanced_mode", "developer_mode", "theme")

DEFAULTS: Dict[str, Any] = {
    "selected_players": [],
    "selected_tracks": [],
    "selected_metric": "movement_distance",
    "selected_chart": None,
    "ai_coach_question": None,
    "ai_coach_response": None,
    "comparison_a": None,
    "comparison_b": None,
    "appearance_selection": None,
    "advanced_mode": False,
    "developer_mode": False,
}


def video_scope(analysis: Optional[Dict[str, Any]]) -> str:
    """The identity of the footage a selection belongs to."""
    a = analysis or {}
    return str(a.get("session_id") or a.get("video") or "")


def init(state: Any, analysis: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Ensure defaults exist and clear anything belonging to different footage.

    Called at the top of every page, so a video change cannot leave a stale selection in
    scope no matter which page the user lands on next.
    """
    for key, value in DEFAULTS.items():
        if key not in state or state.get(key) is None:
            state[key] = value if not isinstance(value, list) else list(value)

    scope = video_scope(analysis)
    previous = state.get(SCOPE_KEY)
    if previous is not None and previous != scope:
        cleared = clear_scoped(state)
        state[SCOPE_KEY] = scope
        return {"service_version": SERVICE_VERSION, "scope": scope,
                "previous_scope": previous, "cleared": cleared,
                "reason": "VIDEO_CHANGED",
                "message": ("The video changed, so player selections, comparisons and "
                            "the AI Coach context were cleared. They referred to tracks "
                            "in the previous video.")}
    state[SCOPE_KEY] = scope
    return {"service_version": SERVICE_VERSION, "scope": scope,
            "previous_scope": previous, "cleared": [], "reason": None}


def clear_scoped(state: Any) -> List[str]:
    """Drop every video-scoped key. Preferences are untouched."""
    cleared = []
    for key in SCOPED_KEYS:
        if key in state and state.get(key) not in (None, [], {}):
            cleared.append(key)
        if key in DEFAULTS:
            state[key] = (list(DEFAULTS[key]) if isinstance(DEFAULTS[key], list)
                          else DEFAULTS[key])
        else:
            state[key] = None
    return cleared


def belongs_to_scope(state: Any, analysis: Optional[Dict[str, Any]]) -> bool:
    return state.get(SCOPE_KEY) == video_scope(analysis)


def get(state: Any, key: str, analysis: Optional[Dict[str, Any]] = None) -> Any:
    """
    Read a scoped value, or the default if the scope no longer matches.

    Deliberately returns the DEFAULT rather than raising: a page reading a stale
    selection should behave as though nothing were selected, which is true.
    """
    if key in SCOPED_KEYS and analysis is not None and not belongs_to_scope(state,
                                                                           analysis):
        return DEFAULTS.get(key)
    return state.get(key, DEFAULTS.get(key))


def set_value(state: Any, key: str, value: Any,
              analysis: Optional[Dict[str, Any]] = None) -> None:
    """Write a value, stamping the current scope so a later read can check it."""
    state[key] = value
    if analysis is not None:
        state[SCOPE_KEY] = video_scope(analysis)


def cache_key(analysis: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    The cache identity for this video, including the digests that can change an answer.

    Reused from `cache_service` rather than reimplemented: two definitions of what makes
    a result stale would eventually disagree, and the disagreement would show as a stale
    number nobody could explain.

    The scope is FOLDED INTO the key rather than reported beside it. `video_digest`
    returns "UNKNOWN:video_digest" whenever the stored path carries no content hash - a
    local path adopted in place, for instance - and two such videos would otherwise
    share a cache entry, so the second would be served the first one's numbers with
    nothing on screen to say so.
    """
    import hashlib

    from streamlit_app.services import cache_service as CS
    key = CS.cache_key(analysis)
    scope = video_scope(analysis)
    key["video_scope"] = scope
    key["parts"] = {**key["parts"], "video_scope": scope}
    key["key"] = hashlib.sha256(
        f"{key['key']}|{scope}".encode("utf-8")).hexdigest()[:24]
    return key


def summary(state: Any, analysis: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """What is currently selected, for the sidebar and for tests."""
    return {
        "scope": state.get(SCOPE_KEY),
        "matches_analysis": belongs_to_scope(state, analysis),
        "selected_players": get(state, "selected_players", analysis),
        "comparison": [get(state, "comparison_a", analysis),
                       get(state, "comparison_b", analysis)],
        "advanced_mode": bool(state.get("advanced_mode")),
        "developer_mode": bool(state.get("developer_mode")),
    }
