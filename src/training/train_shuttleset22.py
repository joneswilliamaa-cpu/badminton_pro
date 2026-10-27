"""
Phase 1 orchestrator: gate -> load -> policy -> features -> splits -> audits -> train.

    python -m src.training.train_shuttleset22 --config configs/shuttleset22_baseline.yaml

ORDER IS THE POINT
    The governance gate is checked before anything is read, and the audits are run before
    anything is fitted. A FAIL in either stops the run with a non-zero exit and writes no
    checkpoint: a model trained on a corpus that failed its own leakage audit is worse
    than no model, because it produces numbers somebody will quote.

THE TEST SPLIT IS OPENED ONCE
    It is held back through model selection and read only in the final evaluation. Every
    selection decision is made on VALIDATION.
"""
from __future__ import annotations

import argparse
import collections
import csv
import datetime
import io
import json
import logging
import os
import platform
import subprocess
import sys
import time
from typing import Any, Dict, List

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.data import shuttleset22_loader as loader
from src.data import shuttleset22_splits as splitter
from src.evaluation import evaluate_shuttleset22 as evaluator
from src.evaluation import leakage_audit as audits
from src.features import shuttleset22_adapter as adapter
from src.models import baseline_classifier as models

LOG = logging.getLogger("phase1")
RUN_VERSION = "shuttleset22_phase1/1"


class PhaseBlocked(RuntimeError):
    """A gate or audit refused. No model is fitted and no checkpoint is written."""


def _write_json(path: str, payload: Any) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, indent=1, ensure_ascii=False, default=str))
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)
    return path


def _write_jsonl(path: str, header: Dict[str, Any], rows) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    count = 0
    with io.open(tmp, "w", encoding="utf-8") as handle:
        handle.write(json.dumps({**header, "_header": True},
                                ensure_ascii=False, default=str) + "\n")
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
            count += 1
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)
    return path


def _environment() -> Dict[str, Any]:
    env: Dict[str, Any] = {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "executable": sys.executable,
    }
    for module in ("numpy", "pandas", "sklearn", "torch", "yaml"):
        try:
            env[module] = __import__(module).__version__
        except Exception:                                            # noqa: BLE001
            env[module] = "NOT_INSTALLED"
    try:
        import torch
        env["cuda_available"] = torch.cuda.is_available()
        env["cuda_version"] = torch.version.cuda
        if torch.cuda.is_available():
            env["gpu"] = torch.cuda.get_device_name(0)
    except Exception:                                                # noqa: BLE001
        env["cuda_available"] = "UNKNOWN"
    try:
        env["git_commit"] = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=HERE, capture_output=True,
            text=True, timeout=20).stdout.strip() or None
        env["git_dirty"] = bool(subprocess.run(
            ["git", "status", "--porcelain"], cwd=HERE, capture_output=True,
            text=True, timeout=30).stdout.strip())
    except Exception:                                                # noqa: BLE001
        env["git_commit"] = None
    return env


def _write_audit_summary_md(path: str, reports, summary) -> str:
    """The human-readable counterpart to the JSON audits."""
    lines = ["# ShuttleSet22 Phase 1 - audit summary", "",
             "**Overall: `%s`**" % summary["overall_status"], "",
             "| audit | status |", "|---|---|"]
    for name, status in summary["audits"].items():
        lines.append("| %s | `%s` |" % (name, status))
    lines += ["", "Training is blocked by a FAIL and only by a FAIL. A WARN changes how "
                  "a result must be read; it does not make the result false.", ""]
    for report in reports:
        lines += ["## %s" % report["audit"], "",
                  "| check | status | detail | affected |", "|---|---|---|---:|"]
        for finding in report["findings"]:
            lines.append("| %s | `%s` | %s | %d |"
                         % (finding["check"], finding["status"],
                            finding["detail"].replace("|", "\\|"),
                            finding["affected_count"]))
        actions = [f for f in report["findings"]
                   if f["status"] != "PASS" and f["recommended_action"]]
        if actions:
            lines += ["", "**Recommended actions**", ""]
            for finding in actions:
                lines.append("- `%s`: %s" % (finding["check"],
                                             finding["recommended_action"]))
        lines.append("")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with io.open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines))
    return path


def _record_row(record: dict, partition: str = None) -> Dict[str, Any]:
    """One manifest row. Source identity is preserved in full."""
    row = {
        "sample_id": record["sample_id"],
        "match_id": record["match_id"],
        "set_file": record["set_file"],
        "source_path": record["source_path"],
        "source_line": record["source_line"],
        "source_rally_key": record["source_rally_key"],
        "ball_round": record["ball_round"],
        "frame_num": record["frame_num"],
        "time": record.get("time"),
        "player_slot": record["player_slot"],
        "player_name": record.get("player_name"),
        "original_label": record["original_label"],
        "training_label": record.get("training_label"),
        "applied_action": record.get("applied_action"),
        "tournament": record.get("tournament"),
        "year": record.get("year"),
    }
    if partition:
        row["partition"] = partition
    if record.get("features"):
        row["features"] = record["features"]
    if record.get("exclusion_reason"):
        row["exclusion_reason"] = record["exclusion_reason"]
    if record.get("rejection_reasons"):
        row["rejection_reasons"] = record["rejection_reasons"]
    return row


def resolve_execution_scope(config: Dict[str, Any],
                            gate_state: Dict[str, Any]) -> Dict[str, Any]:
    """
    Which strategy this run may use, under which scope, and where its output goes.

    A config carrying a `comparison` block runs in comparison scope: the strategy comes
    from `comparison_scope`, not from the official gate, and the output is routed away
    from every official path. A config without one is an official run and behaves exactly
    as before - the comparison machinery is additive and cannot change what an official
    run does.

    BOTH GATES MUST PASS FOR A COMPARISON. The comparison gate authorises the strategy;
    the official gate still authorises the label policy, which a comparison shares and
    must not bypass.
    """
    from src.governance import comparison_scope as scope

    comparison = config.get("comparison") or {}
    configured = config["experiment"].get("feature_set")

    if not comparison:
        official = gate_state["selected_strategy"]
        if configured and configured != official:
            raise PhaseBlocked(
                "the config names feature set %r but the approved strategy is %r; the "
                "approved record wins and the mismatch is refused rather than resolved"
                % (configured, official))
        return {"scope": "official", "strategy": official,
                "output_segments": ("shuttleset22",), "comparison": None}

    # ---- comparison scope
    declared_scope = comparison.get("scope")
    if declared_scope != scope.COMPARISON:
        raise PhaseBlocked(
            "the config carries a comparison block whose scope is %r; only %r runs "
            "under the comparison gate" % (declared_scope, scope.COMPARISON))

    # These two must never be true in a comparison config. They are refused rather than
    # ignored: a config that claims promotion is a config someone wrote expecting it.
    for field in ("supersedes_official", "may_become_official_without_new_approval"):
        if comparison.get(field):
            raise PhaseBlocked(
                "the comparison config sets %s=true. A comparison run cannot promote or "
                "supersede anything; promotion is a separate explicit official approval."
                % field)

    strategy = comparison.get("strategy_name") or configured
    if configured and strategy != configured:
        raise PhaseBlocked(
            "the comparison block names %r but experiment.feature_set names %r"
            % (strategy, configured))

    state = scope.evaluate(strategy)
    if not state["comparison_may_run"]:
        raise PhaseBlocked(
            "the comparison gate refuses %s: %s"
            % (strategy, ", ".join(state["blocked"])))
    if state["protocol_mismatches"]:
        raise PhaseBlocked(
            "the comparison protocol has drifted from the official one in %s; the two "
            "runs would not be comparable"
            % ", ".join(state["protocol_mismatches"]))

    official = gate_state["selected_strategy"]
    target = comparison.get("comparison_target")
    if target != official:
        raise PhaseBlocked(
            "the comparison target in the config is %r but the official strategy is %r"
            % (target, official))
    if state["approval"]["comparison_target"] != official:
        raise PhaseBlocked(
            "the recorded approval compares against %r, not the official %r"
            % (state["approval"]["comparison_target"], official))
    if strategy == official:
        raise PhaseBlocked("a strategy cannot be compared against itself")

    return {"scope": scope.COMPARISON, "strategy": strategy,
            # Output lives under `comparison/<strategy>/` - a path no official run can
            # produce, so an artifact's location alone says which experiment made it.
            "output_segments": ("shuttleset22", "comparison", strategy),
            "comparison": {"target": official,
                           "approval": state["approval"],
                           "gate": {k: v for k, v in state.items()
                                    if k != "approval"}}}


def run(config_path: str) -> Dict[str, Any]:
    import yaml
    with io.open(os.path.join(HERE, config_path), encoding="utf-8") as handle:
        config = yaml.safe_load(handle)

    seed = config["experiment"]["seed"]
    # Each run writes into its own timestamped directory. `artifacts/` already holds the
    # BFMD pipeline's outputs and an earlier blocked run's log; writing into shared
    # paths would destroy evidence that a previous run produced.
    run_id = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    # out_root is finalised after the scope is resolved, because a comparison run must
    # not be able to land anywhere an official run could.
    out_root = os.path.join(HERE, config["output"]["root"], "shuttleset22", run_id)
    dataset_dir = os.path.join(out_root, "dataset")
    audit_dir = os.path.join(out_root, "audits")
    baseline_dir = os.path.join(out_root, "baseline")
    started = time.time()

    # -------------------------------------------------------------- 1. the gate
    from src.governance import phase1_gate as gate
    gate_state = gate.evaluate()
    if not gate_state["all_passed"]:
        raise PhaseBlocked(
            "PHASE_1_MAY_BEGIN is false: %s" % ", ".join(gate_state["blocked"]))
    LOG.info("gate: PHASE_1_MAY_BEGIN = True")

    # The feature set comes from the APPROVED strategy, not from this module and not
    # from the config file. Either of those could name a set nobody approved, and the
    # config is the easier of the two to edit without anyone noticing.
    execution = resolve_execution_scope(config, gate_state)
    approved_strategy = execution["strategy"]
    feature_names = adapter.require_valid(approved_strategy)

    out_root = os.path.join(HERE, config["output"]["root"],
                            *execution["output_segments"], run_id)
    dataset_dir = os.path.join(out_root, "dataset")
    audit_dir = os.path.join(out_root, "audits")
    baseline_dir = os.path.join(out_root, "baseline")

    # The frozen official baseline is named in the comparison config. Refuse outright if
    # this run would write anywhere inside it - a path check is cheap and the damage is
    # not recoverable from a report.
    frozen = (config.get("comparison") or {}).get("baseline_run")
    if frozen:
        frozen_abs = os.path.abspath(os.path.join(HERE, frozen))
        if os.path.abspath(out_root).startswith(frozen_abs):
            raise PhaseBlocked(
                "this run would write inside the frozen baseline at %s" % frozen)
    _write_json(os.path.join(out_root, "phase1_gate_status.json"),
                {**gate_state, "checked_at": datetime.datetime.now(
                    datetime.timezone.utc).isoformat(),
                 "execution_scope": execution["scope"]})
    LOG.info("scope: %s | feature set: %s (%d features, approved) | output: %s",
             execution["scope"], approved_strategy, len(feature_names),
             os.path.relpath(out_root, HERE))

    # -------------------------------------------------------------- 2. load + policy
    data_dir = os.path.join(HERE, config["data"]["data_dir"])
    corpus = loader.load_strokes(data_dir)
    strokes = corpus["strokes"]
    for record in strokes:
        record["player_name"] = loader.resolve_player(record)
    policy = loader.load_label_policy(os.path.join(HERE, config["data"]["label_policy"]))
    applied = loader.apply_label_policy(strokes, policy)
    if not applied["reconciles"]:
        raise PhaseBlocked("label policy lost rows; kept + excluded != loaded")
    class_map = loader.build_class_map(applied["kept"])
    LOG.info("labels: %d loaded, %d kept, %d excluded, %d classes",
             len(strokes), applied["total_kept"], applied["total_excluded"],
             class_map["class_count"])

    # -------------------------------------------------------------- 3. features
    built = adapter.adapt(applied["kept"], data_dir, approved_strategy)
    if built["vectors"]:
        produced = tuple(built["vectors"][0]["features"].keys())
        if set(produced) != set(feature_names):
            raise PhaseBlocked(
                "the adapter produced %s but the approved strategy declares %s"
                % (sorted(produced), sorted(feature_names)))
    if not built["reconciles"]:
        raise PhaseBlocked("adapter lost rows; vectors + rejected != kept")
    vectors = built["vectors"]
    schema = adapter.feature_schema(vectors, approved_strategy)
    LOG.info("features: %d vectors from %d kept strokes (%d rejected)",
             built["vector_count"], built["input_count"], built["rejected_count"])

    # -------------------------------------------------------------- 4. splits
    match_players = collections.defaultdict(set)
    for record in vectors:
        if record.get("player_name"):
            match_players[record["match_id"]].add(record["player_name"])
    split = splitter.build(vectors, match_players, seed,
                           config["split"]["validation_share"])
    stats = splitter.statistics(vectors, split["assignment"])
    LOG.info("split: %s", {p: v["samples"] for p, v in stats["per_partition"].items()})

    # -------------------------------------------------------------- 5. audits
    annotation = audits.annotation_audit(strokes, applied["kept"],
                                         applied["excluded"], class_map)
    feature = audits.feature_audit(vectors, feature_names)
    leakage = audits.leakage_audit(vectors, split["assignment"])
    summary = audits.summarise([annotation, feature, leakage])

    _write_json(os.path.join(audit_dir, "annotation_audit.json"), annotation)
    _write_json(os.path.join(audit_dir, "dataset_audit.json"), annotation)
    _write_json(os.path.join(audit_dir, "feature_audit.json"), feature)
    _write_json(os.path.join(audit_dir, "leakage_audit.json"), leakage)
    label_audit = {
        "policy_source": config["data"]["label_policy"],
        "actions": applied["actions"],
        "counts_before": applied["counts_before"],
        "counts_after": applied["counts_after"],
        "total_before": applied["total_before"],
        "total_kept": applied["total_kept"],
        "total_excluded": applied["total_excluded"],
        "excluded_rows_retained_in_manifest": True,
        "excluded_sample_ids": [r["sample_id"] for r in applied["excluded"]][:200],
        "rule": "every excluded row keeps its original label and an exclusion reason; "
                "no source row is deleted",
    }
    _write_json(os.path.join(audit_dir, "unknown_label_audit.json"), label_audit)
    _write_json(os.path.join(audit_dir, "label_audit.json"), label_audit)
    LOG.info("audits: %s", summary["audits"])

    # -------------------------------------------------------------- 6. artifacts
    _write_json(os.path.join(dataset_dir, "feature_schema.json"), schema)
    _write_json(os.path.join(dataset_dir, "class_map.json"), class_map)
    _write_json(os.path.join(dataset_dir, "split_manifest.json"), {**split, **stats})
    header = {"run_version": RUN_VERSION, "feature_set": approved_strategy,
              "feature_schema_version": schema["feature_schema_version"],
              "class_map_version": class_map["class_map_version"], "seed": seed}
    _write_jsonl(os.path.join(dataset_dir, "dataset_manifest.jsonl"), header,
                 [_record_row(r, split["assignment"].get(r["match_id"]))
                  for r in vectors]
                 + [_record_row(r) for r in applied["excluded"]]
                 + [_record_row(r) for r in built["rejected"]])
    for partition in ("TRAIN", "VALIDATION", "TEST"):
        rows = [r for r in vectors
                if split["assignment"].get(r["match_id"]) == partition]
        _write_jsonl(os.path.join(dataset_dir,
                                  {"VALIDATION": "val"}.get(partition,
                                                            partition.lower())
                                  + ".jsonl"),
                     {**header, "partition": partition}, [_record_row(r, partition)
                                                          for r in rows])
    # Every row that did not become a training sample, with the reason. Excluded and
    # rejected rows are kept together here so "why is the corpus smaller than the raw
    # file" has one answer rather than three places to look.
    _write_jsonl(os.path.join(dataset_dir, "exclusions.jsonl"),
                 {**header, "content": "rows excluded by the label policy or rejected "
                                       "by the feature adapter"},
                 [_record_row(r) for r in applied["excluded"]]
                 + [_record_row(r) for r in built["rejected"]])

    if summary["overall_status"] in config["audits"]["block_training_on"]:
        _write_json(os.path.join(audit_dir, "audit_summary.json"), summary)
        raise PhaseBlocked(
            "audits returned %s (%s). No model was fitted and no checkpoint written."
            % (summary["overall_status"], ", ".join(summary["failed_audits"])))
    _write_json(os.path.join(audit_dir, "audit_summary.json"), summary)
    _write_audit_summary_md(os.path.join(audit_dir, "audit_summary.md"),
                            [annotation, feature, leakage], summary)

    # -------------------------------------------------------------- 6b. approval summary
    guodu = "\u904e\u5ea6\u5207\u7403"
    unknown = "\u672a\u77e5\u7403\u7a2e"
    guodu_entry = next((c for c in class_map["classes"]
                        if c["label"] == guodu), None)
    approval = {
        "run_id": run_id,
        "execution_scope": execution["scope"],
        "comparison_target": (execution["comparison"] or {}).get("target"),
        "governance": {"PHASE_1_MAY_BEGIN": gate_state["all_passed"],
                       "conditions": gate_state["conditions"]},
        "selected_strategy": approved_strategy,
        "feature_count": len(feature_names),
        "feature_order": list(feature_names),
        "feature_schema_version": schema["feature_schema_version"],
        "dataset_rows": len(vectors),
        "input_rows": len(strokes),
        "class_map": {c["label"]: c["class_index"] for c in class_map["classes"]},
        "class_count": class_map["class_count"],
        "guodu": guodu_entry,
        "unknown_excluded": applied["total_excluded"],
        "splits": {p: v["samples"] for p, v in stats["per_partition"].items()},
        "group_overlap": split["player_overlap"],
        "audits": summary["audits"],
        "environment": _environment(),
        "config_path": config_path,
        "output_directory": os.path.relpath(out_root, HERE),
        "training_authorised": (gate_state["all_passed"]
                                and summary["training_permitted_by_audits"]),
    }
    _write_json(os.path.join(out_root, "pre_training_approval_summary.json"), approval)
    LOG.info("PRE-TRAINING SUMMARY: strategy=%s features=%d rows=%d classes=%d "
             "splits=%s audits=%s TRAINING_AUTHORISED=%s",
             approved_strategy, len(feature_names), len(vectors),
             class_map["class_count"], approval["splits"], summary["audits"],
             approval["training_authorised"])
    if not approval["training_authorised"]:
        raise PhaseBlocked("training is not authorised by the pre-training summary")

    # -------------------------------------------------------------- 7. train
    import joblib
    import numpy as np

    partitions = {}
    for partition in ("TRAIN", "VALIDATION", "TEST"):
        rows = [r for r in vectors
                if split["assignment"].get(r["match_id"]) == partition]
        X, y, ids = models.to_matrix(rows, feature_names)
        partitions[partition] = {"X": X, "y": y, "ids": ids, "records": rows}

    # Every class the policy produced, including those no vector could represent.
    all_labels = [c["label"] for c in class_map["classes"]]
    os.makedirs(os.path.join(baseline_dir, "checkpoints"), exist_ok=True)
    import shutil
    shutil.copy2(os.path.join(HERE, config_path),
                 os.path.join(baseline_dir, "config.yaml"))
    _write_json(os.path.join(baseline_dir, "class_map.json"), class_map)
    _write_json(os.path.join(baseline_dir, "feature_schema.json"), schema)
    metrics_rows: List[Dict[str, Any]] = []
    trained: Dict[str, Any] = {}
    for name in config["model"]["candidates"]:
        LOG.info("fitting %s on %d training samples", name,
                 len(partitions["TRAIN"]["y"]))
        model = models.build(name, seed, config["model"]["class_weight"])
        t0 = time.time()
        try:
            model.fit(partitions["TRAIN"]["X"], partitions["TRAIN"]["y"])
        except Exception as error:                                   # noqa: BLE001
            LOG.error("%s failed to fit: %s: %s", name, type(error).__name__, error)
            metrics_rows.append({"model": name, "status": "FIT_FAILED",
                                 "error": f"{type(error).__name__}: {error}"})
            continue
        seconds = time.time() - t0

        # These learners are not epoch-based. Recording the iteration count each one
        # actually ran is honest; inventing an "epochs" column would not be.
        inner = (getattr(model, "named_steps", {}).get("model", model)
                 if hasattr(model, "named_steps") else model)
        iterations = None
        for attribute in ("n_iter_", "n_estimators_", "n_estimators"):
            value = getattr(inner, attribute, None)
            if value is not None:
                iterations = (int(max(value)) if hasattr(value, "__iter__")
                              else int(value))
                break

        train_score = evaluator.evaluate(
            model, partitions["TRAIN"]["X"], partitions["TRAIN"]["y"],
            partitions["TRAIN"]["ids"], partitions["TRAIN"]["records"], "TRAIN",
            False, all_labels)
        val_score = evaluator.evaluate(
            model, partitions["VALIDATION"]["X"], partitions["VALIDATION"]["y"],
            partitions["VALIDATION"]["ids"], partitions["VALIDATION"]["records"],
            "VALIDATION", False, all_labels)
        if not np.isfinite(val_score["macro_f1"]):
            raise PhaseBlocked("%s produced a non-finite validation score" % name)

        path = os.path.join(baseline_dir, "checkpoints", "%s.joblib" % name)
        joblib.dump({"model": model, "feature_names": list(feature_names),
                     "class_map": class_map, "seed": seed,
                     "feature_schema_version": schema["feature_schema_version"]}, path)
        trained[name] = {"model": model, "checkpoint": path,
                         "validation": val_score, "train": train_score,
                         "fit_seconds": round(seconds, 2),
                         "training_iterations": iterations}
        metrics_rows.append({
            "model": name, "status": "FITTED", "fit_seconds": round(seconds, 2),
            "training_iterations": iterations,
            "training_samples": len(partitions["TRAIN"]["y"]),
            "train_accuracy": train_score["accuracy"],
            "train_macro_f1": train_score["macro_f1"],
            "validation_accuracy": val_score["accuracy"],
            "validation_balanced_accuracy": val_score["balanced_accuracy"],
            "validation_macro_f1": val_score["macro_f1"],
            "validation_weighted_f1": val_score["weighted_f1"],
            "checkpoint": os.path.relpath(path, HERE)})
        LOG.info("%s: val macro-F1 %.4f  accuracy %.4f  (%.1fs)",
                 name, val_score["macro_f1"], val_score["accuracy"], seconds)

    if not trained:
        raise PhaseBlocked("every candidate failed to fit; no checkpoint was written")

    metric = config["model"]["selection_metric"]
    best_name = max(trained, key=lambda n: trained[n]["validation"][metric])
    LOG.info("selected %s on validation %s (test split not read until now)",
             best_name, metric)

    # -------------------------------------------------------------- 8. test, once
    best = trained[best_name]
    test_score = evaluator.evaluate(
        best["model"], partitions["TEST"]["X"], partitions["TEST"]["y"],
        partitions["TEST"]["ids"], partitions["TEST"]["records"], "TEST",
        split["train_test_player_disjoint"], all_labels)

    with io.open(os.path.join(baseline_dir, "metrics.csv"), "w", encoding="utf-8",
                 newline="") as handle:
        columns = sorted({k for row in metrics_rows for k in row})
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for row in metrics_rows:
            writer.writerow(row)

    final = {
        "run_version": RUN_VERSION,
        "status": "TRAINING_COMPLETED",
        "completed_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "wall_seconds": round(time.time() - started, 1),
        "config": config,
        "approved_feature_strategy": approved_strategy,
        "feature_names": list(feature_names),
        "feature_set_validation": adapter.validate_feature_set(approved_strategy),
        "environment": _environment(),
        "gate": gate_state,
        "label_policy": {k: v["decision"] for k, v in policy.items()},
        "dataset": {
            "strokes_loaded": len(strokes),
            "kept_after_label_policy": applied["total_kept"],
            "excluded_by_label_policy": applied["total_excluded"],
            "vectors_built": built["vector_count"],
            "rejected_by_adapter": built["rejected_count"],
            "rejection_reasons": built["rejection_reason_counts"],
            "classes": class_map["class_count"],
        },
        "split": {k: v for k, v in split.items() if k != "assignment"},
        "split_statistics": stats,
        "audits": summary,
        "selected_model": best_name,
        "selection_metric": metric,
        "selection_partition": config["model"]["selection_partition"],
        "checkpoint": os.path.relpath(best["checkpoint"], HERE),
        "run_id": run_id,
        "execution_scope": execution["scope"],
        "comparison": execution["comparison"],
        "official_strategy_at_run_time": gate_state["selected_strategy"],
        "output_directory": os.path.relpath(out_root, HERE),
        "training_actually_ran": True,
        "training_samples": len(partitions["TRAIN"]["y"]),
        "candidates": {n: {"validation_macro_f1": t["validation"]["macro_f1"],
                           "validation_accuracy": t["validation"]["accuracy"],
                           "fit_seconds": t["fit_seconds"],
                           "training_iterations": t["training_iterations"]}
                       for n, t in trained.items()},
        "validation": best["validation"],
        "test": test_score,
        "classes_absent_from_every_split": {
            label: {"kept_count": next(c["count"] for c in class_map["classes"]
                                       if c["label"] == label),
                    "reason": "a serve is the first stroke of its rally, so it has no "
                              "predecessor and no reconstructed pre-contact feature"}
            for label in all_labels
            if label not in {r.get("training_label") for r in vectors}},
        "output_directory": os.path.relpath(out_root, HERE),
        "limitations": [
            split["limitation"],
            split["project_created_split"],
            schema["duplication_note"],
            "Serves are structurally absent: every pre-contact feature needs a "
            "preceding stroke, so the first stroke of each rally has no vector.",
            "%d strokes were rejected for missing hit/landing coordinates or an "
            "incomplete predecessor." % built["rejected_count"],
            "Three pose features of the project's 19 are unavailable in ShuttleSet22 "
            "and were never imputed; this model is NOT comparable to a 19-feature "
            "BFMD model.",
        ],
    }
    _write_json(os.path.join(baseline_dir, "final_summary.json"), final)
    _write_json(os.path.join(baseline_dir, "validation_metrics.json"),
                best["validation"])
    _write_json(os.path.join(baseline_dir, "test_metrics.json"), test_score)
    return final


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="configs/shuttleset22_baseline.yaml")
    args = parser.parse_args(argv)

    baseline_dir = os.path.join(HERE, "artifacts", "baseline")
    os.makedirs(baseline_dir, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.FileHandler(os.path.join(baseline_dir, "training.log"),
                                      encoding="utf-8"),
                  logging.StreamHandler(sys.stdout)])
    try:
        final = run(args.config)
    except PhaseBlocked as error:
        LOG.error("BLOCKED: %s", error)
        return 1
    # The log handler is created before the run id exists, so the live log lives at a
    # fixed path. Copy it beside the run it describes, or the run directory is the only
    # artifact set without its own log.
    try:
        import shutil
        shutil.copy2(os.path.join(baseline_dir, "training.log"),
                     os.path.join(HERE, final["output_directory"], "baseline",
                                  "training.log"))
    except Exception as error:                                       # noqa: BLE001
        LOG.warning("could not copy the training log into the run directory: %s", error)

    print(json.dumps({
        "status": final["status"],
        "selected_model": final["selected_model"],
        "validation_macro_f1": final["validation"]["macro_f1"],
        "test_macro_f1": final["test"]["macro_f1"],
        "test_accuracy": final["test"]["accuracy"],
        "test_balanced_accuracy": final["test"]["balanced_accuracy"],
        "checkpoint": final["checkpoint"],
    }, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
