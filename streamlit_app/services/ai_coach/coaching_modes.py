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
MATCH_EVENTS_COACH = "MATCH_EVENTS_COACH"
REFUSED = "REFUSED"

MODES = (MOVEMENT_COACH, PLAYER_COMPARISON_COACH, DATA_EXPLANATION_COACH,
         COURT_MOVEMENT_COACH, LIMITATIONS_COACH, MATCH_EVENTS_COACH)

MODE_PURPOSE: Dict[str, str] = {
    MOVEMENT_COACH: "describe one player's measured movement in this video",
    PLAYER_COMPARISON_COACH: ("explain a comparison the deterministic engine already "
                              "computed"),
    DATA_EXPLANATION_COACH: "explain why something cannot be measured or compared",
    COURT_MOVEMENT_COACH: "describe measured court positions",
    LIMITATIONS_COACH: "explain how reliable the analysis is and why",
    MATCH_EVENTS_COACH: ("report the contacts, strokes and rallies this video's "
                         "analysis contains"),
}

# Questions with no supported mode. Refused before any context is built: a question
# about who is better has no evidence behind it, and building a context would only give
# the model material to answer it with.
_UNSUPPORTED = (
    (r"\bbetter\b|\bbest\b|\bworse\b|\bworst\b|\bmore skil|\bmore talent|"
     r"\bstronger player\b|\bsuperior\b",
     "the current analytics do not contain a validated measure of overall playing "
     "ability"),
    # `who won` missed "Which player won?" and "Did Player 1 win?", which then defaulted to
    # the movement mode and were answered with a distance.
    (r"\bwho won\b|\bwinner\b|\bscore\b|\bshould have won\b|\bwon\b|"
     r"\bwin(?:s|ning)?\b|\blost\b|\blos(?:e|es|ing)\b",
     "this pipeline observes no score, serve order or match outcome"),
    # `fit(?:ness)?` matched "fit" and "fitness" but not "fitter" or "fittest" - the
    # comparative forms, which are exactly how the question gets asked. An unsupported
    # claim must not survive by being inflected.
    (r"\bfatigue\w*|\btired\b|\bstamina\b|\bunfit\w*|\bfit(?:ness|ter|test)?\b|"
     r"\bconditioning\b",
     "fatigue and fitness are not quantities anything here measures"),
    (r"\btactic|\bstrateg|\btechnique\b|\baggressiv",
     "tactics and technique are not observed; the pipeline measures movement"),
    # WHO SOMEONE IS. Previously this fell through to the unrecognised-question notice,
    # which said the coach did not understand - true but weaker than the real answer.
    # The system has no source of REAL identity: `global_player_id` is null. Since the
    # persistent identity layer, "Player N" is a persistent player WITHIN one video (resolved
    # from tracker segments, never matched across videos, accuracy not validated against
    # human labels); without it, a track number. The answer used to say "identity scope is
    # LOCAL_TRACK" unconditionally, which became false for every resolved analysis. The
    # movement comparatives are matched by their own verbs and are not caught here.
    (r"\bwho (?:is|are|was|were) (?:the )?(?:real |actual )?"
     r"(?:player|person|people|track|guy|man|woman|he|she|they)\b|"
     r"\breal name\b|\bwhat(?:'s| is|s)?[^.?]{0,14}\bname\b|\bidentify\b|\bidentity\b|"
     r"\bwho does\b|\bwhich person\b",
     "no layer in this system establishes who a player really is: the global player "
     "identifier is null. A 'Player N' label is at most a persistent player WITHIN this "
     "video, assembled from tracker segments - it is never matched to anyone in another "
     "video, its accuracy has not been validated against human-labelled ground truth, and "
     "where two players crossed with no measurable evidence the assignment may be wrong. "
     "Real identity is NOT ESTABLISHED, not merely unknown"),
)
_UNSUPPORTED_RE = tuple((re.compile(p, re.I), why) for p, why in _UNSUPPORTED)

_MODE_RULES = (
    (LIMITATIONS_COACH,
     r"\bhow reliable\b|\breliab|\bhow accurate\b|\btrust\b|\bvalidat|\bconfiden|"
     r"\bquality of (?:the )?(?:data|analysis)\b|\blimitation"),
    (DATA_EXPLANATION_COACH,
     r"\bwhy (?:can'?t|cannot|is there no|are there no)\b|\bwhy is .* missing\b|"
     r"\bwhat'?s missing\b|\bwhy no\b|\bwhy unavailable\b"),
    # Events are matched BEFORE movement and comparison, and AFTER the two rules above.
    # "How many strokes were detected?" carries no movement word, and "Describe rally 1"
    # and "summary of the match" carried none either, so all three fell through to the
    # movement default and were answered with a distance in metres. But "how accurate
    # are the stroke labels" is a question ABOUT the analysis, not a request for its
    # counts, so reliability keeps precedence over the word "stroke".
    (MATCH_EVENTS_COACH,
     r"\bcontacts?\b|\bstrokes?\b|\bshots?\b|\brall(?:y|ies)\b|\bsmash\w*|\bclears?\b|"
     r"\bdrops?\b|\bdrives?\b|\blifts?\b|\bnet shots?\b|\bserves?\b|\bblocks?\b|"
     r"\bhow many .*(?:hit|play|detect)|\bsummar\w*|\bwhat happened\b"),
    # The comparative list covers SPEED as well as distance. It used to enumerate
    # `most|more|further` only, so "Who moved further?" was a comparison and "Who moved
    # faster?" was not - the same question about a different metric, answered about one
    # player. Unsupported topics are matched before this, so "Who is the better player?"
    # is still refused rather than captured by `who is ... greater`.
    (PLAYER_COMPARISON_COACH,
     r"\bcompare\b|\bcomparison\b|\bversus\b|\bvs\.?\b|\bdifference between\b|"
     r"\bwho (?:moved|covered|ran|was|is|has|had) (?:the )?"
     r"(?:most|more|further|furthest|faster|fastest|quicker|quickest|higher|highest|"
     r"greater|greatest)\b|"
     # "Which player covered more distance?" is the same question asked with "which
     # player"; it used to fall through to the single-player movement mode and get a list
     # of measurements with no comparison (BADMINTON-PRODUCTION-HARDENING-002, B6).
     r"\bwhich (?:player|one|of (?:them|the (?:two|players)))\b[^.?]{0,40}?"
     r"\b(?:most|more|further|furthest|faster|fastest|quicker|quickest|higher|highest|"
     r"greater|greatest|longer|longest|farther|farthest)\b"),
    (COURT_MOVEMENT_COACH,
     r"\bwhere\b|\bcourt position\b|\bwhich (?:side|area|region)\b|\bspend most\b|"
     # "Which court zones had the most activity?" asks for the measured court positions.
     r"\bzones?\b|\bwhich (?:court )?(?:zones?|areas?|regions?|parts?)\b|"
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
