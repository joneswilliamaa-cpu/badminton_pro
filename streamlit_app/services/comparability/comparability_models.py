"""
The comparability vocabulary.

COMPARABLE IS NOT TRUE, AND NOT BETTER.
    It says only that two measurements were taken under conditions similar enough that
    setting them side by side is not misleading. It says nothing about whether either is
    correct, and nothing whatever about the two players.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

COMPARABLE = "COMPARABLE"
LIMITED_COMPARABILITY = "LIMITED_COMPARABILITY"
NOT_COMPARABLE = "NOT_COMPARABLE"
POLICY_NOT_LOCKED = "POLICY_NOT_LOCKED"

STATUSES = (COMPARABLE, LIMITED_COMPARABILITY, NOT_COMPARABLE, POLICY_NOT_LOCKED)

DISPLAY: Dict[str, Dict[str, str]] = {
    COMPARABLE: {"glyph": "🟢", "colour": "#1a7f37", "label": "COMPARABLE",
                 "meaning": "These measurements can be compared."},
    LIMITED_COMPARABILITY: {
        "glyph": "🟡", "colour": "#9a6700", "label": "LIMITED COMPARABILITY",
        "meaning": ("Both values are measured, but the comparison has limitations.")},
    NOT_COMPARABLE: {"glyph": "🔴", "colour": "#cf222e", "label": "NOT COMPARABLE",
                     "meaning": "These measurements cannot be compared."},
    POLICY_NOT_LOCKED: {
        "glyph": "⚪", "colour": "#57606a", "label": "DIAGNOSTIC ONLY",
        "meaning": ("Differences were computed, but no approved policy exists to decide "
                    "whether they are large enough to matter.")},
}


def display(status: Optional[str]) -> Dict[str, str]:
    return DISPLAY.get(str(status or POLICY_NOT_LOCKED).upper(),
                       DISPLAY[POLICY_NOT_LOCKED])
