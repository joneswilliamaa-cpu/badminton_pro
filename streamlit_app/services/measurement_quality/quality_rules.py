"""
Quality rules: the diagnostics, and the classification that only runs under a locked policy.

THE DIAGNOSTICS ARE ALWAYS REAL. THE LABEL IS NOT ALWAYS AVAILABLE.
    Every property below is measured by the pipeline and carries the evidence id it came
    from. Computing them needs no policy and they are always reported.

    Turning them into HIGH / MODERATE / LOW needs a boundary, and a boundary is a claim
    about what counts as reliable. Choosing one by looking at this pipeline's own output
    would fit the rule to the data it is meant to judge. So `classify` returns
    POLICY_NOT_LOCKED unless a policy with real thresholds has been declared by a named
    human authority.

NO REASON WITHOUT EVIDENCE
    A quality reason is only ever generated beside the diagnostic that produced it, and
    both carry the same evidence id. A reason with no evidence would be an assertion
    about reliability with nothing behind it, which is the failure this whole layer
    exists to avoid.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services.measurement_quality import quality_models as QM  # noqa: E402

# Diagnostics, and which direction is better. Written out so the direction is explicit:
# a high predicted-frame share is WORSE, and a rule that forgot that would praise the
# least-observed track.
HIGHER_IS_BETTER = ("tracking_duration", "frames_observed", "detection_availability",
                    "visibility", "pose_availability")
LOWER_IS_BETTER = ("predicted_share", "track_fragments")

DIAGNOSTIC_KEYS = HIGHER_IS_BETTER + LOWER_IS_BETTER

# Config block per diagnostic, and the two threshold names inside it.
THRESHOLD_MAP: Dict[str, Any] = {
    "tracking_duration": ("tracking_duration", "high_seconds", "moderate_seconds"),
    "frames_observed": ("frames_observed", "high_frames", "moderate_frames"),
    "detection_availability": ("detection_availability", "high_fraction",
                               "moderate_fraction"),
    "visibility": ("visibility", "high_fraction", "moderate_fraction"),
    "pose_availability": ("pose_availability", "high_fraction", "moderate_fraction"),
    "predicted_share": ("predicted_frame_share", "low_fraction", "moderate_fraction"),
    "track_fragments": ("track_fragments", "low_count", "moderate_count"),
}

# The human phrasing for a diagnostic that is limiting. Each names the MEASUREMENT.
REASON_TEMPLATES: Dict[str, str] = {
    "tracking_duration": "Observed for only {display}",
    "frames_observed": "Only {display} observed",
    "detection_availability": "Detection availability: {display}",
    "visibility": "Visibility: {display}",
    "pose_availability": "Pose availability: {display}",
    "predicted_share": "Predicted frames: {display}",
    "track_fragments": "Track split into {display}",
}


def diagnostics(bundle: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Every measurable property of how well this track was observed, with its evidence.

    Needs no policy: these are measurements, not judgements.
    """
    from streamlit_app.services.report_service import formatters as F
    from streamlit_app.services.report_service import missing_data as MD

    cells = bundle.get("cells") or {}
    out: List[Dict[str, Any]] = []
    for key in DIAGNOSTIC_KEYS:
        cell = cells.get(key)
        m = F.measurement(cell, key)
        out.append({
            "diagnostic": key,
            "display_name": m["display_name"],
            "value": m["raw_value"],
            "display_value": m["display_value"],
            "status": m["status"],
            "available": m["available"],
            "direction": "HIGHER_IS_BETTER" if key in HIGHER_IS_BETTER
                         else "LOWER_IS_BETTER",
            "evidence_id": m["evidence_id"],
        })
    return out


def court_geometry_available(bundle: Dict[str, Any]) -> Dict[str, Any]:
    """
    Whether court-based metrics rest on a usable homography.

    Inferred from whether court coverage was measurable at all: a coverage fraction can
    only exist if positions were placed on a court. This is stated as an inference rather
    than read from a calibration flag, because the pipeline emits no such flag - and
    saying so is better than implying a check that did not happen.
    """
    from streamlit_app.services.report_service import missing_data as MD
    cell = (bundle.get("cells") or {}).get("court_coverage")

    # Three states, not two. A coverage cell that exists and failed tells us the court
    # geometry was unusable. NO coverage cell at all tells us nothing - the metric may
    # simply not have been requested - and reading that as "geometry failed" would
    # manufacture a defect out of an absence.
    if cell is None:
        available, known = None, False
    else:
        available = (MD.is_available(cell.get("evidence_status"))
                     and cell.get("value") is not None)
        known = True

    return {
        "available": available,
        "known": known,
        "evidence_id": (cell or {}).get("evidence_id"),
        "status": (cell or {}).get("evidence_status"),
        "inferred_from": "court_coverage",
        "note": ("court geometry is inferred from whether a court-relative coverage "
                 "value exists. The pipeline emits no separate calibration status, so "
                 "this is an inference and is labelled as one. When no coverage cell "
                 "exists at all the geometry is UNKNOWN rather than unavailable."),
    }


def policy_thresholds(config: Dict[str, Any], diagnostic: str):
    """The (high, moderate) pair for a diagnostic, or (None, None) when unset."""
    block, high_key, moderate_key = THRESHOLD_MAP[diagnostic]
    section = (config or {}).get(block) or {}
    return section.get(high_key), section.get(moderate_key)


def missing_thresholds(config: Dict[str, Any]) -> List[str]:
    """Every threshold that is still null. A policy is locked only when this is empty."""
    gaps: List[str] = []
    for diagnostic in DIAGNOSTIC_KEYS:
        block, high_key, moderate_key = THRESHOLD_MAP[diagnostic]
        high, moderate = policy_thresholds(config, diagnostic)
        if high is None:
            gaps.append(f"{block}.{high_key}")
        if moderate is None:
            gaps.append(f"{block}.{moderate_key}")
    comp = (config or {}).get("comparability") or {}
    for key in ("max_tracking_duration_ratio", "max_detection_availability_difference",
                "max_predicted_share_difference", "min_samples_for_speed",
                "min_positions_for_coverage"):
        if comp.get(key) is None:
            gaps.append(f"comparability.{key}")
    return gaps


def score_diagnostic(diag: Dict[str, Any], config: Dict[str, Any]) -> Dict[str, Any]:
    """
    One diagnostic against the policy: HIGH, MODERATE, LOW, or unclassifiable.

    Direction is honoured explicitly. For a LOWER_IS_BETTER diagnostic the comparison is
    inverted, so a track that is 73% predicted frames scores LOW rather than HIGH.
    """
    key = diag["diagnostic"]
    if not diag["available"]:
        return {**diag, "band": QM.NOT_AVAILABLE, "limiting": False,
                "reason": None}
    high, moderate = policy_thresholds(config, key)
    if high is None or moderate is None:
        return {**diag, "band": QM.POLICY_NOT_LOCKED, "limiting": None, "reason": None}

    value = float(diag["value"])
    if key in LOWER_IS_BETTER:
        band = QM.HIGH if value <= float(high) else (
            QM.MODERATE if value <= float(moderate) else QM.LOW)
    else:
        band = QM.HIGH if value >= float(high) else (
            QM.MODERATE if value >= float(moderate) else QM.LOW)

    limiting = band in (QM.LOW, QM.MODERATE)
    reason = None
    if limiting:
        template = REASON_TEMPLATES.get(key, "{display}")
        reason = template.format(display=diag["display_value"])
    return {**diag, "band": band, "limiting": limiting, "reason": reason}


def combine(bands: Sequence[str]) -> str:
    """
    The overall band for a metric: the worst of its inputs.

    Deliberately not an average. A measurement taken over 1.3 seconds is unreliable no
    matter how good the other diagnostics are, and averaging would let strong numbers
    hide the one that disqualifies it.
    """
    usable = [b for b in bands if b in (QM.HIGH, QM.MODERATE, QM.LOW)]
    if not usable:
        return QM.INSUFFICIENT
    if QM.LOW in usable:
        return QM.LOW
    if QM.MODERATE in usable:
        return QM.MODERATE
    return QM.HIGH
