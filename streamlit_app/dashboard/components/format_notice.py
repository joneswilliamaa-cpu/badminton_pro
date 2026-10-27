"""
The match-format notice, rendered identically wherever it appears.

ONCE PER PAGE, NEVER PER ROW. The brief is explicit about this and it is also the only
way the notice keeps working: a warning repeated above every table is furniture, and a
reader stops seeing it exactly when it starts mattering.

Singles renders nothing. There is no limitation to state, and a banner that appears on
every analysis regardless of format teaches the reader that it carries no information.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import match_format_service as MF          # noqa: E402


def banner(fmt, show_measurement: bool = True) -> bool:
    """
    Render the notice for this format. Returns True when something was shown.

    `fmt` is a `match_format_service.format_of` block. The caller passes the one it
    already computed rather than this component computing a second one, so a page cannot
    warn about one format while its tables describe another.
    """
    if not fmt or fmt.get("person_level_valid"):
        return False
    st.warning("**%s**\n\n%s" % (fmt["warning_heading"], fmt["warning_body"]))
    if show_measurement:
        measured = fmt.get("measured") or {}
        if measured.get("detail"):
            st.caption("Measured from the footage: %s" % measured["detail"])
    return True


def row_label(player_ref, fmt) -> str:
    """One row's label, so no view builds the singles/doubles vocabulary itself."""
    return MF.label_for(player_ref, fmt)
