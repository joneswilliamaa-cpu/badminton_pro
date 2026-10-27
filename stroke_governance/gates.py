"""
The ten approval gates. Fail closed.

TWO FAILURE MODES, BOTH FATAL
    A gate that opens by accident lets unapproved data into training. A gate that cannot
    be opened by any input is worse, because the closed state looks correct forever and
    no check of today's answer will ever catch it. This repository has hit the second
    four times.

    So every gate here is a pure function of injectable state, and the test suite drives
    each one in BOTH directions.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

GATES = (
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

DEFENCE_AXES = ("SITUATION", "STROKE_SHAPE", "RESPONSE_TO_ATTACK")


def evaluate(state: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Evaluate every gate against `state`.

    `state` is required to be explicit: there is no "read the live world" default,
    because a gate whose input is implicit cannot be driven to its open position in a
    test, and one that has never been seen open is one nobody has watched work.
    """
    s = dict(state or {})

    reviewers = int(s.get("registered_domain_reviewers") or 0)
    defence_axis = s.get("defence_axis")
    defensive = s.get("defensive_label_decisions") or {}
    related = s.get("related_label_decisions") or {}
    dup = s.get("duplicate_validation") or {}
    split = s.get("split_approval") or {}
    feats = s.get("feature_verification") or {}

    results = {
        "registered_domain_reviewer_exists": reviewers > 0,
        # SERVE is absent from the pending definitions, so a mapping is not enough:
        # the taxonomy itself must be expanded and that expansion approved.
        "serve_taxonomy_approved": bool(s.get("serve_taxonomy_expansion_approved"))
                                   and bool(s.get("serve_mapping_approved")),
        # An axis must be CHOSEN. "undecided" and "any of them" are the same answer.
        "defence_definition_approved": defence_axis in DEFENCE_AXES
                                       and bool(s.get("defence_definition_approved")),
        "defensive_label_mappings_approved": bool(defensive)
                                             and all(bool(v) for v in defensive.values()),
        "related_labels_reviewed": bool(related)
                                   and all(bool(v) for v in related.values()),
        "missing_video_policy_verified": bool(s.get("missing_video_policy_verified")),
        "duplicate_handling_verified": bool(dup.get("passed")),
        "player_overlap_reported": bool(s.get("player_overlap_reported")),
        "valid_split_approved": bool(split.get("approved"))
                                and bool(split.get("selected_option")),
        "feature_vectors_verified": bool(feats.get("passed")),
    }
    blocked = [g for g in GATES if not results[g]]
    return {
        "gates": {g: results[g] for g in GATES},
        "passed": sum(1 for g in GATES if results[g]),
        "failed_or_blocked": len(blocked),
        "total": len(GATES),
        "all_passed": not blocked,
        "blocked": blocked,
        "first_blocking_condition": blocked[0] if blocked else None,
        "training_dataset_may_be_generated": not blocked,
        "rule": ("A training dataset may be generated only if every gate is true. The "
                 "pipeline exits non-zero while any is false."),
    }


def training_flags(evaluation: Dict[str, Any]) -> Dict[str, Any]:
    """The four public flags, derived from the gates and never set independently."""
    ok = bool(evaluation.get("all_passed"))
    return {
        "STROKE_CLASSIFIER_TRAINING_APPROVED": ok,
        "SERVE_DEFENCE_DATA_APPROVED": ok,
        "LEAKAGE_CHECKS_PASSED": ok,
        "TRAINING_ELIGIBLE_PERMITTED": ok,
    }
