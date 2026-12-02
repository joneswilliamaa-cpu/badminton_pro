"""
📈 Player Journey — one player through the video, each track failing independently.

THE DESIGN DECISION THAT MATTERS HERE
    On the current footage, movement and court position exist and stroke naming does not.
    A page that gated all four tracks on the weakest would show a reader nothing, having
    measured two of the four. So each track reports its own availability and the others
    keep rendering — including the court map, which is the existing renderer, filtered.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import player_journey as PJ                    # noqa: E402
from streamlit_app.dashboard import state as ST                            # noqa: E402
from streamlit_app.dashboard.charts import court_heatmap as CT             # noqa: E402
from streamlit_app.dashboard.components import capability_panel as CP      # noqa: E402
from streamlit_app.dashboard.components import empty_state as ES           # noqa: E402
from streamlit_app.dashboard.components import metric_card as MC           # noqa: E402
from streamlit_app.dashboard.pillars import pillar_layout as PLR           # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402

# How many per-sample movement rows the timeline lists before it says how many more
# exist. A landmark event is never capped; only the repeating samples are.
SHOW_MOVEMENT = 12


def render(ctx) -> None:
    if ctx["analysis"] is None:
        ES.no_analysis()
        return
    if not ctx["bundles"]:
        ES.no_players()
        return

    labels = list(ctx["tracks"])
    chosen = st.selectbox("Player", labels, key="jr_player")
    track = ctx["tracks"][chosen]
    bundle = ST.bundle_for(ctx, track)

    st.markdown(f"<div class='bd-section'>👤 {SAFE.text(chosen)}</div>", unsafe_allow_html=True)

    journey = PJ.build(ctx["frames"], track, chosen, bundle,
                       ctx["positions"].get(track))

    for entry in journey["tracks"]:
        st.markdown(f"<div class='bd-sub-head'>{SAFE.text(entry['icon'])} {SAFE.text(entry['title'])}</div>",
                    unsafe_allow_html=True)
        if not entry["available"]:
            st.info(entry["unavailable_message"])
            continue
        for line in entry["lines"]:
            st.markdown(line)
        if entry["cards"]:
            row = st.columns(len(entry["cards"]))
            for column, card in zip(row, entry["cards"]):
                column.markdown(
                    MC.html(card["title"], card["value"],
                            available=card["value_bearing"], status=card["status"]),
                    unsafe_allow_html=True)

    st.divider()
    st.markdown("<div class='bd-sub-head'>🕒 Timeline</div>", unsafe_allow_html=True)
    if not journey["timeline"]:
        st.info("No recorded event could be placed on a timeline for this analysis.")
    else:
        # A movement sample per tracked frame is complete and unreadable — the current
        # footage produces 57 for one player. The whole set is what the service returns;
        # this shows the events a reader can actually scan and SAYS how many it left out,
        # so the omission is a stated one rather than a silent filter.
        rows = journey["timeline"]
        landmarks = [r for r in rows if r["kind"] != PJ.PLAYER_MOVEMENT]
        movement = [r for r in rows if r["kind"] == PJ.PLAYER_MOVEMENT]
        shown = sorted(landmarks + movement[:SHOW_MOVEMENT],
                       key=lambda r: (r["at"] is None, r["at"] or 0))
        for row in shown:
            line = st.columns([1, 2, 5, 2])
            line[0].markdown(row["icon"])
            line[1].caption(f"{row['at']:.1f}s" if row["at"] is not None else "—")
            line[2].markdown(row["text"])
            line[3].caption(str(row.get("status") or "").replace("_", " ").title())
        hidden = len(movement) - len(movement[:SHOW_MOVEMENT])
        if hidden:
            st.caption(f"{hidden} further movement observations were recorded and are "
                       f"not listed here. Every rally, court-position and contact event "
                       f"is shown.")
    st.caption(journey["no_invented_events"])

    # ---- the existing court renderer, filtered to this player. Never a second one:
    # a court drawn here would eventually disagree with the heatmap section about what a
    # court looks like, for the same player.
    st.divider()
    st.markdown(f"<div class='bd-sub-head'>🗺 {SAFE.text(chosen)}'s court positions</div>",
                unsafe_allow_html=True)
    CT.render(ctx["frames"], [bundle] if bundle else [], CT.VIEWS[0], key="jr_map",
              player_label=chosen)
    st.caption("Observed court positions only.")

    CP.panel(ctx["frames"], key="journey_cap")
    PLR.advanced_details([bundle] if bundle else [], key="journey_adv",
                         names=ctx["labels"], player_labels=ctx["player_labels"])
