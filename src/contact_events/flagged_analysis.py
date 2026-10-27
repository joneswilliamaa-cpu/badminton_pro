"""
The contact page's analysis, dispatched on the production feature flags.

Reached from the dashboard ONLY through streamlit_app/services/contact_analysis_router.py, and only
when config/contact_dashboard_integration.json routes there (default: it does not).

    from src.contact_events import flagged_analysis as FA
    result = FA.analyse(bundle, frames, analysis, labels)       # drop-in for CSS.analyse

With every flag at its default this returns `contact_stroke_service.analyse(...)` itself, so the
result is the production result, key for key. Otherwise:
    court_policy: shot_consensus  -> shot_court_analysis.analyse (a validated court per camera
                                     shot; the detector once per contiguous run)
    the four boolean flags        -> production_layers.attach (additive blocks only)
If the per-shot path raises, the production analysis runs instead and
`contact_flags.court_policy_fallback` says why.

WHY THIS IS NOT INSIDE contact_stroke_service.py
    That file's BYTES are part of the frozen stroke pipeline fingerprint
    (src/stroke_multimodal/fingerprint.py, CODE["contact_local_court"]); the frozen
    external-validation manifest fails closed on any change to it. An authorised edit there was
    made, tested and reverted (2026-10-10). The owner then authorised wiring at the VIEW boundary
    instead (reports/DASHBOARD_FLAGGED_ANALYSIS_INTEGRATION.md), which moves no frozen contract.
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Sequence

from src.contact_events import production_flags as PF

ENTRY_VERSION = "contact_flagged_analysis/1"


def analyse(bundle, frames: Sequence[dict], analysis: Optional[dict] = None,
            labels: Optional[Dict[str, str]] = None, flags=None,
            timebase: Optional[str] = None, frame_geometry: Optional[dict] = None,
            analysis_path: str = "flagged_analysis",
            court_provider=None) -> Dict[str, Any]:
    """
    `frame_geometry`: the decoded frame size ({"width", "height", "source", "status"}), used by
    the per-shot court's area test. Without it, a size is taken only from a declaration, never
    assumed; with none, every shot is COURT_UNAVAILABLE (FRAME_DIMENSIONS_UNAVAILABLE).
    `analysis_path`: recorded in `contact_flags` so a result names the route that produced it.
    `court_provider`: a court_alignment.CourtProvider. Used only under court_policy
    shot_consensus, in place of the /1 plan, so every consumer sees the same aligned courts.
    """
    from streamlit_app.services import contact_stroke_service as CSS
    flags = flags if flags is not None else PF.current()
    if flags.is_default:
        return CSS.analyse(bundle, frames, analysis, labels)
    effective, fallback = flags.court_policy, None
    if flags.court_policy == PF.COURT_PRODUCTION:
        out = CSS.analyse(bundle, frames, analysis, labels)
    else:
        try:
            from src.contact_events import shot_court_analysis as SCA
            out = SCA.analyse(bundle, frames, analysis, labels, flags, frame_geometry,
                              court_provider)
        except Exception as exc:                                          # noqa: BLE001
            fallback = "%s: %s" % (type(exc).__name__, str(exc)[:200])
            effective = PF.COURT_PRODUCTION
            out = CSS.analyse(bundle, frames, analysis, labels)
    try:
        from src.contact_events import production_layers as PL
        out = PL.attach(out, bundle, frames, analysis, flags, effective, timebase,
                        frame_geometry, analysis_path)
        out["contact_flags"]["entry_version"] = ENTRY_VERSION
        out["contact_flags"]["analysis_path"] = analysis_path
        if fallback:
            out["contact_flags"]["court_policy_fallback"] = fallback
    except Exception as exc:                                              # noqa: BLE001
        out["contact_flags"] = {"state": "LAYER_FAILED",
                                "message": "%s: %s" % (type(exc).__name__, str(exc)[:200])}
    return out
