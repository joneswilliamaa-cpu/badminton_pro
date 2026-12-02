"""
What the coach can answer, stated once.

The families live in `config/coach_capability_registry.json`: the question family, the mode
that answers it, the analysis records it needs, the conditions under which it is available,
how the answer is calculated, its units, what evidence it must carry, and what the coach says
when it cannot answer. This module loads that file and exposes it; it defines no family.

`status` is the earlier three-value field (SUPPORTED, PARTIAL, UNSUPPORTED). `state` is the
finer one: SUPPORTED, SUPPORTED_WITH_LIMITATIONS, EXPERIMENTAL, UNAVAILABLE_DATA,
NOT_IMPLEMENTED.

`classify()` is what the coach entry points call. It is `coaching_modes.classify` plus one
rule: a question that no mode rule matched, and that belongs to a family the coach cannot
answer, gets that family's stated response instead of a list of unrelated measurements.
It adds no capability: nothing is answered that a deterministic fact builder does not already
answer from stored records.
"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List, Optional

from streamlit_app.services.ai_coach import coaching_modes as MODES

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
REGISTRY_PATH = os.path.join(ROOT, "config", "coach_capability_registry.json")

SUPPORTED, PARTIAL, UNSUPPORTED = "SUPPORTED", "PARTIAL", "UNSUPPORTED"
SUPPORTED_WITH_LIMITATIONS, EXPERIMENTAL = "SUPPORTED_WITH_LIMITATIONS", "EXPERIMENTAL"
UNAVAILABLE_DATA, NOT_IMPLEMENTED = "UNAVAILABLE_DATA", "NOT_IMPLEMENTED"
STATES = (SUPPORTED, SUPPORTED_WITH_LIMITATIONS, EXPERIMENTAL, UNAVAILABLE_DATA,
          NOT_IMPLEMENTED)
ANSWERED_STATES = (SUPPORTED, SUPPORTED_WITH_LIMITATIONS, EXPERIMENTAL)


def _load() -> Dict[str, Any]:
    with open(REGISTRY_PATH, encoding="utf-8") as handle:
        document = json.load(handle)
    for entry in document["families"]:
        # the JSON names a mode; the code compares against the mode constants
        name = entry.get("mode")
        entry["mode_name"] = name
        entry["mode"] = getattr(MODES, name) if name else None
        entry["_patterns"] = [re.compile(p, re.I) for p in entry.get("patterns") or []]
    return document


DOCUMENT: Dict[str, Any] = _load()
REGISTRY: List[Dict[str, Any]] = DOCUMENT["families"]
SCHEMA = DOCUMENT["schema"]


def by_family(name: str) -> Dict[str, Any]:
    for entry in REGISTRY:
        if entry["family"] == name:
            return entry
    raise KeyError(name)


def coverage() -> Dict[str, int]:
    counts = {SUPPORTED: 0, PARTIAL: 0, UNSUPPORTED: 0}
    for entry in REGISTRY:
        counts[entry["status"]] += 1
    return counts


def coverage_by_state() -> Dict[str, int]:
    counts = {state: 0 for state in STATES}
    for entry in REGISTRY:
        counts[entry["state"]] += 1
    return counts


def family_without_a_mode(question: str) -> Optional[Dict[str, Any]]:
    """The unanswerable family a question belongs to, when no mode answers that family."""
    text = str(question or "")
    # the narrower family first: "what evidence supports the recommendation" is a question
    # about evidence, although it also contains the word "recommendation"
    ordered = sorted(REGISTRY, key=lambda e: e["family"] != "evidence_for_recommendation")
    for entry in ordered:
        if entry["mode"] is None and any(p.search(text) for p in entry["_patterns"]):
            return entry
    return None


def classify(question: str) -> Dict[str, Any]:
    """`coaching_modes.classify`, then `apply_registry`. For callers with no classification yet."""
    return apply_registry(question, MODES.classify(question))


def apply_registry(question: str, classified: Dict[str, Any]) -> Dict[str, Any]:
    """
    The registry step applied to a `coaching_modes.classify` result.

    A matched mode and a refusal are returned unchanged. Only the stated default ("no mode
    rule matched") is replaced, and only when the question belongs to a family the registry
    says the coach cannot answer. Every coach entry point and the suggestion engine apply this
    same step to the same table, so there is one definition of "unsupported".
    """
    if not classified.get("defaulted"):
        return classified
    entry = family_without_a_mode(question)
    if entry is None:
        return classified
    return {"mode": MODES.REFUSED, "reason": entry["limit"], "reaches_model": False,
            "refusal": entry["fallback_response"],
            "capability": {"family": entry["family"], "state": entry["state"],
                           "resolution": (entry.get("resolution") or {}).get("meaning")}}
