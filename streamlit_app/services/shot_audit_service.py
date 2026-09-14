"""
SHOT EVENT EVIDENCE AUDIT — every displayed shot result traced back to what produced it.

WHAT THIS LAYER IS
    A PROJECTION. It reads the canonical event records from `shot_event_service` and
    shapes them into twelve answers per event. It reads no raw frame block that the join
    does not already read, holds no state, and reaches no model.

WHAT IT IS NOT
    A second event model. There is one, in `shot_event_service.shot_events()`, and this
    module consumes it. It is also not a second opinion: where the pipeline said
    AMBIGUOUS this says AMBIGUOUS, and where it published no number this publishes no
    number.

THE TWELVE QUESTIONS (§2 of the brief), in the order `audit_event` answers them:

     1. what event                  event_id, frame span, timestamp
     2. what analysis               analysis_id and the frames' own video_id
     3. which player                player, or None
     4. attribution state           ATTRIBUTED / AMBIGUOUS / REJECTED / UNAVAILABLE
     5. evidence level              L0..L3, plus the case and the reason codes
     6. trajectory evidence         the per-event state and what supports it
     7. contact evidence            the feature layer's contact evidence status
     8. stroke features             the feature status
     9. feature completeness        the layer's own ratio and counts, copied
    10. taxonomy label and state    what was actually emitted
    11. the blocking gate           what stopped a stronger classification
    12. match-level or player       the scope this event can support

WHAT AN AUDIT NEVER DOES
    - It never converts an absence into a zero. A feature the layer did not publish is
      absent from the map, not present holding None.
    - It never renames an attribution state. "AVAILABLE", "VALID" and "CONFIRMED" are not
      in the canonical vocabulary, and a test asserts this module cannot emit them.
    - It never invents a decision rule identifier. The classifier publishes
      `decision_policy_version` and `model_version`; where it publishes neither, the
      audit says so rather than filling in a plausible name.
    - It never sums player rows into a match total.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import shot_event_service as SE                 # noqa: E402
from streamlit_app.services import stroke_service as STK                    # noqa: E402

SERVICE_VERSION = "shot_audit_service/1"

# The scope an event can support. Not a quality ranking: MATCH_ONLY means the event is
# real and its owner is unknown, which is a fact about the attribution layer.
PLAYER_ATTRIBUTED = "PLAYER_ATTRIBUTED"
MATCH_ONLY = "MATCH_ONLY"
NOT_CLASSIFIED = "NOT_CLASSIFIED"
SCOPES = (PLAYER_ATTRIBUTED, MATCH_ONLY, NOT_CLASSIFIED)

SCOPE_REASON = {
    PLAYER_ATTRIBUTED:
        "This event carries a label and an ATTRIBUTED player, so it counts for that "
        "player and for the match.",
    MATCH_ONLY:
        "This event carries a label but no player can be assigned to it, so it counts "
        "for the match and for nobody.",
    NOT_CLASSIFIED:
        "The classifier emitted no label for this event, so it counts for neither.",
}

# Words this module must never emit as an attribution state. They are not in
# `perception_schema.ATTRIBUTION_STATUSES`, and each of them would read as a stronger
# claim than the layer made.
NON_CANONICAL_ATTRIBUTION = ("AVAILABLE", "VALID", "CONFIRMED")

NO_DECISION_RULE = (
    "The classifier publishes no decision rule identifier for this event.")

NOT_VALIDATED_NOTE = (
    "Every value in this audit is evidence the existing pipeline already produced. None "
    "of it has been validated against independent ground truth.")


def _scope(event: dict) -> str:
    if not event.get("label"):
        return NOT_CLASSIFIED
    return PLAYER_ATTRIBUTED if event.get("attributed") else MATCH_ONLY


def _blocking_gate(event: dict) -> Dict[str, Any]:
    """
    What stopped a stronger result for this event, in the pipeline's own words.

    Evaluated in the order the CLASSIFIER meets its own requirements, so the answer is
    the first unmet one rather than a list of everything imperfect.

    TRAJECTORY IS DELIBERATELY NOT A GATE HERE. An earlier draft put it before
    attribution and reported TRAJECTORY_INVALID_GEOMETRY as the blocker for four events
    on `upload_5f3b8c2ce1` that were attributed AND classified — the classifier's
    required features were 3 of 3 on every one of them. An invalid court removes
    court-metre features; it did not stop anything. Measured across all nine stored
    analyses, no trajectory state has ever blocked a classification on this build. The
    trajectory state is reported beside the gate, as evidence, where a reader can see it
    without being told it was the cause.

    The last gate is the one no footage clears: the active label set.
    """
    contact = event.get("contact_status")
    if not contact or contact in ("NONE", SE.CONTACT_REJECTED):
        return {"gate": "CONTACT_NOT_A_CANDIDATE",
                "reason": f"The contact record is {contact or 'absent'}, so nothing "
                          f"downstream ran for this event.",
                "source": "contact_event.status"}
    if event.get("feature_status") in (None, SE.FEATURE_UNAVAILABLE):
        return {"gate": "FEATURE_RECORD_UNAVAILABLE",
                "reason": "The feature layer produced no usable record for this event.",
                "source": "shot_features.feature_status"}
    contract = event.get("feature_contract_status")
    if contract and contract != "SATISFIED":
        return {"gate": "FEATURE_CONTRACT_NOT_SATISFIED",
                "reason": f"The classifier's feature contract reported {contract}.",
                "source": "shot_classification.feature_contract_status"}
    if not event.get("label"):
        return {"gate": "CLASSIFICATION_NOT_EMITTED",
                "reason": "The classifier emitted no label for this event.",
                "source": "shot_classification.candidate_labels"}
    if not event.get("attributed"):
        status = event.get("attribution_status") or SE.NOT_EVALUATED
        return {"gate": f"PLAYER_ATTRIBUTION_{status}",
                "reason": "The event is classified, and the attribution layer did not "
                          "assign it to a player. It counts for the match and for "
                          "nobody.",
                "source": "contact_event_attribution.status"}
    return {"gate": "LABEL_SET",
            "reason": "Every upstream link is satisfied and the event is attributed. "
                      "The active label set contains one label, so no stroke name can "
                      "be emitted — a decision recorded in a taxonomy file, not a "
                      "limitation of this footage.",
            "source": "SHOT_LABEL_TAXONOMY.json / shot_classification.ACTIVE_LABELS"}


def audit_event(event: dict,
                analysis_id: Optional[str] = None,
                names: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """
    One event's twelve answers.

    `analysis_id` is supplied by the caller and stored on the record, so an audit row can
    never be read outside the analysis it came from. It is not derived from the event:
    two analyses can hold events with the same frame numbers, and the frames themselves
    carry only a video digest.
    """
    track = event.get("track_id")
    label_map = names or {}
    scope = _scope(event)
    trajectory = event.get("trajectory") or {}

    # The decision rule identifiers the CLASSIFIER publishes. Absent ones stay absent.
    rule = {key: event.get(key) for key in
            ("decision_policy_version", "model_version", "feature_contract_version",
             "taxonomy_version", "label_set_version") if event.get(key)}

    return {
        "service_version": SERVICE_VERSION,
        # 1. what event
        "event_id": event.get("event_id"),
        "start_frame": event.get("start_frame"),
        "end_frame": event.get("end_frame"),
        "peak_frame": event.get("peak_frame"),
        "peak_timestamp_seconds": event.get("peak_timestamp_seconds"),
        "duration_frames": event.get("duration_frames"),
        "support_count": event.get("support_count"),
        "timestamp_seconds": event.get("timestamp_seconds"),
        # 2. what analysis
        "analysis_id": analysis_id,
        "video_id": event.get("video_id"),
        # 3. which player
        "player": (label_map.get(SE._track_key(track)) if track is not None else None),
        "track_id": (SE._track_key(track) if track is not None else None),
        # 4. attribution state, EXACTLY as the layer emitted it
        "attribution_status": event.get("attribution_status"),
        "attribution_case": event.get("attribution_case"),
        "attribution_reason_codes": list(event.get("attribution_reason_codes") or []),
        "runner_up_track_id": event.get("runner_up_track_id"),
        # 5. evidence level
        "attribution_evidence_level": event.get("attribution_evidence_level"),
        "attribution_evidence": dict(event.get("attribution_evidence") or {}),
        # 6. trajectory evidence
        "trajectory_status": trajectory.get("status"),
        "trajectory_reason": trajectory.get("reason"),
        "trajectory_evidence": dict(trajectory.get("evidence") or {}),
        # 7. contact evidence
        "contact_status": event.get("contact_status"),
        "contact_evidence_status": event.get("contact_evidence_status"),
        "contact_event_status": event.get("contact_event_status"),
        "contact_evidence": dict(event.get("contact_evidence") or {}),
        # 8. stroke features
        "feature_status": event.get("feature_status"),
        "features": dict(event.get("features") or {}),
        "court_status": event.get("court_status"),
        "pose_status": event.get("pose_status"),
        # 9. feature completeness — the layer's own numbers, copied
        "feature_completeness_ratio": event.get("feature_completeness_ratio"),
        "features_measured": event.get("features_measured"),
        "feature_counts": dict(event.get("feature_counts") or {}),
        "required_features_measured": event.get("required_features_measured"),
        "required_features_total": event.get("required_features_total"),
        "feature_contract_status": event.get("feature_contract_status"),
        # 10. taxonomy label and state
        "label": event.get("label"),
        "classification_status": event.get("classification_status"),
        "decision": event.get("decision"),
        "score": event.get("score"),
        "score_kind": event.get("score_kind"),
        "refused_labels": tuple(event.get("refused_labels") or ()),
        "upstream_trust": dict(event.get("upstream_trust") or {}),
        "validation_state": event.get("validation_state"),
        "model_state": event.get("model_state"),
        "observation_state": event.get("observation_state"),
        # 11. the blocking gate
        "blocking_gate": _blocking_gate(event),
        "error_codes": list(event.get("error_codes") or []),
        # 12. scope
        "scope": scope,
        "scope_reason": SCOPE_REASON[scope],
        # provenance
        "decision_rule": rule,
        "decision_rule_note": "" if rule else NO_DECISION_RULE,
        "not_validated": NOT_VALIDATED_NOTE,
    }


def audit(records: Optional[Sequence[dict]] = None,
          analysis_id: Optional[str] = None,
          names: Optional[Dict[str, str]] = None) -> List[Dict[str, Any]]:
    """Every event in this analysis, audited. Scoped by the analysis id the caller gives."""
    return [audit_event(event, analysis_id, names)
            for event in SE.shot_events(records, names)]


# ==================================================================== match vs player
def match_vs_player(records: Optional[Sequence[dict]] = None,
                    names: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """
    The three numbers that must never be presented as an addition.

    On `upload_5f3b8c2ce1` the match holds 7 classified events, 5 are attributed and 2 are
    ambiguous. Writing "4 + 1 = 7" would be false, and writing "5 of 7" invites the reader
    to supply the missing 2 themselves, correctly. Both totals are READ from the events;
    neither is derived from the other.
    """
    events = SE.shot_events(records, names)
    labelled = [e for e in events if e["label"]]
    attributed = [e for e in labelled if e["attributed"]]

    unassigned: Dict[str, int] = {}
    for event in labelled:
        if event["attributed"]:
            continue
        key = event["attribution_status"] or SE.NOT_EVALUATED
        unassigned[key] = unassigned.get(key, 0) + 1

    counts = SE.player_shot_counts(records, names)
    return {
        "service_version": SERVICE_VERSION,
        "match_events": len(labelled),
        "player_attributed": len(attributed),
        "unassigned": sum(unassigned.values()),
        "unassigned_breakdown": [
            {"reason": key, "count": unassigned[key],
             "display": key.replace("_", " ").lower()}
            for key in sorted(unassigned)],
        "player_rows": counts["rows"],
        "relationship": (
            "MATCH EVENTS is read from the events themselves. PLAYER-ATTRIBUTED and "
            "UNASSIGNED partition them; the per-player rows are not added together to "
            "produce the match total."),
        "not_validated": NOT_VALIDATED_NOTE,
    }


# ==================================================================== taxonomy audit
def taxonomy_audit(records: Optional[Sequence[dict]] = None) -> List[Dict[str, Any]]:
    """
    Every label the taxonomy knows, with the state it is actually in for this analysis.

    Read from the taxonomy through `stroke_service`, which already owns that read. The
    three undeclared serve subtypes are included precisely because they are absent: a
    reader who has heard of a flick serve needs to see that the system has not.
    """
    declared = STK.declared_labels()
    rows = []
    for label in sorted(declared) + list(STK.UNDECLARED_SERVE_SUBTYPES):
        gate = STK.evaluate(label, records)
        rows.append({
            "label": label,
            "display": label.replace("_", " ").title(),
            "declared": label in declared,
            "taxonomy_status": declared.get(label, STK.NOT_DECLARED),
            "gate": gate["gate"],
            "reason": gate["reason"],
            "active": gate["gate"] == STK.DECLARED_ACTIVE,
        })
    return rows


# ==================================================================== summary
def audit_summary(records: Optional[Sequence[dict]] = None,
                  analysis_id: Optional[str] = None,
                  names: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """
    The audit rolled up per state, for a reader who wants the shape before the detail.

    Every bucket is a count of events in a state the pipeline declared. None is a share,
    a score or a rate: dividing two of these would produce a number no layer publishes.
    """
    rows = audit(records, analysis_id, names)
    def tally(field):
        out: Dict[str, int] = {}
        for row in rows:
            key = str(row.get(field))
            out[key] = out.get(key, 0) + 1
        return out

    gates: Dict[str, int] = {}
    for row in rows:
        key = row["blocking_gate"]["gate"]
        gates[key] = gates.get(key, 0) + 1

    complete = [r for r in rows if r["feature_completeness_ratio"] == 1.0]
    return {
        "service_version": SERVICE_VERSION,
        "analysis_id": analysis_id,
        "events": len(rows),
        "attribution": tally("attribution_status"),
        "evidence_levels": tally("attribution_evidence_level"),
        "trajectory": tally("trajectory_status"),
        "features": tally("feature_status"),
        "labels": tally("label"),
        "scopes": tally("scope"),
        "blocking_gates": gates,
        "complete_feature_bundles": len(complete),
        "validation_state": "NOT_VALIDATED",
        "not_validated": NOT_VALIDATED_NOTE,
    }
