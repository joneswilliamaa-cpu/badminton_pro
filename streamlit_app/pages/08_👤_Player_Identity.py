"""
👤 Player Identity — visible appearance, scoped to this video.

APPEARANCE IS NOT IDENTITY
    A shirt colour, a jersey number and a colour histogram identify a TRACK inside ONE
    video. They do not identify a person, they do not persist across videos, and no
    control on this page can be made to say otherwise.

THE PAGE NEVER CHOOSES BETWEEN CANDIDATES
    When a description fits two tracks, both are shown and the answer waits for a
    person. Narrowing four candidates to two is progress, not a resolution.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import appearance_search as APS                 # noqa: E402
from streamlit_app.services import dashboard_state as DSTATE                # noqa: E402
from streamlit_app.services import identity_mapping as IM                   # noqa: E402
from streamlit_app.services import identity_service as IDS                  # noqa: E402
from streamlit_app.services import jersey_search as JS                      # noqa: E402
from streamlit_app.services import pipeline_service as PS                   # noqa: E402
from streamlit_app.services import player_performance_service as PPS        # noqa: E402
from streamlit_app.services import player_reference as PR                   # noqa: E402
from streamlit_app.services import visual_descriptor as VD                  # noqa: E402
from streamlit_app.ui import dashboard_shell as SHELL                       # noqa: E402
from streamlit_app.ui import player_selector as SELECT                      # noqa: E402
from streamlit_app.ui import status_badges as SB                            # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402

analysis = SHELL.setup("Player Identity", "👤")
if analysis is None:
    st.stop()

st.title("👤 Player Identity")
st.warning("⚠️ " + IM.NOT_A_PERSON + " Visible appearance is not personal identity, and "
           "a jersey number is not a verified identity.")
st.caption(VD.TEMPORARY_REFERENCE)

key = DSTATE.cache_key(analysis)   # video-scoped: see dashboard_state.cache_key
records = IDS.identity_records(None) or []


@st.cache_data(ttl=1800, show_spinner=False)
def _data(cache_key: str, session_id: str):
    return PPS.all_bundles(analysis), PS.frame_records(session_id)


bundles, frames = _data(key["key"], analysis.get("session_id"))
mapped = IM.mapping(analysis, records)

# A selection made in other footage is not a reference here. Checked on every render, so
# a video change cannot leave a stale player silently in scope.
selection = VD.current_selection(st.session_state.get(VD.STATE_KEY), analysis)
if selection["status"] in (VD.CLEARED_VIDEO_CHANGED, VD.CLEARED_ANALYSIS_CHANGED):
    st.session_state[VD.STATE_KEY] = None
    st.warning("⚠️ " + selection["message"])

if not mapped["players"]:
    st.info(mapped["unavailable_message"])
    if mapped["rejected_count"]:
        st.caption(f"{mapped['rejected_count']} appearance record(s) exist on disk but "
                   f"were produced from other videos. Appearance data is never imported "
                   f"across videos.")
        with st.expander("Rejected records", expanded=False):
            for rejected in mapped["rejected"]:
                st.markdown(f"- `{rejected['reason']}` — {rejected['detail']}")
    st.caption(mapped["isolation_rule"])
    st.stop()

positions = {t: VD.describe_position(p)
             for t, p in VD.points_by_track(frames, bundles).items()}
index = PR.label_index(analysis, records)
described = VD.describe_all(mapped["players"], positions)

# ==================================================================== A. cards
st.markdown("## Player Appearance Cards")
grid = st.columns(min(3, len(mapped["players"])))
for i, player in enumerate(mapped["players"]):
    track = f"track_{player['track_id']}"
    position = positions.get(track) or {}
    with grid[i % len(grid)]:
        st.markdown(f"### {PR.chart_label(track, index)}")
        st.caption(f"Track: `{track}`")
        side = (position.get("side") or {}).get("position")
        depth = (position.get("depth") or {}).get("position")
        labels = [VD.POSITION_LABEL[p] for p in (side, depth)
                  if p in VD.POSITION_LABEL]
        st.caption("📍 " + (" · ".join(labels) if labels
                            else "Court position not available"))
        for name, label in (("shirt_color", "Shirt"), ("shorts_color", "Shorts"),
                            ("shoe_color", "Shoes"),
                            ("jersey_number", "Jersey Number")):
            attribute = (player["attributes"] or {}).get(name) or {}
            row = st.columns([2, 3])
            row[0].caption(label)
            if attribute.get("available"):
                row[1].markdown(f"**{attribute['value']}**")
            else:
                row[1].markdown(
                    f"<span style='color:#8b949e'>{SAFE.text(attribute.get('status'))}</span>",
                    unsafe_allow_html=True)
            row[1].markdown(SB.badge(attribute.get("status")),
                            unsafe_allow_html=True)
        st.caption(f"Identity status: {player['identity_status']}")
        st.caption(IM.STATUS_MEANING.get(player["identity_status"], ""))
        st.divider()

st.info("ℹ️ " + JS.NOT_ZERO)

# ==================================================================== descriptors
st.divider()
st.markdown("## Minimal unique descriptors")
st.caption("The shortest description that picks out one track in this video. A longer "
           "descriptor is not a better one.")
for player in mapped["players"]:
    descriptor = described["descriptors"][player["player_key"]]
    row = st.columns([4, 2, 4])
    row[0].markdown(f"**{descriptor['label']}**")
    row[1].caption(f"Level {descriptor['level']} — {descriptor['level_name']}")
    row[2].caption(descriptor["why"])
st.caption(VD.DESCRIPTOR_RULE)

# ==================================================================== B. search
st.divider()
st.markdown("## 🔍 Search players by appearance")
search = st.columns([2, 2, 3])
colour = search[0].selectbox("Shirt colour", ["Any"] + list(APS.COLORS),
                             key="id_colour")
garment = search[1].selectbox("Garment", ["Shirt", "Shorts", "Shoes"],
                              key="id_garment")
description = search[2].text_input(
    "Or describe the player", key="id_desc",
    placeholder="yellow shirt with black shorts on the left")

attribute_name = {"Shirt": "shirt_color", "Shorts": "shorts_color",
                  "Shoes": "shoe_color"}[garment]
st.caption("If a description fits more than one track, every match is shown and the "
           "system will not choose for you.")

if description.strip():
    # Ambiguity is resolved by the person, not by the page: `resolve_description`
    # renders one card per candidate and returns nothing until SELECT is pressed.
    # The system will not choose for you.
    SELECT.resolve_description(analysis, description, bundles, frames, records,
                               key="id_amb")
elif colour != "Any":
    result = APS.search(analysis, colour, attribute_name, records)
    if result["status"] == APS.FOUND_ONE:
        st.success(result["message"])
    elif result["status"] == APS.FOUND_MANY:
        st.info(result["message"])
        st.warning(result["ambiguity_note"])
    elif result["status"] == APS.AMBIGUOUS_QUERY:
        st.warning(result["message"])
        if result.get("candidates"):
            st.caption("Colours this pipeline reports: "
                       + ", ".join(result["candidates"]))
    else:
        st.info(result["message"])
        if result.get("detail"):
            st.caption(result["detail"])
    for match in result.get("matches") or []:
        row = st.columns([2, 2, 2, 3])
        row[0].markdown(f"**👤 {match['display_name']}**")
        row[1].markdown(f"🟢 {match['value']}")
        row[2].markdown(f"`{match['status']}`")
        row[3].caption(f"{match.get('observations')} observation(s)")
    st.caption(result.get("disclaimer") or APS.APPEARANCE_DISCLAIMER)

# ==================================================================== C. jersey
st.divider()
st.markdown("## 🔢 Search by Jersey Number")
number = st.text_input("Jersey number", placeholder="18", key="id_number")
if number.strip():
    try:
        wanted = int(number.strip())
    except ValueError:
        st.warning("Enter a whole number.")
    else:
        found = JS.search(analysis, wanted, records)
        if found["status"] == JS.SINGLE_TRACK:
            st.success(found["message"])
        elif found["status"] == JS.MULTIPLE_TRACKS:
            st.warning("⚠️ " + found["message"])
            st.caption(found["note"])
        else:
            st.info(found["message"])
        if found.get("detail"):
            st.caption(found["detail"])
        st.caption(found["rule"])

st.markdown("#### Jersey numbers in this video")
for track in JS.all_numbers(analysis, records)["tracks"]:
    row = st.columns([2, 2, 4])
    row[0].markdown(f"**{track['display_name']}**")
    if track["status"] == JS.MEASURED:
        row[1].markdown(f"🟢 {track['value']}")
        row[2].caption(f"{track.get('observations')} observation(s)")
    else:
        row[1].markdown(f"<span style='color:#8b949e'>{SAFE.text(track['status'])}</span>",
                        unsafe_allow_html=True)
        row[2].caption(track.get("explanation") or "")
st.caption(JS.NOT_ZERO)

# ==================================================================== D. detail
st.divider()
st.markdown("## 👤 Player Detail")
picked = st.selectbox("Track", [p["display_name"] for p in mapped["players"]],
                      key="id_detail")
player = next(p for p in mapped["players"] if p["display_name"] == picked)

st.markdown(f"### {player['display_name']}")
st.caption(f"Scoped key: `{player['player_key']}`")

st.markdown("#### Appearance")
for name, label in (("shirt_color", "Shirt Colour"), ("shorts_color", "Shorts Colour"),
                    ("shoe_color", "Shoe Colour"), ("jersey_number", "Jersey Number")):
    attribute = (player["attributes"] or {}).get(name) or {}
    row = st.columns([2, 2, 4])
    row[0].markdown(f"**{label}**")
    if attribute.get("available"):
        row[1].markdown(str(attribute["value"]))
        row[2].markdown(SB.badge(attribute["status"]), unsafe_allow_html=True)
    else:
        row[1].markdown(f"<span style='color:#8b949e'>{SAFE.text(attribute.get('status'))}</span>",
                        unsafe_allow_html=True)
        row[2].caption(attribute.get("explanation") or "")

st.markdown("#### Identity")
identity = st.columns([2, 4])
identity[0].markdown(f"**{player['identity_status']}**")
identity[1].caption(IM.STATUS_MEANING.get(player["identity_status"], ""))
st.info("ℹ️ " + IM.NOT_A_PERSON)

with st.expander("🔎 Evidence and provenance", expanded=False):
    st.caption("Every attribute above, with the evidence it rests on.")
    for name, attribute in (player["attributes"] or {}).items():
        row = st.columns([2, 2, 4])
        row[0].markdown(f"**{name}**")
        row[1].markdown(str(attribute.get("value") if attribute.get("available")
                            else attribute.get("status")))
        row[2].caption(f"{attribute.get('extraction_method') or '—'} · "
                       f"frames {attribute.get('source_frame_range')} · "
                       f"`{', '.join(attribute.get('evidence_ids') or []) or 'none'}`")
    st.markdown("**Appearance descriptor**")
    st.json(player["descriptor"])
    st.caption(f"Crops: {player['crop_count']}. {IM.CROP_SELECTION_RULE}")

SHELL.measurement_information()
SHELL.limitations_note()
