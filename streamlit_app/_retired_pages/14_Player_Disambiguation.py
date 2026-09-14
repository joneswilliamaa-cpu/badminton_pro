"""
🔍 Player Disambiguation — when a description matches more than one track.

THE SYSTEM DOES NOT CHOOSE. THE READER DOES.
    When "the player in yellow" matches two tracks, this page shows both with everything
    that distinguishes them and waits. Auto-selecting the first, the most confident or
    the longest-tracked would produce a real player's numbers under a description that
    fits someone else - and nothing on the screen would look wrong.

A SELECTION IS SCOPED TO THIS VIDEO AND EXPIRES WITH IT.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import cache_service as CS                      # noqa: E402
from streamlit_app.services import display_service as DS                    # noqa: E402
from streamlit_app.services import identity_mapping as IM                   # noqa: E402
from streamlit_app.services import identity_service as IDS                  # noqa: E402
from streamlit_app.services import pipeline_service as PS                   # noqa: E402
from streamlit_app.services import player_performance_service as PPS        # noqa: E402
from streamlit_app.services import player_reference as PR                   # noqa: E402
from streamlit_app.services import report_service as RS                     # noqa: E402
from streamlit_app.services import session_service as SS                    # noqa: E402
from streamlit_app.services import visual_descriptor as VD                  # noqa: E402
from streamlit_app.ui import components as C                                # noqa: E402
from streamlit_app.ui import player_view as PV                              # noqa: E402
from streamlit_app.ui import report_view as RV                              # noqa: E402
from streamlit_app.ui import status_badges as SB                            # noqa: E402

st.set_page_config(page_title="Player Disambiguation", page_icon="🔍", layout="wide")
SS.init(st.session_state)
PV.css()
RV.css()

st.title("🔍 Player Disambiguation")
st.caption(VD.TEMPORARY_REFERENCE)

analysis = st.session_state.get("analysis")
if not analysis:
    C.no_analysis_notice()
    st.stop()

key = CS.cache_key(analysis)
records = IDS.identity_records(None) or []


@st.cache_data(ttl=1800, show_spinner=False)
def _data(cache_key: str, session_id: str):
    return PPS.all_bundles(analysis), PS.frame_records(session_id)


bundles, frames = _data(key["key"], analysis.get("session_id"))
mapped = IM.mapping(analysis, records)

# A selection made in other footage is not a reference here. Checked on every render,
# so a video change cannot leave a stale player silently in scope.
selection = VD.current_selection(st.session_state.get(VD.STATE_KEY), analysis)
if selection["status"] in (VD.CLEARED_VIDEO_CHANGED, VD.CLEARED_ANALYSIS_CHANGED):
    st.session_state[VD.STATE_KEY] = None
    st.warning("⚠️ " + selection["message"])

if not mapped["players"]:
    st.info("Appearance information is not available for this video, so visual "
            "disambiguation is not possible. Players can still be selected by track id "
            "on the Player Selector page.")
    if mapped["rejected_count"]:
        st.caption(f"{mapped['rejected_count']} appearance record(s) belong to other "
                   f"videos and are not imported.")
    st.stop()

positions = {track: VD.describe_position(points)
             for track, points in VD.points_by_track(frames, bundles).items()}
described = VD.describe_all(mapped["players"], positions)

# ==================================================================== descriptors
st.markdown("## Minimal unique descriptors")
st.caption("The shortest description that picks out one track in this video. A longer "
           "descriptor is not a better one.")
for player in mapped["players"]:
    d = described["descriptors"][player["player_key"]]
    row = st.columns([4, 2, 4])
    row[0].markdown(f"**{d['label']}**")
    row[1].caption(f"Level {d['level']} — {d['level_name']}")
    row[2].caption(d["why"])
st.caption(VD.DESCRIPTOR_RULE)

# ==================================================================== search
st.divider()
st.markdown("## Find a player")
question = st.text_input(
    "Describe the player",
    placeholder="yellow shirt with black shorts on the left",
    key="vd_question")

if question.strip():
    result = VD.resolve(analysis, question, records, frames, bundles)
    st.caption(f"Filters applied: colours {result['filters']['colours'] or '—'}, "
               f"positions {result['filters']['positions'] or '—'}")

    if result["status"] == PR.RESOLVED:
        st.success(f"Resolved: **{(result.get('label') or {}).get('label')}** "
                   f"({result['track_id']})")
        st.session_state["vd_last_resolved"] = result["player_key"]

    elif result["status"] == PR.AMBIGUOUS:
        st.warning(f"⚠️ {result['message']}")
        st.caption("Select the player you meant. The system will not choose for you.")
        cards = result["candidates"]
        cols = st.columns(min(3, len(cards)))
        for col, card in zip(cols * ((len(cards) // max(1, len(cols))) + 1), cards):
            with col:
                rows = []
                for attr in card["attributes"]:
                    shown = attr["value"] or attr["status"]
                    style = "" if attr["value"] else " style='color:#8b949e'"
                    rows.append(f"<div class='rmetric'><div class='lbl'>{attr['label']}"
                                f"</div><div class='big'{style}>{attr['glyph']} "
                                f"{shown}</div></div>")
                court = card["court_label"] or "Court position not available"
                st.markdown(
                    f"<div class='rcard'><h4>{card['track_label']}</h4>"
                    f"<div class='trk'>{card['player_key']}</div>"
                    + "".join(rows) +
                    f"<div class='rmetric'><div class='lbl'>Court</div>"
                    f"<div class='big'>📍 {court}</div></div></div>",
                    unsafe_allow_html=True)
                if card.get("position_sentence"):
                    st.caption(card["position_sentence"])
                if st.button("SELECT", key=f"vd_pick_{card['player_key']}",
                             width="stretch"):
                    st.session_state[VD.STATE_KEY] = VD.select(
                        analysis, card["player_key"],
                        described["descriptors"].get(card["player_key"]))
                    st.rerun()

    else:
        st.info(result["message"])
        if result.get("eliminated"):
            with st.expander("Why each track was excluded", expanded=False):
                for e in result["eliminated"]:
                    st.markdown(f"- Track {e['track']}: {e['reason']}")

# ==================================================================== selection
st.divider()
st.markdown("## Selected player")
selection = VD.current_selection(st.session_state.get(VD.STATE_KEY), analysis)

if selection["status"] != VD.ACTIVE:
    st.info(selection["message"])
else:
    label = (selection.get("label") or {}).get("label") or selection["player_key"]
    st.success(f"**{label}** — selected by you, not chosen by the system.")
    if st.button("Clear selection", key="vd_clear"):
        st.session_state[VD.STATE_KEY] = None
        st.rerun()

    mapping = IM.by_key(analysis, selection["player_key"], records)
    track = f"track_{mapping['track_id']}" if mapping else None
    bundle = next((b for b in bundles
                   if (b.get("name") or {}).get("track_id") == track), None)

    if bundle is None:
        st.info("This analysis has no measurements for that track.")
    else:
        st.markdown("### Measured metrics")
        for card_key in ("tracking_duration", "movement_distance", "average_speed",
                         "maximum_speed", "court_coverage", "visibility"):
            cell = (bundle.get("cells") or {}).get(card_key)
            m = st.columns([2, 2, 3])
            m[0].markdown(f"**{RS.display_name(card_key)}**")
            m[1].markdown(DS.display_value(cell))
            m[2].markdown(SB.badge((cell or {}).get("evidence_status")),
                          unsafe_allow_html=True)

        report = RS.player_metrics(bundle)
        st.caption(f"Source: {report['source']} · model_used: {report['model_used']}")

        position = positions.get(track) or positions.get(str(mapping["track_id"]))
        if position:
            st.markdown("### Measured court position")
            st.markdown(VD.position_sentence(position, label))
            st.caption(VD.NOT_A_HABIT)

        st.divider()
        RV.limitations_block(RS.limitations([bundle], analysis))
        st.caption(PR.NOT_ABILITY)

with st.expander("🔎 Descriptor evidence", expanded=False):
    st.caption("Every descriptor above, with the level it was resolved at and the "
               "measurements behind it.")
    st.json({k: {"label": v["label"], "level": v["level"],
                 "why": v["why"]}
             for k, v in described["descriptors"].items()})
    st.markdown("**Court position rule**")
    st.caption(VD.DESCRIPTOR_RULE)
    st.caption(f"Geometry: {VD.COURT_WIDTH_M} m × {VD.COURT_LENGTH_M} m, "
               f"derived from court coordinates, not image pixels.")

C.not_validated_notice()
