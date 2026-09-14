"""
Movement over time: where each selected player was, frame by frame.

A DROPOUT IS A BREAK IN THE LINE
    Each run of consecutive observed frames is drawn as its own trace. Joining across a
    dropout would draw a straight line through court the player was never seen on, and a
    smooth line reads as better data than a broken one — which is exactly backwards.

WHAT THE AXIS IS
    Court position in metres, from the same court coordinates the analytics used. Depth
    is the baseline-to-baseline axis; side is the tramline-to-tramline one. The chart
    says which, because "movement" on an unnamed axis is not a measurement.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, Sequence

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import player_performance_service as PPS      # noqa: E402
from streamlit_app.dashboard import charts as CH                          # noqa: E402
from streamlit_app.dashboard.components import empty_state as ES          # noqa: E402

AXES = {
    "Court depth (baseline to baseline)": ("y", "court depth (m)"),
    "Court side (tramline to tramline)": ("x", "court side (m)"),
}
DEFAULT_AXIS = "Court depth (baseline to baseline)"


def timelines(frames: Sequence[dict], bundles: Sequence[Dict[str, Any]],
              labels: Dict[str, str], axis_label: str = DEFAULT_AXIS,
              height: int = 380, key: str = "mv") -> None:
    """
    One trace per player, legend-toggleable, gaps left open.

    `movement_timeline` is the only source of samples; this function selects, colours
    and draws them.
    """
    go = CH.plotly()
    if go is None:
        CH.no_plotly()
        return

    value_key, y_title = AXES.get(axis_label, AXES[DEFAULT_AXIS])
    figure = go.Figure()
    order = [labels.get((b.get("name") or {}).get("track_id"), "") for b in bundles]
    plotted, absent, total_gaps = 0, [], 0

    for bundle in bundles:
        track = (bundle.get("name") or {}).get("track_id")
        label = labels.get(track, track)
        timeline = PPS.movement_timeline(frames, bundle["player_id"])
        if timeline["status"] != "MEASURED":
            absent.append({"player": label, "status": timeline["status"]})
            continue
        rows = [s for s in timeline["samples"]
                if s.get(value_key) is not None and s.get("status") == "MEASURED"]
        if not rows:
            absent.append({"player": label, "status": "NOT_MEASURED"})
            continue
        total_gaps += int(timeline.get("gap_frames") or 0)
        colour = CH.colour_for(label, order)
        for run_number, run in enumerate(CH.segments(rows)):
            figure.add_trace(go.Scatter(
                x=[r["timestamp"] for r in run],
                y=[r[value_key] for r in run],
                mode="lines" if len(run) > 1 else "markers",
                name=label, legendgroup=label,
                showlegend=(run_number == 0),
                line=dict(color=colour, width=2),
                marker=dict(color=colour, size=5),
                connectgaps=False,
                hovertemplate=f"{label}<br>t=%{{x}}s<br>%{{y}} m<extra></extra>"))
        plotted += 1

    if not plotted:
        ES.not_measured(absent[0]["status"] if absent else None,
                        "Movement over time")
        CH.excluded_note(absent)
        return

    CH.layout(figure, "", "seconds", y_title, height)
    st.plotly_chart(figure, width="stretch", key=f"mvt_{key}_{value_key}")
    CH.excluded_note(absent)
    CH.gap_note(total_gaps)


def single(frames: Sequence[dict], bundle: Dict[str, Any], label: str,
           axis_label: str = DEFAULT_AXIS, height: int = 320,
           key: str = "one") -> None:
    """The same chart for one player, used on the player detail screen."""
    timelines(frames, [bundle],
              {(bundle.get("name") or {}).get("track_id"): label},
              axis_label, height, key)


def axis_picker(key: str = "mv_axis") -> str:
    return st.selectbox("Axis", list(AXES), key=key)
