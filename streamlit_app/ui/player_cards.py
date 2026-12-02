"""
Player metric cards and identity cards.

Every card renders through `evidence_service.render_value()`. There is no path in this
module that formats a number itself, which is what stops an UNAVAILABLE metric appearing
as a tidy zero in a grid of otherwise real figures.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, Optional, Sequence

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import evidence_service as EV                 # noqa: E402
from streamlit_app.ui import status_badges as SB                          # noqa: E402
from streamlit_app.ui import tables as TB                                 # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402


def name_header(bundle: Dict[str, Any]) -> None:
    """The player's resolved name, and where the name came from."""
    name = bundle.get("name") or {}
    st.markdown(
        f"### {SAFE.text(SAFE.md(name.get('display')))} &nbsp;"
        f"<span class='muted'>track {SAFE.text(name.get('track_id'))}</span>",
        unsafe_allow_html=True)
    if name.get("source") == "TRACK_ID":
        st.caption(name.get("why_not_a_player_number")
                   or "no jersey number was read for this track.")
    elif name.get("source") == "JERSEY_NUMBER":
        st.caption(f"name resolved from a MEASURED jersey number "
                   f"(`{name.get('evidence_id')}`).")


def metric_cards(bundle: Dict[str, Any], per_row: int = 4,
                 keys: Optional[Sequence[str]] = None) -> None:
    """
    Every card metric, each with its value, unit and status.

    A card whose status forbids a value shows the STATUS. It is deliberately not blank and
    deliberately not zero: a blank reads as nothing and a zero reads as none, and the
    truth in both cases is "not observed".
    """
    cells = bundle.get("cells") or {}
    order = list(keys) if keys else list(cells)
    items = [cells[k] for k in order if k in cells]
    if not items:
        st.caption("No metrics for this player.")
        return
    for i in range(0, len(items), per_row):
        chunk = items[i:i + per_row]
        cols = st.columns(len(chunk))
        for col, c in zip(cols, chunk):
            col.metric(c.get("label") or c.get("metric_name"),
                       EV.render_value(c.get("value"), c.get("evidence_status"),
                                       c.get("unit")))
            col.markdown(SB.badge(c.get("evidence_status")), unsafe_allow_html=True)


def evidence_rows(bundle: Dict[str, Any]) -> None:
    """The same cells as an auditable table: value, status, source and evidence id."""
    cells = list((bundle.get("cells") or {}).values())
    if not cells:
        st.caption("No evidence for this player.")
        return
    TB.html_table(
        ["Metric", "Value", "Status", "Evidence ID"],
        [[c.get("label") or c.get("metric_name"),
          f'<span class="cell">'
          f'{EV.render_value(c.get("value"), c.get("evidence_status"), c.get("unit"))}'
          f'</span>',
          SB.badge(c.get("evidence_status")),
          f'<span class="muted">{c.get("evidence_id")}</span>'] for c in cells])


def identity_card(identity_record: Optional[Dict[str, Any]]) -> None:
    """Jersey number and garment colours, each with its own independent status."""
    if not identity_record:
        st.caption("No identity or appearance evidence for this track. The identity "
                   "subsystem is disabled by default and must be enabled for a run.")
        return
    attrs = identity_record.get("attributes") or {}
    st.markdown(f"**Identity** {SB.badge(identity_record.get('identity_status'))}",
                unsafe_allow_html=True)
    cols = st.columns(4)
    for col, key, label in zip(cols,
                               ("jersey_number", "shirt_color", "shorts_color",
                                "shoe_color"),
                               ("Jersey Number", "Shirt", "Shorts", "Shoes")):
        a = attrs.get(key) or {}
        col.metric(label, EV.render_value(a.get("value"), a.get("status")))
        col.markdown(SB.badge(a.get("status")), unsafe_allow_html=True)
        if a.get("candidates"):
            col.caption(f"candidates: {a['candidates']}")
    TB.html_table(
        ["Attribute", "Value", "Status", "Frames", "Evidence ID"],
        [[k,
          f'<span class="cell">{EV.render_value(a.get("value"), a.get("status"))}</span>',
          SB.badge(a.get("status")),
          f'<span class="muted">{a.get("source_frame_range")}</span>',
          f'<span class="muted">{a.get("evidence_id")}</span>']
         for k, a in attrs.items()])


def quality_note(bundle: Dict[str, Any]) -> None:
    """Surface the impossible-speed artefact rather than letting it read as athleticism."""
    over = bundle.get("impossible_speed_samples")
    if not over:
        return
    peak = (bundle.get("cells") or {}).get("maximum_speed") or {}
    st.warning(
        f"**{over} speed sample(s) exceed the 12.42 m/s human sprint record**"
        + (f" (peak {peak.get('value')} m/s)." if peak.get("value") else ".")
        + " These are tracking or homography artefacts, not athletic performance. They "
          "are shown rather than filtered, because a filter chosen to remove a known bad "
          "case is fitted to it.")


def comparison_table(comparison: Dict[str, Any]) -> None:
    """
    Two players side by side, stating what was measured and greater.

    There is no verdict column, and no code path that could populate one.
    """
    rows = []
    for r in comparison.get("rows", []):
        a, b = r.get("a") or {}, r.get("b") or {}
        rows.append([
            r["metric"],
            f'<span class="cell">'
            f'{EV.render_value(a.get("value"), a.get("evidence_status"), a.get("unit"))}'
            f'</span>',
            f'<span class="cell">'
            f'{EV.render_value(b.get("value"), b.get("evidence_status"), b.get("unit"))}'
            f'</span>',
            (f'<span class="cell">{r["difference"]}</span>'
             if r["comparison"] == "COMPARABLE" else SB.badge(r["comparison"])),
            f'<span class="muted">{r.get("statement") or r.get("reason", "")}</span>'])
    TB.html_table([comparison.get("player_a", "A") + " vs " +
                   comparison.get("player_b", "B"),
                   comparison.get("player_a", "A"), comparison.get("player_b", "B"),
                   "Difference", "Statement"], rows)
