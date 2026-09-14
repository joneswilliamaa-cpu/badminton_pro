"""
Entity resolution: a phrase to a player, or a refusal.

THE TWO REFUSALS ARE DIFFERENT AND STAY DIFFERENT
    PLAYER_NOT_FOUND means nobody matches. AMBIGUOUS_PLAYER means several do. Collapsing
    them loses the only information that tells a user what to do next, and both are far
    better than resolving to the nearest candidate: a near-match is exactly the case where
    attributing one player's measurements to another is most likely and least visible.

ORDINALS RESOLVE POSITIONALLY, AND SAY SO
    "Player 1" in a question means the first track in this analysis, not a person called
    Player 1. The resolution records that it was positional, because a reader who assumes
    it means a jersey number would be reading someone else's numbers.
"""
from __future__ import annotations

import os
import re
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

RESOLVER_VERSION = "entity_resolver/1"

RESOLVED = "RESOLVED"
AMBIGUOUS = "AMBIGUOUS_PLAYER"
NOT_FOUND = "PLAYER_NOT_FOUND"
ALL_PLAYERS = "ALL_PLAYERS"

_JERSEY = re.compile(r"\b(?:jersey|shirt)\s*(?:number|no\.?)?\s*#?(\d{1,3})\b|"
                     r"\bnumber\s*#?(\d{1,3})\b|#(\d{1,3})\b", re.I)
_ORDINAL = re.compile(r"\bplayer\s*(\d{1,2})\b|\btrack\s*_?(\d{1,3})\b|"
                      r"\b(first|second|third|fourth)\s+player\b", re.I)
_ALL = re.compile(r"\ball players\b|\bthe players\b|\beach player\b|\bevery player\b|"
                  r"\bboth players\b", re.I)
_ORDINAL_WORDS = {"first": 1, "second": 2, "third": 3, "fourth": 4}

COLOR_WORDS = ("black", "white", "red", "blue", "green", "yellow", "orange",
               "purple", "pink", "grey", "gray", "brown")
_COLOR = re.compile("|".join(rf"\b{c}\b" for c in COLOR_WORDS), re.I)


def resolve(question: str, bundles: Sequence[Dict[str, Any]],
            identity_records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    Map a question to one player, all players, or a refusal.

    Resolution order is deliberate: an explicit jersey number is the strongest signal, an
    ordinal is positional, and a colour is the weakest because a team kit makes it
    non-discriminating by design.
    """
    q = str(question or "")
    out: Dict[str, Any] = {"question": q, "resolver_version": RESOLVER_VERSION}
    if not bundles:
        return {**out, "status": NOT_FOUND, "by": None,
                "reason": "no player analytics exist for this analysis"}

    names = [(b, (b.get("name") or {}).get("display", b.get("player_id")))
             for b in bundles]

    # ---- 1. explicit jersey number
    m = _JERSEY.search(q)
    if m:
        number = int(next(g for g in m.groups() if g))
        hits = [b for b in bundles
                if (b.get("name") or {}).get("jersey_number") == number]
        if not hits:
            known = sorted({b["name"]["jersey_number"] for b in bundles
                            if (b.get("name") or {}).get("jersey_number") is not None})
            return {**out, "status": NOT_FOUND, "by": "JERSEY_NUMBER",
                    "number": number,
                    "reason": (f"no track resolved to jersey number {number}"
                               + (f"; numbers read in this analysis: {known}" if known
                                  else "; no jersey number was read on any track")),
                    "known_numbers": known}
        if len(hits) > 1:
            return {**out, "status": AMBIGUOUS, "by": "JERSEY_NUMBER", "number": number,
                    "reason": f"{len(hits)} tracks carry number {number}",
                    "candidates": [(b.get("name") or {}).get("display") for b in hits]}
        return {**out, "status": RESOLVED, "by": "JERSEY_NUMBER", "number": number,
                "player_id": hits[0]["player_id"],
                "display": (hits[0].get("name") or {}).get("display")}

    # ---- 2. all players
    if _ALL.search(q):
        return {**out, "status": ALL_PLAYERS, "by": "ALL",
                "player_ids": [b["player_id"] for b in bundles],
                "count": len(bundles)}

    # ---- 3. ordinal or track id, POSITIONAL
    m = _ORDINAL.search(q)
    if m:
        raw = next(g for g in m.groups() if g)
        idx = _ORDINAL_WORDS.get(str(raw).lower())
        if idx is None:
            n = int(raw)
            exact = [b for b in bundles
                     if (b.get("name") or {}).get("track_id") == f"track_{n}"]
            if len(exact) == 1:
                return {**out, "status": RESOLVED, "by": "TRACK_ID",
                        "player_id": exact[0]["player_id"],
                        "display": (exact[0].get("name") or {}).get("display")}
            idx = n
        if 1 <= idx <= len(bundles):
            b = bundles[idx - 1]
            return {**out, "status": RESOLVED, "by": "ORDINAL_POSITION",
                    "player_id": b["player_id"],
                    "display": (b.get("name") or {}).get("display"),
                    "positional_note": (f"'{raw}' was read as the {idx}th track in this "
                                        f"analysis, not as a jersey number or a person's "
                                        f"name.")}
        return {**out, "status": NOT_FOUND, "by": "ORDINAL_POSITION",
                "reason": f"this analysis has {len(bundles)} tracks; there is no #{idx}"}

    # ---- 4. shirt colour, the weakest signal
    c = _COLOR.search(q)
    if c and identity_records:
        want = c.group(0).upper().replace("GRAY", "GREY")
        hits = []
        for rec in identity_records:
            shirt = (rec.get("attributes") or {}).get("shirt_color") or {}
            if shirt.get("status") == "MEASURED" and shirt.get("value") == want:
                track = str(rec.get("scoped_track_id", "")).rsplit(":", 1)[-1]
                for b in bundles:
                    if (b.get("name") or {}).get("track_id") == track:
                        hits.append(b)
        if not hits:
            return {**out, "status": NOT_FOUND, "by": "SHIRT_COLOR", "colour": want,
                    "reason": f"no track had a MEASURED {want} shirt"}
        if len(hits) > 1:
            return {**out, "status": AMBIGUOUS, "by": "SHIRT_COLOR", "colour": want,
                    "candidates": [(b.get("name") or {}).get("display") for b in hits],
                    "reason": (f"{len(hits)} tracks have a {want} shirt. In a team kit "
                               f"that is expected, and colour cannot separate them.")}
        return {**out, "status": RESOLVED, "by": "SHIRT_COLOR", "colour": want,
                "player_id": hits[0]["player_id"],
                "display": (hits[0].get("name") or {}).get("display")}

    # ---- 5. nothing named
    if len(bundles) == 1:
        return {**out, "status": RESOLVED, "by": "ONLY_PLAYER",
                "player_id": bundles[0]["player_id"],
                "display": (bundles[0].get("name") or {}).get("display"),
                "note": "only one track exists, so the reference is unambiguous"}
    return {**out, "status": AMBIGUOUS, "by": None,
            "reason": ("the question names no player, and this analysis has "
                       f"{len(bundles)} tracks"),
            "candidates": [n for _b, n in names]}


# "Which player moved the most" names nobody and is still a legitimate comparison: it
# asks about the whole set. Refusing it as an unresolvable pair taught the user the tool
# was broken when the question simply had a different shape.
_SUPERLATIVE = re.compile(
    r"\bwhich player\b|\bwho (?:moved|covered|ran|travelled|traveled)\b|"
    r"\b(?:the )?(?:most|furthest|farthest|fastest|greatest|highest|longest)\b", re.I)


def is_superlative(question: str) -> bool:
    """A comparison across every player rather than between two named ones."""
    return bool(_SUPERLATIVE.search(str(question or "")))


def resolve_pair(question: str, bundles: Sequence[Dict[str, Any]],
                 identity_records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    Two players for a comparison, or a refusal.

    A comparison with one resolvable side is not half a comparison; it is not a
    comparison, and is refused rather than answered about whoever was named.
    """
    q = str(question or "")
    named: List[Dict[str, Any]] = []
    for part in re.split(r"\band\b|\bvs\.?\b|\bversus\b|,", q, flags=re.I):
        r = resolve(part, bundles, identity_records)
        if r["status"] == RESOLVED and all(
                r["player_id"] != n["player_id"] for n in named):
            named.append(r)
    if len(named) >= 2:
        return {"status": RESOLVED, "a": named[0], "b": named[1],
                "resolver_version": RESOLVER_VERSION}
    if is_superlative(q) and len(bundles) >= 2:
        # Every player is in scope. The caller ranks them on the requested metric using
        # the same bundle the charts read, so the ranking cannot disagree with the bars.
        return {"status": "ALL_PLAYERS", "resolver_version": RESOLVER_VERSION,
                "player_ids": [b["player_id"] for b in bundles],
                "by": "SUPERLATIVE_ACROSS_ALL",
                "note": ("the question compares every player rather than two named ones. "
                         "The ranking is computed from measured values only; players "
                         "without a measurement are excluded, not ranked last.")}
    if len(bundles) == 2:
        return {"status": RESOLVED,
                "a": {"player_id": bundles[0]["player_id"],
                      "display": (bundles[0].get("name") or {}).get("display"),
                      "by": "ONLY_TWO_PLAYERS"},
                "b": {"player_id": bundles[1]["player_id"],
                      "display": (bundles[1].get("name") or {}).get("display"),
                      "by": "ONLY_TWO_PLAYERS"},
                "resolver_version": RESOLVER_VERSION}
    return {"status": AMBIGUOUS, "resolver_version": RESOLVER_VERSION,
            "resolved_count": len(named),
            "reason": ("a comparison needs two resolvable players. One resolvable side is "
                       "not half a comparison."),
            "candidates": [(b.get("name") or {}).get("display") for b in bundles]}
