"""
🏠 Dashboard — what this video contains, at a glance.

ONLY WHAT EXISTS IS SHOWN
    A KPI is rendered only when the measurement behind it exists. There is no default,
    no placeholder and no zero standing in for an absence: a zero in a headline figure
    reads as an observation, and here it would be the opposite of one.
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
from streamlit_app.services import display_service as DS                    # noqa: E402
from streamlit_app.services import identity_service as IDS                  # noqa: E402
from streamlit_app.services import pipeline_service as PS                   # noqa: E402
from streamlit_app.services import player_performance_service as PPS        # noqa: E402
from streamlit_app.services import player_reference as PR                   # noqa: E402
from streamlit_app.services import report_service as RS                     # noqa: E402
from streamlit_app.ui import dashboard_shell as SHELL                       # noqa: E402

analysis = SHELL.setup("Dashboard", "🏠")
if analysis is None:
    st.stop()

st.title("🏸 AI Badminton Analytics")
st.caption("Video-Based Player Movement & Match Analysis")

key = DSTATE.cache_key(analysis)   # video-scoped: see dashboard_state.cache_key
records = IDS.identity_records(None) or []


@st.cache_data(ttl=1800, show_spinner=False)
def _data(cache_key: str, session_id: str):
    return PPS.all_bundles(analysis), PS.frame_records(session_id)


bundles, frames = _data(key["key"], analysis.get("session_id"))

# ==================================================================== status bar
status = st.columns(5)
SHELL.kpi("Video", os.path.basename(str(analysis.get("video") or "")) or "—",
          "🎥", column=status[0])
SHELL.kpi("Players Detected", str(len(bundles)), "👥", column=status[1])

duration = None
for bundle in bundles:
    cell = (bundle.get("cells") or {}).get("tracking_duration")
    if DS.is_showable(cell):
        duration = max(duration or 0.0, float(cell["value"]))
SHELL.kpi("Longest Track", DS.format_number(duration, "seconds") if duration
          else "Not available", "⏱", available=bool(duration), column=status[2])

measured = sum(1 for b in bundles for c in (b.get("cells") or {}).values()
               if DS.is_showable(c))
SHELL.kpi("Measured Metrics", str(measured), "📊", column=status[3])

model = AC.model_state()
SHELL.kpi("AI Coach", AC.DECLARED_MODEL if model["ready"] else model["status"],
          "🤖", available=model["ready"], column=status[4])

# ==================================================================== overview
st.divider()
st.markdown("## Match Overview")
if not bundles:
    st.info("No players were detected in this video.")
    st.stop()

cards = st.columns(4)
SHELL.kpi("Players", str(len(bundles)), "👥", column=cards[0])

distances = [c["value"] for b in bundles
             for c in [(b.get("cells") or {}).get("movement_distance")]
             if DS.is_showable(c)]
SHELL.kpi("Total Measured Movement",
          DS.format_number(sum(distances), "meters") if distances
          else "Not available", "🏃", available=bool(distances), column=cards[1])

speeds = [c["value"] for b in bundles
          for c in [(b.get("cells") or {}).get("maximum_speed")]
          if DS.is_showable(c)]
SHELL.kpi("Highest Measured Speed",
          DS.format_number(max(speeds), "meters_per_second") if speeds
          else "Not available", "⚡", available=bool(speeds), column=cards[2])

court = RS.court_points(frames, bundles)
SHELL.kpi("Court Positions", str(court["count"]) if court["count"]
          else "Not available", "📍", available=bool(court["count"]),
          column=cards[3])

if not distances:
    st.caption("Movement distance was not measured for any track, so no total is "
               "shown. It is not reported as zero.")
elif len(distances) < len(bundles):
    # A total over three of five tracks reads as the total for the match. Saying how
    # many tracks it covers is the difference between a headline and a false one.
    st.caption(f"The total covers the {len(distances)} of {len(bundles)} tracks with a "
               f"measured movement distance. Tracks without one are excluded, not "
               f"counted as zero, so this is not a match total.")
else:
    st.caption(f"The total covers all {len(bundles)} detected tracks. It is a sum of "
               f"per-track measurements, not a match statistic.")

# ==================================================================== player cards
st.divider()
st.markdown("## Players")
index = PR.label_index(analysis, records)
grid = st.columns(min(3, len(bundles)))
for i, bundle in enumerate(bundles):
    track = (bundle.get("name") or {}).get("track_id")
    with grid[i % len(grid)]:
        st.markdown(f"**{PR.chart_label(track, index)}**")
        st.caption(f"`{track}`")
        for card_key, icon in (("movement_distance", "🏃"),
                               ("average_speed", "⚡"),
                               ("court_coverage", "📍")):
            cell = (bundle.get("cells") or {}).get(card_key)
            SHELL.metric_card(RS.display_name(card_key), cell, icon)
        st.divider()

# ==================================================================== actions
st.markdown("## Quick Actions")
# Named destinations rather than `st.page_link`: page_link requires the multipage
# runtime and raises under the test harness, so it could not be verified. The sidebar
# provides the actual navigation; these name where to go.
actions = st.columns(4)
for column, (icon, title, page) in zip(actions, (
        ("📊", "Analyze Players", "Movement Analysis"),
        ("⚖️", "Compare Players", "Player Comparison"),
        ("🤖", "Ask AI Coach", "AI Coach"),
        ("🗺️", "View Court Movement", "Court Analysis"))):
    column.markdown(f"**{icon} {title}**")
    column.caption(f"Open **{page}** in the sidebar.")

SHELL.limitations_note()
