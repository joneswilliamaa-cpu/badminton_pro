"""
👤 Player Appearance — search video-scoped tracks by what they were wearing.

THE NOTICE AT THE TOP IS PART OF THE FEATURE
    Everything on this page identifies a TRACK inside ONE video. A shirt colour, a jersey
    number and a colour histogram do not identify a person, and a page that let a reader
    forget that would be doing the harm the whole layer is built to avoid.

All searches are deterministic. No model is called.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import appearance_search as APS                 # noqa: E402
from streamlit_app.services import cache_service as CS                      # noqa: E402
from streamlit_app.services import identity_mapping as IM                   # noqa: E402
from streamlit_app.services import identity_service as IDS                  # noqa: E402
from streamlit_app.services import jersey_search as JS                      # noqa: E402
from streamlit_app.services import session_service as SS                    # noqa: E402
from streamlit_app.ui import components as C                                # noqa: E402
from streamlit_app.ui import player_view as PV                              # noqa: E402
from streamlit_app.ui import report_view as RV                              # noqa: E402
from streamlit_app.ui import status_badges as SB                            # noqa: E402

st.set_page_config(page_title="Player Appearance", page_icon="👤", layout="wide")
SS.init(st.session_state)
PV.css()
RV.css()

st.title("👤 Player Appearance")
st.warning("⚠️ " + IM.NOT_A_PERSON + " Visible appearance is not personal identity, and "
           "a jersey number is not a verified identity.")

analysis = st.session_state.get("analysis")
if not analysis:
    C.no_analysis_notice()
    st.stop()

key = CS.cache_key(analysis)


@st.cache_data(ttl=1800, show_spinner=False)
def _mapping(cache_key: str, session_id: str):
    return IM.mapping(analysis, IDS.identity_records(None) or [])


mapped = _mapping(key["key"], analysis.get("session_id"))
players = mapped["players"]

if not players:
    st.info(mapped["unavailable_message"])
    if mapped["rejected_count"]:
        st.caption(f"{mapped['rejected_count']} appearance record(s) exist on disk but "
                   f"were produced from other videos. Appearance data is never imported "
                   f"across videos.")
        with st.expander("Rejected records", expanded=False):
            for r in mapped["rejected"]:
                st.markdown(f"- `{r['reason']}` — {r['detail']}")
    st.caption(mapped["isolation_rule"])
    st.stop()

# ==================================================================== A. cards
st.markdown("## Player Appearance Cards")
cols = st.columns(min(3, len(players)))
for col, player in zip(cols * ((len(players) // max(1, len(cols))) + 1), players):
    with col:
        attrs = player["attributes"]
        rows = []
        for name, label in (("shirt_color", "Shirt"), ("shorts_color", "Shorts"),
                            ("shoe_color", "Shoes"),
                            ("jersey_number", "Jersey Number")):
            a = attrs.get(name) or {}
            shown = a.get("value") if a.get("available") else a.get("status")
            style = "" if a.get("available") else " style='color:#8b949e'"
            rows.append(f"<div class='rmetric'><div class='lbl'>{label}</div>"
                        f"<div class='big'{style}>{shown}</div></div>")
        crop = player.get("representative_crop") or {}
        st.markdown(
            f"<div class='rcard'><h4>{player['display_name']}</h4>"
            f"<div class='trk'>{player['player_key']}</div>"
            + "".join(rows) +
            f"<div class='why' style='margin-top:10px'>"
            f"{player['identity_status']}</div></div>",
            unsafe_allow_html=True)
        if crop:
            st.caption(f"Representative crop: frame {crop.get('frame_index')} "
                       f"(`{str(crop.get('crop_digest'))[:12]}`), "
                       f"{crop.get('quality')}")

st.caption(IM.CROP_SELECTION_RULE)

# ==================================================================== B. search
st.divider()
st.markdown("## 🔍 Search players by appearance")

c1, c2, c3 = st.columns([2, 2, 3])
colour = c1.selectbox("Shirt Colour", ["Any"] + list(APS.COLORS), key="pa_colour")
garment = c2.selectbox("Garment", ["Shirt", "Shorts", "Shoes"], key="pa_garment")
question = c3.text_input("Or ask a question",
                         placeholder="Who is wearing a black shirt?", key="pa_q")

attribute = {"Shirt": "shirt_color", "Shorts": "shorts_color",
             "Shoes": "shoe_color"}[garment]

result = None
if question.strip():
    result = APS.search_question(analysis, question, IDS.identity_records(None) or [])
elif colour != "Any":
    result = APS.search(analysis, colour, attribute, IDS.identity_records(None) or [])

if result:
    st.markdown("### Results")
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
        m = st.columns([2, 2, 2, 3])
        m[0].markdown(f"**👤 {match['display_name']}**")
        m[1].markdown(f"🟢 {match['value']}")
        m[2].markdown(f"`{match['status']}`")
        m[3].caption(f"{match.get('observations')} observation(s)")
    st.caption(result.get("disclaimer") or APS.APPEARANCE_DISCLAIMER)

# ==================================================================== C. jersey
st.divider()
st.markdown("## 🔢 Search by Jersey Number")
number = st.text_input("Jersey number", placeholder="18", key="pa_number")
if number.strip():
    try:
        wanted = int(number.strip())
    except ValueError:
        st.warning("Enter a whole number.")
    else:
        found = JS.search(analysis, wanted, IDS.identity_records(None) or [])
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
for track in JS.all_numbers(analysis, IDS.identity_records(None) or [])["tracks"]:
    j = st.columns([2, 2, 4])
    j[0].markdown(f"**{track['display_name']}**")
    if track["status"] == JS.MEASURED:
        j[1].markdown(f"🟢 {track['value']}")
        j[2].caption(f"{track.get('observations')} observation(s)")
    else:
        j[1].markdown(f"<span style='color:#8b949e'>{track['status']}</span>",
                      unsafe_allow_html=True)
        j[2].caption(track.get("explanation") or "")
st.caption(JS.NOT_ZERO)

# ==================================================================== D. detail
st.divider()
st.markdown("## 👤 Player Detail")
picked = st.selectbox("Track", [p["display_name"] for p in players], key="pa_detail")
player = next(p for p in players if p["display_name"] == picked)

st.markdown(f"### {player['display_name']}")
st.caption(f"Scoped key: `{player['player_key']}`")

st.markdown("#### Appearance")
for name, label in (("shirt_color", "Shirt Colour"), ("shorts_color", "Shorts Colour"),
                    ("shoe_color", "Shoe Colour"), ("jersey_number", "Jersey Number")):
    a = (player["attributes"] or {}).get(name) or {}
    d = st.columns([2, 2, 4])
    d[0].markdown(f"**{label}**")
    if a.get("available"):
        d[1].markdown(str(a["value"]))
        d[2].markdown(SB.badge(a["status"]), unsafe_allow_html=True)
    else:
        d[1].markdown(f"<span style='color:#8b949e'>{a.get('status')}</span>",
                      unsafe_allow_html=True)
        d[2].caption(a.get("explanation") or "")

st.markdown("#### Identity")
i = st.columns([2, 4])
i[0].markdown(f"**{player['identity_status']}**")
i[1].caption(IM.STATUS_MEANING.get(player["identity_status"], ""))
st.info("ℹ️ " + IM.NOT_A_PERSON)

with st.expander("🔎 Evidence and provenance", expanded=False):
    st.caption("Every attribute above, with the evidence it rests on.")
    for name, a in (player["attributes"] or {}).items():
        e = st.columns([2, 2, 4])
        e[0].markdown(f"**{name}**")
        e[1].markdown(str(a.get("value") if a.get("available") else a.get("status")))
        e[2].caption(f"{a.get('extraction_method') or '—'} · "
                     f"frames {a.get('source_frame_range')} · "
                     f"`{', '.join(a.get('evidence_ids') or []) or 'none'}`")
    st.markdown("**Appearance descriptor**")
    st.json(player["descriptor"])
    st.caption(f"Crops: {player['crop_count']}. {IM.CROP_SELECTION_RULE}")

C.not_validated_notice()
