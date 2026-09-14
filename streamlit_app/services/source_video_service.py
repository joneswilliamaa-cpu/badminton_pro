"""
SOURCE VIDEO — whether a public annotation's video can reach this project's pipeline.

WHAT THIS LAYER IS
    The seven gates between a published stroke annotation and a training row, each
    reported separately with its own evidence:

        VIDEO_AVAILABLE           is there a video this project can open?
        VIDEO_IDENTITY_VERIFIED   is it the one the annotation describes?
        FRAME_ALIGNMENT_EXACT     does its frame numbering match the annotation's?
        CONTACT_EVENT_MATCHED     is there a canonical event at that frame?
        FEATURE_EXTRACTION_POSSIBLE
        DOMAIN_MAPPING_APPROVED
        TRAINING_ELIGIBLE

    They are separate because they fail separately, and collapsing them into one
    "ready" flag would hide which one to work on.

WHAT IT IS NOT
    A downloader, a second video-identity implementation, or a second alignment policy.
    Content identity comes from `cache_service.video_digest` and the SHA-256 naming in
    `pipeline_service.store_upload`; metadata comes from `pipeline_service.validate_video`;
    the alignment states and tolerance come from `shuttleset_service`.

THE DISTINCTION THIS PHASE ESTABLISHED
    A reference that RESOLVES is not a video that is AVAILABLE.

    Measured 2026-09-10: 43 of ShuttleSet's 44 matches carry a YouTube reference that
    resolves — the videos are public and retrievable in the ordinary sense. **Zero are
    present locally.** This project does not download them: acquiring third-party match
    footage from a platform is a decision with licensing consequences that belongs to the
    repository's owner, not to an automated step. `ACQUISITION_NOT_ATTEMPTED` is recorded
    as exactly that, never as "unavailable", because the two would send a reader to
    different work.

WHY FILENAME MATCHING IS REFUSED
    `store_upload` names an upload by the SHA-256 of its bytes, so content identity is
    available for any video this project has ingested — and unavailable for one it has
    never seen. A ShuttleSet video that is not present cannot be digested, so no local
    file can be matched to it by content. Matching by title or filename would be matching
    on a string somebody typed.
"""
from __future__ import annotations

import glob
import io
import json
import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import shuttleset_service as SSET               # noqa: E402

SERVICE_VERSION = "source_video_service/1"
MANIFEST_PATH = os.path.join(ROOT, "SOURCE_VIDEO_MANIFEST.json")
ALIGNMENT_PATH = os.path.join(ROOT, "ANNOTATION_VIDEO_ALIGNMENT.json")

# ==================================================================== reference states
REFERENCE_PRESENT = "REFERENCE_PRESENT"
REFERENCE_MISSING = "REFERENCE_MISSING"
REFERENCE_INVALID = "REFERENCE_INVALID"
REFERENCE_STATES = (REFERENCE_PRESENT, REFERENCE_MISSING, REFERENCE_INVALID)

# ==================================================================== access states
ACCESSIBLE = "ACCESSIBLE"
INACCESSIBLE = "INACCESSIBLE"
PRIVATE = "PRIVATE"
REMOVED = "REMOVED"
UNKNOWN = "UNKNOWN"
NOT_APPLICABLE = "NOT_APPLICABLE"
NOT_CHECKED = "NOT_CHECKED"
ACCESS_STATES = (ACCESSIBLE, INACCESSIBLE, PRIVATE, REMOVED, UNKNOWN, NOT_APPLICABLE,
                 NOT_CHECKED)

LOCAL_AVAILABLE = "LOCAL_AVAILABLE"
LOCAL_UNAVAILABLE = "LOCAL_UNAVAILABLE"
LOCAL_STATES = (LOCAL_AVAILABLE, LOCAL_UNAVAILABLE)

# A reference that resolves is not footage in hand. Kept apart on purpose.
ACQUISITION_NOT_ATTEMPTED = "ACQUISITION_NOT_ATTEMPTED"
ACQUISITION_NOTE = (
    "This project does not download third-party match footage. Acquiring it from a "
    "platform is a licensing decision belonging to the repository's owner, not to an "
    "automated step, and no access control, authentication or DRM is bypassed here. A "
    "user-provided local copy is supported: place it through the normal upload path and "
    "its content digest becomes available like any other video.")

# ==================================================================== identity states
IDENTITY_EXACT = "EXACT"
IDENTITY_POSSIBLE = "POSSIBLE"
IDENTITY_REJECTED = "REJECTED"
IDENTITY_UNKNOWN = "UNKNOWN"
IDENTITY_STATES = (IDENTITY_EXACT, IDENTITY_POSSIBLE, IDENTITY_REJECTED,
                   IDENTITY_UNKNOWN)

# ==================================================================== metadata states
METADATA_MEASURED = "MEASURED"
METADATA_UNRESOLVED = "UNRESOLVED"

# ==================================================================== frame base
ZERO_BASED = "ZERO_BASED"
ONE_BASED = "ONE_BASED"
FRAME_BASE_UNKNOWN = "UNKNOWN"
FRAME_BASES = (ZERO_BASED, ONE_BASED, FRAME_BASE_UNKNOWN)

# ==================================================================== event match
EVENT_EXACT = "EXACT"
EVENT_NEARBY = "NEARBY"
EVENT_AMBIGUOUS = "AMBIGUOUS"
EVENT_UNRESOLVED = "UNRESOLVED"
EVENT_NOT_FOUND = "NOT_FOUND"
EVENT_STATES = (EVENT_EXACT, EVENT_NEARBY, EVENT_AMBIGUOUS, EVENT_UNRESOLVED,
                EVENT_NOT_FOUND)

# ==================================================================== the seven gates
GATES = ("VIDEO_AVAILABLE", "VIDEO_IDENTITY_VERIFIED", "FRAME_ALIGNMENT_EXACT",
         "CONTACT_EVENT_MATCHED", "FEATURE_EXTRACTION_POSSIBLE",
         "DOMAIN_MAPPING_APPROVED", "TRAINING_ELIGIBLE")

FEATURE_NOT_RUN = "NOT_RUN"


def _read(path: str) -> Optional[dict]:
    try:
        with io.open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


# ==================================================================== local videos
def local_videos() -> List[Dict[str, Any]]:
    """
    Every video this project has ingested, with its content digest and measured metadata.

    The digest is the SHA-256 prefix `pipeline_service.store_upload` names the file by —
    the project's existing content identity, read rather than recomputed. Metadata comes
    from `pipeline_service.validate_video`, which measures rather than assuming: it
    records `frame_count_provenance` as DECLARED_BY_CONTAINER precisely because a trimmed
    file often lies about it.
    """
    from streamlit_app.services import pipeline_service as PS

    rows = []
    for path in sorted(glob.glob(os.path.join(ROOT, "outputs", "uploads", "*"))):
        if not os.path.isfile(path):
            continue
        probe = PS.validate_video(path)
        digest = os.path.splitext(os.path.basename(path))[0]
        rows.append({
            "local_video_path": os.path.relpath(path, ROOT),
            "video_digest": digest,
            "digest_source": "pipeline_service.store_upload names uploads by "
                             "sha256(bytes)[:32]",
            "metadata_status": (METADATA_MEASURED if probe.get("valid")
                                else METADATA_UNRESOLVED),
            "fps": probe.get("fps"),
            "frame_count": probe.get("frame_count"),
            "duration_seconds": probe.get("duration_seconds"),
            "width": probe.get("width"),
            "height": probe.get("height"),
            "resolution": probe.get("resolution"),
            "codec": probe.get("codec"),
            "frame_count_provenance": probe.get("frame_count_provenance"),
        })
    return rows


# ==================================================================== identity
def identify(match: Dict[str, Any],
             candidates: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    Whether any local video is the one this annotated match describes.

    EXACT requires content evidence — a digest the project computed over the same bytes.
    A ShuttleSet video that has never been ingested has no digest here, so EXACT is
    unreachable for it, and saying so is the point.

    A candidate whose measured duration cannot contain the annotated match is REJECTED on
    that evidence. Everything else with no content evidence is UNKNOWN — never POSSIBLE
    on a name, because a name is a string somebody typed.
    """
    candidates = local_videos() if candidates is None else list(candidates)
    declared_minutes = match.get("duration_minutes")
    evidence: List[str] = []
    rejected: List[Dict[str, Any]] = []

    digest = (match.get("video_digest") or "").strip()
    if digest:
        for row in candidates:
            if row["video_digest"] == digest:
                return {"status": IDENTITY_EXACT,
                        "evidence": ["content_digest_match"],
                        "local_video_path": row["local_video_path"],
                        "video_digest": row["video_digest"],
                        "rejected_candidates": []}

    for row in candidates:
        seconds = row.get("duration_seconds")
        if declared_minutes and seconds:
            # A match declared to last N minutes cannot be a file shorter than N minutes.
            # This REJECTS; it never accepts, because two videos of equal length are not
            # the same video.
            if seconds + 1 < float(declared_minutes) * 60.0:
                rejected.append({
                    "local_video_path": row["local_video_path"],
                    "reason": "duration_too_short",
                    "local_duration_seconds": seconds,
                    "declared_match_minutes": declared_minutes,
                })
    if rejected and len(rejected) == len(candidates):
        evidence.append("every local video is shorter than the annotated match")
        return {"status": IDENTITY_REJECTED, "evidence": evidence,
                "local_video_path": None, "video_digest": None,
                "rejected_candidates": rejected}

    return {"status": IDENTITY_UNKNOWN,
            "evidence": ["no content digest exists for a video this project has never "
                         "ingested"],
            "local_video_path": None, "video_digest": None,
            "rejected_candidates": rejected}


# ==================================================================== frame convention
def frame_convention(dataset: str) -> Dict[str, Any]:
    """
    The dataset's frame-numbering convention, as far as the sources establish it.

    UNKNOWN, and measured rather than assumed: no set file in either dataset begins at 0
    or 1, so the data cannot settle the base. The README defines `frame_num` as
    `sec * fps` without stating an origin. Marking it UNKNOWN blocks EXACT alignment,
    which is the correct consequence — a one-frame convention error is a one-frame error
    on every stroke in the corpus.
    """
    entry = SSET.dataset(dataset) or {}
    convention = entry.get("frame_convention") or {}
    return {
        "service_version": SERVICE_VERSION,
        "dataset": dataset,
        "frame_index_base": FRAME_BASE_UNKNOWN,
        "annotation_frame_semantics": "the shot's hitting frame",
        "annotation_frame_field": convention.get("column"),
        "timestamp_semantics": "hr:min:sec of the hit, per the published field list",
        "fps_source": "NOT_STATED — the README defines frame_num as sec * fps without "
                      "giving fps, and the annotation files carry no fps column",
        "known_offset": None,
        "offset_status": "NOT_ESTABLISHED",
        "observed_minimum_frame": convention.get("observed_min"),
        "frames_equal_zero": convention.get("frames_equal_zero"),
        "why_unknown": convention.get("zero_or_one_based"),
        "blocks_exact_alignment": True,
    }


# ==================================================================== the manifest
def source_video_rows() -> List[Dict[str, Any]]:
    """
    One row per annotated match: its reference, its access state, and its identity.

    Blocked rows are kept. A record that cannot become a training row is the evidence for
    why, and discarding it would leave the count unexplained.

    The rows are the manifest's own. An earlier draft of this function SYNTHESISED them,
    numbering matches `<dataset>:match_1` from the per-dataset total — which produced the
    right count of rows and not one real match id. Nothing called it, so nothing broke;
    a caller would have joined on identifiers no dataset contains.
    """
    return list((_read(MANIFEST_PATH) or {}).get("matches") or [])


def manifest() -> Dict[str, Any]:
    """The source-video manifest as written, or an ABSENT marker."""
    document = _read(MANIFEST_PATH)
    if not document:
        return {"state": "ABSENT", "matches": [],
                "reason": "SOURCE_VIDEO_MANIFEST.json is not present"}
    return document


def counts() -> Dict[str, Any]:
    """
    §19's counts, from the manifest. Every figure is measured or explicitly UNKNOWN.

    A zero here means the sources were checked and none qualified. Where nothing was
    checked the value is NOT_CHECKED, which is a different statement and is never
    rendered as 0.
    """
    document = manifest()
    matches = document.get("matches") or []

    def tally(field):
        out: Dict[str, int] = {}
        for row in matches:
            out[str(row.get(field))] = out.get(str(row.get(field)), 0) + 1
        return out

    references = tally("reference_status")
    access = tally("access_status")
    identity = tally("video_identity_status")

    annotations = sum(row.get("annotations", 0) for row in matches)
    return {
        "service_version": SERVICE_VERSION,
        "source_annotations": annotations,
        "matches": len(matches),
        "video_references_present": references.get(REFERENCE_PRESENT, 0),
        "video_references_missing": references.get(REFERENCE_MISSING, 0),
        "video_references_invalid": references.get(REFERENCE_INVALID, 0),
        "videos_accessible": access.get(ACCESSIBLE, 0),
        "videos_inaccessible": (access.get(INACCESSIBLE, 0) + access.get(PRIVATE, 0)
                                + access.get(REMOVED, 0)),
        "videos_access_unknown": access.get(UNKNOWN, 0),
        "videos_not_checked": access.get(NOT_CHECKED, 0),
        "local_videos_matched": sum(1 for row in matches
                                    if row.get("local_video_path")),
        "exact_video_identities": identity.get(IDENTITY_EXACT, 0),
        "possible_video_identities": identity.get(IDENTITY_POSSIBLE, 0),
        "rejected_video_identities": identity.get(IDENTITY_REJECTED, 0),
        "unresolved_video_identities": identity.get(IDENTITY_UNKNOWN, 0),
        "by_reference_status": references,
        "by_access_status": access,
        "by_identity_status": identity,
        "by_dataset": _by_dataset(matches),
    }


def _by_dataset(matches: Sequence[dict]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for row in matches:
        name = row.get("dataset")
        bucket = out.setdefault(name, {
            "matches": 0, "annotations": 0, "video_references": 0,
            "videos_accessible": 0, "exact_video_identities": 0,
            "exact_frame_alignments": 0, "contact_event_matches": 0,
            "feature_ready": 0, "domain_approved": 0, "training_eligible": 0,
        })
        bucket["matches"] += 1
        bucket["annotations"] += row.get("annotations", 0)
        if row.get("reference_status") == REFERENCE_PRESENT:
            bucket["video_references"] += 1
        if row.get("access_status") == ACCESSIBLE:
            bucket["videos_accessible"] += 1
        if row.get("video_identity_status") == IDENTITY_EXACT:
            bucket["exact_video_identities"] += 1
        if row.get("alignment_status") == SSET.ALIGN_EXACT:
            bucket["exact_frame_alignments"] += 1
        if row.get("event_match_status") == EVENT_EXACT:
            bucket["contact_event_matches"] += 1
        if row.get("feature_extraction_possible"):
            bucket["feature_ready"] += 1
        if row.get("domain_mapping_approved"):
            bucket["domain_approved"] += 1
        if row.get("training_eligible"):
            bucket["training_eligible"] += 1
    return out


# ==================================================================== the gate chain
def gate_chain() -> Dict[str, Any]:
    """
    The seven gates, each with its own state and the first one that fails.

    Reported separately, because §16's example is the situation this layer exists to make
    visible: a video could be available and exactly aligned while the mapping is still
    unapproved, and TRAINING_ELIGIBLE would still be NO.
    """
    from streamlit_app.services import domain_review_service as DRV

    figures = counts()
    approval = SSET.mapping_approval()
    tolerance = SSET.alignment_tolerance()
    convention = frame_convention("ShuttleSet")

    gates = {
        "VIDEO_AVAILABLE": figures["local_videos_matched"] > 0,
        "VIDEO_IDENTITY_VERIFIED": figures["exact_video_identities"] > 0,
        "FRAME_ALIGNMENT_EXACT": (not convention["blocks_exact_alignment"]
                                  and tolerance["state"] == "CONFIGURED"),
        "CONTACT_EVENT_MATCHED": False,
        "FEATURE_EXTRACTION_POSSIBLE": False,
        "DOMAIN_MAPPING_APPROVED": bool(approval["approved"]),
        "TRAINING_ELIGIBLE": False,
    }

    reasons = {
        "VIDEO_AVAILABLE":
            f"{figures['videos_accessible']} of {figures['matches']} references resolve "
            f"and are public; {figures['local_videos_matched']} are present locally. "
            + ACQUISITION_NOTE,
        "VIDEO_IDENTITY_VERIFIED":
            "Content identity needs bytes this project has ingested. No annotated match "
            "has been, so no digest can be computed for one and EXACT is unreachable.",
        "FRAME_ALIGNMENT_EXACT":
            f"frame_index_base is {convention['frame_index_base']} and the alignment "
            f"tolerance is {tolerance['state']}.",
        "CONTACT_EVENT_MATCHED":
            "A canonical contact event requires the pipeline to have run on the source "
            "video. None has.",
        "FEATURE_EXTRACTION_POSSIBLE":
            "The project's feature vector is produced from its own contact events. "
            "There are none for any annotated match.",
        "DOMAIN_MAPPING_APPROVED":
            "; ".join(approval["blockers"]) or "approved",
        "TRAINING_ELIGIBLE":
            "Every gate above must hold. None of the first five does.",
    }

    failed = [gate for gate in GATES if not gates[gate]]
    return {
        "service_version": SERVICE_VERSION,
        "gates": gates,
        "reasons": reasons,
        "first_failing_gate": failed[0] if failed else None,
        "failing_gates": failed,
        "counts": figures,
        "domain_approval_is_separate":
            "No amount of video alignment approves a mapping. The only authority is a "
            "registered BADMINTON_DOMAIN_REVIEWER or APPROVING_AUTHORITY, and "
            f"{len(DRV.domain_reviewers())} are registered.",
    }
