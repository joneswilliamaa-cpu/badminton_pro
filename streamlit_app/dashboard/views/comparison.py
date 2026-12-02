"""
⚔️ Compare — Pillar 2, Player Comparison.

NEITHER SIDE IS CHOSEN FOR YOU
    Both selectors start on "Choose a player…". Defaulting B to the next track would
    produce a comparison nobody asked for, under a heading saying they did.

WHAT THE SCREEN MAY SAY
    Which value is higher and by how much — never who is better. Every sentence is
    `report_service.comparison`'s own; this view supplies the names and the layout.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.dashboard import state as ST                           # noqa: E402
from streamlit_app.dashboard.components import empty_state as ES          # noqa: E402
from streamlit_app.dashboard.components import player_card as PC          # noqa: E402
from streamlit_app.dashboard.pillars import player_comparison as PC2      # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402

CHOOSE = "Choose a player…"


def _picker(ctx, side: str, heading: str, key: str):
    """A labelled chooser with a preview card. It never pre-selects a player."""
    st.markdown(f"<div class='bd-section'>{SAFE.text(heading)}</div>", unsafe_allow_html=True)
    options = [CHOOSE] + list(ctx["tracks"])
    stored = ST.get(side, ctx["analysis"])
    label = ctx["labels"].get(stored)
    chosen = st.selectbox(heading, options, key=key, label_visibility="collapsed",
                          index=options.index(label) if label in options else 0)
    if chosen == CHOOSE:
        ST.set_value(side, None, ctx["analysis"])
        return None
    track = ctx["tracks"][chosen]
    ST.set_value(side, track, ctx["analysis"])
    st.markdown(PC.select_card(ST.bundle_for(ctx, track), ctx["index"],
                               ST.position_for(ctx, track),
                               name=ctx["labels"].get(track)),
                unsafe_allow_html=True)
    return track


def render(ctx) -> None:
    if ctx["analysis"] is None:
        ES.no_analysis()
        return
    if len(ctx["bundles"]) < 2:
        ES.block("⚔️", "A comparison needs at least two tracked players",
                 "This video has fewer than two, so there is nothing to compare.")
        return

    left, right = st.columns(2)
    with left:
        track_a = _picker(ctx, ST.COMPARE_A, "Select player A", "cmp_a")
    with right:
        track_b = _picker(ctx, ST.COMPARE_B, "Select player B", "cmp_b")

    if not track_a or not track_b:
        ES.needs_two_players()
        return
    if track_a == track_b:
        ES.block("⚔️", "Those are the same player",
                 "Choose two different players to compare.")
        return

    st.divider()
    PC2.render(ctx, track_a, track_b)
