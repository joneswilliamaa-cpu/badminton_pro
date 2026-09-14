"""
The vocabulary of measurement quality, kept apart from every other vocabulary here.

FOUR DIFFERENT QUESTIONS, FOUR DIFFERENT ANSWERS
    MEASURED          the pipeline computed a value
    QUALITY           how well the pipeline was able to observe it
    COMPARABLE        whether two such values may be set beside each other
    VALIDATED         whether anyone checked the value against ground truth

    They are not ranks of the same thing. A HIGH-quality measurement is not validated, a
    COMPARABLE pair is not correct, and a MEASURED value is not accurate. Collapsing any
    two of them produces a label that sounds like a guarantee and is not one.

QUALITY DESCRIBES THE MEASUREMENT, NEVER THE PLAYER
    "Low measurement quality" means the pipeline saw this person briefly and partly. It
    does not mean they played poorly, and there is no field in this module that could
    carry that claim.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

# ---- quality classifications
HIGH = "HIGH"
MODERATE = "MODERATE"
LOW = "LOW"
INSUFFICIENT = "INSUFFICIENT"
NOT_AVAILABLE = "NOT_AVAILABLE"

# The state every classification carries while no policy is locked. It is a status in
# its own right, not a missing value: the diagnostics are real, the label is withheld.
POLICY_NOT_LOCKED = "POLICY_NOT_LOCKED"

QUALITY_STATUSES = (HIGH, MODERATE, LOW, INSUFFICIENT, NOT_AVAILABLE,
                    POLICY_NOT_LOCKED)

# Glyph, colour and the sentence a reader sees. Every sentence is about the MEASUREMENT.
QUALITY_DISPLAY: Dict[str, Dict[str, str]] = {
    HIGH: {"glyph": "🟢", "colour": "#1a7f37",
           "label": "HIGH MEASUREMENT QUALITY",
           "meaning": "The measurement conditions appear strong."},
    MODERATE: {"glyph": "🟡", "colour": "#9a6700",
               "label": "MODERATE MEASUREMENT QUALITY",
               "meaning": "The measurement has some limitations."},
    LOW: {"glyph": "🟠", "colour": "#bc4c00",
          "label": "LOW MEASUREMENT QUALITY",
          "meaning": "Measurement reliability is limited."},
    INSUFFICIENT: {"glyph": "⚪", "colour": "#57606a",
                   "label": "INSUFFICIENT DATA",
                   "meaning": "There is not enough evidence to assess this measurement."},
    NOT_AVAILABLE: {"glyph": "⚪", "colour": "#57606a",
                    "label": "NOT AVAILABLE",
                    "meaning": "The metric itself was not measured."},
    POLICY_NOT_LOCKED: {"glyph": "⚪", "colour": "#57606a",
                        "label": "DIAGNOSTIC ONLY",
                        "meaning": ("Measurement diagnostics were computed, but no "
                                    "approved policy exists to classify them.")},
}

# Mode names, so a caller can never mistake a diagnostic for a production judgement.
DIAGNOSTIC_ONLY = "DIAGNOSTIC_ONLY"
CLASSIFIED = "CLASSIFIED"


def display(status: Optional[str]) -> Dict[str, str]:
    return QUALITY_DISPLAY.get(str(status or POLICY_NOT_LOCKED).upper(),
                               QUALITY_DISPLAY[POLICY_NOT_LOCKED])


def blank_quality(metric: str, track: str, reason: str) -> Dict[str, Any]:
    """A quality record with no classification and no evidence - the honest empty."""
    return {
        "metric": metric,
        "track": track,
        "value": None,
        "status": None,
        "quality": NOT_AVAILABLE,
        "quality_reasons": [reason],
        "evidence": [],
        "mode": DIAGNOSTIC_ONLY,
        "describes": "MEASUREMENT_NOT_PLAYER",
    }
