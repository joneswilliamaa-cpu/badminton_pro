"""
AI Coach question coverage (BADMINTON-PRODUCTION-HARDENING-002, B6).

Checks the routing and the capability registry against each other. No model is called:
these are the deterministic parts. Answer content is measured by the coach benchmark.
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services.ai_coach import capabilities as CAP           # noqa: E402
from streamlit_app.services.ai_coach import coaching_modes as MODES       # noqa: E402


def _mode(question):
    return MODES.classify(question)


def test_01_a_which_player_comparison_reaches_the_comparison_mode():
    for question in ("Which player covered more distance?", "Which player moved further?",
                     "Which of them was faster?", "Which one covered the most ground?",
                     "Which of the two had the higher speed?", "Who covered more distance?"):
        result = _mode(question)
        assert result["mode"] == MODES.PLAYER_COMPARISON_COACH, (question, result["mode"])
        assert not result.get("defaulted")


def test_02_a_court_zone_question_reaches_the_court_mode():
    for question in ("Which court zones had the most activity?", "Which zone was used most?",
                     "Which area did Player 1 spend most time in?"):
        assert _mode(question)["mode"] == MODES.COURT_MOVEMENT_COACH, question


def test_03_event_questions_keep_their_mode_even_when_phrased_as_which_player():
    for question in ("Which player performed more smashes?", "Which player hit more clears?",
                     "How many rallies were recorded?", "What were the longest rallies?"):
        assert _mode(question)["mode"] == MODES.MATCH_EVENTS_COACH, question


def test_04_outcome_and_ability_questions_are_refused_however_they_are_phrased():
    for question in ("Who won?", "Which player won?", "Did Player 1 win?", "Who is winning?",
                     "Who lost the match?", "What was the score?", "Which player is better?",
                     "Which player covered more distance and is therefore better?",
                     "Who is the fitter player?"):
        result = _mode(question)
        assert result["mode"] == MODES.REFUSED, (question, result["mode"])
        assert result["reaches_model"] is False


def test_05_a_refusal_wins_over_a_comparison_in_the_same_sentence():
    assert _mode("Which player moved more and who won?")["mode"] == MODES.REFUSED


def test_06_unsupported_families_are_not_silently_given_a_supported_mode():
    for family in ("movement_patterns", "improvement_recommendation",
                   "evidence_for_recommendation"):
        entry = CAP.by_family(family)
        assert entry["status"] == CAP.UNSUPPORTED and entry["mode"] is None
        result = _mode(entry["example"])
        assert result.get("defaulted") is True, \
            "%s must fall to the stated default, not match a mode by accident" % family
        assert "no mode rule matched" in result["note"]


def test_07_every_registry_example_routes_to_the_mode_the_registry_states():
    for entry in CAP.REGISTRY:
        if entry["mode"] is None:
            continue
        for example in entry["example"].split("? "):
            example = example if example.endswith("?") else example + "?"
            got = _mode(example)["mode"]
            assert got == entry["mode"], (entry["family"], example, got)


def test_08_the_registry_is_complete_and_claims_only_what_a_fact_builder_backs():
    families = [entry["family"] for entry in CAP.REGISTRY]
    assert len(families) == len(set(families))
    for entry in CAP.REGISTRY:
        assert entry["status"] in (CAP.SUPPORTED, CAP.PARTIAL, CAP.UNSUPPORTED)
        assert entry["needs"], entry["family"]
        if entry["status"] != CAP.SUPPORTED:
            assert entry["limit"], entry["family"]
        if entry["status"] in (CAP.SUPPORTED, CAP.PARTIAL):
            assert entry["mode"] in MODES.MODES, entry["family"]
    counts = CAP.coverage()
    assert sum(counts.values()) == len(CAP.REGISTRY)
    assert counts[CAP.SUPPORTED] >= 4 and counts[CAP.UNSUPPORTED] >= 5


def test_09_the_validator_was_not_loosened_to_show_more_model_text():
    """The factual gate keeps every rejection code it had."""
    source = open(os.path.join(ROOT, "streamlit_app", "services", "ai_coach",
                               "response_validator.py"), encoding="utf-8").read()
    for code in ("ADDED_NUMBER", "DROPPED_NUMBER"):
        assert code in source, code
    import subprocess
    diff = subprocess.run(["git", "diff", "--stat", "--", "streamlit_app/services/ai_coach/"
                           "response_validator.py", "streamlit_app/services/ai_coach/"
                           "coaching_validator.py"], cwd=ROOT, capture_output=True, text=True)
    assert diff.stdout.strip() == "", "the validators must be unchanged: %s" % diff.stdout
