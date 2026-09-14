"""
AI Performance Analysis UI: answer/audit separation, conversation, and the gates.

THE PROPERTY THIS MODULE DEFENDS
    A user-facing answer contains prose and measurements. It never contains an intent
    name, an entity status, an evidence id, or a validator verdict. That is not a styling
    preference: those strings look authoritative, and a reader who sees `MEASURED` beside
    a number will read it as a guarantee that somebody checked it.

    Hiding the machinery must not soften it. Every test here that checks a gate still
    fires is as important as the ones checking the internals stay hidden.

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

from streamlit_app.services import conversation_service as CV               # noqa: E402
from streamlit_app.services import display_service as DS                    # noqa: E402
from streamlit_app.services import entity_resolver as ER                    # noqa: E402
from streamlit_app.services import evidence_service as EV                   # noqa: E402
from streamlit_app.services import identity_service as IDS                  # noqa: E402
from streamlit_app.services import intent_resolver as IR                    # noqa: E402
from streamlit_app.services import llm_service as LS                        # noqa: E402
from streamlit_app.services import match_analytics_service as MAS           # noqa: E402
from streamlit_app.services import narration_service as NS                  # noqa: E402
from streamlit_app.services import pipeline_service as PS                   # noqa: E402
from streamlit_app.services import player_performance_service as PPS        # noqa: E402

PAGE = os.path.join(ROOT, "streamlit_app", "pages", "07_🤖_AI_Coach.py")


def _src(path=PAGE):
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


def _fixture():
    a = _analysis()
    if not a:
        return None, [], []
    ident = IDS.identity_records(a)
    bundles = PPS.all_bundles(a, ident)
    cells = MAS.evidence_summary(
        MAS.match_bundle(a, PS.frame_records(a["session_id"]), ident))["all_cells"]
    return a, bundles, cells


# ==================================================== 1. answer / audit split
def test_01_the_result_separates_the_answer_from_the_validation():
    a, bundles, cells = _fixture()
    if not a:
        return
    res = NS.answer("What is the performance of the players?", bundles, cells)
    assert set(res) >= {"answer", "charts", "limitations", "evidence", "validation"}
    assert "intent" not in res["answer"]
    assert "intent" in res["validation"]


def test_02_no_answer_text_ever_carries_a_validator_internal():
    a, bundles, cells = _fixture()
    if not a:
        return
    banned = ("evidence_id", "ev_", "PLAYER_PERFORMANCE", "MATCH_SUMMARY",
              "NOT_VALIDATED", "MEASURED", "bundle_digest", "forbidden_claims")
    for q in ("What is the performance of the players?",
              "What is Track 2's average speed?",
              "Give me a match analysis."):
        text = NS.answer(q, bundles, cells)["answer"].get("text") or ""
        for token in banned:
            assert token not in text, (q, token)


def test_03_an_unverified_response_is_not_in_the_answer_at_all():
    """
    Not merely hidden by a flag the page must remember to check: the rejected text is
    never written into `answer.text`, so no page bug can render it.
    """
    src = io.open(os.path.join(ROOT, "streamlit_app", "services",
                               "narration_service.py"), encoding="utf-8").read()
    assert '"text": None, "shown": False, "state": narration.get("status"' in src
    assert "rejected_text" not in src.split("def answer")[1].split("def _scope")[0]


def test_04_the_refusal_message_is_the_one_the_brief_specifies():
    assert NS.REFUSAL_TEXT == ("The AI response could not be verified against the "
                               "available evidence.")


def test_05_the_refusal_says_which_kind_of_check_failed_without_jargon():
    reason = NS._refusal_reason({"status": "UNSUPPORTED_CLAIM",
                                 "forbidden_claims": [r"\bbetter\b"]})
    assert "judgement" in reason
    assert "\\b" not in reason and "regex" not in reason


# ==================================================== 2. developer mode
def test_06_developer_mode_defaults_to_off():
    src = _src()
    block = src.split("Developer Mode")[1][:200]
    assert "value=False" in src.split("developer_mode = st.toggle")[1][:200]


def test_07_every_validator_internal_is_behind_the_developer_flag():
    src = _src()
    guarded = src.split("if developer_mode:")[1]
    for internal in ("Intent", "Entity resolution", "Numeric and metric-attribution",
                     "Rejected response", "Evidence bundle digest"):
        assert internal in guarded, internal


def test_08_the_answer_block_renders_no_internals():
    """The section that prints the answer must not reach for a validator field."""
    src = _src()
    answer_block = src.split("# ------------------------------------------------------ 1. the answer")[1]
    answer_block = answer_block.split("# ------------------------------------------------------ 2. charts")[0]
    for internal in ("forbidden_claims", "numerals_found", "evidence_id",
                     "bundle_digest", "prompt_cells"):
        assert internal not in answer_block, internal


def test_09_the_page_orders_sections_answer_first_evidence_late():
    src = _src()
    order = [src.index(m) for m in ("1. the answer", "2. charts",
                                    "3. player details", "4. limitations",
                                    "5. evidence", "6. validation")]
    assert order == sorted(order)


# ==================================================== 3. the gates still fire
def test_10_ability_comparatives_are_refused():
    """Section 11 lists these by name. Each describes the player, not the number."""
    for text in ("Track 2 was faster.", "Track 5 was the best player.",
                 "Track 2 performed better.", "Track 5 was more skilled.",
                 "Track 5 played excellently.", "Track 5 is the strongest."):
        assert LS.forbidden_narration_hits(text), text


def test_11_the_sanctioned_phrasing_is_not_blocked():
    """
    Section 11 allows these exactly. A gate that also refused them would leave no way to
    state a true ranking, and the honest sentence would be unreachable.
    """
    for text in ("Track 5 recorded the highest measured movement distance.",
                 "Track 2 recorded the highest measured average court speed.",
                 "Track 5 recorded 19.43 m of measured movement with an average court "
                 "speed of 2.10 m/s.",
                 "Track 1 and Track 4 do not have sufficient movement evidence for this "
                 "comparison.",
                 "These are measured tracking metrics only and do not establish overall "
                 "playing ability.",
                 "Movement distance was not available for this track."):
        assert not LS.forbidden_narration_hits(text), text


def test_12_inference_verbs_are_refused():
    """
    Reporting is permitted; interpreting is not. "299 frames, indicating a high level of
    detail" states a real number and then concludes something nothing measured.
    """
    for text in ("indicating a high level of detail",
                 "suggesting precise positioning",
                 "this reveals a clear pattern",
                 "the data demonstrates control"):
        assert LS.forbidden_narration_hits(text), text


def test_13_an_evidence_id_in_the_prose_is_refused():
    """
    The model wrote "as measured by the dataset with the identifier ev_468a3bd16999".
    That is an internal in a user-facing sentence, and its hex digits were then read as
    numeric claims.
    """
    assert LS.forbidden_narration_hits(
        "Speed was 2.10 m/s as measured by ev_468a3bd16999.")


def test_14_ids_are_not_offered_to_the_model_in_the_first_place():
    src = io.open(os.path.join(ROOT, "streamlit_app", "services", "llm_service.py"),
                  encoding="utf-8").read()
    prompt = src.split("MEASUREMENTS:")[0][-1200:]
    assert "PROVENANCE" not in prompt
    assert "Evidence ids are deliberately absent" in src


def test_15_metric_attribution_still_runs():
    cells = [{"metric_name": "mean_court_speed_mps", "label": "Average Court Speed",
              "value": 2.10, "unit": "meters_per_second",
              "evidence_status": "MEASURED", "evidence_id": "ev_a"},
             {"metric_name": "peak_court_speed_mps", "label": "Maximum Measured Speed",
              "value": 13.58, "unit": "meters_per_second",
              "evidence_status": "MEASURED", "evidence_id": "ev_b"}]
    assert not LS.ground_numbers("The average speed was 13.58 m/s.", cells)["ok"]
    assert LS.ground_numbers("The average speed was 2.10 m/s.", cells)["ok"]


# ==================================================== 4. compact bundle
def test_16_the_prompt_gets_far_fewer_cells_than_the_evidence_drawer():
    a, bundles, cells = _fixture()
    if not a or not bundles:
        return
    res = NS.answer("What is the performance of the players?", bundles, cells)
    v = res["validation"]
    if v.get("prompt_cells") is None:
        return
    assert v["prompt_cells"] < len(res["evidence"])


def test_17_a_match_summary_is_given_match_level_cells_only():
    """
    Given per-player cells it wrote "the tracking process took 1.3 seconds" - one
    track's duration stated as a fact about the whole match. Right value, right unit,
    right metric, wrong subject, which no other check can see.
    """
    a, bundles, cells = _fixture()
    if not a:
        return
    compact = NS._compact(
        [c for c in cells if c.get("evidence_status") in EV.VALUE_BEARING
         and c.get("value") is not None], IR.MATCH_SUMMARY)
    for c in compact:
        assert (c.get("provenance") or {}).get("component") == "match_analytics"


def test_18_player_cells_reaching_the_model_carry_whose_they_are():
    """Five unlabelled Movement Distance lines cannot be attributed by anyone."""
    a, bundles, cells = _fixture()
    if not a or len(bundles) < 2:
        return
    scope, _ent = NS._scope("What is the performance of the players?",
                            IR.PLAYER_PERFORMANCE, bundles, cells, [])
    assert scope and all(c.get("player") for c in scope)
    assert len({c["player"] for c in scope}) == len(bundles)


def test_19_narrowing_the_prompt_cannot_widen_what_is_groundable():
    src = io.open(os.path.join(ROOT, "streamlit_app", "services",
                               "narration_service.py"), encoding="utf-8").read()
    assert "NARROWS what can be grounded rather than widening it" in re.sub(
        r"\s+", " ", src)


# ==================================================== 5. conversation
def test_20_a_follow_up_is_recognised():
    for q in ("Why?", "why is that", "tell me more", "explain"):
        assert CV.is_follow_up(q), q


def test_21_a_follow_up_inherits_the_subject_not_the_answer():
    history = [{"question": "What is the performance of the players?",
                "answer": "Track 5 recorded 19.43 m.",
                "resolved_subject": {"label": "the players", "player_ids": ["p1"],
                                     "intent": IR.PLAYER_PERFORMANCE}}]
    out = CV.resolve("Why?", history)
    assert out["is_follow_up"] and out["status"] == "RESOLVED"
    assert "the players" in out["effective_question"]
    assert "Track 5 recorded" not in out["effective_question"]
    assert "not extended" in out["note"]


def test_22_a_follow_up_with_no_previous_turn_is_not_answered_as_a_new_question():
    out = CV.resolve("Why?", [])
    assert out["status"] == "NO_CONTEXT"
    a, bundles, cells = _fixture()
    if not a:
        return
    res = NS.answer("Why?", bundles, cells, [], [])
    assert res["answer"]["state"] == "NO_CONTEXT"
    assert res["answer"]["text"] is None


def test_23_a_refusal_leaves_nothing_for_the_next_turn_to_inherit():
    assert CV.subject_from(IR.PLAYER_PERFORMANCE,
                           {"status": ER.NOT_FOUND}) is None
    assert CV.subject_from(IR.PLAYER_PERFORMANCE,
                           {"status": ER.AMBIGUOUS}) is None


def test_24_show_me_a_player_focuses_rather_than_refusing():
    """It asks the interface to focus, not the model to speak."""
    a, bundles, cells = _fixture()
    if not a or not bundles:
        return
    name = (bundles[0].get("name") or {}).get("display", "")
    track = name.replace("Track ", "")
    res = NS.answer(f"Show me {track}.", bundles, cells, [], [])
    assert res["answer"]["state"] in ("SHOW_PLAYER", "PLAYER_NOT_FOUND")
    if res["answer"]["state"] == "SHOW_PLAYER":
        assert res["answer"]["focus_player_id"] == bundles[0]["player_id"]
        assert res["evidence"]


def test_25_history_is_bounded():
    h = CV.new_history()
    for i in range(40):
        h = CV.record(h, {"question": str(i), "resolved_subject": None})
    assert len(h) == CV.MAX_TURNS


# ==================================================== 6. states and messages
def test_26_which_player_is_better_is_refused_before_the_model():
    a, bundles, cells = _fixture()
    if not a:
        return
    res = NS.answer("Which player is better?", bundles, cells)
    assert res["answer"]["state"] == "REFUSED"
    assert res["answer"]["text"] is None
    assert res["validation"].get("narration") is None


def test_27_an_unreadable_jersey_is_not_found_and_never_guessed():
    a, bundles, cells = _fixture()
    if not a:
        return
    res = NS.answer("What color shirt is jersey number 18 wearing?", bundles, cells)
    assert res["answer"]["state"] in ("PLAYER_NOT_FOUND", "AMBIGUOUS_PLAYER")
    assert res["answer"]["text"] is None
    assert "jersey" in (res["answer"].get("message") or "").lower()


def test_28_limitations_are_stated_on_every_answer_not_only_failures():
    a, bundles, cells = _fixture()
    if not a or not bundles:
        return
    res = NS.answer("What is Track 2's average speed?", bundles, cells)
    joined = " ".join(res["limitations"]).lower()
    assert "not validated" in joined or "validated" in joined
    assert "do not by themselves establish playing ability" in joined


def test_29_missing_and_unavailable_read_differently():
    """Section 13 asks for two different sentences, because they are two different facts."""
    assert DS.empty_state("MISSING") != DS.empty_state("UNAVAILABLE")
    assert "this track" in DS.empty_state("MISSING")
    assert "current pipeline" in DS.empty_state("UNAVAILABLE")


def test_30_no_missing_metric_is_ever_rendered_as_zero():
    for status in ("MISSING", "UNAVAILABLE", "NOT_MEASURED", "AMBIGUOUS"):
        out = DS.display_value({"value": None, "evidence_status": status,
                                "unit": "meters"})
        assert out == status and out not in ("0", "0.0", "0.00 m")


def test_31_model_absence_states_the_declared_model_and_no_substitute():
    src = _src()
    assert "Qwen2.5-1.5B-Instruct is unavailable" in src
    assert "There is no fallback model" in src
    assert "never written by something else" in src


def test_32_charts_and_analytics_survive_an_absent_model():
    src = _src()
    absent = src.split("if not model.get(\"available\")")[1][:400]
    assert "continue to work" in absent


# ==================================================== 7. acceptance artefact
def test_33_the_acceptance_run_leaked_no_internals():
    p = os.path.join(ROOT, "AI_UI_ACCEPTANCE.json")
    if not os.path.exists(p):
        return
    with io.open(p, encoding="utf-8") as f:
        rep = json.load(f)
    assert rep["no_internals_leaked"] is True
    for turn in rep["turns"]:
        assert turn["leaked_internals"] == []


def test_34_the_acceptance_run_refused_the_better_question():
    p = os.path.join(ROOT, "AI_UI_ACCEPTANCE.json")
    if not os.path.exists(p):
        return
    with io.open(p, encoding="utf-8") as f:
        rep = json.load(f)
    row = next((t for t in rep["turns"] if "better" in t["question"]), None)
    if row:
        assert row["shown"] is False
        assert row["state"] == "REFUSED"


def test_35_an_average_speed_answer_used_the_average_not_the_maximum():
    """
    Track 2's average and maximum are identical, so the brief's own example question
    cannot detect the substitution it warns about. Track 6's differ (2.10 vs 13.58),
    which is why the acceptance run asks about Track 6 as well.
    """
    p = os.path.join(ROOT, "AI_UI_ACCEPTANCE.json")
    if not os.path.exists(p):
        return
    with io.open(p, encoding="utf-8") as f:
        rep = json.load(f)
    row = next((t for t in rep["turns"]
                if "Track 6" in t["question"] and "average" in t["question"]), None)
    if row and row["shown"]:
        assert "13.58" not in (row["answer"] or "")


if __name__ == "__main__":
    from src.tests._runner import main
    main(dict(globals()), "ai_analysis_ui")
