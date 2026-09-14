"""
Comparability rules: availability first, then the conditions the measurements were
taken under.

AVAILABILITY IS DECIDED WITHOUT A POLICY. SIMILARITY IS NOT.
    If one side has no measurement there is nothing to compare, and that conclusion needs
    no threshold - it is NOT_COMPARABLE on any policy. That check therefore always runs.

    Deciding whether 1.3 seconds and 9.2 seconds are "too different" DOES need a
    threshold, and no one has declared one. So the ratios and differences are computed
    and reported, and the verdict is withheld as POLICY_NOT_LOCKED.

    The distinction matters: refusing the impossible comparison is always right; calling
    a possible one unreliable is a judgement that needs an owner.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services.comparability import comparability_models as CM  # noqa: E402

# Which conditions each metric's comparability depends on.
METRIC_CONDITIONS: Dict[str, Sequence[str]] = {
    "movement_distance": ("tracking_duration", "detection_availability",
                          "predicted_share", "court_geometry"),
    "average_speed": ("tracking_duration", "sample_count", "detection_availability",
                      "predicted_share", "court_geometry"),
    "maximum_speed": ("tracking_duration", "sample_count", "detection_availability",
                      "predicted_share", "court_geometry"),
    "court_coverage": ("observed_positions", "court_geometry", "tracking_duration"),
    "visibility": ("frames_observed",),
    "tracking_duration": ("frames_observed",),
    "frames_observed": (),
    "pose_availability": ("frames_observed",),
}


def ratio(a: Optional[float], b: Optional[float]) -> Optional[float]:
    """Larger over smaller, so the ratio does not depend on argument order."""
    try:
        lo, hi = sorted((abs(float(a)), abs(float(b))))
    except (TypeError, ValueError):
        return None
    if lo == 0.0:
        return None if hi == 0.0 else float("inf")
    return hi / lo


def difference(a: Optional[float], b: Optional[float]) -> Optional[float]:
    try:
        return abs(float(a) - float(b))
    except (TypeError, ValueError):
        return None


def condition_diagnostics(diag_a: Dict[str, Any], diag_b: Dict[str, Any],
                          card_key: str) -> List[Dict[str, Any]]:
    """
    The measured differences in observation conditions between two tracks.

    Computed always. Whether any of them is large enough to matter is a policy question,
    answered elsewhere.
    """
    conditions = METRIC_CONDITIONS.get(card_key, ("tracking_duration",
                                                  "detection_availability"))
    out: List[Dict[str, Any]] = []
    pairs = (("tracking_duration", "ratio"),
             ("detection_availability", "difference"),
             ("predicted_share", "difference"),
             ("frames_observed", "ratio"))
    for key, kind in pairs:
        if key not in conditions and key != "frames_observed":
            continue
        a, b = diag_a.get(key), diag_b.get(key)
        if not a or not b or not a.get("available") or not b.get("available"):
            out.append({"condition": key, "kind": kind, "value": None,
                        "comparable_inputs": False,
                        "a": (a or {}).get("display_value"),
                        "b": (b or {}).get("display_value"),
                        "evidence_ids": [(a or {}).get("evidence_id"),
                                         (b or {}).get("evidence_id")]})
            continue
        value = (ratio(a["value"], b["value"]) if kind == "ratio"
                 else difference(a["value"], b["value"]))
        out.append({"condition": key, "kind": kind, "value": value,
                    "comparable_inputs": True,
                    "a": a["display_value"], "b": b["display_value"],
                    "a_value": a["value"], "b_value": b["value"],
                    "evidence_ids": [a["evidence_id"], b["evidence_id"]]})
    return out


def policy_limits(config: Dict[str, Any]) -> Dict[str, Any]:
    comp = (config or {}).get("comparability") or {}
    return {
        "max_tracking_duration_ratio": comp.get("max_tracking_duration_ratio"),
        "max_detection_availability_difference":
            comp.get("max_detection_availability_difference"),
        "max_predicted_share_difference": comp.get("max_predicted_share_difference"),
        "min_samples_for_speed": comp.get("min_samples_for_speed"),
        "min_positions_for_coverage": comp.get("min_positions_for_coverage"),
        "require_court_geometry_for": comp.get("require_court_geometry_for") or [],
    }


def limits_declared(config: Dict[str, Any]) -> bool:
    limits = policy_limits(config)
    return all(limits[k] is not None for k in
               ("max_tracking_duration_ratio",
                "max_detection_availability_difference",
                "max_predicted_share_difference"))
