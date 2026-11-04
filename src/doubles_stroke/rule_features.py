"""
What the rule-based stroke classifier measures for ONE attributed contact
(`doubles_stroke_rule_features/1`). Read by src/doubles_stroke/rules.py; nothing here decides a
stroke.

EVERY VALUE IS A SIGNAL
    {"state", "value", "unit", "reason", "source"} with state
        MEASURED      a value computed from records that exist
        MISSING       the records that would give it are absent at this contact (`reason` says which)
        AMBIGUOUS     the records disagree with each other, so no value is given
        UNAVAILABLE   the pipeline does not produce this evidence for this result at all
    `value` is None unless the state is MEASURED. Nothing is imputed, carried forward or guessed.

WHAT IS READ, AND ONLY FOR THE ATTRIBUTED TRACK
    pose      the pipeline's ViTPose COCO-17 keypoints of the hitter's MEASURED rows (a predicted
              row has no pose and counts as a missing frame); a keypoint below
              `min_keypoint_confidence` is not visible
    shuttle   OBSERVED trajectory points only, never interpolated or predicted ones
    court     the camera shot's VALIDATED court (court_policy's per-shot plan), never production's
              first-valid court; normalised court y is converted to metres with the full court
              length (13.40 m), so depths assume the shot's court quad is the court's outer lines
    timing    contact frames from the contact events, intervals as frames / fps
    racket    a racket BOX, only when the racket-association layer named one for this track
              (`players[].racket_association`, absent unless that layer was enabled). The pipeline
              has no racket angle, face or speed, so none is measured here
    rally     the rally records when the result has them, else the gap between contacts

THE SIGNALS
    contact.height_bh            observed shuttle at the contact, above the hitter's shoulder line,
                                 in hitter box heights. At the contact the shuttle is at the racket,
                                 about as far from the camera as the hitter, so the ratio is free of
                                 the depth confound an image speed has. The wrist never stands in
                                 for a missing shuttle point.
    hitter.arm_raised_bh         the higher visible wrist above the shoulder line (box heights). The
                                 higher wrist, not the right one: left/right keypoint labels are
                                 mirrored in about 13 % of the project's pose corpus
    hitter.depth_m               the hitter's feet (ankles, else box bottom-centre) from the net, m
    hitter.feet_speed_mps        mean feet speed over the half window before the contact, m/s
    hitter.depth_velocity_mps    change of the distance from the net per second (negative: toward)
    pair.depth_vs_partner_m      hitter's distance from the net minus the partner's, m
    flight.time_to_next_s        time to the next contact, when that contact is on the OTHER side
    flight.end_depth_m           where the flight ended, from the net: the next hitter's feet (the
                                 next contact's own attribution), else the landing layer's
                                 ESTIMATED landing for a rally's last flight
    racket.offset_from_wrist_bh  racket box centre minus the higher wrist, vertically (negative:
                                 the racket is above the wrist)
    rally.serve_context          TRUE / FALSE / UNKNOWN: the first contact of its rally?

WHAT IT CANNOT SEE (and why no signal pretends to)
    Shuttle speed: an image speed mixes height and depth, so flight time between two contacts is
    used instead. Racket angle and swing plane: no pose of the racket exists. Contact height in
    metres: the camera is monocular, so heights are relative to the hitter's own body.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from src.components.player_performance import COURT_LENGTH_M, COURT_WIDTH_M
from src.contact_events import shuttle_trajectory as ST
from src.doubles_stroke import features as DF

FEATURE_VERSION = "doubles_stroke_rule_features/1"
MEASURED, MISSING, AMBIGUOUS, UNAVAILABLE = "MEASURED", "MISSING", "AMBIGUOUS", "UNAVAILABLE"
TRUE, FALSE, UNKNOWN = "TRUE", "FALSE", "UNKNOWN"

# measurement settings (the rule thresholds are in rules.py). Declared, not tuned on any data.
MEASURE_DEFAULTS: Dict[str, Any] = {
    "window_pre_frames": 15,            # the 31-frame window of src/stroke/feature_builder
    "window_post_frames": 15,
    "min_keypoint_confidence": 0.3,
    "contact_search_frames": 2,         # the shuttle point and pose may be this far from the contact
    "min_motion_frames": 5,             # measured feet positions needed for a speed
    "max_box_jump_bh_per_frame": 0.5,   # a larger jump of the hitter's box centre: track switch?
    "max_flight_s": 3.0,                # a longer gap to the next contact is not one flight
    "rally_gap_s": 2.5,                 # the landing layer's rally_end_gap_s
    "off_court_margin_m": 2.0,          # feet further outside the court lines than this: implausible
}
MEASURE_DOCS: Dict[str, Tuple[str, str]] = {
    "window_pre_frames": ("frames", "the existing contact window (feature_builder DEFAULT_PRE)"),
    "window_post_frames": ("frames", "the existing contact window (feature_builder DEFAULT_POST)"),
    "min_keypoint_confidence": ("keypoint score", "below it a keypoint is treated as not visible"),
    "contact_search_frames": ("frames", "how far from the contact frame the shuttle point and the "
                              "pose may be taken"),
    "min_motion_frames": ("frames", "measured feet positions needed before a speed is computed"),
    "max_box_jump_bh_per_frame": ("hitter box heights per frame", "a larger jump of the hitter's "
                                  "box centre between measured frames means a possible track "
                                  "switch, so the contact abstains"),
    "max_flight_s": ("s", "a longer gap to the next contact is not treated as one flight"),
    "rally_gap_s": ("s", "a contact with no contact this soon before it may start a rally; the "
                    "landing layer's rally_end_gap_s"),
    "off_court_margin_m": ("m", "feet projected further outside the court lines are implausible"),
}

R_NO_ROW = DF.R_NO_HITTER_ROW
R_FEW_POSE = DF.R_FEW_POSE
R_FEW_SHUTTLE = DF.R_FEW_SHUTTLE
R_JUMP = "HITTER_TRACK_DISCONTINUOUS_IN_WINDOW"
R_OTHER_HALF = "HITTER_FEET_ON_THE_OTHER_HALF"
R_OFF_COURT = "HITTER_FEET_OFF_THE_COURT"


def signal(state: str, value: Any = None, unit: Optional[str] = None, reason: Optional[str] = None,
           source: Optional[str] = None, **extra) -> Dict[str, Any]:
    return {"state": state, "value": value if state == MEASURED else None, "unit": unit,
            "reason": None if state == MEASURED else (reason or state), "source": source, **extra}


def _finite(*vals) -> bool:
    return all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
               for v in vals)


# ------------------------------------------------------------------ per-frame readers
def hitter_row(ctx, frame: int, track: int) -> Optional[Dict[str, Any]]:
    """The track's one MEASURED row at this frame, or None."""
    return DF.measured_rows(ctx, frame).get(track)


def _box_h(row: Dict[str, Any]) -> Optional[float]:
    b = row.get("bbox")
    if isinstance(b, (list, tuple)) and len(b) == 4 and _finite(*b) and b[3] - b[1] > 1.0:
        return float(b[3] - b[1])
    return None


def _centre(row: Dict[str, Any]) -> Optional[Tuple[float, float]]:
    b = row.get("bbox")
    if isinstance(b, (list, tuple)) and len(b) == 4 and _finite(*b):
        return ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0)
    return None


def _keypoints(row: Dict[str, Any], cfg: Dict[str, Any]) -> Dict[str, Tuple[float, float]]:
    """{name: (x, y)} of the visible COCO-17 keypoints of a measured row."""
    from src.stroke.court_frame import KEYPOINT_NAMES
    pose = row.get("pose") if isinstance(row.get("pose"), dict) else {}
    raw = pose.get("keypoints")
    if not isinstance(raw, list) or len(raw) != len(KEYPOINT_NAMES):
        return {}
    out = {}
    for name, k in zip(KEYPOINT_NAMES, raw):
        if isinstance(k, dict):
            x, y, c = k.get("x"), k.get("y"), k.get("confidence", 0.0)
        elif isinstance(k, (list, tuple)) and len(k) >= 2:
            x, y, c = k[0], k[1], (k[2] if len(k) > 2 else 1.0)
        else:
            continue
        if _finite(x, y, c) and float(c) >= float(cfg["min_keypoint_confidence"]):
            out[name] = (float(x), float(y))
    return out


def _shoulder_y(kp: Dict[str, Tuple[float, float]]) -> Optional[float]:
    ys = [kp[n][1] for n in ("left_shoulder", "right_shoulder") if n in kp]
    return sum(ys) / len(ys) if ys else None


def _higher_wrist(kp: Dict[str, Tuple[float, float]]) -> Optional[Tuple[float, float]]:
    ws = [kp[n] for n in ("left_wrist", "right_wrist") if n in kp]
    return min(ws, key=lambda p: p[1]) if ws else None


def _observed(ctx, frame: int) -> Optional[Tuple[float, float]]:
    p = ST.point(ctx.traj, frame, ctx.idx)
    if p.get("status") == ST.OBSERVED and _finite(p.get("x"), p.get("y")):
        return (float(p["x"]), float(p["y"]))
    return None


def _near(frame: int, k: int) -> List[int]:
    """frame, frame-1, frame+1, ... out to +-k: the contact frame first, then nearest."""
    out = [frame]
    for d in range(1, k + 1):
        out += [frame - d, frame + d]
    return out


def _metres(court, xy: Tuple[float, float]) -> Tuple[float, float]:
    return xy[0] * COURT_WIDTH_M, xy[1] * COURT_LENGTH_M


def depth_from_net_m(court, xy: Tuple[float, float]) -> float:
    return abs(xy[1] - court.net_y) * COURT_LENGTH_M


# ------------------------------------------------------------------ the window
def window_evidence(ctx, frame: int, track: int, cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Counts over the 31-frame window and the hitter track's continuity in it."""
    lo, hi = frame - int(cfg["window_pre_frames"]), frame + int(cfg["window_post_frames"])
    pose_frames = shuttle_frames = 0
    centres: List[Tuple[int, Tuple[float, float], float]] = []
    for g in range(lo, hi + 1):
        row = hitter_row(ctx, g, track)
        if row is not None and (row.get("pose") or {}).get("keypoints"):
            pose_frames += 1
        if row is not None and _centre(row) is not None and _box_h(row) is not None:
            centres.append((g, _centre(row), _box_h(row)))
        if _observed(ctx, g) is not None:
            shuttle_frames += 1
    worst = 0.0
    for (g0, c0, h0), (g1, c1, h1) in zip(centres, centres[1:]):
        step = math.hypot(c1[0] - c0[0], c1[1] - c0[1]) / ((h0 + h1) / 2.0) / max(1, g1 - g0)
        worst = max(worst, step)
    return {"window": [lo, hi], "measured_pose_frames": pose_frames,
            "observed_shuttle_frames": shuttle_frames,
            "largest_box_jump_bh_per_frame": round(worst, 4),
            "track_continuous": worst <= float(cfg["max_box_jump_bh_per_frame"])}


# ------------------------------------------------------------------ hitter signals
def contact_height(ctx, frame: int, track: int, cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Observed shuttle above the hitter's shoulder line at the contact, in hitter box heights."""
    unit, src = "hitter box heights above the shoulder line", "observed shuttle + hitter pose"
    pose_seen = shuttle_seen = False
    for g in _near(frame, int(cfg["contact_search_frames"])):
        row = hitter_row(ctx, g, track)
        sh = _observed(ctx, g)
        shuttle_seen |= sh is not None
        if row is None:
            continue
        kp, bh = _keypoints(row, cfg), _box_h(row)
        sy = _shoulder_y(kp)
        pose_seen |= sy is not None
        if sh is not None and sy is not None and bh:
            return signal(MEASURED, round((sy - sh[1]) / bh, 4), unit, source=src, frame=g)
    why = ("NO_OBSERVED_SHUTTLE_AT_CONTACT" if not shuttle_seen else
           "NO_HITTER_SHOULDERS_AT_CONTACT" if not pose_seen else
           "SHUTTLE_AND_SHOULDERS_NEVER_IN_THE_SAME_FRAME")
    return signal(MISSING, unit=unit, reason=why, source=src)


def arm_raised(ctx, frame: int, track: int, cfg: Dict[str, Any]) -> Dict[str, Any]:
    unit, src = "hitter box heights above the shoulder line", "hitter pose (higher wrist)"
    for g in _near(frame, int(cfg["contact_search_frames"])):
        row = hitter_row(ctx, g, track)
        if row is None:
            continue
        kp, bh = _keypoints(row, cfg), _box_h(row)
        sy, w = _shoulder_y(kp), _higher_wrist(kp)
        if sy is not None and w is not None and bh:
            return signal(MEASURED, round((sy - w[1]) / bh, 4), unit, source=src, frame=g)
    return signal(MISSING, unit=unit, reason="NO_HITTER_WRIST_AND_SHOULDERS_AT_CONTACT", source=src)


def hitter_position(ctx, court, frame: int, track: int, side: Optional[str],
                    cfg: Dict[str, Any]) -> Dict[str, Any]:
    """The hitter's distance from the net at the contact, checked against the attributed side."""
    unit, src = "m from the net", "hitter feet on the shot's validated court"
    for g in _near(frame, 1):
        row = hitter_row(ctx, g, track)
        xy = DF.court_xy(row, court) if row is not None else None
        if xy is None:
            continue
        mx, my = _metres(court, xy)
        m = float(cfg["off_court_margin_m"])
        if not (-m <= mx <= COURT_WIDTH_M + m and -m <= my <= COURT_LENGTH_M + m):
            return signal(AMBIGUOUS, unit=unit, reason=R_OFF_COURT, source=src)
        if side is not None and court.side_of(xy[1]) != side:
            return signal(AMBIGUOUS, unit=unit, reason=R_OTHER_HALF, source=src)
        return signal(MEASURED, round(depth_from_net_m(court, xy), 3), unit, source=src, frame=g,
                      court_xy_m=[round(mx, 3), round(my, 3)])
    return signal(MISSING, unit=unit, reason="HITTER_FEET_NOT_MEASURED_AT_CONTACT", source=src)


def feet_motion(ctx, court, frame: int, track: int, cfg: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Feet speed and the rate of change of the distance from the net, before the contact."""
    src = "hitter feet over the half window before the contact"
    pts = []
    for g in range(frame - int(cfg["window_pre_frames"]), frame):
        row = hitter_row(ctx, g, track)
        xy = DF.court_xy(row, court) if row is not None else None
        if xy is not None:
            pts.append((g, _metres(court, xy), depth_from_net_m(court, xy)))
    fps = float(ctx.fps or 0.0)
    if len(pts) < int(cfg["min_motion_frames"]) or fps <= 0:
        why = "TOO_FEW_MEASURED_FEET_BEFORE_CONTACT" if fps > 0 else "FPS_UNAVAILABLE"
        return {"speed": signal(MISSING, unit="m/s", reason=why, source=src),
                "depth_velocity": signal(MISSING, unit="m/s", reason=why, source=src)}
    k = max(1, len(pts) // 3)
    a, b = pts[:k], pts[-k:]

    def mean(seq, i):
        return sum(p[i] for p in seq) / len(seq)
    dt = (mean(b, 0) - mean(a, 0)) / fps
    if dt <= 0:
        return {"speed": signal(MISSING, unit="m/s", reason="NO_TIME_SPAN", source=src),
                "depth_velocity": signal(MISSING, unit="m/s", reason="NO_TIME_SPAN", source=src)}
    ax = sum(p[1][0] for p in a) / k
    ay = sum(p[1][1] for p in a) / k
    bx = sum(p[1][0] for p in b) / k
    by = sum(p[1][1] for p in b) / k
    return {"speed": signal(MEASURED, round(math.hypot(bx - ax, by - ay) / dt, 3), "m/s",
                            source=src, frames=len(pts)),
            "depth_velocity": signal(MEASURED, round((mean(b, 2) - mean(a, 2)) / dt, 3),
                                     "m/s (negative: toward the net)", source=src, frames=len(pts))}


def partner_depth(ctx, court, frame: int, track: int, hitter_depth: Dict[str, Any]
                  ) -> Dict[str, Any]:
    """Hitter's distance from the net minus the partner's (negative: the hitter is in front)."""
    unit, src = "m (negative: hitter nearer the net)", "roles at the contact (features.py)"
    placed = DF.roles_at_contact(ctx, court, frame, track)
    partner = placed["roles"].get("partner")
    if partner is None:
        why = next((r for r in placed["reasons"] if r.startswith("PARTNER")),
                   (placed["reasons"] or [DF.R_NO_PARTNER])[0])
        return signal(MISSING, unit=unit, reason=why, source=src, roles=placed["roles"])
    if hitter_depth["state"] != MEASURED:
        return signal(MISSING, unit=unit, reason="HITTER_DEPTH_NOT_MEASURED", source=src,
                      roles=placed["roles"])
    xy = DF.court_xy(DF.measured_rows(ctx, frame)[partner], court)
    diff = round(hitter_depth["value"] - depth_from_net_m(court, xy), 3) + 0.0   # never -0.0
    return signal(MEASURED, diff, unit, source=src, roles=placed["roles"], partner_track_id=partner)


def racket_offset(ctx, frame: int, track: int, cfg: Dict[str, Any]) -> Dict[str, Any]:
    unit, src = "hitter box heights (negative: racket above the wrist)", "racket association"
    layer_present = False
    for g in _near(frame, int(cfg["contact_search_frames"])):
        row = hitter_row(ctx, g, track)
        if row is None or "racket_association" not in row:
            continue
        layer_present = True
        ra = row.get("racket_association") or {}
        rid = ra.get("racket_detection_id")
        rackets = (ctx.by_frame.get(g) or {}).get("rackets") or []
        if ra.get("status") != "ASSOCIATED" or not isinstance(rid, int) or isinstance(rid, bool) \
                or not 0 <= rid < len(rackets):
            continue
        box = (rackets[rid] or {}).get("bbox")
        w, bh = _higher_wrist(_keypoints(row, cfg)), _box_h(row)
        if isinstance(box, (list, tuple)) and len(box) == 4 and _finite(*box) and w and bh:
            return signal(MEASURED, round(((box[1] + box[3]) / 2.0 - w[1]) / bh, 4), unit,
                          source=src, frame=g)
    if not layer_present:
        return signal(UNAVAILABLE, unit=unit, reason="RACKET_ASSOCIATION_NOT_IN_THESE_RECORDS",
                      source=src)
    return signal(MISSING, unit=unit, reason="NO_RACKET_ASSOCIATED_WITH_THE_HITTER", source=src)


# ------------------------------------------------------------------ the flight
def _contacts(ctx) -> List[Dict[str, Any]]:
    out = []
    for c in ctx.contacts:
        f = c.get("frame")
        if isinstance(f, int) and not isinstance(f, bool):
            out.append(c)
    return sorted(out, key=lambda c: c["frame"])


def flight(ctx, court, frame: int, side: Optional[str], attribution: Dict[int, Dict[str, Any]],
           landing: Dict[int, Dict[str, Any]], cfg: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Time to the next contact and where the flight ended, or why neither is known."""
    fps = float(ctx.fps or 0.0)
    nxt = next((c for c in _contacts(ctx) if c["frame"] > frame), None)
    time_unit, depth_unit = "s", "m from the net"
    end = None
    if nxt is None or fps <= 0 or (nxt["frame"] - frame) / fps > float(cfg["max_flight_s"]):
        time = signal(MISSING, unit=time_unit, reason="NO_NEXT_CONTACT_IN_THIS_FLIGHT",
                      source="contact events")
    else:
        rec = attribution.get(nxt["frame"]) or {}
        nside = rec.get("side") if rec.get("side") in ("top", "bottom") else nxt.get("side")
        if nside not in ("top", "bottom") or side is None:
            time = signal(MISSING, unit=time_unit, reason="NEXT_CONTACT_SIDE_UNKNOWN",
                          source="contact events")
        elif nside == side:
            time = signal(AMBIGUOUS, unit=time_unit, reason="NEXT_CONTACT_ON_THE_SAME_SIDE",
                          source="contact events", next_frame=nxt["frame"])
        else:
            time = signal(MEASURED, round((nxt["frame"] - frame) / fps, 3), time_unit,
                          source="contact events", next_frame=nxt["frame"])
            if rec.get("attribution") == "TRACK" and isinstance(rec.get("track_id"), int):
                row = hitter_row(ctx, nxt["frame"], rec["track_id"])
                xy = DF.court_xy(row, court) if row is not None else None
                if xy is not None and court.side_of(xy[1]) == nside:
                    end = signal(MEASURED, round(depth_from_net_m(court, xy), 3), depth_unit,
                                 source="next hitter's feet", next_track_id=rec["track_id"])
    if end is None:
        land = landing.get(frame) or {}
        xy_m = land.get("court_xy_m")
        if land.get("status") == "ESTIMATED" and isinstance(xy_m, (list, tuple)) and \
                len(xy_m) == 2 and _finite(*xy_m) and time["state"] == MISSING:
            depth = abs(float(xy_m[1]) - court.net_y * COURT_LENGTH_M)
            end = signal(MEASURED, round(depth, 3), depth_unit, source="landing estimate",
                         uncertainty_m=land.get("uncertainty_m"))
        elif time["state"] == MEASURED:
            end = signal(MISSING, unit=depth_unit, reason="NEXT_HITTER_UNKNOWN",
                         source="next hitter's feet")
        else:
            end = signal(MISSING, unit=depth_unit, reason=time["reason"] if time["state"] !=
                         MISSING else "FLIGHT_END_NOT_SEEN", source="next hitter's feet")
    return {"time": time, "end_depth": end}


def serve_context(ctx, result: Dict[str, Any], frame: int, cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Is this the first contact of its rally? The rally records first, else the contact gap."""
    seqs = []
    for r in ((result.get("rally") or {}).get("rallies") or []):
        s = [int(x["frame"]) for x in (r.get("sequence") or []) if isinstance(x, dict)
             and isinstance(x.get("frame"), int) and not isinstance(x.get("frame"), bool)]
        if s:
            seqs.append(s)
    for s in seqs:
        if frame in s:
            return signal(MEASURED, TRUE if frame == min(s) else FALSE, None,
                          source="rally records")
    fps = float(ctx.fps or 0.0)
    if fps <= 0:
        return signal(MISSING, reason="FPS_UNAVAILABLE", source="contact gap")
    gap = float(cfg["rally_gap_s"]) * fps
    prev = [c["frame"] for c in _contacts(ctx) if c["frame"] < frame]
    if prev and frame - max(prev) <= gap:
        return signal(MEASURED, FALSE, None, source="contact gap")
    run = ctx.run_for(frame)
    if run is None or frame - int(run["first_frame"]) <= gap:
        return signal(MEASURED, UNKNOWN, None, source="contact gap",
                      note="RALLY_MAY_HAVE_STARTED_BEFORE_THIS_CAMERA_SHOT")
    return signal(MEASURED, TRUE, None, source="contact gap")


# ------------------------------------------------------------------ all of it
def measure(ctx, court, rec: Dict[str, Any], result: Dict[str, Any],
            attribution: Dict[int, Dict[str, Any]], landing: Dict[int, Dict[str, Any]],
            cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Every signal for one attributed contact, plus the window's evidence counts."""
    frame, track, side = int(rec["frame"]), int(rec["track_id"]), rec.get("side")
    depth = hitter_position(ctx, court, frame, track, side, cfg)
    motion = feet_motion(ctx, court, frame, track, cfg)
    fl = flight(ctx, court, frame, side, attribution, landing, cfg)
    return {"feature_version": FEATURE_VERSION,
            "window": window_evidence(ctx, frame, track, cfg),
            "signals": {
                "contact.height_bh": contact_height(ctx, frame, track, cfg),
                "hitter.arm_raised_bh": arm_raised(ctx, frame, track, cfg),
                "hitter.depth_m": depth,
                "hitter.feet_speed_mps": motion["speed"],
                "hitter.depth_velocity_mps": motion["depth_velocity"],
                "pair.depth_vs_partner_m": partner_depth(ctx, court, frame, track, depth),
                "flight.time_to_next_s": fl["time"],
                "flight.end_depth_m": fl["end_depth"],
                "racket.offset_from_wrist_bh": racket_offset(ctx, frame, track, cfg),
                "rally.serve_context": serve_context(ctx, result, frame, cfg)}}
