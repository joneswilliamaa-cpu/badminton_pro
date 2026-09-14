"""
📊 Match Analysis Report — the match a coach reads.

Structure: overview → player movement → court activity → rally → shot → insights →
limitations → Advanced Evidence (collapsed).

No analytics are computed here. Rally and shot sections report what an experimental
component PROPOSED, in words that distinguish a proposal from an event: a count of
candidates is never printed as a count of rallies, and a measured zero is never printed
as though the match contained none.
"""
from __future__ import annotations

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
from streamlit_app.services import player_performance_service as PPS      # noqa: E402
from streamlit_app.services import report_service as RS                   # noqa: E402
from streamlit_app.services import session_service as SS                  # noqa: E402
from streamlit_app.ui import components as C                              # noqa: E402
from streamlit_app.ui import interactive_charts as IC                     # noqa: E402
from streamlit_app.ui import player_view as PV                            # noqa: E402
from streamlit_app.ui import report_view as RV                            # noqa: E402
from streamlit_app.ui import status_badges as SB                          # noqa: E402

st.set_page_config(page_title="Match Analysis Report", page_icon="📊", layout="wide")
SS.init(st.session_state)
PV.css()
RV.css()

st.title("📊 Match Analysis Report")

analysis = st.session_state.get("analysis")
if not analysis:
    C.no_analysis_notice()
    st.stop()

key = CS.cache_key(analysis)
identity = IDS.identity_records(analysis) or []


@st.cache_data(ttl=1800, show_spinner=False)
def _data(cache_key: str, session_id: str):
    records = PS.frame_records(session_id)
    bundle = MAS.match_bundle(analysis, records, identity,
                              st.session_state.get("video_metadata"))
    return bundle, records


bundle, records = _data(key["key"], analysis.get("session_id"))
overview = bundle["overview"]
players = bundle["players"]

# ==================================================================== overview
st.markdown("## Match Overview")
RV.overview_tiles(RS.match_overview(overview, players))
st.caption("These describe what the pipeline processed and detected.")

# Naming what cannot be seen is part of the report, not an omission from it. A match
# dashboard that simply lacks a score reads as a dashboard that has not loaded yet.
with st.expander("What this system does not measure", expanded=False):
    st.caption("These are the quantities a viewer most expects a match report to show, "
               "and the ones this pipeline cannot observe. "
               "They are unavailable, never zero.")
    cols = st.columns(len(MAS.NOT_OBSERVED))
    for col, name in zip(cols, MAS.NOT_OBSERVED):
        col.markdown(f"**{name.replace('_', ' ').title()}**")
        col.markdown("<span style='color:#8b949e'>Not available</span>",
                     unsafe_allow_html=True)
    st.caption(overview.get("aggregation_rule", ""))

# ==================================================================== movement
st.divider()
st.markdown("## 👤 Player Movement Summary")
if not players:
    st.info("No player tracks were detected in this video.")
else:
    RV.card_grid(RS.all_cards(players), per_row=min(3, len(players)))
    grid = st.columns(2)
    for i, k in enumerate(("movement_distance", "average_speed",
                           "court_coverage", "visibility")):
        with grid[i % 2]:
            series = PPS.chart_series(players, k)
            IC.bar(series, height=280, key_suffix=f"m{i}")
            RV.exclusion_note(series)

# ==================================================================== court
st.divider()
st.markdown("## 🏸 Court Activity")
court = RS.court_points(records, players)
view = st.radio("Court view", ["Heatmap", "Per player"], horizontal=True,
                key="m_court_view", label_visibility="collapsed")
if view == "Heatmap":
    IC.court_heatmap(court, key_suffix="match")
else:
    IC.court_scatter(court, key_suffix="match")

# ==================================================================== rally
st.divider()
st.markdown("## 🔁 Rally Analysis")
rally = RS.event_section(overview["cells"].get("rally_candidates"), "rally")
st.info(rally["message"]) if not rally["available"] else st.markdown(rally["message"])
durations = bundle.get("rally_durations") or {}
points = durations.get("points") or []
if points:
    IC.bar({"card_key": "rally_durations", "title": durations.get("title"),
            "unit": "seconds", "status": durations.get("status"),
            "points": [{"player": p["rally_id"], "value": p["duration"],
                        "unit": "seconds", "status": "MEASURED",
                        "evidence_id": p["rally_id"]} for p in points],
            "excluded": []}, key_suffix="rally")

# ==================================================================== shot
st.divider()
st.markdown("## 🏸 Shot Analysis")
shot = RS.event_section(overview["cells"].get("shot_candidates"), "shot")
if not shot["available"]:
    st.info("Shot classification is currently unavailable for this video. "
            + shot["message"])
else:
    st.markdown(shot["message"])
    rows = bundle.get("shot_distribution") or []
    if rows:
        IC.bar({"card_key": "shots", "title": "Shot candidates by predicted label",
                "unit": "count", "status": "NOT_VALIDATED",
                "points": [{"player": r.get("label"),
                            "value": r.get("predicted_count"), "unit": "count",
                            "status": r.get("evidence_status", "NOT_VALIDATED"),
                            "evidence_id": f"shot_label_{r.get('label')}"}
                           for r in rows],
                "excluded": []}, key_suffix="shots")
        st.caption("Bar heights are counts of PREDICTIONS, not counts of shots.")

# ==================================================================== insights
st.divider()
st.markdown("## 💡 Match Insights")
for line in RS.match_insights(players, overview):
    st.markdown(f"- {line}")

# ==================================================================== limitations
st.divider()
st.markdown("## ⚠️ Data Quality & Limitations")
RV.limitations_block(RS.limitations(players, analysis))

# ==================================================================== evidence
st.divider()
with st.expander("🔎 Advanced Evidence", expanded=False):
    summary = MAS.evidence_summary(bundle)
    m = st.columns(3)
    m[0].metric("Evidence cells", EV.render_value(summary["total"], "MEASURED"))
    m[1].metric("Validated", EV.render_value(summary["validated"], "MEASURED"))
    m[2].metric("Statuses present", EV.render_value(len(summary["counts"]), "MEASURED"))
    IC.status_donut(summary["counts"], "Match evidence by status", key_suffix="match")
    st.caption(summary["note"])
    st.caption(f"Accuracy: {bundle['accuracy']}. "
               f"Validated metrics: {bundle['validated_metrics']}. "
               + bundle["single_source_rule"])
    st.markdown("**Cache identity**")
    st.json(key["parts"])
    st.caption("Full per-cell evidence, including every identifier, is on the "
               "🔬 Raw Evidence page.")

C.not_validated_notice()
