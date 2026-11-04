"""
Phase 2 - the expert label review workflow.

WHAT THIS MODULE DOES AND DOES NOT DO
    It builds the review queue, records decisions, detects reviewer disagreement, and
    computes which samples are cleared for training. It cannot make a decision. There is
    no function here that sets a status to APPROVED from anything other than a named
    reviewer's explicit decision, and `approved_for_training` requires all three
    conditions independently - a proposed label never becomes an approved one by being
    proposed well.

WHY CONFLICT IS A STATUS AND NOT A TIE-BREAK
    Two qualified reviewers disagreeing about a stroke is information about the stroke,
    usually that the taxonomy is underspecified there. Resolving it by majority, by
    seniority or by recency destroys that information and produces a label nobody
    actually assigned.
"""
from __future__ import annotations

import collections
from typing import Any, Dict, List, Optional, Sequence

PENDING = "PENDING"
APPROVED = "APPROVED"
REJECTED = "REJECTED"
NEEDS_REVIEW = "NEEDS_REVIEW"
CONFLICT = "CONFLICT"
STATUSES = (PENDING, APPROVED, REJECTED, NEEDS_REVIEW, CONFLICT)

# The fields every review record carries. Absent ones are None, never omitted: a missing
# key reads as "not applicable" and a None reads as "not yet done".
RECORD_FIELDS = (
    "sample_id", "source_video", "match_id", "player_id",
    "source_rally_grouping_key", "contact_frame", "frame_range",
    "existing_label", "proposed_normalised_label", "reviewer_decision",
    "reviewer_id", "review_timestamp", "review_notes", "taxonomy_version",
    "review_status", "mapping_status", "approved_training_label",
)


class ReviewError(ValueError):
    """Refusal to record a decision that is not a decision."""


def build_queue(samples: Sequence[dict], taxonomy_version: Optional[str],
                frame_window: int) -> List[Dict[str, Any]]:
    """
    One PENDING review record per audited sample.

    `proposed_normalised_label` is the SOURCE label lowercased and trimmed - a spelling
    normalisation and nothing more. It is deliberately not a mapping into project
    classes: inventing that mapping here is precisely the judgement this phase exists to
    route to a human.
    """
    queue = []
    for row in samples:
        frame = row.get("contact_frame")
        source = (row.get("source_label") or "").strip()
        queue.append({
            "sample_id": row.get("sample_id"),
            "source_video": row.get("source_match_id"),
            "match_id": row.get("source_match_id"),
            "player_id": row.get("player_name"),
            "source_rally_grouping_key": row.get("source_rally_grouping_key"),
            "contact_frame": frame,
            "frame_range": ([frame - frame_window, frame + frame_window]
                            if isinstance(frame, (int, float)) else None),
            "existing_label": row.get("source_label"),
            "proposed_normalised_label": source.lower() or None,
            "reviewer_decision": None,
            "reviewer_id": None,
            "review_timestamp": None,
            "review_notes": None,
            "taxonomy_version": taxonomy_version,
            "review_status": PENDING,
            "mapping_status": row.get("mapping_status"),
            "approved_training_label": row.get("approved_target_label"),
        })
    return queue


def record_decision(record: dict, reviewer_id: str, decision: str,
                    timestamp: str, notes: Optional[str] = None,
                    approved_label: Optional[str] = None) -> Dict[str, Any]:
    """
    Attach one reviewer's decision to one record.

    Refuses an anonymous decision, an unknown status, and an APPROVED decision that names
    no label. "Approved as what?" has to have an answer, or the approval approves nothing.
    """
    if not reviewer_id or not str(reviewer_id).strip():
        raise ReviewError("a review decision requires a named reviewer")
    if decision not in STATUSES:
        raise ReviewError(f"decision must be one of {STATUSES}, not {decision!r}")
    if decision == APPROVED and not approved_label:
        raise ReviewError("an APPROVED decision must name the approved training label")
    updated = dict(record)
    updated.update(reviewer_id=reviewer_id, reviewer_decision=decision,
                   review_timestamp=timestamp, review_notes=notes,
                   review_status=decision)
    if decision == APPROVED:
        updated["approved_training_label"] = approved_label
        updated["mapping_status"] = APPROVED
    return updated


def reconcile(decisions: Sequence[dict]) -> Dict[str, Any]:
    """
    Fold multiple reviewers' decisions on the same sample into one status.

    Disagreement becomes CONFLICT and is excluded from training until a human resolves
    it. Agreement on APPROVED additionally requires agreement on the LABEL: two reviewers
    who both say "approved" while naming different classes have not agreed.
    """
    by_sample: Dict[Any, List[dict]] = collections.defaultdict(list)
    for decision in decisions:
        by_sample[decision.get("sample_id")].append(decision)

    resolved, conflicts = {}, []
    for identifier, rows in by_sample.items():
        statuses = {r.get("review_status") for r in rows}
        labels = {r.get("approved_training_label") for r in rows
                  if r.get("review_status") == APPROVED}
        if len(statuses) > 1 or len(labels) > 1:
            conflicts.append({
                "sample_id": identifier,
                "statuses": sorted(s for s in statuses if s),
                "labels": sorted(str(x) for x in labels),
                "reviewers": sorted(str(r.get("reviewer_id")) for r in rows),
                "excluded_from_training": True})
            resolved[identifier] = CONFLICT
        else:
            resolved[identifier] = rows[0].get("review_status")
    return {"resolved_status": resolved, "conflicts": conflicts,
            "unresolved_label_conflicts": len(conflicts),
            "rule": ("Disagreement on the status OR on the approved label is a "
                     "CONFLICT. It is never resolved by majority, seniority or "
                     "recency; those produce a label no reviewer assigned.")}


def approved_for_training(records: Sequence[dict]) -> Dict[str, Any]:
    """
    The samples cleared for training, and why each of the others is not.

    All three conditions are required independently:
        mapping_status == APPROVED
        approved_training_label is not None
        review_status == APPROVED
    """
    cleared, blocked_counts = [], collections.Counter()
    for record in records:
        failures = []
        if record.get("mapping_status") != APPROVED:
            failures.append("mapping_status != APPROVED")
        if record.get("approved_training_label") is None:
            failures.append("approved_training_label is null")
        if record.get("review_status") != APPROVED:
            failures.append("review_status != APPROVED")
        if failures:
            for failure in failures:
                blocked_counts[failure] += 1
        else:
            cleared.append(record)
    return {
        "approved_sample_count": len(cleared),
        "approved_samples": [r.get("sample_id") for r in cleared],
        "status_counts": dict(collections.Counter(
            r.get("review_status") for r in records)),
        "blocked_reason_counts": dict(blocked_counts),
        "all_three_conditions_required": (
            "mapping_status == APPROVED, approved_training_label != null, and "
            "review_status == APPROVED. Any one alone is not enough, and none of the "
            "three implies the others."),
    }
