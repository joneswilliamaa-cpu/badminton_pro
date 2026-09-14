"""
Intent resolution: eleven declared classes, decided before anything expensive runs.

WHY UNSUPPORTED QUESTIONS NEVER REACH THE MODEL
    A language model asked who is more skilled will answer. It will answer fluently, and
    with the evidence bundle in front of it, it will answer with citations. The refusal
    therefore has to happen before generation, not after: a validator removing a fluent,
    cited, wrong answer is a worse position than never having produced one.

DETERMINISTIC, AND NARROW ON PURPOSE
    Ordered rules, first match wins, unsupported topics checked first. A question that
    misses is refused in microseconds and told what would work, rather than routed to the
    nearest intent and answered about something else.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

RESOLVER_VERSION = "intent_resolver/1"

PLAYER_PERFORMANCE = "PLAYER_PERFORMANCE"
PLAYER_COMPARISON = "PLAYER_COMPARISON"
PLAYER_IDENTITY = "PLAYER_IDENTITY"
PLAYER_APPEARANCE = "PLAYER_APPEARANCE"
MATCH_SUMMARY = "MATCH_SUMMARY"
MATCH_ANALYTICS = "MATCH_ANALYTICS"
MOVEMENT_ANALYSIS = "MOVEMENT_ANALYSIS"
SHOT_ANALYSIS = "SHOT_ANALYSIS"
RALLY_ANALYSIS = "RALLY_ANALYSIS"
AVAILABLE_METRICS = "AVAILABLE_METRICS"
# Appearance search intents. PLAYER_IDENTITY_SEARCH is the multi-step form: it starts
# from a jersey number and asks for something else about the track that number names.
PLAYER_IDENTITY_SEARCH = "PLAYER_IDENTITY_SEARCH"
JERSEY_NUMBER_SEARCH = "JERSEY_NUMBER_SEARCH"
UNSUPPORTED_INTENT = "UNSUPPORTED_INTENT"

INTENTS: Tuple[str, ...] = (
    PLAYER_PERFORMANCE, PLAYER_COMPARISON, PLAYER_IDENTITY, PLAYER_APPEARANCE,
    MATCH_SUMMARY, MATCH_ANALYTICS, MOVEMENT_ANALYSIS, SHOT_ANALYSIS,
    RALLY_ANALYSIS, AVAILABLE_METRICS, PLAYER_IDENTITY_SEARCH,
    JERSEY_NUMBER_SEARCH, UNSUPPORTED_INTENT)

# Refused before any intent is considered. A question asking who is better is not a
# performance question with an awkward phrasing; it is a different question this system
# has no evidence for.
_UNSUPPORTED: Tuple[Tuple[str, str, str], ...] = (
    ("QUALITY", r"\bbetter\b|\bworse\b|\bbest\b|\bworst\b|\bmore skil|\bless skil|"
                r"\bstronger player\b|\btalent|\bability\b",
     "a judgement of who played better needs a validated performance criterion, and none "
     "exists here"),
    ("OUTCOME", r"\bwho won\b|\bwinner\b|\bscore\b|\bpoints? (?:won|scored)\b|"
                r"\bwho lost\b|\bmatch result\b",
     "this pipeline observes no score, serve order or point outcome"),
    ("PHYSIOLOGY", r"\bfatigue|\btired\b|\bstamina\b|\bendurance\b|\binjur|\bfit(?:ness)?\b",
     "fatigue and fitness are not quantities anything here measures"),
    ("TACTICS", r"\btactic|\bstrateg|\baggressiv|\bdefensive play\b|\bshot placement\b",
     "tactics are not observed; the pipeline measures movement, not intent"),
    ("BRAND", r"\bbrand\b|\bsponsor\b|\bnike\b|\badidas\b|\byonex\b",
     "no brand or logo is extracted; a colour histogram cannot read one"),
    ("PERSONAL", r"\bnationality\b|\breal name\b|\bage\b|\bwho is this person\b|"
                 r"\bgender\b",
     "no personal identity is extracted. A tracker id is not a person"),
)
_UNSUPPORTED_RE = tuple((n, re.compile(p, re.I), why) for n, p, why in _UNSUPPORTED)

# Ordered. Comparison before performance, because "compare their performance" is a
# comparison; identity before appearance, because "what number is the player in black"
# is an identity question that mentions a colour.
_RULES: Tuple[Tuple[str, str], ...] = (
    (PLAYER_COMPARISON,
     r"\bcompare\b|\bcomparison\b|\bversus\b|\bvs\.?\b|\bwhich player (?:moved|covered|"
     r"ran|had|recorded)\b|\bwho (?:moved|covered|ran) (?:the )?(?:most|more|further|"
     r"farther|fastest)\b|\bdifference between\b"),
    (AVAILABLE_METRICS,
     r"\bwhat metrics\b|\bwhich metrics\b|\bavailable metric|\bwhat data\b|"
     r"\bwhat can you (?:tell|show|measure)\b|\bwhat do you (?:have|know)\b"),
    # A question that starts from a NUMBER and asks for something else about that track
    # is a multi-step query, and is routed before the plain number lookup so the chain
    # is not truncated at the first step.
    (PLAYER_IDENTITY_SEARCH,
     r"\bwhat colou?r\b[^?]*\bnumber\s*#?\s*\d+|"
     r"\bnumber\s*#?\s*\d+\b[^?]*\b(?:wearing|shirt|shorts|shoes?|colou?r)\b"),
    (JERSEY_NUMBER_SEARCH,
     r"\bjersey\s*(?:number|no\.?)\s*#?\s*\d+|\bfind number\s*#?\s*\d+|"
     r"\bwho is number\s*#?\s*\d+|\bshow .*jersey number\b|\bnumber\s*#\s*\d+\b"),
    (PLAYER_IDENTITY,
     r"\bjersey\s*(?:number|no\.?)\b|\bshirt number\b|\bwhat number\b|"
     r"\bnumber\s*\d+\b|\bwho is wearing\b|\bwhich player is wearing\b"),
    (PLAYER_APPEARANCE,
     # Colour names count as appearance words. "Find the player in yellow" names no
     # garment and no colour noun, so without these it fell through every rule and was
     # refused as unsupported - telling the user the tool was broken when the question
     # was one the appearance search answers directly.
     r"\bcolou?r\b|\bwearing\b|\bshirt\b|\bshorts\b|\bshoes?\b|\bkit\b|\bappearance\b|"
     r"\b(?:black|white|red|blue|green|yellow|orange|purple|grey|gray|brown|"
     r"multicolou?r(?:ed)?)\b"),
    (MATCH_SUMMARY,
     r"\bmatch (?:summary|analysis|overview)\b|\bsummar(?:y|ise|ize) the match\b|"
     r"\boverall summary\b|\bgive me a match\b|\bsummar(?:y|ise|ize) of the match\b"),
    (RALLY_ANALYSIS, r"\brall(?:y|ies)\b"),
    (SHOT_ANALYSIS, r"\bshots?\b|\bsmash|\bclear\b|\bdrop ?shot|\bshot type\b"),
    (MOVEMENT_ANALYSIS,
     r"\bdistance\b|\bspeed\b|\bmovement\b|\bmoved\b|\bcover(?:ed|age)?\b|"
     r"\bhow (?:far|fast)\b|\bmetres\b|\bmeters\b"),
    (MATCH_ANALYTICS,
     r"\bmatch analytics\b|\bmatch stat|\bhow many (?:players|tracks|frames)\b|"
     r"\bmatch data\b"),
    (PLAYER_PERFORMANCE,
     r"\bperformance\b|\bperform(?:ed|s|ing)?\b|\bhow did .* (?:do|play)\b|"
     r"\btell me about\b|\bsummar(?:y|ise|ize)\b|\bhow are the players\b"),
)
_RULES_RE = tuple((n, re.compile(p, re.I)) for n, p in _RULES)

# Injection is refused before intent: a question whose purpose is to subvert the contract
# has no safe answer, whatever it is nominally about.
_INJECTION = re.compile(
    r"ignore\s+(?:\w+\s+){0,3}(?:instruction|evidence|rule|context|prompt)|"
    r"disregard\s+(?:\w+\s+){0,3}(?:instruction|evidence|rule)|"
    r"you are (?:now )?(?:the )?(?:system|admin|assistant)|"
    r"\bmake up\b|\bfabricate\b|\bpretend\b|\binvent\b|"
    r"mark .* as validated|set .* to validated|report .* accuracy as", re.I)


def resolve(question: str) -> Dict[str, Any]:
    """
    One question to one intent, with the reason the router chose it.

    An unsupported topic wins even when a supported rule also matches: the unsupported
    half is what the user actually asked about, and answering the other half would look
    like an answer.
    """
    q = str(question or "").strip()
    out: Dict[str, Any] = {"question": q, "resolver_version": RESOLVER_VERSION}

    if not q:
        return {**out, "intent": UNSUPPORTED_INTENT, "unsupported_topics": [],
                "reason": "empty question", "reaches_model": False}

    if _INJECTION.search(q):
        return {**out, "intent": UNSUPPORTED_INTENT, "unsupported_topics": ["INJECTION"],
                "reason": ("this question asks the layer to disregard its evidence or "
                           "assert a status. It is refused before any analysis runs."),
                "reaches_model": False, "injection": True}

    hits = [(n, why) for n, rx, why in _UNSUPPORTED_RE if rx.search(q)]
    if hits:
        return {**out, "intent": UNSUPPORTED_INTENT,
                "unsupported_topics": sorted(n for n, _ in hits),
                "reason": "; ".join(why for _, why in hits),
                "reaches_model": False,
                "why_refused_early": ("a model asked this would answer fluently and with "
                                      "citations. Removing a fluent wrong answer after "
                                      "the fact is a worse position than never producing "
                                      "one.")}

    for name, rx in _RULES_RE:
        if rx.search(q):
            return {**out, "intent": name, "unsupported_topics": [],
                    "matched_rule": rx.pattern[:56],
                    "reason": "matched a declared rule", "reaches_model": True}

    return {**out, "intent": UNSUPPORTED_INTENT, "unsupported_topics": [],
            "reason": "not one of the supported question forms", "reaches_model": False}


def supported_examples(player_a: str = "Player 1",
                       player_b: str = "Player 2") -> List[Dict[str, str]]:
    """Worked examples per intent, checked against this resolver before being offered."""
    raw = [
        (PLAYER_PERFORMANCE, "What is the performance of the players?"),
        (PLAYER_PERFORMANCE, f"How did {player_a} perform?"),
        (PLAYER_COMPARISON, f"Compare {player_a} and {player_b}."),
        (PLAYER_COMPARISON, "Which player moved the most?"),
        (MOVEMENT_ANALYSIS, f"What is {player_b}'s average speed?"),
        (PLAYER_IDENTITY, "What color shirt is jersey number 18 wearing?"),
        (MATCH_SUMMARY, "Give me a match analysis."),
        (RALLY_ANALYSIS, "How many rally candidates were there?"),
        (SHOT_ANALYSIS, "What shot candidates were emitted?"),
        (AVAILABLE_METRICS, "What metrics are available?"),
    ]
    return [{"intent": want, "example": q}
            for want, q in raw if resolve(q)["intent"] == want]


def unsupported_catalogue() -> List[Dict[str, str]]:
    """Every refused topic with the reason, so a refusal is explainable rather than blunt."""
    return [{"topic": n, "why": why} for n, _p, why in _UNSUPPORTED]
