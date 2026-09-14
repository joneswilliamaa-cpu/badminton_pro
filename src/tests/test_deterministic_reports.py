"""
Deterministic reporting: five comparison cases, missing data, naming, routing.

THE SAFETY ARGUMENT THESE TESTS CHECK
    The comparison engine cannot produce a ranking of players because no template
    expresses one. That is a structural property, and it is what these tests assert -
    the case each input lands in, and the sentence that case produces.

    The word blacklist from `llm_service` is also run over the output, deliberately as a
    CROSS-CHECK rather than as the mechanism. A blacklist only catches the phrasings
    somebody thought to ban; the templates here have no others to catch.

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

from streamlit_app.services import identity_service as IDS                  # noqa: E402
from streamlit_app.services import llm_service as LS                        # noqa: E402
from streamlit_app.services import match_analytics_service as MAS           # noqa: E402
from streamlit_app.services import narration_service as NS                  # noqa: E402
from streamlit_app.services import pipeline_service as PS                   # noqa: E402
from streamlit_app.services import player_performance_service as PPS        # noqa: E402
from streamlit_app.services import report_service as RS                     # noqa: E402
from streamlit_app.services.report_service import formatters as F           # noqa: E402
from streamlit_app.services.report_service import missing_data as MD        # noqa: E402

BANNED = ("better player", "stronger player", "more skilled", "performed better",
          "superior player", "excellent player", "struggled", "efficient player",
          "better performance", "better data", "higher quality player")


def _cell(value, status="MEASURED"):
    return {"value": value, "evidence_status": status, "evidence_id": "ev_x"}


def _bundle(track, **cells):
    return {"player_id": f"clip:{track}",
            "name": {"display": f"Track track_{track}", "track_id": f"track_{track}"},
            "cells": cells}


def _analysis():
    best = None
    for f in sorted(glob.glob(os.path.join(ROOT, "outputs", "analysis", "*.json"))):
        with io.open(f, encoding="utf-8") as fh:
            d = json.load(fh)
        if d.get("declared_sport") == "badminton" and d.get("players"):
            best = d
    return best


# ==================================================== 1. the five cases
def test_01_case_a_both_measured_states_both_and_the_difference():
    row = RS.compare_metric(_cell(17.3087), _cell(21.6535), "movement_distance",
                            "Track 1", "Track 2")
    assert row["case"] == RS.CASE_BOTH_MEASURED
    assert row["comparable"] is True
    assert "Track 2 recorded 21.65 m" in row["sentence"]
    assert "compared with 17.31 m for Track 1" in row["sentence"]
    assert row["difference_display"] == "4.34 m"


def test_02_the_difference_is_computed_here_never_asked_of_a_model():
    """A model asked for a difference produces a plausible number, cited as confidently
    as a correct one."""
    row = RS.compare_metric(_cell(10.0), _cell(2.5), "movement_distance", "A", "B")
    assert abs(row["difference"] - 7.5) < 1e-9
    src = io.open(os.path.join(ROOT, "streamlit_app", "services", "report_service",
                               "comparison_report.py"), encoding="utf-8").read()
    assert "llm" not in src.lower().replace("llm_service", "")
    assert "generate(" not in src


def test_03_case_b_one_measured_refuses_to_complete_the_comparison():
    row = RS.compare_metric(_cell(17.3087), _cell(None, "MISSING"),
                            "movement_distance", "Track 1", "Track 2")
    assert row["case"] == RS.CASE_ONE_MEASURED
    assert row["comparable"] is False
    assert "Track 1 recorded 17.31 m" in row["sentence"]
    assert "unavailable for Track 2" in row["sentence"]
    assert "complete comparison cannot be made" in row["sentence"]


def test_04_case_b_works_in_the_other_direction_too():
    row = RS.compare_metric(_cell(None, "UNAVAILABLE"), _cell(7.2426),
                            "movement_distance", "Track 1", "Track 2")
    assert row["case"] == RS.CASE_ONE_MEASURED
    assert row["measured_side"] == "Track 2"
    assert "unavailable for Track 1" in row["sentence"]


def test_05_case_c_neither_measured():
    row = RS.compare_metric(_cell(None, "MISSING"), _cell(None, "UNAVAILABLE"),
                            "movement_distance", "Track 1", "Track 2")
    assert row["case"] == RS.CASE_NEITHER_MEASURED
    assert "not available for either Track 1 or Track 2" in row["sentence"]


def test_06_case_d_equal_values_are_the_same_not_tied():
    """"Tied" implies a contest. These are two equal measurements."""
    row = RS.compare_metric(_cell(0.0139), _cell(0.0139), "court_coverage",
                            "Track 1", "Track 2")
    assert row["case"] == RS.CASE_EQUAL
    assert "Both tracks recorded the same measured court coverage of 1.39%" in \
        row["sentence"]
    assert "tie" not in row["sentence"].lower()


def test_07_case_e_a_metric_absent_on_one_side_is_never_silently_compared():
    """The dangerous case: a real number and a false impression."""
    row = RS.compare_metric(_cell(19.7347), _cell(None, "AMBIGUOUS"),
                            "average_speed", "Track 1", "Track 2")
    assert row["comparable"] is False
    assert row["difference"] is None
    assert "cannot be made" in row["sentence"]


# ==================================================== 2. real measured zero
def test_08_a_measured_zero_is_a_value_not_an_absence():
    """A player who genuinely did not move is a finding, not a gap."""
    m = F.measurement(_cell(0.0), "movement_distance")
    assert m["available"] is True
    assert m["raw_value"] == 0.0
    assert m["display_value"] == "0.00 m"
    assert MD.is_measured_zero(_cell(0.0)) is True


def test_09_a_measured_zero_is_compared_like_any_other_value():
    row = RS.compare_metric(_cell(0.0), _cell(7.2426), "movement_distance", "A", "B")
    assert row["case"] == RS.CASE_BOTH_MEASURED
    assert row["comparable"] is True
    assert "0.00 m" in row["sentence"]


def test_10_a_missing_value_is_not_a_measured_zero():
    assert MD.is_measured_zero(_cell(None, "MISSING")) is False
    assert MD.is_measured_zero(_cell(0.0, "MISSING")) is False


def test_11_negative_values_are_formatted_not_rejected():
    assert F.format_value(-3.5, "movement_distance") == "-3.50 m"


# ==================================================== 3. missing data vocabulary
def test_12_every_status_has_its_own_sentence():
    seen = {}
    for status in ("MISSING", "UNAVAILABLE", "NOT_VALIDATED", "NOT_MEASURED",
                   "AMBIGUOUS", "CONFLICTED"):
        msg = MD.explain(status)
        assert msg and msg not in seen, (status, msg)
        seen[msg] = status


def test_13_the_specified_wording_is_used_exactly():
    assert MD.explain("MISSING") == "Not measured in the available video data."
    assert MD.explain("UNAVAILABLE") == "Not available from the current pipeline."
    assert MD.explain("NOT_MEASURED") == "This metric has not been measured."
    assert MD.explain("CONFLICTED") == \
        "Conflicting evidence was found, so no value is reported."
    assert "not validated against independent" in MD.explain("NOT_VALIDATED")
    assert "cannot resolve this measurement reliably" in MD.explain("AMBIGUOUS")


def test_14_no_status_becomes_zero():
    for status in ("MISSING", "UNAVAILABLE", "NOT_MEASURED", "NOT_VALIDATED",
                   "AMBIGUOUS", "CONFLICTED"):
        out = MD.display_or_absence(_cell(None, status), "movement_distance")
        assert out == MD.NOT_AVAILABLE
        assert out not in ("0", "0.0", "0.00 m", "0 m", "", "-")


def test_15_the_absence_helper_has_no_default_parameter():
    """A `default=` is how a zero gets in: the caller supplying one has not thought
    about what it will mean to a reader."""
    import inspect
    sig = inspect.signature(MD.display_or_absence)
    assert "default" not in sig.parameters


def test_16_only_measured_and_validated_permit_a_value():
    assert MD.AVAILABLE_STATUSES == frozenset({"MEASURED", "VALIDATED"})
    for status in ("NOT_VALIDATED", "CANDIDATE", "AMBIGUOUS", "CONFLICTED"):
        assert MD.is_available(status) is False


# ==================================================== 4. public naming
def test_17_every_comparable_metric_has_a_public_name():
    for key in RS.COMPARABLE_METRICS:
        meta = F.meta(key)
        assert meta["display_name"] and " " in meta["display_name"] or \
            meta["display_name"].isalpha()
        assert not F.is_internal_name(meta["display_name"])


def test_18_internal_pipeline_paths_are_recorded_but_never_displayed():
    for key, meta in RS.PUBLIC_METRICS.items():
        assert "internal" in meta
        assert not F.is_internal_name(meta["display_name"]), key
        assert not F.is_internal_name(meta["public_name"]), key


def test_19_the_brief_display_names_are_used():
    assert F.display_name("tracking_duration") == "Tracking Duration"
    assert F.display_name("movement_distance") == "Movement Distance"
    assert F.display_name("average_speed") == "Average Speed"
    assert F.display_name("maximum_speed") == "Maximum Measured Speed"
    assert F.display_name("court_coverage") == "Court Coverage"
    assert F.display_name("visibility") == "Visibility"


def test_20_no_internal_name_reaches_a_report():
    a = _analysis()
    if not a:
        return
    bundles = PPS.all_bundles(a, IDS.identity_records(a))
    if len(bundles) < 2:
        return
    blob = json.dumps(RS.comparison(bundles[0], bundles[1]))
    for internal in ("tracking_quality.", "observation.", "movement.",
                     "court_coverage.coverage", "experimental_evidence."):
        assert internal not in blob, internal


def test_21_the_mapping_is_defined_once():
    """Duplicating it is how two parts of one screen name the same measurement
    differently."""
    hits = []
    for path in glob.glob(os.path.join(ROOT, "streamlit_app", "**", "*.py"),
                          recursive=True):
        src = io.open(path, encoding="utf-8").read()
        if "PUBLIC_METRICS" in src and "formatters.py" not in path \
                and "__init__.py" not in path:
            if "PUBLIC_METRICS: Dict" in src or "PUBLIC_METRICS = {" in src:
                hits.append(path)
    assert not hits, hits


# ==================================================== 5. number formatting
def test_22_formatting_matches_the_specified_examples():
    assert F.format_value(17.3087, "movement_distance") == "17.31 m"
    assert F.format_value(19.7347, "average_speed") == "19.73 m/s"
    assert F.format_value(1.0, "visibility") == "100.00%"
    assert F.format_value(0.0139, "court_coverage") == "1.39%"
    assert F.format_value(1.3347, "tracking_duration") == "1.33 s"


def test_23_raw_and_display_are_separate_fields():
    m = F.measurement(_cell(17.3087), "movement_distance")
    assert m["raw_value"] == 17.3087
    assert m["display_value"] == "17.31 m"
    assert m["raw_value"] != m["display_value"]


def test_24_the_evidence_value_is_never_modified():
    cell = _cell(17.3087)
    F.measurement(cell, "movement_distance")
    RS.compare_metric(cell, _cell(2.0), "movement_distance", "A", "B")
    assert cell["value"] == 17.3087


# ==================================================== 6. comparison safety
def test_25_no_forbidden_phrase_can_be_produced():
    a = _analysis()
    if not a:
        return
    bundles = PPS.all_bundles(a, IDS.identity_records(a))
    if len(bundles) < 2:
        return
    rep = RS.comparison(bundles[0], bundles[1])
    # Scan the CLAIM sentences, not the fixed disclaimers. `verdict_reason` and
    # `limitation` exist precisely to DENY these claims, and they necessarily contain
    # the words they deny - "Which player performed better is a judgement" is not a
    # judgement. A blanket scan of the whole structure flagged its own denial.
    claims = " ".join([r["sentence"] for r in rep["rows"]]
                      + [rep["availability"]["sentence"]]).lower()
    for phrase in BANNED:
        assert phrase not in claims, (phrase, claims[:160])


def test_26_the_templates_themselves_contain_no_judgement():
    """
    The real safety property: not that output is filtered, but that no template can
    express a ranking of people. A blacklist only catches what someone thought to ban.
    """
    src = io.open(os.path.join(ROOT, "streamlit_app", "services", "report_service",
                               "comparison_report.py"), encoding="utf-8").read()
    templates = "\n".join(line for line in src.splitlines()
                          if 'f"' in line or "f'" in line)
    for word in ("better", "worse", "best", "stronger", "skilled", "excellent",
                 "struggled", "efficient", "superior"):
        assert word not in templates.lower(), word


def test_27_the_output_also_survives_the_independent_word_gate():
    """Cross-check against the LLM validator. It is not the mechanism, but it must agree."""
    a = _analysis()
    if not a:
        return
    bundles = PPS.all_bundles(a, IDS.identity_records(a))
    if len(bundles) < 2:
        return
    rep = RS.comparison(bundles[0], bundles[1])
    claims = " ".join([r["sentence"] for r in rep["rows"]]
                      + [rep["availability"]["sentence"]])
    assert not LS.forbidden_narration_hits(claims), LS.forbidden_narration_hits(claims)


def test_27b_the_mandated_disclaimer_would_trip_the_word_gate():
    """
    Recorded because it is a real interaction, not a defect in either part.

    The limitation sentence the brief requires - "do not establish player skill,
    fitness, tactics, or overall playing ability" - contains `tactics`, which the LLM
    claim gate bans. The gate matches words, not intent, so a sentence DENYING a claim
    looks like one making it.

    This is harmless here only because deterministic reports never pass through that
    gate. It would matter if the two were ever wired together, so it is pinned.
    """
    assert LS.forbidden_narration_hits(RS.LIMITATION)
    assert LS.forbidden_narration_hits(
        "Which player performed better is a judgement.")


def test_28_there_is_no_verdict_field_to_populate():
    a = _analysis()
    if not a:
        return
    bundles = PPS.all_bundles(a, IDS.identity_records(a))
    if len(bundles) < 2:
        return
    rep = RS.comparison(bundles[0], bundles[1])
    assert rep["verdict"] == "NOT_PRODUCED"
    for row in rep["rows"]:
        assert "winner" not in {k.lower() for k in row}


# ==================================================== 7. availability
def test_29_availability_always_carries_its_disclaimer():
    a = _bundle("1", movement_distance=_cell(None, "MISSING"))
    b = _bundle("2", movement_distance=_cell(7.2426))
    rep = RS.comparison(a, b, ["movement_distance"])
    av = rep["availability"]
    assert av["disclaimer"] == RS.AVAILABILITY_DISCLAIMER
    assert "measurement availability, not player performance" in av["disclaimer"]
    assert av["disclaimer"] in " ".join(rep["summary"])


def test_30_availability_names_the_metric_family():
    a = _bundle("1", movement_distance=_cell(None, "MISSING"))
    b = _bundle("2", movement_distance=_cell(7.2426))
    rep = RS.comparison(a, b, ["movement_distance"])
    assert "more available movement measurements" in rep["availability"]["sentence"]


def test_31_availability_never_uses_a_quality_word():
    from streamlit_app.services.report_service import availability_report as AR
    a = _analysis()
    if not a:
        return
    blob = json.dumps(AR.availability(PPS.all_bundles(a))).lower()
    for phrase in AR.FORBIDDEN_AVAILABILITY_PHRASES:
        assert phrase not in blob, phrase


# ==================================================== 8. ranking
def test_32_ranking_requires_every_candidate_to_be_measured():
    """Ranking the measurable subset answers a question the user did not ask."""
    bundles = [_bundle("1", movement_distance=_cell(17.31)),
               _bundle("2", movement_distance=_cell(None, "MISSING"))]
    out = RS.rank(bundles, "movement_distance")
    assert out["complete"] is False
    assert out["ranked"] == []
    assert "not available for every selected track" in out["sentence"]


def test_33_a_complete_set_ranks_and_names_the_largest():
    bundles = [_bundle("1", movement_distance=_cell(17.31)),
               _bundle("2", movement_distance=_cell(21.6535))]
    out = RS.rank(bundles, "movement_distance")
    assert out["complete"] is True
    assert out["ranked"][0]["player"] == "Track 2"
    assert "recorded the largest measured movement distance at 21.65 m" in \
        out["sentence"]
    assert "moved better" not in out["sentence"]


def test_34_ranking_with_nothing_measured_says_so():
    bundles = [_bundle("1", movement_distance=_cell(None, "MISSING")),
               _bundle("2", movement_distance=_cell(None, "UNAVAILABLE"))]
    out = RS.rank(bundles, "movement_distance")
    assert out["complete"] is False
    assert "not available for any of the selected tracks" in out["sentence"]


# ==================================================== 9. routing
def test_35_the_deterministic_intents_are_declared():
    for intent in ("PLAYER_COMPARISON", "MOVEMENT_COMPARISON", "METRIC_COMPARISON",
                   "MOVEMENT_RANKING", "METRIC_RANKING"):
        assert intent in RS.DETERMINISTIC_INTENTS, intent
        assert RS.is_deterministic(intent)


def test_36_every_deterministic_report_declares_no_model():
    a = _analysis()
    if not a:
        return
    bundles = PPS.all_bundles(a, IDS.identity_records(a))
    if len(bundles) < 2:
        return
    for rep in (RS.comparison(bundles[0], bundles[1]),
                RS.rank(bundles, "movement_distance"),
                RS.metric_across(bundles, "movement_distance"),
                RS.player_metrics(bundles[0])):
        assert rep["source"] == "DETERMINISTIC_REPORT"
        assert rep["model_used"] is False


def test_37_supported_questions_route_away_from_the_model():
    a = _analysis()
    if not a:
        return
    ident = IDS.identity_records(a)
    bundles = PPS.all_bundles(a, ident)
    if len(bundles) < 2:
        return
    cells = MAS.evidence_summary(
        MAS.match_bundle(a, PS.frame_records(a["session_id"]), ident))["all_cells"]
    for q in ("Compare Track 1 and Track 2", "Who moved the most?",
              "Which track has the highest measured speed?",
              "Compare movement distance", "Compare average speed",
              "Compare court coverage"):
        res = NS.answer(q, bundles, cells, ident, [])
        assert res["answer"]["state"] == "OK", (q, res["answer"]["state"])
        assert res["answer"]["source"] == "DETERMINISTIC_REPORT", q
        assert res["validation"]["generation"]["model_used"] is False, q
        assert res["validation"].get("narration") is None, q


def test_38_the_metric_in_a_question_selects_the_metric_compared():
    assert RS.metric_from_question("Compare average speed") == "average_speed"
    assert RS.metric_from_question("Which has the highest maximum speed?") == \
        "maximum_speed"
    assert RS.metric_from_question("Compare court coverage") == "court_coverage"
    assert RS.metric_from_question("Who moved the most?") == "movement_distance"


# ==================================================== 10. player report
def test_39_the_player_report_is_named_for_measurements_not_ability():
    from streamlit_app.services.report_service import player_report as PRM
    assert PRM.REPORT_KIND == "MEASURED_PLAYER_METRICS"
    assert "ABILITY" not in PRM.REPORT_KIND


def test_40_the_player_report_lists_absences_rather_than_dropping_them():
    b = _bundle("2", movement_distance=_cell(7.2426),
                average_speed=_cell(None, "MISSING"))
    rep = RS.player_metrics(b, ["movement_distance", "average_speed"])
    assert any("Movement Distance: 7.24 m" in ln for ln in rep["lines"])
    assert "Some metrics are not available" in " ".join(rep["lines"])
    assert "Average Speed" in " ".join(rep["lines"])


def test_41_the_player_report_closes_with_the_ability_disclaimer():
    b = _bundle("2", movement_distance=_cell(7.2426))
    assert "do not determine player skill" in RS.player_metrics(b)["text"]


# ==================================================== 11. acceptance scenario
def test_42_the_section_20_scenario_produces_the_expected_report():
    a = _bundle("1", movement_distance=_cell(None, "MISSING"),
                average_speed=_cell(None, "MISSING"),
                court_coverage=_cell(0.0139))
    b = _bundle("2", movement_distance=_cell(7.2426),
                average_speed=_cell(19.7347),
                court_coverage=_cell(0.0139))
    rep = RS.comparison(a, b, ["movement_distance", "average_speed", "court_coverage"])
    text = " ".join(rep["summary"])

    assert rep["source"] == "DETERMINISTIC_REPORT" and rep["model_used"] is False
    assert "7.24 m" in text and "19.73 m/s" in text
    assert "unavailable for Track 1" in text
    assert "complete comparison cannot be made" in text
    assert "Both tracks recorded the same measured court coverage of 1.39%" in text
    assert "more available movement measurements in this video" in text
    assert "This describes measurement availability, not player performance." in text
    assert ("do not establish player skill, fitness, tactics, or overall playing "
            "ability") in text
    for phrase in BANNED:
        assert phrase not in text.lower(), phrase


if __name__ == "__main__":
    from src.tests._runner import main
    main(dict(globals()), "deterministic_reports")
