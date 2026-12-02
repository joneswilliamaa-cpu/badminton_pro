"""
The shared dashboard shell: sidebar, page setup, and the quality-aware metric card.

PROGRESSIVE DISCLOSURE IS THE WHOLE DESIGN
    A normal reader sees measurements, charts and plain sentences. Evidence ids,
    validator output and raw JSON exist on exactly one page, and behind a toggle that is
    off by default. Anything technical that leaks onto a normal page is a defect, not a
    style choice.

THE STATUS TRAVELS WITH THE NUMBER
    Every metric card carries its measurement status. A value shown without one invites
    a reader to assume it was checked, and nothing in this system has been.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import dashboard_state as DSTATE                # noqa: E402
from streamlit_app.services import display_service as DS                    # noqa: E402
from streamlit_app.services import session_service as SS                    # noqa: E402
from streamlit_app.ui import player_view as PV                              # noqa: E402
from streamlit_app.ui import report_view as RV                              # noqa: E402
from streamlit_app.ui import status_badges as SB                            # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402

SHELL_CSS = """
<style>
 .kpi{border:1px solid #d8dee4;border-radius:14px;padding:14px 16px;height:100%}
 .kpi .k{color:#57606a;font-size:.72rem;text-transform:uppercase;letter-spacing:.04em}
 .kpi .v{font-size:1.6rem;font-weight:700;font-variant-numeric:tabular-nums;
         line-height:1.2;margin:4px 0}
 .kpi .v.na{font-size:1.0rem;color:#8b949e}
 .chip{display:inline-block;border:1px solid #d8dee4;border-radius:14px;
       padding:2px 10px;margin:2px 4px 2px 0;font-size:.78rem}
</style>
"""


def setup(title: str, icon: str, analysis_required: bool = True):
    """
    Standard page setup: config, CSS, state scoping, sidebar.

    Returns the analysis, or None when one is required and absent - the caller stops.
    State is scoped here rather than per page, so a video change cannot leave a stale
    selection alive on whichever page the user happens to open next.
    """
    st.set_page_config(page_title=title, page_icon=icon, layout="wide")
    SS.init(st.session_state)
    PV.css()
    RV.css()
    st.markdown(SHELL_CSS, unsafe_allow_html=True)

    analysis = st.session_state.get("analysis")
    scope = DSTATE.init(st.session_state, analysis)
    sidebar(analysis)

    if scope.get("cleared"):
        st.warning("⚠️ " + scope["message"])

    if analysis is None and analysis_required:
        from streamlit_app.ui import components as C
        C.no_analysis_notice()
        return None
    return analysis


def sidebar(analysis: Optional[Dict[str, Any]]) -> None:
    """The global sidebar: what is loaded, the model, and the settings."""
    from streamlit_app.services import ai_coach as AC
    from streamlit_app.services import pipeline_service as PS

    with st.sidebar:
        st.markdown("### 🏸 AI Badminton Analytics")
        st.divider()

        st.markdown("**🎥 Current Video**")
        if analysis:
            video = os.path.basename(str(analysis.get("video") or "")) or "—"
            st.caption(video)
            st.caption(f"`{analysis.get('session_id')}`")
            st.markdown("**👥 Players**")
            st.caption(str(len(analysis.get("players") or [])))
        else:
            st.caption("No analysis loaded.")

        st.divider()
        st.markdown("**🤖 AI Coach**")
        model = _model_state()
        st.markdown(SB.badge("READY" if model["ready"] else model["status"]),
                    unsafe_allow_html=True)
        st.caption(AC.DECLARED_MODEL)

        st.divider()
        st.markdown("**⚙ Settings**")
        st.session_state["advanced_mode"] = st.toggle(
            "Advanced evidence", value=bool(st.session_state.get("advanced_mode")),
            key="shell_advanced",
            help="Show evidence identifiers and validator output. Off by default: this "
                 "is audit information, not an answer.")
        st.session_state["developer_mode"] = st.toggle(
            "Developer mode", value=bool(st.session_state.get("developer_mode")),
            key="shell_developer",
            help="Show routing, prompts and raw responses on the Advanced Evidence "
                 "page.")

        previous = PS.list_analyses()
        if previous:
            st.divider()
            st.markdown("**Load a previous analysis**")
            labels = {f"{r['session_id']} · {r['players']} players": r["session_id"]
                      for r in previous}
            choice = st.selectbox("Previous runs", list(labels), key="shell_prev",
                                  label_visibility="collapsed")
            if st.button("Load", key="shell_load", width="stretch"):
                loaded = PS.load_analysis(labels[choice])
                if loaded is not None:
                    st.session_state["analysis"] = loaded
                    st.rerun()
            st.caption("Reads the stored result. No inference is re-run.")


@st.cache_resource(show_spinner=False)
def _model_state_cached() -> Dict[str, Any]:
    from streamlit_app.services import ai_coach as AC
    return AC.model_state()


def _model_state() -> Dict[str, Any]:
    try:
        return _model_state_cached()
    except Exception:                                                     # noqa: BLE001
        from streamlit_app.services import ai_coach as AC
        return AC.model_state()


# ============================================================ metric cards
def metric_card(label: str, cell: Optional[Dict[str, Any]],
                icon: str = "", column=None) -> None:
    """
    One measurement with its status. Never a value without one.

    A metric whose status forbids a value shows the status word, not a dash and not a
    zero: a zero reads as an observation of none.
    """
    target = column or st
    available = DS.is_showable(cell)
    value = DS.display_value(cell)
    status = (cell or {}).get("evidence_status") or "NOT_MEASURED"
    target.markdown(
        f"<div class='kpi'><div class='k'>{SAFE.text(icon)} {SAFE.text(label)}</div>"
        f"<div class='v{'' if available else ' na'}'>{SAFE.text(value)}</div></div>",
        unsafe_allow_html=True)
    target.markdown(SB.badge(status), unsafe_allow_html=True)


def kpi(label: str, value: str, icon: str = "", available: bool = True,
        column=None) -> None:
    """A headline figure that is not itself an evidence cell (counts, names)."""
    target = column or st
    target.markdown(
        f"<div class='kpi'><div class='k'>{SAFE.text(icon)} {SAFE.text(label)}</div>"
        f"<div class='v{'' if available else ' na'}'>{SAFE.text(value)}</div></div>",
        unsafe_allow_html=True)


def chips(items: Sequence[str], prefix: str = "✓") -> None:
    if not items:
        return
    st.markdown(" ".join(f"<span class='chip'>{SAFE.text(prefix)} {SAFE.text(i)}</span>" for i in items),
                unsafe_allow_html=True)


def measurement_information(cell: Optional[Dict[str, Any]] = None) -> None:
    """
    The expandable that states what a status does and does not mean.

    Quality is never reported as LOW/MEDIUM/HIGH here: no policy is locked, so no
    classification exists to report.
    """
    from streamlit_app.services import measurement_quality as MQ
    policy = MQ.policy_state()
    with st.expander("Measurement information", expanded=False):
        if cell is not None:
            st.markdown(f"**Measurement status:** `{(cell or {}).get('evidence_status')}`")
        st.markdown(f"**Quality policy:** `{policy['mode']}`")
        st.markdown("**Validation:** `NOT_VALIDATED`")
        st.caption(policy["rule"])
        st.caption(policy["not_validation"])


def limitations_note() -> None:
    from streamlit_app.services import ai_coach as AC
    with st.expander("⚠️ Measurement limitations", expanded=False):
        st.markdown(f"- {AC.NOT_VALIDATED}")
        st.markdown(f"- {AC.NOT_ZERO}")
        st.markdown(f"- {AC.NOT_ABILITY}")
