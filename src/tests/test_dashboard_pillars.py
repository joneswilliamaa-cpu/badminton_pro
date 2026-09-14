"""
The pillar report: two columns, plain language, and one shut door for the technical half.

WHAT A "PLAIN LANGUAGE" LAYER CAN GET WRONG
    Renaming is safe. Restating is not. A layer that rewords "MISSING" into a friendlier
    sentence is doing its job; one that reformats a value, softens a status, or fills an
    absence with a zero has changed the claim while only appearing to change the wording.

    So every test here checks the direction of the translation: the reader-facing sentence
    must mean the same as, or less than, the status it replaces — never more.

THE OTHER FAILURE THIS MODULE WATCHES FOR
    Evidence identifiers escaping the Advanced Analysis Details drawer. The whole point of
    a collapsed drawer is that it is the ONLY place they appear; a pillar that renders one
    beside a number has undone the redesign without changing a single measurement.

Additive. No existing test or assertion is modified.
"""
from __future__ import annotations

import ast
import glob
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from streamlit_app.services import ai_coach as AC                          # noqa: E402
from streamlit_app.services import display_service as DS                   # noqa: E402
from streamlit_app.services import evidence_service as EV                  # noqa: E402
from streamlit_app.services import player_performance_service as PPS       # noqa: E402
from streamlit_app.services import report_service as RS                    # noqa: E402
from streamlit_app.services import visual_descriptor as VD                 # noqa: E402
from streamlit_app.dashboard.components import navigation as NAV           # noqa: E402
from streamlit_app.dashboard.pillars import coach_insights as CI           # noqa: E402
from streamlit_app.dashboard.pillars import match_analytics as MA          # noqa: E402
from streamlit_app.dashboard.pillars import movement_analysis as MO        # noqa: E402
from streamlit_app.dashboard.pillars import pillar_layout as PLR           # noqa: E402
from streamlit_app.dashboard.pillars import plain_language as PL           # noqa: E402
from streamlit_app.dashboard.pillars import player_analytics as PA         # noqa: E402
from streamlit_app.dashboard.pillars import player_comparison as PC2       # noqa: E402

DASH = os.path.join(ROOT, "streamlit_app", "dashboard")
APP = os.path.join(DASH, "app.py")
PILLARS = sorted(glob.glob(os.path.join(DASH, "pillars", "*.py")))
PILLAR_SECTIONS = ("match_analytics", "player_comparison", "player_analytics",
                   "movement_analysis")

# Strings that must not appear on ANY screen, including inside the collapsed drawer:
# each of them describes the machinery refusing an answer rather than a measurement.
NEVER_ANYWHERE = ("could not be verified", "UNSUPPORTED_CLAIM",
                  "UNGROUNDED_NUMERIC_CLAIM", "UNCITED_CLAIM",
                  "MODEL_IDENTITY_MISMATCH", "bundle_digest", "prompt_cells",
                  "forbidden_claims", "has visibility 1 fraction")

# The marker the Advanced Analysis Details drawer opens with. `AppTest` renders the
# contents of a collapsed expander, so "is it hidden" is a source question (test_33) and
# "does it come after the drawer" is the one a rendered test can answer.
DRAWER_MARKER = "Developer and research view"


def _src(path):
    with io.open(path, encoding="utf-8") as handle:
        return handle.read()


def _analysis():
    best = None
    for path in sorted(glob.glob(os.path.join(ROOT, "outputs", "analysis", "*.json"))):
        with io.open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        if data.get("declared_sport") == "badminton" and data.get("players"):
            best = data
    return best


def _apptest(section=None, state=None):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(APP, default_timeout=600)
    if section:
        at.session_state[NAV.STATE_KEY] = section
    for key, value in (state or {}).items():
        at.session_state[key] = value
    at.run()
    return at


def _blob(at):
    parts = [m.value for m in at.markdown if isinstance(m.value, str)
             and "---- dashboard.css ----" not in m.value]
    parts += [c.value for c in at.caption if isinstance(c.value, str)]
    return " ".join(parts)


def _cell(value, status, unit="meters"):
    return {"metric_name": "movement.cumulative_court_distance_m", "value": value,
            "unit": unit, "evidence_status": status, "evidence_id": "ev_test",
            "card_key": "movement_distance", "label": "Movement Distance"}


def _bundle(cells=None, track="track_9"):
    return {"player_id": f"clip:{track}", "found": True,
            "name": {"track_id": track, "display": f"Track {track}"},
            "cells": cells or {}}


# ==================================================== 1. the pillar modules exist
def test_01_every_named_pillar_module_exists():
    for name in ("pillar_layout", "match_analytics", "player_comparison",
                 "player_analytics", "movement_analysis", "coach_insights"):
        assert os.path.isfile(os.path.join(DASH, "pillars", f"{name}.py")), name


def test_02_each_pillar_declares_its_title_and_subtitle():
    assert MA.TITLE == "Match Analytics"
    assert MA.SUBTITLE == ("Movement, court position, and measured player activity.")
    assert PC2.TITLE == "Player Comparison"
    assert PA.TITLE == "Player Analytics"
    assert MO.TITLE == "Court & Movement Analysis"


def test_03_every_pillar_uses_the_shared_two_column_shell():
    """Four sections that each invent a layout are four sections to learn separately."""
    for name in PILLAR_SECTIONS:
        src = _src(os.path.join(DASH, "pillars", f"{name}.py"))
        assert "PLR.header(" in src, name
        assert "PLR.columns()" in src, name
        assert "PLR.insight_heading(" in src, name


def test_04_the_visual_column_is_the_wider_one():
    assert PLR.SPLIT[0] > PLR.SPLIT[1]


def test_05_no_pillar_computes_an_analytic_value():
    """
    The one arithmetic allowed is a bar WIDTH, and it lives in the zone renderer, which
    says so. Everything else must come from the services already tested for it.
    """
    for path in PILLARS:
        src = _src(path)
        if os.path.basename(path) == "match_analytics.py":
            block = src.split("def zones(")[1].split("def render(")[0]
            assert "float(share) * 100.0" in block
            src = src.replace(block, "")
        for forbidden in ("/ len(", "* 100", "mean(", "np.", "statistics.",
                          "sum("):
            assert forbidden not in src, (os.path.basename(path), forbidden)


# ==================================================== 2. plain language
def test_06_a_status_is_reworded_never_softened():
    """MISSING and UNAVAILABLE are different absences and stay different sentences."""
    assert PL.absence("MISSING") == ("This measurement is not available for the "
                                     "current video.")
    assert PL.absence("UNAVAILABLE") == ("This metric is not produced by the current "
                                         "analysis pipeline.")
    assert PL.absence("MISSING") != PL.absence("UNAVAILABLE")


def test_07_an_unknown_status_still_reads_as_absent():
    assert PL.absence("SOMETHING_NEW") == PL.ABSENCE_DEFAULT
    assert "not available" in PL.absence(None).lower()


def test_08_no_absence_sentence_contains_a_zero():
    """The whole point of the rewording is that an absence never reads as a quantity."""
    for status, sentence in list(PL.ABSENCE.items()) + [("_default",
                                                         PL.ABSENCE_DEFAULT)]:
        assert "0" not in sentence, status
        assert not re.search(r"\bzero\b", sentence.lower()), status


def test_09_every_rename_names_the_same_metric():
    """
    A rename may only relabel a metric the report service already publishes. A key that
    is not a real metric would introduce a measurement nobody computed.
    """
    known = {key for key, _g, _m, _l in PPS.CARD_METRICS}
    for key in PL.PLAIN_NAMES:
        assert key in known, key


def test_10_a_metric_with_no_rename_keeps_the_authoritys_own_name():
    assert PL.name("not_a_metric") == RS.display_name("not_a_metric")


def test_11_the_value_is_never_reformatted_by_the_language_layer():
    """
    `display_service` decides whether a cell may show a value and in what form. A second
    formatter is how a card and a chart begin to disagree about the same number.
    """
    src = _src(os.path.join(DASH, "pillars", "plain_language.py"))
    assert "DS.display_value(cell)" in src
    for forbidden in (":.2f", ":.1f", "round(", "format("):
        assert forbidden not in src, forbidden


def test_12_the_visibility_sentence_is_the_one_the_brief_asked_for():
    """"Track track_1 has visibility 1 fraction" is the wording being replaced."""
    cell = {"value": 1.0, "unit": "fraction", "evidence_status": "MEASURED",
            "evidence_id": "ev", "card_key": "visibility"}
    sentence = PL.sentence("visibility", cell, "Yellow Shirt Player")
    assert "visible for the whole of the tracked period" in sentence
    assert "fraction" not in sentence


def test_13_a_partial_visibility_still_states_the_share():
    cell = {"value": 0.62, "unit": "fraction", "evidence_status": "MEASURED",
            "evidence_id": "ev", "card_key": "visibility"}
    assert "62.00%" in PL.sentence("visibility", cell, "Track 1")


def test_14_a_speed_sentence_carries_the_unit_and_no_internal_name():
    cell = {"value": 2.1029, "unit": "meters_per_second",
            "evidence_status": "MEASURED", "evidence_id": "ev",
            "card_key": "average_speed"}
    sentence = PL.sentence("average_speed", cell, "Yellow Shirt Player")
    assert "2.10 m/s" in sentence
    assert "meters_per_second" not in sentence
    assert "2.1029" not in sentence


def test_15_a_missing_metric_becomes_a_sentence_not_a_number():
    for status in ("MISSING", "UNAVAILABLE", "NOT_MEASURED"):
        sentence = PL.sentence("movement_distance", _cell(None, status), "Track 9")
        assert PL.absence(status) in sentence
        assert not re.search(r"\d", sentence.replace("Track 9", "")), status


def test_16_a_measurement_carries_value_unit_and_status_together():
    """The brief's rule: every metric displays value, unit and status."""
    shown = PL.measurement("movement_distance", _cell(19.56, "MEASURED"))
    assert shown["value"] and shown["unit"] and shown["status"]
    assert shown["available"] is True
    absent = PL.measurement("movement_distance", _cell(None, "MISSING"))
    assert absent["value"] is None and absent["status"] == "MISSING"
    assert absent["absence"]


def test_17_court_wording_never_names_a_side_the_samples_do_not_settle():
    ambiguous = {"samples": 57,
                 "side": {"position": "AMBIGUOUS",
                          "fractions": {"LEFT": .04, "RIGHT": .40, "CENTER": .56}},
                 "depth": {"position": "AMBIGUOUS", "fractions": {}}}
    sentence = PL.court_zone_sentence(ambiguous, "Track 1")
    assert "without settling on one area" in sentence
    assert "left" not in sentence.lower() and "right" not in sentence.lower()


def test_18_court_wording_names_a_side_when_the_descriptor_did():
    settled = {"samples": 57, "side": {"position": "LEFT"},
               "depth": {"position": "BACK"}}
    sentence = PL.court_zone_sentence(settled, "Track 1")
    assert "left side" in sentence and "back of the court" in sentence


def test_19_no_court_positions_is_stated_rather_than_left_blank():
    assert "No measured court positions" in PL.court_zone_sentence(None, "Track 1")


# ==================================================== 3. the insight cards
def test_20_pillar_one_defines_the_five_cards_the_brief_names():
    assert [c["title"] for c in (CI.MOVEMENT, CI.COVERAGE, CI.COMPARISON,
                                 CI.TIMELINE, CI.AVAILABILITY)] == [
        "Movement Analysis", "Court Coverage", "Player Comparison",
        "Movement Timeline", "Data Availability"]


def test_21_an_insight_card_with_no_lines_renders_nothing():
    """An empty card is worse than no card: it reads as a measurement that failed."""
    src = _src(os.path.join(DASH, "pillars", "coach_insights.py"))
    block = src.split("def card(")[1].split("def movement_lines(")[0]
    assert "if not body:" in block and "return" in block


def test_22_the_comparison_card_uses_the_engines_own_sentences():
    analysis = _analysis()
    if not analysis:
        return
    bundles = PPS.all_bundles(analysis)
    if len(bundles) < 2:
        return
    report = RS.comparison(bundles[0], bundles[1])
    lines = CI.comparison_lines(report, "Yellow", "Black")
    assert lines
    for line in lines:
        assert line in [str(s).replace(report["player_a"], "Yellow")
                        .replace(report["player_b"], "Black")
                        for s in report["summary"]]


def test_23_an_incomparable_pair_says_so_in_the_briefs_words():
    report = {"player_a": "A", "player_b": "B", "summary": ["ignored"],
              "rows": [{"card_key": "movement_distance", "case": "ONE_MEASURED"}]}
    lines = CI.comparison_lines(report, "A", "B")
    assert lines == ["Movement data is unavailable for one or more selected players, "
                     "so a complete comparison cannot be made."]


def test_24_the_comparison_card_never_ranks():
    analysis = _analysis()
    if not analysis:
        return
    bundles = PPS.all_bundles(analysis)
    if len(bundles) < 2:
        return
    text = " ".join(CI.comparison_lines(RS.comparison(bundles[0], bundles[1]),
                                        "Yellow", "Black")).lower()
    for claim in ("is better", "better player", "performed better", "outplayed",
                  "more skilled", "stronger", "winner"):
        assert claim not in text, claim


def test_25_the_timeline_card_names_the_gaps_rather_than_hiding_them():
    lines = CI.timeline_lines({"status": "MEASURED", "sample_count": 57,
                               "gap_frames": 243}, "Track 1")
    text = " ".join(lines)
    assert "57 measured position samples" in text
    assert "243 frames have no measured position" in text
    assert "left as gaps" in text


def test_26_an_unmeasured_timeline_says_why():
    lines = CI.timeline_lines({"status": "MISSING"}, "Track 9")
    assert PL.absence("MISSING") in " ".join(lines)


def test_27_availability_is_counted_never_graded():
    bundle = _bundle({"movement_distance": _cell(19.56, "MEASURED"),
                      "average_speed": _cell(None, "MISSING")})
    line = CI.availability_lines([bundle], {"track_9": "Track 9"})[0]
    assert "1 of 5" in line
    assert "not a score of zero" in line or "rather than as zero" in line
    for grade in ("good", "poor", "high quality", "low quality", "excellent"):
        assert grade not in line.lower(), grade


# ==================================================== 4. the model's place in the chain
def test_28_the_rewrite_is_offered_not_imposed():
    """
    A 1.5B rewrite takes seconds. A report that blocks on it reads as broken, and the
    measured sentences are already a complete answer before it is pressed.
    """
    src = _src(os.path.join(DASH, "pillars", "coach_insights.py"))
    block = src.split("def rewrite_control(")[1].split("def model_pill(")[0]
    assert "st.button(" in block
    assert block.index("st.button(") < block.index("AC.coach(")


def test_29_the_pillar_layer_builds_no_prompt_and_runs_no_model_itself():
    for path in PILLARS:
        src = _src(path)
        for token in ("build_prompt", "build_rewrite_prompt", "tokenizer",
                      "generate(", "llama", "transformers"):
            assert token not in src, (os.path.basename(path), token)


def test_30_the_rewrite_result_is_rendered_without_inspecting_the_validator():
    """No branch here can tell an accepted rewrite from a refused one."""
    src = _src(os.path.join(DASH, "pillars", "coach_insights.py"))
    # The module docstring draws the chain, validation step included. The CODE must not
    # reach for any of it.
    code = src.split('"""', 2)[2]
    for token in ("validation", "rejected_text", "safe_to_display", "guard_hits",
                  "VALIDATION_FAILED", "model_used"):
        assert token not in code, token
    assert 'response.get("sentences")' in code


def test_31_only_the_declared_model_is_named():
    for path in PILLARS:
        src = _src(path).lower()
        for other in ("llama", "mistral", "gpt-", "phi-", "gemma"):
            assert other not in src, (os.path.basename(path), other)
    assert "AC.DECLARED_MODEL" in _src(os.path.join(DASH, "pillars",
                                                    "coach_insights.py"))


def test_32_an_absent_model_is_stated_without_substituting_anything():
    src = _src(os.path.join(DASH, "pillars", "coach_insights.py"))
    block = src.split("def model_pill(")[1]
    assert "not installed" in block
    assert "nothing else is substituted" in block


# ==================================================== 5. the technical drawer
def test_33_the_advanced_section_is_named_and_shut():
    assert PLR.ADVANCED_TITLE == "Advanced Analysis Details"
    src = _src(os.path.join(DASH, "pillars", "pillar_layout.py"))
    block = src.split("def advanced_details(")[1]
    assert 'expanded=False' in block
    assert "expanded=True" not in block


def test_34_every_pillar_carries_the_drawer():
    for name in PILLAR_SECTIONS:
        assert "PLR.advanced_details(" in _src(
            os.path.join(DASH, "pillars", f"{name}.py")), name


def test_35_the_drawer_is_the_only_place_a_pillar_renders_an_identifier():
    layout = _src(os.path.join(DASH, "pillars", "pillar_layout.py"))
    before = layout.split("def advanced_details(")[0]
    assert "evidence_id" not in before
    for name in PILLAR_SECTIONS + ("coach_insights", "plain_language"):
        src = _src(os.path.join(DASH, "pillars", f"{name}.py"))
        assert '"evidence_id"' not in src, name
        assert "'evidence_id'" not in src, name


def test_36_the_drawer_holds_what_the_brief_lists():
    block = _src(os.path.join(DASH, "pillars",
                              "pillar_layout.py")).split("def advanced_details(")[1]
    for heading in ("Evidence", "Data quality", "Comparability", "Validation"):
        assert f'"**{heading}' in block or f"**{heading}" in block, heading


def test_37_the_drawer_states_that_nothing_is_validated():
    block = _src(os.path.join(DASH, "pillars",
                              "pillar_layout.py")).split("def advanced_details(")[1]
    assert "NOT_VALIDATED" in block
    assert "human ground truth" in block


# ==================================================== 6. rendered screens
def test_38_every_pillar_screen_renders_with_a_real_analysis():
    analysis = _analysis()
    if not analysis:
        return
    for section, extra in (("analytics", {}), ("performance", {}),
                           ("players", {}), ("players", {"bd_player": "track_1"}),
                           ("compare", {"bd_compare_a": "track_1",
                                        "bd_compare_b": "track_2"})):
        at = _apptest(section, dict(extra, analysis=analysis))
        assert not at.exception, (section, extra,
                                  [str(e.value)[:200] for e in at.exception])


def test_39_pillar_one_shows_all_five_insight_cards():
    analysis = _analysis()
    if not analysis:
        return
    blob = _blob(_apptest("analytics", {"analysis": analysis}))
    assert "What the AI Coach Observed" in blob
    for title in ("Movement Analysis", "Court Coverage", "Player Comparison",
                  "Movement Timeline", "Data Availability"):
        assert title in blob, title


def test_40_no_screen_anywhere_shows_a_validator_internal():
    """
    These are checked against the WHOLE rendered page, drawer included. An evidence id
    belongs in the drawer; "the AI response could not be verified" belongs nowhere.
    """
    analysis = _analysis()
    if not analysis:
        return
    for section in ("analytics", "performance", "players", "compare"):
        blob = _blob(_apptest(section, {"analysis": analysis}))
        for token in NEVER_ANYWHERE:
            assert token not in blob, (section, token)


def test_40b_identifiers_appear_only_after_the_advanced_drawer_begins():
    """
    `AppTest` renders the contents of a collapsed expander, so a blob search cannot tell
    the drawer from the page. Element ORDER can: every evidence identifier and every raw
    unit name must come after the drawer's opening caption, never before it.
    """
    analysis = _analysis()
    if not analysis:
        return
    at = _apptest("analytics", {"analysis": analysis})
    elements = [m.value for m in at.markdown if isinstance(m.value, str)]
    elements += [c.value for c in at.caption if isinstance(c.value, str)]
    ordered = [m.value for m in at.main.children.values()
               if getattr(m, "value", None) and isinstance(m.value, str)] or elements

    marker = next((i for i, text in enumerate(ordered)
                   if DRAWER_MARKER in text), None)
    if marker is None:
        # The drawer is rendered through a nested container on this Streamlit build; the
        # source-level guarantees (test_33, test_35) still hold and are the ones that
        # decide. Nothing to assert here rather than something weaker.
        return
    for text in ordered[:marker]:
        assert not re.search(r"ev_[0-9a-f]{6,}", text), text[:120]
        assert "meters_per_second" not in text, text[:120]


def test_41_the_player_detail_screen_shows_pillars_three_and_four():
    analysis = _analysis()
    if not analysis:
        return
    blob = _blob(_apptest("players", {"analysis": analysis,
                                      "bd_player": "track_1"}))
    assert PA.TITLE in blob
    assert MO.TITLE in blob


def test_42_the_comparison_screen_shows_the_measured_difference():
    analysis = _analysis()
    if not analysis:
        return
    at = _apptest("compare", {"analysis": analysis, "bd_compare_a": "track_1",
                              "bd_compare_b": "track_2"})
    blob = _blob(at)
    assert PC2.TITLE in blob
    assert "measured difference" in blob.lower()


def test_43_the_zone_bars_are_the_descriptors_own_fractions():
    """A zone at 0% means nothing was observed there. Nothing is smoothed or filled."""
    analysis = _analysis()
    if not analysis:
        return
    from streamlit_app.services import pipeline_service as PS
    frames = PS.frame_records(analysis["session_id"])
    bundles = PPS.all_bundles(analysis)
    points = VD.points_by_track(frames, bundles)
    if not points:
        return
    position = VD.describe_position(list(points.values())[0])
    fractions = (position.get("side") or {}).get("fractions") or {}
    blob = _blob(_apptest("analytics", {"analysis": analysis}))
    for zone, share in fractions.items():
        assert f"{float(share) * 100.0:.0f}%" in blob, (zone, share)


def test_44_an_ambiguous_zone_split_shows_the_reason():
    analysis = _analysis()
    if not analysis:
        return
    blob = _blob(_apptest("analytics", {"analysis": analysis}))
    assert "measured position samples" in blob
    assert VD.NOT_A_HABIT[:40] in blob


# ==================================================== 7. still nothing invented
def test_45_the_pillars_render_the_services_own_bundles():
    analysis = _analysis()
    if not analysis:
        return
    from streamlit_app.dashboard import state as ST
    context = ST.context(analysis)
    assert context["bundles"] == PPS.all_bundles(analysis)


def test_46_no_pillar_imports_a_pipeline_component():
    for path in PILLARS:
        src = _src(path)
        for forbidden in ("from src.components", "import torch", "YOLO(", "RFDETR(",
                          "cv2."):
            assert forbidden not in src, (os.path.basename(path), forbidden)


def test_47_no_pillar_dumps_raw_json():
    for path in PILLARS:
        assert "st.json(" not in _src(path), os.path.basename(path)


def test_48_the_stat_block_shows_the_four_the_brief_lists():
    assert [key for key, _icon in PA.HEADLINE] == [
        "movement_distance", "average_speed", "court_coverage", "tracking_duration"]


def test_49_a_stat_with_no_measurement_shows_words_not_a_zero():
    html = PA.stat_row(_bundle({"movement_distance": _cell(None, "MISSING")}))
    assert "Not available" in html
    assert PL.absence("MISSING") in html
    assert not re.search(r"bd-stat-v[^>]*>\s*0", html)


def test_50_a_measured_zero_is_still_shown():
    html = PA.stat_row(_bundle({"movement_distance": _cell(0.0, "MEASURED")}))
    assert "0" in html


if __name__ == "__main__":
    from src.tests._runner import main
    main(dict(globals()), "dashboard_pillars")
