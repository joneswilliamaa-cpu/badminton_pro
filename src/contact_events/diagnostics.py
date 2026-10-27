"""
Read-only contact-evidence diagnostics: for each HUMAN contact, what the footage offered and
what the detector did; for each unmatched DETECTION, what it landed on; per clip, a summary.

NOTHING HERE CHANGES A DECISION
    The flags below describe evidence. None of them confirms, rejects or re-scores a contact,
    none is fed back into the candidate layer, and no figure here is a precision or recall
    claim about a changed detector (there is no changed detector).

THE ATTRIBUTION OF A MISSED CONTACT (declared, in this order)
    DETECTED                        a production event within the tolerance
    TIMING_DISAGREEMENT             an event 6-15 frames away (at 30 fps; scaled by fps).
                                    Sub-typed POSSIBLE_CLOCK_ERROR when the label's frame clock
                                    is unverified or the video is VFR, else
                                    DETECTOR_TIMING_OR_LABEL_CONVENTION (one annotator cannot
                                    separate the two)
    SHUTTLE_DETECTOR_MISS           no frame near the contact was even scored, because the
                                    shuttle detector saw nothing within reach (perception)
    SHUTTLE_EVIDENCE_GAP            the shuttle was seen around the contact but not at it, and
                                    no frame near the contact was scored
    CONTACT_MODEL_LOW_SCORE         frames near the contact were scored, and the peak stayed
                                    below the threshold (the contact model, given evidence)
"""
from __future__ import annotations

import collections
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

DIAGNOSTICS_VERSION = "contact_evidence_diagnostics/1"
WRISTS = (9, 10)

# declared in seconds (frames at 30 fps in comments)
NEAR_S = 8 / 30.0          # shuttle evidence window +-0.267 s
WIDE_S = 15 / 30.0         # +-0.5 s
AT_S = 2 / 30.0            # "at the contact": +-2 frames
LATE_MAX_S = 15 / 30.0     # a detection up to 15 frames away counts as late/early, not absent
RACKET_CONSISTENT_H = 0.25  # shuttle within 0.25 player heights of a racket box
WRIST_FAR_H = 1.5           # wrist more than 1.5 player heights from the shuttle


def _f(seconds: float, fps: float) -> int:
    return max(0, int(math.floor(seconds * fps + 1e-9)))


def _centre(bb):
    return ((float(bb[0]) + float(bb[2])) / 2.0, (float(bb[1]) + float(bb[3])) / 2.0)


def _box_dist(pt, bb) -> float:
    x, y = pt
    dx = max(float(bb[0]) - x, 0.0, x - float(bb[2]))
    dy = max(float(bb[1]) - y, 0.0, y - float(bb[3]))
    return math.hypot(dx, dy)


def shuttle_frames(by_frame: Dict[int, dict]) -> Dict[int, Tuple[float, float]]:
    out = {}
    for f, rec in by_frame.items():
        s = rec.get("shuttle")
        if isinstance(s, dict) and isinstance(s.get("bbox"), (list, tuple)) \
                and len(s["bbox"]) == 4 and s.get("provenance") in (None, "DETECTOR"):
            out[f] = _centre(s["bbox"])
    return out


def shuttle_pattern(t: int, sh: Dict[int, Any], fps: float) -> Dict[str, Any]:
    near, wide, at = _f(NEAR_S, fps), _f(WIDE_S, fps), _f(AT_S, fps)
    w = sorted(f for f in sh if t - wide <= f <= t + wide)
    before = [f for f in w if f < t - at]
    after = [f for f in w if f > t + at]
    at_c = [f for f in w if abs(f - t) <= at]
    if at_c:
        pat = "PRESENT_AT_CONTACT"
    elif before and after:
        pat = "GAP_AROUND_CONTACT"
    elif after:
        pat = "LATE_ONLY"
    elif before:
        pat = "EARLY_ONLY"
    else:
        pat = "ABSENT"
    nearest = min(w, key=lambda f: abs(f - t)) if w else None
    first_after = min((f for f in w if f >= t), default=None)
    last_before = max((f for f in w if f <= t), default=None)
    return {"pattern": pat,
            "detections_near": sum(1 for f in w if abs(f - t) <= near),
            "detections_wide": len(w),
            "nearest_offset_frames": None if nearest is None else nearest - t,
            "nearest_offset_ms": None if nearest is None else round((nearest - t) * 1000 / fps, 1),
            "first_at_or_after_offset_frames": None if first_after is None else first_after - t,
            "last_at_or_before_offset_frames": None if last_before is None else last_before - t}


def _players(rec: Optional[dict]) -> List[dict]:
    return [p for p in ((rec or {}).get("players") or []) if isinstance(p, dict)
            and isinstance(p.get("bbox"), (list, tuple)) and len(p["bbox"]) == 4]


def _wrists(p: dict, min_vis: float = 0.3) -> List[Tuple[float, float]]:
    k = ((p.get("pose") or {}).get("keypoints")) or []
    out = []
    for i in WRISTS:
        if i < len(k):
            kp = k[i]
            if isinstance(kp, dict):
                x, y, c = kp.get("x"), kp.get("y"), kp.get("confidence", 0.0)
            elif isinstance(kp, (list, tuple)) and len(kp) >= 2:
                x, y, c = kp[0], kp[1], (kp[2] if len(kp) > 2 else 1.0)
            else:
                continue
            if x is not None and y is not None and float(c or 0) >= min_vis:
                out.append((float(x), float(y)))
    return out


def geometry(t: int, by_frame: Dict[int, dict], sh: Dict[int, Tuple[float, float]],
             fps: float) -> Dict[str, Any]:
    """Racket-shuttle and wrist-shuttle geometry at the shuttle observation nearest `t`."""
    at = _f(AT_S, fps)
    fs = [f for f in sh if abs(f - t) <= at]
    out = {"geometry_frame": None, "racket_boxes_near": 0, "racket_shuttle": "UNAVAILABLE",
           "racket_shuttle_distance_h": None, "shuttle_inside_racket_box": None,
           "wrist_visible_players": 0, "nearest_wrist_distance_h": None,
           "wrist_peak_speed_h_per_s": None}
    for f in range(t - 1, t + 2):
        out["racket_boxes_near"] += len([r for r in ((by_frame.get(f) or {}).get("rackets")
                                                     or []) if isinstance(r, dict)])
    out["wrist_visible_players"] = sum(1 for p in _players(by_frame.get(t)) if _wrists(p))
    if not fs:
        return out
    g = min(fs, key=lambda f: abs(f - t))
    out["geometry_frame"] = g
    pt = sh[g]
    rec = by_frame.get(g) or {}
    players = _players(rec)
    hs = [float(p["bbox"][3]) - float(p["bbox"][1]) for p in players]
    h = max(1.0, sorted(hs)[len(hs) // 2]) if hs else None
    rackets = [r["bbox"] for r in (rec.get("rackets") or [])
               if isinstance(r, dict) and isinstance(r.get("bbox"), (list, tuple))]
    if rackets and h:
        d = min(_box_dist(pt, bb) for bb in rackets)
        out["racket_shuttle_distance_h"] = round(d / h, 3)
        out["shuttle_inside_racket_box"] = d == 0.0
        out["racket_shuttle"] = "CONSISTENT" if d / h <= RACKET_CONSISTENT_H else "INCONSISTENT"
    wr = [(math.hypot(pt[0] - w[0], pt[1] - w[1]), p) for p in players for w in _wrists(p)]
    if wr and h:
        d, p = min(wr, key=lambda x: x[0])
        out["nearest_wrist_distance_h"] = round(d / h, 3)
        # motion: the nearest-wrist player's wrist speed peak around t (same track id)
        tid = p.get("local_track_id")
        pos = {}
        for f in range(t - _f(5 / 30.0, fps), t + _f(5 / 30.0, fps) + 1):
            q = next((x for x in _players(by_frame.get(f)) if x.get("local_track_id") == tid),
                     None)
            ws = _wrists(q) if q else []
            if ws:
                pos[f] = ws
        speeds = []
        for f in sorted(pos):
            if f + 1 in pos:
                speeds.append(max(math.hypot(a[0] - b[0], a[1] - b[1])
                                  for a in pos[f] for b in pos[f + 1]) * fps / h)
        out["wrist_peak_speed_h_per_s"] = round(max(speeds), 3) if speeds else None
    return out


def camera(t: int, by_frame: Dict[int, dict], half: int) -> Dict[str, Any]:
    rec = by_frame.get(t) or {}
    sid = (rec.get("shot") or {}).get("shot_id")
    shot_fit = any(bool((r.get("court") or {}).get("valid")) for r in by_frame.values()
                   if (r.get("shot") or {}).get("shot_id") == sid)
    cuts = [f for f in range(t - half, t + half + 1)
            if ((by_frame.get(f) or {}).get("shot") or {}).get("is_boundary")
            or ((by_frame.get(f) or {}).get("shot") or {}).get("is_dissolve")]
    return {"camera_shot_id": sid, "cut_in_window": bool(cuts),
            "court_fit_in_camera_shot": shot_fit,
            "court_valid_at_contact": bool((rec.get("court") or {}).get("valid")),
            "people_in_frame": len(_players(rec))}


def detector_outcome(t: int, events: Sequence[int], scored: Dict[int, float], thr: float,
                     fps: float, tol: int) -> Dict[str, Any]:
    late = _f(LATE_MAX_S, fps)
    near_ev = min(events, key=lambda e: abs(e - t)) if events else None
    off = None if near_ev is None else near_ev - t
    window = [p for f, p in scored.items() if abs(f - t) <= tol]
    peak = max(window) if window else None
    if off is not None and abs(off) <= tol:
        outcome = "DETECTED"
    elif off is not None and abs(off) <= late:
        outcome = "DETECTED_LATE" if off > 0 else "DETECTED_EARLY"
    elif not window:
        outcome = "NOT_SCORED"
    else:
        outcome = "SCORED_BELOW_THRESHOLD"
    return {"outcome": outcome, "nearest_event_offset_frames": off,
            "nearest_event_offset_ms": None if off is None else round(off * 1000 / fps, 1),
            "peak_probability_within_tolerance": None if peak is None else round(peak, 4),
            "threshold": thr}


def attribute(det: Dict[str, Any], pat: Dict[str, Any], clock_verified: Optional[bool],
              vfr: Optional[bool]) -> str:
    o = det["outcome"]
    if o == "DETECTED":
        return "DETECTED"
    if o in ("DETECTED_LATE", "DETECTED_EARLY"):
        if clock_verified is False or vfr:
            return "TIMING_DISAGREEMENT/POSSIBLE_CLOCK_ERROR"
        return "TIMING_DISAGREEMENT/DETECTOR_TIMING_OR_LABEL_CONVENTION"
    if o == "NOT_SCORED":
        return ("SHUTTLE_DETECTOR_MISS" if pat["pattern"] == "ABSENT"
                else "SHUTTLE_EVIDENCE_GAP")
    return "CONTACT_MODEL_LOW_SCORE"


def contact_row(t: int, by_frame: Dict[int, dict], sh: Dict[int, Tuple[float, float]],
                fps: float, half: int, events: Sequence[int], scored: Dict[int, float],
                thr: float, tol: int, clock_verified: Optional[bool], vfr: Optional[bool]
                ) -> Dict[str, Any]:
    pat = shuttle_pattern(t, sh, fps)
    det = detector_outcome(t, events, scored, thr, fps, tol)
    return {"frame": t, "fps": fps, "shuttle": pat, "geometry": geometry(t, by_frame, sh, fps),
            "camera": camera(t, by_frame, half), "detector": det,
            "annotation": {"review_level": "SINGLE_ANNOTATOR", "clock_verified": clock_verified,
                           "video_vfr": vfr},
            "attribution": attribute(det, pat, clock_verified, vfr)}


def false_contact_row(p: int, by_frame: Dict[int, dict], sh: Dict[int, Tuple[float, float]],
                      fps: float, half: int, truth: Sequence[int],
                      other_events: Dict[int, str], tol: int) -> Dict[str, Any]:
    """An unmatched detection inside an exhaustive unit, typed by what it landed on."""
    pat = shuttle_pattern(p, sh, fps)
    geo = geometry(p, by_frame, sh, fps)
    cam = camera(p, by_frame, half)
    near_truth = min((abs(p - t) for t in truth), default=None)
    near_other = [k for f, k in other_events.items() if abs(int(f) - p) <= tol]
    flags = []
    if pat["pattern"] != "PRESENT_AT_CONTACT":
        flags.append("NO_SHUTTLE_AT_DETECTION")
    if geo["shuttle_inside_racket_box"] and (geo["nearest_wrist_distance_h"] is None
                                             or geo["nearest_wrist_distance_h"] > 1.0):
        flags.append("SHUTTLE_INSIDE_RACKET_BOX_WITHOUT_WRIST")
    if geo["nearest_wrist_distance_h"] is not None and \
            geo["nearest_wrist_distance_h"] > WRIST_FAR_H:
        flags.append("WRIST_FAR_FROM_SHUTTLE")
    if cam["cut_in_window"]:
        flags.append("CAMERA_CUT_IN_WINDOW")
    if cam["people_in_frame"] >= 5:
        flags.append("FIVE_OR_MORE_PEOPLE")
    if near_other:
        kind = "AT_" + near_other[0]
    elif near_truth is not None and near_truth <= _f(LATE_MAX_S, fps):
        kind = "NEAR_A_TRUE_CONTACT"        # a second peak beside a real contact
    else:
        kind = "UNEXPLAINED"
    return {"frame": p, "kind": kind, "nearest_true_contact_frames": near_truth,
            "shuttle": pat, "geometry": geo, "camera": cam, "flags": flags}


def clip_summary(unit_id: str, contacts: Sequence[dict], false_contacts: Sequence[dict],
                 candidates: Sequence[dict], exhaustive: bool) -> Dict[str, Any]:
    att = collections.Counter(c["attribution"] for c in contacts)
    pats = collections.Counter(c["shuttle"]["pattern"] for c in contacts)
    det = sum(1 for c in contacts if c["attribution"] == "DETECTED")
    fpk = collections.Counter(f["kind"] for f in false_contacts)
    flags = collections.Counter(x for f in false_contacts for x in f["flags"])
    reasons = collections.Counter(r for c in candidates for r in (c.get("reasons") or []))
    return {"unit_id": unit_id, "contacts": len(contacts), "detected": det,
            "recall": round(det / len(contacts), 4) if contacts else None,
            "false_contacts": len(false_contacts) if exhaustive else None,
            "attribution": dict(att), "shuttle_patterns": dict(pats),
            "false_contact_kinds": dict(fpk), "false_contact_flags": dict(flags),
            "candidate_reasons": dict(reasons),
            "dominant_failure": (max(((k, v) for k, v in att.items() if k != "DETECTED"),
                                     key=lambda kv: kv[1], default=(None, 0))[0])}
