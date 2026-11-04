"""
Phase 7 - deterministic grouped splitting.

THE GROUP IS THE MATCH, AND THAT IS NOT ENOUGH
    Grouping by match makes rally-, frame- and video-level leakage structurally
    impossible: those all live inside a match. It does nothing about player leakage,
    because a player appears in several matches. So `propose()` computes the split AND
    reports whether it came out player-disjoint, and those are two different answers.

THIS MODULE APPROVES NOTHING
    `approval_record()` always returns `approved: false` with an empty reviewer id. There
    is no argument that makes it return true. Approval is written by a human editing the
    record, and the gate reads what is on disk.
"""
from __future__ import annotations

import collections
import hashlib
from typing import Any, Dict, Iterable, List, Mapping, Sequence

PARTITIONS = ("TRAIN", "VALIDATION", "TEST")
DEFAULT_TARGETS = {"TRAIN": 0.6, "VALIDATION": 0.2, "TEST": 0.2}


def _stable_rank(match: str, seed: int) -> str:
    """A deterministic per-match ordering key that does not depend on input order."""
    return hashlib.sha256(f"{seed}|{match}".encode("utf-8")).hexdigest()


def propose(samples: Sequence[dict], match_players: Mapping[Any, Iterable[str]],
            seed: int, targets: Mapping[str, float] = None) -> Dict[str, Any]:
    """
    Assign whole matches to partitions, largest first, filling the partition furthest
    below its target share.

    Deterministic in three senses that matter: the seed fixes the tie-break, the ordering
    key is derived from the match id rather than from the order the rows arrived in, and
    no floating-point accumulation decides membership. Re-running on a re-sorted corpus
    produces the same manifest.
    """
    targets = dict(targets or DEFAULT_TARGETS)
    per_match = collections.Counter()
    for row in samples:
        per_match[row.get("match_id") or row.get("source_match_id")] += 1

    total = sum(per_match.values())
    ordered = sorted(per_match.items(),
                     key=lambda kv: (-kv[1], _stable_rank(str(kv[0]), seed)))

    assignment: Dict[str, str] = {}
    counts = {p: 0 for p in PARTITIONS}
    for match, size in ordered:
        deficits = {p: targets.get(p, 0.0) - (counts[p] / total if total else 0.0)
                    for p in PARTITIONS}
        chosen = max(PARTITIONS, key=lambda p: (deficits[p], -ord(p[0])))
        assignment[match] = chosen
        counts[chosen] += size

    players_per_partition: Dict[str, set] = {p: set() for p in PARTITIONS}
    for match, partition in assignment.items():
        players_per_partition[partition].update(match_players.get(match, ()))
    shared = set()
    for i, a in enumerate(PARTITIONS):
        for b in PARTITIONS[i + 1:]:
            shared |= players_per_partition[a] & players_per_partition[b]

    return {
        "split_unit": "match",
        "seed": seed,
        "deterministic": True,
        "determinism_basis": ("assignment order is keyed on sha256(seed|match_id), not "
                              "on input row order, so a re-sorted corpus reproduces "
                              "this manifest exactly"),
        "targets": targets,
        "assignment": assignment,
        "sample_counts": counts,
        "match_counts": dict(collections.Counter(assignment.values())),
        "total_samples": total,
        "player_disjoint": not shared,
        "players_in_more_than_one_partition": sorted(shared),
        "structurally_prevented_by_grouping": [
            "rally-level leakage", "frame-sequence leakage", "video-level leakage"],
        "not_prevented_by_grouping": [
            "player-level leakage - a player appears in several matches"],
    }


def statistics(samples: Sequence[dict], assignment: Mapping[Any, str],
               label_field: str = "approved_training_label") -> Dict[str, Any]:
    """Per-partition sample, match, player and class counts."""
    per: Dict[str, Dict[str, Any]] = {
        p: {"samples": 0, "matches": set(), "players": set(),
            "classes": collections.Counter()} for p in PARTITIONS}
    unassigned = 0
    for row in samples:
        match = row.get("match_id") or row.get("source_match_id")
        partition = assignment.get(match)
        if partition not in per:
            unassigned += 1
            continue
        per[partition]["samples"] += 1
        per[partition]["matches"].add(match)
        if row.get("player_name"):
            per[partition]["players"].add(row["player_name"])
        per[partition]["classes"][row.get(label_field)] += 1

    return {
        "per_partition": {p: {"samples": v["samples"],
                              "matches": len(v["matches"]),
                              "match_ids": sorted(v["matches"]),
                              "players": sorted(v["players"]),
                              "player_count": len(v["players"]),
                              "class_counts": dict(v["classes"])}
                          for p, v in per.items()},
        "samples_not_assigned": unassigned,
        "class_field": label_field,
        "class_note": ("Counts are over the APPROVED training label. With none "
                       "approved, every sample counts under the null class, which is "
                       "why no usable class distribution appears here."),
    }


def approval_record(split: Dict[str, Any], leakage: Dict[str, Any],
                    limitations: Sequence[str]) -> Dict[str, Any]:
    """
    The split approval file, always unapproved.

    The shape is fixed by the governance contract. `approved` is false and `reviewer_id`
    is empty because nothing in this process may fill them in; a human edits this record
    after reading the limitations, and the gate reads the record rather than this
    function's opinion.
    """
    return {
        "approved": False,
        "split_strategy": ("grouped by match, largest-first into the partition furthest "
                           "below its target share, tie-broken by sha256(seed|match_id)"),
        "player_disjoint": bool(split.get("player_disjoint")),
        "leakage_checks_passed": bool(leakage.get("leakage_checks_passed")),
        "reviewer_id": "",
        "review_timestamp": "",
        "limitations": list(limitations),
        "seed": split.get("seed"),
        "split_unit": split.get("split_unit"),
        "why_not_approved": ("No registered badminton domain reviewer exists to approve "
                            "it, and the limitations above are unresolved. This file is "
                            "written unapproved on every run; setting `approved` to true "
                            "is a human edit, not an output of this pipeline."),
    }


def manifest_rows(samples: Sequence[dict],
                  assignment: Mapping[Any, str]) -> List[Dict[str, Any]]:
    """One row per sample for the split manifest CSV."""
    rows = []
    for row in samples:
        match = row.get("match_id") or row.get("source_match_id")
        rows.append({
            "sample_id": row.get("sample_id"),
            "match_id": match,
            "source_rally_grouping_key": row.get("source_rally_grouping_key"),
            "player_id": row.get("player_name"),
            "contact_frame": row.get("contact_frame"),
            "existing_label": row.get("source_label"),
            "approved_training_label": row.get("approved_training_label"),
            "partition": assignment.get(match),
            "APPROVED": "false",
        })
    return rows
