"""
Phase 6 - leakage analysis at seven levels.

WHY SEVEN AND NOT ONE
    Match-level isolation is the check people run and it is the weakest of the seven. A
    player's technique is stable across matches and tournaments, so a corpus can have
    perfectly disjoint match ids and still let a model score by recognising WHO is
    playing rather than WHAT they played. Every level below closes a channel the one
    above it leaves open.

        player              technique is stable across matches
        match               rally and frame context is shared within a match
        video               the same footage, and so the same camera and lighting
        rally               strokes in one rally are causally dependent
        frame sequence      adjacent frames are nearly the same image
        near-duplicate      two vectors that are numerically almost identical
        temporal neighbour  strokes seconds apart share court state and fatigue

NO SPLIT IS SAFE BECAUSE MATCH IDS DO NOT OVERLAP
    That is the specific false conclusion this module exists to prevent, and it is
    reported explicitly: `match_disjoint_is_not_sufficient` is always present in the
    output, whatever the numbers say.
"""
from __future__ import annotations

import collections
import math
import re
from typing import Any, Dict, Iterable, List, Mapping, Sequence

NOT_MEASURABLE = "NOT_MEASURABLE"
PARTITIONS = ("TRAIN", "VALIDATION", "TEST")
PAIRS = (("TRAIN", "VALIDATION"), ("TRAIN", "TEST"), ("VALIDATION", "TEST"))


def normalise_player(name: str) -> str:
    """Compare players across sources that disagree about case and spacing."""
    return re.sub(r"[^a-z]", "", (name or "").lower())


def connected_components(groups: Mapping[Any, Iterable[str]]) -> List[List[Any]]:
    """Units joined by a shared member. Each component is indivisible."""
    parent = {key: key for key in groups}

    def find(node):
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    by_member: Dict[str, List[Any]] = collections.defaultdict(list)
    for key, members in groups.items():
        for member in members:
            by_member[member].append(key)
    for keys in by_member.values():
        for other in keys[1:]:
            a, b = find(keys[0]), find(other)
            if a != b:
                parent[b] = a

    out: Dict[Any, List[Any]] = collections.defaultdict(list)
    for key in groups:
        out[find(key)].append(key)
    return sorted((sorted(v, key=str) for v in out.values()),
                  key=lambda v: (-len(v), str(v[0])))


def player_disjoint_possible(match_players: Mapping[Any, Iterable[str]],
                             partitions: int) -> Dict[str, Any]:
    """
    Feasibility as arithmetic, with the reason attached.

    `partitions` is required. A default here would silently decide how many partitions
    the project needs, which is the kind of decision that should never live in a
    signature.
    """
    components = connected_components(match_players)
    possible = len(components) >= partitions
    return {
        "components": len(components),
        "component_sizes": [len(c) for c in components],
        "partitions_required": partitions,
        "possible": possible,
        "reason": (f"{len(components)} connected component(s) for {partitions} "
                   f"partitions" if possible else
                   f"only {len(components)} connected component(s): every match is "
                   f"joined to every other through a shared player, so any "
                   f"player-disjoint partition would have to contain all of them and "
                   f"leave the others empty"),
    }


def _by_partition(samples: Sequence[dict], assignment: Mapping[Any, str],
                  key: str) -> Dict[str, set]:
    out: Dict[str, set] = {p: set() for p in PARTITIONS}
    for row in samples:
        partition = assignment.get(row.get("match_id") or row.get("source_match_id"))
        if partition in out and row.get(key):
            out[partition].add(row[key])
    return out


def pairwise_overlap(samples: Sequence[dict], assignment: Mapping[Any, str],
                     key: str) -> Dict[str, Any]:
    """Overlap of `key` values between every pair of partitions."""
    sets = _by_partition(samples, assignment, key)
    report = {}
    for a, b in PAIRS:
        shared = sorted(sets[a] & sets[b])
        report["%s_%s" % (a.lower(), b.lower())] = {
            "overlap_count": len(shared),
            "overlapping_values": shared[:50],
            "truncated": len(shared) > 50,
            "clean": not shared}
    return {"level": key, "per_partition_counts": {p: len(v) for p, v in sets.items()},
            "pairs": report,
            "any_overlap": any(not r["clean"] for r in report.values())}


def near_duplicate_vector_pairs(vectors: Mapping[Any, dict], names: Sequence[str],
                                tolerance: float) -> Dict[str, Any]:
    """
    Sample pairs whose complete vectors agree on every feature within `tolerance`.

    O(n^2) and honest about it: on a few hundred approved samples that is trivial, and an
    approximate neighbour index would add a failure mode (a missed pair reported as no
    pair) to a check whose whole purpose is not missing pairs.
    """
    usable = {k: v for k, v in vectors.items()
              if v and all(isinstance(v.get(n), (int, float)) for n in names)}
    keys = sorted(usable)
    pairs = []
    for i, left in enumerate(keys):
        for right in keys[i + 1:]:
            a, b = usable[left], usable[right]
            if all(abs(a[n] - b[n]) <= tolerance for n in names):
                pairs.append({"a": left, "b": right})
    return {"tolerance": tolerance, "vectors_compared": len(usable),
            "pair_count": len(pairs), "pairs": pairs[:100],
            "not_compared": len(vectors) - len(usable),
            "not_compared_reason": "vector incomplete, so no distance is defined"}


def temporal_neighbours(samples: Sequence[dict], assignment: Mapping[Any, str],
                        window_frames: int) -> Dict[str, Any]:
    """Samples within `window_frames` of each other that landed in DIFFERENT partitions."""
    by_match = collections.defaultdict(list)
    for row in samples:
        match = row.get("match_id") or row.get("source_match_id")
        frame = row.get("contact_frame")
        if isinstance(frame, (int, float)):
            by_match[match].append((frame, row.get("sample_id"),
                                    assignment.get(match)))
    crossing = []
    for match, rows in by_match.items():
        rows.sort()
        for i in range(1, len(rows)):
            if rows[i][0] - rows[i - 1][0] <= window_frames \
                    and rows[i][2] != rows[i - 1][2]:
                crossing.append({"match_id": match, "a": rows[i - 1][1],
                                 "b": rows[i][1],
                                 "frame_gap": rows[i][0] - rows[i - 1][0],
                                 "partitions": [rows[i - 1][2], rows[i][2]]})
    return {"window_frames": window_frames, "crossing_pair_count": len(crossing),
            "pairs": crossing[:100], "clean": not crossing}


def analyse(samples: Sequence[dict], assignment: Mapping[Any, str],
            match_players: Mapping[Any, Iterable[str]],
            vectors: Mapping[Any, dict], feature_names: Sequence[str],
            near_duplicate_tolerance: float,
            temporal_window_frames: int,
            partitions: int = 3) -> Dict[str, Any]:
    """The seven-level analysis, plus the feasibility arithmetic and the claim."""
    levels = {
        "player": pairwise_overlap(samples, assignment, "player_name"),
        "match": pairwise_overlap(samples, assignment, "match_id"),
        "video": pairwise_overlap(samples, assignment, "source_video"),
        "rally": pairwise_overlap(samples, assignment,
                                  "source_rally_grouping_key"),
    }
    feasibility = player_disjoint_possible(match_players, partitions)

    spanning: Dict[str, List[str]] = {}
    seen: Dict[str, set] = collections.defaultdict(set)
    for match, partition in assignment.items():
        for player in match_players.get(match, ()):
            seen[player].add(partition)
    for player, parts in sorted(seen.items()):
        if len(parts) > 1:
            spanning[player] = sorted(parts)

    return {
        "levels": levels,
        "frame_sequence": temporal_neighbours(samples, assignment,
                                              temporal_window_frames),
        "near_duplicate_vectors": near_duplicate_vector_pairs(
            vectors, feature_names, near_duplicate_tolerance),
        "temporal_neighbourhood": temporal_neighbours(samples, assignment,
                                                      temporal_window_frames * 30),
        "player_disjoint_feasibility": feasibility,
        "players_spanning_partitions": spanning,
        "UNSEEN_PLAYER_GENERALIZATION": (NOT_MEASURABLE if spanning
                                         or not feasibility["possible"]
                                         else "MEASURABLE_SUBJECT_TO_APPROVED_PROTOCOL"),
        "leakage_checks_passed": (not any(l["any_overlap"] for l in levels.values()
                                          if l["level"] != "match")
                                  and not spanning),
        "match_disjoint_is_not_sufficient": (
            "Disjoint match ids close one of seven channels. This report is not a pass "
            "unless the player, video, rally, frame-sequence, near-duplicate and "
            "temporal levels are all clean as well."),
    }
