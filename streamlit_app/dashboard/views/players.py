"""
👤 Players — the roster, and one player in full.

THE SYSTEM NEVER PICKS THE PLAYER
    The roster shows every track. A detail screen appears only after somebody presses a
    card. When a search matches two tracks, both cards stay on screen and the detail
    screen does not open: narrowing four candidates to two is progress, not an answer.

APPEARANCE IS NOT IDENTITY
    A shirt colour identifies a track inside this video. It does not identify a person,
    it does not persist across videos, and the caption on this screen says so where a
    reader will actually see it.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import player_reference as PR                 # noqa: E402
from streamlit_app.services import player_reference_resolver as PRR       # noqa: E402
from streamlit_app.dashboard import state as ST                           # noqa: E402
from streamlit_app.services import player_display_service as PDS          # noqa: E402
from streamlit_app.dashboard.components import empty_state as ES          # noqa: E402
from streamlit_app.dashboard.components import player_card as PC          # noqa: E402
from streamlit_app.dashboard.pillars import movement_analysis as MO       # noqa: E402
from streamlit_app.dashboard.pillars import player_analytics as PA        # noqa: E402


def _roster(ctx) -> None:
    bundles = ctx["bundles"]
    st.caption(PR.APPEARANCE_IS_NOT_IDENTITY)

    described = st.text_input(
        "Find a player", key="pl_find",
        placeholder="Aarav · Player 2 · yellow shirt with black shorts · track 2")

    shown = bundles
    if described.strip():
        # ONE resolver. This box used to call `visual_descriptor.resolve` directly, which
        # knew shirt colours but not names or "Player 2" - so a reader who had just typed
        # "Aarav" onto a card could not then find Aarav by typing it here, and the search
        # answered a narrower question than the box invited. It now asks the same
        # resolver the AI Coach asks, so both screens agree about who a word means.
        result = PRR.resolve_player_reference(
            described, ctx["analysis"], ctx["player_labels"], ctx["records"],
            ctx["frames"], bundles)
        status = result.get("status")
        if status == PRR.RESOLVED:
            shown = [b for b in bundles
                     if (b.get("name") or {}).get("track_id") == result["track_id"]]
        elif status == PRR.AMBIGUOUS:
            # Every match is shown and none is chosen. Picking one would put a real
            # player's measurements under a description that fits somebody else, and
            # nothing on screen would look wrong.
            st.warning(f"⚠️ {result['message']}")
            st.caption("Select the player you meant. The system will not choose "
                       "for you.")
            wanted = {match["track_id"] for match in result.get("matches") or []}
            shown = [b for b in bundles
                     if (b.get("name") or {}).get("track_id") in wanted]
        else:
            st.info(result.get("message") or "No player matches that description.")
            shown = []

    if not shown:
        return

    def open_player(track):
        ST.select(track, ctx)
        st.rerun()

    PA.render(ctx, shown, on_open=open_player)


def name_editor(ctx, track, label) -> None:
    """
    Give this track a name, for this video only.

    The name is a LABEL the reader chose. It is stored against video + analysis + track
    and is invisible from any other video, because `track_1` in another match is not the
    same person — the tracker restarts its numbering per video, so carrying a name across
    would not be a convenience, it would be a wrong answer.
    """
    entry = (ctx.get("player_labels") or {}).get(track) or {}
    source = entry.get("source")
    named = source == PDS.USER_ENTERED

    with st.expander("✏️ Rename player" if named else "👤 Name this player",
                     expanded=False):
        st.caption(PDS.NOT_A_PERSON)
        st.caption(PDS.APPEARANCE_IS_NOT_A_NAME)
        if source and source != PDS.DEFAULT:
            st.caption(f"Current name comes from: `{source}`.")
        row = st.columns([4, 1, 1])
        typed = row[0].text_input(
            "Player name", value=(label if named else ""),
            key=f"pl_name_{track}", placeholder="e.g. Aarav",
            label_visibility="collapsed")
        if row[1].button("Save name", key=f"pl_save_{track}", width="stretch",
                         type="primary"):
            result = PDS.assign_name(ctx["analysis"], track, typed)
            if not result["saved"]:
                st.error("The name could not be written to disk, so it was not saved.")
            else:
                st.rerun()
        if row[2].button("Remove name", key=f"pl_clear_{track}", width="stretch",
                         disabled=not named,
                         help="Removes the name and returns to the default label. The "
                              "track and every measurement on it are untouched."):
            PDS.clear_name(ctx["analysis"], track)
            st.rerun()
        if st.session_state.get("developer_mode"):
            st.caption(f"Track ID: `{track}` · scope "
                       f"`{PDS.video_id(ctx['analysis'])}` / "
                       f"`{PDS.analysis_id(ctx['analysis'])}`")


def _detail(ctx, track) -> None:
    """
    One player, as Pillar 3 followed by Pillar 4.

    The screens are the same components the roster and the movement pillar use, so a
    track cannot be described one way here and another way there.
    """
    bundle = ST.bundle_for(ctx, track)
    if bundle is None:
        ES.choose_player()
        return
    label = ST.label_for(ctx, track)

    top = st.columns([5, 1])
    top[0].markdown(
        f"<div class='bd-head'><div>"
        f"<h1 class='bd-title'>👤 {label}</h1>"
        f"<p class='bd-sub'>"
        f"{PC.descriptor(track, ctx['index'], ST.position_for(ctx, track))}</p>"
        f"</div></div>", unsafe_allow_html=True)
    if top[1].button("← All players", key="pl_back"):
        ST.select(None, ctx)
        st.rerun()

    name_editor(ctx, track, label)

    PA.render(ctx, [bundle])
    st.divider()
    MO.render(ctx, [track])


def render(ctx) -> None:
    if ctx["analysis"] is None:
        ES.no_analysis()
        return
    if not ctx["bundles"]:
        ES.no_players()
        return
    track = ST.selected_track(ctx)
    if track:
        _detail(ctx, track)
    else:
        _roster(ctx)
