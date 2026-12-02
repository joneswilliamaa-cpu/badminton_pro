"""
📖 Match Story — the analysis in sentences, with the absences in the same voice.

WHY THIS PAGE PLACES AND NEVER PHRASES
    Narrative is where an analytics product acquires claims. Every sentence here comes
    from `match_story`, which fills templates with measured counts; this view arranges
    them. A sentence composed in the view would be a sentence with no test behind it, on
    the page most likely to be read aloud to a player.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import match_story as MS                       # noqa: E402
from streamlit_app.dashboard.components import capability_panel as CP      # noqa: E402
from streamlit_app.dashboard.components import empty_state as ES           # noqa: E402
from streamlit_app.dashboard.pillars import pillar_layout as PLR           # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402


def render(ctx) -> None:
    if ctx["analysis"] is None:
        ES.no_analysis()
        return

    story = MS.build(ctx["analysis"], ctx["frames"], ctx["bundles"], ctx["labels"],
                     ctx["positions"])

    chrono = story["chronology"]
    st.markdown("<div class='bd-section'>🕒 Match timeline</div>",
                unsafe_allow_html=True)
    if not chrono["available"]:
        st.info(chrono["message"])
    else:
        for entry in chrono["events"]:
            line = st.columns([1, 5, 2])
            line[0].caption(entry["clock"])
            line[1].markdown(entry["sentence"])
            line[2].caption(entry["component"])
        st.caption(chrono["every_sentence_has_a_source"])
    st.write("")

    for section in story["sections"]:
        st.markdown(
            f"<div class='bd-section'>{SAFE.text(section['icon'])} {SAFE.text(section['title'])}</div>",
            unsafe_allow_html=True)
        for line in section["lines"]:
            st.markdown(line)
        st.write("")

    st.caption(story["describes_not_judges"])
    CP.panel(ctx["frames"], key="story_cap")
    PLR.advanced_details(ctx["bundles"], key="story_adv", names=ctx["labels"],
                         player_labels=ctx["player_labels"])
