"""
The analyst workspace: confidence, corrections, rallies, analytics, export, audit.

THE FAILURES THESE TESTS EXIST TO CATCH

    A FILTER THAT DELETES. Confidence filtering is a display choice. If a filtered view
    ever became the exported set, a report would silently describe a subset of the run
    while claiming to describe the run. test_09 and test_34 hold the line.

    AN ORIGINAL THAT MOVED. Corrections are worthless as evidence if the prediction they
    correct can be rewritten. test_14 proves the second write is refused; test_17 proves
    the in-memory records are not mutated by applying a correction.

    A RALLY KEY THAT RESTARTS. The corpus numbers rallies from 1 in every set file.
    Grouping on (match, key) alone fuses set1 rally 1 with set3 rally 1 into one
    impossible rally. test_21 drives exactly that case.

    A GATE THAT IS SEALED, NOT SHUT. Every refusal below is driven BOTH ways - the
    thing is refused, and the same call with the defect removed is accepted - so a
    function that refused everything could not pass.

    A BANNED KEY IN AN ARTEFACT. `src/eval/rally_corpus.scan_for_rally_labels` walks
    this repository and reads a QUOTED rally key in any .json/.csv as candidate PROJECT
    rally ground truth. test_35 proves nothing this service emits carries one.

    A SELF-REFERENCING BAN. test_36 checks the source for a promotion CALL, not for the
    word "promote" - the docstrings here say promotion is impossible, and a substring
    ban would match the sentence refusing it.
"""
import ast
import io
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.governance import model_release_status as release
from streamlit_app.services import stroke_classification_service as SC
from streamlit_app.services import stroke_review_service as RV

_PASSED = []
_FAILED = []

OFFICIAL_RUN = os.path.join(HERE, "artifacts", "shuttleset22", "20260916T045933Z")

# The 14 keys the rally-corpus scanner treats as project rally ground truth.
BANNED_KEYS = ("rally_id", "rally_start", "rally_end", "rally_boundary", "rally_index",
               "rally_number", "point_start", "point_end", "point_boundary",
               "point_winner", "scoreboard", "score_state", "serve_frame",
               "rally_timestamps")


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


def _inputs(limit=300):
    path = os.path.join(OFFICIAL_RUN, "dataset", "test.jsonl")
    rows = []
    with io.open(path, encoding="utf-8") as handle:
        handle.readline()
        for line in handle:
            row = json.loads(line)
            rows.append({
                "features": row.get("features"), "frame_num": row.get("frame_num"),
                "player_id": row.get("player_name"),
                "source_label": row.get("training_label"),
                "match_id": row.get("match_id"), "set_file": row.get("set_file"),
                "ball_round": row.get("ball_round"),
                "source_rally_key": row.get("source_rally_key"),
            })
            if len(rows) >= limit:
                break
    return rows


_CACHE = {}


def _records(limit=300):
    if limit not in _CACHE:
        raw = _inputs(limit)
        result = SC.classify(raw)
        _CACHE[limit] = (raw, RV.annotate(RV.carry_context(result["predictions"], raw)))
    return _CACHE[limit]


def _synthetic(confidence, **extra):
    base = {"stroke_label": "切球", "confidence": confidence, "frame_num": 100,
            "player_id": "P", "is_serve": False, "warning": None}
    base.update(extra)
    return base


# ------------------------------------------------------------------ confidence
@check("test_01_every_band_is_reachable_and_ordered")
def _t01():
    """Each band must be produced by some confidence. A band nothing reaches is dead."""
    limits = RV.DEFAULT_THRESHOLDS
    produced = {RV.categorise(c) for c in (0.99, limits["high"], 0.6,
                                           limits["medium"], 0.45,
                                           limits["review_below"], 0.1, 0.0)}
    for band in (RV.HIGH, RV.MEDIUM, RV.LOW, RV.REVIEW_REQUIRED):
        assert band in produced, f"{band} is unreachable"
    assert limits["high"] >= limits["medium"] >= limits["review_below"]


@check("test_02_boundaries_are_inclusive_at_the_named_value")
def _t02():
    limits = RV.DEFAULT_THRESHOLDS
    assert RV.categorise(limits["high"]) == RV.HIGH
    assert RV.categorise(limits["high"] - 1e-9) == RV.MEDIUM
    assert RV.categorise(limits["medium"]) == RV.MEDIUM
    assert RV.categorise(limits["medium"] - 1e-9) == RV.LOW
    assert RV.categorise(limits["review_below"]) == RV.LOW
    assert RV.categorise(limits["review_below"] - 1e-9) == RV.REVIEW_REQUIRED


@check("test_03_a_null_confidence_is_not_low_confidence")
def _t03():
    """
    An unsupported serve has no confidence. Folding null into LOW would make a serve
    look like an uncertain stroke rather than an unclassifiable one.
    """
    assert RV.categorise(None) == RV.NOT_APPLICABLE
    assert RV.categorise(None) != RV.LOW
    assert RV.categorise(0.0) == RV.REVIEW_REQUIRED


@check("test_04_the_medium_floor_equals_the_classifier_low_confidence_threshold")
def _t04():
    """
    Two thresholds for one idea drift apart. If MEDIUM began below the classifier's own
    LOW_CONFIDENCE line, a record would sit in MEDIUM while carrying a low-confidence
    warning from the same pipeline.
    """
    assert RV.DEFAULT_THRESHOLDS["medium"] == float(SC.LOW_CONFIDENCE_BELOW), (
        RV.DEFAULT_THRESHOLDS["medium"], SC.LOW_CONFIDENCE_BELOW)


@check("test_05_thresholds_are_configurable_not_hardcoded_in_the_bands")
def _t05():
    """Driven both ways: the same confidence must change band when limits change."""
    strict = {"high": 0.95, "medium": 0.9, "review_below": 0.85}
    loose = {"high": 0.1, "medium": 0.05, "review_below": 0.01}
    assert RV.categorise(0.5, strict) == RV.REVIEW_REQUIRED
    assert RV.categorise(0.5, loose) == RV.HIGH


@check("test_06_category_counts_sum_to_the_record_total")
def _t06():
    _raw, records = _records()
    counts = RV.category_counts(records)
    assert sum(counts["counts"].values()) == len(records) == counts["total"]
    assert abs(sum(counts["percentages"].values()) - 100.0) < 0.05


@check("test_07_counts_are_measured_not_asserted_on_an_empty_set")
def _t07():
    """A vacuous pass: every check below is trivially true on zero records."""
    _raw, records = _records()
    assert len(records) >= 100, "the corpus sample is too small to measure anything"
    counts = RV.category_counts(records)
    assert sum(counts["counts"].values()) > 0


@check("test_08_annotate_marks_review_required_but_never_for_a_serve")
def _t08():
    """
    A serve always carries a warning by design. Flagging it for review would queue work
    no reviewer can do - the corpus records no contact coordinate to recover.
    """
    serve = _synthetic(None, is_serve=True, warning=SC.WARN_SERVE,
                       stroke_label=SC.UNREPRESENTABLE_SERVE)
    stroke = _synthetic(0.8, warning=SC.WARN_OUT_OF_DOMAIN)
    marked = RV.annotate([serve, stroke])
    assert marked[0]["review_required"] is False, "a serve was queued for review"
    assert marked[1]["review_required"] is True, "a warned stroke was not queued"


# ------------------------------------------------------------------ filtering
@check("test_09_filtering_never_deletes_or_aliases_the_source_records")
def _t09():
    """
    Length alone is too weak: the comprehensions rebind rather than mutate, so a
    function that returned the CALLER's own list would still pass a length check. The
    property that matters is that the result is always a separate list - otherwise an
    unfiltered view is the source, and appending to it edits the run.
    """
    _raw, records = _records()
    before = len(records)
    shown = RV.filter_records(records, [RV.HIGH])
    assert len(records) == before, "filtering mutated the source list"
    assert len(shown) <= before
    assert all(r["confidence_category"] == RV.HIGH for r in shown)
    unfiltered = RV.filter_records(records)
    assert unfiltered is not records, "an unfiltered view aliased the source list"
    unfiltered.append(_synthetic(0.9))
    assert len(records) == before, "appending to a view changed the run"


@check("test_10_filtering_is_driven_both_ways")
def _t10():
    _raw, records = _records()
    everything = RV.filter_records(records, list(RV.CATEGORIES))
    assert len(everything) == len(records), "a full selection dropped records"
    for band in (RV.HIGH, RV.MEDIUM, RV.LOW, RV.REVIEW_REQUIRED):
        subset = RV.filter_records(records, [band])
        assert len(subset) < len(records) or len(records) == len(subset) == 0
    review = RV.filter_records(records, None, review_only=True)
    assert all(r["review_required"] for r in review)
    assert len(review) < len(records), "every record was flagged for review"


@check("test_11_a_filtered_view_and_the_full_set_give_different_counts")
def _t11():
    """Proof the filter does something. A no-op filter would pass test_09 too."""
    _raw, records = _records()
    high = RV.filter_records(records, [RV.HIGH])
    assert 0 < len(high) < len(records), (len(high), len(records))


# ------------------------------------------------------------------ corrections
@check("test_12_a_correction_requires_a_named_reviewer")
def _t12():
    record = _synthetic(0.3)
    labels = ["切球", "長球"]
    try:
        RV.build_correction(record, corrected_by="  ", corrected_label="切球",
                            valid_labels=labels)
        raise AssertionError("an anonymous correction was accepted")
    except RV.ReviewError:
        pass
    ok = RV.build_correction(record, corrected_by="JONES WILLIAM",
                             corrected_label="切球", valid_labels=labels)
    assert ok["corrected_by"] == "JONES WILLIAM"


@check("test_13_a_correction_cannot_introduce_a_label_off_the_class_map")
def _t13():
    record = _synthetic(0.3)
    labels = ["切球", "長球"]
    try:
        RV.build_correction(record, corrected_by="R", corrected_label="INVENTED",
                            valid_labels=labels)
        raise AssertionError("a label outside the class map was accepted")
    except RV.ReviewError:
        pass
    assert RV.build_correction(record, corrected_by="R", corrected_label="長球",
                               valid_labels=labels)["corrected_prediction"] == "長球"


@check("test_14_the_original_prediction_file_cannot_be_overwritten")
def _t14():
    _raw, records = _records()
    tmp = tempfile.mkdtemp()
    try:
        paths = RV.write_predictions(records, "s1", tmp)
        first = io.open(paths["json"], encoding="utf-8").read()
        try:
            RV.write_predictions(records, "s1", tmp)
            raise AssertionError("an existing prediction file was overwritten")
        except RV.ImmutableOutputError:
            pass
        assert io.open(paths["json"], encoding="utf-8").read() == first
        # driven the other way: a different session still writes
        assert os.path.exists(RV.write_predictions(records, "s2", tmp)["json"])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@check("test_15_corrections_are_appended_never_replaced")
def _t15():
    record = _synthetic(0.3, record_index=0)
    labels = ["切球", "長球"]
    tmp = tempfile.mkdtemp()
    try:
        first = RV.build_correction(record, corrected_by="A", corrected_label="切球",
                                    valid_labels=labels)
        second = RV.build_correction(record, corrected_by="B", corrected_label="長球",
                                     valid_labels=labels)
        RV.append_corrections([first], "s", tmp)
        paths = RV.append_corrections([second], "s", tmp)
        stored = json.load(io.open(paths["json"], encoding="utf-8"))["corrections"]
        assert len(stored) == 2, stored
        assert stored[0]["corrected_by"] == "A", "the first correction was lost"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@check("test_16_a_correction_records_both_the_original_and_the_new_value")
def _t16():
    record = _synthetic(0.3, stroke_label="切球")
    correction = RV.build_correction(record, corrected_by="R", corrected_label="長球",
                                     valid_labels=["切球", "長球"])
    assert correction["original_prediction"] == "切球"
    assert correction["corrected_prediction"] == "長球"
    assert correction["corrected_at"] and correction["confidence"] == 0.3


@check("test_17_applying_a_correction_does_not_mutate_the_records")
def _t17():
    records = RV.annotate([_synthetic(0.3, stroke_label="切球")])
    correction = RV.build_correction(records[0], corrected_by="R",
                                     corrected_label="長球",
                                     valid_labels=["切球", "長球"])
    view = RV.apply_corrections(records, [correction])
    assert records[0]["stroke_label"] == "切球", "the source record was rewritten"
    assert view[0]["stroke_label"] == "長球"
    assert view[0]["was_corrected"] is True
    assert view[0]["original_prediction"] == "切球"


@check("test_18_an_uncorrected_record_is_marked_as_such")
def _t18():
    records = RV.annotate([_synthetic(0.3), _synthetic(0.9)])
    correction = RV.build_correction(records[0], corrected_by="R",
                                     corrected_label="長球",
                                     valid_labels=["切球", "長球"])
    view = RV.apply_corrections(records, [correction])
    assert view[0]["was_corrected"] is True
    assert view[1]["was_corrected"] is False, "an untouched record claimed a correction"


@check("test_19_approved_labels_come_from_the_checkpoint_class_map")
def _t19():
    labels = RV.approved_labels()
    assert len(labels) >= 16, len(labels)
    bundle = SC.load_classifier()
    expected = [c["label"] for c in bundle["class_map"]["classes"]]
    assert labels == expected, "the label list diverged from the checkpoint"


# ------------------------------------------------------------------ rallies
@check("test_20_the_rally_gap_is_read_from_the_declared_pipeline_parameters")
def _t20():
    """
    Not a number chosen in the dashboard, and not built by constructing a production
    config - no dashboard module may do that (test_streamlit_dashboard.test_58).
    """
    from src.experimental_full_stack import DECLARED_PARAMETERS,         DECLARED_FOR_MEASUREMENT
    gap = RV.rally_end_gap_seconds()
    expected = DECLARED_PARAMETERS["rally_segmentation"]["end_gap_seconds"]
    assert gap == float(expected) > 0, (gap, expected)
    # it is declared, not calibrated - which is why every boundary stays a candidate
    assert "NOT_CALIBRATED" in DECLARED_FOR_MEASUREMENT
    source = io.open(os.path.join(
        HERE, "streamlit_app", "services", "stroke_review_service.py"),
        encoding="utf-8").read()
    assert "build_production_config(" not in source


@check("test_21_the_rally_key_restarts_per_set_so_the_set_file_is_part_of_identity")
def _t21():
    """
    The defect this catches: set1 rally "1" and set3 rally "1" fused into one rally
    spanning the whole match. Grouping must key on match AND set AND rally key.
    """
    records = RV.annotate([
        {"frame_num": 10, "match_id": "M", "set_file": "set1.csv",
         "source_rally_key": "1", "stroke_label": "切球", "confidence": 0.9},
        {"frame_num": 20, "match_id": "M", "set_file": "set1.csv",
         "source_rally_key": "1", "stroke_label": "長球", "confidence": 0.9},
        {"frame_num": 30, "match_id": "M", "set_file": "set3.csv",
         "source_rally_key": "1", "stroke_label": "殺球", "confidence": 0.9},
    ])
    grouped = RV.group_rallies(records, fps=30.0)
    assert grouped["rally_count"] == 2, (
        "set1 rally 1 and set3 rally 1 were fused", grouped["rally_count"])
    assert grouped["boundary_status"] == RV.RALLY_ANNOTATED


@check("test_22_annotated_and_gap_grouping_are_both_reachable")
def _t22():
    """Driven both ways: the basis must follow the data, not a constant."""
    annotated = RV.annotate([
        {"frame_num": 10, "match_id": "M", "set_file": "s", "source_rally_key": "1",
         "stroke_label": "切球", "confidence": 0.9}])
    assert RV.group_rallies(annotated)["boundary_status"] == RV.RALLY_ANNOTATED
    bare = RV.annotate([{"frame_num": 10, "match_id": "M", "stroke_label": "切球",
                         "confidence": 0.9}])
    assert RV.group_rallies(bare)["boundary_status"] == RV.RALLY_CANDIDATE


@check("test_23_a_gap_larger_than_the_production_threshold_splits_a_rally")
def _t23():
    gap = RV.rally_end_gap_seconds()
    fps = 30.0
    near = RV.annotate([{"frame_num": 0, "match_id": "M", "stroke_label": "切球",
                         "confidence": 0.9},
                        {"frame_num": int(gap * fps) - 2, "match_id": "M",
                         "stroke_label": "長球", "confidence": 0.9}])
    far = RV.annotate([{"frame_num": 0, "match_id": "M", "stroke_label": "切球",
                        "confidence": 0.9},
                       {"frame_num": int(gap * fps) + 60, "match_id": "M",
                        "stroke_label": "長球", "confidence": 0.9}])
    assert RV.group_rallies(near, fps=fps)["rally_count"] == 1
    assert RV.group_rallies(far, fps=fps)["rally_count"] == 2


@check("test_24_gap_grouping_never_spans_two_matches")
def _t24():
    """A frame number is only comparable inside one video."""
    records = RV.annotate([
        {"frame_num": 10, "match_id": "A", "stroke_label": "切球", "confidence": 0.9},
        {"frame_num": 11, "match_id": "B", "stroke_label": "長球", "confidence": 0.9}])
    assert RV.group_rallies(records, fps=30.0)["rally_count"] == 2


@check("test_25_rally_boundaries_are_never_claimed_as_validated")
def _t25():
    """No rally ground truth exists in this repository, under either basis."""
    _raw, records = _records()
    grouped = RV.group_rallies(records)
    assert grouped["validation"] == RV.NOT_VALIDATED
    assert all(r["validation"] == RV.NOT_VALIDATED for r in grouped["rallies"])
    assert "NOT_MEASURED" in grouped["validation_note"]


@check("test_26_rally_analytics_are_internally_consistent")
def _t26():
    _raw, records = _records()
    grouped = RV.group_rallies(records)
    analytics = RV.rally_analytics(grouped)
    total = sum(r["stroke_count"] for r in grouped["rallies"])
    assert total == len(records), (total, len(records))
    assert analytics["total_rallies"] == grouped["rally_count"] > 0
    assert analytics["longest_rally"]["stroke_count"] >= \
        analytics["shortest_rally"]["stroke_count"]
    assert abs(analytics["average_rally_length"]
               - total / grouped["rally_count"]) < 0.01


# ------------------------------------------------------------------ analytics
@check("test_27_stroke_analytics_counts_match_the_records")
def _t27():
    _raw, records = _records()
    analytics = RV.stroke_analytics(records)
    assert analytics["total_records"] == len(records)
    assert sum(analytics["stroke_distribution"].values()) == \
        analytics["total_strokes_classified"]
    assert analytics["research_only"] is True


@check("test_28_no_tactical_grouping_is_invented")
def _t28():
    """
    This project has never approved a stroke-to-intent mapping. An attacking/defensive
    split here would put an unapproved taxonomy into an analyst report.
    """
    _raw, records = _records()
    analytics = RV.stroke_analytics(records)
    assert analytics["tactical_grouping"] is None
    assert analytics["tactical_grouping_note"]


@check("test_29_an_unrepresentable_serve_is_never_counted_as_a_classified_stroke")
def _t29():
    records = RV.annotate([
        _synthetic(None, is_serve=True, stroke_label=SC.UNREPRESENTABLE_SERVE,
                   warning=SC.WARN_SERVE),
        _synthetic(0.9)])
    analytics = RV.stroke_analytics(records)
    assert analytics["total_strokes_classified"] == 1
    assert analytics["unsupported_serves"] == 1
    assert SC.UNREPRESENTABLE_SERVE not in analytics["stroke_distribution"]


# ------------------------------------------------------------------ quality
@check("test_30_data_quality_reports_codes_with_the_records_they_affect")
def _t30():
    records = RV.annotate([
        _synthetic(0.9, warning=SC.WARN_OUT_OF_DOMAIN),
        _synthetic(0.9, player_id=None)])
    quality = RV.data_quality(records)
    assert quality["metrics"][SC.WARN_OUT_OF_DOMAIN] == 1
    assert quality["metrics"]["MISSING_PLAYER_ID"] == 1
    assert quality["affected_record_indices"][SC.WARN_OUT_OF_DOMAIN] == [0]


@check("test_31_a_clean_record_set_reports_zero_not_a_missing_key")
def _t31():
    """Driven both ways: the codes must be present and zero, not absent."""
    quality = RV.data_quality(RV.annotate([_synthetic(0.9)]))
    for code in RV.QUALITY_CODES:
        assert code in quality["metrics"], f"{code} vanished on a clean set"
    assert quality["metrics"][SC.WARN_OUT_OF_DOMAIN] == 0
    assert quality["records_with_any_warning"] == 0


@check("test_32_processing_completion_is_not_treated_as_validity")
def _t32():
    _raw, records = _records()
    quality = RV.data_quality(records)
    assert quality["total_records"] == len(records)
    assert "not valid merely because processing finished" in quality["rule"]


# ------------------------------------------------------------------ export / audit
@check("test_33_the_analyst_report_carries_the_mandated_disclaimer")
def _t33():
    _raw, records = _records()
    report = RV.analyst_report(records, RV.group_rallies(records), SC.model_status(),
                               "s", "v.mp4", [])
    disclaimer = report["disclaimer"]
    for phrase in ("research analysis only", "not production-ready",
                   "Serve contact-position annotations are unavailable"):
        assert phrase in disclaimer, phrase
    assert report["model_status"]["research_status"] == "RESEARCH_ONLY"
    assert report["model_status"]["production_ready"] is False


@check("test_34_the_report_describes_the_full_record_set_not_a_filtered_view")
def _t34():
    _raw, records = _records()
    report = RV.analyst_report(records, RV.group_rallies(records), SC.model_status(),
                               "s")
    assert report["stroke_summary"]["total_records"] == len(records)
    filtered = RV.filter_records(records, [RV.HIGH])
    assert len(filtered) < len(records)
    assert report["stroke_summary"]["total_records"] != len(filtered)


@check("test_35_no_artefact_carries_a_key_the_rally_corpus_scanner_reads")
def _t35():
    """
    `scan_for_rally_labels` walks this repository and treats a quoted rally key in any
    .json/.csv as candidate PROJECT rally ground truth, which breaks two other test
    modules. Derived references are `source_rally_key` and `rally_ref`.
    """
    _raw, records = _records()
    grouped = RV.group_rallies(records)
    tmp = tempfile.mkdtemp()
    try:
        blob = json.dumps(RV.analyst_report(records, grouped, SC.model_status(), "s"),
                          ensure_ascii=False, default=str)
        correction = RV.build_correction(records[0], corrected_by="R",
                                         corrected_label=RV.approved_labels()[0],
                                         valid_labels=RV.approved_labels())
        # A list, not a dict: both writers return {"json", "csv"}, and merging them
        # into one dict silently drops the predictions file - which would make this
        # test pass by measuring fewer artefacts than it names.
        paths = list(RV.write_predictions(records, "s", tmp).values())
        paths += list(RV.append_corrections([correction], "s", tmp).values())
        paths.append(RV.write_audit(
            RV.audit_record("s", None, records, SC.model_status(), RV._now()), tmp))
        assert len(paths) == 5, paths
        for path in paths:
            blob += io.open(path, encoding="utf-8").read()
        hits = [key for key in BANNED_KEYS if f'"{key}"' in blob]
        assert not hits, hits
        assert '"source_rally_key"' in blob, "the safe key is absent; nothing measured"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@check("test_36_no_dashboard_module_calls_anything_that_promotes_the_model")
def _t36():
    """
    An AST call-site check, not a substring ban. These modules' docstrings state that
    promotion is impossible here, and a substring ban on "promote" would match the very
    sentence refusing it - the self-reference trap this repository has hit before.
    """
    banned = {"record_strategy", "approve", "promote", "set_production_ready",
              "mark_production_ready"}
    for relative in ("streamlit_app/services/stroke_review_service.py",
                     "streamlit_app/dashboard/views/stroke_analyst.py"):
        tree = ast.parse(io.open(os.path.join(HERE, relative),
                                 encoding="utf-8").read())
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                name = (func.attr if isinstance(func, ast.Attribute)
                        else getattr(func, "id", None))
                assert name not in banned, (relative, name, node.lineno)


@check("test_37_the_audit_entry_does_not_contradict_itself")
def _t37():
    """
    A low-confidence prediction IS a prediction. Counting it as rejected while also
    counting it as successful would produce an audit that disagrees with itself.
    """
    _raw, records = _records()
    entry = RV.audit_record("s", "v.mp4", records, SC.model_status(), RV._now())
    assert entry["successful_predictions"] + entry["unsupported_serves"] \
        <= entry["classification_attempts"]
    assert entry["rejected_predictions"] + entry["successful_predictions"] \
        + entry["unsupported_serves"] <= entry["classification_attempts"], (
            entry["rejected_predictions"], entry["successful_predictions"],
            entry["unsupported_serves"], entry["classification_attempts"])
    assert entry["low_confidence_predictions"] >= 0
    assert entry["production_ready"] is False


@check("test_38_audit_entries_are_appended_and_stored_apart_from_predictions")
def _t38():
    _raw, records = _records(300)
    tmp = tempfile.mkdtemp()
    try:
        status = SC.model_status()
        RV.write_audit(RV.audit_record("s", None, records, status, RV._now()), tmp)
        path = RV.write_audit(RV.audit_record("s", None, records, status, RV._now()),
                              tmp)
        entries = json.load(io.open(path, encoding="utf-8"))["entries"]
        assert len(entries) == 2, entries
        assert "prediction" not in os.path.basename(path)
        assert RV.AUDIT_DIR != RV.PREDICTIONS_DIR != RV.ANNOTATIONS_DIR
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ------------------------------------------------------------------ comparison
@check("test_39_b10_and_b5_are_reported_separately_and_b5_stays_provisional")
def _t39():
    view = RV.comparison_view()
    assert view["available"], view.get("reason")
    assert view["official"]["strategy"] == "OPTION_B_10_FEATURE"
    assert view["comparison"]["strategy"] == "OPTION_B_5_FEATURE"
    assert view["comparison"]["status"] == "PROVISIONAL_COMPARISON"
    assert view["official"]["status"] == "APPROVED_OFFICIAL"
    assert view["promotion"]["b5_promoted"] is False
    assert view["promotion"]["official_strategy_unchanged"] is True


@check("test_40_no_blended_metric_exists_anywhere_in_the_comparison_view")
def _t40():
    """
    The two runs used different test populations. Any single combined number would be
    the one output this comparison was scoped never to produce.
    """
    view = RV.comparison_view()
    official = view["official"]["metrics"]
    comparison = view["comparison"]["metrics_as_run"]
    assert official and comparison
    assert official is not comparison
    assert official["macro_f1"] != comparison["macro_f1"]
    # No scan for the words "combined" or "blended": this view's own text says the two
    # runs are never combined, and a substring ban would match the sentence refusing
    # the thing it bans. Assert the structure instead.
    assert set(official) & set(comparison) == set(official) == set(comparison)
    for metric in ("accuracy", "macro_f1", "weighted_f1", "balanced_accuracy"):
        assert official[metric] != comparison[metric], (
            f"{metric} is identical across two runs evaluated on different "
            f"populations, which is what a blended figure would look like")
    # A bool is an int in Python, so `available: True` would count as a scalar metric.
    top = {k: v for k, v in view.items()
           if isinstance(v, (int, float)) and not isinstance(v, bool)}
    assert not top, ("a scalar metric sits outside the per-run blocks, where it could "
                     "only describe both runs at once", top)
    assert official["samples"] != comparison["samples"], (
        "the two populations were reported as identical")


@check("test_41_the_comparison_view_reads_the_report_and_does_not_recompute_it")
def _t41():
    path = os.path.join(HERE, "reports", "step9_b5_vs_b10_comparison.json")
    stored = json.load(io.open(path, encoding="utf-8"))
    view = RV.comparison_view()
    assert view["final_status"] == stored["final_status"]
    assert view["official"]["metrics"] == stored["headline_metrics"]["B10"]
    assert view["comparison"]["metrics_as_run"] == stored["headline_metrics"]["B5_as_run"]


# ------------------------------------------------------------------ overlay/timeline
@check("test_42_no_overlay_label_is_drawn_for_an_unsupported_serve")
def _t42():
    serve = _synthetic(None, is_serve=True, stroke_label=SC.UNREPRESENTABLE_SERVE,
                       warning=SC.WARN_SERVE, frame_num=100)
    stroke = _synthetic(0.9, frame_num=100)
    plan = RV.overlay_plan(RV.annotate([serve, stroke]), 100)
    assert len(plan) == 1, plan
    assert SC.UNREPRESENTABLE_SERVE not in json.dumps(plan, ensure_ascii=False)
    assert plan[0]["record_index"] == 1


@check("test_43_the_overlay_colours_a_label_by_its_confidence_band")
def _t43():
    high = RV.overlay_plan(RV.annotate([_synthetic(0.99)]), 100)[0]
    low = RV.overlay_plan(RV.annotate([_synthetic(0.05)]), 100)[0]
    assert high["confidence_category"] == RV.HIGH
    assert low["confidence_category"] == RV.REVIEW_REQUIRED
    assert high["colour"] != low["colour"]


@check("test_44_the_overlay_draws_only_the_requested_frame")
def _t44():
    records = RV.annotate([_synthetic(0.9, frame_num=100),
                           _synthetic(0.9, frame_num=400)])
    assert len(RV.overlay_plan(records, 100)) == 1
    assert len(RV.overlay_plan(records, 400)) == 1
    assert len(RV.overlay_plan(records, 250)) == 0
    assert len(RV.overlay_plan(records, 250, window=200)) == 2


@check("test_45_timeline_rows_are_ordered_by_frame_and_carry_a_timestamp")
def _t45():
    _raw, records = _records()
    rows = RV.timeline_rows(records, fps=30.0)
    assert len(rows) == len(records)
    frames = [r["frame_num"] for r in rows]
    assert frames == sorted(frames), "the timeline is not in time order"
    assert all(r["timestamp"] is not None for r in rows)
    assert abs(rows[0]["timestamp"] - rows[0]["frame_num"] / 30.0) < 1e-6


# ------------------------------------------------------------------ governance
@check("test_46_the_page_preserves_the_research_only_status")
def _t46():
    state = release.evaluate()
    assert state["research_status"] == "RESEARCH_ONLY"
    assert state["shippability"] == "DO_NOT_SHIP"
    assert state["production_ready"] is False


@check("test_47_the_context_join_refuses_a_length_mismatch")
def _t47():
    """
    A silent positional mismatch would attach one stroke's rally to another stroke's
    prediction - worse than failing.
    """
    try:
        RV.carry_context([{"a": 1}], [{"b": 1}, {"b": 2}])
        raise AssertionError("a mismatched positional join was accepted")
    except RV.ReviewError:
        pass
    joined = RV.carry_context([{"a": 1}], [{"match_id": "M"}])
    assert joined[0]["match_id"] == "M" and joined[0]["a"] == 1


@check("test_48_the_dashboard_registries_still_agree")
def _t48():
    from streamlit_app.dashboard import app
    from streamlit_app.dashboard.components import navigation
    keys = [section["key"] for section in navigation.SECTIONS]
    assert set(app.VIEWS) == set(keys), set(app.VIEWS).symmetric_difference(keys)
    assert "stroke_analyst" in app.VIEWS
    assert callable(app.VIEWS["stroke_analyst"])
    assert len(keys) == len(set(keys)), "a navigation key is duplicated"


@check("test_49_the_official_b10_run_is_untouched_by_this_feature")
def _t49():
    """Nothing on this page retrains, overwrites or moves the approved artifacts."""
    summary = json.load(io.open(os.path.join(OFFICIAL_RUN, "baseline",
                                             "final_summary.json"), encoding="utf-8"))
    assert summary["approved_feature_strategy"] == "OPTION_B_10_FEATURE"
    assert summary["selected_model"] == "random_forest"
    assert round(float(summary["test"]["macro_f1"]), 4) == 0.4229, summary["test"]


@check("test_50_service_outputs_are_written_under_outputs_not_into_artifacts")
def _t50():
    """A review artefact must never land inside an approved run directory."""
    for directory in (RV.PREDICTIONS_DIR, RV.ANNOTATIONS_DIR, RV.AUDIT_DIR):
        assert os.path.normpath(directory).startswith(
            os.path.normpath(os.path.join(HERE, "outputs"))), directory
        assert "artifacts" not in os.path.normpath(directory).split(os.sep)


@check("test_51_draw_overlay_renders_without_mutating_the_caller_frame")
def _t51():
    """
    `overlay_plan` is pure, but the drawing path is what a video pipeline would call.
    A renderer that drew onto the caller's frame would corrupt the source video buffer.
    """
    import numpy as np
    frame = np.zeros((240, 480, 3), dtype=np.uint8)
    records = RV.annotate([
        _synthetic(0.95, frame_num=100),
        _synthetic(None, is_serve=True, frame_num=100,
                   stroke_label=SC.UNREPRESENTABLE_SERVE, warning=SC.WARN_SERVE)])
    canvas = RV.draw_overlay(frame, records, 100)
    assert (frame == 0).all(), "draw_overlay wrote into the caller's frame"
    assert (canvas > 0).any(), "nothing was drawn at all"
    assert canvas.shape == frame.shape
    # the serve contributes no label, so a frame holding only a serve stays blank
    serve_only = RV.draw_overlay(frame, [records[1]], 100)
    assert (serve_only == 0).all(), "a label was drawn for an unsupported serve"


@check("test_52_output_directories_are_the_three_the_brief_names_and_stay_separate")
def _t52():
    outputs = os.path.normpath(os.path.join(HERE, "outputs"))
    assert os.path.normpath(RV.PREDICTIONS_DIR) == os.path.join(outputs, "predictions")
    assert os.path.normpath(RV.ANNOTATIONS_DIR) == os.path.join(outputs, "annotations")
    assert os.path.normpath(RV.AUDIT_DIR) == os.path.join(outputs, "audit")
    assert len({RV.PREDICTIONS_DIR, RV.ANNOTATIONS_DIR, RV.AUDIT_DIR}) == 3


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    print("NOTE: this runner has no skip state; a skipped count cannot be measured.")
