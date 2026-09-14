"""
Chart helpers shared by the four chart modules.

THE CHARTS PLOT WHAT THE SERVICES PRODUCED
    Every series handed to these modules comes from `player_performance_service` or
    `report_service`. Nothing here computes a value, so a chart cannot disagree with the
    card beside it.

ONE PALETTE, SO ONE PLAYER IS ONE COLOUR EVERYWHERE
    The movement chart, the speed chart and the comparison bars all take their colour
    from `colour_for`, keyed on the player's display label. Two screens giving the same
    player different colours is a reading error waiting to happen.
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Sequence

import streamlit as st

PALETTE = ("#16a34a", "#2563eb", "#d97706", "#9333ea", "#0891b2", "#dc2626",
           "#4d7c0f", "#db2777")

DIAGNOSTIC_DASH = "dot"


def colour_for(label: str, labels: Sequence[str]) -> str:
    """A stable colour per label, fixed by its position in the video's own ordering."""
    ordered = list(labels)
    index = ordered.index(label) if label in ordered else len(ordered)
    return PALETTE[index % len(PALETTE)]


def plotly():
    """plotly.graph_objects, or None. A missing library says so; it does not crash."""
    try:
        import plotly.graph_objects as go
        return go
    except Exception:                                                     # noqa: BLE001
        return None


def unavailable(message: str) -> None:
    st.info(message)


def no_plotly() -> None:
    st.caption("plotly is unavailable, so charts are not rendered.")


def layout(figure, title: str, x_title: str, y_title: Optional[str],
           height: int) -> None:
    figure.update_layout(
        height=height, title=title,
        margin=dict(l=8, r=8, t=44, b=8),
        xaxis_title=x_title, yaxis_title=y_title,
        plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#334155", size=12),
        hovermode="x unified",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0,
                    title_text=""),
    )
    figure.update_xaxes(gridcolor="#eef2f7", zeroline=False)
    figure.update_yaxes(gridcolor="#eef2f7", zeroline=False)


def gap_note(gap_frames: int) -> None:
    if gap_frames:
        st.caption(
            f"{gap_frames} gap frame(s) are left empty rather than interpolated: a "
            "continuous line across a tracking dropout would show motion nothing "
            "observed.")


def excluded_note(excluded: Sequence[Dict[str, Any]]) -> None:
    """Who is missing from the chart and why — never a bar at zero for them."""
    rows = list(excluded or [])
    if not rows:
        return
    st.caption("Excluded rather than plotted at zero: " + ", ".join(
        f"{row.get('player')} ({row.get('status')})" for row in rows[:8]))


def segments(rows, index_key: str = "frame_index"):
    """
    Split rows into runs of CONSECUTIVE observed frames.

    The break rule needs no tolerance and no invented threshold: `movement_timeline`
    emits one row per observed frame, so a jump in `frame_index` is exactly a frame the
    tracker did not see. Each run is drawn as its own line, which is why a dropout shows
    as a break instead of a straight segment across it.

    A row whose frame index cannot be determined ends the current run. Breaking on
    unknown is the conservative direction: a false gap understates continuity, while a
    false join invents motion nothing observed.
    """
    runs, current, previous = [], [], None
    for row in rows or []:
        index = row.get(index_key)
        known = isinstance(index, int)
        breaks = (not known) or (previous is None) or (index != previous + 1)
        if breaks and current:
            runs.append(current)
            current = []
        current.append(row)
        previous = index if known else None
    if current:
        runs.append(current)
    return runs
