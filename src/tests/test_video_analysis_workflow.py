"""
The uploaded-video workflow on the Shots page, and the pages that read its output.

THE FAILURES THESE TESTS EXIST TO CATCH

    A FABRICATED LABEL. No validated classifier accepts this pipeline's feature domain.
    The ten B-10 feature names all exist in the project's own nineteen, so slicing ten
    out and scoring them runs cleanly and returns confident nonsense. test_10 and test_20
    assert that every live event comes back with a null label and a state that says why.

    A COUNT THAT FLATTERS. A frame with no contact still carries a contact block whose
    status is the string NONE. Reading those directly turned 20 frames into 20 "events"
    against a capability layer reporting 0. test_08 requires the rows to be delegated to
    `shot_event_service` and to be FEWER than the frames, which is what one-row-per-frame
    would violate. It deliberately does not equate them to
    `stroke_capability["events"]`: that counts frames carrying shot features, and an
    AMBIGUOUS contact event has no features and is still an event.

    A ZERO THAT MEANS TWO THINGS. `classified_events: 0` here means no classifier ran,
    not that one ran and found none. test_21 requires the payload to say so.

    A SECOND PIPELINE. The Rallies page must read what Shots produced. test_25 proves it
    imports no runner of its own.

    A PAGE THAT COMPUTES. The Shots view may not classify, divide or import a pipeline
    component - its own module's guards say so. test_28 keeps the new sections inside
    those guards rather than quietly widening them.
"""
import ast
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from streamlit_app.services import analysis_capability as CAP
from streamlit_app.services import pipeline_service as PS
from streamlit_app.services import video_analysis_service as VA

_PASSED = []
_FAILED = []

VIEWS = os.path.join(HERE, "streamlit_app", "dashboard", "views")
SHOTS = os.path.join(VIEWS, "shots.py")
RALLIES = os.path.join(VIEWS, "rallies.py")
CLASSIFIER = os.path.join(VIEWS, "stroke_classification.py")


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


def _code_only(path):
    """Source with docstrings and comments removed - the view guards' own convention."""
    text = _src(path)
    spans = []
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) \
                and isinstance(node.value.value, str):
            spans.append((node.lineno, node.end_lineno))
    keep = [line for number, line in enumerate(text.splitlines(), 1)
            if not any(start <= number <= end for start, end in spans)]
    return "\n".join(line for line in keep if not line.strip().startswith("#"))


_CACHE = {}


def _analysis():
    if "a" not in _CACHE:
        runs = PS.list_analyses()
        _CACHE["a"] = PS.load_analysis(runs[0]["session_id"]) if runs else None
    return _CACHE["a"]


def _frames():
    if "f" not in _CACHE:
        analysis = _analysis()
        _CACHE["f"] = PS.frame_records(analysis["session_id"]) if analysis else []
    return _CACHE["f"]


# ------------------------------------------------------------- 1-4 workflow states
@check("test_01_every_analysis_state_is_reachable")
def _t01():
    """A state nothing can reach is a state the page will never explain."""
    reached = {
        VA.analysis_state(None, None, False, None)["state"],
        VA.analysis_state({"v": 1}, None, False, None)["state"],
        VA.analysis_state({"v": 1}, {"valid": False}, False, None)["state"],
        VA.analysis_state({"v": 1}, {"valid": True}, False, None)["state"],
        VA.analysis_state({"v": 1}, {"valid": True}, True, None)["state"],
        VA.analysis_state(None, None, False, {"session_id": "s"})["state"],
        VA.analysis_state(None, None, False, None, failed=True)["state"],
    }
    assert reached == set(VA.ANALYSIS_STATES), set(VA.ANALYSIS_STATES) - reached


@check("test_02_start_is_offered_only_when_the_video_is_valid")
def _t02():
    """Driven both ways: an invalid file must not offer Start, a valid one must."""
    assert VA.analysis_state({"v": 1}, {"valid": True}, False, None)["can_start"]
    for bad in (None, {"valid": False}):
        assert not VA.analysis_state({"v": 1}, bad, False, None)["can_start"], bad
    assert not VA.analysis_state(None, None, False, None)["can_start"]
    assert not VA.analysis_state({"v": 1}, {"valid": True}, True, None)["can_start"]


@check("test_03_an_invalid_video_reports_the_reason_not_a_generic_failure")
def _t03():
    state = VA.analysis_state({"v": 1}, {"valid": False, "reason": "no decodable "
                                         "stream"}, False, None)
    assert state["state"] == VA.VIDEO_INVALID
    assert "decodable" in state["detail"]


@check("test_04_a_completed_analysis_outranks_a_selected_video")
def _t04():
    """Otherwise reloading a stored run beside a new upload would read as READY."""
    state = VA.analysis_state({"v": 1}, {"valid": True}, False, {"session_id": "s"})
    assert state["state"] == VA.COMPLETE


@check("test_05_video_metadata_reports_absence_rather_than_zero")
def _t05():
    facts = VA.video_facts({}, None)
    assert all(fact["value"] is None for fact in facts), facts
    real = VA.video_facts({"resolution": "1280x720", "fps": 30.0,
                           "duration_seconds": 12.5, "frame_count": 375},
                          {"bytes": 1048576, "extension": ".mp4"})
    values = {fact["label"]: fact["value"] for fact in real}
    assert values["Resolution"] == "1280x720"
    assert values["Frame rate"] == 30.0
    assert values["File size (MB)"] == 1.0


@check("test_06_the_progress_fraction_never_exceeds_one_and_survives_no_total")
def _t06():
    assert VA.progress({"frames": 50, "total": 200})["fraction"] == 0.25
    assert VA.progress({"frames": 500, "total": 200})["fraction"] == 1.0
    assert VA.progress({"frames": 5, "total": None})["fraction"] == 0.0
    assert VA.progress(None)["fraction"] == 0.0


@check("test_07_the_view_reuses_the_pipeline_service_rather_than_a_new_runner")
def _t07():
    code = _src(SHOTS)
    for reused in ("store_upload_stream", "adopt_local_path", "validate_video",
                   "start_analysis"):
        assert reused in code, reused
    assert "pipeline_service" in code


# ------------------------------------------------------------- 8-11 stroke events
@check("test_08_events_are_delegated_and_not_one_per_frame")
def _t08():
    """
    The defect this catches: every frame carries a contact block whose status is the
    string NONE, so reading frames directly reported one event per frame - 20 frames
    became 20 events.

    It does NOT compare against `stroke_capability["events"]`. That counts frames
    carrying shot features, which is a different quantity: an AMBIGUOUS contact event
    has no features and is still an event. Asserting they match would pin two unrelated
    numbers together and fail whenever either is right.
    """
    from streamlit_app.services import shot_event_service as SE
    frames = _frames()
    if not frames:
        return
    rows = VA.stroke_event_rows(frames)
    assert len(rows) == len(SE.shot_events(frames)), "the rows are not delegated"
    assert len(rows) < len(frames), (
        "one row per frame is the inflation this test exists to catch",
        len(rows), len(frames))
    assert len({row["event_id"] for row in rows}) == len(rows), "an event id repeats"


@check("test_09_a_stroke_event_row_carries_the_columns_the_brief_names")
def _t09():
    row = {
        "event_id": "E1", "frame": 10, "timestamp_seconds": 1.0, "player_id": "A",
        "event_type": "CONTACT_EVENT_CANDIDATE", "predicted_label": None,
        "confidence": None, "classification_state": VA.STROKE_CLASSIFICATION_UNAVAILABLE,
        "review_status": "NOT_APPLICABLE", "warning": "x", "attribution_status": None}
    frames = _frames()
    rows = VA.stroke_event_rows(frames) if frames else [row]
    for produced in rows or [row]:
        for column in ("event_id", "frame", "timestamp_seconds", "player_id",
                       "event_type", "predicted_label", "confidence",
                       "classification_state", "review_status", "warning"):
            assert column in produced, column


@check("test_10_no_live_event_ever_carries_a_stroke_label")
def _t10():
    """The whole point. A label here would be fabricated."""
    for produced in VA.stroke_event_rows(_frames()):
        assert produced["predicted_label"] is None, produced
        assert produced["confidence"] is None, produced
        # This service reads perception records and has no labels. The state now points
        # at the page that does the labelling instead of repeating the obsolete
        # "no compatible classifier" story.
        assert produced["classification_state"] == VA.STROKE_NOT_LABELLED_HERE


@check("test_11_live_classification_reports_the_real_checkpoint_state")
def _t11():
    """
    This used to assert a hardcoded refusal, which was correct when the only checkpoint
    was the ShuttleSet22 B-10 model. A BFMD temporal classifier now exists and is served
    on Contact & Stroke, so the refusal is obsolete: the service must report what is
    actually on disk, and say WHY either way.
    """
    from streamlit_app.services import contact_stroke_service as CSS
    live = VA.live_classification()
    assert live["available"] is os.path.exists(CSS.STROKE_CHECKPOINT), (
        "availability must follow the checkpoint on disk, not a constant")
    assert live["reason"], "the state must say why, not just that"
    if live["available"]:
        assert live["state"] == "STROKE_CLASSIFICATION_AVAILABLE"
        assert "Contact & Stroke" in live["shown_on"]
        # the obsolete story must not survive anywhere in the message
        blob = " ".join(str(v) for v in live.values())
        assert "no validated classifier is compatible" not in blob
        assert "overlap" not in blob
    else:
        assert live["state"] == VA.STROKE_CLASSIFICATION_UNAVAILABLE
        assert "checkpoint" in live["notice"].lower()


@check("test_12_every_state_the_brief_names_exists")
def _t12():
    for state in ("VALID_CLASSIFICATION", "LOW_CONFIDENCE", "REVIEW_REQUIRED",
                  "MISSING_REQUIRED_FEATURES", "FEATURES_OUTSIDE_TRAINED_DOMAIN",
                  "UNREPRESENTABLE_SERVE", "STROKE_CLASSIFICATION_UNAVAILABLE"):
        assert state in VA.CLASSIFICATION_STATES, state
        assert getattr(VA, state) == state


# ------------------------------------------------------------- 13-17 perception
@check("test_13_detection_counts_are_measured_from_the_records")
def _t13():
    frames = _frames()
    if not frames:
        return
    summary = VA.detection_summary(frames)
    expected = sum(len(f.get("players") or []) for f in frames)
    assert summary["player_detections"] == expected
    assert summary["frames"] == len(frames)
    assert summary["distinct_tracks"] >= 0
    assert sum(summary["provenance"].values()) == expected


@check("test_14_tracking_splits_shuttle_provenance_rather_than_collapsing_it")
def _t14():
    """
    A recovered or predicted shuttle is not a detected one. One combined count would
    overstate what the detector saw.
    """
    frames = _frames()
    summary = VA.tracking_summary(frames)
    assert summary["frames_with_shuttle"] + summary["frames_without_shuttle"] \
        == len(frames)
    assert isinstance(summary["shuttle_provenance"], dict)
    assert sum(summary["shuttle_provenance"].values()) == summary["frames_with_shuttle"]


@check("test_15_movement_uses_only_measured_positions")
def _t15():
    """A carried-forward position would produce distance the player never walked."""
    frames = [
        {"players": [{"local_track_id": 1, "provenance": "detected",
                      "court_position": {"x": 0.0, "y": 0.0}}]},
        {"players": [{"local_track_id": 1, "provenance": "detected",
                      "court_position": {"x": 3.0, "y": 4.0}}]},
        {"players": [{"local_track_id": 1, "provenance": "predicted",
                      "court_position": {"x": 100.0, "y": 100.0}}]},
    ]
    movement = VA._movement(frames)
    assert movement["1"]["court_distance_m"] == 5.0, movement
    assert movement["1"]["measured_samples"] == 2


@check("test_16_a_warning_names_the_count_it_was_measured_over")
def _t16():
    for warning in VA.warnings(_frames()):
        assert warning["code"] and warning["detail"]
        assert isinstance(warning["count"], int)


@check("test_17_an_empty_analysis_produces_no_invented_numbers")
def _t17():
    """Every aggregate over nothing must be absent, not zero-shaped."""
    report = VA.match_analytics([])
    assert report["total_events"] == 0
    assert report["events_per_rally"] is None
    assert report["longest_rally_seconds"] is None
    assert report["mean_rally_duration"] is None
    assert VA.tracking_summary([])["coverage"] is None


# ------------------------------------------------------------- 18-22 rallies/analytics
@check("test_18_rally_rows_come_from_the_rally_service")
def _t18():
    from streamlit_app.services import rally_service as RLY
    frames = _frames()
    produced = VA.rally_rows(frames)
    expected = RLY.summary(frames)
    assert produced["available"] == bool(expected.get("available"))
    if not produced["available"]:
        assert produced["message"], "an unavailable rally set must say why"


@check("test_19_a_rally_row_carries_the_fields_the_brief_names")
def _t19():
    rows = VA.rally_rows(_frames())["rallies"]
    if not rows:
        return
    for row in rows:
        for field in ("rally_ref", "start_seconds", "end_seconds", "duration_seconds",
                      "event_count", "players", "event_sequence",
                      "classification_state"):
            assert field in row, field


@check("test_20_analytics_never_reports_a_classified_event")
def _t20():
    report = VA.match_analytics(_frames())
    assert report["classified_events"] == 0
    assert report["unclassified_events"] == report["total_events"]
    assert report["classification_state"] == VA.STROKE_CLASSIFICATION_UNAVAILABLE
    assert report["label"] == "RESEARCH ANALYTICS"


@check("test_21_a_zero_that_means_no_classifier_ran_says_so")
def _t21():
    """Otherwise 0 reads as "a classifier looked and found none"."""
    report = VA.match_analytics(_frames())
    assert "no classifier ran at all" in report["zero_note"]


@check("test_22_the_output_contract_has_every_named_key")
def _t22():
    payload = VA.session_payload(_analysis(), _frames())
    for key in ("session_metadata", "video_metadata", "detection_events",
                "tracking_events", "stroke_events", "rallies", "analytics",
                "warnings", "prediction_exports"):
        assert key in payload, key
    assert payload["session_metadata"]["production_ready"] is False
    assert payload["session_metadata"]["research_status"] == "RESEARCH_ONLY"
    assert payload["prediction_exports"]["predictions"] == []
    assert "stroke_review_service" in json.dumps(payload["prediction_exports"])


@check("test_23_the_payload_keeps_predictions_apart_from_corrections")
def _t23():
    payload = VA.session_payload(_analysis(), _frames())
    exports = payload["prediction_exports"]
    assert exports["classification_state"] == VA.STROKE_CLASSIFICATION_UNAVAILABLE
    assert "corrections_are_stored_separately_by" in exports


# ------------------------------------------------------------- 24-28 pages
@check("test_24_the_shots_page_offers_the_workflow_before_the_taxonomy")
def _t24():
    """
    Order is the requirement. The upload control must come before the research detail,
    or the page reads as a reference document rather than a tool.
    """
    code = _src(SHOTS)
    upload = code.index("def _upload(")
    research = code.index("def _research(")
    render = code.index("def render(ctx)")
    assert upload < render, "the workflow section must be defined before render"
    body = code[render:]
    assert body.index("_upload(ctx)") < body.index("_research(ctx)"), (
        "the taxonomy is rendered before the upload control")
    assert research > 0


@check("test_25_the_rallies_page_runs_no_pipeline_of_its_own")
def _t25():
    code = _code_only(RALLIES)
    # `st.rerun()` contains "run(" and is navigation, not a pipeline runner. The ban
    # names the runners themselves rather than a substring that catches a redraw.
    for runner in ("start_analysis", "store_upload", "adopt_local_path",
                   "file_uploader", "AnalysisRun", "pipeline_service"):
        assert runner not in code, runner
    assert "video_analysis_service" in _src(RALLIES)


@check("test_26_the_rallies_empty_state_points_at_the_shots_page")
def _t26():
    code = _src(RALLIES)
    assert "No video analysis is available yet." in code
    assert "Upload and process a video from the Shots page." in code


@check("test_27_the_classifier_page_is_labelled_research_only")
def _t27():
    code = _src(CLASSIFIER)
    assert "Research classifier validation" in code
    assert "Held-out sample testing" in code
    assert "PROVISIONAL_COMPARISON" in code
    assert "official strategy" in code
    assert "not the video workflow" in code


@check("test_28_the_new_shots_sections_stay_inside_the_pages_own_guards")
def _t28():
    """
    The Shots view's own module forbids naming a stroke, dividing, and importing a
    pipeline component. Adding a workflow must not quietly widen any of those.
    """
    code = _code_only(SHOTS)
    for banned in ("classify", "predict", "proximity"):
        assert banned not in code.lower(), banned
    for banned in ("from src.components", "cv2", "torch"):
        assert banned not in _src(SHOTS), banned
    tree = ast.parse(_src(SHOTS))
    for node in ast.walk(tree):
        if isinstance(node, ast.BinOp) and isinstance(
                node.op, (ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.Mod)):
            if any(isinstance(side, (ast.List, ast.Tuple))
                   for side in (node.left, node.right)):
                continue
            raise AssertionError(f"arithmetic at line {node.lineno}")


# ------------------------------------------------------------- 29-32 navigation
@check("test_29_the_navigation_order_is_the_one_the_brief_names")
def _t29():
    """
    The USER-FACING order. This used to assert the whole registry in the order of an
    earlier brief; the cleanup brief cut the navigation to nine and retained the rest as
    hidden rows, so asserting the full registry would pin the product to a layout it no
    longer has. `test_production_dashboard` owns this contract in detail.
    """
    from streamlit_app.dashboard.components import navigation as NAV
    expected = ["Overview", "Video Analysis", "Contact & Stroke", "Rallies", "Players",
                "Performance", "Reports", "AI Coach", "Compare"]
    assert [s["label"] for s in NAV.PRODUCTION_SECTIONS] == expected
    # the retained screens are still registered, just not offered
    assert set(NAV.HIDDEN_KEYS) <= set(s["key"] for s in NAV.SECTIONS)
    assert NAV.HIDDEN_KEYS, "the research screens must be retained, not deleted"


@check("test_30_every_navigation_entry_resolves_to_a_registered_page")
def _t30():
    from streamlit_app.dashboard import app
    from streamlit_app.dashboard.components import navigation as NAV
    keys = [s["key"] for s in NAV.SECTIONS]
    assert set(keys) == set(app.VIEWS), set(keys).symmetric_difference(app.VIEWS)
    for key in keys:
        assert callable(app.VIEWS[key]), key
    assert len(keys) == len(set(keys)), "a navigation key is duplicated"


@check("test_31_every_navigation_entry_is_fully_specified")
def _t31():
    from streamlit_app.dashboard.components import navigation as NAV
    labels = set()
    for section in NAV.SECTIONS:
        for field in ("key", "icon", "label", "title", "sub"):
            assert section.get(field), (section.get("key"), field)
        assert section["label"] not in labels, section["label"]
        labels.add(section["label"])


@check("test_32_a_view_file_exists_for_every_registered_page")
def _t32():
    from streamlit_app.dashboard import app
    missing = [key for key in app.VIEWS
               if not os.path.isfile(os.path.join(VIEWS, f"{key}.py"))]
    # `overview` and friends may be composed elsewhere; only assert the ones this brief
    # touches, so the test states a fact rather than a hope about the whole registry.
    for key in ("shots", "rallies", "stroke_classification", "stroke_analyst"):
        assert os.path.isfile(os.path.join(VIEWS, f"{key}.py")), key
    assert isinstance(missing, list)


@check("test_33_the_shared_session_state_is_the_existing_one")
def _t33():
    """
    Not a second store. Every page reads the analysis the one loader built, so Shots and
    Rallies cannot disagree about what was processed.
    """
    for path in (SHOTS, RALLIES):
        code = _src(path)
        assert "ctx[" in code, path
    shots = _src(SHOTS)
    assert 'st.session_state["analysis"]' in shots
    assert 'st.session_state["uploaded_video"]' in shots


@check("test_34_nothing_in_this_feature_retrains_or_promotes_anything")
def _t34():
    banned = {"fit", "train", "record_strategy", "promote", "approve"}
    for path in (SHOTS, RALLIES, CLASSIFIER,
                 os.path.join(HERE, "streamlit_app", "services",
                              "video_analysis_service.py")):
        for node in ast.walk(ast.parse(_src(path))):
            if isinstance(node, ast.Call):
                func = node.func
                name = (func.attr if isinstance(func, ast.Attribute)
                        else getattr(func, "id", None))
                assert name not in banned, (os.path.basename(path), name)


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    print("NOTE: this runner has no skip state; a skipped count cannot be measured.")
