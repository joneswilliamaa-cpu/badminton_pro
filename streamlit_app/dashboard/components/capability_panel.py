"""
The reusable "Current Analysis Capability" panel, and the engine-versus-data header.

THE ONE RULE THIS COMPONENT ENFORCES
    Every page that offers a derived feature states TWO things: whether the engine is
    implemented, and whether the current analysis supports it. Rendering either alone is
    what lets a reader conclude a capability is present because the software has a module
    for it.

    Both halves are always drawn, side by side, in that order.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, Optional, Sequence

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import analysis_capability as CAP              # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402


def engine_vs_data(engine_label: str, engine_state: str, data_state: str,
                   data_detail: str = "") -> None:
    """
    "Engine implemented / current video unavailable" as one two-column statement.

    Drawn as a pair so neither half can be read on its own. A single green tick beside a
    feature name is the shape of the claim this component exists to prevent.
    """
    columns = st.columns(2)
    columns[0].markdown(
        f"<div class='bd-card' style='padding:14px 15px'>"
        f"<div class='bd-dim'>{SAFE.text(engine_label)} engine</div>"
        f"<div style='font-weight:700;color:var(--ink)'>🟢 {SAFE.text(engine_state.title())}</div>"
        f"</div>", unsafe_allow_html=True)
    glyph = CAP.GLYPH.get(data_state, "⚪")
    columns[1].markdown(
        f"<div class='bd-card' style='padding:14px 15px'>"
        f"<div class='bd-dim'>Current video</div>"
        f"<div style='font-weight:700;color:var(--ink)'>{SAFE.text(glyph)} "
        f"{SAFE.text(data_state.replace('_', ' ').title())}</div>"
        f"</div>", unsafe_allow_html=True)
    if data_detail:
        st.caption(data_detail)


def panel(records: Optional[Sequence[dict]] = None, key: str = "cap",
          expanded: bool = False) -> Dict[str, Any]:
    """
    Every input and derived feature, with its state read from the frames.

    Inputs first, then what is derived from them, so a reader seeing stroke classification
    unavailable can find the missing input on the same panel rather than guessing.
    """
    data = CAP.panel(records)
    with st.expander("🔍 Current analysis capability", expanded=expanded):
        st.caption(data["engine_vs_data"])
        for row in data["rows"]:
            line = st.columns([3, 2, 3])
            line[0].markdown(f"**{row['name']}**")
            line[1].markdown(f"{row['glyph']} {row['state'].title()}")
            # A count is shown only where one exists. An absent count is words, never 0.
            if row["countable"] and row["frames_with"] is not None:
                line[2].caption(f"{row['frames_with']} of {row['frames_total']} frames")
            else:
                line[2].caption("No count — the detector did not produce events")
        st.caption(data["no_fake_zero"])
    return data


def count_card(title: str, capability: Dict[str, Any], key: str = "events",
               icon: str = "", column=None, caption: str = "") -> None:
    """
    A headline count, or the words that stand in for one.

    `count_or_absent` returns None when the detector did not run, and this renders that
    as "Not available" rather than as 0 — a digit standing where nothing was measured is
    indistinguishable from a real measurement once it is on a card.
    """
    from streamlit_app.dashboard.components import metric_card as MC

    target = column or st
    value = CAP.count_or_absent(capability, key)
    target.markdown(
        MC.html(title, str(value) if value is not None else "Not available", icon,
                available=value is not None,
                status=capability.get("state"), caption=caption),
        unsafe_allow_html=True)
