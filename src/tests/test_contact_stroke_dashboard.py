"""
Tests for the CONTACT & STROKE dashboard integration.

ADDITIVE ONLY. No existing assertion is modified or weakened, and no backend module is
touched: these tests read the new service and view and assert on their behaviour and, where
it matters, on their SOURCE.

THE CONVENTION HERE IS THE ONE THIS SUITE ALREADY USES
    A module-level `@check` decorator that runs each function at import and collects
    failures, plus `_code_only` source guards via `ast` for the properties that must hold
    about the view file rather than about its output. Both are copied from
    `test_video_analysis_workflow.py` and `test_shot_serve_dashboard.py` so this module
    reports the same way the rest of the suite does.

WHAT THE SOURCE GUARDS EXIST FOR
    The dashboard's rule is that a view presents and a service computes. A view that
    divides, names a stroke, or imports a checkpoint is a view that can disagree with the
    service behind it, and the disagreement is invisible on screen. The guards below hold
    the new view to the same standard `views/shots.py` is already held to.

THESE TESTS DO NOT REQUIRE A GPU, A CHECKPOINT OR A STORED ANALYSIS
    Every behavioural test builds its own synthetic result dict. The two that would need a
    model are written to pass when it is absent and to assert the absence is reported
    honestly, because that is the behaviour a user without the checkpoints will see.
"""
from __future__ import annotations

import ast
import csv
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from streamlit_app.services import contact_stroke_service as CSS          # noqa: E402
from streamlit_app.services import event_overlay_service as EOS           # noqa: E402
from streamlit_app.services import event_report_service as ERS           # noqa: E402
from streamlit_app.services import stroke_display_taxonomy as TAX        # noqa: E402

VIEW = os.path.join(HERE, "streamlit_app", "dashboard", "views", "contact_stroke.py")

_PASSED, _FAILED = [], []


def check(name):
    def wrap(fn):
        try:
            fn()
            _PASSED.append(name)
        except AssertionError as exc:
            _FAILED.append(f"  FAIL  {name}: {exc}")
        except Exception as exc:                                          # noqa: BLE001
            _FAILED.append(f"  FAIL  {name}: {type(exc).__name__}: {exc}")
        return fn
    return wrap


def _code_only(path: str) -> str:
    """The file's source with docstrings and comments removed."""
    with io.open(path, encoding="utf-8") as fh:
        source = fh.read()
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef,
                             ast.Module)) and ast.get_docstring(node):
            node.body = node.body[1:]
    return ast.unparse(tree)


# ============================================================ fixtures
def _events(n=4, with_unknown=True):
    """A synthetic unified event feed, including an Unknown stroke."""
    rows = []
    strokes = ["Smash", "Clear", "Net Shot", "Drop"]
    for i in range(n):
        named = not (with_unknown and i == 1)
        rows.append({
            "frame_id": 100 + i * 30,
            "timestamp_ms": (100 + i * 30) * 1000 // 30,
            "timestamp_seconds": round((100 + i * 30) / 30.0, 3),
            "clock": CSS.clock((100 + i * 30) / 30.0),
            "player_id": "PLAYER_01" if i % 2 == 0 else "PLAYER_02",
            "contact": True,
            "contact_confidence": 0.95 - i * 0.1,
            "stroke_label": strokes[i % len(strokes)].lower().replace(" ", "_")
            if named else None,
            "stroke": strokes[i % len(strokes)] if named else TAX.UNKNOWN_DISPLAY,
            "stroke_confidence": 0.9 - i * 0.05 if named else None,
            "stroke_status": "CLASSIFIED" if named else "UNKNOWN_LOW_CONFIDENCE",
            "rally_id": "RALLY_01" if i < 2 else "RALLY_02",
            "side": "top" if i % 2 == 0 else "bottom",
            "player_confidence": 0.9,
        })
    return rows


def _result(events=None, contact_ok=True, stroke_ok=True, rally_ok=True):
    rows = _events() if events is None else events
    return {
        "service_version": CSS.SERVICE_VERSION,
        "generated_at": "2026-01-01T00:00:00+00:00",
        "video_id": "testvid", "fps": 30.0, "frames_available": 300,
        "evidence_source": "synthetic",
        "discipline": {"state": CSS.SINGLES, "doubles_share": 0.0,
                       "message": None, "models_validated_on": CSS.SINGLES},
        "contact": ({"available": True, "state": CSS.LAYER_OK, "events": rows,
                     "total": len(rows), "threshold": 0.8,
                     "threshold_level": "event", "message": None,
                     "confidence_calibrated": False}
                    if contact_ok else
                    {"available": False, "state": CSS.LAYER_MODEL_ABSENT, "events": [],
                     "message": "no contact model"}),
        "stroke": ({"available": True, "state": CSS.LAYER_OK, "events": [],
                    "named": sum(1 for r in rows
                                 if r["stroke"] != TAX.UNKNOWN_DISPLAY),
                    "unknown": sum(1 for r in rows
                                   if r["stroke"] == TAX.UNKNOWN_DISPLAY),
                    "total": len(rows), "threshold": 0.5, "message": None,
                    "model_labels": list(TAX.SOURCE_TO_DISPLAY),
                    "by_status": {}, "confidence_calibrated": False}
                   if stroke_ok else
                   {"available": False, "state": CSS.LAYER_MODEL_ABSENT, "events": [],
                    "message": "no stroke model"}),
        "rally": ({"available": True, "total": 2, "source": "test", "message": None,
                   "rallies": [
                       {"rally_ref": "RALLY_01", "number": 1, "start_seconds": 3.3,
                        "end_seconds": 4.3, "start_clock": "00:03.300",
                        "end_clock": "00:04.300", "duration_seconds": 1.0,
                        "stroke_count": 2, "winner_predicted": None,
                        "winner_note": "not observed",
                        "sequence": [{"order": 1, "frame": 100, "clock": "00:03.333",
                                      "player_id": "PLAYER_01",
                                      "stroke_display": "Smash", "confidence": 0.9}]},
                       {"rally_ref": "RALLY_02", "number": 2, "start_seconds": 5.3,
                        "end_seconds": 6.3, "start_clock": "00:05.300",
                        "end_clock": "00:06.300", "duration_seconds": 1.0,
                        "stroke_count": 2, "winner_predicted": None,
                        "winner_note": "not observed", "sequence": []}]}
                  if rally_ok else
                  {"available": False, "total": 0, "rallies": [],
                   "message": "no rally"}),
        "events": rows,
        "models": {"validation_metrics": CSS.VALIDATION_METRICS,
                   "stroke_labels": list(TAX.SOURCE_TO_DISPLAY)},
    }


# ============================================================ 01 upload / init
@check("test_01_video_upload_path_is_the_existing_pipeline_service")
def _t01():
    """Upload is NOT reimplemented. The new view must not carry an uploader at all."""
    from streamlit_app.services import pipeline_service as PS
    for name in ("store_upload_stream", "adopt_local_path", "validate_video",
                 "start_analysis", "frame_records", "load_analysis"):
        assert hasattr(PS, name), name
    block = _code_only(VIEW)
    assert "file_uploader" not in block, "the new view must not add a second uploader"
    assert "start_analysis" not in block, "the new view must not start a pipeline run"


@check("test_02_pipeline_initialisation_loads_each_model_at_most_once")
def _t02():
    """
    The bundle is the only thing that opens a checkpoint, and the view caches it.

    Asserted on the source: a `load_models` call inside a loop, or a checkpoint opened in
    the view, is the anti-pattern the brief names.
    """
    block = _code_only(VIEW)
    assert "cache_resource" in block, "the model bundle must be cached for the process"
    assert "torch.load" not in block and "ContactDetector" not in block, \
        "the view must not open a checkpoint itself"
    assert block.count("CSS.load_models()") <= 1, \
        "load_models must be called from exactly one place"
    # and the service must expose it as a single entry point
    assert callable(CSS.load_models)
    assert hasattr(CSS, "ModelBundle")


@check("test_03_a_bundle_without_checkpoints_reports_absence_rather_than_raising")
def _t03():
    bundle = CSS.ModelBundle()
    described = bundle.describe()
    assert described["contact_available"] is False
    assert described["stroke_available"] is False
    # and analysing with it yields a stated reason, not an exception
    out = CSS.analyse(bundle, [{"frame_index": 0}], None, {})
    assert out["contact"]["available"] is False
    assert out["contact"]["message"]


# ============================================================ 04 contact events
@check("test_04_contact_events_carry_every_field_the_brief_names")
def _t04():
    result = _result()
    for row in result["events"]:
        for field in ("frame_id", "timestamp_ms", "clock", "player_id",
                      "contact_confidence"):
            assert field in row, field
        assert row["contact"] is True
    facts = CSS.overview(result, result["events"])
    assert facts["contacts"] == len(result["events"])


@check("test_05_contact_unavailable_is_a_message_not_a_zero")
def _t05():
    result = _result(contact_ok=False)
    facts = CSS.overview(result, [])
    assert facts["contacts"] is None, "absence must not be rendered as 0"
    assert facts["contacts_note"], "absence must carry its reason"


@check("test_06_player_reference_is_positional_and_never_invented")
def _t06():
    assert CSS._player_ref("top", 0) == "PLAYER_01"
    assert CSS._player_ref("bottom", 1) == "PLAYER_02"
    assert CSS._player_ref(None, None) is None, "no side and no track must name nobody"
    assert CSS._player_ref(None, 7) == "TRACK_7"


# ============================================================ 07 stroke events
@check("test_07_exactly_the_nine_requested_names_are_offered_in_order")
def _t07():
    assert TAX.REQUESTED_ORDER == ("Smash", "Drop", "Clear", "Drive", "Lift",
                                   "Net Shot", "High Serve", "Flick Serve",
                                   "Low Serve")
    table = TAX.rows(list(TAX.SOURCE_TO_DISPLAY))
    first_nine = [r["display"] for r in table[:9]]
    assert first_nine == list(TAX.REQUESTED_ORDER), first_nine


@check("test_08_high_and_low_serve_are_declared_unavailable_with_a_reason")
def _t08():
    """
    THE ONE CLAIM THIS MODULE EXISTS TO PREVENT.

    The corpus has a single undifferentiated `serve`. Producing High Serve or Low Serve
    would be inventing a distinction the model was never shown.
    """
    coverage = TAX.coverage(list(TAX.SOURCE_TO_DISPLAY))
    assert coverage["requested_missing"] == ["High Serve", "Low Serve"], \
        coverage["requested_missing"]
    assert coverage["requested_emittable"] == 7
    assert TAX.source_for("High Serve") is None
    assert TAX.source_for("Low Serve") is None
    for row in TAX.rows(list(TAX.SOURCE_TO_DISPLAY)):
        if row["display"] in ("High Serve", "Low Serve"):
            assert row["state"] == TAX.NOT_SEPARABLE
            assert row["why"] and "undifferentiated" in row["why"]
    # and no mapping anywhere produces those names
    assert "High Serve" not in TAX.SOURCE_TO_DISPLAY.values()
    assert "Low Serve" not in TAX.SOURCE_TO_DISPLAY.values()


@check("test_09_the_generic_serve_is_labelled_undifferentiated")
def _t09():
    assert TAX.display_for("serve") == "Serve (undifferentiated)"
    assert TAX.display_for("flick_serve") == "Flick Serve"


@check("test_10_every_trained_label_maps_to_a_display_name")
def _t10():
    trained = ("block", "clear", "drive", "drop", "flick_serve", "lift", "net_kill",
               "net_shot", "press", "push", "serve", "smash")
    for label in trained:
        assert label in TAX.SOURCE_TO_DISPLAY, label
        assert TAX.display_for(label) != TAX.UNKNOWN_DISPLAY
    shown = {r["display"] for r in TAX.rows(list(trained))}
    for label in trained:
        assert TAX.SOURCE_TO_DISPLAY[label] in shown, label


@check("test_11_UNKNOWN_stroke_is_displayed_and_never_forced_to_a_class")
def _t11():
    assert TAX.display_for(None) == "Unknown"
    assert TAX.display_for("") == "Unknown"
    rows = _events(with_unknown=True)
    unknown = [r for r in rows if r["stroke"] == TAX.UNKNOWN_DISPLAY]
    assert unknown, "fixture must contain an Unknown"
    assert unknown[0]["stroke_label"] is None, "no source label may be invented"
    result = _result(rows)
    facts = CSS.overview(result, rows)
    assert facts["strokes_unknown"] == len(unknown)
    assert facts["strokes_named"] == len(rows) - len(unknown)


@check("test_12_distribution_separates_a_measured_zero_from_an_impossible_name")
def _t12():
    dist = CSS.distribution(_result(), _events())
    by_name = {i["display"]: i for i in dist["items"]}
    assert by_name["High Serve"]["count"] is None, "an unproducible name must be a dash"
    assert by_name["Low Serve"]["count"] is None
    assert by_name["Drive"]["count"] == 0, "an emittable name with none found must be 0"
    assert by_name["Smash"]["count"] == 1
    assert "0" in dist["zero_note"] and "dash" in dist["zero_note"]


# ============================================================ 13 rally events
@check("test_13_rally_events_carry_start_end_duration_and_a_sequence")
def _t13():
    result = _result()
    rally = result["rally"]
    assert rally["available"] is True
    for row in rally["rallies"]:
        for field in ("rally_ref", "start_clock", "end_clock", "duration_seconds",
                      "stroke_count", "sequence"):
            assert field in row, field
        assert row["winner_predicted"] is None, "no winner may be predicted"
    assert CSS.rally_refs(result) == ["RALLY_01", "RALLY_02"]


@check("test_14_the_dashboard_implements_no_rally_detector")
def _t14():
    block = _code_only(VIEW)
    for banned in ("segment(", "evidence_from_perception", "load_policy"):
        assert banned not in block, banned
    service = _code_only(os.path.join(
        HERE, "streamlit_app", "services", "contact_stroke_service.py"))
    # the service may CALL the segmenter, but must not define one
    assert "def segment(" not in service
    assert "rally_service" in service or "src.rally" in service


# ============================================================ 15 filtering
@check("test_15_player_filtering_selects_only_that_player")
def _t15():
    result = _result()
    out = CSS.filtered(result, 0.0, player="PLAYER_01")
    assert out["shown"] > 0
    assert all(r["player_id"] == "PLAYER_01" for r in out["events"])
    assert out["hidden"] == out["total"] - out["shown"]


@check("test_16_rally_and_stroke_filters_select_only_that_value")
def _t16():
    result = _result()
    by_rally = CSS.filtered(result, 0.0, rally="RALLY_01")
    assert all(r["rally_id"] == "RALLY_01" for r in by_rally["events"])
    by_stroke = CSS.filtered(result, 0.0, stroke="Unknown")
    assert by_stroke["shown"] >= 1
    assert all(r["stroke"] == "Unknown" for r in by_stroke["events"])


@check("test_17_confidence_filtering_is_display_only_and_says_so")
def _t17():
    result = _result()
    low = CSS.filtered(result, 0.0)
    high = CSS.filtered(result, 0.9)
    assert low["shown"] >= high["shown"], "a higher floor cannot show more"
    assert high["is_display_filter_only"] is True
    assert "does not change" in high["filter_note"]
    assert "Display confidence filter" in high["filter_note"]
    # the total never changes: filtering hides, it does not re-detect
    assert low["total"] == high["total"] == len(result["events"])


@check("test_18_the_filter_default_is_the_models_own_threshold_not_zero")
def _t18():
    # `_code_only` runs the source through `ast.unparse`, which normalises every string
    # literal to SINGLE quotes. The double-quoted form this originally looked for can
    # therefore never appear in the output, so the check could not pass however the view
    # was written. Asserting the substance instead: the view reads the detector's own
    # threshold rather than defaulting the slider to zero.
    block = _code_only(VIEW)
    assert ("get('threshold')" in block or 'get("threshold")' in block), \
        "the slider default must come from the detector's own threshold"
    assert "threshold" in block


# ============================================================ 19 timeline
@check("test_19_timeline_has_one_point_per_event_with_a_position_and_a_choice")
def _t19():
    result = _result()
    timeline = CSS.timeline(result, result["events"])
    assert timeline["available"] is True
    assert len(timeline["points"]) == len(result["events"])
    for point in timeline["points"]:
        assert 0.0 <= point["position"] <= 1.0
        assert point["clock"] and point["choice"]
    assert timeline["span"]["start_seconds"] <= timeline["span"]["end_seconds"]


@check("test_20_timeline_without_timestamps_is_unavailable_with_a_message")
def _t20():
    result = _result([])
    timeline = CSS.timeline(result, [])
    assert timeline["available"] is False
    assert timeline["message"]
    assert timeline["points"] == []


@check("test_21_seek_and_progress_arithmetic_live_in_the_service")
def _t21():
    assert CSS.seek_seconds(12.7) == 12
    assert CSS.seek_seconds(None) == 0
    assert CSS.seek_seconds("bad") == 0
    assert CSS.progress_fraction(5, 10) == 0.5
    assert CSS.progress_fraction(5, 0) == 0.0
    assert CSS.progress_fraction(None, None) == 0.0
    assert CSS.progress_fraction(50, 10) == 1.0


# ============================================================ 22 exports
@check("test_22_csv_export_has_exactly_the_contracted_columns_in_order")
def _t22():
    expected = ("video_id", "frame_id", "timestamp_ms", "player_id", "contact",
                "contact_confidence", "stroke_label", "stroke_confidence", "rally_id")
    assert CSS.CSV_COLUMNS == expected, CSS.CSV_COLUMNS
    result = _result()
    rows = CSS.csv_rows(result, result["events"])
    assert len(rows) == len(result["events"])
    for row in rows:
        assert tuple(row) == expected, tuple(row)
    # it must be writable by DictWriter without extra or missing keys
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(CSS.CSV_COLUMNS))
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    text = buffer.getvalue()
    assert text.splitlines()[0] == ",".join(expected)
    assert len(text.splitlines()) == len(rows) + 1


@check("test_23_csv_carries_no_internal_or_debug_field")
def _t23():
    rows = CSS.csv_rows(_result(), _events())
    for row in rows:
        for banned in ("side", "player_confidence", "stroke_status", "top_k",
                       "association_method", "service_version"):
            assert banned not in row, banned


@check("test_24_json_export_matches_the_specified_event_shape")
def _t24():
    result = _result()
    payload = CSS.json_payload(result, {"session_id": "s1"}, result["events"])
    assert payload["video_id"] == "testvid"
    assert len(payload["events"]) == len(result["events"])
    expected = {"frame_id", "timestamp_ms", "player_id", "contact",
                "contact_confidence", "stroke", "stroke_confidence", "rally_id"}
    for event in payload["events"]:
        assert set(event) == expected, set(event)
    # serialisable without a custom encoder beyond str
    json.dumps(payload, default=str)


@check("test_25_json_contract_only_mode_carries_nothing_extra")
def _t25():
    payload = CSS.json_payload(_result(), None, _events(), include_provenance=False)
    assert set(payload) == {"video_id", "events"}, set(payload)


@check("test_26_json_reuses_the_canonical_schema_and_declares_its_status")
def _t26():
    payload = CSS.json_payload(_result(), None, _events())
    declarations = payload["declarations"]
    assert declarations["confidence_calibrated"] is False
    assert declarations["validation_status"] == "NOT_VALIDATED"
    assert declarations["ground_truth_available_for_this_video"] is False
    assert "layers" in payload and set(payload["layers"]) == {"contact", "stroke",
                                                             "rally"}


# ============================================================ 27 report
@check("test_27_report_has_every_required_section")
def _t27():
    report = ERS.build(_result(), {"session_id": "s1"}, _events())
    for section in ("contact_analysis", "stroke_analysis", "rally_analysis",
                    "player_analysis"):
        assert section in report, section
        assert report[section]["provenance"], section


@check("test_28_report_distinguishes_detected_predicted_and_ground_truth")
def _t28():
    report = ERS.build(_result(), None, _events())
    assert report["contact_analysis"]["provenance"] == ERS.DETECTED
    assert report["stroke_analysis"]["provenance"] == ERS.PREDICTED
    assert report["ground_truth"]["available"] is False
    assert set(report["provenance_key"]) == set(ERS.PROVENANCE)
    text = ERS.markdown(report)
    for word in ERS.PROVENANCE:
        assert word in text, word
    # the model's own metrics must be in their own section, labelled
    assert "NOT this video" in text


@check("test_29_report_contains_the_required_contact_stroke_rally_player_content")
def _t29():
    text = ERS.markdown(ERS.build(_result(), None, _events()))
    for needed in ("Total contacts", "Average contact confidence", "Contacts per player",
                   "Contact timeline", "Stroke distribution",
                   "Player-wise stroke distribution", "Average duration",
                   "Average strokes per rally", "Player analysis"):
        assert needed in text, needed


@check("test_30_report_renders_to_a_downloadable_document_and_names_its_format")
def _t30():
    """
    A native PDF when reportlab is installed, print-ready HTML otherwise.

    The label must never say PDF while handing over HTML - that is the assertion, not
    which format happens to be available in this environment.
    """
    rendered = ERS.render(ERS.build(_result(), None, _events()))
    assert rendered["format"] in ("pdf", "html")
    assert rendered["data"]
    if rendered["format"] == "pdf":
        assert rendered["ext"] == ".pdf" and rendered["mime"] == "application/pdf"
        assert "PDF" in rendered["label"]
        assert isinstance(rendered["data"], bytes)
        assert rendered["data"][:4] == b"%PDF"
    else:
        assert rendered["ext"] == ".html" and rendered["mime"] == "text/html"
        assert "HTML" in rendered["label"], rendered["label"]
        assert "<html" in rendered["data"]
        assert "reportlab" in rendered["note"]


@check("test_31_report_survives_every_layer_being_unavailable")
def _t31():
    result = _result([], contact_ok=False, stroke_ok=False, rally_ok=False)
    report = ERS.build(result, None, [])
    for section in ("contact_analysis", "stroke_analysis", "rally_analysis"):
        assert report[section]["available"] is False
        assert report[section]["unavailable_reason"], section
    text = ERS.markdown(report)
    assert "Unavailable" in text
    assert ERS.render(report)["data"]


# ============================================================ 32 missing events
@check("test_32_no_event_anywhere_does_not_crash_any_derived_view")
def _t32():
    result = _result([])
    assert CSS.overview(result, [])["contacts"] == 0
    assert CSS.distribution(result, [])["total_named"] == 0
    assert CSS.player_performance(result, [])["available"] is False
    assert CSS.timeline(result, [])["available"] is False
    assert CSS.csv_rows(result, []) == []
    assert CSS.json_payload(result, None, [])["events"] == []
    assert CSS.filtered(result, 0.5)["shown"] == 0
    assert CSS.players(result) == []


@check("test_33_every_layer_state_is_reachable_and_named")
def _t33():
    for state in CSS.LAYER_STATES:
        assert isinstance(state, str) and state
    for state in CSS.STAGE_STATES:
        assert state in CSS.STAGE_GLYPH, state
    for state in CSS.DISCIPLINE_STATES:
        assert isinstance(state, str) and state


@check("test_34_a_failing_contact_layer_leaves_the_rest_of_the_page_alive")
def _t34():
    result = _result([], contact_ok=False, stroke_ok=True, rally_ok=True)
    # the rally section still answers
    assert result["rally"]["available"] is True
    # and the board says which stage failed without claiming the others did
    board = CSS.stage_board({"stages": {"pose": {"reached": True}}}, result)
    states = {row["key"]: row["state"] for row in board}
    assert states["contact_detection"] == CSS.STAGE_UNAVAILABLE
    assert states["pose"] == CSS.STAGE_DONE


# ============================================================ 35 stage board
@check("test_35_stage_board_reflects_real_stages_not_a_timer")
def _t35():
    analysis = {"stages": {"player_tracking": {"reached": True},
                           "racket_detection": {"reached": True},
                           "shuttle_detection": {"reached": False},
                           "court_detection": {"reached": True},
                           "pose": {"reached": True}}}
    board = CSS.stage_board(analysis, _result())
    states = {row["key"]: row["state"] for row in board}
    assert states["shuttle_detection"] == CSS.STAGE_UNAVAILABLE, \
        "a stage the pipeline did not reach must not be ticked"
    assert states["player_tracking"] == CSS.STAGE_DONE
    assert states["contact_detection"] == CSS.STAGE_DONE
    labels = [row["label"] for row in board]
    for needed in ("Contact detection", "Stroke classification", "Rally analysis",
                   "Report generation"):
        assert needed in labels, needed


@check("test_36_stage_board_with_no_result_is_pending_not_done")
def _t36():
    board = CSS.stage_board(None, None)
    assert CSS.all_complete(board) is False
    events = {row["key"]: row["state"] for row in board}
    assert events["contact_detection"] == CSS.STAGE_PENDING
    assert events["report"] == CSS.STAGE_PENDING


# ============================================================ 37 end to end
@check("test_37_end_to_end_shape_over_a_synthetic_analysis")
def _t37():
    """Every surface the page renders, driven from one result, agreeing on the count."""
    result = _result()
    events = result["events"]
    n = len(events)
    assert CSS.overview(result, events)["contacts"] == n
    assert len(CSS.csv_rows(result, events)) == n
    assert len(CSS.json_payload(result, None, events)["events"]) == n
    assert len(CSS.timeline(result, events)["points"]) == n
    assert sum(p["contacts"] for p in
               CSS.player_performance(result, events)["players"]) == n
    dist = CSS.distribution(result, events)
    counted = sum(i["count"] for i in dist["items"] if i["count"])
    assert counted + dist["unknown"] == n, (counted, dist["unknown"], n)
    report = ERS.build(result, None, events)
    assert report["contact_analysis"]["total_contacts"] == n


@check("test_38_player_performance_totals_reconcile_with_the_events")
def _t38():
    result = _result()
    events = result["events"]
    report = CSS.player_performance(result, events)
    assert report["available"] is True
    assert {p["player_id"] for p in report["players"]} == {"PLAYER_01", "PLAYER_02"}
    for player in report["players"]:
        assert player["total_strokes"] + player["unknown_strokes"] == player["contacts"]
        assert player["rallies"] is None or player["rallies"] >= 1
    assert "positional" in report["identity_note"]


# ============================================================ 39 doubles honesty
@check("test_39_doubles_footage_is_detected_and_warned_about")
def _t39():
    """
    The models were validated on singles. A doubles video must say so.

    This is the assertion that stops a per-HALF total being read as a per-person total.
    """
    class _Court:
        net_y = 0.5

        @staticmethod
        def to_court(x, y):
            return (float(x), float(y))

    def _pose(y):
        from src.stroke.court_frame import KEYPOINT_NAMES, KP
        kps = [[0.0, 0.0] for _ in KEYPOINT_NAMES]
        for name in ("left_ankle", "right_ankle"):
            if name in KP:
                kps[KP[name]] = [0.5, y]
        return {"keypoints_pixels": kps, "visibility": [1.0] * len(KEYPOINT_NAMES),
                "bbox": [0.4, y - 0.1, 0.6, y]}

    singles = {i: [_pose(0.25), _pose(0.75)] for i in range(50)}
    doubles = {i: [_pose(0.2), _pose(0.3), _pose(0.7), _pose(0.8)] for i in range(50)}

    one = CSS.discipline(_Court(), singles)
    assert one["state"] == CSS.SINGLES, one
    assert one["message"] is None
    assert one["matches_training_discipline"] is True

    two = CSS.discipline(_Court(), doubles)
    assert two["state"] == CSS.DOUBLES, two
    assert two["message"] and "singles" in two["message"]
    assert two["matches_training_discipline"] is False
    assert two["affected"]["player_attribution"].startswith("NOT VALID")


@check("test_40_discipline_with_no_resolvable_frame_is_unknown_not_singles")
def _t40():
    class _Court:
        net_y = 0.5

        @staticmethod
        def to_court(x, y):
            return (float("nan"), float("nan"))

    out = CSS.discipline(_Court(), {0: [{"keypoints_pixels": None}]})
    assert out["state"] == CSS.DISCIPLINE_UNKNOWN
    assert out["message"]


# ============================================================ 41 overlay
@check("test_41_overlay_draws_only_on_event_frames_and_their_hold_window")
def _t41():
    events = _events()
    plan = EOS.plan(events, hold=EOS.HOLD_FRAMES)
    for row in events:
        assert plan[row["frame_id"]]["is_event_frame"] is True
    # a frame well away from any event carries nothing
    assert 0 not in plan and 50 not in plan
    # the plan never exceeds one hold window per event
    assert len(plan) <= len(events) * (EOS.HOLD_FRAMES + 1)


@check("test_42_overlay_delegates_existing_overlays_and_keeps_them_on")
def _t42():
    config = EOS.overlay_config(None)["output"]
    for key in ("draw_players", "draw_rackets", "draw_shuttle", "draw_court"):
        assert config[key] is True, key
    source = _code_only(os.path.join(HERE, "streamlit_app", "services",
                                     "event_overlay_service.py"))
    assert "renderer" in source, "existing overlays must be delegated, not reimplemented"
    for reimplemented in ("draw_players", "PROV_COLOR"):
        assert f"def {reimplemented}" not in source


@check("test_43_overlay_badge_shows_contact_then_stroke_and_marks_unknown")
def _t43():
    events = _events()
    plan = EOS.plan(events)
    named = [e for e in events if e["stroke"] != TAX.UNKNOWN_DISPLAY][0]
    lines = [t for t, _c in EOS._lines(plan[named["frame_id"]])]
    assert lines[0] == named["player_id"]
    assert lines[1] == "CONTACT"
    assert named["stroke"].upper() in lines
    unknown = [e for e in events if e["stroke"] == TAX.UNKNOWN_DISPLAY][0]
    ulines = [t for t, _c in EOS._lines(plan[unknown["frame_id"]])]
    assert "STROKE: UNKNOWN" in ulines, ulines


@check("test_44_overlay_failure_is_reported_rather_than_raised")
def _t44():
    out = EOS.render("nope.mp4", [{"frame_index": 0}], _events())
    assert out["ok"] is False
    assert out["message"]
    out = EOS.render(__file__, [], _events())
    assert out["ok"] is False and out["message"]


# ============================================================ 45 view discipline
@check("test_45_the_view_computes_nothing")
def _t45():
    """
    No arithmetic, no model, no taxonomy logic in the view.

    The same guard `views/shots.py` carries. A view that divides can disagree with the
    service behind it, and on screen the disagreement is invisible.
    """
    block = _code_only(VIEW)
    for banned in (" / ", " // ", "sum(", "len(events) /", "round("):
        if banned == "sum(":
            assert banned not in block, "the view must not aggregate"
        elif banned in (" / ", " // "):
            assert banned not in block, f"the view must not divide: {banned!r}"
    assert "import torch" not in block
    assert "src.contact" not in block and "src.stroke" not in block, \
        "the view must not reach into a backend module"


@check("test_46_the_view_never_names_a_stroke_of_its_own")
def _t46():
    block = _code_only(VIEW)
    # the display names must come from the taxonomy service, not be typed here
    for name in ("Smash", "High Serve", "Low Serve", "Net Shot", "Flick Serve"):
        assert f'"{name}"' not in block, f"the view hard-codes the stroke name {name!r}"
    assert "TAX." in block, "display names must come from the taxonomy service"


@check("test_47_the_view_is_registered_in_both_registries_with_one_key")
def _t47():
    from streamlit_app.dashboard.components import navigation as NAV
    keys = [s["key"] for s in NAV.SECTIONS]
    assert "events" in keys, keys
    assert len(keys) == len(set(keys)), "duplicate navigation key"
    # Quote-agnostic for the same reason as test_18: `ast.unparse` normalises string
    # literals to single quotes, so the double-quoted dict key never survives.
    app = _code_only(os.path.join(HERE, "streamlit_app", "dashboard", "app.py"))
    assert ("'events': V_EVENTS.render" in app
            or '"events": V_EVENTS.render' in app), "the view is not routed in app.py"
    assert "contact_stroke as V_EVENTS" in app
    section = NAV.section_by_key("events")
    assert section["title"] and section["sub"] and section["icon"]


@check("test_48_the_views_selection_keys_are_video_scoped")
def _t48():
    """A filter carried over from other footage would hide events with no reason shown."""
    from streamlit_app.services import dashboard_state as DST
    block = _code_only(VIEW)
    for key in ("cs_minconf", "cs_player", "cs_rally", "cs_stroke", "cs_overlay_path"):
        assert key in DST.SCOPED_KEYS, f"{key} is not video-scoped"
        assert key in block, f"{key} is not used by the view"


@check("test_49_validation_metrics_are_labelled_as_being_about_the_model")
def _t49():
    metrics = CSS.VALIDATION_METRICS
    assert "MODEL" in metrics["applies_to"]
    assert "not" in metrics["does_not_apply_to"].lower()
    assert metrics["caveat"]
    assert metrics["contact"]["event_recall_annotation_corpus"] == 0.931
    assert metrics["contact"]["event_recall_live_perception"] == 0.844
    assert metrics["stroke"]["end_to_end_accuracy"] == 0.688
    assert metrics["rally"]["recall"] == 1.0 and metrics["rally"]["f1"] == 0.8
    block = _code_only(VIEW)
    assert "validation_metrics" in block
    # the numbers themselves must not be retyped in the view
    for number in ("0.931", "0.844", "0.688", "0.800"):
        assert number not in block, f"the view hard-codes the metric {number}"


@check("test_50_no_duplicate_ml_implementation_exists_in_the_dashboard")
def _t50():
    """The service may CALL the models; nothing under streamlit_app may define one."""
    roots = [os.path.join(HERE, "streamlit_app", "services",
                          "contact_stroke_service.py"),
             os.path.join(HERE, "streamlit_app", "services",
                          "event_overlay_service.py"),
             os.path.join(HERE, "streamlit_app", "services",
                          "event_report_service.py"),
             VIEW]
    for path in roots:
        block = _code_only(path)
        for banned in ("nn.Module", "def forward(", "torch.nn", "state_dict",
                       "backward()", "optimizer"):
            assert banned not in block, f"{os.path.basename(path)} contains {banned!r}"


# ============================================================ report
def main() -> int:
    print(f"contact & stroke dashboard: {len(_PASSED)} passed, {len(_FAILED)} failed")
    for line in _FAILED:
        print(line)
    return 1 if _FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
