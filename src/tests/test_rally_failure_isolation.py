"""
Failure isolation (Phase 17).

    A single bad stroke classification must NOT destroy rally segmentation.
    A missed shuttle detection must NOT automatically terminate a rally.
    A missed contact event must NOT automatically terminate a rally.
    The system must tolerate missing events.

Each is tested by DELETING evidence, because a deleted detection is exactly what a detector
dropout produces. Nothing is synthesised: a fabricated detection would make the result
measure the fabrication.
"""
from __future__ import annotations

import dataclasses
import os
import sys

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.rally import evaluate as EV
from src.rally import failure_isolation as FI
from src.rally import segmenter as SEG
from src.rally import state_machine as SM

POLICY = {"shuttle_gap_seconds": 1.0, "contact_gap_seconds": 1.6,
          "end_confirm_seconds": 0.4, "minimum_duration_seconds": 0.5,
          "minimum_contacts": 1, "start_backdate_seconds": 0.0,
          "end_on_camera_cut": True}
FPS = 30.0


def rally_stream(start: int, strokes: int, gap: int = 25, label="smash"):
    """One synthetic rally: `strokes` contacts `gap` frames apart, shuttle throughout."""
    out = []
    end = start + strokes * gap
    for f in range(start, end + 1):
        is_contact = (f - start) % gap == 0 and (f - start) // gap < strokes
        out.append(SM.FrameEvidence(
            frame_index=f, timestamp_seconds=f / FPS, contact=is_contact,
            shuttle_present=True, players_present=2, court_valid=True,
            player_id="A" if is_contact else None,
            side="top" if is_contact else None,
            stroke_label=label if is_contact else None))
    return out


def quiet(start: int, frames: int = 150):
    return [SM.FrameEvidence(frame_index=start + i, timestamp_seconds=(start + i) / FPS,
                             shuttle_present=False, players_present=2)
            for i in range(frames)]


def three_rallies():
    s = []
    f = 0
    for _ in range(3):
        r = rally_stream(f, 8)
        s += r
        f = r[-1].frame_index + 1
        q = quiet(f)
        s += q
        f = q[-1].frame_index + 1
    return s


def boundaries(stream, policy=None):
    out = SEG.segment(stream, "v", policy or POLICY, FPS)
    return [(r["start_frame"], r["end_frame"]) for r in out["rallies"]]


# ============================================================ stroke independence
def test_removing_every_stroke_label_does_not_change_a_boundary():
    s = three_rallies()
    assert boundaries(s) == boundaries(FI.blank_stroke_labels(s))


def test_corrupting_every_stroke_label_does_not_change_a_boundary():
    s = three_rallies()
    assert boundaries(s) == boundaries(FI.corrupt_stroke_labels(s))


def test_stroke_independence_helper_reports_the_requirement_met():
    s = three_rallies()
    v = FI.stroke_independence(s, "v", POLICY, FPS)
    assert v["requirement_met"] is True
    assert v["boundaries_identical_when_labels_removed"] is True
    assert v["boundaries_identical_when_labels_corrupted"] is True


def test_a_single_wrong_stroke_label_changes_nothing():
    """The literal Phase 17 wording: ONE bad classification."""
    s = three_rallies()
    base = boundaries(s)
    idx = next(i for i, e in enumerate(s) if e.contact)
    mutated = list(s)
    mutated[idx] = dataclasses.replace(mutated[idx], stroke_label="NONSENSE",
                                       stroke_confidence=0.0)
    assert boundaries(mutated) == base


def test_the_state_machine_decision_never_reads_a_stroke_label():
    """
    Structural, not statistical: `_decide` is pure and given identical evidence apart from
    the label it must return the identical transition.
    """
    m = SM.RallyStateMachine(POLICY, video_id="v", fps=FPS)
    m.observe(SM.FrameEvidence(0, 0.0, contact=True, shuttle_present=True))
    a = m._decide(SM.FrameEvidence(10, 10 / FPS, shuttle_present=True,
                                   stroke_label="smash"))
    b = m._decide(SM.FrameEvidence(10, 10 / FPS, shuttle_present=True,
                                   stroke_label=None))
    assert a == b


# ============================================================ missing shuttle
def test_one_missing_shuttle_frame_does_not_end_a_rally():
    s = rally_stream(0, 8)
    mutated = list(s)
    mutated[20] = dataclasses.replace(mutated[20], shuttle_present=False)
    m = SM.RallyStateMachine(POLICY, video_id="v", fps=FPS)
    for e in mutated:
        m.observe(e)
    assert m.stats()["rallies_completed"] == 0
    assert m.state in SM.OPEN_STATES


def test_losing_every_shuttle_detection_still_keeps_the_rally_alive_via_contacts():
    """
    The AND is what does this. Contacts keep arriving, so the contact clock never goes
    quiet, so the rally cannot end no matter what the shuttle does.
    """
    s = [dataclasses.replace(e, shuttle_present=False) for e in rally_stream(0, 8)]
    m = SM.RallyStateMachine(POLICY, video_id="v", fps=FPS)
    for e in s:
        m.observe(e)
    assert m.stats()["rallies_completed"] == 0


def test_rally_count_survives_heavy_shuttle_loss():
    s = three_rallies()
    want = len(boundaries(s))
    for rate in (0.1, 0.3, 0.5, 0.7):
        got = len(boundaries(FI.drop_shuttle(s, rate, seed=7)))
        assert got == want, f"rate {rate} produced {got} rallies, expected {want}"


# ============================================================ missing contacts
def test_dropping_interior_contacts_does_not_split_a_rally():
    s = three_rallies()
    want = len(boundaries(s))
    for rate in (0.1, 0.2, 0.3):
        got = len(boundaries(FI.drop_contacts(s, rate, seed=11)))
        assert got == want, f"rate {rate} produced {got} rallies, expected {want}"


def test_a_rally_survives_losing_all_but_its_opening_contact():
    s = rally_stream(0, 8)
    kept = [s[0]] + [dataclasses.replace(e, contact=False, player_id=None, side=None)
                     for e in s[1:]]
    m = SM.RallyStateMachine(POLICY, video_id="v", fps=FPS)
    for e in kept:
        m.observe(e)
    # the shuttle is still visible, so the shuttle clock never goes quiet
    assert m.stats()["rallies_completed"] == 0
    assert m.state in SM.OPEN_STATES


def test_losing_every_contact_yields_no_rally_rather_than_a_wrong_one():
    """
    A rally is contact-anchored. With no contact at all the honest output is zero rallies,
    not a rally invented from shuttle motion.
    """
    s = [dataclasses.replace(e, contact=False, player_id=None, side=None)
         for e in three_rallies()]
    assert boundaries(s) == []


# ============================================================ both together
def test_degradation_is_graceful_and_monotonic_enough_to_report():
    s = three_rallies()
    truth = [{"rally_id": f"t{i}", "start_frame": a, "end_frame": b,
              "boundary_source": "ground_truth"}
             for i, (a, b) in enumerate(boundaries(s))]
    prev = None
    for rate in (0.0, 0.2, 0.5):
        d = FI.drop_contacts(FI.drop_shuttle(s, rate, seed=3), rate, seed=4)
        m = EV.evaluate_video(truth, SEG.segment(d, "v", POLICY, FPS)["rallies"],
                              "v", 0.5, 15)
        f1 = m["rally_f1"]
        assert f1 is not None
        if prev is not None:
            # never IMPROVES as evidence is deleted, allowing for tie
            assert f1 <= prev + 1e-9
        prev = f1


def test_no_evidence_at_all_produces_no_rally_and_does_not_raise():
    s = quiet(0, 400)
    out = SEG.segment(s, "v", POLICY, FPS)
    assert out["rally_count"] == 0
    assert out["stats"]["rallies_completed"] == 0


def test_an_empty_stream_is_handled():
    out = SEG.segment([], "v", POLICY, FPS)
    assert out["rally_count"] == 0


# ============================================================ the machine never raises
def test_observe_never_raises_on_degraded_input():
    m = SM.RallyStateMachine(POLICY, video_id="v", fps=FPS)
    junk = [
        SM.FrameEvidence(-1, 0.0),
        SM.FrameEvidence(0, float("nan")),
        SM.FrameEvidence(5, 5 / FPS, contact=True),
        SM.FrameEvidence(3, 3 / FPS),                       # out of order
        SM.FrameEvidence(5, 5 / FPS),                       # duplicate
        SM.FrameEvidence(6, float("inf")),
    ]
    for e in junk:
        r = m.observe(e)
        assert r["state"] in SM.STATES


def test_drop_helpers_are_seeded_and_repeatable():
    s = three_rallies()
    a = FI.drop_shuttle(s, 0.4, seed=99)
    b = FI.drop_shuttle(s, 0.4, seed=99)
    assert [e.shuttle_present for e in a] == [e.shuttle_present for e in b]
    c = FI.drop_shuttle(s, 0.4, seed=100)
    assert [e.shuttle_present for e in a] != [e.shuttle_present for e in c]


def test_dropping_never_adds_evidence():
    s = three_rallies()
    d = FI.drop_shuttle(s, 0.5, seed=5)
    assert len(d) == len(s)
    for a, b in zip(s, d):
        assert a.frame_index == b.frame_index
        if not a.shuttle_present:
            assert not b.shuttle_present          # absent stays absent


if __name__ == "__main__":
    from _runner import main
    main(dict(globals()), "rally_failure_isolation")
