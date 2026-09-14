"""
🔬 Raw Evidence — the developer view.

WHY THIS PAGE STILL EXISTS
    The reading pages fold evidence ids into drawers so a coach is not asked to scan a
    wall of hex. Folding them away is a UX decision, not an auditing one, and the audit
    trail has to remain reachable in full somewhere or the drawer is just a nicer way of
    hiding things.

    So: every cell, every id, every status, unrounded, filterable, exportable. A normal
    user is never routed here; anyone checking a number can get here in one click.
"""
from __future__ import annotations

import json
import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import cache_service as CS                    # noqa: E402
from streamlit_app.services import display_service as DS                  # noqa: E402
from streamlit_app.services import evidence_service as EV                 # noqa: E402
from streamlit_app.services import identity_service as IDS                # noqa: E402
from streamlit_app.services import match_analytics_service as MAS         # noqa: E402
from streamlit_app.services import pipeline_service as PS                 # noqa: E402
from streamlit_app.services import session_service as SS                  # noqa: E402
from streamlit_app.ui import components as C                              # noqa: E402
from streamlit_app.ui import status_badges as SB                          # noqa: E402
from streamlit_app.ui import tables as TB                                 # noqa: E402

st.set_page_config(page_title="Raw Evidence", page_icon="🔬", layout="wide")
SS.init(st.session_state)
st.markdown(SB.CSS, unsafe_allow_html=True)

st.title("🔬 Raw Evidence")
st.caption("Developer view. Every evidence cell in full, unrounded, with its id and "
           "provenance. The reading pages show the same cells with the ids folded into "
           "a drawer — this page is where the whole set is visible at once.")

analysis = st.session_state.get("analysis")
if not analysis:
    C.no_analysis_notice()
    st.stop()

identity = IDS.identity_records(analysis) or []
records = PS.frame_records(analysis.get("session_id"))
bundle = MAS.match_bundle(analysis, records, identity,
                          st.session_state.get("video_metadata"))

rows = []
for c in (bundle.get("overview") or {}).get("cells", {}).values():
    rows.append({"scope": "match", "track": "—", **c})
for p in bundle.get("players") or []:
    track = (p.get("name") or {}).get("track_id")
    for c in (p.get("cells") or {}).values():
        rows.append({"scope": "player", "track": track, **c})

statuses = sorted({str(r.get("evidence_status")) for r in rows})
c1, c2, c3 = st.columns([2, 2, 2])
pick = c1.multiselect("Status", statuses, default=statuses, key="re_status")
scope = c2.selectbox("Scope", ["all", "match", "player"], key="re_scope")
needle = c3.text_input("Filter by metric or evidence id", key="re_find").strip().lower()

shown = [r for r in rows
         if str(r.get("evidence_status")) in pick
         and (scope == "all" or r["scope"] == scope)
         and (not needle
              or needle in str(r.get("metric_name", "")).lower()
              or needle in str(r.get("evidence_id", "")).lower())]

m = st.columns(4)
m[0].metric("Cells total", EV.render_value(len(rows), "MEASURED"))
m[1].metric("Shown", EV.render_value(len(shown), "MEASURED"))
m[2].metric("Validated", EV.render_value(
    len([r for r in rows if r.get("evidence_status") == "VALIDATED"]), "MEASURED"))
m[3].metric("Distinct statuses", EV.render_value(len(statuses), "MEASURED"))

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

st.divider()
with st.expander("Status vocabulary", expanded=False):
    for badge_html, meaning in SB.legend_rows():
        a, b = st.columns([1, 4])
        a.markdown(badge_html, unsafe_allow_html=True)
        b.caption(meaning)

with st.expander("Cache identity", expanded=False):
    key = CS.cache_key(analysis)
    st.json(key["parts"])
    st.caption(key["rule"])

st.download_button(
    "Download this evidence set as JSON",
    data=json.dumps(shown, indent=2, default=str),
    file_name=f"evidence_{analysis.get('session_id')}.json",
    mime="application/json", key="re_dl")
