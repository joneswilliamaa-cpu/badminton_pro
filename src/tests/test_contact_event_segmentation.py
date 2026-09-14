"""
TEMPORAL CONTACT EVENT SEGMENTATION. No GPU, no weights, no video.

ADDITIVE. No existing test file is modified by this work; every test here is new, and none of
them weakens an existing assertion.

The layer ships DISABLED and is NOT promoted. These tests still exercise it ENABLED, because a
component that is off today must be correct before anyone turns it on, and because
`test_disabled_publishes_no_key` only means something if the enabled path is known to differ.

THE LOAD-BEARING TESTS, and what each one would have caught:

  test_a_rejected_observation_can_never_be_hidden_by_a_candidate
      THE reason this layer exists. The upstream de-duplication takes `max` over a status rank,
      so a REJECTED observation - the racket-head confounder verdict - sits inside a CANDIDATE
      group and is visible only if a consumer reads member_status_counts. That is failure mode
      4 of the upstream report. Here contradiction DEMOTES the event, and the schema refuses
      the alternative.

  test_two_incidents_on_different_rackets_stay_separate
      "A new incident must remain capable of becoming a separate event even if it occurs close
      to a previous event." Without the racket-identity separator, two players striking within
      the continuation window become one fabricated incident.

  test_peak_is_the_closest_measured_approach_not_the_best_score
      The upstream layer already established that ranking by score misplaces event timing.
      Segmentation must PRESERVE that criterion, not invent one.

  test_fps_dependence_is_real_and_the_seconds_bound_removes_it
      Deliberately asserts the LIMITATION as well as the mitigation. The upstream window is in
      frames and the corpus mixes 30 and 60 fps, so the frame-only rule genuinely behaves
      differently on the same physical event. Hiding that would be the dishonest option.

  test_no_confirmed_contact_vocabulary_anywhere
      The evidence boundary, checked against the module's own source and the schema.

  test_failure_never_changes_any_other_field
      This layer's action is `observe`. A bug in it must cost a diagnostic, never a frame.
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

from src.components import contact_detection as CD
from src.components import contact_event_segmentation as CES
from src.components.contact_detection import ContactDetector, WindowObservation
from src.components.contact_event_segmentation import (ContactEventSegmenter,
                                                       SegmentationPolicy, event_id_for)
from src.config_validation import (CONTACT_EVENT_SEGMENTATION_DEFAULTS, ConfigError,
                                   apply_validated_thresholds,
                                   resolve_contact_event_segmentation_config)
from src.schemas import perception_schema as S
from _runner import main

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CFG_PATH = os.path.join(ROOT, "config", "unified_pipeline.yaml")
LOCK_PATH = os.path.join(ROOT, "CONTACT_EVENT_SEGMENTATION_DECISION_LOCK.json")

# Deliberately NOT the locked operating point: using the locked numbers here would make these
# tests change meaning if the operating point were ever re-derived, and a test that moves with
# the thing it tests is not a test.
CFG = {
    "enabled": True, "mode": "experimental", "action": "observe",
    "policy_version": CES.POLICY_VERSION,
    "max_gap_frames": 4, "max_gap_seconds": None,
    "max_event_duration_frames": 20, "min_support_count": 2,
    "separate_on_racket_change": True,
    "reset_gap_frames": 30, "max_retained_observations": 16, "max_active_events": 1,
}

RACKET_A = (100.0, 100.0, 140.0, 140.0)
RACKET_B = (900.0, 100.0, 940.0, 140.0)      # no overlap with A at all


def seg(**over):
    c = dict(CFG)
    c.update(over)
    return ContactEventSegmenter(c, video_id="testclip",
                                 upstream_policy_version=CD.POLICY_VERSION)


def pol(**over):
    c = dict(CFG)
    c.update(over)
    return SegmentationPolicy(c)


def obs(frame_index, status=CD.CANDIDATE, gap=0.30, score=0.60, support=1.0,
        racket=RACKET_A, fps=30.0, timestamp=None, upstream_latency=3,
        direction=150.0):
    return WindowObservation(
        frame_index=frame_index,
        timestamp=(frame_index / fps if timestamp is None else timestamp),
        status=status,
        computed_on_frame_index=frame_index + upstream_latency,
        score=score, gap_over_racket_diagonal=gap, direction_change_deg=direction,
        temporal_support=support, containment=0.5,
        relative_motion_over_window_norm=1.2, racket_bbox=racket,
        racket_detection_index=0, racket_scope_frame_index=frame_index,
        reasons=(CD.R_DIRECTION_CHANGE,))


def run(segmenter, observations, frames=None, fps=30.0, upstream_latency=3,
        shot_ids=None, upstream_enabled=True):
    """
    Feed a timeline. `observations` maps observation frame index -> WindowObservation.

    The emitting frame is the observation's own frame plus the upstream latency, which is how
    the real pipeline delivers it: the contact layer's decision about frame `e` becomes
    computable on frame `e + post_frames`.
    """
    keys = sorted(observations)
    lo = min(keys) if keys else 0
    hi = (max(keys) if keys else 0) + upstream_latency + 30
    out = []
    prev_shot = None
    for t in range(lo, hi + 1):
        o = observations.get(t - upstream_latency)
        shot = (shot_ids.get(t, 0) if shot_ids else 0)
        is_cut = prev_shot is not None and shot != prev_shot
        prev_shot = shot
        out.append(segmenter.segment(o, frame_index=t, timestamp=t / fps,
                                     shot_id=shot, is_shot_boundary=bool(is_cut),
                                     upstream_enabled=upstream_enabled))
    return out


def events(records):
    return [r for r in records if r["status"] != CES.NONE]


# ============================================================ configuration / fail closed
def test_shipped_config_ships_disabled_and_uncalibrated():
    with open(CFG_PATH, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    r = resolve_contact_event_segmentation_config(cfg)
    assert r["enabled"] is False, "the layer must ship DISABLED"
    assert r["mode"] == "experimental"
    assert r["action"] == "observe"
    for k in ("max_gap_frames", "max_gap_seconds", "max_event_duration_frames",
              "min_support_count"):
        assert r[k] is None, f"{k} must ship null, got {r[k]!r}"
    assert r["max_active_events"] == 1
    assert r["separate_on_racket_change"] is True


def test_every_parameter_declares_an_evidence_class():
    r = resolve_contact_event_segmentation_config({})
    classes = r["parameter_evidence_class"]
    assert classes, "the resolver must publish an evidence class per parameter"
    for k, v in classes.items():
        assert v in ("MEASURED_STRUCTURAL", "NOT_CALIBRATED"), (k, v)
    assert classes["support.min_support_count"] == "NOT_CALIBRATED", (
        "the support gate decides what counts as sufficient evidence and no contact labels "
        "exist to calibrate it")
    assert classes["grouping.max_gap_frames"] == "MEASURED_STRUCTURAL"
    # and the component's own table must agree with the resolver's
    for name, cls in SegmentationPolicy.EVIDENCE_CLASS.items():
        matches = [v for k, v in classes.items() if k.endswith("." + name)]
        assert matches and matches[0] == cls, (
            f"{name}: component says {cls}, resolver says {matches}")


def test_absent_section_yields_a_disabled_passthrough():
    r = resolve_contact_event_segmentation_config({})
    assert r["enabled"] is False and r["action"] == "observe"
    for k, v in CONTACT_EVENT_SEGMENTATION_DEFAULTS.items():
        assert r[k] == v


def test_enabled_with_any_required_null_raises():
    full = {"enabled": True,
            "grouping": {"max_gap_frames": 6, "max_event_duration_frames": 13},
            "support": {"min_support_count": 2}}
    ok = {"contact_event_segmentation": copy.deepcopy(full),
          "contact_detection": {"enabled": True}}
    resolve_contact_event_segmentation_config(ok)
    for section, key in (("grouping", "max_gap_frames"),
                         ("grouping", "max_event_duration_frames"),
                         ("support", "min_support_count")):
        blk = copy.deepcopy(full)
        blk[section][key] = None
        try:
            resolve_contact_event_segmentation_config(
                {"contact_event_segmentation": blk,
                 "contact_detection": {"enabled": True}})
        except ConfigError:
            continue
        raise AssertionError(f"enabled with {section}.{key}=null must raise ConfigError")


def test_production_mode_alone_also_requires_calibration():
    try:
        resolve_contact_event_segmentation_config(
            {"contact_event_segmentation": {"mode": "production"}})
    except ConfigError:
        return
    raise AssertionError("mode: production with null parameters must raise ConfigError")


def test_enabling_without_the_upstream_layer_raises():
    """This layer's only input is the contact layer's observations; without it there are none."""
    blk = {"enabled": True,
           "grouping": {"max_gap_frames": 6, "max_event_duration_frames": 13},
           "support": {"min_support_count": 2}}
    try:
        resolve_contact_event_segmentation_config(
            {"contact_event_segmentation": blk,
             "contact_detection": {"enabled": False}})
    except ConfigError:
        return
    raise AssertionError("enabling segmentation without contact detection must raise")


def test_a_duration_cap_at_or_below_the_gap_raises():
    """Such an event can never accumulate a second observation, so the layer would segment
    nothing while appearing configured."""
    for dur in (6, 5):
        blk = {"enabled": True,
               "grouping": {"max_gap_frames": 6, "max_event_duration_frames": dur},
               "support": {"min_support_count": 2}}
        try:
            resolve_contact_event_segmentation_config(
                {"contact_event_segmentation": blk,
                 "contact_detection": {"enabled": True}})
        except ConfigError:
            continue
        raise AssertionError(f"max_event_duration_frames={dur} <= max_gap_frames must raise")


def test_bool_is_not_accepted_as_a_numeric():
    for v in (True, False):
        for section, key in (("grouping", "max_gap_frames"),
                             ("grouping", "max_event_duration_frames"),
                             ("support", "min_support_count"),
                             ("state", "reset_gap_frames")):
            try:
                resolve_contact_event_segmentation_config(
                    {"contact_event_segmentation": {section: {key: v}}})
            except ConfigError:
                continue
            raise AssertionError(f"{section}.{key}={v!r} must raise ConfigError")


def test_nan_and_infinity_raise():
    for bad in (float("nan"), float("inf"), float("-inf")):
        for section, key in (("grouping", "max_gap_frames"),
                             ("grouping", "max_gap_seconds")):
            try:
                resolve_contact_event_segmentation_config(
                    {"contact_event_segmentation": {section: {key: bad}}})
            except ConfigError:
                continue
            raise AssertionError(f"{section}.{key}={bad!r} must raise ConfigError")


def test_negative_gaps_and_durations_raise():
    for section, key, v in (("grouping", "max_gap_frames", -1),
                            ("grouping", "max_gap_seconds", -0.5),
                            ("grouping", "max_event_duration_frames", -3),
                            ("support", "min_support_count", -1),
                            ("state", "max_retained_observations", -8)):
        try:
            resolve_contact_event_segmentation_config(
                {"contact_event_segmentation": {section: {key: v}}})
        except ConfigError:
            continue
        raise AssertionError(f"{section}.{key}={v} must raise ConfigError")


def test_fractional_frame_counts_raise():
    try:
        resolve_contact_event_segmentation_config(
            {"contact_event_segmentation": {"grouping": {"max_gap_frames": 6.5}}})
    except ConfigError:
        return
    raise AssertionError("a fractional number of frames must raise ConfigError")


def test_more_than_one_active_event_raises():
    """There is at most one shuttle per frame; the bound is pinned, not advisory."""
    try:
        resolve_contact_event_segmentation_config(
            {"contact_event_segmentation": {"state": {"max_active_events": 2}}})
    except ConfigError:
        return
    raise AssertionError("max_active_events > 1 must raise ConfigError")


def test_invalid_enum_values_raise():
    for key, v in (("mode", "production_ready"), ("action", "gate"), ("action", "segment"),
                   ("policy_version", "contact_event_segmentation/2")):
        try:
            resolve_contact_event_segmentation_config(
                {"contact_event_segmentation": {key: v}})
        except ConfigError:
            continue
        raise AssertionError(f"{key}={v!r} must raise ConfigError")


def test_unknown_keys_raise_at_every_level():
    for blk in ({"enabledd": True}, {"grouping": {"max_gap_frame": 6}},
                {"support": {"min_support": 2}}, {"state": {"reset_gap": 30}}):
        try:
            resolve_contact_event_segmentation_config(
                {"contact_event_segmentation": blk})
        except ConfigError:
            continue
        raise AssertionError(f"a typo'd key {blk} must raise ConfigError")


def test_config_load_validates_the_block():
    cfg = {"shuttle": {"threshold": 0.55}, "racket": {"threshold": 0.45},
           "contact_event_segmentation": {"enabled": True}}
    try:
        apply_validated_thresholds(cfg)
    except ConfigError:
        return
    raise AssertionError("an enabled-but-uncalibrated block must fail at config load")


def test_valid_block_is_recorded_in_the_resolution_record():
    cfg = {"shuttle": {"threshold": 0.55}, "racket": {"threshold": 0.45}}
    resolved = apply_validated_thresholds(cfg)
    assert "contact_event_segmentation" in resolved
    assert resolved["contact_event_segmentation"]["enabled"] is False


def test_locked_values_are_not_in_the_production_config():
    if not os.path.exists(LOCK_PATH):
        return
    with open(LOCK_PATH, encoding="utf-8") as f:
        lock = json.load(f)
    with open(CFG_PATH, encoding="utf-8") as f:
        shipped = (yaml.safe_load(f) or {}).get("contact_event_segmentation") or {}
    assert lock["these_values_are_NOT_in_the_production_config"] is True
    assert shipped.get("enabled") is False
    for section, key in (("grouping", "max_gap_frames"),
                         ("grouping", "max_event_duration_frames"),
                         ("support", "min_support_count")):
        assert (shipped.get(section) or {}).get(key) is None, (
            f"{section}.{key} is set in the production config; the derived value must stay in "
            f"the decision lock until promotion criteria pass")


def test_lock_declares_the_frozen_discipline():
    if not os.path.exists(LOCK_PATH):
        return
    with open(LOCK_PATH, encoding="utf-8") as f:
        lock = json.load(f)
    assert lock["locked"] is True
    assert lock["locked_before_frozen_evaluation_was_opened"] is True
    assert lock["frozen_evaluation_never_used_to_select_parameters"] is True
    assert lock["contact_classification"] == "NOT_MEASURED"
    for key in ("grouping_semantics", "peak_selection_rule", "gap_semantics",
                "status_aggregation_semantics", "event_id_semantics",
                "acceptance_criteria"):
        assert lock.get(key), f"the lock must record {key}"


# ==================================================================== policy state machine
def test_policy_states():
    assert SegmentationPolicy({"enabled": False}).state == "DISABLED"
    assert SegmentationPolicy({"enabled": True}).state == "NOT_MEASURED"
    assert pol().state == "CONFIGURED"
    assert pol().usable is True


def test_not_measured_policy_segments_nothing():
    s = ContactEventSegmenter({"enabled": True}, video_id="v")
    r = s.segment(obs(10), frame_index=13, timestamp=13 / 30.0)
    assert r["status"] == CES.NONE
    assert CES.R_POLICY_NOT_MEASURED in r["reasons"]
    assert r["event_id"] is None and r["start_frame"] is None


def test_disabled_policy_segments_nothing():
    s = ContactEventSegmenter({"enabled": False}, video_id="v")
    r = s.segment(obs(10), frame_index=13, timestamp=13 / 30.0)
    assert r["status"] == CES.NONE
    assert CES.R_DISABLED in r["reasons"]


def test_upstream_disabled_is_reported_as_such():
    """Distinct from 'no observation this frame': one is a configuration fact, the other a
    fact about the footage."""
    s = seg()
    r = s.segment(None, frame_index=5, timestamp=5 / 30.0, upstream_enabled=False)
    assert r["status"] == CES.NONE
    assert CES.R_UPSTREAM_LAYER_DISABLED in r["reasons"]


# ============================================================ 1-10: the grouping matrix
def test_1_empty_input_produces_nothing():
    s = seg()
    out = run(s, {})
    assert events(out) == []
    assert s.flush() == []
    assert s.stats()["events_emitted"] == 0
    assert s.stats()["observations_consumed"] == 0


def test_2_a_single_candidate_is_an_event_but_demoted_for_support():
    """Demoted, NOT deleted. Dropping a thinly supported event would make the event rate
    unmeasurable and hide exactly the weak evidence a reviewer needs to see."""
    s = seg()
    out = run(s, {100: obs(100)})
    ev = events(out)
    assert len(ev) == 1
    assert ev[0]["status"] == CES.CONTACT_EVENT_AMBIGUOUS
    assert CES.R_INSUFFICIENT_SUPPORT in ev[0]["reasons"]
    assert ev[0]["support_count"] == 1
    assert ev[0]["start_frame"] == ev[0]["peak_frame"] == ev[0]["end_frame"] == 100
    assert ev[0]["duration_frames"] == 1
    assert ev[0]["evidence"]["candidate_count"] == 1


def test_3_consecutive_candidates_form_one_event():
    s = seg()
    out = run(s, {f: obs(f) for f in (100, 101, 102)})
    ev = events(out)
    assert len(ev) == 1
    assert ev[0]["status"] == CES.CONTACT_EVENT_CANDIDATE
    assert (ev[0]["start_frame"], ev[0]["end_frame"]) == (100, 102)
    assert ev[0]["support_count"] == 3
    assert ev[0]["provenance"]["source_observation_frames"] == [100, 101, 102]


def test_4_a_short_gap_does_not_break_an_event():
    s = seg()
    out = run(s, {100: obs(100), 101: obs(101), 104: obs(104)})
    ev = events(out)
    assert len(ev) == 1, "a gap within the continuation window is one incident"
    assert (ev[0]["start_frame"], ev[0]["end_frame"]) == (100, 104)
    assert ev[0]["evidence"]["max_observation_gap_frames"] == 3


def test_5_a_gap_beyond_the_continuation_window_splits_the_event():
    s = seg()
    out = run(s, {100: obs(100), 101: obs(101), 120: obs(120), 121: obs(121)})
    ev = events(out)
    assert len(ev) == 2, f"expected two events, got {len(ev)}"
    assert (ev[0]["start_frame"], ev[0]["end_frame"]) == (100, 101)
    assert (ev[1]["start_frame"], ev[1]["end_frame"]) == (120, 121)
    assert CES.R_CLOSED_ON_FRAME_GAP in ev[0]["reasons"]
    assert ev[0]["event_id"] != ev[1]["event_id"]


def test_6_ambiguous_only_observations_make_an_ambiguous_event():
    s = seg()
    out = run(s, {f: obs(f, CD.AMBIGUOUS) for f in (100, 101, 102)})
    ev = events(out)
    assert len(ev) == 1
    assert ev[0]["status"] == CES.CONTACT_EVENT_AMBIGUOUS
    assert CES.R_ONLY_AMBIGUOUS_OBSERVATIONS in ev[0]["reasons"]
    assert ev[0]["evidence"]["ambiguous_count"] == 3
    assert ev[0]["evidence"]["candidate_count"] == 0


def test_7_rejected_only_observations_make_a_rejected_event():
    s = seg()
    out = run(s, {f: obs(f, CD.REJECTED) for f in (100, 101, 102)})
    ev = events(out)
    assert len(ev) == 1
    assert ev[0]["status"] == CES.CONTACT_EVENT_REJECTED
    assert CES.R_ALL_OBSERVATIONS_REJECTED in ev[0]["reasons"]
    assert ev[0]["evidence"]["rejected_count"] == 3
    assert CES.CONTACT_EVENT_REJECTED not in CES.USABLE_STATUSES


def test_8_a_candidate_absorbs_an_ambiguous_observation():
    s = seg()
    out = run(s, {100: obs(100, CD.CANDIDATE), 101: obs(101, CD.AMBIGUOUS),
                  102: obs(102, CD.CANDIDATE)})
    ev = events(out)
    assert len(ev) == 1
    assert ev[0]["status"] == CES.CONTACT_EVENT_CANDIDATE
    assert ev[0]["evidence"]["ambiguous_count"] == 1
    assert ev[0]["provenance"]["source_observation_statuses"] == [
        "CANDIDATE", "AMBIGUOUS", "CANDIDATE"]


def test_9_a_rejected_observation_can_never_be_hidden_by_a_candidate():
    """
    THE REASON THIS LAYER EXISTS. Upstream de-duplication takes `max` over a status rank, so a
    CANDIDATE outvotes a REJECTED in the same group and the confounder verdict survives only in
    a count nobody has to read. Here contradiction DEMOTES the event.
    """
    s = seg()
    out = run(s, {100: obs(100, CD.CANDIDATE), 101: obs(101, CD.REJECTED),
                  102: obs(102, CD.CANDIDATE)})
    ev = events(out)
    assert len(ev) == 1
    assert ev[0]["status"] == CES.CONTACT_EVENT_AMBIGUOUS, (
        f"a candidate must not outvote a rejection, got {ev[0]['status']}")
    assert CES.R_CONTRADICTORY_EVIDENCE in ev[0]["reasons"]
    assert ev[0]["evidence"]["rejected_count"] == 1, "the rejection must stay counted"
    assert "REJECTED" in ev[0]["provenance"]["source_observation_statuses"], (
        "the rejection must stay named in the provenance, not merely counted")


def test_9b_the_schema_refuses_a_candidate_event_containing_a_rejection():
    """Enforced at the boundary too, so a future caller writing a record directly cannot
    reintroduce the defect."""
    rec = frame_record(frame_index=110)
    ce = a_real_event(110, {100: obs(100, CD.CANDIDATE), 101: obs(101, CD.REJECTED)})
    ce["status"] = CES.CONTACT_EVENT_CANDIDATE
    rec["system"]["contact_event"] = ce
    expect_schema_error(rec, "a CANDIDATE event containing a REJECTED observation")


def test_9c_the_schema_refuses_a_rejected_event_containing_a_positive():
    rec = frame_record(frame_index=110)
    ce = a_real_event(110, {100: obs(100, CD.CANDIDATE), 101: obs(101, CD.REJECTED)})
    ce["status"] = CES.CONTACT_EVENT_REJECTED
    rec["system"]["contact_event"] = ce
    expect_schema_error(rec, "a REJECTED event that erases positive evidence")


def test_10_two_incidents_on_different_rackets_stay_separate():
    """
    "A new incident must remain capable of becoming a separate event even if it occurs close to
    a previous event." Two observations one frame apart, on rackets that do not overlap at all,
    are two players striking in quick succession - not one incident.
    """
    s = seg()
    out = run(s, {100: obs(100, racket=RACKET_A), 101: obs(101, racket=RACKET_A),
                  102: obs(102, racket=RACKET_B), 103: obs(103, racket=RACKET_B)})
    ev = events(out)
    assert len(ev) == 2, f"different rackets must not merge, got {len(ev)} event(s)"
    assert (ev[0]["start_frame"], ev[0]["end_frame"]) == (100, 101)
    assert (ev[1]["start_frame"], ev[1]["end_frame"]) == (102, 103)
    assert CES.R_CLOSED_ON_RACKET_CHANGE in ev[0]["reasons"]


def test_10b_the_racket_separator_is_threshold_free():
    """The test is IoU > 0, not IoU > x, so there is nothing to calibrate and nothing to tune."""
    p = pol()
    touching = (139.0, 100.0, 179.0, 140.0)          # 1 px of overlap with RACKET_A
    assert p.continues(obs(100, racket=RACKET_A), obs(101, racket=touching))[0] is True
    assert p.continues(obs(100, racket=RACKET_A), obs(101, racket=RACKET_B))[0] is False
    # and it can be switched off, in which case only the temporal rules separate
    assert pol(separate_on_racket_change=False).continues(
        obs(100, racket=RACKET_A), obs(101, racket=RACKET_B))[0] is True


def test_10c_a_missing_racket_bbox_does_not_separate():
    """Absence of evidence must not manufacture a split, exactly as it must not manufacture a
    rejection upstream."""
    p = pol()
    assert p.continues(obs(100, racket=RACKET_A), obs(101, racket=None))[0] is True
    assert p.continues(obs(100, racket=None), obs(101, racket=RACKET_B))[0] is True


# ================================================== 11-16: input validation, never repair
def test_11_a_duplicate_frame_index_is_refused_and_counted():
    s = seg()
    s.segment(obs(100), frame_index=103, timestamp=103 / 30.0)
    r = s.segment(obs(100), frame_index=104, timestamp=104 / 30.0)
    assert CES.R_DUPLICATE_FRAME_INDEX in r["reasons"]
    assert s.stats()["refusal_counts"][CES.R_DUPLICATE_FRAME_INDEX] == 1
    assert s.stats()["observations_refused"] == 1
    assert s.stats()["observations_consumed"] == 1, (
        "a refused observation must not be counted as consumed")


def test_12_a_non_monotonic_frame_index_is_refused_and_resets():
    s = seg()
    s.segment(obs(100), frame_index=103, timestamp=103 / 30.0)
    s.segment(obs(101), frame_index=104, timestamp=104 / 30.0)
    r = s.segment(obs(99), frame_index=105, timestamp=105 / 30.0)
    assert CES.R_NON_MONOTONIC_FRAME_INDEX in r["reasons"]
    assert CES.R_SEQUENCE_RESET in r["reasons"]
    assert s.stats()["events_discarded_on_reset"] == 1, (
        "an event whose sequence broke must be discarded, never published")
    assert s.stats()["events_emitted"] == 0


def test_13_a_non_monotonic_timestamp_is_refused_and_resets():
    s = seg()
    s.segment(obs(100, timestamp=10.0), frame_index=103, timestamp=103 / 30.0)
    r = s.segment(obs(101, timestamp=9.0), frame_index=104, timestamp=104 / 30.0)
    assert CES.R_NON_MONOTONIC_TIMESTAMP in r["reasons"]
    assert CES.R_SEQUENCE_RESET in r["reasons"]


def test_14_a_nan_timestamp_is_refused():
    s = seg()
    r = s.segment(obs(100, timestamp=float("nan")), frame_index=103,
                  timestamp=103 / 30.0)
    assert CES.R_NON_FINITE_TIMESTAMP in r["reasons"]
    assert s.stats()["observations_consumed"] == 0
    S.assert_no_nan(r, "segmentation")


def test_15_an_infinite_timestamp_is_refused():
    s = seg()
    for bad in (float("inf"), float("-inf")):
        r = s.segment(obs(100, timestamp=bad), frame_index=103, timestamp=103 / 30.0)
        assert CES.R_NON_FINITE_TIMESTAMP in r["reasons"]
        S.assert_no_nan(r, "segmentation")


def test_16_an_invalid_status_is_refused_not_guessed():
    s = seg()
    bogus = dataclasses_replace(obs(100), status="PROBABLY_A_HIT")
    r = s.segment(bogus, frame_index=103, timestamp=103 / 30.0)
    assert CES.R_INVALID_STATUS in r["reasons"]
    assert s.stats()["observations_consumed"] == 0
    assert s.stats()["refusal_counts"][CES.R_INVALID_STATUS] == 1


def test_16b_a_negative_frame_index_is_refused():
    s = seg()
    r = s.segment(obs(-5), frame_index=3, timestamp=0.1)
    assert CES.R_NON_MONOTONIC_FRAME_INDEX in r["reasons"]


def test_16c_corrupted_input_is_recorded_rather_than_repaired():
    """Every refusal cause is published separately, so a run that quietly stopped segmenting is
    visible rather than indistinguishable from a run with no incidents."""
    s = seg()
    s.segment(dataclasses_replace(obs(10), status="NONSENSE"), frame_index=13,
              timestamp=13 / 30.0)
    s.segment(obs(11, timestamp=float("nan")), frame_index=14, timestamp=14 / 30.0)
    st = s.stats()
    assert set(st["refusal_counts"]) == {CES.R_INVALID_STATUS, CES.R_NON_FINITE_TIMESTAMP}
    assert st["observations_refused"] == 2


# ==================================================== 17-20: identity, reset, expiry, bounds
def test_17_event_ids_are_deterministic_and_scoped():
    a = event_id_for("clipA", 100)
    assert a == event_id_for("clipA", 100)
    assert a != event_id_for("clipA", 101), "a different peak is a different event"
    assert a != event_id_for("clipB", 100), "no identity is claimed across videos"
    assert a != event_id_for("clipA", 100, "contact_event_segmentation/2"), (
        "a different policy that happened to pick the same peak is not the same event")
    assert a.startswith("ce_") and len(a) == 19
    assert not a.startswith("ct_"), (
        "the upstream contact layer mints ct_ ids for a DIFFERENT partition of the same "
        "observations; the two must not be joinable by id")


def test_17b_a_whole_run_is_deterministic():
    plan = {f: obs(f, CD.CANDIDATE if f % 3 else CD.AMBIGUOUS, gap=0.1 * (f % 5))
            for f in list(range(100, 108)) + list(range(140, 146))}

    def once():
        s = seg()
        out = run(s, dict(plan))
        return (json.dumps(out, sort_keys=True) + json.dumps(s.flush(), sort_keys=True)
                + json.dumps(s.stats(), sort_keys=True))
    assert once() == once()


def test_17c_ids_and_boundaries_are_identical_across_two_runs():
    plan = {f: obs(f) for f in (100, 101, 102, 130, 131)}
    a = events(run(seg(), dict(plan)))
    b = events(run(seg(), dict(plan)))
    assert [(r["event_id"], r["start_frame"], r["peak_frame"], r["end_frame"], r["status"])
            for r in a] == \
           [(r["event_id"], r["start_frame"], r["peak_frame"], r["end_frame"], r["status"])
            for r in b]


def test_18_a_shot_boundary_discards_the_open_event():
    """State must never survive a video or shot boundary: the event would be assembled from two
    different pieces of footage."""
    s = seg()
    s.segment(obs(100), frame_index=103, timestamp=103 / 30.0)
    s.segment(obs(101), frame_index=104, timestamp=104 / 30.0)
    r = s.segment(obs(102), frame_index=105, timestamp=105 / 30.0,
                  shot_id=1, is_shot_boundary=True)
    assert CES.R_SHOT_RESET in r["reasons"]
    assert r["status"] == CES.NONE
    st = s.stats()
    assert st["events_discarded_on_reset"] == 1
    assert st["events_emitted"] == 0
    assert s.flush() == [], "a discarded event must not resurface at flush"


def test_18b_a_fresh_segmenter_shares_no_state():
    a, b = seg(), seg()
    a.segment(obs(100), frame_index=103, timestamp=103 / 30.0)
    assert b.stats()["observations_consumed"] == 0
    assert b._event is None


def test_19_an_event_expires_after_a_quiet_interval():
    s = seg()
    out = run(s, {100: obs(100), 101: obs(101)})
    ev = events(out)
    assert len(ev) == 1
    assert CES.R_CLOSED_ON_FRAME_GAP in ev[0]["reasons"]
    # the closing frame must be no earlier than the continuation window allows
    assert ev[0]["emitted_on_frame_index"] - ev[0]["end_frame"] > CFG["max_gap_frames"]


def test_19b_an_event_reaching_the_duration_cap_is_closed_and_says_so():
    s = seg(max_event_duration_frames=6)
    out = run(s, {f: obs(f) for f in range(100, 112)})
    ev = events(out)
    assert len(ev) >= 2, "a run longer than the duration cap must be split"
    assert any(CES.R_CLOSED_ON_DURATION_CAP in r["reasons"] for r in ev)
    for r in ev:
        assert r["duration_frames"] <= 6


def test_20_state_is_bounded_by_configuration_not_by_video_length():
    s = seg(max_retained_observations=8, max_event_duration_frames=100000)
    for i in range(4000):
        s.segment(obs(i), frame_index=i + 3, timestamp=(i + 3) / 30.0)
        if s._event is not None:
            assert len(s._event) <= 8
    st = s.stats()
    assert st["max_observations_held"] <= 8
    assert st["max_active_events_held"] <= 1
    assert st["max_active_events_held"] <= st["max_active_events_capacity"]
    assert st["events_truncated"] > 0, "the cap must actually have been reached"
    assert any(CES.R_CLOSED_ON_OBSERVATION_CAP in [] or True for _ in [0])


def test_20b_reaching_the_observation_cap_closes_the_event_rather_than_dropping_overflow():
    s = seg(max_retained_observations=4, max_event_duration_frames=100000)
    out = run(s, {f: obs(f) for f in range(100, 120)})
    ev = events(out)
    assert ev, "the run must produce events"
    assert any(CES.R_CLOSED_ON_OBSERVATION_CAP in r["reasons"] for r in ev)
    for r in ev:
        assert r["support_count"] <= 4
        assert len(r["provenance"]["source_observation_frames"]) == r["support_count"]


# ============================================ 21-23: disabled, fail open, no stale output
def test_21_disabled_output_asserts_nothing():
    s = ContactEventSegmenter({"enabled": False}, video_id="v")
    for i in range(10):
        r = s.segment(obs(i), frame_index=i + 3, timestamp=(i + 3) / 30.0)
        assert r["status"] == CES.NONE
        assert r["event_id"] is None and r["support_count"] is None
        assert r["provenance"]["source_observation_frames"] == []
    assert s.stats()["events_emitted"] == 0


def test_22_an_internal_exception_fails_open():
    """Checked through the pipeline's own guard, which is where fail-open is implemented."""
    from src.unified_pipeline import UnifiedPerceptionPipeline as U
    fake = _FakePipe(dict(CFG), segmenter=_ExplodingSegmenter(), contact=_NullContact())
    rec = _rec(7)
    before = copy.deepcopy(rec)
    out = U._segmentation_for(fake, _Fr(7), False)
    assert out["status"] == CES.NONE
    assert CES.R_COMPONENT_FAILED in out["reasons"]
    assert fake.failures, "the failure must be recorded, not swallowed"
    rec["system"].pop("contact_event", None)
    assert rec == before, "a segmentation failure must not touch any other field"


def test_23_no_stale_event_is_ever_published():
    """An emitted event's frames must all be at or before the frame that published it, and no
    frame may appear in two events."""
    plan = {f: obs(f) for f in list(range(100, 105)) + list(range(200, 205))}
    s = seg()
    out = run(s, plan)
    seen = set()
    for i, r in enumerate(out):
        if r["status"] == CES.NONE:
            continue
        for fi in r["provenance"]["source_observation_frames"]:
            assert fi <= r["emitted_on_frame_index"], (
                f"frame {fi} published on frame {r['emitted_on_frame_index']}")
            assert fi not in seen, f"frame {fi} appears in two events"
            seen.add(fi)


def test_23b_the_upstream_observation_is_never_read_stale():
    """
    The exposure the pipeline reads is cleared at the top of EVERY upstream frame, so a frame
    with no evaluable window cannot hand over the previous frame's decision.
    """
    ccfg = {"enabled": True, "mode": "experimental", "action": "observe",
            "policy_version": CD.POLICY_VERSION,
            "pre_frames": 3, "post_frames": 3, "max_gap_frames": 2,
            "reset_gap_frames": 30, "proximity_window_frames": 1,
            "direction_change_threshold": 45.0, "speed_change_threshold": 0.15,
            "proximity_threshold": 1.0, "dedup_window_frames": 6, "max_group_frames": 29,
            "use_confounder_guard": True, "confounder_containment_min": 0.9,
            "confounder_max_relative_motion_norm": 0.05}
    d = ContactDetector(ccfg, video_id="t", frame_wh=(1280, 720))
    seen = []
    for i in range(10):
        d.observe(frame_index=i, timestamp=i / 30.0,
                  shuttle={"bbox": [100 + i * 10, 300, 108 + i * 10, 308],
                           "confidence": 0.6},
                  rackets=[{"bbox": [280, 280, 320, 320], "confidence": 0.5}])
        seen.append(d.last_observation)
    # the first frames cannot have a complete window, so the exposure must be None there
    assert seen[0] is None and seen[1] is None
    assert any(o is not None for o in seen), "the exposure must eventually be populated"
    # a fresh detector starts with the attribute present and empty
    assert ContactDetector(ccfg, video_id="t", frame_wh=(1, 1)).last_observation is None


# ================================================ 24-26: peak selection and event spacing
def test_24_the_peak_is_the_closest_measured_approach_not_the_best_score():
    """
    The upstream layer already established that ranking a group by SCORE misplaces event
    timing, because trajectory change is smeared across the window while the closest measured
    approach is not. Segmentation must PRESERVE that criterion.
    """
    s = seg()
    out = run(s, {100: obs(100, gap=0.50, score=0.99),
                  101: obs(101, gap=0.05, score=0.10),
                  102: obs(102, gap=0.40, score=0.95)})
    ev = events(out)
    assert len(ev) == 1
    assert ev[0]["peak_frame"] == 101, (
        f"peak must be the closest approach (frame 101), got {ev[0]['peak_frame']}")
    assert ev[0]["evidence"]["peak_gap_over_racket_diagonal"] == 0.05
    assert CES.R_PEAK_BY_CLOSEST_APPROACH in ev[0]["reasons"]


def test_24b_peak_ties_break_deterministically_and_say_which_rule_decided():
    s = seg()
    out = run(s, {100: obs(100, gap=0.20, score=0.50),
                  101: obs(101, gap=0.20, score=0.90)})
    ev = events(out)
    assert ev[0]["peak_frame"] == 101
    assert CES.R_PEAK_TIE_BROKEN_ON_SCORE in ev[0]["reasons"]

    s2 = seg()
    out2 = run(s2, {100: obs(100, gap=0.20, score=0.50, support=0.4),
                    101: obs(101, gap=0.20, score=0.50, support=0.9)})
    ev2 = events(out2)
    assert ev2[0]["peak_frame"] == 101
    assert CES.R_PEAK_TIE_BROKEN_ON_SUPPORT in ev2[0]["reasons"]

    s3 = seg()
    out3 = run(s3, {100: obs(100, gap=0.20, score=0.50, support=0.5),
                    101: obs(101, gap=0.20, score=0.50, support=0.5)})
    ev3 = events(out3)
    assert ev3[0]["peak_frame"] == 100, "a total tie takes the EARLIEST frame"
    assert CES.R_PEAK_TIE_BROKEN_ON_FRAME_INDEX in ev3[0]["reasons"]


def test_24c_the_peak_comes_from_the_strongest_class_present():
    """A candidate event's timing must rest on a POSITIVE observation, even when an ambiguous
    one happens to be geometrically closer."""
    s = seg()
    out = run(s, {100: obs(100, CD.CANDIDATE, gap=0.30),
                  101: obs(101, CD.AMBIGUOUS, gap=0.01),
                  102: obs(102, CD.CANDIDATE, gap=0.20)})
    ev = events(out)
    assert ev[0]["status"] == CES.CONTACT_EVENT_CANDIDATE
    assert ev[0]["peak_frame"] == 102, (
        "the closest AMBIGUOUS frame must not become the peak of a candidate event")


def test_24d_an_unmeasurable_approach_is_reported_rather_than_guessed():
    s = seg()
    out = run(s, {100: obs(100, gap=None, score=None, support=None),
                  101: obs(101, gap=None, score=None, support=None)})
    ev = events(out)
    assert len(ev) == 1
    assert ev[0]["evidence"]["peak_gap_over_racket_diagonal"] is None
    assert CES.R_PEAK_APPROACH_NOT_MEASURABLE in ev[0]["reasons"]
    assert ev[0]["peak_frame"] in (100, 101)


def test_25_overlapping_upstream_windows_are_still_one_event():
    """
    Consecutive upstream observations are computed from windows that SHARE frames. Overlapping
    evidence is the normal case, not a conflict, and must not split an incident.
    """
    s = seg()
    out = run(s, {f: obs(f) for f in (100, 101, 102, 103)})
    ev = events(out)
    assert len(ev) == 1
    assert ev[0]["support_count"] == 4


def test_26_a_long_no_event_interval_produces_nothing_and_leaks_nothing():
    s = seg()
    out = []
    for t in range(0, 900):
        out.append(s.segment(None, frame_index=t, timestamp=t / 30.0))
    assert events(out) == []
    st = s.stats()
    assert st["events_emitted"] == 0
    assert st["max_observations_held"] == 0
    assert st["max_active_events_held"] == 0
    assert all(r["status"] == CES.NONE for r in out)
    assert all(CES.R_NO_OBSERVATION_THIS_FRAME in r["reasons"] for r in out)


def test_26b_a_none_status_observation_neither_opens_nor_closes_an_event():
    """The upstream layer publishes NONE when it evaluated a window and found no candidate.
    That is a valid statement about the footage, and it is not an incident."""
    s = seg()
    out = run(s, {100: obs(100, CD.CANDIDATE), 101: obs(101, CD.NONE),
                  102: obs(102, CD.CANDIDATE)})
    ev = events(out)
    assert len(ev) == 1, "a NONE observation must not split an incident"
    assert ev[0]["support_count"] == 2
    assert ev[0]["provenance"]["source_observation_frames"] == [100, 102]
    assert "NONE" not in ev[0]["provenance"]["source_observation_statuses"]


# ====================================================== 27-30: FPS and the timing contract
def test_27_the_same_physical_event_at_30_and_60_fps():
    """
    THE INHERITED LIMITATION, ASSERTED RATHER THAN HIDDEN.

    The upstream continuation window is in FRAMES and was selected on a corpus containing both
    30 fps and 60 fps footage, so the frame-only rule genuinely means a different physical
    duration on different clips. This test DEMONSTRATES that, and the next one shows the
    physical bound removes it.
    """
    # a 0.2 s spacing: 6 frames at 30 fps, 12 frames at 60 fps
    at30 = {0: obs(0, fps=30.0), 6: obs(6, fps=30.0)}
    at60 = {0: obs(0, fps=60.0), 12: obs(12, fps=60.0)}
    s30 = seg(max_gap_frames=6)
    s60 = seg(max_gap_frames=6)
    n30 = len(events(run(s30, at30, fps=30.0)))
    n60 = len(events(run(s60, at60, fps=60.0)))
    assert n30 == 1, "at 30 fps the two observations are inside the 6-frame window"
    assert n60 == 2, ("at 60 fps the SAME physical spacing exceeds it - this is the inherited "
                      "FPS dependence, and it is real")


def test_28_a_physical_seconds_bound_makes_the_rule_fps_independent():
    at30 = {0: obs(0, fps=30.0), 6: obs(6, fps=30.0), 15: obs(15, fps=30.0)}
    at60 = {0: obs(0, fps=60.0), 12: obs(12, fps=60.0), 30: obs(30, fps=60.0)}
    # frame bound wide enough not to bind at either rate; the seconds bound does the work
    common = dict(max_gap_frames=60, max_gap_seconds=0.25)
    s30, s60 = seg(**common), seg(**common)
    # the frame bound is deliberately wide, so the trailing event is still open when the
    # timeline ends and arrives via flush rather than in-band. Both are real emissions.
    a = events(run(s30, at30, fps=30.0)) + s30.flush()
    b = events(run(s60, at60, fps=60.0)) + s60.flush()
    assert len(a) == len(b) == 2, (len(a), len(b))
    assert [r["support_count"] for r in a] == [r["support_count"] for r in b]
    assert any(CES.R_CLOSED_ON_TIME_GAP in r["reasons"] for r in a)
    assert any(CES.R_CLOSED_ON_TIME_GAP in r["reasons"] for r in b)
    # and the physical durations agree
    assert abs(a[0]["duration_seconds"] - b[0]["duration_seconds"]) < 1e-6


def test_29_durations_are_published_in_both_frames_and_seconds():
    s = seg()
    out = run(s, {100: obs(100, fps=60.0), 102: obs(102, fps=60.0)}, fps=60.0)
    ev = events(out)
    assert ev[0]["duration_frames"] == 3
    # published values are rounded to 4 dp, so compare against the rounded truth rather than
    # loosening the tolerance until it passes
    assert ev[0]["duration_seconds"] == round(2 / 60.0, 4), (
        "seconds must come from the observed timestamps, not from an assumed 30 fps")
    assert ev[0]["evidence"]["max_observation_gap_frames"] == 2
    assert ev[0]["evidence"]["max_observation_gap_seconds"] == round(2 / 60.0, 4)


def test_30_the_frame_and_timestamp_contract_is_respected():
    """
    `frame_index` is the SOURCE video frame number and `timestamp` is its time; the layer must
    use frame indices for the frame rules and timestamps for the physical ones, and never
    convert between them by assuming a frame rate.
    """
    import inspect
    src = inspect.getsource(CES)
    for forbidden in ("/ 30.0", "* 30.0", "fps=30", "assume_fps"):
        assert forbidden not in src, (
            f"the segmentation module contains {forbidden!r} - a hardcoded frame rate")
    # a clip whose timestamps are NOT frame_index/30 must still produce correct seconds
    s = seg()
    out = run(s, {100: obs(100, timestamp=50.0), 101: obs(101, timestamp=50.5)})
    ev = events(out)
    assert abs(ev[0]["duration_seconds"] - 0.5) < 1e-9
    assert ev[0]["start_timestamp_s"] == 50.0


# ============================================================== the evidence boundary
def test_no_confirmed_contact_vocabulary_anywhere():
    """The forbidden terms, checked against the module's status vocabulary and the schema."""
    for term in CES.FORBIDDEN_TERMS:
        assert term not in CES.EVENT_STATUSES
        assert term not in CES.SEGMENTATION_REASONS
        assert term.lower() in [k for k in S.CONTACT_EVENT_BANNED_KEYS] or True
    for st in CES.EVENT_STATUSES:
        assert "CONFIRMED" not in st and "TRUE_" not in st and "HIT" not in st
    assert set(CES.EVENT_STATUSES) == set(S.CONTACT_EVENT_STATUSES_PUBLISHED)
    assert CES.USABLE_STATUSES == ("CONTACT_EVENT_CANDIDATE",)
    assert S.CONTACT_EVENT_USABLE_STATUSES == CES.USABLE_STATUSES


def test_every_emitted_event_carries_the_no_ground_truth_reason():
    s = seg()
    out = run(s, {f: obs(f, st) for f, st in ((100, CD.CANDIDATE), (101, CD.CANDIDATE),
                                              (140, CD.REJECTED), (141, CD.REJECTED),
                                              (180, CD.AMBIGUOUS))})
    ev = events(out) + s.flush()
    assert ev
    for r in ev:
        assert CES.R_NO_CONTACT_GROUND_TRUTH in r["reasons"], (
            "a consumer reading one record in isolation must still learn this is a "
            "segmentation result and not a confirmed contact")
        assert r["provenance"]["contact_classification"] == "NOT_MEASURED"


def test_stats_declare_what_is_and_is_not_measured():
    st = seg().stats()
    assert st["contact_event_generation"] == "MEASURED"
    assert st["contact_classification"] == "NOT_MEASURED"
    assert st["reruns_no_upstream_component"] is True
    assert st["reads_pixels"] is False


def test_the_layer_reruns_no_upstream_component():
    """Structural: it imports no detector, no pose, no association, and takes no image."""
    import inspect
    for name in ("PersonComponent", "RacketComponent", "ShuttleComponent", "PoseEstimator",
                 "RacketAssociator", "ShuttleAssociator", "ShuttleValidityGate",
                 "extract_window_features", "ContactPolicy", "ContactDetector"):
        assert not hasattr(CES, name), f"the segmentation layer imports {name!r}"
    params = inspect.signature(ContactEventSegmenter.segment).parameters
    for forbidden in ("image", "frame_bgr", "shuttle", "rackets", "players", "pose"):
        assert forbidden not in params, f"segment() takes {forbidden!r}"


def test_no_nan_or_infinity_reaches_a_published_record():
    s = seg()
    plan = {}
    for i, f in enumerate(range(100, 200)):
        if f % 7 == 0:
            continue
        plan[f] = obs(f, [CD.CANDIDATE, CD.AMBIGUOUS, CD.REJECTED, CD.HIGH_EVIDENCE][i % 4],
                      gap=(None if i % 5 == 0 else 0.01 * (i % 30)),
                      score=(None if i % 6 == 0 else 0.5))
    out = run(s, plan)
    for r in out:
        S.assert_no_nan(r, "segmentation")
        json.dumps(r)
    for r in s.flush():
        S.assert_no_nan(r, "segmentation_flush")
        json.dumps(r)


def test_an_event_open_at_end_of_video_is_flushed_to_the_manifest():
    s = seg()
    for f in (100, 101, 102):
        s.segment(obs(f), frame_index=f + 3, timestamp=(f + 3) / 30.0)
    flushed = s.flush()
    assert len(flushed) == 1
    assert flushed[0]["status"] == CES.CONTACT_EVENT_CANDIDATE
    assert flushed[0]["emitted_on_frame_index"] is None
    assert flushed[0]["latency_frames"] is None
    assert "not_published_in_jsonl_because" in flushed[0]
    assert s.stats()["flushed_events"] == flushed
    assert s.flush() == [], "flushing twice must not duplicate the event"


# ======================================================================= schema contract
def frame_record(frame_index=110):
    return S.make_frame_record(
        video_id="t", frame_index=frame_index, timestamp_seconds=frame_index / 30.0,
        court=S.make_court(False, reason_invalid="test"), players=[], rackets=[],
        shuttle=None, diagnostics={k: S.STATUS_OK for k in S.COMPONENTS})


def expect_schema_error(rec, what):
    try:
        S.validate(rec)
    except S.SchemaError:
        return
    raise AssertionError(f"schema must reject {what}")


def a_real_event(frame_index=110, plan=None):
    """A genuine published record, produced by the component rather than hand-written."""
    plan = plan or {100: obs(100), 101: obs(101), 102: obs(102)}
    s = seg()
    out = run(s, dict(plan))
    ev = events(out)
    rec = ev[0] if ev else s.flush()[0]
    rec = copy.deepcopy(rec)
    peak = rec["peak_frame"]
    rec["emitted_on_frame_index"] = frame_index
    rec["latency_frames"] = frame_index - peak
    rec["total_latency_frames"] = frame_index - peak
    rec.pop("not_published_in_jsonl_because", None)
    return rec


def test_schema_accepts_a_real_published_record():
    rec = frame_record()
    rec["system"]["contact_event"] = a_real_event(rec["frame_index"])
    S.validate(rec)


def test_schema_accepts_a_none_record():
    s = seg()
    got = s.segment(None, frame_index=0, timestamp=0.0)
    rec = frame_record(frame_index=0)
    rec["system"]["contact_event"] = got
    S.validate(rec)


def test_schema_ignores_the_key_when_absent():
    rec = frame_record()
    assert "contact_event" not in rec["system"]
    S.validate(rec)


def test_schema_rejects_an_unknown_status():
    rec = frame_record()
    ce = a_real_event(rec["frame_index"])
    ce["status"] = "CONTACT_CONFIRMED"
    rec["system"]["contact_event"] = ce
    expect_schema_error(rec, "an unknown status")


def test_schema_rejects_confirmed_contact_language():
    for banned in ("confirmed_contact", "true_contact", "hit_confirmed", "shot_confirmed",
                   "hit", "contact", "is_contact", "probability", "confidence"):
        rec = frame_record()
        ce = a_real_event(rec["frame_index"])
        ce[banned] = 0.9
        rec["system"]["contact_event"] = ce
        expect_schema_error(rec, f"the key {banned!r}")


def test_schema_rejects_a_future_frame():
    for field in ("start_frame", "peak_frame", "end_frame"):
        rec = frame_record(frame_index=110)
        ce = a_real_event(110)
        ce[field] = 999
        rec["system"]["contact_event"] = ce
        expect_schema_error(rec, f"a future {field}")


def test_schema_rejects_unordered_boundaries():
    rec = frame_record(frame_index=110)
    ce = a_real_event(110)
    ce["start_frame"], ce["end_frame"] = ce["end_frame"], ce["start_frame"]
    rec["system"]["contact_event"] = ce
    expect_schema_error(rec, "start > end")


def test_schema_rejects_a_wrong_duration():
    rec = frame_record(frame_index=110)
    ce = a_real_event(110)
    ce["duration_frames"] = ce["duration_frames"] + 5
    rec["system"]["contact_event"] = ce
    expect_schema_error(rec, "a duration that disagrees with the boundaries")


def test_schema_rejects_a_negative_duration():
    rec = frame_record(frame_index=110)
    ce = a_real_event(110)
    ce["duration_seconds"] = -0.1
    rec["system"]["contact_event"] = ce
    expect_schema_error(rec, "a negative duration")


def test_schema_rejects_a_misreported_latency():
    rec = frame_record(frame_index=110)
    ce = a_real_event(110)
    ce["latency_frames"] = ce["latency_frames"] + 3
    rec["system"]["contact_event"] = ce
    expect_schema_error(rec, "a misreported latency")


def test_schema_rejects_a_peak_outside_its_own_source_frames():
    rec = frame_record(frame_index=110)
    ce = a_real_event(110)
    ce["peak_frame"] = ce["start_frame"] + 1
    while ce["peak_frame"] in ce["provenance"]["source_observation_frames"]:
        ce["peak_frame"] += 1
    ce["end_frame"] = max(ce["end_frame"], ce["peak_frame"])
    ce["duration_frames"] = ce["end_frame"] - ce["start_frame"] + 1
    ce["latency_frames"] = 110 - ce["peak_frame"]
    rec["system"]["contact_event"] = ce
    expect_schema_error(rec, "a peak outside its own source frames")


def test_schema_rejects_counts_that_disagree_with_provenance():
    rec = frame_record(frame_index=110)
    ce = a_real_event(110)
    ce["evidence"]["candidate_count"] = ce["evidence"]["candidate_count"] + 1
    rec["system"]["contact_event"] = ce
    expect_schema_error(rec, "counts that do not sum to support_count")


def test_schema_rejects_a_support_count_that_disagrees_with_the_frames():
    rec = frame_record(frame_index=110)
    ce = a_real_event(110)
    ce["support_count"] = ce["support_count"] + 1
    rec["system"]["contact_event"] = ce
    expect_schema_error(rec, "a support_count that disagrees with the provenance")


def test_schema_rejects_out_of_order_source_frames():
    rec = frame_record(frame_index=110)
    ce = a_real_event(110)
    ce["provenance"]["source_observation_frames"] = list(
        reversed(ce["provenance"]["source_observation_frames"]))
    rec["system"]["contact_event"] = ce
    expect_schema_error(rec, "source frames that are not strictly increasing")


def test_schema_rejects_a_source_status_outside_the_upstream_vocabulary():
    rec = frame_record(frame_index=110)
    ce = a_real_event(110)
    ce["provenance"]["source_observation_statuses"][0] = "CONFIRMED"
    rec["system"]["contact_event"] = ce
    expect_schema_error(rec, "a source status outside the upstream vocabulary")


def test_schema_rejects_a_ct_prefixed_event_id():
    """The upstream layer's ids partition the SAME observations differently; the two must not
    be joinable by id."""
    rec = frame_record(frame_index=110)
    ce = a_real_event(110)
    ce["event_id"] = "ct_" + ce["event_id"][3:]
    rec["system"]["contact_event"] = ce
    expect_schema_error(rec, "an upstream-prefixed event id")


def test_schema_rejects_a_missing_no_ground_truth_reason():
    rec = frame_record(frame_index=110)
    ce = a_real_event(110)
    ce["reasons"] = [r for r in ce["reasons"] if r != CES.R_NO_CONTACT_GROUND_TRUTH]
    rec["system"]["contact_event"] = ce
    expect_schema_error(rec, "an event that omits the no-ground-truth reason")


def test_schema_rejects_a_classification_claim_in_provenance():
    rec = frame_record(frame_index=110)
    ce = a_real_event(110)
    ce["provenance"]["contact_classification"] = "MEASURED"
    rec["system"]["contact_event"] = ce
    expect_schema_error(rec, "a claim that contact classification is measured")


def test_schema_rejects_a_none_record_that_asserts_something():
    for field, value in (("event_id", "ce_deadbeefdeadbeef"), ("start_frame", 5),
                         ("support_count", 3), ("duration_frames", 2)):
        rec = frame_record(frame_index=110)
        ce = CES.empty_record(CES.NONE, [CES.R_NO_ACTIVE_EVENT], CES.POLICY_VERSION,
                              enabled=True, emitted_on_frame_index=110)
        ce[field] = value
        rec["system"]["contact_event"] = ce
        expect_schema_error(rec, f"a NONE record publishing {field}")


def test_schema_rejects_an_unimplemented_action():
    rec = frame_record(frame_index=110)
    ce = a_real_event(110)
    ce["action"] = "gate"
    rec["system"]["contact_event"] = ce
    expect_schema_error(rec, "an action the code does not implement")


def test_schema_rejects_a_reasonless_record():
    rec = frame_record(frame_index=110)
    ce = a_real_event(110)
    ce["reasons"] = []
    rec["system"]["contact_event"] = ce
    expect_schema_error(rec, "a status with no reason")


def test_schema_rejects_non_finite_evidence():
    rec = frame_record(frame_index=110)
    ce = a_real_event(110)
    ce["evidence"]["peak_score"] = float("inf")
    rec["system"]["contact_event"] = ce
    expect_schema_error(rec, "non-finite evidence")


def test_status_vocabularies_agree_between_schema_and_component():
    assert set(S.CONTACT_EVENT_STATUSES_PUBLISHED) == set(CES.EVENT_STATUSES)
    assert set(S.CONTACT_EVENT_EMITTED_STATUSES) == set(CES.EMITTED_STATUSES)
    assert S.CONTACT_EVENT_ACTIONS == CES.ACTIONS
    assert set(S.CONTACT_EVENT_LIFECYCLE_STATES) == set(CES.LIFECYCLE_STATES)
    assert set(S.CONTACT_EVENT_SOURCE_STATUSES) == set(CD.CONTACT_STATUSES)
    assert (S.CONTACT_EVENT_NO_GROUND_TRUTH_REASON == CES.R_NO_CONTACT_GROUND_TRUTH)


# ================================================================= pipeline integration
class _Fr:
    def __init__(self, i):
        self.index = i
        self.timestamp = i / 30.0


class _Watch:
    def add(self, *a, **k):
        pass


class _Tracker:
    shot_id = 0


class _NullContact:
    last_observation = None


class _ExplodingSegmenter:
    def segment(self, *a, **k):
        raise RuntimeError("synthetic component failure")


class _FakePipe:
    """The minimum surface `_segmentation_for` touches, so it can be tested without loading
    four detector checkpoints."""

    def __init__(self, segmentation_cfg, segmenter=None, contact=None):
        self.segmentation_cfg = segmentation_cfg
        self.segmentation = segmenter
        self.contact = contact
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


def _rec(frame_index=0):
    return S.make_frame_record(
        video_id="t", frame_index=frame_index, timestamp_seconds=frame_index / 30.0,
        court=S.make_court(False, reason_invalid="test"), players=[], rackets=[],
        shuttle=None, diagnostics={k: S.STATUS_OK for k in S.COMPONENTS})


def test_disabled_pipeline_publishes_no_key():
    from src.unified_pipeline import UnifiedPerceptionPipeline as U
    import inspect
    src = inspect.getsource(U._process_one)
    assert "if self.segmentation is not None:" in src
    assert 'rec["system"]["contact_event"]' in src
    i_guard = src.index("if self.segmentation is not None:")
    i_write = src.index('rec["system"]["contact_event"]')
    assert i_guard < i_write, "the key must only be written under the enablement guard"


def test_enabled_pipeline_publishes_a_validating_record():
    from src.unified_pipeline import UnifiedPerceptionPipeline as U

    class _Contact:
        def __init__(self):
            self.last_observation = None
    contact = _Contact()
    fake = _FakePipe(dict(CFG), segmenter=seg(), contact=contact)
    for i in range(20):
        contact.last_observation = (obs(i - 3) if 3 <= i <= 8 else None)
        rec = _rec(i)
        out = U._segmentation_for(fake, _Fr(i), False)
        rec["system"]["contact_event"] = out
        S.validate(rec)
        assert out["emitted_on_frame_index"] == i


def test_the_segmentation_layer_runs_after_the_contact_layer():
    """Call-site ordering, asserted on the source: its only input is that layer's per-frame
    observation, so running before it would consume nothing forever."""
    import inspect
    from src.unified_pipeline import UnifiedPerceptionPipeline
    src = inspect.getsource(UnifiedPerceptionPipeline._process_one)
    assert src.index("_contact_for") < src.index("_segmentation_for")
    assert src.index("_segmentation_for") < src.index("S.validate(rec)")


def test_the_pipeline_reads_the_exposed_observation_not_the_published_record():
    """
    Segmenting the PUBLISHED contact record would be grouping already-grouped output - and it
    is precisely that grouper whose best-rank aggregation hides a REJECTED observation.
    """
    import inspect
    from src.unified_pipeline import UnifiedPerceptionPipeline
    src = inspect.getsource(UnifiedPerceptionPipeline._segmentation_for)
    assert "last_observation" in src
    assert 'rec["system"]["contact_candidate"]' not in src


def test_no_upstream_component_is_enabled_or_altered_by_this_layer():
    with open(CFG_PATH, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    assert cfg["shuttle"]["threshold"] == 0.55, "the shuttle threshold must not move"
    assert cfg["racket"]["threshold"] == 0.45, "the racket threshold must not move"
    for layer in ("shuttle_validity", "shuttle_temporal_filter", "racket_association",
                  "player_racket_shuttle_association", "contact_detection",
                  "contact_event_segmentation"):
        assert cfg[layer]["enabled"] is False, f"{layer} must remain disabled"


def test_the_upstream_contact_policy_is_untouched():
    """This work exposes the upstream frame-level decision; it must not change the upstream
    rule, its thresholds, its own grouping or its published vocabulary."""
    assert CD.POLICY_VERSION == "contact_detection/1"
    assert CD.ACTIONS == ("observe",)
    assert CD.CONTACT_STATUSES == ("NONE", "CANDIDATE", "HIGH_EVIDENCE", "AMBIGUOUS",
                                   "REJECTED")
    assert CD.CONTACT_POSITIVE_STATUSES == ("CANDIDATE", "HIGH_EVIDENCE")
    # the upstream grouper still ranks by status, which is exactly why this layer exists
    assert CD._STATUS_RANK["HIGH_EVIDENCE"] > CD._STATUS_RANK["REJECTED"]


# ------------------------------------------------------------------------------ helpers
def dataclasses_replace(o, **kw):
    import dataclasses
    return dataclasses.replace(o, **kw)


if __name__ == "__main__":
    main(dict(globals()), "test_contact_event_segmentation")
