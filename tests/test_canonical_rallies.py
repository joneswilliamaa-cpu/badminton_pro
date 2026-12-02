"""
One rally record set for every page (defect O18, BADMINTON-PRODUCTION-HARDENING-002, B1).

Unit tests use hand-built result blocks. The page tests render the real dashboard on the
synthetic singles analysis (8 generated rallies, no footage) under a temporary folder.
SYNTHETIC_ONLY: this shows the pages agree with each other, not that the rallies are right
on real play.
"""
from __future__ import annotations

import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import canonical_rally_service as CRS        # noqa: E402

ANALYSIS = {"session_id": "s1"}


def _row(number, start, end, strokes=2):
    sequence = [{"order": i + 1, "frame": int(start * 30) + i, "clock": "0:00.0",
                 "player_id": "PLAYER_0%d" % (i % 2 + 1), "stroke_display": "Clear"}
                for i in range(strokes)]
    return {"rally_ref": "RALLY_%02d" % number, "number": number, "start_seconds": start,
            "end_seconds": end, "duration_seconds": None if end is None else end - start,
            "stroke_count": strokes, "sequence": sequence, "status": "MEASURED"}


def _result(rows, source=CRS.SOURCE_SEGMENTER, available=None, message=None):
    return {"fps": 30.0, "rally": {"available": bool(rows) if available is None else available,
                                   "rallies": rows, "total": len(rows), "source": source,
                                   "source_note": "test", "message": message}}


def _frames(video="vid_a", n=10, first=0):
    return [{"video_id": video, "frame_index": first + i} for i in range(n)]


# ------------------------------------------------------------------ the service
def test_01_available_rallies_become_records_with_every_schema_field():
    canonical = CRS.from_result(_result([_row(1, 1.0, 4.0), _row(2, 6.0, 9.5)]), ANALYSIS)
    assert canonical["status"] == CRS.AVAILABLE and canonical["total"] == 2
    for record in canonical["rallies"]:
        for field in ("rally_id", "analysis_id", "start_frame", "end_frame", "start_timestamp",
                      "end_timestamp", "winner_player_id", "event_ids", "confidence", "status",
                      "provenance"):
            assert field in record, field
        assert record["analysis_id"] == "s1" and record["winner_player_id"] is None
        assert record["provenance"] == CRS.SOURCE_SEGMENTER
    assert canonical["rallies"][0]["start_frame"] == 30
    assert canonical["rallies"][0]["event_ids"] == ["contact_f30", "contact_f31"]


def test_02_the_same_analysis_gives_the_same_rally_ids_and_a_different_one_does_not():
    rows = [_row(1, 1.0, 4.0), _row(2, 6.0, 9.5)]
    first = [r["rally_id"] for r in CRS.from_result(_result(rows), ANALYSIS)["rallies"]]
    again = [r["rally_id"] for r in CRS.from_result(_result(rows), ANALYSIS)["rallies"]]
    other = [r["rally_id"] for r in CRS.from_result(_result(rows),
                                                    {"session_id": "s2"})["rallies"]]
    assert first == again and len(set(first)) == 2
    assert not set(first) & set(other)


def test_03_duplicate_rally_rows_are_published_once():
    canonical = CRS.from_result(_result([_row(1, 1.0, 4.0), _row(1, 1.0, 4.0),
                                         _row(2, 6.0, 9.0)]), ANALYSIS)
    assert canonical["total"] == 2
    assert len({r["rally_id"] for r in canonical["rallies"]}) == 2


def test_04_no_result_is_unavailable_with_no_count_never_zero():
    for result in (None, {}, {"rally": None}, {"rally": {"available": False,
                                                         "rallies": [], "total": 0,
                                                         "source": None}}):
        canonical = CRS.from_result(result, ANALYSIS)
        assert canonical["status"] == CRS.UNAVAILABLE, result
        assert canonical["total"] is None and canonical["rallies"] == []
        assert CRS.count_text(canonical) == "Not available"
        assert CRS.table(canonical=canonical)["total"] is None
        assert CRS.summary(canonical=canonical)["total"] is None


def test_05_a_segmenter_that_ran_and_found_none_is_a_measured_zero():
    canonical = CRS.from_result(_result([], available=False,
                                        message="The segmenter produced no rally."), ANALYSIS)
    assert canonical["status"] == CRS.AVAILABLE and canonical["total"] == 0
    assert CRS.count_text(canonical) == "0"


def test_06_an_unfinished_analysis_is_incomplete_and_shows_no_count():
    for analysis in ({"session_id": "s1", "status": "INCOMPLETE"},
                     {"session_id": "s1", "status": "FAILED"},
                     {"session_id": "s1", "complete": False}):
        canonical = CRS.from_result(_result([_row(1, 1.0, 4.0)]), analysis)
        assert canonical["status"] == CRS.INCOMPLETE and canonical["total"] is None
        assert CRS.count_text(canonical) == "Not available"


def test_07_a_rally_with_no_observed_end_is_kept_uncertain_and_uncounted_for_contacts():
    canonical = CRS.from_result(_result([_row(1, 1.0, 4.0), _row(2, 6.0, None)]), ANALYSIS)
    assert canonical["total"] == 2
    open_rally = canonical["rallies"][1]
    assert open_rally["status"] == CRS.UNCERTAIN and open_rally["event_count"] is None
    summary = CRS.summary(canonical=canonical)
    assert summary["total"] == 2 and summary["measured_durations"] == 1
    assert summary["excluded"] == 1 and "1 rally was excluded" in summary["exclusion_note"]
    assert summary["average_seconds"] is None, "no average is computed"
    detail = CRS.details(None, 2, canonical=canonical)
    assert detail["contact_count"] is None and detail["window_note"]


def test_08_summary_table_and_details_agree_with_the_records():
    canonical = CRS.from_result(_result([_row(1, 1.0, 4.0, 3), _row(2, 6.0, 12.5, 5),
                                         _row(3, 14.0, 15.0, 1)]), ANALYSIS)
    summary, table = CRS.summary(canonical=canonical), CRS.table(canonical=canonical)
    assert summary["total"] == table["total"] == canonical["total"] == 3
    assert [r["rally_id"] for r in summary["rallies"]] == \
        [r["rally_id"] for r in table["rallies"]] == \
        [r["rally_id"] for r in canonical["rallies"]]
    assert summary["longest"]["number"] == 2 and summary["longest_display"] == "6.5 s"
    assert [r["event_count"] for r in table["rallies"]] == [3, 5, 1]
    assert CRS.details(None, 2, canonical=canonical)["contact_count"] == 5
    assert CRS.details(None, 9, canonical=canonical)["available"] is False


def test_09_published_sets_are_found_by_frames_and_kept_apart_by_analysis():
    CRS.invalidate()
    a, b = _frames("vid_a"), _frames("vid_b")
    CRS.publish(a, CRS.from_result(_result([_row(1, 1.0, 4.0)]), {"session_id": "a"}))
    CRS.publish(b, CRS.from_result(_result([_row(1, 1.0, 4.0), _row(2, 5.0, 7.0)]),
                                   {"session_id": "b"}))
    assert CRS.for_frames(_frames("vid_a"))["total"] == 1
    assert CRS.for_frames(_frames("vid_b"))["total"] == 2
    # same video, different span (a different analysis of it) is a different key
    assert CRS.frames_key(_frames("vid_a", 10, 0)) != CRS.frames_key(_frames("vid_a", 10, 300))
    assert CRS.frames_key(_frames("vid_a", 10)) != CRS.frames_key(_frames("vid_a", 11))
    assert CRS.frames_key([{"frame_index": 0}]) is None, "no video id, no key"


def test_10_republishing_replaces_and_invalidate_forgets():
    CRS.invalidate()
    frames = _frames("vid_c")
    CRS.publish(frames, CRS.from_result(_result([_row(1, 1.0, 4.0)]), ANALYSIS))
    CRS.publish(frames, CRS.from_result(_result([_row(1, 1.0, 4.0), _row(2, 5.0, 6.0),
                                                 _row(3, 8.0, 9.0)]), ANALYSIS))
    assert CRS.for_frames(frames)["total"] == 3, "an updated analysis replaces the old set"
    CRS.invalidate(frames)
    fallback = CRS.for_frames(frames)
    assert fallback["source"] == CRS.SOURCE_PIPELINE_ONLY
    assert fallback["total"] is None and fallback["status"] == CRS.UNAVAILABLE


def test_11_unpublished_frames_fall_back_to_the_pipeline_layer_and_never_to_zero():
    CRS.invalidate()
    canonical = CRS.for_frames(_frames("never_published"))
    assert canonical["source"] == CRS.SOURCE_PIPELINE_ONLY and canonical["total"] is None
    from streamlit_app.services import video_analysis_service as VA
    rows = VA.rally_rows(_frames("never_published"))
    assert rows["available"] is False and rows["total"] is None, rows["total"]
    assert VA.match_analytics(_frames("never_published"))["total_rallies"] is None


def test_12_the_old_readers_now_go_through_the_canonical_set():
    CRS.invalidate()
    frames = _frames("vid_d")
    CRS.publish(frames, CRS.from_result(_result([_row(1, 1.0, 4.0), _row(2, 6.0, 9.0)]),
                                        ANALYSIS))
    from streamlit_app.services import video_analysis_service as VA
    assert VA.rally_rows(frames)["total"] == 2
    assert VA.match_analytics(frames)["total_rallies"] == 2
    for name in ("coach_question_router", "match_story"):
        source = open(os.path.join(ROOT, "streamlit_app", "services", name + ".py"),
                      encoding="utf-8").read()
        assert "RLY.summary(" not in source, name
    # coach_intelligence.py and coach_recommendations.py keep the call two existing tests
    # pin (`RLY.summary(`), and since round 003 the owner they ask is the canonical service.
    for name in ("coach_intelligence", "coach_recommendations"):
        source = open(os.path.join(ROOT, "streamlit_app", "services", name + ".py"),
                      encoding="utf-8").read()
        assert "RLY.summary(" in source and "canonical_rally_service as RLY" in source, name
    for name in ("rallies", "shots"):
        source = open(os.path.join(ROOT, "streamlit_app", "dashboard", "views", name + ".py"),
                      encoding="utf-8").read()
        assert "RLY.summary(" not in source and "canonical_rallies(ctx)" in source, name


# ------------------------------------------------------------------ the pages
_STATE = {}


def _setup():
    if _STATE:
        return _STATE
    from evaluation.benchmarks import ai_coach as ACB
    folder = tempfile.mkdtemp(prefix="canonical_rally_")
    analysis, truth, ctx = ACB._setup(folder)
    _STATE.update(analysis=analysis, truth=truth, ctx=ctx)
    return _STATE


def _page(key):
    from evaluation.benchmarks import dashboard_views as DV
    state = _setup()
    rendered = DV._render(key, state["analysis"])
    assert not rendered["exceptions"], rendered["exceptions"]
    return rendered["text"]


def _stated_counts(text):
    """Every rally count a page states, from its cards and sentences."""
    found = set()
    # match-level statements only; a per-player "Rallies" card is a different quantity
    patterns = (r"Total Detected Rallies</div>\s*<div class='v[^']*'>\s*(\d+|Not available)",
                r"Total rallies</div>\s*<div class='v[^']*'>\s*(\d+|Not available)",
                r"(\d+) rallies were segmented", r"Rallies:\s*\**(\d+)")
    for pattern in patterns:
        found.update(re.findall(pattern, text))
    return found


def test_13_every_page_that_states_a_rally_count_states_the_same_one():
    truth = _setup()["truth"]
    expected = str(truth.get("rallies", 8) if isinstance(truth, dict) else 8)
    stated = {}
    for key in ("overview", "shots", "events", "rallies", "performance"):
        counts = _stated_counts(_page(key))
        if counts:
            stated[key] = counts
    assert len(stated) >= 3, "the count must be found on at least three pages: %s" % stated
    for key, counts in stated.items():
        assert counts == {expected}, "%s states %s, expected %s" % (key, counts, expected)


def test_14_no_page_says_no_rally_was_produced_and_none_prints_a_false_zero():
    for key in ("overview", "shots", "events", "rallies", "performance", "story", "coach"):
        text = _page(key)
        assert "did not produce any rally" not in text, key
        assert not re.search(r"Total rallies</div>\s*<div class='v[^']*'>\s*0\b", text), key


def test_15_the_rallies_page_names_its_source_and_lists_every_rally():
    text = _page("rallies")
    assert "Rally source:" in text
    for number in range(1, 9):
        assert "Rally %d" % number in text, number
    assert "R001" in text and "R008" in text, "the table lists the same eight"


def test_16_stored_records_and_page_values_agree():
    state = _setup()
    canonical = CRS.for_frames(state["ctx"]["frames"])
    assert canonical["status"] == CRS.AVAILABLE and canonical["total"] == 8
    assert len({r["rally_id"] for r in canonical["rallies"]}) == 8
    assert canonical["analysis_id"] == state["analysis"]["session_id"]
    from streamlit_app.services import video_analysis_service as VA
    assert VA.rally_rows(state["ctx"]["frames"])["total"] == 8
