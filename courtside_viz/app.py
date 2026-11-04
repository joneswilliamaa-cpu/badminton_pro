"""
courtside_viz viewer - COURTSIDE-style views over this project's models and events.

    .venv313\\Scripts\\streamlit.exe run courtside_viz/app.py --server.port 8537

Two modes:
    Synthetic demo      the whole integrated path on a SYNTHETIC video cleared for "product" by
                        the project's gate (its own synthetic records): annotated frames with
                        skeletons, shuttle trail, contact marker and mini-court, plus the replay
    Stored analysis     a stored analysis, COURT-SPACE ONLY: the replay and the per-contact
                        trace from the records. No video is decoded in this mode, ever.
A separate app with one hidden page, so it inherits no dashboard page and changes no
production navigation.
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import streamlit as st                                                     # noqa: E402

from courtside_viz import adapter as AD                                    # noqa: E402
from courtside_viz import court as CT                                      # noqa: E402
from courtside_viz import demo as DM                                       # noqa: E402
from courtside_viz import orchestrator as OR                               # noqa: E402
from courtside_viz import render as RN                                     # noqa: E402

DEMO, STORED = "Synthetic demo", "Stored analysis (court-space only)"


@st.cache_resource(show_spinner="Running the integrated path on the synthetic video…")
def _demo():
    """The synthetic world, its records, and one run of the integrated path."""
    from streamlit_app.services import contact_stroke_service as CSS
    w = DM.world()
    n, width, _h = DM.video_shape(w["video_path"])
    recs = DM.records(n=n, scale=width / float(DM.REF_W))
    bundle = CSS.load_models()
    bundle.contact = DM.StubContactDetector()       # synthetic contacts, named as such
    out = OR.run(w["video_path"], w["sha256"], w["gate"],
                 os.path.join(DM.demo_base(), "out"),
                 perceive=lambda path, s, sec: (recs, {"stride": 1}),
                 analyse=lambda r, a: CSS.analyse(bundle, r, a, {}), render=False)
    return w, recs, out


@st.cache_data(ttl=1800, show_spinner="Reading the stored analysis…")
def _stored(session_id: str):
    from streamlit_app.services import pipeline_service as PS
    from streamlit_app.services import stroke_report_diagnostics as SRD
    analysis = PS.load_analysis(session_id) or {}
    frames = PS.frame_records(session_id)
    result = OR.analyse_with_project_services(frames, analysis)
    diagnostics = SRD.diagnose(result, frames, analysis)
    view = AD.build(frames, result, diagnostics)
    return {"view": view, "status": SRD.model_status(result, diagnostics),
            "trace": SRD.event_trace(result, diagnostics)}


def _frame_image(video_path: str, frame: int):
    import cv2
    from streamlit_app.services import video_eligibility_service as VE
    if VE.check_path(video_path)["state"] != VE.CLEARED:
        return None
    cap = cv2.VideoCapture(video_path)
    try:
        cap.set(cv2.CAP_PROP_POS_FRAMES, frame)
        ok, img = cap.read()
        return img if ok else None
    finally:
        cap.release()


def _status(status) -> None:
    (st.info if status["status"] == "PREDICTED" else st.warning)(
        "**Stroke model status: %s.** %s" % (status["status"], status["explanation"]))


def _trace_table(trace) -> None:
    st.dataframe([{"contact": r["event_id"], "time s": r["timestamp_seconds"],
                   "side": r["hitter"]["side"], "player": r["hitter"]["player"] or
                   "UNATTRIBUTED", "outcome": r["outcome"], "label": r["label"],
                   "score": r["score"], "why": r["reason"]} for r in trace],
                 width="stretch", hide_index=True)


def main() -> None:
    st.title("COURTSIDE-style view")
    st.caption("Visualization adapted from COURTSIDE (MIT) over this project's own models and "
               "events. Positions are drawn only from frames whose court passes the project's "
               "court check; a stroke label appears only where the classifier named one.")
    mode = st.radio("Source", (DEMO, STORED), horizontal=True, key="mode")
    if mode == DEMO:
        w, recs, out = _demo()
        st.warning("SYNTHETIC DEMO: generated video, invented players and two synthetic "
                   "contacts. The stroke model is the project's served one; nothing here is "
                   "a measurement of a real match.")
        from streamlit_app.services import stroke_report_diagnostics as SRD
        _status(SRD.model_status(out["result"], out["diagnostics"]))
        view = out["view"]
        frames = sorted(view["frames"])
        f = st.slider("Frame", frames[0], frames[-1], DM.CONTACTS[0][0], key="frame")
        rec = next((r for r in recs if r["frame_index"] == f), None)
        img = _frame_image(w["video_path"], f)
        c1, c2 = st.columns([3, 1])
        if img is not None:
            c1.image(RN.annotate(img, rec, view, f)["image"][:, :, ::-1], width="stretch",
                     caption="annotated frame %d" % f)
        c2.image(RN.replay_frame(view, f)["image"][:, :, ::-1], width="stretch",
                 caption="court replay (records only)")
        _trace_table(SRD.event_trace(out["result"], out["diagnostics"]))
        return

    from streamlit_app.services import pipeline_service as PS
    rows = PS.list_analyses()
    if not rows:
        st.info("No stored analysis.")
        return
    sid = st.selectbox("Stored analysis", [r["session_id"] for r in rows], key="sid")
    data = _stored(sid)
    _status(data["status"])
    view = data["view"]
    st.caption("Court state per frame: %s. No video is decoded in this mode."
               % view["court_states"])
    frames = sorted(view["frames"])
    if not frames:
        st.info("This analysis has no per-frame records.")
        return
    f = st.slider("Frame", frames[0], frames[-1], frames[0], key="sframe")
    st.image(RN.replay_frame(view, f)["image"][:, :, ::-1], width=260,
             caption="court replay, frame %d" % f)
    _trace_table(data["trace"])


st.set_page_config(page_title="COURTSIDE-style view", layout="wide")
if hasattr(st, "navigation"):
    st.navigation([st.Page(main, title="COURTSIDE-style view")], position="hidden").run()
else:
    main()
