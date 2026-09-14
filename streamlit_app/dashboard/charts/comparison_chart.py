"""
Grouped bars across players, one panel per metric.

A PLAYER WITH NO MEASUREMENT IS NOT A SHORT BAR
    `player_performance_service.chart_series` already separates the players it can plot
    from the ones it cannot, and hands back the second list with their statuses. Those
    are named beneath the chart instead of drawn at zero, because a zero-height bar reads
    as "this player barely moved".

UNITS ARE NEVER MIXED ON ONE AXIS
    Metres, metres per second and a percentage share no scale. Each metric gets its own
    panel, so a longer bar always means more of the same thing.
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

from streamlit_app.services import display_service as DS                  # noqa: E402
from streamlit_app.services import player_performance_service as PPS      # noqa: E402
from streamlit_app.services import player_display_service as PDS          # noqa: E402
from streamlit_app.services import player_reference as PR                 # noqa: E402
from streamlit_app.services import report_service as RS                   # noqa: E402
from streamlit_app.dashboard import charts as CH                          # noqa: E402
from streamlit_app.dashboard.components import quality_badge as QB        # noqa: E402

DEFAULT_METRICS = ("movement_distance", "average_speed", "court_coverage")


def panel(bundles: Sequence[Dict[str, Any]], card_key: str,
          index: Optional[Dict[str, Any]] = None, height: int = 300,
          key: str = "cmp", names: Optional[Dict[str, str]] = None) -> None:
    """
    One metric, one bar per player that has it.

    `names` is the resolved display map. Only the label on each bar changes; the value,
    unit, status and exclusion carried by the series are untouched.
    """
    go = CH.plotly()
    series = PPS.chart_series(bundles, card_key)
    series = (PDS.relabel_series(series, names, bundles) if names
              else PR.relabel_series(series, index, bundles))
    points = series.get("points") or []

    if not points:
        st.info(DS.empty_state(series.get("status")))
        CH.excluded_note(series.get("excluded"))
        return
    if go is None:
        CH.no_plotly()
        return

    labels = [p.get("player") for p in points]
    figure = go.Figure(go.Bar(
        x=labels, y=[p.get("value") for p in points],
        marker_color=[CH.colour_for(name, labels) for name in labels],
        text=[DS.format_number(p.get("value"), p.get("unit")) for p in points],
        textposition="outside",
        hovertemplate="%{x}<br>%{text}<extra></extra>"))
    CH.layout(figure, RS.display_name(card_key), "",
              DS.unit_symbol(series.get("unit")) or None, height)
    figure.update_layout(showlegend=False)
    st.plotly_chart(figure, width="stretch", key=f"cmpbar_{key}_{card_key}")
    CH.excluded_note(series.get("excluded"))


def grid(bundles: Sequence[Dict[str, Any]],
         card_keys: Sequence[str] = DEFAULT_METRICS,
         index: Optional[Dict[str, Any]] = None, per_row: int = 2,
         key: str = "grid", names: Optional[Dict[str, str]] = None) -> None:
    keys = list(card_keys)
    for start in range(0, len(keys), per_row):
        chunk = keys[start:start + per_row]
        columns = st.columns(len(chunk))
        for column, card_key in zip(columns, chunk):
            with column:
                panel(bundles, card_key, index, key=f"{key}{start}", names=names)


def status_strip(bundles: Sequence[Dict[str, Any]], card_key: str,
                 index: Optional[Dict[str, Any]] = None,
                 names: Optional[Dict[str, str]] = None) -> None:
    """
    Every player's status for one metric, including the ones with no value.

    The chart above can only show players it can plot. This says what happened to the
    rest, by name, so their absence is visible rather than merely implied.
    """
    for bundle in bundles:
        track = (bundle.get("name") or {}).get("track_id")
        cell = (bundle.get("cells") or {}).get(card_key)
        row = st.columns([3, 2, 3])
        row[0].markdown(f"**{(names or {}).get(track) or PR.chart_label(track, index)}**")
        row[1].markdown(DS.display_value(cell) if DS.is_showable(cell)
                        else "Not available")
        row[2].markdown(QB.html((cell or {}).get("evidence_status")),
                        unsafe_allow_html=True)
