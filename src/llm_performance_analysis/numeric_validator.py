"""
Numeric validation: never trust the model to reproduce a number.

THE POLICY, DECLARED RATHER THAN TUNED
    A number N written in a claim is accepted if some cited evidence value V satisfies

        N == round(V, d)   for d = the number of decimal places written in N

    That is: the model may round, and only round, to a precision it actually wrote. 4.2137
    may be written as 4.21, 4.2 or 4; it may not be written as 4.3, because 4.3 is not
    round(4.2137, 1). Percentages are handled by also comparing N against V * 100 when the
    claim writes a percent sign or the evidence unit is a fraction.

    `numeric_relative_tolerance` ships at 0.0. It exists so a future authority can widen the
    policy deliberately; nothing here widens it to make a result pass, and the tests assert
    the strict behaviour at the shipped value.

WHY ROUNDING IS ALLOWED AT ALL
    Because a summary that says "4.2137 metres per second" is worse writing and no more
    true. The rule permits losing precision and forbids inventing it, which is the only
    asymmetry that matters.
"""
from __future__ import annotations

import math
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .schema import MEASURED, VALUE_BEARING_STATUSES

# A number as a reader sees it, with its written precision preserved.
_NUM = re.compile(r"(?<![\w.])([-+]?\d+(?:\.\d+)?)\s*(%?)")


def _decimals(text: str) -> int:
    return len(text.split(".")[1]) if "." in text else 0


def extract_written_numbers(text: str) -> List[Dict[str, Any]]:
    """Every figure in a claim, with the precision the model chose to write."""
    out = []
    for m in _NUM.finditer(text or ""):
        raw, pct = m.group(1), m.group(2)
        try:
            val = float(raw)
        except ValueError:                                              # pragma: no cover
            continue
        out.append({"written": raw, "value": val, "decimals": _decimals(raw),
                    "is_percent": pct == "%", "span": m.span()})
    return out


def _candidates(evidence_value: float, unit: str) -> List[Tuple[float, str]]:
    """
    The forms a single evidence value may legitimately take in prose.

    A fraction may be written as a percentage, and a percentage as a fraction. Nothing else
    is generated: unit conversion (pixels to metres, say) is NOT permitted here, because the
    two are different measurements in this pipeline and converting one into the other is
    exactly the substitution the analytics layers refuse.
    """
    out = [(evidence_value, "AS_WRITTEN")]
    if unit in ("fraction",):
        out.append((evidence_value * 100.0, "AS_PERCENT"))
    if unit in ("percent",):
        out.append((evidence_value / 100.0, "AS_FRACTION"))
    return out


def number_matches(written: Dict[str, Any], evidence_value: float, unit: str,
                   relative_tolerance: float = 0.0,
                   max_decimals: int = 6) -> Optional[str]:
    """
    Does one written figure match one evidence value? Returns the matched form, or None.

    The comparison is on the ROUNDED evidence value at the written precision, which is what
    makes "4.2" acceptable for 4.2137 and "4.3" not.
    """
    if not isinstance(evidence_value, (int, float)) or isinstance(evidence_value, bool):
        return None
    if not math.isfinite(float(evidence_value)):
        return None
    d = min(int(written["decimals"]), int(max_decimals))
    for cand, form in _candidates(float(evidence_value), unit):
        if written["is_percent"] and form == "AS_WRITTEN" and unit == "fraction":
            continue
        if round(cand, d) == round(float(written["value"]), d):
            return form
        if relative_tolerance > 0 and cand != 0:
            if abs(cand - written["value"]) / abs(cand) <= relative_tolerance:
                return f"{form}_WITHIN_TOLERANCE"
    return None


def validate_claim_numbers(claim: Dict[str, Any], evidence_by_id: Dict[str, dict],
                           relative_tolerance: float = 0.0,
                           max_decimals: int = 6) -> Dict[str, Any]:
    """
    Every figure in one claim must be reproducible from the evidence that claim cites.

    CITED evidence only. A number that happens to appear somewhere else in the bundle does
    not license writing it here: the citation is the model's statement about where the
    number came from, and validating against the whole bundle would make that statement
    unfalsifiable.
    """
    written = extract_written_numbers(claim.get("text", ""))
    cited = [evidence_by_id[i] for i in claim.get("evidence_ids", [])
             if i in evidence_by_id]
    usable = [c for c in cited if c.get("status") in VALUE_BEARING_STATUSES
              and isinstance(c.get("value"), (int, float))
              and not isinstance(c.get("value"), bool)]
    results = []
    for w in written:
        match = None
        for cell in usable:
            form = number_matches(w, cell["value"], cell.get("unit") or "none",
                                  relative_tolerance, max_decimals)
            if form:
                match = {"evidence_id": cell["evidence_id"], "form": form,
                         "evidence_value": cell["value"], "unit": cell.get("unit")}
                break
        results.append({"written": w["written"], "value": w["value"],
                        "is_percent": w["is_percent"], "matched": match})
    unmatched = [r for r in results if r["matched"] is None]
    return {"claim_id": claim.get("claim_id"), "numbers": results,
            "unmatched": unmatched, "ok": not unmatched,
            "cited_value_bearing_cells": [c["evidence_id"] for c in usable]}


def validate_response_numbers(claims: Sequence[Dict[str, Any]],
                              evidence_by_id: Dict[str, dict],
                              relative_tolerance: float = 0.0,
                              max_decimals: int = 6) -> Dict[str, Any]:
    per = [validate_claim_numbers(c, evidence_by_id, relative_tolerance, max_decimals)
           for c in claims]
    bad = [p for p in per if not p["ok"]]
    return {"per_claim": per, "failed_claims": [p["claim_id"] for p in bad],
            "ok": not bad,
            "policy": {"rule": "a written figure must equal the cited evidence value "
                               "rounded to the precision the figure was written at",
                       "relative_tolerance": relative_tolerance,
                       "max_decimals": max_decimals,
                       "provenance": "DECLARED_NOT_TUNED"}}
