"""
Contact trial display - TRIAL ONLY, not the production dashboard.

    streamlit run trial_apps/contact_trial_app.py --server.port 8541

Read-only over `outputs/contact_stroke/trial/results/*.json` (written by
scripts/contact_trial_run.py), or the folder named by CONTACT_TRIAL_RESULTS.

WHY IT LIVES OUTSIDE streamlit_app/
    Any entry script under streamlit_app/ inherits streamlit_app/pages/ through Streamlit's page
    auto-discovery, which would put the production coach pages (and their models) inside this
    trial app. This directory has no pages/ folder, and the production dashboard does not link
    here, so the two cannot reach each other.

WHAT IT SHOWS, PER PREDICTED CONTACT
    the frame reference and the authoritative presentation time (and how far the production
    convention, index / fps, would have put it); the detector's uncalibrated score and the
    candidate status or abstention reason; nearby shuttle detections and their offsets; racket
    and wrist availability; the tracker warm-up state; the model and configuration versions;
    timestamp-gap warnings for the interval.

PRIVACY
    No file name and no player name is displayed: a video is its sha256 prefix, a player a local
    track number. Every prediction is labelled UNVERIFIED.
"""
from __future__ import annotations

import glob
import json
import os

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = os.environ.get("CONTACT_TRIAL_RESULTS") or os.path.join(
    ROOT, "outputs", "contact_stroke", "trial", "results")
UNVERIFIED = "UNVERIFIED MODEL PREDICTION - not a validated contact"


def load_results(folder: str = RESULTS):
    out = []
    for p in sorted(glob.glob(os.path.join(folder, "*.json"))):
        if os.path.basename(p) == "index.json":
            continue
        try:
            out.append(json.load(open(p, encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return out


def candidate_rows(doc):
    rows = []
    for c in doc.get("candidates") or []:
        ev = c.get("evidence") or {}
        near = c.get("nearby_shuttle") or []
        missing = ev.get("missing_evidence") or []
        rows.append({
            "Frame": c.get("frame"),
            "Time (pts, s)": c.get("timestamp_s_pts"),
            "index/fps would say (s)": c.get("timestamp_s_index_over_fps"),
            "Status": (c.get("status") or "").replace("CANDIDATE_", ""),
            "Reason": ", ".join(c.get("reasons") or []) or "-",
            "Score (uncalibrated)": round(float(c.get("detector_probability") or 0), 3),
            "Shuttle detections nearby": len(near),
            "Shuttle offsets (frames)": " ".join(f"{x['frame_offset']:+d}" for x in near) or "-",
            "Racket near": "no" if "RACKET_NEAR_PEAK" in missing else "yes",
            "Wrist visible": "no" if "WRIST_NEAR_PEAK" in missing else "yes",
            "Player (local track)": (c.get("candidate_player") or {}).get("local_track_id"),
            "Label": "UNVERIFIED",
        })
    return rows


def render(docs):
    st.title("Contact trial (not production)")
    st.error(UNVERIFIED + ". These events come from the served contact model run on a trial "
             "path. None has been checked by a person; no accuracy figure applies to them.")
    if not docs:
        st.info("No trial results yet. Run `python scripts/contact_trial_run.py`.")
        return
    labels = [f"{d.get('trial_id')} - {d.get('video')}" for d in docs]
    pick = st.selectbox("Trial run", range(len(docs)), format_func=lambda i: labels[i])
    doc = docs[pick]
    tb = doc.get("timebase") or {}
    ts = doc.get("tracker_state") or {}
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Predicted contacts", len(doc.get("candidates") or []))
    c2.metric("Tracker at scoring start", ts.get("state") or "-")
    c3.metric("Timing class", tb.get("timing_class") or "-")
    c4.metric("Warm-up frames", ts.get("warmup_frames_processed"))
    gaps = tb.get("gaps_inside_scored_interval") or []
    if gaps:
        st.warning("Timestamp gaps inside this interval: "
                   + "; ".join(f"{g['gap_s']:.3f} s before frame {g['before_index']}"
                               for g in gaps)
                   + ". Times below are presentation times; index / fps would be wrong here.")
    for note in tb.get("interval_notes") or []:
        st.warning("Interval boundary: " + note)
    if tb.get("timing_class") != "CFR":
        st.caption(f"Nominal {tb.get('nominal_fps')} fps; OpenCV reports "
                   f"{tb.get('opencv_fps')} fps; largest drift of index / fps from the true "
                   f"times: {tb.get('max_deviation_from_cfr_grid_s')} s.")
    if ts.get("state") in ("COLD", "PARTIAL", "REINITIALISED_BY_CUT"):
        st.warning(f"Tracker state {ts.get('state')}: player evidence near the start of the "
                   f"interval may be incomplete (cuts in warm-up: "
                   f"{ts.get('camera_cuts_in_warmup') or 'none'}, frames since last cut: "
                   f"{ts.get('frames_since_last_cut')}).")
    st.caption(f"Requested {doc.get('requested_s')} s; scored frames cover "
               f"{doc.get('realised_s')} s. Events in warm-up or trailing context are never "
               f"shown as results ({len(doc.get('excluded_outside_scored_interval') or [])} "
               f"excluded).")
    st.subheader("Predicted contacts")
    rows = candidate_rows(doc)
    if rows:
        st.dataframe(rows, hide_index=True, width="stretch")
    else:
        st.caption("No candidate in the scored interval.")
    st.subheader("Model and inference configuration")
    run = doc.get("detector_run") or {}
    st.dataframe([{"Field": k, "Value": str(v)} for k, v in (
        ("trial version", doc.get("trial_version")),
        ("model", run.get("model_version")), ("detector", run.get("detector_version")),
        ("threshold", f"{run.get('threshold')} ({run.get('threshold_level')})"),
        ("candidate config sha256", (doc.get("candidate_config_sha256") or "")[:16]),
        ("court policy", doc.get("court_policy")),
        ("frame reader", (doc.get("reader") or {}).get("reader")),
        ("reader verification", (doc.get("reader") or {}).get("verification")),
        ("video", doc.get("video")), ("source kind", doc.get("source_kind")))],
        hide_index=True, width="stretch")
    st.caption("Video names and player names are not shown: a video is its sha256 prefix, a "
               "player a local track number.")


# ============================================================ doubles contact layers view
DOUBLES = os.environ.get("CONTACT_DOUBLES_TRIAL_RESULTS") or os.path.join(
    ROOT, "outputs", "contact_stroke", "trial", "doubles_results")


def _table(rows, empty):
    if rows:
        st.dataframe(rows, hide_index=True, width="stretch")
    else:
        st.caption(empty)


def court_rows(doc):
    plan = doc.get("court_plan") or {}
    return [{"Camera shot": s.get("shot_id"), "Court": s.get("status"),
             "Frames": s.get("frames"), "Valid-flagged frames": s.get("valid_flagged"),
             "Candidates accepted": s.get("accepted"),
             "Rejected (reason: count)": ", ".join(f"{k}: {v}" for k, v in
                                                   (s.get("rejected") or {}).items()) or "-",
             "Unavailable because": ", ".join(s.get("reasons") or []) or "-",
             "Flags": ", ".join(s.get("quality_flags") or []) or "-"}
            for s in plan.get("shots") or []]


def attribution_rows(doc):
    rows = []
    for r in ((doc.get("doubles_attribution") or {}).get("records")) or []:
        conf = (r.get("confidence") or {}).get("value")
        rows.append({
            "Frame": r.get("frame"), "Time (pts, s)": r.get("timestamp_s"),
            "Player": (f"track {r['track_id']}" if r.get("attribution") == "TRACK"
                       else "UNKNOWN"),
            "Score (uncalibrated rule)": conf,
            "Uncertainty": r.get("uncertainty_status"),
            "Why unknown": ", ".join(r.get("unknown_reasons") or []) or "-",
            "Missing evidence": ", ".join(r.get("missing_evidence") or []) or "-",
            "Players in window": r.get("players_in_window"),
            "Tracker": (r.get("tracker_state") or {}).get("state"),
            "Court for shot": "valid" if (r.get("court") or {}).get("available") else "none",
            "Label": "UNVERIFIED"})
    return rows


def contact_rows(doc):
    cands = {c["frame"]: c for c in ((doc.get("contact_candidates") or {}).get("candidates")
                                     or [])}
    rows = []
    for c in doc.get("contacts") or []:
        k = cands.get(c["frame"]) or {}
        rows.append({"Frame": c["frame"], "Time (pts, s)": c.get("timestamp_s_pts"),
                     "index/fps would say (s)": c.get("timestamp_s_index_over_fps"),
                     "Camera shot": c.get("camera_shot_id"),
                     "Score (uncalibrated)": c.get("confidence"),
                     "Outcome": k.get("outcome") or "-",
                     "Abstention reasons": ", ".join(k.get("reasons") or []) or "-",
                     "Tracker": k.get("tracker_state") or "-",
                     "Role": c.get("role"), "Counted": "yes" if c.get("scored") else
                     "no (warm-up / context)", "Label": "UNVERIFIED"})
    return rows


def frame_view(doc, frame):
    """Everything known at one frame: time, shot, court, shuttle point, tracks."""
    times = {f[0]: f for f in doc.get("frames") or []}
    fr = times.get(frame)
    pts = {p[0]: p for p in ((doc.get("diagnostics") or {}).get("trajectory_points") or [])}
    p = pts.get(frame)
    shots = {s.get("shot_id"): s.get("status") for s in
             ((doc.get("court_plan") or {}).get("shots") or [])}
    tracks = [t for t in doc.get("player_tracks") or [] if t[0] == frame]
    st.caption(f"Frame {frame} · time {fr[1] if fr else '-'} s (presentation) · camera shot "
               f"{fr[2] if fr else '-'} ({shots.get(fr[2]) if fr else '-'}) · role "
               f"{fr[3] if fr else '-'} · shuttle {p[1] if p else '-'}"
               + (f" at ({p[2]}, {p[3]}), fragment {p[4]}" if p and p[2] is not None else ""))
    _table([{"Track": t[1], "Box": f"({t[2]}, {t[3]}) - ({t[4]}, {t[5]})", "Provenance": t[6],
             "Marked player": t[7], "Wrist visible": t[8]} for t in tracks],
           "No player track at this frame.")


def render_doubles(docs):
    st.error("UNVERIFIED. Experimental layers (per-shot court, shuttle trajectory, doubles "
             "attribution, temporal-contact outcomes) on DEVELOPMENT footage. Nothing here is "
             "validated; no accuracy figure applies.")
    if not docs:
        st.info("No doubles trial results yet. Run `python scripts/doubles_contact_trial_run.py`.")
        return
    labels = [f"{d.get('trial_id')} - {d.get('video')}" for d in docs]
    pick = st.selectbox("Trial run", range(len(docs)), format_func=lambda i: labels[i],
                        key="dbl_pick")
    doc = docs[pick]
    tb = doc.get("timebase") or {}
    att = (doc.get("doubles_attribution") or {}).get("summary") or {}
    plan = doc.get("court_plan") or {}
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Contacts (scored)", sum(1 for c in doc.get("contacts") or [] if c.get("scored")))
    c2.metric("Attributed / UNKNOWN", f"{att.get('attributed_to_a_track', '-')} / "
                                      f"{att.get('unknown', '-')}")
    c3.metric("Camera shots with a court", f"{plan.get('shots_with_court', '-')} of "
                                           f"{len(plan.get('shots') or [])}")
    c4.metric("Timing class", tb.get("timing_class") or "-")
    c5.metric("Tracker at scoring start", (doc.get("trial_tracker_state") or {}).get("state")
              or "-")
    for g in tb.get("gaps_inside_scored_interval") or []:
        st.warning(f"Timestamp gap: {g['gap_s']:.3f} s before frame {g['before_index']}. Times "
                   f"here are presentation times; no window or trajectory spans the gap.")
    if att.get("known_player_coverage") is not None:
        st.caption(f"Known-player coverage {att['known_player_coverage']:.0%}: the share of "
                   f"scored contacts given a track rather than UNKNOWN. It is not an accuracy.")
    st.subheader("Court per camera shot")
    _table(court_rows(doc), "No court plan.")
    st.subheader("Contact candidates")
    _table(contact_rows(doc), "No contact.")
    st.subheader("Player attribution")
    _table(attribution_rows(doc), "No attribution record.")
    st.subheader("Shuttle trajectory (observed vs interpolated)")
    pts = (doc.get("diagnostics") or {}).get("trajectory_points") or []
    shown = [{"frame": p[0], "x": p[2], "y": p[3], "status": p[1]} for p in pts
             if p[2] is not None]
    if shown:
        st.scatter_chart(shown, x="frame", y="y", color="status")
    traj = doc.get("shuttle_trajectory") or {}
    st.caption(f"Points: {traj.get('status_counts')}; fragments {traj.get('fragments')}; "
               f"breaks {traj.get('breaks')}; segment starts {traj.get('segment_starts')}. "
               "Interpolated points are display only and never evidence.")
    st.subheader("Frame view")
    frames = [f[0] for f in doc.get("frames") or []]
    if frames:
        frame = st.slider("Frame", min(frames), max(frames), frames[len(frames) // 2],
                          key=f"dbl_frame_{pick}")
        frame_view(doc, frame)
    st.subheader("Stroke gate")
    sg = doc.get("stroke_gate") or {}
    _table([{"Frame": v["frame"], "Verdict": v["verdict"], "Reason": v["reason"]}
            for v in sg.get("verdicts") or []], "No stroke row.")
    st.caption(f"Nine-class taxonomy unchanged: {sg.get('taxonomy_unchanged')}. "
               "Stroke recognition is not trained or enabled here.")
    st.subheader("Versions and flags")
    flags = doc.get("flags") or {}
    vers = (doc.get("diagnostics") or {}).get("versions") or {}
    _table([{"Field": k, "Value": str(v)} for k, v in (
        [("flags fingerprint", flags.get("fingerprint")), ("flag values", flags.get("values"))]
        + sorted(vers.items()) + [("video", doc.get("video")),
                                  ("source kind", doc.get("source_kind"))])], "-")


def load_doubles(folder: str = DOUBLES):
    return load_results(folder)


st.set_page_config(page_title="Contact trial", layout="wide")
view = st.sidebar.radio("View", ("Contact trial", "Doubles contact layers"), key="view")
if view == "Doubles contact layers":
    st.title("Doubles contact layers - trial (not production)")
    render_doubles(load_doubles())
else:
    render(load_results())
