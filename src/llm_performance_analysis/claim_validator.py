"""
Claim extraction, evidence-reference validation and unsupported-claim detection.

THE ORDER OF CHECKS IS THE DESIGN
    1. Is the model's output JSON at all?              -> INVALID_MODEL_JSON
    2. Does every claim cite an evidence id that exists? -> INVALID_EVIDENCE_REFERENCE
    3. Does every claim type match the status it cites?  -> UNSUPPORTED_CLAIM
    4. Does every figure reproduce cited evidence?       -> UNSUPPORTED_NUMERIC_CLAIM
    5. Does any sentence make a forbidden sports claim?  -> UNSUPPORTED_CLAIM

    A failure at any step discards the response. THE INCORRECT CLAIM MUST NOT REACH THE
    USER, and there is no partial rendering: a response with one bad claim among five is not
    shown with four, because the reader has no way to know which one was dropped or why the
    remaining four should now be trusted.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import numeric_validator as NV
from .schema import (CLAIM_TYPES, CLAIM_UNAVAILABLE, DERIVED_FROM_EVIDENCE,
                     DIRECT_MEASUREMENT, INTERPRETATION, MEASURED,
                     NUMERIC_BEARING_CLAIM_TYPES, VALUE_BEARING_STATUSES,
                     evidence_index, forbidden_claim_hits, unsupported_comparison_hits)

# Statuses a claim of each type is allowed to cite. The asymmetry is the point: a
# DIRECT_MEASUREMENT must point at something measured, while an UNAVAILABLE claim must point
# at something that is precisely NOT measured - claiming unavailability of a measured value
# is its own error.
ALLOWED_CITED_STATUS = {
    DIRECT_MEASUREMENT: ("MEASURED",),
    DERIVED_FROM_EVIDENCE: ("MEASURED",),
    INTERPRETATION: ("MEASURED", "MISSING", "UNAVAILABLE", "AMBIGUOUS", "NOT_VALIDATED",
                     "NOT_COMPARABLE", "CONTACT_UNAVAILABLE"),
    CLAIM_UNAVAILABLE: ("MISSING", "UNAVAILABLE", "AMBIGUOUS", "NOT_VALIDATED",
                        "NOT_COMPARABLE", "CONTACT_UNAVAILABLE"),
}

_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def parse_model_json(text: str) -> Tuple[Optional[dict], Optional[str]]:
    """
    Parse the model's reply. Returns `(obj, error)`.

    A fenced block is unwrapped and a leading/trailing prose wrapper is tolerated by taking
    the outermost balanced object - models add "Here is the JSON:" and refusing that would
    be pedantry rather than safety. Anything past that is a parse failure, and a parse
    failure is a refusal, never a repair attempt: guessing what malformed JSON meant is
    exactly the kind of inference this layer exists to prevent.
    """
    if not isinstance(text, str) or not text.strip():
        return None, "empty model output"
    raw = text.strip()
    m = _FENCE.search(raw)
    if m:
        raw = m.group(1).strip()
    start, end = raw.find("{"), raw.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None, "no JSON object found in model output"
    try:
        obj = json.loads(raw[start:end + 1])
    except json.JSONDecodeError as exc:
        return None, f"malformed JSON: {exc.msg} at position {exc.pos}"
    if not isinstance(obj, dict):
        return None, "model output is not a JSON object"
    return obj, None


def extract_claims(obj: Dict[str, Any]) -> Tuple[List[dict], Optional[str]]:
    """Normalise the claims array, assigning stable ids the model does not control."""
    claims = obj.get("claims")
    if claims is None:
        return [], None
    if not isinstance(claims, list):
        return [], "claims must be a list"
    out = []
    for i, c in enumerate(claims):
        if not isinstance(c, dict):
            return [], f"claim {i} is not an object"
        text = c.get("text")
        ctype = c.get("claim_type")
        eids = c.get("evidence_ids", [])
        if not isinstance(text, str) or not text.strip():
            return [], f"claim {i} has no text"
        if ctype not in CLAIM_TYPES:
            return [], f"claim {i} has unknown claim_type {ctype!r}"
        if not isinstance(eids, list) or any(not isinstance(e, str) for e in eids):
            return [], f"claim {i} evidence_ids must be a list of strings"
        out.append({"claim_id": f"c_{i:02d}", "text": text.strip(),
                    "claim_type": ctype, "evidence_ids": list(eids)})
    return out, None


def validate_evidence_references(claims: Sequence[dict],
                                 bundle: Dict[str, Any]) -> Dict[str, Any]:
    """Every cited id must exist, and its status must license the claim type."""
    idx = evidence_index(bundle)
    unknown, mismatched, uncited = [], [], []
    for c in claims:
        if c["claim_type"] in (DIRECT_MEASUREMENT, DERIVED_FROM_EVIDENCE) \
                and not c["evidence_ids"]:
            uncited.append(c["claim_id"])
        for eid in c["evidence_ids"]:
            if eid not in idx:
                unknown.append({"claim_id": c["claim_id"], "evidence_id": eid})
                continue
            allowed = ALLOWED_CITED_STATUS[c["claim_type"]]
            if idx[eid]["status"] not in allowed:
                mismatched.append({"claim_id": c["claim_id"], "evidence_id": eid,
                                   "status": idx[eid]["status"],
                                   "claim_type": c["claim_type"], "allowed": list(allowed)})
    return {"unknown_evidence_ids": unknown, "status_mismatches": mismatched,
            "uncited_factual_claims": uncited,
            "ok": not unknown and not mismatched and not uncited}


def detect_unsupported_claims(obj: Dict[str, Any],
                              claims: Sequence[dict]) -> Dict[str, Any]:
    """
    The second, independent net: sentences that cite correctly and still overclaim.

    Scans every user-visible string, not just claim texts - a forbidden assertion in the
    summary reaches the reader exactly as effectively as one in a claim.
    """
    strings: List[Tuple[str, str]] = [("summary", obj.get("summary") or "")]
    for c in claims:
        strings.append((c["claim_id"], c["text"]))
    for i, lim in enumerate(obj.get("limitations") or []):
        if isinstance(lim, str):
            strings.append((f"limitations[{i}]", lim))
    for i, fq in enumerate(obj.get("follow_up_questions") or []):
        if isinstance(fq, str):
            strings.append((f"follow_up[{i}]", fq))

    forbidden, comparative = [], []
    for where, text in strings:
        hits = forbidden_claim_hits(text)
        if hits:
            forbidden.append({"where": where, "patterns": hits, "text": text[:160]})
        chits = unsupported_comparison_hits(text)
        if chits:
            comparative.append({"where": where, "patterns": chits, "text": text[:160]})
    return {"forbidden_claims": forbidden, "unsupported_comparisons": comparative,
            "ok": not forbidden and not comparative}


def validate_model_output(text: str, bundle: Dict[str, Any],
                          relative_tolerance: float = 0.0,
                          max_decimals: int = 6) -> Dict[str, Any]:
    """
    The whole gate, in order. Returns a verdict the caller turns into a response.

    `ok: False` always names ONE failure, the first that fired, so a refusal can say what
    went wrong rather than presenting a list the reader has to interpret.
    """
    obj, err = parse_model_json(text)
    if err:
        return {"ok": False, "failure": "INVALID_MODEL_JSON", "detail": err,
                "parsed": None, "claims": []}
    claims, cerr = extract_claims(obj)
    if cerr:
        return {"ok": False, "failure": "INVALID_MODEL_JSON", "detail": cerr,
                "parsed": obj, "claims": []}

    refs = validate_evidence_references(claims, bundle)
    if not refs["ok"]:
        if refs["unknown_evidence_ids"]:
            return {"ok": False, "failure": "INVALID_EVIDENCE_REFERENCE",
                    "detail": f"claims cite evidence ids that are not in the bundle: "
                              f"{refs['unknown_evidence_ids']}",
                    "parsed": obj, "claims": claims, "references": refs}
        if refs["status_mismatches"]:
            m = refs["status_mismatches"][0]
            return {"ok": False, "failure": "UNSUPPORTED_CLAIM",
                    "detail": f"claim {m['claim_id']} is a {m['claim_type']} but cites "
                              f"{m['evidence_id']!r}, whose status is {m['status']}",
                    "parsed": obj, "claims": claims, "references": refs}
        return {"ok": False, "failure": "UNSUPPORTED_CLAIM",
                "detail": f"factual claims cite no evidence: "
                          f"{refs['uncited_factual_claims']}",
                "parsed": obj, "claims": claims, "references": refs}

    idx = evidence_index(bundle)
    nums = NV.validate_response_numbers(claims, idx, relative_tolerance, max_decimals)
    if not nums["ok"]:
        first = next(p for p in nums["per_claim"] if not p["ok"])
        return {"ok": False, "failure": "NUMERIC_MISMATCH",
                "detail": f"claim {first['claim_id']} states "
                          f"{[u['written'] for u in first['unmatched']]}, which the cited "
                          f"evidence does not support",
                "parsed": obj, "claims": claims, "references": refs, "numeric": nums}

    unsup = detect_unsupported_claims(obj, claims)
    if not unsup["ok"]:
        where = (unsup["forbidden_claims"] or unsup["unsupported_comparisons"])[0]
        kind = ("a sports claim this pipeline cannot support"
                if unsup["forbidden_claims"] else
                "a quality comparison no validated policy defines")
        # THE DETAIL NAMES THE CATEGORY, NOT THE TEXT OR THE PATTERN. A refusal that quotes
        # the offending sentence back - or the regex that caught it, which contains the same
        # words - puts the rejected claim in front of the reader anyway, which is most of
        # the harm the rejection was for.
        return {"ok": False, "failure": "UNSUPPORTED_CLAIM",
                "detail": f"the generated {where['where']} contained {kind}, so the whole "
                          f"response was discarded",
                "parsed": obj, "claims": claims, "references": refs, "numeric": nums,
                "unsupported": unsup}

    # A numeric figure inside an INTERPRETATION or UNAVAILABLE claim reads as a measurement.
    for c in claims:
        if c["claim_type"] not in NUMERIC_BEARING_CLAIM_TYPES \
                and NV.extract_written_numbers(c["text"]):
            return {"ok": False, "failure": "UNSUPPORTED_CLAIM",
                    "detail": f"claim {c['claim_id']} is {c['claim_type']} but states a "
                              f"figure; an interpretation carrying a number reads as a "
                              f"measurement",
                    "parsed": obj, "claims": claims, "references": refs, "numeric": nums}

    return {"ok": True, "failure": None, "detail": None, "parsed": obj, "claims": claims,
            "references": refs, "numeric": nums, "unsupported": unsup}
