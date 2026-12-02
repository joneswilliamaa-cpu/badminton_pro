"""
What the analysis cannot support, assembled from the layers that already know.

STATED ON EVERY ANSWER, NOT ONLY THE POOR ONES
    A reader who sees limitations only when something went wrong learns to read their
    absence as a guarantee. So the validation status and the ability disclaimer appear on
    every coach response, including the ones where everything was measured cleanly.

MEASURED IS NOT VALIDATED, AND THE COACH MUST KEEP SAYING SO
    Every limitation here is read from an existing layer - the quality policy, the
    comparability engine, the evidence statuses - rather than restated from memory, so a
    change in those layers reaches the reader instead of drifting out of date.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

NOT_VALIDATED = ("These measurements come from this video and have not been validated "
                 "against independent human ground truth.")
NOT_ABILITY = ("This analysis describes measured movement and tracking. It does not "
               "establish player skill, fitness, tactics, or overall playing ability.")
NOT_ZERO = ("Missing and unavailable metrics are reported as missing. They are never "
            "treated as zero.")


def collect(bundles: Optional[Sequence[Dict[str, Any]]] = None,
            comparability: Optional[Dict[str, Any]] = None,
            quality: Optional[Dict[str, Any]] = None,
            analysis: Optional[Dict[str, Any]] = None) -> List[str]:
    """
    Every limitation that applies to this answer, in plain words.

    Ordered from the specific to the general, so a reader who stops after two lines has
    read the ones about their own question.
    """
    from streamlit_app.services import measurement_quality as MQ
    from streamlit_app.services import report_service as RS

    out: List[str] = []

    # Stated first, because it is about the numbers most answers quote: distance and speed
    # are experimental (movement_reliability), so the coach never presents them as
    # established facts.
    from streamlit_app.services import movement_reliability as MR
    if MR.applies_to(bundles):
        out.append(MR.LIMITATION)

    if comparability:
        status = comparability.get("status")
        if status == "NOT_COMPARABLE":
            out.append("A complete comparison cannot be made: "
                       + " ".join(comparability.get("reason") or []))
        elif status == "POLICY_NOT_LOCKED":
            out.append("Both values are measured, but no approved policy exists to "
                       "decide whether the observation conditions were similar enough "
                       "to compare them.")
        elif status == "LIMITED_COMPARABILITY":
            out.append("The comparison has limitations: "
                       + " ".join(comparability.get("reason") or []))

    policy = quality or MQ.policy_state()
    if not policy.get("locked"):
        out.append("Measurement-reliability thresholds are not locked by an authorised "
                   "policy, so measurement quality is reported as diagnostic only and "
                   "is not classified.")

    if bundles:
        friendly = RS.limitations(bundles, analysis)
        for note in friendly.get("notes", []):
            if note not in out:
                out.append(note)

    for always in (NOT_VALIDATED, NOT_ABILITY, NOT_ZERO):
        if always not in out:
            out.append(always)
    return out


def validation_sentence(quality: Optional[Dict[str, Any]] = None) -> str:
    """The LIMITATIONS_COACH answer, assembled deterministically."""
    from streamlit_app.services import measurement_quality as MQ
    policy = quality or MQ.policy_state()
    locked = policy.get("locked")
    return (
        "The system contains measured tracking data, but the measurements have not been "
        "validated against independent human ground truth."
        + ("" if locked else
           " Some reliability thresholds are also not locked by an authorised policy.")
        + " The available data can therefore be used for descriptive analysis, but not "
          "as a validated performance assessment.")
