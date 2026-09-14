"""
The badminton court: geometry, background, lines, and the density drawn on it.

ONE SOURCE OF GEOMETRY
    The court's width and length are imported from the analytics component that produced
    the coordinates being plotted, not restated here. A chart that declared its own 6.10
    and 13.40 would keep drawing a court after the pipeline changed its mapping, and the
    positions would land in the wrong places on a picture that still looked right.

    The line positions the sport defines — singles width, the short service line's
    distance from the net, the doubles long service line's distance from the baseline —
    are constants of badminton, declared once here and derived from, never duplicated.

THE VIEW IS THE COURT, ALWAYS
    The axes are pinned to the full court whatever the observations cover. A view cropped
    to the samples makes four positions in one corner look like a court-wide spread, and
    nothing on the chart says the scale changed.

WHAT AN EMPTY REGION MEANS
    Nothing was observed there. Not that the player avoided it. There is no smoothing, no
    density floor and no interpolation anywhere in this module, so a sparse heatmap looks
    sparse.

POSITIONS OUTSIDE THE COURT ARE COUNTED, NOT MOVED
    Real tracked positions land outside the court rectangle when the homography is
    imperfect. Pinning the view to the court necessarily leaves them out of the picture,
    so `split_on_court` counts them and the caller states the count. Clamping them onto
    the boundary would invent a position the tracker never reported.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import visual_descriptor as VD               # noqa: E402

MODULE_VERSION = "badminton_court/1"

# Imported, not declared: the same numbers the analytics used to map these coordinates.
COURT_WIDTH = float(VD.COURT_WIDTH_M)
COURT_LENGTH = float(VD.COURT_LENGTH_M)

# Official badminton dimensions. These describe the sport, not this pipeline.
SINGLES_WIDTH = 5.18
SHORT_SERVICE_FROM_NET = 1.98
DOUBLES_LONG_SERVICE_FROM_BASELINE = 0.76

# Everything else is derived, so one change to the court cannot leave a stale line.
NET_Y = COURT_LENGTH / 2.0
SIDE_ALLEY = (COURT_WIDTH - SINGLES_WIDTH) / 2.0
CENTRE_X = COURT_WIDTH / 2.0
SHORT_SERVICE_NEAR = NET_Y - SHORT_SERVICE_FROM_NET
SHORT_SERVICE_FAR = NET_Y + SHORT_SERVICE_FROM_NET
LONG_SERVICE_NEAR = DOUBLES_LONG_SERVICE_FROM_BASELINE
LONG_SERVICE_FAR = COURT_LENGTH - DOUBLES_LONG_SERVICE_FROM_BASELINE

BIN_SIZE = 0.25

# Where the width and length above came from, for the record.
GEOMETRY_SOURCE = "src.components.player_performance (COURT_WIDTH_M, COURT_LENGTH_M)"

# The dashboard palette. Empty bins are fully transparent so the court shows through
# them: a white block over the court would read as a measurement of zero there.
COURT_FILL = "#eef2f7"
COURT_EDGE = "#cbd5e1"
LINE_COLOUR = "#94a3b8"
NET_COLOUR = "#334155"
DENSITY_SCALE = [
    [0.00, "rgba(22, 163, 74, 0.00)"],
    [0.12, "rgba(22, 163, 74, 0.22)"],
    [0.40, "rgba(22, 163, 74, 0.48)"],
    [0.70, "rgba(21, 128, 61, 0.74)"],
    [1.00, "rgba(20, 83, 45, 0.93)"],
]

COLORBAR_TITLE = "Tracked<br>positions"
HOVER = ("Court position<br>Width: %{x:.2f} m<br>Length: %{y:.2f} m<br>"
         "Observed samples: %{z}<extra></extra>")

EMPTY_MESSAGE = "No valid court positions are available for this selection."
EMPTY_DETAIL = ("A court heatmap needs tracked positions on a valid detected court. "
                "This is an absence of position data, not a measurement of zero.")
DENSITY_CAPTION = ("Darker areas show where more tracked positions were observed. "
                   "Empty areas indicate no tracked positions were recorded in those "
                   "locations.")


def _go():
    try:
        import plotly.graph_objects as go
        return go
    except Exception:                                                     # noqa: BLE001
        return None


def get_court_geometry() -> Dict[str, Any]:
    """Every dimension and line position, in one dictionary."""
    return {
        "module_version": MODULE_VERSION,
        "width": COURT_WIDTH,
        "length": COURT_LENGTH,
        "singles_width": SINGLES_WIDTH,
        "net_y": NET_Y,
        "side_alley": SIDE_ALLEY,
        "centre_x": CENTRE_X,
        "short_service_near": SHORT_SERVICE_NEAR,
        "short_service_far": SHORT_SERVICE_FAR,
        "long_service_near": LONG_SERVICE_NEAR,
        "long_service_far": LONG_SERVICE_FAR,
        "singles_left": SIDE_ALLEY,
        "singles_right": COURT_WIDTH - SIDE_ALLEY,
        "x_range": (0.0, COURT_WIDTH),
        "y_range": (0.0, COURT_LENGTH),
        # Named, not read from `visual_descriptor`: it publishes this string per
        # description rather than as a module attribute, and a `hasattr` dance here
        # would be an attribute reference that no module defines.
        "geometry_source": GEOMETRY_SOURCE,
    }


def on_court(point: Dict[str, Any]) -> bool:
    x, y = point.get("x"), point.get("y")
    if x is None or y is None:
        return False
    return 0.0 <= float(x) <= COURT_WIDTH and 0.0 <= float(y) <= COURT_LENGTH


def split_on_court(points: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Which tracked positions fall inside the court rectangle, and which do not.

    Positions outside it are real measurements from an imperfect homography. They are
    reported as a count so the picture is not quietly missing some of its samples, and
    they are never moved onto the boundary.
    """
    inside, outside = [], []
    for point in points or []:
        (inside if on_court(point) else outside).append(point)
    return {"inside": inside, "outside": outside,
            "total": len(points or []), "off_court": len(outside)}


def off_court_note(split: Dict[str, Any]) -> Optional[str]:
    count = split.get("off_court") or 0
    if not count:
        return None
    return (f"{count} of {split['total']} tracked positions fall outside the court "
            f"rectangle and are not plotted. They are left where the tracker reported "
            f"them rather than moved onto the court.")


# ==================================================== layer 1: the background
def draw_court_background(fig) -> None:
    """The playing surface, beneath everything, so the court is visible when empty."""
    fig.add_shape(type="rect", x0=0, y0=0, x1=COURT_WIDTH, y1=COURT_LENGTH,
                  fillcolor=COURT_FILL, line=dict(color=COURT_EDGE, width=1),
                  layer="below")


# ==================================================== layer 3: the court lines
def _line(fig, x0, y0, x1, y1, width=1.4, colour=LINE_COLOUR, dash=None) -> None:
    fig.add_shape(type="line", x0=x0, y0=y0, x1=x1, y1=y1,
                  line=dict(color=colour, width=width, dash=dash), layer="above")


def draw_badminton_court(fig) -> None:
    """
    Draw badminton court geometry onto an existing Plotly figure.

    This function must not calculate analytics. It renders court geometry only, above
    the density, so the net and the service lines can never be hidden by it.
    """
    geometry = get_court_geometry()

    # Outer boundary: baselines and doubles sidelines.
    fig.add_shape(type="rect", x0=0, y0=0, x1=COURT_WIDTH, y1=COURT_LENGTH,
                  line=dict(color=LINE_COLOUR, width=2), fillcolor="rgba(0,0,0,0)",
                  layer="above")

    # Singles sidelines.
    _line(fig, geometry["singles_left"], 0, geometry["singles_left"], COURT_LENGTH)
    _line(fig, geometry["singles_right"], 0, geometry["singles_right"], COURT_LENGTH)

    # Short service lines, one each side of the net.
    _line(fig, 0, SHORT_SERVICE_NEAR, COURT_WIDTH, SHORT_SERVICE_NEAR)
    _line(fig, 0, SHORT_SERVICE_FAR, COURT_WIDTH, SHORT_SERVICE_FAR)

    # Doubles long service lines, inset from each baseline.
    _line(fig, 0, LONG_SERVICE_NEAR, COURT_WIDTH, LONG_SERVICE_NEAR, dash="dot")
    _line(fig, 0, LONG_SERVICE_FAR, COURT_WIDTH, LONG_SERVICE_FAR, dash="dot")

    # Centre lines, from each short service line to its baseline.
    _line(fig, CENTRE_X, 0, CENTRE_X, SHORT_SERVICE_NEAR)
    _line(fig, CENTRE_X, SHORT_SERVICE_FAR, CENTRE_X, COURT_LENGTH)

    # The net, drawn last and heaviest so it reads as the divide it is.
    _line(fig, 0, NET_Y, COURT_WIDTH, NET_Y, width=3.4, colour=NET_COLOUR)
    fig.add_annotation(x=CENTRE_X, y=NET_Y, text="NET", showarrow=False,
                       font=dict(size=10, color="#f8fafc"), bgcolor=NET_COLOUR,
                       borderpad=3, opacity=0.95)


def apply_court_axes(fig, height: int = 460) -> None:
    """
    Pin the view to the whole court, at the court's real proportions.

    `scaleanchor`/`scaleratio` keep one metre across equal to one metre along, so the
    court is never stretched into a square by a wide container.
    """
    fig.update_xaxes(range=[0, COURT_WIDTH], visible=False, fixedrange=True,
                     constrain="domain")
    fig.update_yaxes(range=[0, COURT_LENGTH], visible=False, fixedrange=True,
                     scaleanchor="x", scaleratio=1, constrain="domain")
    fig.update_layout(
        height=height, margin=dict(l=6, r=6, t=34, b=6),
        plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#334155", size=12), showlegend=False)


# ==================================================== layer 2: the density
def add_court_heatmap(fig, positions: Sequence[Dict[str, Any]],
                      court_width: float = COURT_WIDTH,
                      court_length: float = COURT_LENGTH,
                      bin_size: float = BIN_SIZE) -> None:
    """
    The observed density, binned over the whole court.

    The bins start and end at the court boundaries rather than at the extremes of the
    data, so two videos of the same court produce comparable pictures and a player who
    stayed in one corner does not fill the frame.
    """
    go = _go()
    if go is None or not positions:
        return
    fig.add_trace(go.Histogram2d(
        x=[p["x"] for p in positions], y=[p["y"] for p in positions],
        xbins=dict(start=0.0, end=court_width, size=bin_size),
        ybins=dict(start=0.0, end=court_length, size=bin_size),
        autobinx=False, autobiny=False,
        colorscale=DENSITY_SCALE, zmin=0,
        hovertemplate=HOVER,
        colorbar=dict(title=dict(text=COLORBAR_TITLE, font=dict(size=11)),
                      thickness=12, len=0.6, outlinewidth=0)))


# ==================================================== layer 4: optional markers
def add_position_points(fig, positions: Sequence[Dict[str, Any]],
                        by_player: bool = False,
                        names: Optional[Dict[str, str]] = None) -> None:
    """
    The raw tracked positions, faintly, beneath the court lines.

    Optional by design: the density is the primary reading, and dense markers would
    obscure the very sparseness the heatmap is there to show.
    """
    go = _go()
    if go is None or not positions:
        return
    if not by_player:
        fig.add_trace(go.Scatter(
            x=[p["x"] for p in positions], y=[p["y"] for p in positions],
            mode="markers", marker=dict(size=4, color="#0f172a", opacity=0.22),
            hoverinfo="skip", showlegend=False))
        return
    for player in sorted({str(p.get("player")) for p in positions}):
        rows = [p for p in positions if str(p.get("player")) == player]
        # The legend and the hover carry the DISPLAY name. `court_points` labels its
        # points with the report service's own name, which is a technical label.
        shown = (names or {}).get(player, player)
        fig.add_trace(go.Scatter(
            x=[p["x"] for p in rows], y=[p["y"] for p in rows],
            mode="markers", name=shown, marker=dict(size=6, opacity=0.75),
            hovertemplate=(f"{shown}<br>Width: %{{x:.2f}} m<br>"
                           f"Length: %{{y:.2f}} m<extra></extra>")))


# ==================================================== the figures
def create_court_heatmap(positions: Sequence[Dict[str, Any]],
                         title: str = "Court Movement Heatmap",
                         player_label: Optional[str] = None,
                         height: int = 460,
                         show_points: bool = False):
    """
    A court with the observed density on it, in the layer order the design requires:
    background, density, court lines, optional markers.

    Returns None when plotly is unavailable, so the caller can say so rather than crash.
    """
    go = _go()
    if go is None:
        return None
    figure = go.Figure()
    draw_court_background(figure)
    add_court_heatmap(figure, positions)
    draw_badminton_court(figure)
    if show_points:
        add_position_points(figure, positions)
    apply_court_axes(figure, height)
    figure.update_layout(title=dict(text=chart_title(title, player_label),
                                    font=dict(size=14)))
    return figure


def create_court_scatter(positions: Sequence[Dict[str, Any]],
                         title: str = "Court Positions by Player",
                         player_label: Optional[str] = None,
                         height: int = 460,
                         names: Optional[Dict[str, str]] = None):
    """The same court, with one colour per player instead of a density."""
    go = _go()
    if go is None:
        return None
    figure = go.Figure()
    draw_court_background(figure)
    add_position_points(figure, positions, by_player=True, names=names)
    draw_badminton_court(figure)
    apply_court_axes(figure, height)
    # The legend needs its own band above the court: at y=1.02 it lands on top of the
    # title, and two overlapping strings are harder to read than either alone.
    figure.update_layout(
        title=dict(text=chart_title(title, player_label), font=dict(size=14),
                   y=0.98, yanchor="top"),
        margin=dict(l=6, r=6, t=78, b=6),
        showlegend=True,
        legend=dict(orientation="h", yanchor="top", y=1.0, x=0, title_text=""))
    return figure


def chart_title(title: str, player_label: Optional[str] = None) -> str:
    """"Yellow Shirt Player — Court Movement Heatmap", or the plain title."""
    label = (player_label or "").strip()
    return f"{label} — {title}" if label else title
