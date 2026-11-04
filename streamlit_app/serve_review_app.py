"""
Serve subtype review tool — a human looks at the footage and decides.

RUN IT:
    .venv313\\Scripts\\streamlit.exe run streamlit_app/serve_review_app.py

WHY IT IS A SEPARATE APP
    This is not a production dashboard page. The production navigation is exactly nine
    pages and this tool belongs to none of them: it is an internal annotation instrument
    used by a registered reviewer, and putting it in the product would invite a reader to
    treat their own guess as ground truth.

THE ONE DESIGN RULE
    No decision is pre-selected. The radio opens on "— not yet decided —", and the Save
    button is disabled until the reviewer actively chooses. A default of "High Serve"
    would be recorded as a human judgement by anyone who clicked through quickly, and the
    entire point of this gate is that a human judgement actually happened.

    "Uncertain" is a first-class button, not a way out. It is recorded as uncertain and
    never becomes a training example.

MEDIA IS READ, NEVER COPIED
    Frames are decoded from the original video on demand. Nothing is written into the
    review directory except a small JSON record per event.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import serve_annotation_service as SA   # noqa: E402

st.set_page_config(page_title="Serve subtype review", page_icon="🏸", layout="wide")

# The button label a reviewer sees, and the label that gets stored.
CHOICES = [
    ("High Serve", SA.HIGH_SERVE),
    ("Flick Serve", SA.FLICK_SERVE),
    ("Low Serve", SA.LOW_SERVE),
    ("Uncertain", SA.UNCERTAIN),
    ("Not a Serve", SA.NOT_A_SERVE),
]
NOT_DECIDED = "— not yet decided —"


@st.cache_data(ttl=60, show_spinner=False)
def _frame(video_path: str, frame_id: int):
    """One decoded frame, as RGB. Cached so stepping does not re-open the file."""
    import cv2
    path = video_path if os.path.isabs(video_path) else os.path.join(ROOT, video_path)
    if not os.path.exists(path):
        return None
    from streamlit_app.services import video_eligibility_service as VE
    if VE.check_path(path, "annotation")["state"] != VE.CLEARED:
        return None
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        return None
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(frame_id))
    ok, frame = cap.read()
    cap.release()
    if not ok or frame is None:
        return None
    return cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)


def _pending(records):
    return [r for r in records.values() if r["status"] == SA.PENDING]


st.title("🏸 Serve subtype review")

# ------------------------------------------------------------------ reviewer gate
reg = SA.registry()
pol = SA.policy()

if reg["reviewer_registry_state"] != "ACTIVE":
    st.error(
        "**No reviewer is registered.**\n\n"
        "`config/reviewer_registry.json` has `reviewer_registry_state: EMPTY`. "
        "No decision can be recorded, because a decision without an attributable "
        "reviewer is not evidence.\n\n"
        "Register a real reviewer with `reviewer_id`, `display_name`, `role`, "
        "`status: ACTIVE`, `registered_at` and `scope: [\"serve_subtype_annotation\"]`, "
        "then reload.")
    st.caption("The tool below is deliberately inert until then. It is not a preview "
               "mode — nothing it shows can be saved.")

options = [r["reviewer_id"] for r in reg.get("active_reviewers") or []]
who = st.sidebar.selectbox("Reviewing as", options or ["(none registered)"],
                           disabled=not options)
st.sidebar.caption("Policy: existing BFMD flick_serve is **%s**"
                   % pol["existing_bfmd_flick_serve_policy"])
st.sidebar.caption("Independent review: %s" % (pol.get("independent_review_percentage")
                                               or "NOT_ESTABLISHED"))
secondary = st.sidebar.checkbox(
    "Record as SECOND reviewer", value=False,
    help="Stores this as an independent second opinion and computes agreement. Leave "
         "off unless somebody else has already reviewed this event.")

# ------------------------------------------------------------------ progress
records = SA.load_records()
if not records:
    st.warning("No review records exist yet. Run "
               "`serve_annotation_service.materialise()` to create them from the "
               "candidate manifest.")
    st.stop()

counts = SA.status_counts()
row = st.columns(5)
row[0].metric("Pending", counts.get(SA.PENDING, 0))
row[1].metric("Approved", counts.get(SA.APPROVED, 0))
row[2].metric("Uncertain", counts.get(SA.UNCERTAIN_STATUS, 0))
row[3].metric("Rejected", counts.get(SA.REJECTED, 0))
row[4].metric("Blocked", counts.get(SA.REVIEW_BLOCKED, 0))

pending = _pending(records)
if not pending:
    st.success("Nothing is pending. Every event carries a decision.")
    st.stop()

# ------------------------------------------------------------------ pick an event
matches = sorted({r["match_id"] for r in pending})
chosen_match = st.sidebar.selectbox("Match", ["(any)"] + matches)
queue = [r for r in pending
         if chosen_match == "(any)" or r["match_id"] == chosen_match]
queue.sort(key=lambda r: (r["match_id"], r["frame_id"] or 0))

index = st.session_state.get("sr_index", 0) % max(1, len(queue))
event = queue[index]
st.sidebar.caption("%d pending in this queue" % len(queue))

st.subheader("Event %d of %d" % (index + 1, len(queue)))
facts = st.columns(4)
facts[0].markdown("**Match**\n\n`%s`" % (event["match_id"] or "—")[:46])
facts[1].markdown("**Frame**\n\n`%s`" % event["frame_id"])
facts[2].markdown("**Timestamp**\n\n`%s s`" % event["timestamp_seconds"])
facts[3].markdown("**Original label**\n\n`%s`" % event["original_label"])
st.caption("Source video: `%s` · fps `%s` · window `%s–%s` · event id `%s`"
           % (event["source_video"], event["source_fps"],
              (event["frame_window"] or {}).get("start"),
              (event["frame_window"] or {}).get("end"), event["event_id"]))

# ------------------------------------------------------------------ the footage
window = event.get("frame_window") or {}
start, end = window.get("start"), window.get("end")
if start is None or end is None or not event.get("source_video"):
    st.error("This event has no decodable frame window. It is REVIEW_BLOCKED and must "
             "not be labelled.")
    st.stop()

offset = st.slider("Step through the 31-frame window", int(start), int(end),
                   int(event["frame_id"]), key="sr_offset",
                   help="The contact frame is the annotated serve. Step back to see the "
                        "preparation and forward to see the shuttle leave.")
image = _frame(event["source_video"], offset)
if image is None:
    st.error("Frame %d could not be decoded from the source video. Recorded as "
             "REVIEW_BLOCKED rather than guessed." % offset)
    st.stop()

fps = event.get("source_fps") or 0
caption = "frame %d" % offset
if fps:
    caption += "  ·  %.3f s  ·  %+d frames from the contact" % (
        offset / fps, offset - int(event["frame_id"]))
st.image(image, caption=caption, width="stretch")

step = st.columns(6)
if step[0].button("⏮ −15"):
    st.session_state["sr_offset"] = max(int(start), offset - 15)
    st.rerun()
if step[1].button("◀ −1"):
    st.session_state["sr_offset"] = max(int(start), offset - 1)
    st.rerun()
if step[2].button("⦿ contact"):
    st.session_state["sr_offset"] = int(event["frame_id"])
    st.rerun()
if step[3].button("+1 ▶"):
    st.session_state["sr_offset"] = min(int(end), offset + 1)
    st.rerun()
if step[4].button("+15 ⏭"):
    st.session_state["sr_offset"] = min(int(end), offset + 15)
    st.rerun()
if step[5].button("Skip this event"):
    st.session_state["sr_index"] = index + 1
    st.rerun()

# ------------------------------------------------------------------ the decision
st.divider()
st.markdown("### Decision")
st.caption("Nothing is pre-selected. Choose only what the footage supports — "
           "**Uncertain is a real answer**, not a failure to decide.")

labels = [NOT_DECIDED] + [shown for shown, _value in CHOICES]
picked = st.radio("Review label", labels, index=0, horizontal=True, key="sr_label")
note = st.text_input("Note (optional)", key="sr_note",
                     placeholder="what in the footage decided it, or why it is unclear")

decided = picked != NOT_DECIDED
value = dict(CHOICES).get(picked)

if not options:
    st.button("Save decision", disabled=True,
              help="No reviewer is registered, so no decision can be attributed.")
elif st.button("Save decision", type="primary", disabled=not decided):
    try:
        SA.record_decision(event["event_id"], value, who, notes=note,
                           secondary=secondary)
        st.session_state["sr_index"] = index + 1
        st.session_state["sr_label"] = NOT_DECIDED
        st.session_state["sr_note"] = ""
        st.rerun()
    except SA.AnnotationError as error:
        st.error(str(error))

if not decided:
    st.caption("Save is disabled until a label is chosen.")
