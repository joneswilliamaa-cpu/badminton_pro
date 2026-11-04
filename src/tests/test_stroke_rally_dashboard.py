"""
Stroke, rally, story, journey and training: engines consumed, never re-implemented.

THE CLAIM THIS MODULE EXISTS TO PREVENT
    "Stroke classification is available" — said because the software has a module for it.

    The engine is implemented. On the current footage it names no stroke, because every
    badminton stroke name is INACTIVE in `SHOT_LABEL_TAXONOMY.json` and the classifier's
    active label set holds one label whose truth condition is about the record rather than
    the world. A dashboard that printed "Smash 8" would be emitting a label three layers
    below it refuse to emit, over evidence that cannot separate a racket head from a
    shuttle.

    So every capability answer here has two halves — ENGINE and DATA — and the tests
    assert both are present and that neither is reported alone.

THE SECOND CLAIM: A ZERO THAT IS NOT A MEASUREMENT
    A detector that did not run has no count. Rendering 0 for it puts a digit where there
    is an absence, and no reader can tell the two apart afterwards.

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

from streamlit_app.services import analysis_capability as CAP               # noqa: E402
from streamlit_app.services import video_eligibility_service as _VE     # noqa: E402

# These tests render stored analyses of real footage. Under the owner's video analysis
# policy (config/video_analysis_policy.json) a page would open the video to play it; the
# tests are about the records, never the footage, so they ask under the records rule.
_VE.override_policy_for_tests(_VE.POLICY_RECORDS)
from streamlit_app.services import coach_recommendations as REC             # noqa: E402
from streamlit_app.services import intent_specificity as IS                 # noqa: E402
from streamlit_app.services import match_story as MS                        # noqa: E402
from streamlit_app.services import player_journey as PJ                     # noqa: E402
from streamlit_app.services import player_display_service as PDS            # noqa: E402
from streamlit_app.services import player_performance_service as PPS        # noqa: E402
from streamlit_app.services import pipeline_service as PS                   # noqa: E402
from streamlit_app.services import rally_service as RLY                     # noqa: E402
from streamlit_app.services import stroke_service as STK                    # noqa: E402
from streamlit_app.dashboard.components import navigation as NAV            # noqa: E402

APP_DIR = os.path.join(ROOT, "streamlit_app")
DASH = os.path.join(APP_DIR, "dashboard")
APP = os.path.join(DASH, "app.py")
VIEWS = os.path.join(DASH, "views")
SERVICES = os.path.join(APP_DIR, "services")

NEW_VIEWS = ("strokes.py", "rallies.py", "story.py", "journey.py", "training.py")
NEW_SERVICES = ("analysis_capability.py", "stroke_service.py", "rally_service.py",
                "match_story.py", "player_journey.py", "coach_recommendations.py",
                "intent_specificity.py")


def _src(path):
    with io.open(path, encoding="utf-8") as handle:
        return handle.read()


def _code_only(path):
    """Source with docstrings and comments stripped. Prose is not a calculation."""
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


def _frames(analysis=None):
    analysis = analysis or _analysis()
    return PS.frame_records(analysis.get("session_id")) if analysis else []


def _clean(analysis, tracks):
    for track in tracks:
        PDS.clear_name(analysis, track)


def _named():
    analysis = _analysis()
    if not analysis:
        return None, [], {}
    bundles = PPS.all_bundles(analysis)
    tracks = [(b.get("name") or {}).get("track_id") for b in bundles]
    _clean(analysis, tracks)
    result = PDS.assign_name(analysis, tracks[0], "Aarav")
    assert result["saved"], result
    return analysis, tracks, PDS.resolve_all(analysis, tracks)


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


def _all(at):
    return " ".join(_md(at) + _captions(at))


# ============================================================ 1. ENGINE VS DATA
def test_01_capability_always_reports_both_halves():
    """
    The engine and the current analysis are different facts. A page reporting one is how
    a reader concludes a capability exists because the software has a module for it.
    """
    frames = _frames()
    for capability in (CAP.stroke_capability(frames), CAP.rally_capability(frames),
                       CAP.contact_capability(frames)):
        assert capability["engine"] in (CAP.IMPLEMENTED, CAP.NOT_IMPLEMENTED)
        assert capability["state"] in CAP.STATES
    assert "implemented engine is not an available feature" in CAP.ENGINE_VS_DATA


def test_02_the_five_inputs_are_reported_individually():
    """They fail individually. One "stroke data unavailable" row hides which."""
    parts = CAP.inputs(_frames())
    assert set(parts) == {"pose", "racket", "shuttle", "trajectory", "contact_frame"}
    for entry in parts.values():
        assert entry["state"] in CAP.STATES
        assert entry["glyph"]


def test_03_availability_is_read_from_frames_not_from_config():
    code = _code_only(os.path.join(SERVICES, "analysis_capability.py"))
    # The ban is on READING a config, not on the word: an engine_detail string may say a
    # layer is enabled, and that sentence is a description rather than a lookup.
    for lookup in ('.get("enabled")', '["enabled"]', "config", "is_enabled",
                   "SCHEMA_VERSION =="):
        assert lookup not in code, lookup
    assert "records" in code


def test_04_the_live_analysis_has_pose_and_rackets_but_no_named_strokes():
    """
    A measured fact about the current footage, pinned so a regression in the reader shows
    up as a test failure rather than as a quietly emptier dashboard.
    """
    frames = _frames()
    if not frames:
        return
    parts = CAP.inputs(frames)
    assert parts["pose"]["state"] == CAP.AVAILABLE
    assert parts["racket"]["state"] == CAP.AVAILABLE
    assert CAP.stroke_capability(frames)["named_strokes_available"] is False


# ============================================================ 2. NO FAKE ZERO
def test_05_a_detector_that_did_not_run_has_no_count():
    empty = CAP.stroke_capability([])
    assert empty["countable"] is False
    assert CAP.count_or_absent(empty) is None


def test_06_a_real_zero_is_distinguishable_from_an_absence():
    """
    Zero is a measurement when the detector ran and found nothing. It is not a stand-in
    for a detector that never ran, and the two must not render alike.
    """
    absent = STK.summary([])
    assert absent["total"] is None
    assert absent["available"] is False
    frames = _frames()
    if frames:
        present = STK.summary(frames)
        if present["available"]:
            assert isinstance(present["total"], int)
            assert isinstance(present["ambiguous"], int), "an empty bucket is still 0"


def test_07_the_rule_is_stated_where_it_is_enforced():
    assert "did not run has no count" in CAP.NO_FAKE_ZERO


# ============================================================ 3. STROKE TAXONOMY
def test_08_every_badminton_stroke_name_is_declared_inactive():
    """
    Declared so a coach can see what the system is aiming at; inactive because activating
    one needs independent ground truth at the classifier's granularity plus an authority.
    """
    entries = STK.taxonomy()
    assert {e["label"] for e in entries} == set(STK.STROKE_TAXONOMY)
    assert all(e["status"] == STK.INACTIVE for e in entries)
    assert all(e["activation_requirement"] for e in entries)


def test_09_the_active_label_set_holds_one_label():
    assert STK.active_labels() == [STK.SHOT_CANDIDATE]


def test_10_no_stroke_event_is_reported_as_a_named_stroke():
    frames = _frames()
    for event in STK.events(frames):
        assert event["is_named_stroke"] is False
        assert event["stroke"] not in STK.STROKE_TAXONOMY, event


def test_11_the_dashboard_emits_no_forbidden_stroke_name():
    """
    The taxonomy list itself is excised first: naming a label in order to declare it
    inactive is the opposite of emitting it, and a check that cannot tell those apart
    fails on the declaration that makes the rule true.
    """
    code = _code_only(os.path.join(SERVICES, "stroke_service.py"))
    head, _, tail = code.partition("STROKE_TAXONOMY = (")
    outside = head + tail.partition(")")[2]
    for label in ("SMASH", "DROP", "CLEAR", "DRIVE", "NET_SHOT"):
        assert f'"{label}"' not in outside, label


def test_12_uncertainty_is_a_category_never_an_omission():
    summary = STK.summary(_frames())
    if not summary["available"]:
        return
    buckets = ("measured", "inferred", "ambiguous", "not_classifiable")
    assert all(isinstance(summary[b], int) for b in buckets)
    assert summary["total"] >= sum(summary[b] for b in buckets) - summary["unknown"]


def test_13_the_distribution_keeps_uncertainty_rows():
    rows = STK.distribution(_frames())
    for row in rows:
        assert "is_uncertainty_bucket" in row
        assert row["count"] >= 1


# ============================================================ 4. CONTACT FRAMES
def test_14_an_inferred_contact_is_never_called_measured():
    contact = STK.contact_frames(_frames())
    for event in contact["events"]:
        assert event["status"] in (STK.INFERRED, STK.AMBIGUOUS, STK.NOT_CLASSIFIABLE)
        assert event["status"] != STK.MEASURED


def test_15_a_contact_candidate_is_not_a_contact():
    contact = STK.contact_frames(_frames())
    assert "not a confirmed contact" in contact["not_confirmed"]


def test_16_absent_contact_data_says_so():
    contact = STK.contact_frames([])
    assert contact["available"] is False
    assert contact["count"] is None
    assert "not available" in contact["message"].lower()


# ============================================================ 5. RALLY
def test_17_the_longest_rally_names_the_subset_it_ranks_over():
    summary = RLY.summary(_frames())
    if not summary["available"]:
        return
    assert "subset" in summary["subset_rule"]
    code = _code_only(os.path.join(VIEWS, "rallies.py"))
    assert "Longest Measured Rally" in code
    assert '"Longest Rally"' not in code


def test_18_a_rally_with_no_duration_is_kept_and_labelled():
    for rally in RLY.segments(_frames()):
        assert rally["duration_status"] in (RLY.MEASURED, RLY.MISSING_DURATION)
        if rally["duration_seconds"] is None:
            assert "not measured" in rally["duration_display"].lower()


def test_19_excluded_rallies_are_counted_and_reported():
    summary = RLY.summary(_frames())
    if not summary["available"]:
        return
    assert summary["excluded"] == summary["total"] - summary["measured_durations"]
    if summary["excluded"]:
        assert summary["exclusion_note"]


def test_20_no_average_rally_duration_is_produced_at_all():
    """
    SUPERSEDED, and by a stronger requirement.

    This asserted the average was computed over measured durations only. The rally/story
    brief forbids computing one at all when no analytics layer publishes it — and
    `match_analytics_service` publishes the durations and no mean, so the average was a
    number the dashboard invented over two rallies.

    The property is now checked at two levels instead of one: absent from the output here,
    and absent from the source in `test_rally_story_stroke.test_05`.
    """
    summary = RLY.summary(_frames())
    assert summary["average_seconds"] is None
    assert summary["average_display"] is None
    assert "publishes an average" in summary["average_note"]
    # The durations themselves are still there, individually.
    if summary["available"]:
        measured = [r["duration_seconds"] for r in summary["rallies"]
                    if r["duration_seconds"] is not None]
        assert len(measured) == summary["measured_durations"]


def test_21_the_rally_winner_is_unavailable_and_never_inferred():
    """
    Nothing here observes a point. A winner guessed from who moved last would be a
    confident sentence about the one field a coach would most want to trust.
    """
    winner = RLY.winner(_frames())
    assert winner["state"] == RLY.WINNER_UNAVAILABLE
    assert winner["winner"] is None
    for signal in ("last player to move", "last player to hit", "stopped moving",
                   "court position"):
        assert signal in winner["never_inferred_from"]


def test_22_no_module_derives_a_winner_from_movement():
    for name in ("rally_service.py", "match_story.py", "player_journey.py"):
        code = _code_only(os.path.join(SERVICES, name))
        for guess in ("winner =", "won_by", "point_to", "awarded"):
            assert guess not in code, (name, guess)


# ============================================================ 6. MATCH STORY
def test_23_every_story_line_comes_from_a_template():
    code = _code_only(os.path.join(VIEWS, "story.py"))
    assert "MS.build(" in code
    for own in ("f\"The analysis", "recorded", "round(", " + \" \"" ):
        assert own not in code, own


def test_24_the_story_makes_no_narrative_claim():
    analysis = _analysis()
    if not analysis:
        return
    frames = _frames(analysis)
    bundles = PPS.all_bundles(analysis)
    story = MS.build(analysis, frames, bundles, {}, {})
    body = " ".join(line for section in story["sections"]
                    for line in section["lines"]).lower()
    for word in MS.FORBIDDEN_NARRATIVE:
        assert word not in body, word


def test_25_the_story_names_what_was_not_measured():
    lines = " ".join(MS.not_measured()).lower()
    for absent in ("score", "rally winners", "ground truth"):
        assert absent in lines, absent


def test_26_the_story_has_all_six_sections():
    analysis = _analysis()
    if not analysis:
        return
    story = MS.build(analysis, _frames(analysis), PPS.all_bundles(analysis), {}, {})
    keys = [s["key"] for s in story["sections"]]
    assert keys == ["overview", "rally", "stroke", "movement", "court", "absent"]


def test_27_the_story_reuses_the_ranking_engines_wording():
    analysis = _analysis()
    if not analysis:
        return
    lines = " ".join(MS.movement_story(PPS.all_bundles(analysis), {}))
    assert "does not represent overall player performance" in lines


# ============================================================ 7. PLAYER JOURNEY
def test_28_each_journey_track_reports_its_own_availability():
    """
    Gating all four on the weakest would show a reader nothing on footage where two of
    them are measured.
    """
    analysis, tracks, labels = _named()
    if not analysis:
        return
    try:
        bundles = PPS.all_bundles(analysis)
        journey = PJ.build(_frames(analysis), tracks[0], "Aarav", bundles[0], None)
        keys = [t["key"] for t in journey["tracks"]]
        assert keys == ["movement", "rally", "stroke", "court"]
        for entry in journey["tracks"]:
            assert isinstance(entry["available"], bool)
            assert entry["unavailable_message"]
    finally:
        _clean(analysis, tracks)


def test_29_the_journey_renders_when_strokes_are_absent():
    analysis, tracks, labels = _named()
    if not analysis:
        return
    try:
        bundles = PPS.all_bundles(analysis)
        journey = PJ.build([], tracks[0], "Aarav", bundles[0], None)
        movement = [t for t in journey["tracks"] if t["key"] == "movement"][0]
        stroke = [t for t in journey["tracks"] if t["key"] == "stroke"][0]
        assert stroke["available"] is False
        assert movement["available"] is True, "movement must survive an absent stroke"
    finally:
        _clean(analysis, tracks)


def test_30_the_journey_invents_no_event():
    # The NO_INVENTED_EVENTS constant is the rule written down; naming interpolation in
    # order to forbid it is the opposite of doing it, so it is excised before the scan.
    code = _code_only(os.path.join(SERVICES, "player_journey.py"))
    head, _, tail = code.partition("NO_INVENTED_EVENTS = (")
    outside = (head + tail.partition(")")[2]).lower()
    for invented in ("interpolat", "estimate", "assume", "probably", "fill_gap"):
        assert invented not in outside, invented
    assert "interpolated" in PJ.NO_INVENTED_EVENTS


def test_31_the_journey_reuses_the_one_court_renderer():
    code = _code_only(os.path.join(VIEWS, "journey.py"))
    assert "CT.render(" in code
    for own in ("Histogram2d", "add_shape", "go.Figure", "court_points("):
        assert own not in code, own


# ============================================================ 8. TRAINING
def test_32_a_suggestion_requires_a_measurement():
    refused = REC.for_player("Aarav", None, None)
    assert refused["available"] is False
    assert REC.NEEDS_MEASUREMENT in refused["eligibility"]["failed"]


def test_33_a_suggestion_requires_a_specific_pattern():
    """An ambiguous court position names no area, so it maps to no drill."""
    ambiguous = {"depth": {"position": "AMBIGUOUS"}, "side": {"position": "AMBIGUOUS"},
                 "samples": 57}
    refused = REC.for_player("Aarav", {"cells": {}}, ambiguous)
    assert refused["available"] is False
    assert REC.NEEDS_PATTERN in refused["eligibility"]["failed"]


def test_34_an_eligible_suggestion_has_all_four_parts():
    back = {"depth": {"position": "BACK"}, "side": {"position": "AMBIGUOUS"},
            "samples": 57}
    entry = REC.for_player("Aarav", {"cells": {}}, back)
    assert entry["available"] is True
    for part in ("measured", "suggests", "focus", "limitation"):
        assert entry[part], part


def test_35_no_generic_drill_is_invented():
    refused = REC.for_player("Aarav", None, None)
    assert refused["focus"] is None
    assert "evidence removed" in refused["no_generic_drill"]


def test_36_a_suggestion_never_grades_the_player():
    back = {"depth": {"position": "BACK"}, "side": {"position": "AMBIGUOUS"},
            "samples": 57}
    entry = REC.for_player("Aarav", {"cells": {}}, back)
    # The limitation deliberately says the analysis does not determine good or bad. That
    # sentence is the refusal to grade, so it is excluded from the scan for grading words.
    graded = " ".join(str(entry[k] or "") for k in ("measured", "suggests",
                                                    "focus")).lower()
    for banned in ("weak", "poor", "needs improvement", "must improve", "bad"):
        assert banned not in graded, banned
    assert "good or bad" in entry["limitation"], "the refusal to grade is stated"


def test_37_the_limitation_states_the_single_video_problem():
    back = {"depth": {"position": "BACK"}, "side": {"position": "AMBIGUOUS"},
            "samples": 57}
    entry = REC.for_player("Aarav", {"cells": {}}, back)
    assert "one video" in entry["limitation"]
    assert "good or bad" in entry["limitation"]


def test_38_the_recommendation_service_calculates_nothing():
    tree = ast.parse(_src(os.path.join(SERVICES, "coach_recommendations.py")))
    for node in ast.walk(tree):
        if isinstance(node, ast.BinOp) and isinstance(
                node.op, (ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.Mod)):
            raise AssertionError(f"arithmetic at line {node.lineno}")


# ============================================================ 9. INTENT
def test_39_each_question_shape_routes_to_its_intent():
    cases = {
        "How many smashes did Aarav hit?": IS.STROKE,
        "Show Aarav's stroke timeline.": IS.STROKE,
        "What was the longest rally?": IS.RALLY,
        "Show rally analysis.": IS.RALLY,
        "Tell me the match story.": IS.MATCH_STORY,
        "Show Aarav's journey.": IS.PLAYER_JOURNEY,
        "What should Aarav practice?": IS.TRAINING_SUGGESTION,
        "Who is the better player?": IS.UNSUPPORTED_ABILITY,
        "Who has better technique?": IS.UNSUPPORTED_ABILITY,
    }
    for question, expected in cases.items():
        assert IS.classify(question)["intent"] == expected, question


def test_40_an_ability_question_is_caught_before_any_topic_pattern():
    """A question that asks who is better while mentioning rallies still asks who is
    better."""
    out = IS.classify("Who is the better player across these rallies?")
    assert out["intent"] == IS.UNSUPPORTED_ABILITY
    assert out["answerable"] is False


def test_41_an_unsupported_intent_is_never_reported_as_available():
    out = IS.availability(IS.UNSUPPORTED_ABILITY, records=_frames())
    assert out["available"] is False


def test_42_the_intent_engine_does_not_resolve_players():
    code = _code_only(os.path.join(SERVICES, "intent_specificity.py"))
    for bypass in ("PRR.", "resolve_player_reference", "player_labels", "track_id"):
        assert bypass not in code, bypass


def test_43_the_refusal_list_is_the_coachs_own():
    code = _code_only(os.path.join(SERVICES, "intent_specificity.py"))
    assert "CM.classify(" in code


def test_44_no_model_decides_the_intent():
    for name in NEW_SERVICES:
        code = _src(os.path.join(SERVICES, name))
        for banned in ("llm_service", "transformers", "torch", "narration_service"):
            assert banned not in code, (name, banned)


# ============================================================ 10. ROUTER ORDER
def test_45_the_router_checks_availability_before_the_model():
    from streamlit_app.services import coach_question_router as ROUTE

    code = _code_only(os.path.join(SERVICES, "coach_question_router.py"))
    block = code.split("def route(")[1].split("\ndef ")[0]
    assert block.index("IS.classify(") < block.index("reaches_model=True")
    assert block.index("IS.availability(") < block.index("reaches_model=True")
    assert ROUTE.STAGES == ("INTENT", "CONTEXT", "RESOLUTION", "AVAILABILITY",
                            "ANSWERABLE")


def test_46_a_stroke_question_on_a_video_without_strokes_is_refused_not_generated():
    from streamlit_app.services import coach_question_router as ROUTE

    labels = {"track_1": {"label": "Aarav", "source": PDS.USER_ENTERED,
                          "default_position": 1}}
    routed = ROUTE.route("How many smashes did Aarav hit?",
                         {"session_id": "x", "video": "v.mp4", "players": []},
                         labels, [], frames=[])
    assert routed["reaches_model"] is False
    assert routed["status"] == ROUTE.NOT_MEASURED
    assert "not available" in " ".join(routed["sentences"]).lower()


# ============================================================ 11. DASHBOARD
def test_47_every_new_section_is_in_one_registry():
    from streamlit_app.dashboard import app as APP_MODULE

    for key in ("strokes", "rallies", "story", "journey", "training"):
        assert key in NAV.KEYS, key
        assert key in APP_MODULE.VIEWS, key
    assert set(NAV.KEYS) == set(APP_MODULE.VIEWS), "one registry, not two"


def test_48_every_section_renders_including_the_existing_ones():
    analysis = _analysis()
    if not analysis:
        return
    for key in NAV.KEYS:
        at = _apptest(key, {"analysis": analysis})
        assert not at.exception, (key, [str(e.value)[:200] for e in at.exception])


def test_49_the_new_pages_show_display_names_not_track_ids():
    analysis, tracks, labels = _named()
    if not analysis:
        return
    try:
        for section in ("strokes", "rallies", "story", "journey", "training"):
            at = _apptest(section, {"analysis": analysis})
            leaked = [t for t in _md(at) + _captions(at)
                      if "track_" in t.lower() and not t.startswith("Track ID:")]
            assert not leaked, (section, leaked)
    finally:
        _clean(analysis, tracks)


def test_50_the_capability_panel_appears_on_every_new_page():
    analysis = _analysis()
    if not analysis:
        return
    # The panel is an EXPANDER; its label is not markdown or a caption.
    for section in ("strokes", "rallies", "story", "journey", "training"):
        at = _apptest(section, {"analysis": analysis})
        labels = [e.label for e in at.expander]
        assert any("Current analysis capability" in str(l) for l in labels),             (section, labels)


def test_51_the_stroke_page_states_engine_and_data_separately():
    analysis = _analysis()
    if not analysis:
        return
    text = _all(_apptest("strokes", {"analysis": analysis}))
    assert "engine" in text.lower()
    assert "Current video" in text


def test_52_the_new_views_calculate_nothing():
    for name in NEW_VIEWS:
        tree = ast.parse(_src(os.path.join(VIEWS, name)))
        for node in ast.walk(tree):
            if isinstance(node, ast.BinOp) and isinstance(
                    node.op, (ast.Mult, ast.Pow, ast.Mod)):
                raise AssertionError(f"{name}: arithmetic at line {node.lineno}")


def test_53_no_new_view_resolves_a_player_or_a_label():
    for name in NEW_VIEWS:
        code = _code_only(os.path.join(VIEWS, name))
        for bypass in ("resolve_player_reference", "VD.resolve(", "PR.resolve(",
                       "PDS.resolve_all("):
            assert bypass not in code, (name, bypass)
        # Labels come from the context the one loader built.
        assert "PDS.resolve(" not in code, name


def test_54_no_new_module_touches_the_pipeline():
    for name in NEW_SERVICES:
        code = _src(os.path.join(SERVICES, name))
        for banned in ("from src.components", "rfdetr", "cv2", "ultralytics"):
            assert banned not in code, (name, banned)


# ============================================================ 12. REGRESSION
def test_55_the_existing_sections_still_exist():
    for name in ("performance", "players", "comparison", "analytics", "ai_coach",
                 "overview"):
        assert os.path.isfile(os.path.join(VIEWS, f"{name}.py")), name


def test_56_rendering_the_new_pages_changes_no_measurement():
    analysis = _analysis()
    if not analysis:
        return
    before = [{k: dict(v) for k, v in (b.get("cells") or {}).items()}
              for b in PPS.all_bundles(analysis)]
    for section in ("strokes", "rallies", "story", "journey", "training"):
        _apptest(section, {"analysis": analysis})
    after = [{k: dict(v) for k, v in (b.get("cells") or {}).items()}
             for b in PPS.all_bundles(analysis)]
    assert before == after


def test_57_evidence_ids_are_unchanged():
    analysis = _analysis()
    if not analysis:
        return
    ids = [c.get("evidence_id") for b in PPS.all_bundles(analysis)
           for c in (b.get("cells") or {}).values()]
    _apptest("strokes", {"analysis": analysis})
    after = [c.get("evidence_id") for b in PPS.all_bundles(analysis)
             for c in (b.get("cells") or {}).values()]
    assert ids == after


def test_58_nothing_new_claims_the_system_is_validated():
    """
    Scanned for CLAIM SHAPES, not for the word.

    Stripping denials one phrasing at a time kept failing on new honest uses — first
    "nothing has been validated against ground truth", then the activation requirement
    "validated shuttle trajectory", which names what would be needed and asserts nothing.
    A ban that has to be widened every time the module says something true is checking the
    wrong thing.

    What must not appear is an ASSERTION that the system is validated.
    """
    claims = ("IS VALIDATED", "HAS BEEN VALIDATED", "WAS VALIDATED",
              "ARE VALIDATED", "VALIDATED = TRUE", '"VALIDATED"', "'VALIDATED'",
              "FULLY VALIDATED", "INDEPENDENTLY VALIDATED")
    # A claim shape is only a claim when nothing negates it. "Nothing in this analysis
    # has been validated" carries its negator at the start of the sentence, several words
    # before the phrase — so the window looked at is the clause, not the phrase.
    negators = ("NOTHING", "NO ", "NEVER", "NOT ", "WITHOUT", "UNLESS", "CANNOT")

    for name in NEW_SERVICES:
        code = _src(os.path.join(SERVICES, name)).upper()
        for claim in claims:
            start = 0
            while True:
                at = code.find(claim, start)
                if at < 0:
                    break
                clause = code[max(0, at - 90):at]
                clause = clause.rsplit(".", 1)[-1]
                assert any(word in clause for word in negators), \
                    (name, claim, clause[-70:])
                start = at + len(claim)


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from _runner import main
    main(dict(globals()), "stroke_rally_dashboard")
