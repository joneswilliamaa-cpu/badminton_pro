"""
PHASE 5C - human contact annotation for High Serve.

A High Serve candidate carries an explicit source label and an INTERVAL, but no contact frame.
The only automatic contact estimator failed its validation, so the contact must come from a
person. This service is the only way a contact frame enters the High Serve path.

WHAT IT GUARANTEES
    - Every saved contact is a human decision: `contact_frame_source` is always "HUMAN", the
      reviewer must be ACTIVE in config/reviewer_registry.json, and there is NO function that
      approves an automatic suggestion. The suggestion is stored for audit only.
    - Nothing is overwritten: the store is append-only JSONL. The latest record per event wins;
      the history stays.
    - The frame must lie inside the source interval; a frame outside it is refused.
    - The 13 regression examples (the same serve annotated by ShuttleSet on a frame-identical
      broadcast) keep their reference hidden until the reviewer has saved; the agreement is
      computed afterwards.
"""
from __future__ import annotations

import datetime
import io
import json
import os
from typing import Any, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
QUEUE = os.path.join(ROOT, "reports", "phase5c", "high_serve_queue.json")
SUGGESTIONS = os.path.join(ROOT, "reports", "phase5c", "high_serve_suggestions.json")
VIDEO_IDENTITY = os.path.join(ROOT, "reports", "phase5c", "video_identity.json")
STORE = os.environ.get("HIGH_SERVE_CONTACT_STORE") or os.path.join(
    ROOT, "data", "annotations", "high_serve_contact", "annotations.jsonl")
SCHEMA_VERSION = "high_serve_contact/1"

HUMAN = "HUMAN"
CONFIRMED = "CONTACT_CONFIRMED"
CONFIRMED_ALIASES = ("CONTACT_CONFIRMED", "CONFIRMED")   # "CONFIRMED" was the 5C spelling
CONTACT_UNCERTAIN = "CONTACT_UNCERTAIN"
REJECTED = "REJECTED"
AUTOMATIC_SUGGESTION = "AUTOMATIC_SUGGESTION"
CONFIDENCE = ("HIGH", "MEDIUM", "LOW")
# The contact exists but cannot be seen with confidence -> CONTACT_UNCERTAIN.
UNCERTAIN_REASONS = ("CONTACT_NOT_VISIBLE", "CONTACT_OCCLUDED", "CAMERA_CUT_AT_SERVE", "OTHER")
# The candidate itself is wrong -> REJECTED.
REJECT_REASONS = ("NOT_A_SERVE", "NOT_A_HIGH_SERVE", "INTERVAL_DOES_NOT_CONTAIN_SERVE")
REJECTION_REASONS = UNCERTAIN_REASONS + REJECT_REASONS
# The registry has no dedicated contact scope today; serve-subtype reviewers are the people
# already trusted with serves. Recorded on every record so it can be tightened later.
ACCEPTED_SCOPES = ("serve_contact_annotation", "serve_subtype_annotation")


class AnnotationError(ValueError):
    """A save the service refuses. The message says why."""


def _load(path, default=None):
    if not os.path.exists(path):
        return default
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def active_reviewers() -> List[dict]:
    from streamlit_app.services.manual_stroke_annotation_service import active_reviewers as ar
    return ar()


def reviewer(annotator_id: str, reviewers: Optional[List[dict]] = None) -> dict:
    """The ACTIVE registry entry for this id, with a serve scope. Otherwise refuse."""
    for r in (active_reviewers() if reviewers is None else reviewers):
        if r.get("reviewer_id") == annotator_id and r.get("status") == "ACTIVE":
            scope = [s for s in (r.get("scope") or []) if s in ACCEPTED_SCOPES]
            if not scope:
                raise AnnotationError("%s is ACTIVE but has no serve annotation scope"
                                      % annotator_id)
            return dict(r, accepted_scope=scope[0])
    raise AnnotationError("annotator %r is not an ACTIVE reviewer in config/reviewer_registry."
                          "json; a contact with no registered reviewer is not a human decision"
                          % (annotator_id,))


def load_queue(path: str = QUEUE) -> List[dict]:
    return (_load(path, {}) or {}).get("candidates", [])


def suggestions(path: str = SUGGESTIONS) -> Dict[str, dict]:
    return (_load(path, {}) or {}).get("suggestions", {})


def video_identity(path: str = VIDEO_IDENTITY) -> Dict[str, dict]:
    return (_load(path, {}) or {}).get("videos", {})


def history(store: str = None) -> List[dict]:
    store = store or STORE
    if not os.path.exists(store):
        return []
    out = []
    with io.open(store, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                out.append(json.loads(line))
    return out


def latest(store: str = None) -> Dict[str, dict]:
    """The most recent record per event (append-only store; earlier records are history)."""
    out = {}
    for r in history(store):
        out[r["event_id"]] = r
    return out


def _candidate(event_id, queue):
    c = next((q for q in queue if q["event_id"] == event_id), None)
    if c is None:
        raise AnnotationError("unknown event %r" % event_id)
    return c


def _append(record, store):
    store = store or STORE
    os.makedirs(os.path.dirname(store), exist_ok=True)
    with io.open(store, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def _base(c, annotator, ids):
    vid = ids.get(c["video_path"]) or {}
    return {
        "schema_version": SCHEMA_VERSION,
        "event_id": c["event_id"],
        "video_sha256": vid.get("sha256") or c.get("video_lfs_sha256"),
        "dataset": c["dataset"],
        "source_label": c["source_label"],
        "stroke_class": "high_serve",
        "stroke_display": "High Serve",
        "source_interval_start": c["interval"][0],
        "source_interval_end": c["interval"][1],
        "annotator_id": annotator["reviewer_id"],
        "annotator_role": annotator.get("role"),
        "annotator_scope": annotator["accepted_scope"],
        "annotation_timestamp": _now(),
        "provenance": dict(c.get("provenance") or {}, video_path=c["video_path"],
                           queue=os.path.relpath(QUEUE, ROOT).replace("\\", "/")),
    }


def record_contact(event_id: str, contact_frame: int, annotator_id: str, confidence: str,
                   notes: str = "", queue: Optional[List[dict]] = None, store: str = None,
                   reviewers: Optional[List[dict]] = None,
                   suggestion: Optional[dict] = None) -> dict:
    """Save a HUMAN-marked contact. Refuses anything that is not one."""
    queue = load_queue() if queue is None else queue
    c = _candidate(event_id, queue)
    annotator = reviewer(annotator_id, reviewers)
    if confidence not in CONFIDENCE:
        raise AnnotationError("confidence must be one of %s" % (CONFIDENCE,))
    if isinstance(contact_frame, bool) or not isinstance(contact_frame, int):
        raise AnnotationError("contact_frame must be an integer frame number")
    lo, hi = c["interval"]
    if not (lo <= contact_frame <= hi):
        raise AnnotationError("frame %d is outside the source interval %d-%d; mark a contact "
                              "inside it, or reject the candidate" % (contact_frame, lo, hi))
    sug = suggestion if suggestion is not None else suggestions().get(event_id) or {}
    rec = _base(c, annotator, video_identity())
    rec.update({
        "contact_frame": contact_frame,
        "contact_frame_source": HUMAN,
        "contact_annotation_status": CONFIRMED,
        "confidence": confidence,
        "rejection_reason": None,
        "notes": notes or "",
        "automatic_suggestion": {"frame": sug.get("frame"), "label": AUTOMATIC_SUGGESTION,
                                 "method": sug.get("method"), "used_as_contact": False},
        "matches_automatic_suggestion": (None if sug.get("frame") is None
                                         else contact_frame == sug.get("frame")),
    })
    ref = c.get("regression_reference")
    if ref:
        rec["regression"] = {"reference_frame": ref["shuttleset_contact_frame"],
                             "delta": contact_frame - ref["shuttleset_contact_frame"],
                             "reference_revealed_after_save": True}
    return _append(rec, store)


def record_rejection(event_id: str, reason: str, annotator_id: str, notes: str = "",
                     queue: Optional[List[dict]] = None, store: str = None,
                     reviewers: Optional[List[dict]] = None) -> dict:
    """Save a HUMAN decision that the contact cannot be confidently determined."""
    queue = load_queue() if queue is None else queue
    c = _candidate(event_id, queue)
    annotator = reviewer(annotator_id, reviewers)
    if reason not in REJECTION_REASONS:
        raise AnnotationError("reason must be one of %s" % (REJECTION_REASONS,))
    rec = _base(c, annotator, video_identity())
    rec.update({"contact_frame": None, "contact_frame_source": HUMAN,
                "contact_annotation_status": (REJECTED if reason in REJECT_REASONS
                                              else CONTACT_UNCERTAIN), "confidence": None,
                "rejection_reason": reason, "notes": notes or ""})
    return _append(rec, store)


def confirmed_contacts(store: str = None) -> Dict[str, dict]:
    """Only records a pipeline may build from: latest, CONFIRMED, HUMAN, with a frame."""
    out = {}
    for eid, r in latest(store).items():
        if r.get("contact_annotation_status") in CONFIRMED_ALIASES \
                and r.get("contact_frame_source") == HUMAN \
                and isinstance(r.get("contact_frame"), int) and r.get("annotator_id"):
            out[eid] = r
    return out
