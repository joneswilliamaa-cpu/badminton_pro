"""
Refusal construction, in one place so every refusal has the same shape.

A REFUSAL IS AN ANSWER, NOT AN ERROR. It names what was asked, why the evidence cannot
support it, and - where possible - what the evidence COULD support instead. A bare "cannot
answer" teaches a user nothing and invites them to rephrase until something slips through.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from .schema import (REFUSAL_STATUSES, STATUS_AMBIGUOUS_PLAYER,
                     STATUS_ANALYSIS_UNAVAILABLE, STATUS_DATA_UNAVAILABLE,
                     STATUS_PROMPT_INJECTION, STATUS_UNSUPPORTED_COMPARISON,
                     make_response, validate_response)

# What the layer CAN answer, offered alongside a refusal so the user has somewhere to go.
SUPPORTED_QUESTION_EXAMPLES = (
    "how long was this player tracked, and how continuous was the track",
    "how far did the tracker anchor move, in pixels",
    "how far did it move in court metres, where a homography validated",
    "which of two players had the higher measured median movement speed",
    "what metrics are available for this video, and what is missing",
)


def refusal(status: str, intent: str, request_id: str, why: str,
            provenance: Optional[Dict[str, Any]] = None,
            unavailable: Sequence[str] = (),
            diagnostics: Optional[Dict[str, Any]] = None,
            failure: Optional[str] = None,
            offer_alternatives: bool = True) -> Dict[str, Any]:
    if status not in REFUSAL_STATUSES:
        raise ValueError(f"{status!r} is not a refusal status")
    limitations = [why]
    if offer_alternatives:
        limitations.append("questions this analysis can answer: "
                           + "; ".join(SUPPORTED_QUESTION_EXAMPLES))
    rec = make_response(status=status, intent=intent, request_id=request_id,
                        summary=why, unavailable_metrics=list(unavailable),
                        limitations=limitations, failure=failure,
                        provenance=dict(provenance or {}),
                        diagnostics=dict(diagnostics or {}))
    return validate_response(rec)


__all__ = ["refusal", "SUPPORTED_QUESTION_EXAMPLES"]
