"""
The head-to-head comparison card.

EVERY NUMBER AND EVERY SENTENCE COMES FROM `report_service.comparison`
    This module chooses bar widths and nothing else. It does not subtract, round, rank or
    phrase — the deterministic engine already did, in language that states a measurement
    difference and refuses to state a better player.

A MISSING SIDE HAS NO BAR
    Not a zero-width one. A bar of length zero and a measurement of zero are visually
    identical, and one of them is a claim about how little somebody moved.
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

from streamlit_app.services import comparability as CP                    # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402
from streamlit_app.dashboard.components import insight_card as IN         # noqa: E402
from streamlit_app.dashboard.components import quality_badge as QB        # noqa: E402


def versus(label_a: str, avatar_a: str, desc_a: str,
           label_b: str, avatar_b: str, desc_b: str) -> None:
    """The A · VS · B header."""
    left, middle, right = st.columns([4, 1, 4])
    left.markdown(
        f"<div class='bd-card bd-vs'><div class='avatar'>{SAFE.text(avatar_a)}</div>"
        f"<div class='who'>{SAFE.text(label_a)}</div><div class='desc'>{SAFE.text(desc_a)}</div></div>",
        unsafe_allow_html=True)
    middle.markdown("<div class='bd-vs-mark'>VS</div>", unsafe_allow_html=True)
    right.markdown(
        f"<div class='bd-card bd-vs'><div class='avatar'>{SAFE.text(avatar_b)}</div>"
        f"<div class='who'>{SAFE.text(label_b)}</div><div class='desc'>{SAFE.text(desc_b)}</div></div>",
        unsafe_allow_html=True)


def _bar(name: str, side: Dict[str, Any], scale: Optional[float],
         css: str) -> str:
    """One labelled bar, or a spoken absence when there is no value to draw."""
    if not side.get("available") or side.get("raw_value") is None:
        return (f"<div class='bd-bar-row'><div class='lbl'><span>{SAFE.text(name)}</span></div>"
                f"<div class='bd-bar-none'>Not available — "
                f"{QB.describe(side.get('status'))['label'].lower()}, "
                f"so no bar is drawn.</div></div>")
    width = 0.0
    if scale:
        # Bar length only. The number printed beside it is the service's own display
        # value, so the drawing can never disagree with the measurement.
        width = max(2.0, min(100.0, 100.0 * float(side["raw_value"]) / scale))
    return (
        f"<div class='bd-bar-row'><div class='lbl'><span>{SAFE.text(name)}</span>"
        f"<b>{SAFE.text(side.get('display_value'))}</b></div>"
        f"<div class='bd-bar-track'><div class='bd-bar-fill {SAFE.css(css)}' "
        f"style='width:{width:.1f}%'></div></div></div>")


def metric_block(row: Dict[str, Any], label_a: str, label_b: str,
                 comparability: Optional[Dict[str, Any]] = None) -> None:
    """One metric: two bars, the measured difference, and how comparable it is."""
    a, b = row.get("a") or {}, row.get("b") or {}
    values = [float(side["raw_value"]) for side in (a, b)
              if side.get("available") and side.get("raw_value") is not None]
    scale = max(values) if values else None

    st.markdown(f"<div class='bd-section'>{SAFE.text(row.get('metric'))}</div>",
                unsafe_allow_html=True)
    st.markdown(
        "<div class='bd-card'>"
        + _bar(label_a, a, scale, "")
        + _bar(label_b, b, scale, "b")
        + "</div>", unsafe_allow_html=True)

    footer = st.columns([3, 2])
    if row.get("case") == "BOTH_MEASURED" and row.get("difference_display"):
        footer[0].markdown(
            f"<span class='bd-note'>Measured difference: "
            f"<b>{SAFE.text(row['difference_display'])}</b></span>", unsafe_allow_html=True)
    else:
        footer[0].markdown(
            "<span class='bd-note'>A complete comparison could not be made for this "
            "metric.</span>", unsafe_allow_html=True)
    if comparability:
        shown = CP.display(comparability.get("status"))
        footer[1].markdown(
            f"<span class='bd-badge none' title='{SAFE.attr(shown['meaning'])}'>"
            f"{SAFE.text(shown['glyph'])} {SAFE.text(shown['label'])}</span>", unsafe_allow_html=True)


def observation(report: Dict[str, Any], sentences: Sequence[str]) -> None:
    """
    The coach's reading of the comparison.

    The sentences are the deterministic engine's own. Their phrasing is what keeps this
    screen from ranking two people, so it is passed through untouched.
    """
    IN.render("Coach observation", "⚖️ Measured difference", sentences,
              footnote="Describes measured values only. It does not rank the players.")


def availability_note(report: Dict[str, Any]) -> None:
    note = (report.get("availability") or {}).get("sentence")
    if note:
        st.markdown(f"<span class='bd-note'>{SAFE.text(note)}</span>", unsafe_allow_html=True)
