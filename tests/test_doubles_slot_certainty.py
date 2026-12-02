"""
Doubles slot identity certainty (defect O2, BADMINTON-PRODUCTION-HARDENING-002, B3).

Hand-built frames for the rules; the recorded synthetic benchmark for the quoted facts.
The layer flags doubt. It does not fix a swap, and it is not wired into the dashboard.
"""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.doubles_slots import certainty as SC                             # noqa: E402


def _p(tid, x, y, box=None, observed=True):
    box = box or [x * 100, 400 - y * 10, x * 100 + 40, 500 - y * 10]
    return {"local_track_id": tid, "bbox": box, "confidence": 0.9 if observed else None,
            "court_position": {"x": x, "y": y}}


def _frame(watch, f, near, near2, far=(3, 1.5, 3.0), far2=(4, 4.5, 3.0), assigned=None):
    players, slots = [], {}
    for slot, spec in (("near", near), ("near2", near2), ("far", far), ("far2", far2)):
        if spec is None:
            continue
        tid, x, y = spec[:3]
        observed = spec[3] if len(spec) > 3 else True
        players.append(_p(tid, x, y, observed=observed))
        slots[slot] = (tid, "kept")
    return watch.observe(f, assigned or slots, players)


def test_01_partners_apart_stay_certain():
    watch = SC.SlotCertainty()
    for f in range(30):
        states = _frame(watch, f, (1, 1.5, 10.0), (2, 4.5, 10.0))
    assert all(s["identity_state"] == SC.CERTAIN for s in states.values())
    assert watch.events == []


def test_02_overlapping_partners_make_both_slots_of_that_half_uncertain_only():
    watch = SC.SlotCertainty()
    _frame(watch, 0, (1, 1.5, 10.0), (2, 4.5, 10.0))
    states = _frame(watch, 1, (1, 3.0, 10.0), (2, 3.2, 10.0))          # 0.2 m apart
    assert states["near"]["identity_state"] == SC.UNCERTAIN
    assert states["near2"]["identity_state"] == SC.UNCERTAIN
    assert states["near"]["reason"] == SC.PARTNER_OVERLAP
    assert states["near"]["uncertain_since_frame"] == 1
    assert states["far"]["identity_state"] == SC.CERTAIN
    assert states["far2"]["identity_state"] == SC.CERTAIN


def test_03_box_overlap_alone_is_enough():
    watch = SC.SlotCertainty()
    players = [_p(1, 1.0, 10.0, [100, 100, 200, 300]), _p(2, 4.0, 10.0, [130, 100, 230, 300])]
    states = watch.observe(0, {"near": (1, "kept"), "near2": (2, "kept")}, players)
    assert states["near"]["reason"] == SC.PARTNER_OVERLAP


def test_04_a_partner_hidden_behind_the_other_is_uncertain():
    watch = SC.SlotCertainty()
    _frame(watch, 0, (1, 2.5, 9.0), (2, 3.5, 9.8))                      # 1.3 m apart, boxes clear
    states = _frame(watch, 1, (1, 2.5, 9.0), (2, 3.5, 9.8, False))      # near2 only predicted
    assert states["near2"]["identity_state"] == SC.UNCERTAIN
    assert states["near"]["reason"] == SC.HIDDEN_BEHIND_PARTNER


def test_05_a_partner_lost_far_from_the_other_does_not_cast_doubt():
    watch = SC.SlotCertainty()
    _frame(watch, 0, (1, 1.0, 9.0), (2, 5.0, 12.0))
    states = _frame(watch, 1, (1, 1.0, 9.0), (2, 5.0, 12.0, False))
    assert states["near"]["identity_state"] == SC.CERTAIN
    # and a new track far from the partner keeps the slot: position separates them there
    states = _frame(watch, 2, (1, 1.0, 9.0), (9, 5.0, 12.0))
    assert states["near2"]["identity_state"] == SC.CERTAIN


def test_06_a_new_track_close_to_the_partner_is_uncertain():
    watch = SC.SlotCertainty()
    _frame(watch, 0, (1, 2.0, 9.0), (2, 3.7, 9.0))                      # 1.7 m apart
    states = _frame(watch, 1, (1, 2.0, 9.0), (9, 3.7, 9.0))
    assert states["near2"]["identity_state"] == SC.UNCERTAIN
    assert states["near2"]["reason"] == SC.REACQUIRED_NEAR_PARTNER


def test_07_doubt_does_not_clear_itself_when_the_partners_separate():
    watch = SC.SlotCertainty()
    _frame(watch, 0, (1, 3.0, 10.0), (2, 3.2, 10.0))
    for f in range(1, 200):
        states = _frame(watch, f, (1, 1.0, 9.0), (2, 5.0, 12.0))
    assert states["near"]["identity_state"] == SC.UNCERTAIN
    assert states["near"]["uncertain_since_frame"] == 0
    assert len(watch.events) == 1, "one event, not one per frame"


def test_08_only_independent_evidence_confirms_and_position_is_refused():
    watch = SC.SlotCertainty()
    _frame(watch, 0, (1, 3.0, 10.0), (2, 3.2, 10.0))
    for evidence in ("position", "motion", "velocity", "trajectory", "", "  "):
        try:
            watch.confirm(5, "near", evidence)
        except ValueError:
            continue
        raise AssertionError("%r was accepted as evidence" % evidence)
    assert watch.snapshot()["near"]["identity_state"] == SC.UNCERTAIN
    watch.confirm(5, "near", "human_confirmation")
    snapshot = watch.snapshot()
    assert snapshot["near"]["identity_state"] == SC.CERTAIN
    assert snapshot["near2"]["identity_state"] == SC.CERTAIN
    assert watch.events[-1]["reason"] == "CONFIRMED_BY:human_confirmation"
    try:
        watch.confirm(6, "no_such_slot", "human_confirmation")
    except KeyError:
        pass
    else:
        raise AssertionError("unknown slot")


def test_09_the_layer_never_changes_the_assignment_it_watches():
    watch = SC.SlotCertainty()
    assigned = {"near": (1, "kept"), "near2": (2, "kept")}
    before = dict(assigned)
    watch.observe(0, assigned, [_p(1, 3.0, 10.0), _p(2, 3.1, 10.0)])
    assert assigned == before


def test_10_missing_court_positions_do_not_raise_or_invent_doubt():
    watch = SC.SlotCertainty()
    players = [{"local_track_id": 1, "bbox": [0, 0, 10, 20], "confidence": 0.9,
                "court_position": None},
               {"local_track_id": 2, "bbox": [300, 0, 310, 20], "confidence": 0.9,
                "court_position": None}]
    states = watch.observe(0, {"near": (1, "kept"), "near2": (2, "kept")}, players)
    assert states["near"]["identity_state"] == SC.CERTAIN


def _record():
    with open(os.path.join(ROOT, "evaluation", "results", "doubles_slot_certainty.json"),
              encoding="utf-8") as handle:
        return json.load(handle)


def test_11_the_record_shows_swaps_in_the_overlap_scenario_that_are_now_flagged():
    record = _record()
    assert record["label"] == "SYNTHETIC_ONLY"
    assert record["thresholds_tuned_on_this_benchmark"] is False
    overlap = record["scenarios"]["doubles_overlap"]
    assert overlap["wrong_slot_frames"] > 500, "the defect is present"
    assert overlap["silent_wrong_with_layer"] * 20 < overlap["silent_wrong_without_layer"]
    assert overlap["runs_wrong_and_never_flagged"] == 0
    assert overlap["slot_accuracy_on_certain_frames"] > 0.99


def test_12_the_record_states_the_cost_and_claims_no_recovery():
    record = _record()
    crossing = record["scenarios"]["doubles_crossing"]
    assert crossing["wrong_slot_frames"] == 0 and crossing["flagged_share"] > 0.1, \
        "false alarms exist and are reported"
    assert record["identity_recovery"].startswith("NOT_IMPLEMENTED")
    for name, row in record["scenarios"].items():
        assert row["silent_wrong_with_layer"] <= row["silent_wrong_without_layer"], name


def test_13_no_appearance_model_is_used_and_the_assigner_is_not_edited_by_this_layer():
    source = open(os.path.join(ROOT, "src", "doubles_slots", "certainty.py"),
                  encoding="utf-8").read()
    code = source.split('"""', 2)[2]
    for word in ("torch", "embedding", "reid_model", "load_state_dict", "import cv2"):
        assert word not in code, word
    assigner = open(os.path.join(ROOT, "src", "doubles_slots", "assign.py"),
                    encoding="utf-8").read()
    assert "certainty" not in assigner
