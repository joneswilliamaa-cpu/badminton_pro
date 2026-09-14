"""
The measurement-quality service: policy state, per-metric quality, evidence.

WHAT IT WILL AND WILL NOT DO WITHOUT A POLICY
    It will always compute the diagnostics and report them with their evidence ids.
    It will not classify HIGH / MODERATE / LOW, because no boundary has been declared.

    That is not a limitation to be worked around. A threshold chosen by looking at this
    pipeline's own output would be fitted to the data it is meant to judge, and the
    resulting label would mean only that the system agrees with itself.

AUTHORITY IS CHECKED, NOT ASSUMED
    A policy is locked only when a named human or an approved document declares it.
    `threshold_authority.FORBIDDEN_AUTHORITIES` is reused rather than reimplemented, so
    the refusal of "AI", "model" and this process by name applies here too - the layer
    that judges reliability must not be allowed to authorise its own thresholds.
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
from streamlit_app.services.measurement_quality import quality_rules as QR   # noqa: E402

SERVICE_VERSION = "quality_service/1"
CONFIG_PATH = os.path.join(ROOT, "configs", "measurement_quality_config.yaml")

# Metrics whose quality this layer assesses.
ASSESSED_METRICS = ("movement_distance", "average_speed", "maximum_speed",
                    "court_coverage", "visibility", "tracking_duration",
                    "frames_observed", "pose_availability")


def load_config(path: Optional[str] = None) -> Dict[str, Any]:
    """The policy file, or an empty policy. A missing file is never a locked one."""
    target = path or CONFIG_PATH
    try:
        import yaml
        with open(target, encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    except (OSError, ValueError, ImportError):
        return {}


def policy_state(config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Whether classifications may be produced, and exactly what is missing if not.

    Four independent conditions must all hold. Each is reported separately, because
    "not locked" without saying which part is absent is not something anyone can act on.
    """
    cfg = config if config is not None else load_config()
    gaps = QR.missing_thresholds(cfg)
    declared = str(cfg.get("policy_status") or "NOT_LOCKED").upper()
    authority = cfg.get("authority")
    kind = cfg.get("authority_kind")

    problems: List[str] = []
    if gaps:
        problems.append(f"{len(gaps)} threshold(s) are unset")
    if declared != "LOCKED":
        problems.append(f"policy_status is {declared}")
    if not authority:
        problems.append("no authority is named")
    else:
        try:
            from src.eval import threshold_authority as TA
            problems.extend(TA.check_authority(authority, kind))
        except Exception:                                                 # noqa: BLE001
            lowered = str(authority).lower()
            for banned in ("claude", "assistant", "ai", "model", "gpt", "llm",
                           "system", "automated"):
                if banned in lowered:
                    problems.append(f"authority {authority!r} names an automated system")
                    break
    if not cfg.get("version"):
        problems.append("no policy version is recorded")

    locked = not problems
    return {
        "service_version": SERVICE_VERSION,
        "policy_id": cfg.get("policy_id"),
        "policy_status": "LOCKED" if locked else QM.POLICY_NOT_LOCKED,
        "locked": locked,
        "authority": authority,
        "authority_kind": kind,
        "version": cfg.get("version"),
        "mode": QM.CLASSIFIED if locked else QM.DIAGNOSTIC_ONLY,
        "missing_thresholds": gaps,
        "problems": problems,
        "rule": ("quality classifications are withheld until a named human authority "
                 "declares thresholds. A threshold fitted to this pipeline's own output "
                 "would only prove the system agrees with itself."),
        "not_validation": ("a locked policy permits a quality label. It does not make "
                           "the measurement validated, and HIGH quality is not "
                           "VALIDATED."),
    }


def metric_quality(bundle: Dict[str, Any], card_key: str,
                   config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Measurement quality for one metric on one track, with its evidence.

    When the metric itself is absent the quality is NOT_AVAILABLE - not LOW. There is
    nothing to assess the reliability of, and calling that "low quality" would imply a
    poor measurement where there is no measurement.
    """
    from streamlit_app.services.report_service import formatters as F
    cfg = config if config is not None else load_config()
    state = policy_state(cfg)
    track = F.player_name(bundle)
    m = F.measurement((bundle.get("cells") or {}).get(card_key), card_key)

    if not m["available"]:
        rec = QM.blank_quality(F.public_name(card_key), track,
                               m["explanation"] or "The metric was not measured.")
        rec.update({"status": m["status"], "policy_status": state["policy_status"],
                    "mode": state["mode"], "display_name": m["display_name"]})
        return rec

    requirements = ((cfg.get("metric_requirements") or {}).get(card_key)
                    or list(QR.DIAGNOSTIC_KEYS))
    diags = {d["diagnostic"]: d for d in QR.diagnostics(bundle)}
    relevant = [diags[k] for k in QR.DIAGNOSTIC_KEYS
                if k in diags and (k in requirements or not requirements)]
    if not relevant:
        relevant = list(diags.values())

    scored = [QR.score_diagnostic(d, cfg) for d in relevant]
    # Evidence first: every reason below is generated beside the diagnostic that
    # produced it, and shares its evidence id. A reason without evidence cannot exist.
    evidence = [{"metric": s["diagnostic"], "value": s["value"],
                 "display_value": s["display_value"],
                 "evidence_id": s["evidence_id"], "band": s["band"]}
                for s in scored if s["available"]]
    reasons = [s["reason"] for s in scored if s.get("reason")]

    geometry = QR.court_geometry_available(bundle)
    needs_court = "court_geometry" in requirements
    # Only a KNOWN failure counts against the metric. Unknown geometry is reported as
    # unknown and leaves the classification to the diagnostics that do exist.
    geometry_failed = needs_court and geometry["known"] and not geometry["available"]
    if geometry_failed:
        reasons.append("Court geometry is not available for this track")
        evidence.append({"metric": "court_geometry", "value": False,
                         "display_value": "Not available",
                         "evidence_id": geometry["evidence_id"], "band": QM.LOW})

    if not state["locked"]:
        quality = QM.POLICY_NOT_LOCKED
        # No reasons are emitted unclassified: a "reason" implies a verdict, and there
        # is no verdict. The diagnostics carry the same information without the claim.
        reasons = []
    else:
        quality = QR.combine([s["band"] for s in scored])
        # A known geometry failure downgrades a court metric, but only when something
        # was actually assessable: calling a metric LOW while INSUFFICIENT would claim
        # knowledge of a poor measurement where there is no knowledge at all.
        if geometry_failed and quality != QM.INSUFFICIENT:
            quality = QM.LOW

    return {
        "metric": F.public_name(card_key),
        "card_key": card_key,
        "display_name": m["display_name"],
        "track": track,
        "value": m["raw_value"],
        "display_value": m["display_value"],
        "status": m["status"],
        "quality": quality,
        "quality_reasons": reasons,
        "evidence": evidence,
        "diagnostics": scored,
        "court_geometry": geometry,
        "policy_status": state["policy_status"],
        "mode": state["mode"],
        "describes": "MEASUREMENT_NOT_PLAYER",
        "not_validation": state["not_validation"],
    }


def track_quality(bundle: Dict[str, Any],
                  config: Optional[Dict[str, Any]] = None,
                  card_keys: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """Quality for every assessed metric on one track."""
    cfg = config if config is not None else load_config()
    keys = list(card_keys or ASSESSED_METRICS)
    from streamlit_app.services.report_service import formatters as F
    return {
        "service_version": SERVICE_VERSION,
        "track": F.player_name(bundle),
        "player_id": bundle.get("player_id"),
        "metrics": [metric_quality(bundle, k, cfg) for k in keys],
        "diagnostics": QR.diagnostics(bundle),
        "policy": policy_state(cfg),
    }


def all_quality(bundles: Sequence[Dict[str, Any]],
                config: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    cfg = config if config is not None else load_config()
    return [track_quality(b, cfg) for b in bundles]
