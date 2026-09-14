"""
Phase 2: match summary, journey events, evidence-backed reviews, intent actions.

WHAT THIS MODULE GUARDS
    Four surfaces that each look like a place to put a number the system does not have.

    A MATCH SUMMARY invites an overall figure. A JOURNEY invites an interpolated position
    between two samples. A REVIEW SUGGESTION invites "improve" where "review" was safe. A
    SUGGESTED ACTION invites a link to a view that does not exist.

    None of those failures announces itself: each renders as a normal, confident line.

Additive. One header label was renamed and its assertion repointed; named in the report.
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

from streamlit_app.services import coach_intelligence as CINT               # noqa: E402
from streamlit_app.services import coach_question_router as ROUTE           # noqa: E402
from streamlit_app.services import coach_recommendations as REC             # noqa: E402
from streamlit_app.services import intent_specificity as IS                 # noqa: E402
from streamlit_app.services import player_display_service as PDS            # noqa: E402
from streamlit_app.services import player_journey as PJ                     # noqa: E402
from streamlit_app.services import player_performance_service as PPS        # noqa: E402
from streamlit_app.services import player_reference_resolver as PRR         # noqa: E402
from streamlit_app.services import pipeline_service as PS                   # noqa: E402
from streamlit_app.services import rally_service as RLY                     # noqa: E402
from streamlit_app.services import stroke_service as STK                    # noqa: E402
from streamlit_app.services import visual_descriptor as VD                  # noqa: E402
from streamlit_app.dashboard.components import navigation as NAV            # noqa: E402

APP_DIR = os.path.join(ROOT, "streamlit_app")
DASH = os.path.join(APP_DIR, "dashboard")
APP = os.path.join(DASH, "app.py")
SERVICES = os.path.join(APP_DIR, "services")
VIEWS = os.path.join(DASH, "views")

CLIP = "pppp2222"
VIDEO_A = {"session_id": "p2_a", "video": f"C:/clips/{CLIP}.mp4", "players": []}
VIDEO_B = {"session_id": "p2_b", "video": "C:/clips/qqqq3333.mp4", "players": []}
TRACKS = ["track_1", "track_2", "track_3", "track_4"]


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
    return {t: VD.describe_position(p)
            for t, p in VD.points_by_track(_frames(), _bundles()).items()}


def _clean(analysis, tracks=TRACKS):
    for track in tracks:
        PDS.clear_name(analysis, track)


def _name(analysis, track, name):
    result = PDS.assign_name(analysis, track, name)
    assert result["saved"], result
    return result


def _labels(analysis=None, tracks=TRACKS):
    return PDS.resolve_all(analysis or VIDEO_A, tracks)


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


# ============================================================ 1. MATCH SUMMARY
def test_01_the_summary_reports_the_fields_the_brief_names():
    summary = CINT.match_summary(_analysis(), _bundles(), _frames(), _positions())
    for field in ("players_tracked", "timeline_events", "rallies_detected",
                  "movement_observations", "court_observations"):
        assert field in summary, field


def test_02_availability_is_stated_as_availability_not_as_a_count():
    """A count invites comparison with something. These are presence answers."""
    summary = CINT.match_summary(_analysis(), _bundles(), _frames(), _positions())
    for field in ("movement_observations", "court_observations"):
        assert summary[field] in (CINT.AVAILABLE, CINT.NOT_AVAILABLE), summary[field]


def test_03_the_summary_derives_no_score():
    summary = CINT.match_summary(_analysis(), _bundles(), _frames(), _positions())
    assert "No average, ranking or overall figure is derived" in \
        summary["no_derived_score"]
    for invented in ("score", "rating", "overall", "index"):
        assert invented not in str(summary.get("sentence", "")).lower(), invented


def test_04_the_summary_computes_nothing():
    code = _code_only(os.path.join(SERVICES, "coach_intelligence.py"))
    block = code.split("def match_summary(")[1].split("\ndef ")[0]
    for arithmetic in ("/ ", "* ", "sum(", "mean(", "round("):
        assert arithmetic not in block, arithmetic


def test_05_the_summary_reuses_the_existing_timeline_and_rally_services():
    code = _code_only(os.path.join(SERVICES, "coach_intelligence.py"))
    block = code.split("def match_summary(")[1].split("\ndef ")[0]
    assert "MAS.event_timeline(" in block
    assert "RLY.summary(" in block
    assert "match_overview(" in block


def test_06_an_empty_analysis_reports_absence_not_zero():
    summary = CINT.match_summary(None, [], [], {})
    assert summary["rallies_detected"] is None
    assert summary["movement_observations"] == CINT.NOT_AVAILABLE


def test_07_the_summary_names_no_winner_and_no_ranking():
    """
    The `not_measured` field is a DENIAL — "score, winner, rally count and match result
    are not measured by this pipeline" — so it is excluded before the scan and separately
    asserted to still be there. A check that cannot tell the denial from a claim fails on
    the sentence that makes the summary honest.
    """
    summary = CINT.match_summary(_analysis(), _bundles(), _frames(), _positions())
    assert "not measured" in summary["not_measured"].lower()
    assert "winner" in summary["not_measured"].lower(), "the denial names it"

    claimable = {k: v for k, v in summary.items() if k not in ("not_measured",)}
    body = json.dumps(claimable).lower()
    for claim in ("winner", "won", "best", "better", "ranked"):
        assert claim not in body, claim


# ============================================================ 2. PLAYER JOURNEY
def test_08_the_journey_carries_the_event_types_the_brief_names():
    assert set(PJ.EVENT_TYPES) >= {PJ.PLAYER_MOVEMENT, PJ.COURT_POSITION,
                                   PJ.CONTACT_EVENT, PJ.RALLY_START, PJ.RALLY_END}


def test_09_movement_events_appear_for_a_tracked_player():
    bundles = _bundles()
    if not bundles:
        return
    track = (bundles[0].get("name") or {}).get("track_id")
    rows = PJ.timeline(_frames(), track, "Aarav", bundles[0])
    movement = [r for r in rows if r["kind"] == PJ.PLAYER_MOVEMENT]
    assert movement, "no movement event from measured samples"


def test_10_every_movement_event_sits_on_a_measured_sample():
    """
    One row per sample, none between them. An interpolated row would put the player
    somewhere nothing observed them.
    """
    bundles = _bundles()
    if not bundles:
        return
    track = (bundles[0].get("name") or {}).get("track_id")
    points = VD.points_by_track(_frames(), [bundles[0]]).get(track) or []
    stamps = {p["timestamp"] for p in points if p.get("timestamp") is not None}
    rows = PJ.timeline(_frames(), track, "Aarav", bundles[0])
    for row in rows:
        if row["kind"] == PJ.PLAYER_MOVEMENT:
            assert row["at"] in stamps, row


def test_11_no_interpolation_between_samples():
    code = _code_only(os.path.join(SERVICES, "player_journey.py"))
    block = code.split("def _position_events(")[1].split("\ndef ")[0]
    for invented in ("interpolat", "linspace", "range(", "step"):
        assert invented not in block.lower(), invented


def test_12_a_court_position_event_only_where_a_region_is_named():
    """When the samples support no region there is no row: moving about is not a
    position."""
    code = _code_only(os.path.join(SERVICES, "player_journey.py"))
    block = code.split("def _position_events(")[1].split("\ndef ")[0]
    assert 'if not region["named"]' in block
    assert "VD.describe_position(" in block
    # And no boundary of its own.
    for own in ("COURT_LENGTH_M", "COURT_WIDTH_M", "0.5"):
        assert own not in block, own


def test_13_the_journey_stays_chronological():
    bundles = _bundles()
    if not bundles:
        return
    track = (bundles[0].get("name") or {}).get("track_id")
    stamps = [r["at"] for r in PJ.timeline(_frames(), track, "Aarav", bundles[0])
              if r["at"] is not None]
    assert stamps == sorted(stamps)


def test_14_a_player_with_no_samples_gets_no_movement_event():
    rows = PJ.timeline(_frames(), "track_does_not_exist", "Nobody", None)
    assert not [r for r in rows if r["kind"] == PJ.PLAYER_MOVEMENT]


def test_15_the_journey_infers_no_stroke_type():
    bundles = _bundles()
    if not bundles:
        return
    track = (bundles[0].get("name") or {}).get("track_id")
    # Matched on WORD BOUNDARIES. "SERVE" is a substring of "obSERVEd", and the journey
    # legitimately says "position observed" — a substring scan called that an inferred
    # serve. A label is only a label when it stands as a word.
    import re as _re
    body = " ".join(r["text"] for r in
                    PJ.timeline(_frames(), track, "Aarav", bundles[0])).upper()
    for label in STK.STROKE_TAXONOMY:
        pattern = r"" + _re.escape(label.replace("_", " ")) + r""
        assert not _re.search(pattern, body), label


def test_16_the_journey_infers_no_rally_winner():
    bundles = _bundles()
    if not bundles:
        return
    track = (bundles[0].get("name") or {}).get("track_id")
    body = " ".join(r["text"] for r in
                    PJ.timeline(_frames(), track, "Aarav", bundles[0])).lower()
    for claim in ("won", "winner", "lost", "point to"):
        assert claim not in body, claim


# ============================================================ 3. RECOMMENDATIONS
def test_17_every_review_has_the_four_required_fields():
    bundles, positions = _bundles(), _positions()
    if not bundles:
        return
    track = (bundles[0].get("name") or {}).get("track_id")
    reviews = REC.reviews("Aarav", bundles[0], positions.get(track), _frames())
    assert reviews
    for review in reviews:
        for field in ("title", "recommendation", "supported_by", "why_visible"):
            assert review.get(field), (field, review)


def test_18_every_recommendation_begins_with_review():
    bundles, positions = _bundles(), _positions()
    if not bundles:
        return
    track = (bundles[0].get("name") or {}).get("track_id")
    for review in REC.reviews("Aarav", bundles[0], positions.get(track), _frames()):
        assert review["recommendation"].startswith("Review"), review["recommendation"]
        assert review["title"].startswith("Review"), review["title"]


def test_19_no_recommendation_contains_judgement_language():
    bundles, positions = _bundles(), _positions()
    if not bundles:
        return
    track = (bundles[0].get("name") or {}).get("track_id")
    body = " ".join(
        f"{r['title']} {r['recommendation']} {r['why_visible']}"
        for r in REC.reviews("Aarav", bundles[0], positions.get(track), _frames())
    ).lower()
    for banned in ("improve", "you need to", "you are weak", "poor ", "better ",
                   "stronger", "weak"):
        assert banned not in body, banned


def test_20_the_mapping_covers_the_five_the_brief_names():
    keys = {entry["key"] for entry in REC.REVIEW_MAPPING}
    assert keys == {"movement_distance", "court_positions", "rally_duration",
                    "contact_events", "court_heatmap"}


def test_21_a_review_names_the_measurements_that_support_it():
    bundles, positions = _bundles(), _positions()
    if not bundles:
        return
    track = (bundles[0].get("name") or {}).get("track_id")
    evidence = REC.available_evidence(bundles[0], positions.get(track), _frames())
    for review in REC.reviews("Aarav", bundles[0], positions.get(track), _frames()):
        for name in review["supported_by"]:
            assert evidence.get(name), (name, review["title"])


# ============================================================ 4. WITHHELD
def test_22_the_withheld_concepts_are_named_with_their_reason():
    concepts = REC.withheld_concepts()
    names = {entry["concept"] for entry in concepts}
    assert {"Footwork Quality", "Technique Quality", "Stamina"} <= names
    for entry in concepts:
        assert entry["suggested"] is False
        assert entry["status"] == "NOT_MEASURED"
        assert "does not measure" in entry["reason"]


def test_23_a_withheld_concept_is_never_reported_as_zero():
    for entry in REC.withheld_concepts():
        assert "0" not in str(entry.get("status"))
        assert "not a value of zero" in entry["not_zero"]


def test_24_no_withheld_concept_appears_in_any_recommendation():
    bundles, positions = _bundles(), _positions()
    if not bundles:
        return
    track = (bundles[0].get("name") or {}).get("track_id")
    body = " ".join(f"{r['title']} {r['recommendation']}"
                    for r in REC.reviews("Aarav", bundles[0], positions.get(track),
                                         _frames())).lower()
    for entry in REC.withheld_concepts():
        assert entry["concept"].lower() not in body, entry["concept"]


def test_25_the_reason_describes_the_system_never_the_player():
    for entry in REC.withheld_concepts():
        reason = entry["reason"].lower()
        assert reason.startswith("the current analysis does not measure")
        for about_player in ("could not be assessed", "was not good", "the player is"):
            assert about_player not in reason, about_player


# ============================================================ 5. INTENT ACTIONS
def test_26_the_six_bands_are_declared_most_specific_first():
    assert IS.ACTION_ORDER == (IS.PLAYER_METRIC, IS.COMPARISON_METRIC,
                               IS.PLAYER_ANALYSIS, IS.MATCH_ANALYSIS,
                               IS.RALLY_ANALYSIS, IS.GENERAL)


def test_27_each_example_reaches_its_band():
    cases = (
        (IS.MOVEMENT, IS.LEVEL_METRIC, ["Aarav"], IS.PLAYER_METRIC),
        (IS.PLAYER_COMPARISON, IS.LEVEL_CATEGORY, ["Aarav", "Veer"],
         IS.COMPARISON_METRIC),
        (IS.MATCH_STORY, IS.LEVEL_MATCH, [], IS.MATCH_ANALYSIS),
        (IS.RALLY, IS.LEVEL_CATEGORY, [], IS.RALLY_ANALYSIS),
    )
    for intent, level, players, expected in cases:
        assert IS.actions(intent, level, players)["band"] == expected, (intent, level)


def test_28_a_comparison_beats_a_player_metric():
    """Two resolved players is a comparison however the question was phrased."""
    out = IS.actions(IS.MOVEMENT, IS.LEVEL_METRIC, ["Aarav", "Veer"])
    assert out["band"] == IS.COMPARISON_METRIC


def test_29_every_action_names_a_real_dashboard_section():
    for band in IS.ACTION_ORDER:
        for action in IS.actions_for_band(band) if hasattr(IS, "actions_for_band") \
                else IS.ACTIONS[band]:
            section = action[1] if isinstance(action, tuple) else action["section"]
            assert section in NAV.KEYS, (band, section)


def test_30_an_action_never_names_an_unresolved_player():
    out = IS.actions(IS.MOVEMENT, IS.LEVEL_METRIC, [])
    for action in out["actions"]:
        assert "None" not in action["label"]
        assert "{player}" not in action["label"]


def test_31_the_band_is_derived_from_the_decided_intent_not_the_question_again():
    code = _code_only(os.path.join(SERVICES, "intent_specificity.py"))
    block = code.split("def action_band(")[1].split("\ndef ")[0]
    for reread in ("re.search", "question", ".lower()"):
        assert reread not in block, reread


# ============================================================ 6. RESOLUTION & CONTEXT
def test_32_the_phase_adds_no_second_player_resolver():
    for name in ("coach_intelligence.py", "player_journey.py",
                 "coach_recommendations.py", "intent_specificity.py"):
        code = _code_only(os.path.join(SERVICES, name))
        for bypass in ("resolve_player_reference", "PRR.resolve(", "VD.resolve("):
            assert bypass not in code, (name, bypass)


def test_33_duplicate_names_stay_ambiguous():
    analysis = _analysis()
    if not analysis:
        return
    bundles = _bundles()
    tracks = [(b.get("name") or {}).get("track_id") for b in bundles]
    _clean(analysis, tracks)
    try:
        _name(analysis, tracks[0], "Aarav")
        _name(analysis, tracks[2], "Aarav")
        out = PRR.resolve("How did Aarav perform?", analysis,
                          player_labels=PDS.resolve_all(analysis, tracks))
        assert out["status"] == PRR.AMBIGUOUS
        assert out["player_ids"] == []
    finally:
        _clean(analysis, tracks)


def test_34_a_name_does_not_cross_videos():
    _clean(VIDEO_A)
    _clean(VIDEO_B)
    try:
        _name(VIDEO_A, "track_1", "Aarav")
        out = PRR.resolve("How did Aarav perform?", VIDEO_B,
                          player_labels=_labels(VIDEO_B))
        assert out["status"] != PRR.RESOLVED
    finally:
        _clean(VIDEO_A)
        _clean(VIDEO_B)


def test_35_no_ambiguity_is_broken_by_ordering_or_scoring():
    code = _code_only(os.path.join(SERVICES, "player_reference_resolver.py"))
    for shortcut in ("sorted(hits", "min(hits", "max(hits", "closest", "best_match"):
        assert shortcut not in code, shortcut


# ============================================================ 7. QUALITY
def test_36_a_measured_zero_survives():
    cards = CINT.movement_cards(
        {"name": {"track_id": "track_1"},
         "cells": {"movement_distance": {"value": 0.0, "unit": "meters",
                                         "evidence_status": "MEASURED",
                                         "evidence_id": "e"}}},
        "Aarav", ("movement_distance",))
    assert cards[0]["value_bearing"] is True
    assert "0" in cards[0]["value"]


def test_37_missing_and_unavailable_keep_different_words():
    missing = CINT.movement_cards(
        {"cells": {"movement_distance": {"value": None, "unit": "meters",
                                         "evidence_status": "MISSING",
                                         "evidence_id": "e"}}},
        "A", ("movement_distance",))[0]
    unavailable = CINT.movement_cards(
        {"cells": {"movement_distance": {"value": None, "unit": "meters",
                                         "evidence_status": "UNAVAILABLE",
                                         "evidence_id": "e"}}},
        "A", ("movement_distance",))[0]
    assert missing["explanation"] != unavailable["explanation"]
    assert "0" not in missing["value"] and "0" not in unavailable["value"]


def test_38_policy_not_locked_withholds_the_verdict_not_the_measurement():
    note = CINT.quality_note()
    assert note["bands_available"] is False
    bundles = _bundles()
    if bundles:
        assert any(c["value_bearing"] for c in CINT.movement_cards(bundles[0], "A"))


def test_39_the_rally_winner_stays_unavailable():
    winner = RLY.winner(_frames())
    assert winner["state"] == RLY.WINNER_UNAVAILABLE
    assert winner["winner"] is None


def test_40_no_stroke_label_is_activated():
    state = STK.activation_state(_frames())
    assert state["all_met"] is False
    for entry in STK.taxonomy(_frames()):
        assert entry["status"] == STK.INACTIVE


# ============================================================ 8. DASHBOARD & AST
def test_41_every_section_renders():
    analysis = _analysis()
    if not analysis:
        return
    for key in NAV.KEYS:
        at = _apptest(key, {"analysis": analysis})
        assert not at.exception, (key, [str(e.value)[:200] for e in at.exception])


def test_42_the_overview_shows_the_sections_the_brief_names():
    analysis = _analysis()
    if not analysis:
        return
    blob = " ".join(_md(_apptest("overview", {"analysis": analysis})))
    for section in ("Match summary", "Match story", "Player journey",
                    "Smart review suggestions", "Available measurements",
                    "Court movement heatmap",
                    "What this system does not measure"):
        assert section in blob, section


def test_43_the_existing_deep_pages_remain():
    for name in ("performance", "players", "comparison", "analytics", "ai_coach",
                 "overview", "strokes", "rallies", "story", "journey", "training"):
        assert os.path.isfile(os.path.join(VIEWS, f"{name}.py")), name


def test_44_no_dashboard_intelligence_module_calculates_a_measurement():
    for name in ("coach_intelligence.py", "player_journey.py",
                 "coach_recommendations.py", "intent_specificity.py",
                 "match_story.py"):
        tree = ast.parse(_src(os.path.join(SERVICES, name)))
        for node in ast.walk(tree):
            if isinstance(node, ast.BinOp) and isinstance(
                    node.op, (ast.Mult, ast.Div, ast.Pow)):
                raise AssertionError(f"{name}: arithmetic at line {node.lineno}")


def test_45_no_arithmetic_is_applied_to_an_evidence_value():
    for name in ("coach_intelligence.py", "player_journey.py",
                 "coach_recommendations.py"):
        code = _code_only(os.path.join(SERVICES, name))
        for pattern in ('["value"] +', '["value"] -', '["value"] *', '["value"] /'):
            assert pattern not in code, (name, pattern)


def test_46_a_refused_question_reaches_no_model():
    for question in ("Who is the better player?", "Who is fitter?",
                     "Who has better technique?", "Who won Rally 1?"):
        routed = ROUTE.route(question, VIDEO_A, _labels(VIDEO_A), [], frames=_frames())
        assert routed["reaches_model"] is False, question
        assert routed["sentences"], question


def test_47_no_track_id_leaks_into_the_overview():
    analysis = _analysis()
    if not analysis:
        return
    at = _apptest("overview", {"analysis": analysis})
    leaked = [t for t in _md(at) + [c.value for c in at.caption
                                    if isinstance(c.value, str)]
              if "track_" in t.lower() and not t.startswith("Track ID:")]
    assert not leaked, leaked


def test_48_rendering_changes_no_measurement():
    analysis = _analysis()
    if not analysis:
        return
    before = [{k: dict(v) for k, v in (b.get("cells") or {}).items()}
              for b in PPS.all_bundles(analysis)]
    for section in ("overview", "journey", "training"):
        _apptest(section, {"analysis": analysis})
    after = [{k: dict(v) for k, v in (b.get("cells") or {}).items()}
             for b in PPS.all_bundles(analysis)]
    assert before == after


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from _runner import main
    main(dict(globals()), "coach_phase2")
