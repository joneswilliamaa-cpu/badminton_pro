"""
📊 Movement Analysis — the player report a coach reads, measurement by measurement.

A METRIC THAT WAS NOT MEASURED IS NOT PLOTTED
    It is named beneath the chart with its status. A zero-height bar reads as "this
    player barely moved", which is a different and far more confident claim than "this
    was not observed".

STRUCTURE
    Player Overview → Performance Metrics → Court Activity → Movement Timeline →
    Player Comparison → Key Insights → Data Quality & Limitations →
    Advanced Evidence (collapsed).

    Every sentence and every number comes from `report_service`. This page computes no
    analytic value; the comparison in particular is generated from the measurements
    rather than asked of a model, because the natural way to phrase a comparison is to
    rank, and ranking is the claim the evidence cannot support.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import dashboard_state as DSTATE                # noqa: E402
from streamlit_app.services import display_service as DS                    # noqa: E402
from streamlit_app.services import identity_service as IDS                  # noqa: E402
from streamlit_app.services import pipeline_service as PS                   # noqa: E402
from streamlit_app.services import player_performance_service as PPS        # noqa: E402
from streamlit_app.services import player_reference as PR                   # noqa: E402
from streamlit_app.services import report_service as RS                     # noqa: E402
from streamlit_app.ui import dashboard_shell as SHELL                       # noqa: E402
from streamlit_app.ui import interactive_charts as IC                       # noqa: E402
from streamlit_app.ui import player_selector as SELECT                      # noqa: E402
from streamlit_app.ui import report_view as RV                              # noqa: E402
from streamlit_app.ui import status_badges as SB                            # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402

analysis = SHELL.setup("Movement Analysis", "📊")
if analysis is None:
    st.stop()

st.title("📊 Movement Analysis")

key = DSTATE.cache_key(analysis)   # video-scoped: see dashboard_state.cache_key
records = IDS.identity_records(None) or []


@st.cache_data(ttl=1800, show_spinner=False)
def _data(cache_key: str, session_id: str):
    return PPS.all_bundles(analysis), PS.frame_records(session_id)


bundles, frames = _data(key["key"], analysis.get("session_id"))
if not bundles:
    st.info("No players were detected in this video.")
    st.stop()

chosen = SELECT.multiselect(analysis, bundles, key="mv_players", records=records)
scope = chosen["bundles"] or bundles
index = chosen["mapping"]["index"]
labels = {(b.get("name") or {}).get("track_id"): PR.chart_label(
    (b.get("name") or {}).get("track_id"), index) for b in bundles}
by_label = {v: k for k, v in labels.items()}
by_track = {(b.get("name") or {}).get("track_id"): b for b in bundles}

# ==================================================================== overview
st.markdown("## Player Overview")
st.caption(f"{len(bundles)} player track(s) detected. Each card shows what was measured "
           "for that track. A metric that could not be measured reads “Not available”, "
           "never zero.")
RV.card_grid(RS.all_cards(scope), per_row=min(3, max(1, len(scope))))

# ==================================================================== metrics
st.divider()
st.markdown("## 📈 Performance Metrics")
metrics = ("movement_distance", "average_speed", "maximum_speed", "court_coverage")
icons = {"movement_distance": "🏃", "average_speed": "⚡",
         "maximum_speed": "🔥", "court_coverage": "📍"}
if len(scope) == 1:
    row = st.columns(4)
    for column, card_key in zip(row, metrics):
        SHELL.metric_card(RS.display_name(card_key),
                          (scope[0].get("cells") or {}).get(card_key),
                          icons[card_key], column=column)

grid = st.columns(2)
for i, card_key in enumerate(metrics):
    with grid[i % 2]:
        series = PR.relabel_series(PPS.chart_series(scope, card_key), index, scope)
        IC.bar(series, height=280, key_suffix=f"mv{i}")
        RV.exclusion_note(series)
        if not series.get("points"):
            st.caption("⚪ Not available for plotting. The metric is excluded rather "
                       "than shown as zero.")

# ==================================================================== court
st.divider()
st.markdown("## 🏸 Court Activity")
court = RS.court_points(frames, scope)
view = st.radio("Court view", ["Heatmap", "Per player"], horizontal=True,
                key="mv_court_view", label_visibility="collapsed")
if court["count"] == 0:
    st.info("No measured court positions were recorded for the selected players.")
    st.caption("An empty court means nothing was observed there, not that the players "
               "avoided the area.")
elif view == "Heatmap":
    IC.court_heatmap(court, key_suffix="mv")
else:
    IC.court_scatter(court, key_suffix="mv")

# ==================================================================== timeline
st.divider()
st.markdown("## 📉 Movement Timeline")
controls = st.columns(2)
who = controls[0].selectbox("Player", list(by_label), key="mv_tl_player")
metric = controls[1].selectbox("Metric", ["Court speed", "Court position Y"],
                               key="mv_tl_metric")
picked = by_track[by_label[who]]
timeline = PPS.movement_timeline(frames, picked["player_id"])
if timeline["status"] != "MEASURED":
    st.info(DS.empty_state(timeline["status"]))
else:
    rows = timeline["speeds"] if metric == "Court speed" else timeline["samples"]
    field = "speed_mps" if metric == "Court speed" else "y"
    unit = "meters_per_second" if metric == "Court speed" else "meters"
    IC.timeline(rows, field, unit, f"{metric} — {who}", time_key="timestamp",
                gap_count=timeline.get("gap_frames"))
    st.caption(f"{timeline['sample_count']} samples, {timeline['gap_frames']} gap "
               f"frames. " + timeline["no_interpolation"])
    st.caption(timeline["impossible_speed_note"])

# ==================================================================== comparison
st.divider()
st.markdown("## ⚖️ Player Comparison")
st.caption("Computed directly from the measurements. It states what was measured and "
           "what was not, and never ranks players.")
pair = st.columns(2)
left = pair[0].selectbox("First player", list(by_label), index=0, key="mv_cmp_a")
right = pair[1].selectbox("Second player", list(by_label),
                          index=min(1, len(by_label) - 1), key="mv_cmp_b")
if left == right:
    st.info("Select two different players to compare.")
else:
    RV.comparison_report(RS.comparison(by_track[by_label[left]],
                                       by_track[by_label[right]]))

# ==================================================================== insights
st.divider()
st.markdown("## 💡 Key Insights")
for line in RS.insights(scope):
    st.markdown(f"- {line}")
st.caption("Insights describe measurements only. They do not describe skill, fitness, "
           "tactics or match quality.")

# ==================================================================== limitations
st.divider()
st.markdown("## ⚠️ Data Quality & Limitations")
RV.limitations_block(RS.limitations(scope, analysis))

# ==================================================================== evidence
st.divider()
with st.expander("🔎 Advanced Evidence", expanded=False):
    st.caption("Every measurement behind this report, unrounded, with its status and "
               "provenance. This is the audit trail; the report above is a reading of "
               "it.")
    for bundle in scope:
        st.markdown(f"**{RS.pretty_name((bundle.get('name') or {}).get('display'))}**")
        for cell in (bundle.get("cells") or {}).values():
            audit = st.columns([3, 2, 3])
            audit[0].markdown(cell.get("label") or cell.get("metric_name"))
            audit[1].markdown(f"<span class='cell'>{SAFE.text(DS.exact_value(cell))}</span>",
                              unsafe_allow_html=True)
            audit[2].markdown(SB.badge(cell.get("evidence_status")),
                              unsafe_allow_html=True)
            audit[0].caption(f"`{cell.get('evidence_id')}`")
            audit[2].caption(str((cell.get("provenance") or {}).get("component")
                                 or "—"))
        st.divider()
    st.markdown("**Cache identity**")
    st.json(key["parts"])

SHELL.measurement_information()
SHELL.limitations_note()
