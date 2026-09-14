"""
SHUTTLESET INTEGRATION — the label mapping, the alignment gate, and the source-video gate.

WHAT THIS LAYER IS
    A reader over two decision artefacts and three project files. It answers, per source
    label, whether a mapping decision exists; and, for the dataset as a whole, whether
    anything can be trained on it yet.

WHAT IT IS NOT
    A converter. `target_label()` returns None for every source label whose decision is
    REQUIRES_REVIEW, EXCLUDED or absent — it never falls back to a plausible target, and
    it never returns a MAPPED target while the mapping document is unapproved. Eleven of
    the nineteen ShuttleSet labels are REQUIRES_REVIEW because merging two differently
    named strokes into one target is a domain judgement this process is not qualified to
    make and the repository's own authority rules forbid it making.

THE THREE BLOCKERS, EACH READ FROM A FILE

    SHUTTLESET_LABEL_MAPPING.json     approved: false        -> MAPPING_NOT_APPROVED
    EVALUATION_POLICY.json            contact.timing_tolerance_frames: null
                                                             -> ALIGNMENT_TOLERANCE_NOT_CONFIGURED
    match.csv `url` column            YouTube links, no files
                                                             -> FEATURE_EXTRACTION_SOURCE_UNAVAILABLE

    The third is the decisive one. ShuttleSet gives labels attached to frame numbers in
    videos this repository does not have. The existing feature pipeline needs the video;
    without it there is no feature vector to attach a label to, and a label with no
    features is not a training row.
"""
from __future__ import annotations

import csv
import io
import json
import os
import sys
from typing import Any, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

SERVICE_VERSION = "shuttleset_service/2"

MAPPING_PATH = os.path.join(ROOT, "SHUTTLESET_LABEL_MAPPING.json")
MANIFEST_PATH = os.path.join(ROOT, "PUBLIC_STROKE_DATASET_MANIFEST.json")
POLICY_PATH = os.path.join(ROOT, "EVALUATION_POLICY.json")
CONTACT_POLICY_PATH = os.path.join(ROOT, "CONTACT_PROMOTION_POLICY.json")

# ==================================================================== vocabularies
MAPPED = "MAPPED"
EXCLUDED = "EXCLUDED"
OTHER = "OTHER"
REQUIRES_REVIEW = "REQUIRES_REVIEW"
MAPPING_STATUSES = (MAPPED, EXCLUDED, OTHER, REQUIRES_REVIEW)

# Alignment, per the brief. NEARBY exists so a near-miss can be REPORTED rather than
# quietly accepted; nothing in this module ever promotes NEARBY to EXACT.
ALIGN_EXACT = "EXACT"
ALIGN_NEARBY = "NEARBY"
ALIGN_AMBIGUOUS = "AMBIGUOUS"
ALIGN_NOT_FOUND = "NOT_FOUND"
ALIGN_NO_SOURCE_VIDEO = "NO_SOURCE_VIDEO"
ALIGNMENT_STATES = (ALIGN_EXACT, ALIGN_NEARBY, ALIGN_AMBIGUOUS, ALIGN_NOT_FOUND,
                    ALIGN_NO_SOURCE_VIDEO)

# Blocking states.
MAPPING_NOT_APPROVED = "MAPPING_NOT_APPROVED"
ALIGNMENT_TOLERANCE_NOT_CONFIGURED = "ALIGNMENT_TOLERANCE_NOT_CONFIGURED"
ANNOTATIONS_AVAILABLE = "ANNOTATIONS_AVAILABLE"
FEATURE_EXTRACTION_SOURCE_UNAVAILABLE = "FEATURE_EXTRACTION_SOURCE_UNAVAILABLE"
SHUTTLESET_NOT_PRESENT = "SHUTTLESET_NOT_PRESENT"

# The five states the final report must keep apart. They are not interchangeable and
# nothing in this build reaches past the first.
DATASET_READY = "DATASET_READY"
MODEL_TRAINED = "MODEL_TRAINED"
MODEL_EVALUATED = "MODEL_EVALUATED"
ACTIVATION_APPROVED = "ACTIVATION_APPROVED"
PRODUCTION_VALIDATED = "PRODUCTION_VALIDATED"
STAGES = (DATASET_READY, MODEL_TRAINED, MODEL_EVALUATED, ACTIVATION_APPROVED,
          PRODUCTION_VALIDATED)

STAGE_MEANING = {
    DATASET_READY: "Labels are mapped, aligned to events, and carry feature vectors.",
    MODEL_TRAINED: "A classifier has been fitted on leakage-free training matches.",
    MODEL_EVALUATED: "Metrics have been computed on held-out matches.",
    ACTIVATION_APPROVED: "An approved threshold policy permits a label to go active.",
    PRODUCTION_VALIDATED: "Performance has been established on this project's own "
                          "footage, not only on the public dataset.",
}

# Kept apart on purpose (§13). Public-dataset performance is not project-domain
# performance, and one is routinely quoted as the other.
PUBLIC_DATASET_EVALUATED = "PUBLIC_DATASET_EVALUATED"
PROJECT_DOMAIN_VALIDATION_PENDING = "PROJECT_DOMAIN_VALIDATION_PENDING"


def _read(path: str) -> Optional[dict]:
    try:
        with io.open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


# ==================================================================== the mapping
def mapping() -> Dict[str, Any]:
    """The mapping document, or an ABSENT marker. Never a default mapping."""
    document = _read(MAPPING_PATH)
    if not document:
        return {"state": "ABSENT", "approved": False, "entries": [],
                "reason": "SHUTTLESET_LABEL_MAPPING.json is not present"}
    document = dict(document)
    document.setdefault("state", "PRESENT")
    return document


def decisions() -> Dict[str, Dict[str, Any]]:
    """source_label -> its decision entry."""
    return {entry["source_label"]: entry for entry in mapping().get("entries") or []}


def label_decision(source_label: str) -> Dict[str, Any]:
    """
    The decision for one source label, or an explicit absence.

    A label the document does not mention is NOT silently OTHER: it is UNDECIDED, which
    is a different thing — the document has not considered it, rather than considered it
    and set it aside.
    """
    entry = decisions().get(source_label)
    if entry is None:
        return {"source_label": source_label, "target_label": None,
                "mapping_status": None, "decided": False,
                "reason": "this source label has no entry in the mapping document"}
    out = dict(entry)
    out["decided"] = True
    return out


def target_label(source_label: str) -> Optional[str]:
    """
    The target label, or None.

    None for REQUIRES_REVIEW, EXCLUDED, OTHER and unknown labels — and None for MAPPED
    entries too while the document is unapproved. A mapping that converts before it is
    signed off is a mapping nobody chose.
    """
    document = mapping()
    entry = decisions().get(source_label)
    if not entry or entry.get("mapping_status") != MAPPED:
        return None
    if not document.get("approved"):
        return None
    return entry.get("target_label")


def unmapped_labels() -> List[str]:
    """Every source label that has no usable target today."""
    return [entry["source_label"] for entry in mapping().get("entries") or []
            if target_label(entry["source_label"]) is None]


# ==================================================================== alignment
def alignment_tolerance() -> Dict[str, Any]:
    """
    The frame tolerance for matching a ShuttleSet stroke to a project event.

    Read from the project's own policies; never chosen here. `CONTACT_PROMOTION_POLICY`
    already states why it cannot be chosen yet: a tolerance picked before an annotation
    protocol exists "could be tighter than the annotation and would measure the
    annotation rather than the model".
    """
    policy = _read(POLICY_PATH) or {}
    contact = ((policy.get("thresholds") or {}).get("contact") or {})
    configured = contact.get("timing_tolerance_frames")

    # The contact promotion policy states the tolerance under the dimension that needs
    # it, not at the top level. Walked rather than indexed by a guessed path: an
    # incorrect path returns None, which is indistinguishable from "the policy says
    # null" — and those are very different statements.
    promotion = _read(CONTACT_POLICY_PATH) or {}
    matching, matching_state = None, None
    for dimension in promotion.get("dimensions") or []:
        sub = (dimension or {}).get("sub_criteria") or {}
        if "matching_tolerance_frames" in sub:
            matching = sub.get("matching_tolerance_frames")
            matching_state = sub.get("matching_tolerance_state")
            break

    if isinstance(configured, (int, float)):
        return {"state": "CONFIGURED", "frames": configured,
                "source": "EVALUATION_POLICY.json thresholds.contact."
                          "timing_tolerance_frames"}
    return {
        "state": ALIGNMENT_TOLERANCE_NOT_CONFIGURED,
        "frames": None,
        "source": None,
        "evaluation_policy_value": configured,
        "contact_promotion_value": matching,
        "contact_promotion_state": matching_state,
        "reason": "No frame tolerance is configured in any approved policy, and none is "
                  "chosen here. Matching a stroke annotation to an event needs a number "
                  "somebody approved; inventing one would decide the alignment result.",
    }


def align(stroke: Dict[str, Any],
          events: Optional[List[dict]] = None,
          tolerance: Optional[int] = None) -> Dict[str, Any]:
    """
    The alignment state for one ShuttleSet stroke against this project's events.

    Returns NO_SOURCE_VIDEO whenever no events were supplied, because that is the actual
    situation: the video was never analysed, so there is nothing to align to. It never
    picks the closest event — with no approved tolerance, "closest" is a choice about
    what counts as the same instant.
    """
    if tolerance is None:
        tolerance = alignment_tolerance()["frames"]
    if not events:
        return {"status": ALIGN_NO_SOURCE_VIDEO, "event_id": None,
                "frame_difference": None,
                "reason": "no analysis exists for this match, so there is no event to "
                          "align to"}
    if tolerance is None:
        return {"status": ALIGN_NOT_FOUND, "event_id": None, "frame_difference": None,
                "reason": ALIGNMENT_TOLERANCE_NOT_CONFIGURED}

    frame = stroke.get("frame_num")
    try:
        frame = int(float(frame))
    except (TypeError, ValueError):
        return {"status": ALIGN_NOT_FOUND, "event_id": None, "frame_difference": None,
                "reason": "the stroke carries no parseable frame number"}

    within = []
    for event in events:
        peak = event.get("peak_frame")
        if peak is None:
            continue
        difference = abs(int(peak) - frame)
        if difference == 0:
            within.append((difference, event))
        elif difference <= int(tolerance):
            within.append((difference, event))
    if not within:
        return {"status": ALIGN_NOT_FOUND, "event_id": None, "frame_difference": None,
                "reason": "no event lies within the configured tolerance"}
    # MORE THAN ONE CANDIDATE IS AMBIGUOUS, not "the nearest". ShuttleSet itself carries
    # 177 frames holding more than one stroke, so a one-to-one match is not guaranteed
    # even in the source.
    if len(within) > 1:
        return {"status": ALIGN_AMBIGUOUS, "event_id": None,
                "frame_difference": None,
                "candidates": [e["event_id"] for _, e in within],
                "reason": "more than one event lies within tolerance; the nearest is "
                          "not selected"}
    difference, event = within[0]
    return {"status": ALIGN_EXACT if difference == 0 else ALIGN_NEARBY,
            "event_id": event["event_id"], "frame_difference": difference,
            "reason": ""}


# ==================================================================== source video
def annotations(directory: Optional[str] = None) -> Dict[str, Any]:
    """
    Whether the ShuttleSet annotation files are present at `directory`.

    Absent is reported, never fabricated. `scripts/fetch_shuttleset.py` retrieves them.
    """
    if not directory or not os.path.isdir(directory):
        return {"state": SHUTTLESET_NOT_PRESENT, "matches": 0, "directory": directory,
                "how": "run scripts/fetch_shuttleset.py --out <directory>"}
    match_csv = os.path.join(directory, "match.csv")
    if not os.path.exists(match_csv):
        return {"state": SHUTTLESET_NOT_PRESENT, "matches": 0, "directory": directory,
                "how": "run scripts/fetch_shuttleset.py --out <directory>"}
    with io.open(match_csv, encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    return {"state": ANNOTATIONS_AVAILABLE, "matches": len(rows),
            "directory": directory,
            "match_ids": [row.get("video") for row in rows]}


def source_video_state(directory: Optional[str] = None) -> Dict[str, Any]:
    """
    Whether the videos the annotations describe are available to run the pipeline on.

    ShuttleSet ships URLs, not video. This checks the project's own analyses for any
    match name, and reports the count — it does not download anything, and it never
    substitutes a different video.
    """
    found = annotations(directory)
    if found["state"] != ANNOTATIONS_AVAILABLE:
        return {"state": found["state"], "matches": 0, "with_local_video": 0,
                "reason": "the annotations are not present, so their videos cannot be "
                          "checked"}

    from streamlit_app.services import pipeline_service as PS
    analysed = []
    for entry in PS.list_analyses():
        video = str(entry.get("video") or "")
        analysed.append(os.path.basename(video).lower())

    local = [name for name in found["match_ids"] or []
             if name and any(name.lower()[:24] in existing for existing in analysed)]
    return {
        "state": (ANNOTATIONS_AVAILABLE if local
                  else FEATURE_EXTRACTION_SOURCE_UNAVAILABLE),
        "matches": found["matches"],
        "with_local_video": len(local),
        "local_matches": local,
        "reason": "" if local else
                  "ShuttleSet distributes YouTube URLs, not video files, and no analysed "
                  "video in this project corresponds to any of its matches. Without the "
                  "source video the existing feature pipeline has nothing to run on, so "
                  "no feature vector can be produced for any annotated stroke.",
    }


# ==================================================================== datasets
def manifest() -> Dict[str, Any]:
    """The public dataset manifest, or an ABSENT marker. Never a default."""
    document = _read(MANIFEST_PATH)
    if not document:
        return {"state": "ABSENT", "datasets": [],
                "reason": "PUBLIC_STROKE_DATASET_MANIFEST.json is not present"}
    return document


def datasets() -> List[Dict[str, Any]]:
    return list(manifest().get("datasets") or [])


def dataset(name: str) -> Optional[Dict[str, Any]]:
    for entry in datasets():
        if entry["dataset_name"] == name:
            return entry
    return None


def video_availability() -> Dict[str, Any]:
    """
    Per dataset: how many matches have a video this project could run the pipeline on.

    Zero everywhere, and for two different reasons. ShuttleSet ships YouTube URLs;
    ShuttleSet22 ships no video column at all. Neither ships a file, and the second is
    the stronger absence — there is not even a reference to resolve.
    """
    rows = []
    for entry in datasets():
        video = entry.get("video_availability") or {}
        rows.append({
            "dataset": entry["dataset_name"],
            "matches": video.get("matches_total"),
            "with_local_video": video.get("with_local_video",
                                          video.get("matches_with_a_local_video", 0)),
            "video_reference_column": video.get("video_reference_column"),
            "matches_without_a_video_reference":
                video.get("matches_without_a_video_reference"),
            "video_files_shipped": video.get("video_files_shipped", False),
        })
    return {
        "service_version": SERVICE_VERSION,
        "rows": rows,
        "any_local_video": any(r["with_local_video"] for r in rows),
        "state": (ANNOTATIONS_AVAILABLE if any(r["with_local_video"] for r in rows)
                  else FEATURE_EXTRACTION_SOURCE_UNAVAILABLE),
    }


# ==================================================================== mapping approval
def mapping_approval() -> Dict[str, Any]:
    """
    Whether the label mapping has been approved by an eligible domain reviewer.

    Delegated to `domain_review_service`, which owns the reviewer register and the role
    rules. A mapping is a badminton-domain judgement, so the roles permitted to approve
    one are exactly the roles permitted to resolve a domain question — a software
    developer, a repository author, a model or this process may not.
    """
    from streamlit_app.services import domain_review_service as DRV

    document = mapping()
    people = DRV.reviewers()
    eligible = DRV.domain_reviewers(people)

    blockers = []
    if not eligible:
        blockers.append(
            "no reviewer with role BADMINTON_DOMAIN_REVIEWER or APPROVING_AUTHORITY is "
            "registered, so no mapping can be approved")
    if not document.get("approved"):
        blockers.append(MAPPING_NOT_APPROVED)

    totals = document.get("totals") or {}
    return {
        "service_version": SERVICE_VERSION,
        "approved": bool(document.get("approved")) and bool(eligible),
        "eligible_roles": list(DRV.DOMAIN_DECISION_ROLES),
        "registered_reviewers": len(people),
        "eligible_reviewers": len(eligible),
        "blockers": blockers,
        "totals": totals,
        "usable_labels": [] if blockers else [
            e["source_label"] for e in document.get("entries") or []
            if e.get("mapping_status") == MAPPED],
        "note":
            "Every entry converts nothing while this is unapproved — including the five "
            "exact-identity ones. `target_label()` returns None for all 19.",
    }


# ==================================================================== training rows
# Why a candidate row is not eligible for training. Reported per row, never dropped.
BLOCKED_NO_VIDEO = "FEATURE_EXTRACTION_UNAVAILABLE"
BLOCKED_MAPPING = "MAPPING_NOT_APPROVED"
BLOCKED_ALIGNMENT = "ALIGNMENT_UNRESOLVED"
EXCLUDED_LABEL = "SOURCE_LABEL_EXCLUDED"
EXCLUDED_REVIEW = "SOURCE_LABEL_REQUIRES_REVIEW"
ROW_STATES = (BLOCKED_NO_VIDEO, BLOCKED_MAPPING, BLOCKED_ALIGNMENT, EXCLUDED_LABEL,
              EXCLUDED_REVIEW)

GROUND_TRUTH_EXTERNAL = "APPROVED_EXTERNAL"
GROUND_TRUTH_UNAPPROVED = "EXTERNAL_MAPPING_UNAPPROVED"


def training_row_states() -> Dict[str, Any]:
    """
    How every source stroke is currently classified, and why none is training-eligible.

    Counted from the mapping's per-label support rather than by materialising 88,840
    rows: the row-level record shape is defined and tested, but building ninety thousand
    of them to report that all ninety thousand are blocked would be a lot of bytes to
    say one thing.
    """
    document = mapping()
    availability = video_availability()
    approval = mapping_approval()
    tolerance = alignment_tolerance()

    by_state: Dict[str, int] = {state: 0 for state in ROW_STATES}
    by_label: Dict[str, Dict[str, Any]] = {}
    for entry in document.get("entries") or []:
        strokes = entry.get("source_strokes", 0)
        status = entry.get("mapping_status")
        if status == EXCLUDED:
            state = EXCLUDED_LABEL
        elif status == REQUIRES_REVIEW:
            state = EXCLUDED_REVIEW
        elif not availability["any_local_video"]:
            # The first blocker in the chain, and the one no decision can clear.
            state = BLOCKED_NO_VIDEO
        elif not approval["approved"]:
            state = BLOCKED_MAPPING
        elif tolerance["state"] != "CONFIGURED":
            state = BLOCKED_ALIGNMENT
        else:
            state = None
        if state:
            by_state[state] += strokes
        by_label[entry["source_label"]] = {
            "source_label": entry["source_label"],
            "source_label_english": entry.get("source_label_english"),
            "mapping_status": status,
            "target_label": entry.get("target_label"),
            "source_counts": entry.get("source_counts") or {},
            "source_strokes": strokes,
            "row_state": state,
            "training_eligible": state is None,
        }

    total = sum(e.get("source_strokes", 0) for e in document.get("entries") or [])
    return {
        "service_version": SERVICE_VERSION,
        "source_annotations": total,
        "by_state": by_state,
        "by_label": by_label,
        "training_eligible": total - sum(by_state.values()),
        "excluded": by_state[EXCLUDED_LABEL] + by_state[EXCLUDED_REVIEW],
        "blocked": (by_state[BLOCKED_NO_VIDEO] + by_state[BLOCKED_MAPPING]
                    + by_state[BLOCKED_ALIGNMENT]),
        "ground_truth_status": (GROUND_TRUTH_EXTERNAL if approval["approved"]
                                else GROUND_TRUTH_UNAPPROVED),
        "fields_kept_apart":
            "source_ground_truth_label is the dataset's human annotation, "
            "project_training_label is what it maps to once approved, and "
            "classification_label is what this project's classifier emitted. No code "
            "path writes the third into either of the first two.",
    }


def training_readiness() -> Dict[str, Any]:
    """
    The seven states, with exact blockers and the counts behind them.

    DATASET_READY is NO and the first blocker is the one that cannot be argued with: no
    dataset ships video, so no annotated stroke can be given a project feature vector.
    """
    from streamlit_app.services import domain_review_service as DRV
    from streamlit_app.services import stroke_annotation_service as ANN

    rows = training_row_states()
    availability = video_availability()
    approval = mapping_approval()
    tolerance = alignment_tolerance()

    blockers = []
    if not availability["any_local_video"]:
        blockers.append(
            f"{rows['by_state'][BLOCKED_NO_VIDEO]} annotation rows are blocked by "
            f"missing source video: no dataset ships video and no match corresponds to "
            f"any analysis in this project")
    blockers.extend(approval["blockers"])
    if tolerance["state"] != "CONFIGURED":
        blockers.append(ALIGNMENT_TOLERANCE_NOT_CONFIGURED)
    if not rows["training_eligible"]:
        blockers.append("0 training-eligible rows")

    states = dict(DRV.pipeline_states()["states"])
    return {
        "service_version": SERVICE_VERSION,
        "states": states,
        "annotations_available": True,
        "features_available": False,
        "blockers": blockers,
        "first_blocker": blockers[0] if blockers else None,
        "counts": {
            "source_annotations": rows["source_annotations"],
            "mapped": rows["by_state"].get(BLOCKED_NO_VIDEO, 0),
            "domain_approved": 0 if not approval["approved"] else rows["source_annotations"],
            "video_aligned": 0,
            "features_extracted": 0,
            "training_eligible": rows["training_eligible"],
            "excluded": rows["excluded"],
            "blocked": rows["blocked"],
        },
        "row_states": rows["by_state"],
        "validation_status": "NOT_VALIDATED",
        "training_permitted": False,
        "why_training_is_not_permitted":
            "Training runs only when DATASET_READY is YES. It is NO, and the first "
            "blocker is missing source video — which no approval, threshold or decision "
            "can clear.",
    }


# ==================================================================== readiness
def readiness(directory: Optional[str] = None) -> Dict[str, Any]:
    """
    Which of the five stages this integration has actually reached, and what blocks the
    next one.

    Every stage is False on this build. They are reported individually because
    "dataset ready" and "production validated" get quoted as though they were the same
    claim.
    """
    from streamlit_app.services import stroke_dataset_service as DS

    document = mapping()
    tolerance = alignment_tolerance()
    video = source_video_state(directory)
    policy = DS.threshold_policy()

    blockers = []
    if not document.get("approved"):
        blockers.append(MAPPING_NOT_APPROVED)
    if tolerance["state"] != "CONFIGURED":
        blockers.append(ALIGNMENT_TOLERANCE_NOT_CONFIGURED)
    if video["state"] != ANNOTATIONS_AVAILABLE or not video.get("with_local_video"):
        blockers.append(FEATURE_EXTRACTION_SOURCE_UNAVAILABLE)
    if not policy.get("approved"):
        blockers.append("EVALUATION_POLICY_NOT_APPROVED")

    stages = {stage: False for stage in STAGES}
    totals = document.get("totals") or {}
    return {
        "service_version": SERVICE_VERSION,
        "stages": stages,
        "stage_meaning": STAGE_MEANING,
        "blockers": blockers,
        "first_blocker": blockers[0] if blockers else None,
        "mapping_totals": totals,
        "requires_review": totals.get("requires_review"),
        "targets_with_no_mapped_source":
            list(document.get("targets_with_no_mapped_source") or []),
        "alignment": tolerance,
        "source_video": video,
        "domain_state": PROJECT_DOMAIN_VALIDATION_PENDING,
        "public_dataset_state": "NOT_EVALUATED",
        "not_interchangeable":
            "DATASET_READY, MODEL_TRAINED, MODEL_EVALUATED, ACTIVATION_APPROVED and "
            "PRODUCTION_VALIDATED are five separate claims. None of them holds here.",
    }
