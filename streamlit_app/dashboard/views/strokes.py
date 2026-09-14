"""
🏸 Stroke Analysis — the events the engine emitted, and the names it refuses to emit.

WHAT A READER MUST LEAVE THIS PAGE KNOWING
    That the stroke classifier exists, that it ran, and that it named no stroke — because
    every badminton stroke name is inactive in this build, not because the page failed.

    Those are three different facts and the page states all three. A page that showed an
    empty distribution chart would imply the fourth, false one: that no strokes happened.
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
from streamlit_app.services import stroke_service as STK                   # noqa: E402
from streamlit_app.services import trajectory_quality_service as TQ        # noqa: E402
from streamlit_app.dashboard import state as ST                            # noqa: E402
from streamlit_app.dashboard.components import capability_panel as CP      # noqa: E402
from streamlit_app.dashboard.components import empty_state as ES           # noqa: E402
from streamlit_app.dashboard.components import metric_card as MC           # noqa: E402
from streamlit_app.dashboard.pillars import pillar_layout as PLR           # noqa: E402


def _summary_cards(summary) -> None:
    """
    Six buckets, every one of them drawn.

    A bucket with nothing in it still appears: the counts only add up to the total when
    all six are visible, and a reader who cannot see that cannot tell a clean
    distribution from a filtered one.
    """
    st.markdown("<div class='bd-sub-head'>Stroke events</div>", unsafe_allow_html=True)
    row = st.columns(6)
    fields = (("Total", "total", "🏸"), ("Classified", "classified", "🟢"),
              ("Measured", "measured", "🟢"), ("Inferred", "inferred", "◐"),
              ("Ambiguous", "ambiguous", "⚠️"),
              ("Not Classifiable", "not_classifiable", "—"))
    for column, (title, key, icon) in zip(row, fields):
        value = summary.get(key)
        column.markdown(
            MC.html(title, str(value) if value is not None else "Not available", icon,
                    available=value is not None),
            unsafe_allow_html=True)


def _distribution(ctx) -> None:
    rows = STK.distribution(ctx["frames"])
    st.markdown("<div class='bd-sub-head'>Stroke distribution</div>",
                unsafe_allow_html=True)
    if not rows:
        st.info("No stroke event was produced for this analysis, so there is no "
                "distribution to show.")
        return
    widest = max(r["count"] for r in rows) or 1
    for row in rows:
        line = st.columns([3, 5, 1])
        line[0].markdown(f"{row['glyph']} {row['label']}")
        line[1].progress(row["count"] / widest)
        line[2].markdown(f"**{row['count']}**")
    st.caption("Unknown, ambiguous and not-classifiable events are categories here, not "
               "omissions. A distribution drawn over only the confident events would "
               "describe a subset while looking like the whole.")


def _timeline(ctx) -> None:
    events = STK.timeline(ctx["frames"], ctx["labels"])
    st.markdown("<div class='bd-sub-head'>Stroke timeline</div>",
                unsafe_allow_html=True)
    if not events:
        st.info("No stroke event was produced for this analysis.")
        return
    for event in events:
        line = st.columns([1, 2, 3, 2])
        line[0].markdown(event["glyph"])
        line[1].caption(f"{event['timestamp_seconds']:.1f}s"
                        if event["timestamp_seconds"] is not None else "—")
        line[2].markdown(event["stroke"])
        line[3].caption(event["status"].replace("_", " ").title())


def _events_table(ctx) -> None:
    events = STK.timeline(ctx["frames"], ctx["labels"])
    if not events:
        return
    st.markdown("<div class='bd-sub-head'>Stroke events</div>", unsafe_allow_html=True)
    header = st.columns([2, 3, 3, 2, 2])
    for column, title in zip(header, ("Time", "Player", "Stroke", "Status",
                                      "Input availability")):
        column.markdown(f"**{title}**")
    for event in events:
        line = st.columns([2, 3, 3, 2, 2])
        line[0].caption(f"{event['timestamp_seconds']:.1f}s"
                        if event["timestamp_seconds"] is not None else "—")
        # The display label, never the track. Unattributed is said, not guessed at.
        line[1].markdown(event["player"] or "Not attributed")
        line[2].markdown(event["stroke"])
        line[3].caption(f"{event['glyph']} {event['status'].title()}")
        line[4].caption(event["engine_status"] or "—")


def _trajectory(ctx) -> None:
    """The evidence behind the capability verdict, so it reads as a property of the
    footage rather than as a fault in the dashboard."""
    panel = TQ.panel(ctx["frames"])
    st.markdown("<div class='bd-sub-head'>Shuttle tracking quality</div>",
                unsafe_allow_html=True)
    for row in panel["rows"]:
        line = st.columns([3, 1, 3])
        line[0].markdown(f"**{row['name']}**")
        line[1].markdown(row["glyph"])
        line[2].caption(row["value"])
    if panel["continuous_note"]:
        st.caption(panel["continuous_note"])
    st.caption(panel["no_derived_score"])


def _why_unavailable(ctx) -> None:
    st.markdown("<div class='bd-sub-head'>Why strokes are not classified</div>",
                unsafe_allow_html=True)
    for line in TQ.why_strokes_unavailable(ctx["frames"]):
        st.markdown(f"- {line}")


def _activation(ctx) -> None:
    state = STK.activation_state(ctx["frames"])
    with st.expander("🔐 Stroke activation requirements", expanded=False):
        st.caption(state["never_silently_promoted"])
        for name, met in state["conditions"].items():
            line = st.columns([3, 1, 5])
            line[0].markdown(f"**{STK.ACTIVATION_LABELS[name]}**")
            line[1].markdown("🟢" if met else "⚪")
            line[2].caption(state["detail"].get(name, ""))
        st.caption(f"Policy state: {state['state']}.")


def _taxonomy(ctx) -> None:
    with st.expander("🏸 Stroke names this system does not assign", expanded=False):
        st.caption(STK.TAXONOMY_IS_NOT_PERMISSION)
        for entry in STK.taxonomy(ctx["frames"]):
            line = st.columns([2, 2, 6])
            line[0].markdown(f"**{entry['label'].replace('_', ' ').title()}**")
            line[1].caption(entry["status"])
            # The reason is about THIS analysis, not only about the label in principle.
            line[2].caption(entry["reason"])
        st.caption(f"Active label set: {', '.join(STK.active_labels())}.")


def render(ctx) -> None:
    if ctx["analysis"] is None:
        ES.no_analysis()
        return

    capability = CAP.stroke_capability(ctx["frames"])
    CP.engine_vs_data("Stroke classification", capability["engine"],
                      capability["state"], capability["why_no_named_strokes"])
    CP.panel(ctx["frames"], key="stroke_cap")

    _trajectory(ctx)
    _why_unavailable(ctx)

    summary = STK.summary(ctx["frames"])
    if not summary["available"]:
        st.info(summary["message"])
        _activation(ctx)
        _taxonomy(ctx)
        return

    _summary_cards(summary)
    st.caption(summary["not_validated"])
    st.divider()
    _distribution(ctx)
    st.divider()
    _timeline(ctx)
    st.divider()
    _events_table(ctx)

    st.divider()
    contact = STK.contact_frames(ctx["frames"])
    st.markdown("<div class='bd-sub-head'>Contact frames</div>", unsafe_allow_html=True)
    if not contact["available"]:
        st.info(contact["message"])
    else:
        for event in contact["events"]:
            line = st.columns([1, 2, 3, 4])
            line[0].markdown(event["glyph"])
            line[1].caption(f"Frame {event['frame_index']}")
            line[2].markdown(event["status"].title())
            line[3].caption(event["reason"])
        st.caption(contact["not_confirmed"])

    _activation(ctx)
    _taxonomy(ctx)
    PLR.advanced_details(ctx["bundles"], key="stroke_adv", names=ctx["labels"],
                         player_labels=ctx["player_labels"])
