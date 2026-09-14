"""
SHOT EVENTS — one record per contact event, joined across the four layers that describe it.

WHY THIS EXISTS
    The pipeline already produces everything a per-player shot statistic needs. It writes
    it in four separate per-frame blocks:

        experimental_analytics.contact_event              the event and its span
        experimental_analytics.contact_event_attribution  which track, or why not
        experimental_analytics.shot_features              the measured geometry
        experimental_analytics.shot_classification        the label the engine emitted

    Nothing joined them. `analytics_service.shot_predictions()` reads the fourth block
    alone, so it carries no track id, so every "player" it could name is None — which is
    why the dashboard showed no attributed events on analyses that contain them.

WHAT THIS LAYER IS
    A JOIN and a READ. Every field it returns is copied from a pipeline record. It
    computes no geometry, applies no threshold, and makes no decision that the pipeline
    did not already make and record. A test walks its AST to keep it that way.

WHAT IT IS NOT
    A classifier, an attributor, or a second opinion. Where the pipeline said UNAVAILABLE
    this says UNAVAILABLE. Where the pipeline said AMBIGUOUS this says AMBIGUOUS and names
    nobody — an ambiguous event increases no player's count, though it remains a real
    match-level event.

THE TRAJECTORY FINDING THIS MODULE RECORDS
    "Trajectory support 0 / 810" on the dashboard was never a missing measurement. It read
    `shuttle.temporal_support`, which is written only by `shuttle_temporal_filter` — and
    that filter ships `enabled: false` on measured evidence (on the frozen test split it
    cost recall 0.6087 -> 0.6077 and removed no false positives). NO consumer in the
    classification chain reads that field. The trajectory the classifier actually needs is
    measured per event in `shot_features.motion` — pre- and post-contact direction, speed,
    curvature and direction change — and it is MEASURED on real events here.

    So the trajectory status is read from the feature record's own per-feature states,
    which is why this module has no threshold of its own for "enough points".
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

SERVICE_VERSION = "shot_event_service/1"

# ==================================================================== vocabularies
# ATTRIBUTION. Imported from the schema that defines it rather than re-typed here. An
# earlier hand-copied constant read "AVAILABLE", a value the attribution layer has never
# emitted, so the available branch was unreachable and seven genuinely attributed events
# across two analyses were discarded in silence. A re-typed vocabulary is a vocabulary
# that can drift; an imported one cannot.
try:                                                        # pragma: no cover - import
    from src.schemas.perception_schema import (ATTRIBUTION_STATUSES,
                                               ATTRIBUTION_NAMED_STATUSES)
except Exception:                                           # pragma: no cover
    ATTRIBUTION_STATUSES = ("ATTRIBUTED", "AMBIGUOUS", "REJECTED", "UNAVAILABLE")
    ATTRIBUTION_NAMED_STATUSES = ("ATTRIBUTED",)

ATTRIBUTED = "ATTRIBUTED"
AMBIGUOUS = "AMBIGUOUS"
REJECTED = "REJECTED"
UNAVAILABLE = "UNAVAILABLE"
# Not one of the layer's four: it means the layer published no verdict about THIS event.
# Kept apart from UNAVAILABLE, which is a verdict — "we looked and could not attribute".
NOT_EVALUATED = "NOT_EVALUATED"

# TRAJECTORY. The five states the brief names, plus AVAILABLE. Each is read from the
# feature record; none is decided here.
TRAJ_AVAILABLE = "AVAILABLE"
TRAJ_NOT_GENERATED = "NOT_GENERATED"
TRAJ_MISSING_SHUTTLE_TRACK = "MISSING_SHUTTLE_TRACK"
TRAJ_INSUFFICIENT_POINTS = "INSUFFICIENT_POINTS"
TRAJ_INVALID_GEOMETRY = "INVALID_GEOMETRY"
TRAJECTORY_STATES = (TRAJ_AVAILABLE, TRAJ_NOT_GENERATED, TRAJ_MISSING_SHUTTLE_TRACK,
                     TRAJ_INSUFFICIENT_POINTS, TRAJ_INVALID_GEOMETRY)

TRAJECTORY_REASON = {
    TRAJ_AVAILABLE:
        "Shuttle motion was measured on both sides of the contact frame.",
    TRAJ_NOT_GENERATED:
        "The feature layer produced no record for this event, so no shuttle motion was "
        "measured.",
    TRAJ_MISSING_SHUTTLE_TRACK:
        "No frame in the event window carries a shuttle detection, so there is no path "
        "to measure.",
    TRAJ_INSUFFICIENT_POINTS:
        "The window carries shuttle detections but not on both sides of the contact "
        "frame, so no before-and-after motion exists.",
    TRAJ_INVALID_GEOMETRY:
        "Shuttle motion was measured in image space; court geometry was not valid for "
        "this event, so no court-metre trajectory exists.",
}

# CONTACT / FEATURE. The pipeline's own words, not a second vocabulary.
CONTACT_CANDIDATE = "CONTACT_EVENT_CANDIDATE"
CONTACT_AMBIGUOUS = "CONTACT_EVENT_AMBIGUOUS"
CONTACT_REJECTED = "CONTACT_EVENT_REJECTED"

FEATURE_AVAILABLE = "AVAILABLE"
FEATURE_PARTIAL = "PARTIAL"
FEATURE_UNAVAILABLE = "UNAVAILABLE"

MEASURED = "MEASURED"

# The engine's single active label. Read from the classifier's record, never assumed.
SHOT_CANDIDATE = "SHOT_CANDIDATE"


# ==================================================================== helpers
def _experimental(frame: dict) -> dict:
    return (frame or {}).get("experimental_analytics") or {}


def _block(frame: dict, name: str) -> dict:
    node = _experimental(frame).get(name)
    return node if isinstance(node, dict) else {}


def _state(entry) -> Optional[str]:
    """The declared state of one feature, or None when the feature is absent."""
    if isinstance(entry, dict):
        return entry.get("state")
    return None


# ==================================================================== trajectory
def trajectory_status(features: Optional[dict],
                      shuttle_frames: Optional[int] = None) -> Dict[str, Any]:
    """
    What the shuttle path is, for one event, in the feature layer's own words.

    Read, not derived. `motion.pre_contact_direction` and `motion.post_contact_direction`
    are the layer's statement that it measured the path before and after the contact
    frame; this function reports which of those states hold. There is deliberately no
    minimum-points threshold here — inventing one would put a second opinion about
    sufficiency in a module whose whole job is to relay the first.
    """
    if not isinstance(features, dict) or not features:
        return {"status": TRAJ_NOT_GENERATED,
                "reason": TRAJECTORY_REASON[TRAJ_NOT_GENERATED],
                "evidence": {"pre": None, "post": None, "court": None,
                             "shuttle_frames": shuttle_frames}}

    motion = features.get("motion") or {}
    quality = features.get("quality") or {}
    pre = _state(motion.get("pre_contact_direction"))
    post = _state(motion.get("post_contact_direction"))
    court = str(quality.get("court_status") or "")
    coverage = quality.get("shuttle_observation_coverage")

    evidence = {"pre": pre, "post": post, "court": court or None,
                "shuttle_observation_coverage": coverage,
                "shuttle_frames": shuttle_frames}

    if pre == MEASURED and post == MEASURED:
        status = (TRAJ_AVAILABLE if court == "COURT_VALID" else TRAJ_INVALID_GEOMETRY)
    elif pre is None and post is None:
        status = TRAJ_NOT_GENERATED
    elif coverage == 0 or coverage == 0.0:
        status = TRAJ_MISSING_SHUTTLE_TRACK
    else:
        status = TRAJ_INSUFFICIENT_POINTS

    return {"status": status, "reason": TRAJECTORY_REASON[status], "evidence": evidence}


# ==================================================================== feature audit
# The features the audit surfaces, by the block and name the feature layer publishes
# them under. Nothing is renamed, rescaled, rounded or recomputed — each entry is copied
# whole, carrying its own value, unit and state.
AUDIT_FEATURES = (
    ("motion", "pre_contact_speed"),
    ("motion", "pre_contact_direction"),
    ("motion", "pre_observation_count"),
    ("motion", "post_contact_speed"),
    ("motion", "post_contact_direction"),
    ("motion", "post_observation_count"),
    ("motion", "direction_change"),
    ("motion", "curvature_pre"),
    ("motion", "curvature_post"),
    ("court_geometry", "shuttle_court_x"),
    ("court_geometry", "shuttle_court_y"),
    ("court_geometry", "player_court_x"),
    ("court_geometry", "player_court_y"),
    ("court_geometry", "distance_to_net"),
    ("player_geometry", "pose_body_extent_x"),
    ("player_geometry", "pose_body_extent_y"),
    ("player_geometry", "pose_coverage"),
    ("shuttle_geometry", "approach_direction"),
    ("shuttle_geometry", "departure_direction"),
)


def _audit_features(features: dict) -> Dict[str, Any]:
    """
    The named features, copied verbatim from the feature record.

    A feature the layer never published is ABSENT from this map rather than present with
    a null: a key holding None reads as "measured nothing", and the whole point of the
    feature layer's per-feature state is that those are different.
    """
    out: Dict[str, Any] = {}
    for block, name in AUDIT_FEATURES:
        entry = (features.get(block) or {}).get(name)
        if isinstance(entry, dict):
            out[f"{block}.{name}"] = dict(entry)
    return out


# ==================================================================== the join
def shot_events(records: Optional[Sequence[dict]] = None,
                names: Optional[Dict[str, str]] = None) -> List[Dict[str, Any]]:
    """
    One record per contact event, carrying every layer's verdict about it.

    Events are keyed by the pipeline's own `event_id`, so an event spanning several frames
    appears once. Cross-video isolation is structural: the caller passes one analysis's
    frames, and no state is held between calls.
    """
    frames = list(records or [])
    order: List[str] = []
    joined: Dict[str, Dict[str, Any]] = {}

    for frame in frames:
        event = _block(frame, "contact_event")
        event_id = event.get("event_id")
        if not event_id:
            continue
        if event_id not in joined:
            order.append(event_id)
            joined[event_id] = {
                "service_version": SERVICE_VERSION,
                "event_id": event_id,
                "contact_status": event.get("status"),
                "start_frame": event.get("start_frame"),
                "end_frame": event.get("end_frame"),
                # TOP-LEVEL on the contact event, not under `evidence`. Reading
                # `evidence.peak_frame_index` — a key the record does not have — made
                # this field silently null on every event, which an audit field must
                # never be: a null here reads as "no peak was found".
                "peak_frame": event.get("peak_frame"),
                "peak_timestamp_seconds": event.get("peak_timestamp_s"),
                "duration_frames": event.get("duration_frames"),
                "support_count": event.get("support_count"),
                "contact_evidence": dict(event.get("evidence") or {}),
                "timestamp_seconds": (event.get("end_timestamp_s")
                                      if event.get("end_timestamp_s") is not None
                                      else frame.get("timestamp_seconds")),
                "video_id": frame.get("video_id"),
                "attribution_status": None,
                "attribution_case": None,
                "attribution_evidence_level": None,
                "attribution_reason_codes": [],
                "track_id": None,
                "racket_detection_id": None,
                "runner_up_track_id": None,
                "attribution_evidence": {},
                "feature_status": None,
                "feature_completeness_ratio": None,
                "feature_counts": {},
                "contact_evidence_status": None,
                "contact_event_status": None,
                "court_status": None,
                "pose_status": None,
                "feature_quality": {},
                "features": {},
                "trajectory": None,
                "label": None,
                "classification_status": None,
                "decision": None,
                "score": None,
                "score_kind": None,
                "error_codes": [],
                "features_measured": None,
                "required_features_measured": None,
                "required_features_total": None,
                "feature_contract_status": None,
                "validation_state": None,
                "model_state": None,
                "observation_state": None,
                "decision_policy_version": None,
                "model_version": None,
                "taxonomy_version": None,
                "label_set_version": None,
                "upstream_trust": {},
                "refused_labels": (),
                "classifier_reasons": [],
                "frames_seen": 0,
            }
        row = joined[event_id]
        row["frames_seen"] += 1

        # STRICT event_id matching on every joined block. The attribution layer also
        # writes a frame-level record on the 784 frames that carry no event at all, and
        # those records say UNAVAILABLE. Joining one of them to an event would attach a
        # verdict about nothing to a real event. Only a block naming THIS event counts.
        attribution = _block(frame, "contact_event_attribution")
        if (attribution.get("event_id") == event_id
                and row["attribution_status"] is None):
            status = attribution.get("status")
            row["attribution_status"] = status
            row["attribution_evidence"] = attribution.get("evidence") or {}
            # ONLY an ATTRIBUTED record may name a track. The schema enforces the same
            # rule on the way in; enforcing it again here means a future record that
            # slipped through cannot put a name on an ambiguous event.
            if status in ATTRIBUTION_NAMED_STATUSES:
                row["track_id"] = attribution.get("player_track_id")
                row["racket_detection_id"] = attribution.get("racket_detection_id")
            evidence = attribution.get("evidence") or {}
            row["runner_up_track_id"] = evidence.get("runner_up_player_track_id")
            row["attribution_case"] = attribution.get("case")
            row["attribution_evidence_level"] = evidence.get("evidence_level")
            row["attribution_reason_codes"] = list(
                attribution.get("reason_codes") or [])

        features = _block(frame, "shot_features")
        if features.get("event_id") == event_id and row["feature_status"] is None:
            quality = features.get("quality") or {}
            row["feature_status"] = features.get("feature_status")
            row["trajectory"] = trajectory_status(features)
            # COPIED, never recomputed or rounded. `feature_completeness_ratio` is the
            # feature layer's own number; a dashboard that recalculated it from the
            # blocks it can see would publish a second, quietly different ratio.
            row["feature_completeness_ratio"] = quality.get(
                "feature_completeness_ratio")
            row["contact_evidence_status"] = quality.get("contact_evidence_status")
            row["contact_event_status"] = quality.get("contact_event_status")
            row["court_status"] = quality.get("court_status")
            row["pose_status"] = quality.get("pose_status")
            row["feature_quality"] = dict(quality)
            row["features"] = _audit_features(features)

        classification = _block(frame, "shot_classification")
        if classification.get("event_id") == event_id and row["label"] is None:
            labels = classification.get("candidate_labels") or []
            first = labels[0] if labels and isinstance(labels[0], dict) else {}
            row["label"] = first.get("label")
            row["classification_status"] = classification.get("status")
            row["decision"] = classification.get("decision")
            confidence = classification.get("confidence") or {}
            row["score"] = confidence.get("value")
            row["score_kind"] = confidence.get("kind")
            row["error_codes"] = list(classification.get("error_codes") or [])
            diagnostics = classification.get("diagnostics") or {}
            row["features_measured"] = diagnostics.get("features_measured")
            row["required_features_measured"] = diagnostics.get(
                "required_features_measured")
            row["required_features_total"] = diagnostics.get("required_features_total")
            row["feature_counts"] = dict(
                classification.get("feature_availability_counts") or {})
            row["feature_contract_status"] = classification.get(
                "feature_contract_status")
            row["validation_state"] = classification.get("validation_state")
            row["model_state"] = classification.get("model_state")
            row["observation_state"] = classification.get("observation_state")
            # THE DECISION RULE IDENTIFIERS THE CLASSIFIER ALREADY PUBLISHES. None is
            # invented here: a rule identifier for a rule that does not exist would be
            # the most convincing possible way to imply one does.
            row["decision_policy_version"] = classification.get(
                "decision_policy_version")
            row["model_version"] = classification.get("model_version")
            row["taxonomy_version"] = classification.get("taxonomy_version")
            row["label_set_version"] = classification.get("label_set_version")
            row["upstream_trust"] = dict(classification.get("upstream_trust") or {})
            row["refused_labels"] = tuple(
                (classification.get("refused_outputs") or {}).get("shot_type_labels")
                or ())
            row["classifier_reasons"] = list(classification.get("reasons") or [])

    out = []
    for event_id in order:
        row = joined[event_id]
        if row["trajectory"] is None:
            row["trajectory"] = trajectory_status(None)
        track = row["track_id"]
        row["player"] = (names or {}).get(_track_key(track)) if track is not None else None
        row["attributed"] = row["attribution_status"] in ATTRIBUTION_NAMED_STATUSES
        out.append(row)
    return sorted(out, key=lambda r: (r["start_frame"] if r["start_frame"] is not None
                                      else 0))


def _track_key(track_id) -> str:
    """The `track_N` key the display layer uses. Formatting only, never a lookup."""
    return f"track_{track_id}"


# ==================================================================== statistics
def player_shot_counts(records: Optional[Sequence[dict]] = None,
                       names: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """
    Per-track, per-label counts of MEASURED events, and what was left out of them.

    An event counts for a player only when the attribution layer said ATTRIBUTED and the
    classifier emitted a label. Everything else is reported in `excluded` rather than
    dropped: a player's count that silently absorbed the ambiguous events would be a
    different number wearing the same name.
    """
    events = shot_events(records, names)
    counts: Dict[str, Dict[str, int]] = {}
    excluded = {AMBIGUOUS: 0, UNAVAILABLE: 0, REJECTED: 0, "NO_LABEL": 0}

    for event in events:
        label = event["label"]
        if not label:
            excluded["NO_LABEL"] += 1
            continue
        if not event["attributed"]:
            key = event["attribution_status"] or NOT_EVALUATED
            excluded[key] = excluded.get(key, 0) + 1
            continue
        track = _track_key(event["track_id"])
        counts.setdefault(track, {})
        counts[track][label] = counts[track].get(label, 0) + 1

    rows = []
    for track in sorted(counts, key=lambda t: sorted(counts[t])):
        for label in sorted(counts[track]):
            rows.append({"track_id": track,
                         "player": (names or {}).get(track),
                         "label": label,
                         "count": counts[track][label],
                         "state": MEASURED})
    # Ordered once, HERE. Consumers iterate; none of them sorts, so none of them can be
    # mistaken for a layer that picks between candidates.
    excluded_rows = [{"reason": key, "count": excluded[key],
                      "display": key.replace("_", " ").lower()}
                     for key in sorted(excluded) if excluded[key]]
    return {
        "service_version": SERVICE_VERSION,
        "rows": rows,
        "counts": counts,
        "excluded": excluded,
        "excluded_rows": excluded_rows,
        "events_total": len(events),
        "attributed_events": sum(1 for e in events if e["attributed"]),
    }


def match_shot_counts(records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    Per-label match totals, read from the events themselves.

    NEVER summed from the player rows. A match total assembled that way would silently
    exclude every unattributed event — on this repository's footage, most of them — and
    would disagree with the event list a reader can see.
    """
    events = shot_events(records)
    counts: Dict[str, int] = {}
    for event in events:
        label = event["label"]
        if label:
            counts[label] = counts.get(label, 0) + 1
    return {
        "service_version": SERVICE_VERSION,
        "counts": counts,
        "labels": tuple(sorted(counts)),
        "events_total": len(events),
        "labelled_events": sum(counts.values()),
    }


def timeline(records: Optional[Sequence[dict]] = None,
             names: Optional[Dict[str, str]] = None,
             include_unlabelled: bool = False) -> List[Dict[str, Any]]:
    """
    Every measured shot event in time order, with the player where one is attributable.

    An event with no ATTRIBUTION keeps its place and shows the reason instead of a name:
    dropping it would make the sequence look shorter than the match. An event with no
    LABEL is a different thing — a contact record the segmenter rejected, which is not a
    shot — and it is excluded by default rather than rendered as a blank row. Its count
    is still reported by `chain()`, so nothing disappears without a number.
    """
    from streamlit_app.services import match_story as MS

    rows = []
    for event in shot_events(records, names):
        if not include_unlabelled and not event["label"]:
            continue
        rows.append({
            "event_id": event["event_id"],
            "timestamp_seconds": event["timestamp_seconds"],
            # Formatted HERE, not in the view. Turning seconds into mm:ss is arithmetic
            # on a measurement, and a view that does arithmetic on a measurement is one
            # edit away from doing a sum on one. The formatter is `match_story`'s, so
            # the two timelines cannot print the same instant differently.
            "clock": MS._clock(event["timestamp_seconds"]),
            "frame_index": event["start_frame"],
            "label": event["label"],
            "player": event["player"],
            "track_id": event["track_id"],
            "attribution_status": event["attribution_status"],
            "trajectory_status": (event["trajectory"] or {}).get("status"),
            "contact_status": event["contact_status"],
            "decision": event["decision"],
        })
    timed = [r for r in rows if r["timestamp_seconds"] is not None]
    untimed = [r for r in rows if r["timestamp_seconds"] is None]
    return sorted(timed, key=lambda r: r["timestamp_seconds"]) + untimed


# ==================================================================== summary
def chain(records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    Where the classification chain stops for this analysis, link by link.

    Reported as counts per link so a reader can see which one thins out, instead of one
    "unavailable" that could mean any of five different things.
    """
    events = shot_events(records)
    attribution: Dict[str, int] = {}
    trajectory: Dict[str, int] = {}
    features: Dict[str, int] = {}
    labels: Dict[str, int] = {}
    for event in events:
        attribution[str(event["attribution_status"])] = attribution.get(
            str(event["attribution_status"]), 0) + 1
        state = (event["trajectory"] or {}).get("status")
        trajectory[str(state)] = trajectory.get(str(state), 0) + 1
        features[str(event["feature_status"])] = features.get(
            str(event["feature_status"]), 0) + 1
        labels[str(event["label"])] = labels.get(str(event["label"]), 0) + 1
    return {
        "service_version": SERVICE_VERSION,
        "events": len(events),
        "attribution": attribution,
        "trajectory": trajectory,
        "features": features,
        "labels": labels,
        "attributed": sum(1 for e in events if e["attributed"]),
        # Counted here so the view never has to. A page that sums measured values is one
        # edit away from summing the wrong ones.
        "labelled": sum(1 for e in events if e["label"]),
        "trajectory_available": sum(
            1 for e in events
            if (e["trajectory"] or {}).get("status") == TRAJ_AVAILABLE),
    }
