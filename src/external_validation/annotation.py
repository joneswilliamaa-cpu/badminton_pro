"""
Human ground truth for external validation.

* Only a reviewer in config/reviewer_registry.json, ACTIVE, whose scope includes
  "external_validation_annotation" may annotate. No reviewer and no scope is ever invented.
* Labels are EXACTLY one of the 9 production classes or UNCERTAIN / NOT_A_STROKE /
  INSUFFICIENT_EVIDENCE. Anything else - "Serve", "Lob", "Push", "Block", "Kill", "Net Kill",
  "Forehand", "Backhand", a typo - is refused, never mapped: an unsupported stroke is recorded as
  UNCERTAIN or NOT_A_STROKE with a note.
* A GENERIC serve (subtype not evident) can never become High / Flick / Low Serve: it must be
  labelled UNCERTAIN or INSUFFICIENT_EVIDENCE with serve_flag GENERIC_SERVE.
* Ground truth and inference input are SEPARATE files. Inference receives only
  INFERENCE_FIELDS (event id, video, contact frame, hitter side) - never a label.
"""
from __future__ import annotations

import dataclasses
import json
import os
from typing import Dict, List, Optional

from src.external_validation import common as K

SCOPE = "external_validation_annotation"
REGISTRY = os.path.join(K.ROOT, "config", "reviewer_registry.json")
SCHEMA = "external_validation_ground_truth/1"
TOOL = "streamlit_app/external_validation_annotation_app.py"
CONFIDENCE = ("HIGH", "MEDIUM", "LOW")
SIDES = ("near", "far")
SERVE_FLAGS = ("NOT_A_SERVE", "SUBTYPE_CONFIRMED", "GENERIC_SERVE")
SERVES = ("High Serve", "Flick Serve", "Low Serve")
INFERENCE_FIELDS = ("event_id", "validation_video_id", "contact_frame", "hitter_side")
LOCKED_DIR = os.path.join(K.VAL_DIR, "locked")
INFERENCE_EVENTS = os.path.join(LOCKED_DIR, "inference_events.jsonl")   # what inference reads
# names a reviewer might type that are NOT production classes - refused, never mapped
UNSUPPORTED = ("Serve", "Generic Serve", "Lob", "Push", "Block", "Kill", "Net Kill",
               "Forehand", "Backhand", "Short Serve", "Long Serve", "Flat Serve", "High Clear",
               "Drop Shot", "Jump Smash", "Net Return")


class AnnotationError(ValueError):
    pass


@dataclasses.dataclass(frozen=True)
class InferenceEvent:
    """The ONLY thing inference ever sees about an event. Deliberately has no label field."""
    event_id: str
    validation_video_id: str
    contact_frame: int
    hitter_side: str


def reviewers(path: str = REGISTRY) -> List[Dict]:
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        return json.load(fh).get("reviewers", [])


def authorised(reviewer_id: str, registry: Optional[List[Dict]] = None) -> Dict:
    regs = registry if registry is not None else reviewers()
    r = [x for x in regs if x.get("reviewer_id") == reviewer_id]
    if not r:
        raise AnnotationError("%r is not in config/reviewer_registry.json" % reviewer_id)
    r = r[0]
    if r.get("status") != "ACTIVE":
        raise AnnotationError("reviewer %r is not ACTIVE" % reviewer_id)
    if SCOPE not in (r.get("scope") or []):
        raise AnnotationError("reviewer %r has no %r scope - only the registry owner can add "
                              "it" % (reviewer_id, SCOPE))
    return r


def validate_label(label: str, serve_flag: str) -> None:
    if label not in K.ALLOWED_LABELS:
        hint = " (an unsupported stroke type: label it UNCERTAIN or NOT_A_STROKE with a note)" \
            if label in UNSUPPORTED else ""
        raise AnnotationError("%r is not an allowed label%s - allowed: %s" % (
            label, hint, ", ".join(K.ALLOWED_LABELS)))
    if serve_flag not in SERVE_FLAGS:
        raise AnnotationError("serve_flag must be one of %s" % (SERVE_FLAGS,))
    if serve_flag == "GENERIC_SERVE" and label not in ("UNCERTAIN", "INSUFFICIENT_EVIDENCE",
                                                       "REVIEW_REQUIRED"):
        raise AnnotationError("a GENERIC serve cannot be given %r: a serve subtype needs "
                              "subtype evidence - label it UNCERTAIN, INSUFFICIENT_EVIDENCE or "
                              "REVIEW_REQUIRED" % label)
    if label in SERVES and serve_flag != "SUBTYPE_CONFIRMED":
        raise AnnotationError("%r requires serve_flag SUBTYPE_CONFIRMED" % label)
    if serve_flag == "SUBTYPE_CONFIRMED" and label not in SERVES:
        raise AnnotationError("serve_flag SUBTYPE_CONFIRMED requires a serve subtype label")


def event_id(validation_video_id: str, contact_frame: int, side: Optional[str]) -> str:
    return "%s-f%07d-%s" % (validation_video_id, int(contact_frame), side or "na")


def record(validation_video_id: str, contact_frame: int, fps: float, hitter_side: Optional[str],
           label: str, confidence: str, reviewer_id: str, notes: str = "",
           serve_flag: str = "NOT_A_SERVE", player: Optional[str] = None,
           candidate_id: Optional[str] = None, frame_count: Optional[int] = None,
           store: str = K.GROUND_TRUTH, registry: Optional[List[Dict]] = None) -> Dict:
    authorised(reviewer_id, registry)
    validate_label(label, serve_flag)
    if confidence not in CONFIDENCE:
        raise AnnotationError("confidence must be one of %s" % (CONFIDENCE,))
    cf = int(contact_frame)
    if cf < 0 or (frame_count is not None and cf >= frame_count):
        raise AnnotationError("contact frame %d is outside the video" % cf)
    if label in K.PRODUCTION_CLASSES and hitter_side not in SIDES:
        raise AnnotationError("a stroke label needs the hitter side (near / far)")
    if os.path.exists(LOCK_FLAG()):
        raise AnnotationError("the validation set is LOCKED - labels may not change")
    rec = {"schema": SCHEMA, "validation_video_id": validation_video_id,
           "event_id": event_id(validation_video_id, cf, hitter_side), "frame": cf,
           "contact_frame": cf, "timestamp_s": round(cf / fps, 3) if fps else None,
           "hitter_side": hitter_side, "player": player, "ground_truth_class": label,
           "serve_flag": serve_flag, "confidence": confidence, "reviewer": reviewer_id,
           "notes": notes, "candidate_id": candidate_id, "source_label_shown": False,
           "model_prediction_shown": False, "annotated_at": K.now(), "tool": TOOL}
    os.makedirs(os.path.dirname(store), exist_ok=True)
    with open(store, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def withdraw(event_id: str, reviewer_id: str, reason: str, store: str = K.GROUND_TRUTH,
             registry: Optional[List[Dict]] = None) -> Dict:
    """Retract an event (append-only: the earlier record stays in the store, marked superseded)."""
    authorised(reviewer_id, registry)
    if os.path.exists(LOCK_FLAG()):
        raise AnnotationError("the validation set is LOCKED - invalidate the lock first")
    if not reason.strip():
        raise AnnotationError("a withdrawal needs a reason")
    prev = [r for r in K.jl(store) if r["event_id"] == event_id]
    if not prev:
        raise AnnotationError("no event %s" % event_id)
    rec = dict(prev[-1], withdrawn=True, withdrawn_by=reviewer_id, withdrawn_reason=reason,
               annotated_at=K.now())
    with open(store, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def LOCK_FLAG() -> str:
    return os.path.join(LOCKED_DIR, "LOCKED")


def ground_truth(store: str = K.GROUND_TRUTH) -> List[Dict]:
    """Latest record per event (re-annotation before the lock replaces); withdrawn removed."""
    last = {}
    for r in K.jl(store):
        last[r["event_id"]] = r
    return [r for r in last.values() if not r.get("withdrawn")]


def strip_for_inference(gt: List[Dict]) -> List[InferenceEvent]:
    """The ONE place ground truth is turned into inference input: labels are dropped here."""
    out = []
    for r in gt:
        if r.get("hitter_side") not in SIDES:
            continue                     # nothing to classify without a hitter
        out.append(InferenceEvent(event_id=r["event_id"],
                                  validation_video_id=r["validation_video_id"],
                                  contact_frame=int(r["contact_frame"]),
                                  hitter_side=r["hitter_side"]))
    return out


def write_inference_events(events: List[InferenceEvent], path: str = INFERENCE_EVENTS) -> str:
    K.write_jsonl(path, [dataclasses.asdict(e) for e in events])
    return path


def read_inference_events(path: str = INFERENCE_EVENTS) -> List[InferenceEvent]:
    out = []
    for r in K.jl(path):
        extra = set(r) - set(INFERENCE_FIELDS)
        if extra:
            raise AnnotationError("inference input carries forbidden fields %s" % sorted(extra))
        out.append(InferenceEvent(**r))
    return out
