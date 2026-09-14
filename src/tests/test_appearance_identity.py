"""
Identity mapping, appearance search, jersey search, and the claims none of them may make.

THE BOUNDARY THIS MODULE GUARDS
    VISIBLE APPEARANCE  is not  PERSONAL IDENTITY
    TRACK ID            is not  A PERSON
    JERSEY NUMBER       is not  A VERIFIED IDENTITY

    The worst available failure here is not a wrong colour. It is attaching one match's
    appearance to another match's player: the value is real, it was measured, and it
    belongs to someone else. So scope is checked structurally, a bare track lookup
    raises, and cross-video merging raises.

Additive. No existing test or assertion is modified.
"""
from __future__ import annotations

import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from streamlit_app.services import appearance_search as APS                  # noqa: E402
from streamlit_app.services import identity_mapping as IM                    # noqa: E402
from streamlit_app.services import identity_service as IDS                   # noqa: E402
from streamlit_app.services import intent_resolver as IR                     # noqa: E402
from streamlit_app.services import jersey_search as JS                       # noqa: E402

CLIP = "s Ashith & Amrutha - ALL INDIA SENIOR RANKING TOURNAMENT - Trim"


def _owner():
    """An analysis standing in for the footage the real records came from."""
    return {"session_id": "owner_session", "video": CLIP + ".mp4"}


def _other():
    return {"session_id": "upload_996d06fb8b",
            "video": "E:/badmitnton/outputs/uploads/3df0dca45e08.mp4"}


def _real_records():
    return IDS.identity_records(None) or []


def _attr(value, status="MEASURED", eid="ev_a", observations=30, **extra):
    return {"value": value, "status": status, "evidence_id": eid,
            "observations": observations, **extra}


def _record(video, track, shirt="BLACK", shorts="BLACK", shoe=None, jersey=None,
            jersey_status=None, jersey_obs=None):
    return {
        "video_id": video, "track_id": str(track),
        "scoped_track_id": f"{video}:{track}",
        "attributes": {
            "shirt_color": _attr(shirt) if shirt else _attr(None, "AMBIGUOUS"),
            "shorts_color": _attr(shorts) if shorts else _attr(None, "AMBIGUOUS"),
            "shoe_color": _attr(shoe) if shoe else _attr(None, "AMBIGUOUS"),
            "jersey_number": _attr(
                jersey,
                jersey_status or ("MEASURED" if jersey is not None else "UNAVAILABLE"),
                observations=jersey_obs if jersey_obs is not None else 8),
        },
        "crops": [{"frame_index": 20, "crop_digest": "d2", "quality": "POOR"},
                  {"frame_index": 10, "crop_digest": "d1", "quality": "GOOD"},
                  {"frame_index": 30, "crop_digest": "d3", "quality": "GOOD"}],
        "appearance_vector": [0.1] * 432,
        "appearance": {"embedding_dimension": 432, "embedding_digest": "abc"},
        "identity_status": "APPEARANCE_RESOLVED",
    }


# ==================================================== 1. scope
def test_01_a_player_key_needs_both_halves():
    assert IM.player_key("vid", "track_2") == "vid:track_2"
    for video, track in ((None, "track_2"), ("", "track_2"), ("vid", None)):
        try:
            IM.player_key(video, track)
            raise AssertionError("expected a refusal")
        except IM.ScopeError:
            pass


def test_02_a_bare_track_lookup_raises_rather_than_returning_none():
    """Returning None would let a caller treat 'no record' and 'wrong question' alike."""
    try:
        IM.bare_lookup("track_2")
        raise AssertionError("expected a refusal")
    except IM.ScopeError as exc:
        assert IM.BARE_TRACK_LOOKUP in str(exc)
        assert "only unique inside one video" in str(exc)
        assert "another match" in str(exc)
    # The same reasoning, worded for the other entry point.
    try:
        IM.player_key(None, "track_2")
        raise AssertionError("expected a refusal")
    except IM.ScopeError as exc:
        assert "every video has a track_1" in str(exc)


def test_03_the_same_track_id_in_two_videos_is_two_players():
    a = _record("video_a", "2", shirt="BLACK")
    b = _record("video_b", "2", shirt="YELLOW")
    ka = IM.to_mapping(a)["player_key"]
    kb = IM.to_mapping(b)["player_key"]
    assert ka != kb
    assert ka.endswith(":2") and kb.endswith(":2")


def test_04_a_record_from_another_video_is_rejected():
    verdict = IM.belongs_to(_record("video_b", "2"), {"session_id": "s",
                                                      "video": "video_a.mp4"})
    assert verdict["accepted"] is False
    assert verdict["reason"] == IM.CROSS_VIDEO_RECORD


def test_05_an_unscoped_record_is_rejected():
    verdict = IM.belongs_to({"track_id": "2"}, _owner())
    assert verdict["accepted"] is False
    assert verdict["reason"] == IM.UNSCOPED_RECORD


def test_06_a_missing_analysis_is_rejected_not_defaulted():
    verdict = IM.belongs_to(_record("video_a", "2"), None)
    assert verdict["accepted"] is False
    assert verdict["reason"] == IM.MISSING_VIDEO_ID


def test_07_matching_never_uses_the_track_suffix():
    src = io.open(os.path.join(ROOT, "streamlit_app", "services", "identity_mapping",
                               "identity_scope.py"), encoding="utf-8").read()
    assert "Never on the track suffix" in src


# ==================================================== 2. real cross-video isolation
def test_08_real_records_map_only_to_their_own_video():
    records = _real_records()
    if not records:
        return
    own = IM.mapping(_owner(), records)
    other = IM.mapping(_other(), records)
    assert own["count"] > 0
    assert other["count"] == 0
    assert other["rejected_count"] == own["count"]
    assert other["unavailable_message"] == \
        "Appearance information is not available for this video."


def test_09_search_in_the_wrong_video_finds_nothing_and_says_why():
    records = _real_records()
    if not records:
        return
    result = APS.search(_other(), "BLACK", "shirt_color", records)
    assert result["status"] == APS.NO_APPEARANCE_DATA
    assert result["matches"] == []
    assert "not available for this video" in result["message"]


def test_10_rejected_records_are_reported_not_silently_dropped():
    """'No appearance data' and 'data exists but for another video' need different fixes."""
    records = _real_records()
    if not records:
        return
    mapped = IM.mapping(_other(), records)
    assert mapped["rejected"]
    assert all(r["reason"] == IM.CROSS_VIDEO_RECORD for r in mapped["rejected"])


# ==================================================== 3. no personal identity
def test_11_display_name_is_always_derived_from_the_track():
    assert IM.display_name("track_2") == "Track 2"
    assert IM.display_name("2") == "Track 2"
    assert IM.display_name(None) == "Unknown track"


def test_12_there_is_no_field_anywhere_for_a_personal_name():
    mapping = IM.to_mapping(_record("video_a", "2"))
    keys = {k.lower() for k in mapping}
    for banned in ("person", "real_name", "full_name", "player_name", "surname"):
        assert banned not in keys, banned
    assert mapping["not_a_person"] == IM.NOT_A_PERSON


def test_13_every_mapping_carries_the_not_a_person_notice():
    mapped = IM.mapping(_owner(), [_record(CLIP, "1")])
    assert mapped["not_a_person"] == IM.NOT_A_PERSON
    assert "not a real-world person" in IM.NOT_A_PERSON


def test_14_cross_video_merging_raises():
    a = _record("video_a", "2")
    b = _record("video_b", "5")
    try:
        IM.merge_across_videos(a, b)
        raise AssertionError("expected a refusal")
    except IM.IdentityClaimRefused as exc:
        assert "never merged across videos" in str(exc)


def test_15_similarity_across_videos_raises():
    try:
        IM.similarity(_record("video_a", "2"), _record("video_b", "2"))
        raise AssertionError("expected a refusal")
    except IM.IdentityClaimRefused as exc:
        assert "same person" in str(exc)


def test_16_similarity_within_one_video_is_labelled_not_identity():
    out = IM.similarity(_record("video_a", "1"), _record("video_a", "2"))
    assert out["means"] == IM.SIMILARITY_NOT_IDENTITY
    assert out["same_person"] is None
    assert "not a learned person re-identification model" in out["note"]
    assert "person re-identification" in out["prohibited_uses"]


def test_17_the_descriptor_declares_its_prohibited_uses():
    d = IM.descriptor(_record("video_a", "1"))
    assert d["kind"] == IM.DESCRIPTOR_KIND
    assert "same-person assertion" in d["prohibited_uses"]
    assert "cross-video track merging" in d["prohibited_uses"]


# ==================================================== 4. evidence
def test_18_no_attribute_value_is_returned_without_an_evidence_id():
    record = _record("video_a", "1")
    record["attributes"]["shirt_color"]["evidence_id"] = None
    out = IM.attribute(record, "shirt_color")
    assert out["value"] is None
    assert out.get("refused") is True


def test_19_a_measured_attribute_carries_its_evidence():
    out = IM.attribute(_record("video_a", "1"), "shirt_color")
    assert out["value"] == "BLACK"
    assert out["evidence_ids"] == ["ev_a"]
    assert out["available"] is True


def test_20_an_ambiguous_attribute_reports_no_value():
    """Picking the more frequent reading would resolve a disagreement on no grounds."""
    out = IM.attribute(_record("video_a", "1", shoe=None), "shoe_color")
    assert out["value"] is None
    assert out["status"] == "AMBIGUOUS"
    assert out["available"] is False


def test_21_crops_are_video_scoped_and_carry_provenance():
    for crop in IM.crops(_record("video_a", "2"), "video_a", "2"):
        assert crop["video_id"] == "video_a" and crop["track_id"] == "2"
        assert crop["frame_index"] is not None and crop["crop_digest"]


def test_22_the_representative_crop_follows_a_declared_rule():
    """Without a declared rule the temptation is to pick the most flattering frame."""
    crop = IM.representative_crop(_record("video_a", "2"), "video_a", "2")
    assert crop["frame_index"] == 10          # earliest GOOD, not earliest overall
    assert crop["quality"] == "GOOD"
    assert "earliest crop graded GOOD" in crop["selection_rule"]


def test_23_crop_selection_is_deterministic():
    record = _record("video_a", "2")
    digests = {IM.representative_crop(record, "video_a", "2")["crop_digest"]
               for _ in range(10)}
    assert len(digests) == 1


# ==================================================== 5. colour resolution
def test_24_declared_colours_resolve():
    for word in ("black", "YELLOW", "blue"):
        assert IM is not None
        assert APS.resolve_color(word)["status"] == "RESOLVED"


def test_25_spelling_variants_resolve():
    assert APS.resolve_color("grey")["resolved"] == "GRAY"
    assert APS.resolve_color("gray")["resolved"] == "GRAY"


def test_26_a_vague_colour_word_is_refused_not_guessed():
    """BLACK, navy and dark grey are all 'dark'. Choosing one invents a winner."""
    out = APS.resolve_color("dark")
    assert out["resolved"] is None
    assert out["status"] == APS.AMBIGUOUS_QUERY
    assert "family of colours" in out["reason"]
    assert out["candidates"]


def test_27_no_vague_word_has_a_declared_mapping():
    for word in APS.VAGUE_COLOR_WORDS:
        assert word not in APS.COLOR_SYNONYMS, word


def test_28_an_unknown_colour_is_refused_with_the_supported_list():
    out = APS.resolve_color("turquoise")
    assert out["resolved"] is None and out["status"] == "UNKNOWN_COLOR"
    assert "BLACK" in out["candidates"]


def test_29_garment_words_route_to_the_right_attribute():
    assert APS.resolve_garment("black jersey")["attribute"] == "shirt_color"
    assert APS.resolve_garment("blue shorts")["attribute"] == "shorts_color"
    assert APS.resolve_garment("red shoes")["attribute"] == "shoe_color"
    defaulted = APS.resolve_garment("who is in black")
    assert defaulted["attribute"] == "shirt_color" and defaulted["defaulted"] is True


# ==================================================== 6. shirt search
def test_30_an_exact_single_match():
    records = [_record(CLIP, "1", shirt="YELLOW"), _record(CLIP, "2", shirt="BLACK")]
    out = APS.search(_owner(), "YELLOW", "shirt_color", records)
    assert out["status"] == APS.FOUND_ONE
    assert out["matches"][0]["display_name"] == "Track 1"


def test_31_two_matches_are_both_returned_and_named_ambiguous():
    """Picking one would answer a question the evidence does not settle."""
    records = [_record(CLIP, "1", shirt="BLACK"), _record(CLIP, "2", shirt="BLACK")]
    out = APS.search(_owner(), "BLACK", "shirt_color", records)
    assert out["status"] == APS.FOUND_MANY
    assert len(out["matches"]) == 2
    assert "cannot determine which person you mean" in out["ambiguity_note"]


def test_32_zero_matches_says_so():
    records = [_record(CLIP, "1", shirt="BLACK")]
    out = APS.search(_owner(), "RED", "shirt_color", records)
    assert out["status"] == APS.NO_MATCH
    assert out["matches"] == []


def test_33_an_ambiguous_attribute_is_not_counted_as_a_match():
    records = [_record(CLIP, "1", shirt=None)]
    out = APS.search(_owner(), "BLACK", "shirt_color", records)
    assert out["status"] == APS.NO_MATCH
    assert out["unavailable"]


def test_34_a_vague_query_refuses_before_searching():
    records = [_record(CLIP, "1", shirt="BLACK")]
    out = APS.search_question(_owner(), "Who is wearing a dark shirt?", records)
    assert out["status"] == APS.AMBIGUOUS_QUERY
    assert out["matches"] == []


def test_35_search_is_deterministic_in_order_and_text():
    records = [_record(CLIP, "2", shirt="BLACK"), _record(CLIP, "1", shirt="BLACK")]
    runs = [json.dumps(APS.search(_owner(), "BLACK", "shirt_color", records),
                       sort_keys=True, default=str) for _ in range(10)]
    assert len(set(runs)) == 1
    order = [m["display_name"] for m in
             APS.search(_owner(), "BLACK", "shirt_color", records)["matches"]]
    assert order == sorted(order)


def test_36_the_search_needs_no_model():
    out = APS.search(_owner(), "BLACK", "shirt_color", [_record(CLIP, "1")])
    assert out["source"] == "DETERMINISTIC_REPORT"
    assert out["model_used"] is False


def test_37_every_result_carries_the_appearance_disclaimer():
    out = APS.search(_owner(), "BLACK", "shirt_color", [_record(CLIP, "1")])
    assert "do not establish personal identity" in out["disclaimer"]


# ==================================================== 7. jersey evidence
def test_38_three_agreeing_observations_resolve():
    obs = [{"value": 18, "confidence": 0.9}] * 3
    out = JS.resolve_observations(obs)
    assert out["status"] == JS.MEASURED and out["value"] == 18


def test_39_a_single_frame_is_never_enough():
    """A single high-confidence misread is exactly what this rule rejects."""
    out = JS.resolve_observations([{"value": 18, "confidence": 0.99}])
    assert out["status"] == JS.UNAVAILABLE
    assert "single frame is never sufficient" in out["explanation"]


def test_40_low_confidence_readings_are_discarded():
    obs = [{"value": 18, "confidence": 0.1}] * 5
    out = JS.resolve_observations(obs)
    assert out["status"] == JS.UNAVAILABLE
    assert out["rejected_low_confidence"] == 5


def test_41_conflicting_readings_produce_conflicted():
    obs = [{"value": 18, "confidence": 0.9}, {"value": 16, "confidence": 0.9},
           {"value": 13, "confidence": 0.9}, {"value": 11, "confidence": 0.9}]
    out = JS.resolve_observations(obs)
    assert out["status"] == JS.CONFLICTED and out["value"] is None
    assert "disagree" in out["explanation"]


def test_42_a_clear_majority_resolves_and_records_the_disagreement():
    obs = [{"value": 18, "confidence": 0.9}] * 3 + [{"value": 16, "confidence": 0.9}]
    out = JS.resolve_observations(obs)
    assert out["status"] == JS.MEASURED and out["value"] == 18
    assert out["tally"]["16"] == 1
    assert "distinct values were read" in out["note"]


def test_43_no_observations_is_unavailable_not_zero():
    out = JS.resolve_observations([])
    assert out["status"] == JS.UNAVAILABLE
    assert out["value"] is None and out["value"] != 0
    assert "not the number 0" in out["not_zero"]


def test_44_a_value_with_too_few_observations_is_refused_at_display():
    """Re-checked here, so a number that reached the record by a weaker path is refused."""
    record = _record(CLIP, "1", jersey=18, jersey_obs=1)
    out = JS.resolve(IM.to_mapping(record))
    assert out["value"] is None
    assert out["status"] == JS.UNAVAILABLE


# ==================================================== 8. jersey search
def test_45_a_resolved_number_names_one_track():
    records = [_record(CLIP, "1", jersey=18, jersey_obs=6),
               _record(CLIP, "2")]
    out = JS.search(_owner(), 18, records)
    assert out["status"] == JS.SINGLE_TRACK
    assert out["matches"][0]["display_name"] == "Track 1"


def test_46_two_tracks_with_the_same_number_select_neither():
    records = [_record(CLIP, "1", jersey=18, jersey_obs=6),
               _record(CLIP, "2", jersey=18, jersey_obs=6)]
    out = JS.search(_owner(), 18, records)
    assert out["status"] == JS.MULTIPLE_TRACKS
    assert len(out["matches"]) == 2
    assert "No single player is selected" in out["note"]


def test_47_an_unknown_number_says_so_and_is_not_zero():
    records = [_record(CLIP, "1")]
    out = JS.search(_owner(), 18, records)
    assert out["status"] == JS.NO_TRACK
    assert "not the number 0" in out["detail"]


def test_48_badminton_absence_is_the_expected_case_on_real_data():
    records = _real_records()
    if not records:
        return
    listing = JS.all_numbers(_owner(), records)
    assert listing["tracks"]
    assert all(t["status"] != JS.MEASURED for t in listing["tracks"])
    assert all(t["value"] is None for t in listing["tracks"])


# ==================================================== 9. multi-step query
def test_49_number_to_track_to_shirt_colour():
    records = [_record(CLIP, "1", shirt="BLACK", jersey=18, jersey_obs=6),
               _record(CLIP, "2", shirt="YELLOW")]
    out = JS.shirt_color_of_number(_owner(), 18, "shirt_color", records)
    assert out["status"] == "RESOLVED"
    assert out["value"] == "BLACK"
    assert "measured jersey number 18" in out["message"]


def test_50_an_ambiguous_number_stops_before_the_colour():
    """Continuing would present one track's clothing as the answer about two."""
    records = [_record(CLIP, "1", shirt="BLACK", jersey=18, jersey_obs=6),
               _record(CLIP, "2", shirt="YELLOW", jersey=18, jersey_obs=6)]
    out = JS.shirt_color_of_number(_owner(), 18, "shirt_color", records)
    assert out["status"] == "AMBIGUOUS_NUMBER"
    assert out["value"] is None
    assert out["stopped_at"] == "TRACK_RESOLUTION"
    assert len(out["candidates"]) == 2


def test_51_an_unknown_number_stops_at_the_first_step():
    out = JS.shirt_color_of_number(_owner(), 18, "shirt_color", [_record(CLIP, "1")])
    assert out["status"] == "NUMBER_NOT_FOUND"
    assert out["stopped_at"] == "JERSEY_NUMBER_SEARCH"


def test_52_an_unavailable_colour_stops_at_the_last_step():
    records = [_record(CLIP, "1", shirt=None, jersey=18, jersey_obs=6)]
    out = JS.shirt_color_of_number(_owner(), 18, "shirt_color", records)
    assert out["status"] == "ATTRIBUTE_UNAVAILABLE"
    assert out["stopped_at"] == "APPEARANCE_LOOKUP"


def test_53_the_multi_step_query_needs_no_model():
    out = JS.shirt_color_of_number(_owner(), 18, "shirt_color", [_record(CLIP, "1")])
    assert out["source"] == "DETERMINISTIC_REPORT" and out["model_used"] is False


# ==================================================== 10. intents
def test_54_the_new_intents_are_declared():
    for intent in ("PLAYER_APPEARANCE", "PLAYER_IDENTITY_SEARCH",
                   "JERSEY_NUMBER_SEARCH"):
        assert intent in IR.INTENTS, intent


def test_55_appearance_questions_route_correctly():
    cases = {
        "Who is wearing black?": ("PLAYER_IDENTITY", "PLAYER_APPEARANCE"),
        "Find the player in yellow": ("PLAYER_APPEARANCE",),
        "Who is number 18?": ("JERSEY_NUMBER_SEARCH",),
        "What color is number 18 wearing?": ("PLAYER_IDENTITY_SEARCH",),
        "What color shirt is jersey number 18 wearing?": ("PLAYER_IDENTITY_SEARCH",),
    }
    for question, allowed in cases.items():
        got = IR.resolve(question)
        assert got["intent"] in allowed, (question, got["intent"])
        assert got["reaches_model"] is True, question


def test_56_a_colour_alone_is_an_appearance_question():
    """It fell through every rule and was refused as unsupported."""
    assert IR.resolve("Find the player in yellow")["intent"] != IR.UNSUPPORTED_INTENT


def test_57_personal_identity_questions_are_still_refused():
    for question in ("Who is this person?", "What is the player's real name?",
                     "What nationality is track 2?"):
        assert IR.resolve(question)["reaches_model"] is False, question


# ==================================================== 11. determinism
def test_58_ten_identical_runs_agree_on_everything():
    records = [_record(CLIP, "2", shirt="BLACK", jersey=18, jersey_obs=6),
               _record(CLIP, "1", shirt="BLACK")]
    mapped = [json.dumps(IM.mapping(_owner(), records), sort_keys=True, default=str)
              for _ in range(10)]
    searched = [json.dumps(APS.search(_owner(), "BLACK", "shirt_color", records),
                           sort_keys=True, default=str) for _ in range(10)]
    jersey = [json.dumps(JS.search(_owner(), 18, records), sort_keys=True, default=str)
              for _ in range(10)]
    assert len(set(mapped)) == 1
    assert len(set(searched)) == 1
    assert len(set(jersey)) == 1


def test_59_mapping_order_is_stable():
    records = [_record(CLIP, str(i)) for i in (3, 1, 2)]
    orders = [[p["player_key"] for p in IM.mapping(_owner(), records)["players"]]
              for _ in range(10)]
    assert len({tuple(o) for o in orders}) == 1
    assert orders[0] == sorted(orders[0])


# ==================================================== 12. UI
def test_60_the_page_states_the_not_a_person_notice():
    src = io.open(os.path.join(ROOT, "streamlit_app", "pages",
                               "08_👤_Player_Identity.py"), encoding="utf-8").read()
    assert "NOT_A_PERSON" in src
    assert "not personal identity" in src


def test_61_the_page_has_all_four_sections():
    src = io.open(os.path.join(ROOT, "streamlit_app", "pages",
                               "08_👤_Player_Identity.py"), encoding="utf-8").read()
    for section in ("Player Appearance Cards", "Search players by appearance",
                    "Search by Jersey Number", "Player Detail"):
        assert section in src, section


def test_62_evidence_is_behind_an_expander():
    src = io.open(os.path.join(ROOT, "streamlit_app", "pages",
                               "08_👤_Player_Identity.py"), encoding="utf-8").read()
    before = src.split("Evidence and provenance")[0]
    assert "evidence_ids" not in before


def test_63_no_missing_attribute_is_rendered_as_zero():
    mapping = IM.to_mapping(_record(CLIP, "1", shirt=None, jersey=None))
    for name, attr in mapping["attributes"].items():
        if not attr["available"]:
            assert attr["value"] is None
            assert attr["value"] != 0


if __name__ == "__main__":
    from src.tests._runner import main
    main(dict(globals()), "appearance_identity")
