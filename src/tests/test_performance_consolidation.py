"""
The consolidated Performance workspace.

THE FAILURES THESE TESTS EXIST TO CATCH

    ZERO STANDING IN FOR ABSENCE. "0 strokes" and "stroke data unavailable" are
    different statements. test_07 and test_08 require every section with no data to
    report `available: False` with a reason, and never a count of none.

    AN INVENTED PERSON. The pipeline resolves a court side or a local track id. test_09
    proves the service passes the caller's label through unchanged and records what that
    label actually is, so no page can upgrade a track into a name.

    VALIDATION METRICS SOLD AS THIS VIDEO'S. 0.844 / 0.688 / 0.800 describe held-out
    footage. test_10 keeps them out of every Performance surface.

    AN INTERPRETATION PRESENTED AS A MEASUREMENT. Counting smashes is measured; calling
    a player aggressive is not. test_11 requires anything that is not a direct count to
    be labelled DERIVED_OBSERVATION and to carry its derivation.

    A RESEARCH SCREEN BACK IN THE SIDEBAR, or a hidden route quietly deleted. test_14
    and test_15 hold both halves.

    DUPLICATION. Performance summarises; the detail pages own the detail. test_13 proves
    it renders no per-event table.
"""
import ast
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from streamlit_app.dashboard import app as APP
from streamlit_app.dashboard.components import navigation as NAV
from streamlit_app.services import performance_summary_service as PF

_PASSED = []
_FAILED = []

VIEW = os.path.join(HERE, "streamlit_app", "dashboard", "views", "performance.py")
SERVICE = os.path.join(HERE, "streamlit_app", "services",
                       "performance_summary_service.py")

VALIDATION_NUMBERS = ("0.844", "0.931", "0.688", "0.800", "0.767")


def check(name):
    def wrap(fn):
        try:
            fn()
            _PASSED.append(name)
        except AssertionError as exc:
            _FAILED.append(f"  FAIL  {name}: {exc}")
        except Exception as exc:                                  # noqa: BLE001
            _FAILED.append(f"  FAIL  {name}: {type(exc).__name__}: {exc}")
        return fn
    return wrap


def _src(path):
    with io.open(path, encoding="utf-8") as handle:
        return handle.read()


def _result(with_strokes=True, with_rallies=True, with_identity=True):
    """A result in the schema `contact_stroke_service` actually emits."""
    events = [
        {"clock": "00:03.2", "frame_id": 96,
         "player_id": "Player 1" if with_identity else None,
         "contact": True, "stroke": "Smash" if with_strokes else "Unknown",
         "stroke_confidence": 0.94 if with_strokes else None,
         "rally_id": "RALLY_01", "timestamp_seconds": 3.2},
        {"clock": "00:04.1", "frame_id": 123,
         "player_id": "Player 2" if with_identity else None,
         "contact": True, "stroke": "Clear" if with_strokes else "Unknown",
         "stroke_confidence": 0.87 if with_strokes else None,
         "rally_id": "RALLY_01", "timestamp_seconds": 4.1},
        {"clock": "00:05.0", "frame_id": 150,
         "player_id": "Player 1" if with_identity else None,
         "contact": True, "stroke": "Unknown", "stroke_confidence": None,
         "rally_id": "RALLY_01", "timestamp_seconds": 5.0},
    ]
    rallies = [{"rally_ref": "RALLY_01", "start_clock": "00:03.2",
                "end_clock": "00:11.4", "start_seconds": 3.2, "end_seconds": 11.4,
                "duration_seconds": 8.25, "stroke_count": 3,
                "sequence": [
                    {"player_id": "Player 1" if with_identity else None,
                     "stroke_display": "Smash" if with_strokes else "Unknown"},
                    {"player_id": "Player 2" if with_identity else None,
                     "stroke_display": "Clear" if with_strokes else "Unknown"}]}]
    return {"events": events, "rallies": rallies if with_rallies else [],
            "video": {"duration_seconds": 60.2, "frames": 1800}}


# ------------------------------------------------------- 1-6 loaded state
@check("test_01_performance_loaded_state_summarises_the_analysis")
def _t01():
    summary = PF.match_summary(_result(), {"frames": 1800})
    assert summary["available"] is True
    assert summary["contacts"] == 3
    assert summary["strokes_named"] == 2
    assert summary["strokes_unknown"] == 1
    assert summary["rallies"] == 1
    assert summary["these_are_this_videos_counts"] is True
    assert summary["event_span_seconds"] == 1.8


@check("test_02_performance_player_summary_counts_per_player")
def _t02():
    block = PF.player_performance(_result())
    assert block["available"] is True
    rows = {row["player"]: row for row in block["players"]}
    assert set(rows) == {"Player 1", "Player 2"}
    assert rows["Player 1"]["contacts"] == 2
    assert rows["Player 1"]["strokes_named"] == 1
    assert rows["Player 1"]["strokes_unknown"] == 1
    assert rows["Player 1"]["rallies"] == 1
    assert rows["Player 2"]["stroke_distribution"] == {"Clear": 1}
    total = sum(row["contacts"] for row in block["players"])
    assert total == 3, "every contact must be attributed exactly once"


@check("test_03_performance_stroke_summary_and_its_filters")
def _t03():
    result = _result()
    block = PF.stroke_summary(result)
    assert block["available"] is True
    assert block["named"] == 2 and block["unknown"] == 1
    names = [row["stroke"] for row in block["rows"]]
    assert "Unknown" not in names, "Unknown is not a stroke class"
    assert sum(row["count"] for row in block["rows"]) == block["named"]
    # a filter narrows, and is display-only
    one = PF.stroke_summary(result, players=["Player 2"])
    assert one["named"] == 1
    assert one["filters_are_display_only"] is True
    assert len(result["events"]) == 3, "filtering mutated the source"


@check("test_04_performance_rally_summary_names_the_measured_subset")
def _t04():
    """
    A rally with no duration cannot join a mean. Naming the measured subset stops the
    average describing a set it did not cover.
    """
    result = _result()
    result["rallies"].append({"rally_ref": "RALLY_02", "duration_seconds": None,
                              "stroke_count": 2, "sequence": []})
    block = PF.rally_performance(result)
    assert block["total"] == 2
    assert block["measured_durations"] == 1
    assert block["mean_duration_seconds"] == 8.25
    assert len(block["rallies"]) == 2, "the unmeasured rally must still be listed"


@check("test_05_performance_timeline_is_built_from_real_events_only")
def _t05():
    block = PF.match_timeline(_result())
    assert block["available"] is True
    seconds = [entry["seconds"] for entry in block["entries"]]
    assert seconds == sorted(seconds), "the timeline is out of order"
    kinds = {entry["kind"] for entry in block["entries"]}
    assert "RALLY_START" in kinds and "RALLY_END" in kinds
    assert "STROKE" in kinds
    # Assert the substance, not the word "source": the message must say each line is a
    # real event and that nothing is written that was not measured.
    promise = block["every_line_has_a_source"].lower()
    assert "no sentence is generated" in promise, promise
    assert ("detected contact" in promise and "classified stroke" in promise), promise
    for entry in block["entries"]:
        assert entry["provenance"] in PF.PROVENANCE, entry


@check("test_06_every_figure_carries_a_provenance")
def _t06():
    result = _result()
    for block in (PF.match_summary(result), PF.stroke_summary(result),
                  PF.rally_performance(result)):
        assert block.get("provenance") in PF.PROVENANCE, block.get("provenance")
    for row in PF.player_performance(result)["players"]:
        assert row["provenance"] in PF.PROVENANCE


# ------------------------------------------------------- 7-8 empty / partial
@check("test_07_performance_empty_state_reports_absence_not_zero")
def _t07():
    for name, block in (("summary", PF.match_summary(None)),
                        ("players", PF.player_performance(None)),
                        ("strokes", PF.stroke_summary(None)),
                        ("rallies", PF.rally_performance(None)),
                        ("timeline", PF.match_timeline(None)),
                        ("insights", PF.insights(None))):
        assert block["available"] is False, name
        assert block.get("reason"), name
        # absence must not be dressed as a measurement of none
        assert "0" not in str(block.get("reason"))[:12], (name, block["reason"])
        blob = json.dumps(block)
        assert '"contacts": 0' not in blob, name
        assert '"rallies": 0' not in blob, name


@check("test_08_performance_partial_data_degrades_section_by_section")
def _t08():
    """No strokes must not blank the contacts, and no rallies must not blank either."""
    no_strokes = _result(with_strokes=False)
    assert PF.match_summary(no_strokes)["available"] is True
    assert PF.match_summary(no_strokes)["contacts"] == 3
    strokes = PF.stroke_summary(no_strokes)
    assert strokes["available"] is False
    assert strokes["contacts_in_selection"] == 3, (
        "the contacts must survive the absence of a classification")
    assert PF.rally_performance(no_strokes)["available"] is True

    no_rallies = _result(with_rallies=False)
    assert PF.rally_performance(no_rallies)["available"] is False
    assert PF.player_performance(no_rallies)["available"] is True
    assert PF.stroke_summary(no_rallies)["available"] is True


# ------------------------------------------------------- 9-11 honesty
@check("test_09_performance_makes_no_identity_claim")
def _t09():
    block = PF.player_performance(_result())
    for row in block["players"]:
        assert "not a person" in row["identity_basis"]
        assert row["player"] in ("Player 1", "Player 2")
    # an unattributed contact is named as such, never given a person
    anonymous = PF.player_performance(_result(with_identity=False))
    names = {row["player"] for row in anonymous["players"]}
    assert names == {"Unattributed"}, names
    code = _src(VIEW) + _src(SERVICE)
    for invented in ('"Player A"', '"Player B"', '"Jones"'):
        assert invented not in code, invented


@check("test_10_no_validation_metric_appears_on_performance")
def _t10():
    blob = json.dumps({
        "summary": PF.match_summary(_result()),
        "players": PF.player_performance(_result()),
        "strokes": PF.stroke_summary(_result()),
        "rallies": PF.rally_performance(_result()),
        "insights": PF.insights(_result()),
    })
    for number in VALIDATION_NUMBERS:
        assert number not in blob, number
    code = _src(VIEW) + _src(SERVICE)
    for number in VALIDATION_NUMBERS:
        assert number not in code, number


@check("test_11_a_derived_reading_is_labelled_and_carries_its_derivation")
def _t11():
    block = PF.insights(_result())
    assert block["available"] is True
    assert block["measurements"] >= 1 and block["derived"] >= 1
    for row in block["rows"]:
        assert row["kind"] in ("MEASUREMENT", "DERIVED_OBSERVATION")
        if row["kind"] == "DERIVED_OBSERVATION":
            assert row["derivation"], row
            assert row["provenance"] == PF.DERIVED
    # nothing may characterise a player
    text = " ".join(row["text"] for row in block["rows"]).lower()
    for judgement in ("aggressive", "defensive style", "weak", "strong player",
                      "better than", "should"):
        assert judgement not in text, judgement
    assert "does not" in block["describes_not_judges"].lower()


# ------------------------------------------------------- 12-13 consolidation
@check("test_12_performance_consolidates_the_four_retired_pages")
def _t12():
    """
    All seven sections are still present.

    "Player performance" is no longer a literal in the view: the heading is chosen by
    match format, because that section is per-PERSON on singles and per-COURT-HALF on
    doubles. It is asserted through the format service instead, in both directions, so
    the singles wording is still required to reach the page.
    """
    code = _src(VIEW)
    for section in ("Match summary", "Stroke analysis", "Rally performance",
                    "Player journey", "Match timeline", "Insights"):
        assert section in code, section
    assert 'fmt["section_title"]' in code, (
        "the per-player heading must come from the match format")
    from streamlit_app.services import match_format_service as MF
    singles = MF.format_of({"discipline": {"state": "SINGLES"}})
    doubles = MF.format_of({"discipline": {"state": "DOUBLES"}})
    assert singles["section_title"] == "Player performance", singles["section_title"]
    assert doubles["section_title"] == "Doubles court-half performance", doubles
    # the movement pillar the old Analytics and old Performance both used
    assert "movement_analysis" in code


@check("test_13_performance_summarises_rather_than_duplicating_the_detail_pages")
def _t13():
    """
    Performance must not become a fourth copy of the event table. It shows counts and
    distributions; per-event inspection stays on Contact & Stroke.
    """
    code = _src(VIEW)
    for column in ('"Frame"', '"Contact conf."', '"Stroke conf."'):
        assert column not in code, ("Performance is rendering the per-event table",
                                    column)
    # Every summary section must name the page that owns its detail. Checking only one
    # pointer let the Rallies pointer be deleted without any test noticing, which is
    # exactly how a summary page drifts into becoming a duplicate.
    assert "Contact & Stroke page" in code, "no pointer to the event detail page"
    assert "Rallies page" in code, "no pointer to the rally detail page"
    assert "re-segments a rally" in code, (
        "the page must state that it runs no rally algorithm of its own")


# ------------------------------------------------------- 14-16 navigation
@check("test_14_no_duplicate_navigation_and_no_retired_page_returns")
def _t14():
    visible = [(s["icon"], s["label"]) for s in NAV.PRODUCTION_SECTIONS]
    assert visible == [
        ("🏠", "Overview"), ("🎥", "Video Analysis"), ("🎯", "Contact & Stroke"),
        ("🏸", "Rallies"), ("👤", "Players"), ("📊", "Performance"),
        ("📄", "Reports"), ("🤖", "AI Coach"), ("⚖️", "Compare"),
    ], visible
    labels = [label for _icon, label in visible]
    assert len(labels) == len(set(labels)), "a section appears twice"
    for retired in ("Taxonomy", "Training", "Classifier", "Analyst", "Journey",
                    "Match Story", "Analytics"):
        assert retired not in labels, retired


@check("test_15_every_hidden_route_still_resolves")
def _t15():
    for key in ("strokes", "training", "stroke_classification", "stroke_analyst",
                "journey", "story", "analytics"):
        assert key in NAV.HIDDEN_KEYS, key
        assert key in APP.VIEWS, key
        assert callable(APP.VIEWS[key]), key


@check("test_16_the_performance_view_computes_nothing_and_runs_no_model")
def _t16():
    tree = ast.parse(_src(VIEW))
    banned = {"load_state_dict", "state_dict", "forward", "fit", "train", "analyse",
              "load_models"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            name = (func.attr if isinstance(func, ast.Attribute)
                    else getattr(func, "id", None))
            assert name not in banned, name
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            assert getattr(node, "module", "") != "torch"
    # it reuses the shared cached accessor rather than re-analysing
    assert "result_for" in _src(VIEW)


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    print("NOTE: this runner has no skip state; a skipped count cannot be measured.")
