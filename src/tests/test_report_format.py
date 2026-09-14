"""
Report format: readable output that cannot rank, cannot zero, and cannot invent.

WHAT THIS MODULE DEFENDS
    Making a report readable means deciding what to say when a measurement is absent, and
    every friendly phrasing is a chance to imply something the evidence does not support.
    "Not available" must never quietly become 0; "more available measurements" must never
    quietly become "better".

    The deterministic comparison is the centre of it. It is templated from cells, so
    every sentence is a restatement of a measurement - not because the template is
    trusted, but because it has no way to express a claim that is not one.

Additive. No existing test or assertion is modified.
"""
from __future__ import annotations

import glob
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from streamlit_app.services import display_service as DS                    # noqa: E402
from streamlit_app.services import evidence_service as EV                   # noqa: E402
from streamlit_app.services import identity_service as IDS                  # noqa: E402
from streamlit_app.services import llm_service as LS                        # noqa: E402
from streamlit_app.services import match_analytics_service as MAS           # noqa: E402
from streamlit_app.services import narration_service as NS                  # noqa: E402
from streamlit_app.services import pipeline_service as PS                   # noqa: E402
from streamlit_app.services import player_performance_service as PPS        # noqa: E402
from streamlit_app.services import report_service as RS                     # noqa: E402

PAGES = os.path.join(ROOT, "streamlit_app", "pages")
UI = os.path.join(ROOT, "streamlit_app", "ui")

# Words the report may never use about a player.
BANNED = ("better", "worse", "best", "worst", "stronger", "weaker", "faster", "slower",
          "excellent", "impressive", "skilled", "dominant", "consistent", "tactical",
          "fatigue", "superior", "winner")


def _src(path):
    with io.open(path, encoding="utf-8") as f:
        return f.read()


def _analysis():
    best = None
    for f in sorted(glob.glob(os.path.join(ROOT, "outputs", "analysis", "*.json"))):
        with io.open(f, encoding="utf-8") as fh:
            d = json.load(fh)
        if d.get("declared_sport") == "badminton" and d.get("players"):
            best = d
    return best


def _bundles():
    a = _analysis()
    if not a:
        return None, []
    return a, PPS.all_bundles(a, IDS.identity_records(a))


def _cell(value, status="MEASURED", unit="meters", key="movement_distance"):
    return {"card_key": key, "metric_name": key, "label": "Movement Distance",
            "value": value, "unit": unit, "evidence_status": status,
            "evidence_id": "ev_x", "provenance": {"validated": False}}


def _bundle(name, **cells):
    return {"player_id": f"clip:{name}", "name": {"display": f"Track {name}",
                                                  "track_id": name},
            "cells": cells}


# ==================================================== 1. absence never becomes zero
def test_01_an_unavailable_metric_reads_not_available():
    r = RS.readable(_cell(None, "UNAVAILABLE"))
    assert r["text"] == "Not available"
    assert r["available"] is False
    assert r["value"] is None


def test_02_a_missing_metric_reads_not_available_with_its_own_reason():
    miss = RS.readable(_cell(None, "MISSING"))
    unav = RS.readable(_cell(None, "UNAVAILABLE"))
    assert miss["text"] == unav["text"] == "Not available"
    assert miss["why"] != unav["why"]
    assert "this track" in miss["why"]


def test_03_no_status_ever_renders_as_a_number():
    for status in ("MISSING", "UNAVAILABLE", "NOT_MEASURED", "NOT_VALIDATED",
                   "AMBIGUOUS", "REJECTED"):
        r = RS.readable(_cell(None, status))
        assert r["text"] == "Not available"
        assert r["text"] not in ("0", "0.0", "0 m", "-", "")


def test_04_the_underlying_status_is_preserved_not_relabelled():
    """Friendly wording is a display choice. The vocabulary is untouched underneath."""
    for status in ("MISSING", "UNAVAILABLE", "NOT_VALIDATED"):
        assert RS.readable(_cell(None, status))["status"] == status


def test_05_a_measured_value_keeps_its_number_and_unit():
    r = RS.readable(_cell(7.2426, "MEASURED"))
    assert r["available"] and r["text"] == "7.24 m"
    assert r["value"] == 7.2426


# ==================================================== 2. tracking quality label
def test_06_tracking_quality_is_derived_and_says_so():
    b = _bundle("1", detection_availability=_cell(0.95, "MEASURED", "fraction",
                                                  "detection_availability"))
    q = RS.tracking_quality(b)
    assert q["label"] == "Good"
    assert q["derived_from"] == "detection_availability"
    assert "not how the player played" in q["rule"]


def test_07_tracking_quality_describes_the_data_never_the_player():
    """"Limited" is a fact about the tracker. Applied to a person it would be a verdict."""
    assert "describes how completely the tracker followed the player" in RS.QUALITY_RULE
    for label in ("Good", "Partial", "Limited"):
        assert label.lower() not in BANNED


def test_08_quality_thresholds_are_fixed_and_ordered():
    def label(frac):
        return RS.tracking_quality(_bundle(
            "x", detection_availability=_cell(frac, "MEASURED", "fraction",
                                              "detection_availability")))["label"]
    assert label(0.95) == "Good"
    assert label(0.60) == "Partial"
    assert label(0.20) == "Limited"


def test_09_quality_is_not_available_without_the_measurement():
    q = RS.tracking_quality(_bundle("1"))
    assert q["available"] is False and q["label"] == "Not available"


# ==================================================== 3. the comparison
def test_10_the_comparison_never_uses_a_ranking_word():
    a, bundles = _bundles()
    if not a or len(bundles) < 2:
        return
    rep = RS.comparison(bundles[0], bundles[1])
    prose = " ".join(rep["summary"]).lower()
    for word in BANNED:
        assert word not in prose, (word, prose[:160])


def test_11_the_comparison_produces_no_verdict():
    a, bundles = _bundles()
    if not a or len(bundles) < 2:
        return
    rep = RS.comparison(bundles[0], bundles[1])
    assert rep["verdict"] == "NOT_PRODUCED"
    assert not any("winner" in k.lower() for r in rep["rows"] for k in r)


def test_12_a_one_sided_metric_is_a_data_statement_not_a_judgement():
    """"has more available movement measurements" is about the tracker, not the player."""
    a = _bundle("1", movement_distance=_cell(None, "MISSING"))
    b = _bundle("2", movement_distance=_cell(7.2426))
    rep = RS.comparison(a, b)
    prose = " ".join(rep["summary"])
    assert "more available movement measurements" in prose
    # Wording updated by the deterministic-report brief, which specifies this sentence
    # verbatim. The old phrasing ("data availability, not performance") said the same
    # thing; this one names measurement and player explicitly, which is stronger.
    assert "This describes measurement availability, not player performance." in prose
    claims = " ".join(r["sentence"] for r in rep["rows"])
    assert "performed better" not in claims


def test_13_a_row_is_comparable_only_when_both_sides_are_measured():
    a = _bundle("1", movement_distance=_cell(None, "MISSING"))
    b = _bundle("2", movement_distance=_cell(7.2426))
    row = next(r for r in RS.comparison(a, b)["rows"]
               if r["key"] == "movement_distance")
    assert row["comparable"] is False
    assert row["a"]["text"] == "Not available"
    assert row["b"]["text"] == "7.24 m"


def test_14_both_measured_makes_a_row_comparable():
    a = _bundle("1", movement_distance=_cell(3.0))
    b = _bundle("2", movement_distance=_cell(7.2426))
    row = next(r for r in RS.comparison(a, b)["rows"]
               if r["key"] == "movement_distance")
    assert row["comparable"] is True


def test_15_the_ui_draws_no_arrow_and_has_no_winner_column():
    src = _src(os.path.join(UI, "report_view.py"))
    assert "No arrow, no highlight, no \"winner\" column" in src
    assert "winner" not in src.lower().split("no arrow")[0]


def test_16_when_neither_side_has_movement_the_report_says_so():
    a = _bundle("1", movement_distance=_cell(None, "MISSING"))
    b = _bundle("2", movement_distance=_cell(None, "MISSING"))
    rep = RS.comparison(a, b, ["movement_distance"])
    prose = " ".join(r["sentence"] for r in rep["rows"])
    # Case C wording is specified by the deterministic-report brief. The previous
    # expectation ("cannot be made from this video") described the one-sided case; when
    # NEITHER side has the metric there is nothing to half-compare, and saying so
    # directly is the more accurate sentence.
    assert "not available for either Track 1 or Track 2 in this video" in prose


# ==================================================== 4. deterministic generation
def test_17_a_comparison_question_never_reaches_the_model():
    a, bundles = _bundles()
    if not a or len(bundles) < 2:
        return
    names = [(b["name"] or {}).get("track_id") for b in bundles]
    res = NS.answer(f"Compare {names[0]} and {names[1]}.", bundles, [], [], [])
    if res["answer"]["state"] != "OK":
        return
    assert res["answer"]["source"] == "DETERMINISTIC_REPORT"
    assert res["validation"]["generation"]["model_used"] is False
    assert res["validation"].get("narration") is None


def test_18_the_deterministic_answer_is_always_shown():
    """It restates cells, so there is no claim for a validator to catch."""
    a, bundles = _bundles()
    if not a or len(bundles) < 2:
        return
    names = [(b["name"] or {}).get("track_id") for b in bundles]
    res = NS.answer(f"Compare {names[0]} and {names[1]}.", bundles, [], [], [])
    if res["answer"].get("source") == "DETERMINISTIC_REPORT":
        assert res["answer"]["shown"] is True
        assert res["answer"]["text"]


def test_19_the_deterministic_answer_passes_the_claim_gates_anyway():
    """Not relied on, but it must never produce text the validators would refuse."""
    a, bundles = _bundles()
    if not a or len(bundles) < 2:
        return
    rep = RS.comparison(bundles[0], bundles[1])
    # The CLAIM sentences are gated. The fixed limitation sentence is excluded on
    # purpose: the brief requires it to read "do not establish player skill, fitness,
    # tactics, or overall playing ability", and the word gate matches `tactic` without
    # regard to whether the sentence asserts or denies it. Pinned in
    # test_deterministic_reports.test_27b so the interaction cannot be forgotten.
    claims = " ".join([r["sentence"] for r in rep["rows"]]
                      + [rep["availability"]["sentence"]])
    assert not LS.forbidden_narration_hits(claims), LS.forbidden_narration_hits(claims)


def test_20_it_is_deterministic():
    a, bundles = _bundles()
    if not a or len(bundles) < 2:
        return
    one = RS.comparison(bundles[0], bundles[1])["summary"]
    two = RS.comparison(bundles[0], bundles[1])["summary"]
    assert one == two


# ==================================================== 5. insights
def test_21_insights_describe_measurements_only():
    a, bundles = _bundles()
    if not a:
        return
    prose = " ".join(RS.insights(bundles)).lower()
    for word in BANNED:
        assert word not in prose, word


def test_22_a_track_without_movement_is_described_not_zeroed():
    b = _bundle("1", movement_distance=_cell(None, "MISSING"))
    lines = " ".join(RS.insights([b]))
    assert "could not be calculated" in lines
    assert "0 m" not in lines


def test_23_insights_state_when_ranking_is_impossible():
    b1 = _bundle("1", movement_distance=_cell(None, "MISSING"))
    b2 = _bundle("2", movement_distance=_cell(7.2426))
    lines = " ".join(RS.insights([b1, b2]))
    assert "insufficient for a complete player-performance ranking" in lines


# ==================================================== 6. limitations
def test_24_limitations_are_friendly_and_carry_no_internals():
    a, bundles = _bundles()
    if not a:
        return
    text = " ".join(RS.limitations(bundles, a)["notes"])
    for internal in ("ev_", "NOT_VALIDATED", "UNAVAILABLE", "evidence_id",
                     "player_performance_analytics", "regex"):
        assert internal not in text, internal


def test_25_limitations_always_state_the_validation_status():
    a, bundles = _bundles()
    notes = " ".join(RS.limitations(bundles or [], a)["notes"])
    assert "have not yet been validated against independent ground truth" in notes


# ==================================================== 7. match report
def test_26_rally_and_shot_absence_use_the_specified_wording():
    out = RS.event_section(None, "rally")
    assert out["available"] is False
    assert "currently unavailable because validated rally data is not available" in \
        out["message"]


def test_27_a_measured_zero_is_not_reported_as_zero_rallies():
    """
    Zero candidates is a fact about the detector. Printing "0 rallies" would make it a
    fact about the match, which nothing here established.
    """
    cell = {"evidence_status": "NOT_VALIDATED", "emitted_count": 0}
    out = RS.event_section(cell, "rally")
    assert out["emitted"] == 0
    assert "measured zero for the detector" in out["message"]
    assert "not a confirmed count" in out["message"]


def test_28_candidates_are_never_called_events():
    cell = {"evidence_status": "NOT_VALIDATED", "emitted_count": 4}
    msg = RS.event_section(cell, "shot")["message"]
    assert "candidate" in msg
    assert "have not been validated" in msg


def test_29_match_insights_state_no_outcome():
    a, bundles = _bundles()
    if not a:
        return
    ov = MAS.overview(a, PS.frame_records(a["session_id"]))
    lines = " ".join(RS.match_insights(bundles, ov)).lower()
    for word in ("dominated", "won", "winner", "beat", "defeated") + BANNED:
        assert word not in lines, word
    assert "does not establish a match outcome" in lines


def test_30_match_overview_tiles_never_show_a_missing_value_as_a_number():
    a, bundles = _bundles()
    if not a:
        return
    ov = MAS.overview(a, PS.frame_records(a["session_id"]))
    for tile in RS.match_overview(ov, bundles):
        if not tile["available"]:
            assert tile["text"] == "Not available"


# ==================================================== 8. court
def test_31_the_court_plots_only_tracked_positions():
    a, bundles = _bundles()
    if not a:
        return
    court = RS.court_points(PS.frame_records(a["session_id"]), bundles)
    for p in court["points"]:
        assert p["x"] is not None and p["y"] is not None
    assert "Gaps are left empty" in court["note"]


def test_32_an_empty_court_is_stated_not_drawn_as_empty():
    court = RS.court_points([], [])
    assert court["status"] == "DATA_UNAVAILABLE" and court["points"] == []
    src = _src(os.path.join(UI, "interactive_charts.py"))
    assert "Court positions are not available for this video." in src


def test_33_the_heatmap_does_not_smooth_or_pad():
    src = _src(os.path.join(UI, "interactive_charts.py"))
    flat = re.sub(r"\s+", " ", src)
    assert "no smoothing and no density floor" in flat


# ==================================================== 9. LLM payload
def test_34_the_payload_uses_public_metric_names_not_internal_paths():
    """`tracking_quality.track_duration_seconds` is a pipeline internal, and a model
    handed one will repeat it to the user."""
    a, bundles = _bundles()
    if not a:
        return
    payload = RS.llm_payload(bundles[:2])
    assert "tracking_duration:" in payload
    assert "." not in payload.split("PLAYER_COMPARISON_DATA:")[1].split(":")[0]
    for internal in ("tracking_quality.", "observation.", "movement.", "court_coverage."):
        assert internal not in payload, internal


def test_35_the_payload_states_absences_rather_than_omitting_them():
    b = _bundle("1", movement_distance=_cell(None, "MISSING"))
    payload = RS.llm_payload([b])
    assert "movement_distance: NOT_AVAILABLE" in payload


def test_36_the_payload_carries_no_evidence_ids():
    a, bundles = _bundles()
    if not a:
        return
    assert "ev_" not in RS.llm_payload(bundles)


def test_37_the_instructions_forbid_ranking_and_internals():
    text = RS.LLM_INSTRUCTIONS.lower()
    for word in ("better", "worse", "stronger", "weaker", "impressive", "excellent",
                 "consistent", "skilled", "dominant"):
        assert word in text, word
    assert "never mention evidence identifiers" in text


# ==================================================== 10. the pages
def test_38_advanced_evidence_is_collapsed_by_default():
    for page in ("04_📊_Movement_Analysis.py", "09_📈_Match_Insights.py"):
        src = _src(os.path.join(PAGES, page))
        assert 'expander("🔎 Advanced Evidence", expanded=False)' in src, page


def test_39_evidence_ids_appear_only_inside_the_advanced_section():
    for page in ("04_📊_Movement_Analysis.py", "09_📈_Match_Insights.py"):
        src = _src(os.path.join(PAGES, page))
        before = src.split("Advanced Evidence")[0]
        assert "evidence_id" not in before, page


def test_40_the_report_pages_show_no_raw_json_outside_advanced_evidence():
    for page in ("04_📊_Movement_Analysis.py", "09_📈_Match_Insights.py"):
        src = _src(os.path.join(PAGES, page))
        before = src.split("Advanced Evidence")[0]
        assert "st.json(" not in before, page


def test_41_the_pages_carry_the_report_sections():
    player = _src(os.path.join(PAGES, "04_📊_Movement_Analysis.py"))
    for section in ("Player Overview", "Performance Metrics", "Court Activity",
                    "Player Comparison", "Key Insights",
                    "Data Quality & Limitations"):
        assert section in player, section
    match = _src(os.path.join(PAGES, "09_📈_Match_Insights.py"))
    for section in ("Match Overview", "Player Movement Summary", "Court Activity",
                    "Rally Analysis", "Shot Analysis", "Match Insights",
                    "Data Quality & Limitations"):
        assert section in match, section


def test_42_no_page_computes_a_metric():
    for page in ("04_📊_Movement_Analysis.py", "09_📈_Match_Insights.py"):
        src = _src(os.path.join(PAGES, page))
        for forbidden in ("/ len(", "* 100", "mean(", "np.", "statistics."):
            assert forbidden not in src, f"{page}: {forbidden}"


if __name__ == "__main__":
    from src.tests._runner import main
    main(dict(globals()), "report_format")
