"""
STROKE ANNOTATION — the vocabulary a human reviewer may use, and the record they produce.

WHAT THIS LAYER IS
    The annotation contract: a label set, a record shape, and the multi-annotator
    agreement rules. It reads the canonical events from `shot_event_service` and the
    definitions from `STROKE_LABEL_SPECIFICATION.json`.

WHAT IT IS NOT
    A classifier, an annotator, or an adjudicator. It never produces a label. Every
    `ground_truth_label` must come from an explicit `annotate()` call carrying a named
    annotator; there is no code path that reads a classifier output into one, and a test
    walks this module's AST to prove it.

THE ANNOTATION VOCABULARY IS NOT THE PRODUCTION TAXONOMY
    OTHER, UNCLEAR and NOT_A_SHOT are things a reviewer may say. They are not shot names,
    they are never added to SHOT_LABEL_TAXONOMY.json, and they can never reach
    ACTIVE_LABELS. A reviewer needs a way to decline; the classifier does not gain a class
    because a reviewer used it.

TWO STATES THE BRIEF CALLS ONE
    The brief asks for UNCLEAR — "I cannot reliably determine the class".
    `SHOT_ANNOTATION_PROTOCOL.md` §4 already splits that into two rulings, and the split is
    finer and better motivated:

        AMBIGUOUS     the event is visible and sits genuinely between two target classes
        UNOBSERVABLE  the event cannot be seen well enough to judge at all

    So UNCLEAR is the label, and `unclear_reason` carries which of the protocol's two
    applies. Adding a third parallel "cannot decide" state would have made the vocabulary
    worse, not more complete.

WHY OTHER IS NOT THE SAME AS UNCLEAR
    OTHER   "I can identify this event, and it is not one of our seven classes."
    UNCLEAR "I cannot reliably determine which class this is."
    A reviewer who is sure the shot is a push has identified it; forcing that into
    UNCLEAR would record uncertainty that does not exist, and forcing it into DRIVE would
    record a class nobody chose.
"""
from __future__ import annotations

import datetime
import io
import json
import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import shot_event_service as SE                 # noqa: E402

SERVICE_VERSION = "stroke_annotation_service/1"
ANNOTATION_VERSION = "stroke_annotation/1"

SPEC_PATH = os.path.join(ROOT, "STROKE_LABEL_SPECIFICATION.json")
PROTOCOL_PATH = os.path.join(ROOT, "SHOT_ANNOTATION_PROTOCOL.md")

# ==================================================================== vocabulary
# The seven target stroke classes. Read from the specification so this module cannot
# hold a different seven than the document defining them.
NOT_A_SHOT = "NOT_A_SHOT"
OTHER = "OTHER"
UNCLEAR = "UNCLEAR"
NON_STROKE_LABELS = (OTHER, UNCLEAR, NOT_A_SHOT)

# The protocol's two reasons a reviewer may be unable to decide.
AMBIGUOUS = "AMBIGUOUS"
UNOBSERVABLE = "UNOBSERVABLE"
UNCLEAR_REASONS = (AMBIGUOUS, UNOBSERVABLE)

NOT_ANNOTATED = "NOT_ANNOTATED"

LABEL_MEANING = {
    OTHER: "A genuine shot event that is not one of the seven target classes. Chosen "
           "instead of rounding to the nearest class.",
    UNCLEAR: "The class cannot be reliably determined. Requires a reason: AMBIGUOUS (the "
             "event sits between two classes) or UNOBSERVABLE (it cannot be seen well "
             "enough to judge).",
    NOT_A_SHOT: "The event is not a shot at all. The contact layer is unvalidated, so a "
                "reviewer must be able to reject the premise of the packet.",
}

# Reviewer kinds, matching src/eval/ground_truth_workflow. A MODEL_ASSISTED annotation
# never counts toward independent agreement.
INDEPENDENT_HUMAN = "INDEPENDENT_HUMAN"
MODEL_ASSISTED = "MODEL_ASSISTED"
ADJUDICATOR = "ADJUDICATOR"
REVIEWER_KINDS = (INDEPENDENT_HUMAN, MODEL_ASSISTED, ADJUDICATOR)

# Agreement outcomes. There is deliberately no MAJORITY.
AGREEMENT = "AGREEMENT"
DISAGREEMENT = "DISAGREEMENT"
NOT_MEASURABLE = "NOT_MEASURABLE"
AGREEMENT_STATES = (AGREEMENT, DISAGREEMENT, NOT_MEASURABLE)

NO_AUTOMATIC_ADJUDICATION = (
    "A disagreement stays a disagreement. No majority is taken and no label is chosen "
    "for the reviewers: SHOT_ANNOTATION_PROTOCOL.md §9 requires a third independent "
    "person, and no approved adjudication policy exists in this repository.")


class AnnotationError(ValueError):
    """A violation of the annotation contract. Never caught to continue."""


# ==================================================================== specification
def specification() -> Dict[str, Any]:
    """The label specification, or an ABSENT marker. Never a default."""
    try:
        with io.open(SPEC_PATH, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError) as error:
        return {"status": "ABSENT", "approved": False, "labels": [],
                "reason": str(error)[:200]}


def stroke_labels() -> tuple:
    """The seven target classes, read from the specification."""
    return tuple(entry["label"] for entry in specification().get("labels") or [])


def annotation_labels() -> tuple:
    """
    The full annotation vocabulary: the seven classes plus the three decline states.

    Composed, never written down: the seven come from the specification, so a class added
    or removed there reaches the reviewer's menu without a second edit here.
    """
    return stroke_labels() + NON_STROKE_LABELS


def definition(label: str) -> Dict[str, Any]:
    """
    What a reviewer is told this label means, and whether anyone has approved it.

    `definition` is null on every label today. `existing_wording` carries the two
    hand-authored wordings the repository already contains, with their sources, so a
    reviewer can see what is proposed and an authority can adopt or replace it.
    """
    for entry in specification().get("labels") or []:
        if entry["label"] == label:
            return dict(entry)
    if label in NON_STROKE_LABELS:
        return {"label": label, "status": "ANNOTATION_STATE",
                "definition": LABEL_MEANING[label], "authority": None,
                "note": "An annotation state, not a production taxonomy label."}
    return {"label": label, "status": "NOT_IN_SPECIFICATION", "definition": None}


def pending_definitions() -> List[str]:
    """Every target label whose definition no authority has approved."""
    return [entry["label"] for entry in specification().get("labels") or []
            if entry.get("definition") is None]


def open_questions() -> List[Dict[str, Any]]:
    return list(specification().get("open_questions") or [])


# ==================================================================== the record
def annotate(event_id: str,
             analysis_id: str,
             label: str,
             annotator_id: str,
             reviewer_kind: str = INDEPENDENT_HUMAN,
             unclear_reason: Optional[str] = None,
             event: Optional[dict] = None) -> Dict[str, Any]:
    """
    One human annotation. The ONLY way a `ground_truth_label` comes into existence.

    Every argument is required from the caller: there is no default label, no inferred
    annotator, and no path that reads the classifier's output. `annotator_id` is
    mandatory because an annotation nobody signed cannot be audited, disagreed with, or
    withdrawn.

    Raises rather than coercing. A bad label is a caller error, and silently mapping it
    to the nearest valid one is precisely what this whole layer exists to prevent.
    """
    if not annotator_id or not str(annotator_id).strip():
        raise AnnotationError("an annotation requires a named annotator")
    if reviewer_kind not in REVIEWER_KINDS:
        raise AnnotationError(f"reviewer_kind must be one of {REVIEWER_KINDS}")
    allowed = annotation_labels()
    if label not in allowed:
        raise AnnotationError(f"{label!r} is not in the annotation vocabulary {allowed}")
    if label == UNCLEAR and unclear_reason not in UNCLEAR_REASONS:
        raise AnnotationError(
            f"UNCLEAR requires a reason from {UNCLEAR_REASONS}; the protocol separates "
            f"an event that sits between two classes from one that cannot be seen")
    if label != UNCLEAR and unclear_reason is not None:
        raise AnnotationError("unclear_reason applies only to UNCLEAR")

    event = event or {}
    return {
        "service_version": SERVICE_VERSION,
        "annotation_version": ANNOTATION_VERSION,
        "event_id": event_id,
        "analysis_id": analysis_id,
        "ground_truth_label": label,
        "unclear_reason": unclear_reason,
        "annotator_id": annotator_id,
        "reviewer_kind": reviewer_kind,
        "annotation_timestamp": datetime.datetime.now(
            datetime.timezone.utc).isoformat(),
        # Context copied from the canonical event, so the annotation records the state
        # the reviewer's packet was drawn from. None of it influences the label.
        "frame": event.get("start_frame"),
        "peak_frame": event.get("peak_frame"),
        "player_track_id": (SE._track_key(event["track_id"])
                            if event.get("track_id") is not None else None),
        "attribution_state": event.get("attribution_status"),
        "evidence_level": event.get("attribution_evidence_level"),
        "feature_completeness_ratio": event.get("feature_completeness_ratio"),
        "feature_count": event.get("features_measured"),
        "taxonomy_version": specification().get("taxonomy_version"),
        "definition_status": specification().get("status"),
    }


# ==================================================================== the queue view
def review_packet(event: dict,
                  analysis_id: Optional[str] = None,
                  names: Optional[Dict[str, str]] = None,
                  annotations: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    What a reviewer sees for one event, with the classifier's answer kept apart.

    `classifier` and `ground_truth` are separate blocks and the ground-truth block is
    NOT_ANNOTATED until somebody annotates. Nothing here preselects, defaults to, or
    suggests the classifier's label — the reviewer is answering a different question, and
    showing the machine's answer in the answer slot would be showing them the answer.
    """
    track = event.get("track_id")
    mine = [a for a in (annotations or []) if a.get("event_id") == event.get("event_id")]
    return {
        "service_version": SERVICE_VERSION,
        "event_id": event.get("event_id"),
        "analysis_id": analysis_id,
        "frame": event.get("start_frame"),
        "peak_frame": event.get("peak_frame"),
        "timestamp_seconds": event.get("timestamp_seconds"),
        "player": (names or {}).get(SE._track_key(track)) if track is not None else None,
        "track_id": SE._track_key(track) if track is not None else None,
        "attribution_state": event.get("attribution_status"),
        "evidence_level": event.get("attribution_evidence_level"),
        "feature_completeness_ratio": event.get("feature_completeness_ratio"),
        "feature_count": event.get("features_measured"),
        # THE MACHINE'S ANSWER, under its own heading.
        "classifier": {
            "label": event.get("label"),
            "state": event.get("classification_status"),
            "decision": event.get("decision"),
        },
        # THE HUMAN'S ANSWER. Empty until a human gives one.
        "ground_truth": {
            "label": None if not mine else mine[0].get("ground_truth_label"),
            "state": NOT_ANNOTATED if not mine else "ANNOTATED",
            "annotations": list(mine),
        },
        "menu": annotation_labels(),
        "separation_note":
            "The classifier's label is shown for audit, never as a suggestion. It does "
            "not preselect an answer and it is stored in a different field.",
    }


def menu_rows(labels: Sequence[str], per_row: int = 5) -> tuple:
    """
    The annotation menu laid out in rows, so no view has to compute a column index.

    Layout, not analytics — but it is still arithmetic, and arithmetic belongs in a
    service where a test can tell the two apart. Order is preserved exactly: a menu that
    reordered itself between renders would move the button under a reviewer's cursor.
    """
    items = list(labels)
    return tuple(tuple(items[start:start + per_row])
                 for start in range(0, len(items), per_row))


def stroke_labels_permitted(event: dict) -> Dict[str, Any]:
    """
    §10.A — whether this event is a shot candidate at all.

    Reads the classifier's own emitted label. An event the pipeline never classified is
    still reviewable, but a reviewer choosing a stroke class for it is asserting
    something the packet cannot support, so the UI directs them to NOT_A_SHOT or UNCLEAR.
    """
    is_candidate = bool(event.get("label"))
    return {
        "eligible": is_candidate,
        "reason": "" if is_candidate else
                  "No shot candidate was emitted for this event, so a stroke class "
                  "cannot be asserted from this packet. Use NOT_A_SHOT or UNCLEAR.",
        "available_labels": annotation_labels() if is_candidate
                            else (NOT_A_SHOT, UNCLEAR),
    }


# ==================================================================== agreement
def agreement(annotations: Sequence[dict]) -> Dict[str, Any]:
    """
    Whether the independent human reviewers of one event agree.

    NO MAJORITY IS TAKEN. Three reviewers saying SMASH, SMASH, DRIVE is a DISAGREEMENT,
    not a SMASH: the protocol requires a third independent adjudicator, and picking the
    modal label here would quietly become the adjudication policy nobody approved.
    """
    humans = [a for a in annotations if a.get("reviewer_kind") == INDEPENDENT_HUMAN]
    labels = {a.get("annotator_id"): a.get("ground_truth_label") for a in humans}
    distinct = sorted(set(labels.values()))

    if len(labels) < 2:
        status = NOT_MEASURABLE
    elif len(distinct) == 1:
        status = AGREEMENT
    else:
        status = DISAGREEMENT

    return {
        "service_version": SERVICE_VERSION,
        "status": status,
        "independent_human_reviewers": len(labels),
        "by_annotator": labels,
        "distinct_labels": distinct,
        # Present ONLY when every independent reviewer said the same thing.
        "agreed_label": distinct[0] if status == AGREEMENT else None,
        "model_assisted_excluded": len(
            [a for a in annotations if a.get("reviewer_kind") == MODEL_ASSISTED]),
        "no_automatic_adjudication": NO_AUTOMATIC_ADJUDICATION,
        "reason": ("agreement needs two independent human reviewers; "
                   f"{len(labels)} present") if status == NOT_MEASURABLE else "",
    }


def corpus_summary(annotations: Sequence[dict]) -> Dict[str, Any]:
    """Per-event agreement across a set of annotations. Counts only, no verdicts."""
    by_event: Dict[str, List[dict]] = {}
    for record in annotations or []:
        by_event.setdefault(record.get("event_id"), []).append(record)

    states: Dict[str, int] = {}
    labels: Dict[str, int] = {}
    for event_id, records in by_event.items():
        state = agreement(records)["status"]
        states[state] = states.get(state, 0) + 1
        for record in records:
            key = str(record.get("ground_truth_label"))
            labels[key] = labels.get(key, 0) + 1

    return {
        "service_version": SERVICE_VERSION,
        "events_annotated": len(by_event),
        "annotations": len(annotations or []),
        "agreement_states": states,
        "label_counts": labels,
        "annotators": sorted({a.get("annotator_id") for a in (annotations or [])}),
        "no_automatic_adjudication": NO_AUTOMATIC_ADJUDICATION,
    }


# ==================================================================== readiness
DEFINITION_APPROVED = "DEFINITION_APPROVED"
ANNOTATION_AVAILABLE = "ANNOTATION_AVAILABLE"

# The seven states the reports must keep apart. Never collapsed.
PIPELINE_STATES = (DEFINITION_APPROVED, ANNOTATION_AVAILABLE, "DATASET_READY",
                   "MODEL_TRAINED", "MODEL_EVALUATED", "ACTIVATION_APPROVED",
                   "PRODUCTION_VALIDATED")


def readiness(annotations: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """Which of the seven states hold. All are False on this build."""
    from streamlit_app.services import shuttleset_service as SSET
    from streamlit_app.services import stroke_dataset_service as DS

    spec = specification()
    pending = pending_definitions()
    corpus = corpus_summary(annotations or [])

    states = {state: False for state in PIPELINE_STATES}
    states[DEFINITION_APPROVED] = bool(spec.get("approved")) and not pending
    states[ANNOTATION_AVAILABLE] = corpus["events_annotated"] > 0

    return {
        "service_version": SERVICE_VERSION,
        "states": states,
        "pending_definitions": pending,
        "open_questions": len(open_questions()),
        "annotated_events": corpus["events_annotated"],
        "shuttleset_mapping": (SSET.mapping().get("totals") or {}),
        "activation": DS.activation_report()["activated"],
        "validation_status": "NOT_VALIDATED",
        "order":
            "Definitions are approved, then events are annotated, then a dataset is "
            "built, then a model is trained, then it is evaluated, then a label may "
            "activate, and only then is anything production validated. The order is not "
            "reversible and the states are not interchangeable.",
    }
