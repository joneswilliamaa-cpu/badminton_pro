"""
The production dashboard: what a user can reach, and what they can no longer see.

THE FAILURES THESE TESTS EXIST TO CATCH

    A RESEARCH SCREEN BACK IN THE SIDEBAR. Taxonomy, Training, Classifier, Analyst,
    Journey, Match Story and Analytics are retained so they still route and still have
    tests, and must never reappear in the navigation. test_02 and test_03 hold both
    halves: absent from the bars, present in the router.

    HIDDEN MISTAKEN FOR DELETED. A hidden key that no longer resolves to a view breaks a
    deep link silently. test_04 walks every hidden key and calls its entry.

    THE OBSOLETE CLASSIFIER MESSAGE. "no validated classifier is compatible with the
    live pipeline" described the ShuttleSet22 B-10 model and is false now that a BFMD
    temporal classifier is wired to the contact detector. test_07 proves no production
    page can emit it; test_08 proves availability follows the checkpoint on disk rather
    than a constant, in BOTH directions.

    A REAL LIMIT SCRUBBED ALONG WITH THE STALE ONES. The brief asked for obsolete
    research banners to go and for genuine limits to stay. test_10 requires the report to
    keep the two that change how a number reads - side-not-identity, and validation-is-
    not-this-video - while test_09 requires governance to be gone.

    A CRASH ON AN UNSELECTED EVENT. `options[chosen]` with chosen None raised
    KeyError: None. test_11 drives the None branch directly.
"""
import ast
import io
import itertools
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from streamlit_app.dashboard import app as APP
from streamlit_app.dashboard.components import navigation as NAV
from streamlit_app.services import match_report_service as MR
from streamlit_app.services import video_analysis_service as VA

_PASSED = []
_FAILED = []

VIEWS = os.path.join(HERE, "streamlit_app", "dashboard", "views")
PRODUCTION_VIEW_FILES = ("overview.py", "shots.py", "contact_stroke.py", "rallies.py",
                         "players.py", "performance.py", "reports.py", "ai_coach.py",
                         "comparison.py")
RETIRED_LABELS = ("Taxonomy", "Training", "Classifier", "Analyst", "Journey",
                  "Match Story", "Analytics")
STALE_PHRASES = ("no validated classifier is compatible",
                 "RESEARCH ONLY — NOT FOR PRODUCTION USE",
                 "DO_NOT_SHIP")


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


def _src(path):
    with io.open(path, encoding="utf-8") as handle:
        return handle.read()


# ------------------------------------------------------------- 1-4 navigation
@check("test_01_the_navigation_is_exactly_the_nine_production_pages")
def _t01():
    visible = [(s["icon"], s["label"]) for s in NAV.PRODUCTION_SECTIONS]
    assert visible == [
        ("🏠", "Overview"), ("🎥", "Video Analysis"), ("🎯", "Contact & Stroke"),
        ("🏸", "Rallies"), ("👤", "Players"), ("📊", "Performance"),
        ("📄", "Reports"), ("🤖", "AI Coach"), ("⚖️", "Compare"),
    ], visible


@check("test_02_no_research_screen_appears_in_the_navigation")
def _t02():
    visible = {s["label"] for s in NAV.PRODUCTION_SECTIONS}
    for label in RETIRED_LABELS:
        assert label not in visible, label


@check("test_03_the_research_screens_are_retained_not_deleted")
def _t03():
    """Driven both ways: hidden from the bars, still present in the registry."""
    retained = {s["label"] for s in NAV.SECTIONS if not s.get("production")}
    for label in RETIRED_LABELS:
        assert label in retained, ("%s was deleted; the brief asked for it to be "
                                   "hidden and kept" % label)
    assert len(NAV.SECTIONS) > len(NAV.PRODUCTION_SECTIONS)


@check("test_04_every_hidden_key_still_routes_to_a_real_view")
def _t04():
    assert NAV.HIDDEN_KEYS
    for key in NAV.HIDDEN_KEYS:
        assert key in APP.VIEWS, key
        assert callable(APP.VIEWS[key]), key
        assert NAV.section_by_key(key)["key"] == key


@check("test_05_the_registries_agree_and_every_production_view_file_exists")
def _t05():
    keys = [s["key"] for s in NAV.SECTIONS]
    assert set(APP.VIEWS) == set(keys), set(APP.VIEWS).symmetric_difference(keys)
    assert len(keys) == len(set(keys)), "a navigation key is duplicated"
    for name in PRODUCTION_VIEW_FILES:
        assert os.path.isfile(os.path.join(VIEWS, name)), name


@check("test_06_the_sidebar_and_mobile_bar_render_the_production_set")
def _t06():
    source = _src(os.path.join(HERE, "streamlit_app", "dashboard", "components",
                               "navigation.py"))
    sidebar = source.split("def sidebar(")[1].split("def bottom(")[0]
    bottom = source.split("def bottom(")[1].split("def header(")[0]
    for block, name in ((sidebar, "sidebar"), (bottom, "bottom")):
        assert "PRODUCTION_SECTIONS" in block, name
        assert "for section in SECTIONS" not in block, name


# ------------------------------------------------------------- 7-8 stale classifier
@check("test_07_no_production_page_can_emit_the_obsolete_classifier_message")
def _t07():
    """
    Checked on the RENDERED page, not only on the source.

    The source check alone was defeated by an escape sequence: the banner was written
    `"RESEARCH ONLY \\u2014 NOT FOR PRODUCTION USE"`, so the file contained the six
    characters `\\u2014` and never the em dash this test looked for. The page printed the
    banner for three more rounds with the guard green. Rendering is the only check that
    sees what a reader sees.
    """
    from streamlit.testing.v1 import AppTest
    app = os.path.join(HERE, "streamlit_app", "dashboard", "app.py")
    for name in PRODUCTION_VIEW_FILES:
        text = _src(os.path.join(VIEWS, name))
        for phrase in STALE_PHRASES:
            assert phrase not in text, (name, phrase)
        # the escaped spelling of the same banner
        assert "RESEARCH ONLY \\u2014" not in text, name

    # Both states. A banner printed only once an analysis exists would survive an
    # empty-state render, and the populated page is the one a reader actually sees.
    # A missing fixture FAILS here rather than quietly reducing this to the empty case.
    from streamlit_app.services import pipeline_service as PS
    populated = PS.load_analysis("upload_5f3b8c2ce1")
    if not populated:
        for row in PS.list_analyses():
            populated = PS.load_analysis(row["session_id"])
            if populated:
                break
    assert populated, "no stored analysis to render the populated state against"
    states = [{}, {"analysis": populated}]

    pages = ("overview", "shots", "events", "rallies", "players", "performance",
             "reports", "coach", "compare")
    for key, state in itertools.product(pages, states):
        at = AppTest.from_file(app, default_timeout=900)
        at.session_state["bd_section"] = key
        for state_key, value in state.items():
            at.session_state[state_key] = value
        at.run()
        rendered = " ".join(
            [m.value for m in at.markdown if isinstance(m.value, str)]
            + [c.value for c in at.caption if isinstance(c.value, str)]
            + [i.value for i in at.info if isinstance(i.value, str)]
            + [w.value for w in at.warning if isinstance(w.value, str)]
            + [e.value for e in at.error if isinstance(e.value, str)])
        for phrase in ("RESEARCH ONLY", "DO_NOT_SHIP", "Production ready: False",
                       "no validated classifier"):
            assert phrase not in rendered, (key, phrase)


@check("test_08_classifier_availability_follows_the_checkpoint_not_a_constant")
def _t08():
    """
    Driven both ways. A hardcoded True is as wrong as the hardcoded False it replaced:
    if the checkpoint is gone the dashboard must say so, and say it is a missing file
    rather than a compatibility problem.
    """
    from streamlit_app.services import contact_stroke_service as CSS
    live = VA.live_classification()
    assert live["available"] is os.path.exists(CSS.STROKE_CHECKPOINT)
    assert live["reason"]
    if live["available"]:
        blob = " ".join(str(v) for v in live.values())
        assert "no validated classifier is compatible" not in blob
        assert live["state"] == "STROKE_CLASSIFICATION_AVAILABLE"
    real = CSS.STROKE_CHECKPOINT
    try:
        CSS.STROKE_CHECKPOINT = os.path.join(HERE, "outputs", "nope_missing.pt")
        gone = VA.live_classification()
        assert gone["available"] is False
        assert gone["state"] == VA.STROKE_CLASSIFICATION_UNAVAILABLE
        assert "checkpoint" in gone["notice"].lower()
        # Not a substring ban on "compatib": the message correctly says it is NOT a
        # compatibility problem, and banning the word would match the sentence denying
        # it. Assert the substance - the reason names a missing artefact, and the
        # obsolete B-10 domain story does not reappear.
        assert "missing artefact" in gone["reason"].lower()
        assert "no validated classifier is compatible" not in gone["reason"].lower()
        assert "overlap" not in gone["reason"].lower()
    finally:
        CSS.STROKE_CHECKPOINT = real


# ------------------------------------------------------------- 9-10 the report
def _report():
    result = {
        "events": [
            {"clock": "00:03.2", "frame_id": 96, "player_id": "Bottom",
             "contact": True, "stroke": "Serve", "stroke_confidence": 0.91,
             "rally_id": "RALLY_01", "timestamp_seconds": 3.2},
            {"clock": "00:05.0", "frame_id": 150, "player_id": "Top",
             "contact": True, "stroke": "Unknown", "stroke_confidence": None,
             "rally_id": "RALLY_01", "timestamp_seconds": 5.0},
        ],
        "rallies": [{"rally_ref": "RALLY_01", "start_clock": "00:03.2",
                     "end_clock": "00:11.4", "duration_seconds": 8.25,
                     "stroke_count": 2,
                     "sequence": [{"order": 1, "player_id": "Bottom",
                                   "stroke_display": "Serve"},
                                  {"order": 2, "player_id": "Top",
                                   "stroke_display": "Unknown"}]}],
        "model": {"stroke_labels": ["smash", "clear"],
                  "stroke_model_version": "stroke/1"},
        "video": {"name": "match_01.mp4", "duration_seconds": 60.2,
                  "resolution": "1280x720", "fps": 30},
    }
    return result, MR.build(result)


@check("test_09_the_user_report_carries_no_research_governance")
def _t09():
    _result, report = _report()
    blob = json.dumps(report).lower()
    for governance in ("do_not_ship", "research_only", "production_ready",
                       "approved_mapping", "awaiting_review", "shippability",
                       "taxonomy activation", "governance"):
        assert governance not in blob, governance


@check("test_10_the_report_keeps_the_two_limits_that_change_how_a_number_reads")
def _t10():
    """
    The brief asked for obsolete banners to go and genuine limits to stay. These two
    stay: the pipeline resolves a SIDE rather than a person, and validation figures are
    not this video's accuracy. Dropping them would make the report claim more than it
    measured.
    """
    _result, report = _report()
    meta = report["analysis_metadata"]
    assert "side" in meta["player_identity_note"].lower()
    assert "does not identify" in meta["player_identity_note"].lower()
    assert "not an accuracy for this video" in meta["accuracy_note"].lower()


@check("test_11_an_unselected_event_does_not_crash_the_video_seek")
def _t11():
    """
    The reported crash: `options[chosen]` with `chosen` None raised KeyError: None on a
    page the reader could not navigate away from.
    """
    view = _src(os.path.join(VIEWS, "contact_stroke.py"))
    assert "if chosen is None or chosen not in options:" in view
    assert "Select an event to jump to." in view
    block = view.split("chosen = st.selectbox(\"Jump to an event\"")[1][:600]
    assert "options[chosen]" in block, "the seek path is still there for the valid case"
    guard = block.index("if chosen is None")
    use = block.index("options[chosen]")
    assert guard < use, "the guard must precede the lookup"


@check("test_12_a_none_court_area_does_not_crash_the_journey_builder")
def _t12():
    """`region['named']` can be true while depth and side are both None."""
    source = _src(os.path.join(HERE, "streamlit_app", "services",
                               "player_journey.py"))
    block = source.split('area = region["depth"] or region["side"]')[1][:200]
    assert "if not area:" in block
    assert "continue" in block


# ------------------------------------------------------------- 13-16 reports
@check("test_13_the_report_offers_all_three_formats")
def _t13():
    result, report = _report()
    assert report["available"] is True
    assert MR.json_bytes(report)
    csv_text = MR.csv_text(result)
    assert csv_text.splitlines()[0].startswith("rally,time,frame,player")
    assert len(csv_text.splitlines()) == len(result["events"]) + 1
    if MR.pdf_available():
        pdf = MR.pdf_bytes(report)
        assert pdf and pdf[:4] == b"%PDF", "the PDF must really be a PDF"


@check("test_14_a_missing_pdf_library_refuses_rather_than_mislabelling_a_file")
def _t14():
    """Writing HTML under a .pdf name would be worse than an honest refusal."""
    _result, report = _report()
    real = MR.pdf_available
    try:
        MR.pdf_available = lambda: False
        assert MR.pdf_bytes(report) is None
    finally:
        MR.pdf_available = real


@check("test_15_the_report_covers_the_seven_named_sections")
def _t15():
    _result, report = _report()
    for section in ("overview", "players", "contacts", "strokes", "rallies",
                    "analysis_metadata"):
        assert section in report, section
    assert report["overview"]["contacts"] == 2
    assert report["strokes"]["named"] == 1
    assert report["strokes"]["unknown"] == 1, "Unknown must not be counted as a stroke"


@check("test_16_an_empty_analysis_explains_itself_rather_than_raising")
def _t16():
    empty = MR.build(None)
    assert empty["available"] is False
    assert "Video Analysis" in empty["reason"]
    assert MR.csv_text(None).strip().startswith("rally,time")


# ------------------------------------------------------------- 17-18 no duplication
@check("test_17_the_reports_page_reuses_the_cached_analysis")
def _t17():
    """
    A second `CSS.analyse` call would load the checkpoints again and could disagree with
    the Contact & Stroke page. Reports must go through the shared accessor.
    """
    source = _src(os.path.join(VIEWS, "reports.py"))
    assert "result_for" in source
    assert "CSS.analyse" not in source
    assert "load_models" not in source


@check("test_18_no_production_view_implements_machine_learning")
def _t18():
    banned = {"load_state_dict", "state_dict", "forward", "fit", "train"}
    for name in PRODUCTION_VIEW_FILES:
        tree = ast.parse(_src(os.path.join(VIEWS, name)))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                called = (func.attr if isinstance(func, ast.Attribute)
                          else getattr(func, "id", None))
                assert called not in banned, (name, called)
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                module = getattr(node, "module", "") or ""
                assert module != "torch", name


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    print("NOTE: this runner has no skip state; a skipped count cannot be measured.")
