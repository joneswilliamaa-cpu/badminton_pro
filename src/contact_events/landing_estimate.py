"""
Shuttle landing position in court coordinates - or an explicit abstention, with every reason.
(`shuttle_landing_estimate/1`; additive, behind its own switch, see trajectory_layers.py)

WHAT A LANDING IS, AND WHEN THERE IS NONE
    Only a flight that ends on the floor lands: the final flight of a rally. A mid-rally flight ends
    at the next contact and is reported NOT_APPLICABLE (FLIGHT_ENDS_AT_NEXT_CONTACT). COURTSIDE
    (jayclim/BadmintonAI @5c356f05, MIT, src/badminton/hits.find_landing) follows the continuous
    post-hit track and takes its LOWEST image point, projected through the homography - valid
    because the shuttle is on the floor plane at landing. Two parts of that are kept: the track must
    be continuous (a gap or an implausible jump ends it - a cut, a replay, an occlusion), and only a
    point ON the floor may be projected. One part is NOT kept: the lowest image point is the wrong
    point for a flight into the FAR court, where the hitter's contact point is lower on screen than
    the far floor. Here the landing is where a DESCENDING track comes to rest:
        SETTLED  `settle_points` further observations stay within `settle_radius` of it, or
        BOUNCE   the track rises again by at least `bounce_px` within `bounce_frames`, and by more
                 than the track's own jitter could explain (/3: `bounce_noise_factor`).
    No such evidence -> no landing. A track that is still descending when it is lost, leaves the
    frame, ends on a player's body or crosses a camera cut is an abstention, never a guess.

A MISSED CONTACT MUST NOT MOVE A LANDING ONTO THE WRONG FLIGHT
    When the detector misses the last hit, the previous contact looks final and the track runs on
    to the real landing. Two checks refuse that: a sharp turn at speed on the way down
    (>= `reversal_deg` with both legs >= `reversal_min_speed_px`; a lob's apex turns slowly) is
    SHARP_REVERSAL_BEFORE_LANDING, and a landing on the hitter's OWN half (a flight must cross the
    net) is LANDED_ON_THE_HITTERS_OWN_HALF. Both are abstentions; a genuine net fault is refused
    with them, which is the safe direction.

GEOMETRY
    The court is the camera shot's VALIDATED court (court_policy's per-shot plan; quad check,
    median, revalidation). No court -> COURT_UNAVAILABLE_FOR_SHOT, and nothing is mapped or drawn.
    Output is in the PROJECT frame: metres, origin at the FAR-left corner, y toward the near
    baseline (the record homography's frame). The near-origin frame (COURTSIDE's) is also given,
    y' = 13.40 - y, labelled. Metres are reported to 0.01 m, the uncertainty rounded UP to 0.01 m.
    Uncertainty: the detection's pixel uncertainty combined with how much the shot's own court moves
    (/3: `court_spread_px`, the 90th percentile over the shot's accepted frames of the largest
    corner distance from the consensus court), and, for a bounce, half a frame step either side,
    all projected through the same court; it is the largest distance of those projections from the
    estimate, in metres. A court that is consistently wrong does not move, so a systematic
    calibration error is NOT in this figure, and the record says so. A line call is IN / OUT only
    when the nearest relevant line is further away than that uncertainty, otherwise UNCERTAIN.
    Accuracy is NOT_MEASURED: no landing ground truth eligible for evaluation exists for this
    footage.
"""
from __future__ import annotations

import collections
import math
from typing import Any, Dict, List, Optional, Sequence

from src.components.player_performance import COURT_LENGTH_M, COURT_WIDTH_M
from src.contact_events import hitter_attribution as HA
from src.contact_events import court_policy as CP
from src.contact_events import shuttle_trajectory as ST

SCHEMA = "shuttle_landing_estimate/4"
PRECISION_M = 0.01      # /2: metres are reported to the centimetre (/1: the millimetre, false
                        # precision beside a ~0.1 m uncertainty); the uncertainty is rounded UP
ESTIMATED = "ESTIMATED"
ABSTAINED = "ABSTAINED"
NOT_APPLICABLE = "NOT_APPLICABLE"

A_COURT = "COURT_UNAVAILABLE_FOR_SHOT"
A_PLACEMENT = "COURT_PLACEMENT_IMPLAUSIBLE"
A_FRAME = "FRAME_SIZE_UNAVAILABLE"
A_OUTSIDE = "CONTACT_FRAME_OUTSIDE_TRAJECTORY"
A_FEW = "INSUFFICIENT_TRAJECTORY_AFTER_CONTACT"
A_GAP = "SHUTTLE_LOST_BEFORE_LANDING"
A_JUMP = "TRACK_BROKEN_BEFORE_LANDING"
A_CUT = "CAMERA_CUT_BEFORE_LANDING"
A_LEFT = "SHUTTLE_LEFT_THE_FRAME"
A_EDGE = "LANDING_AT_THE_FRAME_EDGE"
A_NO_END = "NO_LANDING_EVIDENCE"
A_BODY = "LANDING_POINT_ON_A_PLAYER"
A_PROJ = "PROJECTION_NOT_ON_PLAUSIBLE_FLOOR"
A_REVERSAL = "SHARP_REVERSAL_BEFORE_LANDING"         # another hit the detector missed
A_OWN_HALF = "LANDED_ON_THE_HITTERS_OWN_HALF"        # not this hitter's flight (or a net fault)
N_NEXT = "FLIGHT_ENDS_AT_NEXT_CONTACT"

DEFAULT_CONFIG: Dict[str, Any] = {
    "skip_frames": 2,               # the racket and the hitter's body at contact
    "max_search_s": 3.0,
    "max_gap_frames": 6,
    "jump_px_one_frame": 100.0,     # COURTSIDE's continuity caps (smashes reach ~100 px/frame)
    "jump_px_per_gap_frame": 45.0,
    "jump_px_max": 250.0,
    "min_points": 3,
    "descent_steps": 2,             # of the last 3 steps into the landing, at least this many down
    "min_descent_px": 6.0,
    "settle_points": 3,
    "settle_radius_px": 4.0,
    "settle_radius_frac": 0.006,    # x frame height, when larger
    "bounce_px": 4.0,
    "bounce_frames": 4,
    "bounce_noise_factor": 3.0,     # /3: a bounce must rise this many times the track's jitter
    "edge_frac": 0.01,
    "edge_px": 4.0,
    "min_sigma_px": 2.0,
    "floor_margin_m": [3.0, 4.0],   # plausible floor: the court plus this margin (x, y)
    "reversal_deg": 100.0,          # a turn this sharp, at speed, mid-flight, is a hit
    "reversal_min_speed_px": 3.0,   # both legs at least this fast (detection jitter turns slowly)
    "body_box_upper_share": 0.85,   # a point inside a player box ABOVE its lowest 15 % is the body
    "rally_end_gap_s": 2.5,         # without rally records: a final contact has no next one this soon
}

SINGLES_X = (0.46, COURT_WIDTH_M - 0.46)
DOUBLES_X = (0.0, COURT_WIDTH_M)


def _n(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _to_m(court, x: float, y: float) -> Optional[List[float]]:
    cx, cy = court.to_court(x, y)
    if not (_n(cx) and _n(cy)):
        return None
    return [cx * COURT_WIDTH_M, cy * COURT_LENGTH_M]


def line_call(xy_m: Sequence[float], uncertainty_m: float, discipline: Optional[str]
              ) -> Dict[str, Any]:
    """IN / OUT / UNCERTAIN against the singles or doubles rally boundary (back line = baseline)."""
    def margin(xb):
        x, y = xy_m
        return min(x - xb[0], xb[1] - x, y - 0.0, COURT_LENGTH_M - y)

    def call(m):
        return "IN" if m > uncertainty_m else "OUT" if m < -uncertainty_m else "UNCERTAIN"
    if discipline == "SINGLES":
        m = margin(SINGLES_X)
        return {"discipline_assumed": "SINGLES", "call": call(m), "margin_m": round(m, 2)}
    if discipline == "DOUBLES":
        m = margin(DOUBLES_X)
        return {"discipline_assumed": "DOUBLES", "call": call(m), "margin_m": round(m, 2)}
    ms, md = margin(SINGLES_X), margin(DOUBLES_X)
    cs, cd = call(ms), call(md)
    return {"discipline_assumed": "UNKNOWN_BOTH_CHECKED",
            "call": cs if cs == cd else "UNCERTAIN",
            "margin_m": {"singles": round(ms, 2), "doubles": round(md, 2)},
            "reason": None if cs == cd else "DISCIPLINE_UNKNOWN_AND_THE_CALLS_DIFFER"}


def track_noise_px(run: Sequence[Dict[str, Any]]) -> float:
    """The detection jitter of a track, in image-y pixels: a robust estimate from the second
    differences of consecutive frames, which a flight's smooth curve barely moves. For independent
    noise of deviation s the second difference has deviation s * sqrt(6), and its median absolute
    value is 0.6745 of that. 0.0 with too few consecutive points to say."""
    d2 = [abs(c["y"] - 2.0 * b["y"] + a["y"]) for a, b, c in zip(run, run[1:], run[2:])
          if c["frame"] - a["frame"] == 2]
    if len(d2) < 5:
        return 0.0
    d2.sort()
    return d2[len(d2) // 2] / (0.6745 * math.sqrt(6.0))


def court_spread_px(by_frame: Dict[int, dict], run: Optional[Dict[str, Any]], court,
                    frame_wh: Optional[Sequence[float]]) -> float:
    """How much this shot's court moves: the 90th percentile, over its accepted frames, of the
    largest corner distance from the consensus court. 0.0 when there is nothing to compare."""
    quad = getattr(court, "quad", None)
    if run is None or quad is None or not frame_wh:
        return 0.0
    dists = []
    for f in range(int(run["first_frame"]), int(run["last_frame"]) + 1):
        c = (by_frame.get(f) or {}).get("court") or {}
        if not c.get("valid") or c.get("homography_image_to_court") is None:
            continue
        q = CP.quad_from_homography(c["homography_image_to_court"])
        if CP.check_quad(q, tuple(frame_wh)):
            continue
        dists.append(max(math.hypot(a[0] - b[0], a[1] - b[1]) for a, b in zip(q, quad)))
    if not dists:
        return 0.0
    dists.sort()
    return float(dists[min(len(dists) - 1, int(0.9 * len(dists)))])


def estimate(contact_frame: int, limit_frame: int, traj: Dict[str, Any],
             idx: Dict[int, Dict[str, Any]], court, frame_wh: Optional[Sequence[float]],
             discipline: Optional[str] = None, hitter_side: Optional[str] = None,
             by_frame: Optional[Dict[int, dict]] = None,
             cfg: Optional[Dict[str, Any]] = None, court_sigma_px: float = 0.0,
             placement: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The landing of the flight that starts at `contact_frame` and may run to `limit_frame`."""
    cfg = {**DEFAULT_CONFIG, **(cfg or {})}
    rec: Dict[str, Any] = {"schema": SCHEMA, "contact_frame": int(contact_frame),
                           "limit_frame": int(limit_frame), "status": ABSTAINED, "reasons": [],
                           "landing_frame": None, "image_xy": None, "court_xy_m": None,
                           "court_xy_m_near_origin": None, "half": None, "uncertainty_m": None,
                           "line_call": None, "termination": None, "trajectory": {},
                           "coordinate_frame": "PROJECT_FAR_LEFT_ORIGIN_Y_TOWARD_NEAR_METRES",
                           "label": "UNVERIFIED"}
    if court is None:
        rec["reasons"].append(A_COURT)
    if placement and placement.get("status") == "IMPLAUSIBLE":
        rec["reasons"].append(A_PLACEMENT)
    rec["court_placement"] = placement
    if not (isinstance(frame_wh, (list, tuple)) and len(frame_wh) == 2
            and all(_n(v) and v > 0 for v in frame_wh)):
        rec["reasons"].append(A_FRAME)
    centre = idx.get(int(contact_frame))
    if centre is None:
        rec["reasons"].append(A_OUTSIDE)
    if rec["reasons"]:
        return rec
    W, H = float(frame_wh[0]), float(frame_wh[1])
    run: List[Dict[str, Any]] = []
    stop = None
    skipped = 0
    for g in range(int(contact_frame) + int(cfg["skip_frames"]), int(limit_frame) + 1):
        p = idx.get(g)
        if p is None:
            stop = "END_OF_RECORDS"
            break
        if p["segment"] != centre["segment"] or p.get("shot_id") != centre.get("shot_id"):
            stop = A_CUT
            break
        if p["status"] != ST.OBSERVED:
            if run and g - run[-1]["frame"] > int(cfg["max_gap_frames"]):
                stop = A_GAP
                break
            skipped += 1
            continue
        if run:
            gap = g - run[-1]["frame"]
            d = math.hypot(p["x"] - run[-1]["x"], p["y"] - run[-1]["y"])
            cap = (float(cfg["jump_px_one_frame"]) if gap == 1 else
                   min(float(cfg["jump_px_per_gap_frame"]) * gap, float(cfg["jump_px_max"])))
            if d > cap:
                stop = A_JUMP
                break
        run.append(p)
    # why the WALK along the track stopped - after any landing it found, so not a verdict
    rec["trajectory"] = {"points_used": len(run), "walk_stopped_because": stop or "LIMIT_FRAME",
                         "segment": centre["segment"], "shot_id": centre.get("shot_id"),
                         "first_frame": run[0]["frame"] if run else None,
                         "last_frame": run[-1]["frame"] if run else None}
    # measured points only: a predicted or interpolated point is counted and never used
    rec["evidence"] = {"basis": "OBSERVED_SHUTTLE_POINTS_ONLY", "observed_points_used": len(run),
                       "not_observed_points_ignored": skipped,
                       "landing_point": "LAST_OBSERVED_POINT_BEFORE_THE_TRACK_ENDS",
                       "is_a_prediction": False}
    if len(run) < int(cfg["min_points"]):
        rec["reasons"].append(A_FEW)
        if stop in (A_GAP, A_JUMP, A_CUT):
            rec["reasons"].append(stop)
        return rec

    radius = max(float(cfg["settle_radius_px"]), float(cfg["settle_radius_frac"]) * H)
    # a rise the track's own jitter could explain is not a bounce
    noise = track_noise_px(run)
    rec["trajectory"]["track_noise_px"] = round(noise, 2)
    bounce_px = max(float(cfg["bounce_px"]), float(cfg["bounce_noise_factor"]) * noise)
    landing_i, termination = None, None
    for i in range(1, len(run)):
        prev = run[max(0, i - 3):i + 1]
        steps = [b["y"] - a["y"] for a, b in zip(prev, prev[1:])]
        if sum(1 for s in steps if s > 0) < min(int(cfg["descent_steps"]), len(steps)) or \
                sum(s for s in steps if s > 0) < float(cfg["min_descent_px"]):
            continue
        p = run[i]
        after = run[i + 1:]
        still = 0
        for q in after:
            if math.hypot(q["x"] - p["x"], q["y"] - p["y"]) <= radius:
                still += 1
            else:
                break
        if still >= int(cfg["settle_points"]):
            landing_i, termination = i, "SETTLED"
            break
        nxt = [q for q in after if q["frame"] - p["frame"] <= int(cfg["bounce_frames"])]
        if nxt and all(q["y"] <= p["y"] for q in nxt) and \
                min(q["y"] for q in nxt) <= p["y"] - bounce_px and \
                after and after[0]["y"] < p["y"]:
            landing_i, termination = i, "BOUNCE"
            break
    edge = max(float(cfg["edge_px"]), float(cfg["edge_frac"]) * max(W, H))

    def at_edge(p):
        return p["x"] <= edge or p["y"] <= edge or p["x"] >= W - edge or p["y"] >= H - edge

    def exits(a, b):
        """The last observed velocity carries the shuttle out of the image within 2 frames."""
        gap = float(b["frame"] - a["frame"]) or 1.0
        vx, vy = (b["x"] - a["x"]) / gap, (b["y"] - a["y"]) / gap
        return any(not (0.0 <= b["x"] + vx * k < W and 0.0 <= b["y"] + vy * k < H)
                   for k in (1, 2))
    if landing_i is None:
        last = run[-1]
        if at_edge(last) or (len(run) >= 2 and exits(run[-2], last)):
            rec["reasons"].append(A_LEFT)
        elif stop in (A_GAP, A_JUMP, A_CUT):
            rec["reasons"].append(stop)
        else:
            rec["reasons"].append(A_NO_END)
        return rec
    p = run[landing_i]
    rec.update({"landing_frame": p["frame"], "image_xy": [round(p["x"], 2), round(p["y"], 2)],
                "termination": termination})
    # a sharp turn at speed on the way to the landing is a hit the detector missed: the flight
    # that started at THIS contact ended there, and the landing belongs to a later one
    reversals = []
    for i in range(1, landing_i - 1):
        a, b, c = run[i - 1], run[i], run[i + 1]
        v1 = ((b["x"] - a["x"]) / (b["frame"] - a["frame"]),
              (b["y"] - a["y"]) / (b["frame"] - a["frame"]))
        v2 = ((c["x"] - b["x"]) / (c["frame"] - b["frame"]),
              (c["y"] - b["y"]) / (c["frame"] - b["frame"]))
        n1, n2 = math.hypot(*v1), math.hypot(*v2)
        if min(n1, n2) < float(cfg["reversal_min_speed_px"]):
            continue
        cos = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)))
        if math.degrees(math.acos(cos)) >= float(cfg["reversal_deg"]):
            reversals.append(b["frame"])
    if reversals:
        rec["trajectory"]["reversal_frames"] = reversals
        rec["reasons"].append(A_REVERSAL)
        return rec
    if at_edge(p):
        rec["reasons"].append(A_EDGE)
        return rec
    rows = ((by_frame or {}).get(p["frame"]) or {}).get("players") or []
    for row in rows:
        bb = row.get("bbox") if isinstance(row, dict) else None
        if isinstance(bb, (list, tuple)) and len(bb) == 4 and all(_n(v) for v in bb):
            body_bottom = bb[1] + float(cfg["body_box_upper_share"]) * (bb[3] - bb[1])
            if bb[0] <= p["x"] <= bb[2] and bb[1] <= p["y"] <= body_bottom:
                rec["reasons"].append(A_BODY)
                return rec
    xy = _to_m(court, p["x"], p["y"])
    mx, my = cfg["floor_margin_m"]
    if xy is None or not (-mx <= xy[0] <= COURT_WIDTH_M + mx and -my <= xy[1] <= COURT_LENGTH_M + my):
        rec["reasons"].append(A_PROJ)
        return rec
    bb = p.get("bbox")
    sigma = float(cfg["min_sigma_px"])
    if isinstance(bb, (list, tuple)) and len(bb) == 4 and all(_n(v) for v in bb):
        sigma = max(sigma, 0.5 * math.hypot(bb[2] - bb[0], bb[3] - bb[1]))
    detection_sigma = sigma
    sigma = math.hypot(sigma, float(court_sigma_px))
    probes = [(p["x"] + dx, p["y"] + dy) for dx in (-sigma, sigma) for dy in (-sigma, sigma)]
    if termination == "BOUNCE":
        for q in (run[landing_i - 1], run[landing_i + 1] if landing_i + 1 < len(run) else None):
            if q is not None:
                probes.append(((p["x"] + q["x"]) / 2.0, (p["y"] + q["y"]) / 2.0))
    spread = 0.0
    for x, y in probes:
        m = _to_m(court, x, y)
        if m is None:
            rec["reasons"].append(A_PROJ)
            return rec
        spread = max(spread, math.hypot(m[0] - xy[0], m[1] - xy[1]))
    # rounded UP to the reported precision: an uncertainty is never shown smaller than it is
    unc = round(math.ceil(spread / PRECISION_M - 1e-9) * PRECISION_M, 2)
    unc = max(unc, PRECISION_M)
    half = "FAR" if xy[1] < COURT_LENGTH_M / 2.0 else "NEAR"
    flags = []
    if hitter_side in ("top", "bottom") and \
            (half == "FAR") == (hitter_side == "top"):
        # a flight from this hitter must cross the net: landing on its own half means a later
        # contact was missed (or a net fault). Either way it is not this contact's landing.
        rec.update({"half": half, "reasons": [A_OWN_HALF]})
        return rec
    if hitter_side not in ("top", "bottom"):
        flags.append("HITTER_SIDE_UNKNOWN")
    rec.update({"status": ESTIMATED,
                "court_xy_m": [round(xy[0], 2), round(xy[1], 2)],
                "court_xy_m_near_origin": [round(xy[0], 2),
                                           round(COURT_LENGTH_M - round(xy[1], 2), 2)],
                "half": half, "uncertainty_m": unc,
                "uncertainty_method": "DETECTION_AND_COURT_SPREAD_PROJECTED_THROUGH_THE_SHOT_COURT",
                "uncertainty_excludes": "SYSTEMATIC_COURT_CALIBRATION_ERROR",
                "sigma_px": round(sigma, 2), "detection_sigma_px": round(detection_sigma, 2),
                "court_spread_px": round(float(court_sigma_px), 2),
                "line_call": line_call(xy, unc, discipline), "flags": flags})
    return rec


def _final_contacts(result: Dict[str, Any], fps: float, cfg: Dict[str, Any]):
    """{contact frame: next contact frame or None} and which of them end a rally, with how that
    was decided: the rally records when there are any, else the contact gap."""
    frames = sorted({int(c["frame"]) for c in ((result.get("contact") or {}).get("events") or [])
                     if _n(c.get("frame"))})
    nxt = {f: (frames[i + 1] if i + 1 < len(frames) else None) for i, f in enumerate(frames)}
    rallies = (result.get("rally") or {}).get("rallies") or []
    final, source = set(), None
    seqs = [[int(s["frame"]) for s in (r.get("sequence") or []) if _n(s.get("frame"))]
            for r in rallies]
    seqs = [s for s in seqs if s]
    if seqs:
        source = "RALLY_RECORDS"
        final = {max(s) for s in seqs}
        in_rally = {f for s in seqs for f in s}
        # a contact no rally holds: final when no next contact follows soon
        gap = float(cfg["rally_end_gap_s"]) * fps
        final |= {f for f in frames if f not in in_rally and (nxt[f] is None or nxt[f] - f > gap)}
    else:
        source = "CONTACT_GAP"
        gap = float(cfg["rally_end_gap_s"]) * fps
        final = {f for f in frames if nxt[f] is None or nxt[f] - f > gap}
    return frames, nxt, final, source


def layer(ctx, result: Dict[str, Any], cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The additive block for one analysis (production_layers.Context, read-only)."""
    cfg = {**DEFAULT_CONFIG, **(cfg or {})}
    wh = (ctx.frame_geometry or {}).get("frame_wh")
    fps = float(ctx.fps or 30.0)
    discipline = ((result.get("discipline") or {}).get("state")
                  if isinstance(result.get("discipline"), dict) else None)
    sides = {int(c["frame"]): c.get("side") for c in ctx.contacts if _n(c.get("frame"))}
    frames, nxt, final, source = _final_contacts(result, fps, cfg)
    records = []
    for f in frames:
        if f not in final:
            records.append({"schema": SCHEMA, "contact_frame": f, "status": NOT_APPLICABLE,
                            "reasons": [N_NEXT], "next_contact_frame": nxt[f]})
            continue
        if not ctx.scored(f):
            records.append({"schema": SCHEMA, "contact_frame": f, "status": NOT_APPLICABLE,
                            "reasons": ["NOT_IN_SCORED_INTERVAL"]})
            continue
        limit = f + int(round(float(cfg["max_search_s"]) * fps))
        if nxt[f] is not None:
            limit = min(limit, nxt[f] - 1)
        run = ctx.run_for(f)
        court = ctx.court_for(run)
        rec = estimate(f, limit, ctx.traj, ctx.idx, court, wh, discipline, sides.get(f),
                       ctx.by_frame, cfg, court_spread_px(ctx.by_frame, run, court, wh),
                       HA.court_placement(ctx.by_frame, run, court))
        rec["rally_end_source"] = source
        records.append(rec)
    counts = collections.Counter(r["status"] for r in records)
    reasons = collections.Counter(x for r in records if r["status"] == ABSTAINED
                                  for x in r["reasons"])
    return {"available": True, "state": "OK", "schema": SCHEMA, "config": cfg,
            "records": records,
            "summary": {"contacts": len(frames), "final_flights": len(final),
                        "rally_end_source": source, "by_status": dict(counts),
                        "abstention_reasons": dict(reasons.most_common())},
            "metrics": {"landing_error_m": "NOT_MEASURED",
                        "why": ("no landing ground truth eligible for evaluation exists for this "
                                "project's footage (rights gate: no video cleared for "
                                "`evaluation`)")},
            "changes": "NONE: contact, stroke, rally, events and identity are untouched",
            "label": "UNVERIFIED"}
