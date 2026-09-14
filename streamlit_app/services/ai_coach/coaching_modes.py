"""
The five coaching modes, and which questions reach each.

A MODE IS A CONTRACT ABOUT WHAT MAY BE SAID
    MOVEMENT_COACH describes one player's measurements. PLAYER_COMPARISON_COACH explains
    a comparison the deterministic engine already computed. Neither may do the other's
    job, and none of them may answer a question about skill - that question has no mode
    because the pipeline has no evidence for it.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Optional, Tuple

MOVEMENT_COACH = "MOVEMENT_COACH"
PLAYER_COMPARISON_COACH = "PLAYER_COMPARISON_COACH"
DATA_EXPLANATION_COACH = "DATA_EXPLANATION_COACH"
COURT_MOVEMENT_COACH = "COURT_MOVEMENT_COACH"
LIMITATIONS_COACH = "LIMITATIONS_COACH"
REFUSED = "REFUSED"

MODES = (MOVEMENT_COACH, PLAYER_COMPARISON_COACH, DATA_EXPLANATION_COACH,
         COURT_MOVEMENT_COACH, LIMITATIONS_COACH)

MODE_PURPOSE: Dict[str, str] = {
    MOVEMENT_COACH: "describe one player's measured movement in this video",
    PLAYER_COMPARISON_COACH: ("explain a comparison the deterministic engine already "
                              "computed"),
    DATA_EXPLANATION_COACH: "explain why something cannot be measured or compared",
    COURT_MOVEMENT_COACH: "describe measured court positions",
    LIMITATIONS_COACH: "explain how reliable the analysis is and why",
}

# Questions with no supported mode. Refused before any context is built: a question
# about who is better has no evidence behind it, and building a context would only give
# the model material to answer it with.
_UNSUPPORTED = (
    (r"\bbetter\b|\bbest\b|\bworse\b|\bworst\b|\bmore skil|\bmore talent|"
     r"\bstronger player\b|\bsuperior\b",
     "the current analytics do not contain a validated measure of overall playing "
     "ability"),
    (r"\bwho won\b|\bwinner\b|\bscore\b|\bshould have won\b",
     "this pipeline observes no score, serve order or match outcome"),
    # `fit(?:ness)?` matched "fit" and "fitness" but not "fitter" or "fittest" - the
    # comparative forms, which are exactly how the question gets asked. An unsupported
    # claim must not survive by being inflected.
    (r"\bfatigue\w*|\btired\b|\bstamina\b|\bunfit\w*|\bfit(?:ness|ter|test)?\b|"
     r"\bconditioning\b",
     "fatigue and fitness are not quantities anything here measures"),
    (r"\btactic|\bstrateg|\btechnique\b|\baggressiv",
     "tactics and technique are not observed; the pipeline measures movement"),
)
_UNSUPPORTED_RE = tuple((re.compile(p, re.I), why) for p, why in _UNSUPPORTED)

_MODE_RULES = (
    (LIMITATIONS_COACH,
     r"\bhow reliable\b|\breliab|\bhow accurate\b|\btrust\b|\bvalidat|\bconfiden|"
     r"\bquality of (?:the )?(?:data|analysis)\b|\blimitation"),
    (DATA_EXPLANATION_COACH,
     r"\bwhy (?:can'?t|cannot|is there no|are there no)\b|\bwhy is .* missing\b|"
     r"\bwhat'?s missing\b|\bwhy no\b|\bwhy unavailable\b"),
    (PLAYER_COMPARISON_COACH,
     r"\bcompare\b|\bcomparison\b|\bversus\b|\bvs\.?\b|\bdifference between\b|"
     r"\bwho (?:moved|covered|ran) (?:the )?(?:most|more|further)\b"),
    (COURT_MOVEMENT_COACH,
     r"\bwhere\b|\bcourt position\b|\bwhich (?:side|area|region)\b|\bspend most\b|"
     r"\bpositioned\b|\bback court\b|\bfront court\b|\bleft side\b|\bright side\b"),
    (MOVEMENT_COACH,
     r"\bmove(?:d|ment)?\b|\bdistance\b|\bspeed\b|\bcover(?:ed|age)?\b|\bperform\b|"
     r"\bhow did\b|\bshow\b|\btell me about\b"),
)
_MODE_RE = tuple((name, re.compile(p, re.I)) for name, p in _MODE_RULES)


def classify(question: str) -> Dict[str, Any]:
    """
    One question to one mode, or a refusal that says what the pipeline lacks.

    Unsupported topics are checked first: a question that asks who is better and also
    mentions movement is still asking who is better.
    """
    q = str(question or "").strip()
    if not q:
        return {"mode": REFUSED, "reason": "no question was asked",
                "reaches_model": False}

    for pattern, why in _UNSUPPORTED_RE:
        if pattern.search(q):
            return {"mode": REFUSED, "reason": why, "reaches_model": False,
                    "refusal": (f"This system cannot answer that because {why}.")}

    for name, pattern in _MODE_RE:
        if pattern.search(q):
            return {"mode": name, "purpose": MODE_PURPOSE[name],
                    "reaches_model": True}

    return {"mode": MOVEMENT_COACH, "purpose": MODE_PURPOSE[MOVEMENT_COACH],
            "reaches_model": True, "defaulted": True,
            "note": ("no mode rule matched, so the question is treated as a request to "
                     "describe measurements.")}
