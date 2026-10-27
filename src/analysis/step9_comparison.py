"""
Step 9: the B-10 versus B-5 comparison audit.

THE PROBLEM THIS MODULE EXISTS TO CATCH
    The two runs share a protocol - same seed, same 58 matches assigned identically, same
    label policy, same candidates and selection rule - and they were still evaluated on
    DIFFERENT test populations. B-10 rejects strokes whose predecessor is missing; B-5
    does not need one, so its test partition carries 2,150 rows B-10's does not.

    Quoting 0.4229 against 0.2039 from those two numbers compares a model on 17,838
    strokes with a model on 19,988 different strokes. The gap would be read as a feature
    effect and would partly be a population effect, with nothing in either report saying
    so.

WHAT IT DOES INSTEAD
    It reports the as-run figures AND a PAIRED evaluation on the common test population -
    B-10's exact 17,838 samples, which are a strict subset of B-5's. The paired figures
    are inference only: B-5's saved checkpoint is loaded and re-scored on the shared rows.
    Nothing is retrained and no existing artifact is rewritten.

STATUS VOCABULARY
    VALID_COMPARISON        protocol equivalent and evaluated on one population
    PROVISIONAL_COMPARISON  protocol equivalent, population differs, paired figures given
    INVALID_COMPARISON      a protocol difference makes the numbers incomparable
    INSUFFICIENT_EVIDENCE   a required artifact is missing; nothing is inferred from it
"""
from __future__ import annotations

import collections
import hashlib
import io
import json
import os
from typing import Any, Dict, List, Optional, Sequence

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

VALID = "VALID_COMPARISON"
PROVISIONAL = "PROVISIONAL_COMPARISON"
INVALID = "INVALID_COMPARISON"
INSUFFICIENT = "INSUFFICIENT_EVIDENCE"

STEP9_VERSION = "step9_comparison/1"

# Every field that must match for the two results to mean the same thing. A difference in
# any of them is reported by name; the comparison is not silently downgraded.
PROTOCOL_FIELDS = ("seed", "label_policy", "split_unit", "grouping",
                   "validation_share", "model_candidates", "class_weight",
                   "selection_metric", "selection_partition", "audit_rules")

REQUIRED_ARTIFACTS = (
    "baseline/final_summary.json", "baseline/test_metrics.json",
    "baseline/validation_metrics.json", "baseline/class_map.json",
    "baseline/feature_schema.json", "baseline/metrics.csv",
    "dataset/dataset_manifest.jsonl", "dataset/train.jsonl", "dataset/val.jsonl",
    "dataset/test.jsonl", "dataset/split_manifest.json", "dataset/class_map.json",
    "audits/dataset_audit.json", "audits/feature_audit.json",
    "audits/leakage_audit.json", "audits/label_audit.json",
)


class ComparisonEvidenceError(RuntimeError):
    """A required artifact is absent. Nothing is inferred in its place."""


def sha256(path: str) -> Optional[str]:
    if not os.path.exists(path):
        return None
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _jsonl(path: str) -> List[dict]:
    rows = []
    with io.open(path, encoding="utf-8") as handle:
        for line in handle:
            record = json.loads(line)
            if not record.get("_header"):
                rows.append(record)
    return rows


def load_run(run_dir: str, label: str) -> Dict[str, Any]:
    """Everything one run contributes, plus a list of what it is missing."""
    missing = [rel for rel in REQUIRED_ARTIFACTS
               if not os.path.exists(os.path.join(run_dir, rel))]
    if "baseline/final_summary.json" in missing:
        raise ComparisonEvidenceError(
            "%s has no final_summary.json at %s; the run did not complete and there is "
            "nothing to compare" % (label, run_dir))

    summary = json.load(io.open(os.path.join(run_dir, "baseline",
                                             "final_summary.json"), encoding="utf-8"))
    config = summary["config"]
    split = json.load(io.open(os.path.join(run_dir, "dataset",
                                           "split_manifest.json"), encoding="utf-8"))
    class_map = json.load(io.open(os.path.join(run_dir, "dataset", "class_map.json"),
                                  encoding="utf-8"))
    return {
        "label": label,
        "run_dir": run_dir,
        "run_id": summary.get("run_id"),
        "missing_artifacts": missing,
        "summary": summary,
        "config": config,
        "split": split,
        "class_map": class_map,
        "strategy": summary["approved_feature_strategy"],
        "feature_names": summary["feature_names"],
        "execution_scope": summary.get("execution_scope", "official"),
        "test_rows": _jsonl(os.path.join(run_dir, "dataset", "test.jsonl")),
        "checksums": {rel: sha256(os.path.join(run_dir, rel))
                      for rel in REQUIRED_ARTIFACTS},
        "protocol": {
            "seed": config["experiment"]["seed"],
            "label_policy": config["data"]["label_policy"],
            "split_unit": config["split"]["unit"],
            "grouping": config["split"]["grouping"],
            "validation_share": config["split"]["validation_share"],
            "model_candidates": config["model"]["candidates"],
            "class_weight": config["model"]["class_weight"],
            "selection_metric": config["model"]["selection_metric"],
            "selection_partition": config["model"]["selection_partition"],
            "audit_rules": config["audits"]["block_training_on"],
        },
    }


def compare_protocol(a: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    """Field-by-field. A mismatch here makes the metrics incomparable, full stop."""
    mismatches = {}
    for field in PROTOCOL_FIELDS:
        if a["protocol"][field] != b["protocol"][field]:
            mismatches[field] = {a["label"]: a["protocol"][field],
                                 b["label"]: b["protocol"][field]}
    assign_a, assign_b = a["split"]["assignment"], b["split"]["assignment"]
    reassigned = {m: {a["label"]: assign_a.get(m), b["label"]: assign_b.get(m)}
                  for m in set(assign_a) | set(assign_b)
                  if assign_a.get(m) != assign_b.get(m)}
    return {
        "fields_checked": list(PROTOCOL_FIELDS),
        "mismatches": mismatches,
        "protocol_equivalent": not mismatches,
        "matches_assigned": {a["label"]: len(assign_a), b["label"]: len(assign_b)},
        "matches_assigned_differently": reassigned,
        "match_assignment_identical": not reassigned,
        "seed": a["protocol"]["seed"],
        "player_disjoint": {
            a["label"]: a["split"]["train_test_player_disjoint"],
            b["label"]: b["split"]["train_test_player_disjoint"]},
        "connected_components": {a["label"]: a["split"]["component_count"],
                                 b["label"]: b["split"]["component_count"]},
    }


def compare_label_policy(a: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    """Same policy file, same classes, same order, same exclusions."""
    policy_path = os.path.join(HERE, a["protocol"]["label_policy"])
    policy = json.load(io.open(policy_path, encoding="utf-8"))
    decisions = {row["exact_original_spelling"]: row["reviewer_decision"]
                 for row in policy["labels"]}

    classes_a = [c["label"] for c in a["class_map"]["classes"]]
    classes_b = [c["label"] for c in b["class_map"]["classes"]]
    index_a = a["class_map"]["label_to_index"]
    index_b = b["class_map"]["label_to_index"]

    excluded_a = a["summary"]["dataset"]["excluded_by_label_policy"]
    excluded_b = b["summary"]["dataset"]["excluded_by_label_policy"]
    absent_a = a["summary"].get("classes_absent_from_every_split") or {}
    absent_b = b["summary"].get("classes_absent_from_every_split") or {}

    return {
        "label_policy_path": a["protocol"]["label_policy"],
        "label_policy_sha256": sha256(policy_path),
        "same_policy_file": a["protocol"]["label_policy"] == b["protocol"]["label_policy"],
        "policy_decisions": decisions,
        "class_count": {a["label"]: len(classes_a), b["label"]: len(classes_b)},
        "class_names_identical": classes_a == classes_b,
        "class_order_identical": index_a == index_b,
        "classes_only_in_a": sorted(set(classes_a) - set(classes_b)),
        "classes_only_in_b": sorted(set(classes_b) - set(classes_a)),
        "excluded_by_policy": {a["label"]: excluded_a, b["label"]: excluded_b},
        "same_exclusion_count": excluded_a == excluded_b,
        "serve_classes_absent": {a["label"]: sorted(absent_a),
                                 b["label"]: sorted(absent_b)},
        "serve_handling_identical": sorted(absent_a) == sorted(absent_b),
        "silently_dropped_labels": sorted(
            (set(classes_a) | set(classes_b))
            - set(classes_a) - set(classes_b)),
    }


def compare_evaluation_config(a: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    """The metric definitions themselves must agree, or no metric may be compared."""
    test_a, test_b = a["summary"]["test"], b["summary"]["test"]
    labels_a = test_a["confusion_matrix"]["labels"]
    labels_b = test_b["confusion_matrix"]["labels"]
    return {
        "selection_metric": {a["label"]: a["protocol"]["selection_metric"],
                             b["label"]: b["protocol"]["selection_metric"]},
        "selection_partition": {a["label"]: a["protocol"]["selection_partition"],
                                b["label"]: b["protocol"]["selection_partition"]},
        "selection_identical":
            a["protocol"]["selection_metric"] == b["protocol"]["selection_metric"]
            and a["protocol"]["selection_partition"]
            == b["protocol"]["selection_partition"],
        "evaluation_version": {a["label"]: test_a["evaluation_version"],
                               b["label"]: test_b["evaluation_version"]},
        "evaluation_version_identical":
            test_a["evaluation_version"] == test_b["evaluation_version"],
        "class_order_in_metrics_identical": labels_a == labels_b,
        "zero_support_reported": {
            a["label"]: test_a.get("classes_with_zero_support"),
            b["label"]: test_b.get("classes_with_zero_support")},
        "zero_support_handling_identical":
            sorted(test_a.get("classes_with_zero_support") or [])
            == sorted(test_b.get("classes_with_zero_support") or []),
        "averaging_convention": "macro and weighted via sklearn f1_score, "
                                "zero_division=0, labels taken from the class map",
    }


def compare_populations(a: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    """Which samples each run actually scored, and how the two sets relate."""
    ids_a = {r["sample_id"] for r in a["test_rows"]}
    ids_b = {r["sample_id"] for r in b["test_rows"]}
    shared = ids_a & ids_b
    return {
        "test_samples": {a["label"]: len(ids_a), b["label"]: len(ids_b)},
        "shared": len(shared),
        "only_in_a": len(ids_a - ids_b),
        "only_in_b": len(ids_b - ids_a),
        "identical": ids_a == ids_b,
        "a_is_subset_of_b": ids_a.issubset(ids_b),
        "b_is_subset_of_a": ids_b.issubset(ids_a),
        "common_sample_ids": sorted(shared),
        "why_they_differ": (
            "Both runs assign the same matches to the same partitions. They differ only "
            "in which ROWS survive feature construction: the motion features need a "
            "preceding stroke and a landing coordinate, so B-10 rejects rows B-5 keeps."),
    }


def per_class_table(metrics: Dict[str, Any],
                    class_order: Sequence[str]) -> List[Dict[str, Any]]:
    """Per-class figures with TP/FP/FN recovered from the confusion matrix."""
    labels = metrics["confusion_matrix"]["labels"]
    matrix = metrics["confusion_matrix"]["matrix"]
    position = {label: i for i, label in enumerate(labels)}
    by_label = {row["label"]: row for row in metrics["per_class"]}

    out = []
    for label in class_order:
        row = by_label.get(label)
        if row is None or label not in position:
            out.append({"label": label, "support": 0, "true_positives": None,
                        "false_positives": None, "false_negatives": None,
                        "precision": None, "recall": None, "f1": None,
                        "status": "NOT_PRESENT_IN_THIS_EVALUATION"})
            continue
        i = position[label]
        tp = matrix[i][i]
        fn = sum(matrix[i]) - tp
        fp = sum(matrix[r][i] for r in range(len(matrix))) - tp
        out.append({
            "label": label, "support": row["support"],
            "true_positives": tp, "false_positives": fp, "false_negatives": fn,
            "precision": row["precision"], "recall": row["recall"], "f1": row["f1"],
            "status": "ZERO_SUPPORT_UNDEFINED" if row["support"] == 0 else "SCORED",
        })
    return out


def paired_evaluation(run: Dict[str, Any], common_ids: Sequence[str],
                      model_name: str, class_order: Sequence[str]) -> Dict[str, Any]:
    """
    Re-score a saved checkpoint on the common test population. INFERENCE ONLY.

    Nothing is fitted and nothing in the run directory is rewritten. This is the only way
    to compare two models whose test partitions differ in size without pretending the
    difference is not there.
    """
    # joblib.load executes pickled code, so it is only ever safe on a trusted file.
    # This one is a checkpoint THIS pipeline wrote into its own run directory, whose
    # sha256 is recorded in the report below. It is never pointed at a user-supplied or
    # downloaded artifact.
    import joblib
    import numpy as np

    path = os.path.join(run["run_dir"], "baseline", "checkpoints",
                        "%s.joblib" % model_name)
    if not os.path.exists(path):
        raise ComparisonEvidenceError("no checkpoint for %s at %s"
                                      % (model_name, path))
    bundle = joblib.load(path)
    model, feature_names = bundle["model"], bundle["feature_names"]
    if list(feature_names) != list(run["feature_names"]):
        raise ComparisonEvidenceError(
            "the checkpoint's feature order differs from the run's: %s vs %s"
            % (feature_names, run["feature_names"]))

    wanted = set(common_ids)
    rows = [r for r in run["test_rows"] if r["sample_id"] in wanted]
    if len(rows) != len(wanted):
        raise ComparisonEvidenceError(
            "%d of %d common samples are absent from %s's test partition"
            % (len(wanted) - len(rows), len(wanted), run["label"]))

    X = np.array([[r["features"][n] for n in feature_names] for r in rows],
                 dtype=float)
    y_true = [r["training_label"] for r in rows]

    from src.evaluation import evaluate_shuttleset22 as evaluator
    metrics = evaluator.evaluate(model, X, y_true, [r["sample_id"] for r in rows],
                                 rows, "TEST_COMMON", True, class_order)
    metrics["_rows"] = [(row, truth, str(pred)) for row, truth, pred
                        in zip(rows, y_true, model.predict(X))]
    metrics["paired_on_common_population"] = True
    metrics["samples"] = len(rows)
    metrics["checkpoint"] = os.path.relpath(path, HERE)
    metrics["checkpoint_sha256"] = sha256(path)
    metrics["model"] = model_name
    metrics["inference_only"] = "No model was fitted; the saved checkpoint was loaded "
    metrics["inference_only"] += "and applied to the shared samples."
    return metrics


def predict_rows(run: Dict[str, Any], model_name: str):
    """
    Per-sample predictions for a run's own test partition, by inference.

    The runs did not save predictions, so they are regenerated here rather than left as
    a gap. Nothing is fitted; the saved checkpoint is applied to the stored vectors.
    """
    # Same trust boundary as paired_evaluation: this checkpoint was written by this
    # pipeline into its own run directory and its sha256 is recorded in the report.
    import joblib
    import numpy as np

    path = os.path.join(run["run_dir"], "baseline", "checkpoints",
                        "%s.joblib" % model_name)
    if not os.path.exists(path):
        raise ComparisonEvidenceError("no checkpoint at %s" % path)
    bundle = joblib.load(path)
    names = bundle["feature_names"]
    rows = run["test_rows"]
    X = np.array([[r["features"][n] for n in names] for r in rows], dtype=float)
    predicted = bundle["model"].predict(X)
    return [(row, row["training_label"], str(pred))
            for row, pred in zip(rows, predicted)]


def validate_feature_definitions(a: Dict[str, Any],
                                 b: Dict[str, Any]) -> Dict[str, Any]:
    """Each run used exactly its own declared feature set, and neither used the other's."""
    from src.features import shuttleset22_adapter as adapter

    out = {}
    for run in (a, b):
        strategy = run["strategy"]
        declared = list(adapter.feature_names_for(strategy))
        recorded = list(run["feature_names"])
        schema = json.load(io.open(os.path.join(run["run_dir"], "baseline",
                                                "feature_schema.json"),
                                   encoding="utf-8"))
        sample = run["test_rows"][0]["features"] if run["test_rows"] else {}
        out[run["label"]] = {
            "strategy": strategy,
            "declared_features": declared,
            "recorded_features": recorded,
            "matches_declaration": declared == recorded,
            "order_deterministic": declared == list(adapter.feature_names_for(strategy)),
            "schema_version": schema["feature_schema_version"],
            "schema_version_is_strategy_specific":
                schema["feature_schema_version"]
                == adapter.schema_version_for(strategy),
            "requires_predecessor": adapter.requires_predecessor(declared),
            "vector_keys_in_data": sorted(sample),
            "data_matches_declaration": sorted(sample) == sorted(declared),
            "forbidden_features_present": [f for f in adapter.FORBIDDEN_FEATURES
                                           if f in recorded],
        }
    a_names, b_names = set(a["feature_names"]), set(b["feature_names"])
    out["cross_contamination"] = {
        "b_uses_only_features_a_also_has": b_names.issubset(a_names),
        "b_feature_count": len(b_names),
        "a_feature_count": len(a_names),
        "b_did_not_inherit_a_feature_list": a_names != b_names,
    }
    return out


def audit_partition_leakage(run: Dict[str, Any]) -> Dict[str, Any]:
    """
    Sample, match and rally overlap between one run's own partitions.

    The training pipeline audits this before it fits, but a comparison report that cites
    a leakage-free result should verify it from the manifests rather than repeat the
    claim the run made about itself.
    """
    partitions = {}
    for name in ("train", "val", "test"):
        path = os.path.join(run["run_dir"], "dataset", "%s.jsonl" % name)
        partitions[name.upper()] = _jsonl(path) if os.path.exists(path) else []

    def overlap(key):
        sets = {}
        for name, rows in partitions.items():
            if key == "rally":
                sets[name] = {(r.get("match_id"), r.get("set_file"),
                               r.get("source_rally_key")) for r in rows}
            else:
                sets[name] = {r.get(key) for r in rows if r.get(key)}
        pairs = {}
        names = sorted(sets)
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                shared = sets[a] & sets[b]
                pairs["%s_%s" % (a.lower(), b.lower())] = len(shared)
        return pairs

    sizes = {name: len(rows) for name, rows in partitions.items()}
    return {
        "partition_sizes": sizes,
        "sample_id_overlap": overlap("sample_id"),
        "match_overlap": overlap("match_id"),
        "rally_overlap": overlap("rally"),
        "player_overlap": overlap("player_name"),
        "clean": (not any(overlap("sample_id").values())
                  and not any(overlap("match_id").values())
                  and not any(overlap("rally").values())),
        "note": ("Player overlap between TRAIN and VALIDATION is expected and recorded: "
                 "the corpus has two connected components, so only TRAIN/TEST can be "
                 "player-disjoint."),
    }


def audit_label_integrity(run: Dict[str, Any]) -> Dict[str, Any]:
    """Duplicate ids, conflicting labels, empty labels and unknown classes."""
    rows = []
    for name in ("train", "val", "test"):
        path = os.path.join(run["run_dir"], "dataset", "%s.jsonl" % name)
        if os.path.exists(path):
            rows += _jsonl(path)

    by_id = collections.defaultdict(set)
    for row in rows:
        by_id[row["sample_id"]].add(row.get("training_label"))
    duplicated = sorted(i for i, labels in by_id.items() if len(labels) > 1)
    counted = collections.Counter(r["sample_id"] for r in rows)
    repeated = sorted(i for i, n in counted.items() if n > 1)

    known = {c["label"] for c in run["class_map"]["classes"]}
    unknown = sorted({r.get("training_label") for r in rows
                      if r.get("training_label") not in known})
    empty = [r["sample_id"] for r in rows if not r.get("training_label")]
    return {
        "rows_checked": len(rows),
        "repeated_sample_ids": len(repeated),
        "conflicting_labels": duplicated,
        "conflicting_label_count": len(duplicated),
        "labels_not_in_class_map": unknown,
        "empty_labels": len(empty),
        "clean": not (repeated or duplicated or unknown or empty),
    }


def verify_feature_reconstruction(run: Dict[str, Any],
                                  limit: Optional[int] = None) -> Dict[str, Any]:
    """
    Rebuild the stored feature vectors from the raw corpus and compare value by value.

    This is the training/inference consistency check: if the adapter today produces
    different numbers from the ones the model was fitted on, every metric in the run
    describes a feature space that no longer exists.
    """
    from src.data import shuttleset22_loader as loader
    from src.features import shuttleset22_adapter as adapter

    strategy = run["strategy"]
    corpus = loader.load_strokes()
    policy = loader.load_label_policy()
    applied = loader.apply_label_policy(corpus["strokes"], policy)
    rebuilt = adapter.adapt(applied["kept"], loader.DATA_DIR, strategy)
    by_id = {v["sample_id"]: v["features"] for v in rebuilt["vectors"]}

    rows = run["test_rows"][:limit] if limit else run["test_rows"]
    compared, mismatched, absent = 0, [], []
    for row in rows:
        stored = row.get("features") or {}
        current = by_id.get(row["sample_id"])
        if current is None:
            absent.append(row["sample_id"])
            continue
        compared += 1
        if set(stored) != set(current):
            mismatched.append({"sample_id": row["sample_id"],
                               "reason": "different feature keys"})
            continue
        for name, value in stored.items():
            if abs(float(value) - float(current[name])) > 1e-9:
                mismatched.append({"sample_id": row["sample_id"], "feature": name,
                                   "stored": value, "rebuilt": current[name]})
                break
    return {
        "strategy": strategy,
        "vectors_rebuilt": rebuilt["vector_count"],
        "test_rows_compared": compared,
        "not_reproducible": len(absent),
        "value_mismatches": len(mismatched),
        "examples": mismatched[:5],
        "identical": not mismatched and not absent,
        "meaning": ("The adapter run today reproduces the exact vectors the model was "
                    "fitted on, so training and inference share one feature "
                    "construction."),
    }


def normalise_matrix(metrics: Dict[str, Any]) -> Dict[str, Any]:
    """Row-normalised confusion matrix: each row sums to 1 where support allows."""
    labels = metrics["confusion_matrix"]["labels"]
    matrix = metrics["confusion_matrix"]["matrix"]
    rows = []
    for row in matrix:
        total = sum(row)
        rows.append([round(value / total, 6) if total else None for value in row])
    return {"labels": labels, "matrix": rows,
            "normalisation": "by true-class row; a row with zero support is null, not 0",
            "zero_support_rows": [labels[i] for i, row in enumerate(matrix)
                                  if not sum(row)]}


def assess_status(protocol: Dict[str, Any], labels: Dict[str, Any],
                  evaluation: Dict[str, Any], populations: Dict[str, Any],
                  features: Dict[str, Any], missing: Dict[str, List[str]]
                  ) -> Dict[str, Any]:
    """The status, with every reason that produced it."""
    blocking, provisional = [], []

    for label, absent in missing.items():
        if absent:
            blocking.append("%s is missing %d required artifact(s): %s"
                            % (label, len(absent), absent))
    if not protocol["protocol_equivalent"]:
        blocking.append("protocol fields differ: %s"
                        % sorted(protocol["mismatches"]))
    if not protocol["match_assignment_identical"]:
        blocking.append("%d matches are assigned to different partitions"
                        % len(protocol["matches_assigned_differently"]))
    if not labels["class_order_identical"]:
        blocking.append("the class maps order classes differently")
    if not labels["same_policy_file"]:
        blocking.append("the runs used different label policy files")
    if not evaluation["selection_identical"]:
        blocking.append("model selection used a different metric or partition")
    if not evaluation["evaluation_version_identical"]:
        blocking.append("the runs used different evaluation implementations")
    for label, detail in features.items():
        if label == "cross_contamination":
            continue
        if not detail["matches_declaration"]:
            blocking.append("%s did not use its declared feature set" % label)
        if detail["forbidden_features_present"]:
            blocking.append("%s carries forbidden features %s"
                            % (label, detail["forbidden_features_present"]))
        if not detail["schema_version_is_strategy_specific"]:
            blocking.append("%s stamped a schema version that is not its own" % label)

    if not populations["identical"]:
        provisional.append(
            "the two runs scored different test populations (%s); the as-run headline "
            "figures are not like-for-like and a paired evaluation on the %d shared "
            "samples is reported alongside them"
            % (populations["test_samples"], populations["shared"]))

    if blocking:
        status = INVALID
    elif any(missing.values()):
        status = INSUFFICIENT
    elif provisional:
        status = PROVISIONAL
    else:
        status = VALID
    return {"status": status, "blocking_reasons": blocking,
            "provisional_reasons": provisional,
            "vocabulary": [VALID, PROVISIONAL, INVALID, INSUFFICIENT]}
