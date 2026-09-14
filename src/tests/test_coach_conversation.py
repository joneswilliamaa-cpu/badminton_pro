"""
The conversational coach: an interactive surface over an untouched deterministic core.

THE ORDER IS THE SAFETY PROPERTY
    intent → context → resolution → availability → answer → optional rewrite

    Each stage can stop the pipeline, and every stop happens BEFORE a language model is
    reachable. That is what makes "who is fitter?" safe: not that the model declines, but
    that the model is never asked. A 1.5B model asked an unanswerable question answers it
    fluently, and a fluent answer to an unanswerable question is indistinguishable from a
    real one.

WHY SO MANY TESTS ASSERT A NEGATIVE
    The failures here look like successes. A suggested question for a metric that was
    never measured looks helpful until it is pressed. A pronoun resolved to a plausible
    player produces a correct-looking paragraph about the wrong person. A refusal rendered
    as an error reads as a broken system rather than an honest one.

Additive. No existing test or assertion is modified by this module.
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

from streamlit_app.services import coach_conversation_service as CC        # noqa: E402
from streamlit_app.services import coach_intelligence as CINT              # noqa: E402
from streamlit_app.services import coach_question_router as ROUTE          # noqa: E402
from streamlit_app.services import coach_suggestions as SUG                # noqa: E402
from streamlit_app.services import comparability as CP                     # noqa: E402
from streamlit_app.services import dashboard_state as DSTATE               # noqa: E402
from streamlit_app.services import measurement_quality as MQ               # noqa: E402
from streamlit_app.services import player_display_service as PDS           # noqa: E402
from streamlit_app.services import player_performance_service as PPS       # noqa: E402
from streamlit_app.services import player_reference_resolver as PRR        # noqa: E402
from streamlit_app.services import report_service as RS                    # noqa: E402
from streamlit_app.services.ai_coach import coaching_modes as CM           # noqa: E402
from streamlit_app.services.ai_coach import response_validator as RV       # noqa: E402
from streamlit_app.dashboard.components import navigation as NAV           # noqa: E402

APP_DIR = os.path.join(ROOT, "streamlit_app")
DASH = os.path.join(APP_DIR, "dashboard")
APP = os.path.join(DASH, "app.py")
MODULE = os.path.join(DASH, "pillars", "coach_dashboard.py")
ROUTER = os.path.join(APP_DIR, "services", "coach_question_router.py")
SUGGEST = os.path.join(APP_DIR, "services", "coach_suggestions.py")
CONVO = os.path.join(APP_DIR, "services", "coach_conversation_service.py")

CLIP = "gggg7777"
VIDEO_A = {"session_id": "cv_a", "video": f"C:/clips/{CLIP}.mp4", "players": []}
VIDEO_B = {"session_id": "cv_b", "video": "C:/clips/hhhh8888.mp4", "players": []}
ANALYSIS_2 = {"session_id": "cv_a2", "video": f"C:/clips/{CLIP}.mp4", "players": []}
TRACKS = ["track_1", "track_2", "track_3", "track_4"]

REFUSED_QUESTIONS = ("Who is the better player?", "Who is fitter?",
                     "Who has better technique?", "What are their tactics?",
                     "Who has the best stamina?", "Who won the match?")


def _src(path):
    with io.open(path, encoding="utf-8") as handle:
        return handle.read()


def _code_only(path):
    """Source with docstrings and comments stripped. Prose is not a call."""
    text = _src(path)
    spans = []
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) \
                and isinstance(node.value.value, str):
            spans.append((node.lineno, node.end_lineno))
    keep = [line for number, line in enumerate(text.splitlines(), 1)
            if not any(start <= number <= end for start, end in spans)]
    return "\n".join(line for line in keep if not line.strip().startswith("#"))


def _analysis():
    best = None
    for path in sorted(glob.glob(os.path.join(ROOT, "outputs", "analysis", "*.json"))):
        with io.open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        if data.get("declared_sport") == "badminton" and data.get("players"):
            best = data
    return best


def _clean(analysis, tracks=TRACKS):
    for track in tracks:
        PDS.clear_name(analysis, track)


def _name(analysis, track, name):
    result = PDS.assign_name(analysis, track, name)
    assert result["saved"], f"the names file could not be written: {result}"
    return result


def _labels(analysis=None, tracks=TRACKS):
    return PDS.resolve_all(analysis or VIDEO_A, tracks)


def _cell(value, status="MEASURED", unit="meters", evidence="ev_c"):
    return {"value": value, "unit": unit, "evidence_status": status,
            "evidence_id": evidence}


def _bundle(cells, track="track_1", display="Track 1"):
    return {"name": {"track_id": track, "display": display}, "cells": dict(cells)}


def _apptest(section="overview", state=None):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(APP, default_timeout=900)
    at.session_state[NAV.STATE_KEY] = section
    for key, value in (state or {}).items():
        at.session_state[key] = value
    at.run()
    return at


def _md(at):
    return [m.value for m in at.markdown
            if isinstance(m.value, str) and "dashboard.css" not in m.value]


def _captions(at):
    return [c.value for c in at.caption if isinstance(c.value, str)]


def _all_text(at):
    return " ".join(_md(at) + _captions(at))


def _named_analysis():
    """The live analysis with two players named, and the tracks, for teardown."""
    analysis = _analysis()
    if not analysis:
        return None, [], {}
    bundles = PPS.all_bundles(analysis)
    tracks = [(b.get("name") or {}).get("track_id") for b in bundles]
    _clean(analysis, tracks)
    _name(analysis, tracks[0], "Aarav")
    _name(analysis, tracks[1], "Veer")
    return analysis, tracks, PDS.resolve_all(analysis, tracks)


# ============================================================ 1. SUGGESTIONS
def test_01_only_questions_the_data_can_answer_are_suggested():
    full = _bundle({"movement_distance": _cell(29.0), "average_speed": _cell(12.0)})
    keys = [item["card_key"] for item in SUG.for_player("Aarav", full)]
    assert "movement_distance" in keys
    assert "average_speed" in keys


def test_02_a_missing_metric_produces_no_question_about_it():
    """
    A button reading "How far did Aarav move?" promises the system knows. Pressing it and
    being told the metric is missing is worse than never offering it.
    """
    gone = _bundle({"movement_distance": _cell(None, "MISSING"),
                    "average_speed": _cell(12.0)})
    questions = " ".join(item["question"] for item in SUG.for_player("Aarav", gone))
    assert "How far" not in questions
    assert "movement_distance" not in [i["card_key"] for i in SUG.for_player("Aarav",
                                                                             gone)]
    # The metric that IS available still produces its question, so the gating removes
    # the unanswerable one rather than the whole panel.
    assert "average measured speed" in questions.lower(), questions


def test_03_an_unavailable_metric_is_not_offered_for_comparison():
    full = _bundle({"movement_distance": _cell(29.0), "average_speed": _cell(12.0)})
    partial = _bundle({"movement_distance": _cell(None, "UNAVAILABLE"),
                       "average_speed": _cell(11.0)}, track="track_2")
    questions = [i["question"] for i in SUG.for_comparison("Aarav", "Veer", full,
                                                           partial)]
    joined = " ".join(questions).lower()
    assert "movement distance" not in joined
    assert "average speed" in joined


def test_04_no_ability_question_is_ever_suggested():
    """
    The coach refuses these correctly. They are also never OFFERED: a suggested question
    is a promise that an answer exists, and offering one the system exists to refuse
    teaches the reader the system is evasive rather than that the measurement is absent.
    """
    full = _bundle({"movement_distance": _cell(29.0), "average_speed": _cell(12.0),
                    "court_coverage": _cell(0.16)})
    suggestions = (SUG.for_player("Aarav", full)
                   + SUG.for_comparison("Aarav", "Veer", full, full))
    for item in suggestions:
        assert not SUG.is_refused(item["question"]), item["question"]
        lowered = item["question"].lower()
        for banned in ("better", "fitter", "technique", "tactic", "stronger",
                       "who won"):
            assert banned not in lowered, item["question"]


def test_05_the_ban_is_the_coachs_own_definition_of_unsupported():
    """One definition, so a topic that becomes refusable stops being suggested at once."""
    code = _code_only(SUGGEST)
    assert "CM.classify(" in code
    for question in REFUSED_QUESTIONS:
        assert SUG.is_refused(question), question


def test_06_a_court_question_is_offered_only_when_positions_exist():
    full = _bundle({"movement_distance": _cell(29.0)})
    without = " ".join(i["question"] for i in SUG.for_player("Aarav", full, None))
    with_pos = " ".join(i["question"]
                        for i in SUG.for_player("Aarav", full, {"samples": 57}))
    assert "court" not in without.lower()
    assert "court" in with_pos.lower()


# ============================================================ 2. PLAYER RESOLUTION
def test_07_a_typed_name_routes_to_its_track():
    analysis, tracks, labels = _named_analysis()
    if not analysis:
        return
    try:
        routed = ROUTE.route("How did Aarav perform?", analysis, labels,
                             PPS.all_bundles(analysis))
        assert routed["status"] == ROUTE.OK
        assert routed["tracks"] == [tracks[0]]
        assert routed["labels"] == ["Aarav"]
    finally:
        _clean(analysis, tracks)


def test_08_a_default_label_routes():
    routed = ROUTE.route("How did Player 3 perform?", VIDEO_A, _labels(VIDEO_A))
    assert routed["resolution"]["references"][0]["resolved_by"] == \
        PRR.DEFAULT_PLAYER_LABEL


def test_09_a_track_id_routes_without_becoming_the_label():
    routed = ROUTE.route("How did track_2 do?", VIDEO_A, _labels(VIDEO_A))
    reference = routed["resolution"]["references"][0]
    assert reference["track_id"] == "track_2"
    assert not str(reference["label"]).lower().startswith("track")


def test_10_an_appearance_reference_routes_through_the_central_resolver():
    code = _code_only(ROUTER)
    assert "PRR.resolve(" in code
    for bypass in ("VD.resolve(", "PR.resolve(", "appearance_search"):
        assert bypass not in code, bypass


def test_11_duplicate_names_stop_the_pipeline_before_the_model():
    analysis = _analysis()
    if not analysis:
        return
    bundles = PPS.all_bundles(analysis)
    tracks = [(b.get("name") or {}).get("track_id") for b in bundles]
    _clean(analysis, tracks)
    try:
        _name(analysis, tracks[0], "Aarav")
        _name(analysis, tracks[2], "Aarav")
        routed = ROUTE.route("How did Aarav perform?", analysis,
                             PDS.resolve_all(analysis, tracks), bundles)
        assert routed["status"] == ROUTE.NEEDS_SELECTION
        assert routed["reaches_model"] is False
        assert routed["tracks"] == []
    finally:
        _clean(analysis, tracks)


def test_12_an_explicit_selection_unblocks_the_question():
    analysis = _analysis()
    if not analysis:
        return
    bundles = PPS.all_bundles(analysis)
    tracks = [(b.get("name") or {}).get("track_id") for b in bundles]
    _clean(analysis, tracks)
    try:
        _name(analysis, tracks[0], "Aarav")
        _name(analysis, tracks[2], "Aarav")
        routed = ROUTE.route("How did Aarav perform?", analysis,
                             PDS.resolve_all(analysis, tracks), bundles,
                             confirmed=[tracks[0]])
        assert routed["status"] == ROUTE.OK
        assert routed["tracks"] == [tracks[0]]
    finally:
        _clean(analysis, tracks)


def test_13_the_router_never_picks_between_candidates():
    code = _code_only(ROUTER)
    for shortcut in ("references[0]", "matches[0]", "sorted(", "min(", "max(",
                     "best"):
        assert shortcut not in code, shortcut


# ============================================================ 3. CONVERSATION CONTEXT
def test_14_a_pronoun_resolves_to_the_previous_player():
    analysis, tracks, labels = _named_analysis()
    if not analysis:
        return
    try:
        context = CC.remember(analysis, [tracks[0]], "movement_distance", "MOVEMENT")
        expanded = CC.expand("What about his movement?", context, analysis, labels)
        assert expanded["status"] == CC.RESOLVED
        assert expanded["question"] == "What about Aarav's movement?"
    finally:
        _clean(analysis, tracks)


def test_15_a_follow_up_comparison_keeps_the_remembered_player():
    """The brief's own example: "Compare him with Veer" is Aarav and Veer."""
    analysis, tracks, labels = _named_analysis()
    if not analysis:
        return
    try:
        context = CC.remember(analysis, [tracks[0]], "movement_distance", "MOVEMENT")
        routed = ROUTE.route("Compare him with Veer.", analysis, labels,
                             PPS.all_bundles(analysis), context=context)
        assert routed["question"] == "Compare Aarav with Veer."
        assert routed["tracks"] == [tracks[0], tracks[1]]
        assert routed["labels"] == ["Aarav", "Veer"]
    finally:
        _clean(analysis, tracks)


def test_16_a_pronoun_with_no_context_is_not_answered_about_somebody_plausible():
    routed = ROUTE.route("What about his movement?", VIDEO_A, _labels(VIDEO_A))
    assert routed["status"] == ROUTE.NEEDS_CONTEXT
    assert routed["reaches_model"] is False
    assert routed["tracks"] == []
    assert routed["sentences"]


def test_17_the_context_stores_track_ids_and_never_a_name():
    """
    A name is a label on a track. Two tracks may share one, so a stored name would
    quietly change who the conversation is about the moment a second was given it.
    """
    analysis, tracks, _ = _named_analysis()
    if not analysis:
        return
    try:
        context = CC.remember(analysis, [tracks[0]], "movement_distance", "MOVEMENT")
        assert context["last_resolved_players"] == [tracks[0]]
        assert "Aarav" not in json.dumps(context)
        assert set(context) >= {"selected_player_ids", "last_resolved_players",
                                "last_metric", "last_question_type"}
    finally:
        _clean(analysis, tracks)


def test_18_a_context_from_another_video_is_discarded():
    context = CC.remember(VIDEO_A, ["track_1"], "movement_distance", "MOVEMENT")
    checked = CC.validate(context, VIDEO_B, _labels(VIDEO_B))
    assert checked["status"] == CC.STALE_CONTEXT
    assert checked["current"] is False
    assert checked["tracks"] == []


def test_19_a_context_from_another_analysis_of_the_same_video_is_discarded():
    """`track_1` in a re-run need not be `track_1` from the first run."""
    context = CC.remember(VIDEO_A, ["track_1"], "movement_distance", "MOVEMENT")
    checked = CC.validate(context, ANALYSIS_2, _labels(ANALYSIS_2))
    assert checked["current"] is False


def test_20_a_stale_context_makes_a_pronoun_unanswerable_rather_than_wrong():
    context = CC.remember(VIDEO_A, ["track_1"], "movement_distance", "MOVEMENT")
    expanded = CC.expand("What about his movement?", context, VIDEO_B,
                         _labels(VIDEO_B))
    assert expanded["status"] == CC.STALE_CONTEXT
    assert expanded["expanded"] is False
    assert expanded["question"] == "What about his movement?"


def test_21_the_conversation_keys_are_cleared_on_a_video_change():
    for key in ("cd_context", "cd_history"):
        assert key in DSTATE.SCOPED_KEYS, key


def test_22_the_pronoun_expansion_happens_before_resolution():
    """
    Rewriting first keeps ONE resolver: "What about his movement?" and "What about
    Aarav's movement?" take exactly the same path and cannot resolve differently.
    """
    code = _code_only(ROUTER)
    block = code.split("def route(")[1].split("\ndef ")[0]
    assert block.index("CC.expand(") < block.index("PRR.resolve(")


# ============================================================ 4. COMPARISON CASES
def _row(case, a_available, b_available, card_key="movement_distance"):
    return {"card_key": card_key, "key": card_key, "case": case, "sentence": "",
            "a": {"available": a_available, "text": "29.08 m" if a_available else "—"},
            "b": {"available": b_available, "text": "25.40 m" if b_available else "—"}}


def test_23_both_measured_produces_a_comparison():
    analysis = _analysis()
    if not analysis:
        return
    bundles = PPS.all_bundles(analysis)
    if len(bundles) < 2:
        return
    report = RS.comparison(bundles[0], bundles[1])
    cards = CINT.comparison_cards(report, "Aarav", "Veer", bundles[0], bundles[1])
    both = [c for c in cards if c["status"] == "MEASURED"]
    assert both
    assert all(c["comparable"] for c in both)


def test_24_one_missing_names_the_player_that_is_missing_it():
    report = {"player_a": "Track 1", "player_b": "Track 2", "summary": [],
              "rows": [_row("ONE_MEASURED", True, False)]}
    card = CINT.comparison_cards(report, "Aarav", "Veer")[0]
    assert card["comparable"] is False
    assert "available for Aarav but not for Veer" in card["explanation"]


def test_25_both_missing_says_so_and_names_no_winner():
    report = {"player_a": "Track 1", "player_b": "Track 2", "summary": [],
              "rows": [_row("NEITHER_MEASURED", False, False)]}
    card = CINT.comparison_cards(report, "Aarav", "Veer")[0]
    assert "either player" in card["explanation"]
    for word in CINT.ABILITY_WORDS:
        assert word not in card["explanation"].lower(), word


def test_26_equal_is_a_measured_case_not_a_missing_one():
    analysis = _analysis()
    if not analysis:
        return
    bundles = PPS.all_bundles(analysis)
    if len(bundles) < 2:
        return
    report = RS.comparison(bundles[0], bundles[1])
    equal = [r for r in report["rows"] if r.get("case") == "EQUAL"]
    if not equal:
        return
    by_key = {c["card_key"]: c
              for c in CINT.comparison_cards(report, "Aarav", "Veer",
                                             bundles[0], bundles[1])}
    for row in equal:
        assert by_key[row["card_key"]]["status"] == "MEASURED"


def test_27_a_not_comparable_metric_is_reported_as_not_comparable():
    code = _code_only(os.path.join(APP_DIR, "services", "coach_intelligence.py"))
    assert "CP.compare(" in code
    assert "NOT_COMPARABLE" in code


def test_28_the_comparability_engine_reports_a_status_not_a_boolean():
    """
    The engine returns `status` ∈ COMPARABLE / LIMITED_COMPARABILITY / NOT_COMPARABLE /
    POLICY_NOT_LOCKED. The insight layer once read a `comparable` key that does not
    exist, which defaulted to True and made the NOT_COMPARABLE branch unreachable — every
    metric compared, including any the engine had ruled out.
    """
    analysis = _analysis()
    if not analysis:
        return
    bundles = PPS.all_bundles(analysis)
    if len(bundles) < 2:
        return
    outcome = CP.compare(bundles[0], bundles[1], "movement_distance")
    assert "comparable" not in outcome, "the boolean does not exist; read `status`"
    assert outcome["status"] in CP.STATUSES
    code = _code_only(os.path.join(APP_DIR, "services", "coach_intelligence.py"))
    assert 'get("comparable"' not in code
    assert "CP.NOT_COMPARABLE" in code


def test_28b_policy_not_locked_still_shows_the_comparison():
    """
    Withholding a VERDICT is not withholding the measurements. Every metric in this repo
    is currently POLICY_NOT_LOCKED, so suppressing on it would empty the comparison table
    while the same values sat on the screen above it.
    """
    analysis = _analysis()
    if not analysis:
        return
    bundles = PPS.all_bundles(analysis)
    if len(bundles) < 2:
        return
    report = RS.comparison(bundles[0], bundles[1])
    cards = CINT.comparison_cards(report, "Aarav", "Veer", bundles[0], bundles[1])
    measured = [c for c in cards if c["status"] == "MEASURED"]
    assert measured, "POLICY_NOT_LOCKED emptied the comparison"
    assert any(c.get("comparability_status") == CP.POLICY_NOT_LOCKED for c in measured)
    assert all(c.get("policy_note") for c in measured
               if c.get("comparability_status") == CP.POLICY_NOT_LOCKED)


def test_29_policy_not_locked_withholds_the_band_but_not_the_measurement():
    """Evidence stays visible even when the verdict is withheld."""
    note = CINT.quality_note()
    assert MQ.policy_state()["policy_status"] == "POLICY_NOT_LOCKED"
    assert note["bands_available"] is False
    analysis = _analysis()
    if not analysis:
        return
    cards = CINT.movement_cards(PPS.all_bundles(analysis)[0], "Aarav")
    assert any(card["value_bearing"] for card in cards), "measurements stay visible"


def test_29b_a_two_player_question_reaches_the_coach_as_a_comparison():
    """
    Passing no comparison block produced a card headed "Aarav and Veer" whose every
    sentence was about Aarav — a heading naming two players over a body answering about
    one. It reads as a complete answer and is not, which is the worst shape for a defect
    to take.
    """
    code = _code_only(MODULE)
    block = code.split("def ask(")[1].split("\ndef ")[0]
    assert "AC.comparison_block(" in block
    assert "CP.compare(chosen[0], chosen[1]" in block
    assert "AC.coach(effective, players, chosen, comparison, comparability" in block
    # And the block is built from the deterministic engine, not composed here.
    built = block.split("if len(chosen) == 2:")[1].split("with st.spinner")[0]
    assert "RS.comparison(" in built
    for own in ("round(", " - ", " / "):
        assert own not in built, own


def test_29c_the_comparison_answer_names_both_players_on_the_real_analysis():
    analysis, tracks, _ = _named_analysis()
    if not analysis or len(tracks) < 2:
        return
    try:
        at = _apptest("overview", {"analysis": analysis,
                                   "cd_question": "Compare Aarav and Veer."})
        assert not at.exception
        answer = " ".join(m for m in _md(at) if "bd-insight-card" in m)
        assert "Aarav" in answer and "Veer" in answer, answer[:300]
        assert "difference" in answer.lower(), answer[:300]
    finally:
        _clean(analysis, tracks)


def test_30_the_dashboard_computes_no_comparison_number():
    code = _code_only(MODULE)
    block = code.split("if len(chosen) == 2:")[1].split("\n    # \"Show")[0]
    assert "RS.comparison(" in block
    for arithmetic in (" - ", " / ", "round(", "abs("):
        assert arithmetic not in block, arithmetic


# ============================================================ 5. LLM LAYER
def test_31_only_finished_deterministic_sentences_are_offered_for_rewrite():
    analysis = _analysis()
    if not analysis:
        return
    layers = ROUTE.layers(PPS.all_bundles(analysis)[0], "Aarav", None)
    assert layers["approved"]
    assert all(isinstance(line, str) for line in layers["approved"])
    assert "raw pipeline data" in layers["rule"]


def test_32_the_three_layers_are_named_and_ordered():
    assert ROUTE.FACTS == "FACTS"
    assert ROUTE.INTERPRETATION == "INTERPRETATION"
    assert ROUTE.REWRITE == "REWRITE"
    analysis = _analysis()
    if not analysis:
        return
    layers = ROUTE.layers(PPS.all_bundles(analysis)[0], "Aarav", None)
    assert layers[ROUTE.FACTS], "layer 1 is deterministic fact"
    assert isinstance(layers[ROUTE.INTERPRETATION], list)


def test_33_a_rewrite_cannot_add_a_number():
    out = RV.validate_rewrite("Aarav recorded 29.08 m and 14 smashes.",
                              {"values": ["29.08 m"]}, ["Aarav"])
    assert out["ok"] is False and "ADDED_NUMBER" in out["failures"]


def test_34_a_rewrite_cannot_change_a_unit():
    out = RV.validate_rewrite("Aarav recorded 29.08 km.", {"values": ["29.08 m"]},
                              ["Aarav"])
    assert out["ok"] is False and "UNIT_CHANGED" in out["failures"]


def test_35_evaluative_language_is_rejected():
    for text in ("Aarav recorded 29.08 m and is the fitter player.",
                 "Aarav recorded 29.08 m and performed better than Veer.",
                 "Aarav recorded 29.08 m, showing superior technique."):
        out = RV.validate_rewrite(text, {"values": ["29.08 m"]}, ["Aarav", "Veer"])
        assert out["ok"] is False, text
        assert "PROHIBITED_CLAIM" in out["failures"], text


def test_36_a_rewrite_cannot_invent_a_track_reference():
    out = RV.validate_rewrite("Aarav recorded 29.08 m, and track_9 recorded more.",
                              {"values": ["29.08 m"]}, ["Player 1"])
    assert out["ok"] is False
    assert "INVENTED_ENTITY" in out["failures"]


def test_37_the_reader_never_sees_a_verification_failure():
    analysis = _analysis()
    if not analysis:
        return
    text = _all_text(_apptest("overview", {"analysis": analysis})).lower()
    for phrase in ("could not be verified", "validation failed", "prohibited_claim",
                   "rejected_text", "model_identity_mismatch"):
        assert phrase not in text, phrase


def test_38_the_rephrased_badge_appears_only_when_a_rewrite_survived():
    """
    The badge REPORTS what the coach service decided. Deciding it here would let the
    transcript claim a rewrite that validation had thrown away.
    """
    code = _code_only(MODULE)
    block = code.split("def _chat_history(")[1].split("\ndef ")[0]
    assert 'entry.get("model_used")' in block
    assert "AI-Rephrased" in block
    answer = code.split("def ask(")[1].split("\ndef ")[0]
    assert 'response.get("model_used")' in answer


def test_39_every_answer_carries_the_measurement_badge():
    analysis, tracks, _ = _named_analysis()
    if not analysis:
        return
    try:
        at = _apptest("overview", {"analysis": analysis,
                                   "cd_question": "How did Aarav perform?"})
        assert not at.exception
        assert any("Measurement-Based Answer" in c for c in _captions(at))
    finally:
        _clean(analysis, tracks)


# ============================================================ 6. SAFETY
def test_40_every_unsupported_question_stops_at_the_intent_stage():
    for question in REFUSED_QUESTIONS:
        routed = ROUTE.route(question, VIDEO_A, _labels(VIDEO_A))
        assert routed["status"] == ROUTE.REFUSED, question
        assert routed["stage"] == ROUTE.INTENT, question
        assert routed["reaches_model"] is False, question
        assert routed["sentences"], question


def test_41_a_refusal_explains_what_is_not_measured():
    for question, expected in (("Who is fitter?", "fitness"),
                               ("Who has better technique?", "ability"),
                               ("What are their tactics?", "tactics")):
        routed = ROUTE.route(question, VIDEO_A, _labels(VIDEO_A))
        joined = " ".join(routed["sentences"]).lower()
        assert expected in joined, (question, joined)
        assert joined.startswith("this analysis contains tracking measurements")


def test_42_a_refusal_is_an_answer_not_an_error():
    routed = ROUTE.route("Who is the better player?", VIDEO_A, _labels(VIDEO_A))
    joined = " ".join(routed["sentences"]).lower()
    for word in ("error", "failed", "invalid", "sorry"):
        assert word not in joined, word


def test_43_the_refused_question_never_reaches_the_model_on_the_page():
    analysis, tracks, _ = _named_analysis()
    if not analysis:
        return
    try:
        at = _apptest("overview", {"analysis": analysis,
                                   "cd_question": "Who is the better player?"})
        assert not at.exception
        text = _all_text(at)
        assert "No model was involved in this answer." in text
        assert "This analysis contains tracking measurements" in text
    finally:
        _clean(analysis, tracks)


def test_44_the_refusal_table_is_the_coachs_own():
    """One definition of unsupported, shared with the suggestion engine."""
    code = _code_only(ROUTER)
    assert "CM.classify(" in code
    assert "CM.REFUSED" in code


def test_45_a_question_about_an_unmeasured_metric_is_answered_not_generated():
    bundles = [_bundle({"movement_distance": _cell(None, "MISSING")})]
    labels = {"track_1": {"label": "Aarav", "source": PDS.USER_ENTERED,
                          "default_position": 1}}
    routed = ROUTE.route("How far did Aarav move?", VIDEO_A, labels, bundles)
    assert routed["status"] == ROUTE.NOT_MEASURED
    assert routed["reaches_model"] is False
    assert "not measured for Aarav" in " ".join(routed["sentences"])


# ============================================================ 7. DASHBOARD REUSE
def test_46_the_existing_views_still_exist_and_render():
    analysis = _analysis()
    if not analysis:
        return
    for key in NAV.KEYS:
        at = _apptest(key, {"analysis": analysis})
        assert not at.exception, (key, [str(e.value)[:200] for e in at.exception])
    for name in ("performance", "players", "comparison", "analytics", "ai_coach"):
        assert os.path.isfile(os.path.join(DASH, "views", f"{name}.py")), name


def test_47_the_coach_reuses_the_one_heatmap_renderer():
    """
    `RS.court_points(` is REUSE, not duplication — it is the report service's own
    function, and the page calls it to count observed positions. What must not appear is
    a second drawing of the court.
    """
    code = _code_only(MODULE)
    assert "CT.render(" in code
    for own in ("Histogram2d", "add_shape", "go.Figure", "Scatter("):
        assert own not in code, own
    for call in re.findall(r"(\w+)\.court_points\(", code):
        assert call == "RS", call
    assert "def court_points(" not in code


def test_48_explore_further_navigates_and_computes_nothing():
    code = _code_only(MODULE)
    block = code.split("def explore_further(")[1].split("\ndef ")[0]
    assert "NAV.go(" in block
    for own in ("RS.comparison(", "CT.render(", "PPS.", "round("):
        assert own not in block, own


def test_49_the_navigation_targets_are_real_sections():
    code = _code_only(MODULE)
    block = code.split("def explore_further(")[1].split("\ndef ")[0]
    for target in re.findall(r'"(\w+)"\)\]?,?\s*$', block, re.M):
        if target in ("performance", "analytics", "compare"):
            assert target in NAV.KEYS, target
    for key in ("performance", "analytics", "compare"):
        assert key in NAV.KEYS, key


def test_50_no_evidence_identifier_reaches_the_conversation():
    analysis, tracks, _ = _named_analysis()
    if not analysis:
        return
    try:
        at = _apptest("overview", {"analysis": analysis,
                                   "cd_question": "How did Aarav perform?"})
        for text in _md(at):
            assert "ev_" not in text, text[:120]
    finally:
        _clean(analysis, tracks)


def test_51_no_track_id_appears_outside_the_advanced_rows():
    analysis, tracks, _ = _named_analysis()
    if not analysis:
        return
    try:
        at = _apptest("overview", {"analysis": analysis,
                                   "cd_question": "How did Aarav perform?"})
        leaked = [t for t in _md(at) + _captions(at)
                  if "track_" in t.lower() and not t.startswith("Track ID:")]
        assert not leaked, leaked
    finally:
        _clean(analysis, tracks)


def test_52_the_conversation_updates_the_dashboard_selection():
    """
    Asking about Aarav selects Aarav everywhere: the coach writes to the same selection
    keys every other screen reads, rather than keeping a private idea of who is chosen.
    """
    code = _code_only(MODULE)
    block = code.split("def _remember(")[1].split("\ndef ")[0]
    assert "ST.SELECTED" in block
    assert "ST.COMPARE_A" in block and "ST.COMPARE_B" in block


def test_53_an_ambiguous_reference_never_silently_changes_the_selection():
    code = _code_only(MODULE)
    block = code.split("def ask(")[1].split("\ndef ")[0]
    ambiguous = block.split("ROUTE.NEEDS_SELECTION")[1].split("tracks =")[0]
    assert "_remember(" not in ambiguous
    assert "ST.SELECTED" not in ambiguous


# ============================================================ 8. ORCHESTRATION ONLY
def test_54_the_router_calculates_nothing():
    tree = ast.parse(_src(ROUTER))
    for node in ast.walk(tree):
        if isinstance(node, ast.BinOp) and isinstance(
                node.op, (ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.Mod)):
            raise AssertionError(f"arithmetic at line {node.lineno}")


def test_55_the_new_services_import_no_pipeline_or_model():
    for path in (ROUTER, SUGGEST, CONVO):
        code = _src(path)
        for banned in ("from src.components", "rfdetr", "cv2", "torch",
                       "transformers", "llm_service"):
            assert banned not in code, (os.path.basename(path), banned)


def test_56_the_suggestion_engine_does_not_resolve_players():
    code = _code_only(SUGGEST)
    for bypass in ("resolve_player_reference", "PRR.", "VD.resolve("):
        assert bypass not in code, bypass


def test_57_the_conversation_service_does_not_resolve_players():
    """It expands a pronoun into a label. The one resolver still decides who that is."""
    code = _code_only(CONVO)
    for bypass in ("resolve_player_reference", "PRR.", "VD.resolve("):
        assert bypass not in code, bypass


# ============================================================ 9. REGRESSION
def test_58_asking_a_question_changes_no_measurement():
    analysis, tracks, labels = _named_analysis()
    if not analysis:
        return
    try:
        before = [{k: dict(v) for k, v in (b.get("cells") or {}).items()}
                  for b in PPS.all_bundles(analysis)]
        for question in ("How did Aarav perform?", "Compare Aarav and Veer.",
                         "Who is the better player?"):
            ROUTE.route(question, analysis, labels, PPS.all_bundles(analysis))
        after = [{k: dict(v) for k, v in (b.get("cells") or {}).items()}
                 for b in PPS.all_bundles(analysis)]
        assert before == after
    finally:
        _clean(analysis, tracks)


def test_59_evidence_ids_are_unchanged_by_the_conversation():
    analysis, tracks, labels = _named_analysis()
    if not analysis:
        return
    try:
        ids = [c.get("evidence_id")
               for b in PPS.all_bundles(analysis)
               for c in (b.get("cells") or {}).values()]
        _apptest("overview", {"analysis": analysis,
                              "cd_question": "How did Aarav perform?"})
        after = [c.get("evidence_id")
                 for b in PPS.all_bundles(analysis)
                 for c in (b.get("cells") or {}).values()]
        assert ids == after
    finally:
        _clean(analysis, tracks)


def test_60_nothing_claims_the_system_is_validated():
    """
    Scanned for CLAIM SHAPES with their negators, not for the bare word.

    Banning "VALIDATED" outright kept failing on honest uses — first the NOT_VALIDATED
    constant, then the stroke refusal's "sufficient validated shuttle trajectory", which
    names what would be needed and asserts nothing. A ban widened every time the module
    says something true is checking the wrong thing.

    What must not appear is an assertion that this system IS validated.
    """
    claims = ("IS VALIDATED", "HAS BEEN VALIDATED", "WAS VALIDATED", "ARE VALIDATED",
              "FULLY VALIDATED", "INDEPENDENTLY VALIDATED", "VALIDATED = TRUE")
    negators = ("NOTHING", "NO ", "NEVER", "NOT ", "WITHOUT", "UNLESS", "CANNOT")

    for path in (ROUTER, SUGGEST, CONVO):
        code = _src(path).upper()
        for claim in claims:
            start = 0
            while True:
                at = code.find(claim, start)
                if at < 0:
                    break
                clause = code[max(0, at - 90):at].rsplit(".", 1)[-1]
                assert any(word in clause for word in negators), \
                    (os.path.basename(path), claim, clause[-70:])
                start = at + len(claim)


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from _runner import main
    main(dict(globals()), "coach_conversation")
