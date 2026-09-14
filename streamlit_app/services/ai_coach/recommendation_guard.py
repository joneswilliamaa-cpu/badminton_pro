"""
Claims the coach may never make, however the sentence is phrased.

A GUARD IS NOT A SUBSTITUTE FOR NOT HAVING THE EVIDENCE
    This list catches the phrasings someone thought of. It runs because the model is
    fluent and persuasive, not because it is the reason the claims are wrong - they are
    wrong because nothing here measures skill, fitness, technique or tactics, and no
    rewording changes that.

WHY ADVERBS AND PASSIVES ARE COVERED
    `excellent` did not match "excellently" and `points won` did not match "points were
    won" earlier in this project. An unsupported claim must not survive by being written
    differently, so the patterns cover the endings and the intervening words.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Sequence

# Each entry: pattern, and the reason the claim cannot be made.
PROHIBITED: Sequence[Any] = (
    (r"\b(?:better|worse|best|worst)\b(?!\s+(?:understanding|understood))",
     "ranking players needs a validated measure of playing ability, and none exists"),
    (r"\bmore skil|\bless skil|\bskil(?:led|ful|lful)\b|\btalent",
     "skill is not a quantity this pipeline measures"),
    (r"\b(?:excellent|outstanding|impressive|remarkable|poor|weak|great|superb)"
     r"(?:ly)?\b",
     "these are judgements of quality, not descriptions of a measurement"),
    (r"\b(?:stronger|weaker|strongest|weakest|fitter|fittest)\b|"
     r"\bstrong(?:er)? player\b",
     "strength and fitness are not measured here"),
    (r"\bfatigue|\btired\b|\bstamina\b|\bunfit\b|\bfitness\b",
     "fatigue and fitness are not observed"),
    (r"\btactic|\bstrateg|\baggressiv|\bpositioning strategy\b",
     "tactics are not observed; the pipeline measures movement, not intent"),
    (r"\btechnique\b|\bform\b(?!\s+of)|\bfootwork quality\b",
     "technique is not extracted from any measurement here"),
    (r"\bperform(?:ed|ing|s)? (?:better|worse|well|poorly|badly|strongly)\b",
     "a judgement of performance needs a validated criterion"),
    (r"\bshould have won\b|\bwould have won\b|\bdeserved\b",
     "this pipeline observes no match outcome"),
    (r"\b(?:more|less) efficient\b|\befficien(?:t|cy)\b",
     "efficiency is not a measured quantity here"),
    (r"\bpreferred\b|\blikes to\b|\btends to\b|\busually\b|\bhabitually\b",
     "a habit is a claim about a period nobody measured"),
    (r"\bev_[0-9a-f]{6,}\b|\bpia_[0-9a-f]{6,}\b",
     "an evidence identifier is an internal, not part of an answer"),
    (r"\bvalidated\b(?!\s*(?:=|:|\s+means))",
     "nothing here is validated, so the word must not appear as a claim"),
)
_COMPILED = tuple((re.compile(p, re.I), why) for p, why in PROHIBITED)


# Sentences whose whole purpose is to DENY a claim. They necessarily contain the words
# they deny - "does not establish skill, fitness, tactics" names all three - so scanning
# them for those words flags the disclaimer as the claim.
#
# This is not a loophole. These are fixed strings the system emits itself; a model that
# reproduces one faithfully is doing exactly what the rewrite prompt asked, and rejecting
# it would refuse the most careful possible answer.
DENIAL_SENTENCES = (
    "should not be interpreted as an assessment of playing skill, fitness, tactics or "
    "overall ability",
    "do not establish player skill, fitness, tactics, or overall playing ability",
    "does not establish player skill, fitness, tactics, or overall playing ability",
    "do not establish overall playing ability",
    "does not establish overall playing ability",
    "do not determine player skill or overall playing ability",
    "cannot determine which player is better overall",
    "does not contain a validated criterion for overall playing ability",
    "do not contain a validated measure of overall playing ability",
    "not establish which player is more skilled or performed better overall",
    "it does not determine which player is more skilled or better overall",
    "reliability of the measurement, not the player",
    "measurement availability, not player performance",
)


def _strip_denials(text: str) -> str:
    """Remove the fixed denial sentences before scanning for claims."""
    body = " ".join(str(text or "").split())
    lowered = body.lower()
    for sentence in DENIAL_SENTENCES:
        at = lowered.find(sentence)
        while at >= 0:
            body = body[:at] + " " * len(sentence) + body[at + len(sentence):]
            lowered = body.lower()
            at = lowered.find(sentence)
    return body


def hits(text: str) -> List[Dict[str, str]]:
    """
    Every prohibited claim in a candidate answer, with the reason it is refused.

    Fixed denial sentences are removed first, so the system's own disclaimer is not read
    as the claim it disclaims.
    """
    body = _strip_denials(text)
    out: List[Dict[str, str]] = []
    for pattern, why in _COMPILED:
        match = pattern.search(body)
        if match:
            out.append({"matched": match.group(0), "why": why})
    return out


def check(text: str) -> Dict[str, Any]:
    found = hits(text)
    return {"ok": not found, "violations": found,
            "rule": ("the coach may describe measurements. It may not judge skill, "
                     "fitness, technique, tactics or outcome, because nothing in this "
                     "pipeline measures them.")}
