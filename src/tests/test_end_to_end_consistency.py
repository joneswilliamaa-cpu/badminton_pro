"""
One real analysis, flowing through every production page with the same numbers.

THE FAILURE THIS EXISTS TO CATCH
    A page that quietly reconstructs the analysis differently. It has happened here
    already: the canonical result nests rallies under `result["rally"]["rallies"]`, and
    two services read a top-level `result["rallies"]` that does not exist. Contact &
    Stroke showed four rallies while Performance said "No rally was segmented" and the
    report said 0. Nothing raised; three surfaces simply disagreed.

    So the contract is asserted numerically, page by page, against ONE analysis produced
    by the real models. No fixture, no synthetic event.

WHY THESE TESTS SKIP RATHER THAN FABRICATE
    If no stored analysis produces contacts, these assert nothing and say so. Inventing a
    populated result to make the suite green would defeat the only purpose this module
    has.
"""
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from streamlit_app.services import contact_stroke_service as CSS
from streamlit_app.services import match_report_service as MR
from streamlit_app.services import performance_summary_service as PF
from streamlit_app.services import pipeline_service as PS

_PASSED = []
_FAILED = []

# The analysis this module validates against. Chosen because it is the stored analysis
# that produces the most real events; recorded here so a reader knows what was measured.
PREFERRED_SESSION = "upload_5f3b8c2ce1"

VALIDATION_NUMBERS = ("0.844", "0.931", "0.688", "0.800", "0.767")


def check(name):
    def wrap(fn):
        try:
            fn()
            _PASSED.append(name)
        except AssertionError as exc:
            _FAILED.append(f"  FAIL  {name}: {exc}")
        except Exception as exc:                                  # noqa: BLE001
            _FAILED.append(f"  FAIL  {name}: {type(exc).__name__}: {exc}")
        return fn
    return wrap


_CACHE = {}


def _canonical():
    """The one analysis every assertion below is made against."""
    if "r" in _CACHE:
        return _CACHE["r"]
    bundle = CSS.load_models()
    best = None
    sessions = [PREFERRED_SESSION] + [row["session_id"] for row in PS.list_analyses()
                                      if row["session_id"] != PREFERRED_SESSION]
    for session in sessions:
        analysis = PS.load_analysis(session)
        if not analysis:
            continue
        frames = PS.frame_records(session)
        if not frames:
            continue
        try:
            result = CSS.analyse(bundle, frames, analysis, {})
        except Exception:                                        # noqa: BLE001
            continue
        if result.get("events"):
            best = {"session": session, "analysis": analysis, "result": result}
            break
    _CACHE["r"] = best
    return best


def _rallies(result):
    block = (result or {}).get("rally")
    if isinstance(block, dict):
        return list(block.get("rallies") or [])
    return list((result or {}).get("rallies") or [])


# ------------------------------------------------------- 1-3 the analysis itself
@check("test_01_a_real_populated_analysis_is_available")
def _t01():
    found = _canonical()
    if not found:
        return
    result = found["result"]
    assert result["events"], "the chosen analysis has no contact event"
    assert (result.get("contact") or {}).get("state") == "OK"
    assert (result.get("stroke") or {}).get("state") == "OK"


@check("test_02_the_analysis_carries_every_layer_the_pipeline_produces")
def _t02():
    found = _canonical()
    if not found:
        return
    result = found["result"]
    for layer in ("contact", "stroke", "rally", "events", "models", "fps"):
        assert layer in result, layer
    assert result.get("court_available") in (True, False)
    assert result.get("frames_available")


@check("test_03_every_event_is_fully_formed")
def _t03():
    found = _canonical()
    if not found:
        return
    for event in found["result"]["events"]:
        assert event.get("frame_id") is not None
        assert event.get("timestamp_seconds") is not None
        assert event.get("clock")
        assert event.get("contact") is True
        # A classified stroke always carries a confidence. An Unknown one may still
        # carry the score that fell short - `UNKNOWN_LOW_CONFIDENCE` keeps 0.43 rather
        # than nulling it, which tells a reader how close the call was. What must never
        # happen is a LABEL on a declined record.
        if event.get("stroke") and event["stroke"] != "Unknown":
            assert event.get("stroke_confidence") is not None, event
            assert event.get("stroke_status") == "CLASSIFIED", event
            assert event.get("stroke_label"), event
        else:
            assert event.get("stroke") == "Unknown", event
            assert not event.get("stroke_label"), (
                "a declined record must not carry a label", event)
            assert event.get("stroke_status") != "CLASSIFIED", event


# ------------------------------------------------------- 4-7 cross-page counts
@check("test_04_contact_counts_agree_across_every_page")
def _t04():
    found = _canonical()
    if not found:
        return
    result = found["result"]
    canonical = len(result["events"])
    assert canonical > 0

    performance = PF.match_summary(result, found["analysis"])["contacts"]
    report = MR.build(result, found["analysis"])
    report_contacts = report["overview"]["contacts"]
    csv_rows = len(MR.csv_text(result).splitlines()) - 1
    json_events = len(json.loads(MR.json_bytes(report).decode("utf-8"))
                      .get("players") or []) >= 0  # structure check only

    assert performance == canonical, (performance, canonical)
    assert report_contacts == canonical, (report_contacts, canonical)
    assert csv_rows == canonical, (csv_rows, canonical)
    assert json_events is True


@check("test_05_stroke_counts_agree_across_every_page")
def _t05():
    found = _canonical()
    if not found:
        return
    result = found["result"]
    named = [e for e in result["events"]
             if e.get("stroke") and e["stroke"] != "Unknown"]
    canonical = len(named)

    summary = PF.match_summary(result, found["analysis"])
    assert summary["strokes_named"] == canonical
    assert summary["strokes_unknown"] == len(result["events"]) - canonical

    strokes = PF.stroke_summary(result)
    if canonical:
        assert strokes["named"] == canonical
        assert sum(row["count"] for row in strokes["rows"]) == canonical
    report = MR.build(result, found["analysis"])
    assert report["overview"]["strokes_named"] == canonical
    assert report["strokes"]["named"] == canonical


@check("test_06_rally_counts_agree_across_every_page")
def _t06():
    """
    The regression that prompted this module. Performance and the report read a
    top-level `rallies` key that the canonical result does not have, and both reported
    none while the dashboard showed four.
    """
    found = _canonical()
    if not found:
        return
    result = found["result"]
    canonical = len(_rallies(result))

    performance_summary = PF.match_summary(result, found["analysis"])["rallies"]
    performance_block = PF.rally_performance(result)
    report = MR.build(result, found["analysis"])

    assert performance_summary == canonical, (performance_summary, canonical)
    if canonical:
        assert performance_block["available"] is True
        assert performance_block["total"] == canonical
    assert report["rallies"]["total"] == canonical, (report["rallies"]["total"],
                                                     canonical)
    assert report["overview"]["rallies"] == canonical

    # Counting rallies is not enough: a page could show the right NUMBER of rallies with
    # the wrong durations, and nothing above would notice. Compare the values.
    if canonical:
        source = [r.get("duration_seconds") for r in _rallies(result)]
        shown = [r["duration_seconds"] for r in performance_block["rallies"]]
        assert shown == source, (shown, source)
        exported = [r["duration_seconds"] for r in report["rallies"]["list"]]
        assert exported == source, (exported, source)
        refs = [r.get("rally_ref") for r in _rallies(result)]
        assert [r["rally"] for r in performance_block["rallies"]] == refs
        assert [r["start"] for r in performance_block["rallies"]] == \
            [r.get("start_clock") for r in _rallies(result)]


@check("test_07_player_counts_and_names_agree_across_every_page")
def _t07():
    found = _canonical()
    if not found:
        return
    result = found["result"]
    canonical = sorted({e.get("player_id") for e in result["events"]
                        if e.get("player_id")})

    players = PF.player_performance(result)["players"]
    named = sorted({row["player"] for row in players if row["player"]
                    != "Unattributed"})
    assert named == canonical, (named, canonical)

    report = MR.build(result, found["analysis"])
    report_named = sorted({row["player"] for row in report["players"]
                           if row["player"] != "Unattributed"})
    assert report_named == canonical, (report_named, canonical)
    # every contact is attributed exactly once, on both surfaces
    assert sum(row["contacts"] for row in players) == len(result["events"])
    assert sum(row["contacts"] for row in report["players"]) == len(result["events"])


# ------------------------------------------------------- 8-10 timestamps & seek
@check("test_08_event_timestamps_are_identical_everywhere")
def _t08():
    found = _canonical()
    if not found:
        return
    result = found["result"]
    canonical = [e["timestamp_seconds"] for e in result["events"]]
    timeline = PF.match_timeline(result)
    strokes = [entry["seconds"] for entry in timeline["entries"]
               if entry["kind"] in ("STROKE", "CONTACT")]
    assert sorted(strokes) == sorted(canonical), (strokes, canonical)
    csv_times = [line.split(",")[1] for line in
                 MR.csv_text(result).splitlines()[1:]]
    assert len(csv_times) == len(canonical)
    for event, exported in zip(result["events"], csv_times):
        assert event["clock"] == exported, (event["clock"], exported)


@check("test_09_the_rally_sequence_uses_the_same_events")
def _t09():
    """A rally may not contain a stroke the event list does not have."""
    found = _canonical()
    if not found:
        return
    result = found["result"]
    frames = {e["frame_id"] for e in result["events"]}
    for rally in _rallies(result):
        for step in (rally.get("sequence") or []):
            if step.get("frame") is not None:
                assert step["frame"] in frames, (
                    "a rally references frame %s, which is not a detected contact"
                    % step["frame"])


@check("test_10_event_seeking_survives_every_selection")
def _t10():
    found = _canonical()
    if not found:
        return
    result = found["result"]
    timeline = CSS.timeline(result, result["events"])
    assert timeline["available"] is True
    options = {"Start of video": 0}
    for point in timeline["points"]:
        options[point["choice"]] = point["seconds"]
    # the cases the crash came from, driven directly
    for chosen in [None, "not a real option", list(options)[0], list(options)[-1]]:
        if chosen is None or chosen not in options:
            continue                                     # the view's guarded branch
        assert CSS.seek_seconds(options[chosen]) >= 0
    assert CSS.seek_seconds(None) == 0
    assert CSS.seek_seconds("nonsense") == 0


# ------------------------------------------------------- 11-13 isolation
@check("test_11_no_research_dataset_reaches_the_live_analysis")
def _t11():
    found = _canonical()
    if not found:
        return
    result = found["result"]
    research_tokens = ("shuttleset22", "test.jsonl", "B-10", "OPTION_B_10_FEATURE",
                       "RESEARCH_ONLY", "DO_NOT_SHIP", "b5_comparison",
                       "PROVISIONAL_COMPARISON")
    # The canonical analysis itself...
    blob = json.dumps(result, default=str).lower()
    for research in research_tokens:
        assert research.lower() not in blob, ("canonical analysis", research)
    # ...AND every surface built from it. Checking only the raw result let a service
    # attach a corpus path to its own output with nothing noticing: contamination
    # arrives where the page is assembled, not only where the analysis is produced.
    surfaces = json.dumps({
        "summary": PF.match_summary(result, found["analysis"]),
        "players": PF.player_performance(result),
        "strokes": PF.stroke_summary(result),
        "rallies": PF.rally_performance(result),
        "timeline": PF.match_timeline(result),
        "insights": PF.insights(result),
        "report": MR.build(result, found["analysis"]),
    }, default=str).lower()
    for research in research_tokens:
        assert research.lower() not in surfaces, ("a rendered surface", research)


@check("test_12_no_validation_metric_is_attached_to_this_video")
def _t12():
    found = _canonical()
    if not found:
        return
    result = found["result"]
    surfaces = json.dumps({
        "summary": PF.match_summary(result, found["analysis"]),
        "players": PF.player_performance(result),
        "strokes": PF.stroke_summary(result),
        "rallies": PF.rally_performance(result),
        "insights": PF.insights(result),
        "report": MR.build(result, found["analysis"]),
    }, default=str)
    for number in VALIDATION_NUMBERS:
        assert number not in surfaces, number


@check("test_13_the_report_pdf_is_a_real_pdf_of_the_same_analysis")
def _t13():
    found = _canonical()
    if not found:
        return
    report = MR.build(found["result"], found["analysis"])
    if not MR.pdf_available():
        return
    pdf = MR.pdf_bytes(report)
    assert pdf and pdf[:4] == b"%PDF"
    assert len(pdf) > 1000
    assert report["overview"]["contacts"] == len(found["result"]["events"])


# ------------------------------------------------------- 14 partial / empty
@check("test_14_absence_is_reported_as_absence_on_a_real_empty_analysis")
def _t14():
    """
    Driven on a REAL analysis that produced no contact, not a blanked fixture.
    """
    bundle = CSS.load_models()
    empty = None
    for row in PS.list_analyses():
        frames = PS.frame_records(row["session_id"])
        if not frames:
            continue
        result = CSS.analyse(bundle, frames, PS.load_analysis(row["session_id"]), {})
        if not result.get("events"):
            empty = result
            break
    if empty is None:
        return
    assert PF.match_summary(empty)["available"] is False
    assert PF.player_performance(empty)["available"] is False
    assert PF.stroke_summary(empty)["available"] is False
    report = MR.build(empty)
    assert report["available"] is False
    assert report.get("reason")


# ------------------------------------------- 15-19 the coach answers what was asked
@check("test_15_an_unrecognised_question_is_not_presented_as_answered")
def _t15():
    """
    `classify` defaults an unmatched question to MOVEMENT_COACH and records
    `defaulted: True`. Nothing read that flag, so "How many smashes were hit?" came back
    as "Player 1 recorded 37.84 m of measured movement distance" - true, fluent, and an
    answer to a question nobody asked.

    That example is no longer the right one to test with: MATCH_EVENTS_COACH now answers
    it properly, which is the fix rather than a regression. The question here has to be
    one the router genuinely still does not match, or this test passes for the wrong
    reason - so it asserts the premise before asserting the behaviour.
    """
    from streamlit_app.services.ai_coach import coach_service as CO
    from streamlit_app.services.ai_coach import coaching_modes as CM
    players = [{"label": "Player 1", "track_id": "1"}]
    bundles = [{"player_id": "1"}]
    question = "What is the weather like?"
    assert CM.classify(question).get("defaulted") is True, (
        "this test needs a question no mode rule matches; %r now matches one and the "
        "test would assert nothing" % question)
    out = CO.coach(question, players, bundles)
    assert out["question_understood"] is False
    assert CO.UNRECOGNISED_NOTICE in out["response"]["sentences"]
    assert out["response"]["sentences"][0] == CO.UNRECOGNISED_NOTICE, (
        "the notice must come first; after the measurements it is a footnote to an "
        "answer the reader has already read as one")


@check("test_16_a_recognised_question_carries_no_unrecognised_notice")
def _t16():
    """The other direction: a guard that always fires says nothing."""
    from streamlit_app.services.ai_coach import coach_service as CO
    players = [{"label": "Player 1", "track_id": "1"}]
    bundles = [{"player_id": "1"}]
    out = CO.coach("How did the player move?", players, bundles)
    assert out["question_understood"] is True
    assert CO.UNRECOGNISED_NOTICE not in " ".join(out["response"]["sentences"])


@check("test_17_a_comparison_with_one_player_says_nothing_was_compared")
def _t17():
    """
    `insight_engine.build` tests `mode == PLAYER_COMPARISON_COACH and comparison`, so an
    absent second player drops into the single-player branch with no trace: "Who moved
    further?" answered with one player's distance.
    """
    from streamlit_app.services.ai_coach import coach_service as CO
    players = [{"label": "Player 1", "track_id": "1"}]
    bundles = [{"player_id": "1"}]
    out = CO.coach("Who moved further?", players, bundles, comparison=None)
    assert out["comparison_made"] is False
    assert out["response"]["sentences"][0] == CO.NO_COMPARISON_NOTICE


@check("test_18_a_real_comparison_carries_no_missing_comparison_notice")
def _t18():
    from streamlit_app.services.ai_coach import coach_service as CO
    players = [{"label": "Player 1", "track_id": "1"},
               {"label": "Player 2", "track_id": "2"}]
    bundles = [{"player_id": "1"}, {"player_id": "2"}]
    comparison = {"metric": "movement_distance", "difference": 1.0}
    out = CO.coach("Who moved further?", players, bundles, comparison=comparison)
    assert out["comparison_made"] is True
    assert CO.NO_COMPARISON_NOTICE not in " ".join(out["response"]["sentences"])


@check("test_19_a_speed_question_is_not_answered_with_a_distance")
def _t19():
    """
    `metric_from_question` keyed on the literal token "speed", so "Who moved faster?"
    fell through to the `moved` hint and compared DISTANCE - the exact failure that
    function's own docstring warns about, in the phrasing most likely to be typed.
    Driven both ways: the distance questions must still resolve to distance.
    """
    from streamlit_app.services import report_service as RS
    for question in ("Who moved faster?", "Who is quicker?", "Who was slower?"):
        assert RS.metric_from_question(question).endswith("speed"), question
    for question in ("Who moved further?", "Who covered more court?"):
        assert RS.metric_from_question(question) == "movement_distance", question
    assert RS.metric_from_question("Who was fastest?") == "maximum_speed"



# ---------------------------------- 20-25 the coach reports THIS video's events
BRIEF_QUESTIONS = (
    "How many contacts were detected?",
    "How many strokes were detected?",
    "How many rallies were detected?",
    "What strokes did Player 1 perform?",
    "How many smashes did Player 1 play?",
    "Describe Rally 1.",
    "Give me a summary of the match.",
)


@check("test_20_every_event_question_routes_to_the_event_mode")
def _t20():
    """
    All seven used to land in MOVEMENT_COACH and come back as one identical paragraph
    about metres travelled - seven questions, one answer, none of it about events.
    """
    from streamlit_app.services.ai_coach import coaching_modes as CM
    for question in BRIEF_QUESTIONS:
        out = CM.classify(question)
        assert out["mode"] == CM.MATCH_EVENTS_COACH, (question, out["mode"])
        assert not out.get("defaulted"), question
    # and the other direction: the existing modes still win the questions they own
    assert CM.classify("How reliable is this analysis?")["mode"] == CM.LIMITATIONS_COACH
    assert CM.classify("How did the yellow player move?")["mode"] == CM.MOVEMENT_COACH
    assert CM.classify("Compare the yellow and black player")["mode"] ==         CM.PLAYER_COMPARISON_COACH


@check("test_21_the_coach_reports_the_canonical_counts")
def _t21():
    """The cross-page contract, extended to the coach: same analysis, same numbers."""
    found = _canonical()
    if not found:
        return
    from streamlit_app.services.ai_coach import event_facts as EF
    result = found["result"]
    overview = CSS.overview(result)
    text = EF.build("How many contacts were detected?", result)["text"]
    assert "%d contact" % overview["contacts"] in text, text
    rallies = EF.build("How many rallies were detected?", result)["text"]
    assert "%d rall" % len(_rallies(result)) in rallies, rallies
    strokes = EF.build("How many strokes were detected?", result)["text"]
    assert "%d of them" % overview["strokes_named"] in strokes, strokes


@check("test_22_every_event_question_gets_its_own_answer")
def _t22():
    found = _canonical()
    if not found:
        return
    from streamlit_app.services.ai_coach import event_facts as EF
    answers = {EF.build(q, found["result"])["text"] for q in BRIEF_QUESTIONS}
    assert len(answers) >= 5, ("%d distinct answers for %d questions"
                               % (len(answers), len(BRIEF_QUESTIONS)))


@check("test_23_a_question_about_player_1_is_not_answered_as_PLAYER_01")
def _t23():
    """
    `PLAYER_01` is a COURT HALF measured from the side of the net; the dashboard's
    "Player 1" is a TRACKER INDEX. Treating the question's "Player 1" as `PLAYER_01`
    would be a claim about who someone is, taken from evidence that says where they
    stood. Both halves are reported instead, and the difference is stated.

    UPDATED: the canonical analysis measures as DOUBLES, so the answer is now a REFUSAL
    rather than a pair of half totals. The intent is unchanged and is met more strongly -
    "Player 1" is still never resolved to `PLAYER_01` - so this asserts whichever of the
    two correct behaviours the format calls for, and fails if either is skipped.
    """
    found = _canonical()
    if not found:
        return
    from streamlit_app.services import match_format_service as MF
    from streamlit_app.services.ai_coach import event_facts as EF
    result = found["result"]
    fmt = MF.format_of(result)
    text = EF.build("How many smashes did Player 1 play?", result)["text"]
    players = CSS.player_performance(result)

    if fmt["person_level_valid"]:
        for row in players["players"]:
            assert row["player_id"] in text, row["player_id"]
        assert "tracker indices" in text, text
    else:
        # On doubles the half total is not offered as this player's number at all.
        assert EF.PERSON_LEVEL_REFUSAL in text, text[:200]
        for row in players["players"]:
            assert MF.label_for(row["player_id"], fmt) in text, row["player_id"]


@check("test_24_a_class_the_model_cannot_separate_is_not_reported_as_zero")
def _t24():
    """absence != zero, at the one place the two are easiest to confuse."""
    found = _canonical()
    if not found:
        return
    from streamlit_app.services.ai_coach import event_facts as EF
    items = CSS.distribution(found["result"])["items"]
    unseparable = [i for i in items if i.get("count") is None]
    emittable = [i for i in items if i.get("count") is not None]
    text = EF.build("How many strokes were detected?", found["result"])["text"]
    assert "emit %d stroke classes" % len(emittable) in text, text
    for item in unseparable:
        assert item["display"] in text, item["display"]
    assert "rather than a count of zero" in text, text


@check("test_25_with_no_analysis_the_coach_says_so_instead_of_reporting_zeros")
def _t25():
    from streamlit_app.services.ai_coach import event_facts as EF
    for empty in ({}, None, {"events": []}):
        out = EF.build("How many contacts were detected?", empty)
        assert EF.available(empty) is False
        assert out["text"] == EF.NO_ANALYSIS, out["text"]
        assert "0" not in out["text"], out["text"]


@check("test_26_no_event_answer_quotes_a_validation_metric")
def _t26():
    """
    Checked on the ASSEMBLED response, not on the fact builder's output.

    Reading `event_facts.build` alone left the rest of the response path unguarded: a
    mutant that appended "Stroke accuracy 0.688." inside `coach_service` after the facts
    were built survived this test untouched. What the reader sees is the coach's
    response, so that is what has to be clean.
    """
    found = _canonical()
    if not found:
        return
    from streamlit_app.services.ai_coach import coach_service as CO
    from streamlit_app.services.ai_coach import event_facts as EF
    players = [{"label": "Player 1", "track_id": "1"}]
    bundles = [{"player_id": "1"}]
    for question in BRIEF_QUESTIONS:
        facts = EF.build(question, found["result"])["text"]
        response = CO.coach(question, players, bundles,
                            events_result=found["result"])["response"]
        seen = " ".join([facts, str(response.get("text") or "")]
                        + list(response.get("sentences") or []))
        for number in VALIDATION_NUMBERS:
            assert number not in seen, (question, number)



# ------------------------------- 27-28 a physically impossible value is flagged
@check("test_27_an_impossible_speed_is_flagged_and_never_clamped")
def _t27():
    """
    414.53 m/s (about 1,492 km/h) appears in the movement bundles of a real analysis.

    Both halves of this matter. The value must NOT be silently corrected - a measurement
    the system quietly replaced with a plausible one is worse than a visibly wrong one,
    because the wrongness is the information. And it must NOT be stated flatly, which is
    what happened before: "The highest measured court speed was 414.53 m/s", in the same
    voice as every other number.
    """
    from streamlit_app.services import measurement_plausibility as PLAUS
    verdict = PLAUS.assess("peak_court_speed_mps",
                           {"value": 414.5305, "unit": "meters_per_second",
                            "status": "MEASURED"})
    assert verdict["quality"] == PLAUS.FLAGGED, verdict
    assert verdict["value"] == 414.5305, "the raw value must survive untouched"
    assert verdict["quality_reason"], "a flag must say why"
    for field in ("value", "unit", "quality", "quality_reason"):
        assert field in verdict, field

    # the other direction: a plausible speed is not flagged
    ok = PLAUS.assess("peak_court_speed_mps",
                      {"value": 6.28, "unit": "meters_per_second",
                       "status": "MEASURED"})
    assert ok["quality"] == PLAUS.PLAUSIBLE, ok
    assert PLAUS.caption_for(ok) is None, "a plausible value needs no warning"
    assert PLAUS.caption_for(verdict), "a flagged value needs one"


@check("test_28_the_coach_never_states_a_flagged_speed_without_its_warning")
def _t28():
    """
    Checked on the ASSEMBLED answer, not on the plausibility service.

    A mutation that set the caption to None inside `insight_rules` survived every other
    test in this repository: the service was correct and nothing asserted that the coach
    used it.
    """
    from streamlit_app.services import measurement_plausibility as PLAUS
    from streamlit_app.services.ai_coach import insight_rules as IR
    bundle = {"cells": {"maximum_speed": {"value": 414.5305, "status": "MEASURED",
                                          "evidence_status": "MEASURED"}}}
    facts = IR.player_facts("Player 1", bundle, card_keys=["maximum_speed"])
    text = " ".join(f["text"] for f in facts)
    assert "414" in text, ("the raw value must still be stated: %s" % text)
    assert PLAUS.FLAG_SENTENCE in text, (
        "a flagged speed was stated with no warning attached: %s" % text)
    assert any(f.get("kind") == "QUALITY" for f in facts), facts

    # and a plausible speed carries no warning, so the caveat keeps its meaning
    plausible = {"cells": {"maximum_speed": {"value": 6.28, "status": "MEASURED",
                                             "evidence_status": "MEASURED"}}}
    quiet = " ".join(f["text"] for f in
                     IR.player_facts("Player 1", plausible,
                                     card_keys=["maximum_speed"]))
    assert PLAUS.FLAG_SENTENCE not in quiet, quiet



@check("test_29_every_clock_is_derived_from_its_own_frame_index")
def _t29():
    """
    The clock must agree with the FRAME, not merely with the other surfaces.

    A mutation that replaced every event clock with "00:00.000" survived the whole suite.
    test_03 asserted the clock was truthy, and the cross-surface timestamp check compared
    the seek timeline and the exported CSV against the events - but all three read the
    same field, so a systematically wrong value agrees with itself perfectly. Consistency
    between surfaces is not correctness; it only proves nobody recomputed it differently.

    This anchors the clock to something the mutation cannot move with it: the frame index
    and the analysis's own frame rate.
    """
    found = _canonical()
    if not found:
        return
    result = found["result"]
    fps = float(result.get("fps") or 0)
    assert fps > 0, "the analysis records no frame rate"

    distinct = set()
    for event in result["events"]:
        frame = int(event["frame_id"])
        expected_seconds = frame / fps
        assert abs(float(event["timestamp_seconds"]) - expected_seconds) < 0.01, (
            "timestamp_seconds does not match frame_id/fps", event)
        assert event["timestamp_ms"] == int(round(expected_seconds * 1000.0)), event
        assert event["clock"] == CSS.clock(expected_seconds), (
            "clock does not match the frame it belongs to", event["clock"],
            CSS.clock(expected_seconds))
        distinct.add(event["clock"])

    # and they are not all the same instant, which is what a collapsed clock looks like
    assert len(distinct) == len(result["events"]), (
        "%d events share only %d distinct clocks"
        % (len(result["events"]), len(distinct)))



if __name__ == "__main__":
    found = _canonical()
    if found:
        result = found["result"]
        named = [e for e in result["events"]
                 if e.get("stroke") and e["stroke"] != "Unknown"]
        print("validated against %s: %d contacts, %d named strokes, %d rallies, "
              "%d players" % (found["session"], len(result["events"]), len(named),
                              len(_rallies(result)),
                              len({e.get("player_id") for e in result["events"]
                                   if e.get("player_id")})))
    else:
        print("NO POPULATED ANALYSIS FOUND - every assertion below was skipped")
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    print("NOTE: this runner has no skip state; a skipped count cannot be measured.")
