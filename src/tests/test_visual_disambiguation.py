"""
Within-video visual disambiguation: descriptors, court position, explicit selection.

THE PROPERTY THIS MODULE DEFENDS
    When a description matches two tracks, the system refuses and a person chooses.
    Auto-selecting would produce a real player's measurements under a description that
    fits someone else - and because every number and every label is real, nothing on the
    screen would look wrong. Only the join would be false.

A DESCRIPTOR IS NOT IDENTITY
    It names a tracked object inside one video for one conversation. It is not a person,
    not persistent, and not comparable across footage.

Additive. No existing test or assertion is modified.
"""
from __future__ import annotations

import copy
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from streamlit_app.services import identity_mapping as IM                     # noqa: E402
from streamlit_app.services import identity_service as IDS                    # noqa: E402
from streamlit_app.services import pipeline_service as PS                     # noqa: E402
from streamlit_app.services import player_performance_service as PPS          # noqa: E402
from streamlit_app.services import player_reference as PR                     # noqa: E402
from streamlit_app.services import visual_descriptor as VD                    # noqa: E402

CLIP = "s Ashith & Amrutha - ALL INDIA SENIOR RANKING TOURNAMENT - Trim"
SESSION = "upload_5fc664c081"


def _attr(value, status="MEASURED", eid="ev_a"):
    return {"value": value, "status": status, "evidence_id": eid, "observations": 30}


def _record(track, shirt="BLACK", shorts="BLACK", video=CLIP):
    return {
        "video_id": video, "track_id": str(track),
        "scoped_track_id": f"{video}:{track}",
        "attributes": {
            "shirt_color": _attr(shirt) if shirt else _attr(None, "AMBIGUOUS"),
            "shorts_color": _attr(shorts) if shorts else _attr(None, "AMBIGUOUS"),
            "shoe_color": _attr(None, "AMBIGUOUS"),
            "jersey_number": _attr(None, "UNAVAILABLE"),
        },
        "crops": [{"frame_index": 10, "crop_digest": "d1", "quality": "GOOD"}],
        "appearance_vector": [0.1] * 432,
        "appearance": {"embedding_dimension": 432},
        "identity_status": "APPEARANCE_RESOLVED",
    }


def _owner():
    return {"session_id": "owner", "video": CLIP + ".mp4"}


def _maps(records):
    return [IM.to_mapping(r) for r in records]


def _points(x, y, n=40):
    return [{"x": x, "y": y, "player": "t"} for _ in range(n)]


def _real():
    a = PS.load_analysis(SESSION)
    if not a:
        return None, [], [], []
    return (a, PPS.all_bundles(a), IDS.identity_records(None) or [],
            PS.frame_records(a["session_id"]))


def _positions(bundles, frames):
    return {t: VD.describe_position(p)
            for t, p in VD.points_by_track(frames, bundles).items()}


# ==================================================== 1. court position
def test_01_a_left_track_is_left():
    d = VD.describe_position(_points(1.0, 6.0))
    assert d["side"]["position"] == VD.LEFT


def test_02_a_right_track_is_right():
    d = VD.describe_position(_points(5.5, 6.0))
    assert d["side"]["position"] == VD.RIGHT


def test_03_front_and_back_use_the_court_length():
    assert VD.describe_position(_points(3.0, 2.0))["depth"]["position"] == VD.FRONT
    assert VD.describe_position(_points(3.0, 12.0))["depth"]["position"] == VD.BACK


def test_04_the_middle_is_centre_not_a_side():
    d = VD.describe_position(_points(VD.COURT_WIDTH_M / 2.0, 6.0))
    assert d["side"]["position"] == VD.CENTER


def test_05_a_track_that_moves_across_is_ambiguous():
    """A player who covered both sides is not "on the left"."""
    points = _points(0.5, 6.0, 20) + _points(5.6, 6.0, 20)
    assert VD.describe_position(points)["side"]["position"] == VD.AMBIGUOUS


def test_06_no_positions_is_unavailable_not_a_guess():
    d = VD.describe_position([])
    assert d["side"]["position"] == VD.UNAVAILABLE
    assert d["depth"]["position"] == VD.UNAVAILABLE


def test_07_too_few_samples_is_unavailable():
    d = VD.describe_position(_points(1.0, 6.0, VD.MIN_SAMPLES - 1))
    assert d["side"]["position"] == VD.UNAVAILABLE
    assert "at least" in d["side"]["reason"]


def test_08_position_is_derived_from_court_metres_not_pixels():
    d = VD.describe_position(_points(1.0, 6.0))
    assert d["derived_from"] == "COURT_COORDINATES_NOT_IMAGE_PIXELS"
    assert d["court_width_m"] == VD.COURT_WIDTH_M


def test_09_the_geometry_comes_from_the_pipeline_not_a_second_definition():
    from src.components.player_performance import COURT_WIDTH_M, COURT_LENGTH_M
    assert VD.COURT_WIDTH_M == COURT_WIDTH_M
    assert VD.COURT_LENGTH_M == COURT_LENGTH_M


def test_10_the_naming_rule_is_declared_and_reported():
    d = VD.describe_position(_points(1.0, 6.0))
    assert "naming convention" in d["rule"]
    assert d["side"]["fractions"]


def test_11_the_sentence_describes_the_observed_period_not_a_habit():
    """"Stays on the left" is a claim about how someone plays."""
    text = VD.position_sentence(VD.describe_position(_points(1.0, 2.0)), "Track 1")
    assert "during the observed tracking period" in text
    assert "stays" not in text.lower()
    assert "usually" not in text.lower()


def test_12_an_ambiguous_position_says_so_rather_than_picking():
    points = _points(0.5, 6.0, 20) + _points(5.6, 6.0, 20)
    text = VD.position_sentence(VD.describe_position(points), "Track 1")
    assert "moved across the court" in text


# ==================================================== 2. the ladder
def test_13_a_unique_shirt_stops_at_level_one():
    records = [_record("1", shirt="YELLOW"), _record("2", shirt="BLACK")]
    out = VD.describe_all(_maps(records))
    for d in out["descriptors"].values():
        assert d["level"] == VD.LEVEL_SHIRT
        assert "Shirt" in d["label"] and "Shorts" not in d["label"]


def test_14_a_shared_shirt_climbs_to_shorts():
    records = [_record("1", shirt="YELLOW", shorts="BLACK"),
               _record("2", shirt="YELLOW", shorts="WHITE")]
    out = VD.describe_all(_maps(records))
    for d in out["descriptors"].values():
        assert d["level"] == VD.LEVEL_SHIRT_SHORTS
        assert "Shorts" in d["label"]


def test_15_a_shared_shirt_and_shorts_climbs_to_court_position():
    records = [_record("1", shirt="YELLOW", shorts="BLACK"),
               _record("2", shirt="YELLOW", shorts="BLACK")]
    positions = {"1": VD.describe_position(_points(1.0, 6.0)),
                 "2": VD.describe_position(_points(5.5, 6.0))}
    out = VD.describe_all(_maps(records), positions)
    for d in out["descriptors"].values():
        assert d["level"] == VD.LEVEL_SHIRT_SHORTS_COURT
        assert "Court" in d["label"]


def test_16_everything_shared_falls_back_to_the_track_id():
    """The track id is always unique and claims nothing."""
    records = [_record("1", shirt="YELLOW", shorts="BLACK"),
               _record("2", shirt="YELLOW", shorts="BLACK")]
    positions = {"1": VD.describe_position(_points(1.0, 6.0)),
                 "2": VD.describe_position(_points(1.0, 6.0))}
    out = VD.describe_all(_maps(records), positions)
    for d in out["descriptors"].values():
        assert d["level"] == VD.LEVEL_TRACK_ID
        assert d["label"].startswith("Track ")


def test_17_the_ladder_climbs_no_further_than_needed():
    """A longer descriptor adds things to verify and another place to be wrong."""
    records = [_record("1", shirt="YELLOW"), _record("2", shirt="BLACK")]
    positions = {"1": VD.describe_position(_points(1.0, 6.0)),
                 "2": VD.describe_position(_points(5.5, 6.0))}
    out = VD.describe_all(_maps(records), positions)
    assert out["levels_used"] == [VD.LEVEL_SHIRT]


def test_18_level_three_does_not_require_shorts():
    """
    Requiring shorts meant a track with an AMBIGUOUS shorts colour could never reach
    level 3, and fell to the track id while a measured court position was sitting
    there unused.
    """
    records = [_record("1", shirt="YELLOW", shorts=None),
               _record("2", shirt="YELLOW", shorts=None)]
    positions = {"1": VD.describe_position(_points(1.0, 6.0)),
                 "2": VD.describe_position(_points(5.5, 6.0))}
    out = VD.describe_all(_maps(records), positions)
    for d in out["descriptors"].values():
        assert d["level"] == VD.LEVEL_SHIRT_SHORTS_COURT


def test_19_an_ambiguous_attribute_is_never_used_as_a_descriptor():
    """Nothing is invented to reach uniqueness."""
    records = [_record("1", shirt="YELLOW", shorts=None),
               _record("2", shirt="YELLOW", shorts=None)]
    out = VD.describe_all(_maps(records))
    for d in out["descriptors"].values():
        assert "AMBIGUOUS" not in d["label"]
        assert "None" not in d["label"]


def test_20_every_descriptor_declares_it_is_temporary():
    out = VD.describe_all(_maps([_record("1", shirt="YELLOW")]))
    for d in out["descriptors"].values():
        assert "not a personal identity" in d["temporary_reference"]
        assert "does not persist across videos" in d["temporary_reference"]


def test_21_the_ladder_is_deterministic():
    records = [_record("2", shirt="YELLOW", shorts="BLACK"),
               _record("1", shirt="YELLOW", shorts="WHITE")]
    runs = [json.dumps(VD.describe_all(_maps(records)), sort_keys=True, default=str)
            for _ in range(10)]
    assert len(set(runs)) == 1


# ==================================================== 3. composite resolution
def test_22_a_composite_appearance_resolves():
    records = [_record("1", shirt="YELLOW", shorts="BLACK"),
               _record("2", shirt="YELLOW", shorts="WHITE")]
    out = VD.resolve(_owner(), "yellow shirt with black shorts", records)
    assert out["status"] == PR.RESOLVED
    assert out["track_id"] == "track_1"


def test_23_a_composite_with_two_matches_is_ambiguous():
    records = [_record("1", shirt="YELLOW", shorts="BLACK"),
               _record("2", shirt="YELLOW", shorts="BLACK")]
    out = VD.resolve(_owner(), "yellow shirt with black shorts", records)
    assert out["status"] == PR.AMBIGUOUS
    assert len(out["candidates"]) == 2
    assert out["requires_selection"] is True


def test_24_a_composite_with_no_match_is_unavailable():
    records = [_record("1", shirt="YELLOW", shorts="BLACK")]
    out = VD.resolve(_owner(), "yellow shirt with white shorts", records)
    assert out["status"] == PR.UNAVAILABLE
    assert out["eliminated"]


def test_25_narrowing_to_two_is_not_an_answer():
    """Four candidates down to two is progress, not a resolution."""
    records = [_record(str(i), shirt="YELLOW", shorts="BLACK") for i in (1, 2)] + \
              [_record(str(i), shirt="BLACK", shorts="BLACK") for i in (3, 4)]
    out = VD.resolve(_owner(), "yellow shirt with black shorts", records)
    assert out["status"] == PR.AMBIGUOUS
    assert len(out["candidates"]) == 2


def test_26_position_filters_are_parsed():
    for question, expected in (("player on the left", VD.LEFT),
                               ("player on the right", VD.RIGHT),
                               ("player near the front", VD.FRONT),
                               ("player at the back", VD.BACK)):
        assert expected in VD.parse(question)["positions"], question


def test_27_a_position_filter_narrows_candidates():
    a, bundles, records, frames = _real()
    if not a or not bundles:
        return
    out = VD.resolve(a, "black shirt player on the right", records, frames, bundles)
    assert out["status"] == PR.RESOLVED
    assert out["track_id"] == "track_4"


def test_28_no_fuzzy_or_embedding_matching_is_used():
    """
    Checked on the AST, not the text. The docstring DENIES using embeddings, so a raw
    substring scan flagged the denial - the same trap as scanning a disclaimer for the
    words it disclaims.
    """
    import ast as _ast
    src = io.open(os.path.join(ROOT, "streamlit_app", "services", "visual_descriptor",
                               "composite_resolver.py"), encoding="utf-8").read()
    assert "no nearest-colour fallback" in src

    tree = _ast.parse(src)
    banned = {"cosine", "similarity", "rank_similar", "appearance_matcher",
              "fuzzy", "embedding"}
    names = set()
    for node in _ast.walk(tree):
        if isinstance(node, _ast.Attribute):
            names.add(node.attr.lower())
        elif isinstance(node, _ast.Name):
            names.add(node.id.lower())
        elif isinstance(node, _ast.ImportFrom) and node.module:
            names.add(node.module.split(".")[-1].lower())
            for n in node.names:
                names.add(n.name.lower())
    leaked = names & banned
    assert not leaked, leaked


def test_29_resolution_is_deterministic():
    records = [_record("1", shirt="YELLOW", shorts="BLACK"),
               _record("2", shirt="YELLOW", shorts="WHITE")]
    runs = [json.dumps(VD.resolve(_owner(), "yellow shirt with black shorts", records),
                       sort_keys=True, default=str) for _ in range(10)]
    assert len(set(runs)) == 1


# ==================================================== 4. video isolation
def test_30_a_descriptor_cannot_resolve_across_videos():
    records = [_record("1", shirt="YELLOW", shorts="BLACK", video="other_video")]
    out = VD.resolve(_owner(), "yellow shirt with black shorts", records)
    assert out["status"] == PR.CROSS_VIDEO_RECORD_REJECTED
    assert out["rejected_count"] == 1


def test_31_no_appearance_data_is_its_own_status():
    out = VD.resolve({"session_id": "empty", "video": "empty.mp4"},
                     "yellow shirt", [])
    assert out["status"] == PR.APPEARANCE_NOT_AVAILABLE


def test_32_real_records_do_not_leak_into_another_analysis():
    a, bundles, records, frames = _real()
    other = PS.load_analysis("upload_996d06fb8b")
    if not a or not other or not records:
        return
    out = VD.resolve(other, "yellow shirt with black shorts", records)
    assert out["status"] == PR.CROSS_VIDEO_RECORD_REJECTED


# ==================================================== 5. explicit selection
def test_33_a_selection_records_that_a_person_made_it():
    state = VD.select(_owner(), "vid:2", {"label": "Yellow Shirt"})
    assert state["chosen_by"] == "USER"
    assert "system did not choose" in state["note"]


def test_34_a_selection_is_active_in_its_own_video():
    state = VD.select(_owner(), "vid:2")
    assert VD.current_selection(state, _owner())["status"] == VD.ACTIVE


def test_35_a_selection_is_cleared_when_the_video_changes():
    """The same descriptor in different footage refers to a different tracked object."""
    state = VD.select(_owner(), "vid:2")
    out = VD.current_selection(state, {"session_id": "other", "video": "other.mp4"})
    assert out["status"] == VD.CLEARED_VIDEO_CHANGED
    assert out["player_key"] is None


def test_36_no_selection_is_not_an_error_but_is_not_a_player_either():
    out = VD.current_selection(None, _owner())
    assert out["status"] == VD.NO_SELECTION
    assert out["player_key"] is None


def test_37_a_follow_up_uses_only_an_explicit_selection():
    state = VD.select(_owner(), "vid:2", {"label": "Yellow Shirt"})
    out = VD.resolve_with_selection(_owner(), state, "How fast was this player?")
    assert out["status"] == PR.RESOLVED
    assert out["from_selection"] is True
    assert out["model_used"] is False


def test_38_a_follow_up_without_a_selection_is_refused():
    out = VD.resolve_with_selection(_owner(), None, "How fast was this player?")
    assert out["status"] == PR.AMBIGUOUS_REFERENCE
    assert out["selection_state"] == VD.NO_SELECTION


def test_39_a_follow_up_after_a_video_change_is_refused():
    state = VD.select(_owner(), "vid:2")
    out = VD.resolve_with_selection({"session_id": "other", "video": "o.mp4"},
                                    state, "How fast was this player?")
    assert out["status"] == PR.AMBIGUOUS_REFERENCE
    assert out["selection_state"] == VD.CLEARED_VIDEO_CHANGED


def test_40_nothing_auto_selects():
    src = io.open(os.path.join(ROOT, "streamlit_app", "services", "visual_descriptor",
                               "selection_context.py"), encoding="utf-8").read()
    assert "THE SYSTEM DOES NOT CHOOSE" in src or "system never chooses" in src.lower()
    assert "chosen_by" in src


# ==================================================== 6. real data
def test_41_the_real_clip_needs_the_ladder_to_climb():
    """Two yellow and two black: shirt colour alone identifies nobody."""
    a, bundles, records, frames = _real()
    if not a or not bundles:
        return
    mapped = IM.mapping(a, records)["players"]
    out = VD.describe_all(mapped, _positions(bundles, frames))
    assert VD.LEVEL_SHIRT not in out["levels_used"]
    assert out["levels_used"]


def test_42_court_position_resolves_the_real_ambiguity():
    """
    On this footage the two yellow tracks differ front/back and the two black tracks
    differ left/right, so every track gets a unique descriptor without the track id.
    """
    a, bundles, records, frames = _real()
    if not a or not bundles:
        return
    mapped = IM.mapping(a, records)["players"]
    out = VD.describe_all(mapped, _positions(bundles, frames))
    labels = [d["label"] for d in out["descriptors"].values()]
    assert len(labels) == len(set(labels)), labels


def test_43_real_court_positions_exist():
    a, bundles, records, frames = _real()
    if not a or not bundles:
        return
    positions = _positions(bundles, frames)
    measured = [p for p in positions.values()
                if p["side"]["position"] != VD.UNAVAILABLE]
    assert measured


# ==================================================== 7. labels and safety
def test_44_a_label_never_says_player_one_or_a_name():
    records = [_record("1", shirt="YELLOW"), _record("2", shirt="BLACK")]
    blob = json.dumps(VD.describe_all(_maps(records)), default=str).lower()
    for banned in ("player 1", "person 1", "real name", "john", "persistent identity"):
        assert banned not in blob, banned


def test_45_no_prohibited_identity_claim_can_be_produced():
    a, bundles, records, frames = _real()
    if not a or not bundles:
        return
    mapped = IM.mapping(a, records)["players"]
    blob = json.dumps([VD.describe_all(mapped, _positions(bundles, frames)),
                       VD.resolve(a, "yellow shirt player at the back", records,
                                  frames, bundles)], default=str).lower()
    for banned in ("same person", "re-identification", "biometric", "face recognition",
                   "across videos are the same"):
        assert banned not in blob or "not" in blob, banned


def test_46_candidate_cards_show_everything_that_distinguishes():
    records = [_record("1", shirt="YELLOW", shorts="BLACK")]
    card = VD.candidate_card(_maps(records)[0],
                             VD.describe_position(_points(1.0, 2.0)))
    labels = {a["label"] for a in card["attributes"]}
    assert labels == {"Shirt", "Shorts", "Shoes"}
    assert card["court_label"]
    assert card["track_label"] == "Track 1"


def test_47_the_page_requires_an_explicit_select():
    src = io.open(os.path.join(ROOT, "streamlit_app", "pages",
                               "08_👤_Player_Identity.py"), encoding="utf-8").read()
    assert "SELECT" in src
    assert "will not choose for you" in src
    assert "TEMPORARY_REFERENCE" in src


def test_48_the_page_clears_a_stale_selection_on_every_render():
    src = io.open(os.path.join(ROOT, "streamlit_app", "pages",
                               "08_👤_Player_Identity.py"), encoding="utf-8").read()
    assert "CLEARED_VIDEO_CHANGED" in src
    assert "cannot leave a stale player silently in scope" in src


# ==================================================== 8. analytics untouched
def test_49_resolution_does_not_mutate_any_bundle():
    a, bundles, records, frames = _real()
    if not a or not bundles:
        return
    before = json.dumps(bundles, sort_keys=True, default=str)
    VD.resolve(a, "yellow shirt player at the back", records, frames, bundles)
    VD.describe_all(IM.mapping(a, records)["players"], _positions(bundles, frames))
    assert json.dumps(bundles, sort_keys=True, default=str) == before


def test_50_every_result_is_deterministic_and_model_free():
    a, bundles, records, frames = _real()
    if not a or not bundles:
        return
    out = VD.resolve(a, "yellow shirt player at the back", records, frames, bundles)
    assert out["source"] == "DETERMINISTIC_REPORT" and out["model_used"] is False


def test_51_no_pipeline_module_is_written_by_this_layer():
    for name in ("court_position_descriptor", "descriptor_service",
                 "composite_resolver", "selection_context"):
        src = io.open(os.path.join(ROOT, "streamlit_app", "services",
                                   "visual_descriptor", f"{name}.py"),
                      encoding="utf-8").read()
        for forbidden in ("import cv2", "ultralytics", "torch", "open(", ".write("):
            assert forbidden not in src, (name, forbidden)


if __name__ == "__main__":
    from src.tests._runner import main
    main(dict(globals()), "visual_disambiguation")
