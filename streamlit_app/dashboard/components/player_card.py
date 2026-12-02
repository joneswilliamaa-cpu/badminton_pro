"""
The player card: who the track is, what was measured for it, and how much of that exists.

THE DESCRIPTOR IS BORROWED, NEVER BUILT
    The colour glyph and the name come from `player_reference.label_index`, which only
    uses a colour when exactly one track in the video wears it. This module therefore
    cannot invent a description that fits two people — it has no code path that could.

THE AVAILABILITY CHIP COUNTS STATUSES, IT DOES NOT GRADE THEM
    "3 of 4 measured" is a count of what exists. It is not a quality score, and the words
    on it are chosen so it cannot be read as one.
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
from streamlit_app.services import output_safety as SAFE                # noqa: E402
from streamlit_app.services import player_reference as PR                 # noqa: E402
from streamlit_app.services import report_service as RS                   # noqa: E402
from streamlit_app.services import visual_descriptor as VD                # noqa: E402
from streamlit_app.dashboard.components import quality_badge as QB        # noqa: E402

PRIMARY = "movement_distance"
SECONDARY = ("average_speed", "maximum_speed", "court_coverage")
ICONS = {"average_speed": "📈", "maximum_speed": "⚡", "court_coverage": "🗺"}

NEUTRAL_AVATAR = "👤"


def track_of(bundle: Dict[str, Any]) -> str:
    return (bundle.get("name") or {}).get("track_id")


def avatar(track: str, index: Optional[Dict[str, Any]]) -> str:
    """
    The colour dot, when the colour is a legitimate reference for this track.

    `label_index` leaves `glyph` empty whenever the colour is shared, unmeasured or
    unscoped, so an ambiguous track falls back to a neutral figure rather than to one of
    the two colours it might be.
    """
    entry = ((index or {}).get("by_track") or {}).get(str(track)) or {}
    return entry.get("glyph") or NEUTRAL_AVATAR


def descriptor(track: str, index: Optional[Dict[str, Any]],
               position: Optional[Dict[str, Any]] = None) -> str:
    """"Yellow Shirt · Back Court", dropping any part that was not measured."""
    entry = ((index or {}).get("by_track") or {}).get(str(track)) or {}
    parts = []
    if entry.get("source") == "APPEARANCE" and entry.get("color"):
        parts.append(f"{str(entry['color']).title()} Shirt")
    for axis in ("side", "depth"):
        name = ((position or {}).get(axis) or {}).get("position")
        if name in VD.POSITION_LABEL:
            parts.append(VD.POSITION_LABEL[name])
    if not parts:
        parts.append("Court position not available")
    return " · ".join(parts)


def availability(bundle: Dict[str, Any],
                 card_keys: Sequence[str] = (PRIMARY,) + SECONDARY) -> Dict[str, Any]:
    """How many of the displayed metrics carry a value. A count, not a grade."""
    cells = bundle.get("cells") or {}
    have = [k for k in card_keys if DS.is_showable(cells.get(k))]
    total = len(card_keys)
    if len(have) == total:
        return {"tier": "MEASURED", "glyph": "🟢", "label": "Measured",
                "css": "ok", "have": len(have), "total": total}
    if have:
        return {"tier": "PARTIAL", "glyph": "🟡", "label": "Limited",
                "css": "diag", "have": len(have), "total": total}
    return {"tier": "NONE", "glyph": "⚪", "label": "Not available",
            "css": "none", "have": 0, "total": total}


def _value(cells, key):
    cell = cells.get(key)
    if DS.is_showable(cell):
        return DS.display_value(cell), True
    return "Not available", False


def html(bundle: Dict[str, Any], index: Optional[Dict[str, Any]] = None,
         position: Optional[Dict[str, Any]] = None,
         name: Optional[str] = None) -> str:
    """
    One card. `name` is the resolved display name; the card never resolves one itself,
    so it cannot disagree with the selector or the chart beside it.
    """
    track = track_of(bundle)
    cells = bundle.get("cells") or {}
    name = name or PR.chart_label(track, index)
    have = availability(bundle)

    primary_text, primary_ok = _value(cells, PRIMARY)
    rows = []
    for key in SECONDARY:
        text, ok = _value(cells, key)
        rows.append(
            f"<div class='sec'><span class='lbl'>{ICONS.get(key, '')} "
            f"{SAFE.text(RS.display_name(key))}</span>"
            f"<span class='val{'' if ok else ' na'}'>{SAFE.text(text)}</span></div>")

    return (
        "<div class='bd-card bd-player'>"
        f"<div class='top'><div class='avatar'>{SAFE.text(avatar(track, index))}</div>"
        f"<div><div class='who'>{SAFE.text(name)}</div>"
        f"<div class='desc'>{SAFE.text(descriptor(track, index, position))}</div></div></div>"
        f"<div class='primary-k' style='margin-top:14px'>"
        f"{SAFE.text(RS.display_name(PRIMARY))}</div>"
        f"<div class='primary{'' if primary_ok else ' na'}'>{SAFE.text(primary_text)}</div>"
        f"<span class='bd-badge {have['css']}' title='{have['have']} of {have['total']} "
        f"displayed metrics carry a value'>{have['glyph']} {have['label']} "
        f"· {have['have']}/{have['total']}</span>"
        "<div class='rule'></div>"
        + "".join(rows) +
        "</div>")


def render(bundle: Dict[str, Any], index: Optional[Dict[str, Any]] = None,
           position: Optional[Dict[str, Any]] = None,
           on_open=None, key: str = "", name: Optional[str] = None) -> None:
    """One card, optionally with the button that opens the player's own dashboard."""
    st.markdown(html(bundle, index, position, name), unsafe_allow_html=True)
    if on_open is not None:
        if st.button("View Player Analysis →", key=f"open_{key}", width="stretch"):
            on_open(track_of(bundle))


def select_card(bundle: Dict[str, Any], index: Optional[Dict[str, Any]] = None,
                position: Optional[Dict[str, Any]] = None,
                name: Optional[str] = None) -> str:
    """
    The compact card used inside a chooser: identity, court, and the primary metric.

    Deliberately has no button of its own — the caller owns the choice, so this module
    can never be the thing that selects a player.
    """
    track = track_of(bundle)
    cells = bundle.get("cells") or {}
    text, ok = _value(cells, PRIMARY)
    status = (cells.get(PRIMARY) or {}).get("evidence_status")
    return (
        "<div class='bd-card' style='padding:14px 15px'>"
        f"<div style='font-weight:700;color:var(--ink)'>{avatar(track, index)} "
        f"{SAFE.text(name or PR.chart_label(track, index))}</div>"
        f"<div class='bd-dim' style='margin:2px 0 8px'>📍 "
        f"{SAFE.text(descriptor(track, index, position))}</div>"
        f"<div class='bd-note'>{SAFE.text(RS.display_name(PRIMARY))}: "
        f"<b style=\"color:var(--ink)\">{SAFE.text(text)}</b></div>"
        + (QB.html(status) if not ok else "") +
        "</div>")
