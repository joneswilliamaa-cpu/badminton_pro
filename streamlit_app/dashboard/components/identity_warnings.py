"""
Suspected identity-swap warnings, drawn the same way on every page that names players.

Reads `identity_warning_service`; draws nothing when no identity is in doubt. Plain text only
(no HTML): labels and evidence codes are shown as text. Never says an identity was corrected.
"""
from __future__ import annotations

import streamlit as st

from streamlit_app.services import identity_warning_service as IWS


def show(ctx, detail: bool = False) -> None:
    analysis, frames = ctx.get("analysis"), ctx.get("frames")
    slots = IWS.canonical_slots(analysis)
    if slots["state"] == IWS.SLOT_COUNT_MISMATCH and slots["mode"] == "doubles":
        st.warning("This doubles analysis holds %d player slot(s), not %s: the player list is "
                   "incomplete or contains duplicates, so per-player figures are not complete."
                   % (slots["count"], slots["expected"]))
    result = IWS.warnings(analysis, frames)
    if not result.get("available") or not result["unresolved"]:
        return
    st.warning(IWS.banner(analysis, frames))
    if detail:
        with st.expander("Suspected identity swaps (%d unresolved)" % result["unresolved"],
                         expanded=False):
            for warning in result["warnings"]:
                st.markdown("- " + IWS.sentence(warning))
            st.caption("A suspected swap means two partners could have been confused from that "
                       "frame, not that they were. Nothing was swapped or corrected. "
                       "Validated on synthetic scenes only.")
