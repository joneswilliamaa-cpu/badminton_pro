"""
👤 Player Selector — pick a player by what they were wearing, see their measurements.

THE LABEL IS A CONVENIENCE, NOT A CLAIM
    "🟡 Yellow Shirt — Track 2" is a nicer way to say track_2. The track id stays in the
    label because it is the part that is always unique and always true; the colour is the
    part that helps a person find the right row.

    When a colour is shared by two tracks it is dropped from the label entirely. A label
    that reads as a unique reference and is not one is worse than no label.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import cache_service as CS                      # noqa: E402
from streamlit_app.services import comparability as CP                      # noqa: E402
from streamlit_app.services import display_service as DS                    # noqa: E402
from streamlit_app.services import identity_mapping as IM                   # noqa: E402
from streamlit_app.services import identity_service as IDS                  # noqa: E402
from streamlit_app.services import measurement_quality as MQ                # noqa: E402
from streamlit_app.services import pipeline_service as PS                   # noqa: E402
from streamlit_app.services import player_performance_service as PPS        # noqa: E402
from streamlit_app.services import player_reference as PR                   # noqa: E402
from streamlit_app.services import report_service as RS                     # noqa: E402
from streamlit_app.services import session_service as SS                    # noqa: E402
from streamlit_app.ui import components as C                                # noqa: E402
from streamlit_app.ui import interactive_charts as IC                       # noqa: E402
from streamlit_app.ui import player_view as PV                              # noqa: E402
from streamlit_app.ui import report_view as RV                              # noqa: E402
from streamlit_app.ui import status_badges as SB                            # noqa: E402

st.set_page_config(page_title="Player Selector", page_icon="👤", layout="wide")
SS.init(st.session_state)
PV.css()
RV.css()

st.title("👤 Select Player")
st.caption(PR.APPEARANCE_IS_NOT_IDENTITY)

analysis = st.session_state.get("analysis")
if not analysis:
    C.no_analysis_notice()
    st.stop()

key = CS.cache_key(analysis)
records = IDS.identity_records(None) or []


@st.cache_data(ttl=1800, show_spinner=False)
def _data(cache_key: str, session_id: str):
    return (PPS.all_bundles(analysis, IDS.identity_records(analysis) or []),
            PS.frame_records(session_id))


bundles, frames = _data(key["key"], analysis.get("session_id"))
if not bundles:
    st.info("No players were detected in this video.")
    st.stop()

index = PR.label_index(analysis, records)
if not index["appearance_available"]:
    st.info("Appearance information is not available for this video, so players are "
            "listed by track id.")
    if index["rejected_count"]:
        st.caption(f"{index['rejected_count']} appearance record(s) exist on disk but "
                   f"belong to other videos. They are not imported.")

# ==================================================================== selector
options = {}
for b in bundles:
    track = (b.get("name") or {}).get("track_id")
    options[PR.chart_label(track, index)] = b
picked = st.selectbox("Player", list(options), key="sel_player")
bundle = options[picked]
track_id = (bundle.get("name") or {}).get("track_id")
mapping = IM.by_track(analysis, track_id, records)

if index["tally"]:
    shared = {c: n for c, n in index["tally"].items() if n > 1}
    if shared:
        st.caption("Colours shared by more than one track are not used as labels: "
                   + ", ".join(f"{c} ×{n}" for c, n in sorted(shared.items()))
                   + ". Those tracks are listed by track id.")

# ==================================================================== player card
st.divider()
st.markdown("## Player Card")
c1, c2 = st.columns([1, 2])

with c1:
    st.markdown(f"### {picked}")
    st.caption(f"Track id: `{track_id}`")
    if mapping:
        st.caption(f"Scoped key: `{mapping['player_key']}`")
        for name, label in (("shirt_color", "Shirt"), ("shorts_color", "Shorts"),
                            ("shoe_color", "Shoes"),
                            ("jersey_number", "Jersey Number")):
            a = (mapping["attributes"] or {}).get(name) or {}
            row = st.columns([1, 1])
            row[0].markdown(f"**{label}**")
            if a.get("available"):
                row[1].markdown(str(a["value"]))
            else:
                row[1].markdown(f"<span style='color:#8b949e'>{a.get('status')}</span>",
                                unsafe_allow_html=True)
        st.markdown(f"**Identity status** — {mapping['identity_status']}")
        st.caption(IM.STATUS_MEANING.get(mapping["identity_status"], ""))
    else:
        st.info("No appearance record exists for this track in this video.")

with c2:
    st.markdown("### Analytics")
    for card_key in ("tracking_duration", "movement_distance", "average_speed",
                     "maximum_speed", "court_coverage", "visibility"):
        cell = (bundle.get("cells") or {}).get(card_key)
        m = st.columns([2, 2, 3])
        m[0].markdown(f"**{RS.display_name(card_key)}**")
        m[1].markdown(DS.display_value(cell))
        m[2].markdown(SB.badge((cell or {}).get("evidence_status")),
                      unsafe_allow_html=True)

# ==================================================================== visuals
st.divider()
st.markdown("## Visuals")
timeline = PPS.movement_timeline(frames, bundle["player_id"])
if timeline["status"] == "MEASURED":
    IC.timeline(timeline["speeds"], "speed_mps", "meters_per_second",
                f"Court speed — {picked}", time_key="timestamp",
                gap_count=timeline.get("gap_frames"))
    st.caption(f"{timeline['sample_count']} samples, {timeline['gap_frames']} gap "
               f"frames. " + timeline["no_interpolation"])
else:
    st.info(DS.empty_state(timeline["status"]))

court = RS.court_points(frames, [bundle])
IC.court_heatmap(court, key_suffix="sel")

st.markdown("### Movement across all tracks")
series = PR.relabel_series(PPS.chart_series(bundles, "movement_distance"),
                           index, bundles)
IC.bar(series, key_suffix="sel", highlight=picked)
st.caption(series.get("relabel_note", ""))

# ==================================================================== limitations
st.divider()
st.markdown("## ⚠️ Limitations")
quality = MQ.metric_quality(bundle, "movement_distance")
notes = list(RS.limitations([bundle], analysis)["notes"])
notes.append(f"Measurement quality: {MQ.display(quality['quality'])['label']}. "
             + MQ.display(quality["quality"])["meaning"])
if mapping is None:
    notes.append("No appearance record exists for this track, so it is identified by "
                 "track id only.")
RV.limitations_block({"heading": "Limitations", "notes": notes})
st.caption(PR.NOT_ABILITY)

with st.expander("🔎 Evidence", expanded=False):
    for cell in (bundle.get("cells") or {}).values():
        e = st.columns([3, 2, 3])
        e[0].markdown(cell.get("label") or cell.get("metric_name"))
        e[1].markdown(f"<span class='cell'>{DS.exact_value(cell)}</span>",
                      unsafe_allow_html=True)
        e[2].caption(f"`{cell.get('evidence_id')}`")
    if mapping:
        st.markdown("**Appearance evidence**")
        st.json({k: {"value": a.get("value"), "status": a.get("status"),
                     "evidence_ids": a.get("evidence_ids")}
                 for k, a in (mapping["attributes"] or {}).items()})

C.not_validated_notice()
