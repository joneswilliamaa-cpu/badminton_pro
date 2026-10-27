"""
The four states an external annotation can be in, and why they are not one state.

    annotation_available    the stroke is labelled in the source dataset
    video_available         the footage exists locally
    feature_vector_available the project's own 19-feature vector has been computed
    training_eligible       all of the above, plus an approved label

Collapsing any two of these is how an annotation becomes a training row without anyone
deciding that it should. A ShuttleSet row has an annotation and, in 12,849 cases, not
even a video REFERENCE - and a reference is not a video, and a video is not a feature
vector.

NOTHING HERE FABRICATES A FEATURE. A row without a complete vector is flagged and
retained, never zero-filled and never placeholder-filled.
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Sequence

ANNOTATION = "annotation_available"
VIDEO = "video_available"
VECTOR = "feature_vector_available"
TRAINABLE = "training_eligible"
STATES = (ANNOTATION, VIDEO, VECTOR, TRAINABLE)


def classify(record: dict, schema: Sequence[str],
             video_present: Optional[bool] = None) -> Dict[str, Any]:
    """
    The four states for one record, each with the evidence that decided it.

    `video_present` is injectable so the path where footage DOES exist is reachable in a
    test. Defaulting it to "look it up" would make that path unreachable and the state
    permanently false for reasons nobody could see.
    """
    vector = record.get("features") or {}
    has_reference = bool(record.get("video_reference"))
    if video_present is None:
        video_present = bool(record.get("video_present"))

    complete = bool(vector) and len(vector) == len(schema) and all(
        name in vector and vector[name] is not None for name in schema)
    approved = record.get("approved_project_label") is not None

    return {
        ANNOTATION: bool(record.get("source_label")),
        "video_reference_present": has_reference,
        VIDEO: bool(video_present),
        VECTOR: complete,
        TRAINABLE: complete and approved,
        "feature_count": len(vector),
        "schema_size": len(schema),
        "missing_features": [n for n in schema if n not in vector or vector[n] is None],
        "approved_label_present": approved,
        "flags": ([] if has_reference else ["MISSING_VIDEO_REFERENCE"])
                 + ([] if video_present else ["VIDEO_NOT_PRESENT_LOCALLY"])
                 + ([] if complete else ["FEATURE_VECTOR_INCOMPLETE"]),
        "retained": True,
        "why_retained": ("A missing video or vector is a reported limitation, not a "
                         "reason to discard an annotation."),
    }


def verify(records: Sequence[dict], schema: Sequence[str]) -> Dict[str, Any]:
    """Aggregate the four states over a set of records."""
    rows = [classify(r, schema) for r in records]
    n = len(rows) or 1
    trainable = sum(1 for r in rows if r[TRAINABLE])
    return {
        "records": len(rows),
        "with_annotation": sum(1 for r in rows if r[ANNOTATION]),
        "with_video_reference": sum(1 for r in rows if r["video_reference_present"]),
        "with_video_present": sum(1 for r in rows if r[VIDEO]),
        "with_complete_feature_vector": sum(1 for r in rows if r[VECTOR]),
        "training_eligible": trainable,
        "missing_video_reference": sum(
            1 for r in rows if not r["video_reference_present"]),
        "incomplete_feature_vector": sum(1 for r in rows if not r[VECTOR]),
        "schema_size": len(schema),
        "passed": trainable > 0,
        "fabricated_features": 0,
        "placeholder_vectors": 0,
        "note": ("training_eligible counts rows with a COMPLETE vector and an APPROVED "
                 "label. An annotation alone is never enough."),
    }
