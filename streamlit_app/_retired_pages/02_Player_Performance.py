"""
🏸 Player Performance Analysis — the report a coach reads.

Structure: overview cards → charts → court activity → comparison → insights →
limitations → Advanced Evidence (collapsed).

Every sentence and every number comes from `report_service`, which templates them from
the evidence bundle. This page computes no analytics value, and renders no metric whose
status forbids one. The comparison in particular is deterministic: it is generated from
the measurements rather than asked of a model, because the natural way to phrase a
comparison is to rank, and ranking is the claim the evidence cannot support.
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
from streamlit_app.services import pipeline_service as PS                 # noqa: E402
from streamlit_app.services import player_performance_service as PPS      # noqa: E402
from streamlit_app.services import report_service as RS                   # noqa: E402
from streamlit_app.services import session_service as SS                  # noqa: E402
from streamlit_app.ui import components as C                              # noqa: E402
from streamlit_app.ui import interactive_charts as IC                     # noqa: E402
from streamlit_app.ui import player_view as PV                            # noqa: E402
from streamlit_app.ui import report_view as RV                            # noqa: E402
from streamlit_app.ui import status_badges as SB                          # noqa: E402

st.set_page_config(page_title="Player Performance Analysis", page_icon="🏸",
                   layout="wide")
SS.init(st.session_state)
PV.css()
RV.css()

st.title("🏸 Player Performance Analysis")

analysis = st.session_state.get("analysis")
if not analysis:
    C.no_analysis_notice()
    st.stop()

key = CS.cache_key(analysis)
identity = IDS.identity_records(analysis) or []


@st.cache_data(ttl=1800, show_spinner=False)
def _data(cache_key: str, session_id: str):
    return PPS.all_bundles(analysis, identity), PS.frame_records(session_id)


bundles, records = _data(key["key"], analysis.get("session_id"))
if not bundles:
    st.info("No players were detected in this video.")
    st.stop()

cards = RS.all_cards(bundles)
names = [c["name"] for c in cards]
by_name = {c["name"]: b for c, b in zip(cards, bundles)}

# ==================================================================== overview
st.markdown("## Player Overview")
st.caption(f"{len(cards)} player track(s) detected. Each card shows what was measured "
           "for that track. A metric that could not be measured reads “Not available”, "
           "never zero.")
RV.card_grid(cards, per_row=min(3, len(cards)))

# ==================================================================== charts
st.divider()
st.markdown("## 📈 Performance Metrics")
chosen = st.multiselect("Players to include", names, default=names, key="rep_players")
picked = [by_name[n] for n in chosen] or bundles

grid = st.columns(2)
for i, (metric_key, _title, _unit) in enumerate(PPS.CHART_METRICS):
    with grid[i % 2]:
        series = PPS.chart_series(picked, metric_key)
        IC.bar(series, height=280, key_suffix=f"rep{i}")
        RV.exclusion_note(series)

# ==================================================================== court
st.divider()
st.markdown("## 🏸 Court Activity")
court = RS.court_points(records, picked)
view = st.radio("Court view", ["Heatmap", "Per player"], horizontal=True,
                key="rep_court_view", label_visibility="collapsed")
if view == "Heatmap":
    IC.court_heatmap(court, key_suffix="rep")
else:
    IC.court_scatter(court, key_suffix="rep")

# ==================================================================== timeline
st.divider()
st.markdown("## 📉 Movement Timeline")
who = st.selectbox("Player", names, key="rep_tl_player")
metric = st.selectbox("Metric", ["Court speed", "Court position Y"], key="rep_tl_metric")
tl = PPS.movement_timeline(records, by_name[who]["player_id"])
if tl["status"] != "MEASURED":
    st.info(DS.empty_state(tl["status"]))
else:
    rows = tl["speeds"] if metric == "Court speed" else tl["samples"]
    field = "speed_mps" if metric == "Court speed" else "y"
    unit = "meters_per_second" if metric == "Court speed" else "meters"
    IC.timeline(rows, field, unit, f"{metric} — {who}", time_key="timestamp",
                gap_count=tl.get("gap_frames"))
    st.caption(f"{tl['sample_count']} samples, {tl['gap_frames']} gap frames. "
               + tl["no_interpolation"])

# ==================================================================== comparison
st.divider()
st.markdown("## ⚖️ Player Comparison")
st.caption("Computed directly from the measurements. It states what was measured and "
           "what was not, and never ranks players.")
c1, c2 = st.columns(2)
left = c1.selectbox("First player", names, index=0, key="rep_cmp_a")
right = c2.selectbox("Second player", names, index=min(1, len(names) - 1),
                     key="rep_cmp_b")
if left == right:
    st.info("Select two different players to compare.")
else:
    RV.comparison_report(RS.comparison(by_name[left], by_name[right]))

# ==================================================================== insights
st.divider()
st.markdown("## 💡 Key Insights")
for line in RS.insights(picked):
    st.markdown(f"- {line}")
st.caption("Insights describe measurements only. They do not describe skill, fitness, "
           "tactics or match quality.")

# ==================================================================== limitations
st.divider()
st.markdown("## ⚠️ Data Quality & Limitations")
RV.limitations_block(RS.limitations(picked, analysis))

# ==================================================================== evidence
st.divider()
with st.expander("🔎 Advanced Evidence", expanded=False):
    st.caption("Every measurement behind this report, unrounded, with its status and "
               "provenance. This is the audit trail; the report above is a reading of it.")
    for b in picked:
        st.markdown(f"**{RS.pretty_name((b.get('name') or {}).get('display'))}**")
        for cell in (b.get("cells") or {}).values():
            e1, e2, e3 = st.columns([3, 2, 3])
            e1.markdown(cell.get("label") or cell.get("metric_name"))
            e2.markdown(f"<span class='cell'>{DS.exact_value(cell)}</span>",
                        unsafe_allow_html=True)
            e3.markdown(SB.badge(cell.get("evidence_status")), unsafe_allow_html=True)
            e1.caption(f"`{cell.get('evidence_id')}`")
            e3.caption(str((cell.get("provenance") or {}).get("component") or "—"))
        st.divider()
    st.markdown("**Cache identity**")
    st.json(key["parts"])

C.not_validated_notice()
