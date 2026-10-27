"""
Doubles player attribution: which TRACK hit each contact candidate - or an explicit UNKNOWN.

A SEPARATE LAYER, AFTER CONTACT GENERATION
    It reads a contact candidate (frame, the served detector's side), the live-RF-DETR shuttle
    trajectory, the per-player evidence windows and the camera shot's validated court. It writes
    its own record. It never edits the contact, never edits `player_id`, and never touches the
    persistent or team identity: a track id here is a tracker number inside one run.

THE RULE (declared before any data was scored; untuned; uncalibrated)
    1. evidence at the contact: an OBSERVED shuttle (never an interpolated point) within
       +-`shuttle_reach_frames`, and for each plausible player a visible wrist in the SAME
       frame as one of those observations;
    2. reach = wrist-to-shuttle distance / the player's box height (scale-free across zoom);
       a player is eligible only within `max_reach_ratio`. 0.6 = the racket-to-height ratio
       (0.68 m / ~1.75 m ~= 0.39) with a 1.5x allowance for lunges and loose boxes;
    3. with a validated court for the shot, only players on the contact's half are eligible,
       and a nearer wrist on the other half is a SIDE_CONFLICT, not a quiet override;
    4. the nearest eligible player must beat the runner-up by `min_margin_ratio` box heights;
    5. the chosen player must not overlap another plausible player within +-2 frames;
    6. the tracker must not be COLD at the contact;
    7. movement: the chosen player needs a visible wrist moving in the window (`wrist_motion`,
       -`motion_before_frames`..+`motion_after_frames`, px/s on the timeline), and no other
       ELIGIBLE player may be swinging faster - otherwise NO_WRIST_MOTION_EVIDENCE /
       MOTION_EVIDENCE_CONFLICT. Agreement only: motion never picks a player on its own.
    Any failure is UNKNOWN with every reason that applied. Racket evidence is EXCLUDED: the
    racket layer is not validated (a racket-head false positive scores a perfect 1.0).

METRICS (`metrics`): three numbers that are never merged
    contact precision / recall (timing only), attribution accuracy on matched reference contacts
    whose hitter is known, and KNOWN-PLAYER COVERAGE. Accuracy is also given with UNKNOWN counted
    as wrong, so a layer that says UNKNOWN to everything cannot look accurate.
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Any, Dict, List, Optional, Sequence

from src.contact_events import player_evidence as PE
from src.contact_events import shuttle_trajectory as ST

ATTRIBUTION_SCHEMA = "doubles_contact_attribution/1"
LAYER_VERSION = "doubles_attribution_layer/1"
TRACK = "TRACK"
UNKNOWN = "UNKNOWN"

U_NO_SHUTTLE = "NO_OBSERVED_SHUTTLE_NEAR_CONTACT"
U_NO_PLAYERS = "NO_PLAUSIBLE_PLAYER_IN_WINDOW"
U_NO_WRIST = "NO_WRIST_AT_SHUTTLE_FRAMES"
U_NO_REACH = "NO_PLAYER_WITHIN_REACH"
U_SIDE = "SIDE_CONFLICT"
U_AMBIGUOUS = "AMBIGUOUS_NEAREST_PLAYERS"
U_OVERLAP = "OCCLUSION_OR_OVERLAP_AT_CONTACT"
U_COLD = "TRACKER_COLD"
U_OUTSIDE = "CONTACT_OUTSIDE_A_CONTIGUOUS_RUN"
U_NO_MOTION = "NO_WRIST_MOTION_EVIDENCE"
U_MOTION_CONFLICT = "MOTION_EVIDENCE_CONFLICT"
UNKNOWN_REASONS = (U_NO_SHUTTLE, U_NO_PLAYERS, U_NO_WRIST, U_NO_REACH, U_SIDE, U_AMBIGUOUS,
                   U_OVERLAP, U_COLD, U_OUTSIDE, U_NO_MOTION, U_MOTION_CONFLICT)

DEFAULT_CONFIG: Dict[str, Any] = {
    "layer_version": LAYER_VERSION,
    "shuttle_reach_frames": 2,
    "overlap_reach_frames": 2,
    "max_reach_ratio": 0.6,
    "min_margin_ratio": 0.15,
    "refuse_when_cold": True,
    # NOT DISTANCE ALONE (2026-10-11): the chosen player must also show measurable wrist motion
    # in [-motion_before, +motion_after] frames of the contact, and no other eligible player may
    # show faster wrist motion there. Declared, untuned; motion is compared, never thresholded.
    "require_motion_agreement": True,
    "motion_before_frames": 5,
    "motion_after_frames": 2,
    "racket_evidence": "EXCLUDED_NOT_VALIDATED",
}


def config_fingerprint(cfg: Dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest()[:16]


def video_ref(video_id: Any) -> str:
    """A pseudonymous video reference: a stored video_id can be a file name."""
    return "vid_" + hashlib.sha256(str(video_id).encode("utf-8")).hexdigest()[:12]


def candidate_event_id(video_id: Any, frame: int) -> str:
    return "ce_" + hashlib.sha256(f"{video_ref(video_id)}|{int(frame)}|{LAYER_VERSION}"
                                  .encode()).hexdigest()[:16]


def _half(court_xy) -> Optional[str]:
    if court_xy is None:
        return None
    return "top" if court_xy[1] < 0.5 else "bottom"


def wrist_motion(series: Sequence[Dict[str, Any]], frame: int, before: int, after: int,
                 times: Optional[Dict[int, Optional[float]]] = None) -> Optional[float]:
    """Peak wrist speed around a contact, from VISIBLE keypoints only (px/s with a timeline,
    else px/frame). None when no wrist is visible in two observations of the window."""
    obs = sorted((o for o in series if frame - before <= o["frame"] <= frame + after),
                 key=lambda o: o["frame"])
    best = None
    for wname in ("left_wrist", "right_wrist"):
        pts = [(o["frame"], o["keypoints"].get(wname)) for o in obs
               if o["keypoints"].get(wname) is not None]
        for (fa, a), (fb, b) in zip(pts, pts[1:]):
            d = math.hypot(b["x"] - a["x"], b["y"] - a["y"])
            ta, tb = (times or {}).get(fa), (times or {}).get(fb)
            dt = (tb - ta) if (ta is not None and tb is not None and tb > ta) else None
            v = d / dt if dt else d / max(1, fb - fa)
            best = v if best is None else max(best, v)
    return best


def attribute(contact: Dict[str, Any], traj: Dict[str, Any], win: Dict[str, Any],
              tracker: Dict[str, Any], court_available: bool, video_id: Any,
              versions: Dict[str, Any], cfg: Optional[Dict[str, Any]] = None,
              idx: Optional[Dict[int, Dict]] = None,
              times: Optional[Dict[int, Optional[float]]] = None) -> Dict[str, Any]:
    """One typed attribution record for one contact candidate."""
    cfg = {**DEFAULT_CONFIG, **(cfg or {})}
    frame = int(contact["frame"])
    idx = idx if idx is not None else ST.index(traj)
    reasons: List[str] = []
    missing: List[str] = []
    if not court_available:
        missing.append("NO_VALID_COURT_FOR_SHOT: side evidence unavailable")
    missing.append("RACKET_EVIDENCE_EXCLUDED_NOT_VALIDATED")
    pt = ST.point(traj, frame, idx)
    if pt["status"] == ST.OUT_OF_RANGE:
        reasons.append(U_OUTSIDE)
    shuttle = ST.observed_near(traj, frame, cfg["shuttle_reach_frames"], idx)
    if not shuttle:
        reasons.append(U_NO_SHUTTLE)
    if not win["players"]:
        reasons.append(U_NO_PLAYERS)
    side = contact.get("side") if contact.get("side") in ("top", "bottom") else None
    considered = []
    for p in win["players"]:
        by_f = {o["frame"]: o for o in p["series"]}
        best = None
        for s in shuttle:
            o = by_f.get(s["frame"])
            if o is None or not o["bbox"]:
                continue
            h = o["bbox"][3] - o["bbox"][1]
            for wname in ("left_wrist", "right_wrist"):
                kp = o["keypoints"].get(wname)
                if kp is None or h <= 0:
                    continue
                d = math.hypot(kp["x"] - s["x"], kp["y"] - s["y"])
                cand = (d / h, d, s["frame"], wname)
                if best is None or cand < best:
                    best = cand
        at = by_f.get(frame) or (min(by_f.values(), key=lambda o: abs(o["frame"] - frame))
                                 if by_f else None)
        half = _half(at["court_xy"]) if (at and court_available) else None
        motion = wrist_motion(p["series"], frame, cfg["motion_before_frames"],
                              cfg["motion_after_frames"], times)
        row = {"track_id": p["track_id"], "reach_ratio": None, "distance_px": None,
               "wrist_motion": None if motion is None else round(motion, 2),
               "wrist_motion_unit": "px_per_s" if times else "px_per_frame",
               "evidence_frame": None, "wrist": None, "court_half": half,
               "continuity": p["continuity"], "flags": list(p["flags"]), "eligible": False,
               "why_not": None}
        if best is None:
            row["why_not"] = U_NO_WRIST
        else:
            row.update({"reach_ratio": round(best[0], 4), "distance_px": round(best[1], 2),
                        "evidence_frame": best[2], "wrist": best[3]})
            if best[0] > cfg["max_reach_ratio"]:
                row["why_not"] = "BEYOND_REACH"
            elif side and court_available and half is not None and half != side:
                row["why_not"] = "OTHER_HALF"
            else:
                row["eligible"] = True
        considered.append(row)
    eligible = sorted((r for r in considered if r["eligible"]),
                      key=lambda r: (r["reach_ratio"], r["track_id"]))
    measured = [r for r in considered if r["reach_ratio"] is not None]
    if shuttle and win["players"] and not measured:
        reasons.append(U_NO_WRIST)
    if measured and not eligible:
        reasons.append(U_NO_REACH)
    nearest = min(measured, key=lambda r: (r["reach_ratio"], r["track_id"])) if measured else None
    if (nearest is not None and side and court_available and nearest["why_not"] == "OTHER_HALF"):
        reasons.append(U_SIDE)
    margin = None
    if len(eligible) >= 2:
        margin = round(eligible[1]["reach_ratio"] - eligible[0]["reach_ratio"], 4)
        if margin < cfg["min_margin_ratio"]:
            reasons.append(U_AMBIGUOUS)
    chosen = eligible[0] if eligible else None
    if chosen is not None and cfg["require_motion_agreement"]:
        if chosen["wrist_motion"] is None:
            reasons.append(U_NO_MOTION)
        elif any(r["wrist_motion"] is not None and r["wrist_motion"] > chosen["wrist_motion"]
                 for r in eligible[1:]):
            reasons.append(U_MOTION_CONFLICT)
    if chosen is not None:
        mine = {o["frame"]: o["bbox"] for p in win["players"] if p["track_id"] ==
                chosen["track_id"] for o in p["series"]}
        reach = cfg["overlap_reach_frames"]
        for p in win["players"]:
            if p["track_id"] == chosen["track_id"]:
                continue
            for o in p["series"]:
                if abs(o["frame"] - frame) <= reach and PE._iou(mine.get(o["frame"]),
                                                                o["bbox"]) > 0.0:
                    reasons.append(U_OVERLAP)
                    break
            if U_OVERLAP in reasons:
                break
    if cfg["refuse_when_cold"] and tracker.get("state") == PE.COLD:
        reasons.append(U_COLD)
    reasons = list(dict.fromkeys(reasons))
    attributed = not reasons and chosen is not None
    conf = (round(max(0.0, min(1.0, 1.0 - chosen["reach_ratio"] / cfg["max_reach_ratio"])), 4)
            if attributed else None)
    if not attributed:
        uncertainty = "UNRESOLVED"
    elif margin is None or margin >= 2 * cfg["min_margin_ratio"]:
        uncertainty = "MARGIN_CLEAR"
    else:
        uncertainty = "MARGIN_NARROW"
    return {
        "schema": ATTRIBUTION_SCHEMA,
        "candidate_event_id": contact.get("candidate_event_id")
        or candidate_event_id(video_id, frame),
        "frame": frame, "timestamp_s": pt.get("t") if pt["status"] != ST.OUT_OF_RANGE
        else contact.get("timestamp_seconds"),
        "attribution": TRACK if attributed else UNKNOWN,
        "track_id": chosen["track_id"] if attributed else None,
        "confidence": {"value": conf, "kind": "UNCALIBRATED_RULE_SCORE", "calibrated": False},
        "uncertainty_status": uncertainty, "margin_ratio": margin,
        "unknown_reasons": reasons, "missing_evidence": missing,
        "evidence_refs": {"observed_shuttle_frames": [s["frame"] for s in shuttle],
                          "shuttle_status_at_contact": pt["status"],
                          "players_considered": considered},
        "court": {"available": bool(court_available), "shot_id": pt.get("shot_id")},
        "tracker_state": tracker,
        "contact_side_from_served_model": side,
        "identity_untouched": True,
        "versions": {**versions, "attribution_layer": LAYER_VERSION,
                     "attribution_config": config_fingerprint(cfg)},
    }


# ------------------------------------------------------------------ metrics
def metrics(predicted: Sequence[Dict[str, Any]], reference: Sequence[Dict[str, Any]],
            tol_frames: int) -> Dict[str, Any]:
    """
    predicted: [{"frame", "attribution": TRACK|UNKNOWN, "track_id"}]
    reference: [{"frame", "track_id": int or None (hitter unknown in the reference)}]
    Three SEPARATE results; none is a blend of another.
    """
    from src.contact_events.evaluation import match
    pf = [int(p["frame"]) for p in predicted]
    tf = [int(r["frame"]) for r in reference]
    m = match(tf, pf, tol_frames)
    contact = {k: m[k] for k in ("tolerance_frames", "truth", "predicted", "tp", "fp", "fn",
                                 "precision", "recall", "f1")}
    with_ref = known = correct = 0
    for pair in m["matches"]:
        ref = reference[pair["truth_index"]]
        pred = predicted[pair["predicted_index"]]
        if ref.get("track_id") is None:
            continue
        with_ref += 1
        if pred.get("attribution") == TRACK:
            known += 1
            correct += int(pred.get("track_id") == ref["track_id"])
    return {
        "contact_detection": contact,
        "attribution": {
            "matched_reference_contacts_with_known_hitter": with_ref,
            "attributed_to_a_track": known,
            "correct": correct,
            "accuracy_on_attributed": round(correct / known, 4) if known else None,
            "accuracy_unknown_counted_wrong": round(correct / with_ref, 4) if with_ref else None,
        },
        "known_player_coverage": round(known / with_ref, 4) if with_ref else None,
        "coverage_note": ("accuracy_on_attributed must be read with known_player_coverage: "
                          "a layer that says UNKNOWN to most contacts is not a success"),
    }
