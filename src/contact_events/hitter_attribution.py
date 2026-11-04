"""
Side-first hitter attribution: which TRACK hit each contact - or UNKNOWN, with every reason.
(`side_first_hitter_attribution/1`; additive, behind its own switch, see trajectory_layers.py)

WHY SIDE FIRST (the COURTSIDE lesson, jayclim/BadmintonAI @5c356f05, MIT, src/badminton/doubles/
strokes.py)
    At contact the shuttle is AIRBORNE, so its image point projects up-frame toward the far court.
    A nearest-wrist rule is therefore biased toward the far player: COURTSIDE measured ~37 %
    net-crossing alternation with it on real rallies and abandoned it. The physics gives the side
    directly instead: with the camera behind a baseline (the orientation every project court check
    already requires), a NEAR contact is a local MAXIMUM of the shuttle's image-y and a FAR contact
    a local MINIMUM. No homography is involved, so a broken court cannot flip that evidence.
    Within a side the choice can then never cross the net: the worst case is a partner swap, which
    this rule refuses rather than risks.

THE RULE (declared before any data was scored; untuned; uncalibrated)
    1. SIDE. Trajectory evidence: OBSERVED shuttle points only (never interpolated or predicted)
       within +-`extremum_half_window` frames of the contact, in the contact's segment; the
       extremum must lie within `extremum_tolerance_frames` of the contact frame, with at least
       `min_points_each_side` points on each side of it and a prominence of
       max(`min_prominence_px`, `min_prominence_frac` x frame height). Detector evidence: the
       served contact detector's own `side`. The side is decided ONLY when the trajectory
       resolves it AND the detector's side agrees. Different -> SIDE_EVIDENCE_CONFLICT; no
       trajectory side -> SIDE_UNRESOLVED; no detector side -> DETECTOR_SIDE_UNAVAILABLE. Neither
       source alone decides (/2: /1 fell back to either one alone, the detector's side as
       DETECTOR_ONLY - a fallback that skipped the trajectory check, so it was removed).
    2. COURT. A player's half comes ONLY from the camera shot's validated court (court_policy's
       per-shot plan), never production's first-valid court. No court for the shot ->
       COURT_UNAVAILABLE_FOR_SHOT. A player within `net_margin` of the net is on neither half and
       blocks a decision on the side it might be on.
    3. CANDIDATES. Players present at the contact frame (+-1) on the decided side. A plausible
       player of the window who is MISSING at the contact and was last seen on that side may be
       the occluded hitter -> CANDIDATE_TRACK_MISSING_AT_CONTACT. A present player with no court
       position cannot be excluded -> PLAYER_POSITION_UNAVAILABLE.
    4. CHOICE. One candidate -> that track (no wrist needed). Two (doubles partners) -> each must
       show a visible wrist in a frame with an OBSERVED shuttle within +-`shuttle_reach_frames`
       (the hidden-wrist trap: a partner without wrist evidence can never be ruled out); reach =
       wrist-to-shuttle distance / box height must be <= `max_reach_ratio` for the nearer, which
       must beat the other by `min_margin_ratio`; partners whose boxes overlap within
       +-`overlap_frames` are refused. More than two -> MORE_THAN_TWO_CANDIDATES_ON_SIDE.
    5. TRACK. The chosen track must have continuity >= `min_continuity` in the evidence window,
       and the tracker must not be COLD.
    Any failure -> UNKNOWN with every reason that applied. A track id is a tracker number inside
    one run, NOT a person: this layer never reads or writes identity, the contact, the stroke or
    the events. `confidence` is an uncalibrated evidence strength (the weakest of side, choice and
    track strength), not a probability. Accuracy is NOT_MEASURED: no hitter ground truth eligible
    for evaluation exists for this project's footage.

COURT PLACEMENT (/3)
    A court can pass every shape check and still sit in the wrong place. Players stand on the
    floor, so `court_placement` projects their feet through the shot's court: too many feet off the
    court and its run-off, or a whole half that nobody ever stands in, means this court cannot be
    where the players are -> COURT_PLACEMENT_IMPLAUSIBLE, and the layers abstain. It catches large
    displacements only: a small one leaves everyone in bounds and no record can reveal it.

THE RECORD (/3)
    `event_id`, `attribution` + `track_id` or UNKNOWN, `confidence`, `evidence_used`,
    `abstention_reason` (the first of `reasons`), and `court`: whether a court was validated, its
    `orientation` (OK or the shape checks' rejections, such as FLIPPED or MIRRORED) and its placement.
"""
from __future__ import annotations

import collections
import math
from typing import Any, Dict, List, Optional, Sequence

from src.contact_events import player_evidence as PE
from src.contact_events import shuttle_trajectory as ST

SCHEMA = "side_first_hitter_attribution/3"
TRACK = "TRACK"
PLACEMENT_NOT_CHECKED = "NOT_CHECKED"
PLACEMENT_PLAUSIBLE = "PLAUSIBLE"
PLACEMENT_IMPLAUSIBLE = "IMPLAUSIBLE"
UNKNOWN = "UNKNOWN"
TOP, BOTTOM, NET = "top", "bottom", "NET"

U_COURT = "COURT_UNAVAILABLE_FOR_SHOT"
U_PLACEMENT = "COURT_PLACEMENT_IMPLAUSIBLE"
U_SIDE_UNRESOLVED = "SIDE_UNRESOLVED"
U_SIDE_CONFLICT = "SIDE_EVIDENCE_CONFLICT"
U_NO_DETECTOR_SIDE = "DETECTOR_SIDE_UNAVAILABLE"
U_COLD = "TRACKER_COLD"
U_NO_PLAYERS = "NO_PLAUSIBLE_PLAYER_IN_WINDOW"
U_NO_CANDIDATE = "NO_CANDIDATE_ON_SIDE"
U_NET = "PLAYER_AT_THE_NET_LINE"
U_MISSING = "CANDIDATE_TRACK_MISSING_AT_CONTACT"
U_UNPLACEABLE = "PLAYER_POSITION_UNAVAILABLE"
U_CAPACITY = "MORE_THAN_TWO_CANDIDATES_ON_SIDE"
U_OVERLAP = "SAME_SIDE_OVERLAP_AT_CONTACT"
U_PARTNER_WRIST = "PARTNER_WRIST_EVIDENCE_MISSING"
U_PARTNER_REACH = "NO_PARTNER_WITHIN_REACH"
U_PARTNER_MARGIN = "PARTNERS_TOO_CLOSE_TO_SEPARATE"
U_DISCONTINUOUS = "TRACK_DISCONTINUOUS_IN_WINDOW"
REASONS = (U_COURT, U_PLACEMENT, U_SIDE_UNRESOLVED, U_SIDE_CONFLICT, U_NO_DETECTOR_SIDE, U_COLD,
           U_NO_PLAYERS, U_NO_CANDIDATE,
           U_NET, U_MISSING, U_UNPLACEABLE, U_CAPACITY, U_OVERLAP, U_PARTNER_WRIST,
           U_PARTNER_REACH, U_PARTNER_MARGIN, U_DISCONTINUOUS)

# trajectory side statuses
T_RESOLVED = "RESOLVED"
T_NO_POINT = "CONTACT_FRAME_OUTSIDE_TRAJECTORY"
T_TOO_FEW = "TOO_FEW_OBSERVED_POINTS"
T_NOT_AT_CONTACT = "EXTREMUM_NOT_AT_CONTACT"
T_FLAT = "NO_PROMINENT_EXTREMUM"
T_AMBIGUOUS = "BOTH_EXTREMA_PROMINENT"

DEFAULT_CONFIG: Dict[str, Any] = {
    # court placement, in court widths / lengths: about 1.2 m beside the court and 1.3 m behind it
    "placement_run_off_x": 0.2, "placement_run_off_y": 0.1, "placement_sample_every": 5,
    "placement_min_feet": 20, "placement_max_off_share": 0.34, "placement_min_half_share": 0.1,
    "extremum_half_window": 6,
    "extremum_tolerance_frames": 2,
    "min_points_each_side": 2,
    "min_prominence_px": 8.0,
    "min_prominence_frac": 0.015,
    "net_margin": 0.03,
    "shuttle_reach_frames": 2,
    "max_reach_ratio": 0.6,
    "min_margin_ratio": 0.15,
    "overlap_frames": 2,
    "overlap_iou": 0.05,
    "min_continuity": 0.5,
    "refuse_when_cold": True,
}


def _n(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def trajectory_side(traj: Dict[str, Any], idx: Dict[int, Dict[str, Any]], frame: int,
                    cfg: Dict[str, Any], frame_h: Optional[float]) -> Dict[str, Any]:
    """The contact's side from the shuttle's image-y extremum (OBSERVED points only)."""
    min_prom = float(cfg["min_prominence_px"])
    if _n(frame_h):
        min_prom = max(min_prom, float(cfg["min_prominence_frac"]) * float(frame_h))
    out = {"status": None, "side": None, "prominence_px": None, "extremum_frame": None,
           "points_before": 0, "points_after": 0, "min_prominence_px": round(min_prom, 2)}
    if idx.get(frame) is None:
        out["status"] = T_NO_POINT
        return out
    pts = ST.observed_near(traj, frame, int(cfg["extremum_half_window"]), idx)
    out["points_before"] = sum(1 for p in pts if p["frame"] < frame)
    out["points_after"] = sum(1 for p in pts if p["frame"] > frame)
    k = int(cfg["min_points_each_side"])
    if len(pts) < 2 * k + 1 or out["points_before"] < k or out["points_after"] < k:
        out["status"] = T_TOO_FEW
        return out
    found = []
    for side, sign in ((BOTTOM, 1.0), (TOP, -1.0)):
        # the extremum; among equal values, the point nearest the contact frame
        ext = max(pts, key=lambda p: (sign * p["y"], -abs(p["frame"] - frame)))
        pre = [p["y"] for p in pts if p["frame"] < ext["frame"]]
        post = [p["y"] for p in pts if p["frame"] > ext["frame"]]
        if len(pre) < k or len(post) < k:
            continue
        if sign > 0:
            prom = ext["y"] - max(min(pre), min(post))
        else:
            prom = min(max(pre), max(post)) - ext["y"]
        found.append((side, ext, prom))
    strong = [(s, e, p) for s, e, p in found if p >= min_prom]
    near_contact = [(s, e, p) for s, e, p in strong
                    if abs(e["frame"] - frame) <= int(cfg["extremum_tolerance_frames"])]
    if len(near_contact) == 1:
        side, ext, prom = near_contact[0]
        out.update({"status": T_RESOLVED, "side": side, "prominence_px": round(prom, 2),
                    "extremum_frame": ext["frame"]})
    elif len(near_contact) == 2:
        out["status"] = T_AMBIGUOUS
    elif strong:
        best = max(strong, key=lambda t: t[2])
        out.update({"status": T_NOT_AT_CONTACT, "extremum_frame": best[1]["frame"],
                    "prominence_px": round(best[2], 2)})
    else:
        out["status"] = T_FLAT
        if found:
            out["prominence_px"] = round(max(p for _, _, p in found), 2)
    return out


def _obs_at(series: Sequence[Dict[str, Any]], frame: int) -> Optional[Dict[str, Any]]:
    best = None
    for o in series:
        d = abs(o["frame"] - frame)
        if d <= 1 and (best is None or d < abs(best["frame"] - frame)):
            best = o
    return best


def _half(court_xy, net_y: float, margin: float) -> Optional[str]:
    if not court_xy or not all(_n(v) for v in court_xy):
        return None
    y = court_xy[1]
    if y < net_y - margin:
        return TOP
    if y > net_y + margin:
        return BOTTOM
    return NET


def _wrist_reach(player: Dict[str, Any], traj_idx: Dict[int, Dict[str, Any]], frame: int,
                 reach_frames: int) -> Optional[float]:
    """Smallest wrist-to-shuttle distance / box height over frames with an OBSERVED shuttle."""
    best = None
    for o in player["series"]:
        if abs(o["frame"] - frame) > reach_frames:
            continue
        sp = traj_idx.get(o["frame"])
        if sp is None or sp.get("status") != ST.OBSERVED or not o.get("bbox"):
            continue
        h = o["bbox"][3] - o["bbox"][1]
        if not _n(h) or h <= 0:
            continue
        for name in ("left_wrist", "right_wrist"):
            kp = (o.get("keypoints") or {}).get(name)
            if kp is None:
                continue
            r = math.hypot(kp["x"] - sp["x"], kp["y"] - sp["y"]) / h
            best = r if best is None or r < best else best
    return best


def _feet(row: Dict[str, Any]) -> Optional[Sequence[float]]:
    xy = row.get("foot_image_xy")
    if isinstance(xy, (list, tuple)) and len(xy) == 2 and all(_n(v) for v in xy):
        return xy
    bb = row.get("bbox")
    if isinstance(bb, (list, tuple)) and len(bb) == 4 and all(_n(v) for v in bb):
        return ((bb[0] + bb[2]) / 2.0, bb[3])
    return None


def court_placement(by_frame: Dict[int, dict], run: Optional[Dict[str, Any]], court,
                    cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Could this shot's court be where the players are standing? From measured boxes only."""
    cfg = {**DEFAULT_CONFIG, **(cfg or {})}
    out: Dict[str, Any] = {"status": PLACEMENT_NOT_CHECKED, "feet": 0, "off_court_share": None,
                           "halves_occupied": None, "reasons": []}
    if court is None or not run:
        return out
    mx, my = float(cfg["placement_run_off_x"]), float(cfg["placement_run_off_y"])
    feet = off = 0
    far = near = 0
    frames = [r.get("frame_index") for r in run.get("records") or []
              if isinstance(r.get("frame_index"), int)]
    for f in frames[::max(1, int(cfg["placement_sample_every"]))]:
        for row in (by_frame.get(f) or {}).get("players") or []:
            if not isinstance(row, dict) or row.get("provenance") == "predicted":
                continue
            xy = _feet(row)
            if xy is None:
                continue
            cx, cy = court.to_court(float(xy[0]), float(xy[1]))
            if not (_n(cx) and _n(cy)):
                continue
            feet += 1
            off += not (-mx <= cx <= 1.0 + mx and -my <= cy <= 1.0 + my)
            far += cy < float(getattr(court, "net_y", 0.5))
            near += cy >= float(getattr(court, "net_y", 0.5))
    out["feet"] = feet
    if feet < int(cfg["placement_min_feet"]):
        out["reasons"].append("TOO_FEW_MEASURED_FEET")
        return out
    share = off / float(feet)
    least = min(far, near) / float(feet)
    out.update({"off_court_share": round(share, 4), "smaller_half_share": round(least, 4),
                "status": PLACEMENT_PLAUSIBLE})
    if share > float(cfg["placement_max_off_share"]):
        out["reasons"].append("PLAYERS_STAND_OFF_THIS_COURT")
    if least < float(cfg["placement_min_half_share"]):
        out["reasons"].append("ONE_HALF_IS_NEVER_OCCUPIED")
    if out["reasons"]:
        out["status"] = PLACEMENT_IMPLAUSIBLE
    return out


def _overlap(a: Dict[str, Any], b: Dict[str, Any], frame: int, frames: int, iou: float) -> bool:
    bb = {o["frame"]: o.get("bbox") for o in b["series"]}
    for o in a["series"]:
        if abs(o["frame"] - frame) <= frames and PE._iou(o.get("bbox"), bb.get(o["frame"])) > iou:
            return True
    return False


def _evidence_used(decided_by: Optional[str], court, placement: Optional[Dict[str, Any]],
                   selection: Dict[str, Any], chosen) -> List[str]:
    """What this record actually rested on: named so a reader can see it, not inferred later."""
    used = []
    if decided_by == "TRAJECTORY_AND_DETECTOR":
        used += ["OBSERVED_SHUTTLE_EXTREMUM", "DETECTOR_SIDE"]
    if court is not None:
        used.append("VALIDATED_SHOT_COURT")
    if placement and placement.get("status") == PLACEMENT_PLAUSIBLE:
        used.append("PLAYERS_STAND_ON_THIS_COURT")
    if chosen is not None:
        used += ["PLAYER_COURT_POSITION", "STABLE_TRACK_ID", "TRACK_CONTINUITY"]
    if selection.get("method") == "NEAREST_WRIST_AMONG_PARTNERS" and "margin_ratio" in selection:
        used.append("WRIST_REACH_MARGIN_BETWEEN_PARTNERS")
    return used


def attribute(contact: Dict[str, Any], traj: Dict[str, Any], idx: Dict[int, Dict[str, Any]],
              win: Dict[str, Any], tracker: Dict[str, Any], court,
              cfg: Optional[Dict[str, Any]] = None, frame_h: Optional[float] = None,
              shot_id: Any = None, placement: Optional[Dict[str, Any]] = None,
              orientation: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """One contact's record. Pure: the same inputs give the same record."""
    cfg = {**DEFAULT_CONFIG, **(cfg or {})}
    frame = int(contact["frame"])
    reasons: List[str] = []
    flags: List[str] = []
    tside = trajectory_side(traj, idx, frame, cfg, frame_h)
    dside = contact.get("side") if contact.get("side") in (TOP, BOTTOM) else None
    side, decided_by, side_strength = None, None, None
    if tside["status"] == T_RESOLVED and dside is not None and tside["side"] != dside:
        reasons.append(U_SIDE_CONFLICT)
        decided_by = "CONFLICT"
    elif tside["status"] == T_RESOLVED and dside is not None:
        side, decided_by = tside["side"], "TRAJECTORY_AND_DETECTOR"
        side_strength = min(1.0, tside["prominence_px"] / (3.0 * tside["min_prominence_px"]))
    elif tside["status"] == T_RESOLVED:
        reasons.append(U_NO_DETECTOR_SIDE)            # nothing for the trajectory to agree with
    else:
        reasons.append(U_SIDE_UNRESOLVED)
    if court is None:
        reasons.append(U_COURT)
    if placement and placement.get("status") == PLACEMENT_IMPLAUSIBLE:
        reasons.append(U_PLACEMENT)
    if cfg["refuse_when_cold"] and tracker.get("state") == PE.COLD:
        reasons.append(U_COLD)

    net_y = float(getattr(court, "net_y", 0.5)) if court is not None else 0.5
    cands: List[Dict[str, Any]] = []
    for p in win.get("players") or []:
        at = _obs_at(p["series"], frame)
        if at is not None:
            half = _half(at.get("court_xy"), net_y, float(cfg["net_margin"]))
        else:
            last = min(p["series"], key=lambda o: abs(o["frame"] - frame)) if p["series"] else None
            half = _half(last.get("court_xy"), net_y, float(cfg["net_margin"])) if last else None
        cands.append({"track_id": p["track_id"], "present_at_contact": at is not None,
                      "half": half, "court_xy": at.get("court_xy") if at else None,
                      "continuity": p["continuity"], "flags": list(p.get("flags") or []),
                      "_p": p})
    chosen, selection = None, {"method": None}
    if court is not None and not win.get("players"):
        reasons.append(U_NO_PLAYERS)
    elif court is not None and side is not None:
        present = [c for c in cands if c["present_at_contact"]]
        if any(c["half"] is None for c in present):
            reasons.append(U_UNPLACEABLE)
        if any(c["half"] == NET for c in present):
            reasons.append(U_NET)
        if any(not c["present_at_contact"] and c["half"] in (side, NET, None) for c in cands):
            reasons.append(U_MISSING)
        on_side = [c for c in present if c["half"] == side]
        if not on_side:
            reasons.append(U_NO_CANDIDATE)
        elif len(on_side) == 1:
            chosen = on_side[0]
            selection = {"method": "ONLY_PLAYER_ON_SIDE", "strength": 1.0}
        elif len(on_side) == 2:
            a, b = on_side
            if _overlap(a["_p"], b["_p"], frame, int(cfg["overlap_frames"]),
                        float(cfg["overlap_iou"])):
                reasons.append(U_OVERLAP)
            ra = _wrist_reach(a["_p"], idx, frame, int(cfg["shuttle_reach_frames"]))
            rb = _wrist_reach(b["_p"], idx, frame, int(cfg["shuttle_reach_frames"]))
            a["reach_ratio"] = None if ra is None else round(ra, 4)
            b["reach_ratio"] = None if rb is None else round(rb, 4)
            selection = {"method": "NEAREST_WRIST_AMONG_PARTNERS"}
            if ra is None or rb is None:
                reasons.append(U_PARTNER_WRIST)
            else:
                (best, rbest), (_, rnext) = sorted(((a, ra), (b, rb)), key=lambda t: t[1])
                margin = rnext - rbest
                selection.update({"margin_ratio": round(margin, 4),
                                  "strength": min(1.0, margin /
                                                  (2.0 * float(cfg["min_margin_ratio"])))})
                if rbest > float(cfg["max_reach_ratio"]):
                    reasons.append(U_PARTNER_REACH)
                elif margin < float(cfg["min_margin_ratio"]):
                    reasons.append(U_PARTNER_MARGIN)
                else:
                    chosen = best
        else:
            reasons.append(U_CAPACITY)
    if chosen is not None and chosen["continuity"] < float(cfg["min_continuity"]):
        reasons.append(U_DISCONTINUOUS)
    if chosen is not None:
        others = set(chosen["_p"].get("overlaps_with") or [])
        if others and all(c["half"] not in (side, NET) for c in cands if c["track_id"] in others):
            flags.append("CROSS_SIDE_IMAGE_OVERLAP")
    reasons = [r for r in REASONS if r in set(reasons)]
    ok = not reasons and chosen is not None
    confidence = None
    if ok:
        confidence = round(min(side_strength, selection.get("strength", 1.0),
                               min(1.0, chosen["continuity"] / 0.8)), 3)
    return {
        "schema": SCHEMA, "event_id": contact.get("event_id") or "contact_%d" % frame,
        "frame": frame, "shot_id": shot_id,
        "attribution": TRACK if ok else UNKNOWN,
        "track_id": chosen["track_id"] if ok else None,
        "side": side,
        "side_evidence": {"trajectory": tside, "detector": dside, "decided_by": decided_by},
        "court": {"available": court is not None, "net_y": round(net_y, 4),
                  "orientation": (orientation or {}).get("orientation"),
                  "rejected_courts": (orientation or {}).get("rejected") or {},
                  "placement": placement},
        "evidence_used": _evidence_used(decided_by, court, placement, selection,
                                        chosen if ok else None),
        "abstention_reason": reasons[0] if reasons else None,
        "tracker": {k: tracker.get(k) for k in ("state", "reason")},
        "candidates": [{k: v for k, v in c.items() if k != "_p"} for c in cands],
        "selection": selection,
        "flags": flags,
        "reasons": reasons,
        "confidence": confidence,
        "confidence_meaning": "UNCALIBRATED_EVIDENCE_STRENGTH_NOT_A_PROBABILITY",
        "player_identity": None,
        "identity_note": "a track id is not a person; identity is the identity stage's, "
                         "never copied from a track id",
    }


def shot_orientation(plan: Optional[Dict[str, Any]], run: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """OK when the shot has a court that passed the shape checks; otherwise why not. The plan's
    `rejected` counts the frames each check threw out, FLIPPED and MIRRORED among them."""
    sid = run.get("shot_id") if run else None
    for shot in (plan or {}).get("shots") or []:
        if shot.get("shot_id") == sid:
            rejected = dict(shot.get("rejected") or {})
            ok = shot.get("status") == "COURT_AVAILABLE" and bool(shot.get("quad"))
            return {"orientation": "OK" if ok else
                    ("+".join(sorted(rejected)) or "NO_VALIDATED_COURT"), "rejected": rejected}
    return {"orientation": "NO_VALIDATED_COURT", "rejected": {}}


def layer(ctx, cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The additive block for one analysis (production_layers.Context, read-only)."""
    cfg = {**DEFAULT_CONFIG, **(cfg or {})}
    wh = (ctx.frame_geometry or {}).get("frame_wh")
    frame_h = float(wh[1]) if isinstance(wh, (list, tuple)) and len(wh) == 2 else None
    records, excluded = [], []
    for c in ctx.contacts:
        f = int(c["frame"])
        if not ctx.scored(f):
            excluded.append({"frame": f, "reason": "NOT_IN_SCORED_INTERVAL"})
            continue
        run = ctx.run_for(f)
        court = ctx.court_for(run)
        win = PE.window(ctx.by_frame, f, run, court)
        tracker = PE.tracker_state(f, run, ctx.fps, times=ctx.times)
        records.append(attribute(c, ctx.traj, ctx.idx, win, tracker, court, cfg, frame_h,
                                 run["shot_id"] if run else None,
                                 court_placement(ctx.by_frame, run, court, cfg),
                                 shot_orientation(ctx.plan, run)))
    n = len(records)
    known = sum(1 for r in records if r["attribution"] == TRACK)
    reasons = collections.Counter(x for r in records for x in r["reasons"])
    decided = collections.Counter(r["side_evidence"]["decided_by"] for r in records)
    return {"available": True, "state": "OK", "schema": SCHEMA, "config": cfg,
            "records": records, "excluded_not_scored": excluded,
            "summary": {"contacts": n, "attributed_to_a_track": known, "unknown": n - known,
                        "unknown_reasons": dict(reasons.most_common()),
                        "side_decided_by": dict(decided.most_common())},
            "metrics": {"attribution_accuracy": "NOT_MEASURED",
                        "why": ("no hitter ground truth eligible for evaluation exists for this "
                                "project's footage (rights gate: no video cleared for "
                                "`evaluation`)")},
            "changes": "NONE: contact, stroke, rally, events and identity are untouched",
            "label": "UNVERIFIED"}
