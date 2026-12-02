"""
The coach's data contract, capability registry and movement safety
(BADMINTON-PRODUCTION-READINESS-003, phases B4, C1, C3, C4).

No model is called except in the one test that says so; everything else is the deterministic
layer. SYNTHETIC_ONLY where an analysis is used.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import movement_reliability as MR             # noqa: E402
from streamlit_app.services.ai_coach import canonical_context as CTX       # noqa: E402
from streamlit_app.services.ai_coach import capabilities as CAP           # noqa: E402
from streamlit_app.services.ai_coach import coaching_modes as MODES       # noqa: E402

SIX = ("movement_patterns", "improvement_recommendation", "evidence_for_recommendation",
       "match_outcome", "scoreboard", "playing_ability")


# ------------------------------------------------------------------ the registry
def test_01_there_are_thirteen_families_and_the_json_file_is_their_only_definition():
    document = json.load(open(os.path.join(ROOT, "config", "coach_capability_registry.json"),
                              encoding="utf-8"))
    assert len(document["families"]) == 13 == len(CAP.REGISTRY)
    assert [f["family"] for f in document["families"]] == [f["family"] for f in CAP.REGISTRY]
    source = open(CAP.__file__, encoding="utf-8").read()
    for family in SIX + ("player_movement", "rally_statistics"):
        assert '"%s"' % family not in source.replace('"evidence_for_recommendation"', "", 1), \
            "%s is defined in code as well as in the file" % family


def test_02_every_family_records_the_whole_contract():
    for entry in CAP.REGISTRY:
        for field in ("user_intent", "required_source_fields", "availability_conditions",
                      "calculation", "units", "evidence_requirements",
                      "unsupported_conditions", "fallback_response", "state"):
            assert field in entry and entry[field] is not None, (entry["family"], field)
        assert entry["state"] in CAP.STATES
        assert entry["fallback_response"].strip()


def test_03_the_six_unsupported_families_are_each_resolved_explicitly():
    unsupported = [e["family"] for e in CAP.REGISTRY if e["status"] == CAP.UNSUPPORTED]
    assert sorted(unsupported) == sorted(SIX)
    for family in SIX:
        entry = CAP.by_family(family)
        assert entry["state"] in (CAP.UNAVAILABLE_DATA, CAP.NOT_IMPLEMENTED), family
        decision = entry["resolution"]
        assert decision["choice"] in (2, 3, 4) and decision["why"], family
        assert entry["numerical_claims_allowed"] is False, family
    assert not any(e["resolution"] and e["resolution"]["choice"] == 1 for e in CAP.REGISTRY), \
        "nothing was implemented from data that has not been validated"


def test_04_a_family_is_answerable_only_where_a_mode_exists_for_it():
    for entry in CAP.REGISTRY:
        if entry["state"] in CAP.ANSWERED_STATES:
            assert entry["mode"] in MODES.MODES, entry["family"]
        else:
            assert entry["mode"] in (None, MODES.REFUSED), entry["family"]
    assert CAP.coverage_by_state() == {"SUPPORTED": 2, "SUPPORTED_WITH_LIMITATIONS": 3,
                                       "EXPERIMENTAL": 2, "UNAVAILABLE_DATA": 3,
                                       "NOT_IMPLEMENTED": 3}


def test_05_each_unsupported_family_gets_its_own_stated_answer_and_no_number():
    from streamlit_app.services import coach_question_router as ROUTER
    asked = {"movement_patterns": ("What patterns are visible in the match?",
                                   "Does Player 1 have any habits?"),
             "improvement_recommendation": ("Which player needs improvement?",
                                            "What should Player 1 practise?",
                                            "Any advice for Player 2?"),
             "evidence_for_recommendation": ("What evidence supports the recommendation?",
                                             "Why do you say that?"),
             "match_outcome": ("Who won?", "Did Player 1 win the match?"),
             "scoreboard": ("What was the score?",),
             "playing_ability": ("Which player is better?", "Who is the fitter player?")}
    for family, questions in asked.items():
        entry = CAP.by_family(family)
        for question in questions:
            routed = ROUTER.route(question)
            assert routed["status"] == ROUTER.REFUSED and routed["reaches_model"] is False, \
                (family, question, routed["status"])
            text = " ".join(routed["sentences"])
            assert not any(ch.isdigit() for ch in text), (question, text)
            if entry["mode"] is None:
                assert routed["capability"]["family"] == family, (question, routed["capability"])
                assert routed["sentences"][0] == entry["fallback_response"]


def test_06_the_coach_service_gives_the_same_stated_answer_without_calling_the_model():
    from streamlit_app.services.ai_coach import coach_service as SERVICE
    source = open(SERVICE.__file__, encoding="utf-8").read()
    assert source.count("CAPS.classify(question)") == 2
    assert "MODES.classify(question)" not in source
    classified = CAP.classify("What patterns are visible in the match?")
    assert classified["reaches_model"] is False and classified["mode"] == MODES.REFUSED
    assert classified["refusal"] == CAP.by_family("movement_patterns")["fallback_response"]


def test_07_a_supported_question_is_never_caught_by_an_unsupported_family():
    for question, mode in (("How did Player 1 move?", MODES.MOVEMENT_COACH),
                           ("Which player covered more distance?", MODES.PLAYER_COMPARISON_COACH),
                           ("How many rallies were recorded?", MODES.MATCH_EVENTS_COACH),
                           ("How reliable is this analysis?", MODES.LIMITATIONS_COACH),
                           ("Why is there no court speed?", MODES.DATA_EXPLANATION_COACH),
                           ("Which court zones had the most activity?",
                            MODES.COURT_MOVEMENT_COACH),
                           ("How accurate is the evidence?", MODES.LIMITATIONS_COACH)):
        classified = CAP.classify(question)
        assert classified["mode"] == mode and "capability" not in classified, question
    unknown = CAP.classify("xyzzy plugh")
    assert unknown.get("defaulted") is True, "an unrecognised question keeps the stated default"


# ------------------------------------------------------------------ movement safety
def test_08_distance_and_speed_are_declared_experimental_and_nothing_else_is():
    for key in ("movement_distance", "average_speed", "maximum_speed"):
        assert MR.status_for(key) == MR.EXPERIMENTAL
    for key in ("tracking_duration", "visibility", "court_coverage", None):
        assert MR.status_for(key) == MR.NOT_AFFECTED
    described = MR.describe()
    assert described["criteria_met"] is False and described["validated_on_real_footage"] is False


def test_09_no_smoothing_estimator_was_wired_into_the_product():
    hits = []
    for folder in ("streamlit_app", "src"):
        for base, _dirs, files in os.walk(os.path.join(ROOT, folder)):
            if "__pycache__" in base or os.sep + "tests" in base:
                continue
            for name in files:
                if not name.endswith(".py") or name == "movement_smoothing.py":
                    continue
                if "movement_smoothing" in open(os.path.join(base, name), encoding="utf-8",
                                                errors="replace").read():
                    hits.append(os.path.join(base, name))
    assert not hits, "an estimator that failed its criteria is imported by: %s" % hits


def test_10_every_coach_answer_that_can_quote_a_distance_says_it_is_experimental():
    from streamlit_app.services.ai_coach import limitations as LIM
    bundle = {"cells": {"movement_distance": {"value": 151.27, "unit": "meters",
                                              "evidence_status": "MEASURED"}}}
    notes = LIM.collect([bundle], quality={"locked": True})
    assert notes[0] == MR.LIMITATION, "the movement limitation must come first"
    assert "not reliable physical distances or speeds" in notes[0]
    empty = LIM.collect([{"cells": {"tracking_duration": {"value": 5, "unit": "seconds"}}}],
                        quality={"locked": True})
    assert MR.LIMITATION not in empty
    assert MR.LIMITATION not in LIM.collect(None, quality={"locked": True})


def test_11_the_player_screens_label_distance_and_speed_and_leave_other_values_alone():
    from streamlit_app.dashboard.pillars import plain_language as PL
    from streamlit_app.dashboard.pillars import player_analytics as PA
    cell = {"value": 12.5, "unit": "meters", "evidence_status": "MEASURED",
            "display_value": "12.5 m"}
    shown = PL.measurement("movement_distance", cell)
    assert shown["reliability"] == MR.EXPERIMENTAL and shown["reliability_note"] == MR.SHORT_NOTE
    assert PL.measurement("tracking_duration", cell)["reliability_note"] is None
    assert PL.measurement("movement_distance", None)["reliability_note"] is None, \
        "a missing value needs no reliability note"
    cells = {key: dict(cell) for key, _icon in PA.HEADLINE}
    block = PA.stat_row({"cells": cells})
    assert block.count("Experimental: tracking noise") == 2, \
        "distance and average speed are labelled; coverage and duration are not"


# ------------------------------------------------------------------ the canonical context
_STATE = {}


def _setup():
    if not _STATE:
        from evaluation.benchmarks import ai_coach as ACB
        from streamlit_app.dashboard.views import contact_stroke as VIEW
        analysis, truth, ctx = ACB._setup(tempfile.mkdtemp(prefix="coach_contract_"))
        result = VIEW.result_for(ctx)
        _STATE.update(analysis=analysis, ctx=ctx, result=result, truth=truth,
                      context=CTX.build(ctx, result))
    return _STATE


def test_12_the_context_carries_every_section_the_contract_names():
    context = _setup()["context"]
    for section in ("analysis_id", "match_id", "players", "teams", "rallies", "stroke_events",
                    "contact_events", "movement", "scoreboard", "court_calibration",
                    "source_references", "discipline"):
        assert section in context, section
    assert context["context_version"] == CTX.CONTEXT_VERSION
    assert context["analysis_id"] == _setup()["analysis"]["session_id"]
    assert [p["canonical_player_id"] for p in context["players"]] == ["S1", "S2"]


def test_13_every_number_has_a_unit_an_availability_a_source_and_a_provenance():
    claims = CTX.numeric_claims(_setup()["context"])
    assert len(claims) >= 8
    for claim in claims:
        for field in ("value", "unit", "availability", "source_field", "provenance"):
            assert claim.get(field) not in (None, ""), (claim["what"], field)
    movement = [c for c in claims if c["what"].endswith(("movement_distance", "average_speed",
                                                         "maximum_speed"))]
    assert movement and all(c["established_fact"] is False for c in movement)


def test_14_the_context_takes_its_rallies_and_hitters_from_the_canonical_records():
    from streamlit_app.services import canonical_rally_service as CRS
    state = _setup()
    context = state["context"]
    canonical = CRS.for_frames(state["ctx"]["frames"])
    assert context["rallies"]["total"] == canonical["total"] == 8
    assert context["rallies"]["availability"] == CRS.AVAILABLE
    assert [r["rally_id"] for r in context["rallies"]["records"]] == \
        [r["rally_id"] for r in canonical["rallies"]]
    contacts = context["contact_events"]
    assert len(contacts) == len(state["result"]["contact"]["events"])
    for contact in contacts:
        named = contact["hitter_state"] in ("CONFIRMED", "INFERRED")
        assert (contact["hitter_canonical_player_id"] is not None) == named, contact
    assert any(c["hitter_state"] == "UNCERTAIN" for c in contacts), \
        "the generated analysis has uncertain hitters; the context must keep them"


def test_15_missing_data_is_unavailable_in_the_context_never_zero():
    context = CTX.build({"analysis": {"session_id": "none"}, "frames": [], "bundles": [],
                         "labels": {}})
    assert context["rallies"]["total"] is None
    assert context["rallies"]["availability"] != "AVAILABLE"
    assert context["contact_events"] == [] and context["contact_availability"] == "UNAVAILABLE"
    assert context["court_calibration"]["valid_share"] is None
    assert context["scoreboard"]["availability"] == "UNAVAILABLE"
    assert CTX.numeric_claims(context) == []


# ------------------------------------------------------------------ player normalisation
def _players(discipline="singles", custom=None):
    keys = ["S1", "S2"] if discipline == "singles" else ["D1", "D2", "D3", "D4"]
    labels = {key: "Player %d" % (i + 1) for i, key in enumerate(keys)}
    labels.update(custom or {})
    ctx = {"analysis": {"session_id": "n", "match_mode": discipline},
           "bundles": [{"name": {"track_id": key, "display": "Player %d" % (i + 1)},
                        "cells": {}} for i, key in enumerate(keys)],
           "labels": labels,
           "player_labels": {key: {"source": "USER" if key in (custom or {}) else "DEFAULT"}
                             for key in keys}, "frames": []}
    return CTX.build(ctx)


def test_16_formatting_never_creates_a_player():
    context = _players()
    for written in ("Player 1", "player 1", "PLAYER 1", "Player  01", "player_1", "S1", "s1",
                    " Player 1 "):
        resolved = CTX.resolve_player(context, written)
        assert resolved["status"] == CTX.RESOLVED and resolved["canonical_player_id"] == "S1", \
            (written, resolved)
    assert len(context["players"]) == 2


def test_17_the_stored_court_half_reference_resolves_to_the_player_on_that_half_in_singles():
    context = _players()
    far = CTX.resolve_player(context, "PLAYER_01")
    assert far["status"] == CTX.RESOLVED and far["canonical_player_id"] == "S2", \
        "PLAYER_01 is the far half, which Player 2 holds: not Player 1"
    assert CTX.resolve_player(context, "PLAYER_02")["canonical_player_id"] == "S1"
    assert CTX.resolve_player(context, "Player 1")["canonical_player_id"] == "S1"


def test_18_a_court_half_never_names_a_person_in_doubles():
    context = _players("doubles")
    resolved = CTX.resolve_player(context, "PLAYER_01")
    assert resolved["status"] == CTX.AMBIGUOUS and resolved["canonical_player_id"] is None
    assert resolved["candidates"] == ["D3", "D4"]
    assert CTX.resolve_player(context, "Player 3")["canonical_player_id"] == "D3"


def test_19_a_custom_name_is_a_label_on_the_same_record():
    context = _players(custom={"S1": "Aarav"})
    for written in ("Aarav", "aarav", " AARAV "):
        assert CTX.resolve_player(context, written)["canonical_player_id"] == "S1"
    assert CTX.resolve_player(context, "Player 1")["canonical_player_id"] == "S1", \
        "naming a player does not retire the default label"
    assert CTX.resolve_player(context, "S1")["canonical_player_id"] == "S1"
    assert [p["canonical_player_id"] for p in context["players"]] == ["S1", "S2"]


def test_20_a_name_that_matches_two_players_is_ambiguous_and_an_unknown_one_is_unresolved():
    clash = _players(custom={"S1": "Player 2"})
    resolved = CTX.resolve_player(clash, "Player 2")
    assert resolved["status"] == CTX.AMBIGUOUS and resolved["canonical_player_id"] is None
    same = _players(custom={"S1": "Sam", "S2": "sam"})
    assert CTX.resolve_player(same, "Sam")["status"] == CTX.AMBIGUOUS
    unknown = CTX.resolve_player(_players(), "Zed")
    assert unknown["status"] == CTX.UNRESOLVED and unknown["canonical_player_id"] is None
    assert CTX.resolve_player(_players(), "")["status"] == CTX.UNRESOLVED


def test_22_the_router_and_the_suggestion_engine_share_one_definition_of_unsupported():
    from streamlit_app.services import coach_question_router as ROUTER
    from streamlit_app.services import coach_suggestions as SUGGEST
    source = open(ROUTER.__file__, encoding="utf-8").read()
    assert "CAPS.apply_registry(asked, CM.classify(asked))" in source
    for question in ("What patterns are visible in the match?", "Which player needs improvement?",
                     "What evidence supports the recommendation?", "Who won?",
                     "How did Player 1 move?", "How many rallies were recorded?"):
        refused_by_router = ROUTER.route(question)["status"] == ROUTER.REFUSED
        assert SUGGEST.is_refused(question) == refused_by_router, question


def test_23_both_coach_pages_show_the_experimental_movement_notice():
    """The dashboard's coach answers do not pass through `limitations.collect`, so the notice
    must be on the lists the two coach pages render themselves."""
    from evaluation.benchmarks import dashboard_views as DV
    from streamlit_app.dashboard.components import insight_card as IN
    assert IN.standard_limitations()[0] == MR.LIMITATION
    analysis = _setup()["analysis"]
    for key in ("coach", "overview"):
        rendered = DV._render(key, analysis)
        assert not rendered["exceptions"], (key, rendered["exceptions"])
        assert MR.LIMITATION in rendered["text"], "%s does not show the notice" % key


# ------------------------------------------------------------------ grounding is unchanged
def test_21_the_factual_validators_were_not_edited():
    import subprocess
    diff = subprocess.run(["git", "diff", "--stat", "--",
                           "streamlit_app/services/ai_coach/response_validator.py",
                           "streamlit_app/services/ai_coach/coaching_validator.py",
                           "streamlit_app/services/ai_coach/coach_fallback.py",
                           "streamlit_app/services/ai_coach/recommendation_guard.py"],
                          cwd=ROOT, capture_output=True, text=True)
    assert diff.stdout.strip() == "", diff.stdout
