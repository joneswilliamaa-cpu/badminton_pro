"""
🗺 Court — where each tracked player stood: position heat on a true-proportion court, coverage and
distance. Data from match_visuals_service.court (tracked court positions in this project's court
frame); nothing is computed here. The shuttle is never placed on the court: the homography is the
ground plane's, and an airborne shuttle has no ground position.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import match_visuals_service as MV              # noqa: E402
from streamlit_app.dashboard.components import empty_state as ES           # noqa: E402


def _heat(key, label, player, bins) -> None:
    import plotly.graph_objects as go
    grid = player["heat"]
    fig = go.Figure(go.Heatmap(z=grid, x0=bins["dx_m"] / 2, dx=bins["dx_m"],
                               y0=bins["dy_m"] / 2, dy=bins["dy_m"],
                               colorscale="YlOrRd", showscale=False,
                               hovertemplate="x %{x:.1f} m, y %{y:.1f} m: %{z} samples"
                                             "<extra></extra>"))
    for y in (0.0, MV.COURT_L / 2, MV.COURT_L):
        fig.add_shape(type="line", x0=0, x1=MV.COURT_W, y0=y, y1=y,
                      line={"color": "#333", "width": 2 if y == MV.COURT_L / 2 else 1})
    for x in (0.0, MV.COURT_W):
        fig.add_shape(type="line", x0=x, x1=x, y0=0, y1=MV.COURT_L, line={"color": "#333"})
    fig.update_layout(height=420, width=230, margin={"l": 5, "r": 5, "t": 30, "b": 5},
                      title=label, xaxis={"range": [0, MV.COURT_W], "visible": False},
                      yaxis={"range": [MV.COURT_L, 0], "visible": False, "scaleanchor": "x"})
    st.plotly_chart(fig, key="ct_heat_%s" % key)


def render(ctx) -> None:
    if not ctx.get("analysis"):
        ES.no_analysis()
        return
    data = MV.court(ctx.get("frames") or [])
    if not data["available"]:
        st.info(data["reason"])
        return
    names = {k: v for k, v in (ctx.get("labels") or {}).items() if isinstance(v, str)}
    keys = sorted(data["players"], key=lambda k: -data["players"][k]["samples"])[:4]
    cols = st.columns(len(keys))
    for col, key in zip(cols, keys):
        p = data["players"][key]
        with col:
            _heat(key, str(names.get(key) or key), p, data["bins"])
            st.caption("%d samples · %d of %d cells visited (%d%%) · %.1f m tracked"
                       % (p["samples"], p["cells_visited"], data["bins"]["cells"],
                          p["coverage_pct"], p["distance_m"]))
    st.caption("Court frame: %s. The far baseline is at the top. %s."
               % (data["frame"], data["distance_rule"]))
    st.caption("**Shot landing map:** not available. %s" % data["landing_map"]["reason"])
