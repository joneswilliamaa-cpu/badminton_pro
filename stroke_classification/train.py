"""
Train the stroke classifier.

A lightweight CPU baseline for low-compute environments: a class-weighted logistic
regression and a small random forest over the existing 19-feature schema, selected on
VALIDATION only.

WHAT IT REFUSES, AND WHY THE REFUSAL IS FIRST
    The gate is re-checked IMMEDIATELY before fitting, not at import and not at the top
    of main. A gate consulted early and trusted later is a gate that can go stale inside
    the run that matters. If any condition fails, the process exits without constructing
    an estimator.

    Conditions, all required:
      - a registered badminton domain reviewer exists
      - the dataset manifest is non-empty and ready_to_train
      - match, rally and event isolation hold across partitions
      - no duplicate feature vector
      - the live training gate reports training_permitted

USAGE
    python -m stroke_classification.train            # refuses unless every gate passes
    python -m stroke_classification.train --dry-run  # report the gate, fit nothing
"""
from __future__ import annotations

import argparse
import collections
import datetime
import io
import json
import os
import platform
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

DATASET = os.path.join(HERE, "STROKE_TRAINING_DATASET.jsonl")
MANIFEST = os.path.join(HERE, "STROKE_DATASET_MANIFEST.json")
CONFIG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
CKPT_DIR = os.path.join(HERE, "outputs", "stroke_classifier")
LOG = os.path.join(HERE, "STROKE_CLASSIFIER_TRAINING_LOG.json")

RANDOM_SEED = 20260915


class TrainingRefused(Exception):
    """Raised when training may not proceed. Never caught inside this module."""


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _json(path, default=None):
    if not os.path.exists(path):
        return default
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def config() -> dict:
    return _json(CONFIG, {})


def gate_report() -> dict:
    """Every condition, evaluated live. Reports; decides nothing."""
    from streamlit_app.services import domain_review_service as DR
    from streamlit_app.services import stroke_model_training_service as MT

    manifest = _json(MANIFEST, {}) or {}
    reviewers = DR.domain_reviewers()
    live = MT.training_gate()
    checks = {
        "registered_domain_reviewer_exists": bool(reviewers),
        "dataset_manifest_exists": bool(manifest),
        "dataset_non_empty": bool(manifest.get("row_count")),
        "dataset_ready_to_train": bool(manifest.get("ready_to_train")),
        "isolation_clean": bool(manifest.get("isolation_clean")),
        "no_duplicate_feature_vectors": not manifest.get("duplicate_feature_vectors"),
        "live_training_gate_permits": bool(live.get("training_permitted")),
    }
    return {
        "checked_at": _now(),
        "checks": checks,
        "all_pass": all(checks.values()),
        "blockers": [k for k, v in checks.items() if not v],
        "registered_domain_reviewers": len(reviewers),
        "live_gate_first_blocker": live.get("first_blocker"),
        "fit_calls_before": MT.fit_calls(),
    }


def _load():
    rows = []
    with io.open(DATASET, encoding="utf-8") as fh:
        for line in fh:
            rec = json.loads(line)
            if not rec.get("_header"):
                rows.append(rec)
    return rows


def train(dry_run: bool = False) -> dict:
    from streamlit_app.services import stroke_model_training_service as MT

    cfg = config()
    report = gate_report()
    if dry_run:
        report["dry_run"] = True
        report["fit_calls_after"] = MT.fit_calls()
        report["estimator_constructed"] = False
        return report

    # ---- the gate, immediately before any estimator exists
    if not report["all_pass"]:
        raise TrainingRefused(
            "training is not permitted; blockers: " + ", ".join(report["blockers"]))

    rows = _load()
    if not rows:
        raise TrainingRefused("the dataset is empty")

    from sklearn.ensemble import RandomForestClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler
    from streamlit_app.services import stroke_dataset_service as SDS

    schema = list(SDS.FEATURE_SCHEMA)
    train_rows = [r for r in rows if r["partition"] == "TRAIN"]
    val_rows = [r for r in rows if r["partition"] == "VALIDATION"]
    if not train_rows or not val_rows:
        raise TrainingRefused("TRAIN or VALIDATION partition is empty")

    def design(rs):
        X, y = [], []
        for r in rs:
            vec = r.get("features") or {}
            if len(vec) != len(schema):
                raise TrainingRefused(
                    f"sample {r['sample_id']} does not carry all {len(schema)} features; "
                    f"missing values are never imputed")
            X.append([vec[k] for k in schema])
            y.append(r["approved_stroke_class"])
        return X, y

    Xtr, ytr = design(train_rows)
    Xva, yva = design(val_rows)

    models = {
        "logistic_regression": Pipeline([
            ("scale", StandardScaler()),
            ("clf", LogisticRegression(max_iter=cfg.get("max_iter", 2000),
                                       class_weight="balanced",
                                       random_state=RANDOM_SEED))]),
        "random_forest": RandomForestClassifier(
            n_estimators=cfg.get("n_estimators", 300),
            max_depth=cfg.get("max_depth"), min_samples_leaf=1,
            class_weight="balanced_subsample", n_jobs=1,
            random_state=RANDOM_SEED),
    }
    fits, results = 0, {}
    for name, model in models.items():
        model.fit(Xtr, ytr)
        fits += 1
        results[name] = {"validation_accuracy":
                         float(sum(int(a == b) for a, b in
                                   zip(model.predict(Xva), yva)) / len(yva))}

    best = max(results, key=lambda k: results[k]["validation_accuracy"])
    os.makedirs(CKPT_DIR, exist_ok=True)
    import pickle
    with open(os.path.join(CKPT_DIR, "model.pkl"), "wb") as fh:
        pickle.dump({"model": models[best], "feature_schema": schema,
                     "classes": sorted(set(ytr)), "name": best}, fh)

    log = {
        "trained_at": _now(), "selected_model": best, "fit_calls": fits,
        "validation_results": results,
        "random_seed": RANDOM_SEED, "class_weighting": "balanced",
        "feature_schema_version": "stroke_feature_schema/1",
        "feature_count": len(schema), "classes": sorted(set(ytr)),
        "train_rows": len(train_rows), "validation_rows": len(val_rows),
        "test_rows_untouched": sum(1 for r in rows if r["partition"] == "TEST"),
        "class_counts_train": dict(collections.Counter(ytr)),
        "environment": {"python": sys.version.split()[0],
                        "platform": platform.platform()},
        "test_partition_read": False,
    }
    with io.open(LOG, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(log, ensure_ascii=False, indent=1))
    return log


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    try:
        print(json.dumps(train(dry_run=a.dry_run), indent=1))
        return 0
    except TrainingRefused as exc:
        print(f"TRAINING REFUSED: {exc}", file=sys.stderr)
        from streamlit_app.services import stroke_model_training_service as MT
        print(f"FIT_CALLS remains {MT.fit_calls()}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
