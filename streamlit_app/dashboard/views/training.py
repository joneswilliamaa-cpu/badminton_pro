"""
🎯 Training Suggestions — four parts, or a refusal.

WHY THE FOUR PARTS ARE NEVER COLLAPSED
    A practice focus shown on its own is an instruction. Shown with the measurement it
    came from and the limitation on that measurement, it is a suggestion the reader can
    weigh — and weighing it is the only thing that makes it safe, because the system does
    not know whether one video is typical of anyone's play.

WHY A REFUSAL IS SHOWN RATHER THAN A GENERIC DRILL
    A generic drill is a recommendation with the evidence removed and the confidence
    kept. It would be right about as often as chance and read exactly like the eligible
    ones.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import coach_recommendations as REC            # noqa: E402
from streamlit_app.dashboard.components import capability_panel as CP      # noqa: E402
from streamlit_app.dashboard.components import empty_state as ES           # noqa: E402
from streamlit_app.dashboard.pillars import pillar_layout as PLR           # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402

PARTS = (("What was measured", "measured"),
         ("What this may suggest", "suggests"),
         ("Possible practice focus", "focus"),
         ("Limitation", "limitation"))


def card(entry) -> None:
    st.markdown(f"<div class='bd-sub-head'>👤 {SAFE.text(entry['player'])}</div>",
                unsafe_allow_html=True)
    if not entry["available"]:
        st.info(entry["message"])
        st.caption(entry["measured"])
        failed = ", ".join(entry["eligibility"]["failed"])
        st.caption(f"Eligibility not met: {failed.lower().replace('_', ' ')}.")
        return
    for title, key in PARTS:
        st.markdown(f"**{title}**")
        st.markdown(entry[key])


def render(ctx) -> None:
    if ctx["analysis"] is None:
        ES.no_analysis()
        return
    if not ctx["bundles"]:
        ES.no_players()
        return

    result = REC.for_analysis(ctx["bundles"], ctx["labels"], ctx["positions"],
                              ctx["frames"])
    st.caption(f"{result['eligible']} suggestion(s) met the eligibility rules; "
               f"{result['refused']} did not and are shown as unavailable.")
    st.caption(result["no_generic_drill"])

    # ---- what the reader can go and review, each with its evidence shown.
    #
    # "Why am I seeing this?" is expanded inline rather than hidden behind a tooltip: a
    # recommendation whose basis is not visible is indistinguishable from an opinion.
    st.markdown("<div class='bd-section'>💡 What you can review</div>",
                unsafe_allow_html=True)
    for row in result["reviews"]:
        if not row["reviews"]:
            continue
        st.markdown(f"<div class='bd-sub-head'>👤 {SAFE.text(row['player'])}</div>",
                    unsafe_allow_html=True)
        for review in row["reviews"]:
            st.markdown(f"- {review['recommendation']}")
            with st.expander("Why am I seeing this?", expanded=False):
                st.caption(review["why"])
                for name in review["supported_by"]:
                    st.markdown(f"✓ {name.replace('_', ' ').title()} · "
                                f"{review['status']}")

    with st.expander("🚫 Drills this system does not suggest", expanded=False):
        for entry in result["withheld"]:
            line = st.columns([2, 6])
            line[0].markdown(f"**{entry['drill'].title()}**")
            line[1].caption(entry["reason"])

    st.divider()
    st.markdown("<div class='bd-section'>🎯 Practice focus</div>",
                unsafe_allow_html=True)
    for entry in result["recommendations"]:
        card(entry)
        st.divider()

    CP.panel(ctx["frames"], key="training_cap")
    PLR.advanced_details(ctx["bundles"], key="training_adv", names=ctx["labels"],
                         player_labels=ctx["player_labels"])
