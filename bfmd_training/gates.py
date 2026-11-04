"""
Phase 8 - the training-readiness gates.

FIFTEEN CONDITIONS, TWO KINDS
    Ten are governance gates: things a human must have decided. Five are dataset
    conditions: things the data must actually be. Both kinds are required, and the
    distinction matters because they fail for different reasons and are cleared by
    different people. A reviewer can clear a governance gate in an afternoon; nobody can
    clear `complete_feature_vectors == approved_training_samples` by deciding anything.

BOTH DIRECTIONS
    `evaluate` is a pure function of injected state. A gate that cannot be opened by any
    input is worse than one that opens by accident: the closed answer looks correct
    forever, so no check of today's result will ever catch it. The tests drive every one
    of the fifteen to both positions.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

GOVERNANCE_GATES = (
    "registered_domain_reviewer_exists",
    "serve_taxonomy_approved",
    "defence_definition_approved",
    "defensive_label_mappings_approved",
    "related_labels_reviewed",
    "missing_video_policy_verified",
    "duplicate_handling_verified",
    "player_overlap_reported",
    "valid_split_approved",
    "feature_vectors_verified",
)

DATASET_CONDITIONS = (
    "approved_training_samples_positive",
    "feature_vectors_match_approved_samples",
    "no_invalid_feature_vectors",
    "no_unresolved_label_conflicts",
    "training_eligible_samples_positive",
)

ALL_CONDITIONS = GOVERNANCE_GATES + DATASET_CONDITIONS

BLOCKED = "TRAINING_BLOCKED"
PERMITTED = "TRAINING_PERMITTED"


def evaluate(state: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Evaluate all fifteen conditions against `state`."""
    s = dict(state or {})

    approved = int(s.get("approved_training_samples") or 0)
    complete = int(s.get("complete_feature_vectors") or 0)
    invalid = int(s.get("invalid_feature_vectors") or 0)
    conflicts = int(s.get("unresolved_label_conflicts") or 0)
    eligible = int(s.get("training_eligible_samples") or 0)

    results = {
        "registered_domain_reviewer_exists":
            int(s.get("registered_domain_reviewers") or 0) > 0,
        "serve_taxonomy_approved": bool(s.get("serve_taxonomy_approved")),
        "defence_definition_approved": bool(s.get("defence_definition_approved")),
        "defensive_label_mappings_approved":
            bool(s.get("defensive_label_mappings_approved")),
        "related_labels_reviewed": bool(s.get("related_labels_reviewed")),
        "missing_video_policy_verified": bool(s.get("missing_video_policy_verified")),
        "duplicate_handling_verified": bool(s.get("duplicate_handling_verified")),
        "player_overlap_reported": bool(s.get("player_overlap_reported")),
        "valid_split_approved": bool(s.get("split_approved"))
        and bool(s.get("leakage_checks_passed")),
        "feature_vectors_verified": bool(s.get("feature_vectors_verified")),
        # dataset conditions
        "approved_training_samples_positive": approved > 0,
        # equality, not ">=": a sample approved for training whose vector is incomplete
        # would be trained on a vector somebody had to fill in.
        "feature_vectors_match_approved_samples": approved > 0 and complete == approved,
        "no_invalid_feature_vectors": invalid == 0,
        "no_unresolved_label_conflicts": conflicts == 0,
        "training_eligible_samples_positive": eligible > 0,
    }

    blocked = [c for c in ALL_CONDITIONS if not results[c]]
    return {
        "conditions": {c: results[c] for c in ALL_CONDITIONS},
        "governance_gates": {g: results[g] for g in GOVERNANCE_GATES},
        "dataset_conditions": {d: results[d] for d in DATASET_CONDITIONS},
        "passed": sum(1 for c in ALL_CONDITIONS if results[c]),
        "total": len(ALL_CONDITIONS),
        "blocked": blocked,
        "blocked_count": len(blocked),
        "all_passed": not blocked,
        "first_blocking_condition": blocked[0] if blocked else None,
        "status": PERMITTED if not blocked else BLOCKED,
        "observed": {"approved_training_samples": approved,
                     "complete_feature_vectors": complete,
                     "invalid_feature_vectors": invalid,
                     "unresolved_label_conflicts": conflicts,
                     "training_eligible_samples": eligible},
        "rule": ("Training may begin only when all fifteen are true. The pipeline exits "
                 "non-zero and writes no model artifact while any is false."),
    }


def training_permitted(evaluation: Dict[str, Any]) -> bool:
    """The single question Phase 9 asks. Derived, never set."""
    return bool(evaluation.get("all_passed"))
