"""
Intent classification, re-exported from the deterministic parser.

The rules live in `question_parser` because intent, entity extraction and normalisation read
the same normalised string and must not drift apart. This module is the named entry point
the contract refers to.
"""
from __future__ import annotations

from .question_parser import classify_intent, _INTENT_RULES, _UNSUPPORTED_TOPICS  # noqa: F401
from .schema import INTENTS, INTENT_UNSUPPORTED                                   # noqa: F401

__all__ = ["classify_intent", "INTENTS", "INTENT_UNSUPPORTED"]
