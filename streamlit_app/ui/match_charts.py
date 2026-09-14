"""
Match-level charts.

TITLES CARRY THE STATUS BECAUSE BARS CANNOT.
    A bar labelled "Contacts" is read as contacts however careful the caption underneath
    is. So a chart of unvalidated counts says NOT_VALIDATED in its title, and says it is
    counting emissions rather than events.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, Sequence

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import evidence_service as EV                 # noqa: E402
from streamlit_app.ui import status_badges as SB                          # noqa: E402
from streamlit_app.ui import tables as TB                                 # noqa: E402

STATUS_COLOURS = {k: v[1] for k, v in EV.STATUS_VOCABULARY.items()}


def _px():
    try:
        import plotly.express as px
        return px
    except ImportError:
        return None


def rally_durations(dist: Dict[str, Any], height: int = 260) -> None:
    if not dist.get("renderable"):
        st.markdown(SB.badge("DATA_UNAVAILABLE"), unsafe_allow_html=True)
        st.caption("No rally candidate had a measurable duration.")
        return
    px = _px()
    if px is None:
        return
    import pandas as pd
    df = pd.DataFrame(dist["points"])
    fig = px.histogram(df, x="duration", nbins=min(20, max(3, len(df))), height=height,
                       title=dist["title"])
    fig.update_traces(marker_color=STATUS_COLOURS["NOT_VALIDATED"])
    fig.update_layout(margin=dict(l=0, r=0, t=40, b=0), xaxis_title="seconds",
                      yaxis_title="candidates", plot_bgcolor="rgba(0,0,0,0)",
                      paper_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(fig, width="stretch")
    st.caption(dist["note"])


def shot_distribution(rows: Sequence[Dict[str, Any]], height: int = 260) -> None:
    if not rows:
        st.markdown(SB.badge("DATA_UNAVAILABLE"), unsafe_allow_html=True)
        st.caption("No shot predictions were emitted on this footage.")
        return
    px = _px()
    if px is None:
        TB.html_table(["Class", "Predictions", "Status"],
                      [[r["label"], str(r["predicted_count"]),
                        SB.badge(r["evidence_status"])] for r in rows])
        return
    import pandas as pd
    df = pd.DataFrame(rows)
    fig = px.bar(df, x="label", y="predicted_count", height=height,
                 title="Predicted shot classes - NOT_VALIDATED "
                       "(counts of predictions, not of shots)")
    fig.update_traces(marker_color=STATUS_COLOURS["NOT_VALIDATED"])
    fig.update_layout(margin=dict(l=0, r=0, t=52, b=0), xaxis_title="",
                      yaxis_title="predictions", plot_bgcolor="rgba(0,0,0,0)",
                      paper_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(fig, width="stretch")


def event_timeline(timeline: Dict[str, Any], height: int = 300) -> None:
    """Every event in time order, coloured by status and carrying its provenance."""
    events = timeline.get("events") or []
    if not events:
        st.markdown(SB.badge("DATA_UNAVAILABLE"), unsafe_allow_html=True)
        st.caption("No events were emitted on this footage.")
        return
    px = _px()
    if px is None:
        return
    import pandas as pd
    df = pd.DataFrame(events)
    fig = px.scatter(df, x="timestamp", y="kind", color="evidence_status",
                     color_discrete_map=STATUS_COLOURS, height=height,
                     hover_data=["event_id", "frame_index", "evidence_status"],
                     title="Event timeline - every event NOT_VALIDATED")
    fig.update_traces(marker=dict(size=9, symbol="line-ns-open", line=dict(width=2)))
    fig.update_layout(margin=dict(l=0, r=0, t=40, b=0), xaxis_title="seconds",
                      yaxis_title="", legend_title_text="",
                      plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(fig, width="stretch")
    st.caption(timeline["confirmed_rule"])


def timeline_table(timeline: Dict[str, Any], limit: int = 200) -> None:
    events = timeline.get("events") or []
    if not events:
        st.caption("No events to list.")
        return

    def clock(t):
        if t is None:
            return "NOT_MEASURED"
        m, s = divmod(float(t), 60.0)
        return f"{int(m):02d}:{s:05.2f}"

    TB.html_table(["Time", "Event", "Event ID", "Status", "Provenance"],
                  [[clock(e.get("timestamp")), e["kind"],
                    f'<span class="muted">{(e.get("event_id") or "")[:16]}</span>',
                    SB.badge(e.get("evidence_status")),
                    f'<span class="muted">'
                    f'{(e.get("provenance") or {}).get("component", "")}</span>']
                   for e in events[:limit]])
    if len(events) > limit:
        st.caption(f"{len(events) - limit} further events not listed.")
