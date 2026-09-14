"""
The gate between a generated answer and a reader.

FOUR INDEPENDENT CHECKS, AND FAILING ANY ONE DISCARDS THE WHOLE ANSWER
    numbers        every numeral appears in the context
    attribution    a numeral following a metric name belongs to that metric
    entities       no player label or track id the context did not contain
    claims         no judgement of skill, fitness, technique or outcome

    A partially corrected answer is a sentence nobody wrote and nobody checked, so
    nothing is edited: the whole response is replaced by the deterministic report.

THE ATTRIBUTION CHECK IS THE ONE THAT EARNS ITS KEEP
    An invented number is easy to catch. A REAL number attached to the wrong metric -
    "average speed of 19.56 m/s" when 19.56 m is the movement distance - is fluent,
    cited, and false, and no value-existence check can see it.
"""
from __future__ import annotations

import os
import re
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services.ai_coach import coach_context as CTX             # noqa: E402
from streamlit_app.services.ai_coach import recommendation_guard as GUARD    # noqa: E402

VALIDATOR_VERSION = "coaching_validator/1"

_NUMERAL = re.compile(r"-?\d+(?:,\d{3})*(?:\.\d+)?")
_TRACK_MENTION = re.compile(r"\btrack[\s_]*(\d{1,3})\b", re.I)

# Phrases that name a metric in prose, mapped to the display name they refer to.
_METRIC_PHRASES: Sequence[Any] = (
    (("movement distance", "distance covered", "movement of", "covered"),
     "Movement Distance"),
    (("average speed", "average court speed", "mean speed"), "Average Speed"),
    (("maximum speed", "max speed", "peak speed", "top speed",
      "maximum measured speed"), "Maximum Measured Speed"),
    (("court coverage", "coverage"), "Court Coverage"),
    (("tracking duration", "tracked for", "observed for"), "Tracking Duration"),
    (("visibility",), "Visibility"),
    (("frames observed", "frames"), "Frames Observed"),
    (("difference",), None),          # resolved against the comparison metric
)


def _numerals_in(text: str) -> List[str]:
    return [m.group(0) for m in _NUMERAL.finditer(str(text or ""))]


def _allowed_numerals(context: Dict[str, Any]) -> Dict[str, List[str]]:
    """Every numeral in every permitted display value, indexed by metric name."""
    index = CTX.numeric_values(context)
    out: Dict[str, List[str]] = {}
    for metric, values in index.items():
        numerals: List[str] = []
        for value in values:
            numerals.extend(_numerals_in(value))
        out[metric] = numerals
    return out


def check_numbers(text: str, context: Dict[str, Any]) -> Dict[str, Any]:
    """
    Every numeral in the answer must appear somewhere in the context.

    Identifier numerals ("Track 2") are exempted: a numeral that says WHOSE measurement
    follows is not itself a measurement, and rejecting it would make every sentence that
    names a track unshowable.
    """
    allowed = {n for numerals in _allowed_numerals(context).values() for n in numerals}
    body = str(text or "")
    grounded, ungrounded = [], []
    for match in _NUMERAL.finditer(body):
        raw = match.group(0)
        before = body[max(0, match.start() - 12):match.start()]
        if re.search(r"(?:track|player)[\s_#]*$", before, re.I) and raw.isdigit():
            grounded.append({"numeral": raw, "why": "identifier, not a measurement"})
            continue
        if raw in allowed or raw.replace(",", "") in {a.replace(",", "")
                                                      for a in allowed}:
            grounded.append({"numeral": raw})
        else:
            ungrounded.append({"numeral": raw,
                               "why": "this number does not appear in the context"})
    return {"ok": not ungrounded, "grounded": grounded, "ungrounded": ungrounded}


def check_attribution(text: str, context: Dict[str, Any]) -> Dict[str, Any]:
    """
    A numeral following a metric name must belong to that metric.

    Both are real numbers in the same units, so nothing else catches a swap.
    """
    index = _allowed_numerals(context)
    comparison_metric = (context.get("comparison") or {}).get("metric")
    body = str(text or "").lower()
    misattributed: List[Dict[str, Any]] = []

    for phrases, metric_name in _METRIC_PHRASES:
        target = metric_name or comparison_metric
        if not target or target not in index:
            continue
        for phrase in phrases:
            start = 0
            while True:
                at = body.find(phrase, start)
                if at < 0:
                    break
                start = at + len(phrase)
                window = body[start:start + 40]
                found = _NUMERAL.search(window)
                if not found:
                    continue
                numeral = found.group(0)
                if numeral in index[target]:
                    continue
                owner = next((m for m, values in index.items()
                              if numeral in values), None)
                if owner is None:
                    continue          # check_numbers already reports an unknown numeral
                misattributed.append({
                    "numeral": numeral, "named_metric": phrase,
                    "belongs_to": owner,
                    "why": (f"the sentence attaches {numeral} to {phrase!r}, but that "
                            f"value is {owner}. Both can share a unit, so a unit check "
                            f"cannot see this."),
                })
    return {"ok": not misattributed, "misattributed": misattributed}


def check_entities(text: str, context: Dict[str, Any]) -> Dict[str, Any]:
    """No player label or track id the context did not contain."""
    permitted = CTX.permitted_labels(context)
    permitted_tracks = {re.sub(r"\D", "", p) for p in permitted if any(c.isdigit()
                                                                      for c in p)}
    invented = []
    for match in _TRACK_MENTION.finditer(str(text or "")):
        number = match.group(1)
        if number not in permitted_tracks:
            invented.append({"mention": match.group(0),
                             "why": "this track is not in the coaching context"})
    return {"ok": not invented, "invented": invented, "permitted": permitted}


def check_missing_data(text: str, context: Dict[str, Any]) -> Dict[str, Any]:
    """
    A metric the context marks unavailable must not be described as a number or as zero.

    "Movement distance was 0" and "no movement was detected" are both claims the absence
    of a measurement cannot support.
    """
    body = str(text or "").lower()
    problems = []
    for player in context.get("players") or []:
        for metric in player.get("metrics") or []:
            if metric.get("available"):
                continue
            name = metric["name"].lower()
            at = body.find(name)
            if at < 0:
                continue
            window = body[at + len(name):at + len(name) + 40]
            if re.search(r"\b(?:was|is|of)?\s*0(?:\.0+)?\b", window):
                problems.append({"metric": metric["name"],
                                 "why": "an unavailable metric was described as zero"})
            elif re.search(r"\bnot detected\b|\bno movement\b|\bdid not move\b", window):
                problems.append({"metric": metric["name"],
                                 "why": ("an unavailable metric was described as an "
                                         "observation of absence")})
    return {"ok": not problems, "problems": problems}


def validate(text: str, context: Dict[str, Any]) -> Dict[str, Any]:
    """
    Every gate, and one verdict. Failing any gate discards the whole answer.

    The reasons are returned so the interface can explain what happened in Advanced
    Details without ever showing the rejected text to a normal reader.
    """
    numbers = check_numbers(text, context)
    attribution = check_attribution(text, context)
    entities = check_entities(text, context)
    claims = GUARD.check(text)
    missing = check_missing_data(text, context)

    failures = []
    if not numbers["ok"]:
        failures.append("UNGROUNDED_NUMBER")
    if not attribution["ok"]:
        failures.append("METRIC_MISATTRIBUTION")
    if not entities["ok"]:
        failures.append("INVENTED_ENTITY")
    if not claims["ok"]:
        failures.append("PROHIBITED_CLAIM")
    if not missing["ok"]:
        failures.append("MISSING_TREATED_AS_VALUE")
    if not str(text or "").strip():
        failures.append("EMPTY_RESPONSE")

    return {
        "validator_version": VALIDATOR_VERSION,
        "ok": not failures,
        "failures": failures,
        "numbers": numbers,
        "attribution": attribution,
        "entities": entities,
        "claims": claims,
        "missing_data": missing,
        "rule": ("failing any gate discards the WHOLE answer. A partially corrected "
                 "response is a sentence nobody wrote and nobody checked."),
    }
