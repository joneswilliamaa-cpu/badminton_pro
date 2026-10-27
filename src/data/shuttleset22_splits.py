"""
Reproducible train / validation / test splits for ShuttleSet22.

THE GROUPING UNIT IS THE MATCH, AND THAT IS NOT ENOUGH ON ITS OWN
    Grouping by match makes rally-, frame- and set-level leakage structurally impossible,
    because all of those live inside a match. It does nothing about players: a player
    appears in several matches, and technique is the strongest single cue a stroke
    classifier can latch onto. So the match graph is first collapsed into connected
    components under shared players, and whole components are assigned.

WHY TRAIN/TEST IS PLAYER-DISJOINT AND TRAIN/VALIDATION IS NOT
    The 58 matches form exactly TWO components. Two components can be separated into two
    player-disjoint groups and no more. A third player-disjoint group does not exist, so
    validation is carved out of the training component by whole matches: it is
    match-disjoint and rally-disjoint, and it SHARES PLAYERS with training.

    That limitation is recorded in the manifest and repeated in every report. Validation
    scores are therefore within-player and must never be quoted as generalisation to new
    players; the test split is the only player-disjoint measurement here.

DETERMINISM
    Assignment order is keyed on sha256(seed|match_id), not on the order rows arrived in,
    so a re-sorted corpus reproduces the same manifest.
"""
from __future__ import annotations

import collections
import hashlib
from typing import Any, Dict, Iterable, List, Mapping, Sequence

PARTITIONS = ("TRAIN", "VALIDATION", "TEST")
SPLIT_VERSION = "shuttleset22_split/1"


def _rank(match: str, seed: int) -> str:
    return hashlib.sha256(f"{seed}|{match}".encode("utf-8")).hexdigest()


def connected_components(match_players: Mapping[str, Iterable[str]]
                         ) -> List[List[str]]:
    """Matches joined by a shared player. Each component is indivisible."""
    parent = {m: m for m in match_players}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    by_player: Dict[str, List[str]] = collections.defaultdict(list)
    for match, players in match_players.items():
        for player in players:
            by_player[player].append(match)
    for matches in by_player.values():
        for other in matches[1:]:
            a, b = find(matches[0]), find(other)
            if a != b:
                parent[b] = a

    groups: Dict[str, List[str]] = collections.defaultdict(list)
    for match in match_players:
        groups[find(match)].append(match)
    return sorted((sorted(v) for v in groups.values()),
                  key=lambda v: (-len(v), v[0]))


def build(records: Sequence[dict], match_players: Mapping[str, Iterable[str]],
          seed: int, validation_share: float) -> Dict[str, Any]:
    """
    Assign every match to a partition.

    The SMALLER component becomes TEST, so the larger one can supply both training and a
    validation fold. With two components that is the only arrangement that yields three
    non-empty partitions at all.
    """
    per_match = collections.Counter(r["match_id"] for r in records)
    components = connected_components(match_players)
    if len(components) < 2:
        raise ValueError(
            "only %d connected component(s): no player-disjoint split of any kind "
            "exists on this corpus" % len(components))

    sized = sorted(components, key=lambda c: (sum(per_match[m] for m in c), c[0]))
    test_component = sized[0]
    train_pool = [m for c in sized[1:] for m in c]

    assignment = {m: "TEST" for m in test_component}

    # Validation: whole matches from the training component, largest first, until the
    # share is reached. Whole matches only - a partial match would put two rallies from
    # one game on opposite sides of the boundary.
    pool_total = sum(per_match[m] for m in train_pool)
    target = pool_total * validation_share
    ordered = sorted(train_pool,
                     key=lambda m: (-per_match[m], _rank(m, seed)))
    taken = 0
    for match in ordered:
        if taken >= target:
            assignment[match] = "TRAIN"
            continue
        assignment[match] = "VALIDATION"
        taken += per_match[match]

    players_by_partition = {p: set() for p in PARTITIONS}
    matches_by_partition = collections.defaultdict(set)
    for match, partition in assignment.items():
        players_by_partition[partition].update(match_players.get(match, ()))
        matches_by_partition[partition].add(match)

    pair_overlap = {}
    for i, a in enumerate(PARTITIONS):
        for b in PARTITIONS[i + 1:]:
            shared = sorted(players_by_partition[a] & players_by_partition[b])
            pair_overlap["%s_%s" % (a.lower(), b.lower())] = {
                "shared_player_count": len(shared),
                "shared_players": shared,
                "player_disjoint": not shared,
            }

    return {
        "split_version": SPLIT_VERSION,
        "seed": seed,
        "deterministic": True,
        "determinism_basis": "order keyed on sha256(seed|match_id), not input order",
        "split_unit": "match, grouped into connected components under shared players",
        "assignment": assignment,
        "components": [{"size": len(c), "strokes": sum(per_match[m] for m in c),
                        "matches": c} for c in components],
        "component_count": len(components),
        "test_is_a_whole_component": True,
        "validation_share_target": validation_share,
        "player_overlap": pair_overlap,
        "train_test_player_disjoint":
            pair_overlap["train_test"]["player_disjoint"],
        "limitation": (
            "TRAIN and TEST are player-disjoint. VALIDATION is carved from the training "
            "component, so it is match- and rally-disjoint but SHARES PLAYERS with "
            "TRAIN. Only two components exist, so a third player-disjoint group is not "
            "available. Validation scores are WITHIN-PLAYER and must not be reported as "
            "generalisation to unseen players."),
        "project_created_split": (
            "This is a split created by this project. ShuttleSet22's published benchmark "
            "partition was not available at the fetched paths, so this is NOT the "
            "paper's split and must never be described as it."),
    }


def statistics(records: Sequence[dict], assignment: Mapping[str, str],
               label_field: str = "training_label") -> Dict[str, Any]:
    """Per-partition sample, match, player and class counts with percentages."""
    per: Dict[str, Dict[str, Any]] = {
        p: {"samples": 0, "matches": set(), "players": set(),
            "classes": collections.Counter()} for p in PARTITIONS}
    unassigned = 0
    for record in records:
        partition = assignment.get(record["match_id"])
        if partition not in per:
            unassigned += 1
            continue
        per[partition]["samples"] += 1
        per[partition]["matches"].add(record["match_id"])
        if record.get("player_name"):
            per[partition]["players"].add(record["player_name"])
        per[partition]["classes"][record.get(label_field)] += 1

    out = {}
    for partition, value in per.items():
        total = value["samples"] or 1
        out[partition] = {
            "samples": value["samples"],
            "matches": len(value["matches"]),
            "players": len(value["players"]),
            "player_names": sorted(value["players"]),
            "class_counts": dict(value["classes"].most_common()),
            "class_percentages": {k: round(100.0 * v / total, 3)
                                  for k, v in value["classes"].most_common()},
            "classes_present": len(value["classes"]),
        }
    return {"per_partition": out, "samples_not_assigned": unassigned,
            "total_samples": sum(v["samples"] for v in per.values())}
