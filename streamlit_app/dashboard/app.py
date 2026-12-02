"""
🏸 Badminton AI Coach — the product dashboard.

    python run_coach_dashboard.py     →  http://127.0.0.1:8502

WHAT THIS IS
    A presentation layer over the existing services. It runs no inference, computes no
    analytic, and reformats nothing: every number on every screen came out of
    `player_performance_service`, `report_service` or `ai_coach` carrying the status that
    produced it.

WHY IT ROUTES ITSELF
    The brief asks for a sidebar on desktop, a bottom bar on mobile, and an active
    section that is visibly active. Streamlit's own page list can do none of those, so
    the six sections are views inside one script and the built-in navigation is hidden.

WHAT IT DOES NOT SHOW
    Evidence identifiers, validator output, prompts, digests and raw JSON. Those exist,
    unchanged, on the technical dashboard (`run_dashboard.py`) whose Advanced Evidence
    page is the audit surface. Folding them away here is a reading decision, not a
    weakening: nothing was removed, and nothing here is softer than what it renders.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import ai_coach as AC                         # noqa: E402
from streamlit_app.services import dashboard_state as DSTATE              # noqa: E402
from streamlit_app.services import doubles_slot_service as DSS            # noqa: E402
from streamlit_app.services import pipeline_service as PS                 # noqa: E402
from streamlit_app.services import session_service as SS                  # noqa: E402
from streamlit_app.dashboard import state as ST                          # noqa: E402
from streamlit_app.dashboard import styles                                # noqa: E402
from streamlit_app.dashboard.components import navigation as NAV          # noqa: E402
from streamlit_app.services import video_eligibility_service as VE          # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402
from streamlit_app.dashboard.views import ai_coach as V_COACH             # noqa: E402
from streamlit_app.dashboard.views import analytics as V_ANALYTICS        # noqa: E402
from streamlit_app.dashboard.views import comparison as V_COMPARE         # noqa: E402
from streamlit_app.dashboard.views import contact_stroke as V_EVENTS      # noqa: E402
from streamlit_app.dashboard.views import trajectory_evidence as V_LAYERS  # noqa: E402
from streamlit_app.dashboard.views import reports as V_REPORTS          # noqa: E402
from streamlit_app.dashboard.views import overview as V_OVERVIEW          # noqa: E402
from streamlit_app.dashboard.views import performance as V_PERFORMANCE    # noqa: E402
from streamlit_app.dashboard.views import players as V_PLAYERS            # noqa: E402
from streamlit_app.dashboard.views import journey as V_JOURNEY            # noqa: E402
from streamlit_app.dashboard.views import rallies as V_RALLIES            # noqa: E402
from streamlit_app.dashboard.views import story as V_STORY                # noqa: E402
from streamlit_app.dashboard.views import shots as V_SHOTS                # noqa: E402
from streamlit_app.dashboard.views import stroke_classification as V_CLASSIFY  # noqa: E402
from streamlit_app.dashboard.views import stroke_analyst as V_ANALYST  # noqa: E402
from streamlit_app.dashboard.views import strokes as V_STROKES            # noqa: E402
from streamlit_app.dashboard.views import training as V_TRAINING          # noqa: E402
from streamlit_app.dashboard.views import identity_review as V_IDENTITY   # noqa: E402
from streamlit_app.dashboard.views import hybrid_identity as V_HYBRID     # noqa: E402
from streamlit_app.dashboard.views import identity_diagnostics as V_IDIAG  # noqa: E402
from streamlit_app.dashboard.views import points as V_POINTS            # noqa: E402
from streamlit_app.dashboard.views import court_map as V_COURT          # noqa: E402
from streamlit_app.dashboard.views import patterns as V_PATTERNS        # noqa: E402
from streamlit_app.dashboard.views import film_room as V_FILM           # noqa: E402
from streamlit_app.dashboard.views import ai_lab as V_LAB               # noqa: E402
from streamlit_app.dashboard.views import about as V_ABOUT              # noqa: E402

VIEWS = {
    "overview": V_OVERVIEW.render,
    "performance": V_PERFORMANCE.render,
    "players": V_PLAYERS.render,
    "compare": V_COMPARE.render,
    "analytics": V_ANALYTICS.render,
    "coach": V_COACH.render,
    # The event layers. Keyed by the same strings the navigation registry declares, so
    # a section cannot exist in one and not the other.
    "events": V_EVENTS.render,
    "reports": V_REPORTS.render,
    "strokes": V_STROKES.render,
    "shots": V_SHOTS.render,
    "rallies": V_RALLIES.render,
    "story": V_STORY.render,
    "journey": V_JOURNEY.render,
    "training": V_TRAINING.render,
    "stroke_classification": V_CLASSIFY.render,
    "stroke_analyst": V_ANALYST.render,
    "identity": V_IDENTITY.render,
    "whoami": V_HYBRID.render,
    "identity_diagnostics": V_IDIAG.render,
    "points": V_POINTS.render,
    "court": V_COURT.render,
    "patterns": V_PATTERNS.render,
    "film": V_FILM.render,
    "lab": V_LAB.render,
    # About & Legal Information, reached from the footer link on every page.
    "about": V_ABOUT.render,
}

st.set_page_config(page_title="Badminton AI Coach", page_icon="🏸", layout="wide",
                   initial_sidebar_state="expanded")
styles.inject()
SS.init(st.session_state)

analysis = st.session_state.get("analysis")
# The canonical players, whatever put the analysis in the session (a fresh run's result, a
# load, a session from before the slot view existed): written back, so a page that reads the
# session directly sees the same four doubles / two singles players as every other page.
_canonical = DSS.view(analysis)
if _canonical is not analysis:
    st.session_state["analysis"] = analysis = _canonical

# Scoping happens before any view runs, so a video change cannot leave a selection from
# other footage alive on whichever section the reader happens to be on.
scope = DSTATE.init(st.session_state, analysis)

active = NAV.current()


@st.cache_resource(show_spinner=False)
def _model_state():
    """Verified once per process. Re-verifying a 1.5B model per rerun reads as a hang."""
    return AC.model_state()


def _model():
    try:
        return _model_state()
    except Exception:                                                     # noqa: BLE001
        return AC.model_state()


def _sidebar_status() -> str:
    model = _model()
    ready = bool(model.get("ready"))
    if analysis:
        name = ST.short_name(analysis.get("video")) or "Loaded"
        loaded = (f"<div class='bd-pill'>🟢 Analysis ready</div>"
                  f"<div class='bd-dim' style='margin-top:6px' "
                  f"title='{SAFE.attr(os.path.basename(str(analysis.get('video') or '')))}'>"
                  f"{SAFE.text(name)}</div>")
    else:
        loaded = "<div class='bd-pill mute'>⚪ No analysis loaded</div>"
    return (loaded + f"<div class='bd-pill {'' if ready else 'mute'}' "
            f"style='margin-top:8px'>{'🟢' if ready else '⚪'} "
            f"{AC.DECLARED_MODEL}</div>")


def _header_status() -> str:
    """One line, so it sits beside the title instead of stacking through it."""
    if not analysis:
        return "<span class='bd-pill mute'>⚪ No analysis loaded</span>"
    return "<span class='bd-pill'>🟢 Analysis ready</span>"


def _sidebar_extras() -> None:
    """Loading a previous run, and the one link to the technical surface."""
    with st.sidebar:
        st.divider()
        previous = PS.list_analyses()
        if previous:
            st.markdown("**Load a previous analysis**")
            labels = {f"{row['session_id']} · {row['players']} players":
                      row["session_id"] for row in previous}
            choice = st.selectbox("Previous runs", list(labels), key="bd_prev",
                                  label_visibility="collapsed")
            if st.button("Load", key="bd_load", width="stretch"):
                loaded = PS.load_analysis(labels[choice])
                if loaded is not None:
                    st.session_state["analysis"] = loaded
                    st.rerun()
            st.caption("Reads the stored result. No inference is re-run.")
        st.divider()
        st.caption("🔬 Evidence identifiers, validator output and provenance are on the "
                   "technical dashboard, not here.")
        st.caption("Nothing in this system has been validated against human ground "
                   "truth.")


NAV.sidebar(active, _sidebar_status())
_sidebar_extras()

NAV.header(active, _header_status())

if scope.get("cleared"):
    st.warning("⚠️ " + scope["message"])

_view_context = ST.context(VE.without_uncleared_media(analysis))
VIEWS[active](_view_context)
# The hitter and landing panel under the Contact & Stroke page (nothing on the default route).
if active == "events":
    V_LAYERS.render(_view_context)

# The legal footer link (About & Legal Information) under every page.
NAV.footer_link(active)

# Rendered on every screen; revealed by the stylesheet below 861px.
NAV.bottom(active)
