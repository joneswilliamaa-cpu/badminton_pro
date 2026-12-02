"""
Dashboard state and the one place data is loaded.

WHY A SINGLE LOADER
    Six screens reading the same analysis through six different call sequences is how two
    of them end up disagreeing about how many players there are. `context()` is the only
    function that touches the services, and every view renders what it returns.

SCOPE IS INHERITED, NOT REINVENTED
    Video scoping, clearing on a video change and the cache key all come from
    `services.dashboard_state`. A second definition of "which video is this" would
    eventually disagree with the first, and the disagreement shows as one player's
    numbers under another's name.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, Optional

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import dashboard_state as DSTATE              # noqa: E402
from streamlit_app.services import identity_mapping as IM                 # noqa: E402
from streamlit_app.services import identity_service as IDS                # noqa: E402
from streamlit_app.services import pipeline_service as PS                 # noqa: E402
from streamlit_app.services import player_performance_service as PPS      # noqa: E402
from streamlit_app.services import player_display_service as PDS          # noqa: E402
from streamlit_app.services import player_reference as PR                 # noqa: E402
from streamlit_app.services import visual_descriptor as VD                # noqa: E402

# Keys this dashboard owns. They name tracks inside one video, so they are cleared with
# everything else in `dashboard_state.SCOPED_KEYS` when the video changes.
SELECTED = "bd_player"
COMPARE_A = "bd_compare_a"
COMPARE_B = "bd_compare_b"
CHAT = "bd_chat"


@st.cache_data(ttl=1800, show_spinner=False)
def _load(_cache_key: str, session_id: str):
    """
    Frames from disk, keyed on the video-scoped cache identity.

    The analysis dict is deliberately not a parameter: Streamlit would have to hash it,
    and its object identity changes on every reload of the same stored run, which would
    miss the cache every time for no gain.
    """
    return PS.frame_records(session_id)


def context(analysis: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Everything the views need, derived once.

    Returns an empty context rather than raising when no analysis is loaded: "nothing is
    loaded" is a legitimate state of this dashboard, not an error in it.
    """
    if not analysis:
        return {"analysis": None, "bundles": [], "frames": [], "records": [],
                "index": None, "labels": {}, "tracks": {}, "player_labels": {},
                "positions": {}, "key": None}

    # The canonical players (four doubles / two singles slots), however the analysis reached the
    # session: a loaded one is already viewed (idempotent), a run's result or an older session
    # is viewed here, so no page can count a different set of players.
    from streamlit_app.services import doubles_slot_service as DSS
    analysis = DSS.view(analysis)
    key = DSTATE.cache_key(analysis)
    records = IDS.identity_records(None) or []
    frames = _load(key["key"], analysis.get("session_id"))
    bundles = PPS.all_bundles(analysis)
    index = PR.label_index(analysis, records)

    # Display names come from ONE resolver. Every view reads `labels`, so a page cannot
    # decide independently what to call a track — which is how two screens end up
    # disagreeing about who they are describing.
    every = [(b.get("name") or {}).get("track_id") for b in bundles]
    player_labels = PDS.resolve_all(analysis, every, records)
    labels = {track: entry["label"] for track, entry in player_labels.items()}
    tracks = {entry["label"]: track for track, entry in player_labels.items()}

    positions = {track: VD.describe_position(points)
                 for track, points in VD.points_by_track(frames, bundles).items()}

    return {"analysis": analysis, "bundles": bundles, "frames": frames,
            "records": records, "index": index, "labels": labels, "tracks": tracks,
            "player_labels": player_labels, "positions": positions, "key": key,
            "mapping": IM.mapping(analysis, records)}


def short_name(path) -> str:
    """
    A filename a person can read.

    Uploads are stored under the SHA-256 of their bytes, which is the right identity and
    the wrong label: rendered in full it wraps over four lines and tells the reader
    nothing. The middle is elided; the whole name stays in the tooltip.

    Lives here rather than in `app.py` because importing the entry script from a view
    would execute the entire dashboard a second time under a different module name.
    """
    name = os.path.basename(str(path or ""))
    if not name:
        return ""
    stem, dot, extension = name.rpartition(".")
    stem = stem or name
    if len(stem) <= 18:
        return name
    return f"{stem[:8]}…{stem[-6:]}{dot}{extension}"


def bundle_for(ctx: Dict[str, Any], track: Optional[str]):
    for bundle in ctx["bundles"]:
        if (bundle.get("name") or {}).get("track_id") == track:
            return bundle
    return None


def label_for(ctx: Dict[str, Any], track: Optional[str]) -> str:
    return ctx["labels"].get(track, track or "")


def position_for(ctx: Dict[str, Any], track: Optional[str]):
    return ctx["positions"].get(track)


def get(key: str, analysis: Optional[Dict[str, Any]] = None):
    return DSTATE.get(st.session_state, key, analysis)


def set_value(key: str, value, analysis: Optional[Dict[str, Any]] = None) -> None:
    DSTATE.set_value(st.session_state, key, value, analysis)


def selected_track(ctx: Dict[str, Any]) -> Optional[str]:
    """
    The chosen player, or None.

    Never defaults to the first track. A screen that silently picks somebody answers a
    question the user did not ask, under a heading that says they did.
    """
    track = get(SELECTED, ctx.get("analysis"))
    return track if track in ctx["labels"] else None


def select(track: Optional[str], ctx: Dict[str, Any]) -> None:
    set_value(SELECTED, track, ctx.get("analysis"))
