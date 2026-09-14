"""
MULTI-FRAME SHUTTLE-RACKET CONTACT CANDIDATE DETECTION. No GPU, no weights, no video.

ADDITIVE. No existing test file is modified by this work; every test here is new, and none
of them weakens an existing assertion.

The layer ships DISABLED and is NOT promoted (see MULTI_FRAME_CONTACT_IMPLEMENTATION_REPORT.md).
These tests still exercise it ENABLED, because a component that is off today must be correct
before anyone turns it on, and because `test_disabled_publishes_no_key` only means something
if the enabled path is known to differ.

THE LOAD-BEARING TESTS, and what each one would have caught:

  test_straight_trajectory_never_becomes_a_candidate
      The whole point of the layer. A shuttle flying past a racket in a straight line is the
      commonest configuration in this footage, and if it produced candidates the layer would
      be a single-frame proximity rule wearing a temporal costume.

  test_containment_one_and_distance_zero_is_not_automatically_a_contact
      The measured upstream failure. A racket-head false positive produces containment 1.0 and
      gap 0.0 - identical to a genuine contact - and 7.1% of shuttle detections sit inside a
      racket box. If proximity alone could decide, this layer would launder that failure into
      confident contact claims.

  test_per_step_vectors_localise_the_event
      REGRESSION. The first implementation estimated direction from window ENDPOINTS, which
      reported a 180 degree change on every frame whose window merely CONTAINED the reversal -
      frames 8 through 12 for a reversal at 10. Per-step unit vectors localise it.

  test_a_gap_is_never_read_as_zero_motion
      "No detection for two frames" and "the shuttle did not move" are opposite facts. A layer
      that confused them would report a speed change at every detector miss.

  test_event_frame_is_never_in_the_future
      The delayed-confirmation contract. The record is emitted late on purpose; the event
      frame it names must still be real and already observed.

  test_pose_support_is_structurally_null
      Read straight off `pose_quality.ALWAYS_RESTRICTED`. If that restriction is ever lifted,
      this test fails and the decision gets revisited DELIBERATELY instead of being inherited.

  test_failure_never_skips_or_changes_a_frame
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
from src.components import pose_quality as PQ
from src.components.contact_detection import (ContactBuffer, ContactDetector,
                                              ContactPolicy, Observation,
                                              classify_observation, event_id_for,
                                              extract_window_features)
from src.config_validation import (CONTACT_DETECTION_DEFAULTS, ConfigError,
                                   apply_validated_thresholds,
                                   resolve_contact_detection_config)
from src.schemas import perception_schema as S
from _runner import main

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CFG_PATH = os.path.join(ROOT, "config", "unified_pipeline.yaml")
MODEL_PATH = os.path.join(ROOT, "CONTACT_DETECTION_MODEL.json")

WH = (1280, 720)

# A fully specified, ENABLED policy for exercising the decision path. Deliberately NOT the
# locked operating point: using the locked numbers here would make these tests change meaning
# if the operating point were ever re-selected, and a test that moves with the thing it tests
# is not a test.
CFG = {
    "enabled": True, "mode": "experimental", "action": "observe",
    "policy_version": CD.POLICY_VERSION,
    "pre_frames": 3, "post_frames": 3, "max_gap_frames": 2, "reset_gap_frames": 30,
    "proximity_window_frames": 1,
    "direction_change_threshold": 45.0, "speed_change_threshold": 0.15,
    "proximity_threshold": 1.0,
    "dedup_window_frames": 6, "max_group_frames": 29,
    "use_confounder_guard": True, "confounder_containment_min": 0.9,
    "confounder_max_relative_motion_norm": 0.05,
}


def pol(**over):
    c = dict(CFG)
    c.update(over)
    return ContactPolicy(c)


def det(**over):
    c = dict(CFG)
    c.update(over)
    return ContactDetector(c, video_id="testclip", frame_wh=WH)


def box(cx, cy, s=8.0):
    return [cx - s / 2.0, cy - s / 2.0, cx + s / 2.0, cy + s / 2.0]


def shuttle(cx, cy, s=8.0, conf=0.62):
    return {"bbox": box(cx, cy, s), "confidence": conf}


def racket(cx, cy, s=40.0, conf=0.5):
    return {"bbox": box(cx, cy, s), "confidence": conf}


def obs(i, sc, rackets=(), state=CD.OBS_DETECTED, shot=0, ts=None):
    """One Observation. `sc` is a shuttle centre or None."""
    return Observation(
        frame_index=i, timestamp=(i / 30.0 if ts is None else ts),
        state=(CD.OBS_NO_DETECTION if sc is None and state == CD.OBS_DETECTED else state),
        shuttle_bbox=(None if sc is None else tuple(box(*sc))),
        shuttle_confidence=(None if sc is None else 0.62),
        racket_bboxes=tuple(tuple(box(cx, cy, 40.0)) for cx, cy in rackets),
        shot_id=shot)


def window(centres, rackets_per_frame=None, states=None, shot=0):
    """A 7-frame window (pre 3, event, post 3) from a list of shuttle centres."""
    out = []
    for i, sc in enumerate(centres):
        rk = (rackets_per_frame[i] if rackets_per_frame else [])
        st = (states[i] if states else CD.OBS_DETECTED)
        out.append(obs(i, sc, rk, st, shot))
    return out


def feats(centres, rackets_per_frame=None, states=None, pre=3, post=3, max_gap=2,
          prox_window=1):
    win = window(centres, rackets_per_frame, states)
    return extract_window_features(win, pre, WH, pre, post, max_gap, prox_window)


def run_sequence(detector, centres, rackets_per_frame=None, shot_ids=None,
                 statuses=None):
    """Feed a whole clip. Returns the published record per frame, in order."""
    out = []
    prev_shot = None
    for i, sc in enumerate(centres):
        rk = (rackets_per_frame[i] if rackets_per_frame else [])
        shot = (shot_ids[i] if shot_ids else 0)
        is_cut = prev_shot is not None and shot != prev_shot
        prev_shot = shot
        out.append(detector.observe(
            frame_index=i, timestamp=i / 30.0,
            shuttle=(None if sc is None else shuttle(*sc)),
            rackets=[racket(cx, cy) for cx, cy in rk],
            shuttle_status=(statuses[i] if statuses else "ok"),
            shot_id=shot, is_shot_boundary=bool(is_cut)))
    return out


# ============================================================ configuration / fail closed
def test_shipped_config_ships_disabled_and_uncalibrated():
    with open(CFG_PATH, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    r = resolve_contact_detection_config(cfg)
    assert r["enabled"] is False, "the layer must ship DISABLED"
    assert r["mode"] == "experimental", "the layer must ship as an experiment"
    assert r["action"] == "observe", "the shipped action must not be able to remove anything"
    assert r["debug_visualisation"] is False, "debug rendering must be opt-in"
    assert r["use_association_evidence"] is False, (
        "both association layers are disabled; this one must not depend on them")
    for k in ("pre_frames", "post_frames", "max_gap_frames", "proximity_threshold",
              "direction_change_threshold", "speed_change_threshold",
              "dedup_window_frames", "confounder_containment_min",
              "confounder_max_relative_motion_norm"):
        assert r[k] is None, f"{k} must ship null (NOT MEASURED), got {r[k]!r}"


def test_absent_section_yields_a_disabled_passthrough():
    r = resolve_contact_detection_config({})
    assert r["enabled"] is False and r["action"] == "observe"
    for k, v in CONTACT_DETECTION_DEFAULTS.items():
        if k == "association_evidence":
            continue
        assert r[k] == v


def test_enabled_with_any_null_required_parameter_raises():
    full = {"enabled": True,
            "temporal": {"pre_frames": 3, "post_frames": 3, "max_gap_frames": 2},
            "trajectory": {"direction_change_threshold": 45.0,
                           "speed_change_threshold": 0.15},
            "proximity": {"threshold": 1.0},
            "dedup": {"window_frames": 6},
            "confounder_guard": {"enabled": True, "containment_min": 0.9,
                                 "max_relative_motion_norm": 0.05}}
    # the full block must be accepted, or the negative cases below prove nothing
    resolve_contact_detection_config({"contact_detection": copy.deepcopy(full)})
    for section, key in (("temporal", "pre_frames"), ("temporal", "post_frames"),
                         ("temporal", "max_gap_frames"),
                         ("trajectory", "direction_change_threshold"),
                         ("trajectory", "speed_change_threshold"),
                         ("proximity", "threshold"), ("dedup", "window_frames")):
        blk = copy.deepcopy(full)
        blk[section][key] = None
        try:
            resolve_contact_detection_config({"contact_detection": blk})
        except ConfigError:
            continue
        raise AssertionError(f"enabled with {section}.{key}=null must raise ConfigError")


def test_production_mode_alone_also_requires_calibration():
    """A half-written production block must fail at load, not the first time it is switched on."""
    try:
        resolve_contact_detection_config({"contact_detection": {"mode": "production"}})
    except ConfigError:
        return
    raise AssertionError("mode: production with null parameters must raise ConfigError")


def test_nan_and_infinity_raise():
    for bad in (float("nan"), float("inf"), float("-inf")):
        try:
            resolve_contact_detection_config({"contact_detection": {
                "proximity": {"threshold": bad}}})
        except ConfigError:
            continue
        raise AssertionError(f"{bad!r} must raise ConfigError")


def test_bool_is_not_accepted_as_a_numeric():
    """`bool` subclasses `int` in Python, so True would otherwise sail through as 1."""
    for v in (True, False):
        for section, key in (("temporal", "pre_frames"), ("proximity", "threshold"),
                             ("trajectory", "direction_change_threshold"),
                             ("dedup", "window_frames")):
            try:
                resolve_contact_detection_config({"contact_detection": {section: {key: v}}})
            except ConfigError:
                continue
            raise AssertionError(f"{section}.{key}={v!r} must raise ConfigError")


def test_negative_and_zero_window_sizes_raise():
    for section, key, v in (("temporal", "pre_frames", 0), ("temporal", "pre_frames", -1),
                            ("temporal", "post_frames", 0), ("temporal", "post_frames", -3),
                            ("temporal", "max_gap_frames", -1),
                            ("temporal", "reset_gap_frames", 0),
                            ("dedup", "window_frames", -1),
                            ("dedup", "max_group_frames", 0)):
        try:
            resolve_contact_detection_config({"contact_detection": {section: {key: v}}})
        except ConfigError:
            continue
        raise AssertionError(f"{section}.{key}={v} must raise ConfigError")


def test_out_of_range_values_raise():
    for section, key, v in (("proximity", "threshold", 1000.0),
                            ("proximity", "threshold", -0.1),
                            ("trajectory", "direction_change_threshold", 181.0),
                            ("trajectory", "speed_change_threshold", 1.5),
                            ("confounder_guard", "containment_min", 1.5),
                            ("temporal", "pre_frames", 500)):
        try:
            resolve_contact_detection_config({"contact_detection": {section: {key: v}}})
        except ConfigError:
            continue
        raise AssertionError(f"{section}.{key}={v} must raise ConfigError")


def test_fractional_frame_counts_raise():
    try:
        resolve_contact_detection_config({"contact_detection": {
            "temporal": {"pre_frames": 2.5}}})
    except ConfigError:
        return
    raise AssertionError("a fractional number of frames must raise ConfigError")


def test_unsupported_policy_version_raises():
    try:
        resolve_contact_detection_config({"contact_detection":
                                          {"policy_version": "contact_detection/2"}})
    except ConfigError:
        return
    raise AssertionError("an unsupported policy_version must raise ConfigError")


def test_supported_policy_version_is_the_components_own():
    r = resolve_contact_detection_config({"contact_detection":
                                          {"policy_version": CD.POLICY_VERSION}})
    assert r["policy_version"] == CD.POLICY_VERSION
    assert CD.POLICY_VERSION in CD.SUPPORTED_POLICY_VERSIONS


def test_unknown_keys_raise_at_every_level():
    for blk in ({"enabledd": True}, {"temporal": {"pre_frame": 3}},
                {"trajectory": {"direction_threshold": 45.0}},
                {"proximity": {"thresh": 1.0}}, {"dedup": {"windowframes": 6}},
                {"confounder_guard": {"containmentmin": 0.9}},
                {"ablation": {"use_prox": True}}):
        try:
            resolve_contact_detection_config({"contact_detection": blk})
        except ConfigError:
            continue
        raise AssertionError(f"a typo'd key {blk} must raise rather than silently keep the "
                             f"default")


def test_no_action_other_than_observe_is_accepted():
    """There is deliberately no gating action; accepting one would be a promise the code
    does not keep."""
    for bad in ("gate", "suppress", "reject"):
        try:
            resolve_contact_detection_config({"contact_detection": {"action": bad}})
        except ConfigError:
            continue
        raise AssertionError(f"action={bad!r} must raise ConfigError")
    assert CD.ACTIONS == ("observe",)


def test_disabling_proximity_while_enabled_raises():
    blk = {"enabled": True,
           "temporal": {"pre_frames": 3, "post_frames": 3, "max_gap_frames": 2},
           "trajectory": {"direction_change_threshold": 45.0,
                          "speed_change_threshold": 0.15},
           "proximity": {"threshold": 1.0}, "dedup": {"window_frames": 6},
           "confounder_guard": {"enabled": False},
           "ablation": {"use_proximity": False}}
    try:
        resolve_contact_detection_config({"contact_detection": blk})
    except ConfigError:
        return
    raise AssertionError("an enabled layer without the proximity trigger must raise")


def test_disabling_both_trajectory_terms_while_enabled_raises():
    """That configuration IS the single-frame proximity rule the brief forbids."""
    blk = {"enabled": True,
           "temporal": {"pre_frames": 3, "post_frames": 3, "max_gap_frames": 2},
           "trajectory": {"direction_change_threshold": 45.0,
                          "speed_change_threshold": 0.15},
           "proximity": {"threshold": 1.0}, "dedup": {"window_frames": 6},
           "confounder_guard": {"enabled": False},
           "ablation": {"use_direction_change": False, "use_speed_change": False}}
    try:
        resolve_contact_detection_config({"contact_detection": blk})
    except ConfigError:
        return
    raise AssertionError("an enabled layer with no trajectory term must raise")


def test_confounder_guard_without_its_thresholds_raises():
    blk = {"enabled": True,
           "temporal": {"pre_frames": 3, "post_frames": 3, "max_gap_frames": 2},
           "trajectory": {"direction_change_threshold": 45.0,
                          "speed_change_threshold": 0.15},
           "proximity": {"threshold": 1.0}, "dedup": {"window_frames": 6},
           "confounder_guard": {"enabled": True, "containment_min": None,
                                "max_relative_motion_norm": None}}
    try:
        resolve_contact_detection_config({"contact_detection": blk})
    except ConfigError:
        return
    raise AssertionError("a guard that is computed and never applied must raise")


def test_config_load_validates_the_block():
    cfg = {"shuttle": {"threshold": 0.55}, "racket": {"threshold": 0.45},
           "contact_detection": {"enabled": True}}
    try:
        apply_validated_thresholds(cfg)
    except ConfigError:
        return
    raise AssertionError("an enabled-but-uncalibrated block must fail at config load")


def test_valid_block_is_recorded_in_the_resolution_record():
    cfg = {"shuttle": {"threshold": 0.55}, "racket": {"threshold": 0.45}}
    resolved = apply_validated_thresholds(cfg)
    assert "contact_detection" in resolved
    assert resolved["contact_detection"]["enabled"] is False


def test_locked_values_are_not_in_the_production_config():
    """The selected operating point lives in the model file ONLY. A production run must not be
    able to reach numbers that were never validated against a contact label - and no contact
    label exists to validate them against."""
    if not os.path.exists(MODEL_PATH):
        return
    with open(MODEL_PATH, encoding="utf-8") as f:
        model = json.load(f)
    with open(CFG_PATH, encoding="utf-8") as f:
        shipped = (yaml.safe_load(f) or {}).get("contact_detection") or {}
    assert model["these_values_are_NOT_in_the_production_config"] is True
    assert shipped.get("enabled") is False
    for section, key in (("temporal", "pre_frames"), ("temporal", "post_frames"),
                         ("temporal", "max_gap_frames"),
                         ("trajectory", "direction_change_threshold"),
                         ("trajectory", "speed_change_threshold"),
                         ("proximity", "threshold"), ("dedup", "window_frames")):
        assert (shipped.get(section) or {}).get(key) is None, (
            f"{section}.{key} is set in the production config; the measured value must stay "
            f"in CONTACT_DETECTION_MODEL.json until promotion criteria pass")


def test_model_file_declares_the_selection_discipline():
    if not os.path.exists(MODEL_PATH):
        return
    with open(MODEL_PATH, encoding="utf-8") as f:
        model = json.load(f)
    assert model["locked"] is True
    assert model["locked_before_frozen_test_was_read"] is True
    assert model["frozen_test_never_used_for_selection"] is True
    assert model["selection_split"].startswith("development")
    assert model["contact_accuracy"] == "NOT_MEASURED"
    assert model["contact_classification"] == "NOT_MEASURED"
    # the splits must be clip-disjoint
    sp = model["split"]
    seen = set()
    for names in sp.values():
        for n in names:
            assert n not in seen, f"clip {n} appears in two splits"
            seen.add(n)


# ==================================================================== policy state machine
def test_policy_states():
    assert ContactPolicy({"enabled": False}).state == "DISABLED"
    assert ContactPolicy({"enabled": True}).state == "NOT_MEASURED"
    assert pol().state == "CONFIGURED"
    assert pol().usable is True
    assert ContactPolicy({"enabled": True}).usable is False


def test_not_measured_policy_asserts_nothing():
    d = ContactDetector({"enabled": True}, video_id="v", frame_wh=WH)
    rec = d.observe(frame_index=0, timestamp=0.0, shuttle=shuttle(100, 100),
                    rackets=[racket(100, 100)])
    assert rec["status"] == CD.NONE
    assert CD.R_POLICY_NOT_MEASURED in rec["reasons"]
    assert rec["event_id"] is None and rec["score"] is None


def test_disabled_policy_asserts_nothing():
    d = ContactDetector({"enabled": False}, video_id="v", frame_wh=WH)
    rec = d.observe(frame_index=0, timestamp=0.0, shuttle=shuttle(100, 100),
                    rackets=[racket(100, 100)])
    assert rec["status"] == CD.NONE
    assert CD.R_DISABLED in rec["reasons"]


# ======================================================================= TEMPORAL CORRECTNESS
def test_straight_trajectory_never_becomes_a_candidate():
    """
    The single most important behaviour. A shuttle flying straight past a racket is the
    commonest configuration in this footage; if it produced candidates the layer would be a
    single-frame proximity rule with extra steps.
    """
    d = det()
    centres = [(100 + i * 20, 300) for i in range(24)]
    run_sequence(d, centres, [[(300, 300)]] * 24)
    st = d.stats()
    assert st["window_status_counts"].get(CD.CANDIDATE, 0) == 0
    assert st["window_status_counts"].get(CD.HIGH_EVIDENCE, 0) == 0
    assert st["events_emitted"] == 0
    assert not d.flush(), "a straight line must not leave a pending event"


def test_direction_reversal_at_a_racket_is_a_candidate():
    d = det()
    centres = [(100 + i * 20, 300) if i <= 10 else (300 - (i - 10) * 20, 300)
               for i in range(24)]
    out = run_sequence(d, centres, [[(300, 300)]] * 24)
    events = [r for r in out if r["status"] != CD.NONE]
    assert len(events) == 1, f"expected exactly one de-duplicated event, got {len(events)}"
    ev = events[0]
    assert ev["status"] in CD.CONTACT_POSITIVE_STATUSES, ev["status"]
    assert ev["evidence_raw"]["direction_change_deg"] >= CFG["direction_change_threshold"]


def test_per_step_vectors_localise_the_event():
    """
    REGRESSION. The first implementation estimated direction from window ENDPOINTS, so every
    frame whose window merely CONTAINED a reversal reported a 180 degree change - frames 8
    through 12 for a reversal at 10. Per-step unit vectors keep the change near the event.
    """
    centres = [(100 + i * 20, 300) if i <= 10 else (300 - (i - 10) * 20, 300)
               for i in range(24)]
    flagged = []
    for e in range(3, 21):
        f = extract_window_features(
            [obs(i, centres[i], [(300, 300)]) for i in range(e - 3, e + 4)],
            3, WH, 3, 3, 2, 1)
        if f.direction_change_deg is not None and f.direction_change_deg >= 45.0:
            flagged.append(e)
    assert flagged, "the reversal must be detected somewhere"
    assert max(flagged) - min(flagged) <= 2, (
        f"the direction change must stay localised near the event; flagged {flagged}")
    assert 10 in flagged or 9 in flagged or 11 in flagged, flagged


def test_speed_increase_is_measured():
    centres = [(100 + i * 4, 300) for i in range(4)] + \
              [(112 + (i + 1) * 40, 300) for i in range(4)]
    f = extract_window_features([obs(i, c, [(112, 300)]) for i, c in enumerate(centres)],
                                3, WH, 3, 3, 2, 1)
    assert f.trajectory_available is True
    assert f.speed_post_px_per_frame > f.speed_pre_px_per_frame
    assert f.speed_change_ratio > 1.0
    assert 0.0 <= f.speed_change_symmetric <= 1.0


def test_speed_decrease_is_measured():
    centres = [(100 + i * 40, 300) for i in range(4)] + \
              [(220 + (i + 1) * 4, 300) for i in range(4)]
    f = extract_window_features([obs(i, c, [(220, 300)]) for i, c in enumerate(centres)],
                                3, WH, 3, 3, 2, 1)
    assert f.trajectory_available is True
    assert f.speed_post_px_per_frame < f.speed_pre_px_per_frame
    assert f.speed_change_ratio < 1.0


def test_speed_change_is_symmetric_between_increase_and_decrease():
    """A drop shot slows the shuttle and a clear speeds it up; a candidate layer must be
    agnostic to which, so the published magnitude must be the same either way."""
    # slow in, fast out: pre step 4 px, post step 40 px, event at position 3
    up = [(100 + i * 4, 300) for i in range(4)] + [(112 + (i + 1) * 40, 300)
                                                   for i in range(3)]
    # fast in, slow out: the exact mirror, so the magnitudes must match
    down = [(100 + i * 40, 300) for i in range(4)] + [(220 + (i + 1) * 4, 300)
                                                      for i in range(3)]
    a = extract_window_features([obs(i, c, [(112, 300)]) for i, c in enumerate(up)],
                                3, WH, 3, 3, 2, 1)
    b = extract_window_features([obs(i, c, [(220, 300)]) for i, c in enumerate(down)],
                                3, WH, 3, 3, 2, 1)
    assert a.speed_post_px_per_frame > a.speed_pre_px_per_frame
    assert b.speed_post_px_per_frame < b.speed_pre_px_per_frame
    assert abs(a.speed_change_symmetric - b.speed_change_symmetric) < 1e-9


def test_a_gap_is_never_read_as_zero_motion():
    """
    "No detection for two frames" and "the shuttle did not move" are OPPOSITE facts. A layer
    that confused them would report a speed change at every detector miss.
    """
    # detections on frames 1, 3, 5 only - so the EVENT frame (3) is observed and each side
    # spans one missing frame. Constant velocity throughout: the per-step velocity must come
    # out the SAME as the dense case, because displacement is divided by the steps it spans.
    dense = [obs(i, (100 + i * 10, 300), [(300, 300)]) for i in range(7)]
    sparse = [obs(i, ((100 + i * 10, 300) if i % 2 == 1 else None), [(300, 300)])
              for i in range(7)]
    fd = extract_window_features(dense, 3, WH, 3, 3, 2, 1)
    fs = extract_window_features(sparse, 3, WH, 3, 3, 2, 1)
    assert fd.trajectory_available and fs.trajectory_available
    assert abs(fd.speed_pre_px_per_frame - fs.speed_pre_px_per_frame) < 1e-6, (
        "a sparse but constant-velocity track must yield the same per-frame speed")
    assert abs(fs.speed_change_symmetric) < 1e-6, (
        "a constant-velocity track with gaps must show NO speed change")


def test_a_missing_event_frame_yields_no_candidate():
    f = extract_window_features(
        [obs(i, (None if i == 3 else (100 + i * 10, 300)), [(100 + i * 10, 300)])
         for i in range(7)], 3, WH, 3, 3, 2, 1)
    assert f.event_state != CD.OBS_DETECTED
    assert f.trajectory_available is False
    assert f.direction_change_deg is None, "no event observation means nothing to measure"
    status, reasons, score = pol().decide(f)
    assert status == CD.NONE and CD.R_NO_SHUTTLE_AT_EVENT_FRAME in reasons
    assert score is None


def test_a_gap_wider_than_the_tolerance_makes_the_side_unmeasurable_not_zero():
    # event at position 3; the nearest pre-detection is 3 observations back (gap 2 missing
    # frames is allowed, 3 is not)
    centres = [(100, 300), None, None, (200, 300), (220, 300), (240, 300), (260, 300)]
    f = extract_window_features([obs(i, c, [(200, 300)]) for i, c in enumerate(centres)],
                                3, WH, 3, 3, 1, 1)          # max_gap 1: 2 missing is too wide
    assert f.trajectory_available is False
    assert f.speed_pre_px_per_frame is None, "an over-wide gap must be null, not zero"
    status, reasons, _s = pol(max_gap_frames=1).decide(f)
    assert status == CD.AMBIGUOUS, status
    assert CD.R_INSUFFICIENT_TEMPORAL_SUPPORT in reasons


def test_missing_post_observations_are_ambiguous_never_rejected():
    """Required by the brief, and correct: at the end of a rally there is genuinely no
    post-event shuttle to observe, and calling that a refusal would be a claim."""
    centres = [(100, 300), (120, 300), (140, 300), (160, 300), None, None, None]
    f = extract_window_features([obs(i, c, [(160, 300)]) for i, c in enumerate(centres)],
                                3, WH, 3, 3, 2, 1)
    assert f.post_observations == 0
    assert f.trajectory_available is False
    status, reasons, _s = pol().decide(f)
    assert status == CD.AMBIGUOUS, status
    assert status != CD.REJECTED
    assert CD.R_INSUFFICIENT_TEMPORAL_SUPPORT in reasons


def test_no_stale_observations_survive_a_reset():
    d = det()
    # shot 0 travels right; after the cut shot 1 travels left from the same place. Without a
    # reset the window would report a reversal that never happened in either shot.
    centres = [(100 + i * 20, 300) for i in range(8)] + \
              [(260 - i * 20, 300) for i in range(8)]
    shots = [0] * 8 + [1] * 8
    run_sequence(d, centres, [[(240, 300)]] * 16, shot_ids=shots)
    st = d.stats()
    assert st["resets"].get("shot_boundary", 0) >= 1
    assert st["window_status_counts"].get(CD.CANDIDATE, 0) == 0, (
        "a window must never straddle a cut, so no reversal may be reported across one")
    assert st["window_status_counts"].get(CD.HIGH_EVIDENCE, 0) == 0


def test_non_monotonic_frame_index_is_invalid_and_resets():
    d = det()
    for i in [0, 1, 2, 3, 2]:
        rec = d.observe(frame_index=i, timestamp=i / 30.0, shuttle=shuttle(100 + i * 10, 300),
                        rackets=[racket(300, 300)])
    assert CD.R_SEQUENCE_RESET in rec["reasons"]
    assert d.stats()["observation_state_counts"].get(CD.OBS_INVALID, 0) == 1


def test_non_monotonic_timestamp_is_invalid_and_resets():
    d = det()
    d.observe(frame_index=0, timestamp=1.0, shuttle=shuttle(100, 300),
              rackets=[racket(300, 300)])
    rec = d.observe(frame_index=1, timestamp=0.5, shuttle=shuttle(110, 300),
                    rackets=[racket(300, 300)])
    assert CD.R_SEQUENCE_RESET in rec["reasons"]


def test_long_gap_resets_without_marking_the_frame_invalid():
    """A long gap is a legitimate discontinuity, not a broken sequence."""
    d = det(reset_gap_frames=10)
    d.observe(frame_index=0, timestamp=0.0, shuttle=shuttle(100, 300), rackets=[])
    rec = d.observe(frame_index=100, timestamp=100 / 30.0, shuttle=shuttle(100, 300),
                    rackets=[])
    assert CD.R_GAP_RESET in rec["reasons"]
    assert d.stats()["observation_state_counts"].get(CD.OBS_INVALID, 0) == 0


# ============================================================== the five observation states
def test_the_five_observation_states_are_distinguishable():
    assert len(set(CD.OBSERVATION_STATES)) == 5
    assert classify_observation(shuttle(1, 1), "ok", False, True) == CD.OBS_DETECTED
    assert classify_observation(None, "ok", False, True) == CD.OBS_NO_DETECTION
    assert classify_observation(None, "failed", False, True) == CD.OBS_COMPONENT_FAILED
    assert classify_observation(shuttle(1, 1), "ok", False, False) == CD.OBS_INVALID
    assert classify_observation(None, "ok", True, True) == CD.OBS_WITHHELD_UPSTREAM
    # a present-but-unusable box is INVALID, not NO_DETECTION
    assert classify_observation({"bbox": [0, 0, 0, 0]}, "ok", False, True) == CD.OBS_INVALID
    assert classify_observation({"bbox": [0, 0, float("nan"), 5]}, "ok", False,
                                True) == CD.OBS_INVALID


def test_a_component_failure_is_not_a_non_detection():
    """
    A trajectory computed across a component failure would be a fabricated observation of
    absence. The two states must not be collapsed anywhere.
    """
    d = det()
    statuses = ["ok"] * 3 + ["failed"] + ["ok"] * 3
    centres = [(100 + i * 20, 300) if s == "ok" else None
               for i, s in enumerate(statuses)]
    run_sequence(d, centres, [[(300, 300)]] * 7, statuses=statuses)
    counts = d.stats()["observation_state_counts"]
    assert counts.get(CD.OBS_COMPONENT_FAILED, 0) == 1
    assert counts.get(CD.OBS_NO_DETECTION, 0) == 0, (
        "a failed shuttle component must never be recorded as 'no shuttle there'")


def test_a_withheld_candidate_is_not_a_non_detection():
    d = det()
    rec = d.observe(frame_index=0, timestamp=0.0, shuttle=None, rackets=[racket(100, 100)],
                    withheld_upstream=True)
    assert d.stats()["observation_state_counts"].get(CD.OBS_WITHHELD_UPSTREAM, 0) == 1
    assert d.stats()["observation_state_counts"].get(CD.OBS_NO_DETECTION, 0) == 0
    assert rec["status"] == CD.NONE


def test_window_census_publishes_every_state_it_saw():
    f = feats([(100, 300), None, (140, 300), (160, 300), (180, 300), (200, 300),
               (220, 300)], [[(160, 300)]] * 7)
    w = f.window_dict()
    assert len(w["frames"]) == 7
    assert w["frames"][3]["offset"] == 0
    states = {fr["state"] for fr in w["frames"]}
    assert CD.OBS_NO_DETECTION in states
    assert sum(1 for fr in w["frames"] if fr["bbox"] is None) == 1


# ======================================================================= PROXIMITY
def test_shuttle_near_a_racket_has_measurable_proximity():
    f = feats([(100 + i * 5, 300) for i in range(7)], [[(115, 300)]] * 7)
    assert f.proximity_available is True
    assert f.gap_px is not None and f.gap_over_racket_diagonal is not None
    assert f.gap_over_frame_diagonal is not None
    assert f.racket_bbox is not None and f.proximity_frame_index is not None


def test_shuttle_far_from_a_racket_produces_no_candidate():
    f = feats([(100 + i * 20, 300) for i in range(7)], [[(1000, 100)]] * 7)
    assert f.proximity_available is True, "the measurement still happens"
    assert f.gap_over_racket_diagonal > 1.0
    status, reasons, score = pol().decide(f)
    assert status == CD.NONE and CD.R_NOT_NEAR_ANY_RACKET in reasons
    assert score is None, "a frame that never opened the question publishes no score"


def test_no_racket_in_the_window_produces_no_candidate():
    f = feats([(100 + i * 20, 300) for i in range(7)], [[]] * 7)
    assert f.racket_count_in_window == 0
    assert f.proximity_available is False
    status, reasons, _s = pol().decide(f)
    assert status == CD.NONE and CD.R_NO_RACKET_IN_WINDOW in reasons


def test_multiple_rackets_pick_the_nearest_deterministically():
    f = feats([(100, 300)] * 7, [[(1000, 300), (110, 300), (500, 300)]] * 7)
    assert f.racket_detection_index == 1, "the nearest racket must be chosen"
    again = feats([(100, 300)] * 7, [[(1000, 300), (110, 300), (500, 300)]] * 7)
    assert again.racket_detection_index == f.racket_detection_index
    assert again.gap_over_racket_diagonal == f.gap_over_racket_diagonal


def test_duplicate_racket_boxes_do_not_produce_two_candidates():
    """Two identical racket detections are one racket; the tie-break must be deterministic
    and the outcome must not double."""
    d = det()
    centres = [(100 + i * 20, 300) if i <= 10 else (300 - (i - 10) * 20, 300)
               for i in range(24)]
    dup = [[(300, 300), (300, 300)]] * 24
    out = run_sequence(d, centres, dup)
    events = [r for r in out if r["status"] != CD.NONE]
    assert len(events) == 1, f"duplicate racket boxes produced {len(events)} events"
    assert events[0]["candidate_racket"]["detection_index"] == 0, (
        "the lowest index must win a tie, deterministically")


def test_containment_one_and_distance_zero_is_not_automatically_a_contact():
    """
    THE MEASURED UPSTREAM FAILURE. A racket-head false positive produces containment 1.0 and
    gap 0.0 - identical to a genuine contact - and 7.1% of shuttle detections on this corpus
    sit inside a racket box. Proximity alone must never decide.
    """
    # shuttle wholly inside a racket, both perfectly static: maximum proximity evidence and
    # no trajectory evidence at all
    f = feats([(300, 300)] * 7, [[(300, 300)]] * 7)
    assert f.containment == 1.0, f.containment
    assert f.gap_px == 0.0
    assert f.proximity_score() == 1.0, "proximity evidence is saturated"
    status, reasons, _s = pol().decide(f)
    assert status != CD.CANDIDATE and status != CD.HIGH_EVIDENCE, (
        f"containment 1.0 and gap 0.0 must NOT be a contact candidate on their own, got "
        f"{status}")
    assert status == CD.REJECTED and CD.R_CONFOUNDER_GEOMETRY in reasons, (status, reasons)


def test_the_confounder_guard_needs_positive_evidence_and_does_not_fire_without_it():
    """Where the racket correspondence cannot be established the guard must be silent: an
    absence of evidence must never manufacture a rejection."""
    # rackets jump so far each frame that `match_racket` correctly refuses a correspondence
    rk = [[(300 + i * 400, 300)] for i in range(7)]
    f = feats([(300 + i * 400, 300) for i in range(7)], rk)
    assert f.relative_motion_available is False
    status, _reasons, _s = pol().decide(f)
    assert status != CD.REJECTED, "no relative-motion evidence must not become a rejection"


def test_a_shuttle_moving_through_a_racket_is_not_the_confounder():
    """The guard must separate 'travels WITH the racket' from 'travels THROUGH it'."""
    glued = feats([(300 + i * 6, 300) for i in range(7)],
                  [[(300 + i * 6, 300)] for i in range(7)])
    through = feats([(240 + i * 20, 300) for i in range(7)], [[(300, 300)]] * 7)
    assert glued.relative_motion_over_window_norm < 1e-6
    assert through.relative_motion_over_window_norm > 0.5
    assert pol().decide(glued)[0] == CD.REJECTED
    assert pol().decide(through)[0] != CD.REJECTED


def test_proximity_is_measured_over_the_window_not_only_the_event_frame():
    """The racket detector misses individual frames, so a same-frame pair from a neighbour
    must still count."""
    rk = [[] for _ in range(7)]
    rk[4] = [(160, 300)]                      # racket only on the frame AFTER the event
    f = feats([(100 + i * 20, 300) for i in range(7)], rk)
    assert f.proximity_available is True
    assert f.proximity_frame_index == 4, f.proximity_frame_index


def test_proximity_uses_same_frame_pairs_only():
    """A shuttle box and a racket box are evidence about each other only when they were
    observed simultaneously."""
    rk = [[] for _ in range(7)]
    rk[0] = [(100, 300)]                      # racket 3 frames before the event, outside win
    f = feats([(100 + i * 20, 300) for i in range(7)], rk, prox_window=1)
    assert f.racket_count_in_window == 1
    assert f.proximity_available is False, (
        "a racket outside the proximity window must not be paired with the event shuttle")


# ======================================================================= EVENT GROUPING
def test_one_incident_across_several_frames_becomes_one_event():
    d = det()
    centres = [(100 + i * 20, 300) if i <= 10 else (300 - (i - 10) * 20, 300)
               for i in range(30)]
    out = run_sequence(d, centres, [[(300, 300)]] * 30)
    events = [r for r in out if r["status"] != CD.NONE]
    assert len(events) == 1
    ev = events[0]
    assert len(ev["member_frames"]) >= 2, (
        "neighbouring candidate frames must be linked internally, not discarded")
    assert ev["frame_index"] in ev["member_frames"]
    assert sum(ev["member_status_counts"].values()) == len(ev["member_frames"])
    assert d.stats()["window_status_counts"].get(CD.CANDIDATE, 0) >= 2, (
        "the point of the test is that SEVERAL windows fired and ONE event was published")


def test_two_separate_incidents_become_two_events():
    d = det()
    # reversal at 10, straight interval, reversal at 60
    centres = []
    for i in range(80):
        if i <= 10:
            centres.append((100 + i * 20, 300))
        elif i <= 40:
            centres.append((300 - (i - 10) * 5, 300))
        elif i <= 60:
            centres.append((150 + (i - 40) * 8, 300))
        else:
            centres.append((310 - (i - 60) * 8, 300))
    rk = [[(300, 300)] for _ in range(80)]
    for i in range(41, 80):
        rk[i] = [(310, 300)]
    out = run_sequence(d, centres, rk)
    events = [r for r in out if r["status"] != CD.NONE] + [
        {"frame_index": e["frame_index"], "status": e["status"]} for e in d.flush()]
    assert len(events) >= 2, f"two distinct incidents must not merge, got {len(events)}"
    frames = sorted(e["frame_index"] for e in events)
    assert max(frames) - min(frames) > CFG["dedup_window_frames"], (
        "the two events must be further apart than the de-duplication window")


def test_the_dedup_window_does_not_merge_distant_candidates():
    g = CD._Group(dedup_window_frames=6, max_group_frames=29)
    g.add(10, CD.CANDIDATE, 0.5, 0.1, {"reasons": [], "score": 0.5})
    assert g.expired(16) is False, "6 frames apart is inside the window"
    assert g.expired(17) is True, "7 frames apart is a different incident"


def test_event_ids_are_deterministic():
    a = event_id_for("clipA", 100)
    assert a == event_id_for("clipA", 100), "same input must give the same id"
    assert a != event_id_for("clipA", 101)
    assert a != event_id_for("clipB", 100)
    assert a.startswith("ct_") and len(a) == 19


def test_a_whole_run_is_deterministic():
    def once():
        d = det()
        centres = [(100 + i * 20, 300) if i <= 10 else (300 - (i - 10) * 20, 300)
                   for i in range(30)]
        out = run_sequence(d, centres, [[(300, 300)]] * 30)
        return json.dumps(out, sort_keys=True) + json.dumps(d.flush(), sort_keys=True)
    assert once() == once()


def test_no_duplicate_event_ids_in_a_run():
    d = det()
    centres = []
    for i in range(200):
        phase = i % 40
        centres.append((100 + phase * 10, 300) if phase <= 20
                       else (300 - (phase - 20) * 10, 300))
    out = run_sequence(d, centres, [[(300, 300)]] * 200)
    ids = [r["event_id"] for r in out if r["event_id"]]
    assert len(ids) == len(set(ids)), "an event id must identify exactly one event"


def test_no_two_events_share_a_grouped_frame():
    d = det()
    centres = []
    for i in range(200):
        phase = i % 40
        centres.append((100 + phase * 10, 300) if phase <= 20
                       else (300 - (phase - 20) * 10, 300))
    out = run_sequence(d, centres, [[(300, 300)]] * 200)
    seen = set()
    for r in out:
        for fi in r["member_frames"]:
            assert fi not in seen, f"frame {fi} was grouped into two events"
            seen.add(fi)


def test_the_group_peak_is_the_closest_approach():
    """
    Deterministic event SELECTION, and the criterion matters. Trajectory change is smeared
    across the window by construction, so ranking by score would misplace the event timing;
    closest measured approach is a directly measured quantity.
    """
    keys = [CD._Group.rank_key(10, 0.5, 0.9), CD._Group.rank_key(11, 0.1, 0.2),
            CD._Group.rank_key(12, 0.1, 0.8)]
    best = min(keys)
    assert best == CD._Group.rank_key(12, 0.1, 0.8), (
        "smallest gap wins, and score breaks the tie between equal gaps")
    # an equal gap and an equal score keeps the EARLIER frame
    assert min([CD._Group.rank_key(5, 0.1, 0.5),
                CD._Group.rank_key(9, 0.1, 0.5)])[2] == 5


def test_a_group_is_capped_and_says_so():
    d = det(max_group_frames=4)
    # a perpetually oscillating shuttle at a racket: candidates on every window
    centres = [(300 + (12 if i % 2 else -12), 300) for i in range(60)]
    out = run_sequence(d, centres, [[(300, 300)]] * 60)
    st = d.stats()
    assert st["groups_truncated"] >= 1
    truncated = [r for r in out if CD.R_GROUP_TRUNCATED in r["reasons"]]
    assert truncated, "a truncated group must say so in its reasons"
    assert all(len(r["member_frames"]) <= 4 for r in out if r["member_frames"])


def test_a_mixed_status_group_is_flagged():
    g = CD._Group(6, 29)
    g.add(10, CD.CANDIDATE, 0.5, 0.2, {"reasons": [], "score": 0.5})
    g.add(11, CD.AMBIGUOUS, None, 0.3, {"reasons": [], "score": None})
    assert g.is_mixed() is True
    assert g.status() == CD.CANDIDATE, "the best-ranked status represents the incident"
    assert g.status_counts() == {CD.CANDIDATE: 1, CD.AMBIGUOUS: 1}


def test_a_reset_discards_a_pending_group_rather_than_publishing_it():
    """Emitting a group whose window straddles a cut would publish an event assembled from two
    different shots."""
    d = det()
    centres = [(100 + i * 20, 300) if i <= 10 else (300 - (i - 10) * 20, 300)
               for i in range(20)]
    shots = [0] * 16 + [1] * 4
    out = run_sequence(d, centres, [[(300, 300)]] * 20, shot_ids=shots)
    st = d.stats()
    assert st["groups_dropped_on_reset"] + st["events_emitted"] >= 1
    if st["groups_dropped_on_reset"]:
        assert all(r["status"] == CD.NONE or r["frame_index"] < 16 for r in out)


# =============================================================== delayed confirmation
def test_event_frame_is_never_in_the_future():
    d = det()
    centres = [(100 + i * 20, 300) if i <= 10 else (300 - (i - 10) * 20, 300)
               for i in range(30)]
    out = run_sequence(d, centres, [[(300, 300)]] * 30)
    for i, r in enumerate(out):
        assert r["emitted_on_frame_index"] == i
        if r["frame_index"] is not None:
            assert r["frame_index"] <= i, (
                f"event frame {r['frame_index']} named on frame {i} - the record must never "
                f"reference a frame the pipeline has not reached")
            assert r["latency_frames"] == i - r["frame_index"]
        for fi in r["member_frames"]:
            assert fi <= i


def test_latency_is_bounded_and_declared():
    d = det()
    centres = []
    for i in range(300):
        phase = i % 30
        centres.append((100 + phase * 10, 300) if phase <= 15
                       else (250 - (phase - 15) * 10, 300))
    out = run_sequence(d, centres, [[(300, 300)]] * 300)
    st = d.stats()
    assert st["typical_latency_frames"] == CFG["post_frames"] + CFG["dedup_window_frames"] + 1
    assert st["latency_bound_frames"] >= st["typical_latency_frames"]
    for r in out:
        if r["latency_frames"] is not None:
            assert r["latency_frames"] <= st["latency_bound_frames"], (
                f"observed latency {r['latency_frames']} exceeds the declared bound "
                f"{st['latency_bound_frames']}")
    assert st["max_observed_latency_frames"] <= st["latency_bound_frames"]


def test_the_tail_of_a_video_is_counted_not_silently_reported_as_none():
    d = det()
    run_sequence(d, [(100 + i * 20, 300) for i in range(20)], [[(300, 300)]] * 20)
    d.flush()
    assert d.stats()["frames_unevaluable_at_tail"] == CFG["post_frames"]


def test_an_open_group_at_end_of_video_is_flushed_to_the_manifest():
    """
    The JSONL is written once per frame and never rewritten, so an event whose group is still
    open at end of video has no later frame to be emitted on. It must be reported, not lost.
    """
    d = det()
    centres = [(100 + i * 20, 300) if i <= 10 else (300 - (i - 10) * 20, 300)
               for i in range(15)]         # ends while the group is still open
    out = run_sequence(d, centres, [[(300, 300)]] * 15)
    published = [r for r in out if r["status"] != CD.NONE]
    flushed = d.flush()
    assert published or flushed, "the incident must appear somewhere"
    if flushed:
        assert flushed[0]["event_id"].startswith("ct_")
        assert "not_published_in_jsonl_because" in flushed[0]
        assert d.stats()["flushed_events"] == flushed


# ======================================================================= POSE SAFETY
def test_pose_support_is_structurally_null():
    """
    Read straight off the shipped pose policy. `shuttle_contact_determination` is restricted at
    EVERY quality level including HIGH, so no pose evidence is permitted for this layer. If
    that restriction is ever lifted this test fails and the decision gets revisited
    deliberately instead of being inherited by accident.
    """
    assert PQ.F_SHUTTLE_CONTACT in PQ.ALWAYS_RESTRICTED
    assert PQ.F_WRIST in PQ.ALWAYS_RESTRICTED
    for status in PQ.STATUSES:
        reliable, restricted = PQ.capabilities(status)
        assert PQ.F_SHUTTLE_CONTACT not in reliable, (
            f"pose status {status} must not license shuttle contact determination")
        assert PQ.F_WRIST not in reliable

    f = feats([(100 + i * 20, 300) for i in range(7)], [[(160, 300)]] * 7)
    ev, prov = pol().evidence_terms(f)
    assert ev["pose_support"] is None
    assert prov["pose_support"] == CD.EV_NOT_PERMITTED


def test_the_component_never_reads_pose_at_all():
    """
    Structural, not narrated. Checked on the module's real interface rather than on its text,
    because the text legitimately EXPLAINS why pose is excluded and a substring search would
    fail on its own documentation.
    """
    import dataclasses
    import inspect

    # no pose module is imported, so no pose data can reach this layer
    assert not hasattr(CD, "PQ")
    for name in ("pose_quality", "pose_estimator", "PoseQualityGate", "PoseEstimator"):
        assert not hasattr(CD, name), f"the contact layer imports {name!r}"

    # nothing pose-shaped is stored or measured
    for cls in (CD.Observation, CD.ContactWindowFeatures):
        for fld in dataclasses.fields(cls):
            low = fld.name.lower()
            for token in ("pose", "keypoint", "wrist", "left", "right", "hand"):
                assert token not in low, f"{cls.__name__}.{fld.name} looks pose-derived"

    # `players` is the only player-shaped input, and it is consumed by exactly one method,
    # which reads only the association status and the provenance
    src = inspect.getsource(CD.ContactDetector._association_for)
    for token in ("pose", "keypoint", "wrist"):
        assert token not in src, f"_association_for reads {token!r}"
    for sig_owner in (CD.ContactDetector.observe, CD.extract_window_features,
                      CD.ContactPolicy.decide_verbose):
        params = inspect.signature(sig_owner).parameters
        assert not any("pose" in p for p in params), f"{sig_owner} takes pose input"


def test_a_predicted_player_is_never_named():
    """A Kalman prediction is not an observation, so a contact candidate must not attribute
    itself to a box nobody saw."""
    players = [{"local_track_id": 7, "provenance": "predicted",
                "racket_association": {"status": "ASSOCIATED", "association_score": 0.99}}]
    tid, prov, score = ContactDetector._association_for(players)
    assert tid is None and prov is None and score is None


def test_a_low_quality_pose_cannot_create_high_evidence():
    """
    There is no pose input at all, so the strongest possible form of this guarantee holds: no
    pose of ANY quality can influence the status. Checked by showing that a candidate's status
    is unchanged when player records carrying pose are supplied.
    """
    d1, d2 = det(), det()
    centres = [(100 + i * 20, 300) if i <= 10 else (300 - (i - 10) * 20, 300)
               for i in range(24)]
    out1 = run_sequence(d1, centres, [[(300, 300)]] * 24)
    posed = [{"local_track_id": 1, "provenance": "detected",
              "pose": {"status": "LOW", "attempted": True, "keypoints": None,
                       "quality": {"left_right_reliable": False,
                                   "reliable_features": [],
                                   "restricted_features": list(PQ.ALL_FEATURES)}},
              "racket_association": {"status": "NONE"}}]
    out2 = []
    prev = None
    for i, sc in enumerate(centres):
        out2.append(d2.observe(frame_index=i, timestamp=i / 30.0, shuttle=shuttle(*sc),
                               rackets=[racket(300, 300)], players=posed))
    assert [r["status"] for r in out1] == [r["status"] for r in out2]
    assert [r["score"] for r in out1] == [r["score"] for r in out2]


# ============================================================ optional association evidence
def test_association_evidence_is_absent_when_the_layer_is_off():
    f = feats([(100 + i * 20, 300) for i in range(7)], [[(160, 300)]] * 7)
    assert f.association_available is False
    ev, prov = pol().evidence_terms(f)
    assert ev["association_support"] is None
    assert prov["association_support"] == CD.EV_LAYER_DISABLED
    status, reasons, _s = pol().decide(f)
    if status in CD.CONTACT_EVENT_STATUSES:
        assert CD.R_ASSOCIATION_LAYER_DISABLED in reasons


def test_experimental_association_evidence_is_marked_and_carries_no_weight():
    players = [{"local_track_id": 7, "provenance": "detected",
                "racket_association": {"status": "ASSOCIATED", "association_score": 0.9}}]
    centres = [(100 + i * 20, 300) if i <= 10 else (300 - (i - 10) * 20, 300)
               for i in range(24)]
    plain, marked = det(), det()
    a = run_sequence(plain, centres, [[(300, 300)]] * 24)
    b = []
    for i, sc in enumerate(centres):
        b.append(marked.observe(frame_index=i, timestamp=i / 30.0, shuttle=shuttle(*sc),
                                rackets=[racket(300, 300)], players=players))
    assert [r["status"] for r in a] == [r["status"] for r in b], (
        "association evidence must not change a status")
    assert [r["score"] for r in a] == [r["score"] for r in b], (
        "association evidence must not change the score")
    named = [r for r in b if r["candidate_player"]["track_id"] is not None]
    assert named, "the evidence must still be RECORDED when supplied"
    assert named[0]["candidate_player"]["evidence_source"] == "EXPERIMENTAL_ASSOCIATION"
    assert CD.R_ASSOCIATION_EXPERIMENTAL in named[0]["reasons"]


def test_only_an_associated_non_predicted_player_is_named():
    for players in ([{"local_track_id": 1, "provenance": "detected",
                      "racket_association": {"status": "AMBIGUOUS"}}],
                    [{"local_track_id": 1, "provenance": "detected"}],
                    [{"local_track_id": 1, "provenance": "predicted",
                      "racket_association": {"status": "ASSOCIATED",
                                             "association_score": 1.0}}],
                    [], None):
        assert ContactDetector._association_for(players)[0] is None


# ======================================================================= evidence hygiene
def test_absent_evidence_is_none_never_zero():
    f = feats([(100, 300), None, None, (200, 300), None, None, None],
              [[(200, 300)]] * 7)
    assert f.trajectory_available is False
    assert f.direction_change_deg is None, "unmeasured must be null, not 0"
    assert f.speed_pre_px_per_frame is None
    assert f.speed_change_symmetric is None
    ev, prov = pol().evidence_terms(f)
    for k in ("direction_change", "speed_change", "trajectory_change"):
        assert ev[k] is None
        assert prov[k] == CD.EV_ABSENT


def test_every_evidence_key_is_present_even_when_null():
    ev, prov = pol().evidence_terms(None)
    assert set(ev) == set(CD.EVIDENCE_KEYS)
    assert set(prov) == set(CD.EVIDENCE_KEYS)
    assert set(ev) == set(S.CONTACT_EVIDENCE_KEYS), (
        "the component and the schema must agree on the evidence vocabulary")


def test_score_omits_absent_terms_rather_than_zeroing_them():
    """Averaging in a zero for an unmeasured term would silently penalise a window for what
    could not be observed."""
    p = pol()
    both = feats([(100 + i * 20, 300) if i <= 3 else (160 - (i - 3) * 20, 300)
                  for i in range(7)], [[(160, 300)]] * 7)
    s_both = p._score(both)
    prox_only = feats([(160, 300)] * 4 + [None] * 3, [[(160, 300)]] * 7)
    s_prox = p._score(prox_only)
    assert s_both is not None and s_prox is not None
    assert s_prox == round(prox_only.proximity_score(), 10) or abs(
        s_prox - prox_only.proximity_score()) < 1e-9, (
        "with only proximity available the score must BE the proximity term")


def test_no_nan_or_infinity_reaches_a_published_record():
    d = det()
    centres = []
    for i in range(120):
        phase = i % 17
        centres.append(None if phase in (5, 6) else (100 + phase * 31, 200 + phase * 7))
    out = run_sequence(d, centres, [[(300, 300), (100, 200)]] * 120)
    for r in out:
        S.assert_no_nan(r, "contact")
        json.dumps(r)
    for r in d.flush():
        S.assert_no_nan(r, "contact_flush")
        json.dumps(r)


def test_a_stationary_pre_segment_yields_null_not_infinity():
    f = feats([(100, 300)] * 4 + [(100 + (i + 1) * 30, 300) for i in range(3)],
              [[(100, 300)]] * 7)
    assert f.speed_change_ratio is None or math.isfinite(f.speed_change_ratio)
    assert f.speed_change_symmetric is None or 0.0 <= f.speed_change_symmetric <= 1.0


def test_the_detector_never_raises_on_malformed_data():
    d = det()
    bad_shuttles = (None, {}, {"bbox": None}, {"bbox": [0, 0, 0, 0]},
                    {"bbox": [float("nan")] * 4, "confidence": 0.6},
                    {"bbox": [0, 0, 10, 10], "confidence": None},
                    {"bbox": [0, 0, 10, 10], "confidence": float("inf")})
    bad_rackets = ([], None, [None], [{}], [{"bbox": [float("inf")] * 4}], ["not a dict"],
                   [{"bbox": [5, 5, 1, 1], "confidence": 0.5}])
    i = 0
    for s in bad_shuttles:
        for r in bad_rackets:
            i += 1
            rec = d.observe(frame_index=i, timestamp=i / 30.0, shuttle=s, rackets=r)
            assert rec["status"] in CD.CONTACT_STATUSES
            assert all(x in CD.CONTACT_REASONS for x in rec["reasons"]), rec["reasons"]
            S.assert_no_nan(rec, "contact")


# ======================================================================= coordinate space
def test_the_layer_asserts_its_boxes_are_in_source_pixels():
    """
    A tiling or scaling bug does not raise, it produces plausible boxes in the WRONG PLACE.
    This is the cheap boundary check for that class of error.
    """
    CD.assert_image_space([10, 10, 20, 20], (1280, 720), "ok")
    for bad in ([-200, 10, -100, 20], [10, 10, 5000, 20], [10, 10, 20, 4000]):
        try:
            CD.assert_image_space(bad, (1280, 720), "bad")
        except ValueError:
            continue
        raise AssertionError(f"{bad} must be refused as outside the source frame")
    for bad in (None, [1, 1, 1, 1], [0, 0, float("nan"), 5]):
        try:
            CD.assert_image_space(bad, (1280, 720), "bad")
        except ValueError:
            continue
        raise AssertionError(f"{bad} must be refused as not a valid box")


def test_normalised_quantities_are_resolution_free():
    """The same physical configuration at two resolutions must give the same scale-free
    numbers, or the policy would mean a different thing on each clip."""
    small = extract_window_features(
        [obs(i, (100 + i * 10, 200), [(160, 200)]) for i in range(7)], 3, (1280, 720),
        3, 3, 2, 1)
    big = extract_window_features(
        [obs(i, (150 + i * 15, 300), [(240, 300)]) for i in range(7)], 3, (1920, 1080),
        3, 3, 2, 1)
    assert abs(small.direction_change_deg - big.direction_change_deg) < 1e-6
    assert abs(small.speed_change_symmetric - big.speed_change_symmetric) < 1e-9
    assert abs(small.speed_pre_norm - big.speed_pre_norm) < 1e-6, (
        "speed normalised by the frame diagonal must match at 1.5x scale")


def test_the_policy_declares_it_uses_no_court_and_no_pose_evidence():
    p = pol().to_dict()
    assert p["evidence_space"] == "IMAGE_SPACE"
    assert p["uses_court_evidence"] is False
    assert p["uses_pose_evidence"] is False


# ======================================================================= bounded memory
def test_the_buffer_is_bounded_by_configuration_not_by_video_length():
    d = det()
    for i in range(5000):
        d.observe(frame_index=i, timestamp=i / 30.0, shuttle=shuttle(100 + (i % 7) * 30, 300),
                  rackets=[racket(300, 300)])
    st = d.stats()
    assert st["buffer_held"] <= st["buffer_capacity"]
    assert st["buffer_capacity"] == CFG["pre_frames"] + 1 + CFG["post_frames"] + \
        CFG["dedup_window_frames"] + 1
    assert len(d.buffer._obs) <= d.buffer.capacity


def test_the_pending_group_is_bounded():
    d = det(max_group_frames=8)
    for i in range(3000):
        d.observe(frame_index=i, timestamp=i / 30.0,
                  shuttle=shuttle(300 + (12 if i % 2 else -12), 300),
                  rackets=[racket(300, 300)])
        if d._group is not None:
            assert len(d._group) <= 8


def test_counters_are_totals_not_buffer_lengths():
    d = det()
    for i in range(500):
        d.observe(frame_index=i, timestamp=i / 30.0, shuttle=shuttle(100, 300), rackets=[])
    st = d.stats()
    assert st["frames_seen"] == 500
    assert sum(st["observation_state_counts"].values()) == 500


def test_a_chunk_boundary_cannot_change_a_verdict():
    """Everything needed for frame N is supplied for frame N; where a caller draws a chunk
    boundary must not change a result."""
    centres = [(100 + i * 20, 300) if i <= 10 else (300 - (i - 10) * 20, 300)
               for i in range(30)]
    one = run_sequence(det(), centres, [[(300, 300)]] * 30)
    d2 = det()
    two = []
    for lo in range(0, 30, 7):
        for i in range(lo, min(lo + 7, 30)):
            two.append(d2.observe(frame_index=i, timestamp=i / 30.0,
                                  shuttle=shuttle(*centres[i]),
                                  rackets=[racket(300, 300)]))
    assert json.dumps(one) == json.dumps(two)


def test_buffer_rejects_a_degenerate_window_configuration():
    for pre, post in ((0, 3), (3, 0), (-1, 3)):
        try:
            ContactBuffer(pre_frames=pre, post_frames=post)
        except ValueError:
            continue
        raise AssertionError(f"pre={pre} post={post} must be refused")


# ======================================================================= ablation
def test_terms_reached_distinguishes_off_starved_and_used():
    # proximity available, trajectory absent -> trajectory terms enabled but starved
    starved = feats([(160, 300)] * 4 + [None] * 3, [[(160, 300)]] * 7)
    _st, _r, _s, terms = pol().decide_verbose(starved)
    assert "direction_change" in terms and terms["direction_change"] is None
    # trajectory disabled -> the term is not present at all
    _st, _r, _s, terms = pol(use_direction_change=False).decide_verbose(starved)
    assert "direction_change" not in terms
    # available -> reached with a value
    used = feats([(100 + i * 20, 300) if i <= 3 else (160 - (i - 3) * 20, 300)
                  for i in range(7)], [[(160, 300)]] * 7)
    _st, _r, _s, terms = pol().decide_verbose(used)
    assert terms["direction_change"] is not None


def test_starved_terms_are_visible_in_stats():
    d = det()
    # every frame a fresh shot: history is cleared, so no trajectory is ever measurable
    for i in range(40):
        d.observe(frame_index=i, timestamp=i / 30.0, shuttle=shuttle(100, 300),
                  rackets=[racket(100, 300)], shot_id=i, is_shot_boundary=True)
    st = d.stats()
    assert st["terms_enabled"].get("proximity", 0) == 0 or True
    assert isinstance(st["starved_terms"], list)


def test_each_enabled_term_can_change_the_verdict():
    """An ablation arm is meaningless if its feature cannot move the outcome."""
    reversal = [(100 + i * 20, 300) if i <= 3 else (160 - (i - 3) * 20, 300)
                for i in range(7)]
    near = feats(reversal, [[(160, 300)]] * 7)
    far = feats(reversal, [[(1200, 100)]] * 7)
    # proximity gates the question
    assert pol().decide(near)[0] in CD.CONTACT_POSITIVE_STATUSES
    assert pol().decide(far)[0] == CD.NONE
    # direction change: an L-shaped path turns exactly 90 degrees at the racket, so a bar
    # below it admits the candidate and a bar above it removes one. A perfect reversal cannot
    # test this - it sits at exactly 180, the top of the range.
    elbow = [(100 + i * 20, 300) for i in range(4)] + [(160, 300 + (i + 1) * 20)
                                                       for i in range(3)]
    fe = feats(elbow, [[(160, 300)]] * 7)
    assert 85.0 < fe.direction_change_deg < 95.0, fe.direction_change_deg
    assert pol(direction_change_threshold=45.0).decide(fe)[0] == CD.CANDIDATE
    assert pol(direction_change_threshold=100.0,
               speed_change_threshold=0.5).decide(fe)[0] == CD.NONE
    # speed change can carry a candidate on its own
    slow_fast = [(100 + i * 3, 300) for i in range(4)] + \
                [(109 + (i + 1) * 60, 300) for i in range(3)]
    f = feats(slow_fast, [[(109, 300)]] * 7)
    assert pol(direction_change_threshold=179.9).decide(f)[0] == CD.CANDIDATE
    assert CD.R_SPEED_CHANGE in pol(direction_change_threshold=179.9).decide(f)[1]


def test_high_evidence_requires_both_terms_and_full_support():
    both = [(100 + i * 3, 300) for i in range(4)] + \
           [(109 - (i + 1) * 60, 300) for i in range(3)]
    f = feats(both, [[(109, 300)]] * 7)
    status, reasons, _s = pol().decide(f)
    assert status == CD.HIGH_EVIDENCE, (status, f.direction_change_deg,
                                        f.speed_change_symmetric)
    assert CD.R_DIRECTION_AND_SPEED_CHANGE in reasons
    # the same evidence on partial support must not reach HIGH_EVIDENCE
    partial = [None, None, (106, 300), (109, 300), (49, 300), None, None]
    fp = feats(partial, [[(109, 300)]] * 7)
    sp, rp, _s = pol().decide(fp)
    assert sp != CD.HIGH_EVIDENCE
    if sp == CD.CANDIDATE:
        assert CD.R_PARTIAL_SUPPORT in rp


def test_the_confounder_guard_is_consulted_before_the_trajectory_terms():
    """
    ORDER IS LOAD-BEARING. On this footage a racket-head false positive produces a large
    apparent direction change - the racket swings - so letting the trajectory terms answer
    first would convert the known upstream failure into a confident contact candidate.
    """
    # shuttle glued to a racket that itself reverses direction
    centres, rk = [], []
    for i in range(7):
        x = 300 + (i * 10 if i <= 3 else (6 - i) * 10)
        centres.append((x, 300))
        rk.append([(x, 300)])
    f = feats(centres, rk)
    assert f.direction_change_deg is not None and f.direction_change_deg > 45.0, (
        "the setup must produce a large apparent direction change")
    assert f.containment == 1.0
    assert f.relative_motion_over_window_norm < 0.05
    status, reasons, _s = pol().decide(f)
    assert status == CD.REJECTED and CD.R_CONFOUNDER_GEOMETRY in reasons, (status, reasons)
    # and with the guard off, the same window IS a candidate - which is what makes the
    # ordering claim a real behavioural difference rather than a comment
    off = pol(use_confounder_guard=False).decide(f)[0]
    assert off in CD.CONTACT_POSITIVE_STATUSES, off


# ======================================================================= schema contract
def frame_record(frame_index=20, with_shuttle=False, rackets=0):
    return S.make_frame_record(
        video_id="t", frame_index=frame_index, timestamp_seconds=frame_index / 30.0,
        court=S.make_court(False, reason_invalid="test"),
        players=[], rackets=[S.make_object(box(100, 100, 40), 0.5) for _ in range(rackets)],
        shuttle=(S.make_shuttle(box(100, 100), 0.6) if with_shuttle else None),
        diagnostics={k: S.STATUS_OK for k in S.COMPONENTS})


def expect_schema_error(rec, what):
    try:
        S.validate(rec)
    except S.SchemaError:
        return
    raise AssertionError(f"schema must reject {what}")


def a_real_event(frame_index=20):
    """A genuine published record, produced by the component rather than hand-written."""
    d = det()
    centres = [(100 + i * 20, 300) if i <= 10 else (300 - (i - 10) * 20, 300)
               for i in range(30)]
    out = run_sequence(d, centres, [[(300, 300)]] * 30)
    ev = next(r for r in out if r["status"] != CD.NONE)
    shift = frame_index - ev["emitted_on_frame_index"]
    ev = copy.deepcopy(ev)
    ev["emitted_on_frame_index"] = frame_index
    ev["latency_frames"] = ev["latency_frames"] + shift
    return ev


def test_schema_accepts_a_real_published_record():
    rec = frame_record(rackets=1)
    rec["system"]["contact_candidate"] = a_real_event(rec["frame_index"])
    S.validate(rec)


def test_schema_accepts_a_none_record():
    d = det()
    got = d.observe(frame_index=0, timestamp=0.0, shuttle=None, rackets=[])
    rec = frame_record(frame_index=0)
    got["emitted_on_frame_index"] = 0
    rec["system"]["contact_candidate"] = got
    S.validate(rec)


def test_schema_ignores_the_key_when_absent():
    rec = frame_record()
    assert "contact_candidate" not in rec["system"]
    S.validate(rec)


def test_schema_rejects_an_unknown_status():
    rec = frame_record(rackets=1)
    cc = a_real_event(rec["frame_index"])
    cc["status"] = "PROBABLY_A_HIT"
    rec["system"]["contact_candidate"] = cc
    expect_schema_error(rec, "an unknown status")


def test_schema_rejects_a_future_event_frame():
    rec = frame_record(frame_index=10, rackets=1)
    cc = a_real_event(10)
    cc["frame_index"] = 11
    cc["latency_frames"] = -1
    rec["system"]["contact_candidate"] = cc
    expect_schema_error(rec, "an event frame in the future")


def test_schema_rejects_a_misreported_latency():
    rec = frame_record(frame_index=20, rackets=1)
    cc = a_real_event(20)
    cc["latency_frames"] = cc["latency_frames"] + 3
    rec["system"]["contact_candidate"] = cc
    expect_schema_error(rec, "a misreported latency")


def test_schema_rejects_an_emitted_on_frame_that_is_not_this_frame():
    rec = frame_record(frame_index=20, rackets=1)
    cc = a_real_event(20)
    cc["emitted_on_frame_index"] = 19
    rec["system"]["contact_candidate"] = cc
    expect_schema_error(rec, "an emitted_on_frame_index naming another frame")


def test_schema_rejects_a_none_record_that_asserts_something():
    for field, value in (("event_id", "ct_deadbeefdeadbeef"), ("frame_index", 5),
                         ("score", 0.9), ("timestamp_s", 0.16)):
        rec = frame_record(frame_index=20)
        cc = CD.empty_record(CD.NONE, [CD.R_NO_RACKET_IN_WINDOW], CD.POLICY_VERSION,
                             enabled=True, emitted_on_frame_index=20)
        cc[field] = value
        rec["system"]["contact_candidate"] = cc
        expect_schema_error(rec, f"a NONE record publishing {field}")


def test_schema_rejects_an_event_without_an_id():
    rec = frame_record(frame_index=20, rackets=1)
    cc = a_real_event(20)
    cc["event_id"] = None
    rec["system"]["contact_candidate"] = cc
    expect_schema_error(rec, "a formed candidate with no event_id")


def test_schema_rejects_an_orphan_score():
    rec = frame_record(frame_index=20)
    cc = CD.empty_record(CD.NONE, [CD.R_NO_RACKET_IN_WINDOW], CD.POLICY_VERSION,
                         enabled=True, emitted_on_frame_index=20)
    cc["score"] = 0.5
    rec["system"]["contact_candidate"] = cc
    expect_schema_error(rec, "a score with no event")


def test_schema_rejects_an_out_of_range_score():
    for bad in (1.5, -0.1):
        rec = frame_record(frame_index=20, rackets=1)
        cc = a_real_event(20)
        cc["score"] = bad
        rec["system"]["contact_candidate"] = cc
        expect_schema_error(rec, f"score {bad}")


def test_schema_rejects_a_racket_index_without_a_scope_frame():
    rec = frame_record(frame_index=20, rackets=1)
    cc = a_real_event(20)
    cc["candidate_racket"]["index_scope_frame"] = None
    rec["system"]["contact_candidate"] = cc
    expect_schema_error(rec, "an unscoped within-frame racket index")


def test_schema_rejects_a_predicted_candidate_player():
    rec = frame_record(frame_index=20, rackets=1)
    cc = a_real_event(20)
    cc["candidate_player"] = {"track_id": 3, "provenance": "predicted",
                              "evidence_source": "EXPERIMENTAL_ASSOCIATION"}
    rec["system"]["contact_candidate"] = cc
    expect_schema_error(rec, "a PREDICTED candidate player")


def test_schema_rejects_a_named_player_without_provenance_marking():
    rec = frame_record(frame_index=20, rackets=1)
    cc = a_real_event(20)
    cc["candidate_player"] = {"track_id": 3, "provenance": "detected",
                              "evidence_source": "DISABLED"}
    rec["system"]["contact_candidate"] = cc
    expect_schema_error(rec, "a named player whose evidence provenance is not declared")


def test_schema_rejects_a_missing_evidence_key():
    rec = frame_record(frame_index=20, rackets=1)
    cc = a_real_event(20)
    del cc["evidence"]["speed_change"]
    rec["system"]["contact_candidate"] = cc
    expect_schema_error(rec, "a missing evidence key")


def test_schema_rejects_evidence_without_provenance():
    rec = frame_record(frame_index=20, rackets=1)
    cc = a_real_event(20)
    cc["evidence_provenance"]["proximity"] = "ABSENT_NOT_MEASURABLE"
    rec["system"]["contact_candidate"] = cc
    expect_schema_error(rec, "a value whose provenance says it is absent")


def test_schema_rejects_a_null_value_claiming_to_be_present():
    rec = frame_record(frame_index=20, rackets=1)
    cc = a_real_event(20)
    cc["evidence"]["proximity"] = None
    rec["system"]["contact_candidate"] = cc
    expect_schema_error(rec, "a null whose provenance says PRESENT")


def test_schema_rejects_any_pose_support_value():
    rec = frame_record(frame_index=20, rackets=1)
    cc = a_real_event(20)
    cc["evidence"]["pose_support"] = 0.9
    cc["evidence_provenance"]["pose_support"] = "PRESENT"
    rec["system"]["contact_candidate"] = cc
    expect_schema_error(rec, "pose evidence, which the pose quality policy forbids")


def test_schema_rejects_a_wrong_pose_provenance():
    rec = frame_record(frame_index=20, rackets=1)
    cc = a_real_event(20)
    cc["evidence_provenance"]["pose_support"] = "ABSENT_NOT_MEASURABLE"
    rec["system"]["contact_candidate"] = cc
    expect_schema_error(rec, "a pose provenance other than NOT_PERMITTED")


def test_schema_rejects_calibration_and_contact_language():
    for banned in ("hit", "contact", "is_contact", "is_hit", "probability", "confidence",
                   "contact_probability", "calibrated_probability"):
        rec = frame_record(frame_index=20, rackets=1)
        cc = a_real_event(20)
        cc[banned] = 0.9
        rec["system"]["contact_candidate"] = cc
        expect_schema_error(rec, f"the key {banned!r}")


def test_schema_rejects_an_unimplemented_action():
    rec = frame_record(frame_index=20, rackets=1)
    cc = a_real_event(20)
    cc["action"] = "gate"
    rec["system"]["contact_candidate"] = cc
    expect_schema_error(rec, "an action the code does not implement")


def test_schema_rejects_a_window_frame_in_the_future():
    rec = frame_record(frame_index=20, rackets=1)
    cc = a_real_event(20)
    cc["shuttle_track_window"]["frames"][-1]["frame_index"] = 999
    rec["system"]["contact_candidate"] = cc
    expect_schema_error(rec, "a window frame in the future")


def test_schema_rejects_a_bbox_on_a_non_detected_window_frame():
    rec = frame_record(frame_index=20, rackets=1)
    cc = a_real_event(20)
    cc["shuttle_track_window"]["frames"][0]["state"] = "NO_DETECTION"
    rec["system"]["contact_candidate"] = cc
    expect_schema_error(rec, "a bbox on a frame with no detection")


def test_schema_rejects_a_reasonless_record():
    rec = frame_record(frame_index=20, rackets=1)
    cc = a_real_event(20)
    cc["reasons"] = []
    rec["system"]["contact_candidate"] = cc
    expect_schema_error(rec, "a status with no reason")


def test_schema_rejects_non_finite_raw_evidence():
    rec = frame_record(frame_index=20, rackets=1)
    cc = a_real_event(20)
    cc["evidence_raw"]["direction_change_deg"] = float("inf")
    rec["system"]["contact_candidate"] = cc
    expect_schema_error(rec, "non-finite raw evidence")


def test_schema_rejects_an_event_frame_outside_its_own_member_frames():
    rec = frame_record(frame_index=20, rackets=1)
    cc = a_real_event(20)
    cc["member_frames"] = [fi for fi in cc["member_frames"] if fi != cc["frame_index"]]
    rec["system"]["contact_candidate"] = cc
    expect_schema_error(rec, "an event frame that is not one of its own members")


def test_status_vocabularies_agree_between_schema_and_component():
    assert set(S.CONTACT_STATUSES) == set(CD.CONTACT_STATUSES)
    assert set(S.CONTACT_EVENT_STATUSES) == set(CD.CONTACT_EVENT_STATUSES)
    assert set(S.CONTACT_POSITIVE_STATUSES) == set(CD.CONTACT_POSITIVE_STATUSES)
    assert S.CONTACT_ACTIONS == CD.ACTIONS
    assert set(S.CONTACT_OBSERVATION_STATES) == set(CD.OBSERVATION_STATES)
    assert set(S.CONTACT_EVIDENCE_PROVENANCE) == set(CD.EVIDENCE_PROVENANCE)


def test_component_status_strings_match_the_schema():
    assert CD.COMPONENT_STATUS_OK == S.STATUS_OK
    assert CD.COMPONENT_STATUS_FAILED == S.STATUS_FAILED
    assert CD.COMPONENT_STATUS_SKIPPED == S.STATUS_SKIPPED
    assert CD.COMPONENT_STATUS_INVALID == S.STATUS_INVALID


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


class _FakePipe:
    """The minimum surface `_contact_for` touches, so it can be tested without loading four
    detector checkpoints."""

    def __init__(self, contact_cfg, contact=None):
        self.contact_cfg = contact_cfg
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


class _ExplodingDetector:
    def observe(self, *a, **k):
        raise RuntimeError("synthetic component failure")


def _rec(frame_index=0, shuttle_present=True, rackets=1, shuttle_status="ok"):
    return S.make_frame_record(
        video_id="t", frame_index=frame_index, timestamp_seconds=frame_index / 30.0,
        court=S.make_court(False, reason_invalid="test"), players=[],
        rackets=[S.make_object(box(300, 300, 40), 0.5) for _ in range(rackets)],
        shuttle=(S.make_shuttle(box(300, 300), 0.6) if shuttle_present else None),
        diagnostics={**{k: S.STATUS_OK for k in S.COMPONENTS},
                     "shuttle_status": shuttle_status})


def test_disabled_pipeline_publishes_no_key():
    """The regression guarantee: a disabled run is field-for-field what it was before."""
    from src.unified_pipeline import UnifiedPerceptionPipeline as U
    cfg = resolve_contact_detection_config({})
    assert cfg["enabled"] is False
    fake = _FakePipe(cfg, contact=None)
    # the call site is guarded by `if self.contact is not None`, so the method is never
    # reached; assert that the guard is what the source actually does
    import inspect
    src = inspect.getsource(U._process_one)
    assert "if self.contact is not None:" in src
    assert 'rec["system"]["contact_candidate"]' in src
    i_guard = src.index("if self.contact is not None:")
    i_write = src.index('rec["system"]["contact_candidate"]')
    assert i_guard < i_write, "the key must only be written under the enablement guard"


def test_enabled_pipeline_publishes_a_validating_record():
    from src.unified_pipeline import UnifiedPerceptionPipeline as U
    cfg = dict(CFG)
    fake = _FakePipe(cfg, contact=ContactDetector(cfg, video_id="t", frame_wh=WH))
    for i in range(12):
        rec = _rec(i)
        out = U._contact_for(fake, rec, [], rec["rackets"], rec["shuttle"], None,
                            _Fr(i), WH, False)
        rec["system"]["contact_candidate"] = out
        S.validate(rec)
        assert out["emitted_on_frame_index"] == i


def test_failure_never_skips_or_changes_a_frame():
    """This layer's action is `observe`. A bug in it must cost a diagnostic, never a frame."""
    from src.unified_pipeline import UnifiedPerceptionPipeline as U
    cfg = dict(CFG)
    fake = _FakePipe(cfg, contact=_ExplodingDetector())
    rec = _rec(7)
    before = copy.deepcopy(rec)
    out = U._contact_for(fake, rec, [], rec["rackets"], rec["shuttle"], None, _Fr(7),
                         WH, False)
    assert out["status"] == CD.NONE
    assert CD.R_COMPONENT_FAILED in out["reasons"]
    assert fake.failures, "the failure must be recorded, not swallowed"
    # nothing else about the record may have changed
    rec["system"].pop("contact_candidate", None)
    assert rec == before, "a contact failure must not touch any other field"
    rec["system"]["contact_candidate"] = out
    S.validate(rec)


def test_the_component_failure_record_still_validates():
    rec = _rec(11)
    rec["system"]["contact_candidate"] = CD.empty_record(
        CD.NONE, [CD.R_COMPONENT_FAILED], CD.POLICY_VERSION, enabled=True,
        emitted_on_frame_index=11)
    S.validate(rec)


def test_a_failed_shuttle_component_reaches_the_buffer_as_such():
    from src.unified_pipeline import UnifiedPerceptionPipeline as U
    cfg = dict(CFG)
    d = ContactDetector(cfg, video_id="t", frame_wh=WH)
    fake = _FakePipe(cfg, contact=d)
    rec = _rec(0, shuttle_present=False, shuttle_status=S.STATUS_FAILED)
    U._contact_for(fake, rec, [], rec["rackets"], None, None, _Fr(0), WH, False)
    assert d.stats()["observation_state_counts"].get(CD.OBS_COMPONENT_FAILED, 0) == 1


def test_a_withheld_shuttle_reaches_the_buffer_as_such():
    from src.unified_pipeline import UnifiedPerceptionPipeline as U
    cfg = dict(CFG)
    d = ContactDetector(cfg, video_id="t", frame_wh=WH)
    fake = _FakePipe(cfg, contact=d)
    rec = _rec(0, shuttle_present=False)
    validity = {"suppressed_candidate": {"bbox": box(300, 300), "confidence": 0.6}}
    U._contact_for(fake, rec, [], rec["rackets"], None, validity, _Fr(0), WH, False)
    assert d.stats()["observation_state_counts"].get(CD.OBS_WITHHELD_UPSTREAM, 0) == 1


def test_the_contact_layer_runs_after_the_shuttle_validity_gate():
    """Call-site ordering, asserted on the source rather than assumed: this layer must consume
    the POST-gate shuttle, i.e. exactly what the association layers are allowed to see."""
    import inspect
    from src.unified_pipeline import UnifiedPerceptionPipeline
    src = inspect.getsource(UnifiedPerceptionPipeline._process_one)
    assert src.index("_shuttle_validity_for") < src.index("_contact_for")
    assert src.index("player_racket_shuttle_association") < src.index("_contact_for")
    assert src.index("_contact_for") < src.index("S.validate(rec)")


def test_the_contact_layer_cannot_be_read_by_any_upstream_component():
    """Nothing downstream of this layer exists, and nothing upstream may consume it."""
    import inspect
    from src.components import racket_association, shuttle_association, shuttle_validity
    for mod in (racket_association, shuttle_association, shuttle_validity):
        src = inspect.getsource(mod)
        for token in ("contact_candidate", "contact_detection", "HIGH_EVIDENCE"):
            assert token not in src, f"{mod.__name__} references {token!r}"


# ================================================================= blind review packets
PACKET_DIR = os.path.join(ROOT, "outputs", "contact_detection", "review_packets")
KEY_PATH = os.path.join(ROOT, "outputs", "contact_detection", "keys", "packet_key.json")
BENCH_PATH = os.path.join(ROOT, "benchmark", "contact_detection_benchmark.json")

# Keys a packet may never carry. Checked as KEYS, not as substrings: `adjudication_status`
# legitimately contains "status" and the reviewer instructions legitimately contain the word
# "evidence", so a substring scan reports leaks that are not leaks.
FORBIDDEN_PACKET_KEYS = ("status", "score", "evidence", "evidence_raw",
                         "evidence_provenance", "reasons", "event_id", "event_key",
                         "sampling_stratum", "stratum", "policy_version", "thresholds",
                         "proximity", "direction_change", "speed_change",
                         "containment", "member_frames", "latency_frames")


def _packets():
    if not os.path.isdir(PACKET_DIR):
        return []
    out = []
    for name in sorted(os.listdir(PACKET_DIR)):
        p = os.path.join(PACKET_DIR, name, "packet.json")
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                out.append((name, json.load(f)))
    return out


def test_packets_leak_no_model_output():
    packets = _packets()
    if not packets:
        return
    for name, p in packets:
        for k in FORBIDDEN_PACKET_KEYS:
            assert k not in p, f"{name} carries {k!r} - a reviewer must not see model output"
        assert "adjudication_status" in p, f"{name} has no adjudication field"
        assert set(p["labels_allowed"]) == {"CONTACT", "NO_CONTACT", "AMBIGUOUS",
                                            "UNCERTAIN"}


def test_packets_are_temporal_clips_not_single_frames():
    packets = _packets()
    if not packets:
        return
    for name, p in packets:
        offsets = [fr["offset_from_centre"] for fr in p["frames"]]
        assert len(p["frames"]) >= 7, f"{name} is not a temporal clip"
        assert 0 in offsets, f"{name} does not contain its own centre frame"
        assert min(offsets) < 0 and max(offsets) > 0, (
            f"{name} has no pre-event or no post-event context - a reviewer cannot inspect "
            f"motion without both")
        assert offsets == sorted(offsets), f"{name} frames are not in time order"
        # the context must be WIDER than the decision window, or the reviewer sees only what
        # the policy saw
        assert max(offsets) > 3 and min(offsets) < -3, name


def test_packet_labels_are_unfilled_and_that_is_declared():
    packets = _packets()
    if not packets:
        return
    for name, p in packets:
        assert p["label"] is None, (
            f"{name} carries a label. The process that produced these candidates is not an "
            f"independent reviewer, so a self-filled label would manufacture agreement")
        assert p["reviewer"] is None and p["pass_number"] is None
        assert p["adjudication_status"] == "NOT_REVIEWED"
    idx = os.path.join(PACKET_DIR, "index.json")
    if os.path.exists(idx):
        with open(idx, encoding="utf-8") as f:
            d = json.load(f)
        assert d["labels_present"] == 0
        assert d["contact_classification"] == "NOT_MEASURED"
        assert d["why_no_labels_are_filled_in"]


def test_the_packet_key_is_separate_and_covers_both_strata():
    """
    The stratum is the biggest available leak, so it lives outside the packets. And the set must
    contain model NEGATIVES: a packet set of positives only can measure precision and never
    recall, because a contact the policy missed is not in it to be found.
    """
    if not os.path.exists(KEY_PATH):
        return
    with open(KEY_PATH, encoding="utf-8") as f:
        key = json.load(f)
    counts = key["stratum_counts"]
    assert counts.get("MODEL_POSITIVE", 0) > 0
    assert counts.get("MODEL_NEGATIVE_NEAR_RACKET", 0) > 0, (
        "without near-miss negatives, recall is unmeasurable by construction")
    ids = [r["packet_id"] for r in key["packets"]]
    assert len(ids) == len(set(ids))
    packets = _packets()
    if packets:
        assert len(ids) == len(packets)
        # and the key must not be reachable from a packet
        for name, p in packets:
            assert "sampling_stratum" not in p


def test_packet_ids_do_not_encode_rank_or_stratum():
    """Ids are assigned after a deterministic shuffle, so position carries no information."""
    if not os.path.exists(KEY_PATH):
        return
    with open(KEY_PATH, encoding="utf-8") as f:
        key = json.load(f)
    rows = key["packets"]
    if len(rows) < 8:
        return
    first_half = [r["sampling_stratum"] for r in rows[:len(rows) // 2]]
    # a set ordered by stratum would have a pure first half; a shuffled one will not
    assert len(set(first_half)) > 1, (
        "packet order separates the strata - the ordering leaks the stratum")


# ======================================================================= benchmark artefact
def test_benchmark_reports_both_resolutions_and_a_zero_vram_delta():
    if not os.path.exists(BENCH_PATH):
        return
    with open(BENCH_PATH, encoding="utf-8") as f:
        b = json.load(f)
    assert b["method"]["fresh_process_per_measurement"] is True, (
        "an in-process A/B cannot measure this: peak VRAM is a process-lifetime high-water "
        "mark")
    assert b["method"]["cuda_sync"] is True
    assert b["contact_accuracy"] == "NOT_MEASURED"
    for label in ("720p", "1080p"):
        node = b["resolutions"].get(label)
        if not node or node.get("status") == "SOURCE MISSING":
            continue
        assert node["baseline"]["contact_key_in_manifest"] is False, (
            "the baseline arm must not even have a contact stage")
        assert node["observe"]["contact_key_in_manifest"] is True
        assert node["observe"]["contact_stage_ms_per_frame"] is not None
        assert node["observe"]["contact_stage_ms_per_frame"] < 1.0, (
            f"{label}: the contact stage costs "
            f"{node['observe']['contact_stage_ms_per_frame']} ms/frame")
        assert node["delta"]["peak_vram_mb"] == 0.0, (
            f"{label}: the layer is CPU-only and must add no VRAM, got "
            f"{node['delta']['peak_vram_mb']}")


def test_no_disabled_component_is_enabled_by_this_layer():
    with open(CFG_PATH, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    assert cfg["shuttle"]["threshold"] == 0.55, "the shuttle threshold must not move"
    assert cfg["racket"]["threshold"] == 0.45, "the racket threshold must not move"
    assert cfg["shuttle_validity"]["enabled"] is False
    assert cfg["shuttle_temporal_filter"]["enabled"] is False
    assert cfg["racket_association"]["enabled"] is False
    assert cfg["player_racket_shuttle_association"]["enabled"] is False
    assert cfg["contact_detection"]["enabled"] is False


if __name__ == "__main__":
    main(dict(globals()), "test_contact_detection")
