"""
What a question is ABOUT, at the granularity the dashboard can act on.

WHY THIS IS SEPARATE FROM PLAYER RESOLUTION
    "Who did they mean" and "what did they ask for" are different questions with different
    evidence. `player_reference_resolver` answers the first; this answers the second. A
    module that answered both would make a change to one silently alter the other, and the
    symptom would be a question about rallies answered about the wrong player.

WHY IT IS SEPARATE FROM `coaching_modes`
    That module decides which COACHING MODE may speak, and it owns the refusal list. This
    decides which DATA a question needs — strokes, rallies, a story, a journey, a drill —
    so the router can check availability before a model is reachable. It defers to
    `coaching_modes` for the refusal, rather than keeping a second list of unsupported
    topics that would drift out of step with the first.

THE ORDER MATTERS MORE THAN THE PATTERNS
    An unsupported-ability question is classified as such even when it also mentions
    rallies, because a question that asks who is better while mentioning rallies is still
    asking who is better.
"""
from __future__ import annotations

import os
import re
import sys
from typing import Any, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services.ai_coach import coaching_modes as CM            # noqa: E402

SERVICE_VERSION = "intent_specificity/1"

MOVEMENT = "MOVEMENT"
STROKE = "STROKE"
# Serve and shot-candidate questions are separate intents from the general stroke one,
# because their honest answers differ: a serve question meets a label the taxonomy barely
# declares, and a candidate question meets events that DO exist and are not strokes.
SERVE = "SERVE"
SHOT_CANDIDATE = "SHOT_CANDIDATE"
RALLY = "RALLY"
MATCH_STORY = "MATCH_STORY"
PLAYER_JOURNEY = "PLAYER_JOURNEY"
PLAYER_COMPARISON = "PLAYER_COMPARISON"
TRAINING_SUGGESTION = "TRAINING_SUGGESTION"
UNSUPPORTED_ABILITY = "UNSUPPORTED_ABILITY"
AMBIGUOUS = "AMBIGUOUS"

INTENTS = (MOVEMENT, STROKE, SERVE, SHOT_CANDIDATE, RALLY, MATCH_STORY,
           PLAYER_JOURNEY, PLAYER_COMPARISON, TRAINING_SUGGESTION,
           UNSUPPORTED_ABILITY, AMBIGUOUS)

# Which capability an intent needs before an answer can be attempted. The router reads
# this rather than keeping its own table, so adding an intent cannot silently skip the
# availability check.
REQUIRES = {
    STROKE: "stroke",
    # A serve question needs the same capability as any stroke name. A candidate question
    # needs none: the candidates exist, and saying so is the whole answer.
    SERVE: "stroke",
    SHOT_CANDIDATE: None,
    RALLY: "rally",
    MATCH_STORY: None,          # composed from whatever exists, including absences
    PLAYER_JOURNEY: None,       # renders with partial data by design
    TRAINING_SUGGESTION: None,  # its own eligibility rules are stricter
    MOVEMENT: None,
    PLAYER_COMPARISON: None,
}

# Checked in this order. Specific before general: "show Aarav's stroke timeline" is a
# stroke question even though it contains "show".
_RULES = (
    (SHOT_CANDIDATE,
     r"\bshot candidate|\bcandidates?\b.*\bdetect|\bdetected\b.*\bcandidate"),
    (SERVE,
     r"\bserves?\b|\bserving\b|\bhigh serve\b|\blow serve\b|\bflick serve\b"),
    (TRAINING_SUGGESTION,
     r"\bwhat should\b.*\bpractis|\bpractice\b|\bdrill\b|\btrain(?:ing)?\b|"
     r"\bwork on\b|\bimprove\b|\brecommend"),
    (MATCH_STORY,
     r"\bmatch story\b|\bstory of\b|\btell me (?:the |about the )?match\b|"
     r"\bsummar(?:y|ise|ize) the match\b|\bwhat happened in\b"),
    (PLAYER_JOURNEY,
     r"\bjourney\b|\btimeline for\b|\bover time\b|\bthrough the (?:match|video)\b|"
     r"\bwhat did .* do during\b"),
    (STROKE,
     # `\bshots?\b` is safe here because SHOT_CANDIDATE and SERVE are matched first, so a
     # question about candidates or serves never reaches this pattern.
     r"\bstroke|\bsmash|\bdrop shot\b|\bclear\b|\bdrive\b|\blift\b|\bnet shot\b|"
     r"\bserve\b|\bshots?\b|\bshot type\b|\bhit\b|\bcontact\b"),
    (RALLY,
     r"\brall(?:y|ies)\b|\blongest rally\b|\bpoint length\b|\bexchange\b"),
    (PLAYER_COMPARISON,
     r"\bcompare\b|\bcomparison\b|\bversus\b|\bvs\.?\b|\bdifference between\b"),
    (MOVEMENT,
     r"\bmove(?:d|ment)?\b|\bdistance\b|\bspeed\b|\bcover(?:ed|age)?\b|\bcourt\b|"
     r"\bperform\b|\bhow did\b"),
)
_COMPILED = tuple((name, re.compile(pattern, re.I)) for name, pattern in _RULES)

MODEL_NEVER_DECIDES = (
    "Intent is decided by these patterns, before any model runs. A model asked what a "
    "question is about will answer, and its answer would then choose which measurements "
    "the reader is shown.")


# ==================================================== how specific the question is
#
# The LEVEL is orthogonal to the intent. "Show Aarav's movement" and "Show Aarav's
# movement distance" have the same intent and want different answers: one is a category
# and one names a measurement.
#
# Levels are decided narrowest-first, because a question that names a metric also
# mentions its category, and answering the category would give the reader more than they
# asked for and bury what they did.
LEVEL_MATCH = "MATCH"
LEVEL_PLAYER = "PLAYER"
LEVEL_CATEGORY = "ANALYTICS_CATEGORY"
LEVEL_METRIC = "METRIC"
LEVEL_EVENT = "SPECIFIC_EVENT"

LEVELS = (LEVEL_MATCH, LEVEL_PLAYER, LEVEL_CATEGORY, LEVEL_METRIC, LEVEL_EVENT)

# What each level routes to. The router reads this rather than keeping its own table.
ROUTES = {
    LEVEL_MATCH: ("match_summary",),
    LEVEL_PLAYER: ("player_summary", "movement", "court_coverage", "rallies",
                   "available_measurements", "limitations"),
    LEVEL_CATEGORY: ("category_report",),
    LEVEL_METRIC: ("metric_report",),
    LEVEL_EVENT: ("event_report",),
}

# A named event: a rally with a number, or the longest one.
_EVENT_RE = re.compile(
    r"\brally\s*(?:number\s*)?\d+\b|\bthe longest rally\b|\bin rally\b|"
    r"\bduring rally\b|\bwhat happened in\b", re.I)

# A named measurement. These are the metric words `report_service` already knows.
_METRIC_RE = re.compile(
    r"\bmovement distance\b|\bdistance covered\b|\baverage speed\b|"
    r"\bmaximum (?:measured )?speed\b|\bmax speed\b|\bcourt coverage\b|"
    r"\btracking duration\b|\bhow much .* move\b|\bhow far\b", re.I)

# A category of analytics rather than one number.
_CATEGORY_RE = re.compile(
    r"\bmovement\b|\bspeed\b|\bcourt\b|\bheatmap\b|\bposition\b|\bcoverage\b|"
    r"\bstrokes?\b|\brall(?:y|ies)\b|\bjourney\b", re.I)

# The whole match, no player named.
_MATCH_RE = re.compile(
    r"\bthe match\b|\bthis match\b|\bmatch story\b|\bmatch go\b|\bthe game\b|"
    r"\bwhat happened in (?:the )?(?:match|video|game)\b|\boverall\b", re.I)


def specificity(question: str, has_player: bool = False) -> Dict[str, Any]:
    """
    How specific the question is, from MATCH down to SPECIFIC_EVENT.

    `has_player` comes from the resolver — whether a player was actually named — rather
    than from a second guess at whether the words look like a name. That keeps one
    definition of "a player was mentioned" in the system.
    """
    text = str(question or "").strip()
    if not text:
        return {"service_version": SERVICE_VERSION, "level": LEVEL_MATCH,
                "routes": ROUTES[LEVEL_MATCH], "reason": "no question was asked"}

    if _EVENT_RE.search(text):
        level, why = LEVEL_EVENT, "the question names a specific rally"
    elif _METRIC_RE.search(text):
        level, why = LEVEL_METRIC, "the question names a specific measurement"
    elif _CATEGORY_RE.search(text):
        level, why = LEVEL_CATEGORY, "the question names a category of analytics"
    elif _MATCH_RE.search(text):
        # An explicit match cue beats the player fallback. "How did the match go?" is
        # about the match even when a player is resolvable from the conversation, and
        # answering it about that player would answer a question nobody asked.
        level, why = LEVEL_MATCH, "the question is about the match as a whole"
    elif has_player:
        level, why = LEVEL_PLAYER, "the question is about one player, broadly"
    else:
        level, why = LEVEL_MATCH, "no narrower cue and no player named"

    return {
        "service_version": SERVICE_VERSION,
        "level": level,
        "routes": ROUTES[level],
        "reason": why,
        "levels": LEVELS,
    }


def classify(question: str) -> Dict[str, Any]:
    """
    One question to one intent, with the capability it needs.

    An unsupported-ability question is caught FIRST, from `coaching_modes`' own list, so
    a question that asks who is better while mentioning rallies is still refused.
    """
    text = str(question or "").strip()
    if not text:
        return {"service_version": SERVICE_VERSION, "intent": AMBIGUOUS,
                "requires": None, "reason": "no question was asked",
                "answerable": False}

    mode = CM.classify(text)
    if mode["mode"] == CM.REFUSED:
        return {
            "service_version": SERVICE_VERSION,
            "intent": UNSUPPORTED_ABILITY,
            "requires": None,
            "reason": mode.get("reason"),
            "answerable": False,
            "coaching_mode": mode["mode"],
            "model_never_decides": MODEL_NEVER_DECIDES,
        }

    for name, pattern in _COMPILED:
        if pattern.search(text):
            return {
                "service_version": SERVICE_VERSION,
                "intent": name,
                "requires": REQUIRES.get(name),
                "reason": None,
                "answerable": True,
                "coaching_mode": mode["mode"],
                "model_never_decides": MODEL_NEVER_DECIDES,
            }

    return {
        "service_version": SERVICE_VERSION,
        "intent": AMBIGUOUS,
        "requires": None,
        "reason": "the question does not name a measurement this analysis reports",
        "answerable": True,
        "coaching_mode": mode["mode"],
        "model_never_decides": MODEL_NEVER_DECIDES,
    }


# ==================================================== suggested next actions
#
# WHY THE ORDER IS THE POINT
#     A question that names a metric also mentions its player and its category. Offering
#     the broad actions would bury the narrow ones the reader actually asked about, so
#     the most specific matching band wins and the rest are not shown.
#
# WHY THESE ARE ACTIONS AND NOT QUESTIONS
#     Each one names a view that exists. An action naming a view that does not exist is a
#     dead end wearing the same styling as a working one.
PLAYER_METRIC = "PLAYER_METRIC"
COMPARISON_METRIC = "COMPARISON_METRIC"
PLAYER_ANALYSIS = "PLAYER_ANALYSIS"
MATCH_ANALYSIS = "MATCH_ANALYSIS"
RALLY_ANALYSIS = "RALLY_ANALYSIS"
GENERAL = "GENERAL"

# Most specific first. The first band that matches is the only one offered.
ACTION_ORDER = (PLAYER_METRIC, COMPARISON_METRIC, PLAYER_ANALYSIS, MATCH_ANALYSIS,
                RALLY_ANALYSIS, GENERAL)

ACTIONS = {
    PLAYER_METRIC: (("Show {player}'s Heatmap", "analytics"),
                    ("Show {player}'s Journey", "journey"),
                    ("Show Movement Measurements", "performance")),
    COMPARISON_METRIC: (("Compare Movement Distance", "compare"),
                        ("Compare Court Coverage", "compare"),
                        ("Show Both Heatmaps", "analytics")),
    PLAYER_ANALYSIS: (("Show {player}'s Journey", "journey"),
                      ("Show {player}'s Heatmap", "analytics"),
                      ("Show Available Measurements", "players")),
    MATCH_ANALYSIS: (("Show Match Story", "story"),
                     ("Show Rally Timeline", "rallies"),
                     ("Show Match Summary", "overview")),
    RALLY_ANALYSIS: (("Show Rally Timeline", "rallies"),
                     ("Show Longest Detected Rally", "rallies"),
                     ("Show Contact Events", "rallies")),
    GENERAL: (("Show Match Summary", "overview"),
              ("Show Available Measurements", "players"),
              ("Show Match Story", "story")),
}


def action_band(intent: str, level: str, players: int = 0) -> str:
    """
    Which band of suggested actions this question falls into.

    Derived from the intent and the specificity level that were already decided, rather
    than from the question text again — a second read of the question would eventually
    disagree with the first about what was asked.
    """
    if intent == PLAYER_COMPARISON or players > 1:
        return COMPARISON_METRIC
    if level in (LEVEL_METRIC, LEVEL_EVENT) and intent == RALLY:
        return RALLY_ANALYSIS
    if intent == RALLY:
        return RALLY_ANALYSIS
    if level == LEVEL_METRIC and players:
        return PLAYER_METRIC
    if level in (LEVEL_CATEGORY, LEVEL_PLAYER) and players:
        return PLAYER_ANALYSIS
    if intent == MATCH_STORY or level == LEVEL_MATCH:
        return MATCH_ANALYSIS
    return GENERAL


def actions(intent: str, level: str, players: Optional[Sequence[str]] = None
            ) -> Dict[str, Any]:
    """
    What the reader can do next, from the band their question falls into.

    Every action names an existing dashboard section. `{player}` is filled from the
    resolver's answer, so an action never names somebody the resolver did not resolve.
    """
    named = list(players or [])
    band = action_band(intent, level, len(named))
    who = named[0] if named else "this player"
    return {
        "service_version": SERVICE_VERSION,
        "band": band,
        "order": ACTION_ORDER,
        "actions": [{"label": label.format(player=who), "section": section}
                    for label, section in ACTIONS[band]],
        "why": ("The most specific band that matched is the only one offered; broader "
                "actions would bury what was actually asked."),
    }


def required_capability(intent: str) -> Optional[str]:
    return REQUIRES.get(intent)


def availability(intent: str, records=None) -> Dict[str, Any]:
    """
    Whether the data an intent needs exists for THIS analysis.

    Returns `available: True` for intents that need nothing in particular — a match story
    is composed from whatever exists, including the absences, and a player journey is
    designed to render with partial data.
    """
    from streamlit_app.services import analysis_capability as CAP

    # An unsupported-ability question has no data that would make it answerable. Saying
    # "available" for it would let a caller reading only this field walk past the refusal.
    if intent == UNSUPPORTED_ABILITY:
        return {"required": None, "available": False, "capability": None,
                "message": ("This question asks about something the pipeline does not "
                            "measure, so no data would make it answerable.")}

    needed = REQUIRES.get(intent)
    if not needed:
        return {"required": None, "available": True, "capability": None, "message": ""}

    capability = (CAP.stroke_capability(records) if needed == "stroke"
                  else CAP.rally_capability(records))
    available = bool(capability["countable"])
    if needed == "stroke":
        message = ("Stroke classification is not available for this analysis. The "
                   "current analysis does not provide sufficient measured pose, racket, "
                   "shuttle or contact information.")
    else:
        message = ("Rally detection did not produce any rally for the current analysis.")
    return {"required": needed, "available": available, "capability": capability,
            "message": "" if available else message}
