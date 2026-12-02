"""
The pillar shell: a titled section, visuals on the left, the coach's reading on the right.

WHY THE SAME SHELL EVERY TIME
    Four sections that each invent their own layout are four sections a reader has to
    learn separately. One shape — title, subtitle, chart column, insight column, collapsed
    technical drawer — means the second pillar is free to read once the first has been.

WHY THE TECHNICAL DRAWER IS PART OF THE SHELL
    Because it must exist on every pillar and be shut on every pillar. Leaving each
    section to remember both is how one of them eventually forgets.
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
from streamlit_app.services import display_service as DS                  # noqa: E402
from streamlit_app.services import measurement_quality as MQ              # noqa: E402
from streamlit_app.services import player_reference_resolver as PRR       # noqa: E402
from streamlit_app.dashboard.components import quality_badge as QB        # noqa: E402
from streamlit_app.dashboard.pillars import plain_language as PL          # noqa: E402

ADVANCED_TITLE = "Advanced Analysis Details"

# The visual column is wider: it carries the charts, and a chart squeezed to half width
# stops being readable before the prose does.
SPLIT = (7, 5)


def header(title: str, subtitle: str, icon: str = "") -> None:
    st.markdown(
        f"<div class='bd-pillar-head'>"
        f"<h2 class='bd-pillar-title'>{SAFE.text(icon)} {SAFE.text(title)}</h2>"
        f"<p class='bd-pillar-sub'>{SAFE.text(subtitle)}</p></div>",
        unsafe_allow_html=True)


def columns():
    """
    The two columns. Streamlit stacks them on a narrow screen, so the mobile layout is
    the visual first and the reading below it — which is the order they are written in.
    """
    return st.columns(SPLIT, gap="large")


def visual_heading(text: str) -> None:
    st.markdown(f"<div class='bd-section'>{SAFE.text(text)}</div>", unsafe_allow_html=True)


def insight_heading(text: str = "What the AI Coach Observed") -> None:
    st.markdown(f"<div class='bd-insight-head'>🤖 {SAFE.text(text)}</div>", unsafe_allow_html=True)


def note(text: str) -> None:
    st.markdown(f"<span class='bd-note'>{SAFE.text(text)}</span>", unsafe_allow_html=True)


def court_names(ctx, bundles) -> dict:
    """
    Map the report service's own player label onto the display name.

    `court_points` labels each position with `report_service.player_name`, which is a
    technical label. The chart needs the display one, and this is the only place that
    join is made.
    """
    from streamlit_app.services import report_service as RS

    out = {}
    for bundle in bundles or []:
        track = (bundle.get("name") or {}).get("track_id")
        label = (ctx.get("labels") or {}).get(track)
        if label:
            out[RS.player_name(bundle)] = label
    return out


def advanced_details(bundles: Sequence[Dict[str, Any]] = (),
                     comparability_rows: Optional[Sequence[Dict[str, Any]]] = None,
                     extra: Optional[Dict[str, Any]] = None,
                     key: str = "adv",
                     names: Optional[Dict[str, str]] = None,
                     player_labels: Optional[Dict[str, Any]] = None) -> None:
    """
    Everything technical, behind one shut door.

    This is the ONLY place in the pillar layer where an evidence identifier, a raw status
    word or a policy name is rendered. It is collapsed by default because it is audit
    information, not an answer — and it exists at all because folding the audit trail away
    without keeping it reachable is just a tidier way of hiding it.
    """
    with st.expander(f"🔬 {ADVANCED_TITLE}", expanded=False):
        st.caption("Developer and research view. Normal reading of this report does not "
                   "require anything below.")

        if bundles:
            st.markdown("**Evidence**")
            for bundle in bundles:
                # The only place a track id is shown, and it is shown BESIDE the display
                # name rather than instead of it, so a reader auditing a number can join
                # it back to the player they were reading about.
                track = (bundle.get("name") or {}).get("track_id")
                entry = (player_labels or {}).get(track) or {}
                shown = (names or {}).get(track) or entry.get("label") or (
                    bundle.get("name") or {}).get("display") or "—"
                st.markdown(f"*{shown}*")
                # The technical identity comes from the reference resolver, so what this
                # drawer calls a player is the same thing the resolver resolved to. A
                # second description of "which player is this" assembled here would be
                # the audit trail disagreeing with the system it audits.
                identity = st.columns(4)
                for column, (field, value) in zip(
                        identity, PRR.advanced_details(track, player_labels).items()):
                    column.caption(f"{field}: `{value or '—'}`")
                for card_key, cell in (bundle.get("cells") or {}).items():
                    component = ((cell.get("provenance") or {}).get("component")
                                 or cell.get("source_component") or "—")
                    row = st.columns([3, 2, 2, 3])
                    row[0].markdown(PL.name(card_key))
                    row[1].markdown(f"`{DS.exact_value(cell)}`")
                    row[2].markdown(QB.html(cell.get("evidence_status")),
                                    unsafe_allow_html=True)
                    row[3].caption(f"`{cell.get('evidence_id')}` · {component}")
                st.divider()

            st.markdown("**Data quality**")
            policy = MQ.policy_state()
            st.caption(f"Quality policy: `{policy['mode']}` · "
                       f"{len(policy['missing_thresholds'])} threshold(s) unset.")
            st.caption(policy["rule"])
            st.caption(policy["not_validation"])

        if comparability_rows:
            st.markdown("**Comparability**")
            for row in comparability_rows:
                shown = CP.display(row.get("status"))
                line = st.columns([3, 2, 5])
                line[0].markdown(row.get("display_name") or row.get("card_key"))
                line[1].markdown(f"{shown['glyph']} {shown['label']}")
                line[2].caption(shown["meaning"])

        st.markdown("**Validation**")
        st.caption("Every measurement in this report is NOT_VALIDATED: no output of this "
                   "system has been compared against independent human ground truth.")

        for heading, lines in (extra or {}).items():
            st.markdown(f"**{heading}**")
            for line in lines:
                st.caption(line)


def limitations(lines: Sequence[str]) -> None:
    with st.expander("⚠ What this report does not tell you", expanded=False):
        for line in lines:
            st.markdown(f"- {line}")
        st.markdown(f"- {PL.NOT_A_ZERO}")
