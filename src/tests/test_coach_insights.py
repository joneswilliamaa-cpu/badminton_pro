"""
Insight-first coaching: facts computed before the model, rewrite checked after.

THE ARCHITECTURAL CLAIM UNDER TEST
    The deterministic facts ARE the answer. The model is a language layer over them.
    So every path - model absent, mismatched, failed, rejected, or data mode - must end
    with those facts in front of the reader, and none may end with an error.

WHY THAT MATTERS MORE THAN THE PASS RATE
    Asked to COMPOSE, Qwen2.5-1.5B-Instruct reaches for "impressive" and is refused.
    Asked to REWRITE correct sentences, its job contains no opportunity to evaluate - and
    when it fails anyway, what it was given was already a complete answer.

Additive. No existing test or assertion is modified.
"""
from __future__ import annotations

import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from streamlit_app.services import ai_coach as AC                            # noqa: E402
from streamlit_app.services import comparability as CP                       # noqa: E402
from streamlit_app.services import measurement_quality as MQ                 # noqa: E402
from streamlit_app.services import pipeline_service as PS                    # noqa: E402
from streamlit_app.services import player_performance_service as PPS         # noqa: E402
from streamlit_app.services import report_service as RS                      # noqa: E402

SESSION = "upload_5fc664c081"
LABEL_A, LABEL_B = "Yellow Shirt player", "Black Shirt player"

BANNED = ("better", "worse", "impressive", "excellent", "outstanding", "weak",
          "strong", "poor", "efficient", "smooth", "consistent", "struggled",
          "skilled", "fatigue", "tactic")


def _real():
    a = PS.load_analysis(SESSION)
    if not a:
        return None, [], {}
    bundles = PPS.all_bundles(a)
    return a, bundles, {(b.get("name") or {}).get("track_id"): b for b in bundles}


def _pair():
    a, bundles, by = _real()
    if not a or "track_1" not in by:
        return None, None, None, []
    return a, by["track_1"], by["track_2"], bundles


def _players(two=False):
    out = [{"label": LABEL_A, "track_id": "track_1"}]
    if two:
        out.append({"label": LABEL_B, "track_id": "track_2"})
    return out


def _comparison(ya, ba, metric="movement_distance"):
    comparability = CP.compare(ya, ba, metric)
    block = AC.comparison_block(RS.comparison(ya, ba), metric, comparability,
                                LABEL_A, LABEL_B)
    block["card_key"] = metric
    return block, comparability


# ==================================================== 1. facts before the model
def test_01_facts_are_generated_without_any_model():
    a, ya, ba, bundles = _pair()
    if not a:
        return
    insights = AC.build_insights(AC.MOVEMENT_COACH, _players(), [ya])
    assert insights["model_used"] is False
    assert insights["source"] == "DETERMINISTIC_REPORT"
    assert insights["facts"] and insights["text"]


def test_02_every_fact_carries_the_values_it_contains():
    """Without the paired values, "did the rewrite change anything" is a judgement."""
    a, ya, ba, bundles = _pair()
    if not a:
        return
    for fact in AC.build_insights(AC.MOVEMENT_COACH, _players(), [ya])["facts"]:
        for value in fact["values"]:
            assert value in fact["text"], (fact["text"], value)


def test_03_no_fact_template_can_express_a_judgement():
    src = io.open(os.path.join(ROOT, "streamlit_app", "services", "ai_coach",
                               "insight_templates.py"), encoding="utf-8").read()
    templates = "\n".join(l for l in src.splitlines()
                          if '"' in l and not l.strip().startswith("#"))
    for word in ("better", "worse", "excellent", "impressive", "skilled", "efficient"):
        assert word not in templates.lower(), word


def test_04_facts_state_unavailable_metrics_rather_than_dropping_them():
    bundle = {"name": {"track_id": "track_9"}, "cells": {
        "movement_distance": {"value": None, "evidence_status": "MISSING",
                              "evidence_id": "e"}}}
    facts = AC.player_facts("Track 9", bundle, ["movement_distance"])
    assert facts
    assert "could not be calculated" in facts[0]["text"]
    assert facts[0]["values"] == []


def test_05_a_missing_metric_never_becomes_zero():
    bundle = {"name": {"track_id": "track_9"}, "cells": {
        "movement_distance": {"value": None, "evidence_status": "MISSING",
                              "evidence_id": "e"}}}
    text = " ".join(f["text"] for f in AC.player_facts("Track 9", bundle))
    assert "0" not in re.sub(r"track_?9|Track 9", "", text)


def test_06_the_closing_note_is_always_present():
    a, ya, ba, bundles = _pair()
    if not a:
        return
    insights = AC.build_insights(AC.MOVEMENT_COACH, _players(), [ya])
    assert insights["facts"][-1]["kind"] == "CLOSING"
    assert "should not be interpreted as an assessment" in insights["text"]


def test_07_the_deterministic_text_passes_the_claim_guard():
    a, ya, ba, bundles = _pair()
    if not a:
        return
    for mode in (AC.MOVEMENT_COACH, AC.COURT_MOVEMENT_COACH):
        text = AC.build_insights(mode, _players(), [ya])["text"]
        assert not AC.guard_hits(text), (mode, AC.guard_hits(text))


# ==================================================== 2. comparison facts
def test_08_the_difference_comes_from_the_engine_not_a_subtraction():
    a, ya, ba, bundles = _pair()
    if not a:
        return
    block, _ = _comparison(ya, ba)
    facts = AC.comparison_facts(block)
    difference = next(f for f in facts if f["kind"] == "DIFFERENCE")
    assert difference["values"] == [block["difference"]]
    src = io.open(os.path.join(ROOT, "streamlit_app", "services", "ai_coach",
                               "insight_rules.py"), encoding="utf-8").read()
    assert "copied, never recomputed" in re.sub(r"\s+", " ", src)


def test_09_the_difference_is_computed_from_raw_values_not_rounded_ones():
    """
    19.5635 - 19.1384 = 0.4251, which displays as 0.43 m. Subtracting the already-rounded
    display values (19.56 - 19.14) gives 0.42 and loses precision - the wrong order of
    operations, and a plausible-looking wrong answer.
    """
    a, ya, ba, bundles = _pair()
    if not a:
        return
    block, _ = _comparison(ya, ba)
    raw_a = ya["cells"]["movement_distance"]["value"]
    raw_b = ba["cells"]["movement_distance"]["value"]
    from streamlit_app.services.report_service import formatters as F
    assert block["difference"] == F.format_difference(raw_a, raw_b,
                                                      "movement_distance")


def test_10_a_one_sided_comparison_says_it_cannot_be_completed():
    block = {"metric": "Movement Distance", "player_a": LABEL_A, "player_b": LABEL_B,
             "player_a_value": "19.56 m", "player_b_value": "Not available",
             "case": "ONE_MEASURED", "card_key": "movement_distance"}
    text = " ".join(f["text"] for f in AC.comparison_facts(block))
    assert "unavailable" in text
    assert "complete comparison could not be made" in text


def test_11_equal_values_are_stated_as_the_same_not_as_a_tie():
    block = {"metric": "Court Coverage", "player_a": LABEL_A, "player_b": LABEL_B,
             "player_a_value": "8.33%", "player_b_value": "8.33%", "case": "EQUAL",
             "card_key": "court_coverage"}
    text = " ".join(f["text"] for f in AC.comparison_facts(block))
    assert "same measured" in text
    assert "tie" not in text.lower()


# ==================================================== 3. rewrite fidelity
def _insights():
    return {"values": ["19.56 m", "2.48 m/s", "8.33%", "7.90 s"], "facts": [],
            "metrics_used": [], "unavailable": []}


def test_12_an_expanded_unit_is_accepted():
    """A rewrite is meant to expand "m" into "metres"; rejecting that refuses the
    improvement the language layer exists to make."""
    out = AC.validate_rewrite(
        "Recorded 19.56 meters at 2.48 metres per second, 8.33 percent, over "
        "7.90 seconds.", _insights(), [LABEL_A])
    assert out["ok"], out["failures"]


def test_13_an_abbreviated_unit_is_accepted():
    out = AC.validate_rewrite("Recorded 19.56 m at 2.48 m/s, 8.33%, over 7.90 s.",
                              _insights(), [LABEL_A])
    assert out["ok"], out["failures"]


def test_14_a_distance_restated_as_a_speed_is_caught():
    """"m" is a prefix of "m/s", so a naive prefix match let this through."""
    out = AC.validate_rewrite("Recorded 19.56 m/s at 2.48 m/s, 8.33%, 7.90 s.",
                              _insights(), [LABEL_A])
    assert out["ok"] is False
    assert "UNIT_CHANGED" in out["failures"]


def test_15_a_speed_restated_as_a_distance_is_caught():
    out = AC.validate_rewrite("Recorded 19.56 m at 2.48 m, 8.33%, 7.90 s.",
                              _insights(), [LABEL_A])
    assert "UNIT_CHANGED" in out["failures"]


def test_16_an_added_number_is_caught():
    out = AC.validate_rewrite("Recorded 19.56 m at 2.48 m/s, 8.33%, 7.90 s, in 42 "
                              "rallies.", _insights(), [LABEL_A])
    assert "ADDED_NUMBER" in out["failures"]


def test_17_a_dropped_number_is_caught():
    """A rewrite that quietly omits a value is invisible beside a fluent sentence."""
    out = AC.validate_rewrite("Recorded 19.56 m.", _insights(), [LABEL_A])
    assert "DROPPED_NUMBER" in out["failures"]


def test_18_an_invented_player_is_caught():
    out = AC.validate_rewrite("Track 9 recorded 19.56 m at 2.48 m/s, 8.33%, 7.90 s.",
                              _insights(), ["Yellow Shirt player track_1"])
    assert "INVENTED_ENTITY" in out["failures"]


def test_19_a_judgement_in_a_rewrite_is_caught():
    out = AC.validate_rewrite("An impressive 19.56 m at 2.48 m/s, 8.33%, 7.90 s.",
                              _insights(), [LABEL_A])
    assert "PROHIBITED_CLAIM" in out["failures"]


def test_20_an_empty_rewrite_is_caught():
    assert "EMPTY_REWRITE" in AC.validate_rewrite("  ", _insights(), [])["failures"]


def test_21_a_track_numeral_is_an_identifier_not_an_added_number():
    out = AC.validate_rewrite("Track 1 recorded 19.56 m at 2.48 m/s, 8.33%, 7.90 s.",
                              _insights(), ["Yellow Shirt player track_1"])
    assert "ADDED_NUMBER" not in out["failures"]


# ==================================================== 4. every path answers
def test_22_data_mode_never_calls_the_model():
    a, ya, ba, bundles = _pair()
    if not a:
        return
    out = AC.coach("How did the yellow player move?", _players(), [ya],
                   quality=MQ.policy_state(), analysis=a, ui_mode=AC.DATA_MODE)
    assert out["response"]["model_used"] is False
    assert out["response"]["text"]
    assert out["validation"] is None


def test_23_data_mode_and_coach_mode_use_the_same_numbers():
    a, ya, ba, bundles = _pair()
    if not a:
        return
    numerals = lambda t: sorted(re.findall(r"\d+\.?\d*", t))
    data = AC.coach("How did the yellow player move?", _players(), [ya],
                    quality=MQ.policy_state(), analysis=a, ui_mode=AC.DATA_MODE)
    coach = AC.coach("How did the yellow player move?", _players(), [ya],
                     quality=MQ.policy_state(), analysis=a, ui_mode=AC.COACH_MODE)
    assert numerals(data["insights"]["text"]) == numerals(coach["insights"]["text"])


def test_24_a_failed_rewrite_still_answers_with_the_facts():
    a, ya, ba, bundles = _pair()
    if not a:
        return
    out = AC.coach("How did the yellow player move?", _players(), [ya],
                   quality=MQ.policy_state(), analysis=a)
    assert out["response"]["text"], "the reader must always get an answer"
    if out["status"] == "VALIDATION_FAILED":
        assert out["response"]["source"] == AC.SOURCE_DETERMINISTIC
        assert out["response"]["text"] == out["insights"]["text"]


def test_25_no_path_shows_a_verification_error():
    a, ya, ba, bundles = _pair()
    if not a:
        return
    for question in ("How did the yellow player move?",
                     "Where did the yellow player spend most time?",
                     "How reliable is this analysis?"):
        out = AC.coach(question, _players(), [ya], quality=MQ.policy_state(),
                       analysis=a)
        assert "could not be verified" not in out["response"]["text"]
        assert out["response"]["text"].strip()


def test_26_an_absent_model_still_answers():
    from streamlit_app.services.ai_coach import coach_service as CS
    a, ya, ba, bundles = _pair()
    if not a:
        return
    original = CS.DECLARED_DIGEST
    try:
        CS.DECLARED_DIGEST = "0" * 32
        out = CS.coach("How did the yellow player move?", _players(), [ya],
                       quality=MQ.policy_state(), analysis=a)
    finally:
        CS.DECLARED_DIGEST = original
    assert out["status"] == CS.MODEL_IDENTITY_MISMATCH
    assert out["response"]["text"] == out["insights"]["text"]
    assert out["response"]["model_used"] is False
    assert out["model"]["fallback_model"] == "REFUSED"


def test_27_a_comparison_is_never_rewritten_by_the_model():
    a, ya, ba, bundles = _pair()
    if not a:
        return
    block, comparability = _comparison(ya, ba)
    out = AC.coach("Compare the yellow player and black player", _players(True),
                   [ya, ba], block, comparability, MQ.policy_state(), analysis=a)
    assert out["response"]["model_used"] is False
    assert out["validation"] is None


def test_28_a_refusal_offers_what_the_system_can_do():
    a, ya, ba, bundles = _pair()
    if not a:
        return
    out = AC.coach("Who is the better player?", _players(), [ya], analysis=a)
    assert out["status"] == "REFUSED"
    text = out["response"]["text"]
    assert "cannot determine" in text or "cannot answer" in text
    assert "I can compare measured movement distance" in text


# ==================================================== 5. the §22 scenario
def test_29_the_stated_scenario_produces_the_expected_sentences():
    a, ya, ba, bundles = _pair()
    if not a:
        return
    block, comparability = _comparison(ya, ba)
    out = AC.coach("Compare the yellow player and black player", _players(True),
                   [ya, ba], block, comparability, MQ.policy_state(), analysis=a)
    text = out["response"]["text"]
    assert "Yellow Shirt player recorded 19.56 m" in text
    assert "Black Shirt player recorded 19.14 m" in text
    assert "The measured difference was 0.43 m." in text
    # Checked through the guard, which strips the fixed denial sentences first. A raw
    # word scan flagged the closing disclaimer for containing "tactics" - the same
    # disclaimer-scanning trap the guard itself was fixed for.
    assert not AC.guard_hits(text), AC.guard_hits(text)
    claims = text.replace(AC.CLOSING, "").lower()
    for word in ("better", "impressive", "excellent", "skilled", "struggled"):
        assert word not in claims, word


def test_30_no_ranking_claim_appears_anywhere_in_the_scenario():
    a, ya, ba, bundles = _pair()
    if not a:
        return
    block, comparability = _comparison(ya, ba)
    out = AC.coach("Compare the yellow player and black player", _players(True),
                   [ya, ba], block, comparability, MQ.policy_state(), analysis=a)
    for phrase in ("yellow player is better", "performed better", "is more skilled",
                   "is weaker"):
        assert phrase not in out["response"]["text"].lower()


# ==================================================== 6. interpretation
def test_31_every_interpreted_metric_states_what_it_does_not_show():
    """The second half is the point: a number invites an inference that nothing stops."""
    for card_key, entry in AC.INTERPRETATIONS.items():
        assert entry["shows"], card_key
        assert entry["does_not_show"], card_key


def test_32_court_coverage_denies_the_obvious_wrong_reading():
    entry = AC.interpret("court_coverage")
    assert "control" in entry["does_not_show"].lower()


def test_33_an_unknown_metric_is_not_given_an_invented_meaning():
    entry = AC.interpret("no_such_metric")
    assert entry["known"] is False
    assert "No public explanation is declared" in entry["shows"]


def test_34_insight_cards_carry_value_status_and_explanation():
    a, ya, ba, bundles = _pair()
    if not a:
        return
    for card in AC.insight_cards(ya):
        for field in ("label", "value", "status", "shows", "does_not_show"):
            assert card[field] is not None, (card["card_key"], field)
        if not card["available"]:
            assert card["value"] == "Not available"


# ==================================================== 7. suggestions
def test_35_a_suggestion_is_offered_only_when_it_can_be_answered():
    """A button whose only possible answer is "that metric is missing" teaches the user
    the tool is broken."""
    bundle = {"name": {"track_id": "track_9"}, "cells": {
        "movement_distance": {"value": None, "evidence_status": "MISSING",
                              "evidence_id": "e"},
        "average_speed": {"value": 2.1, "unit": "meters_per_second",
                          "evidence_status": "MEASURED", "evidence_id": "e2"}}}
    keys = {s["card_key"] for s in AC.suggest_questions("Track 9", bundle)}
    assert "average_speed" in keys
    assert "movement_distance" not in keys


def test_36_a_comparison_suggestion_appears_only_with_a_second_player():
    a, ya, ba, bundles = _pair()
    if not a:
        return
    alone = AC.suggest_questions(LABEL_A, ya)
    paired = AC.suggest_questions(LABEL_A, ya, comparable_with=LABEL_B)
    assert not any(s["category"] == "Compare Players" for s in alone)
    assert any(s["category"] == "Compare Players" for s in paired)


def test_37_suggestions_never_ask_an_unanswerable_question():
    a, ya, ba, bundles = _pair()
    if not a:
        return
    for suggestion in AC.suggest_questions(LABEL_A, ya):
        assert AC.classify(suggestion["question"])["mode"] != AC.REFUSED, suggestion


# ==================================================== 8. chart linking
def test_38_a_chart_action_changes_no_value():
    action = AC.highlight_comparison(LABEL_A, LABEL_B, "movement_distance")
    assert "never changes a value" in action["values_unchanged"]
    assert set(action) == {"action", "players", "metric", "values_unchanged"}


def test_39_a_comparison_answer_links_to_a_comparison_chart():
    action = AC.chart_from_answer(AC.PLAYER_COMPARISON_COACH, [LABEL_A, LABEL_B],
                                  ["movement_distance"])
    assert action["action"] == "HIGHLIGHT_COMPARISON"
    assert "Movement Distance" in AC.chart_button_label(action)


def test_40_an_answer_implying_no_chart_returns_none():
    """A default focus would look like part of the answer."""
    assert AC.chart_from_answer(AC.LIMITATIONS_COACH, [], []) is None


# ==================================================== 9. match insights
def test_41_match_insights_count_tracks_not_players():
    a, ya, ba, bundles = _pair()
    if not a:
        return
    text = AC.match_summary(bundles)["text"]
    assert "track(s) were detected" in text
    assert "player(s) were detected" not in text


def test_42_match_insights_state_what_they_cannot_settle():
    a, ya, ba, bundles = _pair()
    if not a:
        return
    text = AC.match_summary(bundles)["text"]
    assert "cannot determine which player is better overall" in text
    assert AC.CLOSING in text


def test_43_match_insights_make_no_ranking():
    a, ya, ba, bundles = _pair()
    if not a:
        return
    assert not AC.guard_hits(AC.match_summary(bundles)["text"])


# ==================================================== 10. the rewrite prompt
def test_44_the_prompt_asks_for_a_rewrite_not_an_answer():
    prompt = AC.REWRITE_PROMPT
    assert "Rewrite the FACTS" in prompt
    assert "Use ONLY the facts given" in prompt
    assert "Do not add numbers" in prompt


def test_45_the_question_is_absent_from_the_rewrite_prompt():
    """Including it invites the model to answer again rather than rephrase."""
    a, ya, ba, bundles = _pair()
    if not a:
        return
    insights = AC.build_insights(AC.MOVEMENT_COACH, _players(), [ya])
    built = AC.build_rewrite_prompt(insights)
    assert "QUESTION" not in built
    assert "FACTS:" in built


def test_46_the_prompt_lists_the_forbidden_words():
    for word in ("better", "impressive", "excellent", "consistent", "struggled"):
        assert word in AC.REWRITE_PROMPT, word


# ==================================================== 11. isolation
def test_47_the_coach_modifies_no_bundle():
    a, ya, ba, bundles = _pair()
    if not a:
        return
    before = json.dumps(bundles, sort_keys=True, default=str)
    AC.coach("How did the yellow player move?", _players(), [ya],
             quality=MQ.policy_state(), analysis=a)
    AC.match_summary(bundles)
    assert json.dumps(bundles, sort_keys=True, default=str) == before


def test_48_the_new_modules_import_no_pipeline_code():
    for name in ("insight_engine", "insight_rules", "insight_templates",
                 "metric_interpreter", "coach_questions", "coach_fallback",
                 "response_validator", "chart_context"):
        src = io.open(os.path.join(ROOT, "streamlit_app", "services", "ai_coach",
                                   f"{name}.py"), encoding="utf-8").read()
        for forbidden in ("import cv2", "ultralytics", "import torch",
                          "from src.components"):
            assert forbidden not in src, (name, forbidden)


def test_49_no_fact_or_response_carries_an_evidence_id():
    a, ya, ba, bundles = _pair()
    if not a:
        return
    out = AC.coach("How did the yellow player move?", _players(), [ya],
                   quality=MQ.policy_state(), analysis=a)
    blob = json.dumps({"facts": out["insights"]["facts"],
                       "response": out["response"]}, default=str)
    assert "ev_" not in blob and "pia_" not in blob


# ==================================================== 12. UI
def test_50_the_page_offers_both_modes_and_says_they_share_evidence():
    src = io.open(os.path.join(ROOT, "streamlit_app", "pages", "07_🤖_AI_Coach.py"),
                  encoding="utf-8").read()
    assert "DATA_MODE" in src and "COACH_MODE" in src
    assert "cannot change a number" in src


def test_51_the_page_shows_insight_cards_and_match_insights():
    src = io.open(os.path.join(ROOT, "streamlit_app", "pages", "07_🤖_AI_Coach.py"),
                  encoding="utf-8").read()
    assert "Insight Cards" in src and "Match Insights" in src
    assert "does_not_show" in src


def test_52_advanced_details_holds_the_facts_and_the_rejected_rewrite():
    src = io.open(os.path.join(ROOT, "streamlit_app", "pages", "07_🤖_AI_Coach.py"),
                  encoding="utf-8").read()
    advanced = src.rsplit("Advanced Details", 1)[1]
    assert "Deterministic facts" in advanced
    assert "Rejected rewrite" in advanced
    before = src.rsplit("Advanced Details", 1)[0]
    assert "rejected_text" not in before


if __name__ == "__main__":
    from src.tests._runner import main
    main(dict(globals()), "coach_insights")
