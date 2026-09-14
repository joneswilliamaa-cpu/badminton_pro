"""
🗺️ Court Analysis — where movement was actually measured.

AN EMPTY REGION MEANS NOTHING WAS OBSERVED THERE
    It does not mean the player avoided it. No smoothing, no density floor, no
    interpolation: a filled-in heatmap looks like better data than a sparse one and
    cannot be told apart from it afterwards.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import dashboard_state as DSTATE                # noqa: E402
from streamlit_app.services import identity_service as IDS                  # noqa: E402
from streamlit_app.services import pipeline_service as PS                   # noqa: E402
from streamlit_app.services import player_performance_service as PPS        # noqa: E402
from streamlit_app.services import player_reference as PR                   # noqa: E402
from streamlit_app.services import report_service as RS                     # noqa: E402
from streamlit_app.services import visual_descriptor as VD                  # noqa: E402
from streamlit_app.ui import dashboard_shell as SHELL                       # noqa: E402
from streamlit_app.ui import interactive_charts as IC                       # noqa: E402
from streamlit_app.ui import player_selector as SELECT                      # noqa: E402
from streamlit_app.ui import report_view as RV                              # noqa: E402

analysis = SHELL.setup("Court Analysis", "🗺️")
if analysis is None:
    st.stop()

st.title("🗺️ Court Analysis")

key = DSTATE.cache_key(analysis)   # video-scoped: see dashboard_state.cache_key
records = IDS.identity_records(None) or []


@st.cache_data(ttl=1800, show_spinner=False)
def _data(cache_key: str, session_id: str):
    return PPS.all_bundles(analysis), PS.frame_records(session_id)


bundles, frames = _data(key["key"], analysis.get("session_id"))
if not bundles:
    st.info("No players were detected in this video.")
    st.stop()

chosen = SELECT.multiselect(analysis, bundles, key="court_players", records=records)
scope = chosen["bundles"] or bundles

# ==================================================================== heatmap
court = RS.court_points(frames, scope)
view = st.radio("Court view", ["Heatmap", "Per player"], horizontal=True,
                key="court_view", label_visibility="collapsed")
if court["count"] == 0:
    st.info("No measured positions were recorded for the selected players.")
    st.caption("An empty court means nothing was observed, not that the players "
               "avoided the area.")
elif view == "Heatmap":
    IC.court_heatmap(court, key_suffix="ca")
else:
    IC.court_scatter(court, key_suffix="ca")

st.caption(f"Court geometry: {VD.COURT_WIDTH_M} m × {VD.COURT_LENGTH_M} m, derived "
           f"from court coordinates rather than image pixels.")

# ==================================================================== summary
st.divider()
st.markdown("## Measured Court Position")
positions = {t: VD.describe_position(p)
             for t, p in VD.points_by_track(frames, scope).items()}
index = chosen["mapping"]["index"]

for bundle in scope:
    track = (bundle.get("name") or {}).get("track_id")
    position = positions.get(track) or {}
    row = st.columns([3, 2, 2, 4])
    row[0].markdown(f"**{PR.chart_label(track, index)}**")
    side = (position.get("side") or {}).get("position") or "UNAVAILABLE"
    depth = (position.get("depth") or {}).get("position") or "UNAVAILABLE"
    row[1].markdown(f"↔ {side}")
    row[2].markdown(f"↕ {depth}")
    row[3].caption(VD.position_sentence(position, PR.chart_label(track, index))
                   if position else "No measured court positions for this track.")

    fractions = (position.get("side") or {}).get("fractions")
    if fractions:
        share = st.columns(len(fractions))
        for column, (region, value) in zip(share, sorted(fractions.items())):
            column.caption(f"📍 {region.title()}: {value * 100:.0f}%")

st.caption(VD.DESCRIPTOR_RULE)
st.caption(VD.NOT_A_HABIT)

# ==================================================================== coverage
st.divider()
st.markdown("## Court Coverage")
series = PR.relabel_series(PPS.chart_series(scope, "court_coverage"), index, scope)
IC.bar(series, key_suffix="ca_cov")
RV.exclusion_note(series)

SHELL.measurement_information()
SHELL.limitations_note()
