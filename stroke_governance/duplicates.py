"""
Duplicate stroke detection and the partition rule.

THE RULE THIS MODULE ENFORCES
    Two copies of the same stroke must never land in different partitions. Detecting
    duplicates is only half the job; the other half is making the detection binding, and
    `validate_partitions` is where that happens. It returns a failure, not a warning.

NOTHING IS DELETED
    Every source occurrence is retained in the group. Deduplication chooses a
    REPRESENTATIVE for training; it does not discard evidence.
"""
from __future__ import annotations

import collections
from typing import Any, Dict, List, Optional, Sequence

from stroke_governance.canonical import content_key, duplicate_group_id


def build_groups(records: Sequence[dict],
                 id_field: str = "original_sample_id") -> Dict[str, Any]:
    """
    Group records by canonicalised content.

    Returns the groups, the chosen representatives, and the occurrences that a
    representative stands for - never a silently shortened list.
    """
    by_key: Dict[str, List[dict]] = collections.defaultdict(list)
    for record in records:
        by_key[content_key(record)].append(record)

    groups, representatives, duplicates = [], [], []
    for key, members in by_key.items():
        # deterministic representative: lowest id, so a rerun picks the same one
        ordered = sorted(members, key=lambda r: str(r.get(id_field) or ""))
        head, rest = ordered[0], ordered[1:]
        gid = duplicate_group_id(key)
        for member in ordered:
            member["duplicate_group_id"] = gid
            member["duplicate_group_size"] = len(ordered)
            member["is_duplicate_representative"] = member is head
        groups.append({
            "duplicate_group_id": gid, "content_key": key, "size": len(ordered),
            "occurrences": [{"id": m.get(id_field),
                             "source_dataset": m.get("source_dataset"),
                             "source_file": m.get("source_file")} for m in ordered],
            "spans_datasets": len({m.get("source_dataset") for m in ordered}) > 1,
        })
        representatives.append(head)
        duplicates.extend(rest)

    spanning = [g for g in groups if g["spans_datasets"]]
    return {
        "groups": groups,
        "group_count": len(groups),
        "representatives": representatives,
        "duplicate_occurrences": duplicates,
        "duplicate_stroke_count": len(duplicates),
        "groups_spanning_datasets": len(spanning),
        "shared_match_folders": sorted({g["occurrences"][0]["id"].split("|")[1]
                                        for g in spanning
                                        if g["occurrences"] and
                                        str(g["occurrences"][0]["id"]).count("|") >= 1}),
        "nothing_deleted": ("Every occurrence is retained inside its group. A "
                            "representative is chosen for training, not substituted for "
                            "the evidence."),
    }


def validate_partitions(records: Sequence[dict],
                        assignment: Optional[Dict[str, str]] = None,
                        partition_field: str = "split_assignment") -> Dict[str, Any]:
    """
    Fail if any duplicate group spans more than one partition.

    `assignment` maps a record id to a partition and exists so the FAILING direction is
    testable: a gate that has only ever been seen pass is a gate nobody has watched work.
    """
    by_group: Dict[str, set] = collections.defaultdict(set)
    for record in records:
        gid = record.get("duplicate_group_id")
        if not gid:
            continue
        part = (assignment or {}).get(record.get("original_sample_id")) \
            if assignment is not None else record.get(partition_field)
        if part is not None:
            by_group[gid].add(part)

    offending = sorted(gid for gid, parts in by_group.items() if len(parts) > 1)
    return {
        "checked_groups": len(by_group),
        "groups_spanning_partitions": offending,
        "violation_count": len(offending),
        "passed": not offending,
        "rule": ("A duplicate group must occupy exactly one partition. Two copies of one "
                 "stroke on opposite sides of a train/test boundary is leakage that no "
                 "downstream metric can detect."),
    }
