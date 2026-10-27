"""
Per-player temporal evidence around a contact candidate - up to four players, nothing invented.

WHAT A WINDOW HOLDS, PER PLAUSIBLE PLAYER AND FRAME
    local track id (a tracker number: NOT a person, NOT a team), detection confidence,
    provenance (detected / predicted by the Kalman filter), box, lifecycle (age, frames since a
    real detection), identity source and status as the legacy identity layer published them
    (never its name-bearing `stable_player_id`), ViTPose-base shoulders / elbows / wrists with
    per-keypoint confidence and a VISIBILITY MASK, and the court position ONLY when the camera
    shot has a validated court (court_policy shot plan); otherwise None with the reason.

WHAT IT REFUSES TO DO
    - fabricate a coordinate: an invisible keypoint is None with mask False;
    - assume two players: every track the pipeline marks `is_player`, or that stands in the
      validated court, is considered, up to MAX_PLAYERS; more is flagged, not truncated silently;
    - resolve a crossing: overlapping boxes are flagged OVERLAP and the pair IDENTITY_SWAP_RISK.
      The window never re-assigns a track id - that is the identity system's job, and it stays
      legacy;
    - span a cut or a frame gap: the window is clipped to the contact's contiguous run, and the
      clip is reported.

WARM-UP (Phase 8)
    `tracker_state` labels each contact COLD / PARTIAL / REINITIALISED_BY_CUT / WARM from the
    history the tracker had inside the same contiguous run before the detector window opened.
    WARMUP_S = 1.0 is the convergence measured on development broadcast rallies
    (CONTACT_TRACKER_WARMUP_EVALUATION.md); the history in seconds is always reported beside the
    label, because one fixed duration is not assumed to suit every clip.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

EVIDENCE_VERSION = "player_evidence_window/1"
UPPER_BODY = {"left_shoulder": 5, "right_shoulder": 6, "left_elbow": 7, "right_elbow": 8,
              "left_wrist": 9, "right_wrist": 10}
MIN_KEYPOINT_VISIBILITY = 0.3      # the project's existing wrist-visibility convention
MAX_PLAYERS = 4
HALF_WINDOW = 15                   # the served contact model's offline half-window
# in-court margins, unit court: the same values contact_stroke_service.discipline uses
IN_COURT_X = 0.25
IN_COURT_Y = 0.30

COLD = "COLD"
PARTIAL = "PARTIAL"
REINIT = "REINITIALISED_BY_CUT"
WARM = "WARM"
WARMUP_S = 1.0


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def keypoints(row: dict) -> Tuple[Dict[str, Any], Dict[str, bool]]:
    """Upper-body keypoints and their visibility masks. Invisible = None, never a guess."""
    pose = row.get("pose") if isinstance(row.get("pose"), dict) else {}
    kps = pose.get("keypoints") if isinstance(pose.get("keypoints"), list) else []
    out, mask = {}, {}
    for name, i in UPPER_BODY.items():
        kp = kps[i] if i < len(kps) and isinstance(kps[i], dict) else None
        ok = (kp is not None and _num(kp.get("x")) and _num(kp.get("y"))
              and _num(kp.get("confidence"))
              and kp["confidence"] >= MIN_KEYPOINT_VISIBILITY)
        mask[name] = bool(ok)
        out[name] = ({"x": round(kp["x"], 2), "y": round(kp["y"], 2),
                      "confidence": round(kp["confidence"], 4)} if ok else None)
    return out, mask


def _feet(row: dict) -> Optional[Tuple[float, float]]:
    fx = row.get("foot_image_xy")
    if isinstance(fx, (list, tuple)) and len(fx) == 2 and all(_num(v) for v in fx):
        return float(fx[0]), float(fx[1])
    bb = row.get("bbox")
    if isinstance(bb, (list, tuple)) and len(bb) == 4 and all(_num(v) for v in bb):
        return (bb[0] + bb[2]) / 2.0, float(bb[3])
    return None


def observation(row: dict, court) -> Dict[str, Any]:
    """One player row of one frame, as evidence."""
    kp, mask = keypoints(row)
    ident = row.get("identity") if isinstance(row.get("identity"), dict) else {}
    pose = row.get("pose") if isinstance(row.get("pose"), dict) else {}
    court_xy, court_status = None, "NO_VALID_COURT_FOR_SHOT"
    feet = _feet(row)
    if court is not None and feet is not None:
        cx, cy = court.to_court(*feet)
        if math.isfinite(cx) and math.isfinite(cy):
            court_xy, court_status = [round(cx, 4), round(cy, 4)], "VALID_SHOT_COURT"
        else:
            court_status = "PROJECTION_NON_FINITE"
    elif court is not None:
        court_status = "NO_FOOT_POINT"
    tid = row.get("local_track_id")
    return {
        "track_id": int(tid) if isinstance(tid, int) and not isinstance(tid, bool) else None,
        "detection_confidence": row.get("confidence") if _num(row.get("confidence")) else None,
        "provenance": row.get("provenance"),
        "bbox": [round(float(v), 2) for v in row["bbox"]]
        if isinstance(row.get("bbox"), (list, tuple)) and len(row["bbox"]) == 4 else None,
        "is_player": row.get("is_player"),
        "lifecycle": {"track_age_frames": row.get("track_age_frames"),
                      "frames_since_real_detection": row.get("frames_since_real_detection"),
                      "frames_since_seen": row.get("frames_since_seen"),
                      "confirmed": row.get("confirmed")},
        "identity": {"source": ident.get("identity_source"),
                     "status": ident.get("identity_status"),
                     "score": ident.get("identity_score")},
        "pose_status": pose.get("status"),
        "keypoints": kp, "keypoint_mask": mask,
        "court_xy": court_xy, "court_status": court_status,
    }


def _iou(a, b) -> float:
    if not a or not b:
        return 0.0
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def _in_court(xy) -> bool:
    return xy is not None and (-IN_COURT_X <= xy[0] <= 1 + IN_COURT_X
                               and -IN_COURT_Y <= xy[1] <= 1 + IN_COURT_Y)


def run_of(frame: int, runs: Sequence[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    for r in runs:
        if r["first_frame"] <= frame <= r["last_frame"]:
            return r
    return None


def tracker_state(frame: int, run: Optional[Dict[str, Any]], fps: float,
                  half: int = HALF_WINDOW, warmup_s: float = WARMUP_S,
                  times: Optional[Dict[int, Optional[float]]] = None) -> Dict[str, Any]:
    """COLD / PARTIAL / REINITIALISED_BY_CUT / WARM for one contact, with the history it had.
    With `times` (the analysis timeline), the history is measured in SECONDS between the run's
    first frame and the window's first frame, so a VFR gap counts as the time it is."""
    if run is None or not fps:
        return {"state": COLD, "reason": "NO_RUN_FOR_FRAME", "history_frames": 0,
                "history_s": 0.0, "warmup_s_declared": warmup_s}
    history = max(0, (frame - half) - run["first_frame"])
    need = int(round(warmup_s * fps))
    why = run.get("starts_because")
    t0 = (times or {}).get(run["first_frame"])
    t1 = (times or {}).get(max(run["first_frame"], frame - half))
    if t0 is not None and t1 is not None:
        hist_s = max(0.0, t1 - t0)
        warm = hist_s >= warmup_s
    else:
        hist_s = None
        warm = history >= need
    if warm:
        state, reason = WARM, "HISTORY_AT_LEAST_WARMUP"
    elif why == "CAMERA_CUT":
        state, reason = REINIT, "RUN_STARTS_AT_A_CAMERA_CUT"
    elif why == "START" and run["first_frame"] == 0:
        state, reason = PARTIAL, "TRUNCATED_BY_VIDEO_START"
    else:
        state, reason = COLD, "RUN_STARTS_AT_%s" % (why or "UNKNOWN")
    return {"state": state, "reason": reason, "history_frames": history,
            "history_s": round(hist_s if hist_s is not None else history / float(fps), 3),
            "history_source": "TIMELINE" if hist_s is not None else "FRAMES_OVER_FPS",
            "warmup_s_declared": warmup_s, "warmup_frames_needed": need}


def window(by_frame: Dict[int, dict], frame: int, run: Optional[Dict[str, Any]],
           court, half: int = HALF_WINDOW) -> Dict[str, Any]:
    """The evidence window around one contact, for every plausible player."""
    lo_req, hi_req = frame - half, frame + half
    lo, hi = lo_req, hi_req
    clipped = {"start": None, "end": None}
    if run is not None:
        if run["first_frame"] > lo:
            lo, clipped["start"] = run["first_frame"], run.get("starts_because")
        if run["last_frame"] < hi:
            hi, clipped["end"] = run["last_frame"], "RUN_ENDS"
    series: Dict[int, List[Dict[str, Any]]] = {}
    for f in range(lo, hi + 1):
        rec = by_frame.get(f)
        if rec is None:
            continue
        for row in rec.get("players") or []:
            if not isinstance(row, dict):
                continue
            ob = observation(row, court)
            if ob["track_id"] is None:
                continue
            series.setdefault(ob["track_id"], []).append({"frame": f, **ob})
    players, excluded = [], []
    for tid, obs in series.items():
        flagged = any(o["is_player"] is True for o in obs)
        in_court = any(_in_court(o["court_xy"]) for o in obs)
        if not (flagged or in_court):
            excluded.append({"track_id": tid, "reason": "NOT_PLAUSIBLE"})
            continue
        detected = sum(1 for o in obs if o["provenance"] == "detected")
        players.append({
            "track_id": tid, "frames_present": len(obs), "frames_detected": detected,
            "frames_predicted": sum(1 for o in obs if o["provenance"] == "predicted"),
            "continuity": round(detected / float(hi - lo + 1), 4) if hi >= lo else 0.0,
            "plausible_because": "IS_PLAYER" if flagged else "IN_VALID_COURT",
            "wrist_visible_frames": sum(1 for o in obs if o["keypoint_mask"]["left_wrist"]
                                        or o["keypoint_mask"]["right_wrist"]),
            "series": obs, "flags": []})
    players.sort(key=lambda p: (-p["frames_present"], p["track_id"]))
    capacity_exceeded = len(players) > MAX_PLAYERS
    for p in players[MAX_PLAYERS:]:
        excluded.append({"track_id": p["track_id"], "reason": "OVER_CAPACITY"})
    players = players[:MAX_PLAYERS]
    # overlap / swap risk, frame by frame
    by_f: Dict[int, List[Tuple[int, Any]]] = {}
    for p in players:
        for o in p["series"]:
            by_f.setdefault(o["frame"], []).append((p["track_id"], o["bbox"]))
    pairs = set()
    for f, rows in by_f.items():
        for i in range(len(rows)):
            for j in range(i + 1, len(rows)):
                if _iou(rows[i][1], rows[j][1]) > 0.0:
                    pairs.add(tuple(sorted((rows[i][0], rows[j][0]))))
    for p in players:
        partners = sorted({b for a, b in pairs if a == p["track_id"]}
                          | {a for a, b in pairs if b == p["track_id"]})
        if partners:
            p["flags"] += ["OVERLAP", "IDENTITY_SWAP_RISK"]
            p["overlaps_with"] = partners
    return {"evidence_version": EVIDENCE_VERSION, "frame": frame,
            "requested": [lo_req, hi_req], "window": [lo, hi], "clipped": clipped,
            "players": players, "excluded_tracks": sorted(excluded, key=lambda e: e["track_id"]),
            "n_plausible": len(players), "capacity_exceeded": capacity_exceeded,
            "court_status": "VALID_SHOT_COURT" if court is not None else "NO_VALID_COURT_FOR_SHOT",
            "overlapping_pairs": sorted(pairs)}


def compact(win: Dict[str, Any]) -> Dict[str, Any]:
    """A window without per-frame series, for the production result."""
    return {**{k: v for k, v in win.items() if k != "players"},
            "players": [{k: v for k, v in p.items() if k != "series"} for p in win["players"]]}
