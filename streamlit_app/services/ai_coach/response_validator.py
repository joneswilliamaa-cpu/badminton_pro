"""
Rewrite fidelity: did the language layer change anything it was not allowed to?

A REWRITE IS EASIER TO CHECK THAN A COMPOSITION
    The model is given finished sentences and asked to join them readably. So the check
    is not "is this true?" but "is this the same content?" - every number in the rewrite
    must be one of the numbers in the facts, and nothing may be added that carries a
    claim.

WHAT A REWRITE MAY NOT DO
    add a number, drop a number, change a unit, name a player the facts did not name,
    or introduce an evaluative word. Each is checked separately, because each has a
    different failure mode and a merged verdict would hide which one occurred.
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

from streamlit_app.services.ai_coach import recommendation_guard as GUARD    # noqa: E402

VALIDATOR_VERSION = "response_validator/1"

_NUMERAL = re.compile(r"-?\d+(?:,\d{3})*(?:\.\d+)?")
_IDENTIFIER_BEFORE = re.compile(r"(?:track|player)[\s_#]*$", re.I)
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


def _numerals(text: str) -> List[str]:
    return [m.group(0) for m in _NUMERAL.finditer(str(text or ""))]


def _identifier_numerals(text: str) -> List[str]:
    """Numerals that name a track rather than measure anything."""
    body = str(text or "")
    out = []
    for match in _NUMERAL.finditer(body):
        before = body[max(0, match.start() - 12):match.start()]
        if _IDENTIFIER_BEFORE.search(before) and match.group(0).isdigit():
            out.append(match.group(0))
    return out


def check_no_added_numbers(rewrite: str, facts_values: Sequence[str]) -> Dict[str, Any]:
    """Every numeral in the rewrite must come from the facts."""
    allowed = set()
    for value in facts_values or []:
        allowed.update(_numerals(value))
    identifiers = set(_identifier_numerals(rewrite))
    added = [n for n in _numerals(rewrite)
             if n not in allowed and n not in identifiers]
    return {"ok": not added, "added": added, "allowed": sorted(allowed)}


def check_no_dropped_numbers(rewrite: str,
                             facts_values: Sequence[str]) -> Dict[str, Any]:
    """
    Every measured value in the facts must survive the rewrite.

    A rewrite that quietly drops a number is not false, but it is not the answer the
    facts supported either - and the omission is invisible beside a fluent sentence.
    """
    present = set(_numerals(rewrite))
    missing = []
    for value in facts_values or []:
        for numeral in _numerals(value):
            if numeral not in present:
                missing.append(numeral)
    return {"ok": not missing, "dropped": sorted(set(missing))}


# Spellings of the same unit. Expanding "m" to "metres" is exactly what a rewrite is
# for, and rejecting it would refuse the improvement the language layer exists to make.
# What must NOT change is the QUANTITY: metres and metres-per-second are different units
# and are never interchangeable here.
UNIT_EQUIVALENTS = {
    "m": ("m", "meter", "meters", "metre", "metres"),
    "m/s": ("m/s", "meters per second", "metres per second", "meter per second",
            "metre per second", "m per s"),
    "s": ("s", "sec", "secs", "second", "seconds"),
    "%": ("%", "percent", "per cent"),
    "frames": ("frames", "frame"),
}


def _accepted_spellings(unit: str) -> Sequence[str]:
    key = str(unit or "").strip().lower()
    for canonical, spellings in UNIT_EQUIVALENTS.items():
        if key == canonical or key in spellings:
            # Longest first, so "m/s" is tested before the "m" that is a prefix of it.
            return sorted(spellings, key=len, reverse=True)
    return (key,) if key else ()


def _unit_at(tail: str, spelling: str) -> bool:
    """Whether `tail` begins with exactly this unit, not merely with its prefix."""
    if not tail.startswith(spelling):
        return False
    rest = tail[len(spelling):]
    if not rest:
        return True
    # "/" continues a compound unit (m -> m/s), and a letter continues a word.
    return not (rest[0].isalnum() or rest[0] == "/")


def check_units_preserved(rewrite: str,
                          facts_values: Sequence[str]) -> Dict[str, Any]:
    """
    A number must keep the QUANTITY it arrived with, though not the abbreviation.

    "2.48 m/s" rewritten as "2.48 metres per second" is the same measurement said more
    readably. "2.48 metres" is a different quantity, and that is what this catches.
    """
    body = str(rewrite or "").lower()
    problems = []
    for value in facts_values or []:
        numerals = _numerals(value)
        if not numerals:
            continue
        unit = value.replace(numerals[0], "", 1).strip()
        spellings = _accepted_spellings(unit)
        if not spellings:
            continue
        found_ok = False
        seen_tail = ""
        for match in re.finditer(re.escape(numerals[0].lower()), body):
            tail = body[match.end():match.end() + 24].lstrip()
            seen_tail = seen_tail or tail[:20]
            # A boundary after the unit is required: "m" is a prefix of "m/s", so a
            # distance rewritten as a speed would otherwise match its own unit and pass.
            if any(_unit_at(tail, s) for s in spellings):
                found_ok = True
                break
        if not found_ok and numerals[0].lower() in body:
            problems.append({"value": value, "expected_unit": unit,
                             "accepted": list(spellings),
                             "found_after": seen_tail[:20]})
    return {"ok": not problems, "problems": problems}


def check_no_new_entities(rewrite: str, labels: Sequence[str]) -> Dict[str, Any]:
    """No player named that the facts did not name."""
    permitted_tracks = set()
    for label in labels or []:
        permitted_tracks.update(re.findall(r"\d+", str(label)))
    invented = [m.group(0) for m in re.finditer(r"\btrack[\s_]*(\d{1,3})\b",
                                                str(rewrite or ""), re.I)
                if m.group(1) not in permitted_tracks]
    return {"ok": not invented, "invented": invented}


def validate_rewrite(rewrite: str, insights: Dict[str, Any],
                     labels: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """Every fidelity check plus the claim guard, with one verdict."""
    values = insights.get("values") or []
    added = check_no_added_numbers(rewrite, values)
    dropped = check_no_dropped_numbers(rewrite, values)
    units = check_units_preserved(rewrite, values)
    entities = check_no_new_entities(rewrite, labels or [])
    claims = GUARD.check(rewrite)

    failures = []
    if not str(rewrite or "").strip():
        failures.append("EMPTY_REWRITE")
    if not added["ok"]:
        failures.append("ADDED_NUMBER")
    if not dropped["ok"]:
        failures.append("DROPPED_NUMBER")
    if not units["ok"]:
        failures.append("UNIT_CHANGED")
    if not entities["ok"]:
        failures.append("INVENTED_ENTITY")
    if not claims["ok"]:
        failures.append("PROHIBITED_CLAIM")

    return {
        "validator_version": VALIDATOR_VERSION,
        "ok": not failures,
        "failures": failures,
        "added_numbers": added,
        "dropped_numbers": dropped,
        "units": units,
        "entities": entities,
        "claims": claims,
        "rule": ("a rewrite may reorder and reword. It may not add a number, drop one, "
                 "change a unit, name a new player, or introduce a judgement."),
    }


def split_sentences(text: str) -> List[str]:
    return [s.strip() for s in _SENTENCE_SPLIT.split(str(text or "")) if s.strip()]
