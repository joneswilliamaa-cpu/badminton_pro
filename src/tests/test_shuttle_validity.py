"""
SHUTTLE VALIDITY / CONFOUNDER GATE. No GPU, no weights, no video.

ADDITIVE. No existing test file is modified by this work; every test here is new.

The gate ships DISABLED and NOT PROMOTED (see SHUTTLE_VALIDITY_GATE_REPORT.md). These
tests still exercise it ENABLED, because a component that is off today must be correct
before anyone turns it on, and because `test_disabled_publishes_no_key` only means
something if the enabled path is known to differ.

THE LOAD-BEARING TESTS, and what each one would have caught:

  test_appearance_does_not_short_circuit_relative_motion
      The first ablation run reported arms G and H as STARVED of relative motion. The cause
      was term ORDER: appearance could reject before motion was ever consulted, so an arm
      combining the two never evaluated the term it was named after. That is exactly the
      "ablation silently received no input" failure the brief forbids, and it is now pinned.

  test_ambiguous_is_never_promoted_to_valid
      An unresolvable candidate promoted to VALID_SHUTTLE is the confounder's own answer and
      would make the ambiguity rate unmeasurable.

  test_absent_evidence_is_none_never_zero
      "No temporal history" and "the relative motion was zero" are OPPOSITE facts about a
      confounder. Collapsing them destroys the only signal this component has.

  test_gate_failure_never_deletes_a_detection
      This layer's only power is removal. A component that cannot decide must not be able
      to remove anything.

  test_racket_association_cannot_be_reached_by_this_layer
      The architectural claim in the report. PLAYER_RACKET_ASSOCIATION consumes no shuttle,
      so the gate must be provably unable to change it.
"""
from __future__ import annotations

import copy
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import yaml

from src.config_validation import (ConfigError, SHUTTLE_VALIDITY_DEFAULTS,
                                   apply_validated_thresholds,
                                   resolve_shuttle_validity_config)
from src.components import shuttle_validity as SV
from src.components.shuttle_validity import (ShuttleValidityEvidence,
                                             ShuttleValidityGate,
                                             ShuttleValidityPolicy,
                                             containment, extract_evidence, iou,
                                             match_racket)
from src.schemas import perception_schema as S
from _runner import main

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CFG_PATH = os.path.join(ROOT, "config", "unified_pipeline.yaml")
LOCK_PATH = os.path.join(ROOT, "SHUTTLE_VALIDITY_DECISION_LOCK.json")

# A fully specified, ENABLED policy for exercising the decision path. Deliberately NOT the
# locked operating point: using the locked numbers here would make these tests change
# meaning if the operating point were ever re-selected.
CFG = {"enabled": True, "mode": "production", "action": "gate",
       "overlap_threshold": 0.5, "attached_threshold": 0.8, "ambiguity_margin": 0.05,
       "use_relative_motion": True, "use_appearance": False,
       "no_evidence_status": "AMBIGUOUS", "history_frames": 4}


def pol(**over):
    c = dict(CFG)
    c.update(over)
    return ShuttleValidityPolicy(c)


def gate(**over):
    c = dict(CFG)
    c.update(over)
    return ShuttleValidityGate(c)


def box(cx, cy, s=8.0):
    return [cx - s / 2, cy - s / 2, cx + s / 2, cy + s / 2]


def shuttle(cx, cy, s=8.0, conf=0.62):
    return {"bbox": box(cx, cy, s), "confidence": conf}


def racket(cx, cy, s=40.0):
    return {"bbox": box(cx, cy, s), "confidence": 0.5}


def hist(frames):
    """frames: list of (shuttle_centre_or_None, [racket_centres]) most recent LAST."""
    out = []
    for i, (sc, rcs) in enumerate(frames):
        out.append({"frame_index": i,
                    "shuttle_bbox": None if sc is None else box(*sc),
                    "racket_bboxes": [box(*rc, 40.0) for rc in rcs]})
    return out


# ============================================================ configuration / fail closed
def test_shipped_config_ships_disabled_and_uncalibrated():
    with open(CFG_PATH, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    r = resolve_shuttle_validity_config(cfg)
    assert r["enabled"] is False, "the gate must ship DISABLED"
    assert r["mode"] == "experimental", "the gate must ship as an experiment"
    assert r["action"] == "observe", "the shipped action must not withhold detections"
    for k in ("overlap_threshold", "attached_threshold", "ambiguity_margin"):
        assert r[k] is None, f"{k} must ship null (NOT MEASURED), got {r[k]!r}"
    assert r["use_appearance"] is False, (
        "appearance was measured non-discriminative and its transform does not transfer")


def test_absent_section_yields_a_disabled_passthrough():
    r = resolve_shuttle_validity_config({})
    assert r == dict(SHUTTLE_VALIDITY_DEFAULTS)
    assert r["enabled"] is False and r["action"] == "observe"


def test_enabled_with_null_thresholds_raises():
    for k in ("overlap_threshold", "attached_threshold", "ambiguity_margin"):
        blk = {"enabled": True, "mode": "production",
               "overlap_threshold": 0.9, "attached_threshold": 0.9,
               "ambiguity_margin": 0.01}
        blk[k] = None
        try:
            resolve_shuttle_validity_config({"shuttle_validity": blk})
        except ConfigError:
            continue
        raise AssertionError(f"enabled with {k}=null must raise ConfigError")


def test_nan_and_infinity_raise():
    for bad in (float("nan"), float("inf"), float("-inf")):
        try:
            resolve_shuttle_validity_config({"shuttle_validity": {
                "enabled": True, "overlap_threshold": bad,
                "attached_threshold": 0.9, "ambiguity_margin": 0.01}})
        except ConfigError:
            continue
        raise AssertionError(f"{bad!r} must raise ConfigError")


def test_bool_used_as_a_numeric_threshold_raises():
    """`bool` is a subclass of int in Python, so True would otherwise sail through as 1.0."""
    for v in (True, False):
        try:
            resolve_shuttle_validity_config({"shuttle_validity": {
                "enabled": True, "overlap_threshold": v,
                "attached_threshold": 0.9, "ambiguity_margin": 0.01}})
        except ConfigError:
            continue
        raise AssertionError(f"overlap_threshold={v!r} must raise ConfigError")


def test_out_of_range_values_raise():
    for k, v in (("overlap_threshold", 1.5), ("overlap_threshold", -0.1),
                 ("attached_threshold", 2.0), ("ambiguity_margin", 0.9),
                 ("appearance_threshold", 1.01)):
        blk = {"enabled": True, "overlap_threshold": 0.9, "attached_threshold": 0.9,
               "ambiguity_margin": 0.01}
        blk[k] = v
        try:
            resolve_shuttle_validity_config({"shuttle_validity": blk})
        except ConfigError:
            continue
        raise AssertionError(f"{k}={v} must raise ConfigError")


def test_unsupported_policy_version_raises():
    try:
        resolve_shuttle_validity_config({"shuttle_validity":
                                         {"policy_version": "shuttle_validity/2"}})
    except ConfigError:
        return
    raise AssertionError("an unsupported policy_version must raise ConfigError")


def test_supported_policy_version_is_the_components_own():
    r = resolve_shuttle_validity_config({"shuttle_validity":
                                         {"policy_version": SV.POLICY_VERSION}})
    assert r["policy_version"] == SV.POLICY_VERSION
    assert SV.POLICY_VERSION in SV.SUPPORTED_POLICY_VERSIONS


def test_unknown_key_raises():
    try:
        resolve_shuttle_validity_config({"shuttle_validity": {"atached_threshold": 0.9}})
    except ConfigError:
        return
    raise AssertionError("a typo'd key must raise rather than silently keep the default")


def test_no_evidence_status_cannot_be_valid_shuttle():
    try:
        resolve_shuttle_validity_config({"shuttle_validity":
                                         {"no_evidence_status": "VALID_SHUTTLE"}})
    except ConfigError:
        return
    raise AssertionError("promoting an unresolvable candidate to VALID must be refused")


def test_gate_action_requires_production_mode():
    blk = {"enabled": True, "action": "gate", "mode": "experimental",
           "overlap_threshold": 0.9, "attached_threshold": 0.9, "ambiguity_margin": 0.01}
    try:
        resolve_shuttle_validity_config({"shuttle_validity": blk})
    except ConfigError:
        blk["mode"] = "production"
        r = resolve_shuttle_validity_config({"shuttle_validity": blk})
        assert r["action"] == "gate"
        return
    raise AssertionError("withholding detections while mode is experimental must raise")


def test_enabled_with_no_resolving_evidence_raises():
    try:
        resolve_shuttle_validity_config({"shuttle_validity": {
            "enabled": True, "use_relative_motion": False, "use_appearance": False,
            "overlap_threshold": 0.9, "attached_threshold": 0.9,
            "ambiguity_margin": 0.01}})
    except ConfigError:
        return
    raise AssertionError("a gate with no resolving term must raise, not emit AMBIGUOUS "
                         "for every overlapping detection")


def test_appearance_enabled_without_a_threshold_raises():
    try:
        resolve_shuttle_validity_config({"shuttle_validity": {
            "enabled": True, "use_appearance": True, "appearance_threshold": None,
            "overlap_threshold": 0.9, "attached_threshold": 0.9,
            "ambiguity_margin": 0.01}})
    except ConfigError:
        return
    raise AssertionError("an appearance term that is computed and never applied must raise")


def test_config_load_validates_the_block():
    """apply_validated_thresholds must surface the failure at CONFIG LOAD, before a model
    is touched, rather than on the first frame that happens to carry a shuttle."""
    cfg = {"shuttle": {"threshold": 0.55}, "racket": {"threshold": 0.45},
           "shuttle_validity": {"enabled": True}}
    try:
        apply_validated_thresholds(cfg)
    except ConfigError:
        return
    raise AssertionError("an enabled-but-uncalibrated block must fail at config load")


def test_valid_block_is_recorded_in_the_resolution_record():
    cfg = {"shuttle": {"threshold": 0.55}, "racket": {"threshold": 0.45}}
    resolved = apply_validated_thresholds(cfg)
    assert "shuttle_validity" in resolved
    assert resolved["shuttle_validity"]["enabled"] is False


def test_locked_thresholds_are_not_in_the_production_config():
    """
    The selected operating point lives in the lock file ONLY. A production run must not be
    able to reach numbers that were never promoted.
    """
    if not os.path.exists(LOCK_PATH):
        return
    with open(LOCK_PATH, encoding="utf-8") as f:
        lock = json.load(f)
    with open(CFG_PATH, encoding="utf-8") as f:
        shipped = (yaml.safe_load(f) or {}).get("shuttle_validity") or {}
    sel = lock["selected_config"]
    for k in ("overlap_threshold", "attached_threshold", "ambiguity_margin"):
        assert shipped.get(k) is None, (
            f"{k} is set in the production config; the locked value {sel[k]!r} must stay "
            f"in the lock file until promotion criteria pass")
    assert shipped.get("enabled") is False
    assert lock["these_values_are_NOT_in_the_production_config"] is True


def test_lock_declares_it_was_written_before_the_frozen_test():
    if not os.path.exists(LOCK_PATH):
        return
    with open(LOCK_PATH, encoding="utf-8") as f:
        lock = json.load(f)
    assert lock["locked"] is True
    assert lock["locked_before_frozen_test_was_read"] is True
    assert lock["frozen_test_never_used_for_selection"] is True
    assert lock["selection_split"].startswith("development")


# ==================================================================== policy state machine
def test_policy_states():
    assert ShuttleValidityPolicy({"enabled": False}).state == "DISABLED"
    assert ShuttleValidityPolicy({"enabled": True}).state == "NOT_MEASURED"
    assert pol().state == "CONFIGURED"
    assert pol().usable is True
    assert ShuttleValidityPolicy({"enabled": True}).usable is False


def test_not_measured_policy_evaluates_nothing():
    g = ShuttleValidityGate({"enabled": True})          # thresholds absent
    rec = g.evaluate(shuttle(100, 100), [racket(100, 100)], 0)
    assert rec["shuttle_validity_status"] == SV.NOT_EVALUATED
    assert rec["decision_reason"] == SV.R_NOT_MEASURED


def test_disabled_policy_evaluates_nothing():
    g = ShuttleValidityGate({"enabled": False})
    rec = g.evaluate(shuttle(100, 100), [racket(100, 100)], 0)
    assert rec["shuttle_validity_status"] == SV.NOT_EVALUATED
    assert rec["decision_reason"] == SV.R_DISABLED


# =========================================================================== geometry maths
def test_containment_is_not_iou():
    """
    A shuttle box can be WHOLLY inside a racket box and still have IoU below 0.1, because
    the areas differ by roughly 10x. Using IoU as the overlap test would miss the entire
    confounder population, which is why containment exists.
    """
    s, r = box(100, 100, 8.0), box(100, 100, 40.0)
    assert containment(s, r) == 1.0
    assert iou(s, r) < 0.1


def test_containment_is_clamped_and_safe():
    assert containment(box(0, 0, 4), box(500, 500, 4)) == 0.0
    assert 0.0 <= containment(box(100, 100, 8), box(102, 102, 10)) <= 1.0


def test_match_racket_refuses_a_guess():
    """
    A racket that moved further than its own width yields NO match and therefore no
    relative-motion evidence. A missed match costs a measurement; a wrong match would
    fabricate one.
    """
    assert match_racket([box(100, 100, 40)], box(105, 100, 40)) == 0
    assert match_racket([box(100, 100, 40)], box(400, 400, 40)) is None
    assert match_racket([], box(100, 100, 40)) is None
    assert match_racket([[float("nan")] * 4], box(100, 100, 40)) is None


# ========================================================================= evidence extract
def test_no_shuttle_box_yields_none():
    assert extract_evidence(None, [racket(100, 100)]) is None
    assert extract_evidence({"bbox": None, "confidence": 0.6}, []) is None
    assert extract_evidence({"bbox": [1, 1, 1, 1], "confidence": 0.6}, []) is None
    assert extract_evidence({"bbox": [0, 0, float("nan"), 5], "confidence": 0.6},
                            []) is None


def test_absent_evidence_is_none_never_zero():
    """The single most important schema property of this component."""
    ev = extract_evidence(shuttle(100, 100), [racket(100, 100)], history=None)
    assert ev.relative_motion_available is False
    assert ev.shuttle_racket_relative_motion_px is None, (
        "no history must be NULL, not 0.0 - 'unmeasured' and 'measured as zero' are "
        "opposite facts about a confounder")
    assert ev.attached_to_racket_score is None
    assert ev.temporal_history_available is False


def test_no_racket_in_frame_is_an_absence_not_a_clean_bill():
    ev = extract_evidence(shuttle(100, 100), [])
    assert ev.racket_count == 0
    assert ev.max_racket_iou is None and ev.shuttle_inside_racket is None
    assert ev.evidence_complete is False
    st, reason, score = pol().decide(ev)
    assert st == SV.VALID_SHUTTLE
    assert reason == SV.R_NO_RACKET_EVIDENCE, (
        "a frame with no racket must say WHY it passed, so a consumer cannot read it as a "
        "positive verdict on the object")
    assert score is None


def test_relative_motion_is_not_global_displacement():
    """
    A shuttle stuck to a racket that travels 200 px has HUGE global displacement and ~ZERO
    relative displacement. This is the whole distinction from the previously rejected
    displacement filter, and it is asserted rather than described.
    """
    # The racket must still OVERLAP its previous box or `match_racket` correctly refuses to
    # guess a correspondence and there is no relative motion to measure at all. 30 px of
    # travel on a 40 px box keeps the correspondence and is still large global displacement.
    h = hist([((100, 100), [(100, 100)])])
    ev = extract_evidence(shuttle(130, 100), [racket(130, 100)], history=h)
    assert ev.relative_motion_available is True
    assert ev.shuttle_motion_px > 29, ev.shuttle_motion_px
    assert ev.racket_motion_px > 29, ev.racket_motion_px
    assert ev.shuttle_racket_relative_motion_px < 1e-6, (
        "a shuttle holding its position ON the racket must have ~zero RELATIVE motion "
        "however far the racket travelled")
    assert ev.attached_to_racket_score > 0.99


def test_independent_shuttle_has_high_relative_motion():
    h = hist([((100, 100), [(100, 100)])])
    ev = extract_evidence(shuttle(160, 100), [racket(100, 100)], history=h)
    assert ev.relative_motion_available is True
    assert ev.shuttle_racket_relative_motion_px > 50
    assert ev.attached_to_racket_score < 0.5


def test_relative_motion_is_normalised_by_the_racket_diagonal():
    """Two identical relative motions at different racket scales must not score the same:
    the score has to be scale-free or it would decide by distance from camera."""
    h_small = [{"frame_index": 0, "shuttle_bbox": box(100, 100, 8),
                "racket_bboxes": [box(100, 100, 20)]}]
    h_big = [{"frame_index": 0, "shuttle_bbox": box(100, 100, 8),
              "racket_bboxes": [box(100, 100, 80)]}]
    small = extract_evidence(shuttle(110, 100), [{"bbox": box(100, 100, 20),
                                                 "confidence": 0.5}], history=h_small)
    big = extract_evidence(shuttle(110, 100), [{"bbox": box(100, 100, 80),
                                                "confidence": 0.5}], history=h_big)
    assert small.shuttle_racket_relative_motion_px == big.shuttle_racket_relative_motion_px
    assert small.relative_motion_normalised > big.relative_motion_normalised, (
        "the same pixel motion must count for MORE against a small racket")


def test_evidence_dict_has_every_key_present():
    ev = extract_evidence(shuttle(100, 100), [racket(100, 100)])
    d = ev.to_dict()
    for k in ("shuttle_confidence", "max_racket_iou", "shuttle_inside_racket",
              "nearest_racket_distance_px", "nearest_racket_distance_normalised",
              "temporal_history_available", "temporal_frame_count",
              "relative_motion_available", "shuttle_motion_px", "racket_motion_px",
              "shuttle_racket_relative_motion_px", "relative_motion_normalised",
              "attached_to_racket_score", "appearance_available", "appearance_score",
              "detector_conflict_score", "evidence_complete"):
        assert k in d, f"evidence dict is missing {k!r}"
    S.assert_no_nan(d, "evidence")


# ============================================================================ the decision
def test_no_overlap_is_valid_with_a_reason():
    ev = extract_evidence(shuttle(400, 400), [racket(100, 100)])
    st, reason, score = pol().decide(ev)
    assert st == SV.VALID_SHUTTLE and reason == SV.R_NO_OVERLAP and score is None


def test_attached_candidate_is_rejected_and_carries_its_score():
    h = hist([((100, 100), [(100, 100)])])
    ev = extract_evidence(shuttle(100, 100), [racket(100, 100)], history=h)
    st, reason, score = pol().decide(ev)
    assert st == SV.REJECTED_RACKET_CONFOUNDER
    assert reason == SV.R_ATTACHED
    assert score is not None and 0.0 <= score <= 1.0, (
        "a rejection publishes the evidence FOR the rejection")


def test_independent_candidate_is_valid():
    """
    The candidate must be INSIDE the racket (so the confounder question is live) and still
    be cleared by its relative motion. A shuttle merely far from the racket exits at
    R_NO_OVERLAP and would not exercise the motion path at all.
    """
    h = hist([((90, 100), [(100, 100)])])
    ev = extract_evidence(shuttle(115, 100), [racket(100, 100)], history=h)
    assert ev.shuttle_inside_racket == 1.0, "the candidate must be in scope"
    assert ev.relative_motion_available is True
    st, reason, _s = pol().decide(ev)
    assert st == SV.VALID_SHUTTLE and reason == SV.R_INDEPENDENT, (st, reason)


def test_ambiguous_is_never_promoted_to_valid():
    """An overlapping candidate with no resolving evidence must NOT become VALID."""
    ev = extract_evidence(shuttle(100, 100), [racket(100, 100)], history=None)
    st, reason, _s = pol().decide(ev)
    assert st == SV.AMBIGUOUS, st
    assert reason == SV.R_OVERLAP_UNRESOLVED
    assert SV.AMBIGUOUS not in SV.USABLE_STATUSES, (
        "AMBIGUOUS must not be a status a consumer may treat as a usable shuttle")


def test_no_evidence_status_is_configurable_but_bounded():
    ev = extract_evidence(shuttle(100, 100), [racket(100, 100)], history=None)
    st, _r, _s = pol(no_evidence_status=SV.NOT_EVALUATED).decide(ev)
    assert st == SV.NOT_EVALUATED


def test_ambiguity_band_sits_around_the_threshold():
    p = pol(attached_threshold=0.5, ambiguity_margin=0.1)
    def verdict(score):
        ev = ShuttleValidityEvidence(
            racket_count=1, shuttle_inside_racket=1.0,
            relative_motion_available=True, attached_to_racket_score=score)
        return p.decide(ev)[0]
    assert verdict(0.95) == SV.REJECTED_RACKET_CONFOUNDER
    assert verdict(0.55) == SV.AMBIGUOUS
    assert verdict(0.50) == SV.AMBIGUOUS
    assert verdict(0.45) == SV.AMBIGUOUS
    assert verdict(0.05) == SV.VALID_SHUTTLE


def test_score_is_never_called_a_probability():
    """The score is exp(-relative motion / racket diagonal). Nothing in the published
    record may imply it is calibrated."""
    g = gate()
    rec = g.evaluate(shuttle(100, 100), [racket(100, 100)], 0)
    for banned in ("probability", "confidence", "calibrated_probability", "is_shuttle",
                   "hit", "contact"):
        assert banned not in rec, f"the record must not publish {banned!r}"


# =============================================================== ablation reachability
def test_terms_reached_distinguishes_off_starved_and_used():
    ev = extract_evidence(shuttle(100, 100), [racket(100, 100)], history=None)
    # motion enabled but its evidence is absent -> enabled, not reached
    _st, _r, _s, terms = pol().decide_verbose(ev)
    assert "relative_motion" in terms and terms["relative_motion"] is None
    # motion disabled -> the term is not present at all
    _st, _r, _s, terms = pol(use_relative_motion=False,
                             use_appearance=True,
                             appearance_threshold=0.9).decide_verbose(ev)
    assert "relative_motion" not in terms
    # motion enabled and available -> reached with a value
    h = hist([((100, 100), [(100, 100)])])
    ev2 = extract_evidence(shuttle(100, 100), [racket(100, 100)], history=h)
    _st, _r, _s, terms = pol().decide_verbose(ev2)
    assert terms["relative_motion"] is not None


def test_each_enabled_term_can_change_the_verdict():
    """
    An ablation arm is meaningless if its feature cannot move the outcome. Each term is
    shown to flip a verdict on its own.
    """
    base = dict(racket_count=1, shuttle_inside_racket=1.0,
                relative_motion_available=True, attached_to_racket_score=0.99,
                shuttle_confidence=0.60, appearance_available=True,
                appearance_score=0.95)
    ev = ShuttleValidityEvidence(**base)
    # geometry: raising the overlap bar takes the candidate out of scope
    assert pol(overlap_threshold=0.5).decide(ev)[0] == SV.REJECTED_RACKET_CONFOUNDER
    ev_low = ShuttleValidityEvidence(**{**base, "shuttle_inside_racket": 0.1})
    assert pol(overlap_threshold=0.5).decide(ev_low)[0] == SV.VALID_SHUTTLE
    # relative motion: lowering attachment flips reject -> valid
    ev_ind = ShuttleValidityEvidence(**{**base, "attached_to_racket_score": 0.01})
    assert pol().decide(ev_ind)[0] == SV.VALID_SHUTTLE
    # confidence: a floor above the value rejects
    p = pol(use_confidence=True, confidence_threshold=0.9)
    assert p.decide(ev)[0] == SV.REJECTED_OTHER_CONFOUNDER
    assert p.decide(ev)[1] == SV.R_LOW_CONFIDENCE
    # appearance: reached only in the no-motion branch, and able to reject there
    ev_nomot = ShuttleValidityEvidence(**{**base, "relative_motion_available": False,
                                          "attached_to_racket_score": None})
    p2 = pol(use_appearance=True, appearance_threshold=0.9)
    assert p2.decide(ev_nomot)[0] == SV.REJECTED_RACKET_CONFOUNDER
    assert p2.decide(ev_nomot)[1] == SV.R_APPEARANCE


def test_appearance_does_not_short_circuit_relative_motion():
    """
    REGRESSION. Appearance used to be evaluated BEFORE relative motion and could reject
    outright, so an arm combining the two never consumed motion at all and was reported as
    starved. Motion is the primary hypothesis and must be consulted first.
    """
    ev = ShuttleValidityEvidence(
        racket_count=1, shuttle_inside_racket=1.0,
        relative_motion_available=True, attached_to_racket_score=0.01,
        appearance_available=True, appearance_score=1.0)
    p = pol(use_appearance=True, appearance_threshold=0.5)
    st, reason, _score, terms = p.decide_verbose(ev)
    assert terms["relative_motion"] is not None, (
        "relative motion must be consumed even when appearance is enabled")
    assert st == SV.VALID_SHUTTLE and reason == SV.R_INDEPENDENT, (
        "motion resolved the candidate, so appearance must not override it")


def test_unmeasured_term_is_reported_rather_than_silently_ignored():
    p = ShuttleValidityPolicy({"enabled": True, "overlap_threshold": 0.9,
                               "attached_threshold": 0.9, "ambiguity_margin": 0.01,
                               "use_confidence": True})
    assert "confidence_threshold" in p.missing
    assert p.state == "NOT_MEASURED"


# ================================================================================ the gate
def test_gate_bounded_history():
    g = gate(history_frames=4)
    for i in range(200):
        g.evaluate(shuttle(100 + i, 100), [racket(100 + i, 100)], i)
    assert len(g._history) == 4, "history must be bounded by configuration, not by video"
    assert g._history.maxlen == 4
    st = g.stats()
    assert st["history_held"] <= st["history_capacity"]


def test_shot_boundary_clears_the_racket_correspondence():
    g = gate()
    g.evaluate(shuttle(100, 100), [racket(100, 100)], 0, shot_id=0)
    rec = g.evaluate(shuttle(100, 100), [racket(100, 100)], 1, shot_id=1,
                     is_shot_boundary=True)
    ev = rec["shuttle_validity_evidence"]
    assert ev["relative_motion_available"] is False, (
        "across a cut the camera changed, so a racket correspondence from before it is a "
        "statement about different footage")


def test_shot_id_change_alone_clears_history():
    g = gate()
    g.evaluate(shuttle(100, 100), [racket(100, 100)], 0, shot_id=0)
    rec = g.evaluate(shuttle(100, 100), [racket(100, 100)], 1, shot_id=2)
    assert rec["shuttle_validity_evidence"]["relative_motion_available"] is False


def test_no_shuttle_is_not_evaluated_and_still_records_history():
    g = gate()
    rec = g.evaluate(None, [racket(100, 100)], 0)
    assert rec["shuttle_validity_status"] == SV.NOT_EVALUATED
    assert rec["decision_reason"] == SV.R_NO_SHUTTLE
    assert len(g._history) == 1, ("a frame with no shuttle still carries racket geometry "
                                  "the next frame needs")


def test_gate_never_raises_on_malformed_data():
    g = gate()
    for bad_shuttle in (None, {}, {"bbox": None}, {"bbox": [0, 0, 0, 0]},
                        {"bbox": [float("nan")] * 4, "confidence": 0.6},
                        {"bbox": [0, 0, 10, 10], "confidence": None}):
        for bad_rackets in ([], None, [None], [{}], [{"bbox": [float("inf")] * 4}],
                            ["not a dict"]):
            rec = g.evaluate(bad_shuttle, bad_rackets, 1)
            assert rec["shuttle_validity_status"] in SV.VALIDITY_STATUSES
            assert rec["decision_reason"] in SV.VALIDITY_REASONS
            S.assert_no_nan(rec, "validity")


def test_gate_is_deterministic():
    def run():
        g = gate()
        out = []
        for i in range(30):
            out.append(g.evaluate(shuttle(100 + (i % 3), 100), [racket(100, 100)], i))
        return json.dumps(out, sort_keys=True)
    assert run() == run()


def test_gate_stats_expose_starved_terms():
    g = gate()
    for i in range(5):
        g.evaluate(shuttle(100, 100), [racket(100, 100)], i, shot_id=i,
                   is_shot_boundary=True)      # every frame clears history
    st = g.stats()
    assert st["terms_enabled"].get("relative_motion", 0) > 0
    assert st["terms_reached"].get("relative_motion", 0) == 0
    assert "relative_motion" in st["starved_terms"], (
        "a term that is enabled but never populated must be visible in stats, or an "
        "ablation can report a result it never computed")


def test_chunk_boundary_cannot_change_a_verdict():
    """
    Everything needed for frame N is supplied for frame N. Where a caller draws a chunk
    boundary must not change a result.
    """
    frames = [(shuttle(100 + i, 100), [racket(100, 100)]) for i in range(12)]
    a = gate()
    one = [a.evaluate(s, r, i) for i, (s, r) in enumerate(frames)]
    b = gate()
    two = []
    for lo in (0, 5, 9):
        for i in range(lo, min(lo + 5, 12)):
            if i < len(two):
                continue
            two.append(b.evaluate(frames[i][0], frames[i][1], i))
    assert json.dumps(one) == json.dumps(two[:12])


# ================================================================================= schema
def test_schema_accepts_a_well_formed_validity_record():
    rec = frame_record()
    rec["system"]["shuttle_validity"] = S.make_shuttle_validity(
        SV.VALID_SHUTTLE, SV.R_NO_OVERLAP, SV.POLICY_VERSION, enabled=True)
    S.validate(rec)


def test_schema_rejects_an_unknown_status():
    rec = frame_record()
    rec["system"]["shuttle_validity"] = S.make_shuttle_validity(
        "PROBABLY_FINE", SV.R_NO_OVERLAP, SV.POLICY_VERSION, enabled=True)
    expect_schema_error(rec, "unknown status")


def test_schema_rejects_a_missing_reason_or_version():
    for field in ("decision_reason", "policy_version"):
        rec = frame_record()
        sv = S.make_shuttle_validity(SV.VALID_SHUTTLE, SV.R_NO_OVERLAP,
                                     SV.POLICY_VERSION, enabled=True)
        sv[field] = None
        rec["system"]["shuttle_validity"] = sv
        expect_schema_error(rec, f"missing {field}")


def test_schema_rejects_a_rejection_without_evidence():
    rec = frame_record()
    rec["system"]["shuttle_validity"] = S.make_shuttle_validity(
        SV.REJECTED_RACKET_CONFOUNDER, SV.R_ATTACHED, SV.POLICY_VERSION,
        score=0.99, evidence=None, enabled=True)
    expect_schema_error(rec, "rejection with no evidence")


def test_schema_rejects_a_suppressed_candidate_alongside_a_published_shuttle():
    """A candidate the gate removed must never also be emitted as production output."""
    rec = frame_record(with_shuttle=True)
    rec["system"]["shuttle_validity"] = S.make_shuttle_validity(
        SV.REJECTED_RACKET_CONFOUNDER, SV.R_ATTACHED, SV.POLICY_VERSION,
        score=0.99, evidence={"x": 1}, enabled=True, action="gate",
        suppressed_candidate={"bbox": [1, 1, 5, 5], "confidence": 0.6})
    expect_schema_error(rec, "double publication")


def test_schema_rejects_an_out_of_range_score():
    for bad in (1.5, -0.1):
        rec = frame_record()
        sv = S.make_shuttle_validity(SV.VALID_SHUTTLE, SV.R_NO_OVERLAP,
                                     SV.POLICY_VERSION, enabled=True)
        sv["shuttle_validity_score"] = bad
        rec["system"]["shuttle_validity"] = sv
        expect_schema_error(rec, f"score {bad}")


def test_schema_rejects_calibration_language():
    rec = frame_record()
    sv = S.make_shuttle_validity(SV.VALID_SHUTTLE, SV.R_NO_OVERLAP,
                                 SV.POLICY_VERSION, enabled=True)
    sv["probability"] = 0.9
    rec["system"]["shuttle_validity"] = sv
    expect_schema_error(rec, "probability key")


def test_schema_rejects_non_finite_evidence():
    rec = frame_record()
    rec["system"]["shuttle_validity"] = S.make_shuttle_validity(
        SV.VALID_SHUTTLE, SV.R_NO_OVERLAP, SV.POLICY_VERSION, enabled=True,
        evidence={"relative_motion_normalised": float("inf")})
    expect_schema_error(rec, "non-finite evidence")


def test_schema_rejects_an_unknown_action():
    rec = frame_record()
    sv = S.make_shuttle_validity(SV.VALID_SHUTTLE, SV.R_NO_OVERLAP,
                                 SV.POLICY_VERSION, enabled=True)
    sv["action"] = "delete"
    rec["system"]["shuttle_validity"] = sv
    expect_schema_error(rec, "unknown action")


def test_schema_ignores_the_key_when_absent():
    """A disabled run publishes no key, so the validator must not require one."""
    rec = frame_record()
    assert "shuttle_validity" not in rec["system"]
    S.validate(rec)


def test_status_vocabularies_agree_between_schema_and_component():
    assert set(S.SHUTTLE_VALIDITY_STATUSES) == set(SV.VALIDITY_STATUSES)
    assert set(S.SHUTTLE_VALIDITY_USABLE) == set(SV.USABLE_STATUSES)
    assert S.SHUTTLE_VALIDITY_USABLE == ("VALID_SHUTTLE",)


# ================================================================= pipeline integration
def test_disabled_pipeline_publishes_no_key_and_withholds_nothing():
    """The regression guarantee: a disabled run is field-for-field what it was before."""
    from src.unified_pipeline import UnifiedPerceptionPipeline as U
    fake = _FakePipe(validity_cfg=resolve_shuttle_validity_config({}))
    sh = {"bbox": [1, 1, 9, 9], "confidence": 0.6}
    out, rec = U._shuttle_validity_for(fake, sh, [], _Fr(0), False)
    assert out is sh, "a disabled gate must return the detection untouched"
    assert rec is None, "a disabled gate must publish no key at all"


def test_observe_mode_publishes_a_verdict_and_withholds_nothing():
    from src.unified_pipeline import UnifiedPerceptionPipeline as U
    cfg = resolve_shuttle_validity_config({"shuttle_validity": {
        "enabled": True, "mode": "experimental", "action": "observe",
        "overlap_threshold": 0.5, "attached_threshold": 0.5,
        "ambiguity_margin": 0.01}})
    fake = _FakePipe(validity_cfg=cfg, gate=ShuttleValidityGate(cfg))
    sh = {"bbox": [98, 98, 106, 106], "confidence": 0.6}
    rk = [{"bbox": [80, 80, 120, 120], "confidence": 0.5}]
    out, rec = U._shuttle_validity_for(fake, sh, rk, _Fr(0), False)
    assert out is sh, "observe mode must never withhold a detection"
    assert rec is not None and rec["enabled"] is True and rec["action"] == "observe"
    assert rec["suppressed_candidate"] is None


def test_gate_mode_withholds_a_confounder_and_records_it():
    from src.unified_pipeline import UnifiedPerceptionPipeline as U
    cfg = resolve_shuttle_validity_config({"shuttle_validity": {
        "enabled": True, "mode": "production", "action": "gate",
        "overlap_threshold": 0.5, "attached_threshold": 0.5,
        "ambiguity_margin": 0.01}})
    g = ShuttleValidityGate(cfg)
    fake = _FakePipe(validity_cfg=cfg, gate=g)
    sh = {"bbox": [98, 98, 106, 106], "confidence": 0.6}
    rk = [{"bbox": [80, 80, 120, 120], "confidence": 0.5}]
    U._shuttle_validity_for(fake, sh, rk, _Fr(0), False)          # seed history
    out, rec = U._shuttle_validity_for(fake, sh, rk, _Fr(1), False)
    assert rec["shuttle_validity_status"] == SV.REJECTED_RACKET_CONFOUNDER, rec
    assert out is None, "gate mode must withhold a rejected candidate"
    assert rec["suppressed_candidate"] == sh, (
        "a withheld candidate must be preserved for debugging")


def test_not_evaluated_never_withholds():
    """An absence of evidence must not be able to delete a detection."""
    from src.unified_pipeline import UnifiedPerceptionPipeline as U
    cfg = resolve_shuttle_validity_config({"shuttle_validity": {
        "enabled": True, "mode": "production", "action": "gate",
        "overlap_threshold": 0.5, "attached_threshold": 0.5,
        "ambiguity_margin": 0.01}})
    fake = _FakePipe(validity_cfg=cfg, gate=_NotEvaluatedGate(cfg))
    sh = {"bbox": [1, 1, 9, 9], "confidence": 0.6}
    out, rec = U._shuttle_validity_for(fake, sh, [], _Fr(0), False)
    assert rec["shuttle_validity_status"] == SV.NOT_EVALUATED
    assert out is sh, "NOT_EVALUATED must never withhold"


def test_ambiguous_withholds_only_in_gate_mode_and_is_published_as_itself():
    from src.unified_pipeline import UnifiedPerceptionPipeline as U
    for action, mode, expect_withheld in (("observe", "experimental", False),
                                          ("gate", "production", True)):
        cfg = resolve_shuttle_validity_config({"shuttle_validity": {
            "enabled": True, "mode": mode, "action": action,
            "overlap_threshold": 0.5, "attached_threshold": 0.5,
            "ambiguity_margin": 0.01}})
        fake = _FakePipe(validity_cfg=cfg, gate=_AmbiguousGate(cfg))
        sh = {"bbox": [1, 1, 9, 9], "confidence": 0.6}
        out, rec = U._shuttle_validity_for(fake, sh, [], _Fr(0), False)
        assert rec["shuttle_validity_status"] == SV.AMBIGUOUS, (
            "AMBIGUOUS must be published as itself, never collapsed")
        assert (out is None) is expect_withheld


def test_gate_failure_never_deletes_a_detection():
    """A component that cannot decide must not be able to remove anything."""
    from src.unified_pipeline import UnifiedPerceptionPipeline as U
    cfg = resolve_shuttle_validity_config({"shuttle_validity": {
        "enabled": True, "mode": "production", "action": "gate",
        "overlap_threshold": 0.5, "attached_threshold": 0.5,
        "ambiguity_margin": 0.01}})
    fake = _FakePipe(validity_cfg=cfg, gate=_ExplodingGate())
    sh = {"bbox": [1, 1, 9, 9], "confidence": 0.6}
    out, rec = U._shuttle_validity_for(fake, sh, [], _Fr(0), False)
    assert out is sh, "a raising gate must return the detection UNTOUCHED"
    assert rec["shuttle_validity_status"] == SV.NOT_EVALUATED
    assert rec["decision_reason"] == SV.R_COMPONENT_FAILED
    assert fake.failures, "the failure must be recorded, not swallowed"


def test_racket_association_cannot_be_reached_by_this_layer():
    """
    The architectural claim: PLAYER_RACKET_ASSOCIATION consumes players and rackets and NO
    shuttle, so no verdict this layer produces can change it. Checked by signature rather
    than by narration.
    """
    import inspect
    from src.components.racket_association import RacketAssociator
    sig = inspect.signature(RacketAssociator.associate)
    assert "shuttle" not in sig.parameters, (
        "the racket layer must not consume a shuttle, or this layer could change it")
    src = inspect.getsource(RacketAssociator)
    for token in ("shuttle_validity", "VALID_SHUTTLE", "REJECTED_RACKET_CONFOUNDER"):
        assert token not in src, f"the racket layer references {token!r}"


def test_gate_runs_before_both_association_layers():
    """Call-site ordering, asserted on the source rather than assumed."""
    import inspect
    from src.unified_pipeline import UnifiedPerceptionPipeline
    src = inspect.getsource(UnifiedPerceptionPipeline._process_one)
    i_validity = src.index("_shuttle_validity_for")
    i_shuttle_assoc = src.index("player_racket_shuttle_association")
    assert i_validity < i_shuttle_assoc, (
        "the validity gate must run BEFORE the player-racket-shuttle association")


def test_no_nan_reaches_a_published_validity_record():
    g = gate()
    for i in range(20):
        rec = g.evaluate(shuttle(100 + i * 7, 100), [racket(100, 100), racket(300, 300)],
                         i)
        S.assert_no_nan(rec, "validity")
        json.dumps(rec)


# ------------------------------------------------------------------------------ helpers
class _Fr:
    def __init__(self, i):
        self.index = i
        self.timestamp = i / 30.0


class _Watch:
    def add(self, *a, **k):
        pass


class _Tracker:
    shot_id = 0


class _FakePipe:
    """The minimum surface `_shuttle_validity_for` touches, so it can be tested without
    loading four detector checkpoints."""
    def __init__(self, validity_cfg, gate=None):
        self.validity_cfg = validity_cfg
        self.validity = gate
        self.watch = _Watch()
        self.tracker = _Tracker()
        self.isolate = True
        self.failures = []

    def _guard(self, component, fn, fallback):
        try:
            return fn(), S.STATUS_OK
        except Exception as exc:                      # noqa: BLE001
            self.failures.append((component, exc))
            return fallback, S.STATUS_FAILED


class _ExplodingGate:
    def evaluate(self, *a, **k):
        raise RuntimeError("synthetic component failure")


class _AmbiguousGate(ShuttleValidityGate):
    def evaluate(self, *a, **k):
        return {"shuttle_validity_status": SV.AMBIGUOUS,
                "shuttle_validity_score": 0.5,
                "shuttle_validity_evidence": {"x": 1},
                "decision_reason": SV.R_OVERLAP_UNRESOLVED,
                "policy_version": SV.POLICY_VERSION}


class _NotEvaluatedGate(ShuttleValidityGate):
    def evaluate(self, *a, **k):
        return SV.empty_record(SV.NOT_EVALUATED, SV.R_SHUTTLE_GEOMETRY_INVALID)


def frame_record(with_shuttle=False):
    return S.make_frame_record(
        video_id="t", frame_index=1, timestamp_seconds=0.03,
        court=S.make_court(False, reason_invalid="test"),
        players=[], rackets=[],
        shuttle=(S.make_shuttle([1, 1, 9, 9], 0.6) if with_shuttle else None),
        diagnostics={k: S.STATUS_OK for k in S.COMPONENTS})


def expect_schema_error(rec, what):
    try:
        S.validate(rec)
    except S.SchemaError:
        return
    raise AssertionError(f"schema must reject {what}")


if __name__ == "__main__":
    main(dict(globals()), "test_shuttle_validity")
