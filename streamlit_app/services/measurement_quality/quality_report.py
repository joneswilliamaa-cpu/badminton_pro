"""
Measurement quality, in sentences a coach can read.

Every sentence describes the MEASUREMENT. There is no template here that takes a player
as its subject, which is what makes "low quality" impossible to read as "played badly".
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
from streamlit_app.services.measurement_quality import quality_service as QS  # noqa: E402

DISCLAIMER = ("This describes the reliability of the measurement, not the player's "
              "performance.")
NOT_VALIDATION = ("Measurement quality is not validation. A high-quality measurement "
                  "has still never been checked against independent ground truth.")


def metric_sentences(quality: Dict[str, Any]) -> List[str]:
    """The quality of one metric, said plainly."""
    label = quality.get("display_name") or quality.get("metric")
    track = quality.get("track")
    band = quality.get("quality")

    if band == QM.NOT_AVAILABLE:
        return [f"{label} was not measured for {track}, so there is no measurement "
                f"reliability to report."]

    if band == QM.POLICY_NOT_LOCKED:
        lines = [f"Measurement diagnostics for {track}'s {label.lower()} were computed, "
                 f"but no approved policy exists to classify how reliable they are."]
        diags = [d for d in quality.get("diagnostics") or [] if d.get("available")]
        if diags:
            lines.append("Observed conditions: " + ", ".join(
                f"{d['display_name']} {d['display_value']}" for d in diags[:5]) + ".")
        lines.append(DISCLAIMER)
        return lines

    display = QM.display(band)
    lines = [f"The available {label.lower()} measurement for {track} has "
             f"{display['label'].lower()}."]
    if quality.get("quality_reasons"):
        lines.append("This is because " + "; ".join(
            r[0].lower() + r[1:] for r in quality["quality_reasons"]) + ".")
    lines.append(DISCLAIMER)
    return lines


def track_report(bundle: Dict[str, Any],
                 config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Quality across every assessed metric for one track."""
    report = QS.track_quality(bundle, config)
    rows = []
    for q in report["metrics"]:
        rows.append({
            "metric": q.get("display_name") or q.get("metric"),
            "value": q.get("display_value") or "Not available",
            "status": q.get("status") or "NOT_MEASURED",
            "quality": q.get("quality"),
            "display": QM.display(q.get("quality")),
            "reasons": q.get("quality_reasons") or [],
            "evidence": q.get("evidence") or [],
        })
    return {
        "report_type": "MEASUREMENT_QUALITY",
        "source": "DETERMINISTIC_REPORT",
        "model_used": False,
        "track": report["track"],
        "rows": rows,
        "policy": report["policy"],
        "disclaimer": DISCLAIMER,
        "not_validation": NOT_VALIDATION,
    }
