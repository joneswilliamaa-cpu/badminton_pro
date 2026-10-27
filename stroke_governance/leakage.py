"""
Player and match leakage analysis.

WHY PLAYER OVERLAP IS REPORTED SEPARATELY FROM MATCH OVERLAP
    A stroke classifier reads motion and geometry, and an individual's technique is
    stable across matches and tournaments. Isolating matches does not isolate players, so
    a corpus can pass every structural isolation check and still let a model score by
    recognising WHO is playing rather than WHAT they played.

CONNECTED COMPONENTS
    Two matches sharing a player must land in the same partition, so a player-disjoint
    split exists only if the match graph has at least as many components as partitions.
    That makes feasibility a computation rather than an opinion.
"""
from __future__ import annotations

import collections
import re
from typing import Any, Dict, Iterable, List, Mapping, Sequence

NOT_MEASURABLE = "NOT_MEASURABLE"


def normalise_player(name: str) -> str:
    """
    Compare players across corpora that disagree about case and spacing.

    "Shi Yu Qi" and "SHI Yuqi" are the same person; "Anders Antonsen" and
    "Anders ANTONSEN" likewise. Normalisation is for COMPARISON only - the original
    spelling is never overwritten.
    """
    return re.sub(r"[^a-z]", "", (name or "").lower())


def connected_components(match_players: Mapping[Any, Iterable[str]]) -> List[List[Any]]:
    """Matches joined by a shared player. Each component is indivisible."""
    parent = {m: m for m in match_players}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    by_player: Dict[str, List[Any]] = collections.defaultdict(list)
    for match, players in match_players.items():
        for player in players:
            by_player[player].append(match)
    for matches in by_player.values():
        for other in matches[1:]:
            a, b = find(matches[0]), find(other)
            if a != b:
                parent[b] = a

    groups: Dict[Any, List[Any]] = collections.defaultdict(list)
    for match in match_players:
        groups[find(match)].append(match)
    return sorted((sorted(v, key=str) for v in groups.values()),
                  key=lambda v: (-len(v), str(v[0])))


def player_disjoint_possible(match_players: Mapping[Any, Iterable[str]],
                             partitions: int = 3) -> Dict[str, Any]:
    """Feasibility, with the reason attached rather than a bare boolean."""
    components = connected_components(match_players)
    possible = len(components) >= partitions
    return {
        "components": len(components),
        "partitions_required": partitions,
        "possible": possible,
        "component_sizes": [len(c) for c in components],
        "reason": (f"{len(components)} connected component(s) for {partitions} "
                   f"partitions" if possible else
                   f"only {len(components)} connected component(s): every match is "
                   f"joined to every other through a shared player, so any "
                   f"player-disjoint partition would contain all of them and leave the "
                   f"others empty"),
    }


def spanning_players(assignment: Mapping[Any, str],
                     match_players: Mapping[Any, Iterable[str]]) -> Dict[str, List[str]]:
    """Players appearing in more than one partition, with the partitions named."""
    seen: Dict[str, set] = collections.defaultdict(set)
    for match, partition in assignment.items():
        for player in match_players.get(match, ()):
            seen[player].add(partition)
    return {player: sorted(parts) for player, parts in sorted(seen.items())
            if len(parts) > 1}


def corpus_overlap(existing: Mapping[Any, Iterable[str]],
                   external: Mapping[Any, Iterable[str]]) -> Dict[str, Any]:
    """Players present in both corpora, compared on the normalised form."""
    a = {normalise_player(p) for ps in existing.values() for p in ps}
    b = {normalise_player(p) for ps in external.values() for p in ps}
    shared = sorted(a & b)
    return {
        "existing_players": len(a), "external_players": len(b),
        "combined_players": len(a | b),
        "overlapping_players": shared, "overlap_count": len(shared),
        "why_separate_from_match_overlap": (
            "Technique is stable across matches, so a player in both corpora is a "
            "leakage channel that match-level isolation does not close."),
    }


def generalization_claim(spanning: Mapping[str, Sequence[str]]) -> str:
    """
    The only place this package decides what may be claimed about generalisation.

    Any player on both sides of the boundary makes unseen-player performance
    unmeasurable, and saying so is not pessimism - it is the difference between a metric
    that means what it says and one that does not.
    """
    return NOT_MEASURABLE if spanning else "MEASURABLE_SUBJECT_TO_APPROVED_PROTOCOL"
