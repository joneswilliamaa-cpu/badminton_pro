"""
The serve-subtype human annotation store: who labelled what, from which frame, and why.

WHAT THIS EXISTS TO MAKE POSSIBLE
    Not "get the model trained". The 833 undifferentiated BFMD serves already have complete
    media; what they lack is a person's judgement and a record of it. This module's job is
    that every approved example can answer, without argument:

        who labelled it, what did they label, which video, which match, which frame,
        when, why, what was the original label, what policy allowed it

    An example that cannot answer those stays blocked. That is the whole design.

WHAT IT REFUSES
    * A decision from a reviewer who is not in the registry. Not a warning - a refusal.
    * A label outside the five canonical ones.
    * UNCERTAIN promoted into a production class. Uncertain is an outcome, not a gap to
      be filled later by whoever is tidying up.
    * Overwriting history. The audit log is append-only; a reviewer who changes their mind
      leaves both decisions behind.
    * Guessing a subtype from trajectory, height, speed, pose or a model. Nothing in this
      module reads any of those, which is the only reliable way to not use them.

MEDIA IS REFERENCED, NEVER COPIED
    Records carry `source_video_path`, `frame_id` and a frame window. The 12.4 GB of
    broadcast footage stays where it is.
"""
from __future__ import annotations

import datetime
import io
import json
import os
import sys
from typing import Any, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

SERVICE_VERSION = "serve_annotation_service/1"

# ---------------------------------------------------------------- the five labels
# The brief's example list contains "flick_serve" twice and says so. These five are the
# canonical set; duplication is not merely tidied away, it is asserted against in
# `validate_allowed_labels`, because a duplicated option in a review UI is a real way to
# record two different meanings under one name.
HIGH_SERVE = "high_serve"
FLICK_SERVE = "flick_serve"
LOW_SERVE = "low_serve"
UNCERTAIN = "uncertain"
NOT_A_SERVE = "not_a_serve"
ALLOWED_LABELS = (HIGH_SERVE, FLICK_SERVE, LOW_SERVE, UNCERTAIN, NOT_A_SERVE)

# Only these three may ever become positive training examples.
TRAINING_LABELS = (HIGH_SERVE, FLICK_SERVE, LOW_SERVE)

# Statuses a record can hold.
PENDING = "PENDING"
APPROVED = "APPROVED"
REJECTED = "REJECTED"
UNCERTAIN_STATUS = "UNCERTAIN"
REVIEW_BLOCKED = "REVIEW_BLOCKED"
STATUSES = (PENDING, APPROVED, REJECTED, UNCERTAIN_STATUS, REVIEW_BLOCKED)

# label -> the status a decision on it produces
LABEL_STATUS = {
    HIGH_SERVE: APPROVED,
    FLICK_SERVE: APPROVED,
    LOW_SERVE: APPROVED,
    UNCERTAIN: UNCERTAIN_STATUS,
    NOT_A_SERVE: REJECTED,
}

REGISTRY_PATH = os.path.join(ROOT, "config", "reviewer_registry.json")
POLICY_PATH = os.path.join(ROOT, "config", "stroke_annotation_policy.json")
CANDIDATES_PATH = os.path.join(ROOT, "reports",
                               "serve_subtype_annotation_candidates.json")
REVIEW_ROOT = os.path.join(ROOT, "data", "stroke_review", "serve_subtypes")
AUDIT_PATH = os.path.join(ROOT, "reports", "serve_annotation_audit.jsonl")
PROVENANCE_PATH = os.path.join(ROOT, "reports", "serve_annotation_provenance.json")

STATUS_DIR = {
    PENDING: "pending",
    APPROVED: "approved",
    REJECTED: "rejected",
    UNCERTAIN_STATUS: "uncertain",
    REVIEW_BLOCKED: "pending",     # still awaiting work, just not reviewable yet
}


class AnnotationError(RuntimeError):
    """A decision that must not be recorded. Never caught and defaulted away."""


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _read_json(path, default=None):
    try:
        with io.open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except Exception:                                                # noqa: BLE001
        return default


# ---------------------------------------------------------------- registry + policy
def registry() -> Dict[str, Any]:
    found = _read_json(REGISTRY_PATH) or {}
    reviewers = [r for r in (found.get("reviewers") or [])
                 if str(r.get("status", "")).upper() == "ACTIVE"]
    found["active_reviewers"] = reviewers
    # The state is DERIVED from the list, never trusted from the file. A file that says
    # ACTIVE with an empty list would otherwise unblock the gate by assertion.
    found["reviewer_registry_state"] = "ACTIVE" if reviewers else "EMPTY"
    return found


def reviewer(reviewer_id: str) -> Optional[Dict[str, Any]]:
    for row in registry().get("active_reviewers") or []:
        if row.get("reviewer_id") == reviewer_id:
            return row
    return None


def policy() -> Dict[str, Any]:
    found = _read_json(POLICY_PATH) or {}
    found.setdefault("existing_bfmd_flick_serve_policy", "REVIEW_REQUIRED")
    found.setdefault("policy_version", "stroke_annotation_policy/1")
    found.setdefault("independent_review_percentage", None)
    return found


def validate_allowed_labels(labels) -> None:
    """Five distinct labels. A duplicate is an error, not a cosmetic issue."""
    listed = list(labels)
    if len(listed) != len(set(listed)):
        raise AnnotationError("the allowed-label list contains a duplicate: %s" % listed)
    if set(listed) != set(ALLOWED_LABELS):
        raise AnnotationError("allowed labels must be exactly %s, got %s"
                              % (list(ALLOWED_LABELS), listed))


# ---------------------------------------------------------------- the event records
def _record_path(event_id: str, status: str) -> str:
    safe = event_id.replace(":", "__").replace("/", "_").replace("\\", "_")
    return os.path.join(REVIEW_ROOT, STATUS_DIR[status], safe + ".json")


def _blank_record(candidate: Dict[str, Any]) -> Dict[str, Any]:
    window = candidate.get("frame_range") or [None, None]
    return {
        "event_id": candidate["annotation_id"],
        "match_id": candidate.get("match_id"),
        "source_video": candidate.get("source_video"),
        "source_video_id": (os.path.basename(candidate["source_video"])[:-4]
                            if candidate.get("source_video") else None),
        "frame_id": candidate.get("frame"),
        "timestamp_seconds": (candidate.get("media") or {}).get("timestamp_seconds"),
        "source_fps": (candidate.get("media") or {}).get("fps"),
        "frame_window": {"start": window[0], "end": window[1]},
        "original_label": candidate.get("existing_label"),
        "reviewed_label": None,
        "allowed_labels": list(ALLOWED_LABELS),
        "reviewer_id": None,
        "review_timestamp": None,
        "secondary_reviewer_id": None,
        "secondary_reviewed_label": None,
        "agreement_status": "PENDING",
        "status": PENDING,
        "notes": "",
        "media_eligible": bool((candidate.get("media") or {}).get(
            "training_eligibility")),
        "policy_version": policy()["policy_version"],
        "service_version": SERVICE_VERSION,
    }


def candidates() -> List[Dict[str, Any]]:
    found = _read_json(CANDIDATES_PATH) or {}
    return list(found.get("candidates") or [])


def load_records() -> Dict[str, Dict[str, Any]]:
    """Every record on disk, keyed by event id, whatever status directory it is in."""
    out = {}
    for sub in set(STATUS_DIR.values()):
        folder = os.path.join(REVIEW_ROOT, sub)
        if not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            if not name.endswith(".json"):
                continue
            record = _read_json(os.path.join(folder, name))
            if record and record.get("event_id"):
                if record["event_id"] in out:
                    raise AnnotationError(
                        "duplicate event_id on disk: %s" % record["event_id"])
                out[record["event_id"]] = record
    return out


def materialise(limit: Optional[int] = None) -> Dict[str, int]:
    """
    Write a PENDING record for every candidate that does not have one yet.

    Idempotent: an existing record is never overwritten, so re-running this after a
    review session cannot erase a decision.
    """
    for sub in set(STATUS_DIR.values()):
        os.makedirs(os.path.join(REVIEW_ROOT, sub), exist_ok=True)
    existing = load_records()
    created = 0
    seen = set()
    for candidate in candidates():
        event_id = candidate["annotation_id"]
        if event_id in seen:
            raise AnnotationError("duplicate event_id in candidates: %s" % event_id)
        seen.add(event_id)
        if event_id in existing:
            continue
        record = _blank_record(candidate)
        if not record["media_eligible"]:
            record["status"] = REVIEW_BLOCKED
            record["notes"] = "media not eligible; see the candidate manifest"
        path = _record_path(event_id, record["status"])
        io.open(path, "w", encoding="utf-8").write(
            json.dumps(record, indent=1, ensure_ascii=False, default=str))
        created += 1
        if limit and created >= limit:
            break
    return {"created": created, "existing": len(existing), "total": len(seen)}


# ---------------------------------------------------------------- deciding
def _append_audit(entry: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(AUDIT_PATH), exist_ok=True)
    with io.open(AUDIT_PATH, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")


def record_decision(event_id: str, label: str, reviewer_id: str,
                    notes: str = "", secondary: bool = False) -> Dict[str, Any]:
    """
    Record one reviewer's decision, or refuse it.

    Refusals are exceptions rather than return values on purpose: a caller that ignores a
    return value would otherwise record nothing and report success.
    """
    if label not in ALLOWED_LABELS:
        raise AnnotationError("%r is not an allowed review label; allowed: %s"
                              % (label, list(ALLOWED_LABELS)))
    who = reviewer(reviewer_id)
    if who is None:
        raise AnnotationError(
            "reviewer %r is not registered and ACTIVE in config/reviewer_registry.json. "
            "A decision without an attributable reviewer is not evidence." % reviewer_id)
    if "serve_subtype_annotation" not in (who.get("scope") or []):
        raise AnnotationError(
            "reviewer %r is registered but not scoped to serve_subtype_annotation"
            % reviewer_id)

    records = load_records()
    record = records.get(event_id)
    if record is None:
        raise AnnotationError("no review record for %r; run materialise() first"
                              % event_id)
    if record["status"] == REVIEW_BLOCKED:
        raise AnnotationError(
            "%s is REVIEW_BLOCKED (%s) and may not be labelled until its media is usable"
            % (event_id, record.get("notes")))

    old_status, old_label = record["status"], record.get("reviewed_label")
    stamp = _now()

    if secondary:
        record["secondary_reviewer_id"] = reviewer_id
        record["secondary_reviewed_label"] = label
        if record.get("reviewed_label") is None:
            record["agreement_status"] = "PENDING"
        else:
            record["agreement_status"] = (
                "AGREE" if label == record["reviewed_label"] else "DISAGREE")
    else:
        record["reviewed_label"] = label
        record["reviewer_id"] = reviewer_id
        record["review_timestamp"] = stamp
        record["status"] = LABEL_STATUS[label]
        if record.get("secondary_reviewed_label"):
            record["agreement_status"] = (
                "AGREE" if label == record["secondary_reviewed_label"] else "DISAGREE")
    if notes:
        record["notes"] = notes
    record["policy_version"] = policy()["policy_version"]

    # move the file into the directory its new status names
    for status in set(STATUS_DIR.values()):
        stale = os.path.join(REVIEW_ROOT, status,
                             event_id.replace(":", "__") + ".json")
        if os.path.exists(stale):
            os.remove(stale)
    path = _record_path(event_id, record["status"])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    io.open(path, "w", encoding="utf-8").write(
        json.dumps(record, indent=1, ensure_ascii=False, default=str))

    _append_audit({
        "event_id": event_id,
        "reviewer_id": reviewer_id,
        "secondary": bool(secondary),
        "old_status": old_status,
        "new_status": record["status"],
        "old_label": old_label,
        "new_label": label,
        "timestamp": stamp,
        "reason": notes or "(no note given)",
        "policy_version": record["policy_version"],
        "service_version": SERVICE_VERSION,
    })
    return record


# ---------------------------------------------------------------- reporting
def status_counts() -> Dict[str, int]:
    counts = {status: 0 for status in STATUSES}
    for record in load_records().values():
        counts[record.get("status", PENDING)] = counts.get(
            record.get("status", PENDING), 0) + 1
    return counts


def distribution() -> Dict[str, Any]:
    """Per reviewed label, with the matches and videos it is represented by."""
    records = load_records().values()
    total = len(records) or 1
    rows = {}
    for label in list(ALLOWED_LABELS) + ["pending"]:
        if label == "pending":
            subset = [r for r in records if r.get("reviewed_label") is None]
        else:
            subset = [r for r in records if r.get("reviewed_label") == label]
        rows[label] = {
            "count": len(subset),
            "percentage": round(100.0 * len(subset) / total, 2),
            "matches_represented": len({r.get("match_id") for r in subset}),
            "videos_represented": len({r.get("source_video_id") for r in subset}),
        }
    return {"total_records": len(records), "labels": rows,
            "service_version": SERVICE_VERSION}


def match_distribution() -> Dict[str, Any]:
    records = load_records().values()
    matches = {}
    for record in records:
        match = record.get("match_id") or "UNKNOWN"
        row = matches.setdefault(match, {label: 0 for label in ALLOWED_LABELS})
        row.setdefault("pending", 0)
        label = record.get("reviewed_label")
        if label is None:
            row["pending"] += 1
        else:
            row[label] = row.get(label, 0) + 1
    return {"matches": matches, "match_count": len(matches)}


def trainable_examples() -> List[Dict[str, Any]]:
    """
    Only APPROVED records carrying one of the three positive labels.

    UNCERTAIN and NOT_A_SERVE are excluded here rather than at the caller, so no consumer
    can decide to include them.
    """
    out = []
    for record in load_records().values():
        if record.get("status") != APPROVED:
            continue
        if record.get("reviewed_label") not in TRAINING_LABELS:
            continue
        if not record.get("reviewer_id") or not record.get("review_timestamp"):
            continue
        out.append(record)
    return out


def provenance() -> Dict[str, Any]:
    """Every approved example, traceable end to end, plus what is missing."""
    approved = trainable_examples()
    required = ("reviewer_id", "review_timestamp", "source_video", "match_id",
                "original_label", "reviewed_label", "frame_id", "timestamp_seconds",
                "policy_version")
    complete, incomplete = [], []
    for record in approved:
        missing = [field for field in required if record.get(field) in (None, "")]
        entry = {field: record.get(field) for field in required}
        entry["event_id"] = record["event_id"]
        entry["frame_window"] = record.get("frame_window")
        if missing:
            entry["missing_fields"] = missing
            incomplete.append(entry)
        else:
            complete.append(entry)
    return {
        "provenance_version": "serve_annotation_provenance/1",
        "generated_at": _now(),
        "policy": policy(),
        "reviewer_registry_state": registry()["reviewer_registry_state"],
        "required_fields": list(required),
        "approved_examples": len(approved),
        "provenance_complete": len(complete),
        "provenance_incomplete": len(incomplete),
        "examples": complete,
        "incomplete_examples": incomplete,
        "every_example_traceable": bool(approved) and not incomplete,
    }


def audit_entries() -> List[Dict[str, Any]]:
    if not os.path.exists(AUDIT_PATH):
        return []
    out = []
    with io.open(AUDIT_PATH, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except Exception:                                    # noqa: BLE001
                    continue
    return out


def agreement() -> Dict[str, Any]:
    """
    Inter-reviewer agreement, or an honest refusal to compute it.

    With one reviewer there is nothing to agree with, and reporting 100% agreement in that
    case would be arithmetically true and completely misleading.
    """
    records = list(load_records().values())
    doubly = [r for r in records if r.get("secondary_reviewed_label")]
    reviewers = {r.get("reviewer_id") for r in records if r.get("reviewer_id")}
    if len(reviewers) < 2 or not doubly:
        return {"status": "NOT_ESTABLISHED",
                "independent_review_percentage": policy().get(
                    "independent_review_percentage"),
                "reason": ("fewer than two reviewers have recorded a decision, so "
                           "agreement is undefined rather than unknown"),
                "doubly_reviewed": len(doubly),
                "distinct_reviewers": len(reviewers)}
    agree = sum(1 for r in doubly if r.get("agreement_status") == "AGREE")
    return {
        "status": "MEASURED",
        "doubly_reviewed": len(doubly),
        "agree": agree,
        "disagree": len(doubly) - agree,
        "agreement_rate": round(agree / float(len(doubly)), 4),
        "uncertain_rate": round(
            sum(1 for r in records if r.get("reviewed_label") == UNCERTAIN)
            / float(len(records) or 1), 4),
        "distinct_reviewers": len(reviewers),
    }


def annotation_complete() -> Dict[str, Any]:
    counts = status_counts()
    pending = counts.get(PENDING, 0) + counts.get(REVIEW_BLOCKED, 0)
    allowed = bool(policy().get("allow_pending_exclusion"))
    return {
        "annotation_complete": pending == 0 or allowed,
        "pending": counts.get(PENDING, 0),
        "review_blocked": counts.get(REVIEW_BLOCKED, 0),
        "pending_exclusion_policy": allowed,
        "note": ("annotation_complete requires pending == 0 unless a documented policy "
                 "explicitly allows pending examples to be excluded"),
    }
