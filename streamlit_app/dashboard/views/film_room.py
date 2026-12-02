"""
🎬 Film Room and AI Overlay — pick a rally, watch it, replay it in 2D and step through its shots;
the overlay draws player boxes and IDs, pose skeletons, the shuttle trail and the stroke labels on
the video frame. Data from match_visuals_service.film and the overlay service
(courtside_overlay_service); nothing is computed here.

ONE CLOCK. Rally times, shot times and the player's seek point are all the analysis's own
timestamps (source frame index / fps). The annotated render starts at the analysed window's start,
so it is seeked to the rally time minus that start; the source video is seeked to the rally time.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.scoreboard import store as SB                                     # noqa: E402
from streamlit_app.services import match_visuals_service as MV              # noqa: E402
from streamlit_app.services import video_analysis_service as VA            # noqa: E402
from streamlit_app.services import video_eligibility_service as VE         # noqa: E402
from streamlit_app.dashboard.components import empty_state as ES           # noqa: E402

LOAD_KEY = "fr_events_loaded"


def seek_for(analysis, rally_start_s):
    """(source, start seconds) for the player: the annotated render when there is one."""
    annotated = analysis.get("annotated_video")
    if annotated and os.path.exists(str(annotated)):
        start = float(((analysis.get("session_entry") or {}).get("metadata") or {}).get("start")
                      or 0.0)
        return annotated, max(0.0, float(rally_start_s or 0.0) - start), "annotated render"
    return analysis.get("video"), max(0.0, float(rally_start_s or 0.0)), "source video"


def _play(source, start, kind) -> None:
    try:
        st.video(str(source), start_time=int(start))
        st.caption("Playing the %s from %.1f s." % (kind, start))
    except Exception as exc:                                             # noqa: BLE001
        st.caption("The %s could not be opened: %s" % (kind, exc))


def _result(ctx):
    if not st.session_state.get(LOAD_KEY):
        return None
    from streamlit_app.dashboard.views import contact_stroke as CS
    try:
        return CS.result_for(ctx)
    except Exception:                                                    # noqa: BLE001
        return None


def render(ctx) -> None:
    analysis = ctx.get("analysis")
    if not analysis:
        ES.no_analysis()
        return
    frames = ctx.get("frames") or []
    fps = MV.fps_of(frames)
    from streamlit_app.dashboard.views import contact_stroke as _CS
    _CS.canonical_rallies(ctx)      # one rally record set for every page (O18)
    rallies = MV.rally_inputs(VA.rally_rows(frames))
    points = MV.points(SB.load(analysis.get("session_id") or ""), rallies)
    aligned = points.get("rally_winners") or [] if points.get("available") else []
    result = _result(ctx)
    data = MV.film(rallies, aligned, (result or {}).get("events") or [], fps)
    if not data["available"]:
        st.info(data["reason"])
        return
    labels = ["%s · %.1f-%.1f s%s" % (r["rally_ref"], r["start_s"] or 0, r["end_s"] or 0,
                                      " · %d-%d" % tuple(r["score_after"]) if r["score_after"]
                                      else "") for r in data["rallies"]]
    pick = st.selectbox("Rally", range(len(labels)), format_func=lambda i: labels[i],
                        key="fr_rally")
    rally = data["rallies"][pick]
    film, overlay = st.tabs(["Film room", "AI overlay"])
    with film:
        left, right = st.columns([3, 2])
        with left:
            if VE.check(analysis)["state"] == VE.CLEARED:
                source, start, kind = seek_for(analysis, rally["start_s"])
                if source and os.path.exists(str(source)):
                    _play(source, start, kind)
                else:
                    st.caption("No video file is available for playback.")
            else:
                st.caption("The video eligibility check does not allow playing this video.")
        with right:
            if result is None:
                if st.button("Load shots and the 2D replay", key="fr_load", type="primary"):
                    st.session_state[LOAD_KEY] = True
                    st.rerun()
                st.caption("Shots come from the contact detector and stroke classifier (loaded "
                           "on request; the same cached result as Contact & Stroke).")
            else:
                _replay(ctx, result, rally)
        st.markdown("<div class='bd-section'>Shot timeline</div>", unsafe_allow_html=True)
        if rally["shots"]:
            st.dataframe(rally["shots"], width="stretch", hide_index=True)
            st.caption("Strokes are the served classifier's output; Unknown is shown as Unknown.")
        else:
            st.caption("No contact in this rally%s." % ("" if result is not None else
                                                       " (load the shots above)"))
        st.caption(data["time_rule"])
    with overlay:
        _overlay(ctx, result, rally)


def _view(ctx, result):
    from streamlit_app.services import courtside_overlay_service as COS
    return COS, COS.view_for(result, ctx.get("frames") or [], ctx.get("analysis"))


def _frames_in(ctx, rally):
    lo, hi = rally.get("start_frame"), rally.get("end_frame")
    return [r["frame_index"] for r in ctx.get("frames") or []
            if lo is not None and hi is not None and lo <= r.get("frame_index", -1) <= hi]


def _replay(ctx, result, rally) -> None:
    COS, view = _view(ctx, result)
    idx = _frames_in(ctx, rally)
    if not idx:
        st.caption("No frame record in this rally.")
        return
    frame = st.select_slider("2D replay frame", options=idx, key="fr_replay_frame")
    pic = COS.replay(view, frame)
    if pic.get("image") is not None:
        st.image(pic["image"], channels="BGR", caption="2D replay, frame %d" % frame)


def _overlay(ctx, result, rally) -> None:
    analysis = ctx.get("analysis") or {}
    annotated = analysis.get("annotated_video")
    if annotated and os.path.exists(str(annotated)) and \
            VE.check(analysis)["state"] == VE.CLEARED:
        st.caption("The pipeline's own annotated render (player boxes and IDs, court, rackets, "
                   "shuttle, as chosen when the analysis ran):")
        source, start, kind = seek_for(analysis, rally["start_s"])
        _play(source, start, kind)
    if result is None:
        st.caption("Load the shots on the Film room tab to draw the per-frame overlay (pose "
                   "skeletons, shuttle trail, stroke labels).")
        return
    COS, view = _view(ctx, result)
    idx = _frames_in(ctx, rally)
    if not idx:
        return
    frame = st.select_slider("Overlay frame", options=idx, key="fr_overlay_frame")
    drawn = COS.annotated_frame(analysis, ctx.get("frames") or [], view, frame)
    if drawn.get("image") is None:
        st.caption("The per-frame overlay is not drawn: %s." % drawn.get("reason"))
    else:
        st.image(drawn["image"], caption="Frame %d · %s" % (frame, COS.LICENCE_NOTE))
