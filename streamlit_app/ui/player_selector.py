"""
The shared player selector: one place that decides how a player is chosen.

IT NEVER AUTO-SELECTS
    When a description matches two tracks, the selector shows both and returns nothing.
    Choosing the first, the longest-tracked or the most confident would attach one
    player's measurements to a description that fits another - and every number on screen
    would still be real, so nothing would look wrong.

ONE SELECTOR, SO EVERY PAGE AGREES
    Duplicating this logic per page is how two pages end up disagreeing about which track
    "the yellow player" means. Pages call `select()` and render what it returns.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import dashboard_state as DSTATE                # noqa: E402
from streamlit_app.services import identity_mapping as IM                   # noqa: E402
from streamlit_app.services import identity_service as IDS                  # noqa: E402
from streamlit_app.services import player_display_service as PDS            # noqa: E402
from streamlit_app.services import player_reference as PR                   # noqa: E402
from streamlit_app.services import player_reference_resolver as PRR         # noqa: E402
from streamlit_app.ui import status_badges as SB                            # noqa: E402

ALL_PLAYERS = "All Players"


def label_map(analysis: Optional[Dict[str, Any]],
              bundles: Sequence[Dict[str, Any]],
              records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    Display label per track, from the ONE label service.

    This used to build its own labels from the visual-descriptor ladder, so a name typed
    on the Players screen never reached the four pages that select through here: the same
    track was "Aarav" there and "Yellow Shirt" on the comparison screen, in one session,
    with nothing to tell a reader they were the same person.

    The appearance index is still returned — it is what draws the colour glyph and the
    court position under the name — but it no longer decides what the player is CALLED.
    """
    records = records if records is not None else (IDS.identity_records(None) or [])
    index = PR.label_index(analysis, records)
    tracks_in_video = [(b.get("name") or {}).get("track_id") for b in bundles or []]
    resolved = PDS.resolve_all(analysis, [t for t in tracks_in_video if t], records)
    labels, tracks = {}, {}
    for bundle in bundles or []:
        track = (bundle.get("name") or {}).get("track_id")
        label = (resolved.get(track) or {}).get("label") or PR.chart_label(track, index)
        labels[track] = label
        tracks[label] = track
    return {"by_track": labels, "by_label": tracks, "index": index,
            "player_labels": resolved,
            "appearance_available": index["appearance_available"],
            "records": records}


def select(analysis: Optional[Dict[str, Any]],
           bundles: Sequence[Dict[str, Any]],
           key: str,
           include_all: bool = False,
           label: str = "Player",
           records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    A player chosen explicitly, or `None` when the user has not chosen.

    Returns the bundle and the label together so a caller cannot pair one player's label
    with another's measurements.
    """
    mapping = label_map(analysis, bundles, records)
    options = ([ALL_PLAYERS] if include_all else []) + list(mapping["by_label"])
    if not options:
        st.info("No players were detected in this video.")
        return {"selected": None, "bundle": None, "label": None, "all": False}

    chosen = st.selectbox(label, options, key=key)
    if chosen == ALL_PLAYERS:
        DSTATE.set_value(st.session_state, "selected_players", [], analysis)
        return {"selected": None, "bundle": None, "label": ALL_PLAYERS, "all": True,
                "mapping": mapping}

    track = mapping["by_label"][chosen]
    bundle = next((b for b in bundles
                   if (b.get("name") or {}).get("track_id") == track), None)
    DSTATE.set_value(st.session_state, "selected_players", [track], analysis)
    return {"selected": track, "bundle": bundle, "label": chosen, "all": False,
            "mapping": mapping}


def resolve_description(analysis: Optional[Dict[str, Any]],
                        description: str,
                        bundles: Sequence[Dict[str, Any]],
                        frames: Optional[Sequence[dict]] = None,
                        records: Optional[Sequence[dict]] = None,
                        key: str = "sel_amb") -> Dict[str, Any]:
    """
    Resolve a natural description, showing candidate cards when it is ambiguous.

    Returns `selected: None` for an ambiguous description until a person presses a
    button. Narrowing four candidates to two is progress, not an answer.

    THE RESOLUTION ITSELF HAPPENS ELSEWHERE
        This function used to call `visual_descriptor.resolve` and was therefore a second
        answer to "which player did they mean" - one that knew shirt colours but not the
        name the reader had typed onto the card two screens earlier. It now asks
        `player_reference_resolver`, the same one the AI Coach and the roster ask, and
        keeps only the part that is genuinely its own: drawing the candidate cards and
        waiting for a person to press one.
    """
    records = records if records is not None else (IDS.identity_records(None) or [])
    result = PRR.resolve_player_reference(
        description, analysis, label_map(analysis, bundles, records)["player_labels"],
        records, frames, bundles)

    if result["status"] == PRR.RESOLVED:
        track = result["track_id"]
        bundle = next((b for b in bundles
                       if (b.get("name") or {}).get("track_id") == track), None)
        return {"selected": track, "bundle": bundle, "label": result.get("label"),
                "status": PR.RESOLVED, "resolution": result}

    if result["status"] == PRR.AMBIGUOUS:
        st.warning(f"⚠️ {result['message']}")
        st.caption("Select the player you meant. The system will not choose for you.")
        candidates = result.get("matches") or []
        columns = st.columns(min(3, max(1, len(candidates))))
        for column, card in zip(columns * len(candidates), candidates):
            with column:
                st.markdown(f"**{card.get('label') or card['track_id']}**")
                for attribute in card.get("attributes") or []:
                    shown = attribute["value"] or attribute["status"]
                    st.caption(f"{attribute['label']}: {attribute['glyph']} {shown}")
                if card.get("court_label"):
                    st.caption(f"📍 {card['court_label']}")
                if st.button("Select", key=f"{key}_{card['track_id']}",
                             width="stretch"):
                    DSTATE.set_value(st.session_state, "appearance_selection",
                                     card["player_key"], analysis)
                    st.rerun()
        return {"selected": None, "bundle": None, "label": None,
                "status": PR.AMBIGUOUS, "resolution": result,
                "requires_selection": True}

    st.info(result["message"])
    return {"selected": None, "bundle": None, "label": None,
            "status": result["status"], "resolution": result}


def multiselect(analysis: Optional[Dict[str, Any]],
                bundles: Sequence[Dict[str, Any]], key: str,
                label: str = "Players",
                records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """Several players at once, for charts and filters."""
    mapping = label_map(analysis, bundles, records)
    options = list(mapping["by_label"])
    chosen = st.multiselect(label, options, default=options, key=key)
    tracks = [mapping["by_label"][c] for c in chosen]
    selected = [b for b in bundles
                if (b.get("name") or {}).get("track_id") in tracks]
    DSTATE.set_value(st.session_state, "selected_tracks", tracks, analysis)
    return {"labels": chosen, "tracks": tracks, "bundles": selected,
            "mapping": mapping}
