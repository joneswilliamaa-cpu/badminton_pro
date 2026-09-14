"""
Identity mapping: video + track -> appearance evidence -> optional display identity.

THE MAPPING IS ALWAYS video_id + track_id
    Records from other videos are rejected, not merged. `mapping()` takes an analysis and
    will not return a record that came from different footage, whatever its track number
    looks like.

IDENTITY STATUS IS DERIVED, NOT ASSERTED
    A track is TRACK_ONLY until an attribute is actually measured. NUMBER_RESOLVED
    requires a jersey number that survived the evidence rules. Nothing here promotes a
    track to a stronger status because it would be more useful.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services.identity_mapping import identity_evidence as IE     # noqa: E402
from streamlit_app.services.identity_mapping import identity_scope as SCOPE     # noqa: E402
from streamlit_app.services.identity_mapping import track_identity_models as TIM  # noqa: E402

SERVICE_VERSION = "identity_mapping_service/1"


def scoped_records(analysis: Optional[Dict[str, Any]],
                   records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    Appearance records belonging to THIS analysis, and a note of what was rejected.

    The rejected list is returned rather than dropped, because "no appearance data" and
    "appearance data exists but for another video" are different situations and lead to
    different next steps.
    """
    if records is None:
        from streamlit_app.services import identity_service as IDS
        records = IDS.identity_records(None) or []

    accepted, rejected = [], []
    for record in records:
        verdict = SCOPE.belongs_to(record, analysis)
        (accepted if verdict["accepted"] else rejected).append(
            {"record": record, "verdict": verdict})
    return {
        "service_version": SERVICE_VERSION,
        "accepted": [a["record"] for a in accepted],
        "rejected": [{"video_id": r["verdict"].get("video_id"),
                      "reason": r["verdict"]["reason"],
                      "detail": r["verdict"]["detail"]} for r in rejected],
        "accepted_count": len(accepted),
        "rejected_count": len(rejected),
        "isolation_rule": ("appearance records are matched on video scope only. A track "
                           "suffix matches in every video ever processed, so it is never "
                           "used for matching."),
    }


def _identity_status(attributes: Dict[str, Dict[str, Any]],
                     record: Dict[str, Any]) -> str:
    """Derived from what was actually measured. Never promoted for convenience."""
    jersey = attributes.get("jersey_number") or {}
    if jersey.get("available"):
        return TIM.NUMBER_RESOLVED
    if any(a.get("available") for k, a in attributes.items() if k != "jersey_number"):
        return TIM.APPEARANCE_RESOLVED
    statuses = {str(a.get("status")).upper() for a in attributes.values()}
    if "CONFLICTED" in statuses:
        return TIM.CONFLICTED
    if "AMBIGUOUS" in statuses:
        return TIM.AMBIGUOUS
    if statuses <= {"UNAVAILABLE", "MISSING", "NOT_APPLICABLE"}:
        return TIM.UNAVAILABLE
    return TIM.TRACK_ONLY


def to_mapping(record: Dict[str, Any]) -> Dict[str, Any]:
    """One appearance record as an identity-mapping record."""
    video_id = SCOPE.record_video_id(record)
    track_id = str(record.get("track_id") or "")
    key = SCOPE.player_key(video_id, track_id)
    attributes = IE.all_attributes(record)

    evidence_ids: List[str] = []
    for a in attributes.values():
        evidence_ids.extend(a.get("evidence_ids") or [])

    return {
        "service_version": SERVICE_VERSION,
        "player_key": key,
        "video_id": video_id,
        "track_id": track_id,
        # Always derived from the track. There is no field here for a personal name.
        "display_name": TIM.display_name(track_id),
        "identity_status": _identity_status(attributes, record),
        "appearance": {name: a["value"] for name, a in attributes.items()},
        "attributes": attributes,
        "evidence_ids": sorted(set(evidence_ids)),
        "representative_crop": IE.representative_crop(record, video_id, track_id),
        "crop_count": len(record.get("crops") or []),
        "descriptor": IE.descriptor(record),
        "not_a_person": TIM.NOT_A_PERSON,
    }


def mapping(analysis: Optional[Dict[str, Any]],
            records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    Every identity mapping for this analysis, ordered deterministically.

    Ordering is by player_key so repeated calls, and repeated renders, produce the same
    sequence. A search whose result order drifted would look like changing evidence.
    """
    scoped = scoped_records(analysis, records)
    mappings = sorted((to_mapping(r) for r in scoped["accepted"]),
                      key=lambda m: m["player_key"])
    return {
        "service_version": SERVICE_VERSION,
        "source": "DETERMINISTIC_REPORT",
        "model_used": False,
        "video_scoped": True,
        "players": mappings,
        "count": len(mappings),
        "rejected": scoped["rejected"],
        "rejected_count": scoped["rejected_count"],
        "isolation_rule": scoped["isolation_rule"],
        "not_a_person": TIM.NOT_A_PERSON,
        "unavailable_message": ("Appearance information is not available for this video."
                                if not mappings else None),
    }


def by_key(analysis: Optional[Dict[str, Any]], key: str,
           records: Optional[Sequence[dict]] = None) -> Optional[Dict[str, Any]]:
    """One mapping by its scoped key. A bare track id raises rather than guessing."""
    SCOPE.split_key(key)
    for m in mapping(analysis, records)["players"]:
        if m["player_key"] == key:
            return m
    return None


def by_track(analysis: Optional[Dict[str, Any]], track_id: str,
             records: Optional[Sequence[dict]] = None) -> Optional[Dict[str, Any]]:
    """
    One mapping by track id WITHIN this analysis.

    Safe only because the candidate set has already been scope-filtered: the track suffix
    is matched against records that are known to come from this video.
    """
    want = str(track_id or "").strip().lower()
    want_short = want.replace("track_", "").replace("track ", "")
    for m in mapping(analysis, records)["players"]:
        track = str(m["track_id"]).lower()
        if track == want or track == want_short:
            return m
    return None
