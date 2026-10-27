"""
Stroke label review workflow.

WHAT THIS IS
    The mechanism by which a REGISTERED badminton domain reviewer turns a candidate
    correspondence into an approved training label. It is the only path from
    `source_label` (what the BFMD authors wrote) to `approved_stroke_class` (what this
    project may train on).

WHAT IT REFUSES
    It cannot approve anything on its own. Every write requires a reviewer_id that is
    present in the runtime registry with a domain-decision role, and the registry is
    consulted live rather than trusted from an argument. With zero reviewers registered,
    every approval attempt raises.

    That refusal is the point. An approval workflow that can be driven by the process
    running it is not a review, it is a rubber stamp with extra steps.

USAGE
    python -m stroke_classification.label_review --status
    python -m stroke_classification.label_review --packet <candidate_id>
    python -m stroke_classification.label_review --approve <candidate_id> \
        --reviewer <reviewer_id> --class SMASH --confidence HIGH
"""
from __future__ import annotations

import argparse
import datetime
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

CANDIDATES = os.path.join(HERE, "TRAINING_CANDIDATES.jsonl")
MANIFEST = os.path.join(HERE, "APPROVED_LABEL_MANIFEST.json")
LABEL_VERSION = "approved_stroke_labels/1"

OUTCOMES = ("approved", "rejected", "ambiguous", "needs-review")
CONFIDENCE = ("HIGH", "MEDIUM", "LOW")


class ReviewRefused(Exception):
    """Raised when a review action is not permitted. Never caught internally."""


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _candidates() -> list:
    rows = []
    if not os.path.exists(CANDIDATES):
        return rows
    with io.open(CANDIDATES, encoding="utf-8") as fh:
        for line in fh:
            rec = json.loads(line)
            if not rec.get("_header"):
                rows.append(rec)
    return rows


def _manifest() -> dict:
    if os.path.exists(MANIFEST):
        with io.open(MANIFEST, encoding="utf-8") as fh:
            return json.load(fh)
    return {"label_version": LABEL_VERSION, "generated_at": _now(),
            "approved": [], "rejected": [], "ambiguous": [], "needs_review": []}


def _save(doc: dict) -> None:
    doc["generated_at"] = _now()
    doc["approved_count"] = len(doc["approved"])
    with io.open(MANIFEST, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(doc, ensure_ascii=False, indent=1))


def registered_reviewer(reviewer_id: str) -> dict:
    """
    Resolve a reviewer from the LIVE registry, or refuse.

    The registry is read here rather than accepted as an argument, so a caller cannot
    supply their own idea of who is authorised.
    """
    from streamlit_app.services import domain_review_service as DR

    people = DR.domain_reviewers()
    match = [r for r in people if r.get("reviewer_id") == reviewer_id]
    if not match:
        raise ReviewRefused(
            f"reviewer {reviewer_id!r} is not registered with a domain-decision role. "
            f"Registered domain reviewers: {len(people)}. Register one with "
            f"domain_review_service.register_reviewer(reviewer_id, name_or_handle, "
            f"role, qualification_basis) before approving any label.")
    return match[0]


def approved_mapping(source_label: str) -> str:
    """The approved project class for a source label, or refuse."""
    path = os.path.join(HERE, "APPROVED_STROKE_LABEL_MAPPINGS.json")
    if not os.path.exists(path):
        raise ReviewRefused("no label-mapping record exists")
    with io.open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    for row in doc.get("mappings", []):
        if row["bfmd_source_label"] == source_label:
            if not row.get("mapping_approved"):
                raise ReviewRefused(
                    f"the mapping {source_label!r} -> "
                    f"{row.get('proposed_project_label')!r} is not approved "
                    f"(review_status={row.get('review_status')!r}). A reviewer must "
                    f"approve the mapping before a sample carrying this label can be "
                    f"approved.")
            return row["proposed_project_label"]
    raise ReviewRefused(f"source label {source_label!r} has no mapping record")


def evidence_packet(candidate_id: str) -> dict:
    """Everything a reviewer needs to judge one sample, and nothing predicted."""
    row = next((r for r in _candidates() if r["candidate_id"] == candidate_id), None)
    if row is None:
        raise ReviewRefused(f"unknown candidate {candidate_id!r}")
    return {
        "sample_id": candidate_id,
        "source_match_id": row["source_match_id"],
        "source_rally_key": row["source_rally_key"],
        "player_identifier": "UNAVAILABLE - project events carry a local track_id only; "
                             "no project-track to player mapping exists",
        "temporal_window": {
            "source_annotation_frame": row["source_contact_frame"],
            "production_event_frame": row["production_event_frame"],
            "frame_delta": row["frame_delta"],
        },
        "player_and_racket_movement": "see feature vector: player_geometry.*",
        "shuttle_trajectory": "see feature vector: shuttle_geometry.*, motion.*",
        "player_shuttle_relationship": "see court_geometry.player_court_* and "
                                       "shuttle_court_*",
        "racket_shuttle_relationship": "evidence_raw.gap_over_racket_diagonal in the "
                                       "source record",
        "court_position": "see court_geometry.*",
        "feature_record_id": row["feature_record_id"],
        "feature_completeness": row["feature_completeness"],
        "feature_schema_version": row["feature_schema_version"],
        "event_status": row["event_status"],
        "match_type": row["match_type"],
        "source_label_UNAPPROVED": row["source_label"],
        "mapping_status": row["mapping_status"],
        "what_is_deliberately_not_shown": (
            "No model prediction and no proposed answer. A reviewer shown a default "
            "tends to ratify it, and the record would then look like independent "
            "evidence while carrying none."),
    }


def record(candidate_id: str, outcome: str, reviewer_id: str,
           stroke_class: str = None, confidence: str = None,
           rationale: str = None) -> dict:
    """Record one review outcome. Approval requires a registered reviewer AND a mapping."""
    if outcome not in OUTCOMES:
        raise ReviewRefused(f"outcome must be one of {OUTCOMES}")
    packet = evidence_packet(candidate_id)
    reviewer = registered_reviewer(reviewer_id)

    entry = {
        "sample_id": candidate_id,
        "source_match_id": packet["source_match_id"],
        "source_rally_key": packet["source_rally_key"],
        "player_identifier": packet["player_identifier"],
        "temporal_window": packet["temporal_window"],
        "outcome": outcome,
        "reviewer_id": reviewer["reviewer_id"],
        "reviewer_role": reviewer["reviewer_role"],
        "qualification_basis": reviewer["qualification_basis"],
        "approved_at": _now(),
        "evidence_references": {
            "feature_record_id": packet["feature_record_id"],
            "feature_schema_version": packet["feature_schema_version"],
            "source_label_UNAPPROVED": packet["source_label_UNAPPROVED"],
        },
        "confidence": confidence,
        "label_version": LABEL_VERSION,
        "rationale": rationale,
    }
    if outcome == "approved":
        if confidence not in CONFIDENCE:
            raise ReviewRefused(f"confidence must be one of {CONFIDENCE}")
        target = approved_mapping(packet["source_label_UNAPPROVED"])
        if stroke_class and stroke_class != target:
            raise ReviewRefused(
                f"stroke_class {stroke_class!r} disagrees with the approved mapping "
                f"{target!r}")
        entry["approved_stroke_class"] = target

    doc = _manifest()
    bucket = {"approved": "approved", "rejected": "rejected",
              "ambiguous": "ambiguous", "needs-review": "needs_review"}[outcome]
    doc[bucket] = [x for x in doc[bucket] if x["sample_id"] != candidate_id]
    doc[bucket].append(entry)
    _save(doc)
    return entry


def status() -> dict:
    from streamlit_app.services import domain_review_service as DR

    doc = _manifest()
    return {
        "candidates_available_for_review": len(_candidates()),
        "registered_domain_reviewers": len(DR.domain_reviewers()),
        "approved": len(doc["approved"]),
        "rejected": len(doc["rejected"]),
        "ambiguous": len(doc["ambiguous"]),
        "needs_review": len(doc["needs_review"]),
        "label_version": LABEL_VERSION,
        "can_approve": bool(DR.domain_reviewers()),
        "blocker": (None if DR.domain_reviewers() else
                    "no reviewer with role BADMINTON_DOMAIN_REVIEWER or "
                    "APPROVING_AUTHORITY is registered"),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--packet")
    ap.add_argument("--approve")
    ap.add_argument("--reject")
    ap.add_argument("--reviewer")
    ap.add_argument("--class", dest="stroke_class")
    ap.add_argument("--confidence", choices=CONFIDENCE)
    ap.add_argument("--rationale")
    a = ap.parse_args(argv)

    if a.status:
        print(json.dumps(status(), indent=1))
        return 0
    if a.packet:
        print(json.dumps(evidence_packet(a.packet), indent=1))
        return 0
    for cid, outcome in ((a.approve, "approved"), (a.reject, "rejected")):
        if cid:
            if not a.reviewer:
                print("--reviewer is required", file=sys.stderr)
                return 2
            try:
                print(json.dumps(record(cid, outcome, a.reviewer, a.stroke_class,
                                        a.confidence, a.rationale), indent=1))
                return 0
            except ReviewRefused as exc:
                print(f"REFUSED: {exc}", file=sys.stderr)
                return 1
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
