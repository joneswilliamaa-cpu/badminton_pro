"""
Video viewer: original and annotated playback, frame inspection, overlay controls.

THE DASHBOARD DOES NOT DRAW.
    Annotation is produced by the pipeline's own renderer (`src/components/renderer.py`)
    when the analysis is run with `--annotate`. The overlay checkboxes here are the
    renderer's own `draw_*` switches, passed through. Drawing boxes in the UI would put a
    second, drifting definition of "what a player box looks like" in the presentation
    layer.

THE SOURCE VIDEO IS NEVER MODIFIED.
    The annotated file is written to `outputs/annotated/` under a name derived from the
    video and analysis digests. The upload is opened read-only, always.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import evidence_service as EV                # noqa: E402
from streamlit_app.ui import status_badges as SB                         # noqa: E402
from streamlit_app.ui import tables as TB                                # noqa: E402

# Overlays the pipeline renderer can actually draw. Anything else would be a promise the
# renderer cannot keep, so it is not offered as a checkbox.
RENDERER_OVERLAYS = ("court", "players", "rackets", "shuttle")

# Overlays that exist only as record annotations, shown in the frame inspector rather
# than burned into the video.
INSPECTOR_OVERLAYS = ("player_ids", "contact_candidates", "contact_events",
                      "rally_boundaries", "shot_labels")


def overlay_controls(state: Any, key_prefix: str = "ov") -> Dict[str, bool]:
    """
    The overlay toggles, split by what can honestly be delivered.

    Renderer overlays are burned into the annotated video at analysis time, so changing
    them requires a re-run and the UI says so. Inspector overlays are read from the frame
    records and can be toggled instantly.
    """
    overlays = dict(state.get("overlays") or {})
    st.markdown("**Burned into the annotated video** "
                "<span class='muted'>(set before analysis; changing these needs a "
                "re-run)</span>", unsafe_allow_html=True)
    cols = st.columns(len(RENDERER_OVERLAYS))
    for col, name in zip(cols, RENDERER_OVERLAYS):
        overlays[name] = col.checkbox(name.title(), value=overlays.get(name, True),
                                      key=f"{key_prefix}_{name}")
    st.markdown("**Frame inspector overlays** "
                "<span class='muted'>(read from the records; toggle freely)</span>",
                unsafe_allow_html=True)
    cols = st.columns(len(INSPECTOR_OVERLAYS))
    for col, name in zip(cols, INSPECTOR_OVERLAYS):
        overlays[name] = col.checkbox(name.replace("_", " ").title(),
                                      value=overlays.get(name, True),
                                      key=f"{key_prefix}_{name}")
    state["overlays"] = overlays
    return overlays


def player(original_path: Optional[str], annotated_path: Optional[str],
           key: str = "vid") -> None:
    """Original or annotated playback. The source file is opened read-only, and only when the
    rights records clear it."""
    from streamlit_app.services import video_eligibility_service as VE
    if VE.check_path(original_path)["state"] != VE.CLEARED:
        st.caption("The rights records do not clear this video, so it is not played here.")
        return
    choices = []
    if original_path and os.path.isfile(original_path):
        choices.append("Original video")
    if annotated_path and os.path.isfile(annotated_path):
        choices.append("Annotated video")
    if not choices:
        st.caption("No playable video is available for this analysis.")
        return
    pick = st.radio("Video", choices, horizontal=True, key=f"{key}_pick")
    path = annotated_path if pick == "Annotated video" else original_path
    try:
        with open(path, "rb") as f:
            st.video(f.read())
    except OSError as exc:
        st.caption(f"The video could not be read for playback ({type(exc).__name__}).")
    if pick == "Original video" and annotated_path is None:
        st.caption("No annotated video was produced for this run. Enable annotation "
                   "before starting the analysis to generate one.")


def frame_inspector(records: Sequence[dict], overlays: Dict[str, bool],
                    state: Any, key: str = "insp") -> None:
    """
    One frame's records, with every prediction carrying its status.

    A shot label is shown as `SMASH` beside `NOT_VALIDATED`, never as `CONFIRMED SMASH`:
    no validation contract in this system permits the confirmed form.
    """
    if not records:
        st.caption("No frame records are available for this analysis.")
        return
    frames = [r.get("frame_index") for r in records if r.get("frame_index") is not None]
    if not frames:
        st.caption("Frame records carry no frame index.")
        return
    lo, hi = min(frames), max(frames)
    default = state.get("selected_frame") or lo
    default = min(max(int(default), lo), hi)
    idx = st.slider("Frame", int(lo), int(hi), int(default), key=f"{key}_slider")
    state["selected_frame"] = idx
    rec = min(records, key=lambda r: abs((r.get("frame_index") or lo) - idx))

    c = st.columns(4)
    c[0].metric("Frame", EV.render_value(rec.get("frame_index"), "MEASURED"))
    c[1].metric("Timestamp",
                EV.render_value(rec.get("timestamp_seconds"), "MEASURED", "s"))
    court_valid = (rec.get("system") or {}).get("court_valid")
    c[2].markdown("**Court**<br>" + SB.badge("MEASURED" if court_valid
                                             else "UNAVAILABLE"),
                  unsafe_allow_html=True)
    c[3].metric("Players tracked",
                EV.render_value(len(rec.get("players") or []), "MEASURED"))

    if overlays.get("players"):
        players = rec.get("players") or []
        if players:
            rows = []
            for p in players:
                # the persistent player id when the identity layer named this box; the raw
                # tracker id only as the debug suffix, never as a player number
                pid = p.get("player_id")
                label = ((f"{pid} | T{p.get('local_track_id')}" if pid
                          else f"unassigned | T{p.get('local_track_id')}")
                         if overlays.get("player_ids") else "player")
                cp = p.get("court_position") or {}
                rows.append([
                    label,
                    f'<span class="cell">{_bbox(p.get("bbox"))}</span>',
                    f'<span class="cell">'
                    f'{EV.render_value(p.get("confidence"), "MEASURED")}</span>',
                    f'<span class="cell">'
                    f'{EV.render_value(cp.get("x"), "MEASURED" if cp else "UNAVAILABLE")}'
                    f', '
                    f'{EV.render_value(cp.get("y"), "MEASURED" if cp else "UNAVAILABLE")}'
                    f'</span>',
                    SB.badge("MEASURED"),
                    f'<span class="muted">{p.get("provenance", "")}</span>'])
            TB.html_table(["Track", "Box", "Confidence", "Court x,y", "Status",
                           "Provenance"], rows)
        else:
            st.caption("No players were tracked on this frame.")

    if overlays.get("rackets"):
        rackets = rec.get("rackets") or []
        st.markdown(f"**Rackets** {SB.badge('MEASURED')} "
                    f"<span class='muted'>{len(rackets)} on this frame</span>",
                    unsafe_allow_html=True)

    if overlays.get("shuttle"):
        sh = rec.get("shuttle")
        st.markdown(f"**Shuttle** {SB.badge('MEASURED' if sh else 'UNAVAILABLE')}"
                    + ("" if sh else " <span class='muted'>not found on this frame. "
                                     "Shuttle recall plateaus near 0.68.</span>"),
                    unsafe_allow_html=True)

    exp = rec.get("experimental_analytics") or {}
    wanted = []
    if overlays.get("contact_candidates"):
        wanted.append(("contact_candidate", "Contact candidate"))
    if overlays.get("contact_events"):
        wanted.append(("contact_event", "Contact event"))
    if overlays.get("rally_boundaries"):
        wanted.append(("rally", "Rally"))
    if overlays.get("shot_labels"):
        wanted.append(("shot_classification", "Shot"))
    rows = []
    for node_key, label in wanted:
        node = exp.get(node_key) or {}
        status = node.get("status") or node.get("feature_status") or "ABSENT"
        if status in ("ABSENT", "NONE", "NO_RALLY"):
            continue
        prediction = (node.get("decision") or node.get("predicted_label")
                      or node.get("rally_id") or node.get("event_id") or "—")
        # A layer that produced nothing says so in words rather than repeating its own
        # status back as though it were a prediction: "SHOT_CLASSIFICATION_UNAVAILABLE"
        # in a Prediction column reads as a label the classifier chose.
        shown = str(prediction)
        if shown == "—" or shown.upper().endswith("UNAVAILABLE") \
                or shown.upper() == status.upper():
            shown = '<span class="muted">nothing predicted on this frame</span>'
        rows.append([label, f'<span class="cell">{shown}</span>', SB.badge(status)])
    if rows:
        st.markdown("**Experimental predictions on this frame**")
        TB.html_table(["Layer", "Prediction", "Status"], rows)
        st.caption("A predicted label is shown beside its status and never as a confirmed "
                   "one. No validation contract in this system permits CONFIRMED_SMASH.")
    elif wanted:
        st.caption("No experimental predictions on this frame.")


def _bbox(b) -> str:
    if not b:
        return "UNAVAILABLE"
    try:
        return ", ".join(str(int(round(float(v)))) for v in b)
    except (TypeError, ValueError):
        return "UNAVAILABLE"
