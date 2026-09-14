"""
🔄 Rally Analysis — rally candidate intervals.

These are RALLY_CANDIDATES. The segmenter proposes intervals from motion and court
geometry; nobody has compared one to a human-annotated rally. There is no scoring signal
in this system, so rallies won cannot be reported and is not offered.
"""
from __future__ import annotations

import json
import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import analytics_service as AS               # noqa: E402
from streamlit_app.services import evidence_service as EV                # noqa: E402
from streamlit_app.services import pipeline_service as PS                # noqa: E402
from streamlit_app.services import session_service as SS                 # noqa: E402
from streamlit_app.ui import charts as CH                                # noqa: E402
from streamlit_app.ui import components as C                             # noqa: E402
from streamlit_app.ui import status_badges as SB                         # noqa: E402
from streamlit_app.ui import tables as TB                                # noqa: E402

st.set_page_config(page_title="Rally Analysis", page_icon="🔄", layout="wide")
C.inject_css()
SS.init(st.session_state)

st.title("🔄 Rally Analysis")

analysis = st.session_state.get("analysis")
if not analysis:
    C.no_analysis_notice()
    st.stop()

C.banner("<b>Rally candidates, not rallies.</b> "
         "<span class='muted'>The segmenter proposes intervals from motion and court "
         "geometry. None has been compared to a human-annotated rally, and there is no "
         "scoring signal in this system, so rallies won is not available and is not "
         "shown.</span>")

records = PS.frame_records(analysis.get("session_id", ""))
rl = AS.rallies(records)

durations = [r["duration_seconds"] for r in rl
             if isinstance(r.get("duration_seconds"), (int, float))]
m = st.columns(4)
m[0].metric("Rally candidates", EV.render_value(len(rl), "MEASURED"))
m[1].metric("Total candidate time",
            EV.render_value(round(sum(durations), 2) if durations else None,
                            "MEASURED" if durations else "UNAVAILABLE", "s"))
m[2].markdown("**Rallies won**<br>" + SB.badge("UNAVAILABLE"), unsafe_allow_html=True)
m[3].markdown("**Evidence**<br>" + SB.badge("NOT_VALIDATED"), unsafe_allow_html=True)
st.caption("Rallies won is UNAVAILABLE, not zero: this pipeline observes no score, no "
           "serve order and no point outcome, so the quantity does not exist here.")

st.subheader("Rally timeline")
CH.rally_gantt(rl)

st.subheader("Rally table")
TB.rally_table(rl)

st.subheader("Rally status over time")
CH.status_timeline(AS.frame_status_series(records, "rally"),
                   "Rally segmentation — NOT_VALIDATED")

st.subheader("Contact events inside rally candidates")
events = AS.contact_events(records)
if events and rl:
    rows = []
    for r in rl:
        inside = [e for e in events
                  if e.get("start_frame") is not None
                  and (r["start_frame"] or 0) <= e["start_frame"] <= (r["end_frame"] or 0)]
        rows.append([f'<span class="muted">{r["rally_id"][:16]}</span>',
                     f'<span class="cell">{len(inside)}</span>',
                     SB.badge("NOT_VALIDATED")])
    TB.html_table(["Rally candidate", "Contact events inside", "Status"], rows)
    st.caption("Both sides of this table are unvalidated, so their intersection is too. "
               "Counting events inside candidates does not make either one confirmed.")
else:
    st.caption("No contact events fell inside a rally candidate on this footage.")

st.divider()
payload = EV.export_payload(
    "rally_analysis",
    {"rally_candidates": rl, "contact_events": events},
    {"session_id": analysis.get("session_id"),
     "evidence_status": "NOT_VALIDATED",
     "rallies_won": "UNAVAILABLE - no scoring signal exists in this pipeline"})
st.download_button("Download rally analysis JSON",
                   json.dumps(payload, indent=2, default=str),
                   file_name=f"rallies_{analysis.get('session_id')}.json",
                   mime="application/json", key="ra_json")
