"""
Human annotation of this project's own contact events — the first legitimate route to
project ground truth.

THE RELATIONSHIP THIS BUILDS
    real project video -> canonical contact event -> EXISTING feature vector
    -> independent human label -> auditable ground truth

    Never: video -> model prediction -> ground truth. The classifier's output is not an
    input to any function here, and `blind_packet` is constructed field by field so a
    prediction cannot arrive by accident.

WHY A SECOND PACKET FUNCTION EXISTS
    `stroke_annotation_service.review_packet` publishes a `classifier` block "for audit,
    never as a suggestion". That is right for reviewing a finished annotation and wrong
    for making one: `SHOT_ANNOTATION_PROTOCOL.md` §10 requires the INITIAL packet to be
    blind, and lists what it may contain. `blind_packet` implements that list. The
    existing function is untouched — the two answer different questions.

WHAT THE PROTOCOL FORBIDS IN A PACKET, WHICH IS MORE THAN THE OBVIOUS
    Not only predictions and scores: also FEATURE VALUES, availability masks, split
    membership, upstream layer statuses, and any identifier that encodes the answer.
    Packet ids are therefore opaque digests. A reviewer shown the pipeline's own view of
    an event is being handed a version of the pipeline's answer.

THE CURRENT RESULT
    14 events qualify. **Zero can be annotated**, because no reviewer with a role
    permitted to make a domain judgement is registered. That is the single blocker, and
    it is a person, not a code change.
"""
from __future__ import annotations

import datetime
import hashlib
import io
import json
import os
import random
from typing import Any, Dict, List, Optional, Sequence, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from streamlit_app.services import domain_review_service as DRV        # noqa: E402
from streamlit_app.services import stroke_annotation_service as ANN    # noqa: E402
from streamlit_app.services import stroke_dataset_service as SDS       # noqa: E402
from streamlit_app.services import stroke_service as STK               # noqa: E402
from streamlit_app.services import stroke_training_set_service as TS   # noqa: E402

SERVICE_VERSION = "project_annotation_service/1"
PACKET_VERSION = "blind_annotation_packet/1"


def annotation_protocol_version() -> str:
    """
    The protocol document's version — the one `SHOT_GROUND_TRUTH_CORPUS.json` records.

    Distinct from `STROKE_LABEL_SPECIFICATION.json`'s own `protocol_version`
    (`shot_annotation/1`), which versions the label SPECIFICATION. Recording either one
    under a bare `protocol_version` would put the annotation and the corpus it is
    appended to on different protocols without saying so.
    """
    try:
        from src.eval import ground_truth_workflow as GTW
        return GTW.PROTOCOL_VERSION
    except Exception:                                        # pragma: no cover
        return "annotation_protocol/1"

CORPUS_PATH = os.path.join(ROOT, "SHOT_GROUND_TRUTH_CORPUS.json")
QUEUE_PATH = os.path.join(ROOT, "PROJECT_ANNOTATION_QUEUE.json")
GROUND_TRUTH_PATH = os.path.join(ROOT, "PROJECT_STROKE_GROUND_TRUTH.json")
STATUS_PATH = os.path.join(ROOT, "PROJECT_GROUND_TRUTH_STATUS.json")
POLICY_PATH = os.path.join(ROOT, "PROJECT_INTER_RATER_POLICY.json")

PROJECT_SOURCE = "PROJECT_SOURCE"

# ==================================================================== candidate gates
C_EVENT = "CANONICAL_CONTACT_EVENT"
C_FEATURES = "PRODUCTION_FEATURE_VECTOR"
C_SCHEMA = "VALID_FEATURE_SCHEMA"
C_VIDEO = "USABLE_VIDEO_EVIDENCE"
CANDIDATE_REQUIREMENTS = (
    (C_EVENT, "a canonical contact event with an event id"),
    (C_FEATURES, "a feature vector from the project's own extractor"),
    (C_SCHEMA, "every feature name declared by the production schema, in its order"),
    (C_VIDEO, "a content digest for the video and a peak frame to look at"),
)

# ==================================================================== annotation states
LABELED = "LABELED"
AMBIGUOUS = "AMBIGUOUS"
UNOBSERVABLE = "UNOBSERVABLE"
UNKNOWN = "UNKNOWN"
REQUIRES_REVIEW = "REQUIRES_REVIEW"
NOT_ANNOTATED = "NOT_ANNOTATED"
CONFLICT = "CONFLICT"
ANNOTATION_STATES = (LABELED, AMBIGUOUS, UNOBSERVABLE, UNKNOWN, REQUIRES_REVIEW,
                     NOT_ANNOTATED, CONFLICT)

# AMBIGUOUS and UNOBSERVABLE are NOT merged. They send a reviewer to different work: one
# says two classes genuinely fit, the other says the evidence to choose is not visible.
STATE_MEANING = {
    LABELED: "a single stroke class is asserted",
    AMBIGUOUS: "more than one stroke class is genuinely supported by the evidence",
    UNOBSERVABLE: "the evidence needed to determine the stroke is not visible or not "
                  "sufficient",
    UNKNOWN: "the reviewer cannot place the event in the vocabulary at all",
    REQUIRES_REVIEW: "queued for a further reviewer before any label is accepted",
    NOT_ANNOTATED: "no human has looked at this event",
    CONFLICT: "independent reviewers disagree; no winner is chosen automatically",
}

# ==================================================================== packet contents
# `SHOT_ANNOTATION_PROTOCOL.md` §10. The permitted list is short on purpose.
PACKET_ALLOWED_FIELDS = (
    "packet_id", "packet_version", "protocol_version", "taxonomy_version",
    "window", "context_frames", "peak_frame", "player_reference", "menu",
    "unclear_reasons", "label_meaning", "instructions",
)

# What a packet may never carry. Feature VALUES are on this list: a reviewer shown the
# pipeline's measurements is being shown a version of the pipeline's answer.
PACKET_FORBIDDEN_FIELDS = (
    "classification_label", "classifier", "label", "prediction", "predicted_class",
    "prediction_probability", "probability", "class_probabilities", "confidence",
    "model_probability", "model_confidence", "score", "decision", "recommendation",
    "suggested_label", "feature_vector", "features", "features_measured",
    "feature_completeness_ratio", "availability_mask", "feature_status",
    "attribution_status", "classification_status", "split", "partition",
    "training_eligible", "video_path", "local_video_path", "source_video_reference",
)

# ==================================================================== ground truth
GROUND_TRUTH_FIELDS = ("ground_truth_label", "classification_label",
                       "prediction_probability")
GROUND_TRUTH_SOURCE = "INDEPENDENT_HUMAN_ANNOTATION"

# ==================================================================== policies
INTER_RATER_POLICY_NOT_APPROVED = "INTER_RATER_POLICY_NOT_APPROVED"
CONFLICT_POLICY_NOT_APPROVED = "CONFLICT_RESOLUTION_POLICY_NOT_APPROVED"
INSUFFICIENT_PROJECT_GROUND_TRUTH = "INSUFFICIENT_PROJECT_GROUND_TRUTH"

# ==================================================================== blockers
B_NO_REVIEWER = "NO_ELIGIBLE_DOMAIN_REVIEWER_REGISTERED"
B_NOT_ANNOTATED = "NO_HUMAN_ANNOTATION_EXISTS"
B_DEFINITION = "STROKE_DEFINITION_NOT_APPROVED"
B_INTER_RATER = INTER_RATER_POLICY_NOT_APPROVED
B_CONFLICT_POLICY = CONFLICT_POLICY_NOT_APPROVED
B_SMALL = INSUFFICIENT_PROJECT_GROUND_TRUTH
BLOCKERS = (B_NO_REVIEWER, B_NOT_ANNOTATED, B_DEFINITION, B_INTER_RATER,
            B_CONFLICT_POLICY, B_SMALL)


class AnnotationRefused(RuntimeError):
    """Raised when an annotation is attempted by somebody who may not make one."""


def _read(path: str) -> Optional[dict]:
    if not os.path.exists(path):
        return None
    try:
        with io.open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):                            # pragma: no cover
        return None


def _digest(payload: Any, size: int = 16) -> str:
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:size]


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


# ==================================================================== candidates
def annotation_candidates(analyses: Optional[Dict[str, Sequence[dict]]] = None
                          ) -> List[Dict[str, Any]]:
    """
    Every project event a reviewer could legitimately be asked to label.

    The COUNT IS COMPUTED, never written down. Each candidate carries its own
    per-requirement verdict, so an event that drops out of the set says which requirement
    it lost rather than simply disappearing.
    """
    schema = TS.feature_schema()
    names = list(schema["feature_names"])
    existing = annotations_by_event()

    rows: List[Dict[str, Any]] = []
    for event in TS.project_candidates(analyses):
        vector = event.get("feature_vector") or {}
        present = list(vector)
        met = {
            C_EVENT: bool(event.get("event_id")),
            C_FEATURES: bool(present),
            C_SCHEMA: bool(present) and present == [n for n in names if n in vector],
            C_VIDEO: bool(event.get("video_digest")) and event.get("peak_frame")
            is not None,
        }
        mine = existing.get(event.get("event_id")) or []
        rows.append({
            "analysis_id": event.get("analysis_id"),
            "event_id": event.get("event_id"),
            "video_digest": event.get("video_digest"),
            "peak_frame": event.get("peak_frame"),
            "player": event.get("player") or event.get("track_id"),
            "feature_schema_version": schema["feature_schema_version"],
            "feature_status": ("PRESENT" if met[C_FEATURES] else "ABSENT"),
            "features_present": len(present),
            "features_declared": len(names),
            "annotation_status": _state_of(mine),
            "annotation_count": len(mine),
            "requirements": {name: met[name] for name, _ in CANDIDATE_REQUIREMENTS},
            "eligible": all(met.values()),
            "unmet": [name for name, _ in CANDIDATE_REQUIREMENTS if not met[name]],
            "candidate_source": PROJECT_SOURCE,
        })
    return rows


def eligible_candidates(analyses: Optional[Dict[str, Sequence[dict]]] = None
                        ) -> List[Dict[str, Any]]:
    """The candidates that clear all four requirements."""
    return [row for row in annotation_candidates(analyses) if row["eligible"]]


# ==================================================================== the blind packet
def packet_id(analysis_id: str, event_id: str) -> str:
    """
    An OPAQUE packet identifier.

    The protocol is explicit that a path or id can leak the answer — the found corpus
    stores clips under names like `Backhand_clear/...`. A digest cannot carry a label,
    and it is stable, so the same event yields the same packet id across runs.
    """
    return "pkt_" + _digest([PACKET_VERSION, analysis_id, event_id], 12)


def blind_packet(candidate: Dict[str, Any]) -> Dict[str, Any]:
    """
    What a reviewer sees before annotating: the footage reference, the menu, nothing else.

    Built field by field from an ALLOWED list rather than by copying a candidate and
    deleting the risky keys — a copy-then-delete leaks the first field somebody forgets.
    `verify_packet` re-checks the result against the forbidden list, so the two would have
    to fail together.
    """
    peak = candidate.get("peak_frame")
    context = None
    if isinstance(peak, int):
        # A window around the contact, supplied BY THE PACKET. The protocol is explicit
        # that reviewers do not choose windows: a reviewer-chosen window makes the
        # annotation unit vary by reviewer.
        context = {"first_frame": max(0, peak - CONTEXT_FRAMES),
                   "last_frame": peak + CONTEXT_FRAMES,
                   "frames_either_side": CONTEXT_FRAMES}
    return {
        "packet_id": packet_id(candidate.get("analysis_id"), candidate.get("event_id")),
        "packet_version": PACKET_VERSION,
        "protocol_version": annotation_protocol_version(),
        "taxonomy_version": STK.taxonomy_version(),
        "window": context,
        "context_frames": CONTEXT_FRAMES,
        "peak_frame": peak,
        # A CLIP-LOCAL reference only. Not a name, not a global identity: the protocol
        # asks for "near side" / "far side" as drawn boxes.
        "player_reference": candidate.get("player_reference") or "the player at contact",
        "menu": list(ANN.annotation_labels()),
        "unclear_reasons": list(ANN.UNCLEAR_REASONS),
        "label_meaning": dict(ANN.LABEL_MEANING),
        "instructions":
            "Watch the window and choose one label. If two classes genuinely fit, choose "
            "UNCLEAR with reason AMBIGUOUS. If you cannot see what you need, choose "
            "UNCLEAR with reason UNOBSERVABLE. There is no default and no suggestion.",
    }


CONTEXT_FRAMES = 30


def verify_packet(packet: Dict[str, Any]) -> Dict[str, Any]:
    """
    Whether a packet is safe to show a reviewer.

    Checks the rendered packet against the forbidden list, at any depth: a nested block
    is exactly how a classifier field would arrive unnoticed.
    """
    found: List[str] = []

    def walk(node: Any, path: str = "") -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key in PACKET_FORBIDDEN_FIELDS:
                    found.append(f"{path}{key}")
                walk(value, f"{path}{key}.")
        elif isinstance(node, list):
            for item in node:
                walk(item, path)

    walk(packet)
    unexpected = [key for key in packet if key not in PACKET_ALLOWED_FIELDS]
    return {
        "service_version": SERVICE_VERSION,
        "safe": not found and not unexpected,
        "forbidden_fields_found": found,
        "fields_outside_the_allowed_list": unexpected,
        "allowed_fields": list(PACKET_ALLOWED_FIELDS),
        "why_a_whitelist":
            "the packet is assembled from an allowed list rather than filtered from a "
            "candidate. Filtering leaks the first field somebody forgets to remove.",
    }


# ==================================================================== the queue
def annotation_queue(reviewer_id: str,
                     analyses: Optional[Dict[str, Sequence[dict]]] = None
                     ) -> Dict[str, Any]:
    """
    The blind packets for one reviewer, in an order randomised PER REVIEWER.

    The protocol requires this so a run of similar events cannot create the same drift in
    two reviewers. The seed is derived from the reviewer id, so the order is random
    between reviewers and identical across runs for one reviewer — reproducible without
    being predictable from model output.

    Nothing about the ordering reads a prediction, a confidence or a class. The full
    eligible set is queued: no sampling, no "easy examples first", no class balancing.
    """
    candidates = eligible_candidates(analyses)
    seed = int(_digest([PACKET_VERSION, str(reviewer_id)], 8), 16)
    ordered = sorted(candidates, key=lambda row: (row["analysis_id"], row["event_id"]))
    shuffler = random.Random(seed)
    shuffler.shuffle(ordered)
    return {
        "service_version": SERVICE_VERSION,
        "annotation_packet_version": PACKET_VERSION,
        "reviewer_id": reviewer_id,
        "randomization_seed": seed,
        "seed_source": "sha256 of (packet version, reviewer id) — never a model score",
        "packets": [blind_packet(row) for row in ordered],
        "packet_count": len(ordered),
        "candidates_total": len(candidates),
        "sampling": "NONE — every eligible event is queued in full",
        "ordering_inputs": ["packet_version", "reviewer_id"],
        "ordering_excludes": ["model confidence", "predicted class", "difficulty",
                              "class balance"],
        "event_reference": {
            packet_id(row["analysis_id"], row["event_id"]): {
                "analysis_id": row["analysis_id"], "event_id": row["event_id"]}
            for row in ordered},
        "event_reference_note":
            "kept OUTSIDE the packets, so a reviewer's view carries an opaque id while "
            "the recorded annotation can still name the exact event.",
    }


# ==================================================================== the reviewer gate
def reviewer_gate(reviewer_id: Optional[str] = None,
                  roster: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    Who may create project ground truth, and whether anybody currently can.

    Delegated to `domain_review_service`: the roster, the roles and the refusal of this
    process's own identity all live there. A second copy of that rule could disagree with
    the first, and the disagreement would decide who gets to define a stroke.

    `roster` defaults to the registered reviewers. It is a parameter so the recording
    path can be exercised against a supplied roster — a path that has never executed is
    one that breaks the day a real reviewer registers.
    """
    roster = DRV.reviewers() if roster is None else list(roster)
    eligible = DRV.domain_reviewers(roster)
    named = None
    if reviewer_id:
        named = next((r for r in roster if r.get("reviewer_id") == reviewer_id), None)

    # A blocker about THIS reviewer comes first when one was named. The registry-wide
    # blocker is context: a caller who asked about a specific person and was told
    # "nobody is registered" has to work out for themselves that the person they named
    # is a developer.
    specific: List[str] = []
    if reviewer_id and not named:
        specific.append(f"reviewer {reviewer_id!r} is not registered")
    elif named and named.get("reviewer_role") not in DRV.DOMAIN_DECISION_ROLES:
        specific.append(
            f"role {named.get('reviewer_role')!r} may not make a domain judgement")
    elif named and not str(named.get("qualification_basis") or "").strip():
        specific.append("the reviewer's qualification_basis is blank")

    blockers: List[str] = list(specific)
    if not eligible:
        blockers.append(B_NO_REVIEWER)
    return {
        "service_version": SERVICE_VERSION,
        "permitted": bool(named) and not blockers,
        "eligible_roles": list(DRV.DOMAIN_DECISION_ROLES),
        "refused_roles": [role for role in DRV.REVIEWER_ROLES
                          if role not in DRV.DOMAIN_DECISION_ROLES],
        "registered_reviewers": len(roster),
        "eligible_reviewers": len(eligible),
        "reviewer": named,
        "blockers": blockers,
        "qualification_is_never_inferred":
            "qualification_basis is free text a human supplied. Nothing derives it from "
            "a role string, an email domain, or a history of previous annotations.",
        "this_process_cannot_register_itself":
            "register_reviewer refuses the identities in "
            "threshold_authority.FORBIDDEN_AUTHORITIES.",
    }


# ==================================================================== recording
# `feature_fingerprint` is defined further down. Resolved at call time, so the ordering
# is a readability choice: the recording path reads top-down, the checks live together.
def record_annotation(candidate: Dict[str, Any],
                      label: str,
                      reviewer_id: str,
                      rationale: str,
                      unclear_reason: Optional[str] = None,
                      reviewer_kind: str = ANN.INDEPENDENT_HUMAN,
                      history: Optional[List[dict]] = None,
                      roster: Optional[Sequence[dict]] = None,
                      analyses: Optional[Dict[str, Sequence[dict]]] = None
                      ) -> Dict[str, Any]:
    """
    One human annotation, appended to the history. NEVER overwrites an earlier one.

    Label validation is delegated to `stroke_annotation_service.annotate`, which owns the
    vocabulary and the UNCLEAR-reason rule. This function adds what the phase requires on
    top: the reviewer gate, the rationale, and the event/video identity the annotation
    points at.

    `history` IS the store and is appended to in place. Appending to a copy would make
    this look append-only while recording nothing — a failure mode that is silent and
    total, and one this repository has already shipped once.
    """
    gate = reviewer_gate(reviewer_id, roster)
    if not gate["permitted"]:
        raise AnnotationRefused(
            f"{reviewer_id!r} may not create ground truth: "
            f"{gate['blockers'][0] if gate['blockers'] else B_NO_REVIEWER}")
    if not rationale or not str(rationale).strip():
        raise AnnotationRefused(
            "a rationale is required: a label nobody explained cannot be adjudicated")
    if not candidate.get("event_id") or not candidate.get("video_digest"):
        raise AnnotationRefused(
            "an annotation must name the exact event and the video it came from")

    base = ANN.annotate(
        event_id=candidate["event_id"], analysis_id=candidate["analysis_id"],
        label=label, annotator_id=reviewer_id, reviewer_kind=reviewer_kind,
        unclear_reason=unclear_reason, event={})
    reviewer = gate["reviewer"]
    record = dict(base)
    record.update({
        "annotation_id": "ann_" + _digest(
            [candidate["analysis_id"], candidate["event_id"], reviewer_id,
             base["annotation_timestamp"]], 16),
        "video_digest": candidate["video_digest"],
        "peak_frame": candidate.get("peak_frame"),
        "reviewer_id": reviewer_id,
        "reviewer_role": reviewer.get("reviewer_role"),
        "reviewer_qualification_basis": reviewer.get("qualification_basis"),
        "annotation_status": _status_for(label, unclear_reason),
        "source_evidence_reference": {
            "analysis_id": candidate["analysis_id"],
            "event_id": candidate["event_id"],
            "video_digest": candidate["video_digest"],
            "peak_frame": candidate.get("peak_frame"),
            "packet_id": packet_id(candidate["analysis_id"], candidate["event_id"]),
        },
        "rationale": rationale,
        # Captured BEFORE the annotation is returned, so the label is bound to the exact
        # feature vector it was made against. Bolting it on afterwards left the newest
        # annotation on an event without one, and the immutability check then read
        # NOT_CHECKED for a vector that had in fact never moved.
        "feature_fingerprint": feature_fingerprint(candidate, analyses),
        "created_at": base["annotation_timestamp"],
        "protocol_version": annotation_protocol_version(),
        "label_specification_version": ANN.specification().get("specification_version"),
        "label_specification_protocol_version": ANN.specification().get(
            "protocol_version"),
        "taxonomy_version": STK.taxonomy_version(),
        "feature_schema_version": TS.feature_schema()["feature_schema_version"],
        "candidate_source": PROJECT_SOURCE,
        # The two fields that must stay empty until a model exists AND is applied.
        "classification_label": None,
        "prediction_probability": None,
        "ground_truth_source": GROUND_TRUTH_SOURCE,
    })
    history = history if history is not None else []
    history.append(record)
    return record


def _status_for(label: str, unclear_reason: Optional[str]) -> str:
    """The annotation state a label implies. AMBIGUOUS and UNOBSERVABLE stay apart."""
    if label == ANN.UNCLEAR:
        return AMBIGUOUS if unclear_reason == ANN.AMBIGUOUS else UNOBSERVABLE
    if label in (ANN.OTHER, ANN.NOT_A_SHOT):
        return UNKNOWN
    return LABELED


# The STATE vocabulary is the interface a reviewer works in. `UNCLEAR` is a member of the
# underlying LABEL vocabulary that `stroke_annotation_service` owns; it is not a state,
# and no state here is named UNCLEAR. This table is the only place the two vocabularies
# meet, so a reviewer choosing AMBIGUOUS can never be recorded as UNOBSERVABLE by a second
# translation somewhere else.
STATE_TO_LABEL = {
    AMBIGUOUS: (ANN.UNCLEAR, ANN.AMBIGUOUS),
    UNOBSERVABLE: (ANN.UNCLEAR, ANN.UNOBSERVABLE),
    UNKNOWN: (ANN.OTHER, None),
    REQUIRES_REVIEW: (ANN.OTHER, None),
}
STATES_WITHOUT_A_LABEL = tuple(STATE_TO_LABEL)


def label_for_state(state: str, label: Optional[str] = None
                    ) -> Tuple[str, Optional[str]]:
    """
    The label vocabulary entry a reviewer's STATE corresponds to.

    LABELED is the only state that carries a class, and it requires one. Every other
    state maps to a non-stroke entry, so a reviewer who cannot name a class never has a
    class recorded for them.
    """
    if state not in ANNOTATION_STATES or state in (NOT_ANNOTATED, CONFLICT):
        raise AnnotationRefused(
            f"{state!r} is not a state a reviewer may submit; choose from "
            f"{tuple(s for s in ANNOTATION_STATES if s not in (NOT_ANNOTATED, CONFLICT))}")
    if state == LABELED:
        if not label:
            raise AnnotationRefused("LABELED requires a class from the taxonomy")
        return label, None
    if label:
        raise AnnotationRefused(f"{state} does not take a class label")
    return STATE_TO_LABEL[state]


def _state_of(annotations: Sequence[dict]) -> str:
    """One event's overall state across every annotation it has."""
    if not annotations:
        return NOT_ANNOTATED
    independent = [a for a in annotations
                   if a.get("reviewer_kind") == ANN.INDEPENDENT_HUMAN]
    labels = {a.get("ground_truth_label") for a in independent}
    if len(labels) > 1:
        return CONFLICT
    return (annotations[0].get("annotation_status")
            or _status_for(annotations[0].get("ground_truth_label"),
                           annotations[0].get("unclear_reason")))


# ==================================================================== the corpus
def annotations_by_event(corpus: Optional[dict] = None) -> Dict[str, List[dict]]:
    """
    Every recorded annotation, grouped by event, read from THE ground-truth corpus.

    `SHOT_GROUND_TRUTH_CORPUS.json` is the one corpus. This phase publishes a projection
    over it for reporting; it does not open a second store, because two stores would
    eventually hold two different answers for one event.
    """
    document = corpus if corpus is not None else (_read(CORPUS_PATH) or {})
    grouped: Dict[str, List[dict]] = {}
    for record in document.get("events") or []:
        event_id = record.get("event_id")
        if event_id:
            grouped.setdefault(event_id, []).append(record)
    return grouped


def conflicts(corpus: Optional[dict] = None) -> List[Dict[str, Any]]:
    """
    Events whose independent reviewers disagree. Every annotation is preserved.

    No winner is chosen. There is no approved conflict-resolution policy, and majority
    vote is not a substitute for one — with two reviewers there is no majority, and with
    three a 2:1 split is a disagreement somebody has to adjudicate.
    """
    out: List[Dict[str, Any]] = []
    for event_id, records in sorted(annotations_by_event(corpus).items()):
        independent = [r for r in records
                       if r.get("reviewer_kind") == ANN.INDEPENDENT_HUMAN]
        labels = sorted({r.get("ground_truth_label") for r in independent})
        if len(labels) > 1:
            out.append({
                "event_id": event_id,
                "analysis_id": records[0].get("analysis_id"),
                "labels": labels,
                "annotations": records,
                "annotation_count": len(records),
                "status": CONFLICT,
                "resolution": None,
                "resolution_policy": CONFLICT_POLICY_NOT_APPROVED,
                "automatic_resolution": "REFUSED",
                "why": "no approved conflict-resolution policy exists, so the "
                       "disagreement stands and needs a named adjudicator",
            })
    return out


INTER_RATER_POLICY_APPROVED = "INTER_RATER_POLICY_APPROVED"

# What an approved inter-rater policy has to say. Every one is a decision the approving
# authority makes; none has a default, and a policy missing any of them is incomplete
# rather than partially in force.
INTER_RATER_POLICY_FIELDS = (
    ("independent_reviewer_definition", "who counts as an independent reviewer"),
    ("double_annotation_scope", "which events are annotated twice — all, or a sample"),
    ("agreement_metric", "how agreement is calculated"),
    ("ambiguous_treatment", "how AMBIGUOUS and UNOBSERVABLE are treated"),
    ("conflict_definition", "what counts as a disagreement"),
    ("adjudication_authority", "which role may settle one"),
    ("minimum_agreement", "the required level, or an explicit statement that none is set"),
)


def inter_rater_policy(stored: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    The approved inter-rater agreement requirement, read from the stored approval.

    AN EARLIER VERSION RETURNED `NOT_APPROVED` UNCONDITIONALLY. It was a hardcoded
    constant with no way in: there was no function, file or command by which an approving
    authority could record a policy, so this gate could never open no matter what any
    human decided. That is the same defect shape as `approved_target_labels` looking for
    a condition key nobody publishes — a gate whose closed state is correct today and
    permanent by accident.

    Nothing is invented here still. `threshold` comes from the stored policy or stays
    None, and a policy that sets no minimum is recorded as setting none rather than
    being given one.
    """
    document = stored if stored is not None else _read(POLICY_PATH)
    policy = (document or {}).get("inter_rater_policy") or {}
    approved = bool(policy.get("approved"))
    missing = [name for name, _ in INTER_RATER_POLICY_FIELDS if not policy.get(name)]
    if approved and missing:                                 # pragma: no cover
        approved = False
    return {
        "service_version": SERVICE_VERSION,
        "state": INTER_RATER_POLICY_APPROVED if approved
        else INTER_RATER_POLICY_NOT_APPROVED,
        "approved": approved,
        "threshold": policy.get("minimum_agreement") if approved else None,
        "metric": policy.get("agreement_metric") if approved else None,
        "policy": policy or None,
        "required_fields": [name for name, _ in INTER_RATER_POLICY_FIELDS],
        "missing_fields": missing,
        "approver_id": policy.get("approver_id"),
        "approver_role": policy.get("approver_role"),
        "approved_at": policy.get("approved_at"),
        "reason":
            "No approved policy states how much reviewer agreement is enough, and none "
            "is invented here. The annotation protocol additionally withholds kappa when "
            "expected chance agreement exceeds 0.9, which a skewed stroke prevalence "
            "produces." if not approved else
            "approved by a named authority; every figure below comes from that policy",
        "minimum_independent_reviewers_for_agreement": 2,
        "agreement_with_fewer": "NOT_MEASURABLE — never 1.0, and never fabricated",
        "how_to_approve":
            "scripts/record_domain_governance.py approve-policy, by a reviewer whose "
            "role permits a domain decision. Before this existed the gate had no way in.",
    }


# ==================================================================== quality control
def quality_control(analyses: Optional[Dict[str, Sequence[dict]]] = None,
                    corpus: Optional[dict] = None) -> Dict[str, Any]:
    """
    The counts §11 asks for, each tallied from the records rather than asserted.

    "Annotated" is not "validated". One reviewer's label is one opinion with a name on
    it; calling that a validated dataset would skip the agreement the protocol requires.
    """
    candidates = annotation_candidates(analyses)
    eligible = [row for row in candidates if row["eligible"]]
    grouped = annotations_by_event(corpus)

    states = {state: 0 for state in ANNOTATION_STATES}
    for row in eligible:
        states[_state_of(grouped.get(row["event_id"]) or [])] += 1

    per_label: Dict[str, int] = {}
    for records in grouped.values():
        for record in records:
            label = record.get("ground_truth_label")
            if label:
                per_label[label] = per_label.get(label, 0) + 1

    annotated = len(eligible) - states[NOT_ANNOTATED]
    return {
        "service_version": SERVICE_VERSION,
        "project_events_with_features": len(eligible),
        "project_events_total": len(candidates),
        "total_candidates": len(eligible),
        "annotated": annotated,
        "unannotated": states[NOT_ANNOTATED],
        "labeled": states[LABELED],
        "ambiguous": states[AMBIGUOUS],
        "unobservable": states[UNOBSERVABLE],
        "unknown": states[UNKNOWN],
        "requires_review": states[REQUIRES_REVIEW],
        "conflicted": len(conflicts(corpus)),
        "approved_ground_truth": _approved_count(analyses, corpus),
        "per_label": per_label,
        "by_state": states,
        "state_meaning": dict(STATE_MEANING),
        "annotated_is_not_validated":
            "an annotated event has one named opinion attached. Agreement between "
            "independent reviewers is a separate measurement, and its policy is "
            + INTER_RATER_POLICY_NOT_APPROVED,
        "inter_rater_policy": inter_rater_policy(),
    }


def _approved_count(analyses=None, corpus=None) -> int:
    """Annotations that have cleared every acceptance gate. Currently structurally 0."""
    return len(approved_ground_truth(analyses, corpus))


def approved_ground_truth(analyses: Optional[Dict[str, Sequence[dict]]] = None,
                          corpus: Optional[dict] = None,
                          approvals: Optional[Sequence[dict]] = None
                          ) -> List[Dict[str, Any]]:
    """
    Annotations accepted as project ground truth.

    ANNOTATION_REVIEW_COMPLETED is not GROUND_TRUTH_APPROVED. An annotation is accepted
    only when the stroke definitions it used are themselves approved — a label applied
    against a definition nobody has ratified records what one person meant by the word,
    which is not the same as what the project means by it.
    """
    approval = DRV.get_definition_approval_status(approvals=approvals)
    if not approval.get("definition_approved"):
        return []
    out = []                                                 # pragma: no cover
    for event_id, records in annotations_by_event(corpus).items():
        if _state_of(records) == LABELED:
            out.append(records[-1])
    return out


# ==================================================================== training candidates
TRAINING_CANDIDATE_REQUIREMENTS = (
    ("HUMAN_GROUND_TRUTH", "an accepted human label for the event"),
    ("PROJECT_FEATURE_VECTOR", "a vector from the project's own extractor"),
    ("TAXONOMY_VERSION", "the taxonomy version the label was applied under"),
    ("REVIEWER_PROVENANCE", "reviewer id, role and qualification basis"),
    ("EVENT_IDENTITY", "analysis id and event id"),
    ("VIDEO_IDENTITY", "the content digest of the video"),
    ("NO_CONFLICT", "no unresolved disagreement on the event"),
    ("NO_LEAKAGE", "the annotation names the video it was drawn from"),
)


def training_candidates(analyses: Optional[Dict[str, Sequence[dict]]] = None,
                        corpus: Optional[dict] = None) -> Dict[str, Any]:
    """
    Events that WOULD be usable for training — marked, never trained.

    The next phase builds the split. This one only says which rows would be admissible,
    and with no accepted ground truth the answer is none.
    """
    grouped = annotations_by_event(corpus)
    conflicted = {row["event_id"] for row in conflicts(corpus)}
    accepted = {record.get("event_id") for record in
                approved_ground_truth(analyses, corpus)}

    rows = []
    for candidate in eligible_candidates(analyses):
        records = grouped.get(candidate["event_id"]) or []
        latest = records[-1] if records else {}
        met = {
            "HUMAN_GROUND_TRUTH": candidate["event_id"] in accepted,
            "PROJECT_FEATURE_VECTOR": candidate["requirements"][C_FEATURES],
            "TAXONOMY_VERSION": bool(latest.get("taxonomy_version")),
            "REVIEWER_PROVENANCE": bool(latest.get("reviewer_id")
                                        and latest.get("reviewer_role")
                                        and latest.get(
                                            "reviewer_qualification_basis")),
            "EVENT_IDENTITY": bool(candidate["event_id"] and candidate["analysis_id"]),
            "VIDEO_IDENTITY": bool(candidate["video_digest"]),
            "NO_CONFLICT": candidate["event_id"] not in conflicted,
            "NO_LEAKAGE": (not latest or latest.get("video_digest")
                           == candidate["video_digest"]),
        }
        rows.append({
            "analysis_id": candidate["analysis_id"],
            "event_id": candidate["event_id"],
            "training_candidate": all(met.values()),
            "requirements": met,
            "unmet": [name for name, _ in TRAINING_CANDIDATE_REQUIREMENTS
                      if not met[name]],
        })
    return {
        "service_version": SERVICE_VERSION,
        "requirements": [{"requirement": name, "needs": needs}
                         for name, needs in TRAINING_CANDIDATE_REQUIREMENTS],
        "rows": rows,
        "training_candidates": sum(1 for row in rows if row["training_candidate"]),
        "do_not_train": "marking a row admissible is not training it. No estimator is "
                        "fitted in this phase and none is fitted by this module ever.",
    }


# ==================================================================== readiness
def readiness(analyses: Optional[Dict[str, Sequence[dict]]] = None,
              corpus: Optional[dict] = None) -> Dict[str, Any]:
    """
    ANNOTATION_AVAILABLE and DATASET_READY, calculated SEPARATELY.

    One valid human annotation makes annotation available. Dataset readiness needs every
    criterion the dataset service already enforces, and a small corpus is reported as
    small rather than promoted for being non-empty.
    """
    from streamlit_app.services import stroke_training_set_service as TSS

    control = quality_control(analyses, corpus)
    gate = reviewer_gate()
    approval = DRV.get_definition_approval_status()
    dataset = TSS.dataset_readiness(analyses)

    annotation_available = control["annotated"] > 0
    blockers: List[str] = []
    if not gate["eligible_reviewers"]:
        blockers.append(B_NO_REVIEWER)
    if not annotation_available:
        blockers.append(B_NOT_ANNOTATED)
    if not approval.get("definition_approved"):
        blockers.append(B_DEFINITION)
    blockers.append(B_INTER_RATER)
    if control["conflicted"]:
        blockers.append(B_CONFLICT_POLICY)                   # pragma: no cover
    if control["approved_ground_truth"] < control["total_candidates"]:
        blockers.append(B_SMALL)

    return {
        "service_version": SERVICE_VERSION,
        "annotation_available": annotation_available,
        "annotation_review_completed": (control["annotated"]
                                        == control["total_candidates"]
                                        and control["total_candidates"] > 0),
        "ground_truth_approved": control["approved_ground_truth"] > 0,
        "dataset_ready": bool(dataset["dataset_ready"]),
        "states": {
            "ANNOTATION_AVAILABLE": annotation_available,
            "DATASET_READY": bool(dataset["dataset_ready"]),
        },
        "blockers": blockers,
        "first_blocker": blockers[0] if blockers else None,
        "dataset_blockers": dataset["blockers"],
        "small_dataset_note":
            f"{control['total_candidates']} eligible project events is a small corpus. "
            f"No minimum sample count is invented here: the existing policy declares "
            f"none, so sufficiency is reported as {B_SMALL} rather than judged against a "
            f"number chosen to make the answer come out yes.",
        "availability_is_not_readiness":
            "one valid annotation makes ANNOTATION_AVAILABLE true and changes nothing "
            "else. DATASET_READY has its own criteria and its own service.",
        "public_data_stays_separate":
            "the public annotations remain VIDEO_UNAVAILABLE and are not merged with "
            "these events. Similar-looking labels are not the same provenance.",
    }


def counts(analyses: Optional[Dict[str, Sequence[dict]]] = None,
           corpus: Optional[dict] = None) -> Dict[str, Any]:
    """Every figure the annotation report quotes."""
    control = quality_control(analyses, corpus)
    ready = readiness(analyses, corpus)
    candidates = training_candidates(analyses, corpus)
    return {
        "service_version": SERVICE_VERSION,
        "project_events_with_features": control["project_events_with_features"],
        "annotated": control["annotated"],
        "unannotated": control["unannotated"],
        "ambiguous": control["ambiguous"],
        "unobservable": control["unobservable"],
        "unknown": control["unknown"],
        "conflicted": control["conflicted"],
        "approved_ground_truth": control["approved_ground_truth"],
        "training_candidates": candidates["training_candidates"],
        "per_label": control["per_label"],
        "annotation_available": ready["annotation_available"],
        "dataset_ready": ready["dataset_ready"],
        "blockers": ready["blockers"],
        "eligible_reviewers": reviewer_gate()["eligible_reviewers"],
    }


def published() -> Dict[str, Any]:
    """The written artefacts, for readers that must not recompute them."""
    queue = _read(QUEUE_PATH)
    ground_truth = _read(GROUND_TRUTH_PATH)
    status = _read(STATUS_PATH)
    missing = [name for name, value in (("PROJECT_ANNOTATION_QUEUE.json", queue),
                                        ("PROJECT_STROKE_GROUND_TRUTH.json",
                                         ground_truth),
                                        ("PROJECT_GROUND_TRUTH_STATUS.json", status))
               if not value]
    return {
        "service_version": SERVICE_VERSION,
        "state": "ABSENT" if missing else "PUBLISHED",
        "missing_artefacts": missing,
        "queue": queue,
        "ground_truth": ground_truth,
        "status": status,
    }


# ==================================================================== feature immutability
def feature_fingerprint(candidate: Dict[str, Any],
                        analyses: Optional[Dict[str, Sequence[dict]]] = None) -> str:
    """
    A digest over the event's production feature vector, taken from the live pipeline.

    Recorded before an annotation and re-checked after, so a reviewer's activity cannot
    silently change a measurement. Computed from the vector the extractor publishes, not
    from anything the packet or the annotation carries — those never contain features.
    """
    for event in TS.project_candidates(analyses):
        if event.get("event_id") == candidate.get("event_id"):
            return _digest([event.get("feature_vector") or {}], 32)
    return "UNKNOWN:feature_fingerprint"


FEATURE_VECTOR_MUTATED = "FEATURE_VECTOR_MUTATED"


def verify_feature_immutability(candidate: Dict[str, Any],
                                recorded_fingerprint: Optional[str],
                                analyses: Optional[Dict[str, Sequence[dict]]] = None
                                ) -> Dict[str, Any]:
    """
    Whether the feature vector is byte-identical to the one the annotation was made
    against.

    A change is reported as FEATURE_VECTOR_MUTATED and blocks the event: an annotation
    describes a specific measurement, and a label attached to a vector that has since
    moved is a label for something else.
    """
    current = feature_fingerprint(candidate, analyses)
    if not recorded_fingerprint:
        return {"state": NOT_CHECKED, "matches": None,
                "recorded": None, "current": current,
                "reason": "no fingerprint was recorded with the annotation"}
    return {
        "state": "MATCHES" if current == recorded_fingerprint else FEATURE_VECTOR_MUTATED,
        "matches": current == recorded_fingerprint,
        "recorded": recorded_fingerprint,
        "current": current,
        "reason": "" if current == recorded_fingerprint else
        "the production feature vector changed after the annotation was recorded; the "
        "label describes a measurement that no longer exists",
    }


NOT_CHECKED = "NOT_CHECKED"


# ==================================================================== second review
def review_assignments(analyses: Optional[Dict[str, Sequence[dict]]] = None,
                       corpus: Optional[dict] = None) -> Dict[str, Any]:
    """
    Which events still need a first review and which need an independent second.

    The protocol measures agreement only over events annotated by two or more
    INDEPENDENT_HUMAN reviewers, so a second pass is not optional bookkeeping — it is the
    only thing that turns one person's opinion into a measurable one.
    """
    grouped = annotations_by_event(corpus)
    first, second, done = [], [], []
    for candidate in eligible_candidates(analyses):
        records = [r for r in (grouped.get(candidate["event_id"]) or [])
                   if r.get("reviewer_kind") == ANN.INDEPENDENT_HUMAN]
        reviewers = {r.get("reviewer_id") for r in records}
        entry = {"analysis_id": candidate["analysis_id"],
                 "event_id": candidate["event_id"],
                 "packet_id": packet_id(candidate["analysis_id"],
                                        candidate["event_id"]),
                 "independent_reviews": len(reviewers),
                 "reviewers": sorted(r for r in reviewers if r)}
        if not reviewers:
            first.append(entry)
        elif len(reviewers) == 1:
            second.append(entry)
        else:
            done.append(entry)
    return {
        "service_version": SERVICE_VERSION,
        "awaiting_first_review": first,
        "awaiting_second_review": second,
        "double_annotated": done,
        "first_review_completed": len(second) + len(done),
        "second_review_completed": len(done),
        "double_annotated_count": len(done),
        "annotation_required": len(first) + len(second),
        "independence_rule":
            "a second review is assigned to a DIFFERENT reviewer, receives the same "
            "blind packet, and is recorded without either reviewer seeing the other's "
            "label, rationale or the agreement status.",
    }


def second_review_packet(candidate: Dict[str, Any],
                         first_reviewer_id: Optional[str] = None,
                         corpus: Optional[dict] = None) -> Dict[str, Any]:
    """
    The packet for an independent second review: byte-identical to the first.

    It is the SAME blind packet. Nothing about the first review reaches it — not the
    label, not the rationale, not the fact that a first review exists. A second reviewer
    who can tell they are second is a second reviewer who can guess what to agree with.
    """
    return blind_packet(candidate)


def may_review(candidate: Dict[str, Any], reviewer_id: str,
               corpus: Optional[dict] = None,
               roster: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    Whether this reviewer may annotate this event, and why not when they may not.

    A reviewer cannot review the same event twice: a second annotation from the same
    person is not independent, and counting it toward agreement would measure how
    consistent one person is and report it as how reliable the label is.
    """
    gate = reviewer_gate(reviewer_id, roster)
    records = annotations_by_event(corpus).get(candidate.get("event_id")) or []
    already = [r for r in records if r.get("reviewer_id") == reviewer_id]
    blockers = list(gate["blockers"])
    if already:
        blockers.append(
            f"{reviewer_id!r} has already annotated this event; a repeat is not an "
            f"independent second review")
    return {
        "service_version": SERVICE_VERSION,
        "permitted": gate["permitted"] and not already,
        "reviewer_permitted": gate["permitted"],
        "already_reviewed": bool(already),
        "existing_reviewers": sorted({r.get("reviewer_id") for r in records
                                      if r.get("reviewer_id")}),
        "blockers": blockers,
        "nothing_about_the_first_review_is_returned":
            "this answers whether the reviewer may proceed. It does not return the "
            "existing label, rationale or state.",
    }


# ==================================================================== agreement
def inter_rater_agreement(analyses: Optional[Dict[str, Sequence[dict]]] = None,
                          corpus: Optional[dict] = None) -> Dict[str, Any]:
    """
    Raw agreement over events annotated by two or more INDEPENDENT_HUMAN reviewers.

    Computed from human annotations ONLY. A model prediction is never a rater: comparing
    a human to a classifier measures whether the human agrees with the machine, which is
    the opposite of what agreement is for. Public dataset labels are not raters either —
    they describe different footage.

    No threshold is applied and no verdict is given. With no approved policy, "good
    agreement" is not a statement this repository can make.
    """
    grouped = annotations_by_event(corpus)
    pairs = []
    agreement_count = 0
    for event_id, records in sorted(grouped.items()):
        independent = [r for r in records
                       if r.get("reviewer_kind") == ANN.INDEPENDENT_HUMAN]
        by_reviewer = {}
        for record in independent:
            by_reviewer.setdefault(record.get("reviewer_id"), record)
        if len(by_reviewer) < 2:
            continue
        states = {r.get("annotation_status") for r in by_reviewer.values()}
        labels = {r.get("ground_truth_label") for r in by_reviewer.values()}
        agreed = len(labels) == 1 and len(states) == 1
        agreement_count += 1 if agreed else 0
        pairs.append({
            "event_id": event_id,
            "reviewers": sorted(r for r in by_reviewer if r),
            "labels": sorted(l for l in labels if l),
            "states": sorted(s for s in states if s),
            "agreed": agreed,
        })
    policy = inter_rater_policy()
    return {
        "service_version": SERVICE_VERSION,
        "total_double_annotated": len(pairs),
        "agreement_count": agreement_count,
        "disagreement_count": len(pairs) - agreement_count,
        "pairs": pairs,
        "raters": "INDEPENDENT_HUMAN annotations only",
        "excluded_raters": ["classifier predictions", "model confidence",
                            "synthetic labels", "public dataset labels"],
        "policy_status": policy["state"],
        "policy_threshold": policy["threshold"],
        "agreement_rate": (round(agreement_count / len(pairs), 6) if pairs else None),
        "agreement_rate_is_not_a_verdict":
            "a rate is a count divided by a count. Whether it is high enough is a policy "
            "question, and the policy is " + policy["state"],
        "kappa": None,
        "kappa_withheld_because":
            "the protocol withholds kappa when expected chance agreement exceeds 0.9, "
            "which a skewed stroke prevalence produces. It is not computed here at all "
            "while fewer than two reviewers exist.",
        "measurable": len(pairs) > 0,
        "not_measurable_reason": None if pairs else
        "fewer than two independent reviewers have annotated any event, so agreement is "
        "NOT_MEASURABLE — never 1.0, and never fabricated",
    }


# ==================================================================== adjudication
ADJUDICATION_RESOLVED = "RESOLVED"
ADJUDICATION_UNRESOLVED = "UNRESOLVED"


def adjudicate(conflict: Dict[str, Any],
               final_state: str,
               adjudicator_id: str,
               rationale: str,
               final_label: Optional[str] = None,
               history: Optional[List[dict]] = None,
               roster: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    Resolve one conflict, by a named authorised adjudicator, as an ADDITIONAL record.

    Both original annotations stay exactly as they are. The adjudicated label is a third
    record, so the disagreement remains visible after it is settled — an adjudication
    that erased the two originals would make a reversal impossible to audit.

    The adjudicator may return AMBIGUOUS. That is a valid outcome under the protocol and
    the event is then excluded from accuracy metrics while remaining in the ambiguity
    rate.
    """
    gate = reviewer_gate(adjudicator_id, roster)
    if not gate["permitted"]:
        raise AnnotationRefused(
            f"{adjudicator_id!r} may not adjudicate: "
            f"{gate['blockers'][0] if gate['blockers'] else B_NO_REVIEWER}")
    if not rationale or not str(rationale).strip():
        raise AnnotationRefused("an adjudication requires its rationale")
    if adjudicator_id in {a.get("reviewer_id") for a in conflict.get("annotations") or []}:
        raise AnnotationRefused(
            "the adjudicator must be a THIRD person: one of the disagreeing reviewers "
            "cannot settle their own disagreement")
    label, unclear_reason = label_for_state(final_state, final_label)
    record = {
        "service_version": SERVICE_VERSION,
        "adjudication_id": "adj_" + _digest(
            [conflict.get("event_id"), adjudicator_id, _now()], 16),
        "conflict_id": conflict.get("conflict_id"),
        "event_id": conflict.get("event_id"),
        "analysis_id": conflict.get("analysis_id"),
        "final_state": final_state,
        "final_label": final_label,
        "ground_truth_label": label,
        "unclear_reason": unclear_reason,
        "adjudicator_id": adjudicator_id,
        "adjudicator_role": gate["reviewer"].get("reviewer_role"),
        "qualification_basis": gate["reviewer"].get("qualification_basis"),
        "rationale": rationale,
        "timestamp": _now(),
        "resolution_status": ADJUDICATION_RESOLVED,
        "originals_preserved": True,
        "reviewer_kind": ANN.ADJUDICATOR,
        "classification_label": None,
        "prediction_probability": None,
        "protocol_version": annotation_protocol_version(),
        "taxonomy_version": STK.taxonomy_version(),
    }
    history = history if history is not None else []
    history.append(record)
    return record


def conflict_records(analyses: Optional[Dict[str, Sequence[dict]]] = None,
                     corpus: Optional[dict] = None) -> List[Dict[str, Any]]:
    """Conflicts with a stable id and their adjudication state."""
    adjudications = {}
    for record in (corpus or _read(CORPUS_PATH) or {}).get("events") or []:
        if record.get("resolution_status") == ADJUDICATION_RESOLVED:
            adjudications[record.get("event_id")] = record
    out = []
    for row in conflicts(corpus):
        resolution = adjudications.get(row["event_id"])
        out.append(dict(row, **{
            "conflict_id": "cft_" + _digest([row["event_id"], sorted(row["labels"])], 12),
            "reviewer_1_annotation": row["annotations"][0],
            "reviewer_2_annotation": row["annotations"][1]
            if len(row["annotations"]) > 1 else None,
            "conflict_status": (ADJUDICATION_RESOLVED if resolution
                                else ADJUDICATION_UNRESOLVED),
            "resolution": resolution,
            "adjudicator_available": bool(reviewer_gate()["eligible_reviewers"]),
        }))
    return out


# ==================================================================== ground truth approval
APPROVAL_CONDITIONS = (
    ("AUTHORIZED_REVIEWER", "the annotation was made by an eligible domain reviewer"),
    ("VALID_PROTOCOL", "the annotation records the corpus's protocol version"),
    ("VALID_TAXONOMY", "the annotation records the taxonomy version it used"),
    ("DEFINITION_APPROVED", "the stroke definitions are approved"),
    ("DOMAIN_QUESTIONS_RESOLVED", "every open domain question is resolved"),
    ("HUMAN_ANNOTATION_EXISTS", "a human annotation exists for the event"),
    ("SUPPORTED_LABEL_OR_STATE", "the label or state is in the approved vocabulary"),
    ("NO_UNRESOLVED_CONFLICT", "no disagreement is outstanding"),
    ("INTER_RATER_SATISFIED", "the inter-rater requirement is met"),
    ("ADJUDICATION_WHERE_REQUIRED", "any conflict has an authorised adjudication"),
    ("COMPLETE_PROVENANCE", "reviewer, role, qualification, rationale and timestamps"),
    ("NO_CLASSIFIER_LEAKAGE", "no model output appears in the annotation"),
    ("STABLE_FEATURE_IDENTITY", "the feature vector is unchanged since annotation"),
)

YES, NO, NOT_APPLICABLE, BLOCKED = "YES", "NO", "NOT_APPLICABLE", "BLOCKED"
GATE_VALUES = (YES, NO, NOT_APPLICABLE, NOT_CHECKED, BLOCKED)


def ground_truth_approval(candidate: Dict[str, Any],
                          analyses: Optional[Dict[str, Sequence[dict]]] = None,
                          corpus: Optional[dict] = None,
                          governance: Optional[Dict[str, Any]] = None
                          ) -> Dict[str, Any]:
    """
    Whether ONE event's annotation may be accepted as project ground truth.

    Thirteen conditions, every one of which must pass. A submitted label is a review
    activity; ground truth is a decision about that activity, and the two are separated
    so a reviewer's opinion cannot promote itself.

    `governance` defaults to the live approval status. It is a parameter so the POSITIVE
    path can be verified against ephemeral fixtures: without it there is no way to show
    this gate opens once real decisions exist, and an approval path nobody has executed
    is one that breaks on the day it is needed.
    """
    records = annotations_by_event(corpus).get(candidate.get("event_id")) or []
    latest = records[-1] if records else {}
    approval = governance or DRV.get_definition_approval_status()
    # The SUMMARY, not the raw list. `DRV.questions()` returns the twelve question
    # records; the approval status carries the derived `unresolved` set, which is the
    # thing this gate is about. A hasattr guess between the two picked the list and
    # asked it for a key.
    unresolved = list((approval.get("questions") or {}).get("unresolved") or [])
    conflicted = {row["event_id"] for row in conflict_records(analyses, corpus)
                  if row["conflict_status"] == ADJUDICATION_UNRESOLVED}
    agreement = inter_rater_agreement(analyses, corpus)
    immutability = verify_feature_immutability(
        candidate, latest.get("feature_fingerprint"), analyses)

    met = {
        "AUTHORIZED_REVIEWER": (YES if latest.get("reviewer_role")
                                in DRV.DOMAIN_DECISION_ROLES else NO),
        "VALID_PROTOCOL": (YES if latest.get("protocol_version")
                           == annotation_protocol_version() else NO),
        "VALID_TAXONOMY": (YES if latest.get("taxonomy_version")
                           == STK.taxonomy_version() else NO),
        "DEFINITION_APPROVED": YES if approval.get("definition_approved") else NO,
        "DOMAIN_QUESTIONS_RESOLVED": NO if unresolved else YES,
        "HUMAN_ANNOTATION_EXISTS": YES if records else NO,
        "SUPPORTED_LABEL_OR_STATE": (
            YES if latest.get("annotation_status") in ANNOTATION_STATES else NO),
        "NO_UNRESOLVED_CONFLICT": (
            NO if candidate.get("event_id") in conflicted else YES),
        "INTER_RATER_SATISFIED": (
            BLOCKED if inter_rater_policy()["state"] == INTER_RATER_POLICY_NOT_APPROVED
            else (YES if agreement["measurable"] else NO)),
        "ADJUDICATION_WHERE_REQUIRED": (
            NOT_APPLICABLE if candidate.get("event_id") not in conflicted else NO),
        "COMPLETE_PROVENANCE": (
            YES if all(latest.get(field) for field in
                       ("reviewer_id", "reviewer_role",
                        "reviewer_qualification_basis", "rationale", "created_at"))
            else NO),
        "NO_CLASSIFIER_LEAKAGE": (
            YES if records and latest.get("classification_label") is None
            and latest.get("prediction_probability") is None else
            (NO if records else NOT_CHECKED)),
        "STABLE_FEATURE_IDENTITY": (
            YES if immutability["matches"] else
            (NOT_CHECKED if immutability["state"] == NOT_CHECKED else NO)),
    }
    unmet = [name for name, _ in APPROVAL_CONDITIONS if met[name] != YES
             and met[name] != NOT_APPLICABLE]
    return {
        "service_version": SERVICE_VERSION,
        "event_id": candidate.get("event_id"),
        "approved": not unmet,
        "conditions": [{"condition": name, "value": met[name], "needs": needs}
                       for name, needs in APPROVAL_CONDITIONS],
        "unmet": unmet,
        "first_failing_condition": unmet[0] if unmet else None,
        "feature_immutability": immutability,
        "a_submitted_label_is_not_ground_truth":
            "a label is review activity. Ground truth is a decision about that activity, "
            "and it is taken against approved definitions.",
    }


# ==================================================================== training eligibility
TRAINING_GATES = (
    ("EVENT_VALID", "a canonical contact event with a stable identity"),
    ("FEATURE_SCHEMA_COMPATIBLE", "the production feature schema, in its order"),
    ("HUMAN_ANNOTATED", "an annotation by an independent human"),
    ("APPROVED_LABEL", "a label from the approved active taxonomy"),
    ("DEFINITION_APPROVED", "the stroke definitions are approved"),
    ("DOMAIN_QUESTIONS_RESOLVED", "every open domain question is resolved"),
    ("REVIEWER_AUTHORIZED", "the reviewer holds a domain-decision role"),
    ("CONFLICT_RESOLVED", "no unresolved disagreement"),
    ("INTER_RATER_REQUIREMENTS_SATISFIED", "the agreement requirement is met"),
    ("GROUND_TRUTH_APPROVED", "the annotation is accepted as ground truth"),
    ("SPLIT_ASSIGNED", "a partition assigned by the existing split policy"),
    ("LEAKAGE_CHECK_PASSED", "no event shares a match across partitions"),
)


def training_eligibility(analyses: Optional[Dict[str, Sequence[dict]]] = None,
                         corpus: Optional[dict] = None,
                         governance: Optional[Dict[str, Any]] = None,
                         approvals: Optional[Sequence[dict]] = None
                         ) -> Dict[str, Any]:
    """
    The twelve gates between an annotated event and a training row.

    Every gate carries YES / NO / NOT_APPLICABLE / NOT_CHECKED / BLOCKED. A gate that
    could not be evaluated is not NO, and none of them is ever a zero: a gate nobody
    reached and a gate that failed send a reader to different work.
    """
    approval = governance or DRV.get_definition_approval_status()
    # The SUMMARY, not the raw list. `DRV.questions()` returns the twelve question
    # records; the approval status carries the derived `unresolved` set, which is the
    # thing this gate is about. A hasattr guess between the two picked the list and
    # asked it for a key.
    unresolved = list((approval.get("questions") or {}).get("unresolved") or [])
    policy = inter_rater_policy()
    conflicted = {row["event_id"] for row in conflict_records(analyses, corpus)
                  if row["conflict_status"] == ADJUDICATION_UNRESOLVED}
    grouped = annotations_by_event(corpus)

    rows = []
    for candidate in eligible_candidates(analyses):
        records = grouped.get(candidate["event_id"]) or []
        latest = records[-1] if records else {}
        accepted = ground_truth_approval(candidate, analyses, corpus,
                                         approval)
        gates = {
            "EVENT_VALID": YES if candidate["requirements"][C_EVENT] else NO,
            "FEATURE_SCHEMA_COMPATIBLE": (
                YES if candidate["requirements"][C_SCHEMA] else NO),
            "HUMAN_ANNOTATED": YES if records else NO,
            "APPROVED_LABEL": (
                NOT_CHECKED if not records else
                (YES if latest.get("ground_truth_label")
                 in TS.approved_target_labels(approvals)["approved_target_labels"]
                 else NO)),
            "DEFINITION_APPROVED": YES if approval.get("definition_approved") else NO,
            "DOMAIN_QUESTIONS_RESOLVED": NO if unresolved else YES,
            "REVIEWER_AUTHORIZED": (
                NOT_CHECKED if not records else
                (YES if latest.get("reviewer_role") in DRV.DOMAIN_DECISION_ROLES
                 else NO)),
            "CONFLICT_RESOLVED": (
                NOT_APPLICABLE if candidate["event_id"] not in conflicted else NO),
            "INTER_RATER_REQUIREMENTS_SATISFIED": (
                BLOCKED if policy["state"] == INTER_RATER_POLICY_NOT_APPROVED else NO),
            "GROUND_TRUTH_APPROVED": YES if accepted["approved"] else NO,
            "SPLIT_ASSIGNED": (
                NOT_CHECKED if not accepted["approved"] else NO),
            "LEAKAGE_CHECK_PASSED": (
                NOT_CHECKED if not accepted["approved"] else NO),
        }
        unmet = [name for name, _ in TRAINING_GATES
                 if gates[name] not in (YES, NOT_APPLICABLE)]
        rows.append({
            "analysis_id": candidate["analysis_id"],
            "event_id": candidate["event_id"],
            "gates": gates,
            "unmet": unmet,
            "first_failing_gate": unmet[0] if unmet else None,
            "training_eligible": not unmet,
        })
    counted = {}
    for row in rows:
        for name, value in row["gates"].items():
            counted.setdefault(name, {value: 0})
            counted[name][value] = counted[name].get(value, 0) + 1
    first_failing = None
    for name, _ in TRAINING_GATES:
        if any(row["gates"][name] not in (YES, NOT_APPLICABLE) for row in rows):
            first_failing = name
            break
    return {
        "service_version": SERVICE_VERSION,
        "gate_values": list(GATE_VALUES),
        "gates": [{"gate": name, "needs": needs} for name, needs in TRAINING_GATES],
        "rows": rows,
        "training_eligible": sum(1 for row in rows if row["training_eligible"]),
        "by_gate": counted,
        "first_failing_gate": first_failing,
        "split_unit": "MATCH",
        "split_note":
            "the split unit stays MATCH and comes from the existing split policy. "
            "Annotation order, reviewer identity and classifier output are not inputs to "
            "it, and no partition is assigned before the dataset gates pass.",
        "a_missing_gate_is_not_a_zero":
            "NOT_CHECKED means the gate was never reached; BLOCKED means an approval it "
            "depends on does not exist. Neither is NO, and none of them is 0.",
    }


# ==================================================================== governance history
def governance_revision(previous: Optional[Dict[str, Any]],
                        new_decision: str,
                        reviewer: Dict[str, Any],
                        reason: str,
                        history: Optional[List[dict]] = None) -> Dict[str, Any]:
    """
    A correction to an earlier governance decision, recorded as a NEW revision.

    The previous decision is preserved inside the revision and left in the history. A
    reversal that overwrote the original would make the record show only the final
    answer, and an audit needs to see that somebody changed their mind and why.
    """
    if not reason or not str(reason).strip():
        raise AnnotationRefused("a revision requires its reason")
    if not reviewer or reviewer.get("reviewer_role") not in DRV.DOMAIN_DECISION_ROLES:
        raise AnnotationRefused("only a domain reviewer may revise a governance decision")
    history = history if history is not None else []
    record = {
        "service_version": SERVICE_VERSION,
        "revision_id": "rev_" + _digest([new_decision, reviewer.get("reviewer_id"),
                                         _now()], 16),
        "revision_number": len(history) + 1,
        "previous_decision": previous,
        "new_decision": new_decision,
        "reviewer": reviewer,
        "reviewer_id": reviewer.get("reviewer_id"),
        "reviewer_role": reviewer.get("reviewer_role"),
        "qualification_basis": reviewer.get("qualification_basis"),
        "reason": reason,
        "timestamp": _now(),
        "supersedes": (previous or {}).get("revision_id"),
        "append_only": True,
    }
    history.append(record)
    return record


# ==================================================================== the final audit
FINAL_AUDIT_CHECKS = (
    ("HUMAN_PROVENANCE", "every label names the human who applied it"),
    ("AUTHORIZED_REVIEWERS", "every annotator holds a domain-decision role"),
    ("DEFINITIONS_APPROVED", "every target definition is approved"),
    ("QUESTIONS_RESOLVED", "all twelve domain questions are resolved"),
    ("INTER_RATER_POLICY_APPROVED", "an approved inter-rater policy exists"),
    ("CONFLICTS_RESOLVED", "no disagreement is outstanding"),
    ("FEATURES_UNCHANGED", "every feature vector matches its annotation fingerprint"),
    ("NO_CLASSIFIER_OUTPUT", "no model label or probability appears in the corpus"),
    ("NO_PUBLIC_LABELS", "no public dataset label entered the project corpus"),
    ("SPLIT_ISOLATION", "no match straddles two partitions"),
    ("NO_DUPLICATE_EVENT", "no event appears twice as approved ground truth"),
    ("NO_EVENT_BOTH_WAYS", "no event is simultaneously approved and blocked"),
)


def final_ground_truth_audit(analyses: Optional[Dict[str, Sequence[dict]]] = None,
                             corpus: Optional[dict] = None,
                             governance: Optional[Dict[str, Any]] = None,
                             approvals: Optional[Sequence[dict]] = None
                             ) -> Dict[str, Any]:
    """
    The twelve checks that must all pass before a corpus may be called ready.

    Run over whatever is actually there. With an empty corpus most checks are vacuous —
    there is no unauthorised reviewer among zero reviewers — and saying PASS for those
    would be true and misleading, so a check with nothing to examine reports VACUOUS and
    the audit as a whole cannot pass on vacuity alone.
    """
    from streamlit_app.services import domain_review_service as DRV

    approval = governance or DRV.get_definition_approval_status()
    unresolved = list((approval.get("questions") or {}).get("unresolved") or [])
    states = DRV.definition_states(approvals)
    records = [r for group in annotations_by_event(corpus).values() for r in group]
    conflicted = [row for row in conflict_records(analyses, corpus)
                  if row["conflict_status"] == ADJUDICATION_UNRESOLVED]
    policy = inter_rater_policy()
    approved_events = {r.get("event_id") for r in
                       approved_ground_truth(analyses, corpus, approvals)}
    eligibility = training_eligibility(analyses, corpus, governance, approvals)
    blocked_events = {row["event_id"] for row in eligibility["rows"]
                      if not row["training_eligible"]}

    PASS, FAIL, VACUOUS = "PASS", "FAIL", "VACUOUS"

    def verdict(condition: bool, examined: int) -> str:
        if not examined:
            return VACUOUS
        return PASS if condition else FAIL

    mutated = []
    for record in records:
        candidate = next((c for c in eligible_candidates(analyses)
                          if c["event_id"] == record.get("event_id")), None)
        if not candidate:
            continue
        if not verify_feature_immutability(
                candidate, record.get("feature_fingerprint"), analyses)["matches"]:
            mutated.append(record.get("event_id"))

    public_labels = [r for r in records
                     if r.get("candidate_source") != PROJECT_SOURCE]
    leaked = [r for r in records if r.get("classification_label") is not None
              or r.get("prediction_probability") is not None]
    unauthorised = [r for r in records
                    if r.get("reviewer_role") not in DRV.DOMAIN_DECISION_ROLES]
    anonymous = [r for r in records if not r.get("reviewer_id")]
    duplicates = [event for event in approved_events
                  if len([r for r in records if r.get("event_id") == event
                          and r.get("annotation_status") == LABELED]) > 1]
    both_ways = sorted(approved_events & blocked_events)
    split = split_isolation(analyses)

    results = {
        "HUMAN_PROVENANCE": verdict(not anonymous, len(records)),
        "AUTHORIZED_REVIEWERS": verdict(not unauthorised, len(records)),
        "DEFINITIONS_APPROVED": verdict(
            all(row["approval_status"] == DRV.APPROVED for row in states), len(states)),
        "QUESTIONS_RESOLVED": verdict(not unresolved, 12),
        "INTER_RATER_POLICY_APPROVED": verdict(policy["approved"], 1),
        "CONFLICTS_RESOLVED": verdict(not conflicted, len(records)),
        "FEATURES_UNCHANGED": verdict(not mutated, len(records)),
        "NO_CLASSIFIER_OUTPUT": verdict(not leaked, len(records)),
        "NO_PUBLIC_LABELS": verdict(not public_labels, len(records)),
        "SPLIT_ISOLATION": verdict(split["isolated"], split["groups"]),
        "NO_DUPLICATE_EVENT": verdict(not duplicates, len(approved_events)),
        "NO_EVENT_BOTH_WAYS": verdict(not both_ways, len(approved_events)),
    }
    failed = [name for name, _ in FINAL_AUDIT_CHECKS if results[name] == FAIL]
    vacuous = [name for name, _ in FINAL_AUDIT_CHECKS if results[name] == VACUOUS]
    return {
        "service_version": SERVICE_VERSION,
        "checks": [{"check": name, "result": results[name], "verifies": verifies}
                   for name, verifies in FINAL_AUDIT_CHECKS],
        "passed": [name for name, _ in FINAL_AUDIT_CHECKS if results[name] == PASS],
        "failed": failed,
        "vacuous": vacuous,
        "audit_passes": not failed and not vacuous,
        "evidence": {
            "annotations_examined": len(records),
            "anonymous_labels": anonymous,
            "unauthorised_annotators": sorted(
                {r.get("reviewer_id") for r in unauthorised}),
            "unresolved_questions": unresolved,
            "unresolved_conflicts": [row["event_id"] for row in conflicted],
            "mutated_features": mutated,
            "classifier_leaks": [r.get("event_id") for r in leaked],
            "public_labels": [r.get("event_id") for r in public_labels],
            "duplicate_events": duplicates,
            "events_both_approved_and_blocked": both_ways,
            "split": split,
        },
        "a_vacuous_check_is_not_a_pass":
            "with no annotations, 'no unauthorised annotator' is true and says nothing. "
            "Those checks report VACUOUS, and the audit cannot pass while any remains.",
    }


def split_isolation(analyses: Optional[Dict[str, Sequence[dict]]] = None
                    ) -> Dict[str, Any]:
    """
    Whether any match straddles two partitions, read from the frozen split.

    The split unit stays MATCH. Annotation order, reviewer identity and classifier output
    are not inputs to it — this only reports what the frozen plan already decided.
    """
    frozen = (TS.published().get("split") or {})
    overlaps = {name: sum(len(pairs) for pairs in (frozen.get(name) or {}).values())
                for name in ("group_overlaps", "match_overlaps", "match_name_overlaps",
                             "source_video_overlaps", "set_overlaps")}
    groups = (frozen.get("public_groups") or 0) + (frozen.get("project_groups") or 0)
    return {
        "split_unit": frozen.get("split_unit"),
        "groups": groups,
        "overlaps": overlaps,
        "isolated": bool(frozen) and not any(overlaps.values()),
        "inputs_excluded": ["annotation order", "reviewer identity",
                            "classifier confidence", "predicted class"],
    }
