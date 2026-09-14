"""
Speed over time, with the measured average and maximum marked on it.

ABNORMAL SAMPLES ARE SHOWN, NOT REMOVED
    `movement_timeline` carries a note naming the speed above which samples are tracking
    or homography artefacts. Those samples stay on the chart and the note is shown beside
    it. Filtering them would delete the evidence that the measurement is unreliable and
    leave a cleaner-looking chart that says less.

THE REFERENCE LINES ARE THE BUNDLE'S OWN CELLS
    Average and maximum come from `average_speed` and `maximum_speed`, the same cells the
    metric cards show. This module computes neither.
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

from streamlit_app.services import display_service as DS                  # noqa: E402
from streamlit_app.services import player_performance_service as PPS      # noqa: E402
from streamlit_app.services import report_service as RS                   # noqa: E402
from streamlit_app.dashboard import charts as CH                          # noqa: E402
from streamlit_app.dashboard.components import empty_state as ES          # noqa: E402


def _with_frames(speeds, samples):
    """
    Give each speed sample the frame index of the position it was measured at.

    Matched on timestamp, which both series take from the same frame record. A speed
    whose timestamp is not in the position series keeps `None`, and `segments` treats
    that as a break — the conservative direction.
    """
    by_time = {s.get("timestamp"): s.get("frame_index") for s in samples or []}
    return [dict(row, frame_index=by_time.get(row.get("timestamp")))
            for row in speeds or []]


def over_time(frames: Sequence[dict], bundles: Sequence[Dict[str, Any]],
              labels: Dict[str, str], height: int = 380,
              show_reference: bool = True, key: str = "sp") -> None:
    go = CH.plotly()
    if go is None:
        CH.no_plotly()
        return

    figure = go.Figure()
    order = [labels.get((b.get("name") or {}).get("track_id"), "") for b in bundles]
    plotted, absent, notes, total_gaps = 0, [], [], 0

    for bundle in bundles:
        track = (bundle.get("name") or {}).get("track_id")
        label = labels.get(track, track)
        timeline = PPS.movement_timeline(frames, bundle["player_id"])
        if timeline["status"] != "MEASURED":
            absent.append({"player": label, "status": timeline["status"]})
            continue
        rows = [r for r in _with_frames(timeline["speeds"], timeline["samples"])
                if r.get("speed_mps") is not None]
        if not rows:
            absent.append({"player": label, "status": "NOT_MEASURED"})
            continue
        total_gaps += int(timeline.get("gap_frames") or 0)
        if timeline.get("impossible_speed_note"):
            notes.append(timeline["impossible_speed_note"])
        colour = CH.colour_for(label, order)
        for run_number, run in enumerate(CH.segments(rows)):
            figure.add_trace(go.Scatter(
                x=[r["timestamp"] for r in run],
                y=[r["speed_mps"] for r in run],
                mode="lines" if len(run) > 1 else "markers",
                name=label, legendgroup=label, showlegend=(run_number == 0),
                line=dict(color=colour, width=2),
                marker=dict(color=colour, size=5),
                connectgaps=False,
                hovertemplate=f"{label}<br>t=%{{x}}s<br>%{{y}} m/s<extra></extra>"))

        if show_reference and len(bundles) == 1:
            cells = bundle.get("cells") or {}
            for card_key, dash in (("average_speed", "dash"),
                                   ("maximum_speed", "dot")):
                cell = cells.get(card_key)
                if not DS.is_showable(cell):
                    continue
                figure.add_hline(
                    y=float(cell["value"]), line_dash=dash, line_color="#94a3b8",
                    annotation_text=(f"{RS.display_name(card_key)} "
                                     f"{DS.display_value(cell)}"),
                    annotation_position="top left",
                    annotation_font=dict(size=11, color="#64748b"))
        plotted += 1

    if not plotted:
        ES.not_measured(absent[0]["status"] if absent else None, "Speed over time")
        CH.excluded_note(absent)
        return

    CH.layout(figure, "", "seconds", "court speed (m/s)", height)
    st.plotly_chart(figure, width="stretch", key=f"spd_{key}")
    CH.excluded_note(absent)
    CH.gap_note(total_gaps)
    for note in dict.fromkeys(notes):
        st.warning("⚠ " + note)


def single(frames: Sequence[dict], bundle: Dict[str, Any], label: str,
           height: int = 320, key: str = "one") -> None:
    over_time(frames, [bundle],
              {(bundle.get("name") or {}).get("track_id"): label},
              height, True, key)
