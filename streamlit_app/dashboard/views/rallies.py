"""
🔄 Rally Analysis — detected rallies, measured durations, and no winner.

TWO HEADINGS THAT LOOK PEDANTIC AND ARE NOT
    "Longest MEASURED rally" names the subset it ranks over. The rally that ran off the
    end of the clip has no duration and is exactly the one most likely to have been the
    longest, so dropping the word turns a claim about the measurable rallies into a claim
    about the match.

    "Rally winner — not measured" is a card rather than an omission. A missing winner
    section reads as an oversight; a stated one reads as a boundary.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import analysis_capability as CAP              # noqa: E402
from streamlit_app.services import rally_service as RLY                    # noqa: E402
from streamlit_app.services import canonical_rally_service as CRS         # noqa: E402
from streamlit_app.dashboard.views import contact_stroke as CS            # noqa: E402
from streamlit_app.services import video_analysis_service as VA           # noqa: E402
from streamlit_app.dashboard.components import capability_panel as CP      # noqa: E402
from streamlit_app.dashboard.components import metric_card as MC           # noqa: E402
from streamlit_app.dashboard.pillars import pillar_layout as PLR           # noqa: E402
from streamlit_app.dashboard.components import navigation as NAV       # noqa: E402


def _cards(summary) -> None:
    row = st.columns(4)
    fields = (("Total Detected Rallies", "total", "🔄", ""),
              ("Measured Rally Durations", "measured_durations", "⏱",
               "Rallies whose end was observed"),
              ("Longest Measured Rally", "longest_display", "🏆",
               "Among rallies with a measured duration"),
              ("Measured Durations Listed", "measured_durations", "📊",
               "No layer publishes an average, so none is shown"))
    for column, (title, key, icon, caption) in zip(row, fields):
        value = summary.get(key)
        column.markdown(
            MC.html(title, str(value) if value is not None else "Not available", icon,
                    available=value is not None, caption=caption),
            unsafe_allow_html=True)


def _timeline(summary) -> None:
    st.markdown("<div class='bd-sub-head'>Rally timeline</div>", unsafe_allow_html=True)
    rallies = summary["rallies"]
    measured = [r["duration_seconds"] for r in rallies
                if r["duration_seconds"] is not None]
    longest = max(measured) if measured else 1
    for rally in rallies:
        line = st.columns([2, 5, 3])
        line[0].markdown(f"**Rally {rally['number']}**")
        if rally["duration_seconds"] is not None:
            line[1].progress(min(1.0, rally["duration_seconds"] / (longest or 1)))
            line[2].caption(rally["duration_display"])
        else:
            # Drawn, not dropped. A timeline that omits the unmeasurable rallies looks
            # complete while hiding the ones segmentation could not close.
            line[1].caption("──────────  duration not measured")
            line[2].caption(rally["status"])


HITTER_TEXT = {"CONFIRMED": "hitter confirmed: {}", "INFERRED": "hitter inferred: {}",
               "UNCERTAIN": "hitter uncertain (counted for no player)",
               "HITTER_UNKNOWN": "hitter unknown (counted for no player)"}


def _hitter_text(event) -> str:
    """The contact's hitter evidence; a player is named only for confirmed or inferred."""
    state = event.get("hitter_state")
    if state in ("CONFIRMED", "INFERRED") and event.get("hitter_player_id"):
        # str.format, not "%": this view is held to "calculates nothing" (no Mult/Pow/Mod
        # operator at all, src/tests/test_stroke_rally_dashboard.py 52)
        return HITTER_TEXT[state].format(event["hitter_player_id"])
    if state in ("UNCERTAIN", "HITTER_UNKNOWN"):
        return HITTER_TEXT[state]
    return "hitter not evaluated"


def _details(ctx, summary) -> None:
    """
    One rally in full: its duration, the contacts inside its own window, and the stroke
    status alongside them.

    The stroke line sits on the same card as the contact count deliberately. A reader who
    sees three contacts and no stroke names should be able to see, without navigating,
    that the second is a policy state rather than a detection failure.
    """
    st.markdown("<div class='bd-sub-head'>Rally details</div>", unsafe_allow_html=True)
    numbers = [r["number"] for r in summary["rallies"]]
    if not numbers:
        return
    chosen = st.selectbox("Select rally", numbers, key="rl_pick",
                          format_func=lambda n: f"Rally {n}")
    detail = CRS.details(ctx["frames"], chosen)
    if not detail["available"]:
        st.info(detail["message"])
        return

    rally = detail["rally"]
    row = st.columns(3)
    row[0].markdown(MC.html("Rally Duration", rally["duration_display"], "⏱",
                            available=rally["duration_seconds"] is not None),
                    unsafe_allow_html=True)
    count = detail["contact_count"]
    row[1].markdown(MC.html("Detected Contact Events",
                            str(count) if count is not None else "Not available", "◉",
                            available=count is not None),
                    unsafe_allow_html=True)
    row[2].markdown(MC.html("Stroke Classification", detail["stroke_status"], "🏸",
                            available=False),
                    unsafe_allow_html=True)
    if detail["window_note"]:
        st.caption(detail["window_note"])
    st.caption(detail["stroke_reason"])

    if detail["contacts"]:
        st.markdown("**Contact events**")
        for event in detail["contacts"]:
            line = st.columns([1, 2, 5])
            line[0].markdown(event["glyph"])
            line[1].caption(f"{event['timestamp_seconds']:.1f}s"
                            if event["timestamp_seconds"] is not None
                            else (event.get("clock") or "—"))
            # "Contact candidate", never a stroke name. No stroke label is active.
            line[2].markdown(f"Contact {event['status'].lower()} · " + _hitter_text(event))
    st.caption(detail["never_named"])
    from streamlit_app.services import identity_warning_service as IWS
    swaps = IWS.in_window(IWS.warnings(ctx.get("analysis"), ctx.get("frames")),
                          rally.get("start_frame"), rally.get("end_frame"))
    for warning in swaps:
        st.warning(IWS.sentence(warning))


def _from_shots(ctx) -> None:
    """
    The rally table, read from the analysis the Shots page produced.

    This page runs no pipeline of its own. It reads the same `ctx` every other screen
    reads, so a rally shown here and a rally shown on Shots cannot disagree.
    """
    CS.canonical_rallies(ctx)       # publish the one rally set before anything reads it
    rallies = VA.rally_rows(ctx["frames"])
    st.markdown("<div class='bd-sub-head'>Rallies in this analysis</div>",
                unsafe_allow_html=True)
    if not rallies["available"]:
        st.info(rallies["message"])
        return
    st.dataframe(rallies["rallies"], width="stretch")
    options = {}
    for row in rallies["rallies"]:
        if row.get("start_seconds") is not None:
            begin = row["start_seconds"]
            options[f"{row['rally_ref']} at {begin}s"] = begin
    if not options:
        st.caption("No rally carries a start timestamp, so none can be opened on the "
                   "video.")
        return
    columns = st.columns([3, 2])
    chosen = columns[0].selectbox("Open on the video", list(options), key="rl_seek")
    if columns[1].button("Go to Shots", key="rl_goto", width="stretch"):
        st.session_state["sh_seek_request"] = VA.seek_seconds(options[chosen])
        NAV.go("shots")
        st.rerun()
    st.caption("Opens the Shots page, where the uploaded video and its markers live.")


def render(ctx) -> None:
    if ctx["analysis"] is None:
        st.info("No video analysis is available yet.\n\n"
                "Upload and process a video from the Shots page.")
        if st.button("Go to Shots", key="rl_empty_goto", type="primary"):
            NAV.go("shots")
            st.rerun()
        return

    _from_shots(ctx)
    st.divider()

    capability = CAP.rally_capability(ctx["frames"])
    CP.engine_vs_data("Rally detection", capability["engine"], capability["state"])
    CP.panel(ctx["frames"], key="rally_cap")

    # The same rally records every other page shows (canonical_rally_service).
    summary = CRS.summary(ctx["frames"])
    if summary.get("source_note"):
        st.caption("Rally source: " + summary["source_note"] + ".")
    if not summary["available"]:
        st.info(summary["message"])
        return

    _cards(summary)
    if summary["exclusion_note"]:
        st.caption(summary["exclusion_note"])
    st.caption(summary["subset_rule"])
    st.caption(summary["average_note"])

    st.divider()
    _timeline(summary)

    st.divider()
    _details(ctx, summary)

    st.divider()
    winner = CRS.winner(ctx["frames"])
    st.markdown("<div class='bd-sub-head'>🏆 Rally winner</div>",
                unsafe_allow_html=True)
    st.markdown(f"{winner['glyph']} **Not measured**")
    st.caption(winner["message"])
    st.caption(winner["never_inferred_from"])

    PLR.advanced_details(ctx["bundles"], key="rally_adv", names=ctx["labels"],
                         player_labels=ctx["player_labels"])
