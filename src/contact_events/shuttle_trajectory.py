"""
Shuttle trajectory reconstruction from the LIVE RF-DETR detections - isolated and deterministic.

INPUT
    The stored per-frame records' `shuttle` field: the detection production published for the
    frame (RF-DETR, best single box, after the validity gate). Never a TrackNet / annotation
    track: the served contact model is fed RF-DETR, so the trajectory describes what it saw.

OUTPUT: one point per frame, each with a STATUS
    OBSERVED                     a detection. The only status that is evidence.
    INTERPOLATED                 a straight-line position inside a short gap between two
                                 observations of the SAME fragment. `evidence: False` - it is
                                 never contact evidence and never counted as a detection.
    MISSING                      no detection and no interpolation. Position None.
    REJECTED_INVALID_BOX         malformed, non-finite or non-positive box. Position None.
    REJECTED_IMPLAUSIBLE_JUMP    a low-confidence detection too far from the fragment it would
                                 extend (and not confirmed by the next detection).

SEGMENTS: the trajectory never links across
    a camera cut (shot_id change or `is_boundary`), a missing frame index, a timestamp gap
    (dt > `timestamp_gap_factor` x the segment's median dt) or a duplicate / non-increasing
    timestamp. Each starts a new segment, and state resets.

FRAGMENTS: inside a segment
    a detection extends the current fragment when its displacement per frame is within
    `max_px_per_frame` and the gap is within `reset_gap_frames`. Otherwise a new fragment
    starts, and the break is recorded with its reason. Nothing is smoothed: abrupt direction
    changes - which is what a hit looks like - are reported (`direction_change_deg`), not
    removed.

THRESHOLDS: reused, not invented
    max_interp_missing_frames 2    = shuttle_temporal_filter.max_gap_frames (p75 measured gap)
    max_px_per_frame      498.63   = shuttle_temporal_filter.max_px_per_frame (p99 of true-
                                     positive displacement on validation)
    reset_gap_frames          30   = shuttle_temporal_filter.reset_gap_frames
    reject_below_confidence 0.60   = shuttle_temporal_filter.reject_below_confidence
    (config/unified_pipeline.yaml documents each; a test pins them equal.)
    timestamp_gap_factor     1.5   declared here: one dropped frame doubles dt.
"""
from __future__ import annotations

import math
import statistics
from typing import Any, Dict, List, Optional, Sequence, Tuple

TRAJECTORY_VERSION = "shuttle_trajectory/1"
SOURCE = "LIVE_RF_DETR_SHUTTLE_FROM_STORED_RECORDS"

OBSERVED = "OBSERVED"
INTERPOLATED = "INTERPOLATED"
PREDICTED = "PREDICTED"
MISSING = "MISSING"
REJECTED_BOX = "REJECTED_INVALID_BOX"
REJECTED_JUMP = "REJECTED_IMPLAUSIBLE_JUMP"
OUT_OF_RANGE = "OUT_OF_RANGE"
STATUSES = (OBSERVED, INTERPOLATED, MISSING, REJECTED_BOX, REJECTED_JUMP, PREDICTED)

DEFAULT_CONFIG: Dict[str, Any] = {
    "trajectory_version": TRAJECTORY_VERSION,
    "max_interp_missing_frames": 2,
    "max_px_per_frame": 498.63,
    "reset_gap_frames": 30,
    "reject_below_confidence": 0.60,
    "timestamp_gap_factor": 1.5,
    # constant-velocity prediction after the last observation of a fragment. OFF by default
    # (0); the flagged path asks for 2 = max_interp_missing_frames. A PREDICTED point is never
    # evidence, carries `uncertainty_px` = frames since the observation x the last observed
    # speed (the shuttle may have kept going or turned), and stops at the next observation.
    "max_predict_frames": 0,
    # court plausibility: an observed point outside the court's image bounding box widened by
    # half its width each side and a quarter of its height below the near baseline is FLAGGED
    # OUTSIDE_COURT_REGION. The shuttle flies above the court, so nothing above is flagged. A
    # flag only: plausibility is never evidence of contact, implausibility never deletes a point
    "court_region_margin": [0.5, 0.25],
}


def _box(shuttle: Any) -> Tuple[Optional[List[float]], Optional[float], Optional[str]]:
    """(bbox, confidence, rejection reason) of one record's shuttle field."""
    if shuttle is None:
        return None, None, None
    if not isinstance(shuttle, dict):
        return None, None, "MALFORMED"
    bb = shuttle.get("bbox")
    conf = shuttle.get("confidence")
    try:
        bb = [float(v) for v in bb]
    except (TypeError, ValueError):
        return None, None, "MALFORMED"
    if len(bb) != 4:
        return None, None, "MALFORMED"
    if not all(math.isfinite(v) for v in bb):
        return None, None, "NON_FINITE"
    if bb[2] <= bb[0] or bb[3] <= bb[1]:
        return None, None, "NON_POSITIVE_EXTENT"
    try:
        conf = float(conf) if conf is not None else None
    except (TypeError, ValueError):
        conf = None
    return bb, conf, None


def _shot(rec: dict) -> Tuple[Any, bool]:
    s = rec.get("shot") if isinstance(rec.get("shot"), dict) else {}
    return s.get("shot_id"), bool(s.get("is_boundary"))


def segment(records: Sequence[dict], cfg: Optional[Dict[str, Any]] = None,
            times: Optional[Dict[int, Optional[float]]] = None
            ) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """Ordered records split where no trajectory may link. Returns (segments, accounting).
    `times` (frame -> seconds, from the analysis timeline) replaces the records' own
    timestamps when given, so every layer uses one time convention."""
    cfg = {**DEFAULT_CONFIG, **(cfg or {})}

    def _t(rec):
        return times.get(rec["frame_index"]) if times is not None else \
            rec.get("timestamp_seconds")
    seen, ordered, dups, bad = set(), [], 0, 0
    for r in records:
        f = r.get("frame_index") if isinstance(r, dict) else None
        if not isinstance(f, int) or isinstance(f, bool):
            bad += 1
            continue
        if f in seen:
            dups += 1
            continue
        seen.add(f)
        ordered.append(r)
    ordered.sort(key=lambda r: r["frame_index"])
    dts = []
    for a, b in zip(ordered, ordered[1:]):
        ta, tb = _t(a), _t(b)
        if (b["frame_index"] == a["frame_index"] + 1 and isinstance(ta, (int, float))
                and isinstance(tb, (int, float)) and tb > ta):
            dts.append(tb - ta)
    med = statistics.median(dts) if dts else None
    segs: List[Dict[str, Any]] = []
    prev = None
    for r in ordered:
        sid, boundary = _shot(r)
        why = None
        if prev is None:
            why = "START"
        else:
            psid, _ = _shot(prev)
            ta, tb = _t(prev), _t(r)
            if sid != psid or boundary:
                why = "CAMERA_CUT"
            elif r["frame_index"] != prev["frame_index"] + 1:
                why = "FRAME_GAP"
            elif isinstance(ta, (int, float)) and isinstance(tb, (int, float)):
                if tb <= ta:
                    why = "DUPLICATE_OR_NONMONOTONIC_TIMESTAMP"
                elif med and (tb - ta) > cfg["timestamp_gap_factor"] * med:
                    why = "TIMESTAMP_GAP"
        if why is not None:
            segs.append({"segment": len(segs), "shot_id": sid, "starts_because": why,
                         "records": []})
        segs[-1]["records"].append(r)
        prev = r
    for s in segs:
        s["first_frame"] = s["records"][0]["frame_index"]
        s["last_frame"] = s["records"][-1]["frame_index"]
    return segs, {"duplicate_frames_dropped": dups, "records_without_frame_index": bad,
                  "median_dt_s": None if med is None else round(med, 6)}


def _link(a: Dict[str, Any], b: Dict[str, Any], cfg: Dict[str, Any]) -> Tuple[bool, str, float]:
    gap = b["frame"] - a["frame"]
    fps = cfg.get("_fps")
    if fps and isinstance(a.get("t"), (int, float)) and isinstance(b.get("t"), (int, float)) \
            and b["t"] > a["t"]:
        # frames ELAPSED, not frames indexed: a dropped frame is time the shuttle moved in
        gap = max(gap, int(round((b["t"] - a["t"]) * fps)))
    d = math.hypot(b["x"] - a["x"], b["y"] - a["y"])
    ppf = d / gap if gap > 0 else float("inf")
    if gap > cfg["reset_gap_frames"]:
        return False, "RESET_LONG_GAP", ppf
    if ppf > cfg["max_px_per_frame"]:
        return False, "IMPLAUSIBLE_JUMP", ppf
    return True, "", ppf


def build(records: Sequence[dict], cfg: Optional[Dict[str, Any]] = None,
          timebase: str = "RECORD_TIMESTAMP",
          times: Optional[Dict[int, Optional[float]]] = None,
          court_quads: Optional[Dict[Any, Any]] = None) -> Dict[str, Any]:
    """The whole trajectory for one analysis. Pure: same records, same output.
    `times`: the analysis timeline's frame -> seconds (overrides record timestamps).
    `court_quads`: {shot_id: image quad} of validated courts, for the plausibility flag."""
    cfg = {**DEFAULT_CONFIG, **(cfg or {})}
    segs, acct = segment(records, cfg, times)
    if acct.get("median_dt_s"):
        cfg["_fps"] = 1.0 / acct["median_dt_s"]
    points: List[Dict[str, Any]] = []
    fragments: List[Dict[str, Any]] = []
    breaks: List[Dict[str, Any]] = []
    for seg in segs:
        seg_points = []
        current: Optional[int] = None          # fragment id
        last: Optional[Dict[str, Any]] = None  # last ACCEPTED observation of `current`
        pending: Optional[Dict[str, Any]] = None
        for r in seg["records"]:
            f = r["frame_index"]
            bb, conf, bad = _box(r.get("shuttle"))
            p = {"frame": f, "t": (times.get(f) if times is not None
                                   else r.get("timestamp_seconds")),
                 "segment": seg["segment"],
                 "shot_id": seg["shot_id"], "status": MISSING, "x": None, "y": None,
                 "bbox": None, "confidence": None, "fragment": None, "evidence": False,
                 "flags": []}
            if bad:
                p.update({"status": REJECTED_BOX, "flags": [bad]})
            elif bb is not None:
                p.update({"status": OBSERVED, "x": (bb[0] + bb[2]) / 2.0,
                          "y": (bb[1] + bb[3]) / 2.0, "bbox": bb, "confidence": conf,
                          "evidence": True})
                if last is None:
                    current = len(fragments)
                    fragments.append({"fragment": current, "segment": seg["segment"],
                                      "shot_id": seg["shot_id"], "starts_because":
                                      "FIRST_IN_SEGMENT"})
                    p["fragment"], last = current, p
                else:
                    ok, why, ppf = _link(last, p, cfg)
                    if ok:
                        p["fragment"], last, pending = current, p, None
                    elif pending is not None and _link(pending, p, cfg)[0]:
                        # the previously rejected detection is confirmed by this one: it was
                        # the start of the real track, not an outlier
                        pending.update({"status": OBSERVED, "evidence": True,
                                        "flags": ["JUMP_CONFIRMED_BY_NEXT"]})
                        current = len(fragments)
                        fragments.append({"fragment": current, "segment": seg["segment"],
                                          "shot_id": seg["shot_id"],
                                          "starts_because": "JUMP_CONFIRMED_BY_NEXT"})
                        breaks.append({"frame": pending["frame"], "segment": seg["segment"],
                                       "reason": "JUMP_CONFIRMED_BY_NEXT"})
                        pending["fragment"] = current
                        p["fragment"], last, pending = current, p, None
                    elif (why == "IMPLAUSIBLE_JUMP" and conf is not None
                          and conf < cfg["reject_below_confidence"]):
                        # a low-confidence outlier, held as `pending` in case the next
                        # detection confirms it
                        p.update({"status": REJECTED_JUMP, "evidence": False, "fragment": None,
                                  "flags": ["PX_PER_FRAME_%.0f" % ppf]})
                        pending = p
                    else:
                        current = len(fragments)
                        reason = "JUMP_HIGH_CONFIDENCE" if why == "IMPLAUSIBLE_JUMP" else why
                        fragments.append({"fragment": current, "segment": seg["segment"],
                                          "shot_id": seg["shot_id"], "starts_because": reason})
                        breaks.append({"frame": f, "segment": seg["segment"], "reason": reason})
                        p["fragment"], last, pending = current, p, None
            seg_points.append(p)
        _interpolate(seg_points, cfg)
        _predict(seg_points, cfg)
        _kinematics(seg_points)
        _court_flags(seg_points, cfg, court_quads)
        points.extend(seg_points)
    for fr in fragments:
        obs = [p for p in points if p["fragment"] == fr["fragment"] and p["status"] == OBSERVED]
        fr.update({"first_frame": obs[0]["frame"] if obs else None,
                   "last_frame": obs[-1]["frame"] if obs else None,
                   "observed": len(obs)})
    return {"trajectory_version": TRAJECTORY_VERSION, "source": SOURCE, "timebase": timebase,
            "config": {k: v for k, v in cfg.items() if not k.startswith("_")},
            "accounting": acct,
            "segments": [{k: v for k, v in s.items() if k != "records"} for s in segs],
            "fragments": fragments, "breaks": breaks, "points": points}


def _predict(seg_points: List[Dict[str, Any]], cfg: Dict[str, Any]) -> None:
    """Capped constant-velocity prediction forward from an observation into MISSING frames."""
    n_max = int(cfg.get("max_predict_frames") or 0)
    if n_max <= 0:
        return
    last_obs: Dict[Any, Dict[str, Any]] = {}
    prev_obs: Dict[Any, Dict[str, Any]] = {}
    for i, p in enumerate(seg_points):
        if p["status"] != OBSERVED or p["fragment"] is None:
            continue
        prev_obs[p["fragment"]] = last_obs.get(p["fragment"])
        last_obs[p["fragment"]] = p
        a = prev_obs[p["fragment"]]
        if a is None:
            continue
        df = p["frame"] - a["frame"]
        vx, vy = (p["x"] - a["x"]) / df, (p["y"] - a["y"]) / df
        speed = (vx * vx + vy * vy) ** 0.5
        for n in range(1, n_max + 1):
            j = i + n
            if j >= len(seg_points):
                break
            q = seg_points[j]
            if q["status"] != MISSING or q["frame"] != p["frame"] + n:
                break
            q.update({"status": PREDICTED, "evidence": False, "fragment": p["fragment"],
                      "x": p["x"] + vx * n, "y": p["y"] + vy * n,
                      "uncertainty_px": round(speed * n, 2),
                      "predicted_from": [a["frame"], p["frame"]],
                      "flags": ["PREDICTION_ONLY", "NOT_EVIDENCE"]})


def _court_flags(seg_points: List[Dict[str, Any]], cfg: Dict[str, Any],
                 court_quads: Optional[Dict[Any, Any]]) -> None:
    if not court_quads:
        return
    mx, my = cfg.get("court_region_margin") or (0.5, 0.25)
    for p in seg_points:
        quad = court_quads.get(p["shot_id"])
        if p["status"] != OBSERVED or quad is None:
            continue
        xs, ys = [c[0] for c in quad], [c[1] for c in quad]
        w, h = max(xs) - min(xs), max(ys) - min(ys)
        if not (min(xs) - mx * w <= p["x"] <= max(xs) + mx * w and p["y"] <= max(ys) + my * h):
            p["flags"] = list(p["flags"]) + ["OUTSIDE_COURT_REGION"]


def _interpolate(seg_points: List[Dict[str, Any]], cfg: Dict[str, Any]) -> None:
    obs = [i for i, p in enumerate(seg_points) if p["status"] == OBSERVED]
    for i, j in zip(obs, obs[1:]):
        a, b = seg_points[i], seg_points[j]
        missing = j - i - 1
        if missing <= 0 or a["fragment"] != b["fragment"]:
            continue
        if missing > cfg["max_interp_missing_frames"]:
            continue
        for k in range(i + 1, j):
            q = seg_points[k]
            if q["status"] != MISSING:
                continue                  # a rejected detection keeps its status
            w = (q["frame"] - a["frame"]) / float(b["frame"] - a["frame"])
            q.update({"status": INTERPOLATED, "evidence": False, "fragment": a["fragment"],
                      "x": a["x"] + w * (b["x"] - a["x"]), "y": a["y"] + w * (b["y"] - a["y"]),
                      "interpolated_from": [a["frame"], b["frame"]],
                      "flags": ["NOT_EVIDENCE"]})


def _kinematics(seg_points: List[Dict[str, Any]]) -> None:
    """Velocity and turning angle at each OBSERVED point, from observed neighbours only."""
    by_frag: Dict[int, List[Dict[str, Any]]] = {}
    for p in seg_points:
        if p["status"] == OBSERVED and p["fragment"] is not None:
            by_frag.setdefault(p["fragment"], []).append(p)
    for pts in by_frag.values():
        for k, p in enumerate(pts):
            p["speed_px_per_frame"] = None
            p["speed_px_per_s"] = None
            p["direction_change_deg"] = None
            if k > 0:
                a = pts[k - 1]
                gap = p["frame"] - a["frame"]
                d = math.hypot(p["x"] - a["x"], p["y"] - a["y"])
                p["speed_px_per_frame"] = round(d / gap, 3)
                if isinstance(p["t"], (int, float)) and isinstance(a["t"], (int, float)) \
                        and p["t"] > a["t"]:
                    p["speed_px_per_s"] = round(d / (p["t"] - a["t"]), 2)
            if 0 < k < len(pts) - 1:
                a, c = pts[k - 1], pts[k + 1]
                v1 = (p["x"] - a["x"], p["y"] - a["y"])
                v2 = (c["x"] - p["x"], c["y"] - p["y"])
                n1, n2 = math.hypot(*v1), math.hypot(*v2)
                if n1 > 0 and n2 > 0:
                    cos = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)))
                    p["direction_change_deg"] = round(math.degrees(math.acos(cos)), 2)


# ------------------------------------------------------------------ queries
def index(traj: Dict[str, Any]) -> Dict[int, Dict[str, Any]]:
    return {p["frame"]: p for p in traj["points"]}


def point(traj: Dict[str, Any], frame: Any, idx: Optional[Dict[int, Dict]] = None
          ) -> Dict[str, Any]:
    """The point at `frame`, or a typed OUT_OF_RANGE - never an exception, never a guess."""
    idx = idx if idx is not None else index(traj)
    if not isinstance(frame, int) or isinstance(frame, bool) or frame not in idx:
        return {"frame": frame, "status": OUT_OF_RANGE, "evidence": False, "x": None, "y": None}
    return idx[frame]


def observed_near(traj: Dict[str, Any], frame: int, half: int,
                  idx: Optional[Dict[int, Dict]] = None) -> List[Dict[str, Any]]:
    """OBSERVED points within +-half frames of `frame`, in the SAME segment only."""
    idx = idx if idx is not None else index(traj)
    centre = idx.get(frame)
    if centre is None:
        return []
    out = []
    for f in range(frame - half, frame + half + 1):
        p = idx.get(f)
        if p is not None and p["segment"] == centre["segment"] and p["status"] == OBSERVED:
            out.append(p)
    return out


# ------------------------------------------------------------------ diagnostics
def _runs(points: Sequence[Dict[str, Any]], status: str) -> List[Tuple[int, int]]:
    runs, start, prev = [], None, None
    for p in points:
        if p["status"] == status:
            if start is not None and p["frame"] == prev["frame"] + 1 \
                    and p["segment"] == prev["segment"]:
                prev = p
                continue
            if start is not None:
                runs.append((start["frame"], prev["frame"]))
            start = prev = p
        elif start is not None:
            runs.append((start["frame"], prev["frame"]))
            start = prev = None
    if start is not None:
        runs.append((start["frame"], prev["frame"]))
    return runs


def _pct(values: List[float], q: float) -> Optional[float]:
    if not values:
        return None
    v = sorted(values)
    return round(v[min(len(v) - 1, int(q * (len(v) - 1) + 0.5))], 3)


def diagnostics(traj: Dict[str, Any], contact_frames: Sequence[int] = (),
                half_window: int = 8) -> Dict[str, Any]:
    """Coverage, fragmentation, missing intervals, kinematic consistency, breaks, cuts, gaps."""
    pts = traj["points"]
    idx = index(traj)
    counts = {s: sum(1 for p in pts if p["status"] == s) for s in STATUSES}
    missing = _runs(pts, MISSING)
    lengths = [b - a + 1 for a, b in missing]
    speeds = [p["speed_px_per_frame"] for p in pts
              if p["status"] == OBSERVED and p.get("speed_px_per_frame") is not None]
    frag_len = [f["observed"] for f in traj["fragments"]]
    around = []
    for c in contact_frames:
        win = [idx.get(f) for f in range(c - half_window, c + half_window + 1)]
        centre = idx.get(c)
        same = [p for p in win if p is not None and centre is not None
                and p["segment"] == centre["segment"]]
        obs = [p for p in same if p["status"] == OBSERVED]
        around.append({
            "frame": c,
            "status_at_contact": point(traj, c, idx)["status"],
            "window_frames_in_segment": len(same),
            "window_frames_requested": 2 * half_window + 1,
            "observed": len(obs),
            "interpolated": sum(1 for p in same if p["status"] == INTERPOLATED),
            "observed_share": round(len(obs) / float(2 * half_window + 1), 3),
            "nearest_observed_offset": (min((p["frame"] - c for p in obs), key=abs)
                                        if obs else None),
            "fragments_in_window": len({p["fragment"] for p in obs}),
            "max_direction_change_deg": max((p["direction_change_deg"] for p in obs
                                             if p.get("direction_change_deg") is not None),
                                            default=None),
        })
    return {
        "trajectory_version": traj["trajectory_version"],
        "points": len(pts), "status_counts": counts,
        "observed_share": round(counts[OBSERVED] / float(len(pts)), 4) if pts else None,
        "segments": len(traj["segments"]),
        "segment_starts": {k: sum(1 for s in traj["segments"] if s["starts_because"] == k)
                           for k in sorted({s["starts_because"] for s in traj["segments"]})},
        "fragments": len(traj["fragments"]),
        "fragment_observed_lengths": {"median": _pct(frag_len, 0.5), "max": max(frag_len)
                                      if frag_len else None},
        "breaks": {k: sum(1 for b in traj["breaks"] if b["reason"] == k)
                   for k in sorted({b["reason"] for b in traj["breaks"]})},
        "missing_intervals": {"count": len(missing), "median_len": _pct(lengths, 0.5),
                              "max_len": max(lengths) if lengths else None,
                              "longest": sorted(missing, key=lambda r: r[0] - r[1])[:5]},
        "speed_px_per_frame": {"median": _pct(speeds, 0.5), "p90": _pct(speeds, 0.9),
                               "max": max(speeds) if speeds else None},
        "accounting": traj["accounting"],
        "around_contacts": around,
    }


def summary(traj: Dict[str, Any], contact_frames: Sequence[int] = ()) -> Dict[str, Any]:
    """The compact block the production result carries (no per-point arrays)."""
    d = diagnostics(traj, contact_frames)
    d.pop("points", None)
    return {"available": True, "state": "OK", "source": traj["source"],
            "timebase": traj["timebase"], "config": traj["config"],
            "points_total": len(traj["points"]),
            "interpolated_points_are_evidence": False, **d}
