"""
Interactive charts for player and match comparison.

THE CHARTS PLOT THE BUNDLE. THEY DO NOT COMPUTE.
    Every function here takes a series produced by `player_performance_service` or
    `match_analytics_service` and draws it. There is no arithmetic in this module beyond
    choosing a bar height from a value that already exists, so a chart cannot disagree
    with the card beside it.

A MISSING MEASUREMENT IS NOT A SHORT BAR.
    Players whose metric is not value-bearing are removed from the data before plotting
    and listed underneath by name and status. A zero-height bar in a bar chart is read as
    "this player did very little", which is a different and much more confident claim
    than "this was not observed".
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import display_service as DS                  # noqa: E402
from streamlit_app.services import evidence_service as EV                 # noqa: E402
from streamlit_app.ui import badminton_court as BC                        # noqa: E402
from streamlit_app.ui import status_badges as SB                          # noqa: E402

# Status -> bar colour, taken from the badge vocabulary so a chart and a badge can never
# disagree about what a status looks like.
BAR_COLOURS = {
    "MEASURED": "#1a7f37",
    "VALIDATED": "#0969da",
    "CANDIDATE": "#9a6700",
    "HIGH_EVIDENCE": "#9a6700",
}


def _px():
    try:
        import plotly.express as px
        return px
    except Exception:                                                     # noqa: BLE001
        return None


def _no_data(series: Dict[str, Any]) -> None:
    """What is said instead of a chart, and why - never an empty axis."""
    st.info(DS.empty_state(series.get("status")))
    excluded = series.get("excluded") or []
    if excluded:
        st.caption("Excluded, not plotted at zero: " + ", ".join(
            f"{e.get('player')} ({e.get('status')})" for e in excluded[:8]))


def bar(series: Dict[str, Any], height: int = 320,
        highlight: Optional[str] = None, key_suffix: str = "") -> None:
    """
    One metric across players, as an interactive bar chart with hover values.

    `highlight` dims every other bar rather than removing them: a selected player is
    easier to read against the others than alone, and removing the rest would silently
    change what the chart is a comparison of.
    """
    points = list(series.get("points") or [])
    if not points:
        _no_data(series)
        return
    px = _px()
    if px is None:
        st.caption("plotly is unavailable, so charts are not rendered.")
        return

    unit = series.get("unit")
    labels = [p["player"] for p in points]
    values = [p["value"] for p in points]
    shown = [DS.format_number(p["value"], p.get("unit") or unit) for p in points]
    colours = [BAR_COLOURS.get(str(p.get("status")).upper(), "#57606a")
               for p in points]
    if highlight:
        colours = [c if p["player"] == highlight else "#c8ccd0"
                   for c, p in zip(colours, points)]

    fig = px.bar(x=labels, y=values, height=height)
    fig.update_traces(
        marker_color=colours,
        customdata=[[s, p.get("status")] for s, p in zip(shown, points)],
        hovertemplate="<b>%{x}</b><br>%{customdata[0]}<br>%{customdata[1]}<extra></extra>",
        text=shown, textposition="outside", cliponaxis=False)
    fig.update_layout(
        margin=dict(l=8, r=8, t=28, b=8),
        xaxis_title=None,
        yaxis_title=DS.unit_symbol(unit) or None,
        title=series.get("title"),
        showlegend=False,
        plot_bgcolor="rgba(0,0,0,0)")
    # The same series is legitimately drawn twice on one page (a selected metric and
    # the same metric inside a grid). Streamlit keys must still differ, so the caller
    # names the slot rather than the chart silently dropping out.
    st.plotly_chart(fig, width="stretch",
                    key=f"bar_{series.get('card_key')}_{highlight or 'all'}"
                        f"_{key_suffix}")

    excluded = series.get("excluded") or []
    if excluded:
        st.caption("Not plotted (excluded, not zero): " + ", ".join(
            f"{e.get('player')} — {e.get('status')}" for e in excluded[:8]))


def grouped_bar(series_list: Sequence[Dict[str, Any]], height: int = 340) -> None:
    """
    Several metrics side by side. Only metrics sharing a unit are grouped.

    Plotting metres and metres-per-second on one axis makes the taller bar look like the
    bigger quantity when the two are not comparable at all.
    """
    px = _px()
    if px is None:
        st.caption("plotly is unavailable, so charts are not rendered.")
        return
    usable = [s for s in series_list if s.get("points")]
    if not usable:
        st.info("No measured data available.")
        return
    units = {s.get("unit") for s in usable}
    if len(units) > 1:
        st.caption("These metrics do not share a unit, so they are drawn separately "
                   "rather than grouped on one axis.")
        for i, s in enumerate(usable):
            bar(s, height=height, key_suffix=f"grp{i}")
        return
    xs, ys, groups, texts = [], [], [], []
    for s in usable:
        for p in s["points"]:
            xs.append(p["player"])
            ys.append(p["value"])
            groups.append(s.get("title") or s.get("card_key"))
            texts.append(DS.format_number(p["value"], p.get("unit")))
    fig = px.bar(x=xs, y=ys, color=groups, barmode="group", height=height)
    fig.update_traces(customdata=[[t] for t in texts],
                      hovertemplate="<b>%{x}</b><br>%{customdata[0]}<extra></extra>")
    fig.update_layout(margin=dict(l=8, r=8, t=28, b=8), xaxis_title=None,
                      yaxis_title=DS.unit_symbol(list(units)[0]) or None,
                      legend_title=None, plot_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(fig, width="stretch", key="grouped_" + "_".join(
        str(s.get("card_key")) for s in usable)[:60])


def timeline(samples: Sequence[Dict[str, Any]], value_key: str, unit: Optional[str],
             title: str, height: int = 300, time_key: str = "timestamp",
             gap_count: int = 0) -> None:
    """
    A per-frame series over time, with gaps left as gaps.

    Missing samples are NOT bridged. A continuous line across a tracking dropout invents
    motion that nothing observed, and it is the most convincing possible way to do so
    because a smooth line looks like better data than a broken one.
    """
    rows = [s for s in samples or [] if s.get(value_key) is not None]
    if not rows:
        st.info("No measured data available.")
        return
    px = _px()
    if px is None:
        st.caption("plotly is unavailable, so charts are not rendered.")
        return
    xs = [s.get(time_key, s.get("frame_index")) for s in rows]
    ys = [s[value_key] for s in rows]
    fig = px.line(x=xs, y=ys, height=height, markers=len(rows) < 120)
    fig.update_traces(connectgaps=False, line_color="#1a7f37",
                      hovertemplate="t=%{x}<br>%{y}<extra></extra>")
    fig.update_layout(margin=dict(l=8, r=8, t=28, b=8), title=title,
                      xaxis_title="seconds", yaxis_title=DS.unit_symbol(unit) or None,
                      plot_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(fig, width="stretch", key=f"tl_{title}_{value_key}")
    if gap_count:
        st.caption(f"{gap_count} gap frame(s) in the track are left empty rather than "
                   "interpolated: a continuous line across a dropout would show motion "
                   "nothing observed.")


def status_donut(counts: Dict[str, int], title: str = "Evidence coverage",
                 height: int = 300, key_suffix: str = "") -> None:
    """
    How many cells carry each status. Never one total.

    The chart exists to make the proportion of MEASURED to everything else visible at a
    glance, because a dashboard of mostly-unvalidated evidence should look like one.
    """
    items = [(k, v) for k, v in (counts or {}).items() if v]
    if not items:
        st.info("No evidence cells.")
        return
    px = _px()
    if px is None:
        st.caption("plotly is unavailable, so charts are not rendered.")
        return
    labels = [k for k, _ in items]
    values = [v for _, v in items]
    colours = [EV.status_meta(k)[1] for k in labels]
    fig = px.pie(names=labels, values=values, hole=0.55, height=height)
    fig.update_traces(marker=dict(colors=colours), sort=False,
                      hovertemplate="<b>%{label}</b><br>%{value} cells<extra></extra>")
    fig.update_layout(margin=dict(l=8, r=8, t=36, b=8), title=title,
                      legend_title=None)
    st.plotly_chart(fig, width="stretch", key=f"donut_{title}_{key_suffix}")
    st.caption("Statuses are counted separately and never summed into one total: a "
               "MEASURED frame count and a NOT_VALIDATED rally count are not "
               "interchangeable.")


def horizontal_status_bar(cells: Sequence[Dict[str, Any]], height: int = 300,
                          key_suffix: str = "") -> None:
    """Every metric as a row, coloured by status - the coverage view at cell level."""
    rows = [c for c in cells or []]
    if not rows:
        st.info("No evidence cells.")
        return
    px = _px()
    if px is None:
        st.caption("plotly is unavailable, so charts are not rendered.")
        return
    names = [c.get("label") or c.get("metric_name") for c in rows]
    statuses = [str(c.get("evidence_status") or "NOT_MEASURED") for c in rows]
    fig = px.bar(x=[1] * len(rows), y=names, color=statuses, orientation="h",
                 height=height,
                 color_discrete_map={s: EV.status_meta(s)[1] for s in set(statuses)})
    fig.update_traces(hovertemplate="<b>%{y}</b><br>%{marker.color}<extra></extra>")
    fig.update_layout(margin=dict(l=8, r=8, t=8, b=8), xaxis_visible=False,
                      yaxis_title=None, legend_title=None,
                      plot_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(fig, width="stretch", key=f"statusbar_{key_suffix}")


def court_heatmap(court: Dict[str, Any], height: int = 460,
                  key_suffix: str = "", player_label: Optional[str] = None,
                  show_points: bool = False) -> None:
    """
    Where players were actually tracked, drawn on a real badminton court.

    Only real positions are drawn. There is no smoothing and no density floor: an empty
    region means nothing was observed there, which is different from a player having
    avoided it, and a filled-in heatmap cannot tell you which.

    The court is always shown whole. Cropping the view to the observations makes four
    positions in one corner look like a court-wide spread, and nothing on the chart would
    say the scale had changed.
    """
    points = list(court.get("points") or [])
    if not points:
        st.info("Court positions are not available for this video.")
        st.caption(BC.EMPTY_DETAIL)
        return
    split = BC.split_on_court(points)
    figure = BC.create_court_heatmap(split["inside"], player_label=player_label,
                                     height=height, show_points=show_points)
    if figure is None:
        st.caption("plotly is unavailable, so charts are not rendered.")
        return
    st.plotly_chart(figure, width="stretch", key=f"heat_{key_suffix}")
    st.caption(f"{court.get('count')} tracked positions. "
               + str(court.get("note") or ""))
    st.caption(BC.DENSITY_CAPTION)
    note = BC.off_court_note(split)
    if note:
        st.caption("⚠ " + note)


def court_scatter(court: Dict[str, Any], height: int = 460,
                  key_suffix: str = "", player_label: Optional[str] = None,
                  names: Optional[Dict[str, str]] = None) -> None:
    """The same positions per player, when telling them apart matters more than density."""
    points = list(court.get("points") or [])
    if not points:
        st.info("Court positions are not available for this video.")
        st.caption(BC.EMPTY_DETAIL)
        return
    split = BC.split_on_court(points)
    figure = BC.create_court_scatter(split["inside"], player_label=player_label,
                                     height=height, names=names)
    if figure is None:
        st.caption("plotly is unavailable, so charts are not rendered.")
        return
    st.plotly_chart(figure, width="stretch", key=f"scatter_{key_suffix}")
    note = BC.off_court_note(split)
    if note:
        st.caption("⚠ " + note)


def quality_bar(series: Dict[str, Any], quality_by_player: Dict[str, Any],
                comparability: Optional[Dict[str, Any]] = None,
                height: int = 320, key_suffix: str = "") -> None:
    """
    A metric across players, with measurement quality in the hover.

    The bar height is the measurement; the hover is how well it was observed. They are
    kept visually separate on purpose - a chart that shaded bars by reliability would
    make a low-quality large value look like a small one, which is a different claim
    entirely.

    Excluded players are named beneath with the reason, never drawn at zero.
    """
    points = list(series.get("points") or [])
    if not points:
        _no_data(series)
        return
    px = _px()
    if px is None:
        st.caption("plotly is unavailable, so charts are not rendered.")
        return

    from streamlit_app.services.measurement_quality import quality_models as QM
    unit = series.get("unit")
    labels = [p["player"] for p in points]
    values = [p["value"] for p in points]
    custom = []
    for p in points:
        q = quality_by_player.get(p["player"]) or {}
        disp = QM.display(q.get("quality"))
        diags = [d for d in (q.get("diagnostics") or []) if d.get("available")]
        detail = "<br>".join(f"{d['display_name']}: {d['display_value']}"
                             for d in diags[:4]) or "no diagnostics available"
        custom.append([DS.format_number(p["value"], p.get("unit") or unit),
                       f"{disp['glyph']} {disp['label']}", detail])

    fig = px.bar(x=labels, y=values, height=height)
    fig.update_traces(
        marker_color=[BAR_COLOURS.get(str(p.get("status")).upper(), "#57606a")
                      for p in points],
        customdata=custom,
        hovertemplate=("<b>%{x}</b><br>%{customdata[0]}<br>"
                       "Measurement quality: %{customdata[1]}<br>"
                       "%{customdata[2]}<extra></extra>"),
        text=[c[0] for c in custom], textposition="outside", cliponaxis=False)
    fig.update_layout(margin=dict(l=8, r=8, t=28, b=8), xaxis_title=None,
                      yaxis_title=DS.unit_symbol(unit) or None,
                      title=series.get("title"), showlegend=False,
                      plot_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(fig, width="stretch",
                    key=f"qbar_{series.get('card_key')}_{key_suffix}")

    for e in series.get("excluded") or []:
        st.caption(f"Not plotted (excluded, not zero): {e.get('player')} — "
                   f"{series.get('title') or series.get('card_key')} "
                   f"{str(e.get('status', '')).lower()}.")

    if comparability:
        from streamlit_app.services.comparability import comparability_models as CM
        disp = CM.display(comparability["status"])
        st.markdown(f"{disp['glyph']} **{disp['label']}**")
        for reason in comparability.get("reason") or []:
            st.caption(reason)
