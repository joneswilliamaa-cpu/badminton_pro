"""
Empty states.

AN EMPTY SCREEN MUST SAY WHICH KIND OF EMPTY IT IS
    "Nothing was measured", "nothing was loaded" and "nothing exists to measure" look
    identical when a screen simply renders nothing, and a reader resolves that ambiguity
    in whichever direction they already expected. Each state here names itself.
"""
from __future__ import annotations

import os
import sys
from typing import Optional

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import display_service as DS                  # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402


def block(icon: str, title: str, detail: str = "") -> None:
    st.markdown(
        f"<div class='bd-empty'><div class='icon'>{SAFE.text(icon)}</div>"
        f"<div class='t'>{SAFE.text(title)}</div>"
        + (f"<div class='d'>{SAFE.text(detail)}</div>" if detail else "")
        + "</div>", unsafe_allow_html=True)


def no_analysis() -> None:
    # The sidebar is hidden on a phone, so it is not named here: pointing at a control
    # the reader cannot see is worse than not pointing at one.
    block("🏸", "No analysis is loaded",
          "Open a previous analysis or upload a match video on the Overview screen. "
          "Every screen here reads from one analysis.")


def no_players() -> None:
    block("👥", "No players were detected in this video",
          "The tracker produced no tracks, so there is nothing to measure. This is not "
          "a score of zero.")


def not_measured(status: Optional[str], what: str = "This measurement") -> None:
    """Why a chart is absent, in the display layer's own words."""
    block("⚪", f"{what} is not available", DS.empty_state(status))


def needs_two_players() -> None:
    block("⚔️", "A comparison needs two different players",
          "Choose a second player above. The system does not pick one for you.")


def choose_player() -> None:
    block("👤", "Choose a player",
          "Select a player to see their movement, speed and court activity.")
