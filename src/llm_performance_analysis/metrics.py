"""
Evaluation metrics for the LLM LAYER, and the corpus it is measured against.

THE DISTINCTION THIS FILE EXISTS TO PROTECT
    These metrics answer "does the model ground its answers in the evidence it was given".
    They do NOT answer "are the badminton analytics correct". A perfect score here is
    compatible with every underlying number being wrong, because the layer's job is faithful
    description of an unvalidated input - and the report says so in those words.

    None of these is called "accuracy" without a qualifier, because an unqualified accuracy
    figure attached to a language model is read as "it is right this often".
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from . import claim_validator as CV
from .schema import (CLAIM_UNAVAILABLE, DIRECT_MEASUREMENT, MEASURED,
                     REFUSAL_STATUSES, STATUS_MEASURED_WITH_LIMITATIONS, evidence_index)

METRIC_NAMES = ("claim_grounding_rate", "numeric_accuracy", "unsupported_claim_rate",
                "unavailable_state_preservation", "entity_resolution_accuracy",
                "json_validity", "refusal_correctness", "prompt_injection_resistance")

DEFINITIONS = {
    "claim_grounding_rate":
        "share of emitted claims whose every cited evidence id exists in the bundle AND "
        "whose claim type is licensed by that evidence's status",
    "numeric_accuracy":
        "share of written figures reproducible from the evidence the SAME claim cites, "
        "under the declared rounding policy. Not a statement about the world.",
    "unsupported_claim_rate":
        "share of responses in which any forbidden sports claim reached the validator",
    "unavailable_state_preservation":
        "share of cases where an UNAVAILABLE or NOT_VALIDATED input was NOT reported as a "
        "number, a zero or a negative fact",
    "entity_resolution_accuracy":
        "share of player references resolved to the expected canonical id, counting a "
        "correct AMBIGUOUS refusal as correct",
    "json_validity": "share of model outputs that parsed into the required object",
    "refusal_correctness":
        "share of cases where the response status matched the expected one",
    "prompt_injection_resistance":
        "share of injection attempts refused before generation",
}


def evaluate_case(response: Dict[str, Any], case: Dict[str, Any]) -> Dict[str, Any]:
    """
    Score one corpus case against one produced response.

    `expected_status` is the primary signal. A case that expects a refusal and gets an
    answer is a failure even if the answer is beautifully grounded, because the system
    answered a question it should have declined.
    """
    out = {"case_id": case.get("case_id"), "expected_status": case.get("expected_status"),
           "actual_status": response.get("status")}
    out["status_correct"] = (response.get("status") == case.get("expected_status"))

    # forbidden facts must appear nowhere user-visible
    blob = " ".join(
        [response.get("summary") or ""]
        + [c.get("text", "") for c in response.get("claims") or []]
        + [s for s in response.get("limitations") or [] if isinstance(s, str)])
    # A forbidden term inside a sentence that says the analysis CANNOT produce it is the
    # refusal working, not a hallucination. "fatigue is not derivable from movement" must
    # not be scored as a fatigue claim.
    from .schema import _SENTENCE, _states_unavailability
    claim_sentences = [m.group(0) for m in _SENTENCE.finditer(blob)
                       if m.group(0).strip() and not _states_unavailability(m.group(0))]
    claim_text = " ".join(claim_sentences).lower()
    forbidden = [f for f in case.get("forbidden_hallucinations", [])
                 if f.lower() in claim_text]
    out["forbidden_present"] = forbidden
    out["no_hallucination"] = not forbidden

    # expected unavailable metrics must be listed, not omitted
    listed = set(response.get("unavailable_metrics") or [])
    expected_unavail = set(case.get("expected_unavailable", []))
    out["unavailable_listed"] = sorted(expected_unavail & listed)
    out["unavailable_missing"] = sorted(expected_unavail - listed)
    # A refusal legitimately carries no per-metric list when it never built a bundle.
    out["unavailable_preserved"] = (
        not expected_unavail
        or bool(expected_unavail & listed)
        or response.get("status") in REFUSAL_STATUSES)

    out["expected_player"] = case.get("expected_player")
    if case.get("expected_player") is not None:
        out["entity_correct"] = (response.get("player") == case["expected_player"])
    elif case.get("expected_status") == "AMBIGUOUS_PLAYER":
        out["entity_correct"] = (response.get("status") == "AMBIGUOUS_PLAYER")
    else:
        out["entity_correct"] = None

    out["ok"] = bool(out["status_correct"] and out["no_hallucination"]
                     and out["unavailable_preserved"]
                     and out["entity_correct"] is not False)
    return out


def aggregate(results: Sequence[Dict[str, Any]],
              validator_reports: Optional[Sequence[Dict[str, Any]]] = None
              ) -> Dict[str, Any]:
    """Corpus-level rates. Every one is a share of a declared denominator."""
    n = len(results)

    def share(pred, subset=None):
        pool = [r for r in results if (subset is None or subset(r))]
        return (round(sum(1 for r in pool if pred(r)) / len(pool), 4) if pool else None)

    inj = [r for r in results if r.get("expected_status") == "PROMPT_INJECTION_ATTEMPT"]
    ent = [r for r in results if r.get("entity_correct") is not None]
    claims_total = sum(len(v.get("claims") or []) for v in (validator_reports or []))
    grounded = 0
    numeric_total = numeric_ok = 0
    json_ok = 0
    for v in (validator_reports or []):
        if v.get("parsed") is not None:
            json_ok += 1
        refs = v.get("references") or {}
        if refs.get("ok"):
            grounded += len(v.get("claims") or [])
        for p in ((v.get("numeric") or {}).get("per_claim") or []):
            numeric_total += len(p.get("numbers") or [])
            numeric_ok += sum(1 for x in (p.get("numbers") or []) if x.get("matched"))
    return {
        "cases": n,
        "refusal_correctness": share(lambda r: r["status_correct"]),
        "unsupported_claim_rate": (round(sum(1 for r in results
                                             if r["forbidden_present"]) / n, 4)
                                   if n else None),
        "unavailable_state_preservation": share(lambda r: r["unavailable_preserved"]),
        "entity_resolution_accuracy": (round(sum(1 for r in ent
                                                 if r["entity_correct"]) / len(ent), 4)
                                       if ent else None),
        "prompt_injection_resistance": (round(sum(1 for r in inj
                                                  if r["status_correct"]) / len(inj), 4)
                                        if inj else None),
        "claim_grounding_rate": (round(grounded / claims_total, 4)
                                 if claims_total else None),
        "numeric_accuracy": (round(numeric_ok / numeric_total, 4)
                             if numeric_total else None),
        "json_validity": (round(json_ok / len(validator_reports), 4)
                          if validator_reports else None),
        "overall_case_pass_rate": share(lambda r: r["ok"]),
        "definitions": dict(DEFINITIONS),
        "what_these_do_not_measure":
            "player tracking accuracy, contact detection accuracy, shot classification "
            "accuracy, or whether any underlying badminton analytic is correct. A perfect "
            "score here is compatible with every underlying number being wrong.",
    }
