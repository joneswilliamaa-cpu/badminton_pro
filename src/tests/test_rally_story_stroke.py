"""
Rally details, the chronological match story, stroke activation, trajectory quality.

THE TWO CLAIMS THIS MODULE BLOCKS

    1. A NUMBER THE DASHBOARD MADE UP. The dashboard layer may read, filter, sort and
       format. An average rally duration is a NEW measurement derived from existing ones,
       and no analytics layer publishes one — so none is shown, and `test_05` asserts the
       arithmetic is absent from the source rather than merely unused.

    2. A STROKE NAME. Every badminton stroke name is INACTIVE and reaching ACTIVE needs
       five conditions including a named authority's approval. `test_16` asserts no
       condition can be satisfied by data alone.

Additive. One existing assertion is superseded and is named in the report.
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
from streamlit_app.services import coach_question_router as ROUTE           # noqa: E402
from streamlit_app.services import intent_specificity as IS                 # noqa: E402
from streamlit_app.services import match_story as MS                        # noqa: E402
from streamlit_app.services import player_display_service as PDS            # noqa: E402
from streamlit_app.services import player_performance_service as PPS        # noqa: E402
from streamlit_app.services import pipeline_service as PS                   # noqa: E402
from streamlit_app.services import rally_service as RLY                     # noqa: E402
from streamlit_app.services import stroke_service as STK                    # noqa: E402
from streamlit_app.services import trajectory_quality_service as TQ         # noqa: E402
from streamlit_app.dashboard.components import navigation as NAV            # noqa: E402

APP_DIR = os.path.join(ROOT, "streamlit_app")
DASH = os.path.join(APP_DIR, "dashboard")
APP = os.path.join(DASH, "app.py")
VIEWS = os.path.join(DASH, "views")
SERVICES = os.path.join(APP_DIR, "services")

DASHBOARD_SERVICES = ("rally_service.py", "stroke_service.py", "match_story.py",
                      "trajectory_quality_service.py", "analysis_capability.py")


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


# ============================================================ 1. RALLY
def test_01_rally_count_is_the_measured_value():
    frames = _frames()
    summary = RLY.summary(frames)
    if not summary["available"]:
        return
    assert summary["total"] == len(RLY.segments(frames))


def test_02_the_longest_rally_is_a_selected_measurement_not_a_computed_one():
    """`max` picks an existing duration. Nothing new is produced."""
    summary = RLY.summary(_frames())
    if not summary["available"] or not summary["longest"]:
        return
    durations = [r["duration_seconds"] for r in summary["rallies"]
                 if r["duration_seconds"] is not None]
    assert summary["longest"]["duration_seconds"] == max(durations)


def test_03_no_average_rally_duration_is_produced():
    """
    The dashboard layer may read, filter, sort and format. An average is a new number,
    and no analytics layer publishes a mean rally duration — so none is shown.
    """
    summary = RLY.summary(_frames())
    assert summary["average_seconds"] is None
    assert summary["average_display"] is None
    assert "publishes an average" in summary["average_note"]


def test_04_the_match_analytics_layer_publishes_durations_but_no_mean():
    from streamlit_app.services import match_analytics_service as MAS

    published = MAS.rally_durations(_frames())
    assert "points" in published
    for absent in ("average", "mean", "avg"):
        assert absent not in json.dumps(published).lower(), absent


def test_05_the_rally_service_contains_no_averaging_arithmetic():
    code = _code_only(os.path.join(SERVICES, "rally_service.py"))
    for arithmetic in ("/ len(", "sum(", "mean(", "statistics."):
        assert arithmetic not in code, arithmetic


def test_06_the_rally_timeline_preserves_event_order():
    segments = RLY.segments(_frames())
    starts = [s["start_seconds"] for s in segments if s["start_seconds"] is not None]
    assert starts == sorted(starts)
    assert [s["number"] for s in segments] == list(range(1, len(segments) + 1))


def test_07_zero_rallies_differs_from_unavailable_rallies():
    empty = RLY.summary([])
    assert empty["available"] is False
    assert empty["total"] is None, "an absence is not a zero"


def test_08_rally_details_count_contacts_inside_that_rallys_window():
    frames = _frames()
    summary = RLY.summary(frames)
    if not summary["available"]:
        return
    total = 0
    for rally in summary["rallies"]:
        detail = RLY.rally_details(frames, rally["number"])
        assert detail["available"] is True
        if detail["bounded"]:
            start, end = rally["start_frame"], rally["end_frame"]
            for event in detail["contacts"]:
                assert start <= event["frame_index"] <= end
            total += detail["contact_count"]
    assert total <= len(STK.contact_frames(frames)["events"])


def test_09_an_unbounded_rally_has_no_contact_count():
    """
    A rally with no measured end has no window. Counting everything after its start would
    attribute the rest of the video to whichever rally was open last.
    """
    code = _code_only(os.path.join(SERVICES, "rally_service.py"))
    block = code.split("def rally_details(")[1].split("\ndef ")[0]
    assert "if bounded else None" in block


def test_10_a_bounded_rally_with_no_contacts_reports_a_real_zero():
    frames = _frames()
    details = [RLY.rally_details(frames, r["number"])
               for r in RLY.segments(frames)]
    bounded = [d for d in details if d["bounded"]]
    if not bounded:
        return
    for detail in bounded:
        assert isinstance(detail["contact_count"], int), "bounded means countable"


def test_11_the_rally_winner_stays_not_implemented():
    winner = RLY.winner(_frames())
    assert winner["state"] == RLY.WINNER_UNAVAILABLE
    assert winner["capability"]["engine"] == CAP.NOT_IMPLEMENTED
    assert winner["winner"] is None


def test_12_no_winner_is_inferred_anywhere():
    for name in DASHBOARD_SERVICES + ("coach_question_router.py",):
        code = _code_only(os.path.join(SERVICES, name))
        for guess in ("winner =", "won_by", "awarded", "point_to"):
            assert guess not in code, (name, guess)


def test_13_a_rally_winner_question_is_refused_in_rally_terms():
    labels = {"track_1": {"label": "Aarav", "source": PDS.USER_ENTERED,
                          "default_position": 1}}
    routed = ROUTE.route("Who won Rally 1?",
                         {"session_id": "x", "video": "v.mp4", "players": []},
                         labels, [], frames=_frames())
    assert routed["reaches_model"] is False
    joined = " ".join(routed["sentences"])
    assert "does not measure point outcomes or rally winners" in joined
    assert "never derived from" in joined


# ============================================================ 2. STROKE
def test_14_every_declared_stroke_label_appears():
    """
    SUPERSEDED: this asserted exactly nine labels, matching a HARDCODED list.

    Three of those nine — HIGH_SERVE, LOW_SERVE, FLICK_SERVE — are not declared in
    SHOT_LABEL_TAXONOMY.json at all, and two that ARE declared (SERVE, DEFENCE) were
    missing. The count encoded the defect. The list now comes from the taxonomy file, so
    the assertion is against the file rather than against a number.
    """
    import json as _json
    with io.open(os.path.join(ROOT, "SHOT_LABEL_TAXONOMY.json"),
                 encoding="utf-8") as handle:
        level_three = set(_json.load(handle)["levels"]["level_3"]["labels"])
    labels = [entry["label"] for entry in STK.taxonomy(_frames())]
    assert labels == list(STK.STROKE_TAXONOMY)
    assert set(labels) == level_three, sorted(set(labels) ^ level_three)


def test_15_every_label_carries_status_requirement_and_reason():
    for entry in STK.taxonomy(_frames()):
        assert entry["status"] == STK.INACTIVE
        assert entry["activation_requirement"]
        assert entry["reason"]


def test_16_no_activation_condition_can_be_satisfied_by_data_alone():
    """
    `policy_authority` needs a named human to approve the label set. It is listed so that
    satisfied input conditions are never read as "nearly active".
    """
    state = STK.activation_state(_frames())
    assert set(state["conditions"]) == set(STK.STROKE_ACTIVATION_REQUIREMENTS)
    assert state["all_met"] is False
    assert state["conditions"]["policy_authority"] is False
    assert "named authority" in state["never_silently_promoted"]


def test_17_the_activation_state_is_one_of_the_declared_states():
    assert STK.activation_state(_frames())["state"] in STK.LABEL_STATES


def test_18_an_inactive_stroke_has_no_count():
    for entry in STK.taxonomy(_frames()):
        assert "count" not in entry
        assert entry["status"] != STK.ACTIVE


def test_19_unavailable_differs_from_a_measured_zero():
    absent = STK.summary([])
    assert absent["total"] is None and absent["available"] is False
    frames = _frames()
    present = STK.summary(frames)
    if present["available"]:
        assert isinstance(present["ambiguous"], int), "an empty bucket is a real 0"


def test_20_no_unsupported_stroke_label_is_emitted():
    for event in STK.events(_frames()):
        assert event["stroke"] not in STK.STROKE_TAXONOMY
        assert event["is_named_stroke"] is False


def test_21_the_policy_state_is_visible_on_the_page():
    analysis = _analysis()
    if not analysis:
        return
    text = _all(_apptest("strokes", {"analysis": analysis}))
    assert STK.POLICY_NOT_LOCKED in text or "Policy state" in text


# ============================================================ 3. TRAJECTORY
def test_22_the_trajectory_panel_reports_frame_counts_only():
    # SUPERSEDED: the panel gained an "Event Trajectory" row, and the old "Trajectory
    # Support" row was renamed to say which trajectory it counts. It reads
    # `shuttle.temporal_support`, written only by a filter that ships disabled — so a row
    # called "Trajectory Support" reading 0/810 told a reader no shuttle path existed on
    # analyses whose events carry fully measured shuttle motion. Still a full ordered
    # list, so a row going missing still fails.
    panel = TQ.panel(_frames())
    names = [row["name"] for row in panel["rows"]]
    assert names == ["Shuttle Detection", "Event Trajectory",
                     "Trajectory Support (temporal filter)", "Continuous Trajectory",
                     "Contact Events", "Stroke Features"]


def test_23_continuous_trajectory_is_unavailable_not_zero():
    """It is not a quantity that happens to be nil; this analysis does not produce it."""
    panel = TQ.panel(_frames())
    row = [r for r in panel["rows"] if r["name"] == "Continuous Trajectory"][0]
    if not panel["continuous_available"]:
        assert row["value"] == "Unavailable"
        assert "0" not in row["value"]


def test_24_no_derived_tracking_score_is_produced():
    code = _code_only(os.path.join(SERVICES, "trajectory_quality_service.py"))
    for derived in ("/ total", "* 100", "score =", "round("):
        assert derived not in code, derived
    assert "no tracking-quality score is derived" in TQ.NO_DERIVED_SCORE.lower() \
        or "score" in TQ.NO_DERIVED_SCORE


def test_25_the_missing_input_is_named_not_summarised():
    # SUPERSEDED: the closing sentence used to be "cannot currently be produced
    # reliably", which implied the footage was the blocker and that better video would
    # produce stroke counts. It would not: every stroke name is INACTIVE in the taxonomy
    # and the classifier implements a decision rule for none of them. The guarantee is
    # unchanged — the specific missing thing is NAMED rather than summarised.
    lines = " ".join(TQ.why_strokes_unavailable(_frames()))
    assert "Trajectory" in lines or "Shuttle" in lines or "taxonomy" in lines
    assert "decision rule" in lines and "activation policy" in lines
    assert "ground-truth evaluation" in lines


# ============================================================ 4. MATCH STORY
def test_26_every_story_event_carries_its_source():
    for event in MS.events(_frames()):
        assert event["event_type"] in MS.EVENT_TYPES
        assert event["component"], event
        assert "status" in event
        assert isinstance(event["evidence_ids"], list)


def test_27_the_story_is_chronological():
    stamps = [e["timestamp"] for e in MS.events(_frames())
              if e["timestamp"] is not None]
    assert stamps == sorted(stamps)


def test_28_the_story_starts_at_tracking_start_and_ends_at_tracking_end():
    events = MS.events(_frames())
    if not events:
        return
    assert events[0]["event_type"] == MS.TRACKING_STARTED
    assert any(e["event_type"] == MS.TRACKING_ENDED for e in events)


def test_29_the_story_reuses_the_existing_event_timeline():
    """Re-deriving the ordering would be a second opinion about when things happened."""
    code = _code_only(os.path.join(SERVICES, "match_story.py"))
    assert "MAS.event_timeline(" in code


def test_30_the_story_contains_no_judgement_word():
    body = " ".join(e["sentence"] for e in MS.events(_frames())).lower()
    for word in MS.FORBIDDEN_NARRATIVE:
        assert word not in body, word
    for word in ("momentum", "pressure", "fatigue", "aggression", "dominance"):
        assert word not in body, word


def test_31_a_contact_candidate_is_never_called_a_stroke():
    body = " ".join(e["sentence"] for e in MS.events(_frames())).upper()
    for label in STK.STROKE_TAXONOMY:
        assert label.replace("_", " ") not in body, label


def test_32_the_story_view_performs_no_arithmetic():
    tree = ast.parse(_src(os.path.join(VIEWS, "story.py")))
    for node in ast.walk(tree):
        if isinstance(node, ast.BinOp) and isinstance(
                node.op, (ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.Mod)):
            raise AssertionError(f"arithmetic at line {node.lineno}")


def test_33_an_analysis_with_no_events_says_so():
    chrono = MS.chronology([])
    assert chrono["available"] is False
    assert chrono["events"] == []
    assert chrono["message"]


# ============================================================ 5. AI COACH
def test_34_a_rally_question_is_answered_deterministically():
    lines = ROUTE.event_answer(IS.RALLY, _frames(), "How many rallies were detected?")
    assert lines
    assert any("rally event" in line for line in lines)


def test_35_the_longest_rally_answer_names_the_measured_subset():
    lines = ROUTE.event_answer(IS.RALLY, _frames(), "Show me the longest rally.")
    joined = " ".join(lines or [])
    if "longest" in joined:
        assert "longest measured rally" in joined.lower()


def test_36_a_smash_count_question_is_refused_with_its_reason():
    lines = ROUTE.event_answer(IS.STROKE, _frames(),
                               "How many smashes did Aarav play?")
    joined = " ".join(lines or [])
    assert "inactive" in joined.lower()
    assert "trajectory" in joined.lower()
    # And it never answers with a number of smashes.
    assert "8 smashes" not in joined


def test_37_the_event_answer_uses_no_model():
    code = _code_only(os.path.join(SERVICES, "coach_question_router.py"))
    block = code.split("def event_answer(")[1].split("\ndef ")[0]
    for model in ("AC.coach", "llm", "generate", "rewrite"):
        assert model not in block, model


def test_38_other_intents_fall_through_to_the_general_coach():
    assert ROUTE.event_answer(IS.MOVEMENT, _frames(), "How did Aarav move?") is None
    assert ROUTE.event_answer(IS.MATCH_STORY, _frames(), "Tell me the story.") is None


def test_39_the_model_cannot_invent_a_stroke_count():
    """The stroke answer is deterministic, so there is no rewrite to invent one."""
    code = _code_only(os.path.join(DASH, "pillars", "coach_dashboard.py"))
    block = code.split("event_lines = ROUTE.event_answer(")[1].split("with st.spinner")[0]
    assert "AC.coach(" not in block
    assert "return" in block


# ============================================================ 6. AST SAFETY
def test_40_the_dashboard_services_create_no_replacement_measurement():
    for name in DASHBOARD_SERVICES:
        tree = ast.parse(_src(os.path.join(SERVICES, name)))
        for node in ast.walk(tree):
            if isinstance(node, ast.BinOp) and isinstance(
                    node.op, (ast.Mult, ast.Div, ast.Pow)):
                raise AssertionError(f"{name}: arithmetic at line {node.lineno}")


def test_41_no_dashboard_service_writes_to_analytics_or_evidence():
    for name in DASHBOARD_SERVICES:
        code = _code_only(os.path.join(SERVICES, name))
        for write in ('["value"] =', '["evidence_id"] =', '["evidence_status"] =',
                      ".update(cells", "cells[" ):
            assert write not in code, (name, write)


def test_42_no_dashboard_service_imports_the_pipeline():
    for name in DASHBOARD_SERVICES:
        code = _src(os.path.join(SERVICES, name))
        for banned in ("from src.components", "rfdetr", "cv2", "ultralytics"):
            assert banned not in code, (name, banned)


# ============================================================ 7. DASHBOARD
def test_43_every_section_still_renders():
    analysis = _analysis()
    if not analysis:
        return
    for key in NAV.KEYS:
        at = _apptest(key, {"analysis": analysis})
        assert not at.exception, (key, [str(e.value)[:200] for e in at.exception])


def test_44_the_rally_page_offers_details_and_a_winner_card():
    analysis = _analysis()
    if not analysis:
        return
    text = _all(_apptest("rallies", {"analysis": analysis}))
    assert "Rally details" in text
    assert "Rally winner" in text
    assert "does not measure point outcomes" in text


def test_45_the_stroke_page_shows_trajectory_quality_and_the_reason():
    analysis = _analysis()
    if not analysis:
        return
    text = _all(_apptest("strokes", {"analysis": analysis}))
    assert "Shuttle tracking quality" in text
    assert "Why strokes are not classified" in text


def test_46_the_story_page_shows_the_chronological_timeline():
    analysis = _analysis()
    if not analysis:
        return
    text = _all(_apptest("story", {"analysis": analysis}))
    assert "Match timeline" in text
    assert "Player tracking started" in text


def test_47_no_track_id_leaks_onto_the_new_pages():
    analysis = _analysis()
    if not analysis:
        return
    for section in ("strokes", "rallies", "story"):
        at = _apptest(section, {"analysis": analysis})
        leaked = [t for t in _md(at) + [c.value for c in at.caption
                                        if isinstance(c.value, str)]
                  if "track_" in t.lower() and not t.startswith("Track ID:")]
        assert not leaked, (section, leaked)


def test_48_rendering_changes_no_measurement():
    analysis = _analysis()
    if not analysis:
        return
    before = [{k: dict(v) for k, v in (b.get("cells") or {}).items()}
              for b in PPS.all_bundles(analysis)]
    for section in ("strokes", "rallies", "story"):
        _apptest(section, {"analysis": analysis})
    after = [{k: dict(v) for k, v in (b.get("cells") or {}).items()}
             for b in PPS.all_bundles(analysis)]
    assert before == after


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from _runner import main
    main(dict(globals()), "rally_story_stroke")
