"""
The court view: where positions were actually observed.

NOTHING IS FILLED IN
    No density estimate, no smoothing kernel, no interpolation between observations. An
    empty region of court means nothing was observed there — not that the player avoided
    it — and the two are indistinguishable once a heatmap has been smoothed.

    The drawing itself is `interactive_charts`, which already holds that rule and is
    covered by its own tests. This module adds the player filter and the wording.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, Optional, Sequence

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import report_service as RS                   # noqa: E402
from streamlit_app.services import visual_descriptor as VD                # noqa: E402
from streamlit_app.ui import interactive_charts as IC                     # noqa: E402

ALL_PLAYERS = "All players"
VIEWS = ("Heatmap", "Per player")


def player_filter(labels: Sequence[str], key: str = "court_who") -> str:
    return st.selectbox("Player", [ALL_PLAYERS] + list(labels), key=key)


def view_picker(key: str = "court_view") -> str:
    return st.radio("Court view", list(VIEWS), horizontal=True, key=key,
                    label_visibility="collapsed")


def render(frames: Sequence[dict], bundles: Sequence[Dict[str, Any]],
           view: str = "Heatmap", key: str = "court",
           player_label: Optional[str] = None,
           names: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """
    Draw the court and return the point set, so a caller can report its size.

    `names` maps the report service's own player label to the display name, so the
    per-player legend shows what every other screen shows.
    """
    court = RS.court_points(frames, bundles)
    if not court.get("count"):
        st.info("No measured court positions were recorded for this selection.")
        st.caption("An empty court means nothing was observed there, not that the "
                   "players avoided the area.")
        return court
    if view == "Per player":
        IC.court_scatter(court, key_suffix=key, player_label=player_label,
                         names=names)
    else:
        IC.court_heatmap(court, key_suffix=key, player_label=player_label)
    # `interactive_charts` already states the sample count; repeating it here reads as
    # two different counts that happen to agree.
    st.caption(f"Court geometry {VD.COURT_WIDTH_M} m × {VD.COURT_LENGTH_M} m, from "
               f"court coordinates rather than image pixels. No density is estimated "
               f"and no empty region is filled.")
    return court
