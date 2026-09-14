"""
The comparability service.

TWO KINDS OF ANSWER, AND ONLY ONE NEEDS A POLICY
    NOT_COMPARABLE for a missing measurement is a fact: there is nothing on one side, so
    there is no comparison to make. It is returned whether or not a policy exists.

    COMPARABLE versus LIMITED_COMPARABILITY is a judgement about how similar the
    observation conditions must be, and nobody has declared that boundary. Those cases
    return POLICY_NOT_LOCKED with every measured difference attached, so a reader can see
    exactly how far apart the two tracks were observed without the system pretending to
    know whether that is too far.

COMPARABILITY IS NEVER PERFORMANCE
    Nothing here ranks, and no template can. The reasons name tracking durations,
    detection availability and predicted-frame share - properties of the recording.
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
from streamlit_app.services.comparability import comparability_rules as CRU  # noqa: E402
from streamlit_app.services.measurement_quality import quality_rules as QR    # noqa: E402
from streamlit_app.services.measurement_quality import quality_service as QS  # noqa: E402

SERVICE_VERSION = "comparability_service/1"


def compare(bundle_a: Dict[str, Any], bundle_b: Dict[str, Any], card_key: str,
            config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Whether one metric may be compared across two tracks, and on what evidence.

    Availability is settled first and without a policy. Everything after that is a
    similarity judgement, and is withheld until thresholds are declared.
    """
    from streamlit_app.services.report_service import formatters as F
    cfg = config if config is not None else QS.load_config()
    policy = QS.policy_state(cfg)

    name_a, name_b = F.player_name(bundle_a), F.player_name(bundle_b)
    m_a = F.measurement((bundle_a.get("cells") or {}).get(card_key), card_key)
    m_b = F.measurement((bundle_b.get("cells") or {}).get(card_key), card_key)
    label = F.display_name(card_key)

    base: Dict[str, Any] = {
        "service_version": SERVICE_VERSION,
        "metric": F.public_name(card_key),
        "card_key": card_key,
        "display_name": label,
        "track_a": name_a, "track_b": name_b,
        "a": m_a, "b": m_b,
        "policy_status": policy["policy_status"],
        "mode": policy["mode"],
        "describes": "MEASUREMENT_NOT_PLAYER",
    }

    # ---- availability: decided without any threshold.
    if not m_a["available"] and not m_b["available"]:
        return {**base, "status": CM.NOT_COMPARABLE,
                "reason": [f"{label} is not available for {name_a} or {name_b}."],
                "conditions": [], "evidence": _evidence(m_a, m_b),
                "policy_independent": True}
    if not m_a["available"] or not m_b["available"]:
        absent = name_a if not m_a["available"] else name_b
        return {**base, "status": CM.NOT_COMPARABLE,
                "reason": [f"{label} is not available for {absent}."],
                "conditions": [], "evidence": _evidence(m_a, m_b),
                "policy_independent": True}

    # ---- both measured: the similarity question.
    diag_a = {d["diagnostic"]: d for d in QR.diagnostics(bundle_a)}
    diag_b = {d["diagnostic"]: d for d in QR.diagnostics(bundle_b)}
    conditions = CRU.condition_diagnostics(diag_a, diag_b, card_key)

    geometry_needed = card_key in CRU.policy_limits(cfg)["require_court_geometry_for"]
    geo_a = QR.court_geometry_available(bundle_a)
    geo_b = QR.court_geometry_available(bundle_b)
    # Only a KNOWN geometry failure blocks the comparison. Unknown geometry is not
    # evidence of a problem, and refusing on it would invent one.
    geo_failed = (geometry_needed
                  and ((geo_a["known"] and not geo_a["available"])
                       or (geo_b["known"] and not geo_b["available"])))
    if geo_failed:
        missing = name_a if (geo_a["known"] and not geo_a["available"]) else name_b
        return {**base, "status": CM.NOT_COMPARABLE,
                "reason": [f"{label} depends on court geometry, which is not available "
                           f"for {missing}."],
                "conditions": conditions, "evidence": _evidence(m_a, m_b),
                "policy_independent": True}

    if not CRU.limits_declared(cfg):
        return {**base, "status": CM.POLICY_NOT_LOCKED,
                "reason": [("Both values are measured. Whether the observation "
                            "conditions are similar enough to compare them is a policy "
                            "question, and no thresholds have been declared."),
                           ],
                "conditions": conditions, "evidence": _evidence(m_a, m_b),
                "policy_independent": False,
                "missing_policy": policy["problems"]}

    return _classify(base, conditions, cfg, name_a, name_b, m_a, m_b, label)


def _classify(base, conditions, cfg, name_a, name_b, m_a, m_b, label):
    """Apply declared limits. Only reachable when every threshold is set."""
    limits = CRU.policy_limits(cfg)
    breaches: List[str] = []
    for cond in conditions:
        if cond["value"] is None or not cond["comparable_inputs"]:
            continue
        key, value = cond["condition"], cond["value"]
        if key == "tracking_duration" and \
                value > float(limits["max_tracking_duration_ratio"]):
            breaches.append(f"{name_a} and {name_b} were observed for substantially "
                            f"different durations ({cond['a']} and {cond['b']}).")
        if key == "detection_availability" and \
                value > float(limits["max_detection_availability_difference"]):
            breaches.append(f"Detection availability differs substantially "
                            f"({cond['a']} and {cond['b']}).")
        if key == "predicted_share" and \
                value > float(limits["max_predicted_share_difference"]):
            breaches.append(f"The proportion of predicted frames differs substantially "
                            f"({cond['a']} and {cond['b']}).")
    status = CM.LIMITED_COMPARABILITY if breaches else CM.COMPARABLE
    reason = breaches or [f"Both tracks have measured {label.lower()} values taken "
                          f"under comparable observation conditions."]
    return {**base, "status": status, "reason": reason, "conditions": conditions,
            "evidence": _evidence(m_a, m_b), "policy_independent": False}


def _evidence(m_a, m_b):
    return [{"track": "a", "metric": m_a["public_name"], "value": m_a["raw_value"],
             "evidence_id": m_a["evidence_id"], "status": m_a["status"]},
            {"track": "b", "metric": m_b["public_name"], "value": m_b["raw_value"],
             "evidence_id": m_b["evidence_id"], "status": m_b["status"]}]


def compare_all(bundle_a: Dict[str, Any], bundle_b: Dict[str, Any],
                card_keys: Optional[Sequence[str]] = None,
                config: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    from streamlit_app.services.report_service import formatters as F
    cfg = config if config is not None else QS.load_config()
    keys = list(card_keys or F.COMPARABLE_METRICS)
    return [compare(bundle_a, bundle_b, k, cfg) for k in keys]


def rankable(bundles: Sequence[Dict[str, Any]], card_key: str,
             config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Whether a set of tracks may be ranked on a metric.

    A ranking is a comparison of every pair at once, so it needs every pair to be
    comparable. One unmeasured track is enough to refuse - ranking the rest would answer
    "who moved most among the tracks we could measure" while appearing to answer the
    question that was asked.
    """
    from streamlit_app.services.report_service import formatters as F
    cfg = config if config is not None else QS.load_config()
    measured, absent = [], []
    for b in bundles or []:
        m = F.measurement((b.get("cells") or {}).get(card_key), card_key)
        (measured if m["available"] else absent).append(
            {"track": F.player_name(b), "measurement": m})

    if len(measured) < 2:
        return {"service_version": SERVICE_VERSION, "card_key": card_key,
                "rankable": False, "status": CM.NOT_COMPARABLE,
                "measured": measured, "absent": absent,
                "reason": [f"{F.display_name(card_key)} is available for fewer than two "
                           f"of the selected tracks."],
                "pairs": [], "policy_independent": True}

    pairs = []
    for i in range(len(bundles)):
        for j in range(i + 1, len(bundles)):
            pairs.append(compare(bundles[i], bundles[j], card_key, cfg))

    blocking = [p for p in pairs if p["status"] == CM.NOT_COMPARABLE]
    unknown = [p for p in pairs if p["status"] == CM.POLICY_NOT_LOCKED]
    if blocking:
        return {"service_version": SERVICE_VERSION, "card_key": card_key,
                "rankable": False, "status": CM.NOT_COMPARABLE,
                "measured": measured, "absent": absent, "pairs": pairs,
                "reason": sorted({r for p in blocking for r in p["reason"]}),
                "policy_independent": True}
    if unknown:
        return {"service_version": SERVICE_VERSION, "card_key": card_key,
                "rankable": False, "status": CM.POLICY_NOT_LOCKED,
                "measured": measured, "absent": absent, "pairs": pairs,
                "reason": [("Every selected track has a measured value, but whether "
                            "they were observed under similar enough conditions to rank "
                            "is a policy question, and no thresholds are declared.")],
                "policy_independent": False}
    limited = [p for p in pairs if p["status"] == CM.LIMITED_COMPARABILITY]
    return {"service_version": SERVICE_VERSION, "card_key": card_key,
            "rankable": True,
            "status": CM.LIMITED_COMPARABILITY if limited else CM.COMPARABLE,
            "measured": measured, "absent": absent, "pairs": pairs,
            "reason": sorted({r for p in limited for r in p["reason"]}) or
                      ["All selected tracks were measured under comparable conditions."],
            "policy_independent": False}
