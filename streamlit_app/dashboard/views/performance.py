"""
📈 Performance — Pillar 4, Court & Movement Analysis.

Court activity, the movement path and speed over time on the left; what those charts show
and what they do not establish on the right.

The player filter defaults to everyone: selecting all tracks is not a claim about any one
of them, whereas defaulting to the first would be, under a heading that does not say so.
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
from streamlit_app.dashboard.pillars import movement_analysis as MO       # noqa: E402


def render(ctx) -> None:
    if ctx["analysis"] is None:
        ES.no_analysis()
        return
    if not ctx["bundles"]:
        ES.no_players()
        return

    labels = list(ctx["tracks"])
    chosen = st.multiselect("Players", labels, default=labels, key="perf_players")
    tracks = [ctx["tracks"][name] for name in chosen] or list(ctx["labels"])

    MO.render(ctx, tracks)
