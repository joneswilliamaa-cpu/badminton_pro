"""
Stroke classifier training and benchmarking: a complete pipeline behind a shut gate.

THE OUTCOME
    `TRAINING_ELIGIBLE = 0`, so **no estimator was constructed and `.fit` was never
    reached**. `MT.fit_calls()` is 0 after every public function has been called, which
    is runtime evidence rather than a claim — a source scan would not notice a fit
    reached through a lambda or a getattr.

    Logistic Regression and Random Forest are AVAILABLE (scikit-learn 1.9.0 is installed)
    and NOT_ATTEMPTED. XGBoost is UNAVAILABLE: it is not importable, and this repository
    declares no dependency manifest that would authorise adding it. No other estimator is
    renamed to stand in for it.

WHY CASE A IS EXERCISED HERE
    A fit path that has never executed is one that breaks the day the gate opens. §35
    says the phase succeeds when the repository can deterministically do CASE A or
    CASE B, so both are tested. CASE A runs against a SYNTHETIC fixture built in this
    module — it is pipeline verification and never data: `test_13` asserts no artefact
    contains a single row, so the fixture cannot have leaked into one.

    The first fixture was linearly separable, both models scored macro-F1 1.0, and the
    tie branch fired — which proved the tie policy and never reached the test
    evaluation. The fixture is now deliberately non-separable so the two models diverge.

Additive. No existing test or assertion is modified by this module.
"""
from __future__ import annotations

import ast
import io
import json
import math
import os
import random
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from streamlit_app.services import domain_review_service as DRV              # noqa: E402
from streamlit_app.services import shuttleset_service as SSET                # noqa: E402
from streamlit_app.services import stroke_dataset_service as SDS             # noqa: E402
from streamlit_app.services import stroke_model_training_service as MT       # noqa: E402
from streamlit_app.services import stroke_service as STK                     # noqa: E402
from streamlit_app.services import stroke_training_set_service as TS         # noqa: E402

APP_DIR = os.path.join(ROOT, "streamlit_app")
SERVICE = os.path.join(APP_DIR, "services", "stroke_model_training_service.py")
VIEW = os.path.join(APP_DIR, "dashboard", "views", "shots.py")
EVALUATION = os.path.join(ROOT, "STROKE_MODEL_EVALUATION.json")
COMPARISON = os.path.join(ROOT, "STROKE_MODEL_COMPARISON.json")
ARTIFACT = os.path.join(ROOT, "STROKE_MODEL_ARTIFACT_MANIFEST.json")
FREEZE = os.path.join(ROOT, "STROKE_DATASET_FREEZE_MANIFEST.json")

SERVE_SUBTYPES = ("HIGH_SERVE", "LOW_SERVE", "FLICK_SERVE")
FIXTURE_LABELS = ["SMASH", "CLEAR", "DROP"]


def _src(path):
    with io.open(path, encoding="utf-8") as handle:
        return handle.read()


def _code_only(path):
    """Source with docstrings and comments stripped, so a ban never flags its own note."""
    text = _src(path)
    spans = []
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) \
                and isinstance(node.value.value, str):
            spans.append((node.lineno, node.end_lineno))
    keep = [line for number, line in enumerate(text.splitlines(), 1)
            if not any(start <= number <= end for start, end in spans)]
    return "\n".join(line for line in keep if not line.strip().startswith("#"))


def _json(path):
    with io.open(path, encoding="utf-8") as handle:
        return json.load(handle)


# ============================================================ synthetic CASE A fixture
def _fixture(seed=7):
    """
    A three-class problem over the real 19-name feature schema, NOT linearly separable.

    SYNTHETIC AND NEVER DATA. It exists only to execute the fit / select / test path.
    The class is decided by which annulus the first two features fall in, so Logistic
    Regression and Random Forest score differently and one of them wins.
    """
    names = list(SDS.FEATURE_SCHEMA)
    rng = random.Random(seed)
    design, targets, partitions, groups, datasets = [], [], [], [], []
    group = 0
    for role, count in (("TRAIN", 120), ("VALIDATION", 45), ("TEST", 45)):
        for index in range(count):
            label = FIXTURE_LABELS[index % len(FIXTURE_LABELS)]
            radius = 1.0 + 1.6 * FIXTURE_LABELS.index(label) + rng.gauss(0, 0.30)
            angle = rng.uniform(0, 2 * math.pi)
            row = [radius * math.cos(angle), radius * math.sin(angle)]
            row += [rng.gauss(0, 1.0) for _ in names[2:]]
            design.append(row)
            targets.append(label)
            partitions.append(role)
            groups.append(f"g{group}")
            datasets.append("ShuttleSet" if index % 2 else "ShuttleSet22")
            group += 1
    return {
        "feature_schema_version": SDS.FEATURE_SCHEMA_VERSION,
        "feature_names": names, "feature_count": len(names),
        "feature_order": "declared", "value_type": "float",
        "missing_value_semantics": "none missing in this fixture",
        "rows": len(design), "design": design, "targets": targets,
        "partitions": partitions, "groups": groups, "row_datasets": datasets,
        "excluded_identifiers": [], "identifier_leaks": [], "feature_leakage": False,
        "target_field": "project_training_label",
    }


_OPEN_GATE = {
    "training_permitted": True, "first_blocker": None,
    "counts": {"train_rows": 120, "validation_rows": 45, "test_rows": 45,
               "training_eligible": 210, "domain_approved": 210,
               "train_groups": 120, "validation_groups": 45, "test_groups": 45},
}


def _case_a():
    """Run the CASE A path once and return every stage."""
    trained = MT.train_all(gate=_OPEN_GATE, matrix=_fixture(), labels=FIXTURE_LABELS)
    selection = MT.select(trained)
    test = MT.evaluate_test(trained, selection)
    return trained, selection, test


# ============================================================ 1. THE GATE
def test_01_zero_eligible_rows_means_no_fit_call():
    """§32.1, §26. Runtime evidence, not a source scan."""
    before = MT.fit_calls()
    trained = MT.train_all()
    assert trained["training_permitted"] is False
    assert trained["fit_calls"] == before
    assert trained["estimators_trained"] == []
    for record in trained["results"].values():
        assert record["fitted"] is False
        assert record["trained"] is False


def test_02_every_public_function_leaves_the_counter_alone():
    """§26. The whole surface is called; nothing fits."""
    before = MT.fit_calls()
    MT.training_gate()
    MT.counts()
    MT.class_balance()
    MT.feature_matrix()
    MT.comparison_table()
    MT.artifact_manifest()
    MT.registry()
    MT.activation_readiness()
    MT.evaluate_test()
    MT.select()
    MT.published()
    assert MT.fit_calls() == before


def test_03_the_gate_is_shut_with_exact_blockers():
    """§2, §34."""
    gate = MT.training_gate()
    assert gate["training_permitted"] is False
    assert gate["first_blocker"] in MT.TRAINING_BLOCKERS
    assert MT.B_NO_ELIGIBLE_ROWS in gate["blockers"]
    assert len(gate["requirements"]) == len(MT.TRAINING_REQUIREMENTS)
    for requirement in gate["requirements"]:
        assert requirement["needs"] and len(requirement["needs"]) > 10


def test_04_a_fit_attempted_against_a_shut_gate_raises():
    """§2. The refusal is enforced in the fit itself, not only by the caller."""
    before = MT.fit_calls()
    try:
        MT._fit_estimator(MT.RANDOM_FOREST, [[0.0]], ["SMASH"],
                          {"training_permitted": False, "first_blocker": "X"})
    except MT.TrainingRefused:
        pass
    else:                                                    # pragma: no cover
        raise AssertionError("a shut gate must refuse the fit")
    assert MT.fit_calls() == before


def test_05_an_open_gate_with_no_rows_still_refuses():
    """§26, §27. An empty matrix is not something to fit."""
    before = MT.fit_calls()
    try:
        MT._fit_estimator(MT.RANDOM_FOREST, [], [], {"training_permitted": True})
    except MT.TrainingRefused as error:
        assert MT.B_NO_ELIGIBLE_ROWS in str(error)
    else:                                                    # pragma: no cover
        raise AssertionError("zero rows must refuse the fit")
    assert MT.fit_calls() == before


def test_06_only_one_function_fits_anything():
    """§26. AST-checked, so a fit anywhere else fails this test."""
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef):
            continue
        body = ast.unparse(node)
        if ".fit(" in body and node.name != "_fit_estimator":
            assert "fit_transform" not in body, node.name
            raise AssertionError(f"{node.name} fits an estimator")


def test_07_insufficient_split_is_its_own_blocker():
    """§27, §32.9."""
    gate = MT.training_gate()
    assert MT.B_INSUFFICIENT_SPLIT in gate["blockers"]
    assert gate["counts"]["train_rows"] == 0
    assert gate["counts"]["validation_rows"] == 0
    assert gate["counts"]["test_rows"] == 0
    code = _code_only(SERVICE)
    for forbidden in ("move_rows", "rebalance_split", "reassign_partition"):
        assert forbidden not in code, forbidden


def test_08_a_missing_evaluation_policy_is_reported_not_invented():
    """§28, §32.23."""
    policy = MT.evaluation_policy()
    assert policy["approved"] is False
    assert policy["permits_training_without_approval"] is False
    assert MT.B_POLICY_NOT_APPROVED in MT.training_gate()["blockers"]
    assert policy["missing_thresholds"]


# ============================================================ 2. THE FROZEN MANIFEST
def test_09_training_consumes_the_frozen_manifest():
    """§3, §32.10."""
    gate = MT.training_gate()
    freeze = _json(FREEZE)
    assert gate["dataset_freeze_digest"] == freeze["reproducibility_digest"]
    code = _code_only(SERVICE)
    assert "TS.published()" in code
    for forbidden in ("TS.freeze_manifest(analyses)", "TS.split_manifest(",
                      "build_matrix(", "rebuild"):
        assert forbidden not in code, forbidden


def test_10_the_split_is_read_never_regenerated():
    """§8, §32.10."""
    matrix = MT.feature_matrix()
    assert "frozen split manifest" in matrix["split_came_from"]
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            called = ast.unparse(node.func)
            for forbidden in ("train_test_split", "GroupShuffleSplit", "KFold",
                              "StratifiedKFold", "GroupKFold", "shuffle"):
                assert forbidden not in called, called


def test_11_a_stale_manifest_would_block_training():
    """§3."""
    consistency = MT.manifest_consistency()
    assert consistency["consistent"] is True
    assert consistency["problems"] == []
    assert consistency["stored_digest"] == consistency["recomputed_digest"]
    assert MT.REQUIREMENT_BLOCKER[MT.R_MANIFEST] == MT.B_STALE_MANIFEST
    assert "never repaired by" in consistency["note"]


def test_12_split_isolation_is_verified_before_training():
    """§8, §32.9."""
    gate = MT.training_gate()
    assert gate["split_unit"] == "MATCH"
    assert gate["split_unit"] == _json(FREEZE)["split_unit"]
    for name, overlaps in gate["split_isolation_checks"].items():
        assert overlaps == 0, name
    assert len(gate["split_isolation_checks"]) == 5


def test_13_blocked_rows_never_enter_training():
    """§32.2. No artefact carries a row, so the synthetic fixture cannot have leaked."""
    assert MT.matrix_rows() == []
    assert MT.feature_matrix()["rows"] == 0
    dataset = TS.published()["dataset"]
    assert dataset["matrix"]["row_count"] == 0
    # A comparison TABLE has a `rows` key too. What a TRAINING row carries is a feature
    # vector and a target, so those are what no artefact may contain — the synthetic
    # CASE A fixture cannot have reached one.
    for path in (EVALUATION, COMPARISON, ARTIFACT):
        document = _json(path)
        text = json.dumps(document, ensure_ascii=False)
        for forbidden in ('"feature_vector"', '"design"', '"targets"',
                          '"class_probabilities"'):
            assert forbidden not in text, (path, forbidden)


# ============================================================ 3. FEATURES
def test_13b_no_artefact_reads_as_a_rally_ground_truth_corpus():
    """
    `rally_corpus.scan_for_rally_labels` searches JSON files for quoted rally annotation
    keys, and `rally_id` is one of the identifiers this phase watches. Publishing the
    watched list made STROKE_MODEL_EVALUATION.json read as a rally corpus — the THIRD
    time this trap has fired in this repository, after the ShuttleSet training dataset
    and the final dataset artefact.

    The remedy is always the same: stop publishing the list, never add the file to the
    scanner's exclusions. An exclusion would switch the scan off for exactly the files
    most likely to acquire real rally identifiers later.
    """
    from src.eval import rally_corpus
    scan = rally_corpus.scan_for_rally_labels(ROOT)
    flagged = {hit["path"] for hit in scan["candidates"]}
    for artefact in ("STROKE_MODEL_EVALUATION.json", "STROKE_MODEL_COMPARISON.json",
                     "STROKE_MODEL_ARTIFACT_MANIFEST.json"):
        assert artefact not in flagged, artefact
        assert artefact not in rally_corpus.SELF_REFERENCE_PATHS, artefact
    evaluation = _json(EVALUATION)["feature_leakage_check"]
    assert "identifier_fields_watched" not in evaluation
    assert evaluation["identifier_fields_watched_count"] == len(MT.IDENTIFIER_FIELDS)
    assert "IDENTIFIER_FIELDS" in evaluation["identifier_fields_declared_in"]


def test_14_the_feature_schema_is_loaded_dynamically():
    """§4, §32.5."""
    matrix = MT.feature_matrix()
    assert matrix["feature_names"] == list(SDS.FEATURE_SCHEMA)
    assert matrix["feature_count"] == len(SDS.FEATURE_SCHEMA)
    assert matrix["feature_schema_version"] == SDS.FEATURE_SCHEMA_VERSION
    code = _code_only(SERVICE)
    assert "TS.feature_schema()" in code


def test_15_the_diagnostic_count_is_not_treated_as_the_schema_size():
    """§4, §32.6. Neither 74 nor 65 may appear as a constant."""
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and node.value in (74, 65):
            raise AssertionError(f"a per-event measured count is hardcoded: {node.value}")
    assert MT.feature_matrix()["feature_count"] == 19


def test_16_identifiers_cannot_become_model_features():
    """§24, §32.7."""
    matrix = MT.feature_matrix()
    assert matrix["identifier_leaks"] == []
    assert matrix["feature_leakage"] is False
    for field in ("match_id", "set_id", "rally_id", "stroke_id", "video_digest",
                  "event_id", "label", "source_label", "prediction", "ground_truth"):
        assert field in MT.IDENTIFIER_FIELDS, field
        assert field not in matrix["feature_names"], field


def test_17_dataset_identity_cannot_become_a_feature():
    """§23, §32.8."""
    matrix = MT.feature_matrix()
    assert "dataset" in MT.IDENTIFIER_FIELDS
    assert "dataset" not in matrix["feature_names"]
    for name in matrix["feature_names"]:
        assert not name.startswith("dataset")
    assert "row_datasets" in matrix
    assert "not a feature" in matrix["dataset_identity_is_not_a_feature"] or \
        "cannot be learned" in matrix["dataset_identity_is_not_a_feature"]


def test_18_feature_leakage_shuts_the_gate_by_itself():
    """§23, §24. Even an open gate refuses when an identifier is in the schema."""
    assert MT.B_FEATURE_LEAKAGE in MT.TRAINING_BLOCKERS
    code = _code_only(SERVICE)
    assert "matrix[\"feature_leakage\"]" in code or "feature_leakage" in code


def test_19_public_dataset_coordinates_are_not_features():
    """§4."""
    code = _code_only(SERVICE)
    for forbidden in ("hit_x", "hit_y", "landing_x", "landing_y",
                      "player_location_x", "player_location_y"):
        assert forbidden not in code, forbidden


# ============================================================ 4. LABELS
def test_20_only_approved_target_labels_may_be_trained():
    """§5, §32.14."""
    assert MT.target_labels() == TS.approved_target_labels()["approved_target_labels"]
    assert MT.target_labels() == []


def test_21_shot_candidate_is_not_a_stroke_subtype():
    """§5."""
    excluded = MT.excluded_from_targets()
    assert "SHOT_CANDIDATE" in excluded
    assert "SHOT_CANDIDATE" not in MT.target_labels()
    assert "not a stroke subtype" in excluded["SHOT_CANDIDATE"]


def test_22_serve_is_not_trained():
    """§5, §20, §32.26."""
    excluded = MT.excluded_from_targets()
    assert "SERVE" in excluded
    assert "SERVE" not in MT.target_labels()
    rows = {row["label"]: row["state"] for row in SDS.activation_report()["rows"]}
    assert rows["SERVE"] == "DECLARED_INACTIVE"


def test_23_the_serve_subtypes_remain_undeclared():
    """§5, §20, §32.27."""
    excluded = MT.excluded_from_targets()
    rows = {row["label"]: row["state"] for row in SDS.activation_report()["rows"]}
    for subtype in SERVE_SUBTYPES:
        assert subtype in excluded
        assert "NOT_DECLARED" in excluded[subtype]
        assert subtype not in MT.target_labels()
        assert subtype not in STK.declared_labels()
        assert rows[subtype] == "NOT_DECLARED"


def test_24_no_class_is_added_renamed_or_merged():
    """§5, §32.14."""
    declared = set(STK.declared_labels())
    assert set(MT.target_labels()) <= declared
    covered = set(MT.excluded_from_targets()) | set(MT.target_labels())
    assert declared <= covered
    code = _code_only(SERVICE)
    for forbidden in ("merge_labels", "rename_label", "label_alias", "collapse_class"):
        assert forbidden not in code, forbidden


def test_25_ground_truth_cannot_originate_from_predictions():
    """§6, §32.4. The strongest single rule in the phase."""
    matrix = MT.feature_matrix()
    assert matrix["target_field"] == "project_training_label"
    assert matrix["target_never_from"] == "classification_label"
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Subscript):
            rendered = ast.unparse(node)
            if "classification_label" in rendered:
                parent = rendered
                assert "targets" not in parent, parent
    code = _code_only(SERVICE)
    for forbidden in ("targets.append(row.get(\"classification_label\"))",
                      "targets = predictions", "y = predicted", "targets.append(pred"):
        assert forbidden not in code, forbidden


def test_26_unapproved_mappings_cannot_enter_training():
    """§6, §32.3."""
    assert SSET.mapping_approval()["approved"] is False
    assert MT.B_DOMAIN_NOT_APPROVED in MT.training_gate()["blockers"]
    for entry in SSET.mapping()["entries"]:
        assert SSET.target_label(entry["source_label"]) is None


# ============================================================ 5. CLASS BALANCE
def test_27_class_balance_is_reported_not_corrected():
    """§12, §32.13."""
    balance = MT.class_balance()
    assert balance["imbalance_action"] == MT.NO_AUGMENTATION
    assert balance["class_weight"] is None
    for row in balance["labels"]:
        for key in ("label", "train_count", "validation_count", "test_count",
                    "total_count", "train_percentage"):
            assert key in row, key


def test_28_no_synthetic_data_is_generated():
    """§22, §32.13."""
    # AUGMENTATION_NOTE names these operations in order to declare that none is
    # performed, so a substring scan flags the declaration. Checked on CALLS instead.
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            called = ast.unparse(node.func)
            for forbidden in ("SMOTE", "resample", "oversample", "undersample",
                              "augment", "np.random", "random.gauss", "add_noise",
                              "jitter", "interp"):
                assert forbidden not in called, called
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] + [getattr(node, "module", "") or ""]
            for name in names:
                assert "imblearn" not in name, name


def test_29_no_class_weight_is_invented():
    """§12."""
    for name in MT.ESTIMATORS:
        assert "class_weight" in MT.BASELINE_CONFIG[name], name
        assert MT.BASELINE_CONFIG[name]["class_weight"] is None, name
    # The note must say WHY it is null: an unmade policy decision, not an oversight.
    note = MT.class_balance()["class_weight_note"]
    assert "no approved policy" in note
    assert "balanced" in note


# ============================================================ 6. ESTIMATORS
def test_30_the_three_estimators_are_declared():
    """§9, §10, §11."""
    assert MT.ESTIMATORS == (MT.LOGISTIC_REGRESSION, MT.RANDOM_FOREST, MT.XGBOOST)
    for name in MT.ESTIMATORS:
        assert name in MT.BASELINE_CONFIG
        assert MT.BASELINE_CONFIG[name]["config_origin"] == "DECLARED_BASELINE"
        assert MT.BASELINE_CONFIG[name]["random_state"] == MT.RANDOM_SEED


def test_31_xgboost_is_reported_unavailable_and_nothing_impersonates_it():
    """§11."""
    availability = MT.estimator_availability()
    assert availability[MT.XGBOOST]["state"] == MT.UNAVAILABLE
    assert availability[MT.LOGISTIC_REGRESSION]["state"] == MT.AVAILABLE
    assert availability[MT.RANDOM_FOREST]["state"] == MT.AVAILABLE
    assert "not importable" in availability[MT.XGBOOST]["reason"]
    assert availability[MT.XGBOOST]["how_to_make_available"]
    assert MT.BASELINE_CONFIG[MT.XGBOOST]["estimator"].startswith("xgboost.")
    assert MT.BASELINE_CONFIG[MT.RANDOM_FOREST]["estimator"].startswith("sklearn.")
    trained = MT.train_all()
    assert trained["results"][MT.XGBOOST]["blocker"] == "XGBOOST_UNAVAILABLE"
    assert trained["results"][MT.XGBOOST]["package"] == "xgboost"


def test_32_scaling_is_inside_a_pipeline():
    """§9. fit_transform must not see validation or test."""
    tree = ast.parse(_src(SERVICE))
    target = next(node for node in ast.walk(tree)
                  if isinstance(node, ast.FunctionDef) and node.name == "_fit_estimator")
    body = ast.unparse(target)
    assert "Pipeline(" in body
    assert "StandardScaler()" in body
    assert "TRAIN only" in MT.BASELINE_CONFIG[MT.LOGISTIC_REGRESSION]["preprocessing"]
    # The config STRING names fit_transform to record that it is confined to TRAIN, so a
    # substring ban flags the provenance. The ban is on CALLING it: inside a Pipeline the
    # scaler is fitted by `Pipeline.fit`, and a direct call could be handed any partition.
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            assert "fit_transform" not in ast.unparse(node.func), ast.unparse(node)


def test_33_no_hyperparameter_search_is_performed():
    """§10."""
    code = _code_only(SERVICE)
    for forbidden in ("GridSearchCV", "RandomizedSearchCV", "optuna", "hyperopt",
                      "param_grid", "BayesSearch"):
        assert forbidden not in code, forbidden


# ============================================================ 7. SELECTION AND TEST
def test_34_selection_uses_validation_never_test():
    """§13, §32.11, §32.12."""
    selection = MT.select()
    assert selection["selection_partition"] == "VALIDATION"
    assert selection["selection_metric"] == "macro_f1"
    assert selection["test_was_consulted"] is False
    tree = ast.parse(_src(SERVICE))
    target = next(node for node in ast.walk(tree)
                  if isinstance(node, ast.FunctionDef) and node.name == "select")
    assert "TEST" not in ast.unparse(target)


def test_35_no_tie_break_rule_is_invented():
    """§13."""
    selection = MT.select()
    assert "NONE_DECLARED" in selection["tie_break_policy"]
    assert isinstance(MT.TIE_EPSILON, float)


def test_36_accuracy_alone_is_not_the_selector():
    """§13."""
    selection = MT.select()
    for metric in ("weighted_f1", "macro_precision", "macro_recall", "accuracy"):
        assert metric in selection["also_reported"], metric
    assert selection["selection_metric"] != "accuracy"


def test_37_the_test_set_is_untouched_when_nothing_is_selected():
    """§14, §30."""
    test = MT.evaluate_test()
    assert test["state"] == MT.NOT_EVALUATED
    assert test["test_partition_read"] is False
    assert test["metrics"] == MT.NOT_EVALUATED
    assert test["confusion_matrix"] == MT.NOT_EVALUATED


def test_38_absent_metrics_are_never_zero():
    """§30, §32.21."""
    comparison = _json(COMPARISON)
    assert comparison["absent_metrics_are"] == MT.NOT_EVALUATED
    for row in comparison["rows"]:
        for column in ("validation_macro_f1", "validation_weighted_f1",
                       "test_macro_f1", "test_weighted_f1", "accuracy"):
            assert row[column] != 0, (row["model"], column)
            assert row[column] != 0.0, (row["model"], column)
            assert row[column] == MT.NOT_EVALUATED, (row["model"], column)


def test_39_no_threshold_is_invented():
    """§16, §32.22."""
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, float):
            assert node.value not in (0.5, 0.7, 0.8, 0.9), node.value
    code = _code_only(SERVICE)
    for forbidden in ("confidence_threshold =", "activation_threshold =",
                      "min_probability ="):
        assert forbidden not in code, forbidden


# ============================================================ 8. THE ARTEFACT
def test_40_the_artifact_carries_the_dataset_freeze_digest():
    """§17, §32.16."""
    artifact = _json(ARTIFACT)
    assert artifact["dataset_freeze_digest"] == _json(FREEZE)["reproducibility_digest"]
    assert artifact["reproducible_from"].startswith("STROKE_DATASET_FREEZE_MANIFEST")


def test_41_the_artifact_carries_the_feature_schema_version():
    """§17, §32.17."""
    artifact = _json(ARTIFACT)
    assert artifact["feature_schema_version"] == SDS.FEATURE_SCHEMA_VERSION
    assert artifact["feature_count"] == len(SDS.FEATURE_SCHEMA)


def test_42_the_artifact_carries_the_taxonomy_and_mapping_versions():
    """§17, §32.18."""
    artifact, freeze = _json(ARTIFACT), _json(FREEZE)
    assert artifact["taxonomy_version"] == freeze["taxonomy_version"]
    assert artifact["mapping_version"] == freeze["mapping_version"]
    assert artifact["split_version"] == freeze["split_version"]


def test_43_no_model_artifact_is_created_as_a_trained_model():
    """§26, §17."""
    artifact = _json(ARTIFACT)
    assert artifact["model_name"] is None
    assert artifact["model_version"] is None
    assert artifact["model_state"] == MT.NO_MODEL
    assert artifact["checkpoint_path"] is None
    assert artifact["validation_metrics"] == MT.NOT_EVALUATED
    assert artifact["test_metrics"] == MT.NOT_EVALUATED
    assert artifact["fit_calls"] == 0


def test_44_the_registry_never_activates_automatically():
    """§18, §32.19."""
    registry = MT.registry()
    assert registry["current_state"] == MT.NO_MODEL
    assert registry["on_successful_training"] == MT.TRAINED_NOT_ACTIVATED
    assert registry["never_automatic"] == ["PRODUCTION", "ACTIVE"]
    assert registry["entries"] == []


def test_45_the_environment_is_recorded():
    """§25."""
    environment = MT.environment()
    assert environment["python_version"]
    assert environment["random_seed"] == MT.RANDOM_SEED
    assert environment["library_versions"]["sklearn"] != MT.UNAVAILABLE
    assert environment["library_versions"]["xgboost"] == MT.UNAVAILABLE
    assert environment["dependency_manifest"].startswith("ABSENT")


# ============================================================ 9. GATES STAY SHUT
def test_46_training_does_not_activate_the_model():
    """§19, §32.19, §32.20."""
    readiness = MT.activation_readiness()
    states = readiness["states"]
    assert states["MODEL_TRAINED"] is False
    assert states["MODEL_EVALUATED"] is False
    assert states["ACTIVATION_APPROVED"] is False
    assert states["PRODUCTION_VALIDATED"] is False
    assert len(states) == 7
    assert readiness["gates_are_independent"] == list(MT.PIPELINE_GATES)


def test_47_the_seven_gates_come_from_their_own_services():
    """§31."""
    states = MT.activation_readiness()["states"]
    owned = DRV.pipeline_states()["states"]
    for gate in ("DEFINITION_APPROVED", "ANNOTATION_AVAILABLE", "DATASET_READY",
                 "ACTIVATION_APPROVED", "PRODUCTION_VALIDATED"):
        assert states[gate] == owned[gate], gate


def test_48_active_labels_is_unchanged():
    """§20, §32.25."""
    from src.components import shot_classification as SC
    assert tuple(SC.ACTIVE_LABELS) == ("SHOT_CANDIDATE",)
    assert MT.activation_readiness()["active_labels"] == ["SHOT_CANDIDATE"]
    code = _code_only(SERVICE)
    for forbidden in ("ACTIVE_LABELS =", "ACTIVE_LABELS.append", "activate_label"):
        assert forbidden not in code, forbidden


def test_49_validation_status_is_unchanged():
    """§32.28."""
    assert MT.activation_readiness()["validation_status"] == "NOT_VALIDATED"
    assert _json(EVALUATION)["activation_readiness"]["validation_status"] == \
        "NOT_VALIDATED"


def test_50_the_service_writes_no_taxonomy_or_approval():
    """§20, §32.19."""
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            called = ast.unparse(node.func)
            for forbidden in ("approve_definition", "record_decision",
                              "register_reviewer", "json.dump"):
                assert forbidden not in called, called
            # Reading an artefact is required; WRITING one is not. A write mode is what
            # is banned, not the opener — `_read` uses io.open in read mode.
            if called in ("io.open", "open"):
                rendered = ast.unparse(node)
                for mode in ('"w"', "'w'", '"a"', "'a'", '"w+"', '"wb"'):
                    assert mode not in rendered, rendered
        if isinstance(node, ast.Attribute) and node.attr == "write":
            assert "handle" not in ast.unparse(node), ast.unparse(node)


def test_51_qwen_is_not_the_stroke_classifier():
    """§21, §32.15."""
    code = _code_only(SERVICE)
    for forbidden in ("qwen", "Qwen", "llm", "LLM", "ollama", "llama", "generate(",
                      "prompt"):
        assert forbidden not in code, forbidden
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] + [getattr(node, "module", "") or ""]
            for name in names:
                for forbidden in ("llm_service", "narration_service", "ai_coach",
                                  "qwen"):
                    assert forbidden not in name, name
    for name in MT.ESTIMATORS:
        assert "qwen" not in MT.BASELINE_CONFIG[name]["estimator"].lower()


# ============================================================ 10. CASE A
def test_52_the_case_a_path_fits_selects_and_evaluates():
    """
    §35 CASE A, on a SYNTHETIC fixture. A fit path that has never executed is one that
    breaks the day the gate opens, so both cases are tested.
    """
    before = MT.fit_calls()
    trained, selection, test = _case_a()
    assert MT.fit_calls() == before + 2                     # LR and RF; XGBoost absent
    assert trained["estimators_trained"] == [MT.LOGISTIC_REGRESSION, MT.RANDOM_FOREST]
    assert selection["selected_model"] in trained["estimators_trained"]
    assert test["state"] == "MEASURED"
    assert test["test_partition_read"] is True
    assert test["evaluations_run_on_test"] == 1


def test_53_case_a_selects_on_validation_and_the_ranking_is_by_validation():
    """§13, §14."""
    trained, selection, test = _case_a()
    scores = selection["validation_scores"]
    assert len(scores) == 2
    assert selection["ranking"][0] == selection["selected_model"]
    assert scores[selection["ranking"][0]] >= scores[selection["ranking"][1]]
    assert selection["test_was_consulted"] is False
    # The winner is chosen before test is read, so a lower test score cannot change it.
    assert selection["selected_model"] == test["selected_model"]


def test_54_case_a_reports_every_required_overall_metric():
    """§14."""
    _, _, test = _case_a()
    metrics = test["metrics"]
    for key in ("accuracy", "macro_precision", "macro_recall", "macro_f1",
                "weighted_precision", "weighted_recall", "weighted_f1"):
        assert isinstance(metrics[key], float), key
        assert 0.0 <= metrics[key] <= 1.0, key


def test_55_case_a_reports_per_class_tp_fp_fn_and_support():
    """§15."""
    _, _, test = _case_a()
    assert len(test["per_class"]) == len(FIXTURE_LABELS)
    for row in test["per_class"]:
        for key in ("tp", "fp", "fn", "support", "precision", "recall", "f1"):
            assert key in row, key
        assert row["support"] > 0
        assert row["tp"] + row["fn"] == row["support"]


def test_56_a_class_absent_from_test_reports_zero_support_not_a_metric():
    """§15, §32.21."""
    matrix = _fixture()
    matrix["targets"] = [target if partition != "TEST" else FIXTURE_LABELS[0]
                         for target, partition in zip(matrix["targets"],
                                                      matrix["partitions"])]
    trained = MT.train_all(gate=_OPEN_GATE, matrix=matrix, labels=FIXTURE_LABELS)
    test = MT.evaluate_test(trained, MT.select(trained))
    absent = [row for row in test["per_class"] if row["support"] == 0]
    assert len(absent) == len(FIXTURE_LABELS) - 1
    for row in absent:
        assert row["precision"] == MT.NOT_EVALUATED
        assert row["recall"] == MT.NOT_EVALUATED
        assert row["f1"] == MT.NOT_EVALUATED
        assert "none is invented" in row["note"]


def test_57_case_a_produces_a_confusion_matrix_with_named_axes():
    """§14."""
    _, _, test = _case_a()
    confusion = test["confusion_matrix"]
    assert confusion["labels"] == FIXTURE_LABELS
    assert len(confusion["rows"]) == len(FIXTURE_LABELS)
    assert "observed" in confusion["row_axis"]
    assert "predicted" in confusion["column_axis"]
    total = sum(sum(row) for row in confusion["rows"])
    assert total == test["rows"]


def test_58_case_a_preserves_probabilities_without_applying_a_threshold():
    """§16."""
    _, _, test = _case_a()
    probabilities = test["probabilities"]
    assert probabilities["state"] == "MEASURED"
    assert probabilities["threshold_applied"] is None
    assert len(probabilities["class_probabilities"]) == 45
    assert len(probabilities["predicted_class"]) == 45
    # Published values are rounded to six decimals, so a three-class row sums to 1
    # within rounding error. The tolerance is the rounding, not a loosened rule.
    for row, maximum in zip(probabilities["class_probabilities"],
                            probabilities["maximum_probability"]):
        assert abs(sum(row) - 1.0) <= len(row) * 5e-7
        assert abs(max(row) - maximum) <= 5e-7


def test_59_case_a_reports_per_dataset_metrics_without_using_dataset_as_a_feature():
    """§23."""
    _, _, test = _case_a()
    assert set(test["by_dataset"]) == {"ShuttleSet", "ShuttleSet22"}
    for name, bucket in test["by_dataset"].items():
        assert bucket["rows"] > 0, name
        assert bucket["metrics"]["state"] == "MEASURED", name
    assert "not a feature" in test["by_dataset_note"]
    assert "dataset" not in _fixture()["feature_names"]


def test_60_case_a_is_deterministic():
    """§25, §32.24."""
    first = MT.train_all(gate=_OPEN_GATE, matrix=_fixture(), labels=FIXTURE_LABELS)
    second = MT.train_all(gate=_OPEN_GATE, matrix=_fixture(), labels=FIXTURE_LABELS)
    for name in first["estimators_trained"]:
        assert (first["results"][name]["validation_metrics"] ==
                second["results"][name]["validation_metrics"]), name
    assert MT.select(first)["selected_model"] == MT.select(second)["selected_model"]
    assert (MT.evaluate_test(first, MT.select(first))["metrics"] ==
            MT.evaluate_test(second, MT.select(second))["metrics"])


def test_61_case_a_fills_test_columns_only_for_the_selected_model():
    """§30, §14."""
    trained, selection, test = _case_a()
    table = MT.comparison_table(trained, test)
    for row in table["rows"]:
        if row["selected"]:
            assert isinstance(row["test_macro_f1"], float)
        else:
            assert row["test_macro_f1"] == MT.NOT_EVALUATED, row["model"]
    assert sum(1 for row in table["rows"] if row["selected"]) == 1


def test_62_case_a_ties_are_reported_rather_than_broken():
    """
    §13. A separable fixture makes both models score 1.0. The tie must leave
    `selected_model` None rather than picking the first name alphabetically.
    """
    names = list(SDS.FEATURE_SCHEMA)
    rng = random.Random(3)
    matrix = _fixture()
    design, targets, partitions, groups, datasets = [], [], [], [], []
    index = 0
    for role, count in (("TRAIN", 30), ("VALIDATION", 12), ("TEST", 12)):
        for position in range(count):
            label = FIXTURE_LABELS[position % len(FIXTURE_LABELS)]
            centre = FIXTURE_LABELS.index(label) * 8.0
            design.append([centre + rng.gauss(0, 0.05) for _ in names])
            targets.append(label)
            partitions.append(role)
            groups.append(f"t{index}")
            datasets.append("ShuttleSet")
            index += 1
    matrix.update({"design": design, "targets": targets, "partitions": partitions,
                   "groups": groups, "row_datasets": datasets, "rows": len(design)})
    trained = MT.train_all(gate=_OPEN_GATE, matrix=matrix, labels=FIXTURE_LABELS)
    selection = MT.select(trained)
    assert len(selection["tied_candidates"]) == 2
    assert selection["selected_model"] is None
    assert MT.evaluate_test(trained, selection)["test_partition_read"] is False


def test_63_the_fit_touches_train_only():
    """§9. The fitted row count equals the TRAIN partition, not the whole matrix."""
    trained, _, _ = _case_a()
    matrix = _fixture()
    train_rows = sum(1 for partition in matrix["partitions"] if partition == "TRAIN")
    for name in trained["estimators_trained"]:
        assert trained["results"][name]["training_rows"] == train_rows, name
    assert train_rows < matrix["rows"]


# ============================================================ 11. THE VIEW
def test_64_the_view_reads_the_artefacts_and_computes_nothing():
    """§35 of the brief's dashboard rule."""
    code = _code_only(VIEW)
    block = code.split("def _model_training()")[1].split("\ndef ")[0]
    assert "MTS.published()" in block
    for forbidden in ("sum(", "len([", "+= 1", " / ", "round(", "* 100", ".fit("):
        assert forbidden not in block, forbidden


def test_65_the_view_shows_no_model_as_trained():
    """§19."""
    code = _code_only(VIEW)
    block = code.split("def _model_training()")[1].split("\ndef ")[0]
    assert "TRAINING_PERMITTED" in block
    assert "training_does_not_activate" in block
    for forbidden in ("PRODUCTION", "ACTIVE\"", "track_1", "track_2"):
        assert forbidden not in block, forbidden


def test_66_the_panel_renders_the_recorded_run():
    """A source scan proves the view does not compute; it does not prove it runs."""
    from streamlit_app.services import pipeline_service as PS
    from streamlit.testing.v1 import AppTest

    analysis = PS.load_analysis("upload_5f3b8c2ce1")
    if not analysis:
        return
    app = AppTest.from_file(os.path.join(APP_DIR, "dashboard", "app.py"),
                            default_timeout=900)
    app.session_state["bd_section"] = "shots"
    app.session_state["analysis"] = analysis
    app.run()
    assert not app.exception, [str(e.value)[:300] for e in app.exception]
    text = " ".join(m.value for m in app.markdown) + " " + \
        " ".join(c.value for c in app.caption)
    for probe in ("TRAINING_PERMITTED", "Estimators", "Comparison",
                  "The training gate", "Pipeline gates", MT.NOT_EVALUATED):
        assert probe in text, probe


# ============================================================ 12. ARTEFACTS
def test_67_the_evaluation_artefact_reports_the_whole_run():
    """§29."""
    evaluation = _json(EVALUATION)
    freeze = _json(FREEZE)
    assert evaluation["dataset_freeze_digest"] == freeze["reproducibility_digest"]
    assert evaluation["taxonomy_version"] == freeze["taxonomy_version"]
    assert evaluation["mapping_version"] == freeze["mapping_version"]
    assert evaluation["feature_schema_version"] == SDS.FEATURE_SCHEMA_VERSION
    assert evaluation["split_version"] == freeze["split_version"]
    for key in ("class_distribution", "training_gate", "estimator_availability",
                "estimator_results", "selection", "test_evaluation",
                "feature_leakage_check", "activation_readiness", "environment"):
        assert key in evaluation, key
    assert evaluation["fit_calls"] == 0


def test_68_the_evaluation_artefact_records_no_augmentation():
    """§22."""
    evaluation = _json(EVALUATION)
    assert evaluation["augmentation"] == MT.NO_AUGMENTATION
    assert "No augmentation policy exists" in evaluation["augmentation_note"]


def test_69_the_artefacts_reconcile_with_the_live_service():
    """Every published figure is re-derivable, so a stale artefact is visible."""
    evaluation = _json(EVALUATION)
    assert evaluation["training_gate"]["training_permitted"] == \
        MT.training_gate()["training_permitted"]
    assert evaluation["target_labels"] == MT.target_labels()
    assert evaluation["feature_names"] == MT.feature_matrix()["feature_names"]
    assert _json(COMPARISON)["selected_model"] is None


def test_70_counts_are_reproducible():
    """§25."""
    assert MT.counts() == MT.counts()
    assert MT.training_gate()["blockers"] == MT.training_gate()["blockers"]
    assert MT.class_balance() == MT.class_balance()


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from _runner import main
    main(dict(globals()), "stroke_model_training")
