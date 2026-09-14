"""
📈 Match Insights — what this video contains, counted honestly.

THIS IS NOT A RANKING
    "Highest measured movement" names a number. "Best player" names a person, and this
    pipeline has no validated criterion for one. The page states counts and availability
    and stops there.

RALLY AND SHOT REPORT PROPOSALS, NOT EVENTS
    Both come from experimental components. A count of candidates is never printed as a
    count of rallies, and a bar of classifier output is labelled a count of predictions.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import ai_coach as AC                           # noqa: E402
from streamlit_app.services import dashboard_state as DSTATE                # noqa: E402
from streamlit_app.services import evidence_service as EV                   # noqa: E402
from streamlit_app.services import identity_service as IDS                  # noqa: E402
from streamlit_app.services import match_analytics_service as MAS           # noqa: E402
from streamlit_app.services import pipeline_service as PS                   # noqa: E402
from streamlit_app.services import player_performance_service as PPS        # noqa: E402
from streamlit_app.services import player_reference as PR                   # noqa: E402
from streamlit_app.services import report_service as RS                     # noqa: E402
from streamlit_app.ui import dashboard_shell as SHELL                       # noqa: E402
from streamlit_app.ui import interactive_charts as IC                       # noqa: E402
from streamlit_app.ui import report_view as RV                              # noqa: E402

analysis = SHELL.setup("Match Insights", "📈")
if analysis is None:
    st.stop()

st.title("📈 Match Insights")

key = DSTATE.cache_key(analysis)   # video-scoped: see dashboard_state.cache_key
records = IDS.identity_records(None) or []


@st.cache_data(ttl=1800, show_spinner=False)
def _data(cache_key: str, session_id: str):
    frames = PS.frame_records(session_id)
    return (PPS.all_bundles(analysis), frames,
            MAS.match_bundle(analysis, frames, IDS.identity_records(analysis) or [],
                             st.session_state.get("video_metadata")))


bundles, frames, match = _data(key["key"], analysis.get("session_id"))
overview = match["overview"]
index = PR.label_index(analysis, records)

# ==================================================================== summary
st.markdown("## Match Summary")
for fact in AC.match_summary(bundles)["facts"]:
    st.markdown(f"- {fact['text']}")

# ==================================================================== overview
st.divider()
st.markdown("## Match Overview")
tiles = RS.match_overview(overview, bundles)
for i in range(0, len(tiles), 4):
    row = st.columns(min(4, len(tiles) - i))
    for column, tile in zip(row, tiles[i:i + 4]):
        SHELL.kpi(tile["label"], tile["text"], available=tile["available"],
                  column=column)
st.caption("These describe what the pipeline processed and detected.")

with st.expander("What this system does not measure", expanded=False):
    st.caption("These are the quantities a viewer most expects a match report to show, "
               "and the ones this pipeline cannot observe. "
               "They are unavailable, never zero.")
    columns = st.columns(len(MAS.NOT_OBSERVED))
    for column, name in zip(columns, MAS.NOT_OBSERVED):
        column.markdown(f"**{name.replace('_', ' ').title()}**")
        column.markdown("<span style='color:#8b949e'>Not available</span>",
                        unsafe_allow_html=True)
    st.caption(overview.get("aggregation_rule", ""))

# ==================================================================== movement
st.divider()
st.markdown("## 👤 Player Movement Summary")
if not bundles:
    st.info("No player tracks were detected in this video.")
else:
    grid = st.columns(2)
    for i, card_key in enumerate(("movement_distance", "average_speed",
                                  "court_coverage", "visibility")):
        with grid[i % 2]:
            series = PR.relabel_series(PPS.chart_series(bundles, card_key), index,
                                       bundles)
            IC.bar(series, height=280, key_suffix=f"mi{i}")
            RV.exclusion_note(series)

# ==================================================================== court
st.divider()
st.markdown("## 🏸 Court Activity")
court = RS.court_points(frames, bundles)
view = st.radio("Court view", ["Heatmap", "Per player"], horizontal=True,
                key="mi_court_view", label_visibility="collapsed")
if court["count"] == 0:
    st.info("No measured court positions were recorded for this video.")
    st.caption("An empty court means nothing was observed there, not that the players "
               "avoided the area.")
elif view == "Heatmap":
    IC.court_heatmap(court, key_suffix="mi")
else:
    IC.court_scatter(court, key_suffix="mi")

# ==================================================================== rally
st.divider()
st.markdown("## 🔁 Rally Analysis")
rally = RS.event_section(overview["cells"].get("rally_candidates"), "rally")
st.info(rally["message"]) if not rally["available"] else st.markdown(rally["message"])
durations = match.get("rally_durations") or {}
points = durations.get("points") or []
if points:
    IC.bar({"card_key": "rally_durations", "title": durations.get("title"),
            "unit": "seconds", "status": durations.get("status"),
            "points": [{"player": p["rally_id"], "value": p["duration"],
                        "unit": "seconds", "status": "MEASURED"} for p in points],
            "excluded": []}, key_suffix="mi_rally")

# ==================================================================== shot
st.divider()
st.markdown("## 🏸 Shot Analysis")
shot = RS.event_section(overview["cells"].get("shot_candidates"), "shot")
if not shot["available"]:
    st.info("Shot classification is currently unavailable for this video. "
            + shot["message"])
else:
    st.markdown(shot["message"])
    rows = match.get("shot_distribution") or []
    if rows:
        IC.bar({"card_key": "shots", "title": "Shot candidates by predicted label",
                "unit": "count", "status": "NOT_VALIDATED",
                "points": [{"player": r.get("label"),
                            "value": r.get("predicted_count"), "unit": "count",
                            "status": r.get("evidence_status", "NOT_VALIDATED")}
                           for r in rows],
                "excluded": []}, key_suffix="mi_shots")
        st.caption("Bar heights are counts of PREDICTIONS, not counts of shots.")

# ==================================================================== availability
st.divider()
st.markdown("## Data Availability")
counts = {}
for bundle in bundles:
    for cell in (bundle.get("cells") or {}).values():
        status = cell.get("evidence_status", "NOT_MEASURED")
        counts[status] = counts.get(status, 0) + 1
IC.status_donut(counts, "Player evidence by status", key_suffix="mi")

# ==================================================================== highest
st.divider()
st.markdown("## Highest Measured Values")
st.caption("These name a measurement, not a player. Tracks without a measurement are "
           "excluded rather than ranked last.")
for card_key in ("movement_distance", "average_speed", "court_coverage"):
    ranking = RS.quality_ranking(bundles, card_key, among_available_only=True)
    row = st.columns([3, 5])
    row[0].markdown(f"**Highest measured {RS.display_name(card_key).lower()}**")
    row[1].caption(ranking["lines"][0] if ranking.get("lines") else "Not available")

# ==================================================================== insights
st.divider()
st.markdown("## 💡 Match Insights")
for line in RS.match_insights(bundles, overview):
    st.markdown(f"- {line}")
st.caption("Insights describe measurements only. They do not describe skill, fitness, "
           "tactics or match quality.")

# ==================================================================== limitations
st.divider()
st.markdown("## ⚠️ Data Quality & Limitations")
RV.limitations_block(RS.limitations(bundles, analysis))

# ==================================================================== evidence
st.divider()
with st.expander("🔎 Advanced Evidence", expanded=False):
    summary = MAS.evidence_summary(match)
    metrics = st.columns(3)
    metrics[0].metric("Evidence cells", EV.render_value(summary["total"], "MEASURED"))
    metrics[1].metric("Validated", EV.render_value(summary["validated"], "MEASURED"))
    metrics[2].metric("Statuses present",
                      EV.render_value(len(summary["counts"]), "MEASURED"))
    IC.status_donut(summary["counts"], "Match evidence by status", key_suffix="mi_adv")
    st.caption(summary["note"])
    st.caption(f"Accuracy: {match['accuracy']}. "
               f"Validated metrics: {match['validated_metrics']}. "
               + match["single_source_rule"])
    st.markdown("**Cache identity**")
    st.json(key["parts"])
    st.caption("Full per-cell evidence, including every evidence_id, is on the "
               "🔬 Advanced Evidence page.")

SHELL.measurement_information()
SHELL.limitations_note()
