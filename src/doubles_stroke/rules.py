"""
An explainable, rule-based stroke classifier for four-player doubles (`doubles_stroke_rules/1`).
A baseline to compare a trained model with later: NOT a trained model, NOT validated, and its
score is NOT a probability. Separate from the TCN path (inference.py), which it never reads or
changes; the two write separate blocks so both can be compared.

WHOSE STROKE
    Only a contact the side-first attribution named a TRACK for. UNKNOWN there -> UNKNOWN here. The
    rules read that track's rows and nobody else's: no nearest player, no rear partner, no fallback.
    The track must be measured at the contact, continuous through the 31-frame window, and, where
    the identity layer ran, not AMBIGUOUS or still a candidate. Otherwise the contact abstains.

FROM SIGNAL TO BAND (rule_features.py measures; the thresholds below are declared, untuned)
    height       contact.height_bh            OVERHEAD >= overhead_min_contact_height_bh,
                                              UNDERHAND <= underhand_max_contact_height_bh, else MID
    depth        hitter.depth_m               FRONT <= front_max_depth_m, REAR >= rear_min_depth_m,
                                              else MID
    flight       flight.time_to_next_s        FAST <= fast_max_flight_s, SLOW >= slow_min_flight_s,
                                              else MEDIUM
    end          flight.end_depth_m           FRONT / MID / REAR, the same depth thresholds
    feet         hitter.feet_speed_mps        STATIONARY <= stationary_max_feet_speed_mps, else MOVING
    motion       hitter.depth_velocity_mps    TOWARD_NET <= -motion_min_speed_mps,
                                              AWAY_FROM_NET >= motion_min_speed_mps, else STILL
    arm          hitter.arm_raised_bh         RAISED >= arm_raised_min_wrist_height_bh, else LOWERED
    racket       racket.offset_from_wrist_bh  ABOVE <= -racket_min_offset_bh,
                                              BELOW >= racket_min_offset_bh, else LEVEL
    pair         pair.depth_vs_partner_m      FRONT <= -pair_depth_margin_m,
                                              BEHIND >= pair_depth_margin_m, else LEVEL
    serve        rally.serve_context          TRUE / FALSE (UNKNOWN is not evaluable)
    A signal that is not MEASURED gives no band: the condition is NOT_EVALUABLE, never failed.

THE RULES (RULES below). Each condition is
    REQUIRED     must be evaluable and satisfied
    CONSTRAINT   if evaluable, must be satisfied; not evaluable is allowed
    SUPPORT      raises the evidence strength only; never decides
    A rule is EXCLUDED when an evaluable REQUIRED or CONSTRAINT condition fails, UNDECIDED when
    nothing failed but a REQUIRED condition is not evaluable, and a CANDIDATE when every REQUIRED
    condition holds. With every REQUIRED band evaluable, the seven rules exclude each other.

CONFLICTS (no tie-break: a conflict is an abstention)
    one candidate, nothing undecided   -> CLASSIFIED, with that rule's id
    a candidate plus anything else     -> UNKNOWN, RULE_CONFLICT (every rule not ruled out listed)
    no candidate, something undecided  -> UNKNOWN, INSUFFICIENT_EVIDENCE (the missing signals listed)
    every rule excluded                -> UNKNOWN, NO_RULE_MATCHED: the stroke may be one the
                                          taxonomy does not have (block, push/rush, net kill,
                                          press). It is never moved to the nearest class.
    Serve gating is symmetric: serve context TRUE scores only `serve`; FALSE excludes `serve`;
    UNKNOWN leaves `serve` UNDECIDED, so an underhand or mid stroke then abstains.

THE SCORE: EVIDENCE STRENGTH, NOT A PROBABILITY
    For the classified rule, the mean over ALL its conditions of: 0 when not evaluable, else
    min(1, distance of the value inside its allowed band from the band's edge / that signal's
    `strength_scale`). Categorical bands (serve context) count 1. Missing support lowers it; a value
    just past a threshold scores near 0. Rule agreement is total whenever a stroke is named (one
    candidate, none undecided). Nothing has been compared with ground truth: `calibrated` is false.

TAXONOMY
    The owner-approved taxonomy (config/doubles_stroke_taxonomy.json) when there is one; otherwise
    the PROPOSED class definitions (config/doubles_stroke_class_definitions.proposed.json), and
    every record says so. A rule whose class is not in the taxonomy is not scored; a taxonomy class
    with no rule is listed and can never be output. Nothing here approves or freezes a taxonomy.

SETTINGS
    DEFAULTS below; config/doubles_stroke_rules.json may override them
    ({"schema": "doubles_stroke_rules_settings/1", "settings": {...}}). An unknown key, a
    non-number or inconsistent bands make the whole layer CONFIG_INVALID: no record is produced
    from half a configuration.
"""
from __future__ import annotations

import hashlib
import json
import os
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.doubles_stroke import features as DF
from src.doubles_stroke import rule_features as RF

VERSION = "doubles_stroke_rules/1"
MODE = "RULE_BASED"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SETTINGS_PATH = os.path.join(ROOT, "config", "doubles_stroke_rules.json")
SETTINGS_SCHEMA = "doubles_stroke_rules_settings/1"
DEFINITIONS_PATH = os.path.join(ROOT, "config", "doubles_stroke_class_definitions.proposed.json")
UNKNOWN = "UNKNOWN"
CONFIDENCE_MEANING = "RULE_EVIDENCE_STRENGTH_NOT_A_PROBABILITY"

CLASSIFIED, ABSTAINED = "CLASSIFIED", "ABSTAINED"
A_HITTER = "HITTER_UNKNOWN"
A_COURT = "COURT_UNAVAILABLE_FOR_SHOT"
A_PLACEMENT = "COURT_PLACEMENT_IMPLAUSIBLE"
A_ORIENTATION = "COURT_ORIENTATION_NOT_OK"
A_IDENTITY = "HITTER_IDENTITY_AMBIGUOUS"
A_CONFLICT = "RULE_CONFLICT"
A_INSUFFICIENT = "INSUFFICIENT_EVIDENCE"
A_NO_RULE = "NO_RULE_MATCHED"
A_LOW = "EVIDENCE_STRENGTH_BELOW_MINIMUM"
A_TAXONOMY = "TAXONOMY_UNAVAILABLE"
A_FAILED = "RULES_FAILED"
IDENTITY_UNSETTLED = ("AMBIGUOUS", "CANDIDATE_FOR_CONTINUATION", "CROSS_SHOT_CANDIDATE")

T_APPROVED, T_PROPOSED = "APPROVED", "PROPOSED_NOT_APPROVED"

RULE_DEFAULTS: Dict[str, Any] = {
    "overhead_min_contact_height_bh": 0.20,
    "underhand_max_contact_height_bh": -0.33,
    "front_max_depth_m": 2.2,
    "rear_min_depth_m": 4.4,
    "fast_max_flight_s": 0.70,
    "slow_min_flight_s": 1.10,
    "stationary_max_feet_speed_mps": 0.5,
    "motion_min_speed_mps": 0.5,
    "arm_raised_min_wrist_height_bh": 0.10,
    "racket_min_offset_bh": 0.05,
    "pair_depth_margin_m": 0.5,
    "min_confidence": 0.0,
    "strength_scale": {"height": 0.15, "depth": 1.0, "flight": 0.25, "end": 1.0, "feet": 0.25,
                       "motion": 0.5, "arm": 0.10, "racket": 0.10, "pair": 0.5},
}
RULE_DOCS: Dict[str, Tuple[str, str]] = {
    "overhead_min_contact_height_bh": (
        "hitter box heights above the shoulder line",
        "about the top of the head (the head is ~0.2 box heights above the shoulders): contact "
        "above it is overhead"),
    "underhand_max_contact_height_bh": (
        "hitter box heights above the shoulder line",
        "about waist level (shoulder to hip is ~0.33 box heights): contact below it is underhand"),
    "front_max_depth_m": ("m from the net", "just behind the short service line (1.98 m)"),
    "rear_min_depth_m": ("m from the net", "two thirds of the 6.70 m half court"),
    "fast_max_flight_s": ("s", "a smash or drive reaches the other side in well under a second"),
    "slow_min_flight_s": ("s", "a clear or lift spends over a second in the air"),
    "stationary_max_feet_speed_mps": ("m/s", "a server's feet stay on the floor (Laws 9.1)"),
    "motion_min_speed_mps": ("m/s", "slower movement toward or away from the net is not a "
                             "direction"),
    "arm_raised_min_wrist_height_bh": ("hitter box heights above the shoulder line",
                                       "the higher wrist clearly above the shoulders"),
    "racket_min_offset_bh": ("hitter box heights", "racket box centre clearly above or below the "
                             "wrist"),
    "pair_depth_margin_m": ("m", "hitter clearly in front of or behind the partner"),
    "min_confidence": ("evidence strength, 0 to 1",
                       "0 = no floor: no evaluation exists to choose one"),
    "strength_scale": ("per band, in its signal's unit",
                       "how far inside its band a value must be to count as full strength"),
}
DEFAULTS: Dict[str, Any] = {**RF.MEASURE_DEFAULTS, **RULE_DEFAULTS}
DOCS: Dict[str, Tuple[str, str]] = {**RF.MEASURE_DOCS, **RULE_DOCS}

REQUIRED, CONSTRAINT, SUPPORT = "REQUIRED", "CONSTRAINT", "SUPPORT"
# label -> (rule id, conditions: (band, allowed values, kind)). Rationale in RATIONALE.
RULES: Dict[str, Tuple[str, Tuple[Tuple[str, Tuple[str, ...], str], ...]]] = {
    "smash": ("RB-SMASH-1", (
        ("height", ("OVERHEAD",), REQUIRED), ("flight", ("FAST",), REQUIRED),
        ("depth", ("MID", "REAR"), CONSTRAINT), ("arm", ("RAISED",), SUPPORT),
        ("racket", ("ABOVE",), SUPPORT), ("pair", ("BEHIND", "LEVEL"), SUPPORT))),
    "clear": ("RB-CLEAR-1", (
        ("height", ("OVERHEAD",), REQUIRED), ("flight", ("SLOW",), REQUIRED),
        ("end", ("REAR",), CONSTRAINT), ("depth", ("MID", "REAR"), CONSTRAINT),
        ("arm", ("RAISED",), SUPPORT), ("racket", ("ABOVE",), SUPPORT))),
    "drop": ("RB-DROP-1", (
        ("height", ("OVERHEAD",), REQUIRED), ("end", ("FRONT",), REQUIRED),
        ("flight", ("MEDIUM", "SLOW"), CONSTRAINT), ("arm", ("RAISED",), SUPPORT),
        ("racket", ("ABOVE",), SUPPORT))),
    "drive": ("RB-DRIVE-1", (
        ("height", ("MID",), REQUIRED), ("flight", ("FAST",), REQUIRED),
        ("depth", ("MID", "REAR"), CONSTRAINT), ("end", ("MID", "REAR"), CONSTRAINT))),
    "net_shot": ("RB-NET-1", (
        ("depth", ("FRONT",), REQUIRED), ("height", ("MID", "UNDERHAND"), REQUIRED),
        ("end", ("FRONT",), REQUIRED), ("flight", ("MEDIUM", "SLOW"), CONSTRAINT),
        ("motion", ("TOWARD_NET", "STILL"), SUPPORT), ("pair", ("FRONT",), SUPPORT))),
    "lift": ("RB-LIFT-1", (
        ("height", ("MID", "UNDERHAND"), REQUIRED), ("end", ("REAR",), REQUIRED),
        ("depth", ("FRONT", "MID"), CONSTRAINT), ("flight", ("MEDIUM", "SLOW"), CONSTRAINT),
        ("racket", ("BELOW",), SUPPORT))),
    "serve": ("RB-SERVE-1", (
        ("serve", ("TRUE",), REQUIRED), ("feet", ("STATIONARY",), REQUIRED),
        ("height", ("MID", "UNDERHAND"), REQUIRED), ("depth", ("FRONT", "MID"), CONSTRAINT))),
}
RATIONALE: Dict[str, str] = {
    "smash": "overhead contact and a short flight; not from the front court (a net kill is not a "
             "smash)",
    "clear": "overhead contact and a long flight that ends at the back",
    "drop": "overhead contact and a flight that ends in the front court, not a fast one",
    "drive": "contact between waist and head and a short flight, not from the front court (a push "
             "or rush is not a drive)",
    "net_shot": "contact below the head from the front court, landing or answered at the front",
    "lift": "contact below the head and a flight that ends at the back",
    "serve": "the first contact of a rally, feet still, contact below the head (Laws 9.1)",
}
BAND_SIGNALS = {"height": "contact.height_bh", "depth": "hitter.depth_m",
                "flight": "flight.time_to_next_s", "end": "flight.end_depth_m",
                "feet": "hitter.feet_speed_mps", "motion": "hitter.depth_velocity_mps",
                "arm": "hitter.arm_raised_bh", "racket": "racket.offset_from_wrist_bh",
                "pair": "pair.depth_vs_partner_m", "serve": "rally.serve_context"}


# ------------------------------------------------------------------ settings
def settings_problems(cfg: Dict[str, Any]) -> List[str]:
    out = []
    for k, v in cfg.items():
        if k not in DEFAULTS:
            out.append("UNKNOWN_SETTING:%s" % k)
        elif k == "strength_scale":
            if not isinstance(v, dict) or set(v) - set(RULE_DEFAULTS["strength_scale"]) or \
                    not all(RF._finite(x) and x > 0 for x in v.values()):
                out.append("SETTING_INVALID:strength_scale")
        elif not RF._finite(v):
            out.append("SETTING_NOT_A_NUMBER:%s" % k)
    if out:
        return out
    m = {**DEFAULTS, **cfg}
    if not m["underhand_max_contact_height_bh"] < m["overhead_min_contact_height_bh"]:
        out.append("SETTINGS_INCONSISTENT:height_bands")
    if not 0 < m["front_max_depth_m"] < m["rear_min_depth_m"]:
        out.append("SETTINGS_INCONSISTENT:depth_bands")
    if not 0 < m["fast_max_flight_s"] < m["slow_min_flight_s"] <= m["max_flight_s"]:
        out.append("SETTINGS_INCONSISTENT:flight_bands")
    if not 0 <= m["min_confidence"] <= 1:
        out.append("SETTING_OUT_OF_RANGE:min_confidence")
    for k in ("stationary_max_feet_speed_mps", "motion_min_speed_mps", "racket_min_offset_bh",
              "pair_depth_margin_m", "window_pre_frames", "window_post_frames",
              "contact_search_frames", "min_motion_frames", "max_box_jump_bh_per_frame",
              "rally_gap_s", "off_court_margin_m", "min_keypoint_confidence"):
        if m[k] < 0:
            out.append("SETTING_NEGATIVE:%s" % k)
    return out


def load_settings(path: Optional[str] = None) -> Dict[str, Any]:
    """{"settings": merged, "status", "source", "problems"}. A missing file means the defaults."""
    p = path or SETTINGS_PATH
    if not os.path.isfile(p):
        return {"settings": dict(DEFAULTS), "status": "DEFAULTS", "source": None, "problems": []}
    try:
        with open(p, encoding="utf-8") as fh:
            doc = json.load(fh)
        assert isinstance(doc, dict) and doc.get("schema") == SETTINGS_SCHEMA
        given = doc.get("settings") or {}
        assert isinstance(given, dict)
    except (OSError, ValueError, AssertionError):
        return {"settings": None, "status": "CONFIG_INVALID", "source": os.path.basename(p),
                "problems": ["SETTINGS_FILE_UNREADABLE_OR_WRONG_SCHEMA"]}
    problems = settings_problems(given)
    if problems:
        return {"settings": None, "status": "CONFIG_INVALID", "source": os.path.basename(p),
                "problems": problems}
    return {"settings": {**DEFAULTS, **given}, "status": "LOADED", "source": os.path.basename(p),
            "problems": []}


def settings_fingerprint(cfg: Dict[str, Any]) -> str:
    blob = json.dumps({"version": VERSION, "settings": cfg, "rules": RULES}, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()[:12]


def classifier_version(cfg: Dict[str, Any]) -> str:
    return "%s+%s+settings:%s" % (VERSION, RF.FEATURE_VERSION, settings_fingerprint(cfg))


# ------------------------------------------------------------------ taxonomy
def taxonomy(approved_path: Optional[str] = None, definitions_path: Optional[str] = None
             ) -> Dict[str, Any]:
    """The labels the rules may output: the approved taxonomy's, else the proposed definitions'."""
    from src.doubles_stroke import training as TR
    approved = TR.approved_taxonomy(approved_path)
    if approved["status"] == TR.PASS:
        labels, status, source = list(approved["labels"]), T_APPROVED, "doubles_stroke_taxonomy.json"
    else:
        p = definitions_path or DEFINITIONS_PATH
        try:
            with open(p, encoding="utf-8") as fh:
                labels = list((json.load(fh).get("classes") or {}).keys())
        except (OSError, ValueError, AttributeError):
            labels = []
        status, source = T_PROPOSED, os.path.basename(p)
    if len(labels) < 2:
        return {"status": "UNAVAILABLE", "labels": [], "source": None, "classes_without_rule": [],
                "rules_not_in_taxonomy": sorted(RULES)}
    return {"status": status, "labels": labels, "source": source,
            "classes_without_rule": [l for l in labels if l not in RULES],
            "rules_not_in_taxonomy": [l for l in RULES if l not in labels]}


# ------------------------------------------------------------------ bands
def _band(name: str, value: Any, cfg: Dict[str, Any]) -> Optional[str]:
    if name == "serve":
        return value if value in (RF.TRUE, RF.FALSE) else None
    v = float(value)
    if name == "height":
        return "OVERHEAD" if v >= cfg["overhead_min_contact_height_bh"] else (
            "UNDERHAND" if v <= cfg["underhand_max_contact_height_bh"] else "MID")
    if name in ("depth", "end"):
        return "FRONT" if v <= cfg["front_max_depth_m"] else (
            "REAR" if v >= cfg["rear_min_depth_m"] else "MID")
    if name == "flight":
        return "FAST" if v <= cfg["fast_max_flight_s"] else (
            "SLOW" if v >= cfg["slow_min_flight_s"] else "MEDIUM")
    if name == "feet":
        return "STATIONARY" if v <= cfg["stationary_max_feet_speed_mps"] else "MOVING"
    if name == "motion":
        s = cfg["motion_min_speed_mps"]
        return "TOWARD_NET" if v <= -s else ("AWAY_FROM_NET" if v >= s else "STILL")
    if name == "arm":
        return "RAISED" if v >= cfg["arm_raised_min_wrist_height_bh"] else "LOWERED"
    if name == "racket":
        m = cfg["racket_min_offset_bh"]
        return "ABOVE" if v <= -m else ("BELOW" if v >= m else "LEVEL")
    if name == "pair":
        m = cfg["pair_depth_margin_m"]
        return "FRONT" if v <= -m else ("BEHIND" if v >= m else "LEVEL")
    raise KeyError(name)


def _edges(name: str, band: str, cfg: Dict[str, Any]) -> Tuple[Optional[float], Optional[float]]:
    """The band's [low, high] in its signal's unit (None = unbounded)."""
    lo_hi = {
        "height": {"UNDERHAND": (None, cfg["underhand_max_contact_height_bh"]),
                   "MID": (cfg["underhand_max_contact_height_bh"],
                           cfg["overhead_min_contact_height_bh"]),
                   "OVERHEAD": (cfg["overhead_min_contact_height_bh"], None)},
        "depth": {"FRONT": (None, cfg["front_max_depth_m"]),
                  "MID": (cfg["front_max_depth_m"], cfg["rear_min_depth_m"]),
                  "REAR": (cfg["rear_min_depth_m"], None)},
        "flight": {"FAST": (None, cfg["fast_max_flight_s"]),
                   "MEDIUM": (cfg["fast_max_flight_s"], cfg["slow_min_flight_s"]),
                   "SLOW": (cfg["slow_min_flight_s"], None)},
        "feet": {"STATIONARY": (None, cfg["stationary_max_feet_speed_mps"]),
                 "MOVING": (cfg["stationary_max_feet_speed_mps"], None)},
        "motion": {"TOWARD_NET": (None, -cfg["motion_min_speed_mps"]),
                   "STILL": (-cfg["motion_min_speed_mps"], cfg["motion_min_speed_mps"]),
                   "AWAY_FROM_NET": (cfg["motion_min_speed_mps"], None)},
        "arm": {"LOWERED": (None, cfg["arm_raised_min_wrist_height_bh"]),
                "RAISED": (cfg["arm_raised_min_wrist_height_bh"], None)},
        "racket": {"ABOVE": (None, -cfg["racket_min_offset_bh"]),
                   "LEVEL": (-cfg["racket_min_offset_bh"], cfg["racket_min_offset_bh"]),
                   "BELOW": (cfg["racket_min_offset_bh"], None)},
        "pair": {"FRONT": (None, -cfg["pair_depth_margin_m"]),
                 "LEVEL": (-cfg["pair_depth_margin_m"], cfg["pair_depth_margin_m"]),
                 "BEHIND": (cfg["pair_depth_margin_m"], None)}}
    lo_hi["end"] = lo_hi["depth"]
    return lo_hi[name][band]


def strength(name: str, value: Any, allowed: Sequence[str], cfg: Dict[str, Any]) -> float:
    """How clearly a satisfied value sits inside its allowed bands: 0 at an edge, 1 at a full
    `strength_scale` inside. Adjacent allowed bands count as one interval."""
    if name == "serve":
        return 1.0
    v = float(value)
    spans = [_edges(name, b, cfg) for b in allowed]
    lo = None if any(s[0] is None for s in spans) else min(s[0] for s in spans)
    hi = None if any(s[1] is None for s in spans) else max(s[1] for s in spans)
    inside = min(v - lo if lo is not None else float("inf"),
                 hi - v if hi is not None else float("inf"))
    if inside == float("inf"):
        return 1.0
    return max(0.0, min(1.0, inside / float(cfg["strength_scale"][name])))


def bands(signals: Dict[str, Dict[str, Any]], cfg: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    out = {}
    for name, sig in BAND_SIGNALS.items():
        s = signals.get(sig) or {}
        measured = s.get("state") == RF.MEASURED
        got = _band(name, s["value"], cfg) if measured else None
        if got is not None:
            reason = None
        elif measured:                    # only the serve context: a measured UNKNOWN
            reason = "SERVE_CONTEXT_UNKNOWN"
        else:
            reason = s.get("reason") or "SIGNAL_%s" % s.get("state", "ABSENT")
        out[name] = {"band": got, "value": s.get("value") if got is not None else None,
                     "signal": sig, "unit": s.get("unit"), "reason": reason}
    return out


# ------------------------------------------------------------------ rules and the decision
def evaluate_rules(b: Dict[str, Dict[str, Any]], labels: Sequence[str], cfg: Dict[str, Any]
                   ) -> Dict[str, Dict[str, Any]]:
    serve = b["serve"]["band"]
    table = {}
    for label in RULES:
        rule_id, conds = RULES[label]
        if label not in labels:
            table[label] = {"rule_id": rule_id, "verdict": "NOT_IN_TAXONOMY", "conditions": []}
            continue
        if serve == RF.TRUE and label != "serve":
            table[label] = {"rule_id": rule_id, "verdict": "NOT_SCORED",
                            "reason": "SERVE_CONTEXT_TRUE", "conditions": []}
            continue
        rows, excluded, undecided = [], False, False
        for band, allowed, kind in conds:
            got = b[band]["band"]
            if got is None:
                state, s = "NOT_EVALUABLE", 0.0
                undecided |= kind == REQUIRED
            elif got in allowed:
                state, s = "SATISFIED", strength(band, b[band]["value"], allowed, cfg)
            else:
                state, s = "VIOLATED", 0.0
                excluded |= kind in (REQUIRED, CONSTRAINT)
            rows.append({"band": band, "kind": kind, "allowed": list(allowed), "observed": got,
                         "value": b[band]["value"], "unit": b[band]["unit"], "state": state,
                         "strength": round(s, 4), "signal": b[band]["signal"],
                         "reason": b[band]["reason"] if got is None else None})
        verdict = "EXCLUDED" if excluded else ("UNDECIDED" if undecided else "CANDIDATE")
        table[label] = {"rule_id": rule_id, "verdict": verdict, "conditions": rows,
                        "evidence_strength": round(sum(r["strength"] for r in rows) / len(rows), 4)}
    return table


def decide(table: Dict[str, Dict[str, Any]], labels: Sequence[str], serve_band: Optional[str],
           cfg: Dict[str, Any]) -> Dict[str, Any]:
    """One stroke or an abstention, from the rule table alone."""
    order = [l for l in RULES if l in labels]
    cands = [l for l in order if table[l]["verdict"] == "CANDIDATE"]
    undecided = [l for l in order if table[l]["verdict"] == "UNDECIDED"]
    out = {"candidates": cands, "not_ruled_out": undecided,
           "excluded": [l for l in order if table[l]["verdict"] == "EXCLUDED"],
           "rule_agreement": {"candidates": len(cands), "undecided": len(undecided),
                              "complete": len(cands) == 1 and not undecided}}
    if len(cands) == 1 and not undecided:
        label = cands[0]
        score = table[label]["evidence_strength"]
        if score < float(cfg["min_confidence"]):
            return {**out, "stroke": UNKNOWN, "rule_id": None, "confidence": score,
                    "reasons": [A_LOW]}
        return {**out, "stroke": label, "rule_id": table[label]["rule_id"], "confidence": score,
                "reasons": []}
    if cands:
        return {**out, "stroke": UNKNOWN, "rule_id": None, "confidence": None,
                "reasons": [A_CONFLICT] + ["NOT_RULED_OUT:%s" % l for l in cands + undecided]}
    if undecided:
        missing = sorted({c["signal"] for l in undecided for c in table[l]["conditions"]
                          if c["state"] == "NOT_EVALUABLE" and c["kind"] == REQUIRED})
        return {**out, "stroke": UNKNOWN, "rule_id": None, "confidence": None,
                "reasons": [A_INSUFFICIENT] + ["MISSING:%s" % m for m in missing]}
    extra = "SERVE_CONTEXT_TRUE_BUT_THE_SERVE_RULE_FAILED" if serve_band == RF.TRUE else \
        "POSSIBLY_A_STROKE_OUTSIDE_THE_TAXONOMY"
    return {**out, "stroke": UNKNOWN, "rule_id": None, "confidence": None,
            "reasons": [A_NO_RULE, extra]}


# ------------------------------------------------------------------ one contact
def _gates(ctx, rec: Dict[str, Any], frame: int) -> Tuple[Any, List[str]]:
    """The court and the identity checks that come before any measurement."""
    from src.contact_events import hitter_attribution as HA
    run = ctx.run_for(frame)
    court = ctx.court_for(run)
    if court is None:
        return None, [A_COURT]
    reasons = []
    if HA.court_placement(ctx.by_frame, run, court).get("status") == HA.PLACEMENT_IMPLAUSIBLE:
        reasons.append(A_PLACEMENT)
    if HA.shot_orientation(ctx.plan, run).get("orientation") != "OK":
        reasons.append(A_ORIENTATION)
    row = RF.hitter_row(ctx, frame, int(rec["track_id"]))
    if row is None:
        reasons.append(RF.R_NO_ROW)
    elif isinstance(row.get("identity"), dict) and \
            row["identity"].get("identity_status") in IDENTITY_UNSETTLED:
        reasons.append(A_IDENTITY)
    return court, reasons


def _summary(b: Dict[str, Dict[str, Any]]) -> str:
    parts = []
    for name in ("height", "depth", "flight", "end", "serve", "feet", "motion", "arm", "racket",
                 "pair"):
        got = b.get(name) or {}
        if got.get("band") is not None:
            parts.append("%s %s" % (name, got["band"]))
    return ", ".join(parts) if parts else "no evaluable evidence"


def classify_one(ctx, rec: Dict[str, Any], result: Dict[str, Any],
                 attribution: Dict[int, Dict[str, Any]], landing: Dict[int, Dict[str, Any]],
                 tax: Dict[str, Any], cfg: Dict[str, Any]) -> Dict[str, Any]:
    """One attributed contact's rule-based stroke, or UNKNOWN with every reason. Reads `rec`."""
    from src.doubles_stroke import inference as DI
    frame = int(rec["frame"])
    ident = DI.stable_id_at(ctx, frame, rec.get("track_id"))
    out: Dict[str, Any] = {
        "event_id": rec.get("event_id"), "frame": frame, "hitter_track_id": rec.get("track_id"),
        "hitter_stable_player_id": ident["id"], "hitter_identity_reason": ident["reason"],
        "hitter_attribution_status": rec.get("attribution"),
        "hitter_attribution_confidence": rec.get("confidence"),
        "classifier_mode": MODE, "classifier_version": classifier_version(cfg),
        "is_trained_model": False, "taxonomy_status": tax["status"],
        "stroke": UNKNOWN, "status": None, "confidence": None,
        "confidence_meaning": CONFIDENCE_MEANING, "calibrated": False, "rule_id": None,
        "abstention_reason": None, "reasons": [], "evidence_summary": None, "evidence": None,
        "bands": None, "rules": None, "candidates": [], "not_ruled_out": []}

    def abstain(reasons: List[str]) -> Dict[str, Any]:
        out["status"], out["reasons"] = ABSTAINED, list(reasons)
        out["abstention_reason"] = reasons[0]
        return out

    if rec.get("attribution") != "TRACK" or not isinstance(rec.get("track_id"), int):
        return abstain([A_HITTER] + [r for r in (rec.get("reasons") or []) if r != A_HITTER])
    if not tax["labels"]:
        return abstain([A_TAXONOMY])
    court, gate = _gates(ctx, rec, frame)
    if gate:
        return abstain(gate)
    measured = RF.measure(ctx, court, rec, result, attribution, landing, cfg)
    win = measured["window"]
    out["evidence"] = {"window": win, "signals": measured["signals"]}
    why = []
    if not win["track_continuous"]:
        why.append(RF.R_JUMP)
    if win["measured_pose_frames"] < DF.MIN_HITTER_POSE_FRAMES:
        why.append(RF.R_FEW_POSE)
    if win["observed_shuttle_frames"] < DF.MIN_OBSERVED_SHUTTLE_FRAMES:
        why.append(RF.R_FEW_SHUTTLE)
    depth = measured["signals"]["hitter.depth_m"]
    if depth["state"] == RF.AMBIGUOUS:
        why.append(depth["reason"])
    b = bands(measured["signals"], cfg)
    out["bands"], out["evidence_summary"] = b, _summary(b)
    if why:
        return abstain(why)
    table = evaluate_rules(b, tax["labels"], cfg)
    d = decide(table, tax["labels"], b["serve"]["band"], cfg)
    out.update({"rules": table, "candidates": d["candidates"], "not_ruled_out": d["not_ruled_out"],
                "rule_agreement": d["rule_agreement"], "confidence": d["confidence"]})
    if d["stroke"] == UNKNOWN:
        return abstain(d["reasons"])
    out.update({"stroke": d["stroke"], "rule_id": d["rule_id"], "status": CLASSIFIED})
    return out


def layer(ctx, attribution_block: Dict[str, Any], result: Dict[str, Any],
          settings: Optional[Dict[str, Any]] = None, tax: Optional[Dict[str, Any]] = None
          ) -> Dict[str, Any]:
    """The additive `hitter_stroke_rules` block: one record per contact of the attribution layer."""
    loaded = {"settings": settings, "status": "GIVEN", "source": None, "problems":
              settings_problems(settings)} if settings is not None else load_settings()
    if loaded["problems"] or loaded["settings"] is None:
        return {"available": False, "state": "CONFIG_INVALID", "schema": VERSION,
                "classifier_mode": MODE, "reasons": list(loaded["problems"])}
    cfg = {**DEFAULTS, **loaded["settings"]}
    tax = tax or taxonomy()
    records_in = attribution_block.get("records") or []
    by_frame = {int(r["frame"]): r for r in records_in if isinstance(r.get("frame"), int)}
    land = {int(r["contact_frame"]): r for r in ((result.get("landing_estimate") or {})
                                                 .get("records") or [])
            if isinstance(r.get("contact_frame"), int)}
    records = []
    for rec in records_in:
        try:
            records.append(classify_one(ctx, rec, result, by_frame, land, tax, cfg))
        except Exception as exc:                                          # noqa: BLE001
            records.append({"event_id": rec.get("event_id"), "frame": rec.get("frame"),
                            "hitter_track_id": rec.get("track_id"), "classifier_mode": MODE,
                            "classifier_version": classifier_version(cfg),
                            "is_trained_model": False, "stroke": UNKNOWN, "status": ABSTAINED,
                            "confidence": None, "rule_id": None, "abstention_reason": A_FAILED,
                            "reasons": [A_FAILED, type(exc).__name__]})
    named = [r for r in records if r["status"] == CLASSIFIED]
    by_rule: Dict[str, int] = {}
    for r in named:
        by_rule[r["rule_id"]] = by_rule.get(r["rule_id"], 0) + 1
    why: Dict[str, int] = {}
    for r in records:
        if r["status"] != CLASSIFIED:
            why[r["abstention_reason"]] = why.get(r["abstention_reason"], 0) + 1
    return {"available": True, "state": "OK", "schema": VERSION, "classifier_mode": MODE,
            "is_trained_model": False, "classifier_version": classifier_version(cfg),
            "settings_status": loaded["status"], "settings_source": loaded["source"],
            "taxonomy": tax, "rules": {l: {"rule_id": RULES[l][0], "rationale": RATIONALE[l],
                                          "conditions": [list(c) for c in RULES[l][1]]}
                                      for l in RULES},
            "records": records, "label": "UNVERIFIED",
            "summary": {"contacts": len(records), "classified": len(named),
                        "abstained": len(records) - len(named), "by_rule": by_rule,
                        "abstention_reasons": why},
            "metrics": {"stroke_accuracy": "NOT_MEASURED",
                        "why": "no independently annotated doubles footage exists to score it on"}}
