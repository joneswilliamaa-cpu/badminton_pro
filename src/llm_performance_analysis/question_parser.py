"""
Question parsing, intent classification and entity resolution - all BEFORE the model.

WHY THIS LAYER IS DETERMINISTIC AND NOT A MODEL CALL
    Two decisions must never be made by a language model: what the user is asking for, and
    which player they mean. Both are cheap to get right with rules and catastrophic to get
    wrong by guessing - "how many smashes" routed to a summary intent would invite the model
    to answer it, and `player_1` chosen over `player_7` by vibes would attribute one
    person's movement to another. So the model is only ever asked to phrase an answer to a
    question that has already been resolved.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .schema import (INTENTS, INTENT_UNSUPPORTED, SINGLE_PLAYER_INTENTS,
                     TWO_PLAYER_INTENTS, injection_hits)

# ==================================================================== normalisation
_WS = re.compile(r"\s+")


def normalize_question(text: str, max_chars: int = 512) -> Dict[str, Any]:
    """
    Canonicalise a user question WITHOUT interpreting it.

    Truncation is reported rather than silent: a question cut in half may mean something
    else, and the cache key is built from the normalised form.
    """
    raw = text if isinstance(text, str) else ""
    nfkc = unicodedata.normalize("NFKC", raw)
    collapsed = _WS.sub(" ", nfkc).strip()
    truncated = len(collapsed) > max_chars
    normalized = collapsed[:max_chars]
    return {"raw_length": len(raw), "normalized": normalized,
            "normalized_lower": normalized.lower(), "truncated": truncated,
            "injection_hits": injection_hits(collapsed)}


# ==================================================================== intent
# ORDER MATTERS. The first matching rule wins, and the unsupported-topic rules come FIRST so
# that "how many smashes did A hit" is classified as unsupported rather than as a player
# summary that happens to mention a player.
_UNSUPPORTED_TOPICS = (
    ("SHOT_LEVEL", r"\bsmash|\bclear\b|\bdrop ?shot|\bnet ?shot|\bdrive\b|\blift\b|"
                   r"\bserve\b|\bshot type|\bshot distribution|\bstroke"),
    ("CONTACT_LEVEL", r"\bhit\b|\bhits\b|\bcontact|\btouch(?:es|ed)?\b|\brally count"),
    ("OUTCOME_LEVEL", r"\bwin\b|\bwon\b|\bwinner|\blose\b|\blost\b|\bscore\b|\bpoint"),
    ("QUALITY_LEVEL", r"\bbetter\b|\bworse\b|\bbest\b|\bworst\b|\bstronger\b|\bweaker\b|"
                      r"\bskill|\btalent"),
    ("TACTICS_LEVEL", r"\baggressiv|\btactic|\bstrateg|\bplacement|\bdefen[cs]e\b|"
                      r"\battack"),
    ("PHYSIOLOGY_LEVEL", r"\bfatigue|\btired|\bstamina|\bendurance|\binjur"),
)
_UNSUPPORTED_RE = tuple((n, re.compile(p, re.I)) for n, p in _UNSUPPORTED_TOPICS)

_INTENT_RULES = (
    ("ANALYTICS_PROVENANCE", r"\bprovenance\b|\bwhere did .* come from|\bdata source|"
                             r"\bpipeline version|\bconfig digest"),
    ("DATA_LIMITATIONS", r"\blimitation|\bwhat (?:can'?t|cannot|is not|isn'?t)|"
                         r"\bnot validated|\bwhat'?s missing|\bcaveat"),
    ("AVAILABLE_METRICS", r"\bwhat (?:metrics|data|can you)\b|\bavailable metric|"
                          r"\bwhich metrics|\bwhat do you (?:have|know)"),
    ("MATCH_MOVEMENT_COMPARISON", r"\b(?:match|overall).*\bmovement\b.*\bcompar|"
                                  r"\bcompare .*\bmovement\b.*\bmatch"),
    ("PLAYER_COMPARISON", r"\bcompar(?:e|ison)\b|\bversus\b|\bvs\.?\b|"
                          r"\bwho (?:was|is) more\b|\bwho (?:was|is) faster\b|"
                          r"\bwhich player (?:was|is)\b"),
    ("MATCH_SUMMARY", r"\bmatch summary\b|\bsummar(?:y|ise|ize) the match\b|"
                      r"\boverall summary\b|\bsummar(?:y|ise|ize) of the match"),
    ("PLAYER_VISIBILITY_ANALYSIS", r"\bvisib|\btracked for|\bhow (?:long|often).*"
                                   r"(?:visible|tracked)|\btracking quality"),
    ("PLAYER_MOVEMENT_ANALYSIS", r"\bdistance\b|\bspeed\b|\bmovement\b|\bcover(?:ed)?\b|"
                                 r"\bhow (?:far|fast)\b|\bactive\b"),
    ("PLAYER_PERFORMANCE_SUMMARY", r"\bperformance\b|\bhow did .* (?:do|play|perform)\b|"
                                   r"\btell me about\b|\bsummar(?:y|ise|ize)\b|"
                                   r"\bstrength|\bweakness|\bimprove"),
)
_INTENT_RE = tuple((n, re.compile(p, re.I)) for n, p in _INTENT_RULES)


def classify_intent(normalized_lower: str) -> Dict[str, Any]:
    """
    Deterministic intent. Returns the intent plus WHY, so a routing decision is auditable.

    An unsupported topic is classified as such even when the sentence also matches a
    supported intent, because the unsupported half is what the user actually asked about and
    answering the other half would look like an answer.
    """
    unsupported = [name for name, rx in _UNSUPPORTED_RE if rx.search(normalized_lower)]
    # "compare X and Y" is supported even though "better" is not; but if the ONLY thing
    # asked is a quality judgement, it stays unsupported.
    if unsupported:
        return {"intent": INTENT_UNSUPPORTED, "unsupported_topics": sorted(unsupported),
                "matched_rule": None,
                "reason": f"the question asks about {sorted(unsupported)}, which this "
                          f"pipeline cannot support with validated evidence"}
    for name, rx in _INTENT_RE:
        if rx.search(normalized_lower):
            return {"intent": name, "unsupported_topics": [], "matched_rule": rx.pattern,
                    "reason": "matched a declared intent rule"}
    return {"intent": INTENT_UNSUPPORTED, "unsupported_topics": [], "matched_rule": None,
            "reason": "no declared intent rule matched; the question is not one of the "
                      "supported forms"}


# ==================================================================== entity resolution
RESOLUTION_EXACT = "EXACT"
RESOLUTION_NORMALIZED = "NORMALIZED_EXACT"
RESOLUTION_ALIAS = "REGISTERED_ALIAS"
RESOLUTION_PARTIAL = "UNIQUE_PARTIAL"
RESOLUTION_AMBIGUOUS = "AMBIGUOUS_PLAYER"
RESOLUTION_NONE = "NO_MATCH"
RESOLUTION_ORDER = (RESOLUTION_EXACT, RESOLUTION_NORMALIZED, RESOLUTION_ALIAS,
                    RESOLUTION_PARTIAL)

_TOKEN = re.compile(r"[^a-z0-9]+")


def _norm_id(s: str) -> str:
    return _TOKEN.sub("", (s or "").lower())


class PlayerRegistry:
    """
    Canonical player ids and their registered aliases, for ONE video.

    There is no fuzzy matching and no scoring. A name either resolves through one of four
    declared steps or the request is refused as AMBIGUOUS_PLAYER - because the alternative
    is attributing one person's measurements to another, and a near-match is exactly the
    case where that is most likely and least visible.
    """

    def __init__(self, canonical_ids: Sequence[str],
                 aliases: Optional[Dict[str, str]] = None):
        self.canonical = list(dict.fromkeys(canonical_ids))
        self.aliases: Dict[str, str] = {}
        for alias, target in (aliases or {}).items():
            if target not in self.canonical:
                raise ValueError(f"alias {alias!r} points at unknown player {target!r}")
            self.aliases[_norm_id(alias)] = target

    def resolve(self, name: str) -> Dict[str, Any]:
        if not isinstance(name, str) or not name.strip():
            return {"status": RESOLUTION_NONE, "player_id": None, "candidates": [],
                    "method": None,
                    "reason": "no player was named in the question"}
        raw = name.strip()
        if raw in self.canonical:
            return {"status": RESOLUTION_EXACT, "player_id": raw, "candidates": [raw],
                    "method": RESOLUTION_EXACT, "reason": "exact canonical id"}
        n = _norm_id(raw)
        norm_hits = [c for c in self.canonical if _norm_id(c) == n]
        if len(norm_hits) == 1:
            return {"status": RESOLUTION_NORMALIZED, "player_id": norm_hits[0],
                    "candidates": norm_hits, "method": RESOLUTION_NORMALIZED,
                    "reason": "normalized exact match"}
        if len(norm_hits) > 1:
            return {"status": RESOLUTION_AMBIGUOUS, "player_id": None,
                    "candidates": sorted(norm_hits), "method": RESOLUTION_NORMALIZED,
                    "reason": "more than one player normalises to the same id"}
        if n in self.aliases:
            t = self.aliases[n]
            return {"status": RESOLUTION_ALIAS, "player_id": t, "candidates": [t],
                    "method": RESOLUTION_ALIAS, "reason": "registered alias"}
        partial = sorted({c for c in self.canonical if n and n in _norm_id(c)})
        if len(partial) == 1:
            return {"status": RESOLUTION_PARTIAL, "player_id": partial[0],
                    "candidates": partial, "method": RESOLUTION_PARTIAL,
                    "reason": "unique partial match"}
        if len(partial) > 1:
            return {"status": RESOLUTION_AMBIGUOUS, "player_id": None,
                    "candidates": partial, "method": RESOLUTION_PARTIAL,
                    "reason": f"{len(partial)} players match that name fragment; the "
                              f"system will not choose between them"}
        return {"status": RESOLUTION_NONE, "player_id": None, "candidates": [],
                "method": None,
                "reason": f"no player named {raw!r} exists in this analysis"}


# Words that look like a player reference. Deliberately narrow: a mention extractor that
# guessed would feed the resolver noise, and the resolver refuses noise loudly.
_NAME_HINTS = re.compile(
    r"\b(?:player\s+[A-Za-z0-9_:.-]+|track_\d+|[A-Za-z][\w:.-]*:track_\d+)\b", re.I)


def extract_player_mentions(text: str, registry: PlayerRegistry) -> List[str]:
    """
    Candidate player references, in order of appearance and de-duplicated.

    Registry ids and aliases are matched directly too, so "how did Jones do" finds `Jones`
    without the extractor needing to know what a surname looks like.
    """
    found: List[str] = []
    low = (text or "").lower()
    for m in _NAME_HINTS.finditer(text or ""):
        s = m.group(0).strip()
        if s not in found:
            found.append(s)
    for c in registry.canonical:
        if _norm_id(c) and _norm_id(c) in _norm_id(text or "") and c not in found:
            found.append(c)
    for alias in registry.aliases:
        if alias and alias in _norm_id(text or ""):
            target = registry.aliases[alias]
            if target not in found and alias not in [_norm_id(f) for f in found]:
                found.append(alias)
    # a bare surname: any registry alias or canonical id appearing as a word
    for word in re.findall(r"[A-Za-z][A-Za-z0-9_-]{1,}", text or ""):
        w = _norm_id(word)
        if not w:
            continue
        if w in self_aliases(registry) and word not in found:
            found.append(word)
    return found


def self_aliases(registry: PlayerRegistry) -> set:
    return set(registry.aliases) | {_norm_id(c) for c in registry.canonical}


def resolve_entities(normalized: str, registry: PlayerRegistry,
                     intent: str) -> Dict[str, Any]:
    """
    Resolve however many players the intent needs. Refuses rather than guessing.

    A comparison intent that resolves only one player is refused, not silently downgraded to
    a single-player summary: the user asked to compare, and answering a different question
    is its own kind of wrong answer.
    """
    mentions = extract_player_mentions(normalized, registry)
    resolutions = [registry.resolve(m) for m in mentions]
    ambiguous = [r for r in resolutions if r["status"] == RESOLUTION_AMBIGUOUS]
    # DE-DUPLICATE BY RESOLVED ID, not by mention string. "Jones" can be found twice - once
    # as a registered alias and once as a bare word - and counting that as two players made
    # a perfectly clear question ambiguous. What matters is how many DISTINCT people were
    # named, in first-mention order.
    seen: set = set()
    resolved: List[dict] = []
    for r in resolutions:
        pid = r.get("player_id")
        if not pid or pid in seen:
            continue
        seen.add(pid)
        resolved.append(r)
    out = {"mentions": mentions, "resolutions": resolutions,
           "player_ids": [r["player_id"] for r in resolved], "ambiguous": ambiguous,
           "distinct_players_named": len(resolved)}

    if intent in SINGLE_PLAYER_INTENTS:
        if ambiguous:
            out["status"] = RESOLUTION_AMBIGUOUS
            out["reason"] = ambiguous[0]["reason"]
        elif len(resolved) == 1:
            out["status"] = "RESOLVED"
        elif len(resolved) == 0:
            # One player in the whole analysis and none named: that is unambiguous.
            if len(registry.canonical) == 1:
                out["status"] = "RESOLVED"
                out["player_ids"] = [registry.canonical[0]]
                out["reason"] = "one player exists in this analysis"
            else:
                out["status"] = RESOLUTION_AMBIGUOUS
                out["reason"] = (f"no player was named and this analysis contains "
                                 f"{len(registry.canonical)} of them")
        else:
            out["status"] = RESOLUTION_AMBIGUOUS
            out["reason"] = (f"{len(resolved)} players were named but this question is "
                             f"about one")
    elif intent in TWO_PLAYER_INTENTS:
        if ambiguous:
            out["status"] = RESOLUTION_AMBIGUOUS
            out["reason"] = ambiguous[0]["reason"]
        elif len(resolved) == 2:
            out["status"] = "RESOLVED"
        elif len(resolved) < 2 and len(registry.canonical) == 2 and not resolved:
            out["status"] = "RESOLVED"
            out["player_ids"] = list(registry.canonical)
            out["reason"] = "exactly two players exist in this analysis"
        else:
            out["status"] = RESOLUTION_AMBIGUOUS
            out["reason"] = (f"a comparison needs two resolved players; "
                             f"{len(resolved)} were resolved")
    else:
        out["status"] = "RESOLVED"
    return out
