"""
PHASE 5C - High Serve contact annotation.

    .venv313/Scripts/streamlit run streamlit_app/high_serve_contact_app.py --server.port 8531

A reviewer steps through the source interval of each queued High Serve, marks the frame where
the SERVER'S RACKET STRIKES THE SHUTTLE, and saves - or rejects the candidate when that frame
cannot be seen with confidence. The automatic suggestion is shown, labelled, and never saved as
a contact on its own: the reviewer must put the frame on screen and press "Mark contact".
"""
from __future__ import annotations

import gzip
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import cv2                                                               # noqa: E402
import numpy as np                                                       # noqa: E402
import streamlit as st                                                   # noqa: E402

from streamlit_app.services import high_serve_contact_annotation_service as SVC  # noqa: E402
from streamlit_app.services import video_eligibility_service as VE          # noqa: E402

PERC_DIRS = [os.path.join(ROOT, "outputs", "phase5c", "perception"),
             os.path.join(ROOT, "outputs", "phase5b", "perception")]
PREVIEW = 15

RULE = ("**Contact** = the frame in which the SERVER'S RACKET STRIKES THE SHUTTLE. Not the "
        "serve start, the preparation, the shuttle leaving the hand, the end of the swing, or "
        "the receiver's return. If you cannot see it with confidence, reject the candidate.")


@st.cache_data(show_spinner=False)
def video_meta(path):
    VE.require(path, "annotation")
    cap = cv2.VideoCapture(path)
    meta = {"fps": cap.get(cv2.CAP_PROP_FPS) or 30.0,
            "frames": int(cap.get(cv2.CAP_PROP_FRAME_COUNT))}
    cap.release()
    return meta


@st.cache_data(show_spinner=False, max_entries=512)
def frame(path, f, width=None):
    VE.require(path, "annotation")
    cap = cv2.VideoCapture(path)
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(f))
    ok, img = cap.read()
    cap.release()
    if not ok:
        return None
    img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    if width:
        h = int(img.shape[0] * width / img.shape[1])
        img = cv2.resize(img, (width, h))
    return img


@st.cache_data(show_spinner=False)
def perception(event_id):
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", event_id)[:120] + ".json.gz"
    for d in PERC_DIRS:
        p = os.path.join(d, safe)
        if os.path.exists(p):
            with gzip.open(p, "rt", encoding="utf-8") as fh:
                return {r["frame_index"]: r for r in json.load(fh)["records"]
                        if isinstance(r.get("frame_index"), int)}
    return {}


def overlay(img, rec, scale):
    """Players and the shuttle as the pipeline saw them - context, never a decision."""
    if img is None or not rec:
        return img
    out = img.copy()
    for p in rec.get("players") or []:
        bb = p.get("bbox")
        if isinstance(bb, list) and len(bb) == 4:
            x0, y0, x1, y1 = (int(v * scale) for v in bb)
            cv2.rectangle(out, (x0, y0), (x1, y1), (60, 200, 255), 2)
    s = rec.get("shuttle")
    if isinstance(s, dict) and isinstance(s.get("bbox"), list):
        x0, y0, x1, y1 = (v * scale for v in s["bbox"])
        cv2.circle(out, (int((x0 + x1) / 2), int((y0 + y1) / 2)), 9, (255, 60, 60), 2)
    return out


def gif(path, lo, hi, width=480):
    from PIL import Image
    imgs = [frame(path, f, width) for f in range(lo, hi + 1)]
    imgs = [Image.fromarray(i) for i in imgs if i is not None]
    if not imgs:
        return None
    buf = io.BytesIO()
    imgs[0].save(buf, format="GIF", save_all=True, append_images=imgs[1:], duration=80, loop=0)
    return buf.getvalue()


def main():
    st.set_page_config(page_title="High Serve contact", layout="wide")
    st.title("High Serve contact annotation")
    st.caption(RULE)

    queue = SVC.load_queue()
    if not queue:
        st.error("No queue at reports/phase5c/high_serve_queue.json - run "
                 "`scripts/phase5c_serve_scale.py select` first.")
        return
    reviewers = SVC.active_reviewers()
    if not reviewers:
        st.error("No ACTIVE reviewer in config/reviewer_registry.json. Nothing can be saved.")
        return
    names = {"%s <%s>" % (r.get("display_name"), r["reviewer_id"]): r["reviewer_id"]
             for r in reviewers}
    annotator = names[st.sidebar.selectbox("Reviewer", sorted(names))]
    done = SVC.latest()
    show = st.sidebar.radio("Show", ["pending", "annotated", "all"], horizontal=True)
    items = [c for c in queue if show == "all" or (show == "pending") != (c["event_id"] in done)]
    st.sidebar.metric("Annotated", "%d / %d" % (len(done), len(queue)))
    if not items:
        st.info("Nothing to show under this filter.")
        return
    labels = ["%s  %s" % (c["event_id"], "(regression)" if c.get("regression_reference") else "")
              for c in items]
    c = items[st.sidebar.selectbox("Candidate", range(len(items)), format_func=lambda i: labels[i])]
    eid = c["event_id"]
    path = os.path.join(ROOT, c["video_path"])
    if not os.path.exists(path):
        st.error("Source video missing: %s" % c["video_path"])
        return
    answer = VE.check_path(path, "annotation")
    if answer["state"] != VE.CLEARED:
        st.error("This video is not cleared for annotation, so no frame is shown: %s"
                 % ", ".join(answer.get("reasons") or [answer["state"]]))
        return
    meta = video_meta(path)
    lo, hi = c["interval"]
    key = "f_" + eid
    if key not in st.session_state:
        st.session_state[key] = lo
    sug = SVC.suggestions().get(eid) or {}

    left, right = st.columns([3, 2])
    with right:
        st.subheader(eid)
        st.write({"dataset": c["dataset"], "source label": c["source_label"],
                  "source interval": "%d - %d" % (lo, hi), "server side": c.get("side"),
                  "player (source)": c.get("source_player"), "fps": round(meta["fps"], 3)})
        st.write("**%s** (failed validation - context only): %s"
                 % (SVC.AUTOMATIC_SUGGESTION, sug.get("frame", "none")))
        cols = st.columns(6)
        for col, (lab, d) in zip(cols, (("-5", -5), ("-1", -1), ("+1", 1), ("+5", 5),
                                         ("start", None), ("end", None))):
            if col.button(lab, key="%s_%s" % (key, lab)):
                cur = st.session_state[key]
                st.session_state[key] = lo if lab == "start" else hi if lab == "end" \
                    else min(hi, max(lo, cur + d))
        if sug.get("frame") is not None and st.button("Go to automatic suggestion (not a mark)"):
            st.session_state[key] = int(sug["frame"])
        f = st.slider("Frame", lo, hi, key=key)
        st.write("**Current frame** %d  -  **timestamp** %.3f s" % (f, f / meta["fps"]))
        prev = done.get(eid)
        if prev:
            st.info("Saved: %s, frame %s, by %s" % (prev["contact_annotation_status"],
                                                   prev.get("contact_frame"),
                                                   prev["annotator_id"]))
        conf = st.selectbox("Confidence", SVC.CONFIDENCE)
        notes = st.text_input("Notes")
        if st.button("Mark contact = frame %d and save" % f, type="primary"):
            try:
                rec = SVC.record_contact(eid, int(f), annotator, conf, notes)
                st.success("Saved contact %d" % rec["contact_frame"])
                if rec.get("regression"):
                    st.info("Regression reference revealed after save: ShuttleSet marked %d "
                            "(delta %+d)" % (rec["regression"]["reference_frame"],
                                             rec["regression"]["delta"]))
            except SVC.AnnotationError as e:
                st.error(str(e))
        reason = st.selectbox("Reject reason", SVC.REJECTION_REASONS)
        if st.button("Reject: contact uncertain, or not a High Serve"):
            try:
                SVC.record_rejection(eid, reason, annotator, notes)
                st.warning("Rejected (%s)" % reason)
            except SVC.AnnotationError as e:
                st.error(str(e))
    with left:
        perc = perception(eid)
        img = frame(path, f)
        scale = 1.0
        st.image(overlay(img, perc.get(f), scale), caption="frame %d" % f,
                 width="stretch")
        st.caption("Boxes: players (orange) and shuttle (red) as the perception pipeline saw "
                   "them - context only.")
        if st.button("Play +-%d around this frame" % PREVIEW):
            g = gif(path, max(0, f - PREVIEW), min(meta["frames"] - 1, f + PREVIEW))
            if g:
                st.image(g)
        st.write("**+-%d-frame preview**" % PREVIEW)
        strip = [(g, frame(path, g, 160)) for g in range(f - PREVIEW, f + PREVIEW + 1, 3)
                 if 0 <= g < meta["frames"]]
        cols = st.columns(len(strip))
        for col, (g, im) in zip(cols, strip):
            if im is not None:
                col.image(im, caption=str(g))


if __name__ == "__main__":
    main()
