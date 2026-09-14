"""
Phase 18 - the BFMD-derived project candidate corpus, and what must stay true about it.

THE DIFFERENCE THIS PHASE INTRODUCED
    Earlier phases measured BFMD from the outside. This one runs the project's own
    pipeline over BFMD video, so for the first time there are PROJECT measurements of
    external footage. That makes two new ways to go wrong: the project's own corpus can
    be contaminated, and an external annotation can be mistaken for a project result.
    Most of what follows guards those two.
"""
import ast
import collections
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.eval import rally_corpus as RC                                  # noqa: E402
from streamlit_app.services import bfmd_audit_service as BF              # noqa: E402
from streamlit_app.services import bfmd_bridge_service as BR             # noqa: E402
from streamlit_app.services import bfmd_dataset_service as DS            # noqa: E402
from streamlit_app.services import final_dataset_freeze as FF            # noqa: E402
from streamlit_app.services import player_display_service as PDS         # noqa: E402
from streamlit_app.services import pose_feature_service as PF            # noqa: E402
from streamlit_app.services import shot_event_service as SE              # noqa: E402
from streamlit_app.services import stroke_dataset_service as SDS         # noqa: E402
from streamlit_app.services import stroke_model_training_service as MT   # noqa: E402
from streamlit_app.services import stroke_training_set_service as TS     # noqa: E402

SERVICE = os.path.join(HERE, "streamlit_app", "services", "bfmd_dataset_service.py")
HARNESS = os.path.join(HERE, "scripts", "build_bfmd_candidates.py")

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


def _src(path):
    with open(path, encoding="utf-8") as fh:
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


# =================================================================== 1-3. config
@check("test_01_production_runtime_config_is_enabled")
def _t01():
    cfg = BR.feature_experiment()["configuration"]
    assert cfg["authoritative"] == "PRODUCTION_RUNTIME_CONFIG", cfg
    runtime = cfg["production_runtime_config"]
    assert runtime["enabled"] is True, runtime
    assert runtime["pre_window_seconds"] == 0.25, runtime
    assert runtime["min_temporal_coverage"] == 0.5, runtime


@check("test_02_the_probe_reads_build_production_config")
def _t02():
    text = _src(os.path.join(HERE, "scripts", "probe_bfmd_features.py"))
    assert "build_production_config" in text, text[:200]


@check("test_03_no_artefact_claims_the_feature_layer_is_disabled")
def _t03():
    banned = ("shipped config gap", "shipped_config_would_produce_nothing",
              "produces no features for ANY event")
    for name in ("BFMD_PROJECT_ALIGNMENT_REPORT.md",
                 "BFMD_PROJECT_FEATURE_COMPATIBILITY.json",
                 "BFMD_DATASET_STATUS.md", "PHASE18_STATUS.txt"):
        path = os.path.join(HERE, name)
        if not os.path.exists(path):
            continue
        text = _src(path)
        for phrase in banned:
            assert phrase not in text, (name, phrase)


@check("test_04_the_observed_span_is_not_called_a_configured_window")
def _t04():
    note = BR.feature_experiment()["configuration"][
        "an_observed_window_is_not_a_configured_one"].lower()
    assert "observed" in note and "0.25" in note, note


# =================================================================== 4-6. isolation
@check("test_05_bfmd_output_is_isolated_from_the_project_corpus")
def _t05():
    iso = DS.isolation_status()
    assert iso["leaked_sessions"] == [], iso["leaked_sessions"]
    assert iso["missing_baseline_files"] == [], iso["missing_baseline_files"]
    assert iso["isolated"] is True, iso


@check("test_06_the_project_corpus_file_count_is_unchanged")
def _t06():
    iso = DS.isolation_status()
    assert iso["project_file_count_unchanged"] is True, iso
    assert iso["baseline_file_count"] == 20, iso["baseline_file_count"]


@check("test_07_the_harness_verifies_isolation_on_every_rally")
def _t07():
    """Checking once at the end of a 29-hour run is checking too late."""
    text = _src(HARNESS)
    assert "corpus_listing()" in text, "the harness must compare the corpus listing"
    assert "not restored after" in text, \
        "a mismatch must raise, not be logged and continued"


# =================================================================== 7-9. contacts
@check("test_08_contact_events_come_from_the_project_detector")
def _t08():
    code = _code_only(_src(SERVICE))
    assert "shot_events" in code, "events must come from shot_event_service"
    for banned in ("CONTACT_EVENT_CANDIDATE\" =", "contact_status\"] ="):
        assert banned not in code, banned


@check("test_09_a_bfmd_hit_is_never_stamped_as_a_project_contact_event")
def _t09():
    tree = ast.parse(_code_only(_src(SERVICE)))
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                if (isinstance(k, ast.Constant) and k.value == "contact_status"
                        and isinstance(v, ast.Constant)
                        and v.value == SE.CONTACT_CANDIDATE):
                    raise AssertionError("a contact status is being assigned literally")
    bridge = DS.contact_bridge()
    for row in bridge["rows"]:
        if row["MATCH_STATUS"] in (DS.EXACT_MATCH, DS.WITHIN_ALLOWED_WINDOW):
            assert row["CONTACT_STATUS"] == SE.CONTACT_CANDIDATE, row


@check("test_10_ambiguous_contacts_are_not_promoted")
def _t10():
    bridge = DS.contact_bridge()
    for row in bridge["rows"]:
        if row["CONTACT_STATUS"] == SE.CONTACT_AMBIGUOUS:
            assert row["MATCH_STATUS"] == DS.AMBIGUOUS, row
    assert "overrule" in bridge["ambiguous_is_not_promoted"].lower()


@check("test_11_frame_alignment_is_deterministic")
def _t11():
    a = json.dumps(DS.contact_bridge(), sort_keys=True, default=str)
    b = json.dumps(DS.contact_bridge(), sort_keys=True, default=str)
    assert a == b, "two calls must agree"


# =================================================================== 10-12. players
@check("test_12_the_central_player_resolver_is_canonical")
def _t12():
    p = BR.player_alignment()
    assert p["central_resolver"] == PDS.SERVICE_VERSION, p
    defined = {n.name for n in ast.walk(ast.parse(_src(SERVICE)))
               if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    for banned in ("resolve", "resolve_all", "display_map", "assign_name"):
        assert banned not in defined, banned


@check("test_13_source_labels_stay_separate_from_target_labels")
def _t13():
    corpus = DS.candidates()
    for row in corpus["rows"][:2000]:
        assert row["source_label"], row
        assert row["approved_target_label"] is None, row
        assert row["ground_truth_label"] is None, row
        assert row["classification_label"] is None, row
        assert row["mapping_status"] == BF.NOT_AUTHORISED, row


@check("test_14_BLOCK_never_becomes_DEFENCE")
def _t14():
    corpus = DS.candidates()
    assert corpus["defence"]["state"] == DS.DEFENCE_STATE, corpus["defence"]
    assert corpus["defence"]["count"] is None, corpus["defence"]
    retention = DS.per_class_retention()
    assert retention["block"]["mapped_to_defence"] is False, retention["block"]
    assert retention["defence"]["DEFENCE_SOURCE_COVERAGE"] == DS.DEFENCE_STATE
    for row in corpus["rows"][:3000]:
        assert row["source_label"] != "DEFENCE", row


# =================================================================== 13-15. features
@check("test_15_the_19_feature_schema_is_unchanged")
def _t15():
    base = TS.feature_schema()
    assert base["feature_schema_version"] == "stroke_feature_schema/1", base
    assert base["feature_count"] == len(SDS.FEATURE_SCHEMA), base
    for name in base["feature_names"]:
        assert not name.startswith("bfmd."), name


@check("test_16_features_come_from_the_projects_own_extractor")
def _t16():
    code = _code_only(_src(SERVICE))
    assert "feature_vector" in code, "features must be read via stroke_dataset_service"
    # no BFMD value may be written into a schema feature name
    for name in SDS.FEATURE_SCHEMA:
        assert f'"{name}"' not in code, f"{name} must not be assigned here"


@check("test_17_missing_values_are_not_converted_to_zero")
def _t17():
    features = DS.feature_records()
    assert "never present holding 0" in features["missing_is_never_zero"], \
        features["missing_is_never_zero"]
    for row in features["rows"]:
        assert row["base_feature_count"] <= TS.feature_schema()["feature_count"], row
    corpus = DS.candidates()
    for row in corpus["rows"][:2000]:
        if row["contact_match_status"] == DS.PROJECT_EVENT_UNAVAILABLE:
            assert row["feature_fingerprint"] is None, \
                "an unprocessed shot has no feature fingerprint, not an empty one"


@check("test_18_bfmd_pose_ordering_is_not_assumed")
def _t18():
    pose = BR.pose_schema_status()
    assert pose["POSE_SCHEMA_STATUS"] == BR.UNVERIFIED, pose
    assert pose["mapping_version"] is None, pose
    assert pose["no_permutation_was_guessed"] is True, pose


@check("test_19_bfmd_court_and_trajectory_values_are_not_copied")
def _t19():
    code = _code_only(_src(SERVICE))
    for banned in ("court_perframe", "corners", "TrackNet", "percent_box"):
        assert banned not in code, f"{banned} must not appear in the dataset service"
    traj = BR.trajectory_status()
    assert traj["canonical_implementation_unchanged"] is True, traj


# =================================================================== 16-19. records
@check("test_20_feature_fingerprints_are_deterministic")
def _t20():
    d = DS.determinism_check()
    assert d["deterministic"] is True, d["mismatches"][:5]
    assert d["DETERMINISM_FAILURE"] is False, d


@check("test_21_provenance_is_retained_on_every_record")
def _t21():
    corpus = DS.candidates()
    for row in corpus["rows"][:1000]:
        for field in ("source_dataset", "dataset_version", "source_match_id",
                      "source_shot_id", "source_hit_frame", "source_file",
                      "source_record_id", "source_fingerprint",
                      "provenance_fingerprint"):
            assert row.get(field) is not None, (field, row["source_shot_id"])
        assert row["source_dataset"] == "BFMD", row


@check("test_22_records_are_immutable_under_their_fingerprint")
def _t22():
    corpus = DS.candidates()
    v = DS.verify_immutability(corpus["rows"])
    assert v["immutable"] is True, v["mismatches"][:5]
    # a changed feature fingerprint MUST change the provenance fingerprint
    row = dict(corpus["rows"][0])
    before = row["provenance_fingerprint"]
    row["feature_fingerprint"] = "deadbeefdeadbeef"
    after = DS.verify_immutability([row])
    assert after["immutable"] is False, "a mutated vector must invalidate the record"
    assert before, before


@check("test_23_no_duplicate_records")
def _t23():
    corpus = DS.candidates()
    ids = [r["source_shot_id"] for r in corpus["rows"]]
    assert len(ids) == len(set(ids)), len(ids) - len(set(ids))
    fps = [r["source_fingerprint"] for r in corpus["rows"]]
    assert len(fps) == len(set(fps)), "source fingerprints must be unique"


# =================================================================== 20-22. checkpoints
@check("test_24_failed_rallies_are_not_counted_as_processed")
def _t24():
    audit = DS.checkpoint_audit()
    for m in audit["per_match"]:
        total = m["rallies_total"] or 0
        assert m[DS.VALID_PROCESSING_CHECKPOINT] <= total, m
    status = DS.match_status()
    for m in status["matches"]:
        assert m["rallies_processed"] + m["rallies_failed"] <= m["rallies_total"], m


@check("test_25_partial_matches_remain_partial")
def _t25():
    status = DS.match_status()
    for m in status["matches"]:
        if 0 < m["rallies_processed"] < m["rallies_total"]:
            assert m["processing_status"] == "PARTIAL", m
        if m["processing_status"] == "PROCESSED":
            assert m["rallies_processed"] == m["rallies_total"], m
            assert m["rallies_failed"] == 0, m
    # assert what the sentence SAYS, not a word lifted from the key's name
    rule = status["partial_is_never_promoted"].lower()
    assert "stays partial" in rule, rule
    assert "retained" in rule, rule


@check("test_26_infrastructure_failures_are_not_pipeline_measurements")
def _t26():
    audit = DS.checkpoint_audit()
    incident = audit["purged_incident"]
    assert incident["exit_code"] == DS.ENVIRONMENTAL_EXIT_CODE, incident
    assert incident["classification"] == "NON_MEASUREMENT", incident
    assert incident["excluded_from_pipeline_failure_statistics"] is True, incident
    failures = DS.failure_analysis()
    assert DS.ENVIRONMENTAL_EXIT_CODE not in [
        r["exit_code"] for r in failures["rows"]
        if r["failure_kind"] == DS.PIPELINE_FAILURE], \
        "an environmental exit code must never be a pipeline failure"


@check("test_27_a_bare_rally_index_appears_in_no_bfmd_artefact")
def _t27():
    audit = DS.checkpoint_audit()
    assert audit["no_bare_rally_index"] is True, \
        [m for m in audit["per_match"] if m["uses_bare_rally_index"]]
    code = _src(HARNESS)
    assert "bfmd_rally_number" in code, "the harness must use the renamed field"
    scan = RC.scan_for_rally_labels(HERE)
    classified = RC.classify_rally_candidates(scan)
    assert classified["project_rally_ground_truth_count"] == 0, \
        classified["project_rally_ground_truth"]


@check("test_28_bfmd_rally_annotations_stay_external_and_detected")
def _t28():
    scan = RC.scan_for_rally_labels(HERE)
    assert scan["candidate_count"] == 12, scan["candidate_count"]
    classified = RC.classify_rally_candidates(scan)
    assert classified["external_corpus_rally_annotation_count"] == 12, classified
    for path in RC.SELF_REFERENCE_PATHS:
        assert "BFMD" not in path.upper(), path


# =================================================================== 23-26. training
@check("test_29_no_classifier_training_occurs")
def _t29():
    called = _called(_code_only(_src(SERVICE)))
    for banned in ("fit", "fit_transform", "partial_fit", "train", "select",
                   "evaluate_test"):
        assert banned not in called, banned
    code = _code_only(_src(SERVICE))
    for banned in ("sklearn", "xgboost", "LogisticRegression", "RandomForest"):
        assert banned not in code, banned


@check("test_30_FIT_CALLS_remains_zero_across_every_entry_point")
def _t30():
    before = MT.fit_calls()
    DS.isolation_status()
    DS.corpus_manifest()
    DS.video_identity()
    DS.checkpoint_audit()
    DS.failure_analysis()
    DS.match_status()
    DS.contact_bridge()
    DS.feature_records()
    DS.candidates()
    DS.per_class_retention()
    DS.retention_funnel()
    DS.proposed_split()
    DS.class_balance()
    DS.governance()
    DS.determinism_check()
    assert MT.fit_calls() == before == 0, (before, MT.fit_calls())
    assert MT.test_read_count() == 0


@check("test_31_training_eligibility_is_independently_gated")
def _t31():
    corpus = DS.candidates()
    assert corpus["training_eligible"] == 0, corpus["training_eligible"]
    for row in corpus["rows"][:2000]:
        assert row["training_eligible"] is False, row
    funnel = DS.retention_funnel()
    assert funnel["TRAINING_ELIGIBLE"] == 0, funnel
    assert funnel["TRAINING_EXECUTED"] == "NO", funnel


@check("test_32_governance_state_is_unchanged")
def _t32():
    gate = FF.freeze_gate()
    statuses = {row["gate"]: row["status"] for row in gate["gates"]}
    for name in (FF.G_HUMAN, FF.G_DEFINITIONS, FF.G_QUESTIONS,
                 FF.G_GROUND_TRUTH, FF.G_EVALUATION):
        assert statuses[name] == "BLOCKED", (name, statuses[name])
    gov = DS.governance()
    assert gov["modified_by_this_phase"] is False, gov
    assert "not a registered reviewer" in gov[
        "bfmd_does_not_satisfy_human_review"], gov


@check("test_33_this_module_writes_nothing_to_governance")
def _t33():
    called = _called(_code_only(_src(SERVICE)))
    for banned in ("persist_reviewer", "persist_decision", "persist_approval",
                   "persist_annotation", "record_annotation", "adjudicate",
                   "attempt_freeze"):
        assert banned not in called, banned


# =================================================================== reporting
@check("test_34_no_extrapolation_from_unfinished_matches")
def _t34():
    funnel = DS.retention_funnel()
    assert "projected" in funnel["no_extrapolation"], funnel["no_extrapolation"]
    status = DS.match_status()
    # every counted contact match must belong to a match with processed rallies
    processed = {m["match_id"] for m in status["matches"]
                 if m["rallies_processed"] > 0}
    bridge = DS.contact_bridge()
    for row in bridge["rows"]:
        if row["MATCH_STATUS"] != DS.PROJECT_EVENT_UNAVAILABLE:
            assert row["MATCH_ID"] in processed, row


@check("test_35_the_split_is_match_level_and_reports_player_overlap")
def _t35():
    split = DS.proposed_split()
    assert split["split_unit"] == "MATCH", split
    assert split["is_a_proposal_not_a_freeze"] is True, split
    assert split["match_leakage"] is False, split
    assert "player_overlap" in split, split
    assert "REPORTED, not claimed" in split["player_disjoint_claim"], split


@check("test_36_class_balance_is_natural_and_unresampled")
def _t36():
    balance = DS.class_balance()
    note = balance["no_resampling"].lower()
    for banned in ("oversampling", "undersampling", "smote", "duplication"):
        assert banned in note, banned
    assert balance["source_distribution"], balance


@check("test_37_the_candidate_corpus_is_not_named_the_final_dataset")
def _t37():
    path = os.path.join(HERE, "BFMD_PROJECT_TRAINING_CANDIDATES.json")
    assert os.path.exists(path), path
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    assert "not" in doc["this_is_not_the_final_training_dataset"].lower()
    assert doc["training_eligible"] == 0, doc
    final = os.path.join(HERE, "FINAL_STROKE_TRAINING_DATASET.json")
    if os.path.exists(final):
        with open(final, encoding="utf-8") as fh:
            text = fh.read()
        assert "BFMD" not in text, \
            "BFMD must not have been written into the project's final dataset artefact"


@check("test_38_the_artifacts_exist")
def _t38():
    for name in ("BFMD_FULL_CORPUS_MANIFEST.json",
                 "BFMD_PROJECT_TRAINING_CANDIDATES.json",
                 "BFMD_PROJECT_EVENT_ALIGNMENT.json",
                 "BFMD_PROJECT_FEATURE_COVERAGE.json",
                 "BFMD_PROJECT_PROVENANCE.json", "BFMD_PROPOSED_SPLIT.json",
                 "BFMD_FAILURE_REPORT.json", "BFMD_CLASS_RETENTION_REPORT.json",
                 "BFMD_MATCH_RETENTION_REPORT.json", "BFMD_CHECKPOINT_AUDIT.json",
                 "BFMD_DATASET_STATUS.md", "PHASE18_STATUS.txt"):
        path = os.path.join(HERE, name)
        assert os.path.exists(path), name
        assert os.path.getsize(path) > 200, name


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
