"""
The Phase 1 approval gate. Reads the two decision records; decides nothing.

WHY A GATE MODULE AND NOT A CONVERSATION
    "The feature strategy was approved" is not checkable. A field in a file is. This
    module reads `reports/feature_strategy_decision.json` and
    `reports/label_review/shuttleset22_label_decisions.json` and reports whether Phase 1
    may begin, so the approval is an artefact with a named approver and a timestamp
    rather than a remembered exchange.

FAIL CLOSED, AND STAY OPENABLE
    Both decisions default to unapproved and nothing in this module can approve them:
    `record_approval` requires a named human approver and refuses every identity that
    names this process. But the open path is reachable and tested - a gate nobody can
    open is as broken as one that opens itself, and this repository has shipped four of
    the former.

WHAT APPROVAL DOES NOT DO
    Approving the feature strategy does not make a 12-feature model comparable to a
    19-feature one, and approving the label policy does not resolve whether 過度切球 is a
    typo. Both records carry their consequences forward so a later reader sees what was
    accepted, not merely that something was.
"""
from __future__ import annotations

import datetime
import io
import json
import os
from typing import Any, Dict, Optional, Sequence

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

STRATEGY_PATH = os.path.join(HERE, "reports", "feature_strategy_decision.json")
LABEL_PATH = os.path.join(HERE, "reports", "label_review",
                          "shuttleset22_label_decisions.json")

AWAITING = "AWAITING_APPROVAL"
APPROVED = "APPROVED"

# Every strategy a human may select. OPTION_B_12_FEATURE stays listed: it WAS approved,
# and a register that drops a superseded option cannot explain why the current one
# exists. Selecting it again is allowed and then blocked by `feature_strategy_computable`
# with the measured reason, rather than being silently unavailable.
VALID_STRATEGIES = ("OPTION_A_19_PLUS_MASK", "OPTION_B_5_FEATURE",
                    "OPTION_B_12_FEATURE", "OPTION_B_10_FEATURE")

# Every handling a reviewer may choose for a label under review. A decision outside this
# set is refused rather than stored: an unrecognised string would read as "decided" to
# every downstream check while meaning nothing.
VALID_LABEL_DECISIONS = ("MAP_TO_CANONICAL_CLASS", "KEEP_AS_ITS_OWN_CLASS",
                         "EXCLUDE_FROM_TRAINING", "KEEP_AS_AUXILIARY_UNKNOWN",
                         "PRESERVE_UNCHANGED_PENDING_MANUAL_REVIEW")

# A decision that leaves the label unresolved is recorded, but it does not open the gate:
# "review it later" is an answer to the question and not a resolution of it.
NON_RESOLVING = ("PRESERVE_UNCHANGED_PENDING_MANUAL_REVIEW",)


class ApprovalError(ValueError):
    """Refusal to record something that is not an approval."""


def _read(path: str) -> Dict[str, Any]:
    if not os.path.exists(path):
        return {}
    with io.open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _write(path: str, payload: Dict[str, Any]) -> str:
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, indent=1, ensure_ascii=False))
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)
    return path


def strategy_feature_report(strategy: Optional[str]) -> Dict[str, Any]:
    """
    Whether the selected strategy can actually be built, from the feature module.

    The feature names live in `shuttleset22_adapter` and are IMPORTED here. A second copy
    in the governance layer would drift from the one the pipeline builds, and the weaker
    of the two would decide what ships.
    """
    if not strategy:
        return {"strategy": None, "valid": False,
                "problems": ["no strategy selected"]}
    try:
        from src.features.shuttleset22_adapter import validate_feature_set
        return validate_feature_set(strategy)
    except Exception as error:                                       # noqa: BLE001
        return {"strategy": strategy, "valid": False,
                "problems": ["%s: %s" % (type(error).__name__, error)]}


def _names_this_process(who: str) -> Optional[str]:
    """
    Reuse the reviewer-name guard rather than writing a second one.

    A second copy would drift from the first, and the drift would be invisible: the
    weaker of the two becomes the one that matters.
    """
    from streamlit_app.services.domain_review_service import _names_this_process as guard
    return guard(who, who)


def evaluate(strategy: Optional[Dict[str, Any]] = None,
             labels: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Whether Phase 1 may begin. Pure function of the two records.

    Both arguments are injectable so the OPEN direction is reachable in a test without
    editing the repository's own decision files.
    """
    strategy = _read(STRATEGY_PATH) if strategy is None else strategy
    labels = _read(LABEL_PATH) if labels is None else labels

    selected = strategy.get("selected_option")
    label_rows = labels.get("labels") or []
    decisions = {row.get("exact_original_spelling"): row.get("reviewer_decision")
                 for row in label_rows}
    undecided = sorted(k for k, v in decisions.items() if not v)
    unresolved = sorted(k for k, v in decisions.items() if v in NON_RESOLVING)

    feature_report = strategy_feature_report(
        selected if selected in VALID_STRATEGIES else None)
    conditions = {
        "feature_strategy_selected": selected in VALID_STRATEGIES,
        "feature_strategy_approved": strategy.get("status") == APPROVED,
        # A strategy can be validly SELECTED and still not be buildable on this corpus.
        # OPTION_B_12_FEATURE is exactly that case, so the two are separate conditions:
        # the gate says which one failed instead of reporting a single opaque refusal.
        "feature_strategy_computable": bool(feature_report.get("valid")),
        "label_policy_approved": bool(labels.get("policy_approved")),
        "every_label_decided": bool(label_rows) and not undecided,
        "every_label_resolved": bool(label_rows) and not unresolved,
    }
    # The comparison scope introduced a second kind of strategy approval, so the
    # official conditions carry `official_strategy_*` names too. Both spellings are
    # emitted: renaming outright would break readers that already parse this dict, and a
    # silent rename is the kind of change that surfaces as a mystery six months later.
    conditions.update({
        "official_strategy_selected": conditions["feature_strategy_selected"],
        "official_strategy_approved": conditions["feature_strategy_approved"],
        "official_strategy_computable": conditions["feature_strategy_computable"],
    })
    blocked = [name for name, ok in conditions.items()
               if not ok and not name.startswith("official_strategy_")]
    return {
        "conditions": conditions,
        "official_strategy": selected if selected in VALID_STRATEGIES else None,
        "execution_scope": "official",
        "blocked": blocked,
        "all_passed": not blocked,
        "first_blocking_condition": blocked[0] if blocked else None,
        "selected_strategy": selected if selected in VALID_STRATEGIES else None,
        "feature_set": feature_report,
        "label_decisions": decisions,
        "labels_undecided": undecided,
        "labels_deferred_to_manual_review": unresolved,
        "phase_1_may_begin": not blocked,
        "rule": ("Phase 1 begins only when a named human has selected a valid feature "
                 "strategy AND resolved every label under review. A label deferred to "
                 "manual review is recorded but does not open the gate."),
    }


def record_strategy(option: str, approver: str, note: str = "",
                    path: str = STRATEGY_PATH,
                    supersede: bool = False) -> Dict[str, Any]:
    """
    Record the OFFICIAL feature strategy. Refuses anything that is not a decision.

    Replacing an existing, different official strategy requires `supersede=True`. Without
    it, a command meant as "approve this for a comparison" would quietly retire the
    project's baseline, and the retirement would be discovered only when someone asked
    why the official numbers no longer had an approval behind them.
    """
    if option not in VALID_STRATEGIES:
        raise ApprovalError(
            f"{option!r} is not one of {VALID_STRATEGIES}. An unrecognised option would "
            f"read as decided to every downstream check while meaning nothing.")
    if not approver or not str(approver).strip():
        raise ApprovalError("an approval requires a named approver")
    banned = _names_this_process(approver)
    if banned:
        raise ApprovalError(
            f"{banned!r} may not approve a feature strategy. This process cannot be the "
            f"authority whose absence it reports.")

    record = _read(path)
    current = record.get("selected_option")
    if current and current != option and not supersede:
        raise ApprovalError(
            f"{current!r} is already the approved OFFICIAL strategy. Approving "
            f"{option!r} officially would supersede it. Pass supersede=True "
            f"(--supersede) if that is intended, or approve {option!r} in comparison "
            f"scope instead:\n"
            f"  python scripts/approve_phase1.py --strategy {option} "
            f"--scope comparison --compare-against {current} --approver \"...\"")
    # The previous selection is appended, never overwritten. A governance record that
    # keeps only the latest answer cannot show that an earlier one was made in good
    # faith and superseded for a measured reason.
    if record.get("selected_option") and record["selected_option"] != option:
        history = record.setdefault("superseded_selections", [])
        history.append({
            "selected_option": record["selected_option"],
            "status": record.get("status"),
            "decided_by": record.get("decided_by"),
            "decided_at": record.get("decided_at"),
            "approval_note": record.get("approval_note"),
            "superseded_at": datetime.datetime.now(
                datetime.timezone.utc).isoformat(),
            "superseded_by": option,
            "why": strategy_feature_report(record["selected_option"]).get("problems"),
        })
    record.update(selected_option=option, status=APPROVED, decided_by=approver,
                  decided_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                  approval_note=note or None)
    _write(path, record)
    return record


def record_label_decision(label: str, decision: str, approver: str, note: str = "",
                          path: str = LABEL_PATH) -> Dict[str, Any]:
    """Record one label decision. The label must already be under review."""
    if decision not in VALID_LABEL_DECISIONS:
        raise ApprovalError(f"{decision!r} is not one of {VALID_LABEL_DECISIONS}")
    if not approver or not str(approver).strip():
        raise ApprovalError("a label decision requires a named approver")
    banned = _names_this_process(approver)
    if banned:
        raise ApprovalError(f"{banned!r} may not decide a label")

    record = _read(path)
    rows = record.get("labels") or []
    target = [r for r in rows if r.get("exact_original_spelling") == label]
    if not target:
        known = [r.get("exact_original_spelling") for r in rows]
        raise ApprovalError(
            f"{label!r} is not under review. Known labels: {known}. A decision about a "
            f"label nobody raised is not a decision about this corpus.")
    target[0].update(reviewer_decision=decision, decided_by=approver,
                     decided_at=datetime.datetime.now(
                         datetime.timezone.utc).isoformat(),
                     decision_note=note or None)

    decided = [r for r in rows if r.get("reviewer_decision")]
    record["policy_approved"] = len(decided) == len(rows)
    record["status"] = APPROVED if record["policy_approved"] else AWAITING
    _write(path, record)
    return record


def require_open(state: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Raise unless Phase 1 may begin. The call every training entry point makes first.
    """
    state = evaluate() if state is None else state
    if not state["all_passed"]:
        raise ApprovalError(
            "Phase 1 is blocked: %s. No model may be trained and no model directory may "
            "be created while any of these is false."
            % ", ".join(state["blocked"]))
    return state


def summary(state: Optional[Dict[str, Any]] = None) -> str:
    state = evaluate() if state is None else state
    lines = ["PHASE_1_MAY_BEGIN = %s" % state["phase_1_may_begin"], ""]
    for name, ok in state["conditions"].items():
        lines.append("  %-32s %s" % (name, "PASS" if ok else "BLOCKED"))
    report = state.get("feature_set") or {}
    if report.get("strategy"):
        lines.append("\n  feature strategy: %s (%d features)"
                     % (report["strategy"], report.get("feature_count", 0)))
    for problem in (report.get("problems") or []):
        lines.append("    - %s" % problem)
    if state["labels_undecided"]:
        lines.append("\n  undecided labels: %s" % ", ".join(state["labels_undecided"]))
    if state["labels_deferred_to_manual_review"]:
        lines.append("  deferred to manual review: %s"
                     % ", ".join(state["labels_deferred_to_manual_review"]))
    return "\n".join(lines)
