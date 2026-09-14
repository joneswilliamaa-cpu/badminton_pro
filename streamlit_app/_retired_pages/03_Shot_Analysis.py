"""
🏸 Shot Analysis — predicted shot classes and the contact events beneath them.

Every count here is a count of PREDICTIONS. No shot in this system has been compared to a
human label, so a predicted SMASH is shown as SMASH beside NOT_VALIDATED and never as a
confirmed shot.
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

st.set_page_config(page_title="Shot Analysis", page_icon="🏸", layout="wide")
C.inject_css()
SS.init(st.session_state)

st.title("🏸 Shot Analysis")

analysis = st.session_state.get("analysis")
if not analysis:
    C.no_analysis_notice()
    st.stop()

C.banner("<b>Experimental — not validated.</b> "
         "<span class='muted'>Every figure on this page counts what the classifier "
         "emitted. No shot has been compared to a human label, so these are not shot "
         "counts; they are prediction counts.</span>")

records = PS.frame_records(analysis.get("session_id", ""))
shots = AS.shot_predictions(records)
dist = AS.shot_distribution(shots)

m = st.columns(4)
m[0].metric("Shot predictions", EV.render_value(len(shots), "MEASURED"))
m[1].metric("Distinct classes", EV.render_value(len(dist), "MEASURED"))
m[2].markdown("**Evidence**<br>" + SB.badge("NOT_VALIDATED"), unsafe_allow_html=True)
m[3].markdown("**Accuracy**<br>" + SB.badge("NOT_MEASURED"), unsafe_allow_html=True)
st.caption("Shot predictions and classes are counted from the pipeline output. Accuracy "
           "is NOT_MEASURED because no labelled shot corpus is usable here: the available "
           "dataset is clip-level, side-mirrored, and from a single session.")

st.subheader("Predicted class distribution")
CH.shot_distribution(dist)
if dist:
    TB.html_table(["Class", "Predictions", "Status"],
                  [[d["label"], f'<span class="cell">{d["predicted_count"]}</span>',
                    SB.badge(d["evidence_status"])] for d in dist])

st.subheader("Shot timeline")
CH.status_timeline(AS.frame_status_series(records, "shot_classification"),
                   "Shot classification — NOT_VALIDATED")

st.subheader("Shot predictions")
if shots:
    rows = []
    for s in shots[:300]:
        ts = s.get("timestamp_seconds")
        rows.append([TB._clock(ts),
                     f'<span class="cell">{s.get("frame_index")}</span>',
                     f'<span class="cell">{s.get("predicted_label") or "—"}</span>',
                     f'<span class="cell">'
                     f'{EV.render_value(s.get("score"), "CANDIDATE")}</span>',
                     SB.badge(s.get("status"))])
    TB.html_table(["Time", "Frame", "Predicted label", "Score", "Status"], rows)
else:
    st.caption("No shot predictions were emitted on this footage. Shot features depend "
               "on contact events, which depend on the shuttle, so a quiet shuttle "
               "detector explains a quiet shot classifier.")

st.subheader("Underlying contact events")
events = AS.contact_events(records)
TB.event_table(events, "contact event")
st.caption("A shot prediction is only as good as the contact event under it, and no "
           "contact event here has been validated either.")

st.divider()
payload = EV.export_payload(
    "shot_analysis",
    {"predictions": shots[:2000], "distribution": dist,
     "contact_events": events},
    {"session_id": analysis.get("session_id"),
     "evidence_status": "NOT_VALIDATED",
     "counts_are": "predictions emitted, not shots observed"})
st.download_button("Download shot analysis JSON",
                   json.dumps(payload, indent=2, default=str),
                   file_name=f"shots_{analysis.get('session_id')}.json",
                   mime="application/json", key="sa_json")
