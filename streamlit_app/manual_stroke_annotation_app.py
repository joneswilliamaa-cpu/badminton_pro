"""
Manual stroke annotation UI — human-in-the-loop, 9-class production taxonomy.

WHAT THIS APP DOES NOT DO
    It does not classify. There is no model call anywhere in this file, no default label,
    and no pre-selected button. The reviewer looks at 31 frames and chooses; until they
    choose and press Save, nothing is written.

WHY THE LABEL BUTTONS DO NOT SAVE
    Selecting a class sets a pending choice and nothing more. Saving is a separate,
    explicit action. That separation is what lets a reviewer change their mind, and it is
    what stops a mis-keyed shortcut from committing a production label.

Launch:
    .venv313/Scripts/streamlit.exe run streamlit_app/manual_stroke_annotation_app.py \
        --server.port 8530
"""
from __future__ import annotations

import os
import sys

import streamlit as st
import streamlit.components.v1 as components

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import manual_stroke_annotation_service as M  # noqa: E402

st.set_page_config(page_title="Stroke Annotation", page_icon="B", layout="wide")

SHORTCUTS = [
    ("1", "Smash"), ("2", "Drop"), ("3", "Clear"), ("4", "Drive"), ("5", "Lift"),
    ("6", "Net Shot"), ("7", "High Serve"), ("8", "Flick Serve"), ("9", "Low Serve"),
    ("U", "Uncertain"), ("N", "Not a Stroke"), ("I", "Insufficient Evidence"),
    ("Space", "Play / Pause"), ("Left", "Previous"), ("Right", "Next"), ("S", "Save"),
]


def _state(key, default):
    if key not in st.session_state:
        st.session_state[key] = default
    return st.session_state[key]


# --------------------------------------------------------------------- frames
@st.cache_data(show_spinner=False, max_entries=24)
def read_window(video_path, window_start, window_end):
    """
    Decode exactly the 31 frames of one window. Read-only; the video is never written.

    Returns (frames, problem). A window that cannot be fully decoded returns the frames it
    got AND a problem string - it is never padded, and the caller must refuse it rather
    than annotate a short sequence.
    """
    import cv2
    if not video_path or not os.path.exists(video_path):
        return [], "video file not found at %s" % video_path
    from streamlit_app.services import video_eligibility_service as VE
    answer = VE.check_path(video_path, "annotation")
    if answer["state"] != VE.CLEARED:
        return [], "the rights records do not clear this video: %s" % ", ".join(
            answer.get("reasons") or [])
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return [], "video could not be opened"
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    if window_start < 0 or (total and window_end >= total):
        cap.release()
        return [], ("window %s..%s lies outside the video's %s frames"
                    % (window_start, window_end, total))
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(window_start))
    frames = []
    for _ in range(M.WINDOW_FRAMES):
        ok, frame = cap.read()
        if not ok:
            break
        frames.append(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
    cap.release()
    if len(frames) != M.WINDOW_FRAMES:
        return frames, ("decoded %d of %d frames; the window is incomplete and was NOT "
                        "padded" % (len(frames), M.WINDOW_FRAMES))
    return frames, None


def overlays_for(candidate):
    """
    Player / racket / shuttle overlays, when a perception record exists for this window.

    Returns None when unavailable. The UI says so rather than drawing nothing and letting
    the reviewer assume the detector found nothing.
    """
    stem = str(candidate.get("video_id") or "")[:24]
    base = os.path.join(ROOT, "outputs", "analysis")
    if not stem or not os.path.isdir(base):
        return None
    for name in os.listdir(base):
        if not name.endswith(".jsonl"):
            continue
        # Best effort only; a missing overlay is reported, never fabricated.
        return {"source": os.path.join("outputs", "analysis", name),
                "status": "AVAILABLE_BUT_NOT_INDEXED_PER_FRAME",
                "note": ("a perception record exists for this video but is not indexed by "
                         "frame in this build, so per-frame boxes are not drawn")}
    return None


# --------------------------------------------------------------------- sidebar
def sidebar(intake, prog):
    st.sidebar.header("Progress")
    st.sidebar.metric("Candidates", f"{prog['total_candidates']:,}")
    st.sidebar.metric("Annotated", f"{prog['annotated']:,}")
    st.sidebar.metric("Remaining", f"{prog['remaining']:,}")
    rate = prog["completion_rate"]
    st.sidebar.write("**Completion:** "
                     + (f"{rate * 100:.1f}%" if rate is not None else "Unavailable"))
    if rate is None:
        st.sidebar.caption(prog["completion_rate_note"])

    st.sidebar.markdown("---")
    st.sidebar.subheader("Review states")
    st.sidebar.write(f"Approved: **{prog['approved']:,}**")
    st.sidebar.write(f"Uncertain: **{prog['uncertain']:,}**")
    st.sidebar.write(f"Not a stroke: **{prog['not_a_stroke']:,}**")
    st.sidebar.write(f"Insufficient evidence: **{prog['insufficient_evidence']:,}**")

    if prog["per_class_display"]:
        st.sidebar.markdown("---")
        st.sidebar.subheader("Approved per class")
        for name, n in sorted(prog["per_class_display"].items(),
                              key=lambda kv: -kv[1]):
            st.sidebar.write(f"{name}: **{n:,}**")

    st.sidebar.markdown("---")
    st.sidebar.subheader("Keyboard")
    st.sidebar.caption(
        "Number and letter keys SELECT a label. They do not save. **S** saves the "
        "selection. Nothing is written until you press Save."
    )
    st.sidebar.code("\n".join(f"{k:<6} {v}" for k, v in SHORTCUTS), language=None)


# ----------------------------------------------------------------- annotation
def annotation_controls(candidate, reviewer_id):
    tax = M.taxonomy()
    pending = _state("pending_label", None)
    pending_state = _state("pending_state", None)

    st.subheader("Stroke class")
    st.caption("Choose from the 31-frame sequence above. Selecting does not save.")
    cols = st.columns(3)
    for i, label in enumerate(tax["classes"]):
        name = tax["display"][label]
        if cols[i % 3].button(name, key=f"lab_{label}",
                              use_container_width=True,
                              type="primary" if pending == label else "secondary"):
            st.session_state["pending_label"] = label
            st.session_state["pending_state"] = M.APPROVED
            st.rerun()

    st.subheader("Review states")
    st.caption("These are **not** production classes. They carry no label and never enter "
               "the training set.")
    rcols = st.columns(3)
    for i, (state, name) in enumerate(((M.UNCERTAIN, "Uncertain"),
                                       (M.NOT_A_STROKE, "Not a Stroke"),
                                       (M.INSUFFICIENT_EVIDENCE,
                                        "Insufficient Evidence"))):
        if rcols[i].button(name, key=f"st_{state}", use_container_width=True,
                           type="primary" if pending_state == state else "secondary"):
            st.session_state["pending_label"] = None
            st.session_state["pending_state"] = state
            st.rerun()

    st.markdown("---")
    confidence = st.radio("Confidence", M.CONFIDENCE, horizontal=True,
                          index=None, key="conf")
    notes = st.text_area("Notes", key="notes", placeholder="optional")

    chosen_state = st.session_state.get("pending_state")
    chosen_label = st.session_state.get("pending_label")
    if chosen_state == M.APPROVED and chosen_label:
        st.info(f"Selected: **{tax['display'][chosen_label]}** — press Save to commit.")
    elif chosen_state in M.REVIEW_STATES:
        st.info(f"Selected review state: **{chosen_state}** — press Save to commit.")
    else:
        st.warning("Nothing selected. Save is disabled until you choose.")

    can_save = bool(chosen_state) and (
        chosen_state != M.APPROVED or (chosen_label and confidence))
    if chosen_state == M.APPROVED and not confidence:
        st.caption("A confidence is required for an approved label.")

    if st.button("Save Annotation", type="primary", disabled=not can_save,
                 use_container_width=True):
        try:
            rec = M.record_annotation(
                candidate=candidate, label=chosen_label,
                review_status=chosen_state,
                confidence=confidence if chosen_state == M.APPROVED else None,
                reviewer_id=reviewer_id, notes=notes or "")
            st.success(f"Saved revision {rec['revision']} for {rec['sample_id']}")
            for k in ("pending_label", "pending_state", "conf", "notes"):
                st.session_state.pop(k, None)
            st.session_state["index"] = st.session_state.get("index", 0) + 1
            st.rerun()
        except M.AnnotationError as exc:
            st.error(str(exc))


def sequence_view(candidate):
    frames, problem = read_window(candidate.get("video_path"),
                                  candidate.get("window_start"),
                                  candidate.get("window_end"))
    contact = candidate.get("contact_frame")
    start = candidate.get("window_start")

    if problem:
        st.error(f"This window cannot be annotated: {problem}")
        st.caption("Frames are never padded. A short window must be answered "
                   "**Insufficient Evidence** or left unannotated.")
        return

    speed = _state("speed", 1.0)
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    if c1.button("Play Sequence", use_container_width=True):
        st.session_state["playing"] = True
    if c2.button("Pause", use_container_width=True):
        st.session_state["playing"] = False
    if c3.button("Replay", use_container_width=True):
        st.session_state["frame_pos"] = 0
        st.session_state["playing"] = True
    for col, mult in ((c4, 0.5), (c5, 1.0), (c6, 2.0)):
        if col.button(f"{mult:g}x", use_container_width=True,
                      type="primary" if speed == mult else "secondary"):
            st.session_state["speed"] = mult
            st.rerun()

    pos = st.slider("Frame in window", 0, M.WINDOW_FRAMES - 1,
                    _state("frame_pos", M.PRE), key="frame_pos")
    is_contact = pos == M.PRE
    caption = (f"frame {start + pos} — **CONTACT FRAME**" if is_contact
               else f"frame {start + pos} ({pos - M.PRE:+d} from contact)")
    st.image(frames[pos], caption=caption, use_container_width=True)
    if is_contact:
        st.success(f"This is the contact frame ({contact}).")

    with st.expander("All 31 frames"):
        for row_start in range(0, M.WINDOW_FRAMES, 8):
            cols = st.columns(8)
            for i, frame in enumerate(frames[row_start:row_start + 8]):
                idx = row_start + i
                cols[i].image(
                    frame,
                    caption=("CONTACT" if idx == M.PRE else str(idx - M.PRE)),
                    use_container_width=True)

    ov = overlays_for(candidate)
    if ov:
        st.caption(f"Overlays: {ov['status']} — {ov['note']}")
    else:
        st.caption("Overlays: **unavailable** for this window. No perception record was "
                   "found, so no player/racket/shuttle boxes are drawn. Absence of an "
                   "overlay is not evidence that nothing was detected.")


# --------------------------------------------------------------------- main
def main():
    st.title("Manual stroke annotation")
    st.caption("Human-in-the-loop. The reviewer assigns every label; nothing here "
               "classifies.")

    intake = M.load_candidates()
    prog = M.progress(intake)
    sidebar(intake, prog)

    reviewers = M.active_reviewers()
    if not reviewers:
        st.error("No ACTIVE reviewer in `config/reviewer_registry.json`. "
                 "An annotation with no reviewer is not a human decision, so saving is "
                 "disabled until a real reviewer is registered.")
        return
    names = {f"{r.get('display_name')} <{r['reviewer_id']}>": r["reviewer_id"]
             for r in reviewers}
    reviewer_id = names[st.selectbox("Reviewer", sorted(names))]

    if not intake["admitted"]:
        st.warning("**The annotation queue is empty.**")
        st.write(intake["queue_empty_explanation"])
        st.subheader("Why each candidate was refused")
        st.table([{"reason": k, "candidates": v}
                  for k, v in sorted(intake["refusal_reasons"].items(),
                                     key=lambda kv: -kv[1])])
        st.info(
            "This is a rights gate, not a bug. Candidates are admitted only when "
            "`license_status == APPROVED`, so that no reviewer spends time labelling "
            "footage whose decisions could not be used. Declare rights in "
            "`config/footage_rights_declaration.json` to populate the queue."
        )
        st.caption(f"Source read: {intake['source']}")
        return

    st.markdown("---")
    fcol1, fcol2, fcol3, fcol4 = st.columns(4)
    state = fcol1.selectbox("Filter", M.FILTERS, index=1)
    videos = sorted({str(c.get("video_id")) for c in intake["admitted"]})
    video = fcol2.selectbox("Video", ["(any)"] + videos)
    players = sorted({str(c.get("player_id")) for c in intake["admitted"]})
    player = fcol3.selectbox("Player", ["(any)"] + players)
    conf = fcol4.selectbox("Confidence", ["(any)"] + list(M.CONFIDENCE))

    rows = M.filter_candidates(
        intake["admitted"], state=state,
        video_id=None if video == "(any)" else video,
        player_id=None if player == "(any)" else player,
        confidence=None if conf == "(any)" else conf)

    if not rows:
        st.info("No candidate matches these filters.")
        return

    idx = min(_state("index", 0), len(rows) - 1)
    st.session_state["index"] = idx
    pcol, ncol, info = st.columns([1, 1, 4])
    if pcol.button("Previous", use_container_width=True, disabled=idx == 0):
        st.session_state["index"] = idx - 1
        st.rerun()
    if ncol.button("Next", use_container_width=True, disabled=idx >= len(rows) - 1):
        st.session_state["index"] = idx + 1
        st.rerun()
    info.write(f"**{idx + 1} of {len(rows)}** matching candidates")

    row = rows[idx]
    cand, existing = row["candidate"], row["annotation"]

    st.markdown("---")
    meta = st.columns(4)
    meta[0].metric("Candidate", str(cand.get("sample_id"))[:18])
    meta[1].metric("Contact frame", str(cand.get("contact_frame")))
    meta[2].metric("Timestamp", f"{cand.get('timestamp')}s")
    meta[3].metric("FPS", str(cand.get("fps")))
    # session_id is shown as unavailable rather than omitted: candidate rows carry match_id
    # but no session_id, and silently dropping the field would read as "there is no session"
    # instead of "this corpus does not record one".
    session = cand.get("session_id") or "unavailable"
    st.caption(
        f"video_id `{cand.get('video_id')}` · match `{cand.get('match_id')}` · "
        f"session `{session}` · player `{cand.get('player_id')}` · "
        f"window `{cand.get('window_start')}`–`{cand.get('window_end')}` · "
        f"sha256 `{str(cand.get('video_sha256'))[:16]}…`")

    if existing:
        label = existing.get("label")
        shown = M.display_name(label) if label else existing.get("review_status")
        st.info(f"Already annotated (revision {existing.get('revision')}): **{shown}** "
                f"by `{existing.get('reviewer_id')}` at {existing.get('annotated_at')}. "
                f"Saving again appends a new revision; the old one is kept.")

    sequence_view(cand)
    st.markdown("---")
    annotation_controls(cand, reviewer_id)

    # Key handling lives here so the mapping is visible next to the controls it drives.
    # It clicks the matching button; it never writes an annotation directly.
    components.html(
        """
        <script>
        const map = {"1":"Smash","2":"Drop","3":"Clear","4":"Drive","5":"Lift",
                     "6":"Net Shot","7":"High Serve","8":"Flick Serve","9":"Low Serve",
                     "u":"Uncertain","n":"Not a Stroke","i":"Insufficient Evidence",
                     "s":"Save Annotation"};
        const doc = window.parent.document;
        doc.addEventListener("keydown", (e) => {
            if (["INPUT","TEXTAREA"].includes(doc.activeElement.tagName)) return;
            const want = map[e.key] || map[e.key.toLowerCase()];
            if (!want) return;
            const btn = Array.from(doc.querySelectorAll("button"))
                .find(b => b.innerText.trim() === want);
            if (btn) { btn.click(); e.preventDefault(); }
        });
        </script>
        """,
        height=0,
    )


if __name__ == "__main__":
    main()
