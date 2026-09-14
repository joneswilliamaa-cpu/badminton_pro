"""
📊 Analytics — Pillar 1, Match Analytics.

The screen is the pillar: court heatmap, measured zones and the movement timeline on the
left; what the coach observed on the right. Everything it draws comes from the services;
this view chooses which player the pillar is about and nothing else.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.dashboard.components import empty_state as ES          # noqa: E402
from streamlit_app.dashboard.pillars import match_analytics as MA         # noqa: E402

NONE = "—"


def render(ctx) -> None:
    if ctx["analysis"] is None:
        ES.no_analysis()
        return
    if not ctx["bundles"]:
        ES.no_players()
        return

    labels = list(ctx["tracks"])
    picker = st.columns([3, 3, 4])
    subject = picker[0].selectbox("Player", labels, key="an_subject")
    against = picker[1].selectbox("Compare with (optional)", [NONE] + labels,
                                  key="an_against")

    MA.render(ctx, ctx["tracks"][subject],
              ctx["tracks"][against] if against != NONE else None)
