"""
The evidence vector of one identity segment (brief section 6).

Every component says what it is, not just a number:
    value       the measurement (None unless MEASURED)
    status      MEASURED | MISSING | UNAVAILABLE | AMBIGUOUS | NOT_VALIDATED
    validity    VALID | LOW_COVERAGE | None
    source      which existing stage measured it
    frames      [first, last] frame it describes
    confidence  None: nothing here is calibrated, and nothing says otherwise

MISSING is never evidence against: a component that could not be measured does not vote. Most
values come from the existing identity stages (V4..V6-P provenance components); this module
only renames and labels them, and adds the context components the brief asks for.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

MEASURED = "MEASURED"
MISSING = "MISSING"
UNAVAILABLE = "UNAVAILABLE"
AMBIGUOUS = "AMBIGUOUS"
NOT_VALIDATED = "NOT_VALIDATED"
STATUSES = (MEASURED, MISSING, UNAVAILABLE, AMBIGUOUS, NOT_VALIDATED)

COMPONENTS = ("temporal_continuity", "spatial_continuity", "court_position",
              "footpoint_consistency", "pose_consistency", "tracklet_continuity",
              "appearance_similarity", "lower_body_similarity", "jersey_similarity",
              "confirmed_anchor_similarity", "camera_cut_context")
# the components that say WHO the person is; footpoint and cut context describe conditions
IDENTITY_COMPONENTS = ("temporal_continuity", "spatial_continuity", "court_position",
                       "pose_consistency", "tracklet_continuity", "appearance_similarity",
                       "lower_body_similarity", "jersey_similarity",
                       "confirmed_anchor_similarity")

# the persistent provenance evidence key each component reads
_FROM_PROVENANCE = {"court_position": "court", "spatial_continuity": "motion",
                    "tracklet_continuity": "tracklet", "pose_consistency": "pose",
                    "appearance_similarity": "appearance",
                    "lower_body_similarity": "lower_body", "jersey_similarity": "jersey"}
SAME_KIT_DECISIONS = ("SAME_KIT_CONFLICT_UNRESOLVED",)
TEMPORAL_HORIZON_S = 10.0


def component(status: str, source: str, frames: Sequence[int], value: Any = None,
              validity: Optional[str] = None, note: Optional[str] = None) -> Dict[str, Any]:
    if status not in STATUSES:
        raise ValueError(status)
    return {"value": value if status == MEASURED else None, "status": status,
            "validity": validity if status == MEASURED else None, "source": source,
            "frames": [int(frames[0]), int(frames[1])], "confidence": None,
            **({"note": note} if note else {})}


def vector(*, frames: Sequence[int], provenance: Dict[str, Any], decision: Optional[str],
           candidate: Optional[str], prev_gap_s: Optional[float],
           court_fraction: Optional[float], anchor_similarity: Optional[float],
           anchors_exist: bool, after_cut: bool, jersey_state: str, reid_state: str
           ) -> Dict[str, Dict[str, Any]]:
    """`jersey_state` / `reid_state`: OFF | NOT_APPROVED | ACTIVE (from the feature manifest)."""
    ev = (provenance or {}).get("evidence") or {}
    out: Dict[str, Dict[str, Any]] = {}
    for name, key in _FROM_PROVENANCE.items():
        v = ev.get(key)
        src = f"persistent:{key}"
        if name == "jersey_similarity" and jersey_state != "ACTIVE":
            out[name] = component(UNAVAILABLE if jersey_state == "OFF" else NOT_VALIDATED,
                                  src, frames, note=f"jersey reader {jersey_state}")
            continue
        if name == "appearance_similarity" and decision in SAME_KIT_DECISIONS:
            # the base itself declared that colour cannot separate these teammates
            out[name] = component(AMBIGUOUS, src, frames,
                                  note="same-kit conflict: colour cannot separate teammates")
        elif v is None:
            out[name] = component(MISSING, src, frames)
        else:
            out[name] = component(MEASURED, src, frames, value=round(float(v), 4),
                                  validity="VALID")
    if candidate is None:
        out["temporal_continuity"] = component(MISSING, "hybrid:player_history", frames,
                                               note="no candidate player")
    elif prev_gap_s is None:
        out["temporal_continuity"] = component(UNAVAILABLE, "hybrid:player_history", frames,
                                               note="the candidate's first appearance")
    else:
        out["temporal_continuity"] = component(
            MEASURED, "hybrid:player_history", frames, value=round(float(prev_gap_s), 3),
            validity="VALID" if prev_gap_s <= TEMPORAL_HORIZON_S else "LOW_COVERAGE",
            note="seconds since the candidate player was last seen")
    if court_fraction is None:
        out["footpoint_consistency"] = component(MISSING, "tracker:court_footpoint", frames)
    else:
        out["footpoint_consistency"] = component(
            MEASURED, "tracker:court_footpoint", frames, value=round(float(court_fraction), 4),
            validity="VALID" if court_fraction >= 0.5 else "LOW_COVERAGE",
            note="share of real boxes whose footpoint maps through a valid homography")
    if not anchors_exist:
        out["confirmed_anchor_similarity"] = component(
            UNAVAILABLE, "hybrid:user_anchors", frames, note="no user anchor in this video")
    elif anchor_similarity is None:
        out["confirmed_anchor_similarity"] = component(MISSING, "hybrid:user_anchors", frames)
    else:
        out["confirmed_anchor_similarity"] = component(
            MEASURED, "hybrid:user_anchors", frames, value=round(float(anchor_similarity), 4),
            validity="VALID")
    out["camera_cut_context"] = component(MEASURED, "pixels:scene_cuts", frames,
                                          value=bool(after_cut), validity="VALID")
    if reid_state == "ACTIVE" and ev.get("reid") is not None:
        out["appearance_similarity"]["reid"] = round(float(ev["reid"]), 4)
    return {k: out[k] for k in COMPONENTS}


def measured_identity_components(vec: Dict[str, Dict[str, Any]]) -> List[str]:
    return [k for k in IDENTITY_COMPONENTS
            if vec[k]["status"] == MEASURED and vec[k]["validity"] == "VALID"]


def summary(vec: Dict[str, Dict[str, Any]]) -> Dict[str, List[str]]:
    out: Dict[str, List[str]] = {s: [] for s in STATUSES}
    for k in COMPONENTS:
        out[vec[k]["status"]].append(k)
    return out
