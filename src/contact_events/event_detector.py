"""
Temporal contact-event detection (`contact_event_detector/1`): ONE event per physical contact,
each CONFIRMED, CANDIDATE, REJECTED or UNVERIFIABLE with the reasons. Disabled by default (the
`temporal_contact` flag); no model is trained - it fuses the served contact model's temporal
scores with the evidence around them.

INPUTS (all from one analysis, one timeline)
    candidates   the served TCN's peaks down to half its event threshold, generated independently
                 of acceptance (candidates.build: 31-frame window, temporal NMS)
    trajectory   the live-RF-DETR shuttle trajectory (observed / interpolated / predicted / missing)
    timeline     frame -> time with reliability (timeline.py); gaps
    runs, plan   contiguous camera-shot runs and their courts
    tracker      warm-up state per contact (player_evidence.tracker_state)

ASSOCIATION
    Candidates closer than ASSOCIATION_WINDOW_S = 0.2 s are one physical contact; the strongest
    detector score represents it, the others are kept as members. Why 0.2 s: of 10,244 consecutive
    human contact gaps in the BFMD singles labels (development data), 1 is under 0.2 s and the
    0.1st percentile is 0.267 s - so the window merges duplicate detections without merging the
    fastest real exchanges. It also equals the served model's 6-frame NMS window at 30 fps.

STATUS (first matching rule wins)
    UNVERIFIABLE  the evidence window crosses a camera cut, a frame gap or a timestamp gap; or the
                  shot has no court; or the contact frame has no reliable time
    REJECTED      no OBSERVED shuttle within +-SHUTTLE_REACH of the contact (an interpolated or
                  Kalman-predicted point never counts), when trajectory evidence is in use; or the
                  detector score is below the event threshold and nothing in the trajectory
                  corroborates a hit
    CANDIDATE     below the event threshold but corroborated by the trajectory (a turn >= 90 deg or
                  a fragment break at the frame); or above it with sparse shuttle / pose evidence;
                  or the tracker was cold; or a trajectory-only turn with no detector support
    CONFIRMED     detector score >= its validated event threshold, evidence window complete, an
                  observed shuttle at the contact, a warm tracker
    "Confirmed" means the evidence rules were met. It is NOT validated: no event is.

EACH EVENT CARRIES
    event id, frame index, time with its source and reliability, an uncertainty interval (the NMS
    span widened by half a frame interval each side), the shot and court status, the trajectory
    evidence, the tracker state, the uncalibrated detector score and threshold, members, reasons.
"""
from __future__ import annotations

import collections
import hashlib
from typing import Any, Dict, List, Optional, Sequence

from src.contact_events import player_evidence as PE
from src.contact_events import shuttle_trajectory as ST

DETECTOR_VERSION = "contact_event_detector/1"
CONFIRMED = "CONTACT_CONFIRMED"
CANDIDATE = "CONTACT_CANDIDATE"
REJECTED = "CANDIDATE_REJECTED"
UNVERIFIABLE = "CONTACT_UNVERIFIABLE"
STATUSES = (CONFIRMED, CANDIDATE, REJECTED, UNVERIFIABLE)

ASSOCIATION_WINDOW_S = 0.2
DEFAULT_CONFIG: Dict[str, Any] = {
    "detector_version": DETECTOR_VERSION,
    "association_window_s": ASSOCIATION_WINDOW_S,
    "shuttle_reach_frames": 2,           # as candidates.pose_reach and the attribution layer
    "min_turn_deg": 90.0,                # declared, untuned: the flight reverses a component
    "use_trajectory_evidence": True,
    "trajectory_candidates": True,
    "refuse_unreliable_time": True,
}
_CUT_REASONS = ("CAMERA_CUT_IN_WINDOW", "WINDOW_TRUNCATED", "NO_COURT_FIT_IN_CAMERA_SHOT")


def _event_id(video_ref: str, frame: int) -> str:
    return "ev_" + hashlib.sha256(f"{video_ref}|{frame}|{DETECTOR_VERSION}".encode()
                                  ).hexdigest()[:16]


def _traj_evidence(traj_idx, frame: int, reach: int, breaks: set) -> Dict[str, Any]:
    centre = traj_idx.get(frame)
    seg = centre["segment"] if centre else None
    obs, other = [], collections.Counter()
    for f in range(frame - reach, frame + reach + 1):
        p = traj_idx.get(f)
        if p is None or (seg is not None and p["segment"] != seg):
            continue
        if p["status"] == ST.OBSERVED:
            obs.append(p)
        else:
            other[p["status"]] += 1
    turns = [p.get("direction_change_deg") for p in obs if p.get("direction_change_deg")
             is not None]
    return {"observed_frames": [p["frame"] for p in obs],
            "nearest_observed_offset": (min((p["frame"] - frame for p in obs), key=abs)
                                        if obs else None),
            "non_observed": dict(other),
            "max_turn_deg": max(turns) if turns else None,
            "fragment_break": any(abs(b - frame) <= reach for b in breaks)}


def detect(candidates: Sequence[Dict[str, Any]], traj: Dict[str, Any], timeline,
           runs: Sequence[Dict[str, Any]], courts_by_shot: Dict[Any, Any], fps: float,
           video_ref: str, cfg: Optional[Dict[str, Any]] = None,
           half_window: int = 15) -> Dict[str, Any]:
    """Associated, classified contact events for one analysis."""
    cfg = {**DEFAULT_CONFIG, **(cfg or {})}
    idx = ST.index(traj)
    breaks = {b["frame"] for b in traj["breaks"]}
    reach = int(cfg["shuttle_reach_frames"])
    pool: List[Dict[str, Any]] = []
    for c in candidates:
        pool.append({"frame": int(c["frame"]), "kind": "DETECTOR", "score":
                     float(c.get("detector_probability") or 0.0),
                     "threshold": c.get("detector_threshold"),
                     "status_in": c.get("status"), "reasons_in": list(c.get("reasons") or []),
                     "span": c.get("nms_span")})
    if cfg["trajectory_candidates"]:
        taken = {p["frame"] for p in pool}
        for p in traj["points"]:
            if p["status"] == ST.OBSERVED and (p.get("direction_change_deg") or 0.0) >= \
                    cfg["min_turn_deg"] and p["frame"] not in taken:
                pool.append({"frame": p["frame"], "kind": "TRAJECTORY_TURN", "score": None,
                             "threshold": None, "status_in": None, "reasons_in": [],
                             "span": [p["frame"], p["frame"]]})

    def t_of(f):
        return timeline.time_of(f)
    win = cfg["association_window_s"]

    def cluster(members):
        """Group by time, each group bounded by its FIRST member, so a chain of near candidates
        can never stretch one contact across a fast exchange; never across runs."""
        out: List[List[Dict[str, Any]]] = []
        for m in sorted(members, key=lambda m: m["frame"]):
            tm = t_of(m["frame"])["t"]
            if out:
                first = out[-1][0]
                tf = t_of(first["frame"])["t"]
                if tm is not None and tf is not None and tm - tf <= win and \
                        PE.run_of(m["frame"], runs) is PE.run_of(first["frame"], runs):
                    out[-1].append(m)
                    continue
            out.append([m])
        return out
    # detector candidates first; a trajectory turn joins the nearest detector contact within
    # the window (it is evidence about that contact, not a second one); only the turns left
    # over form trajectory-only groups
    groups = cluster([m for m in pool if m["kind"] == "DETECTOR"])
    reps = []
    for g in groups:
        r = max(g, key=lambda m: m["score"])
        reps.append((t_of(r["frame"])["t"], PE.run_of(r["frame"], runs), g))
    leftovers = []
    for m in (m for m in pool if m["kind"] != "DETECTOR"):
        tm = t_of(m["frame"])["t"]
        run_m = PE.run_of(m["frame"], runs)
        near = [(abs(tr - tm), g) for tr, rr, g in reps
                if tr is not None and tm is not None and rr is run_m and abs(tr - tm) <= win]
        if near:
            min(near, key=lambda x: x[0])[1].append(m)
        else:
            leftovers.append(m)
    groups += cluster(leftovers)
    groups.sort(key=lambda g: min(m["frame"] for m in g))
    events = []
    for g in groups:
        det = [m for m in g if m["kind"] == "DETECTOR"]
        rep = max(det, key=lambda m: m["score"]) if det else g[0]
        f = rep["frame"]
        run = PE.run_of(f, runs)
        tinfo = t_of(f)
        tracker = PE.tracker_state(f, run, fps, half=half_window)
        tev = _traj_evidence(idx, f, reach, breaks)
        corroborated = (tev["max_turn_deg"] is not None and tev["max_turn_deg"] >=
                        cfg["min_turn_deg"]) or tev["fragment_break"]
        reasons: List[str] = []
        lo, hi = f - half_window, f + half_window
        if run is None:
            reasons.append("NO_RUN_FOR_FRAME")
        else:
            nxt = next((r for r in runs if r["first_frame"] > run["last_frame"]), None)
            if run["first_frame"] > lo:
                reasons.append({"CAMERA_CUT": "WINDOW_CROSSES_CAMERA_CUT",
                                "FRAME_GAP": "WINDOW_CROSSES_FRAME_GAP"}.get(
                    run.get("starts_because"), "WINDOW_TRUNCATED_AT_ANALYSIS_START"))
            if run["last_frame"] < hi:
                reasons.append("WINDOW_TRUNCATED_AT_ANALYSIS_END" if nxt is None else
                               {"CAMERA_CUT": "WINDOW_CROSSES_CAMERA_CUT",
                                "FRAME_GAP": "WINDOW_CROSSES_FRAME_GAP"}.get(
                                    nxt.get("starts_because"), "WINDOW_CROSSES_RUN_BOUNDARY"))
        if timeline.crosses_gap(lo, hi):
            reasons.append("TIMESTAMP_GAP_IN_WINDOW")
        if run is not None and courts_by_shot is not None and \
                run["shot_id"] not in courts_by_shot:
            reasons.append("NO_COURT_FOR_SHOT")
        if cfg["refuse_unreliable_time"] and tinfo["reliability"] == "UNRELIABLE":
            reasons.append("NO_RELIABLE_TIME")
        if any(r in _CUT_REASONS for r in rep["reasons_in"]):
            reasons.append("DETECTOR_WINDOW_INCOMPLETE")
        if reasons:
            status = UNVERIFIABLE
        elif cfg["use_trajectory_evidence"] and not tev["observed_frames"]:
            status, reasons = REJECTED, ["NO_OBSERVED_SHUTTLE_AT_CONTACT"]
        elif rep["kind"] == "TRAJECTORY_TURN":
            status, reasons = CANDIDATE, ["TRAJECTORY_TURN_WITHOUT_DETECTOR_SUPPORT"]
        elif rep["status_in"] == "CANDIDATE_REJECTED":
            if cfg["use_trajectory_evidence"] and corroborated:
                status, reasons = CANDIDATE, ["BELOW_THRESHOLD_TRAJECTORY_CORROBORATED"]
            else:
                status, reasons = REJECTED, ["BELOW_DETECTOR_THRESHOLD"]
        elif rep["status_in"] == "CANDIDATE_UNRESOLVED":
            status, reasons = CANDIDATE, ["EVIDENCE_INSUFFICIENT:" + ",".join(rep["reasons_in"])]
        elif tracker["state"] == PE.COLD:
            status, reasons = CANDIDATE, ["TRACKER_COLD"]
        else:
            status = CONFIRMED
        span = rep["span"] or [f, f]
        t0, t1 = t_of(int(span[0]))["t"], t_of(int(span[-1]))["t"]
        half_dt = 0.5 / fps if fps else None
        events.append({
            "event_id": _event_id(video_ref, f), "frame_index": f,
            "time": {"t": tinfo["t"], "source": tinfo["source"],
                     "reliability": tinfo["reliability"], "flags": tinfo["flags"]},
            "uncertainty_interval_s": ([round(t0 - half_dt, 6), round(t1 + half_dt, 6)]
                                       if None not in (t0, t1, half_dt) else None),
            "status": status, "reasons": reasons,
            "detector_score": rep["score"], "detector_threshold": rep["threshold"],
            "score_calibrated": False, "kind": rep["kind"],
            "members": [m["frame"] for m in g], "duplicates_merged": len(g) - 1,
            "shot_id": run["shot_id"] if run else None,
            "court_available": bool(run is not None and courts_by_shot is not None
                                    and run["shot_id"] in courts_by_shot),
            "trajectory_evidence": tev, "trajectory_corroborated": bool(corroborated),
            "tracker_state": tracker["state"]})
    return {"detector_version": DETECTOR_VERSION, "config": cfg, "events": events,
            "counts": dict(collections.Counter(e["status"] for e in events)),
            "duplicates_merged": sum(e["duplicates_merged"] for e in events),
            "validated": False}


def confirmed_frames(result: Dict[str, Any]) -> List[int]:
    return sorted(e["frame_index"] for e in result["events"] if e["status"] == CONFIRMED)
