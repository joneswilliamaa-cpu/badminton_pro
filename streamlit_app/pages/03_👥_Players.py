"""
👥 Players — every detected track, filterable, never auto-resolved.

WHEN TWO PLAYERS MATCH A FILTER, BOTH ARE SHOWN
    Filtering to "Yellow Shirt" with two yellow tracks returns two cards and says so.
    Returning one would answer a question the footage does not settle.

THE LABEL IS A CONVENIENCE, NOT A CLAIM
    "🟡 Yellow Shirt — Track 2" is a nicer way to say track_2. The track id stays in the
    label because it is the part that is always unique and always true; the colour is
    the part that helps a person find the right row. A colour shared by two tracks is
    dropped from the label entirely, because a label that reads as a unique reference
    and is not one is worse than no label.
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
from streamlit_app.services import display_service as DS                    # noqa: E402
from streamlit_app.services import identity_mapping as IM                   # noqa: E402
from streamlit_app.services import identity_service as IDS                  # noqa: E402
from streamlit_app.services import pipeline_service as PS                   # noqa: E402
from streamlit_app.services import player_performance_service as PPS        # noqa: E402
from streamlit_app.services import player_reference as PR                   # noqa: E402
from streamlit_app.services import report_service as RS                     # noqa: E402
from streamlit_app.services import visual_descriptor as VD                  # noqa: E402
from streamlit_app.ui import dashboard_shell as SHELL                       # noqa: E402
from streamlit_app.ui import interactive_charts as IC                       # noqa: E402
from streamlit_app.ui import report_view as RV                              # noqa: E402
from streamlit_app.ui import status_badges as SB                            # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402

analysis = SHELL.setup("Players", "👥")
if analysis is None:
    st.stop()

st.title("👥 Players")
st.caption(PR.APPEARANCE_IS_NOT_IDENTITY)

key = DSTATE.cache_key(analysis)   # video-scoped: see dashboard_state.cache_key
records = IDS.identity_records(None) or []


@st.cache_data(ttl=1800, show_spinner=False)
def _data(cache_key: str, session_id: str):
    return PPS.all_bundles(analysis), PS.frame_records(session_id)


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
if index["tally"]:
    shared = {colour: n for colour, n in index["tally"].items() if n > 1}
    if shared:
        st.caption("Colours shared by more than one track are not used as labels: "
                   + ", ".join(f"{c} ×{n}" for c, n in sorted(shared.items()))
                   + ". Those tracks are listed by track id.")

mapped = {m["track_id"]: m for m in IM.mapping(analysis, records)["players"]}
positions = {t: VD.describe_position(p)
             for t, p in VD.points_by_track(frames, bundles).items()}

# ==================================================================== filters
st.markdown("### Filters")
filters = st.columns(4)
shirt = filters[0].selectbox("Shirt colour", ["Any"] + list(APS.COLORS),
                             key="pl_shirt")
shorts = filters[1].selectbox("Shorts colour", ["Any"] + list(APS.COLORS),
                              key="pl_shorts")
court = filters[2].selectbox("Court position",
                             ["Any", VD.LEFT, VD.RIGHT, VD.FRONT, VD.BACK],
                             key="pl_court")
availability = filters[3].selectbox(
    "Availability", ["Any", "Movement measured", "Movement unavailable"],
    key="pl_avail")


def _keep(bundle):
    track = (bundle.get("name") or {}).get("track_id")
    short = str(track).replace("track_", "")
    mapping = mapped.get(short) or mapped.get(track)
    if shirt != "Any" or shorts != "Any":
        if mapping is None:
            return False
        for wanted, field in ((shirt, "shirt_color"), (shorts, "shorts_color")):
            if wanted == "Any":
                continue
            attribute = (mapping.get("attributes") or {}).get(field) or {}
            if not attribute.get("available") or \
                    str(attribute["value"]).upper() != wanted:
                return False
    if court != "Any":
        position = positions.get(track) or {}
        measured = {(position.get("side") or {}).get("position"),
                    (position.get("depth") or {}).get("position")}
        if court not in measured:
            return False
    if availability != "Any":
        measured = DS.is_showable((bundle.get("cells") or {}).get("movement_distance"))
        if availability == "Movement measured" and not measured:
            return False
        if availability == "Movement unavailable" and measured:
            return False
    return True


shown = [b for b in bundles if _keep(b)]

if len(shown) > 1 and (shirt != "Any" or shorts != "Any"):
    st.warning(f"⚠️ {len(shown)} players match this appearance description. Both are "
               f"shown; the system does not choose between them.")
if not shown:
    st.info("No player in this video matches those filters.")

# ==================================================================== cards
st.divider()
grid = st.columns(min(3, max(1, len(shown))))
for i, bundle in enumerate(shown):
    track = (bundle.get("name") or {}).get("track_id")
    short = str(track).replace("track_", "")
    mapping = mapped.get(short) or mapped.get(track)
    with grid[i % len(grid)]:
        st.markdown(f"### {PR.chart_label(track, index)}")
        position = positions.get(track) or {}
        side = (position.get("side") or {}).get("position")
        depth = (position.get("depth") or {}).get("position")
        labels = [VD.POSITION_LABEL[p] for p in (side, depth)
                  if p in VD.POSITION_LABEL]
        st.caption("📍 " + (" · ".join(labels) if labels
                            else "Court position not available"))
        if (bundle.get("name") or {}).get("source") == "PERSISTENT_PLAYER":
            st.caption(f"Player ID: `{track}` · tracks: "
                       + ", ".join(f"T{t}" for t in (bundle.get("name") or {})
                                   .get("track_ids") or []))
        else:
            st.caption(f"Track ID: `{track}`")
        for card_key, icon in (("movement_distance", "🏃"),
                               ("average_speed", "⚡"),
                               ("court_coverage", "📍")):
            SHELL.metric_card(RS.display_name(card_key),
                              (bundle.get("cells") or {}).get(card_key), icon)
        if mapping:
            attribute = (mapping.get("attributes") or {}).get("shirt_color") or {}
            st.caption(f"Shirt: {attribute.get('value') or attribute.get('status')}")
        st.divider()

# ==================================================================== detail
# One track at a time, in full. The grid above answers "who is in this video"; this
# answers "what was measured for that one", and the two must never be mixed into a
# single card that reads as both.
options = {PR.chart_label((b.get("name") or {}).get("track_id"), index): b
           for b in bundles}
detail_label = st.selectbox("Player", list(options), key="pl_detail")
detail = options[detail_label]
detail_track = (detail.get("name") or {}).get("track_id")
detail_mapping = IM.by_track(analysis, detail_track, records)

st.divider()
st.markdown("## Player Card")
card, analytics = st.columns([1, 2])

with card:
    st.markdown(f"### {detail_label}")
    if (detail.get("name") or {}).get("source") == "PERSISTENT_PLAYER":
        st.caption(f"Player id: `{detail_track}` · tracks: "
                   + ", ".join(f"T{t}" for t in (detail.get("name") or {})
                               .get("track_ids") or []))
    else:
        st.caption(f"Track id: `{detail_track}`")
    if detail_mapping:
        st.caption(f"Scoped key: `{detail_mapping['player_key']}`")
        for name, label in (("shirt_color", "Shirt"), ("shorts_color", "Shorts"),
                            ("shoe_color", "Shoes"),
                            ("jersey_number", "Jersey Number")):
            attribute = (detail_mapping["attributes"] or {}).get(name) or {}
            row = st.columns([1, 1])
            row[0].markdown(f"**{label}**")
            if attribute.get("available"):
                row[1].markdown(str(attribute["value"]))
            else:
                row[1].markdown(
                    f"<span style='color:#8b949e'>{SAFE.text(attribute.get('status'))}</span>",
                    unsafe_allow_html=True)
        st.markdown(f"**Identity status** — {detail_mapping['identity_status']}")
        st.caption(IM.STATUS_MEANING.get(detail_mapping["identity_status"], ""))
    else:
        st.info("No appearance record exists for this track in this video.")

with analytics:
    st.markdown("### Analytics")
    for card_key in ("tracking_duration", "movement_distance", "average_speed",
                     "maximum_speed", "court_coverage", "visibility"):
        cell = (detail.get("cells") or {}).get(card_key)
        row = st.columns([2, 2, 3])
        row[0].markdown(f"**{RS.display_name(card_key)}**")
        row[1].markdown(DS.display_value(cell))
        row[2].markdown(SB.badge((cell or {}).get("evidence_status")),
                        unsafe_allow_html=True)

st.divider()
st.markdown("## Visuals")
timeline = PPS.movement_timeline(frames, detail["player_id"])
if timeline["status"] == "MEASURED":
    IC.timeline(timeline["speeds"], "speed_mps", "meters_per_second",
                f"Court speed — {detail_label}", time_key="timestamp",
                gap_count=timeline.get("gap_frames"))
    st.caption(f"{timeline['sample_count']} samples, {timeline['gap_frames']} gap "
               f"frames. " + timeline["no_interpolation"])
else:
    st.info(DS.empty_state(timeline["status"]))

IC.court_heatmap(RS.court_points(frames, [detail]), key_suffix="pl_detail")

st.markdown("### Movement across all tracks")
series = PR.relabel_series(PPS.chart_series(bundles, "movement_distance"), index,
                           bundles)
IC.bar(series, key_suffix="pl_all", highlight=detail_label)
st.caption(series.get("relabel_note", ""))

st.divider()
st.markdown("## ⚠️ Limitations")
notes = list(RS.limitations([detail], analysis)["notes"])
if detail_mapping is None:
    notes.append("No appearance record exists for this track, so it is identified by "
                 "track id only.")
RV.limitations_block({"heading": "Limitations", "notes": notes})
st.caption(PR.NOT_ABILITY)

SHELL.measurement_information()
SHELL.limitations_note()
