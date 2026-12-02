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
from streamlit_app.services import match_format_service as MF          # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402
from streamlit_app.dashboard.components import format_notice as FN     # noqa: E402


def _format_notice(ctx) -> None:
    """
    The doubles limitation, once, above everything else on the page.

    This page lists TRACKS, not court halves, so the limitation it carries is the second
    one the brief names: individual tracks do exist here, and none of them is a validated
    person. On doubles that matters more, because two people share a half and the tracker
    has no layer that says which of them a track followed.
    """
    from streamlit_app.dashboard.views import contact_stroke as CS
    try:
        result = CS.result_for(ctx)
    except Exception:                                            # noqa: BLE001
        # The format notice must never be the thing that breaks this page. Its absence
        # is reported rather than silently swallowed.
        st.caption("Match format could not be determined for this analysis.")
        return
    fmt = MF.format_of(result)
    if FN.banner(fmt):
        st.info(MF.NOT_VALIDATED_NOTE)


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
        f"<h1 class='bd-title'>👤 {SAFE.text(label)}</h1>"
        f"<p class='bd-sub'>"
        f"{SAFE.text(PC.descriptor(track, ctx['index'], ST.position_for(ctx, track)))}</p>"
        f"</div></div>", unsafe_allow_html=True)
    if top[1].button("← All players", key="pl_back"):
        ST.select(None, ctx)
        st.rerun()

    name_editor(ctx, track, label)

    from streamlit_app.services import doubles_slot_service as DSS
    slot = DSS.slot_row_for(ctx["analysis"], track)
    if slot:
        st.caption(f"Doubles slot · {slot['side']} half · usual role {slot['usual role']} · "
                   f"tracking confidence {slot['tracking confidence']} · data coverage "
                   f"{slot['data coverage']} · identity {slot['identity']}")

    PA.render(ctx, [bundle])
    st.divider()
    MO.render(ctx, [track])


def _identity_notice(ctx) -> None:
    """
    The persistent-identity status, above the cards.

    PLAYER_IDENTITY_ANOMALY / PLAYER_COUNT_UNCERTAIN are shown, never hidden: the cards below
    are exactly the participants the identity layer could confirm, and when that number does
    not fit the match format the reader is told so instead of the extra identities being
    deleted or merged away.
    """
    from streamlit_app.services import player_identity_service as PIDS
    note = PIDS.banner(ctx["analysis"])
    if note is None:
        return
    if note["status"] == "PERSISTENT_IDENTITY_NOT_RESOLVED":
        st.warning("⚠️ Each card below is a raw tracker id, not a person: "
                   + note["reason"])
    elif note["status"] == "PLAYER_IDENTITY_ANOMALY":
        st.warning(f"⚠️ PLAYER_IDENTITY_ANOMALY — {note['reason']}")
    else:
        st.info(f"PLAYER_COUNT_UNCERTAIN — {note['reason']}")


def _doubles_slots(ctx) -> None:
    """
    Doubles: the four player slots, above the cards.

    Each slot's role, tracking confidence, data coverage and identity status is shown, and so
    is everything the slots did NOT take: every rejected detection by reason, and the identity
    layer's own players (the split identities the slots replaced) - nothing is hidden to make
    the count come out at four.
    """
    from streamlit_app.services import doubles_slot_service as DSS
    note = DSS.notice(ctx["analysis"])
    if note is None:
        return
    if note["status"] == "DOUBLES_SLOTS_UNAVAILABLE":
        st.warning(f"⚠️ {note['text']}")
        return
    if note["uncertain"]:
        st.warning(f"⚠️ {note['text']}")
    else:
        st.info(note["text"])
    st.dataframe(note["rows"], hide_index=True, width="stretch")
    st.caption("Role: front = the slot nearer the net, from court positions frame by frame "
               "(debounced). Tracking confidence is a display level from coverage, cold "
               "fills and cross-id jumps, not a validated probability. A slot is a court "
               "position held by one tracked player; it does not identify the person.")
    with st.expander("🧾 Detections not assigned to a slot, and the identity layer's players",
                     expanded=False):
        rejected = DSS.rejected_rows(ctx["analysis"])
        if rejected:
            st.dataframe(rejected, hide_index=True, width="stretch")
        st.caption("court_invalid: no valid court on that frame · out_of_court: outside the "
                   "court plus 0.7 m · third_in_half (doubles) / second_in_half (singles): "
                   "one person more than the half has slots (the slot holders are kept) · "
                   "no_free_slot: every slot of the half taken.")
        persistent = DSS.persistent_rows(ctx["analysis"])
        if persistent:
            st.markdown("**The persistent identity layer's own players** (not shown as cards)")
            st.dataframe(persistent, hide_index=True, width="stretch")


def _identity_debug(ctx) -> None:
    """Developer view: which tracker ids each persistent player is made of, and why."""
    from streamlit_app.services import player_identity_service as PIDS
    if not st.session_state.get("developer_mode"):
        return
    rows = PIDS.debug_rows(ctx["analysis"])
    if not rows:
        return
    with st.expander("🧩 Player identity map (tracks → persistent players)", expanded=False):
        for pid, tracks in PIDS.player_tracks(ctx["analysis"]).items():
            st.markdown(f"**{PIDS.label(ctx['analysis'], pid)}** (`{pid}`) ← "
                        + ", ".join(f"`{t}`" for t in tracks))
        st.caption("Every tracklet segment, including background, uncertain and occluded "
                   "ones that belong to no player:")
        st.dataframe(rows, hide_index=True, width="stretch")


def render(ctx) -> None:
    if ctx["analysis"] is None:
        ES.no_analysis()
        return
    if not ctx["bundles"]:
        ES.no_players()
        return
    _format_notice(ctx)
    _identity_notice(ctx)
    _doubles_slots(ctx)
    _identity_debug(ctx)
    track = ST.selected_track(ctx)
    if track:
        _detail(ctx, track)
    else:
        _roster(ctx)
