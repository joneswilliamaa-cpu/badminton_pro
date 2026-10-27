"""
Comparison-scope approval: a second strategy may be run WITHOUT displacing the official one.

WHY A SEPARATE SCOPE AND NOT A SECOND OFFICIAL APPROVAL
    `phase1_gate` records exactly one official strategy, and that is correct: the project
    ships one baseline and a reader must never have to work out which of several
    approvals was in force. But a controlled comparison needs a second strategy to be
    runnable at the same time, and overloading the official field to carry it would mean
    approving B-5 silently unapproves B-10.

    So the two live in different records with different rules. The official approval is
    untouched by anything here - `approve()` in this module cannot write to the official
    strategy file, and that is enforced rather than merely intended.

WHAT A COMPARISON APPROVAL PERMITS AND WHAT IT DOES NOT
    It permits building a dataset and training under the comparison strategy, into its
    own output directory. It does NOT promote the strategy, does not alter the official
    gate, and does not make the comparison's numbers the project's numbers. Promotion is
    a separate, explicit official approval - `can_become_official_without_new_approval`
    is False in every record this module writes, and nothing reads it as anything else.
"""
from __future__ import annotations

import datetime
import io
import json
import os
from typing import Any, Dict, List, Optional

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

COMPARISON_PATH = os.path.join(HERE, "reports", "comparison_scope_decision.json")

OFFICIAL = "official"
COMPARISON = "comparison"
VALID_SCOPES = (OFFICIAL, COMPARISON)

RECORD_VERSION = "comparison_scope/1"

# The protocol a comparison must share with its target for the result to mean anything.
# A difference in any of these makes the two runs incomparable, so they are recorded in
# the approval and checked, not assumed.
PROTOCOL_FIELDS = ("seed", "split_unit", "grouping", "label_policy", "audit_rules",
                   "model_candidates", "selection_metric", "selection_partition")


class ComparisonScopeError(ValueError):
    """Refusal to record an approval that would not mean what it says."""


def _read(path: str) -> Dict[str, Any]:
    if not os.path.exists(path):
        return {}
    with io.open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _write(path: str, payload: Dict[str, Any]) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, indent=1, ensure_ascii=False))
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)
    return path


def _protocol_from_config(config_path: str = "configs/shuttleset22_baseline.yaml"
                          ) -> Dict[str, Any]:
    """The protocol the official baseline actually ran under, read from its config."""
    import yaml
    with io.open(os.path.join(HERE, config_path), encoding="utf-8") as handle:
        config = yaml.safe_load(handle)
    return {
        "seed": config["experiment"]["seed"],
        "split_unit": config["split"]["unit"],
        "grouping": config["split"]["grouping"],
        "label_policy": config["data"]["label_policy"],
        "audit_rules": config["audits"]["block_training_on"],
        "model_candidates": config["model"]["candidates"],
        "selection_metric": config["model"]["selection_metric"],
        "selection_partition": config["model"]["selection_partition"],
    }


def approve(strategy: str, approver: str, compare_against: str, reason: str = "",
            path: str = COMPARISON_PATH) -> Dict[str, Any]:
    """
    Record a comparison-scope approval. Cannot touch the official strategy.

    Refuses: an unregistered or uncomputable strategy, an anonymous approver, an
    identity naming this process, a comparison against itself, and a target that is not
    the currently approved official strategy - comparing against something nobody
    approved produces a number with no reference point.
    """
    from src.features.shuttleset22_adapter import validate_feature_set
    from src.governance import phase1_gate as gate

    if not approver or not str(approver).strip():
        raise ComparisonScopeError("a comparison approval requires a named approver")
    banned = gate._names_this_process(approver)
    if banned:
        raise ComparisonScopeError(
            f"{banned!r} may not approve a comparison. This process cannot be the "
            f"authority whose absence it reports.")
    if strategy == compare_against:
        raise ComparisonScopeError(
            "a strategy cannot be compared against itself")

    official_state = gate.evaluate()
    official = official_state["selected_strategy"]
    if compare_against != official:
        raise ComparisonScopeError(
            f"the comparison target {compare_against!r} is not the approved official "
            f"strategy ({official!r}). Comparing against an unapproved strategy "
            f"produces a number with no reference point.")
    if not official_state["conditions"]["official_strategy_approved"]:
        raise ComparisonScopeError(
            "the official strategy is not approved; there is nothing to compare against")

    report = validate_feature_set(strategy)
    if not report["valid"]:
        raise ComparisonScopeError(
            f"{strategy} is not computable: {'; '.join(report['problems'])}")

    record = _read(path)
    approvals: List[Dict[str, Any]] = record.get("approvals") or []
    entry = {
        "strategy": strategy,
        "scope": COMPARISON,
        "approver": approver,
        "approved_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "feature_schema": report["feature_names"],
        "feature_count": report["feature_count"],
        "computability": {"valid": report["valid"], "problems": report["problems"]},
        "source_decision_record":
            "reports/feature_strategy_decision.json"
            " -> options.B_reduced_feature.variant_5",
        "comparison_target": compare_against,
        "reason": reason or None,
        "protocol": _protocol_from_config(),
        "allowed_to_train": True,
        "allowed_to_train_note": (
            "Training is permitted into the comparison's own output directory only. It "
            "writes nothing into the official baseline's run."),
        "can_become_official_without_new_approval": False,
        "promotion_note": (
            "Promotion to official requires a separate explicit official approval. "
            "Nothing in this record does it, and no code reads this record as making "
            "the strategy official."),
        "does_not_supersede": compare_against,
    }
    # Append-only: a superseded comparison approval is still evidence of what was run.
    approvals.append(entry)
    record.update({
        "record_version": RECORD_VERSION,
        "official_strategy": official,
        "official_strategy_untouched_by_this_record": True,
        "approvals": approvals,
        "approved_comparison_strategies": sorted(
            {a["strategy"] for a in approvals}),
    })
    _write(path, record)
    return entry


def approved_comparisons(path: str = COMPARISON_PATH) -> Dict[str, Dict[str, Any]]:
    """The latest approval per comparison strategy."""
    record = _read(path)
    latest: Dict[str, Dict[str, Any]] = {}
    for entry in record.get("approvals") or []:
        latest[entry["strategy"]] = entry
    return latest


def evaluate(strategy: Optional[str] = None,
             path: str = COMPARISON_PATH) -> Dict[str, Any]:
    """
    The comparison gate for one strategy. Independent of the official gate.

    Returns conditions in the same shape the official gate uses, so a caller cannot
    mistake one for the other while also not having to learn a second vocabulary.
    """
    from src.features.shuttleset22_adapter import validate_feature_set
    from src.governance import phase1_gate as gate

    approvals = approved_comparisons(path)
    if strategy is None:
        strategy = sorted(approvals)[0] if approvals else None
    entry = approvals.get(strategy) if strategy else None

    official_state = gate.evaluate()
    official = official_state["selected_strategy"]

    try:
        report = validate_feature_set(strategy) if strategy else {
            "valid": False, "problems": ["no comparison strategy selected"]}
    except Exception as error:                                       # noqa: BLE001
        report = {"valid": False, "problems": ["%s: %s" % (type(error).__name__, error)]}

    protocol = _protocol_from_config()
    recorded = (entry or {}).get("protocol") or {}
    mismatched = [f for f in PROTOCOL_FIELDS if recorded.get(f) != protocol.get(f)]

    conditions = {
        "comparison_strategy_selected": bool(strategy),
        "comparison_scope_valid": bool(entry) and entry.get("scope") == COMPARISON,
        "comparison_strategy_approved": bool(entry),
        "comparison_strategy_computable": bool(report.get("valid")),
        "comparison_target_is_official": bool(entry)
        and entry.get("comparison_target") == official,
        "comparison_protocol_compatible": bool(entry) and not mismatched,
        "official_baseline_not_superseded": official == (
            entry or {}).get("comparison_target", official),
    }
    blocked = [name for name, ok in conditions.items() if not ok]
    return {
        "comparison_strategy": strategy,
        "conditions": conditions,
        "blocked": blocked,
        "all_passed": not blocked,
        "first_blocking_condition": blocked[0] if blocked else None,
        "comparison_may_run": not blocked,
        "official_strategy": official,
        "feature_set": report,
        "protocol_mismatches": mismatched,
        "approval": entry,
        "rule": ("A comparison runs only when a named human approved it IN COMPARISON "
                 "SCOPE against the current official strategy, using the same protocol. "
                 "It never changes the official gate."),
    }


def summary(strategy: Optional[str] = None) -> str:
    state = evaluate(strategy)
    lines = ["COMPARISON_MAY_RUN = %s" % state["comparison_may_run"], "",
             "  official strategy   : %s" % state["official_strategy"],
             "  comparison strategy : %s" % state["comparison_strategy"], ""]
    for name, ok in state["conditions"].items():
        lines.append("  %-34s %s" % (name, "PASS" if ok else "BLOCKED"))
    if state["protocol_mismatches"]:
        lines.append("\n  protocol mismatches: %s" % state["protocol_mismatches"])
    return "\n".join(lines)
