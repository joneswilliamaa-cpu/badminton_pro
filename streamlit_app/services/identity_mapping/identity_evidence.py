"""
Appearance attributes as evidence records.

NO VALUE WITHOUT EVIDENCE
    Every attribute returned here carries the evidence id it came from, the number of
    observations behind it, and the frame range it was read over. An attribute with a
    value and no evidence is refused rather than returned - a colour asserted with
    nothing behind it is indistinguishable on screen from one that was measured.

AMBIGUOUS IS NOT A VALUE
    A track whose shirt read BLACK in some frames and DARK BLUE in others has an
    AMBIGUOUS shirt colour, and that is what is shown. Picking the more frequent reading
    and printing it as MEASURED would be the system resolving a disagreement it has no
    grounds to resolve.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services.identity_mapping import track_identity_models as TIM  # noqa: E402

# Statuses that permit a value on screen.
VALUE_BEARING = frozenset({"MEASURED", "VALIDATED"})

STATUS_MESSAGES: Dict[str, str] = {
    "MEASURED": None,
    "AMBIGUOUS": "The observations disagree, so no single value is reported.",
    "CONFLICTED": "Conflicting evidence was found, so no value is reported.",
    "MISSING": "Not measured in the available video data.",
    "UNAVAILABLE": "No evidence for this attribute exists in this video.",
    "NOT_APPLICABLE": "This attribute does not apply here.",
}


def attribute(record: Dict[str, Any], name: str) -> Dict[str, Any]:
    """
    One appearance attribute with its evidence, or a stated absence.

    A value is returned only when the status permits one AND an evidence id exists. Both
    conditions, not either: a status without provenance is an assertion.
    """
    raw = (record.get("attributes") or {}).get(name) or {}
    status = str(raw.get("status") or "UNAVAILABLE").upper()
    evidence_id = raw.get("evidence_id")
    value = raw.get("value")

    permitted = status in VALUE_BEARING and value is not None
    if permitted and not evidence_id:
        # Refused rather than shown. This has not occurred in practice; it is here
        # because a value that reaches the screen without provenance is unauditable, and
        # the failure would be silent.
        return {"attribute": name, "value": None, "status": "UNAVAILABLE",
                "evidence_ids": [], "observations": None,
                "explanation": ("a value was present without an evidence id, so it was "
                                "refused rather than displayed."),
                "refused": True}

    return {
        "attribute": name,
        "value": value if permitted else None,
        "status": status,
        "available": permitted,
        "confidence": raw.get("confidence"),
        "observations": raw.get("observations"),
        "source_frame_range": raw.get("source_frame_range"),
        "extraction_method": raw.get("extraction_method"),
        "model_version": raw.get("model_version"),
        "evidence_ids": [evidence_id] if evidence_id else [],
        "explanation": None if permitted else (
            raw.get("note") or STATUS_MESSAGES.get(status)
            or "No value is reported for this attribute."),
        "candidates": raw.get("candidates"),
    }


def all_attributes(record: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return {name: attribute(record, name) for name in TIM.APPEARANCE_ATTRIBUTES}


def crops(record: Dict[str, Any], video_id: Optional[str] = None,
          track_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    Player crops, each carrying its own scope and provenance.

    The video and track are stamped onto every crop rather than assumed from context, so
    a crop that travels alone still says which video it belongs to.
    """
    out: List[Dict[str, Any]] = []
    for crop in record.get("crops") or []:
        out.append({
            "video_id": video_id or record.get("video_id"),
            "track_id": track_id or record.get("track_id"),
            "frame_index": crop.get("frame_index"),
            "crop_digest": crop.get("crop_digest"),
            "bounding_box": crop.get("bounding_box"),
            "quality": crop.get("quality"),
        })
    return out


# Crop selection rule, declared rather than left to taste. Without a declared rule the
# temptation is to pick the frame that looks best, which selects for photogenic frames
# and quietly misrepresents how the track was actually observed.
CROP_SELECTION_RULE = ("the earliest crop graded GOOD; if none is GOOD, the earliest "
                       "crop of any grade. Deterministic and stated, so the chosen frame "
                       "is not the most flattering one.")


def representative_crop(record: Dict[str, Any], video_id: Optional[str] = None,
                        track_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """One crop chosen by the declared rule, or None."""
    available = crops(record, video_id, track_id)
    if not available:
        return None
    good = [c for c in available if str(c.get("quality")).upper() == "GOOD"]
    pool = good or available
    chosen = min(pool, key=lambda c: (c.get("frame_index") is None,
                                      c.get("frame_index") or 0))
    return {**chosen, "selection_rule": CROP_SELECTION_RULE,
            "selected_from": len(available), "graded_good": len(good)}


def descriptor(record: Dict[str, Any]) -> Dict[str, Any]:
    """The appearance descriptor, with its permitted and prohibited uses attached."""
    app = record.get("appearance") or {}
    return {
        "kind": TIM.DESCRIPTOR_KIND,
        "dimension": app.get("embedding_dimension") or app.get("vector_length"),
        "digest": app.get("embedding_digest"),
        "observations": app.get("observations"),
        "status": app.get("status"),
        "allowed_uses": list(TIM.DESCRIPTOR_ALLOWED),
        "prohibited_uses": list(TIM.DESCRIPTOR_PROHIBITED),
        "note": TIM.DESCRIPTOR_NOTE,
    }
