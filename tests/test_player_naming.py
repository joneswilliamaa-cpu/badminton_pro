"""
Canonical player references (defect O15, BADMINTON-PRODUCTION-HARDENING-002, B5).
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import player_naming as PN                   # noqa: E402


def test_01_formatting_inside_one_space_never_makes_a_new_player():
    forms = ("Player 1", "player 1", "PLAYER 1", "Player  1", " player 01 ", "Player 001",
             "player1", "S1", "s01", "near", "NEAR", "P1")
    ids = {PN.parse(f).player_id for f in forms}
    assert ids == {"slot:1"}, ids
    assert {PN.parse(f).canonical_label for f in forms} == {"Player 1"}
    for a in forms:
        for b in forms:
            assert PN.same_player(a, b), (a, b)


def test_02_leading_zeros_and_case_do_not_split_a_court_half_or_a_track():
    assert PN.parse("PLAYER_01").player_id == PN.parse("PLAYER_1").player_id \
        == PN.parse("PLAYER_001").player_id == "court_half:1"
    assert PN.parse("T7").player_id == PN.parse("track 07").player_id \
        == PN.parse("Track_7").player_id == "track:7"
    assert PN.parse("P003").player_id == PN.parse("p003").player_id == "persistent:3"


def test_03_player_1_and_PLAYER_01_are_different_identities():
    assert PN.parse("Player 1").space == PN.SLOT
    assert PN.parse("PLAYER_01").space == PN.COURT_HALF
    assert not PN.same_player("Player 1", "PLAYER_01")
    assert PN.looks_alike_but_differs("Player 1", "PLAYER_01")
    assert not PN.looks_alike_but_differs("Player 1", "player 01")
    assert not PN.same_player("Player 1", "Player 2")
    assert not PN.same_player("T1", "Player 1")


def test_04_the_stored_court_half_form_is_matched_exactly_and_nothing_else_is():
    # a person typing "player_01" or "Player_01" means a slot; only the stored id is a half
    assert PN.parse("player_01").space == PN.SLOT
    assert PN.parse("Player_01").space == PN.SLOT
    assert PN.parse("PLAYER_02").team_id == "near" and PN.parse("PLAYER_01").team_id == "far"


def test_05_a_qualified_label_cannot_be_mistaken_for_the_other_numbering():
    assert PN.qualified_label("PLAYER_01") == "Far side of the court (PLAYER_01)"
    assert PN.qualified_label("PLAYER_02") == "Near side of the court (PLAYER_02)"
    assert PN.qualified_label("player 01") == "Player 1"
    assert PN.qualified_label("PLAYER_01") != PN.qualified_label("Player 1")


def test_06_a_court_half_is_linked_to_a_slot_only_in_singles_with_the_stored_layout():
    layout = {"near": "near", "far": "far"}
    linked = PN.link_half_to_slot("PLAYER_01", "singles", layout)
    assert linked is not None and linked.canonical_label == "Player 2", \
        "PLAYER_01 is the FAR half, which is slot 2: the numbers do not line up"
    assert PN.link_half_to_slot("PLAYER_02", "singles", layout).canonical_label == "Player 1"
    assert PN.link_half_to_slot("PLAYER_01", "doubles", layout) is None
    assert PN.link_half_to_slot("PLAYER_01", "singles", None) is None
    assert PN.link_half_to_slot("PLAYER_01", "singles", {"near": "near"}) is None
    assert PN.link_half_to_slot("PLAYER_01", "singles", {"far": "near"}) is None
    assert PN.link_half_to_slot("Player 1", "singles", layout) is None
    assert PN.link_half_to_slot("PLAYER_09", "singles", layout) is None


def test_07_a_display_name_never_determines_or_changes_identity():
    first = PN.identity_record("Player 1", "Lin")
    renamed = PN.identity_record("player 01", "Someone Else")
    assert first["player_id"] == renamed["player_id"] == "slot:1"
    assert first["display_name_trusted"] is False
    # a display name that LOOKS like another player's reference changes nothing
    spoof = PN.identity_record("Player 1", "PLAYER_02")
    assert spoof["player_id"] == "slot:1" and spoof["space"] == PN.SLOT
    hostile = PN.identity_record("Player 2", "<img src=x onerror=alert(1)>")
    assert hostile["player_id"] == "slot:2"
    assert hostile["display_name"] == "<img src=x onerror=alert(1)>", "stored as typed"
    from streamlit_app.services import output_safety as SAFE
    assert "<" not in SAFE.text(hostile["display_name"])


def test_08_unknown_and_empty_references_are_not_players_and_never_equal():
    for value in (None, "", "   ", "the tall one", "<b>x</b>", "Player", "PLAYER_"):
        ref = PN.parse(value)
        assert ref.space == PN.UNKNOWN, value
        assert not PN.same_player(value, value), value
    assert PN.parse(None).canonical_label == "Not attributed"


def test_09_the_record_has_every_field_of_the_canonical_representation():
    record = PN.identity_record("S3", "Partner", 0.8)
    assert set(record) >= {"player_id", "canonical_label", "display_name", "team_id",
                           "slot_id", "identity_confidence"}
    assert record["slot_id"] == "S3" and record["team_id"] == "near"
    assert record["identity_confidence"] == 0.8
    assert PN.identity_record("T4")["slot_id"] is None


def test_10_stored_ids_in_an_old_analysis_parse_without_being_rewritten():
    stored = ["PLAYER_01", "PLAYER_02", "S1", "S2", "near", "far2", "T12", "P004"]
    spaces = [PN.parse(s).space for s in stored]
    assert spaces == [PN.COURT_HALF, PN.COURT_HALF, PN.SLOT, PN.SLOT, PN.SLOT, PN.SLOT,
                      PN.TRACK, PN.PERSISTENT]
    assert stored == ["PLAYER_01", "PLAYER_02", "S1", "S2", "near", "far2", "T12", "P004"]
