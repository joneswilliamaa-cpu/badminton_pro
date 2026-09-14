"""
🏸 Badminton AI Analytics — landing page.

    python run_dashboard.py     →  http://127.0.0.1:8501

This is a UI and orchestration layer. It runs no inference, computes no analytic, and
cannot enable, promote or reconfigure anything: every number it shows was produced by the
existing pipeline and carries the status that pipeline gave it.

THE ONE THING THIS DASHBOARD MUST NOT DO
    Make the system look more validated than it is. Every downstream component here is
    ENABLED and NOT_VALIDATED, and the two badges are always shown separately.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import evidence_service as EV                # noqa: E402
from streamlit_app.services import llm_service as LS                     # noqa: E402
from streamlit_app.services import pipeline_service as PS                # noqa: E402
from streamlit_app.services import session_service as SS                 # noqa: E402
from streamlit_app.ui import components as C                             # noqa: E402
from streamlit_app.ui import status_badges as SB                         # noqa: E402
from streamlit_app.ui import tables as TB                                # noqa: E402

st.set_page_config(page_title="Badminton AI Analytics", page_icon="🏸",
                   layout="wide", initial_sidebar_state="expanded")
C.inject_css()
SS.init(st.session_state)


@st.cache_data(ttl=3600, show_spinner=False)
def _model_state():
    """Verified once per session. A missing model disables generation, never the app."""
    return LS.verify_model()


@st.cache_data(ttl=3600, show_spinner=False)
def _system_state():
    import json
    out = {}
    for name in ("PRODUCTION_FULL_STACK_DECISION.json",
                 "FULL_STACK_PRODUCTION_DECISION.json",
                 "FROZEN_EVALUATION_ACCESS_LOG.json",
                 "REVIEWER_REGISTRY.json",
                 "PRODUCTION_FULL_STACK_TEST_SUMMARY.json"):
        p = os.path.join(ROOT, name)
        try:
            with open(p, encoding="utf-8") as f:
                out[name] = json.load(f)
        except (OSError, ValueError):
            out[name] = {}
    return out


model = _model_state()
sysd = _system_state()
prod = sysd["PRODUCTION_FULL_STACK_DECISION.json"]
val = sysd["FULL_STACK_PRODUCTION_DECISION.json"]
components = {**(prod.get("perception") or {}), **(prod.get("components") or {})}
enabled = sum(1 for c in components.values() if c.get("runtime") == "ENABLED")
validated = sum(1 for c in components.values() if c.get("evidence") == "VALIDATED")

# ==================================================================== sidebar
with st.sidebar:
    st.markdown("### 🏸 Badminton AI Analytics")
    st.markdown(SB.dot("ONLINE"), unsafe_allow_html=True)
    st.divider()
    st.metric("Components enabled", f"{enabled}/{len(components)}")
    st.metric("Components validated", validated)
    st.markdown("**Qwen2.5-1.5B**<br>"
                + SB.badge("READY" if LS.generation_available(model) else "MODEL_ABSENT"),
                unsafe_allow_html=True)
    st.divider()
    vid = st.session_state.get("uploaded_video")
    if vid:
        st.caption(f"Loaded: **{vid['display_name']}**")
        st.caption(f"`{vid['video_id'][:16]}…`")
    else:
        st.caption("No video loaded.")
    if st.session_state.get("analysis"):
        st.caption(f"Analysis: `{st.session_state['analysis'].get('session_id', '')}`")

    # Completed runs are already on disk. Without a way to pick one up, restarting the
    # server discarded work that was sitting in outputs/analysis/ the whole time, and
    # the only way back was to re-run inference over the video again.
    previous = PS.list_analyses()
    if previous:
        st.divider()
        st.markdown("**Load a previous analysis**")
        labels = {
            f"{r['session_id']} · {r['declared_sport']} · "
            f"{r['players']} players": r["session_id"] for r in previous}
        choice = st.selectbox("Previous runs", list(labels), key="prev_analysis",
                              label_visibility="collapsed")
        if st.button("Load", key="prev_load", width="stretch"):
            loaded = PS.load_analysis(labels[choice])
            if loaded is None:
                st.error("That analysis could not be read from disk.")
            else:
                # Nothing is recomputed: this is the JSON the run wrote, statuses and all.
                st.session_state["analysis"] = loaded
                st.success(f"Loaded `{loaded.get('session_id')}`.")
                st.rerun()
        st.caption("Reads the stored result. No inference is re-run, and no metric is "
                   "recomputed.")
    st.divider()
    st.caption("Runtime says whether a component executes. Evidence says whether anyone "
               "checked that what it emits is true. They are different questions and are "
               "never merged.")

# ==================================================================== landing
st.title("🏸 Badminton AI Analytics")
C.not_validated_notice()

c = st.columns(4)
c[0].markdown("**Runtime**<br>" + SB.dot("ONLINE"), unsafe_allow_html=True)
c[1].markdown("**Pipeline**<br>" + SB.dot("ENABLED" if enabled else "DISABLED"),
              unsafe_allow_html=True)
c[2].markdown("**Evidence**<br>" + SB.badge(prod.get("evidence_status",
                                                     "NOT_VALIDATED")),
              unsafe_allow_html=True)
c[3].markdown("**Qwen2.5-1.5B**<br>"
              + SB.badge("READY" if LS.generation_available(model) else "MODEL_ABSENT"),
              unsafe_allow_html=True)

st.divider()

left, right = st.columns([3, 2])

with left:
    st.subheader("Start here")
    st.markdown(
        "1. Open **🎥 Video Analysis** and upload a match video.\n"
        "2. Check the metadata, declare the sport, press **Start analysis**.\n"
        "3. Every other page reads from that one run.")
    if not st.session_state.get("analysis"):
        C.no_analysis_notice()
    else:
        a = st.session_state["analysis"]
        m = st.columns(4)
        m[0].metric("Frames analysed", EV.render_value(a.get("frames"), "MEASURED"))
        m[1].metric("Players tracked",
                    EV.render_value(len(a.get("players") or []), "MEASURED"))
        m[2].metric("Processing speed",
                    EV.render_value(a.get("fps_end_to_end"), "MEASURED", "FPS"))
        m[3].metric("Validated metrics", "0")
        st.caption("Zero validated is the correct number. No output of this system has "
                   "been compared to a human label.")

    st.subheader("Analysis status")
    a = st.session_state.get("analysis")
    C.stage_flow((a or {}).get("stages") or {},
                 upload_detail=(f'<span class="kv">'
                                f'{st.session_state["uploaded_video"]["display_name"]}'
                                f'</span>' if st.session_state.get("uploaded_video")
                                else ""),
                 validation_detail=(f'<span class="kv">'
                                    f'{(st.session_state.get("video_metadata") or {}).get("resolution", "")}'
                                    f'</span>' if st.session_state.get("video_metadata")
                                    else ""),
                 llm_state="done" if st.session_state.get("llm_history") else "waiting")

with right:
    st.subheader("Evidence status")
    unmet = val.get("conditions_unmet") or []
    met = val.get("conditions_met") or []
    st.metric("Validation conditions met", f"{len(met)}/{len(met) + len(unmet)}")
    fz = sysd["FROZEN_EVALUATION_ACCESS_LOG.json"]
    st.metric("Frozen evaluation budget",
              f"{fz.get('access_count', 0)}/{fz.get('budget', 1)} spent")
    st.metric("Independent human reviewers",
              sysd["REVIEWER_REGISTRY.json"].get("independent_human_reviewers", 0))
    st.caption("These are the reasons nothing is validated. They are shown on the "
               "landing page rather than buried, because a blocker a user cannot see is "
               "a blocker they will assume does not exist.")

    st.subheader("Status vocabulary")
    TB.html_table(["Status", "Meaning"],
                  [[b, f'<span class="muted">{m}</span>']
                   for b, m in SB.legend_rows()][:8])
    st.caption("Full vocabulary on the ⚙ System Status page.")

st.divider()
st.subheader("Components")
rows = []
for name, row in components.items():
    rows.append([f"<b>{name}</b>",
                 SB.badge(row.get("runtime", "NOT_MEASURED")),
                 SB.badge(row.get("evidence", "NOT_VALIDATED")),
                 SB.badge(row.get("accuracy", "NOT_MEASURED"))])
TB.html_table(["Component", "Runtime", "Evidence", "Accuracy"], rows)
st.caption("Runtime and evidence are never combined into a single verdict. A component "
           "that is ENABLED and NOT_VALIDATED is running and unchecked, and both halves "
           "of that sentence matter.")
