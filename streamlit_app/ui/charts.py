"""
Charts.

A CHART MUST NOT LAUNDER A STATUS.
    Plotting is the easiest place to lose an evidence label: a bar is a bar whether the
    number behind it was measured or merely emitted. So every chart here either plots
    MEASURED quantities only, or carries the status in the title and the hover text, and
    the caller is told which.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import evidence_service as EV                # noqa: E402

# Colour per status, so a chart cannot show measured and unvalidated in the same hue.
STATUS_COLOURS = {k: v[1] for k, v in EV.STATUS_VOCABULARY.items()}


def _px():
    try:
        import plotly.express as px
        return px
    except ImportError:
        return None


def _empty(msg: str) -> None:
    st.caption(msg)


def status_timeline(series: Sequence[Dict[str, Any]], title: str,
                    height: int = 190) -> None:
    """
    Per-frame status over time, coloured by status.

    Status is the colour dimension rather than a caption, because a timeline of
    undifferentiated marks would show "something happened here" without saying whether it
    was a candidate, an ambiguity or a rejection.
    """
    rows = [r for r in series if r.get("status") not in ("ABSENT", "NONE", None)]
    if not rows:
        _empty(f"{title}: nothing was emitted on this footage.")
        return
    px = _px()
    if px is None:
        _empty("plotly is unavailable, so charts are not rendered.")
        return
    import pandas as pd
    df = pd.DataFrame(rows)
    df["y"] = 1
    fig = px.scatter(df, x="frame_index", y="y", color="status",
                     color_discrete_map=STATUS_COLOURS, height=height,
                     hover_data=["timestamp_seconds", "status"], title=title)
    fig.update_yaxes(visible=False)
    fig.update_traces(marker=dict(size=7, symbol="line-ns-open", line=dict(width=2)))
    fig.update_layout(margin=dict(l=0, r=0, t=34, b=0), legend_title_text="",
                      plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(fig, width="stretch")


def rally_gantt(rallies: Sequence[Dict[str, Any]], height: int = 240) -> None:
    """Rally candidate intervals as bars along the clip's timeline."""
    rows = [r for r in rallies if r.get("start_seconds") is not None]
    if not rows:
        _empty("No rally candidates to chart.")
        return
    px = _px()
    if px is None:
        _empty("plotly is unavailable, so charts are not rendered.")
        return
    import pandas as pd
    df = pd.DataFrame([{
        "rally": r["rally_id"][:12], "start": r["start_seconds"],
        "end": r["end_seconds"], "duration": r.get("duration_seconds") or 0,
        "status": r.get("status", "NOT_MEASURED")} for r in rows])
    fig = px.bar(df, x="duration", y="rally", base="start", orientation="h",
                 color="status", color_discrete_map=STATUS_COLOURS, height=height,
                 title="Rally candidates (NOT_VALIDATED)",
                 hover_data=["start", "end", "duration"])
    fig.update_layout(margin=dict(l=0, r=0, t=34, b=0), legend_title_text="",
                      xaxis_title="seconds", yaxis_title="",
                      plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(fig, width="stretch")


def shot_distribution(rows: Sequence[Dict[str, Any]], height: int = 260) -> None:
    """
    Predicted shot classes. The title carries the status because the bars cannot.

    Bar height reads as a count of shots; these are counts of PREDICTIONS, and the
    distinction is the whole reason this system exists.
    """
    if not rows:
        _empty("No shot predictions to chart.")
        return
    px = _px()
    if px is None:
        _empty("plotly is unavailable, so charts are not rendered.")
        return
    import pandas as pd
    df = pd.DataFrame(rows)
    fig = px.bar(df, x="label", y="predicted_count", height=height,
                 title="Predicted shot classes — NOT_VALIDATED (counts of predictions, "
                       "not of shots)")
    fig.update_traces(marker_color=STATUS_COLOURS["NOT_VALIDATED"])
    fig.update_layout(margin=dict(l=0, r=0, t=52, b=0), xaxis_title="",
                      yaxis_title="predictions",
                      plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(fig, width="stretch")


def speed_profile(rows: Sequence[Dict[str, Any]], height: int = 250) -> None:
    """
    Measured speed summary, with the quantisation shown where it applies.

    Median and p95 come out of a fixed-width histogram, so plotting them as exact points
    without saying so would overstate the precision of the measurement.
    """
    usable = [r for r in rows if r.get("status") == "MEASURED"
              and isinstance(r.get("value"), (int, float))]
    if not usable:
        _empty("No measured speed summary for this player.")
        return
    px = _px()
    if px is None:
        _empty("plotly is unavailable, so charts are not rendered.")
        return
    import pandas as pd
    df = pd.DataFrame(usable)
    fig = px.bar(df, x="label", y="value", height=height,
                 title="Speed summary — MEASURED",
                 hover_data=["unit", "quantisation"])
    fig.update_traces(marker_color=STATUS_COLOURS["MEASURED"])
    fig.update_layout(margin=dict(l=0, r=0, t=34, b=0), xaxis_title="",
                      yaxis_title="m/s", plot_bgcolor="rgba(0,0,0,0)",
                      paper_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(fig, width="stretch")
    quant = [r for r in usable if r.get("quantisation")]
    if quant:
        st.caption("Quantised to a fixed bin width: "
                   + ", ".join(f"{r['label']} ±{r['quantisation']}" for r in quant)
                   + ". Reporting these to finer precision would overstate the "
                     "measurement.")


def court_occupancy(time_by_region: Dict[str, float], height: int = 260) -> None:
    """Time spent per court region. Geometric regions, not tactical ones."""
    rows = [{"region": k, "seconds": v} for k, v in (time_by_region or {}).items() if v]
    if not rows:
        _empty("No court occupancy was measured for this player.")
        return
    px = _px()
    if px is None:
        _empty("plotly is unavailable, so charts are not rendered.")
        return
    import pandas as pd
    df = pd.DataFrame(sorted(rows, key=lambda r: -r["seconds"]))
    fig = px.bar(df, x="seconds", y="region", orientation="h", height=height,
                 title="Time by court region — MEASURED")
    fig.update_traces(marker_color=STATUS_COLOURS["MEASURED"])
    fig.update_layout(margin=dict(l=0, r=0, t=34, b=0), xaxis_title="seconds",
                      yaxis_title="", plot_bgcolor="rgba(0,0,0,0)",
                      paper_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(fig, width="stretch")
    st.caption("Regions are GEOMETRIC: halves named by coordinate, depth measured from "
               "the net. They carry no tactical meaning.")
