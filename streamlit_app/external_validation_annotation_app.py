"""
TEMPORARY blind ground-truth annotation for the external validation.

    .venv313/Scripts/streamlit run streamlit_app/external_validation_annotation_app.py --server.port 8533
    (or, restarted automatically after a crash: python scripts/run_annotation_app_supervised.py)

Blind by construction: no model is loaded here and no prediction exists until the set is locked,
and the source dataset's own stroke labels are never shown (they stay in a hidden file).
Only an ACTIVE reviewer whose registry scope includes "external_validation_annotation" can save.

Reliability (src/external_validation/annotation_safety.py): one decoder per video behind a lock
with last-safe-frame recovery; every save is journalled (write-ahead, fsynced) around
annotation.record and the store is fsynced after it; position and the unsaved form are
checkpointed on every change and restored after a restart; a damaged store line is reported and
repaired only on request, with a backup. Labels are still written only by annotation.record.
"""
from __future__ import annotations

import collections
import json
import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.external_validation import common as K, annotation as A           # noqa: E402
from src.external_validation import annotation_safety as S                 # noqa: E402

LEAKAGE = os.path.join(K.OUT_DIR, "leakage.json")
SIDES = ["near", "far", "(no hitter)"]
st.set_page_config(page_title="External validation annotation", layout="wide")


@st.cache_resource
def reader(path):
    """One decoder per video, shared by every session but serialised by its own lock."""
    return S.SafeVideoReader(path)


def read(path, f):
    # asked on every read, outside the cached decoder: a withdrawn clearance applies at once, and a
    # refused video reads as unreadable, which this app already shows
    from streamlit_app.services import video_eligibility_service as VE
    if VE.check_path(path, "annotation")["state"] != VE.CLEARED:
        return None, None, S.UNREADABLE
    return reader(path).read(f)


def store_view():
    """(ground truth, damaged lines): the contract's view when the store is healthy, the same
    view from the intact lines when a crash left a damaged one - never a crash."""
    good, bad = S.read_store(K.GROUND_TRUTH)
    if not bad:
        return A.ground_truth(), []
    return S.latest_per_event(good), bad


def restore(rid, accepted):
    """Once per reviewer per browser session: the last position and the unsaved form."""
    if st.session_state.get("_restored_for") == rid:
        return None
    st.session_state["_restored_for"] = rid
    ck = S.load_checkpoint(rid)
    if not ck:
        return None
    if ck.get("video") in accepted:
        st.session_state["video"] = ck["video"]
    if isinstance(ck.get("frame"), int):
        st.session_state["frame"] = ck["frame"]
    d = ck.get("draft") or {}
    for key, opts in (("d_side", SIDES), ("d_label", list(K.ALLOWED_LABELS)),
                      ("d_serve", list(A.SERVE_FLAGS)), ("d_conf", list(A.CONFIDENCE))):
        if d.get(key) in opts:
            st.session_state[key] = d[key]
    for key in ("d_player", "d_notes"):
        if isinstance(d.get(key), str):
            st.session_state[key] = d[key]
    return ck


def annotate():
    st.title("External validation - blind stroke annotation")
    st.caption("No model prediction is computed or shown here. Source-dataset labels are hidden. "
               "Label what you SEE; if it is not clearly one of the 9 classes, use UNCERTAIN, "
               "NOT_A_STROKE, INSUFFICIENT_EVIDENCE or REVIEW_REQUIRED.")

    if os.path.exists(A.LOCK_FLAG()):
        st.error("The validation set is LOCKED - labels can no longer change.")
        st.stop()
    if not os.path.exists(LEAKAGE) or not os.path.exists(K.INVENTORY):
        st.warning("The leakage check has not finished - no video is accepted yet.")
        st.stop()

    inv = {r["id"]: r for r in json.load(open(K.INVENTORY, encoding="utf-8"))["videos"] if r.get("id")}
    leak = {v["id"]: v for v in json.load(open(LEAKAGE, encoding="utf-8"))["videos"]}
    accepted = [k for k, v in leak.items() if v["decision"] == "ACCEPTED"]

    regs = [r for r in A.reviewers() if r.get("status") == "ACTIVE"]
    rid = st.sidebar.selectbox("Reviewer (config/reviewer_registry.json)",
                               [r["reviewer_id"] for r in regs] or ["- none registered -"])
    can_save = True
    try:
        A.authorised(rid)
    except A.AnnotationError as e:
        can_save = False
        st.sidebar.error(str(e))
    resumed = restore(rid, accepted)
    if resumed:
        st.sidebar.info("Resumed where you were: %s, frame %s (saved %s)." % (
            resumed.get("video"), resumed.get("frame"), resumed.get("saved_at")))

    # ---- store health and interrupted saves (after a crash or a restart)
    gt, damaged = store_view()
    if damaged:
        st.error("The label store has %d damaged line(s) - most likely a save interrupted by a "
                 "crash. Your %d other labels are intact and shown below." % (len(damaged),
                                                                               len(gt)))
        if st.button("Repair the store (a backup is kept; damaged lines are quarantined)"):
            st.write(S.repair_store(K.GROUND_TRUTH))
            st.rerun()
    if can_save:
        for t in S.recover(rid):
            p = t.get("payload") or {}
            if t["status"] == "RECOVERED":
                st.info("A save interrupted by a restart was found in the store: %s (%s)." % (
                    p.get("event_id"), p.get("label") or p.get("kind")))
                continue
            if p.get("kind") == "withdraw":
                st.warning("A withdrawal of %s was NOT saved (the app stopped first). Withdraw "
                           "it again below if you still want to." % p.get("event_id"))
                if st.button("Dismiss", key="dismiss_" + t["txn"]):
                    S.dismiss(rid, t["txn"])
                    st.rerun()
                continue
            st.warning("A label you submitted was NOT saved (the app stopped first): video %s, "
                       "frame %s, %s. It is not in the store - load it and save it again, or "
                       "dismiss it." % (p.get("video"), p.get("frame"), p.get("label")))
            c1, c2 = st.columns(2)
            if c1.button("Load it into the form", key="load_" + t["txn"]):
                if p.get("video") in accepted:
                    st.session_state["video"] = p["video"]
                st.session_state["frame"] = int(p.get("frame") or 0)
                for key in ("d_side", "d_label", "d_serve", "d_conf", "d_player", "d_notes"):
                    if p.get(key) is not None:
                        st.session_state[key] = p[key]
                S.dismiss(rid, t["txn"])
                st.rerun()
            if c2.button("Dismiss", key="dismiss_" + t["txn"]):
                S.dismiss(rid, t["txn"])
                st.rerun()

    vid = st.sidebar.selectbox("Validation video (accepted only)", accepted, key="video",
                               format_func=lambda k: "%s - group %s - %s" % (
                                   k, inv[k]["group"], inv[k]["original_filename"][:50]))
    v = inv[vid]
    excl = leak[vid].get("excluded_ranges_s") or []
    st.sidebar.write("Group %s (%s); %s fps; %d frames" % (v["group"], v["group_meaning"],
                                                          v["fps"], v["frames"]))
    if excl:
        st.sidebar.warning("Excluded (possible overlap with project footage): %s" % excl)

    cands = [c for c in K.jl(K.CANDIDATES) if c["validation_video_id"] == vid]
    ci = None
    if cands:
        ci = st.sidebar.number_input("Candidate location (%d)" % len(cands), 0, len(cands) - 1, 0)
        if st.sidebar.button("Go to candidate"):
            st.session_state["frame"] = cands[ci]["search_start_frame"]
    frame = int(st.session_state.get("frame", 0))
    frame = max(0, min(v["frames"] - 1, frame))
    cols = st.columns(7)
    for col, d in zip(cols, (-15, -5, -1, 0, 1, 5, 15)):
        if d and col.button("%+d" % d):
            frame = max(0, min(v["frames"] - 1, frame + d))
    frame = int(st.number_input("Frame", 0, max(0, v["frames"] - 1), frame))
    st.session_state["frame"] = frame

    img, got, status = read(v["abs_path"], frame)
    if status == S.NEAREST_SAFE_FRAME:
        st.warning("Frame %d could not be decoded; showing the nearest readable frame %d. "
                   "Label only what that frame really shows." % (frame, got))
    elif status == S.UNREADABLE:
        st.error("Frame %d and its neighbours could not be decoded (logged). Move to another "
                 "frame; nothing is lost." % frame)
    if img is not None:
        st.image(img, caption="frame %d  (t = %.2f s)" % (got, got / v["fps"]),
                 width="stretch")
    strip = [read(v["abs_path"], max(0, frame + d)) for d in (-12, -6, -3, 3, 6, 12)]
    sc = st.columns(6)
    for c, (im, g, _st), d in zip(sc, strip, (-12, -6, -3, 3, 6, 12)):
        if im is not None:
            c.image(im, caption="%+d" % d if g == max(0, frame + d) else "%+d (nearest: %d)"
                    % (d, g), width="stretch")

    st.subheader("Ground truth for the contact at frame %d" % frame)
    in_excl = any(a <= frame / v["fps"] <= b for a, b in excl)
    side = st.radio("Hitter", SIDES, horizontal=True, key="d_side")
    label = st.radio("Label", list(K.ALLOWED_LABELS), horizontal=True, key="d_label")
    serve_flag = st.radio("Serve", list(A.SERVE_FLAGS), horizontal=True, key="d_serve",
                          help="GENERIC_SERVE = a serve whose subtype is not evident: label it "
                               "UNCERTAIN or INSUFFICIENT_EVIDENCE.")
    confidence = st.radio("Your confidence", list(A.CONFIDENCE), horizontal=True, key="d_conf")
    player = st.text_input("Player (optional, if known)", key="d_player")
    notes = st.text_area("Notes (e.g. unsupported stroke type, why uncertain)", key="d_notes")
    draft = {"d_side": side, "d_label": label, "d_serve": serve_flag, "d_conf": confidence,
             "d_player": player, "d_notes": notes}
    ok = st.button("Save", disabled=not can_save or in_excl)
    if in_excl:
        st.error("This time lies in a range that may overlap project footage - not annotatable.")
    if ok:
        hitter = None if side == "(no hitter)" else side
        txn = S.begin(rid, dict(draft, kind="record", video=vid, frame=frame, label=label,
                                reviewer=rid, event_id=A.event_id(vid, frame, hitter)))
        try:
            rec = A.record(vid, frame, v["fps"], hitter, label,
                           confidence, rid, notes, serve_flag, player or None,
                           frame_count=v["frames"])
            S.durable(K.GROUND_TRUTH)
            S.commit(rid, txn, rec["event_id"])
            st.success("saved %s = %s" % (rec["event_id"], label))
            draft = {}
        except A.AnnotationError as e:
            S.abort(rid, txn, str(e))
            st.error(str(e))
        gt, damaged = store_view()

    mine = sorted((r for r in gt if r["validation_video_id"] == vid), key=lambda r: r["contact_frame"])
    with st.expander("Your events in this video (%d) - withdraw a duplicate or a mistake" % len(mine)):
        for r in mine:
            st.write("frame %d (t %.2f s), %s, hitter %s, %s" % (
                r["contact_frame"], r["timestamp_s"] or 0, r["ground_truth_class"],
                r.get("hitter_side"), r["confidence"]))
        if mine:
            with st.form("withdraw"):
                wid = st.selectbox("Event", [r["event_id"] for r in mine])
                why = st.text_input("Reason for withdrawing")
                go = st.form_submit_button("Withdraw", disabled=not can_save)
            if go:
                txn = S.begin(rid, {"kind": "withdraw", "event_id": wid, "reviewer": rid,
                                    "reason": why})
                try:
                    A.withdraw(wid, rid, why)
                    S.durable(K.GROUND_TRUTH)
                    S.commit(rid, txn, wid)
                    st.success("withdrawn %s" % wid)
                except A.AnnotationError as e:
                    S.abort(rid, txn, str(e))
                    st.error(str(e))
    cnt = collections.Counter(r["ground_truth_class"] for r in gt)
    st.sidebar.markdown("**Your labels so far: %d**" % len(gt))
    for c in K.ALLOWED_LABELS:
        n = cnt.get(c, 0)
        flag = "" if c in K.REJECTION_STATES else (" (target %d)" % K.MIN_PER_CLASS
                                                   if n < K.MIN_PER_CLASS else " ok")
        st.sidebar.write("%s: %d%s" % (c, n, flag))
    # checkpoint: position and the unsaved form, on every rerun (resume after a restart)
    if can_save:
        try:
            S.save_checkpoint(rid, {"video": vid, "frame": frame, "candidate_index": ci,
                                    "draft": draft})
        except OSError as e:                     # never lose the page over a checkpoint
            st.sidebar.caption("position not checkpointed this time (%s)" % type(e).__name__)


# This file is the ONLY page. Without an explicit navigation Streamlit would auto-discover
# streamlit_app/pages/ (the coach dashboard, whose Video Analysis page can run the stroke
# classifier) and link it from this sidebar - a route to model output during blind
# annotation. Declaring the navigation disables that discovery.
st.navigation([st.Page(annotate, title="External validation annotation", default=True)],
              position="hidden").run()
