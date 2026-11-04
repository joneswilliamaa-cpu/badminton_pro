"""
🧩 Patterns — which stroke answered which, how rallies opened, and the stroke mix, from the SAME
cached contact-and-stroke result the Contact & Stroke page shows. Data from
match_visuals_service.patterns; nothing is computed here.

Every stroke here is the served classifier's output, not validated against human labels on this
footage, and the page says so on every figure. Serve types are not in the approved taxonomy.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.scoreboard import store as SB                                     # noqa: E402
from streamlit_app.services import match_visuals_service as MV              # noqa: E402
from streamlit_app.dashboard.components import empty_state as ES           # noqa: E402

LOAD_KEY = "pt_patterns_loaded"


def render(ctx) -> None:
    if not ctx.get("analysis"):
        ES.no_analysis()
        return
    if not st.session_state.get(LOAD_KEY):
        if st.button("Load stroke patterns", key="pa_load", type="primary"):
            st.session_state[LOAD_KEY] = True
            st.rerun()
        st.caption("Patterns come from the contact detector and the stroke classifier, which "
                   "load on request (the same cached result as Contact & Stroke).")
        return
    from streamlit_app.dashboard.views import contact_stroke as CS
    try:
        result = CS.result_for(ctx)
    except Exception:                                                    # noqa: BLE001
        st.warning("The contact and stroke result could not be produced; the Contact & Stroke "
                   "page reports why.")
        return
    doc = SB.load((ctx.get("analysis") or {}).get("session_id") or "")
    data = MV.patterns(result.get("events") or [], doc)
    if not data["available"]:
        st.info(data["reason"])
        return
    st.warning("Stroke labels below are %s." % data["basis"])
    import plotly.graph_objects as go
    fig = go.Figure(go.Heatmap(z=data["response_matrix"], x=data["labels"], y=data["labels"],
                               colorscale="Blues",
                               hovertemplate="%{y} answered by %{x}: %{z}<extra></extra>"))
    fig.update_layout(height=420, margin={"l": 10, "r": 10, "t": 40, "b": 10},
                      title="Response matrix (row: stroke, column: the next stroke in the rally)",
                      yaxis={"autorange": "reversed"})
    st.plotly_chart(fig, width="stretch", key="pa_matrix")
    left, right = st.columns(2)
    with left:
        st.markdown("<div class='bd-section'>Rally openings</div>", unsafe_allow_html=True)
        if data["openings"]:
            st.dataframe(data["openings"], width="stretch", hide_index=True)
        else:
            st.caption("No rally opened with two named strokes.")
        st.caption("**Serve types:** not available. %s" % data["serve_types"]["reason"])
    with right:
        st.markdown("<div class='bd-section'>Stroke mix</div>", unsafe_allow_html=True)
        st.bar_chart(data["stroke_mix"])
    st.caption("%d named strokes over %d rallies." % (data["named_strokes"], data["rallies"]))
    trends = data["trends_by_game"]
    st.caption("**Trends by game:** %s" % trends["reason"])
