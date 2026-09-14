"""
🔬 Advanced Evidence — the only page where raw evidence is visible.

WHY IT IS SEPARATE, AND WHY IT STILL EXISTS
    Folding evidence identifiers away from normal pages is a UX decision. The audit trail
    has to remain reachable in full somewhere, or the folding is just a nicer way of
    hiding things. Every cell, every id, every status, unrounded, is here.
"""
from __future__ import annotations

import json
import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import dashboard_state as DSTATE                # noqa: E402
from streamlit_app.services import display_service as DS                    # noqa: E402
from streamlit_app.services import identity_service as IDS                  # noqa: E402
from streamlit_app.services import match_analytics_service as MAS           # noqa: E402
from streamlit_app.services import measurement_quality as MQ                # noqa: E402
from streamlit_app.services import pipeline_service as PS                   # noqa: E402
from streamlit_app.ui import dashboard_shell as SHELL                       # noqa: E402
from streamlit_app.ui import status_badges as SB                            # noqa: E402
from streamlit_app.ui import tables as TB                                   # noqa: E402

analysis = SHELL.setup("Advanced Evidence", "🔬")
if analysis is None:
    st.stop()

st.title("🔬 Advanced Evidence")
st.caption("Developer and research view. Every evidence cell in full, unrounded, with "
           "its identifier and provenance. Normal pages show the same measurements "
           "without these internals.")

key = DSTATE.cache_key(analysis)   # video-scoped: see dashboard_state.cache_key
records = IDS.identity_records(analysis) or []
frames = PS.frame_records(analysis.get("session_id"))
bundle = MAS.match_bundle(analysis, frames, records,
                          st.session_state.get("video_metadata"))

rows = []
for cell in (bundle.get("overview") or {}).get("cells", {}).values():
    rows.append({"scope": "match", "track": "—", **cell})
for player in bundle.get("players") or []:
    track = (player.get("name") or {}).get("track_id")
    for cell in (player.get("cells") or {}).values():
        rows.append({"scope": "player", "track": track, **cell})

statuses = sorted({str(r.get("evidence_status")) for r in rows})
tracks = sorted({str(r.get("track")) for r in rows})
filters = st.columns(4)
pick_status = filters[0].multiselect("Status", statuses, default=statuses,
                                     key="ae_status")
pick_track = filters[1].multiselect("Track", tracks, default=tracks, key="ae_track")
scope = filters[2].selectbox("Scope", ["all", "match", "player"], key="ae_scope")
needle = filters[3].text_input("Metric or evidence id", key="ae_find").strip().lower()

shown = [r for r in rows
         if str(r.get("evidence_status")) in pick_status
         and str(r.get("track")) in pick_track
         and (scope == "all" or r["scope"] == scope)
         and (not needle
              or needle in str(r.get("metric_name", "")).lower()
              or needle in str(r.get("evidence_id", "")).lower())]

summary = st.columns(4)
SHELL.kpi("Cells total", str(len(rows)), column=summary[0])
SHELL.kpi("Shown", str(len(shown)), column=summary[1])
SHELL.kpi("Validated",
          str(len([r for r in rows if r.get("evidence_status") == "VALIDATED"])),
          column=summary[2])
SHELL.kpi("Distinct statuses", str(len(statuses)), column=summary[3])

TB.html_table(
    ["Scope", "Track", "Metric", "Exact value", "Unit", "Status", "Source",
     "Evidence ID"],
    [[r["scope"], r.get("track") or "—",
      r.get("label") or r.get("metric_name"),
      f'<span class="cell">{DS.exact_value(r)}</span>',
      r.get("unit") or "—",
      SB.badge(r.get("evidence_status")),
      (r.get("provenance") or {}).get("component") or r.get("source") or "—",
      f'<span class="muted">{r.get("evidence_id")}</span>'] for r in shown])

# ==================================================================== details
st.divider()
with st.expander("Status vocabulary", expanded=False):
    for badge, meaning in SB.legend_rows():
        row = st.columns([1, 4])
        row[0].markdown(badge, unsafe_allow_html=True)
        row[1].caption(meaning)

with st.expander("Measurement quality policy", expanded=False):
    policy = MQ.policy_state()
    st.json({k: policy[k] for k in ("policy_id", "policy_status", "authority",
                                    "authority_kind", "version", "mode")})
    st.caption(f"{len(policy['missing_thresholds'])} threshold(s) unset.")
    st.caption(policy["rule"])
    st.caption(policy["not_validation"])

with st.expander("Cache identity", expanded=False):
    st.json(DSTATE.cache_key(analysis))

with st.expander("Dashboard state", expanded=False):
    st.json(DSTATE.summary(st.session_state, analysis))

if st.session_state.get("developer_mode"):
    with st.expander("Model and coach diagnostics", expanded=False):
        from streamlit_app.services import ai_coach as AC
        st.json(AC.model_state())
        st.caption(f"Prompt version: {AC.PROMPT_VERSION} · "
                   f"engine {AC.ENGINE_VERSION}")
        result = st.session_state.get("coach_result")
        if result:
            st.markdown("**Last coach answer**")
            st.json({"mode": result.get("mode"), "status": result.get("status"),
                     "source": result["response"]["source"],
                     "model_used": result["response"]["model_used"]})
            if result.get("insights"):
                st.markdown("**Deterministic facts**")
                st.json([f["text"] for f in result["insights"]["facts"]])
            if result.get("rejected_text"):
                st.markdown("**Rejected rewrite**")
                st.code(result["rejected_text"])
else:
    st.caption("Enable Developer mode in the sidebar for model routing, prompts and "
               "rejected responses.")

st.download_button(
    "Download this evidence set as JSON",
    data=json.dumps(shown, indent=2, default=str),
    file_name=f"evidence_{analysis.get('session_id')}.json",
    mime="application/json", key="ae_dl")
