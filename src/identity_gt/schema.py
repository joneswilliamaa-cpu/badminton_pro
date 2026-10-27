"""
Identity ground truth: vocabulary, entities, state machines, segment validation, canonical JSON.

A SEPARATE schema (brief section 3). Nothing here touches `Resolution.event_identity` (four keys,
frozen) or any identity algorithm.

Semantic identity, not tracker correctness (brief sections 5-6):
    track_id -> track_segment_id -> identity_segment_id -> semantic identity
A reviewer answers one tracker segment with a list of identity segments that exactly partitions
its frame range. A person change inside the tracker segment is a boundary between two identity
segments; the tracker output itself is never split or rewritten.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

SCHEMA_VERSION = "identity_ground_truth/1"
ANNOTATION_VERSION = "identity_gt_annotation/1"
MANIFEST_SCHEMA = "identity_gt_manifest/1"
SPLIT_SCHEMA = "identity_gt_split/1"

# ------------------------------------------------------------------------------------ errors
class IdentityGTError(Exception):
    """Base error. `status` is the HTTP status the API maps it to."""
    status = 500
    code = "ERROR"


class ValidationError(IdentityGTError):
    status, code = 400, "INVALID"


class AuthError(IdentityGTError):
    status, code = 401, "UNAUTHENTICATED"


class Forbidden(IdentityGTError):
    status, code = 403, "FORBIDDEN"


class NotFound(IdentityGTError):
    status, code = 404, "NOT_FOUND"


class Conflict(IdentityGTError):
    status, code = 409, "CONFLICT"


class InvalidTransition(Conflict):
    code = "INVALID_TRANSITION"


class IntegrityError(IdentityGTError):
    status, code = 500, "INTEGRITY"


# ------------------------------------------------------------------------------------- roles
PRIMARY_A = "PRIMARY_A"
PRIMARY_B = "PRIMARY_B"
ADJUDICATOR = "ADJUDICATOR"
ADMIN = "ADMIN"
PRIMARY_ROLES: Tuple[str, ...] = (PRIMARY_A, PRIMARY_B)
ASSIGNABLE_ROLES: Tuple[str, ...] = (PRIMARY_A, PRIMARY_B, ADJUDICATOR)
ROLES: Tuple[str, ...] = (PRIMARY_A, PRIMARY_B, ADJUDICATOR, ADMIN)

# The registry scope each role needs (config/reviewer_registry.json). Adding a scope to a
# reviewer is the project owner's decision; nothing here ever writes the registry.
ROLE_SCOPE: Dict[str, str] = {
    PRIMARY_A: "player_identity_annotation",
    PRIMARY_B: "player_identity_annotation",
    ADJUDICATOR: "player_identity_adjudication",
    ADMIN: "player_identity_gt_admin",
}

# ------------------------------------------------------------------------- session states
CREATED = "CREATED"
ASSIGNED = "ASSIGNED"
REVIEWING = "REVIEWING"
REVIEW_LOCKED = "REVIEW_LOCKED"
ADJUDICATION = "ADJUDICATION"
FROZEN = "FROZEN"
INVALIDATED = "INVALIDATED"
SESSION_STATES: Tuple[str, ...] = (CREATED, ASSIGNED, REVIEWING, REVIEW_LOCKED, ADJUDICATION,
                                   FROZEN, INVALIDATED)
SESSION_TRANSITIONS: Dict[str, Tuple[str, ...]] = {
    CREATED: (ASSIGNED, INVALIDATED),
    ASSIGNED: (REVIEWING, INVALIDATED),
    REVIEWING: (REVIEW_LOCKED, INVALIDATED),
    REVIEW_LOCKED: (ADJUDICATION, INVALIDATED),
    ADJUDICATION: (FROZEN, INVALIDATED),
    # a frozen GT is never edited; it can only be marked invalid (its files stay)
    FROZEN: (INVALIDATED,),
    INVALIDATED: (),
}

# ---------------------------------------------------------------------- assignment states
A_ASSIGNED = "ASSIGNED"
A_STARTED = "STARTED"
A_LOCKED = "LOCKED"
A_REVOKED = "REVOKED"
ASSIGNMENT_TRANSITIONS: Dict[str, Tuple[str, ...]] = {
    A_ASSIGNED: (A_STARTED, A_REVOKED),
    A_STARTED: (A_LOCKED, A_REVOKED),
    A_LOCKED: (),            # a reviewer can never unlock; only an admin invalidates the session
    A_REVOKED: (),
}


def check_session_transition(current: Optional[str], target: str) -> None:
    if current is None:                       # a new session's first event, and only that
        if target != CREATED:
            raise InvalidTransition(f"a new session starts at {CREATED}, not {target}")
        return
    if target not in SESSION_TRANSITIONS.get(current, ()):
        raise InvalidTransition(f"session {current} -> {target} is not a valid transition "
                                f"(allowed: {list(SESSION_TRANSITIONS.get(current, ()))})")


def check_assignment_transition(current: str, target: str) -> None:
    if target not in ASSIGNMENT_TRANSITIONS.get(current, ()):
        raise InvalidTransition(f"assignment {current} -> {target} is not a valid transition "
                                f"(allowed: {list(ASSIGNMENT_TRANSITIONS.get(current, ()))})")


# ----------------------------------------------------------------------------- vocabulary
UNKNOWN = "UNKNOWN"
OFF_COURT = "OFF_COURT"
TRANSITION = "TRANSITION"
SPECIAL_LABELS: Tuple[str, ...] = (UNKNOWN, OFF_COURT, TRANSITION)
PLAYER_PREFIX = "PLAYER_"
_PLAYER_RE = re.compile(r"^PLAYER_([1-9][0-9]?)$")
MAX_PLAYER_LABELS = 32          # the schema supports more than four; the manifest picks how many

CONFIDENT = "CONFIDENT"
UNSURE = "UNSURE"
UNCERTAINTY: Tuple[str, ...] = (CONFIDENT, UNSURE)

MAX_IDENTITY_SEGMENTS = 64
MAX_NOTE_CHARS = 500


def player_labels(count: int) -> List[str]:
    if not 1 <= int(count) <= MAX_PLAYER_LABELS:
        raise ValidationError(f"player label count {count} outside 1..{MAX_PLAYER_LABELS}")
    return [f"{PLAYER_PREFIX}{i}" for i in range(1, int(count) + 1)]


def vocabulary(player_label_count: int) -> List[str]:
    return player_labels(player_label_count) + list(SPECIAL_LABELS)


def is_player(label: Optional[str]) -> bool:
    return bool(label) and bool(_PLAYER_RE.match(str(label)))


def player_number(label: str) -> int:
    m = _PLAYER_RE.match(label or "")
    if not m:
        raise ValidationError(f"{label!r} is not a PLAYER_n label")
    return int(m.group(1))


# --------------------------------------------------------------------- disagreement types
SAME_PERSON_DIFFERENT_LABEL = "SAME_PERSON_DIFFERENT_LABEL"
DIFFERENT_PERSON = "DIFFERENT_PERSON"
UNKNOWN_VS_PLAYER = "UNKNOWN_VS_PLAYER"
OFF_COURT_VS_PLAYER = "OFF_COURT_VS_PLAYER"
TRANSITION_BOUNDARY_DISAGREEMENT = "TRANSITION_BOUNDARY_DISAGREEMENT"
TEMPORAL_BOUNDARY_DISAGREEMENT = "TEMPORAL_BOUNDARY_DISAGREEMENT"
INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
OTHER = "OTHER"
DISAGREEMENT_TYPES: Tuple[str, ...] = (
    SAME_PERSON_DIFFERENT_LABEL, DIFFERENT_PERSON, UNKNOWN_VS_PLAYER, OFF_COURT_VS_PLAYER,
    TRANSITION_BOUNDARY_DISAGREEMENT, TEMPORAL_BOUNDARY_DISAGREEMENT, INSUFFICIENT_EVIDENCE,
    OTHER)

# provenance of a final record
AGREED = "AGREED"
ADJUDICATED = "ADJUDICATED"

# final ordering (brief section 20)
GT_ORDERING: Tuple[str, ...] = ("video_id", "track_segment_id", "identity_segment_id",
                                "frame_start", "frame_end")


# ------------------------------------------------------------------------------- entities
@dataclasses.dataclass(frozen=True)
class IdentityAnnotationSession:
    session_id: str
    dataset_version: str
    benchmark_version: str
    status: str
    video_id: str
    video_sha256: str
    created_at: str
    created_by: str
    reviewer_assignments: Tuple[str, ...]
    frozen_at: Optional[str]
    frozen_by: Optional[str]
    invalidation_reason: Optional[str]
    metadata: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        d = dataclasses.asdict(self)
        d["reviewer_assignments"] = list(self.reviewer_assignments)
        return d


@dataclasses.dataclass(frozen=True)
class IdentityAnnotationAssignment:
    assignment_id: str
    session_id: str
    reviewer_id: str
    reviewer_role: str
    assigned_at: str
    started_at: Optional[str]
    locked_at: Optional[str]
    status: str

    def to_dict(self) -> Dict[str, Any]:
        return dataclasses.asdict(self)


@dataclasses.dataclass(frozen=True)
class IdentityAnnotationSubmission:
    """One immutable identity segment of one revision of one reviewer's answer for one tracker
    segment. A correction is a new revision (new rows); nothing is ever overwritten."""
    submission_id: str
    session_id: str
    assignment_id: str
    reviewer_id: str
    video_id: str
    item_id: str
    track_segment_id: str
    identity_segment_id: str
    revision: int
    segment_index: int
    segment_count: int
    frame_start: int
    frame_end: int
    semantic_identity: str
    uncertainty: str
    off_court: bool
    transition_boundary: bool
    note: str
    annotation_version: str
    submitted_at: str
    prev_sha256: str
    submission_sha256: str

    def to_dict(self) -> Dict[str, Any]:
        return dataclasses.asdict(self)


@dataclasses.dataclass(frozen=True)
class IdentityAnnotationAdjudication:
    adjudication_id: str
    session_id: str
    disagreement_id: str
    adjudicator_id: str
    final_identity: str
    final_uncertainty: str
    rationale: str
    created_at: str
    adjudication_version: int
    prev_sha256: str
    adjudication_sha256: str

    def to_dict(self) -> Dict[str, Any]:
        return dataclasses.asdict(self)


# Field list of one final ground-truth record (brief section 17), plus track_id: an evaluation
# joins on (track_id, frame), which the track_segment_id alone does not carry.
GT_RECORD_FIELDS: Tuple[str, ...] = (
    "ground_truth_version", "benchmark_version", "dataset_version", "session_id", "video_id",
    "video_sha256", "track_id", "track_segment_id", "identity_segment_id", "frame_start",
    "frame_end", "semantic_identity", "uncertainty", "off_court", "transition_boundary",
    "provenance", "adjudication_reference")


# ----------------------------------------------------------------- identity segment checks
_SEGMENT_KEYS = {"frame_start", "frame_end", "semantic_identity", "uncertainty", "note"}


def _as_int(v: Any, what: str) -> int:
    if isinstance(v, bool) or not isinstance(v, (int, float, str)):
        raise ValidationError(f"{what} must be an integer frame number")
    try:
        f = float(v)
    except ValueError:
        raise ValidationError(f"{what} must be an integer frame number") from None
    if f != int(f):
        raise ValidationError(f"{what} must be an integer frame number")
    return int(f)


def validate_identity_segments(segments: Any, frame_start: int, frame_end: int,
                               player_label_count: int) -> List[Dict[str, Any]]:
    """
    Check one answer and return it normalised. The answer must PARTITION [frame_start,
    frame_end]: sorted, contiguous, no overlap, first starts at frame_start, last ends at
    frame_end. `off_court` and `transition_boundary` are derived here, never taken from the
    client, so they cannot disagree with the labels:
        off_court            = semantic_identity == OFF_COURT
        transition_boundary  = a neighbouring identity segment of the SAME tracker segment
                               carries a different label (the reviewer placed a person change
                               at this segment's edge)
    """
    if not isinstance(segments, (list, tuple)) or not segments:
        raise ValidationError("an answer is a non-empty list of identity segments")
    if len(segments) > MAX_IDENTITY_SEGMENTS:
        raise ValidationError(f"at most {MAX_IDENTITY_SEGMENTS} identity segments")
    vocab = set(vocabulary(player_label_count))
    out: List[Dict[str, Any]] = []
    for i, s in enumerate(segments):
        if not isinstance(s, dict):
            raise ValidationError(f"identity segment {i} is not an object")
        extra = set(s) - _SEGMENT_KEYS
        if extra:
            raise ValidationError(f"identity segment {i} has unknown fields {sorted(extra)}")
        a = _as_int(s.get("frame_start"), f"segment {i} frame_start")
        b = _as_int(s.get("frame_end"), f"segment {i} frame_end")
        if a > b:
            raise ValidationError(f"segment {i}: frame_start {a} > frame_end {b}")
        label = s.get("semantic_identity")
        if label not in vocab:
            raise ValidationError(f"segment {i}: {label!r} is not one of {sorted(vocab)}")
        unc = s.get("uncertainty")
        if unc not in UNCERTAINTY:
            raise ValidationError(f"segment {i}: uncertainty must be one of {list(UNCERTAINTY)}")
        note = s.get("note") or ""
        if not isinstance(note, str) or len(note) > MAX_NOTE_CHARS:
            raise ValidationError(f"segment {i}: note must be text of at most "
                                  f"{MAX_NOTE_CHARS} characters")
        out.append({"frame_start": a, "frame_end": b, "semantic_identity": label,
                    "uncertainty": unc, "note": note.strip()})
    if out[0]["frame_start"] != int(frame_start):
        raise ValidationError(f"the first identity segment must start at {frame_start}")
    if out[-1]["frame_end"] != int(frame_end):
        raise ValidationError(f"the last identity segment must end at {frame_end}")
    for prev, nxt in zip(out, out[1:]):
        if nxt["frame_start"] != prev["frame_end"] + 1:
            raise ValidationError(
                f"identity segments must be contiguous and non-overlapping: "
                f"{prev['frame_end']} is followed by {nxt['frame_start']}")
    for i, s in enumerate(out):
        s["off_court"] = s["semantic_identity"] == OFF_COURT
        left = out[i - 1]["semantic_identity"] if i > 0 else s["semantic_identity"]
        right = out[i + 1]["semantic_identity"] if i + 1 < len(out) else s["semantic_identity"]
        s["transition_boundary"] = (left != s["semantic_identity"]
                                    or right != s["semantic_identity"])
    return out


def label_at(segments: Sequence[Dict[str, Any]], frame: int) -> Tuple[Optional[str],
                                                                       Optional[str]]:
    """(semantic_identity, uncertainty) of the identity segment covering `frame`."""
    for s in segments:
        if s["frame_start"] <= frame <= s["frame_end"]:
            return s["semantic_identity"], s["uncertainty"]
    return None, None


# --------------------------------------------------------------------------- canonical JSON
def canonical_json(obj: Any) -> str:
    """The ONE serialisation every hash is computed over: sorted keys, compact separators,
    UTF-8 text, NaN refused. Two equal documents always produce identical bytes."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_obj(obj: Any) -> str:
    return sha256_text(canonical_json(obj))


def sha256_file(path: str, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            b = fh.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()
