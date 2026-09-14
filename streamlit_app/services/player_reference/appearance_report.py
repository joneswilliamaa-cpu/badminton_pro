"""
Appearance-referenced performance and comparison reports.

DETERMINISTIC END TO END
    An appearance reference resolves to a track, and the track's measurements are read
    from the evidence bundle. No step needs a model, so none calls one - every report
    here is `DETERMINISTIC_REPORT` with `model_used: false`.

THE LABEL CHANGES, THE NUMBERS DO NOT
    "Player in Yellow Shirt" is a nicer way to say "track_1". It is not a different
    player, it does not select different cells, and the analytics underneath are the ones
    the existing report service already produced.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import report_service as RS                          # noqa: E402
from streamlit_app.services.player_reference import appearance_label as AL       # noqa: E402
from streamlit_app.services.player_reference import reference_models as RM       # noqa: E402
from streamlit_app.services.player_reference import reference_resolver as RR     # noqa: E402

SERVICE_VERSION = "appearance_report/1"


def _bundle_for(bundles: Sequence[Dict[str, Any]], track_id: Optional[str]):
    want = str(track_id or "").lower()
    short = want.replace("track_", "")
    for b in bundles or []:
        got = str((b.get("name") or {}).get("track_id") or "").lower()
        if got == want or got.replace("track_", "") == short:
            return b
    return None


def performance(analysis: Optional[Dict[str, Any]], question: str,
                bundles: Sequence[Dict[str, Any]],
                records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    "How did the player in yellow perform?" answered from measurements.

    A refusal from the resolver is passed through unchanged: the reason the reference
    could not be resolved is more useful than a generic failure, and inventing a
    fallback player would be the exact harm the resolver exists to prevent.
    """
    resolution = RR.resolve(analysis, question, records)
    base = {
        "service_version": SERVICE_VERSION,
        "report_type": "APPEARANCE_PLAYER_REPORT",
        "source": "DETERMINISTIC_REPORT",
        "model_used": False,
        "resolution": resolution,
        "not_identity": RM.APPEARANCE_IS_NOT_IDENTITY,
    }

    if resolution["status"] != RM.RESOLVED:
        return {**base, "status": resolution["status"], "lines": [],
                "message": resolution["message"],
                "candidates": resolution.get("candidates")}

    bundle = _bundle_for(bundles, resolution.get("track_id"))
    if bundle is None:
        return {**base, "status": RM.UNAVAILABLE, "lines": [],
                "message": (f"{(resolution.get('label') or {}).get('label')} was "
                            f"identified, but this analysis has no measurements for "
                            f"that track.")}

    label = (resolution.get("label") or {}).get("label") \
        or (resolution.get("label") or {}).get("track_label") or "This track"
    metrics = RS.player_metrics(bundle)

    lines = [f"Here is the measured information available for {label}:"]
    lines.extend(ln for ln in metrics["lines"][1:] if ln)
    return {**base, "status": RM.RESOLVED,
            "label": label,
            "player_key": resolution.get("player_key"),
            "track_id": resolution.get("track_id"),
            "metrics": metrics,
            "lines": lines,
            "text": "\n".join(lines),
            "limitation": RM.NOT_ABILITY}


def comparison(analysis: Optional[Dict[str, Any]], question: str,
               bundles: Sequence[Dict[str, Any]],
               records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    "Compare the player in yellow and the player in black."

    Both sides must resolve uniquely. The comparison itself is the existing deterministic
    engine - this module only supplies which two tracks, and the labels to call them.
    """
    pair = RR.resolve_pair(analysis, question, records)
    base = {
        "service_version": SERVICE_VERSION,
        "report_type": "APPEARANCE_PLAYER_COMPARISON",
        "source": "DETERMINISTIC_REPORT",
        "model_used": False,
        "resolution": pair,
        "not_identity": RM.APPEARANCE_IS_NOT_IDENTITY,
    }

    if pair["status"] != RM.RESOLVED:
        return {**base, "status": pair["status"], "lines": [],
                "message": pair["message"],
                "refused_because": pair.get("refused_because")}

    bundle_a = _bundle_for(bundles, pair["a"].get("track_id"))
    bundle_b = _bundle_for(bundles, pair["b"].get("track_id"))
    if bundle_a is None or bundle_b is None:
        missing = pair["a"] if bundle_a is None else pair["b"]
        return {**base, "status": RM.UNAVAILABLE, "lines": [],
                "message": (f"{(missing.get('label') or {}).get('label')} was "
                            f"identified, but this analysis has no measurements for "
                            f"that track.")}

    report = RS.comparison(bundle_a, bundle_b)
    label_a = (pair["a"].get("label") or {}).get("label") or report["player_a"]
    label_b = (pair["b"].get("label") or {}).get("label") or report["player_b"]

    # Substitute the appearance labels for the track names in the generated sentences.
    # The numbers, the cases and the refusals are untouched - only what the tracks are
    # called changes.
    def relabel(text: str) -> str:
        return (str(text)
                .replace(report["player_a"], label_a)
                .replace(report["player_b"], label_b))

    return {**base, "status": RM.RESOLVED,
            "label_a": label_a, "label_b": label_b,
            "player_key_a": pair["a"].get("player_key"),
            "player_key_b": pair["b"].get("player_key"),
            "comparison": report,
            "lines": [relabel(ln) for ln in report["summary"]],
            "text": "\n\n".join(relabel(ln) for ln in report["summary"]),
            "verdict": report["verdict"],
            "limitation": RM.NOT_ABILITY}
