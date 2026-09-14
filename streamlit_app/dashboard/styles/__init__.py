"""
The stylesheet loader.

The CSS lives in .css files rather than in Python string literals so that a designer can
read it, and so a stray f-string brace cannot silently break a rule. It is injected once
per script run, in a fixed order: tokens, then cards, then the responsive overrides.
"""
from __future__ import annotations

import io
import os

import streamlit as st

HERE = os.path.dirname(os.path.abspath(__file__))
SHEETS = ("dashboard.css", "cards.css", "responsive.css")


def read_all() -> str:
    """The three stylesheets concatenated in cascade order."""
    parts = []
    for name in SHEETS:
        with io.open(os.path.join(HERE, name), encoding="utf-8") as handle:
            parts.append(f"/* ---- {name} ---- */\n" + handle.read())
    return "\n\n".join(parts)


def inject() -> None:
    st.markdown("<style>\n" + read_all() + "\n</style>", unsafe_allow_html=True)
