"""
🎥 Video Analysis — upload, validate, run the pipeline, inspect the result.

Upload does not run inference. Nothing touches a detector until Start analysis is pressed,
because a file uploader that silently begins a four-minute GPU job is a trap.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import analytics_service as AS               # noqa: E402
from streamlit_app.services import evidence_service as EV                # noqa: E402
from streamlit_app.services import pipeline_service as PS                # noqa: E402
from streamlit_app.services import session_service as SS                 # noqa: E402
from streamlit_app.ui import charts as CH                                # noqa: E402
from streamlit_app.ui import components as C                             # noqa: E402
from streamlit_app.ui import status_badges as SB                         # noqa: E402
from streamlit_app.ui import tables as TB                                # noqa: E402
from streamlit_app.ui import video_viewer as VV                          # noqa: E402

st.set_page_config(page_title="Video Analysis", page_icon="🎥", layout="wide")
C.inject_css()
SS.init(st.session_state)

st.title("🎥 Video Analysis")

# ==================================================================== 1. upload
st.subheader("1. Upload")
col = st.columns([3, 2])
_limit = PS.streamlit_upload_limit_mb()
up = col[0].file_uploader(f"Match video (up to {_limit} MB)"
                          if _limit else "Match video",
                          type=["mp4", "mov", "avi", "mkv"], key="va_upload")
typed = col[1].text_input("…or a path already on this machine", "", key="va_path")
col[1].caption("For a large file already on this machine, pasting the path is faster: it "
               "is read in place rather than copied through the browser.")
if _limit:
    col[0].caption(f"Browser uploads above {_limit} MB are rejected by the server before "
                   f"this page sees them. Use the path box for anything larger.")

if up is not None:
    # Streamlit reruns this script on EVERY widget interaction and keeps handing back the
    # same file. Without this guard a 300 MB video was re-read and re-hashed on every
    # click, which reads as "the app has hung". Keyed on name+size so a genuinely
    # different file is still stored.
    fingerprint = (up.name, int(getattr(up, "size", 0) or 0))
    if st.session_state.get("_upload_fingerprint") != fingerprint:
        try:
            with st.spinner(f"Storing {up.name} ({(up.size or 0) / 1e6:,.0f} MB)…"):
                stored = PS.store_upload_stream(up)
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
if not video:
    st.info("Upload a video, or paste a path, to begin.")
    st.subheader("What will run")
    C.stage_flow({})
    st.stop()

st.caption(f"**{video['display_name']}** · content digest `{video['video_id'][:24]}…` · "
           f"{video['bytes'] / 1e6:,.1f} MB")
st.caption("Identity is the content digest, never the filename: two uploads of the same "
           "bytes are the same video whatever they are called.")

# ==================================================================== 2. validation
st.subheader("2. Video validation")
meta = PS.validate_video(video["path"])
st.session_state["video_metadata"] = meta

if not meta.get("valid"):
    C.error_box(meta.get("error_code", "VIDEO_INVALID"), meta.get("reason"))
    st.caption("Nothing downstream runs on a file that cannot be decoded. A component "
               "reporting zero on an unreadable video would look like a measurement.")
    st.stop()

m = st.columns(6)
m[0].metric("Resolution", meta.get("resolution") or "NOT_MEASURED")
m[1].metric("Frame rate", EV.render_value(meta.get("fps"), "MEASURED", "FPS"))
m[2].metric("Duration", EV.render_value(meta.get("duration_seconds"), "MEASURED", "s"))
m[3].metric("Frames", EV.render_value(meta.get("frame_count"), "MEASURED"))
m[4].metric("Codec", meta.get("codec") or "NOT_MEASURED")
m[5].metric("Size", EV.render_value(round(meta["bytes"] / 1e6, 1), "MEASURED", "MB"))
st.caption(f"Frame count is `{meta.get('frame_count_provenance')}`.")

C.banner("Validation covers the <b>file</b>, not the content. "
         "<span class='muted'>Whether this is badminton is declared by you below. Court "
         "validity was measured as a sport discriminator and failed — 1% on football, 2% "
         "on real 1080p badminton — so the system cannot tell and does not guess.</span>")

# ==================================================================== 3. controls
st.subheader("3. Analysis control")
o = st.columns([2, 3, 2, 2])
domain_label = o[0].selectbox("Declared content",
                              [c[0] for c in PS.DOMAIN_CHOICES], key="va_sport")
sport, declared = PS.domain_selection(domain_label)
seconds = o[1].slider("Seconds to analyse", 2.0, 120.0, 10.0, 1.0, key="va_secs")
start = o[2].number_input("Start at (s)", 0.0, 1e5, 0.0, 10.0, key="va_start")
annotate = o[3].checkbox("Produce annotated video", value=False, key="va_annot")
st.session_state["declared_sport"] = {"label": domain_label,
                                      "sport": sport,
                                      "declared": declared}

with st.expander("Overlay options"):
    overlays = VV.overlay_controls(st.session_state, "va")

est = PS.estimate_runtime(seconds, meta.get("fps"))
if est.get("estimate_seconds"):
    st.caption(f"≈ **{est['frames']} frames**, about **{est['estimate_seconds']:.0f}s**. "
               f"{est['note']}")

b = st.columns([1, 1, 1, 4])
go = b[0].button("▶ Start analysis", type="primary", key="va_go")
stop = b[1].button("⏹ Stop", key="va_stop")
reset = b[2].button("↻ Reset", key="va_reset")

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

    def on_progress(p):
        frames, total = p.get("frames", 0), p.get("total")
        bar.progress(min(1.0, frames / total) if total else 0.0,
                     text=f"{frames}{'/' + str(total) if total else ''} frames · "
                          f"{p.get('elapsed', 0)}s")
        with live.container():
            C.stage_flow(p.get("stages") or {},
                         upload_detail=f'<span class="kv">{video["display_name"]}</span>',
                         validation_detail=f'<span class="kv">{meta["resolution"]}</span>')

    with st.spinner("Running the pipeline…"):
        out = run.run(on_progress, timeout_seconds=3600.0)
    bar.empty()
    live.empty()
    if not out.get("ok"):
        err = out.get("error") or {}
        C.error_box(err.get("code", "PIPELINE_FAILED"), err.get("detail"),
                    out.get("log_tail"))
        st.stop()
    st.session_state["analysis"] = out["result"]
    st.success(f"Analysed {out['result'].get('frames')} frames in "
               f"{out['wall_seconds']}s")

analysis = st.session_state.get("analysis")
if not analysis:
    st.subheader("What will run")
    C.stage_flow({})
    st.stop()

# ==================================================================== 4. results
st.divider()
st.subheader("4. Pipeline status")
C.stage_flow(analysis.get("stages") or {},
             upload_detail=f'<span class="kv">{video["display_name"]}</span>',
             validation_detail=(f'<span class="kv">{meta["resolution"]}</span>'
                                f'<span class="kv">{meta["fps"]} fps</span>'),
             llm_state="waiting")
C.throughput_note(analysis, meta.get("fps"))

C.quality_flags(AS.data_quality_flags(analysis))

st.subheader("5. Video")
VV.player(video["path"], analysis.get("annotated_video"), key="va_vid")

st.subheader("6. Frame inspector")
records = PS.frame_records(analysis.get("session_id", ""))
VV.frame_inspector(records, st.session_state.get("overlays") or {}, st.session_state,
                   key="va_insp")

st.subheader("7. Detection timelines")
tabs = st.tabs(["Contact candidates", "Contact events", "Rally", "Shot"])
for tab, node, title in zip(tabs,
                            ("contact_candidate", "contact_event", "rally",
                             "shot_classification"),
                            ("Contact candidates", "Contact events", "Rally candidates",
                             "Shot predictions")):
    with tab:
        CH.status_timeline(AS.frame_status_series(records, node),
                           f"{title} — NOT_VALIDATED")
