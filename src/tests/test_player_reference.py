"""
Natural player references, appearance labels, and appearance-based analytics.

THE FAILURE THIS MODULE EXISTS TO PREVENT
    "The player in yellow" resolving to one of two yellow-shirted tracks. The report that
    followed would be a real player's measurements under a description that fits someone
    else, and nothing on the screen would look wrong: the numbers are real, the label is
    real, and only the join between them is false.

    So the resolver never chooses between candidates, and a colour is used as a label
    only when it is unique in that video.

Additive. No existing test or assertion is modified.
"""
from __future__ import annotations

import copy
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from streamlit_app.services import identity_service as IDS                    # noqa: E402
from streamlit_app.services import narration_service as NS                    # noqa: E402
from streamlit_app.services import pipeline_service as PS                     # noqa: E402
from streamlit_app.services import player_performance_service as PPS          # noqa: E402
from streamlit_app.services import player_reference as PR                     # noqa: E402
from streamlit_app.services import report_service as RS                       # noqa: E402

CLIP = "s Ashith & Amrutha - ALL INDIA SENIOR RANKING TOURNAMENT - Trim"
BANNED = ("better player", "stronger player", "more skilled", "performed better",
          "is better", "worse", "fatigued", "tactics", "winner")


def _attr(value, status="MEASURED", eid="ev_a", observations=30):
    return {"value": value, "status": status, "evidence_id": eid,
            "observations": observations}


def _record(track, shirt="BLACK", shorts="BLACK", video=CLIP, jersey=None):
    return {
        "video_id": video, "track_id": str(track),
        "scoped_track_id": f"{video}:{track}",
        "attributes": {
            "shirt_color": _attr(shirt) if shirt else _attr(None, "AMBIGUOUS"),
            "shorts_color": _attr(shorts) if shorts else _attr(None, "AMBIGUOUS"),
            "shoe_color": _attr(None, "AMBIGUOUS"),
            "jersey_number": (_attr(jersey, observations=6) if jersey is not None
                              else _attr(None, "UNAVAILABLE")),
        },
        "crops": [{"frame_index": 10, "crop_digest": "d1", "quality": "GOOD"}],
        "appearance_vector": [0.1] * 432,
        "appearance": {"embedding_dimension": 432},
        "identity_status": "APPEARANCE_RESOLVED",
    }


def _owner():
    return {"session_id": "owner", "video": CLIP + ".mp4"}


def _unique():
    """Records where every shirt colour is unique, so labels resolve."""
    return [_record("1", shirt="YELLOW"), _record("2", shirt="BLACK"),
            _record("3", shirt="RED"), _record("4", shirt="BLUE")]


def _shared():
    """The real-world case: two yellow, two black."""
    return [_record("1", shirt="YELLOW"), _record("2", shirt="BLACK"),
            _record("3", shirt="YELLOW"), _record("4", shirt="BLACK")]


def _real():
    """The analysis that actually has both analytics and appearance records."""
    a = PS.load_analysis("upload_5fc664c081")
    if not a:
        return None, [], []
    return a, PPS.all_bundles(a), IDS.identity_records(None) or []


def _recoloured():
    """Real analysis, records recoloured so every colour is unique."""
    a, bundles, records = _real()
    if not a:
        return None, [], []
    records = copy.deepcopy(records)
    for record, colour in zip(records, ("YELLOW", "BLACK", "RED", "BLUE")):
        record["attributes"]["shirt_color"]["value"] = colour
        record["attributes"]["shirt_color"]["status"] = "MEASURED"
    return a, bundles, records


# ==================================================== 1. reference extraction
def test_01_every_listed_reference_shape_is_recognised():
    for question in ("player in yellow", "yellow player", "player wearing yellow",
                     "yellow shirt player", "the one in yellow",
                     "wearing a yellow shirt"):
        out = PR.extract_reference(question)
        assert out["kind"] == "APPEARANCE", question
        assert out["term"] == "yellow", question


def test_02_black_references_work_the_same_way():
    for question in ("player in black", "black shirt player", "black player"):
        assert PR.extract_reference(question)["kind"] == "APPEARANCE", question


def test_03_a_jersey_number_reference_is_recognised():
    out = PR.extract_reference("jersey number 18")
    assert out["kind"] == "JERSEY_NUMBER" and out["number"] == 18


def test_04_a_track_reference_is_recognised():
    out = PR.extract_reference("How did Track 5 perform?")
    assert out["kind"] == "TRACK_ID" and out["track_id"] == "5"


def test_05_a_non_colour_adjective_is_not_a_reference():
    """A stray adjective must not be read as a colour."""
    assert PR.extract_reference("the tall player")["kind"] is None
    assert PR.extract_reference("How did the players perform?")["kind"] is None


def test_06_a_garment_is_carried_through():
    out = PR.extract_reference("player wearing black shorts")
    assert out["attribute"] == "shorts_color"


# ==================================================== 2. resolution
def test_07_a_unique_colour_resolves_to_one_track():
    out = PR.resolve(_owner(), "the player in yellow", _unique())
    assert out["status"] == PR.RESOLVED
    assert out["track_id"] == "track_1"
    assert out["label"]["label"] == "Player in Yellow Shirt"


def test_08_two_matching_tracks_are_never_chosen_between():
    """Choosing would put one player's numbers under a description fitting both."""
    out = PR.resolve(_owner(), "the player in yellow", _shared())
    assert out["status"] == PR.AMBIGUOUS
    assert len(out["candidates"]) == 2
    assert "cannot choose between them" in out["message"]
    assert "player_key" not in out


def test_09_an_unmatched_colour_is_unavailable():
    out = PR.resolve(_owner(), "the player in green", _unique())
    assert out["status"] == PR.UNAVAILABLE
    assert "not available for this video" in out["message"]


def test_10_a_vague_colour_is_refused():
    out = PR.resolve(_owner(), "the player in dark", _unique())
    assert out["status"] == PR.UNAVAILABLE
    assert "family of colours" in out["message"]


def test_11_no_appearance_data_is_its_own_status():
    out = PR.resolve({"session_id": "empty", "video": "empty.mp4"},
                     "the player in yellow", [])
    assert out["status"] == PR.APPEARANCE_NOT_AVAILABLE


def test_12_records_from_another_video_are_rejected_not_used():
    out = PR.resolve({"session_id": "other", "video": "other_video.mp4"},
                     "the player in yellow", _unique())
    assert out["status"] == PR.CROSS_VIDEO_RECORD_REJECTED
    assert "belongs to a different video" in out["message"]
    assert out["rejected_count"] == 4


def test_13_a_track_reference_works_without_appearance_data():
    out = PR.resolve({"session_id": "empty", "video": "empty.mp4"},
                     "How did Track 5 perform?", [])
    assert out["status"] == PR.RESOLVED
    assert out["track_id"] == "track_5"
    assert out["appearance_available"] is False


def test_14_a_jersey_reference_resolves_when_unique():
    records = _unique()
    records[0]["attributes"]["jersey_number"] = _attr(18, observations=6)
    out = PR.resolve(_owner(), "jersey number 18", records)
    assert out["status"] == PR.RESOLVED and out["track_id"] == "track_1"


def test_15_two_tracks_with_the_same_number_are_ambiguous():
    records = _unique()
    for r in records[:2]:
        r["attributes"]["jersey_number"] = _attr(18, observations=6)
    out = PR.resolve(_owner(), "jersey number 18", records)
    assert out["status"] == PR.AMBIGUOUS


# ==================================================== 3. labels
def test_16_a_unique_colour_becomes_a_label():
    labels = PR.labels_for([PR_map(r) for r in _unique()])
    values = {l["label"] for l in labels.values()}
    assert "Player in Yellow Shirt" in values
    assert "Player in Black Shirt" in values


def PR_map(record):
    from streamlit_app.services.identity_mapping import identity_mapping_service as IM
    return IM.to_mapping(record)


def test_17_a_shared_colour_falls_back_to_the_track_id():
    """A label that reads as a unique reference and is not one is worse than none."""
    labels = PR.labels_for([PR_map(r) for r in _shared()])
    for label in labels.values():
        assert label["source"] == "TRACK_ID"
        assert label["label"].startswith("Track ")
        assert "2 tracks in this video" in label["why"]


def test_18_an_ambiguous_colour_falls_back_to_the_track_id():
    record = _record("1", shirt=None)
    label = PR.label_for(PR_map(record), {"BLACK": 1})
    assert label["source"] == "TRACK_ID"
    assert label["label"] == "Track 1"


def test_19_an_unavailable_colour_falls_back_to_the_track_id():
    record = _record("1", shirt=None)
    record["attributes"]["shirt_color"] = _attr(None, "UNAVAILABLE")
    label = PR.label_for(PR_map(record), {})
    assert label["label"] == "Track 1"


def test_20_a_label_never_claims_identity():
    label = PR.label_for(PR_map(_record("1", shirt="YELLOW")), {"YELLOW": 1})
    assert "not a personal identity" in label["not_identity"]
    blob = json.dumps(label).lower()
    for banned in ("real name", "person name", "john", "is a person"):
        assert banned not in blob


def test_21_the_combined_label_keeps_the_track_id():
    """The track id is the part that is always unique and always true."""
    label = PR.label_for(PR_map(_record("2", shirt="YELLOW")), {"YELLOW": 1})
    assert "Track 2" in label["combined"]
    assert "Yellow Shirt" in label["combined"]


def test_22_the_chart_label_falls_back_when_there_is_no_index():
    assert PR.chart_label("track_3", None) == "Track 3"
    assert PR.chart_label("track_3", {"by_track": {}}) == "Track 3"


# ==================================================== 4. chart relabelling
def test_23_relabelling_changes_names_and_nothing_else():
    a, bundles, records = _recoloured()
    if not a or not bundles:
        return
    index = PR.label_index(a, records)
    before = PPS.chart_series(bundles, "movement_distance")
    after = PR.relabel_series(before, index, bundles)
    assert [p["value"] for p in before["points"]] == \
           [p["value"] for p in after["points"]]
    assert [p["evidence_id"] for p in before["points"]] == \
           [p["evidence_id"] for p in after["points"]]
    assert [p["status"] for p in before["points"]] == \
           [p["status"] for p in after["points"]]
    assert after["unit"] == before["unit"]


def test_24_relabelling_preserves_ordering():
    a, bundles, records = _recoloured()
    if not a or not bundles:
        return
    index = PR.label_index(a, records)
    before = PPS.chart_series(bundles, "movement_distance")
    after = PR.relabel_series(before, index, bundles)
    assert [p.get("original_player") for p in after["points"]] == \
           [p["player"] for p in before["points"]]


def test_25_tracks_without_appearance_keep_their_track_label():
    a, bundles, records = _recoloured()
    if not a or len(bundles) < 5:
        return
    index = PR.label_index(a, records)
    after = PR.relabel_series(PPS.chart_series(bundles, "movement_distance"),
                             index, bundles)
    names = [p["player"] for p in after["points"]]
    assert any(n == "Track 5" or n == "Track 6" for n in names)


def test_26_no_cross_video_label_reaches_a_chart():
    a, bundles, records = _real()
    if not a:
        return
    other = PS.load_analysis("upload_996d06fb8b")
    if not other:
        return
    index = PR.label_index(other, records)
    assert index["appearance_available"] is False
    assert index["rejected_count"] > 0
    assert PR.chart_label("track_1", index) == "Track 1"


# ==================================================== 5. performance report
def test_27_an_appearance_reference_produces_a_deterministic_report():
    a, bundles, records = _recoloured()
    if not a or not bundles:
        return
    out = PR.performance(a, "How did the player in yellow perform?", bundles, records)
    assert out["status"] == PR.RESOLVED
    assert out["source"] == "DETERMINISTIC_REPORT" and out["model_used"] is False
    assert "Player in Yellow Shirt" in out["text"]


def test_28_the_report_carries_the_ability_disclaimer():
    a, bundles, records = _recoloured()
    if not a or not bundles:
        return
    out = PR.performance(a, "How did the player in yellow perform?", bundles, records)
    assert "do not determine player skill" in out["text"]


def test_29_an_ambiguous_reference_produces_no_report():
    a, bundles, records = _real()
    if not a or not bundles:
        return
    out = PR.performance(a, "How did the player in yellow perform?", bundles, records)
    assert out["status"] == PR.AMBIGUOUS
    assert out["lines"] == []
    assert "cannot choose between them" in out["message"]


def test_30_the_report_makes_no_ability_claim():
    a, bundles, records = _recoloured()
    if not a or not bundles:
        return
    text = PR.performance(a, "How did the player in yellow perform?",
                          bundles, records)["text"].lower()
    for banned in BANNED:
        assert banned not in text, banned


# ==================================================== 6. comparison
def test_31_two_appearance_references_compare_deterministically():
    a, bundles, records = _recoloured()
    if not a or not bundles:
        return
    out = PR.comparison(a, "Compare the player in yellow and the player in black.",
                        bundles, records)
    assert out["status"] == PR.RESOLVED
    assert out["source"] == "DETERMINISTIC_REPORT" and out["model_used"] is False
    assert out["verdict"] == "NOT_PRODUCED"
    assert "Player in Yellow Shirt" in out["text"]
    assert "Player in Black Shirt" in out["text"]


def test_32_the_comparison_makes_no_ability_claim():
    a, bundles, records = _recoloured()
    if not a or not bundles:
        return
    out = PR.comparison(a, "Compare the player in yellow and the player in black.",
                        bundles, records)
    claims = " ".join(r["sentence"] for r in out["comparison"]["rows"]).lower()
    for banned in BANNED:
        assert banned not in claims, banned


def test_33_an_ambiguous_side_refuses_the_whole_comparison():
    """A half-resolved comparison is not a comparison."""
    a, bundles, records = _real()
    if not a or not bundles:
        return
    out = PR.comparison(a, "Compare the player in yellow and the player in black.",
                        bundles, records)
    assert out["status"] == PR.AMBIGUOUS
    assert out["lines"] == []


def test_34_a_cross_video_side_refuses_the_comparison():
    out = PR.comparison({"session_id": "other", "video": "other.mp4"},
                        "Compare the player in yellow and the player in black.",
                        [], _unique())
    assert out["status"] == PR.CROSS_VIDEO_RECORD_REJECTED


# ==================================================== 7. follow-ups
def test_35_a_pronoun_is_recognised_only_without_its_own_reference():
    assert PR.is_pronoun_reference("What was their average speed?") is True
    assert PR.is_pronoun_reference("What was the player in yellow's speed?") is False


def test_36_a_pronoun_inherits_exactly_one_resolved_player():
    a, bundles, records = _recoloured()
    if not a:
        return
    first = PR.resolve(a, "How did the player in yellow perform?", records)
    assert first["status"] == PR.RESOLVED
    out = PR.inherit(a, "What was their average speed?", first, records)
    assert out["status"] == PR.RESOLVED
    assert out["player_key"] == first["player_key"]
    assert out["inherited"] is True


def test_37_a_pronoun_after_an_ambiguous_turn_is_refused():
    """Silently inheriting would answer about a player nobody chose."""
    a, bundles, records = _real()
    if not a:
        return
    previous = PR.resolve(a, "the player in yellow", records)
    assert previous["status"] == PR.AMBIGUOUS
    out = PR.inherit(a, "What was their average speed?", previous, records)
    assert out["status"] == PR.AMBIGUOUS_REFERENCE
    assert "did not resolve to exactly one player" in out["why"]


def test_38_a_pronoun_with_no_previous_turn_is_refused():
    out = PR.inherit(_owner(), "What was their average speed?", None, _unique())
    assert out["status"] == PR.AMBIGUOUS_REFERENCE


def test_39_a_pronoun_is_not_inherited_across_a_video_change():
    a, bundles, records = _recoloured()
    other = PS.load_analysis("upload_996d06fb8b")
    if not a or not other:
        return
    first = PR.resolve(a, "the player in yellow", records)
    out = PR.inherit(other, "What was their average speed?", first, records)
    assert out["status"] in (PR.CROSS_VIDEO_RECORD_REJECTED, PR.AMBIGUOUS_REFERENCE)
    assert out["status"] != PR.RESOLVED


# ==================================================== 8. routing
def test_40_appearance_questions_route_deterministically():
    a, bundles, records = _recoloured()
    if not a or not bundles:
        return
    for question in ("How did the player in yellow perform?",
                     "What is the performance of the player wearing black?",
                     "Show movement for the yellow shirt player.",
                     "Compare the player in yellow and the player in black."):
        out = NS.answer(question, bundles, [], records, [])
        assert out["answer"]["state"] == "OK", (question, out["answer"]["state"])
        assert out["validation"]["generation"]["model_used"] is False, question
        assert out["validation"].get("narration") is None, question


def test_41_a_show_request_with_a_colour_is_not_sent_to_the_entity_resolver():
    """It was returning PLAYER_NOT_FOUND for a question the appearance route answers."""
    a, bundles, records = _recoloured()
    if not a or not bundles:
        return
    out = NS.answer("Show movement for the yellow shirt player.", bundles, [],
                    records, [])
    assert out["answer"]["state"] == "OK"


def test_42_an_unresolvable_appearance_question_refuses_without_a_model():
    a, bundles, records = _recoloured()
    if not a or not bundles:
        return
    out = NS.answer("How did the player in green perform?", bundles, [], records, [])
    assert out["answer"]["state"] == PR.UNAVAILABLE
    assert out["answer"]["text"] is None
    assert out["validation"]["generation"]["model_used"] is False


def test_43_questions_without_an_appearance_reference_are_untouched():
    """The route is additive: it returns None and lets the normal path run."""
    a, bundles, records = _recoloured()
    if not a or not bundles:
        return
    out = NS.answer("Show me Track 5.", bundles, [], records, [])
    assert out["answer"]["state"] == "SHOW_PLAYER"


# ==================================================== 9. real-data outcome
def test_44_the_real_clip_is_genuinely_ambiguous():
    """
    Two yellow and two black, so every colour reference is AMBIGUOUS on this footage.
    Recorded because it is the honest state of the data, not a contrived fixture.
    """
    a, bundles, records = _real()
    if not a:
        return
    index = PR.label_index(a, records)
    assert index["tally"].get("YELLOW") == 2
    assert index["tally"].get("BLACK") == 2
    for label in index["by_key"].values():
        assert label["source"] == "TRACK_ID"


def test_45_the_currently_loaded_analysis_may_have_no_appearance_at_all():
    other = PS.load_analysis("upload_996d06fb8b")
    records = IDS.identity_records(None) or []
    if not other or not records:
        return
    out = PR.resolve(other, "the player in yellow", records)
    assert out["status"] == PR.CROSS_VIDEO_RECORD_REJECTED


# ==================================================== 10. determinism
def test_46_resolution_and_labels_are_deterministic():
    runs = [json.dumps(PR.resolve(_owner(), "the player in yellow", _unique()),
                       sort_keys=True, default=str) for _ in range(10)]
    labels = [json.dumps(PR.labels_for([PR_map(r) for r in _unique()]),
                         sort_keys=True, default=str) for _ in range(10)]
    assert len(set(runs)) == 1
    assert len(set(labels)) == 1


def test_47_appearance_reports_are_deterministic():
    a, bundles, records = _recoloured()
    if not a or not bundles:
        return
    runs = [PR.performance(a, "How did the player in yellow perform?",
                           bundles, records)["text"] for _ in range(10)]
    assert len(set(runs)) == 1


# ==================================================== 11. prohibited claims
def test_48_no_prohibited_claim_can_be_produced():
    a, bundles, records = _recoloured()
    if not a or not bundles:
        return
    blob = json.dumps([
        PR.performance(a, "How did the player in yellow perform?", bundles, records),
        PR.comparison(a, "Compare the player in yellow and the player in black.",
                      bundles, records),
    ], default=str).lower()
    for phrase in ("player in yellow is better", "the black player is more skilled",
                   "the yellow player performed better", "the player is fatigued",
                   "has better tactics", "the player is stronger"):
        assert phrase not in blob, phrase


def test_49_appearance_is_declared_a_visual_descriptor_only():
    assert "not a personal identity" in PR.APPEARANCE_IS_NOT_IDENTITY
    assert "do not establish player skill" in PR.NOT_ABILITY


# ==================================================== 12. UI
def test_50_the_selector_page_uses_labels_and_states_the_caveat():
    src = io.open(os.path.join(ROOT, "streamlit_app", "pages",
                               "03_👥_Players.py"), encoding="utf-8").read()
    assert "chart_label" in src and "APPEARANCE_IS_NOT_IDENTITY" in src
    for section in ("Player Card", "Analytics", "Visuals", "Limitations"):
        assert section in src, section


def test_51_the_selector_explains_a_dropped_label():
    src = io.open(os.path.join(ROOT, "streamlit_app", "pages",
                               "03_👥_Players.py"), encoding="utf-8").read()
    assert "shared by more than one track are not used as labels" in src


def test_52_no_missing_metric_is_rendered_as_zero():
    a, bundles, records = _recoloured()
    if not a or not bundles:
        return
    out = PR.performance(a, "How did the player in yellow perform?", bundles, records)
    for metric in out["metrics"]["absent"]:
        assert metric["raw_value"] is None
        assert metric["display_value"] == "Not available"


if __name__ == "__main__":
    from src.tests._runner import main
    main(dict(globals()), "player_reference")
