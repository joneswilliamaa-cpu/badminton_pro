"""
Train and benchmark badminton stroke classifiers — behind a gate that is currently shut.

WHAT THIS MODULE IS
    The complete supervised pipeline: three estimators, a validation-only selection, one
    untouched test evaluation, a versioned artefact and a registry entry. It reads the
    FROZEN dataset and never rebuilds it.

    On this build the gate is shut. `TRAINING_ELIGIBLE = 0`, so **no estimator is
    constructed and `.fit` is never reached**. That is a result, not a failure: the
    pipeline exists and refuses to run, and `_FIT_CALLS` stays at zero as runtime proof
    rather than as a claim.

WHY THE FIT IS BEHIND ONE FUNCTION
    Every `.fit` in this module lives in `_fit_estimator`, which raises unless it is
    handed an open gate. A test walks the AST to confirm no other function fits anything,
    and a second test calls `train_all()` and asserts the module-level call counter did
    not move. A source scan alone would not notice a fit reached through a lambda.

THE TWO THINGS A TRAINING PIPELINE MUST NOT DO, AND HOW EACH IS PREVENTED
    Learn from an identifier — `feature_matrix` admits ONLY the live feature schema's
    names, and every identifier it drops is listed in `excluded_identifiers` rather than
    silently absent. `dataset` is among them, so no model can learn dataset -> label.

    Learn from its own output — the target comes from `project_training_label` and
    nothing writes `classification_label` into it. With no approved mapping, every
    `project_training_label` is None, which is the first reason there is nothing to fit.

WHAT IT DOES NOT DECIDE
    Activation, production validation, thresholds and taxonomy state. A trained model
    would be `TRAINED_NOT_ACTIVATED`; those gates are read from their own services and
    reported separately.
"""
from __future__ import annotations

import datetime
import io
import json
import os
import platform
import sys
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from streamlit_app.services import stroke_dataset_service as SDS       # noqa: E402
from streamlit_app.services import stroke_service as STK               # noqa: E402
from streamlit_app.services import stroke_training_set_service as TS   # noqa: E402

SERVICE_VERSION = "stroke_model_training_service/1"

EVALUATION_PATH = os.path.join(ROOT, "STROKE_MODEL_EVALUATION.json")
COMPARISON_PATH = os.path.join(ROOT, "STROKE_MODEL_COMPARISON.json")
ARTIFACT_PATH = os.path.join(ROOT, "STROKE_MODEL_ARTIFACT_MANIFEST.json")

# ==================================================================== estimators
LOGISTIC_REGRESSION = "LOGISTIC_REGRESSION"
RANDOM_FOREST = "RANDOM_FOREST"
XGBOOST = "XGBOOST"
ESTIMATORS = (LOGISTIC_REGRESSION, RANDOM_FOREST, XGBOOST)

# The import each estimator needs, and the package that provides it. Availability is
# MEASURED by importing, never assumed from a name.
ESTIMATOR_PACKAGE = {
    LOGISTIC_REGRESSION: "sklearn",
    RANDOM_FOREST: "sklearn",
    XGBOOST: "xgboost",
}

AVAILABLE = "AVAILABLE"
UNAVAILABLE = "UNAVAILABLE"

TRAINED = "TRAINED"
NOT_ATTEMPTED = "NOT_ATTEMPTED"
BLOCKED = "BLOCKED"
ESTIMATOR_STATES = (TRAINED, NOT_ATTEMPTED, BLOCKED, UNAVAILABLE)

NOT_EVALUATED = "NOT_EVALUATED"
NOT_CHECKED = "NOT_CHECKED"

# Deterministic, and recorded rather than tuned. A seed is provenance: it says the run
# can be repeated, not that any value was chosen by measuring an outcome.
RANDOM_SEED = 20260910

# How close two validation macro-F1 scores must be to count as tied. DECLARED, not
# fitted: it is a reporting rule about what "close" means, and a tie is reported rather
# than broken because the evaluation policy declares no tie-breaker.
TIE_EPSILON = 0.005

# Small, declared, deterministic configurations. No search is performed: no approved
# search policy exists, and a grid chosen here would be a hyperparameter decision made
# by this process. Every value is a library default or an explicit determinism setting.
BASELINE_CONFIG = {
    LOGISTIC_REGRESSION: {
        "estimator": "sklearn.linear_model.LogisticRegression",
        "max_iter": 1000,
        "multi_class_handling": "library default (multinomial where supported)",
        "class_weight": None,
        "random_state": RANDOM_SEED,
        "preprocessing": "sklearn.preprocessing.StandardScaler inside a Pipeline, so "
                         "fit_transform touches TRAIN only",
        "config_origin": "DECLARED_BASELINE",
        "why_max_iter": "the library default of 100 does not converge on scaled "
                        "features and emits a convergence warning; 1000 is a "
                        "termination bound, not a fitted value",
    },
    RANDOM_FOREST: {
        "estimator": "sklearn.ensemble.RandomForestClassifier",
        "n_estimators": 300,
        "max_depth": None,
        "min_samples_leaf": 1,
        "class_weight": None,
        "n_jobs": 1,
        "random_state": RANDOM_SEED,
        "config_origin": "DECLARED_BASELINE",
        "why_n_jobs_one": "thread count changes floating-point reduction order, so a "
                          "parallel forest is not bit-reproducible",
    },
    XGBOOST: {
        "estimator": "xgboost.XGBClassifier",
        "n_estimators": 300,
        "max_depth": 6,
        "learning_rate": 0.1,
        "tree_method": "hist",
        "n_jobs": 1,
        "class_weight": None,
        "class_weight_note": "XGBoost takes sample weights rather than a class_weight "
                             "argument. The field records the DECISION — no weighting — "
                             "so 'nothing is weighted' is assertable across all three.",
        "random_state": RANDOM_SEED,
        "config_origin": "DECLARED_BASELINE",
    },
}

# ==================================================================== the training gate
R_DATASET_READY = "DATASET_READY"
R_ELIGIBLE_ROWS = "TRAINING_ELIGIBLE_ROWS"
R_DOMAIN_APPROVED = "DOMAIN_APPROVED_ROWS"
R_TRAIN_ROWS = "TRAIN_ROWS"
R_VALIDATION_ROWS = "VALIDATION_ROWS"
R_TEST_ROWS = "TEST_ROWS"
R_SCHEMA = "FEATURE_SCHEMA_COMPATIBLE"
R_ISOLATION = "SPLIT_ISOLATION_VERIFIED"
R_POLICY = "EVALUATION_POLICY_APPROVED"
R_MANIFEST = "FREEZE_MANIFEST_CONSISTENT"

TRAINING_REQUIREMENTS = (
    (R_MANIFEST, "the frozen manifest matches what the services currently produce"),
    (R_DATASET_READY, "DATASET_READY is YES in the frozen manifest"),
    (R_ELIGIBLE_ROWS, "at least one training-eligible row"),
    (R_DOMAIN_APPROVED, "at least one row whose label mapping is domain-approved"),
    (R_TRAIN_ROWS, "a non-empty TRAIN partition"),
    (R_VALIDATION_ROWS, "a non-empty VALIDATION partition"),
    (R_TEST_ROWS, "a non-empty TEST partition"),
    (R_SCHEMA, "the matrix's feature schema version matches the live schema"),
    (R_ISOLATION, "no group appears in two partitions, on every checked key"),
    (R_POLICY, "an approved evaluation policy, or a policy that permits training "
               "without one"),
)

B_NO_ELIGIBLE_ROWS = "NO_ELIGIBLE_TRAINING_ROWS"
B_INSUFFICIENT_SPLIT = "INSUFFICIENT_SPLIT_DATA"
B_STALE_MANIFEST = "FREEZE_MANIFEST_STALE"
B_SCHEMA_MISMATCH = "FEATURE_SCHEMA_MISMATCH"
B_LEAKAGE = "SPLIT_LEAKAGE_DETECTED"
B_POLICY_NOT_APPROVED = "EVALUATION_POLICY_NOT_APPROVED"
B_DOMAIN_NOT_APPROVED = "DOMAIN_MAPPING_NOT_APPROVED"
B_DATASET_NOT_READY = "DATASET_NOT_READY"
B_FEATURE_LEAKAGE = "FEATURE_LEAKAGE"
TRAINING_BLOCKERS = (B_NO_ELIGIBLE_ROWS, B_INSUFFICIENT_SPLIT, B_STALE_MANIFEST,
                     B_SCHEMA_MISMATCH, B_LEAKAGE, B_POLICY_NOT_APPROVED,
                     B_DOMAIN_NOT_APPROVED, B_DATASET_NOT_READY, B_FEATURE_LEAKAGE)

REQUIREMENT_BLOCKER = {
    R_MANIFEST: B_STALE_MANIFEST,
    R_DATASET_READY: B_DATASET_NOT_READY,
    R_ELIGIBLE_ROWS: B_NO_ELIGIBLE_ROWS,
    R_DOMAIN_APPROVED: B_DOMAIN_NOT_APPROVED,
    R_TRAIN_ROWS: B_INSUFFICIENT_SPLIT,
    R_VALIDATION_ROWS: B_INSUFFICIENT_SPLIT,
    R_TEST_ROWS: B_INSUFFICIENT_SPLIT,
    R_SCHEMA: B_SCHEMA_MISMATCH,
    R_ISOLATION: B_LEAKAGE,
    R_POLICY: B_POLICY_NOT_APPROVED,
}

# ==================================================================== feature leakage
# Fields that identify a row and must never predict its label. `dataset` is the one that
# matters most: two datasets with different label mixes would let a model score well by
# learning which corpus a row came from.
IDENTIFIER_FIELDS = (
    "dataset", "dataset_version", "match_id", "set_id", "rally_id", "stroke_id",
    "video_digest", "analysis_id", "event_id", "peak_frame", "partition_key",
    "sample_id", "label", "source_label", "source_ground_truth_label",
    "project_training_label", "classification_label", "prediction", "predicted_class",
    "ground_truth", "ground_truth_label", "taxonomy_version", "mapping_version",
    "alignment_version", "feature_schema_version",
)

# ==================================================================== augmentation
NO_AUGMENTATION = "NO_AUGMENTATION"
AUGMENTATION_NOTE = (
    "No augmentation policy exists in this repository, so none is applied. No sample is "
    "synthesised, perturbed, interpolated or resampled, and no class is weighted: a "
    "weighting is a decision about which errors matter and belongs to an approved "
    "policy.")

# ==================================================================== registry
TRAINED_NOT_ACTIVATED = "TRAINED_NOT_ACTIVATED"
NO_MODEL = "NO_MODEL"
REGISTRY_STATES = (TRAINED_NOT_ACTIVATED, NO_MODEL)

# Counts reaching `_fit_estimator`. Runtime evidence that nothing was fitted, which a
# source scan cannot give: a fit reached through a lambda or a getattr would not appear
# as a `.fit(` call site.
_FIT_CALLS = 0

# How many times the TEST partition has been read. The held-out set earns its name by
# being read once; a counter is the only way to know, because a second read looks
# exactly like the first from inside the function that does it.
_TEST_READS = 0


def fit_calls() -> int:
    """How many times an estimator has been fitted in this process."""
    return _FIT_CALLS


def test_read_count() -> int:
    """How many times the TEST partition has been read in this process."""
    return _TEST_READS


def reset_test_reads() -> None:
    """Reset the test-read counter. For a fresh benchmark run, never mid-selection."""
    global _TEST_READS
    _TEST_READS = 0


def _read(path: str) -> Optional[dict]:
    if not os.path.exists(path):
        return None
    try:
        with io.open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):                            # pragma: no cover
        return None


# ==================================================================== environment
def environment() -> Dict[str, Any]:
    """
    Python and library versions, measured by import. Recorded so a repeated run can be
    compared against the one that produced a number.
    """
    versions: Dict[str, Any] = {}
    for package in ("sklearn", "numpy", "scipy", "joblib", "xgboost"):
        try:
            module = __import__(package)
            versions[package] = getattr(module, "__version__", "UNKNOWN")
        except Exception:                                    # noqa: BLE001
            versions[package] = UNAVAILABLE
    return {
        "service_version": SERVICE_VERSION,
        "python_version": platform.python_version(),
        "python_implementation": platform.python_implementation(),
        "platform": platform.platform(),
        "library_versions": versions,
        "random_seed": RANDOM_SEED,
        "dependency_manifest":
            "ABSENT — this repository declares no requirements.txt, pyproject.toml or "
            "environment.yml, so what counts as an accepted dependency can only be read "
            "off the installed interpreter.",
    }


def estimator_availability() -> Dict[str, Dict[str, Any]]:
    """
    Which estimators can actually be constructed here, measured by importing.

    XGBoost is not installed. It is reported UNAVAILABLE with the reason, and no other
    estimator is renamed to stand in for it — a Random Forest labelled XGBOOST would
    make every comparison in the report a fabrication.
    """
    out: Dict[str, Dict[str, Any]] = {}
    for name in ESTIMATORS:
        package = ESTIMATOR_PACKAGE[name]
        try:
            module = __import__(package)
            out[name] = {
                "state": AVAILABLE,
                "package": package,
                "package_version": getattr(module, "__version__", "UNKNOWN"),
                "reason": None,
            }
        except Exception as error:                           # noqa: BLE001
            out[name] = {
                "state": UNAVAILABLE,
                "package": package,
                "package_version": None,
                "reason": f"{package} is not importable in this interpreter "
                          f"({type(error).__name__}), and no dependency manifest exists "
                          f"in the repository that would authorise adding it. Installing "
                          f"it would change a runtime that is pinned to back existing "
                          f"checkpoints.",
                "how_to_make_available":
                    f"{os.path.join('.venv313', 'Scripts', 'python.exe')} -m pip install "
                    f"{package}",
            }
    return out


# ==================================================================== manifest checks
def manifest_consistency() -> Dict[str, Any]:
    """
    Whether the frozen manifest still describes what the services produce.

    Training consumes the freeze, so a freeze that no longer matches its inputs would
    train on a description of a dataset rather than the dataset. The digest is recomputed
    from the live services and compared; a mismatch is reported, never re-frozen here.
    """
    published = TS.published()
    stored = published.get("freeze")
    if not stored:
        return {"service_version": SERVICE_VERSION, "consistent": False,
                "stored_digest": None, "recomputed_digest": None,
                "problems": ["the freeze manifest is absent"],
                "missing_artefacts": published.get("missing_artefacts")}

    from streamlit_app.services import pipeline_service as PS
    import glob
    analyses = {}
    for path in sorted(glob.glob(os.path.join(ROOT, "outputs", "analysis", "*.json"))):
        session = os.path.basename(path)[:-5]
        try:
            analyses[session] = PS.frame_records(session)
        except Exception:                                    # noqa: BLE001
            continue

    live = TS.freeze_manifest(analyses, created_at=stored.get("created_at"))
    problems = []
    if live["reproducibility_digest"] != stored.get("reproducibility_digest"):
        problems.append(
            f"digest {stored.get('reproducibility_digest')} on disk, {live['reproducibility_digest']} "
            f"recomputed")
    for field in ("training_eligible_rows", "train_rows", "validation_rows", "test_rows",
                  "feature_schema_version", "taxonomy_version", "mapping_version",
                  "split_version", "split_unit", "dataset_ready"):
        if live.get(field) != stored.get(field):
            problems.append(f"{field}: {stored.get(field)!r} frozen, {live.get(field)!r} live")
    # Diagnostics only (2026-10-12): WHICH parts of the freeze moved. They change neither
    # `consistent` nor the blocking - a stale freeze stays stale. This service never regenerates
    # the split (test_09); which sessions moved is reported by
    # scripts/stroke_readiness_diagnostic.py, outside it.
    return {
        "service_version": SERVICE_VERSION,
        "consistent": not problems,
        "stored_digest": stored.get("reproducibility_digest"),
        "recomputed_digest": live["reproducibility_digest"],
        "problems": problems,
        "checked_fields": ["reproducibility_digest", "training_eligible_rows",
                           "train_rows", "validation_rows", "test_rows",
                           "feature_schema_version", "taxonomy_version",
                           "mapping_version", "split_version", "split_unit",
                           "dataset_ready"],
        "note": "a mismatch is reported and blocks training. It is never repaired by "
                "re-freezing, which would make the check unable to fail.",
        "differing_fields": freeze_field_differences(stored, live),
    }


_NOT_COMPARED = ("created_at", "reproducibility_digest", "service_version",
                 "timestamp_is_excluded_from_the_digest")


def freeze_field_differences(stored: Dict[str, Any], live: Dict[str, Any]) -> List[str]:
    """Every freeze field (and checksum) whose value differs, by name. Diagnostic only."""
    out = []
    for key in sorted((set(stored) | set(live)) - set(_NOT_COMPARED)):
        a, b = stored.get(key), live.get(key)
        if key == "checksums" and isinstance(a, dict) and isinstance(b, dict):
            out.extend("checksums.%s" % k for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k))
        elif a != b:
            out.append(key)
    return out


def split_changes(frozen_split: Dict[str, Any], live_split: Dict[str, Any]) -> Dict[str, Any]:
    """Per partition key: added since the freeze, removed, or MOVED between partitions.

    A move is the hazard to look for: the split assigns partitions by position in a sorted list
    (ORDERED_MODULO_5_OVER_SORTED_PARTITION_KEYS), so adding one session can shift existing
    sessions - a session that was TRAIN can become TEST. Diagnostic only: a pure comparison of
    two split documents. It is called from scripts/stroke_readiness_diagnostic.py, never with a
    split this service generated."""
    roles = ("TRAIN", "VALIDATION", "TEST")

    def where(split):
        return {key: role for role in roles
                for key in (split.get(f"{role.lower()}_groups") or [])}
    before, now = where(frozen_split), where(live_split)
    moved = {k: {"frozen": before[k], "live": now[k]} for k in sorted(set(before) & set(now))
             if before[k] != now[k]}
    return {"frozen_split_present": bool(frozen_split),
            "added": sorted(set(now) - set(before)),
            "removed": sorted(set(before) - set(now)),
            "moved": moved,
            "moved_into_test_from_train": sorted(k for k, v in moved.items()
                                                 if v == {"frozen": "TRAIN", "live": "TEST"})}


def evaluation_policy() -> Dict[str, Any]:
    """
    The approved evaluation policy, read through the project's own threshold authority.

    Nothing here decides a threshold. The policy is unapproved and every threshold is
    null; that is reported as the state it is, and `permits_training_without_approval`
    is read from the policy rather than assumed either way.
    """
    try:
        from src.eval import threshold_authority as TA
        policy = TA.load_policy(os.path.join(ROOT, "EVALUATION_POLICY.json"))
        missing = TA.missing_thresholds(policy)
    except Exception:                                        # pragma: no cover
        policy, missing = SDS.threshold_policy(), []
    return {
        "service_version": SERVICE_VERSION,
        "policy_id": policy.get("policy_id"),
        "policy_version": policy.get("policy_version"),
        "approved": bool(policy.get("approved")),
        "load_state": policy.get("load_state"),
        "authority": policy.get("authority"),
        "missing_thresholds": list(missing),
        "permits_training_without_approval": bool(
            policy.get("permits_training_without_approval")),
        "reason":
            "The evaluation policy is NOT_APPROVED and names no authority, and it does "
            "not declare that training may proceed without it. No threshold is supplied "
            "here: a pass mark chosen by the process being marked is not a test.",
    }


# ==================================================================== the gate
def training_gate() -> Dict[str, Any]:
    """
    Whether an estimator may be fitted, with one line of evidence per requirement.

    Every requirement is read from the frozen manifest, the split manifest or a policy
    service. None is asserted here, and the answer is a conjunction — so a single
    unsatisfied requirement shuts the gate and names itself.
    """
    published = TS.published()
    freeze = published.get("freeze") or {}
    split = published.get("split") or {}
    dataset = published.get("dataset") or {}
    consistency = manifest_consistency()
    policy = evaluation_policy()
    live_schema = TS.feature_schema()

    counts = (dataset.get("counts") or {})
    eligible = counts.get("training_eligible")
    approved = counts.get("domain_approved")

    isolation_checks = {
        name: sum(len(pairs) for pairs in (split.get(name) or {}).values())
        for name in ("group_overlaps", "match_overlaps", "match_name_overlaps",
                     "source_video_overlaps", "set_overlaps")}

    met = {
        R_MANIFEST: bool(consistency["consistent"]),
        R_DATASET_READY: bool(freeze.get("dataset_ready")),
        R_ELIGIBLE_ROWS: isinstance(eligible, int) and eligible > 0,
        R_DOMAIN_APPROVED: isinstance(approved, int) and approved > 0,
        R_TRAIN_ROWS: bool(freeze.get("train_rows")),
        R_VALIDATION_ROWS: bool(freeze.get("validation_rows")),
        R_TEST_ROWS: bool(freeze.get("test_rows")),
        R_SCHEMA: freeze.get("feature_schema_version") ==
        live_schema["feature_schema_version"],
        R_ISOLATION: bool(split) and not any(isolation_checks.values()),
        R_POLICY: policy["approved"] or policy["permits_training_without_approval"],
    }
    unmet = [name for name, _ in TRAINING_REQUIREMENTS if not met[name]]
    blockers: List[str] = []
    for name in unmet:
        blocker = REQUIREMENT_BLOCKER[name]
        if blocker not in blockers:
            blockers.append(blocker)
    return {
        "service_version": SERVICE_VERSION,
        "training_permitted": not unmet,
        "requirements": [
            {"requirement": name, "met": met[name], "needs": needs}
            for name, needs in TRAINING_REQUIREMENTS],
        "unmet_requirements": unmet,
        "blockers": blockers,
        "first_blocker": blockers[0] if blockers else None,
        "counts": {
            "training_eligible": eligible if eligible is not None else NOT_CHECKED,
            "domain_approved": approved if approved is not None else NOT_CHECKED,
            "train_rows": freeze.get("train_rows"),
            "validation_rows": freeze.get("validation_rows"),
            "test_rows": freeze.get("test_rows"),
            "train_groups": freeze.get("train_groups"),
            "validation_groups": freeze.get("validation_groups"),
            "test_groups": freeze.get("test_groups"),
        },
        "split_unit": split.get("split_unit") or freeze.get("split_unit"),
        "split_isolation_checks": isolation_checks,
        "manifest_consistency": consistency,
        "evaluation_policy": policy,
        "dataset_freeze_digest": freeze.get("reproducibility_digest"),
        "upstream_blockers": (dataset.get("readiness") or {}).get("blockers") or [],
        "why_a_shut_gate_is_a_result":
            "a zero-row fit is not a trained model, and reporting one would make every "
            "number downstream of it fictional.",
    }


# ==================================================================== target labels
def target_labels() -> List[str]:
    """
    The classes a model may be trained to emit — approved targets only.

    Read from `stroke_training_set_service.approved_target_labels`, which reads the
    taxonomy and the domain approval. Nothing is added, renamed or merged here, and
    `SHOT_CANDIDATE` is not among them: it is the classifier's existing "something
    happened" marker, not a stroke subtype. Serve and its three undeclared subtypes are
    excluded for the same reason — the taxonomy does not make them training targets.
    """
    return list(TS.approved_target_labels()["approved_target_labels"])


def excluded_from_targets() -> Dict[str, str]:
    """Every declared label that is NOT a training target, with the reason."""
    approved = set(target_labels())
    out: Dict[str, str] = {}
    for label in STK.declared_labels():
        if label in approved:
            continue
        if label == "SHOT_CANDIDATE":
            out[label] = ("the existing candidate marker, not a stroke subtype. It "
                          "asserts an incident, not which stroke it was.")
        elif label == "SERVE":
            out[label] = ("declared INACTIVE and not approved for this classifier")
        else:
            out[label] = "declared in the taxonomy with no approved definition"
    for subtype in ("HIGH_SERVE", "LOW_SERVE", "FLICK_SERVE"):
        out[subtype] = ("NOT_DECLARED: absent from the taxonomy, so it is not a class "
                        "that could be trained even with an approval")
    return out


# ==================================================================== the matrix
def matrix_rows() -> List[Dict[str, Any]]:
    """
    The frozen matrix's rows, read from the artefact and never rebuilt.

    Training must not discover rows behind the manifest. The rows come from the published
    dataset artefact; if it is absent the list is empty and the gate reports the absence.
    """
    dataset = (TS.published().get("dataset") or {})
    return list(((dataset.get("matrix") or {}).get("rows")) or [])


def feature_matrix(rows: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    The design matrix: ONLY the live feature schema's names, in its order.

    Identifiers are excluded by construction rather than by remembering to drop them, and
    every exclusion is listed. `dataset` is one of them, so a model cannot learn which
    corpus a row came from and score well on it (§23, §24).
    """
    rows = matrix_rows() if rows is None else list(rows)
    schema = TS.feature_schema()
    names = list(schema["feature_names"])

    excluded: List[Dict[str, str]] = []
    seen_keys: List[str] = []
    for row in rows:
        for key in (row.get("feature_vector") or {}):
            if key not in seen_keys:
                seen_keys.append(key)
    for key in seen_keys:
        if key in names:
            continue
        excluded.append({
            "field": key,
            "reason": ("an identifier: it names the row rather than describing the stroke"
                       if key in IDENTIFIER_FIELDS else
                       "not declared by the production feature schema")})

    # Which partition each row belongs to, taken from the FROZEN split rather than
    # recomputed. Training must not regenerate a split; a split rebuilt here could
    # differ from the one the dataset was frozen against and nothing would say so.
    frozen = (TS.published().get("split") or {})
    placement: Dict[Any, str] = {}
    for role in ("TRAIN", "VALIDATION", "TEST"):
        for key in (frozen.get(f"{role.lower()}_groups") or []):
            placement[key] = role

    design: List[List[Any]] = []
    targets: List[Any] = []
    groups: List[Any] = []
    partitions: List[Optional[str]] = []
    datasets: List[Any] = []
    for row in rows:
        vector = row.get("feature_vector") or {}
        design.append([vector.get(name) for name in names])
        targets.append(row.get("project_training_label"))
        key = row.get("partition_key") or row.get("match_id")
        groups.append(key)
        partitions.append(placement.get(key))
        datasets.append(row.get("dataset"))

    identifier_leaks = [name for name in names if name in IDENTIFIER_FIELDS]
    return {
        "service_version": SERVICE_VERSION,
        "feature_schema_version": schema["feature_schema_version"],
        "feature_names": names,
        "feature_count": len(names),
        "feature_order": schema["feature_order"],
        "value_type": schema["value_type"],
        "missing_value_semantics": schema["missing_value_semantics"],
        "rows": len(design),
        "design": design,
        "targets": targets,
        "groups": groups,
        "partitions": partitions,
        # Carried for the per-dataset breakdown ONLY. It is not a column of `design`,
        # which holds the schema's names and nothing else.
        "row_datasets": datasets,
        "split_came_from": "the frozen split manifest, not a split computed here",
        "excluded_identifiers": excluded,
        "identifier_leaks": identifier_leaks,
        "feature_leakage": bool(identifier_leaks),
        "target_field": "project_training_label",
        "target_never_from": "classification_label",
        "dataset_identity_is_not_a_feature":
            "no feature name is `dataset` or any other row identifier, so dataset -> "
            "label cannot be learned. The exclusions are listed rather than assumed.",
    }


def class_balance() -> Dict[str, Any]:
    """
    Per-label counts across the frozen partitions, before any training (§12).

    Reported and not corrected. No resampling and no class weighting: a weighting says
    which errors matter, which is a policy decision, and none is approved.
    """
    dataset = (TS.published().get("dataset") or {})
    distribution = (dataset.get("class_distribution") or {}).get("per_class") or {}
    rows = []
    total = sum(row.get("total", 0) for row in distribution.values())
    for label, row in distribution.items():
        rows.append({
            "label": label,
            "train_count": row.get("train"),
            "validation_count": row.get("validation"),
            "test_count": row.get("test"),
            "total_count": row.get("total"),
            "train_percentage": (round(100.0 * row["train"] / total, 4)
                                 if total and row.get("train") is not None else None),
            "candidate_strokes": row.get("candidate_strokes"),
            "approved_target": row.get("approved_target"),
        })
    return {
        "service_version": SERVICE_VERSION,
        "labels": rows,
        "eligible_total": total,
        "imbalance_action": NO_AUGMENTATION,
        "augmentation_note": AUGMENTATION_NOTE,
        "class_weight": None,
        "class_weight_note":
            "null, because no approved policy sets one. `balanced` would be a decision "
            "that a rare stroke's errors cost more, which nobody has made.",
        "percentage_is_none_because":
            "a percentage of an empty partition is undefined, and 0.0 would read as a "
            "measurement",
    }


# ==================================================================== metrics
def _split_rows(matrix: Dict[str, Any], role: str) -> Tuple[list, list, list]:
    """One partition's design rows, targets and dataset labels."""
    design, targets, datasets = [], [], []
    for index, partition in enumerate(matrix["partitions"]):
        if partition != role:
            continue
        design.append(matrix["design"][index])
        targets.append(matrix["targets"][index])
        datasets.append(matrix["row_datasets"][index])
    return design, targets, datasets


def _metrics(observed: Sequence[Any], predicted: Sequence[Any],
             labels: Sequence[str]) -> Dict[str, Any]:
    """
    Overall metrics for one partition, computed by sklearn.

    `zero_division=0` is set explicitly so a class with no predictions scores 0 for
    precision instead of raising. The per-class table reports each class's support
    beside it, so a 0 there can never be mistaken for a class that was measured.
    """
    from sklearn.metrics import accuracy_score, precision_recall_fscore_support

    if not len(observed):
        return {"state": NOT_EVALUATED, "rows": 0,
                "reason": "the partition is empty, so no metric is defined"}
    macro = precision_recall_fscore_support(
        observed, predicted, labels=list(labels), average="macro", zero_division=0)
    weighted = precision_recall_fscore_support(
        observed, predicted, labels=list(labels), average="weighted", zero_division=0)
    return {
        "state": "MEASURED",
        "rows": len(observed),
        "accuracy": round(float(accuracy_score(observed, predicted)), 6),
        "macro_precision": round(float(macro[0]), 6),
        "macro_recall": round(float(macro[1]), 6),
        "macro_f1": round(float(macro[2]), 6),
        "weighted_precision": round(float(weighted[0]), 6),
        "weighted_recall": round(float(weighted[1]), 6),
        "weighted_f1": round(float(weighted[2]), 6),
        "accuracy_is_not_the_selector":
            "reported because it is asked for. Selection is on macro_f1, because "
            "accuracy rewards a majority-class predictor on an imbalanced corpus.",
    }


def _per_class(observed: Sequence[Any], predicted: Sequence[Any],
               labels: Sequence[str]) -> List[Dict[str, Any]]:
    """
    TP / FP / FN / support / precision / recall / F1 for EVERY target class.

    A class absent from the partition reports `support` 0 and its metrics as
    NOT_EVALUATED rather than 0.0 — a zero F1 says the model was tested on that class
    and got it wrong, which is a different statement from never having been tested. No
    class is omitted for scoring badly.
    """
    from sklearn.metrics import precision_recall_fscore_support

    rows: List[Dict[str, Any]] = []
    if not len(observed):
        return [{"label": label, "support": 0, "tp": 0, "fp": 0, "fn": 0,
                 "precision": NOT_EVALUATED, "recall": NOT_EVALUATED,
                 "f1": NOT_EVALUATED, "note": "the partition is empty"}
                for label in labels]
    precision, recall, f1, support = precision_recall_fscore_support(
        observed, predicted, labels=list(labels), average=None, zero_division=0)
    for index, label in enumerate(labels):
        true_positive = sum(1 for o, p in zip(observed, predicted)
                            if o == label and p == label)
        false_positive = sum(1 for o, p in zip(observed, predicted)
                             if o != label and p == label)
        false_negative = sum(1 for o, p in zip(observed, predicted)
                             if o == label and p != label)
        measured = int(support[index]) > 0
        rows.append({
            "label": label,
            "support": int(support[index]),
            "tp": true_positive,
            "fp": false_positive,
            "fn": false_negative,
            "precision": round(float(precision[index]), 6) if measured
            else NOT_EVALUATED,
            "recall": round(float(recall[index]), 6) if measured else NOT_EVALUATED,
            "f1": round(float(f1[index]), 6) if measured else NOT_EVALUATED,
            "note": None if measured else
            "support 0: this class does not appear in the partition, so no metric is "
            "defined for it and none is invented",
        })
    return rows


def _confusion(observed: Sequence[Any], predicted: Sequence[Any],
               labels: Sequence[str]) -> Dict[str, Any]:
    """The confusion matrix, with its axes named so a transposed read is impossible."""
    from sklearn.metrics import confusion_matrix

    if not len(observed):
        return {"state": NOT_EVALUATED, "labels": list(labels), "rows": None}
    matrix = confusion_matrix(observed, predicted, labels=list(labels))
    return {
        "state": "MEASURED",
        "labels": list(labels),
        "row_axis": "observed (project_training_label)",
        "column_axis": "predicted",
        "rows": [[int(value) for value in row] for row in matrix],
    }


def _probabilities(model, design: Sequence[Sequence[Any]],
                   labels: Sequence[str]) -> Dict[str, Any]:
    """
    Class probabilities preserved as the estimator produced them.

    NO THRESHOLD IS APPLIED. Turning a probability into a decision is a policy decision,
    and none is approved — which is why 0.5, 0.7, 0.8 and 0.9 appear nowhere here.
    """
    if not hasattr(model, "predict_proba") or not len(design):
        return {"state": NOT_EVALUATED,
                "reason": "the estimator publishes no probabilities"}
    raw = model.predict_proba(design)
    classes = [str(value) for value in getattr(model, "classes_", labels)]
    return {
        "state": "MEASURED",
        "classes": classes,
        "class_probabilities": [[round(float(value), 6) for value in row]
                                for row in raw],
        "predicted_class": [
            classes[max(range(len(row)), key=lambda i: row[i])] for row in raw],
        "maximum_probability": [round(float(max(row)), 6) for row in raw],
        "threshold_applied": None,
        "threshold_note":
            "no activation threshold is applied or implied. Threshold policy is separate "
            "and unapproved; a number chosen here would become a production decision "
            "nobody made.",
    }


def evaluate_split(model, matrix: Dict[str, Any], role: str,
                   labels: Sequence[str]) -> Dict[str, Any]:
    """Metrics for one partition, plus its per-class table and confusion matrix."""
    design, observed, datasets = _split_rows(matrix, role)
    if not design:
        return {"partition": role, "state": NOT_EVALUATED, "rows": 0,
                "metrics": NOT_EVALUATED, "per_class": NOT_EVALUATED,
                "confusion_matrix": NOT_EVALUATED,
                "reason": f"the {role} partition holds no rows"}
    predicted = [str(value) for value in model.predict(design)]
    observed = [str(value) for value in observed]
    by_dataset: Dict[str, Any] = {}
    for name in sorted({str(value) for value in datasets if value}):
        indices = [i for i, value in enumerate(datasets) if str(value) == name]
        by_dataset[name] = {
            "rows": len(indices),
            "metrics": _metrics([observed[i] for i in indices],
                                [predicted[i] for i in indices], labels),
        }
    return {
        "partition": role,
        "state": "MEASURED",
        "rows": len(design),
        "metrics": _metrics(observed, predicted, labels),
        "per_class": _per_class(observed, predicted, labels),
        "confusion_matrix": _confusion(observed, predicted, labels),
        "by_dataset": by_dataset or NOT_EVALUATED,
        "by_dataset_note":
            "dataset identity is REPORTED and is not a feature. It is carried beside the "
            "design matrix, never inside it.",
        "probabilities": _probabilities(model, design, labels),
    }


# ==================================================================== the fit
class TrainingRefused(RuntimeError):
    """Raised when a fit is attempted while the gate is shut."""


def _fit_estimator(name: str, design, targets, gate: Dict[str, Any]):
    """
    THE ONLY PLACE AN ESTIMATOR IS FITTED.

    Refuses unless the gate is open and there is something to fit. Concentrated here so
    the ban is testable: one AST check that no other function fits, and one runtime check
    that the counter did not move.
    """
    global _FIT_CALLS
    if not gate.get("training_permitted"):
        raise TrainingRefused(
            f"training is not permitted: {gate.get('first_blocker')}")
    if not len(design) or not len(targets):
        raise TrainingRefused(B_NO_ELIGIBLE_ROWS)

    from sklearn.ensemble import RandomForestClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler

    config = dict(BASELINE_CONFIG[name])
    if name == LOGISTIC_REGRESSION:
        # Scaling inside the Pipeline, so fit_transform sees TRAIN only. A scaler fitted
        # on all partitions would leak validation and test distribution into training.
        model = Pipeline([
            ("scale", StandardScaler()),
            ("clf", LogisticRegression(max_iter=config["max_iter"],
                                       class_weight=config["class_weight"],
                                       random_state=RANDOM_SEED)),
        ])
    elif name == RANDOM_FOREST:
        model = RandomForestClassifier(
            n_estimators=config["n_estimators"], max_depth=config["max_depth"],
            min_samples_leaf=config["min_samples_leaf"],
            class_weight=config["class_weight"], n_jobs=config["n_jobs"],
            random_state=RANDOM_SEED)
    elif name == XGBOOST:
        from xgboost import XGBClassifier
        model = XGBClassifier(
            n_estimators=config["n_estimators"], max_depth=config["max_depth"],
            learning_rate=config["learning_rate"],
            tree_method=config["tree_method"], n_jobs=config["n_jobs"],
            random_state=RANDOM_SEED)
    else:                                                    # pragma: no cover
        raise TrainingRefused(f"unknown estimator {name}")

    _FIT_CALLS += 1
    started = time.perf_counter()
    model.fit(design, targets)
    return model, round(time.perf_counter() - started, 6)


def train_all(gate: Optional[Dict[str, Any]] = None,
              matrix: Optional[Dict[str, Any]] = None,
              labels: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """
    Every estimator's outcome. Fits nothing while the gate is shut.

    Each estimator reports its own state, so an unavailable package and a blocked gate
    stay distinguishable: one needs an install, the other needs a dataset.

    `gate`, `matrix` and `labels` default to the live gate and the FROZEN matrix. They
    are parameters so the fit path can be exercised against a supplied matrix — which is
    how the test suite proves the CASE A path works while the real gate is shut. A fit
    path that has never executed is a fit path that breaks the day the gate opens.
    """
    gate = gate or training_gate()
    availability = estimator_availability()
    matrix = feature_matrix() if matrix is None else matrix
    labels = list(target_labels() if labels is None else labels)
    permitted = bool(gate["training_permitted"]) and not matrix["feature_leakage"]

    results: Dict[str, Dict[str, Any]] = {}
    for name in ESTIMATORS:
        record: Dict[str, Any] = {
            "model_name": name,
            "package": ESTIMATOR_PACKAGE[name],
            "package_state": availability[name]["state"],
            "package_version": availability[name]["package_version"],
            "hyperparameters": BASELINE_CONFIG[name],
            "feature_schema_version": matrix["feature_schema_version"],
            "feature_count": matrix["feature_count"],
            "training_rows": gate["counts"]["train_rows"],
            "validation_rows": gate["counts"]["validation_rows"],
            "test_rows": gate["counts"]["test_rows"],
            "random_seed": RANDOM_SEED,
            "training_time_seconds": None,
            "trained": False,
            "evaluated": False,
            "validation_metrics": NOT_EVALUATED,
            "fitted": False,
        }
        if availability[name]["state"] != AVAILABLE:
            record["state"] = UNAVAILABLE
            record["blocker"] = f"{ESTIMATOR_PACKAGE[name].upper()}_UNAVAILABLE"
            record["reason"] = availability[name]["reason"]
            record["how_to_make_available"] = availability[name].get(
                "how_to_make_available")
        elif not permitted:
            record["state"] = NOT_ATTEMPTED
            record["blocker"] = (B_FEATURE_LEAKAGE if matrix["feature_leakage"]
                                 else gate["first_blocker"])
            record["reason"] = ("an identifier appears in the feature schema"
                                if matrix["feature_leakage"] else
                                "the training gate is shut; no estimator was constructed "
                                "and no fit was attempted")
        else:
            # TRAIN only. The validation partition is scored afterwards and never
            # touches the fit; the test partition is not read here at all.
            train_design, train_targets, _ = _split_rows(matrix, "TRAIN")
            model, seconds = _fit_estimator(name, train_design, train_targets, gate)
            record.update({"state": TRAINED, "trained": True, "fitted": True,
                           "training_time_seconds": seconds, "blocker": None,
                           "model": model,
                           "training_rows": len(train_design)})
            validation = evaluate_split(model, matrix, "VALIDATION", labels)
            record["validation_metrics"] = validation["metrics"]
            record["validation_per_class"] = validation["per_class"]
            record["validation_confusion_matrix"] = validation["confusion_matrix"]
            record["validation_by_dataset"] = validation["by_dataset"]
            record["evaluated"] = validation["state"] == "MEASURED"
        results[name] = record
    return {
        "service_version": SERVICE_VERSION,
        "training_permitted": permitted,
        "results": {name: {k: v for k, v in record.items() if k != "model"}
                    for name, record in results.items()},
        "models": {name: record.get("model") for name, record in results.items()},
        "fit_calls": fit_calls(),
        "estimators_trained": [name for name, record in results.items()
                               if record["trained"]],
        "gate": gate,
        # Carried so selection and the test evaluation score the SAME matrix that was
        # fitted. Recomputing it downstream could quietly score a different one.
        "matrix": matrix,
        "target_labels": labels,
    }


# ==================================================================== selection
def select(trained: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    The winner, chosen on VALIDATION macro-F1. The test partition is not read.

    Ties are REPORTED, not broken: the evaluation policy declares no tie-breaker, and a
    rule invented here would decide which model ships. Two candidates within
    `TIE_EPSILON` are both returned and `selected_model` stays None.
    """
    trained = trained or train_all()
    candidates = {name: record for name, record in trained["results"].items()
                  if record["trained"] and isinstance(record.get("validation_metrics"),
                                                      dict)}
    scores = {
        name: record["validation_metrics"].get("macro_f1")
        for name, record in candidates.items()
        if record["validation_metrics"].get("state") == "MEASURED"}
    scores = {name: value for name, value in scores.items() if value is not None}

    ranked = sorted(scores.items(), key=lambda pair: (-pair[1], pair[0]))
    tied: List[str] = []
    selected = None
    reason = "no estimator was trained, so no validation metric exists to compare"
    if ranked:
        best = ranked[0][1]
        tied = [name for name, value in ranked if abs(value - best) <= TIE_EPSILON]
        if len(tied) == 1:
            selected = ranked[0][0]
            reason = (f"highest VALIDATION macro_f1 ({best}) among "
                      f"{len(ranked)} trained candidate(s)")
        else:
            reason = (f"{len(tied)} candidates are within {TIE_EPSILON} on VALIDATION "
                      f"macro_f1 ({best}). No tie-breaker is declared by the evaluation "
                      f"policy, so both are reported and none is selected.")
    return {
        "service_version": SERVICE_VERSION,
        "selection_metric": "macro_f1",
        "selection_partition": "VALIDATION",
        "test_was_consulted": False,
        "candidates_considered": sorted(candidates),
        "validation_scores": dict(ranked),
        "ranking": [name for name, _ in ranked],
        "tied_candidates": tied if len(tied) > 1 else [],
        "selected_model": selected,
        "selection_reason": reason,
        "tie_epsilon": TIE_EPSILON,
        "tie_break_policy":
            "NONE_DECLARED — the evaluation policy declares no tie-breaker, so tied "
            "models are both reported rather than separated by a rule invented here",
        "also_reported": ["weighted_f1", "macro_precision", "macro_recall", "accuracy"],
        "accuracy_alone_is_not_used":
            "a majority-class predictor scores well on accuracy for an imbalanced "
            "corpus, and the candidate corpus is imbalanced 15,552 to 1,494",
    }


def evaluate_test(trained: Optional[Dict[str, Any]] = None,
                  selection: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    The SINGLE final evaluation on TEST, run only after selection is complete.

    Nothing is tuned after this call, and it is the only place the test partition is
    read. With no model selected the partition is never touched and every metric reads
    NOT_EVALUATED — a 0.0 would say a model was measured and scored nothing.
    """
    trained = trained or train_all()
    selection = selection or select(trained)
    selected = selection.get("selected_model")
    if not selected:
        return {
            "service_version": SERVICE_VERSION,
            "state": NOT_EVALUATED,
            "selected_model": None,
            "test_partition_read": False,
            "metrics": NOT_EVALUATED,
            "per_class": NOT_EVALUATED,
            "confusion_matrix": NOT_EVALUATED,
            "by_dataset": NOT_EVALUATED,
            "probabilities": NOT_EVALUATED,
            "reason": selection["selection_reason"],
            "zero_is_not_a_metric":
                "an absent metric is NOT_EVALUATED. 0.0 would say a model was measured "
                "and scored nothing.",
        }
    global _TEST_READS
    _TEST_READS += 1
    model = (trained.get("models") or {}).get(selected)
    matrix = trained.get("matrix") or feature_matrix()
    result = evaluate_split(model, matrix, "TEST",
                            trained.get("target_labels") or target_labels())
    return {
        "service_version": SERVICE_VERSION,
        "state": result["state"],
        "selected_model": selected,
        "test_partition_read": True,
        "evaluations_run_on_test": 1,
        "test_read_count": test_read_count(),
        "rows": result["rows"],
        "metrics": result["metrics"],
        "per_class": result["per_class"],
        "confusion_matrix": result["confusion_matrix"],
        "by_dataset": result["by_dataset"],
        "by_dataset_note": result["by_dataset_note"],
        "probabilities": result["probabilities"],
        "no_tuning_after_this":
            "this is the only read of the test partition. Any configuration change made "
            "after seeing it would make the number a training score.",
    }


# ==================================================================== comparison
def comparison_table(trained: Optional[Dict[str, Any]] = None,
                     test: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    The deterministic comparison table (§30).

    Validation columns come from each trained candidate. Test columns are filled only for
    the SELECTED model, because only it was evaluated on test — every other cell reads
    NOT_EVALUATED. An absent metric is never written as 0: a zero would rank an unfitted
    model against a fitted one.
    """
    trained = trained or train_all()
    selection = select(trained)
    test = test if test is not None else evaluate_test(trained, selection)
    test_metrics = test.get("metrics") if isinstance(test.get("metrics"), dict) else {}

    def cell(metrics: Any, key: str) -> Any:
        if isinstance(metrics, dict) and metrics.get("state") == "MEASURED":
            return metrics.get(key, NOT_EVALUATED)
        return NOT_EVALUATED

    rows = []
    for name in ESTIMATORS:
        record = trained["results"][name]
        is_selected = name == test.get("selected_model")
        rows.append({
            "model": name,
            "state": record["state"],
            "validation_macro_f1": cell(record.get("validation_metrics"), "macro_f1"),
            "validation_weighted_f1": cell(record.get("validation_metrics"),
                                           "weighted_f1"),
            "test_macro_f1": cell(test_metrics, "macro_f1") if is_selected
            else NOT_EVALUATED,
            "test_weighted_f1": cell(test_metrics, "weighted_f1") if is_selected
            else NOT_EVALUATED,
            "accuracy": cell(test_metrics, "accuracy") if is_selected
            else cell(record.get("validation_metrics"), "accuracy"),
            "selected": is_selected,
            "blocker": record.get("blocker"),
        })
    return {
        "service_version": SERVICE_VERSION,
        "columns": ["model", "state", "validation_macro_f1", "validation_weighted_f1",
                    "test_macro_f1", "test_weighted_f1", "accuracy", "selected",
                    "blocker"],
        "rows": rows,
        "selected_model": test.get("selected_model"),
        "selection_partition": "VALIDATION",
        "absent_metrics_are": NOT_EVALUATED,
        "test_columns_are_only_for_the_selected_model":
            "the test partition is read once, for the winner. Filling it for every "
            "candidate would mean evaluating all of them on test, which is the thing "
            "that turns a held-out set into a tuning set.",
        "never_zero": "a missing metric is not a score of zero, and inserting 0 would "
                      "rank an unfitted model against a fitted one",
    }


# ==================================================================== artefact
def artifact_manifest(trained: Optional[Dict[str, Any]] = None,
                      created_at: Optional[str] = None) -> Dict[str, Any]:
    """
    The model artefact manifest — describing the ABSENCE of a model here.

    Every provenance field a trained artefact would carry is present and null, with a
    note saying why. A manifest with the fields omitted would be indistinguishable from
    one written before the fields existed.
    """
    trained = trained or train_all()
    gate = trained["gate"]
    freeze = (TS.published().get("freeze") or {})
    schema = TS.feature_schema()
    return {
        "service_version": SERVICE_VERSION,
        "artifact_manifest_version": "stroke_model_artifact/1",
        "created_at": created_at or datetime.datetime.now(
            datetime.timezone.utc).isoformat(),
        "model_name": None,
        "model_version": None,
        "model_state": NO_MODEL,
        "registry_status": NO_MODEL,
        "checkpoint_path": None,
        "checkpoint_note":
            "there is no checkpoint. No estimator was fitted, so none exists to point "
            "at, and a path here would imply one does.",
        "dataset_freeze_digest": freeze.get("reproducibility_digest"),
        "taxonomy_version": freeze.get("taxonomy_version"),
        "mapping_version": freeze.get("mapping_version"),
        "feature_schema_version": schema["feature_schema_version"],
        "feature_count": schema["feature_count"],
        "split_version": freeze.get("split_version"),
        "split_unit": freeze.get("split_unit"),
        "training_configuration": BASELINE_CONFIG,
        "random_seed": RANDOM_SEED,
        "train_group_count": freeze.get("train_groups"),
        "validation_group_count": freeze.get("validation_groups"),
        "test_group_count": freeze.get("test_groups"),
        "training_row_count": freeze.get("train_rows"),
        "validation_row_count": freeze.get("validation_rows"),
        "test_row_count": freeze.get("test_rows"),
        "validation_metrics": NOT_EVALUATED,
        "test_metrics": NOT_EVALUATED,
        "environment": environment(),
        "fit_calls": trained["fit_calls"],
        "training_blockers": gate["blockers"],
        "first_training_blocker": gate["first_blocker"],
        "reproducible_from":
            "STROKE_DATASET_FREEZE_MANIFEST.json at the digest above, plus the seed and "
            "library versions recorded here",
    }


def registry() -> Dict[str, Any]:
    """
    The model registry entry. A trained model would enter as TRAINED_NOT_ACTIVATED.

    Nothing enters as PRODUCTION or ACTIVE, and nothing enters at all here: there is no
    model. The state vocabulary is declared so the next phase has one to write into.
    """
    return {
        "service_version": SERVICE_VERSION,
        "registry_version": "stroke_model_registry/1",
        "states": list(REGISTRY_STATES),
        "entries": [],
        "current_state": NO_MODEL,
        "on_successful_training": TRAINED_NOT_ACTIVATED,
        "never_automatic": ["PRODUCTION", "ACTIVE"],
        "why": "training establishes that a model fits data. Activation is a claim that "
               "its output may be shown to a user, and the two are decided by different "
               "evidence.",
    }


# ==================================================================== readiness
PIPELINE_GATES = ("DEFINITION_APPROVED", "ANNOTATION_AVAILABLE", "DATASET_READY",
                  "MODEL_TRAINED", "MODEL_EVALUATED", "ACTIVATION_APPROVED",
                  "PRODUCTION_VALIDATED")


def activation_readiness(trained: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    The seven gates, each from its own source (§31).

    MODEL_TRAINED and MODEL_EVALUATED are measured here; the other five are read from the
    services that own them. They are reported separately because a trained model with no
    activation approval is a legitimate and expected state.
    """
    from streamlit_app.services import domain_review_service as DRV

    trained = trained or train_all()
    states = dict(DRV.pipeline_states()["states"])
    states["MODEL_TRAINED"] = bool(trained["estimators_trained"])
    states["MODEL_EVALUATED"] = (
        evaluate_test(trained, select(trained))["state"] != NOT_EVALUATED)
    return {
        "service_version": SERVICE_VERSION,
        "states": {gate: states.get(gate, False) for gate in PIPELINE_GATES},
        "active_labels": list(SDS._classifier_labels()),
        "validation_status": "NOT_VALIDATED",
        "serve_status": "DECLARED_INACTIVE",
        "training_does_not_activate":
            "MODEL_TRAINED would become YES on a successful fit and ACTIVATION_APPROVED "
            "would stay NO. This module writes neither the taxonomy nor the active "
            "label set.",
        "gates_are_independent": list(PIPELINE_GATES),
    }


def counts() -> Dict[str, Any]:
    """Every figure the training report quotes."""
    gate = training_gate()
    trained = train_all(gate)
    return {
        "service_version": SERVICE_VERSION,
        "training_eligible": gate["counts"]["training_eligible"],
        "train_rows": gate["counts"]["train_rows"],
        "validation_rows": gate["counts"]["validation_rows"],
        "test_rows": gate["counts"]["test_rows"],
        "training_permitted": gate["training_permitted"],
        "estimator_states": {name: record["state"]
                             for name, record in trained["results"].items()},
        "estimator_blockers": {name: record.get("blocker")
                               for name, record in trained["results"].items()},
        "estimators_trained": trained["estimators_trained"],
        "fit_calls": trained["fit_calls"],
        "selected_model": select(trained)["selected_model"],
        "target_labels": target_labels(),
        "training_blockers": gate["blockers"],
        "first_training_blocker": gate["first_blocker"],
        "upstream_blockers": gate["upstream_blockers"],
        "dataset_freeze_digest": gate["dataset_freeze_digest"],
    }


def published() -> Dict[str, Any]:
    """The written artefacts, for readers that must not recompute them."""
    evaluation = _read(EVALUATION_PATH)
    comparison = _read(COMPARISON_PATH)
    artifact = _read(ARTIFACT_PATH)
    missing = [name for name, value in (("STROKE_MODEL_EVALUATION.json", evaluation),
                                        ("STROKE_MODEL_COMPARISON.json", comparison),
                                        ("STROKE_MODEL_ARTIFACT_MANIFEST.json", artifact))
               if not value]
    return {
        "service_version": SERVICE_VERSION,
        "state": "ABSENT" if missing else "PUBLISHED",
        "missing_artefacts": missing,
        "evaluation": evaluation,
        "comparison": comparison,
        "artifact": artifact,
    }
