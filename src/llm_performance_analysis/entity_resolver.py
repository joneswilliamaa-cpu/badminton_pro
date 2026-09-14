"""
Player entity resolution, re-exported from the deterministic parser.

Kept as a named module because the resolution ORDER is a contract: exact, normalized exact,
registered alias, unique partial - and then refusal. A language model never chooses between
two candidate players.
"""
from __future__ import annotations

from .question_parser import (PlayerRegistry, RESOLUTION_ALIAS,      # noqa: F401
                              RESOLUTION_AMBIGUOUS, RESOLUTION_EXACT,
                              RESOLUTION_NONE, RESOLUTION_NORMALIZED, RESOLUTION_ORDER,
                              RESOLUTION_PARTIAL, extract_player_mentions,
                              resolve_entities)

__all__ = ["PlayerRegistry", "resolve_entities", "extract_player_mentions",
           "RESOLUTION_ORDER", "RESOLUTION_AMBIGUOUS"]
