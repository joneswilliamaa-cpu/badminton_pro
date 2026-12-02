"""
Report presentation: player cards, comparison tables, limitations blocks.

A metric that could not be measured is rendered as "Not available" in a quieter style
with a one-line reason. It is deliberately NOT rendered as a dash, a blank, or a zero:
a dash reads as nothing, a blank reads as an oversight, and a zero reads as a
measurement of none. The status itself is preserved and shown in Advanced Evidence.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import report_service as RS                    # noqa: E402
from streamlit_app.ui import status_badges as SB                           # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402

REPORT_CSS = """
<style>
 .rcard{border:1px solid #d8dee4;border-radius:14px;padding:16px 18px;height:100%;
        margin-bottom:12px}
 .rcard h4{margin:0;font-size:1.1rem;font-weight:700}
 .rcard .trk{color:#57606a;font-size:.75rem;font-family:ui-monospace,monospace;
             margin-bottom:10px}
 .rmetric{padding:8px 0;border-top:1px solid #eaeef2}
 .rmetric:first-of-type{border-top:none}
 .rmetric .lbl{color:#57606a;font-size:.74rem;text-transform:uppercase;
               letter-spacing:.04em}
 .rmetric .big{font-size:1.4rem;font-weight:700;font-variant-numeric:tabular-nums;
               line-height:1.25}
 .rmetric .na{font-size:1.0rem;font-weight:600;color:#8b949e}
 .rmetric .why{color:#8b949e;font-size:.72rem;font-style:italic}
 .qpill{display:inline-block;padding:3px 11px;border-radius:11px;font-size:.74rem;
        font-weight:700;color:#fff}
 .limbox{border:1px solid #d4a72c;border-left:4px solid #d4a72c;border-radius:10px;
         padding:12px 16px;background:rgba(212,167,44,.07)}
</style>
"""

QUALITY_COLOURS = {"Good": "#1a7f37", "Partial": "#9a6700", "Limited": "#bc4c00"}


def css() -> None:
    st.markdown(REPORT_CSS, unsafe_allow_html=True)


# ============================================================ player cards
def player_card(card: Dict[str, Any]) -> None:
    """One player's headline figures, large and readable."""
    q = card.get("tracking_quality") or {}
    colour = QUALITY_COLOURS.get(q.get("label"), "#57606a")
    rows = []
    for m in card["metrics"]:
        if m["available"]:
            body = f"<div class='big'>{SAFE.text(m['text'])}</div>"
        else:
            body = (f"<div class='na'>{SAFE.text(m['text'])}</div>"
                    f"<div class='why'>{SAFE.text(m['why'])}</div>")
        rows.append(f"<div class='rmetric'><div class='lbl'>{SAFE.text(m['icon'])} {SAFE.text(m['label'])}"
                    f"</div>{body}</div>")
    st.markdown(
        f"<div class='rcard'><h4>{SAFE.text(card['name'])}</h4>"
        f"<div class='trk'>{SAFE.text(card['track_id'])}</div>"
        f"<div class='rmetric'><div class='lbl'>Tracking Quality</div>"
        f"<span class='qpill' style='background:{SAFE.attr(colour)}'>{SAFE.text(q.get('label'))}</span></div>"
        + "".join(rows) +
        f"<div class='why' style='margin-top:10px'>"
        f"{SAFE.text(card['measured_count'])} of {SAFE.text(card['total_count'])} metrics measured</div>"
        f"</div>",
        unsafe_allow_html=True)


def card_grid(cards: Sequence[Dict[str, Any]], per_row: int = 3) -> None:
    for i in range(0, len(cards), per_row):
        chunk = cards[i:i + per_row]
        cols = st.columns(len(chunk))
        for col, card in zip(cols, chunk):
            with col:
                player_card(card)
    q = (cards[0].get("tracking_quality") or {}).get("rule") if cards else None
    if q:
        st.caption(f"Tracking Quality is {q}")


# ============================================================ comparison
def comparison_report(report: Dict[str, Any]) -> None:
    """Quick summary, then the table. No arrows where a side is unavailable."""
    st.markdown(f"### {report['player_a']} vs {report['player_b']}")
    st.markdown("#### Quick Summary")
    for line in report["summary"]:
        st.markdown(line)

    st.markdown("#### Comparison Table")
    header = st.columns([3, 2, 2, 2])
    header[0].markdown("**Metric**")
    header[1].markdown(f"**{report['player_a']}**")
    header[2].markdown(f"**{report['player_b']}**")
    header[3].markdown("**Comparable**")
    for row in report["rows"]:
        c = st.columns([3, 2, 2, 2])
        c[0].markdown(row["metric"])
        for col, side in ((c[1], row["a"]), (c[2], row["b"])):
            if side["available"]:
                col.markdown(f"<span class='cell'>{SAFE.text(side['text'])}</span>",
                             unsafe_allow_html=True)
            else:
                col.markdown(f"<span style='color:#8b949e'>{SAFE.text(side['text'])}</span>",
                             unsafe_allow_html=True)
        # No arrow, no highlight, no "winner" column: an arrow against an absence would
        # invent a comparison, and an arrow between two measurements would invite a
        # ranking the evidence does not support.
        c[3].markdown("Yes" if row["comparable"] else
                      f"<span style='color:#8b949e'>No</span>",
                      unsafe_allow_html=True)
    st.caption(report["verdict_reason"])


# ============================================================ limitations
def limitations_block(limits: Dict[str, Any]) -> None:
    heading = limits.get("heading", "Notes")
    items = "".join(f"<li>{SAFE.text(n)}</li>" for n in limits.get("notes", []))
    st.markdown(
        f"<div class='limbox'><b>⚠ {SAFE.text(heading)}</b>"
        f"<ul style='margin:8px 0 0 0;padding-left:20px'>{items}</ul></div>",
        unsafe_allow_html=True)


# ============================================================ chart footnote
def exclusion_note(series: Dict[str, Any]) -> None:
    """Name who was left out of a chart and why - never plot them at zero instead."""
    excluded = series.get("excluded") or []
    if not excluded:
        return
    who = ", ".join(str(e.get("player")) for e in excluded[:6])
    metric = series.get("title") or series.get("card_key")
    st.caption(f"{who} excluded from this chart because {metric} is unavailable.")


# ============================================================ match overview
def overview_tiles(tiles: Sequence[Dict[str, Any]], per_row: int = 4) -> None:
    """Match headline facts. Each tile is a value or a stated absence."""
    for i in range(0, len(tiles), per_row):
        chunk = tiles[i:i + per_row]
        cols = st.columns(len(chunk))
        for col, t in zip(cols, chunk):
            if t.get("available"):
                col.markdown(
                    f"<div class='rmetric'><div class='lbl'>{SAFE.text(t['label'])}</div>"
                    f"<div class='big'>{SAFE.text(t['text'])}</div></div>",
                    unsafe_allow_html=True)
            else:
                col.markdown(
                    f"<div class='rmetric'><div class='lbl'>{SAFE.text(t['label'])}</div>"
                    f"<div class='na'>{SAFE.text(t['text'])}</div>"
                    f"<div class='why'>{SAFE.text(t.get('why') or '')}</div></div>",
                    unsafe_allow_html=True)
