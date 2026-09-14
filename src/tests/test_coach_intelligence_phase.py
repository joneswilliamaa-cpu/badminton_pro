"""
Movement story events, specificity levels, evidence-backed recommendations, gated
suggestions.

THE FOUR CLAIMS THIS MODULE BLOCKS

    1. A COURT BOUNDARY OF ITS OWN. Movement story events reuse
       `visual_descriptor.describe` over each rally's own window. Classifying a position
       here would be a second boundary, and a boundary is exactly what a coach acts on.

    2. AN INVENTED WINDOW. The window comes from the rally. A sliding window would need a
       length, and the length would be a parameter shaping which movements appear.

    3. A RECOMMENDATION WITHOUT ITS EVIDENCE. Every review carries `supported_by`, and the
       UI shows it. A recommendation whose basis is hidden is indistinguishable from an
       opinion.

    4. AN OFFERED QUESTION THAT CANNOT BE ANSWERED. A stroke question while classification
       is inactive, or a rally-winner question at all.

Additive. No existing test or assertion is modified by this module.
"""
from __future__ import annotations

import ast
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from streamlit_app.services import coach_question_router as ROUTE           # noqa: E402
from streamlit_app.services import coach_recommendations as REC             # noqa: E402
from streamlit_app.services import coach_suggestions as SUG                 # noqa: E402
from streamlit_app.services import intent_specificity as IS                 # noqa: E402
from streamlit_app.services import match_story as MS                        # noqa: E402
from streamlit_app.services import player_display_service as PDS            # noqa: E402
from streamlit_app.services import player_performance_service as PPS        # noqa: E402
from streamlit_app.services import pipeline_service as PS                   # noqa: E402
from streamlit_app.services import rally_service as RLY                     # noqa: E402
from streamlit_app.services import visual_descriptor as VD                  # noqa: E402
from streamlit_app.dashboard.components import navigation as NAV            # noqa: E402

APP_DIR = os.path.join(ROOT, "streamlit_app")
DASH = os.path.join(APP_DIR, "dashboard")
APP = os.path.join(DASH, "app.py")
SERVICES = os.path.join(APP_DIR, "services")
VIEWS = os.path.join(DASH, "views")


def _src(path):
    with io.open(path, encoding="utf-8") as handle:
        return handle.read()


def _code_only(path):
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


def _frames():
    analysis = _analysis()
    return PS.frame_records(analysis.get("session_id")) if analysis else []


def _bundles():
    analysis = _analysis()
    return PPS.all_bundles(analysis) if analysis else []


def _positions():
    frames, bundles = _frames(), _bundles()
    return {t: VD.describe_position(p)
            for t, p in VD.points_by_track(frames, bundles).items()}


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


def _all(at):
    return " ".join(_md(at) + [c.value for c in at.caption
                               if isinstance(c.value, str)])


# ============================================================ 1. MOVEMENT STORY
def test_01_movement_events_appear_in_the_story():
    events = MS.events(_frames(), {}, _bundles())
    movement = [e for e in events if e["event_type"] == MS.PLAYER_MOVEMENT]
    if not _frames():
        return
    assert movement, "no movement event was produced from measured court positions"


def test_02_a_movement_event_names_a_region_the_descriptor_named():
    """
    The region comes from `visual_descriptor`, which owns the centre band, the dominance
    fraction and the minimum sample count. A boundary decided here would be a second one.
    """
    code = _code_only(os.path.join(SERVICES, "match_story.py"))
    block = code.split("def _movement_events(")[1].split("\ndef ")[0]
    assert "VD.describe_position(" in block
    assert "CINT.court_region(" in block
    # No boundary of its own: no comparison against a court dimension.
    for own in ("COURT_LENGTH_M", "COURT_WIDTH_M", "CENTER_BAND", "0.5", "/ 2"):
        assert own not in block, own


def test_03_the_window_comes_from_the_rally_not_from_a_chosen_length():
    code = _code_only(os.path.join(SERVICES, "match_story.py"))
    block = code.split("def _movement_events(")[1].split("\ndef ")[0]
    assert "RLY.segments(" in block
    for invented in ("window_size", "WINDOW", "step=", "chunk"):
        assert invented not in block, invented


def test_04_an_unnamed_region_produces_no_movement_event():
    """Silence is the honest output when the player did not settle in one area."""
    code = _code_only(os.path.join(SERVICES, "match_story.py"))
    block = code.split("def _movement_events(")[1].split("\ndef ")[0]
    assert 'if not region["named"]' in block
    assert "continue" in block


def test_05_movement_events_use_the_timestamp_window_not_the_frame_window():
    """
    Court points are timestamped; rallies carry both. Mixing the units silently collects
    the wrong samples — this cost a story with no movement events at all.
    """
    code = _code_only(os.path.join(SERVICES, "match_story.py"))
    block = code.split("def _movement_events(")[1].split("\ndef ")[0]
    assert 'rally.get("start_seconds")' in block
    assert 'p["timestamp"]' in block


def test_06_the_story_stays_chronological_with_movement_events():
    stamps = [e["timestamp"] for e in MS.events(_frames(), {}, _bundles())
              if e["timestamp"] is not None]
    assert stamps == sorted(stamps)


def test_07_every_movement_event_keeps_its_source_and_status():
    for event in MS.events(_frames(), {}, _bundles()):
        if event["event_type"] != MS.PLAYER_MOVEMENT:
            continue
        assert event["component"]
        assert event["status"]
        assert isinstance(event["evidence_ids"], list)


def test_08_movement_events_carry_no_judgement():
    body = " ".join(e["sentence"] for e in MS.events(_frames(), {}, _bundles())).lower()
    for word in MS.FORBIDDEN_NARRATIVE + ("prefers", "likes", "avoided", "dominated"):
        assert word not in body, word


# ============================================================ 2. SPECIFICITY LEVELS
def test_09_the_five_levels_are_declared():
    assert IS.LEVELS == (IS.LEVEL_MATCH, IS.LEVEL_PLAYER, IS.LEVEL_CATEGORY,
                         IS.LEVEL_METRIC, IS.LEVEL_EVENT)


def test_10_each_question_shape_reaches_its_level():
    cases = {
        "How did the match go?": IS.LEVEL_MATCH,
        "Show Aarav's movement.": IS.LEVEL_CATEGORY,
        "Show Aarav's movement distance.": IS.LEVEL_METRIC,
        "What was Aarav's maximum measured speed?": IS.LEVEL_METRIC,
        "What happened in Rally 2?": IS.LEVEL_EVENT,
    }
    for question, expected in cases.items():
        assert IS.specificity(question, has_player=True)["level"] == expected, question


def test_11_a_broad_player_question_reaches_the_player_level():
    out = IS.specificity("How did Aarav perform?", has_player=True)
    assert out["level"] == IS.LEVEL_PLAYER
    assert "player_summary" in out["routes"]
    assert "limitations" in out["routes"]


def test_12_narrower_wins_over_broader():
    """
    A question naming a metric also mentions its category. Answering the category would
    give the reader more than they asked for and bury what they did.
    """
    out = IS.specificity("Show Aarav's movement distance.", has_player=True)
    assert out["level"] == IS.LEVEL_METRIC


def test_13_the_level_uses_the_resolvers_answer_about_a_player():
    code = _code_only(os.path.join(SERVICES, "coach_question_router.py"))
    block = code.split("def route(")[1].split("\ndef ")[0]
    assert "IS.specificity(" in block
    assert "has_player=bool(tracks)" in block
    # And it happens after resolution, so `tracks` is the resolver's answer.
    assert block.index("PRR.resolve(") < block.index("IS.specificity(")


def test_14_every_level_has_a_route():
    for level in IS.LEVELS:
        assert IS.ROUTES.get(level), level


def test_15_the_router_reports_the_level_and_its_routes():
    labels = {"track_1": {"label": "Aarav", "source": PDS.USER_ENTERED,
                          "default_position": 1}}
    routed = ROUTE.route("What was Aarav's maximum measured speed?",
                         {"session_id": "x", "video": "v.mp4", "players": []},
                         labels, [], frames=[])
    assert routed["level"] == IS.LEVEL_METRIC
    assert routed["routes"] == list(IS.ROUTES[IS.LEVEL_METRIC])


# ============================================================ 3. EVENT ANSWERS
def test_16_a_numbered_rally_question_is_answered_about_that_rally():
    frames = _frames()
    if not frames:
        return
    lines = ROUTE.event_answer(IS.RALLY, frames, "What happened in Rally 2?")
    joined = " ".join(lines or [])
    assert "Rally 2" in joined
    assert "contact event" in joined
    assert "No rally winner measurement is available." in joined


def test_17_a_rally_that_does_not_exist_says_so():
    frames = _frames()
    if not frames:
        return
    joined = " ".join(ROUTE.event_answer(IS.RALLY, frames,
                                         "What happened in Rally 99?") or [])
    assert "not present in this analysis" in joined


def test_18_a_rally_answer_never_names_a_stroke():
    frames = _frames()
    if not frames:
        return
    from streamlit_app.services import stroke_service as STK
    joined = " ".join(ROUTE.event_answer(IS.RALLY, frames,
                                         "What happened in Rally 2?") or []).upper()
    for label in STK.STROKE_TAXONOMY:
        # The refusal sentence names them in order to refuse them; strip it first.
        body = joined.replace(STK.contact_frames(frames).get("not_confirmed", "").upper(),
                              "")
        body = body.split("A CONTACT CANDIDATE IS NEVER CALLED")[0]
        assert label.replace("_", " ") not in body, label


def test_19_a_measured_zero_survives_the_answer():
    """Rally 1 has a bounded window and no contacts. Zero is the measurement."""
    frames = _frames()
    if not frames:
        return
    detail = RLY.rally_details(frames, 1)
    if not detail["available"] or not detail["bounded"]:
        return
    joined = " ".join(ROUTE.event_answer(IS.RALLY, frames,
                                         "What happened in Rally 1?") or [])
    assert f"{detail['contact_count']} contact event" in joined


# ============================================================ 4. RECOMMENDATIONS
def test_20_every_review_carries_its_supporting_measurements():
    bundles, positions = _bundles(), _positions()
    if not bundles:
        return
    track = (bundles[0].get("name") or {}).get("track_id")
    for review in REC.reviews("Aarav", bundles[0], positions.get(track), _frames()):
        assert review["supported_by"], review
        assert review["status"] == "MEASURED"
        assert review["why"]


def test_21_a_review_without_its_measurement_is_not_offered():
    empty = REC.reviews("Aarav", None, None, [])
    assert empty == []


def test_22_each_review_describes_what_to_review_not_what_to_become():
    bundles, positions = _bundles(), _positions()
    if not bundles:
        return
    track = (bundles[0].get("name") or {}).get("track_id")
    for review in REC.reviews("Aarav", bundles[0], positions.get(track), _frames()):
        text = review["recommendation"].lower()
        assert text.startswith("review"), text
        for judgement in ("improve", "weak", "poor", "better", "should"):
            assert judgement not in text, (judgement, text)


def test_23_withheld_drills_name_the_measurement_they_would_need():
    withheld = REC.withheld()
    names = {entry["drill"] for entry in withheld}
    assert {"footwork drills", "endurance training", "smash drills"} <= names
    for entry in withheld:
        assert entry["reason"], entry


def test_24_no_withheld_drill_is_ever_recommended():
    bundles, positions = _bundles(), _positions()
    if not bundles:
        return
    track = (bundles[0].get("name") or {}).get("track_id")
    offered = " ".join(r["recommendation"].lower()
                       for r in REC.reviews("Aarav", bundles[0], positions.get(track),
                                            _frames()))
    for drill in REC.WITHHELD_DRILLS:
        assert drill not in offered, drill


def test_25_the_evidence_is_shown_in_the_ui():
    code = _code_only(os.path.join(VIEWS, "training.py"))
    assert "Why am I seeing this?" in code
    assert 'review["supported_by"]' in code


def test_26_the_recommendation_service_reads_availability_from_the_owners():
    """It never decides what "available" means; the report formatter and the event
    services do."""
    code = _code_only(os.path.join(SERVICES, "coach_recommendations.py"))
    block = code.split("def available_evidence(")[1].split("\ndef ")[0]
    assert "F.measurement(" in block
    assert "RLY.summary(" in block
    assert "STK.contact_frames(" in block


# ============================================================ 5. SUGGESTION GATING
def test_27_a_stroke_question_is_not_suggested_while_classification_is_inactive():
    offered = " ".join(item["question"].lower()
                       for item in SUG.for_events(_frames()))
    for stroke in ("smash", "drop shot", "clear", "net shot"):
        assert stroke not in offered, stroke


def test_28_a_rally_winner_question_is_never_suggested():
    offered = " ".join(item["question"].lower() for item in SUG.for_events(_frames()))
    for winner in ("who won", "winner", "win rally"):
        assert winner not in offered, winner


def test_29_rally_questions_are_suggested_when_rallies_exist():
    frames = _frames()
    if not frames:
        return
    offered = [item["question"] for item in SUG.for_events(frames)]
    assert any("Rally" in question for question in offered), offered


def test_30_no_event_suggestion_is_offered_without_the_capability():
    assert SUG.for_events([]) == []


def test_31_every_suggestion_carries_why_it_was_offered():
    for item in SUG.for_events(_frames()):
        assert item.get("reason"), item


# ============================================================ 6. DASHBOARD
def test_32_every_section_still_renders():
    analysis = _analysis()
    if not analysis:
        return
    for key in NAV.KEYS:
        at = _apptest(key, {"analysis": analysis})
        assert not at.exception, (key, [str(e.value)[:200] for e in at.exception])


def test_33_the_overview_sections_appear_in_the_specified_order():
    analysis = _analysis()
    if not analysis:
        return
    blob = " ".join(_md(_apptest("overview", {"analysis": analysis})))
    # Renamed by the phase-2 brief (§11): "Match summary" replaces "Match overview",
    # "Smart review suggestions" replaces "Coach recommendations", "What this system does
    # not measure" replaces "Data limitations", and "Available measurements" was added.
    # Every section previously asserted is still asserted here, in the new order.
    order = ("AI Badminton Coach", "Match summary", "AI Coach insights",
             "Player overview", "Player comparison", "Match story", "Player journey",
             "Court movement heatmap", "Movement insights", "Stroke summary",
             "Rally summary", "Smart review suggestions", "Available measurements",
             "Ask your AI Coach", "What this system does not measure")
    positions = []
    for section in order:
        assert section in blob, section
        positions.append(blob.index(section))
    assert positions == sorted(positions), list(zip(order, positions))


def test_34_the_deep_pages_are_not_replaced():
    for name in ("performance", "players", "comparison", "analytics", "ai_coach",
                 "strokes", "rallies", "story", "journey", "training"):
        assert os.path.isfile(os.path.join(VIEWS, f"{name}.py")), name


def test_35_a_preview_shows_less_than_its_page_never_something_different():
    """A preview calls the same service and renders a subset, so the two cannot disagree."""
    code = _code_only(os.path.join(DASH, "pillars", "coach_dashboard.py"))
    block = code.split("def story_preview(")[1].split("\ndef ")[0]
    assert "MS.chronology(" in block
    assert "[:6]" in block, "the preview is a slice of the same events"


def test_36_no_track_id_leaks_into_the_new_overview_sections():
    analysis = _analysis()
    if not analysis:
        return
    at = _apptest("overview", {"analysis": analysis})
    leaked = [t for t in _md(at) + [c.value for c in at.caption
                                    if isinstance(c.value, str)]
              if "track_" in t.lower() and not t.startswith("Track ID:")]
    assert not leaked, leaked


# ============================================================ 7. ARCHITECTURE
def test_37_the_new_work_adds_no_analytics_engine():
    for name in ("match_story.py", "intent_specificity.py",
                 "coach_recommendations.py", "coach_suggestions.py"):
        tree = ast.parse(_src(os.path.join(SERVICES, name)))
        for node in ast.walk(tree):
            if isinstance(node, ast.BinOp) and isinstance(
                    node.op, (ast.Mult, ast.Div, ast.Pow)):
                raise AssertionError(f"{name}: arithmetic at line {node.lineno}")


def test_38_no_new_movement_or_speed_calculation():
    for name in ("match_story.py", "player_journey.py", "coach_recommendations.py"):
        code = _code_only(os.path.join(SERVICES, name))
        for computed in ("speed =", "distance =", "coverage =", "math.sqrt", "hypot"):
            assert computed not in code, (name, computed)


def test_39_the_suggestion_service_resolves_no_player():
    code = _code_only(os.path.join(SERVICES, "coach_suggestions.py"))
    for bypass in ("PRR.", "resolve_player_reference", "VD.resolve("):
        assert bypass not in code, bypass


def test_40_rendering_changes_no_measurement():
    analysis = _analysis()
    if not analysis:
        return
    before = [{k: dict(v) for k, v in (b.get("cells") or {}).items()}
              for b in PPS.all_bundles(analysis)]
    for section in ("overview", "story", "training"):
        _apptest(section, {"analysis": analysis})
    after = [{k: dict(v) for k, v in (b.get("cells") or {}).items()}
             for b in PPS.all_bundles(analysis)]
    assert before == after


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from _runner import main
    main(dict(globals()), "coach_intelligence_phase")
