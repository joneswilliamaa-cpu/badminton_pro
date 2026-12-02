"""
The reader-facing status badge.

WHAT THIS MODULE IS AND IS NOT
    It is a PRESENTATION MAP over `status_badges`' vocabulary: nineteen internal statuses
    grouped into the five distinctions a coach actually needs. It is not a reclassifier.
    Every tier is the same strength as or weaker than the status it renders, the exact
    status is always carried in the tooltip, and no mapping can turn an absence into a
    measurement.

WHY GROUPING AT ALL
    NOT_MEASURED, UNAVAILABLE, DATA_UNAVAILABLE and DISABLED all mean "there is no number
    here" to a reader. Showing four words for one idea trains people to ignore all four,
    and the one that matters goes unread with them.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.ui import status_badges as SB                          # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402

# tier -> (glyph, label, css class, what it means to a reader)
TIERS = {
    "VALIDATED": ("🔵", "Validated", "info",
                  "Checked against independent human ground truth."),
    "MEASURED": ("🟢", "Measured", "ok",
                 "Computed from the video analysis."),
    "DIAGNOSTIC": ("🟡", "Diagnostic", "diag",
                   "Available but not independently validated."),
    "AMBIGUOUS": ("🟠", "Ambiguous", "diag",
                  "The footage does not settle this."),
    "MISSING": ("⚪", "Missing", "none",
                "The expected measurement was not produced."),
    "UNAVAILABLE": ("⚪", "Not available", "none",
                    "The current pipeline does not measure this."),
    "REFUSED": ("🔴", "Refused", "none",
                "A guard refused this, or the operation could not run."),
}

# Every status the badge vocabulary defines, and the tier it displays as. A status with
# no entry falls through to UNAVAILABLE, which is the weakest claim available — an
# unrecognised status must never be shown as a measurement.
TIER_OF = {
    "VALIDATED": "VALIDATED",
    "MEASURED": "MEASURED",
    "ENABLED": "DIAGNOSTIC",
    "CANDIDATE": "DIAGNOSTIC",
    "HIGH_EVIDENCE": "DIAGNOSTIC",
    "NOT_VALIDATED": "DIAGNOSTIC",
    "NOT_PROMOTED": "DIAGNOSTIC",
    "AMBIGUOUS": "AMBIGUOUS",
    "MISSING": "MISSING",
    "NOT_RUN": "MISSING",
    "UNAVAILABLE": "UNAVAILABLE",
    "NOT_MEASURED": "UNAVAILABLE",
    "NOT_COMPARABLE": "UNAVAILABLE",
    "DATA_UNAVAILABLE": "UNAVAILABLE",
    "DISABLED": "UNAVAILABLE",
    "REJECTED": "REFUSED",
    "REFUSED": "REFUSED",
    "BLOCKED": "REFUSED",
    "MODEL_ABSENT": "REFUSED",
}

FALLBACK = "UNAVAILABLE"


def tier(status) -> str:
    return TIER_OF.get(str(status or "").upper(), FALLBACK)


def describe(status) -> dict:
    """Glyph, label, css class, reader meaning, and the exact status behind it."""
    name = tier(status)
    glyph, label, css, meaning = TIERS[name]
    return {"tier": name, "glyph": glyph, "label": label, "css": css,
            "meaning": meaning, "status": str(status or "NOT_MEASURED").upper(),
            "internal_meaning": SB.meaning(status)}


def html(status, show_label: bool = True) -> str:
    """An inline badge. The exact status is the tooltip, so nothing is hidden."""
    shown = describe(status)
    title = f"{shown['status']} — {shown['internal_meaning'] or shown['meaning']}"
    text = shown["label"] if show_label else ""
    return (f"<span class='bd-badge {SAFE.css(shown['css'])}' title='{SAFE.attr(title)}'>"
            f"{SAFE.text(shown['glyph'])}{(' ' + SAFE.text(text)) if text else ''}</span>")


def render(status, show_label: bool = True) -> None:
    st.markdown(html(status, show_label), unsafe_allow_html=True)


def legend() -> None:
    """The four words a reader needs, with what each one promises."""
    for name in ("MEASURED", "DIAGNOSTIC", "MISSING", "UNAVAILABLE"):
        glyph, label, _css, meaning = TIERS[name]
        row = st.columns([1, 4])
        row[0].markdown(f"{glyph} **{label}**")
        row[1].markdown(f"<span class='bd-note'>{SAFE.text(meaning)}</span>",
                        unsafe_allow_html=True)
