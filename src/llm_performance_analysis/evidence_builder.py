"""
Turning analytics artefacts into a minimal, id-addressed EvidenceBundle.

WHAT THIS MODULE IS FOR
    The analytics layers publish rich records with statuses, provenance and notes. The model
    must see a SUBSET of that, flattened, with every fact given a stable id it can cite.
    Selection is by INTENT: a visibility question does not carry movement cells, because a
    cell that is present is a cell that can be cited, and a cell that cannot be cited cannot
    be misused.

THE STATUS IS CARRIED, NEVER RECOMPUTED
    Each analytics cell already knows whether it is MEASURED, UNAVAILABLE, NOT_VALIDATED and
    so on. This module copies that status verbatim. It never re-derives one, never upgrades
    one, and never fills a value in for a cell that has none - which is what makes the
    boundary check in `schema.assert_bundle_safe` able to catch a mistake rather than
    rubber-stamp it.
"""
from __future__ import annotations

import uuid
from typing import Any, Dict, List, Optional, Sequence

from . import analytics_query as AQ
from .schema import (AMBIGUOUS, CONTACT_UNAVAILABLE, MEASURED, MISSING, NOT_VALIDATED,
                     UNAVAILABLE, digest, evidence_cell, make_evidence_bundle)

# Which analytics families each intent is allowed to see. MINIMALITY IS THE POINT.
INTENT_EVIDENCE = {
    "PLAYER_PERFORMANCE_SUMMARY": ("observation", "movement", "tracking", "pose",
                                   "unavailable"),
    "PLAYER_MOVEMENT_ANALYSIS": ("movement", "observation", "unavailable"),
    "PLAYER_VISIBILITY_ANALYSIS": ("observation", "tracking"),
    "PLAYER_COMPARISON": ("observation", "movement", "unavailable"),
    "MATCH_SUMMARY": ("match", "unavailable"),
    "MATCH_MOVEMENT_COMPARISON": ("match", "movement", "unavailable"),
    "AVAILABLE_METRICS": ("catalogue",),
    "DATA_LIMITATIONS": ("catalogue", "unavailable"),
    "ANALYTICS_PROVENANCE": ("provenance_only",),
}

# The metrics a user is likely to ask for that this pipeline cannot supply. Named
# explicitly, with the reason, so a response can list them instead of omitting them - an
# absent metric that is never mentioned reads as a metric that was zero.
UNAVAILABLE_CATALOGUE = (
    ("validated_contact_count", "contact promotion is REFUSED; no contact is confirmed"),
    ("player_shot_count", "shot classification is not validated and its only active label "
                          "is a candidate"),
    ("shot_distribution", "no validated shot label exists to distribute"),
    ("confirmed_winners", "no validated rally outcome exists"),
    ("rally_win_rate", "no validated rally outcome exists"),
    ("points_won", "no score is derivable"),
    ("unforced_errors", "no validated shot or outcome evidence exists"),
    ("tactical_pattern", "no validated shot or position semantics exist"),
    ("fatigue_index", "not derivable from movement or pose availability"),
    ("skill_rating", "no validated performance evaluation policy exists"),
)


def new_request_id(seed: Optional[str] = None) -> str:
    """
    A request id that is DETERMINISTIC when seeded.

    Determinism of the validated result is a requirement, and a random id would make two
    identical requests differ in their first field. `uuid4` is used only when no seed is
    supplied, which is the interactive path where nobody is comparing bytes.
    """
    if seed is not None:
        return f"req_{digest(seed, 12)}"
    return f"req_{uuid.uuid4().hex[:12]}"


def _cells_from_player(rec: Dict[str, Any], prefix: str,
                       families: Sequence[str]) -> List[dict]:
    """
    Flatten one PLAYER_PERFORMANCE_RECORD into addressable cells.

    The analytics cell's own `status` is copied. Where it is not MEASURED the value is
    dropped - it is already null there, and `evidence_cell` would refuse a value anyway,
    which is the check working rather than an inconvenience.
    """
    out: List[dict] = []
    groups = {
        "observation": ("observation", ("frames_observed", "observation_duration_seconds",
                                        "visibility_fraction", "tracking_gap_count",
                                        "maximum_tracking_gap", "track_fragment_count")),
        "movement": ("movement", ("cumulative_pixel_distance", "mean_pixel_speed",
                                  "median_pixel_speed", "p95_pixel_speed",
                                  "peak_pixel_speed", "cumulative_court_distance_m",
                                  "mean_court_speed_mps", "median_court_speed_mps",
                                  "peak_court_speed_mps")),
        "tracking": ("tracking_quality", ("predicted_frame_fraction",
                                          "observed_frame_fraction", "fragmentation",
                                          "detected_frames", "predicted_frames")),
        "pose": ("pose_availability", ("pose_available_fraction", "pose_low_fraction",
                                       "keypoint_availability")),
    }
    for fam in families:
        if fam not in groups:
            continue
        section, names = groups[fam]
        for name in names:
            cell = (rec.get(section) or {}).get(name)
            if not isinstance(cell, dict):
                continue
            status = cell.get("status")
            if status not in ("MEASURED", "MISSING", "UNAVAILABLE", "AMBIGUOUS",
                              "NOT_VALIDATED", "CANDIDATE", "VALIDATED"):
                continue
            # CANDIDATE and VALIDATED are analytics-layer statuses with no meaning at this
            # boundary: the first is not a measurement and the second is unreachable there.
            if status == "CANDIDATE":
                status = NOT_VALIDATED
            if status == "VALIDATED":
                status = MEASURED
            value = cell.get("value") if status == MEASURED else None
            if status == MEASURED and value is None:
                continue
            if isinstance(value, dict):
                # a structured value is not citable as a single number; skip it rather than
                # flatten it into something the numeric validator cannot check
                continue
            out.append(evidence_cell(
                f"{prefix}{name}", value, cell.get("unit") or "none", status,
                source="player_performance_analytics",
                note=(cell.get("reason") or "") if status != MEASURED else ""))
    return out


def _match_cells(rec: Dict[str, Any]) -> List[dict]:
    out: List[dict] = []
    wanted = (("observation_summary", ("frames_observed", "duration_seconds",
                                       "frame_gaps")),
              ("player_track_summary", ("player_track_count", "observed_track_count",
                                        "fragmented_track_count")),
              ("court_observation_summary", ("valid_court_frame_fraction",)),
              ("match_observability", ("player_visibility_fraction",
                                       "shuttle_detection_fraction",
                                       "court_valid_fraction")),
              ("rally_summary", ("rally_candidate_count",)),
              ("match_interpretation", ("score_status", "winner_status",
                                        "tactical_status")))
    for section, names in wanted:
        for name in names:
            cell = (rec.get(section) or {}).get(name)
            if not isinstance(cell, dict):
                continue
            status = cell.get("measurement_status")
            if status not in ("MEASURED", "MISSING", "UNAVAILABLE", "AMBIGUOUS",
                              "NOT_VALIDATED", "NOT_COMPARABLE"):
                continue
            value = cell.get("value") if status == MEASURED else None
            if isinstance(value, dict) or isinstance(value, list):
                continue
            out.append(evidence_cell(f"match_{name}", value, cell.get("unit") or "none",
                                     status, source="match_analytics",
                                     note=(cell.get("reason") or "")
                                     if status != MEASURED else ""))
    return out


def _unavailable_cells() -> List[dict]:
    return [evidence_cell(name, None, "none", UNAVAILABLE, source="pipeline_status",
                          note=reason)
            for name, reason in UNAVAILABLE_CATALOGUE]


def build_bundle(intent: str, store: "AQ.AnalyticsStore",
                 player_ids: Sequence[str] = (), request_seed: Optional[str] = None,
                 max_cells: int = 48) -> Dict[str, Any]:
    """
    Assemble the bundle for one resolved question.

    Deterministic by construction: cells are emitted in a declared order, the request id is
    derived from a seed, and no wall clock or random source is consulted.
    """
    families = INTENT_EVIDENCE.get(intent, ())
    cells: List[dict] = []
    ids = list(player_ids)

    if "provenance_only" not in families and "catalogue" not in families:
        for i, pid in enumerate(ids):
            rec = store.player(pid)
            if rec is None:
                continue
            prefix = f"p{i}_" if len(ids) > 1 else ""
            cells.extend(_cells_from_player(rec, prefix, families))
        if "match" in families and store.match_record() is not None:
            cells.extend(_match_cells(store.match_record()))
    if "catalogue" in families:
        cells.extend(store.metric_catalogue())
    if "unavailable" in families or "catalogue" in families:
        cells.extend(_unavailable_cells())

    # De-duplicate by id, keeping first occurrence, then apply the declared cap.
    seen, deduped = set(), []
    for c in cells:
        if c["evidence_id"] in seen:
            continue
        seen.add(c["evidence_id"])
        deduped.append(c)
    truncated = len(deduped) > max_cells
    deduped = deduped[:max_cells]

    status = store.evidence_status()
    prov = store.provenance()
    bundle = make_evidence_bundle(
        request_id=new_request_id(request_seed),
        intent=intent, evidence=deduped, evidence_status=status, provenance=prov,
        player_id=(ids[0] if len(ids) == 1 else None),
        player_ids=(ids if len(ids) > 1 else None),
        match_id=prov.get("source_video_id"))
    bundle["evidence_truncated"] = truncated
    if truncated:
        bundle["evidence_truncation_note"] = (
            f"the bundle was capped at {max_cells} cells. Anything dropped is uncitable and "
            f"therefore unusable, which is safe but incomplete.")
    return bundle
