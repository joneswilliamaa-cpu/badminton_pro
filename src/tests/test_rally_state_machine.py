"""
Rally state machine (Phase 12).

Synthetic evidence throughout: these tests must exercise the transition graph without
depending on a corpus file or a video, so a broken transition is caught in milliseconds.
"""
from __future__ import annotations

import os
import sys

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.rally import state_machine as SM

POLICY = {"shuttle_gap_seconds": 1.0, "contact_gap_seconds": 1.5,
          "end_confirm_seconds": 0.5, "minimum_duration_seconds": 0.5,
          "minimum_contacts": 1, "start_backdate_seconds": 0.0,
          "end_on_camera_cut": True}
FPS = 30.0


def ev(i, contact=False, shuttle=True, players=2, cut=False, player="A", side="top",
       label=None, fps=FPS):
    return SM.FrameEvidence(frame_index=i, timestamp_seconds=i / fps, contact=contact,
                            shuttle_present=shuttle, players_present=players,
                            camera_cut=cut, court_valid=True,
                            player_id=player if contact else None,
                            side=side if contact else None, stroke_label=label)


def machine(policy=None, video="v1"):
    return SM.RallyStateMachine(policy or POLICY, video_id=video, fps=FPS)


def play(m, frames):
    return [m.observe(e) for e in frames]


# ============================================================ policy
def test_a_null_calibrated_value_is_refused():
    """
    The whole reason the original layer was gated. A null threshold must never be given a
    magic default, because it would decide where a rally ends.
    """
    for key in SM.RallyPolicy.REQUIRED:
        bad = dict(POLICY)
        bad[key] = None
        with pytest.raises(SM.RallyStateMachineError) as exc:
            SM.RallyPolicy.from_dict(bad)
        assert "CALIBRATED" in str(exc.value)


def test_unknown_policy_key_is_refused():
    with pytest.raises(SM.RallyStateMachineError):
        SM.RallyPolicy.from_dict(dict(POLICY, misspelled_flag=True))


def test_negative_and_nonfinite_thresholds_are_refused():
    for v in (-1.0, float("nan"), float("inf")):
        with pytest.raises(SM.RallyStateMachineError):
            SM.RallyPolicy.from_dict(dict(POLICY, shuttle_gap_seconds=v))


# ============================================================ opening
def test_a_rally_opens_on_a_contact_and_not_before():
    m = machine()
    out = play(m, [ev(i) for i in range(10)])
    assert all(r["state"] == SM.IDLE for r in out)
    assert m.open is None
    r = m.observe(ev(10, contact=True))
    assert r["state"] == SM.RALLY_ACTIVE
    assert r["in_rally"] is True
    assert r["rally_id"]


def test_shuttle_presence_alone_never_opens_a_rally():
    """
    The discrimination the previous layer lacked: a football clip produced three rally
    candidates from shuttle-like detections. A rally here needs a contact.
    """
    m = machine()
    out = play(m, [ev(i, shuttle=True, players=2) for i in range(300)])
    assert all(r["state"] == SM.IDLE for r in out)
    assert m.stats()["rallies_completed"] == 0


def test_rally_ids_are_deterministic_and_never_reused():
    a = SM.rally_id_for("v", 100, 1)
    assert a == SM.rally_id_for("v", 100, 1)
    assert a != SM.rally_id_for("v", 100, 2)
    assert a != SM.rally_id_for("other", 100, 1)

    m = machine()
    ids = []
    f = 0
    for _ in range(4):
        m.observe(ev(f, contact=True))
        f += 1
        ids.append(m.open.rally_id)
        for _ in range(120):                       # long enough to complete
            m.observe(ev(f, shuttle=False))
            f += 1
    assert len(set(ids)) == len(ids)
    assert m.stats()["ids_reused"] == 0


# ============================================================ ending and hysteresis
def test_a_rally_needs_both_clocks_quiet_before_it_can_end():
    """A contact gap alone, while the shuttle is still tracked, must not end anything."""
    m = machine()
    m.observe(ev(0, contact=True))
    out = play(m, [ev(i, shuttle=True) for i in range(1, 200)])
    assert all(r["state"] in (SM.RALLY_ACTIVE,) for r in out)
    assert m.stats()["rallies_completed"] == 0


def test_end_candidate_is_reached_before_complete():
    m = machine()
    m.observe(ev(0, contact=True))
    states = [r["state"] for r in play(m, [ev(i, shuttle=False)
                                           for i in range(1, 120)])]
    assert SM.RALLY_END_CANDIDATE in states
    assert SM.RALLY_COMPLETE in states
    assert states.index(SM.RALLY_END_CANDIDATE) < states.index(SM.RALLY_COMPLETE)


def test_recovery_from_end_candidate_keeps_one_rally():
    """
    A rally that dips into END_CANDIDATE and comes back is ONE rally, not two.

    Frame arithmetic at 30 fps with this policy: the shuttle clock goes quiet at frame 30
    (1.0 s) and the contact clock at frame 45 (1.5 s). Both are required, so END_CANDIDATE
    is not reachable before frame 46 - which is exactly the failure isolation this policy
    exists to provide.
    """
    m = machine()
    m.observe(ev(0, contact=True))
    play(m, [ev(i, shuttle=False) for i in range(1, 51)])
    assert m.state == SM.RALLY_END_CANDIDATE
    r = m.observe(ev(51, contact=True))
    assert r["state"] == SM.RALLY_ACTIVE
    assert SM.R_RECOVERED in r["reason_codes"]
    play(m, [ev(i, shuttle=False) for i in range(52, 220)])
    assert m.stats()["rallies_completed"] == 1
    assert m.completed[0]["recoveries"] >= 1
    assert m.completed[0]["end_candidate_entries"] >= 2


def test_a_camera_cut_opens_the_end_window_but_still_needs_confirmation():
    m = machine()
    m.observe(ev(0, contact=True))
    r = m.observe(ev(1, cut=True))
    assert r["state"] == SM.RALLY_END_CANDIDATE
    assert SM.R_CAMERA_CUT in r["reason_codes"]
    assert m.stats()["rallies_completed"] == 0


def test_completed_rally_auto_resets_and_cannot_reopen():
    m = machine()
    m.observe(ev(0, contact=True))
    out = play(m, [ev(i, shuttle=False) for i in range(1, 130)])
    done = [r for r in out if r["state"] == SM.RALLY_COMPLETE]
    assert len(done) == 1
    assert m.state == SM.IDLE
    assert m.open is None
    first = m.completed[0]["rally_id"]
    m.observe(ev(200, contact=True))
    assert m.open.rally_id != first
    assert m.open.sequence == 2


def test_flush_ends_an_open_rally_as_end_of_video_not_as_confirmed():
    m = machine()
    m.observe(ev(0, contact=True))
    play(m, [ev(i, contact=(i % 20 == 0)) for i in range(1, 100)])
    rec = m.flush()
    assert rec is not None
    assert rec["end_reason"] == SM.END_OF_VIDEO
    assert m.flush() is None


# ============================================================ graph integrity
def test_every_declared_state_has_a_transition_row():
    assert set(SM.LEGAL_TRANSITIONS) == set(SM.STATES)
    for src, dsts in SM.LEGAL_TRANSITIONS.items():
        for d in dsts:
            assert d in SM.STATES


def test_an_illegal_transition_raises_rather_than_degrading():
    m = machine()
    with pytest.raises(SM.IllegalTransition):
        m._apply(SM.IDLE, SM.RALLY_COMPLETE, ev(1), [])


def test_complete_only_leads_back_to_idle():
    assert SM.LEGAL_TRANSITIONS[SM.RALLY_COMPLETE] == (SM.IDLE,)


# ============================================================ bad input
def test_out_of_order_frames_are_refused_and_counted():
    m = machine()
    m.observe(ev(100, contact=True))
    r = m.observe(ev(50))
    assert SM.R_OUT_OF_ORDER in r["reason_codes"]
    assert m.stats()["out_of_order_frames"] == 1


def test_duplicate_frames_hold_the_state_and_are_counted():
    m = machine()
    m.observe(ev(10, contact=True))
    before = m.state
    r = m.observe(ev(10))
    assert SM.R_DUPLICATE in r["reason_codes"]
    assert m.state == before
    assert m.stats()["duplicate_frames"] == 1


def test_non_finite_timestamps_are_refused_not_propagated():
    m = machine()
    r = m.observe(SM.FrameEvidence(frame_index=1, timestamp_seconds=float("nan"),
                                   contact=True))
    assert SM.R_NON_FINITE in r["reason_codes"]
    assert m.stats()["non_finite_frames"] == 1
    assert m.open is None


# ============================================================ records
def test_every_record_has_the_same_shape():
    m = machine()
    keys = None
    for e in [ev(0, contact=True)] + [ev(i, shuttle=(i % 3 == 0)) for i in range(1, 90)]:
        r = m.observe(e)
        if keys is None:
            keys = set(r)
        assert set(r) == keys


def test_records_are_never_marked_validated():
    m = machine()
    for e in [ev(0, contact=True)] + [ev(i) for i in range(1, 20)]:
        assert m.observe(e)["validation_status"] == "NOT_VALIDATED"


def test_completed_rally_carries_its_contacts_and_players():
    m = machine()
    frames = [ev(0, contact=True, player="A", side="top"),
              ev(20, contact=True, player="B", side="bottom"),
              ev(40, contact=True, player="A", side="top")]
    for e in frames:
        m.observe(e)
    play(m, [ev(i, shuttle=False) for i in range(41, 200)])
    rec = m.completed[0]
    assert rec["stroke_count"] == 3
    assert sorted(rec["players"]) == ["A", "B"]
    assert [c["contact_frame"] for c in rec["contacts"]] == [0, 20, 40]


def test_a_short_rally_is_flagged_not_dropped():
    """A dropped segment is invisible; an annotated one is auditable."""
    m = machine(dict(POLICY, minimum_duration_seconds=5.0))
    m.observe(ev(0, contact=True))
    play(m, [ev(i, shuttle=False) for i in range(1, 130)])
    assert len(m.completed) == 1
    rec = m.completed[0]
    assert rec["below_minimum_duration"] is True
    assert SM.R_TOO_SHORT in rec["reason_codes"]


def test_contact_buffer_is_bounded_and_drops_are_counted():
    m = machine(dict(POLICY, max_retained_contacts=5))
    m.observe(ev(0, contact=True))
    for i in range(1, 40):
        m.observe(ev(i * 5, contact=True))
    play(m, [ev(1000 + i, shuttle=False) for i in range(200)])
    rec = m.completed[0]
    assert len(rec["contacts"]) == 5
    assert rec["contacts_dropped"] > 0
    assert rec["stroke_count"] == 5


def test_stats_report_contacts_outside_a_rally():
    m = machine()
    # a contact always opens a rally, so this counter stays zero by construction; the test
    # pins that so a future change which starts dropping contacts is visible
    m.observe(ev(0, contact=True))
    play(m, [ev(i, shuttle=False) for i in range(1, 130)])
    assert m.stats()["contacts_seen"] == 1
    assert m.stats()["contacts_outside_rally"] == 0


def test_backdating_moves_the_start_to_an_earlier_shuttle_observation():
    m = machine(dict(POLICY, start_backdate_seconds=0.5))
    play(m, [ev(i, shuttle=True) for i in range(0, 10)])
    m.observe(ev(10, contact=True))
    assert m.open.start_frame < 10


def test_no_backdating_when_the_window_is_zero():
    m = machine(dict(POLICY, start_backdate_seconds=0.0))
    play(m, [ev(i, shuttle=True) for i in range(0, 10)])
    m.observe(ev(10, contact=True))
    assert m.open.start_frame == 10


if __name__ == "__main__":
    from _runner import main
    main(dict(globals()), "rally_state_machine")
