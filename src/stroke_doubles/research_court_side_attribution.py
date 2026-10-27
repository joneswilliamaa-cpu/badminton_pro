"""
Court-side-aware hitter attribution: a research CANDIDATE rule
(`court_side_attribution_candidate/1`). DIAGNOSTIC_ONLY. Nothing in production imports it, and
it never changes the production attribution (src/contact_events/doubles_attribution): it reads
that function's finished record and reports a SECOND, candidate answer beside it.

THE QUESTION
    doubles_attribution refuses a contact (OCCLUSION_OR_OVERLAP_AT_CONTACT) when any other
    player's box touches the chosen hitter's within 2 frames. In broadcast doubles the far pair's
    boxes often touch the near player's in the IMAGE while standing on the other side of the
    net. Does validated court geometry let some of those refusals be discounted?

THE CANDIDATE RULE: the candidate differs from the original ONLY when ALL of these hold
    1. the original is UNKNOWN and its ONLY reason is the overlap. Any other reason (no reach,
       ambiguous nearest players, wrist-motion conflict, missing wrist, cold tracker, no
       shuttle, outside a run) keeps the original answer;
    2. the contact's camera shot has a VALIDATED court (court_policy shot plan:
       COURT_AVAILABLE) with no quality flag;
    3. the chosen hitter and EVERY overlapping player have a MEASURED position (`detected` or
       `recovered`; never a Kalman `predicted` box) at every frame where their boxes touch,
       each finite, inside the court's extended bounds, and at least `side_margin` (unit-court
       lengths) from the net line;
    4. each player stays on one half across those frames, and every overlapping player is on
       the half OPPOSITE the hitter. One same-half overlapping player keeps the refusal;
    5. every overlapping player's WRIST was measured at the shuttle frames (doubles_attribution
       recorded its reach). An overlapping player with no visible wrist may be the real hitter,
       occluded: then the original's chosen wrist proves nothing. (Found by test 5: without
       this, hiding the true hitter's wrists made the candidate name the far player.);
    6. neither the hitter's track nor any overlapping track breaks (a box jump or a duplicated
       id) within 2 frames of the contact.
    Then the candidate names the hitter the original rule chose before refusing (the nearest
    eligible wrist), and records why it differs. Otherwise the candidate equals the original,
    with the reason.

WHAT IT IS NOT
    Not a production change, not a threshold change, and not evidence of accuracy. A higher
    candidate coverage says only that fewer contacts were refused; whether the names are right
    is NOT_EVALUATED, because no eligible hitter ground truth exists.

THE NET LINE
    The shot plan's courts carry no net annotation, so `net_y` is the unit court's midline
    (0.5). The margin keeps players standing near that line UNCERTAIN.
"""
from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional, Sequence

from src.stroke_doubles import research_features as RF

VERSION = "court_side_attribution_candidate/1"
LABEL = "DIAGNOSTIC_ONLY"
ACCURACY = "NOT_EVALUATED"

DEFAULT_CONFIG: Dict[str, Any] = {
    # declared, untuned: players nearer the net line than this (unit-court lengths; 0.05 is
    # about 0.67 m of a 13.4 m court) have an UNCERTAIN side
    "side_margin": 0.05,
    # a court the plan accepted from a minority of its valid frames is not trusted here
    "reject_court_quality_flags": True,
    # = player_evidence.IN_COURT_X / IN_COURT_Y: positions beyond these are not court positions
    "in_court_margin_x": 0.25,
    "in_court_margin_y": 0.30,
}

# categories of an anchor or contact (the experiment's breakdown)
CAT_ATTRIBUTED = "ORIGINAL_ATTRIBUTED"
CAT_OTHER = "OTHER_FAILURE_REASONS"
CAT_SAME = "SAME_SIDE_OVERLAP"
CAT_FAR = "FAR_SIDE_OVERLAP_VALIDATED_COURT"
CAT_UNCERTAIN = "SIDE_UNCERTAIN_OR_NO_VALID_COURT"
CATEGORIES = (CAT_ATTRIBUTED, CAT_OTHER, CAT_SAME, CAT_FAR, CAT_UNCERTAIN)

# outcomes: why the candidate equals or differs from the original
O_APPLIED = "FAR_SIDE_OVERLAP_DISCOUNTED"
O_ALREADY = "ORIGINAL_ALREADY_ATTRIBUTED"
O_OTHER = "OTHER_REFUSAL_REASONS_PRESENT"
O_NO_COURT = "NO_VALIDATED_COURT_FOR_SHOT"
O_QUALITY = "COURT_QUALITY_FLAGGED"
O_SAME = "SAME_SIDE_OVERLAP_KEPT"
O_UNCERTAIN = "SIDE_UNCERTAIN"
O_TRACK = "TRACK_DISCONTINUITY_NEAR_CONTACT"
O_PARTNER_WRIST = "OVERLAPPING_PLAYER_WRIST_NOT_VISIBLE"
O_NO_CHOSEN = "NO_ELIGIBLE_HITTER_OR_OVERLAP_PARTNER"

# position problems
P_ABSENT = "POSITION_ABSENT"
P_PREDICTED = "POSITION_PREDICTED"
P_NO_COURT_XY = "POSITION_NOT_ON_COURT"
P_OUTSIDE = "POSITION_OUTSIDE_COURT"
P_NEAR_NET = "NEAR_NET_MARGIN"
P_SIDE_CHANGES = "SIDE_CHANGES_ACROSS_FRAMES"

FAR, NEAR = "FAR", "NEAR"


def config_problems(cfg: Dict[str, Any]) -> List[str]:
    out = []
    for k, v in cfg.items():
        if k not in DEFAULT_CONFIG:
            out.append("UNKNOWN_SETTING:%s" % k)
        elif k == "reject_court_quality_flags":
            if not isinstance(v, bool):
                out.append("SETTING_NOT_A_BOOLEAN:%s" % k)
        elif not RF._num(v) or v < 0:
            out.append("SETTING_NOT_A_NON_NEGATIVE_NUMBER:%s" % k)
    return out


def _shot_entry(ctx, run) -> Optional[Dict[str, Any]]:
    if run is None:
        return None
    return next((s for s in ctx.plan["shots"] if s["shot_id"] == run["shot_id"]), None)


def side_of(series: Sequence[Dict[str, Any]], frames: Sequence[int], court,
            cfg: Dict[str, Any]) -> Dict[str, Any]:
    """One player's half over `frames`, from its own window observations. Any frame without a
    measured, finite, in-court position clear of the net line makes the side UNCERTAIN."""
    by_f = {o["frame"]: o for o in series}
    problems, halves, positions = [], set(), []
    net = float(court.net_y)
    for f in sorted(set(frames)):
        o = by_f.get(f)
        if o is None:
            problems.append("%s@%d" % (P_ABSENT, f))
            continue
        positions.append({"frame": f, "court_xy": o.get("court_xy"),
                          "provenance": o.get("provenance")})
        if o.get("provenance") not in RF.MEASURED_PROVENANCE:
            problems.append("%s@%d" % (P_PREDICTED, f))
            continue
        xy = o.get("court_xy")
        if not (isinstance(xy, (list, tuple)) and len(xy) == 2 and all(RF._num(v) for v in xy)):
            problems.append("%s@%d" % (P_NO_COURT_XY, f))
            continue
        x, y = float(xy[0]), float(xy[1])
        if not (-cfg["in_court_margin_x"] <= x <= 1 + cfg["in_court_margin_x"]
                and -cfg["in_court_margin_y"] <= y <= 1 + cfg["in_court_margin_y"]):
            problems.append("%s@%d" % (P_OUTSIDE, f))
            continue
        if abs(y - net) < cfg["side_margin"]:
            problems.append("%s@%d" % (P_NEAR_NET, f))
            continue
        halves.add(FAR if y < net else NEAR)
    if len(halves) > 1:
        problems.append(P_SIDE_CHANGES)
    side = halves.pop() if (len(halves) == 1 and not problems) else None
    return {"side": side, "problems": problems, "positions": positions}


def _overlap_frames(win: Dict[str, Any], chosen: int, frame: int, reach: int
                    ) -> Dict[int, List[int]]:
    """{partner track: [frames where its box touches the chosen player's]} - the
    doubles_attribution overlap test, reproduced to say WHO and WHEN."""
    from src.contact_events import player_evidence as PE
    mine = {o["frame"]: o["bbox"] for p in win["players"] if p["track_id"] == chosen
            for o in p["series"]}
    out: Dict[int, List[int]] = {}
    for p in win["players"]:
        if p["track_id"] == chosen:
            continue
        fs = [o["frame"] for o in p["series"] if abs(o["frame"] - frame) <= reach
              and PE._iou(mine.get(o["frame"]), o["bbox"]) > 0.0]
        if fs:
            out[p["track_id"]] = sorted(fs)
    return out


def evaluate(ctx, hit: Dict[str, Any], original: Dict[str, Any],
             cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The candidate beside the ORIGINAL attribution record (never modified)."""
    from src.contact_events import doubles_attribution as DA
    from src.contact_events import player_evidence as PE
    cfg = {**DEFAULT_CONFIG, **(cfg or {})}
    frozen = copy.deepcopy(original)
    f = int(hit["frame_index"])
    reasons = list(original.get("unknown_reasons") or [])
    known = original.get("attribution") == DA.TRACK
    rec: Dict[str, Any] = {
        "label": LABEL, "version": VERSION, "event_id": hit.get("event_id"), "frame": f,
        "original": {k: copy.deepcopy(original.get(k)) for k in (
            "attribution", "track_id", "unknown_reasons", "uncertainty_status", "confidence",
            "margin_ratio")},
        "candidate": None, "changed": False, "category": None, "outcome": None,
        "difference_reason": None, "provenance": {"config": dict(cfg)},
        "accuracy": ACCURACY}

    def finish(category, outcome, applied=False, chosen=None):
        rec["category"], rec["outcome"] = category, outcome
        if applied:
            rec["candidate"] = {"attribution": DA.TRACK, "track_id": chosen,
                                "unknown_reasons": [], "rule": VERSION,
                                "confidence": None}
            rec["changed"] = True
            rec["difference_reason"] = (
                "the original's only refusal was OCCLUSION_OR_OVERLAP_AT_CONTACT, and every "
                "overlapping player stands on the opposite half of a validated court")
        else:
            rec["candidate"] = {"attribution": original.get("attribution"),
                                "track_id": original.get("track_id"),
                                "unknown_reasons": reasons, "rule": VERSION,
                                "confidence": None}
        assert original == frozen, "the original attribution record was modified"
        return rec

    if known:
        return finish(CAT_ATTRIBUTED, O_ALREADY)
    if DA.U_OVERLAP not in reasons or len(set(reasons)) > 1:
        rec["provenance"]["other_reasons"] = [r for r in reasons if r != DA.U_OVERLAP]
        rec["provenance"]["overlap_among_reasons"] = DA.U_OVERLAP in reasons
        return finish(CAT_OTHER, O_OTHER)
    considered = (original.get("evidence_refs") or {}).get("players_considered") or []
    eligible = sorted((r for r in considered if r.get("eligible")),
                      key=lambda r: (r["reach_ratio"], r["track_id"]))
    run = ctx.run_for(f)
    court = ctx.court_for(run)
    shot = _shot_entry(ctx, run)
    rec["provenance"]["court"] = None if shot is None else {
        "shot_id": shot["shot_id"], "status": shot["status"],
        "quality_flags": list(shot.get("quality_flags") or []),
        "support_share": shot.get("support_share"), "plan_version": ctx.plan["plan_version"],
        "net_y": None if court is None else float(court.net_y),
        "net_y_source": None if court is None else
        ("UNIT_COURT_MIDLINE" if float(court.net_y) == 0.5 else "MEASURED")}
    if not eligible:
        return finish(CAT_UNCERTAIN, O_NO_CHOSEN)
    if court is None or shot is None or shot["status"] != "COURT_AVAILABLE":
        return finish(CAT_UNCERTAIN, O_NO_COURT)
    chosen = eligible[0]["track_id"]
    win = PE.window(ctx.by_frame, f, run, court)
    reach = DA.DEFAULT_CONFIG["overlap_reach_frames"]
    partners = _overlap_frames(win, chosen, f, reach)
    if not partners:
        return finish(CAT_UNCERTAIN, O_NO_CHOSEN)
    series = {p["track_id"]: p["series"] for p in win["players"]}
    all_frames = sorted({x for fs in partners.values() for x in fs} | {f})
    hitter_side = side_of(series.get(chosen, []), all_frames, court, cfg)
    rec["provenance"]["hitter"] = {"track_id": chosen, **hitter_side}
    rows = []
    for tid, fs in sorted(partners.items()):
        s = side_of(series.get(tid, []), fs, court, cfg)
        rows.append({"track_id": tid, "overlap_frames": fs, **s,
                     "relation": None if (s["side"] is None or hitter_side["side"] is None)
                     else ("SAME" if s["side"] == hitter_side["side"] else "OPPOSITE")})
    rec["provenance"]["partners"] = rows
    if any(r["relation"] == "SAME" for r in rows):
        return finish(CAT_SAME, O_SAME)
    if hitter_side["side"] is None or any(r["relation"] is None for r in rows):
        return finish(CAT_UNCERTAIN, O_UNCERTAIN)
    # every overlapping player is measured on the opposite half of a validated court
    if cfg["reject_court_quality_flags"] and shot.get("quality_flags"):
        return finish(CAT_FAR, O_QUALITY)
    reach = {r.get("track_id"): r.get("reach_ratio") for r in considered}
    no_wrist = [r["track_id"] for r in rows if reach.get(r["track_id"]) is None]
    rec["provenance"]["overlapping_players_without_wrist_evidence"] = no_wrist
    if no_wrist:
        return finish(CAT_FAR, O_PARTNER_WRIST)
    w = RF.window_bounds(ctx, f, RF.DEFAULT_CONFIG)
    breaks = []
    if w["available"]:
        lo, hi = w["frames"]
        for tid in [chosen] + [r["track_id"] for r in rows]:
            t = RF.hitter_track(ctx.by_frame, tid, lo, hi, f, RF.DEFAULT_CONFIG)
            if t["identity_at_contact"] != RF.MEASURED:
                breaks.append(tid)
    else:
        breaks.append("NO_WINDOW")
    rec["provenance"]["track_breaks_near_contact"] = breaks
    if breaks:
        return finish(CAT_FAR, O_TRACK)
    return finish(CAT_FAR, O_APPLIED, applied=True, chosen=chosen)


def summarise(records: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Original vs candidate coverage and reasons; counts only. Never an accuracy."""
    import collections
    n = len(records)
    orig = sum(1 for r in records if r["original"]["attribution"] == "TRACK")
    cand = sum(1 for r in records if r["candidate"]["attribution"] == "TRACK")
    oreasons = collections.Counter(x for r in records for x in r["original"]["unknown_reasons"]
                                   or [])
    creasons = collections.Counter(x for r in records for x in r["candidate"]["unknown_reasons"]
                                   or [])
    return {"label": LABEL, "n": n,
            "original_coverage": {"k": orig, "n": n,
                                  "value": round(orig / n, 4) if n else None},
            "candidate_coverage": {"k": cand, "n": n,
                                   "value": round(cand / n, 4) if n else None},
            "gained": sum(1 for r in records if r["changed"]),
            "lost": sum(1 for r in records if r["original"]["attribution"] == "TRACK"
                        and r["candidate"]["attribution"] != "TRACK"),
            "categories": dict(collections.Counter(r["category"] for r in records)),
            "outcomes": dict(collections.Counter(r["outcome"] for r in records)),
            "original_reasons": dict(oreasons.most_common()),
            "candidate_reasons": dict(creasons.most_common()),
            "accuracy": ACCURACY,
            "coverage_is_not_accuracy": True}
