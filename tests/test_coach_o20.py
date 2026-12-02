"""
Finding O20 (BADMINTON-PRODUCTION-READINESS-004, E2): the Coach said "Court position
measurements are not available for Player 2" next to Player 2's measured court coverage.

Cause: the AI Coach page looked up a court position for the FIRST player of the answer only,
so the second player always reached the court rule with no position. Fixed at the source (one
position per player) and guarded in the rule: coverage and the position breakdown are separate
measurements, and "not available" is said only when neither exists.

The reproduction is the benchmark's own question through the page's own `_answer`, on the
synthetic analysis, with the model call stubbed so the deterministic text is what is checked.
"""
from __future__ import annotations

import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services.ai_coach import insight_rules as RULES      # noqa: E402
from streamlit_app.services.ai_coach import insight_templates as T      # noqa: E402

QUESTION = "Which court zones had the most activity?"     # evaluation/benchmarks/ai_coach.py
_STATE = {}


def _setup():
    if not _STATE:
        from evaluation.benchmarks import ai_coach as ACB
        from streamlit_app.services.ai_coach import coach_service as CS
        analysis, _truth, ctx = ACB._setup(tempfile.mkdtemp(prefix="o20_"))
        CS._generate = lambda context: {"ok": False, "text": None, "error": "STUB",
                                        "seconds": 0.0}
        CS._generate_rewrite = lambda prompt: {"ok": False, "text": None, "error": "STUB",
                                               "seconds": 0.0}
        _STATE.update(ctx=ctx, analysis=analysis)
    return _STATE


def _text(answer):
    parts = []
    for key in ("sentences",):
        parts.extend(str(s) for s in answer.get(key) or [])
    for fact in (answer.get("insights") or {}).get("facts") or []:
        parts.append(str(fact.get("text")))
    response = answer.get("response")
    if isinstance(response, dict):
        parts.extend(str(s) for s in response.get("sentences") or [])
        parts.append(str(response.get("text") or ""))
    elif response:
        parts.append(str(response))
    return " ".join(parts)


def test_01_the_reproduction_no_longer_says_not_available_beside_coverage():
    from streamlit_app.dashboard import state as ST
    from streamlit_app.dashboard.views import ai_coach as VIEW
    s = _setup()
    ctx = s["ctx"]
    answer = VIEW._answer(ctx, QUESTION, "S1", "S2")
    text = _text(answer)
    for track in ("S1", "S2"):
        label = ST.label_for(ctx, track)
        if ST.position_for(ctx, track):
            assert T.COURT_UNAVAILABLE.format(player=label) not in text, (label, text)
    facts = (answer.get("insights") or {}).get("facts") or []
    kinds = [f.get("kind") for f in facts]
    assert "COURT_UNAVAILABLE" not in kinds or not any(
        ST.position_for(ctx, t) for t in ("S1", "S2")), kinds


def test_02_both_players_get_their_own_position():
    from streamlit_app.dashboard import state as ST
    s = _setup()
    source = open(os.path.join(ROOT, "streamlit_app", "dashboard", "views", "ai_coach.py"),
                  encoding="utf-8").read()
    answer_fn = source.split("def _answer(")[1].split("\ndef ")[0]
    assert "for player in players:" in answer_fn and \
        'ST.position_for(ctx, player["track_id"])' in answer_fn
    assert all(ST.position_for(s["ctx"], t) for t in ("S1", "S2")), \
        "the synthetic analysis has positions for both players"


def test_03_the_old_call_shape_now_says_partial_not_unavailable():
    """The guard, independent of the page: positions for player A only (the old behaviour)."""
    from streamlit_app.dashboard import state as ST
    from streamlit_app.services import ai_coach as AC
    s = _setup()
    ctx = s["ctx"]
    la, lb = ST.label_for(ctx, "S1"), ST.label_for(ctx, "S2")
    players = [{"label": la, "track_id": "S1"}, {"label": lb, "track_id": "S2"}]
    bundles = [ST.bundle_for(ctx, "S1"), ST.bundle_for(ctx, "S2")]
    answer = AC.coach(QUESTION, players, bundles, None, None, None,
                      {la: ST.position_for(ctx, "S1")}, ctx["bundles"], ctx["analysis"])
    text = _text(answer)
    assert T.COURT_UNAVAILABLE.format(player=lb) not in text
    assert T.COURT_BREAKDOWN_UNAVAILABLE.format(player=lb) in text


def test_04_availability_states_are_defined():
    covered = {"cells": {"court_coverage": {"value": 0.4, "available": True,
                                            "display": "40%"}}}
    position = {"side": {"position": "LEFT"}}
    states = {
        (True, True): RULES.court_availability(position, covered)["state"],
        (False, True): RULES.court_availability(None, covered)["state"],
        (True, False): RULES.court_availability(position, {})["state"],
        (False, False): RULES.court_availability(None, {})["state"]}
    assert states[(False, False)] == RULES.UNAVAILABLE
    assert states[(True, False)] == RULES.PARTIAL
    assert RULES.court_availability(None, {})["reliability"] == "EXPERIMENTAL"


def test_05_genuinely_missing_court_data_is_still_unavailable():
    facts = RULES.court_facts("Player 9", None, {"cells": {}})
    assert facts[0]["text"] == T.COURT_UNAVAILABLE.format(player="Player 9")
    facts = RULES.court_facts("Player 9", None)
    assert facts[0]["kind"] == "COURT_UNAVAILABLE"


def test_06_the_partial_sentence_carries_no_number():
    text = T.COURT_BREAKDOWN_UNAVAILABLE.format(player="Player 2")
    assert not any(ch.isdigit() for ch in text.replace("Player 2", ""))
