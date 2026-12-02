"""
Player comparison charts.

THE CHART LAYER COMPUTES NOTHING.
    Every series comes from `player_performance_service.chart_series`, which is the same
    function the LLM's evidence bundle is built from. A chart that derived its own number
    could disagree with the sentence beside it, and the disagreement would be invisible.

A PLAYER WITH NO MEASUREMENT IS ABSENT, NOT ZERO.
    Excluded players are listed under the chart with their status. A zero bar reads as
    "none" when the truth is "not observed", and that is the single most misleading thing
    this dashboard could draw.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, Optional, Sequence

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import evidence_service as EV                 # noqa: E402
from streamlit_app.ui import status_badges as SB                          # noqa: E402
from streamlit_app.ui import tables as TB                                 # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402

MEASURED_COLOUR = EV.STATUS_VOCABULARY["MEASURED"][1]


def _px():
    try:
        import plotly.express as px
        return px
    except ImportError:
        return None


def bar(series: Dict[str, Any], height: int = 280) -> None:
    """One comparison bar chart, drawn only from MEASURED points."""
    if not series.get("renderable"):
        st.markdown(f"**{SAFE.text(SAFE.md(series.get('title')))}** {SB.badge('DATA_UNAVAILABLE')}",
                    unsafe_allow_html=True)
        st.caption("No player has a MEASURED value for this metric, so there is nothing "
                   "to plot. Plotting zeros would draw bars that read as measurements.")
        _excluded(series)
        return
    px = _px()
    if px is None:
        TB.html_table(["Player", "Value", "Status"],
                      [[p["player"],
                        f'<span class="cell">'
                        f'{EV.render_value(p["value"], p["status"], p.get("unit"))}</span>',
                        SB.badge(p["status"])] for p in series["points"]])
        return
    import pandas as pd
    df = pd.DataFrame(series["points"])
    unit = series.get("unit") or ""
    fig = px.bar(df, x="player", y="value", height=height,
                 title=f"{series['title']} — MEASURED",
                 hover_data=["unit", "status", "evidence_id"])
    fig.update_traces(marker_color=MEASURED_COLOUR)
    fig.update_layout(margin=dict(l=0, r=0, t=40, b=0), xaxis_title="",
                      yaxis_title=unit, plot_bgcolor="rgba(0,0,0,0)",
                      paper_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(fig, width="stretch")
    _excluded(series)


def _excluded(series: Dict[str, Any]) -> None:
    ex = series.get("excluded") or []
    if not ex:
        return
    st.caption("Not plotted, because the metric was not measured for them: "
               + ", ".join(f"{e['player']} ({e['status']})" for e in ex))


def grid(all_series: Sequence[Dict[str, Any]], per_row: int = 2) -> None:
    """Every comparison chart, two to a row."""
    for i in range(0, len(all_series), per_row):
        chunk = all_series[i:i + per_row]
        cols = st.columns(len(chunk))
        for col, s in zip(cols, chunk):
            with col:
                bar(s)


def movement_timeline(timeline: Dict[str, Any], height: int = 300) -> None:
    """
    Court position and speed over time. Raw: no smoothing, no interpolation.

    A gap is a frame where nothing tracked the player, and drawing a line across it would
    put them somewhere nothing saw them.
    """
    if timeline.get("status") != "MEASURED":
        st.markdown(SB.badge("DATA_UNAVAILABLE"), unsafe_allow_html=True)
        st.caption("No court positions were measured for this player in the selected "
                   "range.")
        return
    px = _px()
    if px is None:
        st.caption("plotly is unavailable, so the timeline is not rendered.")
        return
    import pandas as pd
    # INVALID positions (a flipped court fit, an off-court projection) are never drawn
    pos = pd.DataFrame([s for s in timeline["samples"] if s.get("status") != "INVALID"])
    fig = px.scatter(pos, x="x", y="y", color="timestamp", height=height,
                     title="Court position over time — MEASURED",
                     labels={"x": "court x (m)", "y": "court y (m)"})
    fig.update_layout(margin=dict(l=0, r=0, t=40, b=0),
                      plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(fig, width="stretch")

    if timeline.get("speeds"):
        sp = pd.DataFrame(timeline["speeds"])
        f2 = px.line(sp, x="timestamp", y="speed_mps", height=220,
                     title="Frame-to-frame speed — MEASURED, unsmoothed")
        f2.update_traces(line_color=MEASURED_COLOUR)
        f2.add_hline(y=12.42, line_dash="dot",
                     annotation_text="human sprint record 12.42 m/s")
        f2.update_layout(margin=dict(l=0, r=0, t=40, b=0), xaxis_title="seconds",
                         yaxis_title="m/s", plot_bgcolor="rgba(0,0,0,0)",
                         paper_bgcolor="rgba(0,0,0,0)")
        st.plotly_chart(f2, width="stretch")
    st.caption(f"{timeline['sample_count']} samples, {timeline['gap_frames']} frames "
               f"with no position. {timeline['no_interpolation']} "
               f"{timeline['no_smoothing']}")
