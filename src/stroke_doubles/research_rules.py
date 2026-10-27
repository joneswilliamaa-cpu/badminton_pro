"""
Interpretable rule baseline for four-player stroke research (`four_player_stroke_research_rules/1`).
RESEARCH ONLY: called by research_inference, which is off by its own switch.

THREE SEPARATE PREDICTIONS, never merged
    contact   the existing contact event's frame and time, checked against the shuttle's
              observed turn. The rules never move, add or remove a contact.
    hitter    doubles_attribution's answer, unchanged, plus this component's track-continuity
              check: a possible track switch at the contact makes a TRACK answer UNCERTAIN.
    stroke    one label of the DRAFT four-player taxonomy, or ABSTAIN with every reason.

HOW A STROKE IS DECIDED
    Each feature signal becomes a band (contact height, court depth, shuttle speed, swing,
    racket head, feet), or NOT_EVALUABLE when the signal is not MEASURED. Each label is a short
    list of conditions on bands:
        REQUIRED     must be evaluable and satisfied
        CONSTRAINT   if evaluable, must be satisfied; not evaluable is allowed
        SUPPORT      counts toward the support fraction only
    A label is EXCLUDED when an evaluable REQUIRED or CONSTRAINT condition fails, UNDECIDED when
    it is not excluded but a REQUIRED condition is not evaluable, and a CANDIDATE when every
    REQUIRED condition holds.
        one candidate, nothing undecided    -> CLASSIFIED
        a candidate plus anything else      -> ABSTAIN, AMBIGUOUS (the labels not ruled out)
        no candidate, something undecided   -> ABSTAIN, INSUFFICIENT_EVIDENCE
        everything excluded                 -> ABSTAIN, NO_RULE_MATCHED (the stroke may be
                                               outside the draft taxonomy: push, block, kill)

SUPPORT IS NOT A PROBABILITY
    `support` is satisfied / evaluable conditions of the chosen label: a count ratio over
    declared rules, `calibrated: false`. It has never been compared with ground truth.

SERVE GATING (symmetric)
    serve context TRUE    only `serve` is scored
    serve context FALSE   `serve` is excluded
    UNKNOWN               `serve` is UNDECIDED unless its own height rule fails: never asserted,
                          never silently excluded, so a mid or underhand stroke is AMBIGUOUS
    Serve context comes from rally-segmentation candidates, which are NOT_VALIDATED.

WHAT THE BANDS CANNOT SEE
    Image-space shuttle speed mixes height and depth (perspective). A smash and a clear can
    both look FAST, so overhead + FAST is AMBIGUOUS by design. Every threshold below is
    declared, untuned and unvalidated.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from src.stroke_doubles import contract as K
from src.stroke_doubles import research_features as RF

VERSION = "four_player_stroke_research_rules/1"
DRAFT_LABELS = ("smash", "clear", "drop", "drive", "net_shot", "lift", "serve")
TAXONOMY_STATUS = "DRAFT_NOT_APPROVED"

CLASSIFIED, ABSTAIN = "CLASSIFIED", "ABSTAIN"
A_HITTER = "HITTER_UNKNOWN"
A_HITTER_TRACK = "HITTER_TRACK_DISCONTINUOUS_AT_CONTACT"
A_FRAMES = "FRAME_INDEX_ERROR_IN_WINDOW"
A_WINDOW = "NO_EVIDENCE_WINDOW"
A_CONTACT = "CONTACT_CONTRADICTED_BY_TRAJECTORY"
A_AMBIGUOUS = "AMBIGUOUS"
A_INSUFFICIENT = "INSUFFICIENT_EVIDENCE"
A_NO_RULE = "NO_RULE_MATCHED"
ABSTAIN_REASONS = (A_HITTER, A_HITTER_TRACK, A_FRAMES, A_WINDOW, A_CONTACT, A_AMBIGUOUS,
                   A_INSUFFICIENT, A_NO_RULE)

SUPPORTED, UNCERTAIN, CONTRADICTED = "SUPPORTED", "UNCERTAIN", "CONTRADICTED"
SERVE_TRUE, SERVE_FALSE, SERVE_UNKNOWN = "TRUE", "FALSE", "UNKNOWN"
H_CANDIDATE, H_UNCERTAIN, H_UNKNOWN = "CANDIDATE", "UNCERTAIN", "UNKNOWN"

DEFAULT_CONFIG: Dict[str, Any] = {
    # striking wrist height above the shoulders, in hitter box heights. Declared: shoulder to
    # hip is about 0.3 box heights, so -0.25 is roughly waist level
    "overhead_min_wrist_height_bh": 0.10,
    "underhand_max_wrist_height_bh": -0.25,
    # court depth from the net (0 net, 1 baseline): thirds of the half, declared
    "front_court_max_depth": 0.33,
    "rear_court_min_depth": 0.66,
    # post-contact image speed of the shuttle in hitter box heights per second. Declared,
    # untuned, perspective-confounded
    "slow_max_shuttle_speed_bh_per_s": 6.0,
    "fast_min_shuttle_speed_bh_per_s": 15.0,
    # peak wrist speed separating a full swing from a touch. Declared, untuned
    "vigorous_min_wrist_speed_bh_per_s": 4.0,
    # racket box centre above/below the striking wrist by at least this much (box heights)
    "racket_head_min_offset_bh": 0.05,
    # mean feet speed before the contact below which the hitter counts as stationary
    "stationary_max_feet_speed_bh_per_s": 0.5,
    # the shuttle must turn at least this much at the contact for the trajectory to support
    # it. Declared: a hit reverses the flight, but image projection can shrink the angle
    "contact_min_direction_change_deg": 45.0,
    # abstain on the stroke when observed shuttle on both sides shows no turn
    "abstain_when_contact_contradicted": True,
    # serve context (research_inference.serve_context). Declared, untuned. TRUE: the first
    # contact of a rally candidate within this time of its observed start
    "serve_max_delay_from_rally_start_s": 2.0,
    # FALSE: a trajectory-supported contact of the same rally candidate came at most this
    # long before. A longer gap may be dead time between two merged rallies -> UNKNOWN
    "serve_excluded_if_previous_contact_within_s": 3.0,
    # None = never break a tie between candidates (every tie is AMBIGUOUS)
    "tie_break_min_support_margin": None,
}

REQUIRED, CONSTRAINT, SUPPORT = "REQUIRED", "CONSTRAINT", "SUPPORT"
RULES: Dict[str, tuple] = {
    "smash": (("height", ("OVERHEAD",), REQUIRED), ("shuttle_speed", ("FAST",), REQUIRED),
              ("depth", ("MID", "REAR"), CONSTRAINT), ("swing", ("VIGOROUS",), SUPPORT),
              ("racket_head", ("ABOVE",), SUPPORT)),
    "clear": (("height", ("OVERHEAD",), REQUIRED),
              ("shuttle_speed", ("MEDIUM", "FAST"), REQUIRED),
              ("depth", ("MID", "REAR"), CONSTRAINT), ("racket_head", ("ABOVE",), SUPPORT)),
    "drop": (("height", ("OVERHEAD",), REQUIRED),
             ("shuttle_speed", ("SLOW", "MEDIUM"), REQUIRED),
             ("depth", ("MID", "REAR"), CONSTRAINT), ("racket_head", ("ABOVE",), SUPPORT)),
    "drive": (("height", ("MID",), REQUIRED), ("shuttle_speed", ("MEDIUM", "FAST"), REQUIRED),
              ("swing", ("VIGOROUS",), SUPPORT)),
    "net_shot": (("height", ("MID", "UNDERHAND"), REQUIRED), ("depth", ("FRONT",), REQUIRED),
                 ("shuttle_speed", ("SLOW",), REQUIRED), ("swing", ("GENTLE",), SUPPORT)),
    "lift": (("height", ("UNDERHAND",), REQUIRED),
             ("shuttle_speed", ("MEDIUM", "FAST"), REQUIRED),
             ("depth", ("FRONT", "MID"), CONSTRAINT), ("racket_head", ("BELOW",), SUPPORT)),
    "serve": (("serve_context", (SERVE_TRUE,), REQUIRED),
              ("height", ("MID", "UNDERHAND"), REQUIRED),
              ("depth", ("FRONT", "MID"), CONSTRAINT), ("feet", ("STATIONARY",), SUPPORT)),
}
BAND_SIGNALS = {"height": "pose.striking_wrist_height_bh", "depth": "court.depth_from_net",
                "shuttle_speed": "shuttle.post_speed_bh_per_s",
                "swing": "pose.wrist_peak_speed_bh_per_s",
                "racket_head": "racket.head_offset_at_contact_bh",
                "feet": "player.feet_speed_pre_contact_bh_per_s",
                "serve_context": "rally.serve_context"}


def config_problems(cfg: Dict[str, Any]) -> List[str]:
    out = []
    for k, v in cfg.items():
        if k not in DEFAULT_CONFIG:
            out.append("UNKNOWN_RULE_SETTING:%s" % k)
        elif k == "abstain_when_contact_contradicted":
            if not isinstance(v, bool):
                out.append("RULE_SETTING_NOT_A_BOOLEAN:%s" % k)
        elif k == "tie_break_min_support_margin" and v is None:
            continue
        elif not RF._num(v):
            out.append("RULE_SETTING_NOT_A_NUMBER:%s" % k)
    if out:
        return out
    m = {**DEFAULT_CONFIG, **cfg}
    if not m["underhand_max_wrist_height_bh"] < m["overhead_min_wrist_height_bh"]:
        out.append("RULE_SETTINGS_INCONSISTENT:height_bands")
    if not 0 < m["front_court_max_depth"] < m["rear_court_min_depth"]:
        out.append("RULE_SETTINGS_INCONSISTENT:depth_bands")
    if not 0 <= m["slow_max_shuttle_speed_bh_per_s"] < m["fast_min_shuttle_speed_bh_per_s"]:
        out.append("RULE_SETTINGS_INCONSISTENT:speed_bands")
    for k in ("vigorous_min_wrist_speed_bh_per_s", "racket_head_min_offset_bh",
              "stationary_max_feet_speed_bh_per_s", "contact_min_direction_change_deg",
              "serve_max_delay_from_rally_start_s",
              "serve_excluded_if_previous_contact_within_s"):
        if m[k] < 0:
            out.append("RULE_SETTING_NEGATIVE:%s" % k)
    t = m["tie_break_min_support_margin"]
    if t is not None and not 0 < t <= 1:
        out.append("RULE_SETTING_OUT_OF_RANGE:tie_break_min_support_margin")
    return out


def _value(signals: Dict[str, Any], name: str):
    s = signals.get(name) or {}
    return s.get("value") if s.get("state") == RF.MEASURED else None


# ------------------------------------------------------------------ contact
def predict_contact(features: Dict[str, Any], cfg: Optional[Dict[str, Any]] = None
                    ) -> Dict[str, Any]:
    """The existing contact, with the observed trajectory's verdict on it. Never moved."""
    cfg = {**DEFAULT_CONFIG, **(cfg or {})}
    s = features["signals"]
    turn = s["shuttle.direction_change_deg"]
    reasons = ["CONTACT_DETECTION_NOT_VALIDATED"]
    if turn["state"] != RF.MEASURED:
        support = UNCERTAIN
        reasons.append("TRAJECTORY_CANNOT_CHECK:%s" % turn.get("reason"))
    elif turn["value"] >= cfg["contact_min_direction_change_deg"]:
        support = SUPPORTED
    else:
        support = CONTRADICTED
        reasons.append("OBSERVED_SHUTTLE_TURNS_%.1f_DEG_BELOW_%g" % (
            turn["value"], cfg["contact_min_direction_change_deg"]))
    src = s["contact.source_status"]["value"]
    if src == "SERVED_UNVERIFIED":
        reasons.append("SERVED_CONTACT_NOT_VERIFIED")
    for f in ("CONTACT_FRAME_NOT_IN_RECORDS", "FRAME_INDEX_ERROR_IN_WINDOW"):
        if f in features["flags"]:
            reasons.append(f)
    t = s["contact.time_s"]
    used = [n for n in ("shuttle.direction_change_deg", "shuttle.max_turn_near_contact_deg",
                        "contact.racket_shuttle_distance_bh",
                        "contact.wrist_shuttle_reach_ratio") if s[n]["state"] == RF.MEASURED]
    return {"frame_index": features["frame_index"], "timestamp_s": t["value"],
            "timestamp_source": t.get("source"), "source": "existing contact events",
            "source_status": src, "trajectory_support": support,
            "uncertain": support != SUPPORTED or src == "SERVED_UNVERIFIED",
            "supporting_signals": used, "reasons": reasons, "validated": False}


# ------------------------------------------------------------------ hitter
def predict_hitter(attribution: Dict[str, Any], features: Dict[str, Any]) -> Dict[str, Any]:
    known = attribution.get("attribution") == "TRACK"
    considered = ((attribution.get("evidence_refs") or {}).get("players_considered") or [])
    chosen = next((r for r in considered if known and r.get("track_id") ==
                   attribution.get("track_id")), {})
    ident = (features.get("hitter") or {}).get("identity_at_contact")
    reasons = list(attribution.get("unknown_reasons") or [])
    if known and ident != RF.MEASURED:
        status = H_UNCERTAIN
        reasons.append(A_HITTER_TRACK if ident == RF.AMBIGUOUS else "HITTER_TRACK_NOT_MEASURED")
    else:
        status = H_CANDIDATE if known else H_UNKNOWN
    return {"status": status, "track_id": attribution.get("track_id") if known else None,
            "track_id_space": "LOCAL_TRACKER_ID_NOT_A_PERSON",
            "court_half": K.SIDE_OF_HALF.get(chosen.get("court_half")),
            "players_in_window": attribution.get("players_in_window"),
            "four_player_capacity_exceeded": attribution.get("capacity_exceeded"),
            "overlapping_pairs": attribution.get("overlapping_pairs"),
            "tracker_state": (attribution.get("tracker_state") or {}).get("state"),
            "identity_at_contact": ident, "reasons": reasons,
            "score": attribution.get("confidence"),
            "uncertainty_status": attribution.get("uncertainty_status"),
            "margin_ratio": attribution.get("margin_ratio"),
            "players_considered": [{k: r.get(k) for k in ("track_id", "reach_ratio",
                                                          "court_half", "eligible", "why_not")}
                                   for r in considered],
            "source": "doubles_attribution (unchanged)", "validated": False}


# ------------------------------------------------------------------ stroke
def bands(signals: Dict[str, Any], serve_context: str,
          cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Dict[str, Any]]:
    """Each band with the signal it came from; None (not evaluable) with the reason."""
    cfg = {**DEFAULT_CONFIG, **(cfg or {})}
    out: Dict[str, Dict[str, Any]] = {}

    def put(band, value):
        name = BAND_SIGNALS[band]
        s = signals.get(name) or {}
        out[band] = {"band": value, "signal": name,
                     "reason": None if value is not None else
                     (s.get("reason") or "SIGNAL_%s" % s.get("state", "ABSENT"))}

    h = _value(signals, "pose.striking_wrist_height_bh")
    put("height", None if h is None else "OVERHEAD" if h >= cfg["overhead_min_wrist_height_bh"]
        else "UNDERHAND" if h <= cfg["underhand_max_wrist_height_bh"] else "MID")
    d = _value(signals, "court.depth_from_net")
    put("depth", None if d is None else "FRONT" if d <= cfg["front_court_max_depth"]
        else "REAR" if d >= cfg["rear_court_min_depth"] else "MID")
    v = _value(signals, "shuttle.post_speed_bh_per_s")
    put("shuttle_speed", None if v is None else
        "SLOW" if v <= cfg["slow_max_shuttle_speed_bh_per_s"]
        else "FAST" if v >= cfg["fast_min_shuttle_speed_bh_per_s"] else "MEDIUM")
    w = _value(signals, "pose.wrist_peak_speed_bh_per_s")
    put("swing", None if w is None else
        "VIGOROUS" if w >= cfg["vigorous_min_wrist_speed_bh_per_s"] else "GENTLE")
    r = _value(signals, "racket.head_offset_at_contact_bh")
    m = cfg["racket_head_min_offset_bh"]
    put("racket_head", None if r is None else
        "ABOVE" if r[1] <= -m else "BELOW" if r[1] >= m else "LEVEL")
    f = _value(signals, "player.feet_speed_pre_contact_bh_per_s")
    put("feet", None if f is None else
        "STATIONARY" if f <= cfg["stationary_max_feet_speed_bh_per_s"] else "MOVING")
    out["serve_context"] = {"band": serve_context if serve_context in (SERVE_TRUE, SERVE_FALSE)
                            else None, "signal": BAND_SIGNALS["serve_context"],
                            "reason": None if serve_context in (SERVE_TRUE, SERVE_FALSE)
                            else "SERVE_CONTEXT_UNKNOWN"}
    return out


def evaluate_rules(b: Dict[str, Dict[str, Any]], serve_context: str,
                   labels: Sequence[str] = DRAFT_LABELS) -> Dict[str, Dict[str, Any]]:
    table = {}
    for label in labels:
        if serve_context == SERVE_TRUE and label != "serve":
            table[label] = {"verdict": "NOT_SCORED", "reason": "SERVE_CONTEXT_TRUE",
                            "conditions": []}
            continue
        conds, excluded, undecided = [], False, False
        for band, allowed, kind in RULES[label]:
            got = b[band]["band"]
            if got is None:
                state = "NOT_EVALUABLE"
                undecided |= kind == REQUIRED
            else:
                state = "SATISFIED" if got in allowed else "VIOLATED"
                excluded |= state == "VIOLATED" and kind in (REQUIRED, CONSTRAINT)
            conds.append({"band": band, "kind": kind, "allowed": list(allowed), "observed": got,
                          "state": state, "signal": b[band]["signal"],
                          "reason": b[band]["reason"] if got is None else None})
        ev = [c for c in conds if c["state"] != "NOT_EVALUABLE"]
        sat = sum(1 for c in ev if c["state"] == "SATISFIED")
        verdict = "EXCLUDED" if excluded else ("UNDECIDED" if undecided else "CANDIDATE")
        table[label] = {"verdict": verdict, "conditions": conds, "satisfied": sat,
                        "evaluable": len(ev),
                        "support": round(sat / len(ev), 4) if ev else None}
    return table


def _abstain(reasons: List[str], **kw) -> Dict[str, Any]:
    return {"status": ABSTAIN, "label": None, "candidates": kw.pop("candidates", []),
            "support": None, "abstain_reasons": reasons, **kw}


def classify_stroke(features: Dict[str, Any], hitter: Dict[str, Any], contact: Dict[str, Any],
                    serve_context: str, cfg: Optional[Dict[str, Any]] = None,
                    labels: Sequence[str] = DRAFT_LABELS) -> Dict[str, Any]:
    cfg = {**DEFAULT_CONFIG, **(cfg or {})}
    base = {"taxonomy": {"labels": list(labels), "status": TAXONOMY_STATUS},
            "rules_version": VERSION}
    if hitter["status"] == H_UNKNOWN:
        return {**_abstain([A_HITTER]), **base, "bands": None, "rules": None}
    gate = []
    if hitter["status"] != H_CANDIDATE:
        gate.append(A_HITTER_TRACK)
    if A_FRAMES in features["flags"]:
        gate.append(A_FRAMES)
    if not (features.get("window") or {}).get("available") or \
            "CONTACT_FRAME_NOT_IN_RECORDS" in features["flags"]:
        gate.append(A_WINDOW)
    if contact["trajectory_support"] == CONTRADICTED and cfg["abstain_when_contact_contradicted"]:
        gate.append(A_CONTACT)
    b = bands(features["signals"], serve_context, cfg)
    if gate:
        return {**_abstain(gate), **base, "bands": b, "rules": None}
    table = evaluate_rules(b, serve_context, labels)
    cands = sorted((l for l in labels if table[l]["verdict"] == "CANDIDATE"),
                   key=lambda l: (-(table[l]["support"] or 0), labels.index(l)))
    undecided = [l for l in labels if table[l]["verdict"] == "UNDECIDED"]
    common = {**base, "bands": b, "rules": table}
    if len(cands) == 1 and not undecided:
        l = cands[0]
        return {"status": CLASSIFIED, "label": l, "candidates": [l],
                "support": {"value": table[l]["support"], "kind": "RULE_SUPPORT_FRACTION",
                            "satisfied": table[l]["satisfied"],
                            "evaluable": table[l]["evaluable"], "calibrated": False,
                            "is_probability": False},
                "abstain_reasons": [], **common}
    t = cfg["tie_break_min_support_margin"]
    if len(cands) > 1 and not undecided and t is not None and \
            table[cands[0]]["support"] - table[cands[1]]["support"] >= t:
        l = cands[0]
        return {"status": CLASSIFIED, "label": l, "candidates": cands,
                "support": {"value": table[l]["support"], "kind": "RULE_SUPPORT_FRACTION",
                            "satisfied": table[l]["satisfied"],
                            "evaluable": table[l]["evaluable"], "calibrated": False,
                            "is_probability": False},
                "abstain_reasons": [], "tie_broken_by_support_margin": t, **common}
    if cands:
        return {**_abstain([A_AMBIGUOUS], candidates=cands + undecided,
                           not_ruled_out=undecided), **common}
    if undecided:
        missing = sorted({c["signal"] for l in undecided for c in table[l]["conditions"]
                          if c["state"] == "NOT_EVALUABLE" and c["kind"] == REQUIRED})
        return {**_abstain([A_INSUFFICIENT], not_ruled_out=undecided,
                           missing_for_a_decision=missing), **common}
    extra = ["SERVE_CONTEXT_TRUE_BUT_SERVE_RULE_FAILED"] if serve_context == SERVE_TRUE else \
        ["POSSIBLY_OUTSIDE_THE_DRAFT_TAXONOMY"]
    return {**_abstain([A_NO_RULE] + extra), **common}


# ------------------------------------------------------------------ uncertainty
def uncertainty(features: Dict[str, Any], contact: Dict[str, Any], hitter: Dict[str, Any],
                stroke: Dict[str, Any], serve: Dict[str, Any]) -> Dict[str, Any]:
    s = features["signals"]
    src = ["THRESHOLDS_DECLARED_NOT_FITTED", "NO_GROUND_TRUTH_COMPARISON",
           "TAXONOMY_DRAFT_NOT_APPROVED", "CONTACT_DETECTION_NOT_VALIDATED",
           "HITTER_ATTRIBUTION_NOT_VALIDATED"]
    used = {c["signal"] for c in ((stroke.get("rules") or {}).get(stroke.get("label") or "", {})
                                  .get("conditions") or []) if c["state"] != "NOT_EVALUABLE"}
    if "shuttle.post_speed_bh_per_s" in used:
        src.append("SHUTTLE_IMAGE_SPEED_PERSPECTIVE_CONFOUNDED")
    if "racket.head_offset_at_contact_bh" in used:
        src.append("RACKET_LINK_NOT_VALIDATED")
    if "court.depth_from_net" in used and \
            s["court.depth_from_net"].get("net_y_source") == "UNIT_COURT_MIDLINE":
        src.append("NET_POSITION_IS_THE_COURT_MIDLINE")
    if serve.get("source") == "rally_segmentation":
        src.append("RALLY_SEGMENTATION_NOT_VALIDATED")
    if contact["uncertain"]:
        src.append("CONTACT_UNCERTAIN:%s" % contact["trajectory_support"])
    if hitter["status"] != H_CANDIDATE:
        src.append("HITTER_%s" % hitter["status"])
    if "SOME_INTERVALS_FROM_FRAMES_OVER_FPS" in features["flags"]:
        src.append("SOME_INTERVALS_FROM_FRAMES_OVER_FPS")
    return {"kind": "HEURISTIC_NOT_A_PROBABILITY", "calibrated": False, "sources": src,
            "stroke_candidates": len(stroke.get("candidates") or []),
            "stroke_support": (stroke.get("support") or {}).get("value")}
