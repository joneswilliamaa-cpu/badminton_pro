"""
Jersey number evidence rules.

A NUMBER IS THE EASIEST THING HERE TO GET CONFIDENTLY WRONG
    OCR on a small, moving, motion-blurred crop produces a specific, plausible integer.
    It looks like a fact. So a number is accepted only when several independent
    observations agree, and one frame is never enough however confident it was - a single
    high-confidence misread is exactly what this rule exists to reject.

BADMINTON PLAYERS USUALLY HAVE NO NUMBER
    Absence is the normal case, not a failure. "No jersey number is available for this
    track" is the expected answer, and it must never be rendered as 0 - a zero would be
    a number, and reading it as one would attach a shirt that does not exist.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

MEASURED = "MEASURED"
AMBIGUOUS = "AMBIGUOUS"
CONFLICTED = "CONFLICTED"
UNAVAILABLE = "UNAVAILABLE"
NOT_APPLICABLE = "NOT_APPLICABLE"

JERSEY_STATUSES = (MEASURED, AMBIGUOUS, CONFLICTED, UNAVAILABLE, NOT_APPLICABLE)

# Evidence rules. Declared here rather than buried in the resolver so they can be read,
# argued with, and changed by someone who owns the decision.
MIN_OBSERVATIONS = 3          # one frame is never enough, however confident
MIN_AGREEMENT = 0.75          # share of readings that must agree on one value
MIN_CONFIDENCE = 0.5          # per-reading OCR confidence floor

EVIDENCE_RULE = (f"a jersey number is reported only when at least {MIN_OBSERVATIONS} "
                 f"independent observations pass a confidence floor of {MIN_CONFIDENCE} "
                 f"and at least {int(MIN_AGREEMENT * 100)}% of them agree on one value. "
                 f"A single frame is never sufficient.")

NO_NUMBER_MESSAGE = "No jersey number is available for this track."
NOT_ZERO = ("An absent jersey number is not the number 0. Badminton players commonly "
            "wear no number at all, so absence is the expected case.")


def resolve_observations(observations: Optional[Sequence[Dict[str, Any]]]
                         ) -> Dict[str, Any]:
    """
    Several OCR readings to one number, or a refusal that names the disagreement.

    Returns the tally as well as the verdict, so a reader can see WHY a number was
    refused rather than being told only that it was.
    """
    readings = list(observations or [])
    usable = [o for o in readings
              if o.get("value") is not None
              and (o.get("confidence") is None
                   or float(o["confidence"]) >= MIN_CONFIDENCE)]
    rejected_low = len(readings) - len(usable)

    if not readings:
        return {"status": UNAVAILABLE, "value": None, "observations": 0,
                "tally": {}, "rule": EVIDENCE_RULE,
                "explanation": NO_NUMBER_MESSAGE, "not_zero": NOT_ZERO}

    if len(usable) < MIN_OBSERVATIONS:
        return {"status": UNAVAILABLE, "value": None,
                "observations": len(usable), "rejected_low_confidence": rejected_low,
                "tally": _tally(usable), "rule": EVIDENCE_RULE,
                "explanation": (f"only {len(usable)} usable observation(s); at least "
                                f"{MIN_OBSERVATIONS} are required. A single frame is "
                                f"never sufficient."),
                "not_zero": NOT_ZERO}

    tally = _tally(usable)
    top_value, top_count = max(tally.items(), key=lambda kv: (kv[1], -int(kv[0])))
    agreement = top_count / float(len(usable))

    if len(tally) == 1:
        return {"status": MEASURED, "value": int(top_value), "observations": len(usable),
                "agreement": 1.0, "tally": tally, "rule": EVIDENCE_RULE,
                "rejected_low_confidence": rejected_low}

    if agreement >= MIN_AGREEMENT:
        return {"status": MEASURED, "value": int(top_value),
                "observations": len(usable), "agreement": round(agreement, 4),
                "tally": tally, "rule": EVIDENCE_RULE,
                "rejected_low_confidence": rejected_low,
                "note": (f"{len(tally)} distinct values were read; "
                         f"{int(agreement * 100)}% agreed on {top_value}.")}

    return {"status": CONFLICTED, "value": None, "observations": len(usable),
            "agreement": round(agreement, 4), "tally": tally, "rule": EVIDENCE_RULE,
            "rejected_low_confidence": rejected_low,
            "explanation": (f"the observations disagree ({_describe(tally)}), and no "
                            f"declared rule resolves the disagreement, so no number is "
                            f"reported."),
            "not_zero": NOT_ZERO}


def _tally(observations: Sequence[Dict[str, Any]]) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for o in observations:
        key = str(o.get("value"))
        out[key] = out.get(key, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: (-kv[1], kv[0])))


def _describe(tally: Dict[str, int]) -> str:
    return ", ".join(f"{v} x{c}" for v, c in tally.items())
