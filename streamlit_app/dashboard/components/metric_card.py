"""
The metric card: one measurement, its status, and nothing implied in between.

THE VALUE COMES FROM `display_service`, ALWAYS
    This module never formats a number itself. `DS.display_value` is the single gate that
    decides whether a cell may show a value at all, and a card that formatted its own
    would be a second opinion on that question.

AN ABSENCE IS RENDERED AS WORDS
    "Not available", greyed and smaller. Never 0, never "—", never an empty card: a dash
    reads as a rounding artefact and a zero reads as an observation.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, Optional

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import display_service as DS                  # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402
from streamlit_app.services import report_service as RS                   # noqa: E402
from streamlit_app.dashboard.components import quality_badge as QB        # noqa: E402

NOT_AVAILABLE = "Not available"


def html(label: str, value: str, icon: str = "", available: bool = True,
         status: Optional[str] = None, caption: str = "") -> str:
    badge = QB.html(status) if status else ""
    return (
        "<div class='bd-card bd-metric'>"
        f"<div class='k'>{SAFE.text(icon)} {SAFE.text(label)}</div>"
        f"<div class='v{'' if available else ' na'}'>{SAFE.text(value)}</div>"
        f"{badge}"
        + (f"<div class='c' style='margin-top:6px'>{SAFE.text(caption)}</div>" if caption else "")
        + "</div>")


def cell(label: str, cell_value: Optional[Dict[str, Any]], icon: str = "",
         column=None, caption: str = "") -> None:
    """A card for an evidence cell. The status is never omitted."""
    target = column or st
    available = DS.is_showable(cell_value)
    value = DS.display_value(cell_value) if available else NOT_AVAILABLE
    status = (cell_value or {}).get("evidence_status") or "NOT_MEASURED"
    target.markdown(html(label, value, icon, available, status, caption),
                    unsafe_allow_html=True)


def metric(card_key: str, bundle: Dict[str, Any], icon: str = "", column=None) -> None:
    """A card addressed by metric name, using the public display name."""
    # owner decision 1d (N4): distance and speed carry the experimental label on every tile
    from streamlit_app.services import movement_reliability as MR
    caption = ("\u26a0 " + MR.LABEL + ": tracking noise is known to inflate this value."
               if MR.is_experimental(card_key) else "")
    cell(RS.display_name(card_key), (bundle.get("cells") or {}).get(card_key),
         icon, column, caption)


def fact(label: str, value: Optional[str], icon: str = "", column=None,
         caption: str = "") -> None:
    """
    A headline that is not an evidence cell: a filename, a count of tracks, a duration.

    It carries no status badge because there is no measurement behind it to qualify —
    and `value=None` still renders as "Not available" rather than as a blank or a zero.
    """
    target = column or st
    available = value is not None and str(value) != ""
    target.markdown(
        html(label, str(value) if available else NOT_AVAILABLE, icon, available,
             None, caption),
        unsafe_allow_html=True)


def row(items, per_row: int = 4) -> None:
    """
    A responsive row of cards.

    Streamlit collapses columns to a single column on narrow viewports, so the mobile
    layout of the brief falls out of the same call.
    """
    items = list(items)
    for start in range(0, len(items), per_row):
        chunk = items[start:start + per_row]
        columns = st.columns(len(chunk))
        for column, item in zip(columns, chunk):
            column.markdown(item, unsafe_allow_html=True)
