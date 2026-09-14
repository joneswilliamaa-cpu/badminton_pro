"""
What THIS analysis can support, as distinct from what this software can do.

THE DISTINCTION THIS MODULE EXISTS TO HOLD
    A stroke classifier existing in the repository is not stroke classification being
    available for the video on screen. The two are different facts and a dashboard that
    conflates them tells a coach a capability is present when the inputs for it are not.

    So every answer here has two halves:

        ENGINE   — is the module implemented and wired?
        DATA     — did THIS analysis produce what the module needs?

    A section may render "🟢 Implemented / ⚪ Required measurements unavailable" and that
    is a complete, honest answer. It is never shortened to either half.

WHY AVAILABILITY IS READ, NEVER ASSUMED
    Every state below is derived from the frame records this pipeline actually wrote.
    Nothing is inferred from the presence of a module, a config flag or a schema version:
    a config that says `enabled: true` describes an intention, and the frames describe
    what happened.

THE NO-FAKE-ZERO RULE LIVES HERE
    A detector that did not run has no count. Reporting 0 for it puts a measurement where
    there is an absence, and a reader cannot tell the two apart once the digit is on a
    card. A zero is only reported when the detector ran, its inputs existed, and it found
    nothing - which is a genuine and useful measurement.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

SERVICE_VERSION = "analysis_capability/1"

# ==================================================== states
AVAILABLE = "AVAILABLE"
LIMITED = "LIMITED"
MISSING = "MISSING"
UNAVAILABLE = "UNAVAILABLE"

STATES = (AVAILABLE, LIMITED, MISSING, UNAVAILABLE)

IMPLEMENTED = "IMPLEMENTED"
NOT_IMPLEMENTED = "NOT_IMPLEMENTED"

GLYPH = {AVAILABLE: "🟢", LIMITED: "◐", MISSING: "⚪", UNAVAILABLE: "⚪"}

MEANING = {
    AVAILABLE: "The pipeline produced this for the current analysis.",
    LIMITED: "The pipeline produced some of this, on a minority of frames.",
    MISSING: "The pipeline can produce this but did not for the current analysis.",
    UNAVAILABLE: "The pipeline does not produce this at all.",
}

ENGINE_VS_DATA = (
    "An implemented engine is not an available feature. The engine is a property of this "
    "software; availability is a property of the analysis on screen. Both are reported, "
    "and neither is reported alone.")

NO_FAKE_ZERO = (
    "A detector that did not run has no count. Zero is reported only when the detector "
    "ran, its inputs existed, and it found nothing.")

# An input on fewer than half the frames is present but too sparse to call available.
# Expressed as the comparison itself rather than as a threshold constant, because a
# threshold invites a coverage number to compare against it.
LIMITED_RULE = "present on at least half the frames"


# ==================================================== helpers
def _experimental(record: Optional[dict]) -> Dict[str, Any]:
    return (record or {}).get("experimental_analytics") or {}


def _state_from_share(count: int, total: int) -> str:
    """
    Present everywhere, present sometimes, or not present at all.

    Decided by comparing two COUNTS, not by deriving a ratio. `count + count >= total`
    asks "is this on at least half the frames" without producing a coverage number, and
    this layer publishes no number it did not read. The reader is shown "115 of 300",
    which is both counts, rather than a percentage standing in for them.
    """
    if not total:
        return UNAVAILABLE
    if not count:
        return MISSING
    return AVAILABLE if count + count >= total else LIMITED


def _entry(name: str, state: str, count: Optional[int], total: int,
           detail: str = "", **extra) -> Dict[str, Any]:
    out = {
        "name": name,
        "state": state,
        "glyph": GLYPH.get(state, "⚪"),
        "meaning": MEANING.get(state, ""),
        "frames_with": count,
        "frames_total": total,
        "detail": detail,
        # Whether a COUNT may be shown for this row. False means an absent count is an
        # absence, and rendering 0 would be inventing a measurement.
        "countable": state in (AVAILABLE, LIMITED),
    }
    out.update(extra)
    return out


# ==================================================== the five inputs
def inputs(records: Optional[Sequence[dict]] = None) -> Dict[str, Dict[str, Any]]:
    """
    Pose, racket, shuttle, trajectory and contact frame, read from the frames.

    These are the inputs a stroke classifier needs. Reported individually because they
    fail individually: this repository's current footage has pose and rackets on almost
    every frame and a shuttle on a minority, and a single "stroke data unavailable" row
    would hide which of the five is the reason.
    """
    frames = list(records or [])
    total = len(frames)

    pose = sum(1 for f in frames
               if any((p or {}).get("pose") for p in (f.get("players") or [])))
    racket = sum(1 for f in frames if (f.get("rackets") or []))
    shuttle = sum(1 for f in frames
                  if (f.get("shuttle") or {}).get("bbox") is not None)
    # NOT the trajectory the classifier consumes. `shuttle.temporal_support` is written
    # ONLY by `shuttle_temporal_filter`, which ships `enabled: false` on measured evidence
    # (on the frozen test split it cost recall 0.6087 -> 0.6077 and removed no false
    # positives), and NO consumer in the classification chain reads it. So this count is
    # 0 on every analysis in this repository, and that 0 says the filter is off — not
    # that no shuttle path was measured. The per-event trajectory lives in
    # `shot_event_service.trajectory_status`, read from `shot_features.motion`.
    temporal_support = sum(1 for f in frames
                           if (f.get("shuttle") or {}).get("temporal_support") is not None)

    contact = 0
    for frame in frames:
        candidate = _experimental(frame).get("contact_candidate") or {}
        if str(candidate.get("status") or "") in ("CANDIDATE", "HIGH_EVIDENCE",
                                                  "AMBIGUOUS"):
            contact += 1

    return {
        "pose": _entry("Pose Data", _state_from_share(pose, total), pose, total,
                       "Keypoints on tracked players."),
        "racket": _entry("Racket Data", _state_from_share(racket, total), racket, total,
                         "Racket detections per frame."),
        "shuttle": _entry("Shuttle Data", _state_from_share(shuttle, total), shuttle,
                          total, "Frames with a detected shuttle."),
        # The key stays `trajectory` because callers use it; the NAME now says what it
        # counts. A row labelled "Shuttle Trajectory" reading 0/810 told a reader no
        # shuttle path existed, on analyses whose events carry fully measured shuttle
        # motion.
        "trajectory": _entry("Shuttle Temporal Support",
                             _state_from_share(temporal_support, total),
                             temporal_support, total,
                             "Frames carrying `shuttle.temporal_support`. The filter "
                             "that writes it ships disabled on measured evidence, so a "
                             "0 here means that filter is switched off — not that no "
                             "shuttle path was measured."),
        "contact_frame": _entry("Contact Frame", _state_from_share(contact, total),
                                contact, total,
                                "Frames carrying a contact candidate."),
    }


# ==================================================== the derived features
def stroke_capability(records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    Whether a badminton STROKE NAME can be produced for this analysis.

    The answer on this build is no, and not because the inputs are thin: the shot
    classifier's active label set contains exactly one label, `SHOT_CANDIDATE`, and every
    badminton stroke name is declared INACTIVE in `SHOT_LABEL_TAXONOMY.json`. Activating
    one requires independent ground truth at the granularity the classifier operates on,
    plus an authority's approval. Neither exists.

    So this reports the engine as implemented, the stroke NAMES as inactive, and the
    per-analysis feature availability separately. Rendering "Smash: 8" would emit a label
    the pipeline refuses to emit.
    """
    from streamlit_app.services import analytics_service as AS

    frames = list(records or [])
    predictions = AS.shot_predictions(frames) if frames else []
    features = [_experimental(f).get("shot_features") or {} for f in frames]
    usable = [f for f in features
              if str(f.get("feature_status") or "") in ("AVAILABLE", "PARTIAL")]

    if not frames:
        state = UNAVAILABLE
    elif predictions:
        state = LIMITED
    else:
        state = MISSING

    return {
        "service_version": SERVICE_VERSION,
        "engine": IMPLEMENTED,
        "engine_detail": ("The shot classification layer is implemented and wired to the "
                          "feature contract."),
        "state": state,
        "glyph": GLYPH.get(state, "⚪"),
        "events": len(predictions) if frames else None,
        "frames_with_features": len(usable),
        "frames_total": len(frames),
        "named_strokes_available": False,
        "why_no_named_strokes": (
            "Every badminton stroke name is declared INACTIVE in the shot taxonomy. The "
            "active label set holds one label, SHOT_CANDIDATE, whose truth condition is "
            "about the record rather than about the world. Activating a stroke name "
            "requires independent ground truth at the classifier's own granularity and "
            "an authority's approval; neither exists in this build."),
        "countable": state in (AVAILABLE, LIMITED),
    }


def rally_capability(records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """Whether rallies were segmented for this analysis, and how many."""
    from streamlit_app.services import analytics_service as AS

    frames = list(records or [])
    segments = AS.rallies(frames) if frames else []
    state = AVAILABLE if segments else (MISSING if frames else UNAVAILABLE)
    measured = [s for s in segments if s.get("duration_seconds") is not None]
    return {
        "service_version": SERVICE_VERSION,
        "engine": IMPLEMENTED,
        "engine_detail": "The rally segmentation layer is implemented and enabled.",
        "state": state,
        "glyph": GLYPH.get(state, "⚪"),
        "rallies": len(segments) if frames else None,
        "measured_durations": len(measured) if frames else None,
        "countable": state in (AVAILABLE, LIMITED),
    }


def contact_capability(records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """Whether contact events were segmented, and at what evidence level."""
    from streamlit_app.services import analytics_service as AS

    frames = list(records or [])
    events = AS.contact_events(frames) if frames else []
    candidates = AS.contact_candidates(frames) if frames else []
    state = (AVAILABLE if len(events) >= 5 else
             LIMITED if events else (MISSING if frames else UNAVAILABLE))
    return {
        "service_version": SERVICE_VERSION,
        "engine": IMPLEMENTED,
        "engine_detail": ("Contact detection and temporal segmentation are implemented "
                          "and enabled in experimental mode."),
        "state": state,
        "glyph": GLYPH.get(state, "⚪"),
        "events": len(events) if frames else None,
        "candidates": len(candidates) if frames else None,
        "not_confirmed": ("A contact candidate is not a confirmed contact. The shuttle "
                          "detector is known to fire on a racket head, and the accuracy "
                          "of this layer is NOT_MEASURED."),
        "countable": state in (AVAILABLE, LIMITED),
    }


def winner_capability(records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    Whether a rally WINNER can be reported. It cannot, and this is not a data gap.

    Nothing in this pipeline observes a point outcome. Deriving a winner from who moved
    last, who hit last, or who stopped moving would be inventing the one field a coach
    would most want to trust, from signals that do not carry it.
    """
    return {
        "service_version": SERVICE_VERSION,
        "engine": NOT_IMPLEMENTED,
        "engine_detail": "No layer in this pipeline observes point outcomes.",
        "state": UNAVAILABLE,
        "glyph": GLYPH[UNAVAILABLE],
        "countable": False,
        "never_inferred_from": ("the last player to move, the last player to hit, a "
                                "player who stopped moving, or court position"),
    }


# ==================================================== the panel
def panel(records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    Every capability row, for the reusable "Current Analysis Capability" component.

    Inputs first, then the features derived from them, so a reader who sees stroke
    classification unavailable can see on the same panel which input is missing.
    """
    parts = inputs(records)
    stroke = stroke_capability(records)
    rally = rally_capability(records)
    contact = contact_capability(records)

    rows = [parts["pose"], parts["racket"], parts["shuttle"], parts["trajectory"],
            parts["contact_frame"],
            _entry("Stroke Classification", stroke["state"], stroke["events"],
                   stroke["frames_total"]),
            _entry("Rally Detection", rally["state"], rally["rallies"],
                   len(list(records or [])))]

    return {
        "service_version": SERVICE_VERSION,
        "rows": rows,
        "inputs": parts,
        "stroke": stroke,
        "rally": rally,
        "contact": contact,
        "winner": winner_capability(records),
        "engine_vs_data": ENGINE_VS_DATA,
        "no_fake_zero": NO_FAKE_ZERO,
    }


def count_or_absent(capability: Dict[str, Any], key: str = "events") -> Optional[int]:
    """
    The count, or None when there is no count to report.

    None means "not available" and the caller must render it as words. Returning 0 here
    would be the fake zero: a digit standing where a detector never ran.
    """
    if not capability.get("countable"):
        return None
    value = capability.get(key)
    return value if isinstance(value, int) else None
