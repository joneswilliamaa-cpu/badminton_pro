"""
🎥 Video Analysis — upload, validate, run the pipeline, then inspect what it saw.

UPLOAD DOES NOT RUN INFERENCE
    Nothing touches a detector until Start analysis is pressed, because a file uploader
    that silently begins a four-minute GPU job is a trap.

THE TRACK TIMELINE SHOWS WHEN EACH TRACK WAS OBSERVED
    Gaps are gaps: a track that stopped and re-acquired appears as two tracks, and
    nothing here joins them.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import analytics_service as AS                  # noqa: E402
from streamlit_app.services import dashboard_state as DSTATE                # noqa: E402
from streamlit_app.services import display_service as DS                    # noqa: E402
from streamlit_app.services import evidence_service as EV                   # noqa: E402
from streamlit_app.services import identity_service as IDS                  # noqa: E402
from streamlit_app.services import pipeline_service as PS
from streamlit_app.services import video_eligibility_service as VE                   # noqa: E402
from streamlit_app.services import player_performance_service as PPS        # noqa: E402
from streamlit_app.services import player_reference as PR                   # noqa: E402
from streamlit_app.services import session_service as SS                    # noqa: E402
from streamlit_app.ui import charts as CH                                   # noqa: E402
from streamlit_app.ui import components as C                                # noqa: E402
from streamlit_app.ui import dashboard_shell as SHELL                       # noqa: E402
from streamlit_app.ui import interactive_charts as IC                       # noqa: E402
from streamlit_app.ui import player_selector as SELECT                      # noqa: E402
from streamlit_app.ui import video_viewer as VV                             # noqa: E402

analysis = SHELL.setup("Video Analysis", "🎥", analysis_required=False)

st.title("🎥 Video Analysis")

# ==================================================================== 1. upload
st.markdown("## 1. Upload")
# While no video is cleared the box is shut: not one byte arrives, so nothing can be hashed.
_eligibility = VE.processing_status()
_blocked = _eligibility["state"] != VE.OPEN
if _blocked:
    st.warning(VE.blocked_text(_eligibility))
upload_row = st.columns([3, 2])
_limit = PS.streamlit_upload_limit_mb()
up = upload_row[0].file_uploader(
    f"Match video (up to {_limit} MB)" if _limit else "Match video",
    type=["mp4", "mov", "avi", "mkv"], key="va_upload", disabled=_blocked)
typed = upload_row[1].text_input("…or a path already on this machine", "",
                                 key="va_path", disabled=_blocked)
upload_row[1].caption("For a large file already on this machine, pasting the path is "
                      "faster: it is read in place rather than copied through the "
                      "browser.")
if _limit:
    upload_row[0].caption(f"Browser uploads above {_limit} MB are rejected by the "
                          f"server before this page sees them. Use the path box for "
                          f"anything larger.")

if up is not None:
    # Streamlit reruns this script on EVERY widget interaction and keeps handing back
    # the same file. Without this guard a 300 MB video was re-read and re-hashed on
    # every click, which reads as "the app has hung". Keyed on name+size so a genuinely
    # different file is still stored.
    fingerprint = (up.name, int(getattr(up, "size", 0) or 0))
    if st.session_state.get("_upload_fingerprint") != fingerprint:
        try:
            with st.spinner(f"Storing {up.name}…"):
                stored = PS.store_upload_stream(up)
                stored = PS.require_eligible_upload(stored)
            st.session_state["uploaded_video"] = stored
            st.session_state["video_id"] = stored["video_id"]
            st.session_state["_upload_fingerprint"] = fingerprint
        except PS.PipelineError as exc:
            C.error_box(exc.code, exc.detail)
elif typed.strip():
    try:
        stored = PS.adopt_local_path(typed)
        st.session_state["uploaded_video"] = stored
        st.session_state["video_id"] = stored["video_id"]
    except PS.PipelineError as exc:
        C.error_box(exc.code, exc.detail)

video = st.session_state.get("uploaded_video")

if video:
    st.caption(f"**{video['display_name']}** · content digest "
               f"`{video['video_id'][:24]}…`")
    st.caption("Identity is the content digest, never the filename: two uploads of the "
               "same bytes are the same video whatever they are called.")

    # ================================================================ 2. validation
    st.divider()
    st.markdown("## 2. Video validation")
    meta = PS.validate_video(video["path"])
    st.session_state["video_metadata"] = meta

    if not meta.get("valid"):
        C.error_box(meta.get("error_code", "VIDEO_INVALID"), meta.get("reason"))
        st.caption("Nothing downstream runs on a file that cannot be decoded. A "
                   "component reporting zero on an unreadable video would look like a "
                   "measurement.")
        st.stop()

    facts = st.columns(6)
    facts[0].metric("Resolution", meta.get("resolution") or "NOT_MEASURED")
    facts[1].metric("Frame rate", EV.render_value(meta.get("fps"), "MEASURED", "FPS"))
    facts[2].metric("Duration",
                    EV.render_value(meta.get("duration_seconds"), "MEASURED", "s"))
    facts[3].metric("Frames", EV.render_value(meta.get("frame_count"), "MEASURED"))
    facts[4].metric("Codec", meta.get("codec") or "NOT_MEASURED")
    facts[5].metric("Size", EV.render_value(round(meta["bytes"] / 1e6, 1), "MEASURED",
                                            "MB"))
    st.caption(f"Frame count is `{meta.get('frame_count_provenance')}`.")

    C.banner("Validation covers the <b>file</b>, not the content. "
             "<span class='muted'>Whether this is badminton is declared by you below. "
             "Court validity was measured as a sport discriminator and failed — 1% on "
             "football, 2% on real 1080p badminton — so the system cannot tell and does "
             "not guess.</span>")

    # ================================================================ 3. control
    st.divider()
    st.markdown("## 3. Analysis control")
    options = st.columns([2, 3, 2, 2])
    domain_label = options[0].selectbox("Declared content",
                                        [c[0] for c in PS.DOMAIN_CHOICES],
                                        key="va_sport")
    sport, declared = PS.domain_selection(domain_label)
    seconds = options[1].slider("Seconds to analyse", 2.0, 120.0, 10.0, 1.0,
                                key="va_secs")
    start = options[2].number_input("Start at (s)", 0.0, 1e5, 0.0, 10.0, key="va_start")
    annotate = options[3].checkbox("Produce annotated video", value=False,
                                   key="va_annot")
    st.session_state["declared_sport"] = {"label": domain_label, "sport": sport,
                                          "declared": declared}

    with st.expander("Overlay options"):
        overlays = VV.overlay_controls(st.session_state, "va")

    estimate = PS.estimate_runtime(seconds, meta.get("fps"))
    if estimate.get("estimate_seconds"):
        st.caption(f"≈ **{estimate['frames']} frames**, about "
                   f"**{estimate['estimate_seconds']:.0f}s**. {estimate['note']}")

    buttons = st.columns([1, 1, 1, 4])
    go = buttons[0].button("▶ Start analysis", type="primary", key="va_go")
    stop = buttons[1].button("⏹ Stop", key="va_stop")
    reset = buttons[2].button("↻ Reset", key="va_reset")

    if reset:
        SS.reset(st.session_state)
        st.rerun()

    if stop:
        st.caption("Stopped." if PS.stop_analysis(video["video_id"])
                   else "No analysis was running for this video.")

    if go:
        try:
            run = PS.start_analysis(video["video_id"], video["path"], seconds, start,
                                    sport, declared, annotate,
                                    {k: overlays.get(k, True)
                                     for k in VV.RENDERER_OVERLAYS})
        except PS.PipelineError as exc:
            C.error_box(exc.code, exc.detail)
            st.stop()
        st.session_state["analysis_id"] = run.analysis_id
        bar = st.progress(0.0, text="starting…")
        live = st.empty()

        def on_progress(progress):
            frames, total = progress.get("frames", 0), progress.get("total")
            bar.progress(min(1.0, frames / total) if total else 0.0,
                         text=f"{frames}{'/' + str(total) if total else ''} frames · "
                              f"{progress.get('elapsed', 0)}s")
            with live.container():
                C.stage_flow(progress.get("stages") or {},
                             upload_detail=f'<span class="kv">'
                                           f'{video["display_name"]}</span>',
                             validation_detail=f'<span class="kv">'
                                               f'{meta["resolution"]}</span>')

        with st.spinner("Running the pipeline…"):
            out = run.run(on_progress, timeout_seconds=3600.0)
        bar.empty()
        live.empty()
        if not out.get("ok"):
            error = out.get("error") or {}
            C.error_box(error.get("code", "PIPELINE_FAILED"), error.get("detail"),
                        out.get("log_tail"))
            st.stop()
        st.session_state["analysis"] = out["result"]
        analysis = out["result"]
        st.success(f"Analysed {out['result'].get('frames')} frames in "
                   f"{out['wall_seconds']}s")
else:
    st.info("Upload a video, or paste a path, to begin. A previous run can also be "
            "loaded from the sidebar.")
    st.markdown("### What will run")
    C.stage_flow({})

if analysis is None:
    st.stop()

# ==================================================================== 4. status
st.divider()
st.markdown("## 4. Pipeline status")
C.stage_flow(analysis.get("stages") or {}, llm_state="waiting")
C.throughput_note(analysis, (st.session_state.get("video_metadata") or {}).get("fps"))
C.quality_flags(AS.data_quality_flags(analysis))

key = DSTATE.cache_key(analysis)   # video-scoped: see dashboard_state.cache_key
records = IDS.identity_records(None) or []


@st.cache_data(ttl=1800, show_spinner=False)
def _data(cache_key: str, session_id: str):
    return PPS.all_bundles(analysis), PS.frame_records(session_id)


bundles, frames = _data(key["key"], analysis.get("session_id"))

# ==================================================================== 5. video
st.divider()
st.markdown("## 5. Video")
left, right = st.columns([3, 2])

with left:
    video_path = analysis.get("annotated_video") or analysis.get("video")
    if video_path and os.path.isfile(str(video_path)) and \
            VE.check(analysis)["state"] == VE.CLEARED:
        st.video(str(video_path))
    else:
        st.info("The source video is not available at its recorded path, so it cannot "
                "be played here. The measurements below are unaffected.")

with right:
    st.markdown("### Video Information")
    info = {
        "Filename": os.path.basename(str(analysis.get("video") or "")) or "—",
        "Frames processed": analysis.get("frames"),
        "Players detected": len(bundles),
        "Processing speed": analysis.get("fps_end_to_end"),
        "Declared content": analysis.get("declared_sport"),
    }
    for label, value in info.items():
        row = st.columns([2, 3])
        row[0].caption(label)
        row[1].markdown(str(value) if value is not None else "Not available")

# ==================================================================== 6. timeline
st.divider()
st.markdown("## Track Activity Timeline")
index = PR.label_index(analysis, records)
for bundle in bundles:
    track = (bundle.get("name") or {}).get("track_id")
    cell = (bundle.get("cells") or {}).get("frames_observed")
    duration = (bundle.get("cells") or {}).get("tracking_duration")
    row = st.columns([3, 5, 2])
    row[0].markdown(f"**{PR.chart_label(track, index)}**")
    if DS.is_showable(cell) and analysis.get("frames"):
        share = min(1.0, float(cell["value"]) / float(analysis["frames"]))
        row[1].progress(share)
        row[2].caption(f"{DS.display_value(cell)}")
    else:
        row[1].caption("No observation count available for this track.")
        row[2].caption("Not available")
    if DS.is_showable(duration):
        row[2].caption(DS.display_value(duration))

st.caption("The bar shows the share of processed frames in which the track was "
           "observed. It is not a timeline position: this pipeline records how many "
           "frames a track appeared in, not which ones.")

# ==================================================================== 7. legend
st.divider()
st.markdown("## Player Legend")
legend = st.columns(min(4, max(1, len(bundles))))
for column, bundle in zip(legend * len(bundles), bundles):
    track = (bundle.get("name") or {}).get("track_id")
    column.markdown(PR.chart_label(track, index))
    column.caption(f"`{track}`")

if not index["appearance_available"]:
    st.caption("Appearance information is not available for this video, so players are "
               "listed by track id.")

# ==================================================================== 8. movement
st.divider()
st.markdown("## Movement Over Time")
picked = SELECT.select(analysis, bundles, key="video_player", records=records)
if picked["bundle"] is not None:
    timeline = PPS.movement_timeline(frames, picked["bundle"]["player_id"])
    if timeline["status"] == "MEASURED":
        IC.timeline(timeline["speeds"], "speed_mps", "meters_per_second",
                    f"Court speed — {picked['label']}", time_key="timestamp",
                    gap_count=timeline.get("gap_frames"))
        st.caption(f"{timeline['sample_count']} samples, {timeline['gap_frames']} gap "
                   f"frames. " + timeline["no_interpolation"])
    else:
        st.info(DS.empty_state(timeline["status"]))

# ==================================================================== 9. detection
st.divider()
st.markdown("## Detection Timelines")
tabs = st.tabs(["Contact candidates", "Contact events", "Rally", "Shot"])
for tab, node, title in zip(tabs,
                            ("contact_candidate", "contact_event", "rally",
                             "shot_classification"),
                            ("Contact candidates", "Contact events",
                             "Rally candidates", "Shot predictions")):
    with tab:
        CH.status_timeline(AS.frame_status_series(frames, node),
                           f"{title} — NOT_VALIDATED")

with st.expander("Frame inspector", expanded=False):
    VV.frame_inspector(frames, st.session_state.get("overlays") or {},
                       st.session_state, key="va_insp")

SHELL.limitations_note()
