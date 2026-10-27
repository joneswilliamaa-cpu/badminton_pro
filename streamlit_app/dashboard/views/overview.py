"""
🏠 Overview — what this video contains, and the coach's reading of it.

WHAT IS ON THIS SCREEN AND WHAT IS NOT
    Counts, the four headline cards, the coach insight and the player cards. No evidence
    identifier, no validator output, no raw JSON: a reader arriving here is asking what
    happened in the match, and an identifier beside a number reads as a guarantee that
    somebody checked it.

WHEN NOTHING IS LOADED
    This screen is also the entry point. Upload lives here because the first question a
    new user has is "how do I get my video in", and an empty dashboard that does not
    answer it reads as broken rather than empty.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import display_service as DS                  # noqa: E402
from streamlit_app.services import pipeline_service as PS                 # noqa: E402
from streamlit_app.dashboard import state as ST                           # noqa: E402
from streamlit_app.dashboard.components import empty_state as ES          # noqa: E402
from streamlit_app.services import match_format_service as MF          # noqa: E402
from streamlit_app.dashboard.components import format_notice as FN     # noqa: E402
from streamlit_app.dashboard.components import metric_card as MC          # noqa: E402
from streamlit_app.dashboard.components import navigation as NAV          # noqa: E402
from streamlit_app.dashboard.pillars import coach_dashboard as CD          # noqa: E402


def _num(value, unit):
    """
    Format a number, or return None so the card says "Not available".

    `display_service.format_number(None, ...)` returns the string "None", which a card
    would print as though it were a value. Absence is decided here, before formatting.
    """
    if value is None:
        return None
    return DS.format_number(value, unit)


def _duration(analysis):
    """
    The video's duration, when a validated file is loaded in this session.

    Taken from `validate_video`'s metadata and never from a stored analysis, which
    records the frames processed rather than the length of the footage. Reporting the
    analysed window as the match length would be a quiet lie about scope.
    """
    meta = st.session_state.get("video_metadata") or {}
    seconds = meta.get("duration_seconds")
    if seconds is None:
        return None
    return _num(seconds, "seconds")


def _measurements(bundles):
    """How many evidence cells carry a value, out of those the pipeline emitted."""
    total = have = 0
    for bundle in bundles:
        for cell in (bundle.get("cells") or {}).values():
            total += 1
            if DS.is_showable(cell):
                have += 1
    return have, total


def load_previous_panel() -> None:
    """
    Loading a stored run, in the page body as well as the sidebar.

    The sidebar is hidden below 861px. Offering this control only there left a phone
    with no way at all to open an existing analysis — the empty state told the reader to
    use a sidebar they could not see.
    """
    previous = PS.list_analyses()
    if not previous:
        return
    st.markdown("<div class='bd-section'>Open a previous analysis</div>",
                unsafe_allow_html=True)
    labels = {f"{row['session_id']} · {row['players']} players": row["session_id"]
              for row in previous}
    columns = st.columns([4, 1])
    choice = columns[0].selectbox("Previous runs", list(labels), key="bd_prev_main",
                                  label_visibility="collapsed")
    if columns[1].button("Open", key="bd_load_main", width="stretch",
                         type="primary"):
        loaded = PS.load_analysis(labels[choice])
        if loaded is not None:
            st.session_state["analysis"] = loaded
            st.rerun()
    st.caption("Reads the stored result. No inference is re-run.")


def upload_panel() -> None:
    """The entry point: a file, or a path already on this machine."""
    st.markdown("<div class='bd-section'>Start an analysis</div>",
                unsafe_allow_html=True)
    limit = PS.streamlit_upload_limit_mb()
    columns = st.columns([3, 2])
    uploaded = columns[0].file_uploader(
        f"Match video (up to {limit} MB)" if limit else "Match video",
        type=["mp4", "mov", "avi", "mkv"], key="bd_upload")
    typed = columns[1].text_input("…or a path already on this machine", "",
                                  key="bd_path")
    if limit:
        columns[0].caption(f"Uploads above {limit} MB are rejected by the server "
                           f"before this page sees them. Paste a path instead.")

    stored = None
    if uploaded is not None:
        # Streamlit hands the same file back on every rerun. Without this guard a large
        # video is re-read and re-hashed on every click, which reads as a hang.
        fingerprint = (uploaded.name, int(getattr(uploaded, "size", 0) or 0))
        if st.session_state.get("_upload_fingerprint") != fingerprint:
            try:
                with st.spinner(f"Storing {uploaded.name}…"):
                    stored = PS.store_upload_stream(uploaded)
                st.session_state["_upload_fingerprint"] = fingerprint
            except PS.PipelineError as exc:
                st.error(f"{exc.code}: {exc.detail}")
    elif typed.strip():
        try:
            stored = PS.adopt_local_path(typed)
        except PS.PipelineError as exc:
            st.error(f"{exc.code}: {exc.detail}")

    if stored:
        st.session_state["uploaded_video"] = stored
        st.session_state["video_id"] = stored["video_id"]

    video = st.session_state.get("uploaded_video")
    if not video:
        st.caption("Nothing is analysed until you press Start. Uploading a file runs "
                   "no inference.")
        return

    st.markdown(f"**{video['display_name']}**")
    meta = PS.validate_video(video["path"])
    st.session_state["video_metadata"] = meta
    if not meta.get("valid"):
        st.error(f"{meta.get('error_code', 'VIDEO_INVALID')}: {meta.get('reason')}")
        st.caption("Nothing downstream runs on a file that cannot be decoded.")
        return

    facts = st.columns(4)
    MC.fact("Resolution", meta.get("resolution"), "🖥", facts[0])
    MC.fact("Frame rate", _num(meta.get("fps"), "fps"), "🎞", facts[1],
            caption="frames per second")
    MC.fact("Duration", _num(meta.get("duration_seconds"), "seconds"), "⏱", facts[2])
    MC.fact("Frames", meta.get("frame_count"), "🔢", facts[3])

    controls = st.columns([2, 3, 2, 2])
    domain = controls[0].selectbox("Declared content",
                                   [c[0] for c in PS.DOMAIN_CHOICES], key="bd_sport")
    sport, declared = PS.domain_selection(domain)
    seconds = controls[1].slider("Seconds to analyse", 2.0, 120.0, 10.0, 1.0,
                                 key="bd_secs")
    start_at = controls[2].number_input("Start at (s)", 0.0, 1e5, 0.0, 10.0,
                                        key="bd_start")
    annotate = controls[3].checkbox("Annotated video", value=False, key="bd_annot")
    st.caption("The content is declared by you. Court validity failed as a sport "
               "discriminator, so the system cannot tell and does not guess.")

    if st.button("▶ Start analysis", type="primary", key="bd_go"):
        try:
            run = PS.start_analysis(video["video_id"], video["path"], seconds,
                                    start_at, sport, declared, annotate, {})
        except PS.PipelineError as exc:
            st.error(f"{exc.code}: {exc.detail}")
            return
        progress = st.progress(0.0, text="starting…")

        def on_progress(state):
            done, total = state.get("frames", 0), state.get("total")
            progress.progress(min(1.0, done / total) if total else 0.0,
                              text=f"{done} frames · {state.get('elapsed', 0)}s")

        with st.spinner("Running the pipeline…"):
            out = run.run(on_progress, timeout_seconds=3600.0)
        progress.empty()
        if not out.get("ok"):
            error = out.get("error") or {}
            st.error(f"{error.get('code', 'PIPELINE_FAILED')}: {error.get('detail')}")
            return
        st.session_state["analysis"] = out["result"]
        st.rerun()


SUMMARY_KEY = "ov_event_summary"


def _video_facts(ctx) -> None:
    """Video and analysis facts. Cheap: all of it is already in the loaded analysis."""
    analysis = ctx.get("analysis") or {}
    meta = st.session_state.get("video_metadata") or {}
    name = ST.short_name(analysis.get("video")) or "the loaded analysis"
    facts = [
        ("Video", name, "🎬"),
        ("Duration", _num(meta.get("duration_seconds"), "seconds"), "⏱"),
        ("Resolution", meta.get("resolution"), "🖥"),
        ("Frame rate", _num(meta.get("fps"), "fps"), "🎞"),
        ("Players detected", analysis.get("players") and len(analysis["players"]), "👤"),
        ("Frames analysed", analysis.get("frames"), "🔢"),
    ]
    columns = st.columns(len(facts))
    for column, (title, value, icon) in zip(columns, facts):
        column.markdown(
            MC.html(title, str(value) if value is not None else "Not available", icon,
                    available=value is not None),
            unsafe_allow_html=True)


def _event_summary(ctx) -> None:
    """
    Contacts, strokes and rallies for this video.

    Behind a button on purpose: the counts come from the contact detector and the stroke
    classifier, and loading those on a landing page would make every visit wait for two
    checkpoints. Once produced they are cached, so opening Contact & Stroke afterwards is
    immediate and shows the identical numbers.
    """
    st.markdown("<div class='bd-section'>Event summary</div>", unsafe_allow_html=True)
    if not st.session_state.get(SUMMARY_KEY):
        if st.button("Load event summary", key="ov_load_events", type="primary"):
            st.session_state[SUMMARY_KEY] = True
            st.rerun()
        st.caption("Contacts, strokes and rallies are produced by the contact detector "
                   "and the stroke classifier. They load on request so this page stays "
                   "immediate.")
        return
    try:
        from streamlit_app.dashboard.views import contact_stroke as CS
        result = CS.result_for(ctx)
    except Exception:                                                # noqa: BLE001
        import logging
        logging.getLogger("dashboard").exception("overview event summary failed")
        st.warning("The event summary could not be produced. The rest of this page is "
                   "unaffected, and the Contact & Stroke page will report why.")
        return
    events = list(result.get("events") or [])
    rallies = result.get("rallies") or []
    if isinstance(rallies, dict):
        rallies = list(rallies.get("rallies") or [])
    named = [e for e in events
             if e.get("stroke") and e.get("stroke") != "Unknown"]
    cards = st.columns(4)
    for column, (title, value, icon) in zip(cards, (
            ("Contacts", len(events), "◉"),
            ("Strokes named", len(named), "🏸"),
            ("Strokes unknown", len(events) - len(named), "❔"),
            ("Rallies", len(rallies), "🔄"))):
        column.markdown(MC.html(title, str(value), icon, available=True),
                        unsafe_allow_html=True)
    st.caption("These are this video's own counts. Open **Contact & Stroke** for the "
               "event table, or **Reports** to download them.")


def _format_notice(ctx) -> None:
    """The doubles limitation, once, before any count on this page."""
    from streamlit_app.dashboard.views import contact_stroke as CS
    try:
        result = CS.result_for(ctx)
    except Exception:                                            # noqa: BLE001
        return
    FN.banner(MF.format_of(result))


def render(ctx) -> None:
    """
    The unified AI Coach dashboard.

    Every section is composed from a component that already exists and is already tested;
    this view decides the order and nothing else. The dedicated screens — Performance,
    Players, Compare, Analytics, AI Coach — are untouched and remain the place to go
    deeper, so this page can summarise them without ever contradicting one.
    """
    analysis = ctx["analysis"]
    if analysis is None:
        ES.no_analysis()
        st.divider()
        load_previous_panel()
        st.divider()
        upload_panel()
        return

    _video_facts(ctx)
    st.divider()
    _format_notice(ctx)
    _event_summary(ctx)
    st.divider()

    def open_player(track):
        ST.select(track, ctx)
        NAV.go("players")
        st.rerun()

    CD.render(ctx, on_open=open_player)
