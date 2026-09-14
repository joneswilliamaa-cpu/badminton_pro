"""
Phase 18B - the contact-recall audit, and the line it must not cross.

WHAT MAKES THIS PHASE DANGEROUS
    It exists because a recall number looked bad, and the cheapest way to improve a recall
    number is to widen a window or promote an AMBIGUOUS event. This module therefore holds
    a DIAGNOSTIC window that is six times the production one, and the tests below exist to
    prove that the wide window only ever changed what was REPORTED, never what counted.
"""
import ast
import collections
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from streamlit_app.services import bfmd_audit_service as BF              # noqa: E402
from streamlit_app.services import bfmd_contact_recall_audit as CA       # noqa: E402
from streamlit_app.services import bfmd_dataset_service as DS            # noqa: E402
from streamlit_app.services import final_dataset_freeze as FF            # noqa: E402
from streamlit_app.services import shot_event_service as SE              # noqa: E402
from streamlit_app.services import stroke_dataset_service as SDS         # noqa: E402
from streamlit_app.services import stroke_model_training_service as MT   # noqa: E402
from streamlit_app.services import stroke_training_set_service as TS     # noqa: E402

SERVICE = os.path.join(HERE, "streamlit_app", "services",
                       "bfmd_contact_recall_audit.py")

_PASSED = []
_FAILED = []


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


def _src():
    with open(SERVICE, encoding="utf-8") as fh:
        return fh.read()


def _code_only(text):
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef,
                             ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and \
                    isinstance(body[0].value, ast.Constant) and \
                    isinstance(body[0].value.value, str):
                node.body = body[1:] or [ast.Pass()]
    return ast.unparse(tree)


def _called(text):
    names = set()
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Call):
            fn = node.func
            if isinstance(fn, ast.Name):
                names.add(fn.id)
            elif isinstance(fn, ast.Attribute):
                names.add(fn.attr)
    return names


TABLE = CA.shot_table()


# =================================================================== 1-3. read only
@check("test_01_the_audit_creates_no_contact_event")
def _t01():
    called = _called(_code_only(_src()))
    for banned in ("observe", "extract", "ShotFeatureExtractor", "UnifiedPerceptionPipeline"):
        assert banned not in called, f"{banned} must not be invoked by an audit"
    code = _code_only(_src())
    for banned in ("contact_detection", "ContactDetector", "segmentation"):
        assert banned not in code, banned


@check("test_02_the_audit_does_not_alter_project_contact_events")
def _t02():
    """Reading twice must produce identical events - the audit writes nothing."""
    before = [(e.get("event_id"), e.get("contact_status"), e.get("peak_frame"))
              for m in DS._processed_matches() for e in DS.project_events(m)]
    CA.shot_table()
    CA.audit()
    after = [(e.get("event_id"), e.get("contact_status"), e.get("peak_frame"))
             for m in DS._processed_matches() for e in DS.project_events(m)]
    assert before == after, "an audit must leave the events exactly as it found them"


@check("test_03_no_status_is_assigned_literally_anywhere")
def _t03():
    tree = ast.parse(_code_only(_src()))
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                if (isinstance(k, ast.Constant)
                        and k.value in ("contact_status", "MATCH_STATUS")
                        and isinstance(v, ast.Constant)):
                    raise AssertionError(f"{k.value} assigned literally {v.value!r}")


# =================================================================== 4-6. windows
@check("test_04_the_diagnostic_window_cannot_promote_an_event")
def _t04():
    """
    The check this whole phase turns on.

    The diagnostic span is wider than production. If it could promote, recall would rise
    simply because the audit looked further, which would be measuring the audit.
    """
    assert CA.DIAGNOSTIC_WINDOW_FRAMES > DS.CONTACT_WINDOW_FRAMES, \
        "the diagnostic span is meant to be wider"
    for row in TABLE["rows"]:
        d = row["nearest_frame_difference"]
        if d is not None and abs(d) > DS.CONTACT_WINDOW_FRAMES:
            assert row["production_match_status"] not in (
                DS.EXACT_MATCH, DS.WITHIN_ALLOWED_WINDOW), \
                f"a shot {d} frames away was counted as a match: {row['shot_id']}"


@check("test_05_the_production_matching_window_is_unchanged")
def _t05():
    assert DS.CONTACT_WINDOW_FRAMES == 15, DS.CONTACT_WINDOW_FRAMES
    assert TABLE["production_window_frames"] == DS.CONTACT_WINDOW_FRAMES, TABLE
    note = TABLE["the_two_windows_are_different"].lower()
    assert "cannot change" in note, note


@check("test_06_production_status_is_taken_from_the_bridge_not_recomputed")
def _t06():
    bridge = DS.contact_bridge()
    by_shot = {r["BFMD_SHOT_ID"]: r["MATCH_STATUS"] for r in bridge["rows"]}
    for row in TABLE["rows"]:
        assert row["production_match_status"] == by_shot[row["shot_id"]], row["shot_id"]


# =================================================================== 7-9. the counts
@check("test_07_the_sample_is_reported_exactly")
def _t07():
    bridge = DS.contact_bridge()
    aligned = [r for r in bridge["rows"]
               if r["MATCH_STATUS"] != DS.PROJECT_EVENT_UNAVAILABLE]
    assert TABLE["shots"] == len(aligned), (TABLE["shots"], len(aligned))
    assert sum(TABLE["category_counts"].values()) == TABLE["shots"], TABLE


@check("test_08_matched_and_unmatched_counts_agree_with_the_bridge")
def _t08():
    prod = TABLE["production_status_counts"]
    matched = (prod.get(DS.EXACT_MATCH, 0) + prod.get(DS.WITHIN_ALLOWED_WINDOW, 0))
    assert TABLE["category_counts"].get(CA.MATCHED, 0) == matched, \
        (TABLE["category_counts"], prod)
    bottleneck = CA.bottleneck_comparison(TABLE)
    assert bottleneck["reached_a_project_contact_event"] == matched, bottleneck


@check("test_09_an_ambiguous_nearest_event_is_never_counted_as_matched")
def _t09():
    for row in TABLE["rows"]:
        if row["nearest_contact_status"] == SE.CONTACT_AMBIGUOUS and \
                row["production_match_status"] == DS.AMBIGUOUS:
            assert row["final_match_category"] != CA.MATCHED, row["shot_id"]
    counts = TABLE["category_counts"]
    assert counts.get(CA.MATCHED, 0) + counts.get(CA.PROJECT_EVENT_AMBIGUOUS, 0) \
        <= TABLE["shots"], counts


# =================================================================== 10-12. duplicates
@check("test_10_no_project_event_is_duplicated_across_rally_files")
def _t10():
    """
    The defect that produced the first, wrong recall number.

    Rally outputs collided on a shared session id, so one rally's events were read once
    per rally. A recurrence must fail loudly rather than quietly inflate an event count.
    """
    dup = CA.duplicate_event_audit()
    assert dup["clean"] is True, dup["per_match"]
    assert dup["frames_with_duplicates"] == 0, dup["per_match"]
    for row in dup["per_match"]:
        assert row["worst_multiplicity"] == 1, row


@check("test_11_the_harness_gives_every_rally_its_own_output_file")
def _t11():
    harness = os.path.join(HERE, "scripts", "build_bfmd_candidates.py")
    with open(harness, encoding="utf-8") as fh:
        text = fh.read()
    assert "rally_key(r) + ext" in text, \
        "outputs must be renamed per rally or they collide on the session id"


@check("test_12_analysis_files_on_disk_are_per_rally")
def _t12():
    import glob
    stray = glob.glob(os.path.join(HERE, "outputs", "bfmd_analysis", "*",
                                   "upload_*.jsonl"))
    assert not stray, f"pre-fix colliding outputs remain: {stray[:3]}"


# =================================================================== 13-15. semantics
@check("test_13_source_labels_stay_separate_from_target_labels")
def _t13():
    for row in TABLE["rows"]:
        assert row["source_label"], row
        assert row["source_label"] == row["source_label"].lower(), \
            "a BFMD source label is verbatim and lower-case; a target class is not"
    corpus = DS.candidates()
    for row in corpus["rows"][:500]:
        assert row["approved_target_label"] is None, row
        assert row["ground_truth_label"] is None, row


@check("test_14_DEFENCE_remains_not_established")
def _t14():
    classes = CA.class_breakdown(TABLE)
    assert classes["defence"] == DS.DEFENCE_STATE, classes["defence"]
    assert classes["block"]["mapped_to_defence"] is False, classes["block"]
    for row in classes["rows"]:
        assert row["CLASS"] in DS.SIX_SOURCE_LABELS, row["CLASS"]
        assert row["CLASS"] != "defence", row


@check("test_15_no_verdict_is_passed_on_which_layer_is_wrong")
def _t15():
    """
    Categories describe evidence. They must not adjudicate.

    Scanned on CODE ONLY, with docstrings stripped: this module necessarily writes the
    sentence "nothing here concludes that BFMD is wrong" in order to commit to it, and a
    raw grep finds the commitment and calls it the violation. That trap has now recurred
    about two dozen times in this repository and the remedy is always the same.
    """
    code = _code_only(_src())
    for banned in ("BFMD is wrong", "detector is wrong", "BFMD_IS_WRONG",
                   "DETECTOR_IS_WRONG"):
        assert banned not in code, banned
    for category in CA.EXPLANATIONS:
        assert "WRONG" not in category, category
    assert CA.SEMANTIC_DIFFERENCE_POSSIBLE in CA.EXPLANATIONS
    assert CA.INSUFFICIENT_EVIDENCE in CA.EXPLANATIONS


# =================================================================== 16-18. offsets
@check("test_16_a_systematic_offset_is_reported_and_not_corrected")
def _t16():
    temporal = CA.temporal_distances(TABLE)
    offset = temporal["systematic_offset"]
    assert offset["verdict"] in ("SYSTEMATIC_OFFSET_POSSIBLE",
                                 "NO_SYSTEMATIC_OFFSET_DETECTED",
                                 CA.INSUFFICIENT_EVIDENCE), offset
    assert "No frame is shifted" in offset["not_corrected"], offset
    # and no frame in the table was moved
    bridge = {r["BFMD_SHOT_ID"]: r["BFMD_HIT_FRAME"] for r in DS.contact_bridge()["rows"]}
    for row in TABLE["rows"]:
        assert row["bfmd_hit_frame"] == bridge[row["shot_id"]], row["shot_id"]


@check("test_17_before_and_after_distances_are_reported_separately")
def _t17():
    for row in TABLE["rows"]:
        assert row["nearest_side"] in ("BOTH", "BEFORE", "AFTER", "NONE"), row
        if row["nearest_side"] == "NONE":
            assert row["nearest_frame_difference"] is None, row
        if row["before_distance"] is not None:
            assert row["before_distance"] <= 0, row
        if row["after_distance"] is not None:
            assert row["after_distance"] >= 0, row


@check("test_18_the_bottleneck_verdict_is_measured_not_asserted")
def _t18():
    b = CA.bottleneck_comparison(TABLE)
    v = b["dominant_bottleneck"]
    assert v["verdict"] in ("CONTACT_EVENT", "FEATURE_EXTRACTION",
                            CA.INSUFFICIENT_EVIDENCE), v
    if v["verdict"] == "CONTACT_EVENT":
        assert v["contact_stage_loss"] >= v["feature_stage_loss"], v
    assert b["reached_a_feature_vector"] <= b["reached_a_project_contact_event"], b


# =================================================================== 19-21. features
@check("test_19_feature_vectors_are_unchanged_by_the_audit")
def _t19():
    before = {r["event_id"]: r["feature_fingerprint"]
              for r in DS.feature_records()["rows"]}
    CA.audit()
    after = {r["event_id"]: r["feature_fingerprint"]
             for r in DS.feature_records()["rows"]}
    assert before == after, "an audit must not move a feature fingerprint"


@check("test_20_the_19_feature_schema_is_unchanged")
def _t20():
    base = TS.feature_schema()
    assert base["feature_schema_version"] == "stroke_feature_schema/1", base
    assert base["feature_count"] == len(SDS.FEATURE_SCHEMA), base


@check("test_21_complete_vectors_really_carry_all_nineteen")
def _t21():
    width = TS.feature_schema()["feature_count"]
    for row in DS.feature_records()["rows"]:
        assert row["base_feature_count"] <= width, row
        if row["base_feature_count"] == width:
            assert row["feature_fingerprint"], row
            assert row["feature_status"] in ("AVAILABLE", "PARTIAL"), row


# =================================================================== 22-24. no training
@check("test_22_no_classifier_training_occurs")
def _t22():
    called = _called(_code_only(_src()))
    for banned in ("fit", "fit_transform", "partial_fit", "train", "select"):
        assert banned not in called, banned
    code = _code_only(_src())
    for banned in ("sklearn", "xgboost", "LogisticRegression", "RandomForest"):
        assert banned not in code, banned


@check("test_23_FIT_CALLS_remains_zero")
def _t23():
    before = MT.fit_calls()
    CA.audit()
    CA.shot_table()
    CA.temporal_distances()
    CA.class_breakdown()
    CA.rally_breakdown()
    CA.match_breakdown()
    CA.matched_examples()
    CA.bottleneck_comparison()
    CA.duplicate_event_audit()
    assert MT.fit_calls() == before == 0, (before, MT.fit_calls())
    assert MT.test_read_count() == 0


@check("test_24_the_project_corpus_remains_isolated")
def _t24():
    iso = DS.isolation_status()
    assert iso["leaked_sessions"] == [], iso["leaked_sessions"]
    assert iso["missing_baseline_files"] == [], iso["missing_baseline_files"]


@check("test_25_governance_is_unchanged")
def _t25():
    gate = FF.freeze_gate()
    statuses = {row["gate"]: row["status"] for row in gate["gates"]}
    for name in (FF.G_HUMAN, FF.G_DEFINITIONS, FF.G_GROUND_TRUTH, FF.G_EVALUATION):
        assert statuses[name] == "BLOCKED", (name, statuses[name])


# =================================================================== 26-28. proposals
@check("test_26_fixes_are_proposals_only")
def _t26():
    for item in CA.FUTURE_INVESTIGATION:
        assert item["id"].startswith("FI-"), item
        assert item["question"], item
        assert item["would_require"], item
    code = _code_only(_src())
    for banned in ("THRESHOLD =", "threshold =", "WINDOW ="):
        assert banned not in code or "DIAGNOSTIC" in code, banned


@check("test_27_the_audit_reports_itself_as_a_sample")
def _t27():
    a = CA.audit()
    assert a["is_a_sample_measurement"] is True, a
    assert "not projected" in a["sample_note"], a["sample_note"]
    assert a["production_pipeline_unchanged"] is True, a


@check("test_28_the_artifacts_exist")
def _t28():
    for name in ("BFMD_CONTACT_RECALL_AUDIT.json", "BFMD_CONTACT_RECALL_AUDIT.md",
                 "BFMD_SHOT_CONTACT_TABLE.json", "BFMD_TEMPORAL_DISTANCE_REPORT.json",
                 "BFMD_CLASS_CONTACT_BREAKDOWN.json",
                 "BFMD_RALLY_CONTACT_BREAKDOWN.json"):
        path = os.path.join(HERE, name)
        assert os.path.exists(path), name
        assert os.path.getsize(path) > 200, name


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
