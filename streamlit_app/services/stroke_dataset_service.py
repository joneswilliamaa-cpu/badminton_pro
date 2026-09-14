"""
STROKE DATASET & ACTIVATION POLICY — the machinery that would activate a stroke label,
and the refusals that currently stop it.

WHAT THIS LAYER IS
    Three things, none of which is a classifier:

      1. An ANNOTATION QUEUE. One row per canonical shot event, carrying the feature
         vector, the analysis it belongs to, the attribution state, and an EMPTY
         `ground_truth_label` slot for a human to fill.
      2. A SPLIT PLAN by analysis, so no event from a test video can reach training.
      3. An ACTIVATION POLICY evaluator that reports, per label, which of the seven
         requirements is unmet.

WHAT IT IS NOT
    A feature extractor (it reads `shot_event_service`, which reads `shot_features`), a
    second event model, a player resolver, or a training script. It cannot train, because
    the ground-truth corpus is empty; and it cannot activate, because no threshold policy
    has been approved.

THE RULE THAT SHAPES EVERYTHING HERE
    `ground_truth_label` is NEVER populated from `classification_label`. Training a
    classifier on its own output measures self-consistency and reports it as accuracy.
    `_GROUND_TRUTH_IS_INDEPENDENT` states it, and a test walks this module's AST to prove
    no assignment does it.

CURRENT STATE, MEASURED
    SHOT_GROUND_TRUTH_CORPUS.json    0 annotated events, 0 reviewers   -> NO_GROUND_TRUTH_DATA
    EVALUATION_POLICY.json           NOT_APPROVED, all thresholds null -> ACTIVATION_POLICY_NOT_CONFIGURED
    Annotatable events in outputs/   18 (2 complete, 16 partial)       -> STROKE_DATASET_REQUIRED
"""
from __future__ import annotations

import json
import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import shot_event_service as SE                 # noqa: E402
from streamlit_app.services import stroke_service as STK                    # noqa: E402

SERVICE_VERSION = "stroke_dataset_service/1"
FEATURE_SCHEMA_VERSION = "stroke_feature_schema/1"

CORPUS_PATH = os.path.join(ROOT, "SHOT_GROUND_TRUTH_CORPUS.json")
POLICY_PATH = os.path.join(ROOT, "EVALUATION_POLICY.json")
TAXONOMY_PATH = os.path.join(ROOT, "SHOT_LABEL_TAXONOMY.json")

_GROUND_TRUTH_IS_INDEPENDENT = (
    "ground_truth_label is supplied by an independent human reviewer. It is never read "
    "from, defaulted to, or derived from the classifier's own output — a model trained "
    "on its own predictions measures self-consistency and reports it as accuracy.")

# ==================================================================== blocking states
NO_GROUND_TRUTH_DATA = "NO_GROUND_TRUTH_DATA"
STROKE_DATASET_REQUIRED = "STROKE_DATASET_REQUIRED"
ACTIVATION_POLICY_NOT_CONFIGURED = "ACTIVATION_POLICY_NOT_CONFIGURED"
INSUFFICIENT_GROUND_TRUTH = "INSUFFICIENT_GROUND_TRUTH"
NO_HELD_OUT_EVALUATION = "NO_HELD_OUT_EVALUATION"
READY_TO_ACTIVATE = "READY_TO_ACTIVATE"
# A label this policy does not govern. Reporting SHOT_CANDIDATE as NO_GROUND_TRUTH_DATA
# would say an already-active label is blocked, which is false in both halves.
NOT_GOVERNED = "NOT_GOVERNED_BY_STROKE_ACTIVATION_POLICY"

# ==================================================================== prediction states
CLASSIFIED = "CLASSIFIED"
LOW_CONFIDENCE = "LOW_CONFIDENCE"
INSUFFICIENT_FEATURES = "INSUFFICIENT_FEATURES"
UNSUPPORTED_LABEL = "UNSUPPORTED_LABEL"
NO_PREDICTION = "NO_PREDICTION"
PREDICTION_STATES = (CLASSIFIED, LOW_CONFIDENCE, INSUFFICIENT_FEATURES,
                     UNSUPPORTED_LABEL, NO_PREDICTION)

PREDICTION_REASON = {
    CLASSIFIED: "A trained classifier produced a label for this event.",
    LOW_CONFIDENCE: "A trained classifier produced a label below the configured "
                    "confidence threshold.",
    INSUFFICIENT_FEATURES: "The event's feature vector does not satisfy the model's "
                           "required feature schema.",
    UNSUPPORTED_LABEL: "No trained classifier exists for this label.",
    NO_PREDICTION: "No stroke classifier has been trained, so no prediction exists.",
}

# ==================================================================== split roles
TRAIN = "TRAIN"
VALIDATION = "VALIDATION"
TEST = "TEST"
UNASSIGNED = "UNASSIGNED"
SPLIT_ROLES = (TRAIN, VALIDATION, TEST, UNASSIGNED)

# ==================================================================== feature schema
# The feature vector, declared once and versioned. Names are the feature layer's own,
# fully qualified by block, so a vector can never be assembled from two different
# meanings of "speed".
FEATURE_SCHEMA = (
    "motion.pre_contact_speed",
    "motion.pre_contact_direction",
    "motion.pre_observation_count",
    "motion.post_contact_speed",
    "motion.post_contact_direction",
    "motion.post_observation_count",
    "motion.direction_change",
    "motion.curvature_pre",
    "motion.curvature_post",
    "court_geometry.shuttle_court_x",
    "court_geometry.shuttle_court_y",
    "court_geometry.player_court_x",
    "court_geometry.player_court_y",
    "court_geometry.distance_to_net",
    "player_geometry.pose_body_extent_x",
    "player_geometry.pose_body_extent_y",
    "player_geometry.pose_coverage",
    "shuttle_geometry.approach_direction",
    "shuttle_geometry.departure_direction",
)

MEASURED = "MEASURED"


def feature_vector(event: dict) -> Dict[str, Any]:
    """
    The schema features that were MEASURED for this event.

    A feature in any other state is ABSENT from the vector, never present holding 0 or
    None. A zero would be a value the layer did not measure, and an imputed one is a value
    nobody observed — both would be indistinguishable from a real measurement once the
    vector reached a model.
    """
    published = event.get("features") or {}
    out: Dict[str, Any] = {}
    for name in FEATURE_SCHEMA:
        entry = published.get(name)
        if isinstance(entry, dict) and entry.get("state") == MEASURED:
            out[name] = entry.get("value")
    return out


# ==================================================================== the corpus
def ground_truth_corpus() -> Dict[str, Any]:
    """
    The independent-annotation corpus, read from disk. A missing file is an EMPTY corpus.

    Never a default, never a stub with plausible rows: an absent corpus and an empty one
    are the same thing here, and both mean no label exists.
    """
    try:
        with open(CORPUS_PATH, encoding="utf-8") as handle:
            document = json.load(handle)
    except (OSError, ValueError) as error:
        return {"state": "ABSENT", "annotated_events": 0, "reviewers": [],
                "events": [], "reason": str(error)[:200]}
    return document


def annotations_by_event() -> Dict[str, str]:
    """
    event_id -> human label, from the corpus only.

    Returns {} on this build. The classifier's own output is not consulted, and a test
    asserts this function's body never mentions a classification field.
    """
    corpus = ground_truth_corpus()
    out: Dict[str, str] = {}
    for entry in corpus.get("events") or []:
        event_id = entry.get("event_id")
        label = entry.get("ground_truth_label") or entry.get("label")
        reviewer = entry.get("reviewer_kind")
        # Only an INDEPENDENT_HUMAN label counts. A MODEL_ASSISTED row is a proposal.
        if event_id and label and reviewer == "INDEPENDENT_HUMAN":
            out[str(event_id)] = str(label)
    return out


def annotated_event_count() -> int:
    """
    How many events an independent human has labelled.

    A MEASURED zero, not a fallback: the corpus file exists and states 0 with a reason
    ("no independent human reviewer has produced a label for this domain"). An absent
    corpus means the same thing — nobody has labelled anything — so both are 0 rather
    than None.
    """
    corpus = ground_truth_corpus()
    declared = corpus.get("annotated_events")
    if isinstance(declared, int):
        return declared
    return len(corpus.get("events") or [])


def queue_summary(records: Optional[Sequence[dict]] = None,
                  analysis_id: Optional[str] = None,
                  names: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """
    The queue's three headline counts, computed HERE so no view has to.

    Every one is a count of rows in a state; none is a share or a rate.
    """
    rows = annotation_queue(records, analysis_id, names)
    with_features = [row for row in rows if row["feature_vector"]]
    labelled = [row for row in rows if row["annotated"]]
    return {
        "service_version": SERVICE_VERSION,
        "rows": rows,
        "events": len(rows),
        "with_features": len(with_features),
        "annotated": len(labelled),
        "independence": _GROUND_TRUTH_IS_INDEPENDENT,
    }


# ==================================================================== the queue
def annotation_queue(records: Optional[Sequence[dict]] = None,
                     analysis_id: Optional[str] = None,
                     names: Optional[Dict[str, str]] = None) -> List[Dict[str, Any]]:
    """
    One row per event, ready for a human to label.

    `ground_truth_label` is None on every row and stays None until a reviewer supplies
    one. The classifier's label travels beside it under its own name, so an annotator can
    see what the machine said without the two ever occupying the same field.
    """
    labels = annotations_by_event()
    rows = []
    for event in SE.shot_events(records, names):
        vector = feature_vector(event)
        rows.append({
            "service_version": SERVICE_VERSION,
            "feature_schema_version": FEATURE_SCHEMA_VERSION,
            "analysis_id": analysis_id,
            "event_id": event["event_id"],
            "start_frame": event["start_frame"],
            "end_frame": event["end_frame"],
            "peak_frame": event["peak_frame"],
            "timestamp_seconds": event["timestamp_seconds"],
            "feature_vector": vector,
            "feature_count": len(vector),
            "feature_status": event["feature_status"],
            "feature_completeness_ratio": event["feature_completeness_ratio"],
            "attribution_status": event["attribution_status"],
            "track_id": (SE._track_key(event["track_id"])
                         if event["track_id"] is not None else None),
            "player": event.get("player"),
            # The machine's word, under the machine's name.
            "classification_label": event["label"],
            # The human's word. Empty until a human writes one.
            "ground_truth_label": labels.get(event["event_id"]),
            "annotated": event["event_id"] in labels,
            "independence": _GROUND_TRUTH_IS_INDEPENDENT,
        })
    return rows


# ==================================================================== data quality
EXCLUSION_NO_FEATURES = "NO_FEATURE_VECTOR"
EXCLUSION_NOT_ANNOTATED = "NOT_ANNOTATED"
EXCLUSIONS = (EXCLUSION_NO_FEATURES, EXCLUSION_NOT_ANNOTATED)


def dataset_report(analyses: Optional[Dict[str, Sequence[dict]]] = None
                   ) -> Dict[str, Any]:
    """
    Phase 2's numbers, per analysis and per class, with every exclusion recorded.

    Nothing is silently dropped: an event without a feature vector is EXCLUDED with a
    reason, and the excluded count plus the usable count equals the total. A pipeline
    that quietly discards its unusable rows reports a cleaner dataset than it has.
    """
    analyses = analyses or {}
    per_analysis: Dict[str, Dict[str, int]] = {}
    per_class: Dict[str, int] = {}
    excluded: Dict[str, int] = {key: 0 for key in EXCLUSIONS}
    excluded_events: List[Dict[str, Any]] = []
    total = annotated = usable = 0

    for analysis_id in sorted(analyses):
        rows = annotation_queue(analyses[analysis_id], analysis_id)
        counts = {"events": len(rows), "with_features": 0, "annotated": 0, "usable": 0,
                  "attributed": 0}
        for row in rows:
            total += 1
            has_features = bool(row["feature_vector"])
            if has_features:
                counts["with_features"] += 1
            if row["attribution_status"] == SE.ATTRIBUTED:
                counts["attributed"] += 1
            if row["annotated"]:
                annotated += 1
                counts["annotated"] += 1
                per_class[row["ground_truth_label"]] = per_class.get(
                    row["ground_truth_label"], 0) + 1
            if has_features and row["annotated"]:
                usable += 1
                counts["usable"] += 1
                continue
            reason = (EXCLUSION_NO_FEATURES if not has_features
                      else EXCLUSION_NOT_ANNOTATED)
            excluded[reason] += 1
            excluded_events.append({"analysis_id": analysis_id,
                                    "event_id": row["event_id"], "reason": reason})
        per_analysis[analysis_id] = counts

    return {
        "service_version": SERVICE_VERSION,
        "total_events": total,
        "annotated_events": annotated,
        "usable_events": usable,
        "excluded_events": sum(excluded.values()),
        "excluded_by_reason": excluded,
        "excluded_detail": excluded_events,
        "per_class": per_class,
        "per_analysis": per_analysis,
        "reconciles": usable + sum(excluded.values()) == total,
        "independence": _GROUND_TRUTH_IS_INDEPENDENT,
    }


# ==================================================================== the split
def split_plan(analyses: Optional[Dict[str, Sequence[dict]]] = None,
               assignment: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """
    A split by ANALYSIS, never by event.

    Two events from one rally in one video are not independent observations; splitting
    them across train and test measures how well a model memorises a video. The unit here
    is the analysis, and `leakage` lists any event id that appears in more than one role —
    which, given the construction, can only happen if a caller supplies a broken
    assignment.
    """
    analyses = analyses or {}
    assignment = assignment or {}
    roles: Dict[str, List[str]] = {role: [] for role in SPLIT_ROLES}
    events_by_role: Dict[str, set] = {role: set() for role in SPLIT_ROLES}

    for analysis_id in sorted(analyses):
        role = assignment.get(analysis_id, UNASSIGNED)
        if role not in SPLIT_ROLES:
            role = UNASSIGNED
        roles[role].append(analysis_id)
        for event in SE.shot_events(analyses[analysis_id]):
            events_by_role[role].add(event["event_id"])

    leakage = []
    for first in SPLIT_ROLES:
        for second in SPLIT_ROLES:
            if first >= second:
                continue
            shared = events_by_role[first] & events_by_role[second]
            if shared:
                leakage.append({"roles": [first, second], "event_ids": sorted(shared)})

    return {
        "service_version": SERVICE_VERSION,
        "split_unit": "analysis",
        "analyses": {role: roles[role] for role in SPLIT_ROLES},
        "event_counts": {role: len(events_by_role[role]) for role in SPLIT_ROLES},
        "leakage": leakage,
        "leak_free": not leakage,
        "why_by_analysis":
            "Events inside one video are not independent observations. A random split "
            "over events would put the same rally on both sides and measure memorisation.",
    }


# ==================================================================== activation policy
# WHAT A LABEL CLAIMS, which decides whether this policy governs it.
#
#   WORLD_CLAIM   "a smash happened". Needs ground truth, because the world is the thing
#                 being asserted and only a human can say what the world did.
#   RECORD_CLAIM  "the feature contract was satisfied". Checkable from the record itself.
#
# SHOT_CANDIDATE is the only RECORD_CLAIM, and it is active. It did not pass this policy
# and was never required to: there is no shot ground truth that could confirm or refute
# "the contract was satisfied", because the record already says so. Every stroke name is
# a WORLD_CLAIM and every one of them is governed here.
WORLD_CLAIM = "WORLD_CLAIM"
RECORD_CLAIM = "RECORD_CLAIM"
RECORD_CLAIM_LABELS = ("SHOT_CANDIDATE",)

CLAIM_NOTE = {
    RECORD_CLAIM:
        "This label asserts a property of the record, not an event in the world, so "
        "independent stroke annotation could neither confirm nor refute it.",
    WORLD_CLAIM:
        "This label asserts that something happened on court. Only an independent human "
        "annotation can establish that, so the activation policy governs it.",
}

REQUIREMENTS = (
    "DECLARED_IN_TAXONOMY",
    "CLASSIFIER_DECISION_EXISTS",
    "INDEPENDENT_GROUND_TRUTH_EXISTS",
    "SUFFICIENT_TEST_SUPPORT",
    "HELD_OUT_EVALUATION_COMPLETED",
    "THRESHOLDS_EXPLICITLY_CONFIGURED",
    "EVALUATION_PASSES_THRESHOLDS",
)


def threshold_policy() -> Dict[str, Any]:
    """
    The approved evaluation policy, or the reason there is none.

    Delegated to `src.eval.threshold_authority`, which already refuses a policy this
    process could have approved: its FORBIDDEN_AUTHORITIES list contains "claude",
    "assistant", "model" and "system". No threshold is chosen here.
    """
    try:
        from src.eval import threshold_authority as TA
        return TA.load_policy(POLICY_PATH)
    except Exception as error:                          # pragma: no cover
        return {"approved": False, "state": "UNREADABLE",
                "problems": [str(error)[:200]]}


def activation_decision(label: str,
                        test_support: Optional[int] = None,
                        evaluation: Optional[Dict[str, Any]] = None
                        ) -> Dict[str, Any]:
    """
    Whether `label` may become DECLARED_ACTIVE, and which requirement stops it.

    The seven requirements are evaluated in order and ALL must hold. `blocked_by` names
    the first unmet one, and `unmet` names every unmet one — the first tells a reader what
    to do next, the full list stops them thinking they are one step away.

    No threshold is invented. When the policy is unapproved the decision is
    ACTIVATION_POLICY_NOT_CONFIGURED and the label stays inactive, which is a different
    statement from "it failed".
    """
    declared = STK.declared_labels()
    corpus = ground_truth_corpus()
    policy = threshold_policy()
    annotated = int(corpus.get("annotated_events") or 0)
    evaluation = evaluation or {}

    met = {
        "DECLARED_IN_TAXONOMY": label in declared,
        # The classifier implements a decision rule for exactly one label.
        "CLASSIFIER_DECISION_EXISTS": label in _classifier_labels(),
        "INDEPENDENT_GROUND_TRUTH_EXISTS": annotated > 0 and bool(corpus.get("reviewers")),
        "SUFFICIENT_TEST_SUPPORT": test_support is not None and test_support > 0,
        "HELD_OUT_EVALUATION_COMPLETED": bool(evaluation.get("completed")),
        "THRESHOLDS_EXPLICITLY_CONFIGURED": bool(policy.get("approved")),
        "EVALUATION_PASSES_THRESHOLDS": bool(evaluation.get("passes")),
    }
    unmet = [name for name in REQUIREMENTS if not met[name]]

    claim = RECORD_CLAIM if label in RECORD_CLAIM_LABELS else WORLD_CLAIM

    if claim == RECORD_CLAIM:
        # Out of scope, and its current taxonomy status is reported unchanged. This
        # policy neither granted it nor can revoke it.
        state = NOT_GOVERNED
    elif not unmet:
        state = READY_TO_ACTIVATE
    elif unmet[0] == "INDEPENDENT_GROUND_TRUTH_EXISTS":
        state = NO_GROUND_TRUTH_DATA
    elif unmet[0] == "SUFFICIENT_TEST_SUPPORT":
        state = INSUFFICIENT_GROUND_TRUTH
    elif unmet[0] == "HELD_OUT_EVALUATION_COMPLETED":
        state = NO_HELD_OUT_EVALUATION
    elif unmet[0] == "THRESHOLDS_EXPLICITLY_CONFIGURED":
        state = ACTIVATION_POLICY_NOT_CONFIGURED
    else:
        state = STK.DECLARED_INACTIVE if label in declared else STK.NOT_DECLARED

    return {
        "service_version": SERVICE_VERSION,
        "label": label,
        "claim": claim,
        "claim_note": CLAIM_NOTE[claim],
        "governed_by_this_policy": claim == WORLD_CLAIM,
        "requirements": REQUIREMENTS,
        "met": met,
        "unmet": unmet,
        "blocked_by": unmet[0] if unmet else None,
        "state": state,
        # THE ONLY VALUE THAT MATTERS. False on every label on this build — including
        # the RECORD_CLAIM one, because this policy grants nothing to a label it does
        # not govern.
        "may_activate": claim == WORLD_CLAIM and not unmet,
        "taxonomy_status": declared.get(label, STK.NOT_DECLARED),
        "policy_state": policy.get("state"),
        "annotated_events": annotated,
        "reviewers": list(corpus.get("reviewers") or []),
    }


def _classifier_labels() -> tuple:
    """The labels the classifier implements a decision rule for. Read, never assumed."""
    try:
        from src.components import shot_classification as SC
        return tuple(SC.ACTIVE_LABELS)
    except Exception:                                   # pragma: no cover
        return ()


def activation_report() -> Dict[str, Any]:
    """Every taxonomy label plus the undeclared serve subtypes, with its decision."""
    declared = STK.declared_labels()
    rows = [activation_decision(label) for label in sorted(declared)]
    rows += [activation_decision(label) for label in STK.UNDECLARED_SERVE_SUBTYPES]
    governed = [r for r in rows if r["governed_by_this_policy"]]
    return {
        "service_version": SERVICE_VERSION,
        "rows": rows,
        "activated": [r["label"] for r in rows if r["may_activate"]],
        "blocked": {r["label"]: r["blocked_by"] for r in rows if not r["may_activate"]},
        # The number that answers "how close are we": zero of the stroke names may
        # activate, and the first missing requirement is the same one for all of them.
        "stroke_labels_governed": len(governed),
        "stroke_labels_activatable": len([r for r in governed if r["may_activate"]]),
        "first_blocker": sorted({r["blocked_by"] for r in governed if r["blocked_by"]}),
        "policy_state": threshold_policy().get("state"),
    }


# ==================================================================== prediction
def predict(event: dict, label: Optional[str] = None) -> Dict[str, Any]:
    """
    The stroke prediction for one event, or the state that says why there is none.

    There is no trained model in this repository, so every call returns NO_PREDICTION or
    UNSUPPORTED_LABEL. That is deliberate and it is not a placeholder to be filled in with
    a heuristic: a prediction with no model behind it is the thing this whole layer
    exists to prevent.
    """
    vector = feature_vector(event)
    if label is not None and label not in _classifier_labels():
        state = UNSUPPORTED_LABEL
    elif not vector:
        state = INSUFFICIENT_FEATURES
    else:
        state = NO_PREDICTION
    return {
        "service_version": SERVICE_VERSION,
        "event_id": event.get("event_id"),
        "requested_label": label,
        "state": state,
        "reason": PREDICTION_REASON[state],
        # No label, and no confidence. A model that publishes no calibrated score has no
        # confidence to report, and a number invented here would be read as one.
        "label": None,
        "confidence": None,
        "confidence_note": "No trained model exists, so no confidence value is defined.",
        "feature_count": len(vector),
    }
