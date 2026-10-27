"""
The Step 9 comparison audit: what makes two runs comparable, and what does not.

THE FAILURE THIS PREVENTS
    Two runs can agree on every protocol field and still be scored on different samples.
    That is exactly what happened here: identical seed, identical match assignment, and
    test partitions of 17,838 against 19,988 because one feature set rejects rows the
    other keeps. A report that printed both macro-F1 values side by side would invite a
    feature-effect reading of a partly-population difference.

    So `compare_populations` is checked in both directions, and the status vocabulary has
    a PROVISIONAL rung that says "comparable after pairing" rather than forcing a choice
    between valid and invalid.
"""
import copy
import hashlib
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.analysis import step9_comparison as step9

_PASSED = []
_FAILED = []

B10_DIR = os.path.join(HERE, "artifacts", "shuttleset22", "20260916T045933Z")
B5_DIR = os.path.join(HERE, "artifacts", "shuttleset22", "comparison",
                      "OPTION_B_5_FEATURE", "20260916T080827Z")
REPORT_JSON = os.path.join(HERE, "reports", "step9_b5_vs_b10_comparison.json")
STEP9_DIR = os.path.join(HERE, "artifacts", "shuttleset22", "comparison", "step9")
FREEZE = os.path.join(HERE, "artifacts", "shuttleset22",
                      "b5_comparison_20260916T052354Z", "baseline_freeze",
                      "checksums.json")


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


_B10 = step9.load_run(B10_DIR, "B10")
_B5 = step9.load_run(B5_DIR, "B5")


@check("test_01_both_runs_use_the_same_dataset_and_partition_assignment")
def _t01():
    protocol = step9.compare_protocol(_B10, _B5)
    assert protocol["protocol_equivalent"] is True, protocol["mismatches"]
    assert protocol["match_assignment_identical"] is True
    assert protocol["matches_assigned"] == {"B10": 58, "B5": 58}
    assert protocol["seed"] == 20260916
    assert all(protocol["player_disjoint"].values())
    assert set(protocol["connected_components"].values()) == {2}


@check("test_02_a_protocol_mismatch_is_detected_and_named")
def _t02():
    drifted = copy.deepcopy(_B5)
    drifted["protocol"]["seed"] = 1
    drifted["protocol"]["class_weight"] = "none"
    protocol = step9.compare_protocol(_B10, drifted)
    assert protocol["protocol_equivalent"] is False
    assert sorted(protocol["mismatches"]) == ["class_weight", "seed"]
    assert protocol["mismatches"]["seed"]["B10"] == 20260916


@check("test_03_a_reassigned_match_is_detected")
def _t03():
    drifted = copy.deepcopy(_B5)
    match = sorted(drifted["split"]["assignment"])[0]
    drifted["split"]["assignment"][match] = "TEST" \
        if drifted["split"]["assignment"][match] != "TEST" else "TRAIN"
    protocol = step9.compare_protocol(_B10, drifted)
    assert protocol["match_assignment_identical"] is False
    assert match in protocol["matches_assigned_differently"]


@check("test_04_the_label_policy_is_the_same_for_both_runs")
def _t04():
    labels = step9.compare_label_policy(_B10, _B5)
    assert labels["same_policy_file"] is True
    assert labels["class_names_identical"] is True
    assert labels["class_order_identical"] is True
    assert labels["class_count"] == {"B10": 18, "B5": 18}
    assert labels["excluded_by_policy"] == {"B10": 1078, "B5": 1078}
    assert labels["serve_handling_identical"] is True
    assert labels["policy_decisions"]["過度切球"] == \
        "KEEP_AS_ITS_OWN_CLASS"
    assert labels["policy_decisions"]["未知球種"] == \
        "EXCLUDE_FROM_TRAINING"
    assert labels["label_policy_sha256"]


@check("test_05_a_class_order_mismatch_is_detected")
def _t05():
    drifted = copy.deepcopy(_B5)
    order = drifted["class_map"]["label_to_index"]
    first = sorted(order)[0]
    order[first] = max(order.values()) + 1
    labels = step9.compare_label_policy(_B10, drifted)
    assert labels["class_order_identical"] is False
    # Names can still match while the ORDER does not - that is the subtle case.
    assert labels["class_names_identical"] is True


@check("test_06_the_evaluation_contract_matches")
def _t06():
    evaluation = step9.compare_evaluation_config(_B10, _B5)
    assert evaluation["selection_identical"] is True
    assert set(evaluation["selection_metric"].values()) == {"macro_f1"}
    assert set(evaluation["selection_partition"].values()) == {"VALIDATION"}
    assert evaluation["evaluation_version_identical"] is True
    assert evaluation["class_order_in_metrics_identical"] is True
    assert evaluation["zero_support_handling_identical"] is True
    assert sorted(evaluation["zero_support_reported"]["B10"]) == sorted(
        ["發短球", "發長球"])


@check("test_07_the_different_test_populations_are_reported_not_hidden")
def _t07():
    population = step9.compare_populations(_B10, _B5)
    assert population["identical"] is False
    assert population["a_is_subset_of_b"] is True
    assert population["b_is_subset_of_a"] is False
    assert population["test_samples"] == {"B10": 17838, "B5": 19988}
    assert population["shared"] == 17838
    assert population["only_in_a"] == 0
    assert population["only_in_b"] == 2150
    assert len(population["common_sample_ids"]) == 17838


@check("test_08_feature_vector_counts_and_rejections_are_reported")
def _t08():
    a, b = _B10["summary"]["dataset"], _B5["summary"]["dataset"]
    assert a["vectors_built"] == 41762
    assert b["vectors_built"] == 46542
    assert "FIRST_STROKE_OF_RALLY_NO_PREDECESSOR" in a["rejection_reasons"]
    # B-5 needs no predecessor, so that reason must NOT appear for it.
    assert "FIRST_STROKE_OF_RALLY_NO_PREDECESSOR" not in b["rejection_reasons"], \
        "B-5 rejected rally-opening strokes; it must not require a predecessor"
    assert "MISSING_LANDING_COORDINATE" not in b["rejection_reasons"]
    assert b["rejection_reasons"]["MISSING_HIT_COORDINATE"] == \
        a["rejection_reasons"]["MISSING_HIT_COORDINATE"]


@check("test_09_the_b5_predecessor_behaviour_is_correct")
def _t09():
    from src.features import shuttleset22_adapter as adapter
    features = step9.validate_feature_definitions(_B10, _B5)
    assert features["B10"]["requires_predecessor"] is True
    assert features["B5"]["requires_predecessor"] is False
    assert adapter.requires_predecessor(_B5["feature_names"]) is False


@check("test_10_each_run_used_its_own_strategy_specific_schema_version")
def _t10():
    from src.features import shuttleset22_adapter as adapter
    features = step9.validate_feature_definitions(_B10, _B5)
    assert features["B10"]["schema_version"] == \
        adapter.schema_version_for("OPTION_B_10_FEATURE")
    assert features["B5"]["schema_version"] == \
        adapter.schema_version_for("OPTION_B_5_FEATURE")
    assert features["B10"]["schema_version"] != features["B5"]["schema_version"]
    for name in ("B10", "B5"):
        assert features[name]["matches_declaration"] is True
        assert features[name]["data_matches_declaration"] is True
        assert features[name]["forbidden_features_present"] == []
    assert features["cross_contamination"]["b_did_not_inherit_a_feature_list"] is True
    assert features["cross_contamination"]["b_uses_only_features_a_also_has"] is True


@check("test_11_per_class_metrics_recover_tp_fp_fn_from_the_confusion_matrix")
def _t11():
    """
    Arithmetic, not trust. TP/FP/FN are recomputed from the matrix and must agree with
    the precision and recall the evaluator reported.
    """
    order = [c["label"] for c in _B10["class_map"]["classes"]]
    table = step9.per_class_table(_B10["summary"]["test"], order)
    assert len(table) == len(order) == 18
    scored = [r for r in table if r["status"] == "SCORED"]
    assert len(scored) == 16
    for row in scored:
        tp, fp, fn = row["true_positives"], row["false_positives"], \
            row["false_negatives"]
        assert tp + fn == row["support"], row["label"]
        if tp + fp:
            assert abs(tp / (tp + fp) - row["precision"]) < 0.001, row["label"]
        if tp + fn:
            assert abs(tp / (tp + fn) - row["recall"]) < 0.001, row["label"]
    zero = [r for r in table if r["status"] == "ZERO_SUPPORT_UNDEFINED"]
    assert len(zero) == 2, [r["label"] for r in zero]
    assert all(r["support"] == 0 for r in zero)


@check("test_12_the_confusion_matrices_are_square_and_share_a_class_order")
def _t12():
    order = [c["label"] for c in _B10["class_map"]["classes"]]
    for run in (_B10, _B5):
        matrix = run["summary"]["test"]["confusion_matrix"]
        assert matrix["labels"] == order, run["label"]
        assert len(matrix["matrix"]) == len(order)
        assert all(len(row) == len(order) for row in matrix["matrix"])
        assert sum(sum(row) for row in matrix["matrix"]) == \
            run["summary"]["test"]["samples"]


@check("test_13_missing_artifacts_are_reported_and_never_inferred")
def _t13():
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        try:
            step9.load_run(tmp, "EMPTY")
        except step9.ComparisonEvidenceError as error:
            assert "final_summary" in str(error)
        else:
            raise AssertionError("an empty run directory was accepted")
    # A run missing a non-fatal artifact is loaded but reports it.
    partial = copy.deepcopy(_B5)
    partial["missing_artifacts"] = ["dataset/train.jsonl"]
    status = step9.assess_status(
        step9.compare_protocol(_B10, _B5), step9.compare_label_policy(_B10, _B5),
        step9.compare_evaluation_config(_B10, _B5),
        step9.compare_populations(_B10, _B5),
        step9.validate_feature_definitions(_B10, _B5),
        {"B10": [], "B5": partial["missing_artifacts"]})
    assert status["status"] in (step9.INVALID, step9.INSUFFICIENT)
    assert any("missing" in r for r in status["blocking_reasons"])


@check("test_14_checksums_are_recorded_for_every_required_artifact")
def _t14():
    for run in (_B10, _B5):
        assert set(run["checksums"]) == set(step9.REQUIRED_ARTIFACTS), run["label"]
        assert not run["missing_artifacts"], run["missing_artifacts"]
        for rel, digest in run["checksums"].items():
            assert digest and len(digest) == 64, (run["label"], rel)
            recomputed = step9.sha256(os.path.join(run["run_dir"], rel))
            assert recomputed == digest, (run["label"], rel)
    assert step9.sha256(os.path.join(HERE, "does_not_exist")) is None


@check("test_15_the_status_is_provisional_and_says_why")
def _t15():
    report = json.load(io.open(REPORT_JSON, encoding="utf-8"))
    assert report["final_status"] == step9.PROVISIONAL, report["final_status"]
    assert not report["status_reasons"]["blocking_reasons"], \
        report["status_reasons"]["blocking_reasons"]
    assert report["status_reasons"]["provisional_reasons"], "no reason recorded"
    assert any("population" in r for r in
               report["status_reasons"]["provisional_reasons"])


@check("test_16_the_paired_evaluation_uses_the_common_population_only")
def _t16():
    report = json.load(io.open(REPORT_JSON, encoding="utf-8"))
    head = report["headline_metrics"]
    assert "B5_paired" in head, "no paired evaluation was produced"
    assert head["B5_paired"]["samples"] == head["B10"]["samples"] == 17838
    paired = json.load(io.open(os.path.join(STEP9_DIR,
                                            "b5_paired_test_metrics.json"),
                               encoding="utf-8"))
    assert paired["paired_on_common_population"] is True
    assert paired["samples"] == 17838
    assert paired["checkpoint_sha256"]
    assert "No model was fitted" in paired["inference_only"]


@check("test_17_every_step9_output_stays_out_of_the_official_run_directory")
def _t17():
    report = json.load(io.open(REPORT_JSON, encoding="utf-8"))
    official = os.path.abspath(B10_DIR)
    comparison = os.path.abspath(B5_DIR)
    for rel in report["artifacts_written"]:
        absolute = os.path.abspath(os.path.join(HERE, rel))
        assert not absolute.startswith(official), rel
        assert not absolute.startswith(comparison), rel
    for name in os.listdir(STEP9_DIR):
        assert not os.path.abspath(
            os.path.join(STEP9_DIR, name)).startswith(official)


@check("test_18_the_official_b10_run_is_byte_identical")
def _t18():
    frozen = json.load(io.open(FREEZE, encoding="utf-8"))
    changed = []
    for rel, record in frozen["files"].items():
        path = os.path.join(B10_DIR, rel)
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b""):
                digest.update(chunk)
        if digest.hexdigest() != record["sha256"]:
            changed.append(rel)
    assert not changed, changed
    final = _B10["summary"]
    assert final["test"]["macro_f1"] == 0.4229
    assert final["approved_feature_strategy"] == "OPTION_B_10_FEATURE"


@check("test_19_no_strategy_was_promoted_by_this_report")
def _t19():
    from src.governance import phase1_gate as gate
    report = json.load(io.open(REPORT_JSON, encoding="utf-8"))
    assert report["promotion"]["b5_promoted"] is False
    assert report["promotion"]["official_strategy_unchanged"] is True
    assert gate.evaluate()["selected_strategy"] == "OPTION_B_10_FEATURE"
    record = json.load(io.open(gate.STRATEGY_PATH, encoding="utf-8"))
    assert record["selected_option"] == "OPTION_B_10_FEATURE"
    # The analysis module must not be able to approve anything.
    source = io.open(os.path.join(HERE, "src", "analysis",
                                  "step9_comparison.py"), encoding="utf-8").read()
    import ast
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call):
            name = (node.func.attr if isinstance(node.func, ast.Attribute)
                    else getattr(node.func, "id", None))
            assert name not in ("record_strategy", "approve",
                                "record_label_decision"), name


@check("test_20_the_reports_exist_and_carry_the_serve_finding")
def _t20():
    assert os.path.exists(REPORT_JSON)
    markdown = os.path.join(HERE, "reports", "step9_b5_vs_b10_comparison.md")
    assert os.path.exists(markdown)
    body = io.open(markdown, encoding="utf-8").read()
    assert "PROVISIONAL_COMPARISON" in body
    assert "發短球" in body and "發長球" in body
    assert "no hit coordinate for any serve" in body
    assert "does not choose" in body


@check("test_21_no_partition_leakage_inside_either_run")
def _t21():
    for run in (_B10, _B5):
        leak = step9.audit_partition_leakage(run)
        assert leak["clean"] is True, (run["label"], leak)
        assert sum(leak["sample_id_overlap"].values()) == 0
        assert sum(leak["match_overlap"].values()) == 0
        assert sum(leak["rally_overlap"].values()) == 0
        # TEST must share no player with TRAIN or VALIDATION; TRAIN/VAL may.
        assert leak["player_overlap"]["test_train"] == 0, run["label"]
        assert leak["player_overlap"]["test_val"] == 0, run["label"]
        assert leak["player_overlap"]["train_val"] > 0, \
            "the known two-component limitation vanished; check the split"


@check("test_22_labels_are_unique_consistent_and_known")
def _t22():
    for run in (_B10, _B5):
        integrity = step9.audit_label_integrity(run)
        assert integrity["clean"] is True, (run["label"], integrity)
        assert integrity["repeated_sample_ids"] == 0
        assert integrity["conflicting_label_count"] == 0
        assert integrity["labels_not_in_class_map"] == []
        assert integrity["empty_labels"] == 0
        assert integrity["rows_checked"] == sum(
            v["samples"] for v in
            run["summary"]["split_statistics"]["per_partition"].values())


@check("test_23_the_stored_vectors_can_be_rebuilt_exactly")
def _t23():
    """
    Training/inference consistency. A drift here would mean the model was fitted on
    numbers the adapter no longer produces, and every metric would describe a feature
    space that has quietly moved.
    """
    for run in (_B10, _B5):
        rebuilt = step9.verify_feature_reconstruction(run, limit=400)
        assert rebuilt["value_mismatches"] == 0, (run["label"], rebuilt["examples"])
        assert rebuilt["not_reproducible"] == 0, run["label"]
        assert rebuilt["identical"] is True, run["label"]
        assert rebuilt["test_rows_compared"] == 400


@check("test_24_normalised_matrices_sum_to_one_per_supported_row")
def _t24():
    normalised = step9.normalise_matrix(_B10["summary"]["test"])
    labels = normalised["labels"]
    assert labels == [c["label"] for c in _B10["class_map"]["classes"]]
    assert len(normalised["matrix"]) == len(labels)
    for label, row in zip(labels, normalised["matrix"]):
        if all(v is None for v in row):
            assert label in normalised["zero_support_rows"]
            continue
        # Cells are rounded to 6 decimal places, so a row of n cells can drift by up
        # to n*5e-7 from exactly 1. The tolerance tracks the rounding actually applied
        # rather than a figure that happens to pass for the wide rows.
        tolerance = len(row) * 5e-7 + 1e-9
        assert abs(sum(row) - 1.0) <= tolerance, (label, sum(row))
    # A zero-support row is null, never 0.0 - 0.0 would read as "predicted nothing
    # correctly" rather than "was never present".
    assert sorted(normalised["zero_support_rows"]) == sorted(
        ["\u767c\u77ed\u7403", "\u767c\u9577\u7403"])


@check("test_25_predictions_are_generated_and_labelled_as_new_evidence")
def _t25():
    import csv as _csv
    report = json.load(io.open(REPORT_JSON, encoding="utf-8"))
    missing = report["missing_evidence"]
    assert "predictions_saved_by_the_original_runs" in missing
    assert "NEW evidence" in missing["resolution"]
    for name, expected in (("predictions_b10.csv", 17838),
                           ("predictions_b5_paired.csv", 17838)):
        path = os.path.join(STEP9_DIR, name)
        assert os.path.exists(path), name
        with io.open(path, encoding="utf-8") as handle:
            rows = list(_csv.DictReader(handle))
        assert len(rows) == expected, (name, len(rows))
        assert rows[0]["generated_by"] == "step9_comparison inference"
        assert rows[0]["true_label"] and rows[0]["predicted_label"]


@check("test_26_the_report_carries_every_required_section")
def _t26():
    body = io.open(os.path.join(HERE, "reports",
                                "step9_b5_vs_b10_comparison.md"),
                   encoding="utf-8").read()
    for heading in ("Executive summary", "Protocol audit", "Label-policy audit",
                    "Population audit", "Feature-definition validation",
                    "Per-class metrics", "Confusion matrices",
                    "Partition-leakage audit", "Label-integrity audit",
                    "Training/inference feature consistency", "Missing evidence",
                    "Reproducibility and checksums", "Badminton-task validity",
                    "Limitations", "Test commands and results", "Final status"):
        assert heading in body, heading


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    print("NOTE: this runner has no skip state; a skipped count cannot be measured.")
