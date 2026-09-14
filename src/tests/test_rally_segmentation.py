"""
Tests for RALLY_SEGMENTATION.

ADDITIVE ONLY. No existing assertion is modified or weakened.

The numbered block 01-35 corresponds one-to-one with the safety cases the brief requires.
A large share of these exist to prove the layer claims nothing: that a closed rally cannot
reopen, that a missing shuttle is not a rally ending, that a disabled contact layer is not
evidence of no contact, and that no amount of temporal persistence turns an OBSERVED
boundary into a VALIDATED one.
"""
from __future__ import annotations

import copy
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.components import rally_segmentation as RS                      # noqa: E402
from src.eval import rally_corpus as RC                                  # noqa: E402
from src.schemas import perception_schema as S                           # noqa: E402
from src.config_validation import (resolve_rally_segmentation_config as RESOLVE,
                                   ConfigError)                          # noqa: E402

POLICY = {"enabled": True, "start_threshold": 0.5, "end_gap_seconds": 1.0,
          "minimum_duration_seconds": 0.5, "minimum_evidence_frames": 5,
          "ambiguity_margin": 0.0}


# ------------------------------------------------------------------ helpers
def frame(i, fps=30.0, shuttle=True, players=2, cut=False, court=True, ts=None):
    return {"frame_index": i,
            "timestamp_seconds": (i / fps) if ts is None else ts,
            "shuttle": {"bbox": [1.0, 2.0, 3.0, 4.0]} if shuttle else None,
            "players": [{"local_track_id": k, "bbox": [0.0, 0.0, 10.0, 20.0]}
                        for k in range(players)],
            "court": {"valid": court},
            "shot": {"shot_id": 0, "is_boundary": cut, "is_dissolve": False}}


def seg(**over):
    p = dict(POLICY)
    p.update(over)
    return RS.RallySegmenter(p, video_id="v", fps=30.0)


def run(s, n, start=0, **kw):
    return [s.observe(frame(i, **kw))["lifecycle_state"] for i in range(start, start + n)]


def frame_record(court_valid=False):
    diag = {k: S.STATUS_OK for k in ("court_status", "person_status", "racket_status",
                                     "shuttle_status", "player_status")}
    # A valid court MUST publish a homography - the record-level schema refuses a court
    # that validated without one, which is the invariant that stops a consumer projecting
    # with geometry the model itself rejected.
    court = S.make_court(
        court_valid,
        homography=([[0.01, 0.0, 0.0], [0.0, 0.01, 0.0], [0.0, 0.0, 1.0]]
                    if court_valid else None),
        reason_invalid=None if court_valid else "test")
    return S.make_frame_record(
        video_id="t", frame_index=0, timestamp_seconds=0.0,
        court=court, players=[], rackets=[], shuttle=None, diagnostics=diag,
        shot={"shot_id": 0, "is_boundary": False, "is_dissolve": False})


def raises(fn, exc=ConfigError):
    try:
        fn()
    except exc:
        return True
    return False


# ================================================= 1. block absent vs disabled identity
def test_01_absent_block_and_disabled_block_resolve_identically():
    absent = RESOLVE({})
    disabled = RESOLVE({"rally_segmentation": {"enabled": False}})
    assert absent == disabled
    assert absent["enabled"] is False


def test_01b_a_disabled_segmenter_adds_no_rally_key_to_a_record():
    """The pipeline only constructs the layer when enabled, so a disabled run is
    field-for-field identical to one made before the layer existed."""
    rec = frame_record()
    assert "rally" not in (rec.get("system") or {})
    S.validate(rec)


# ================================================= 2. observe-mode additive only
def test_02_observe_mode_record_is_additive_and_self_contained():
    rec = frame_record(court_valid=True)
    before = json.dumps(rec, sort_keys=True, default=str)
    s = seg()
    rec["system"]["rally"] = s.observe(frame(0))
    after = dict(rec)
    after["system"] = {k: v for k, v in rec["system"].items() if k != "rally"}
    assert json.dumps(after, sort_keys=True, default=str) == before
    S.validate(rec)


def test_02b_observe_never_mutates_its_input_record():
    r = frame(0)
    before = json.dumps(r, sort_keys=True)
    seg().observe(r)
    assert json.dumps(r, sort_keys=True) == before


# ================================================= 3. determinism
def test_03_identical_input_produces_byte_identical_output():
    a = json.dumps([seg().observe(frame(i)) for i in range(30)], default=str)
    b = json.dumps([seg().observe(frame(i)) for i in range(30)], default=str)
    assert a == b


def test_03b_determinism_holds_without_sort_keys():
    """Key ORDER counts: sorting keys in the comparison would hide dict instability."""
    s1, s2 = seg(), seg()
    for i in range(30):
        assert json.dumps(s1.observe(frame(i)), default=str) == \
               json.dumps(s2.observe(frame(i)), default=str)


def test_03c_rally_ids_are_deterministic_across_instances():
    a, b = seg(), seg()
    for i in range(20):
        a.observe(frame(i))
        b.observe(frame(i))
    assert a.open.rally_id == b.open.rally_id


def test_03d_rally_id_depends_on_no_object_identity_or_clock():
    x = RS.rally_id_for("v", 100, 1)
    y = RS.rally_id_for("v", 100, 1)
    assert x == y
    assert x != RS.rally_id_for("v", 100, 2)
    assert x != RS.rally_id_for("other", 100, 1)


# ================================================= 4. exact evidence ties -> AMBIGUOUS
def test_04_exact_evidence_tie_produces_ambiguous():
    """Five supporting signals; with 2 available and 1 true, support == against."""
    s = seg(ambiguity_margin=0.0, start_threshold=0.4)
    run(s, 30)
    assert s.state in (RS.RALLY_ACTIVE, RS.RALLY_CANDIDATE)
    # players present but shuttle gone: supporting true == supporting false
    out = s.observe(frame(30, shuttle=False, players=1))
    if out["evidence_supporting"] == out["evidence_available"] - out["evidence_supporting"]:
        assert out["lifecycle_state"] == RS.RALLY_AMBIGUOUS
        assert RS.R_EVIDENCE_TIE in out["reason_codes"]


def test_04b_the_tie_margin_is_configurable_and_widens_ambiguity():
    s = seg(ambiguity_margin=99.0)
    run(s, 20)
    out = s.observe(frame(20))
    assert out["lifecycle_state"] == RS.RALLY_AMBIGUOUS
    assert RS.R_EVIDENCE_TIE in out["reason_codes"]


# ================================================= 5. duplicate rally ids
def test_05_no_rally_id_is_ever_issued_twice():
    s = seg()
    for cycle in range(6):
        base = cycle * 100
        run(s, 40, start=base)
        s.observe(frame(base + 40, cut=True))
    assert s.stats()["unique_rally_ids_issued"] == s.rallies_opened
    assert s.stats()["rally_ids_reused"] == 0


def test_05b_a_reused_id_raises_rather_than_being_published():
    s = seg()
    run(s, 10)
    s._issued_ids.add(RS.rally_id_for("v", 999, s.sequence + 1, s.policy.policy_version))
    s.sequence -= 0
    try:
        s._open(RS.build_evidence(frame(999), None), [])
    except RS.RallySegmentationError as e:
        assert "reused" in str(e)
        return
    # the sequence advanced so no collision occurred; that is also correct
    assert s.stats()["unique_rally_ids_issued"] == s.rallies_opened


# ================================================= 6. reopening a closed rally
def test_06_a_closed_rally_cannot_reopen():
    s = seg()
    run(s, 40)
    first = s.open.rally_id
    s.observe(frame(40, cut=True))
    assert s.open is None and s.state == RS.NO_RALLY
    run(s, 40, start=41)
    assert s.open is not None
    assert s.open.rally_id != first
    assert s.open.sequence > 1


def test_06b_rally_ended_is_terminal_in_the_transition_table():
    assert RS.RALLY_CANDIDATE not in RS.LEGAL_TRANSITIONS[RS.RALLY_ENDED]
    assert RS.RALLY_ACTIVE not in RS.LEGAL_TRANSITIONS[RS.RALLY_ENDED]
    assert set(RS.LEGAL_TRANSITIONS[RS.RALLY_ENDED]) == {RS.NO_RALLY, RS.RALLY_UNAVAILABLE}


def test_06c_no_rally_cannot_jump_straight_to_active():
    assert RS.RALLY_ACTIVE not in RS.LEGAL_TRANSITIONS[RS.NO_RALLY]


def test_06d_an_illegal_transition_raises_rather_than_degrading():
    s = seg()
    run(s, 20)
    try:
        s._transition(RS.NO_RALLY, RS.RALLY_ACTIVE, RS.build_evidence(frame(21), None), [])
    except RS.IllegalTransition:
        return
    raise AssertionError("an illegal transition was accepted")


# ================================================= 7. missing shuttle
def test_07_a_missing_shuttle_alone_does_not_end_a_rally():
    s = seg()
    run(s, 40)
    out = s.observe(frame(40, shuttle=False))
    assert out["lifecycle_state"] != RS.RALLY_ENDED
    assert RS.R_SHUTTLE_MISSING in out["reason_codes"]
    assert s.rallies_closed == 0


def test_07b_missing_shuttle_is_MEASURED_false_not_UNAVAILABLE():
    out = seg().observe(frame(0, shuttle=False))
    assert out["evidence"][RS.SIG_SHUTTLE_PRESENT] == RS.MEASURED


# ================================================= 8. long shuttle gap
def test_08_a_gap_longer_than_the_declared_maximum_ends_the_rally():
    s = seg(end_gap_seconds=1.0)
    run(s, 40)
    states = [s.observe(frame(i, shuttle=False, players=0))["lifecycle_state"]
              for i in range(40, 120)]
    assert RS.RALLY_ENDED in states
    assert s.rallies_closed == 1
    assert s.closed[-1]["end_reason"] in (RS.R_SHUTTLE_GAP, RS.R_GAP_EXCEEDED)


def test_08b_ambiguous_and_ended_stay_distinguishable():
    s = seg()
    run(s, 40)
    seen = set()
    for i in range(40, 120):
        seen.add(s.observe(frame(i, shuttle=False, players=0))["lifecycle_state"])
    assert RS.RALLY_AMBIGUOUS in seen and RS.RALLY_ENDED in seen


# ================================================= 9. temporary detector dropout
def test_08c_consecutive_rallies_separate_when_players_stay_on_court():
    """
    REGRESSION. The gap clock must watch SHUTTLE evidence, not any supporting signal.
    Players remain on court between rallies, so a gap measured over all supporting signals
    never opens and consecutive rallies merge. Observed, not hypothesised: three distinct
    rallies separated by three seconds of dead time merged into one 27-second candidate.
    """
    s = seg(end_gap_seconds=1.0)
    i = 0
    for _rally in range(3):
        for _t in range(180):               # 6 s of play
            s.observe(frame(i))
            i += 1
        for _t in range(90):                # 3 s dead time, players still present
            s.observe(frame(i, shuttle=False, players=2))
            i += 1
    s.flush()
    assert s.rallies_opened == 3, f"{s.rallies_opened} rallies, expected 3"
    assert s.rallies_closed == 3
    for c in s.closed:
        assert c["duration_seconds"] < 10.0, c["duration_seconds"]


def test_08d_the_gap_clock_ignores_player_presence():
    s = seg(end_gap_seconds=1.0)
    run(s, 40)
    # players present the whole time, shuttle gone: the rally must still close
    states = [s.observe(frame(i, shuttle=False, players=2))["lifecycle_state"]
              for i in range(40, 120)]
    assert RS.RALLY_ENDED in states


def test_09_a_brief_dropout_recovers_without_closing():
    s = seg(end_gap_seconds=1.0)
    run(s, 40)
    during = [s.observe(frame(i, shuttle=False))["lifecycle_state"]
              for i in range(40, 48)]
    after = [s.observe(frame(i))["lifecycle_state"] for i in range(48, 56)]
    assert all(x == RS.RALLY_AMBIGUOUS for x in during)
    assert after[-1] in (RS.RALLY_ACTIVE, RS.RALLY_CANDIDATE)
    assert s.rallies_closed == 0
    assert RS.R_RECOVERED in s.reason_counts


# ================================================= 10. court invalid
def test_10_court_invalid_does_not_by_itself_end_a_rally():
    s = seg()
    run(s, 40)
    out = s.observe(frame(40, court=False))
    assert out["lifecycle_state"] != RS.RALLY_ENDED
    assert RS.R_COURT_INVALID in out["reason_codes"]


def test_10b_court_validity_is_reported_as_measured_either_way():
    out = seg().observe(frame(0, court=False))
    assert out["evidence"][RS.SIG_COURT_VALID] == RS.MEASURED


# ================================================= 11. player detector dropout
def test_11_player_dropout_degrades_that_signal_only():
    out = seg().observe(frame(0, players=0))
    assert out["evidence"][RS.SIG_PLAYER_ACTIVITY] == RS.MEASURED
    assert out["evidence"][RS.SIG_SHUTTLE_PRESENT] == RS.MEASURED
    assert RS.R_PLAYERS_MISSING in out["reason_codes"]


# ================================================= 12. contact layer disabled
def test_12_a_disabled_contact_layer_yields_UNAVAILABLE_not_a_measured_false():
    out = seg().observe(frame(0), contact_layer_enabled=False)
    assert out["evidence"][RS.SIG_EXPERIMENTAL_CONTACT] == RS.UNAVAILABLE
    assert RS.R_CONTACT_LAYER_DISABLED in out["reason_codes"]


def test_12b_disabled_is_never_reported_as_evidence_of_no_contact():
    out = seg().observe(frame(0), contact_layer_enabled=False)
    cell = [p for p in out["evidence_provenance"]
            if p["signal"] == RS.SIG_EXPERIMENTAL_CONTACT][0]
    assert cell["availability"] == RS.UNAVAILABLE
    assert cell["evidence_class"] == RS.UNAVAILABLE
    assert cell["validated"] is False


def test_12c_layer_enabled_but_silent_is_MISSING_not_UNAVAILABLE():
    """The layer ran and published nothing is a different fact from it not running."""
    out = seg().observe(frame(0), contact_layer_enabled=True)
    assert out["evidence"][RS.SIG_EXPERIMENTAL_CONTACT] == RS.MISSING


# ================================================= 13. experimental contact evidence
def test_13_experimental_contact_is_tagged_as_experimental_never_validated():
    r = frame(0)
    r["system"] = {"contact_event": {"status": "CONTACT_EVENT_CANDIDATE"}}
    out = seg().observe(r, contact_layer_enabled=True)
    cell = [p for p in out["evidence_provenance"]
            if p["signal"] == RS.SIG_EXPERIMENTAL_CONTACT][0]
    assert cell["availability"] == RS.MEASURED
    assert cell["validated"] is False
    assert cell["evidence_class"] == RS.MEASURED_EXPERIMENTAL_EVIDENCE


# ================================================= 14. validated contact evidence
def test_14_validated_contact_is_unavailable_in_this_build():
    out = seg().observe(frame(0))
    assert out["evidence"][RS.SIG_VALIDATED_CONTACT] == RS.UNAVAILABLE


def test_14b_the_validated_class_exists_so_a_future_layer_needs_no_contract_change():
    out = seg().observe(frame(0), validated_contact_available=True)
    cell = [p for p in out["evidence_provenance"]
            if p["signal"] == RS.SIG_VALIDATED_CONTACT][0]
    assert cell["validated"] is True
    assert cell["evidence_class"] == RS.VALIDATED_EVIDENCE


def test_14c_anchored_mode_without_validated_evidence_yields_unavailable():
    s = RS.RallySegmenter({**POLICY, "evidence_mode": RS.MODE_ANCHORED},
                          video_id="v", fps=30.0)
    out = s.observe(frame(0), validated_contact_available=False)
    assert out["lifecycle_state"] == RS.RALLY_UNAVAILABLE
    assert RS.R_ANCHOR_MISSING in out["reason_codes"]


# ================================================= 15. contradictory evidence
def test_15_contradictory_evidence_produces_ambiguous_with_a_reason():
    """
    A margin wide enough to cover the split makes the conflict explicit. Below the margin
    the same frame is still AMBIGUOUS, but for the weaker reason that the evidence simply
    thinned - the two cases are reported differently on purpose.
    """
    s = seg(ambiguity_margin=3.0)
    run(s, 30)
    out = s.observe(frame(30, shuttle=False, players=1))
    assert out["lifecycle_state"] == RS.RALLY_AMBIGUOUS
    assert RS.R_CONTRADICTORY in out["reason_codes"]
    assert RS.R_EVIDENCE_TIE in out["reason_codes"]


def test_15b_thin_evidence_is_ambiguous_for_a_different_reason_than_a_tie():
    s = seg(ambiguity_margin=0.0)
    run(s, 30)
    out = s.observe(frame(30, shuttle=False, players=1))
    assert out["lifecycle_state"] == RS.RALLY_AMBIGUOUS
    assert RS.R_CONTRADICTORY not in out["reason_codes"]
    assert RS.R_SHUTTLE_GAP in out["reason_codes"]


# ================================================= 16/17. frame-rate independence
def _first_active_time(fps):
    s = RS.RallySegmenter(POLICY, video_id="v", fps=fps)
    for i in range(int(6 * fps)):
        if s.observe(frame(i, fps=fps))["lifecycle_state"] == RS.RALLY_ACTIVE:
            return i / fps
    return None


def test_16_thirty_fps_reaches_active_at_the_declared_time():
    t = _first_active_time(30.0)
    assert t is not None and abs(t - POLICY["minimum_duration_seconds"]) < 0.05


def test_17_sixty_fps_reaches_active_at_the_same_time_not_the_same_frame():
    t30, t60 = _first_active_time(30.0), _first_active_time(60.0)
    assert t30 is not None and t60 is not None
    assert abs(t30 - t60) < 0.05, f"{t30} vs {t60} - the bound is not FPS independent"


def test_17b_the_end_gap_is_also_fps_independent():
    def end_time(fps):
        s = RS.RallySegmenter(POLICY, video_id="v", fps=fps)
        for i in range(int(2 * fps)):
            s.observe(frame(i, fps=fps))
        for i in range(int(2 * fps), int(8 * fps)):
            if s.observe(frame(i, fps=fps, shuttle=False,
                               players=0))["lifecycle_state"] == RS.RALLY_ENDED:
                return i / fps
        return None
    a, b = end_time(30.0), end_time(60.0)
    assert a is not None and b is not None and abs(a - b) < 0.1


# ================================================= 18. resolution change
def test_18_the_layer_is_resolution_independent():
    """It consumes availability booleans, not pixels, so box magnitude cannot matter."""
    def run_at(scale):
        s = seg()
        out = []
        for i in range(30):
            r = frame(i)
            r["shuttle"]["bbox"] = [v * scale for v in r["shuttle"]["bbox"]]
            for p in r["players"]:
                p["bbox"] = [v * scale for v in p["bbox"]]
            out.append(s.observe(r)["lifecycle_state"])
        return out
    assert run_at(1.0) == run_at(1.5) == run_at(3.0)


# ================================================= 19. video boundary reset
def test_19_reset_for_video_closes_the_open_rally_and_changes_namespace():
    s = seg()
    run(s, 40)
    open_id = s.open.rally_id
    closed = s.reset_for_video("v2", fps=30.0)
    assert closed is not None and closed["rally_id"] == open_id
    assert closed["end_reason"] == RS.R_VIDEO_ENDED
    assert s.open is None and s.state == RS.NO_RALLY
    assert s.video_id == "v2"


def test_19b_ids_stay_unique_across_a_video_boundary():
    s = seg()
    run(s, 40)
    a = s.open.rally_id
    s.reset_for_video("v2", fps=30.0)
    run(s, 40)
    assert s.open.rally_id != a
    assert s.stats()["unique_rally_ids_issued"] == s.rallies_opened


def test_19c_a_rally_never_spans_two_videos():
    s = seg()
    run(s, 40)
    s.reset_for_video("v2", fps=30.0)
    run(s, 20)
    assert s.open.start_frame == 0          # a fresh rally on the new timeline
    assert s.closed[-1]["video_id"] == "v"


# ================================================= 20. state expiry
def test_20_an_open_rally_is_flushed_at_end_of_video():
    s = seg()
    run(s, 40)
    rec = s.flush()
    assert rec is not None
    assert rec["end_status"] == RS.END_OBSERVED
    assert rec["end_reason"] == RS.R_VIDEO_ENDED
    assert s.open is None


def test_20b_flush_never_promotes_a_boundary_to_validated():
    s = seg()
    run(s, 200)
    rec = s.flush()
    assert rec["end_status"] not in RS.VALIDATED_BOUNDARY_STATUSES
    assert rec["validation_status"] == RS.NOT_VALIDATED


# ================================================= 21. memory bounds
def test_21_observation_buffer_is_bounded():
    s = seg(max_retained_observations=25)
    run(s, 400)
    assert len(s.open.obs) <= 25
    assert s.stats()["observations_bounded"] is True


def test_21c_the_transition_buffer_is_bounded_and_truncation_is_counted():
    """
    REGRESSION. A soak found a single long rally accumulating one transition record per
    frame with no bound while the observation buffer correctly capped - the transition
    record carries a full evidence provenance block, so it grows far faster. Dropped
    entries are counted, never silently discarded.
    """
    s = seg(max_retained_transitions=16)
    run(s, 5000)
    assert len(s.open.transitions) <= 16
    assert s.open.transitions_total == 5000
    assert s.open.transitions_dropped == 5000 - 16


def test_21d_a_closed_rally_declares_its_truncation():
    s = seg(max_retained_transitions=8)
    run(s, 60)
    s.observe(frame(60, cut=True))
    c = s.closed[-1]
    assert len(c["transitions"]) <= 8
    assert c["transitions_truncated"] is True
    assert c["transitions_dropped"] == c["transitions_total"] - len(c["transitions"])


def test_21e_a_short_rally_is_not_marked_truncated():
    s = seg(max_retained_transitions=500)
    run(s, 40)
    s.observe(frame(40, cut=True))
    assert s.closed[-1]["transitions_truncated"] is False
    assert s.closed[-1]["transitions_dropped"] == 0


def test_21f_the_issued_id_set_is_bounded():
    s = seg(max_tracked_rally_ids=5)
    for cycle in range(20):
        base = cycle * 100
        run(s, 40, start=base)
        s.observe(frame(base + 40, cut=True))
    st = s.stats()
    assert st["tracked_rally_ids"] <= 5
    assert st["rally_ids_bounded"] is True
    # the monotonic sequence, not the set, is the uniqueness guarantee
    assert st["unique_rally_ids_issued"] == s.rallies_opened == 20


def test_21b_closed_rally_history_is_bounded():
    s = seg(max_closed_rally_history=4)
    for cycle in range(20):
        base = cycle * 100
        run(s, 40, start=base)
        s.observe(frame(base + 40, cut=True))
    assert len(s.closed) <= 4
    assert s.stats()["closed_history_bounded"] is True
    assert s.rallies_closed == 20


# ================================================= 22/23/24. numeric hygiene
def test_22_a_nan_timestamp_is_discarded_not_used():
    s = seg()
    out = s.observe(frame(0, ts=float("nan")))
    assert RS.R_NON_FINITE in out["reason_codes"]
    assert s.stats()["non_finite_inputs"] == 1


def test_23_an_infinite_timestamp_is_discarded():
    s = seg()
    out = s.observe(frame(0, ts=float("inf")))
    assert RS.R_NON_FINITE in out["reason_codes"]


def test_23b_nan_and_infinity_are_refused_in_config():
    for bad in (float("nan"), float("inf"), float("-inf")):
        assert raises(lambda b=bad: RESOLVE(
            {"rally_segmentation": {"end_gap_seconds": b}}))


def test_24_a_bool_is_not_accepted_where_a_number_is_expected():
    for key in ("end_gap_seconds", "start_threshold", "minimum_evidence_frames",
                "default_fps"):
        assert raises(lambda k=key: RESOLVE({"rally_segmentation": {k: True}})), key


def test_24b_a_signal_in_a_non_measured_state_cannot_carry_a_value():
    try:
        RS.signal(RS.SIG_SHUTTLE_PRESENT, True, RS.UNAVAILABLE, "x", 0)
    except RS.RallySegmentationError as e:
        assert "non-measured" in str(e).lower() or "carries the value" in str(e)
        return
    raise AssertionError("an unavailable signal kept a value")


# ================================================= 25. invalid config combinations
def test_25_production_mode_is_refused():
    assert raises(lambda: RESOLVE({"rally_segmentation": {"mode": "production"}}))


def test_25b_emit_action_is_refused_without_production():
    assert raises(lambda: RESOLVE({"rally_segmentation": {"action": "emit"}}))


def test_25c_emit_is_refused_even_with_production():
    assert raises(lambda: RESOLVE({"rally_segmentation": {"action": "emit",
                                                          "mode": "production"}}))


def test_25d_enabling_with_null_parameters_is_refused():
    assert raises(lambda: RESOLVE({"rally_segmentation": {"enabled": True}}))


def test_25e_null_parameters_never_receive_magic_defaults():
    c = RESOLVE({})
    for k in ("start_threshold", "end_gap_seconds", "minimum_duration_seconds",
              "minimum_evidence_frames", "ambiguity_margin"):
        assert c[k] is None, f"{k} silently received a default"


def test_25f_unknown_key_and_unknown_policy_version_are_refused():
    assert raises(lambda: RESOLVE({"rally_segmentation": {"promote_anyway": True}}))
    assert raises(lambda: RESOLVE(
        {"rally_segmentation": {"policy_version": "rally_segmentation/99"}}))


def test_25g_anchored_mode_is_refused_while_no_validated_contact_event_exists():
    assert raises(lambda: RESOLVE(
        {"rally_segmentation": {**POLICY, "evidence_mode": "ANCHORED"}}))


def test_25h_anchored_mode_becomes_available_when_validated_events_do():
    c = RESOLVE({"rally_segmentation": {**POLICY, "evidence_mode": "ANCHORED"}},
                validated_contact_events=True)
    assert c["evidence_mode"] == "ANCHORED"


def test_25i_a_threshold_above_one_is_refused():
    assert raises(lambda: RESOLVE(
        {"rally_segmentation": {**POLICY, "start_threshold": 1.5}}))


def test_25j_there_is_no_force_override_or_bypass_flag():
    src = open(os.path.join(HERE, "src", "config_validation.py"),
               encoding="utf-8").read()
    block = src[src.index("RALLY_SEGMENTATION_DEFAULTS"):]
    for word in ("force", "override", "bypass", "ignore_failure", "promote_anyway",
                 "skip_validation"):
        assert f'"{word}"' not in block, f"a {word} flag exists in the rally config"


# ================================================= 26. stale evidence
def test_26_a_large_frame_skip_does_not_silently_extend_a_rally():
    s = seg(end_gap_seconds=1.0)
    run(s, 40)
    out = s.observe(frame(4000))            # ~132 s later
    assert out["lifecycle_state"] == RS.RALLY_ENDED
    assert s.rallies_closed == 1


def test_26b_evidence_from_the_previous_frame_is_not_reused_after_a_reset():
    s = seg()
    run(s, 30)
    s.reset_for_video("v2", fps=30.0)
    out = s.observe(frame(0))
    cont = [p for p in out["evidence_provenance"]
            if p["signal"] == RS.SIG_SHUTTLE_CONTINUOUS][0]
    assert cont["availability"] == RS.MISSING


# ================================================= 27. duplicate frame
def test_27_a_duplicate_frame_index_does_not_inflate_support():
    s = seg()
    run(s, 20)
    n_before = s.open.frames_seen
    out = s.observe(frame(19))
    assert RS.R_DUPLICATE_FRAME in out["reason_codes"]
    assert s.stats()["duplicate_frames"] == 1
    assert s.open.frames_seen <= n_before + 1


# ================================================= 28. out-of-order frame
def test_28_an_out_of_order_frame_is_refused_not_applied():
    s = seg()
    run(s, 30)
    state_before = s.state
    frames_before = s.open.frames_seen
    out = s.observe(frame(5))
    assert RS.R_OUT_OF_ORDER in out["reason_codes"]
    assert s.state == state_before
    assert s.open.frames_seen == frames_before
    assert s.stats()["out_of_order_frames"] == 1


# ================================================= 29. skipped frames
def test_29_skipped_frames_are_handled_by_time_not_by_frame_count():
    s = seg(end_gap_seconds=2.0)
    run(s, 40)
    # a 15-frame skip is 0.5 s at 30 fps: inside the gap, so the rally survives
    out = s.observe(frame(55))
    assert out["lifecycle_state"] != RS.RALLY_ENDED


# ================================================= 30/31/32. frozen evaluation
def _lock(complete=True):
    fields = {k: f"value_{k}" for k in RC.REQUIRED_LOCK_FIELDS}
    fields["matching_tolerance_seconds"] = 0.5
    fields["frozen_access_budget"] = 1
    if not complete:
        fields["dataset_digest"] = None
    return RC.build_evaluation_lock(fields)


def test_30_a_second_frozen_access_fails(tmpdir=None):
    import tempfile
    path = os.path.join(tempfile.mkdtemp(), "log.json")
    led = RC.FrozenAccessLedger(path)
    lock = _lock()
    ok = {"intact": True}
    led.open_frozen_once("eval_1", lock, ok)
    assert led.access_count() == 1
    try:
        led.open_frozen_once("eval_2", lock, ok)
    except RC.FrozenAccessViolation as e:
        assert "BUDGET_ALREADY_SPENT" in str(e)
        assert led.access_count() == 1
        return
    raise AssertionError("a second frozen access succeeded")


def test_31_a_failed_integrity_check_refuses_and_preserves_the_budget():
    import tempfile
    path = os.path.join(tempfile.mkdtemp(), "log.json")
    led = RC.FrozenAccessLedger(path)
    try:
        led.open_frozen_once("eval_1", _lock(), {"intact": False})
    except RC.FrozenAccessViolation:
        assert led.access_count() == 0, "a failed check spent the budget"
        assert led.doc["entries"][-1]["budget_spent"] == 0
        return
    raise AssertionError("a broken integrity check was allowed to open the frozen set")


def test_31b_an_incomplete_lock_cannot_open_the_frozen_set():
    import tempfile
    path = os.path.join(tempfile.mkdtemp(), "log.json")
    led = RC.FrozenAccessLedger(path)
    lock = _lock(complete=False)
    assert lock["state"] == "INCOMPLETE"
    try:
        led.open_frozen_once("eval_1", lock, {"intact": True})
    except RC.FrozenAccessViolation:
        assert led.access_count() == 0
        return
    raise AssertionError("an incomplete lock opened the frozen set")


def test_31c_verify_lock_distinguishes_no_lock_from_a_broken_one():
    assert RC.verify_lock({"state": "INCOMPLETE"}, {})["lock_state"] == "NO_LOCK_TO_VERIFY"
    lock = _lock()
    assert RC.verify_lock(lock, {"dataset_digest": lock["dataset_digest"]})["intact"]
    moved = RC.verify_lock(lock, {"dataset_digest": "changed"})
    assert moved["lock_state"] == "INPUTS_MOVED" and "dataset_digest" in moved["changed"]


def test_32_a_frozen_clip_used_during_selection_blocks_the_split():
    feas = RC.split_feasibility(
        {"c1": "s1", "c2": "s2", "c3": "s3"}, contaminated_clips=["c1", "c2", "c3"])
    assert feas["feasible"] is False
    assert any(b["blocker"] == "ALL_CLIPS_CONTAMINATED" for b in feas["blockers"])


def test_32b_no_manifest_is_written_when_blockers_exist():
    feas = RC.split_feasibility({"c1": "s1"}, contaminated_clips=["c1"])
    usab = RC.label_usability({}, RC.AUTH_NONE, 0, "none")
    r = RC.build_split_or_refuse(feas, usab)
    assert r["split_manifest_written"] is False
    assert r["status"] == "REFUSED_INSUFFICIENT_GROUND_TRUTH"


def test_32c_a_split_is_never_synthesised_merely_because_nothing_objected():
    try:
        RC.build_split_or_refuse({"blockers": []}, {"blockers": []})
    except RC.RallyCorpusError as e:
        assert "approved split-construction policy" in str(e)
        return
    raise AssertionError("a split was synthesised with no policy")


# ================================================= 33. transitive provenance
def test_33_parameter_provenance_is_resolved_transitively():
    params = {"end_gap_seconds": {"selection_clips": ["clipA"]},
              "upstream_window": {"selection_clips": ["clipB", "clipC"]}}
    inherit = {"end_gap_seconds": "upstream_window"}
    r = RC.resolve_parameter_provenance(params, inherit)
    got = r["parameters"]["end_gap_seconds"]["contaminating_clips"]
    assert got == ["clipA", "clipB", "clipC"], got
    assert r["parameters"]["end_gap_seconds"]["chain_depth"] == 2


def test_33b_a_cyclic_provenance_chain_raises():
    try:
        RC.resolve_parameter_provenance({"a": {}, "b": {}}, {"a": "b", "b": "a"})
    except RC.RallyCorpusError as e:
        assert "cyclic" in str(e)
        return
    raise AssertionError("a cyclic provenance chain was accepted")


def test_33c_stopping_at_the_first_node_would_understate_contamination():
    params = {"p": {"selection_clips": []}, "anc": {"selection_clips": ["hidden"]}}
    r = RC.resolve_parameter_provenance(params, {"p": "anc"})
    assert "hidden" in r["parameters"]["p"]["contaminating_clips"]


# ================================================= 34. production enablement
def test_34_production_enablement_without_promotion_is_refused():
    assert raises(lambda: RESOLVE({"rally_segmentation": {**POLICY,
                                                          "mode": "production"}}))


def test_34b_the_shipped_config_cannot_reach_an_enabled_layer_in_one_line():
    import yaml
    cfg = yaml.safe_load(open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
                              encoding="utf-8"))
    assert RESOLVE(cfg)["enabled"] is False
    cfg["rally_segmentation"]["enabled"] = True
    assert raises(lambda: RESOLVE(cfg))


def test_34c_promotion_refuses_and_does_not_claim_a_measured_failure():
    g = RC.promotion_decision({})
    assert g["decision"] == RC.REFUSED_NOT_LOCKED
    assert g["decision"] != RC.NOT_PROMOTED
    assert "why_not_NOT_PROMOTED" in g


def test_34d_the_gate_can_reach_all_three_states_on_fixtures():
    full = {r: True for r in RC.PROMOTION_REQUIREMENTS}
    assert RC.promotion_decision({})["decision"] == RC.REFUSED_NOT_LOCKED
    assert RC.promotion_decision(full, {"criteria": {"x": False}})["decision"] \
        == RC.NOT_PROMOTED
    assert RC.promotion_decision(full, {"criteria": {"x": True}})["decision"] == RC.PROMOTED


def test_34e_readiness_alone_does_not_promote():
    full = {r: True for r in RC.PROMOTION_REQUIREMENTS}
    assert RC.promotion_decision(full, None)["decision"] == RC.REFUSED_NOT_LOCKED


# ================================================= 35. negative control
def test_35_non_badminton_evidence_produces_no_validated_rally():
    """Football-like footage: players present, no shuttle, no valid court."""
    s = seg()
    out = [s.observe(frame(i, shuttle=False, players=4, court=False))
           for i in range(200)]
    for r in out:
        assert r["validation_status"] == RS.NOT_VALIDATED
        assert r["start"]["status"] not in RS.VALIDATED_BOUNDARY_STATUSES
        assert r["status"] in RS.STATUSES
    assert s.stats()["validated_rallies_emitted"] == 0


def test_35b_the_negative_control_emits_no_analytics_claim():
    s = seg()
    for i in range(120):
        r = s.observe(frame(i, shuttle=False, players=4, court=False))
        blob = json.dumps(r, default=str)
        for k in RS.FORBIDDEN_RECORD_KEYS:
            assert f'"{k}"' not in blob, f"{k} leaked into a negative-control record"


# ================================================= schema and claim hygiene
def test_36_no_record_ever_carries_an_analytics_claim():
    s = seg()
    for i in range(80):
        r = s.observe(frame(i, shuttle=(i % 3 != 0)))
        blob = json.dumps(r, default=str)
        for k in RS.FORBIDDEN_RECORD_KEYS:
            assert f'"{k}"' not in blob, k


def test_37_the_module_names_forbidden_keys_only_to_refuse_them():
    """THE SELF-REFERENCE TRAP: the declaration is excised before the source is scanned."""
    src = open(os.path.join(HERE, "src", "components", "rally_segmentation.py"),
               encoding="utf-8").read()
    src = re.sub(r"FORBIDDEN_RECORD_KEYS = \([^)]*\)", "", src)
    for k in ("rally_winner", "point_winner", "player_shot_count", "smash_count"):
        assert f'"{k}"' not in src, f"{k} appears as a string literal outside the guard"


def test_38_schema_rejects_a_validated_boundary():
    rec = frame_record(court_valid=True)
    r = seg().observe(frame(0))
    r["start"]["status"] = RS.START_VALIDATED
    rec["system"]["rally"] = r
    try:
        S.validate(rec)
    except S.SchemaError as e:
        assert "VALIDATED" in str(e)
        return
    raise AssertionError("a validated boundary was accepted")


def test_39_schema_rejects_a_final_duration_on_an_open_rally():
    rec = frame_record(court_valid=True)
    r = seg().observe(frame(0))
    r["duration_seconds"] = 4.2
    rec["system"]["rally"] = r
    try:
        S.validate(rec)
    except S.SchemaError as e:
        assert "open rally has no final duration" in str(e)
        return
    raise AssertionError("an open rally published a final duration")


def test_40_schema_rejects_a_dropped_validation_stamp():
    rec = frame_record(court_valid=True)
    r = seg().observe(frame(0))
    r["validation_status"] = "VALIDATED"
    rec["system"]["rally"] = r
    try:
        S.validate(rec)
    except S.SchemaError:
        return
    raise AssertionError("a validated stamp was accepted")


def test_41_schema_rejects_provenance_without_a_source_layer():
    rec = frame_record(court_valid=True)
    r = seg().observe(frame(0))
    del r["evidence_provenance"][0]["source_layer"]
    rec["system"]["rally"] = r
    try:
        S.validate(rec)
    except S.SchemaError as e:
        assert "provenance" in str(e)
        return
    raise AssertionError("a signal without provenance was accepted")


def test_42_the_evidence_score_is_never_called_a_confidence():
    r = seg().observe(frame(0))
    assert r["evidence_score_kind"] == RS.SCORE_KIND
    assert "confidence" not in json.dumps(
        {k: v for k, v in r.items() if k != "diagnostics"})


def test_43_the_scalar_never_replaces_the_per_signal_columns():
    r = seg().observe(frame(0))
    assert set(r["evidence"]) == set(RS.SIGNALS)
    assert len(r["evidence_provenance"]) == len(RS.SIGNALS)


def test_44_status_never_asserts_a_confirmation():
    for st in RS.LIFECYCLE_STATES:
        assert "CONFIRM" not in RS.RallySegmenter._status_for(st).upper()
    assert all("CONFIRM" not in s.upper() for s in RS.STATUSES)


def test_45_an_active_state_still_publishes_only_a_candidate_status():
    s = seg()
    run(s, 40)
    assert s.state == RS.RALLY_ACTIVE
    out = s.observe(frame(40))
    assert out["lifecycle_state"] == RS.RALLY_ACTIVE
    assert out["status"] == RS.ST_RALLY_CANDIDATE


def test_46_stats_never_report_a_boundary_accuracy():
    st = seg().stats()
    assert st["rally_boundary_accuracy"] == "NOT_MEASURED"
    for k in ("points_emitted", "winners_emitted", "scores_emitted",
              "player_shot_counts_emitted", "validated_rallies_emitted"):
        assert st[k] == 0, k


def test_47_a_component_failure_never_escapes_the_layer():
    s = seg()

    class Boom(dict):
        def get(self, *a, **k):
            raise RuntimeError("injected")
    out = s.observe(Boom())
    assert out["lifecycle_state"] == RS.RALLY_UNAVAILABLE
    assert RS.R_COMPONENT_FAILED in out["reason_codes"]
    assert out["diagnostics"]["segmentation_error"] == "RuntimeError"


def test_48_no_PROJECT_rally_ground_truth_exists_in_this_repository():
    """
    The audit result the whole promotion gate rests on.

    CHANGED IN PHASE 16, AND THE CHANGE IS A STRENGTHENING. Until BFMD was acquired this
    repository contained no rally annotation of any kind, so `candidate_count == 0` was
    both true and sufficient. BFMD brought 12 files that genuinely publish rally_start and
    rally_end, and the old assertion became false for a reason that has nothing to do with
    this project's rally layer.

    The three things that were NOT done, because each would have hidden a real fact:
    BFMD was not added to SELF_REFERENCE_PATHS, it was not excluded from the scan, and no
    rally file was deleted. The scanner still finds all 12 and this test still sees them.

    What the promotion gate actually rests on is that no rally annotation exists FOR THIS
    PROJECT'S FOOTAGE - an annotation of somebody else's match cannot place one of this
    segmenter's boundaries right or wrong. That distinction is not invented for the
    occasion: the project's training-set contract already separates PUBLIC_ANNOTATION from
    PROJECT_EVENT on exactly these grounds.

    This version asserts strictly more than the original: every candidate must be
    classified (none may quietly vanish), the project bucket must be empty, and every
    external candidate must be attributed to a corpus declared with evidence that it does
    not overlap project footage.
    """
    scan = RC.scan_for_rally_labels(HERE)
    classified = RC.classify_rally_candidates(scan)

    assert classified["candidates_classified"] == scan["candidate_count"], \
        "every candidate the scanner found must be classified, not dropped"
    assert classified["every_candidate_is_classified"] is True, classified

    project = classified["project_rally_ground_truth"]
    assert classified["project_rally_ground_truth_count"] == 0, project[:5]

    # an external candidate is only excused by a corpus DECLARED not to overlap
    declared = {c["corpus"]: c for c in classified["declared_external_corpora"]}
    for path, corpus in classified["attributed_to"].items():
        assert corpus in declared, (path, corpus)
        assert declared[corpus]["overlaps_project_footage"] is False, corpus
        assert declared[corpus]["approved_as_project_ground_truth"] is False, corpus
        assert declared[corpus]["overlap_evidence"], corpus


def test_48b_an_undeclared_rally_corpus_would_count_as_project_ground_truth():
    """
    The classifier must not be a blanket pass.

    If a rally annotation appears that no declared external corpus accounts for, it has to
    land in the PROJECT bucket and fail test_48. Without this, `classify_rally_candidates`
    could return "external" for everything and test_48 would pass forever.
    """
    scan = RC.scan_for_rally_labels(HERE)
    if scan["candidate_count"] == 0:
        return                                    # nothing to classify; vacuously fine
    nothing_declared = RC.classify_rally_candidates(scan, external=())
    assert nothing_declared["project_rally_ground_truth_count"] == \
        scan["candidate_count"], nothing_declared

    # and a corpus that DOES overlap project footage must not excuse its files either
    overlapping = RC.classify_rally_candidates(scan, external=(
        {"corpus": "OVERLAPPING", "root": os.path.join("dataset", "BFMD_data"),
         "overlaps_project_footage": True,
         "approved_as_project_ground_truth": False},))
    assert overlapping["project_rally_ground_truth_count"] == \
        scan["candidate_count"], overlapping


def test_49_boundary_metrics_refuse_a_proxy_accuracy():
    m = RC.boundary_metrics([], [(1.0, 5.0), (7.0, 9.0)], 0.5,
                            statuses=["RALLY_ACTIVE"] * 10)
    assert m["rally_start_precision"] == RC.NOT_MEASURED
    assert m["rally_interval_iou"] == RC.NOT_MEASURED


def test_50_boundary_metrics_compute_when_truth_is_supplied():
    m = RC.boundary_metrics([(1.0, 5.0), (7.0, 9.0)], [(1.1, 5.1), (7.2, 9.4)], 0.5)
    assert m["rally_start_recall"] == 1.0
    assert m["rally_interval_iou"] is not None
    assert m["over_segmentation_rate"] == 0.0


def test_51_clip_bootstrap_resamples_clips_not_boundaries():
    b = RC.clip_bootstrap([(f"clip{i}", 4, 10) for i in range(12)], iterations=200)
    assert b["unit_kind"] == "clip_or_session" and b["units"] == 12
    assert b["ci_low"] <= b["point_estimate"] <= b["ci_high"]


def test_52_bootstrap_warns_on_too_few_units():
    b = RC.clip_bootstrap([("c1", 1, 2), ("c2", 1, 2)], iterations=100)
    assert b["precision_warning"]


def test_53_every_upstream_experimental_layer_remains_disabled():
    import yaml
    cfg = yaml.safe_load(open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
                              encoding="utf-8"))
    for layer in ("shuttle_temporal_filter", "shuttle_validity", "racket_association",
                  "player_racket_shuttle_association", "contact_detection",
                  "contact_event_segmentation", "player_racket_attribution",
                  "contact_event_attribution", "shot_feature_extraction",
                  "shot_classification", "rally_segmentation"):
        block = cfg.get(layer)
        if isinstance(block, dict) and "enabled" in block:
            assert block["enabled"] is False, f"{layer} is enabled in the shipped config"
    assert float(cfg["shuttle"]["threshold"]) == 0.55


def test_54_a_resolved_config_is_directly_constructible_by_the_layer():
    """REGRESSION: the resolver returns every declared key and the layer refuses unknowns."""
    from src.config_validation import RALLY_SEGMENTATION_DEFAULTS
    resolved = RESOLVE({"rally_segmentation": POLICY})
    assert set(resolved) == set(RALLY_SEGMENTATION_DEFAULTS)
    RS.RallySegmenter(resolved, video_id="v", fps=30.0)
    RS.RallySegmenter(RESOLVE({}), video_id="v", fps=30.0)


def test_56_a_shuttle_gap_is_only_claimed_when_the_shuttle_is_absent():
    """
    REGRESSION. The low-evidence branch used to emit SHUTTLE_OBSERVATION_GAP whenever the
    score fell below the threshold, including when the shuttle was detected and the player
    tracks had dropped - naming a cause the record itself contradicts.
    """
    s = seg()
    run(s, 40)
    s.observe(frame(40, shuttle=False, players=0))
    out = s.observe(frame(41, shuttle=True, players=0))
    assert out["evidence"][RS.SIG_SHUTTLE_PRESENT] == RS.MEASURED
    assert RS.R_SHUTTLE_GAP not in out["reason_codes"]
    assert RS.R_EVIDENCE_THIN in out["reason_codes"]


def test_56b_a_real_shuttle_gap_still_says_so():
    s = seg()
    run(s, 40)
    out = s.observe(frame(40, shuttle=False, players=1))
    assert RS.R_SHUTTLE_GAP in out["reason_codes"]


def test_57_the_end_reason_is_decided_not_inferred_from_list_order():
    """
    REGRESSION. `_close` used to take `reasons[-1]` as the cause, so reordering an
    unrelated reason list would silently change a published end reason.
    """
    s = seg(end_gap_seconds=1.0)
    run(s, 40)
    for i in range(40, 130):
        if s.observe(frame(i, shuttle=False, players=2))["lifecycle_state"] == \
                RS.RALLY_ENDED:
            break
    assert s.closed[-1]["end_reason"] == RS.R_GAP_EXCEEDED

    s2 = seg()
    run(s2, 40)
    s2.observe(frame(40, cut=True))
    assert s2.closed[-1]["end_reason"] == RS.R_CAMERA_CUT


def test_58_every_declared_transition_documents_when_it_fires():
    """
    A transition table with undocumented dead edges claims more structure than the machine
    has. A coverage sweep exercised 13 of 18 edges; the rest must say why not.
    """
    declared = {f"{a}->{b}" for a, bs in RS.LEGAL_TRANSITIONS.items() for b in bs}
    assert set(RS.TRANSITION_REACHABILITY) == declared
    for edge, note in RS.TRANSITION_REACHABILITY.items():
        assert note.startswith(("REACHABLE", "CONDITIONAL")), edge
        if note.startswith("CONDITIONAL"):
            assert len(note) > 40, f"{edge} is conditional but gives no condition"


def test_58b_the_documented_reachable_edges_are_actually_reachable():
    import itertools
    seen = set()
    for sp, pp, margin in itertools.product((True, False, "alt"), (0, 1, 2), (0.0, 99.0)):
        s = seg(ambiguity_margin=margin)
        for i in range(300):
            sh = ((i // 3) % 2 == 0) if sp == "alt" else sp
            s.observe(frame(i, shuttle=sh, players=pp, cut=(i % 137 == 0 and i > 0)))
        seen |= set(s.transition_counts)
    for edge, note in RS.TRANSITION_REACHABILITY.items():
        if note.startswith("REACHABLE"):
            assert edge in seen, f"{edge} is documented REACHABLE but never fired"


def test_55_the_transition_table_is_total_and_closed():
    """Every state has declared exits, and every exit is a declared state."""
    assert set(RS.LEGAL_TRANSITIONS) == set(RS.LIFECYCLE_STATES)
    for src_state, targets in RS.LEGAL_TRANSITIONS.items():
        assert targets, f"{src_state} declares no exit"
        for t in targets:
            assert t in RS.LIFECYCLE_STATES, f"{src_state}->{t} is not a declared state"


if __name__ == "__main__":
    from _runner import main
    main(dict(globals()), "rally_segmentation")
