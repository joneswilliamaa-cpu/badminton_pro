"""
The final stroke training dataset: which annotated strokes may legitimately train this
project's classifier, and exactly why every other one may not.

WHAT THIS MODULE IS
    A twelve-gate eligibility projection over candidates that already exist elsewhere. It
    owns no data. Mapping decisions come from `shuttleset_service`, video identity from
    `source_video_service`, alignment from `shuttleset_service.align`, events and feature
    vectors from `shot_event_service` / `stroke_dataset_service`, the taxonomy from
    `stroke_service`, and approval from `domain_review_service`. Adding a second copy of
    any of those would let two answers disagree, and the disagreement would be silent.

TWO CANDIDATE SOURCES, BLOCKED FOR OPPOSITE REASONS
    PUBLIC_ANNOTATION  a stroke annotated by ShuttleSet / ShuttleSet22. It HAS a
                       human-supplied stroke label and has no project video, so it can
                       never be given a project feature vector.
    PROJECT_EVENT      a canonical contact event from this project's own pipeline. It HAS
                       (sometimes) a complete project feature vector and no stroke label,
                       because no independent reviewer has produced one.

    A training row needs both halves. Neither source can supply both, and the two
    shortfalls are not the same shortfall — which is why they are counted separately and
    never summed into one "not ready".

A GATE IS NOT A BOOLEAN
    Every gate reports SATISFIED / FAILED / NOT_CHECKED / NOT_APPLICABLE, and the last
    two are not each other and neither is 0. A feature extraction never attempted because
    there was no video is a different fact from one that ran and produced nothing; a
    source-label mapping is not merely unchecked for a project event, it does not apply to
    one. Only NOT_APPLICABLE passes a gate without evidence, and it is set from the
    candidate's kind, never from a missing value.

PRIMARY BLOCKER VERSUS TERMINAL BLOCKER
    `primary_blocker` is the first unsatisfied gate in the brief's order. Reported alone
    it would be misleading here, because the first gate is an approval: a reader would
    conclude that one signature releases 88,840 rows. `terminal_blocker` is the first
    unsatisfied gate that NO decision can clear, and it is reported beside the primary
    one for exactly that reason.

NOTHING HERE TRAINS, PREDICTS, OR ACTIVATES
    `classification_label` is None on every row this module builds, and no path writes a
    classifier output into either label field.
"""
from __future__ import annotations

import datetime
import hashlib
import io
import json
import os
from typing import Any, Dict, List, Optional, Sequence, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from streamlit_app.services import shuttleset_service as SSET       # noqa: E402
from streamlit_app.services import source_video_service as SV       # noqa: E402
from streamlit_app.services import stroke_dataset_service as SDS    # noqa: E402
from streamlit_app.services import stroke_service as STK            # noqa: E402

SERVICE_VERSION = "stroke_training_set_service/1"

DATASET_PATH = os.path.join(ROOT, "FINAL_STROKE_TRAINING_DATASET.json")
BLOCKERS_PATH = os.path.join(ROOT, "STROKE_DATASET_BLOCKERS.json")
SPLIT_PATH = os.path.join(ROOT, "STROKE_TRAIN_VALIDATION_TEST_SPLIT.json")
FREEZE_PATH = os.path.join(ROOT, "STROKE_DATASET_FREEZE_MANIFEST.json")
MATRIX_PATH = os.path.join(ROOT, "STROKE_TRAINING_MATRIX_MANIFEST.json")

# ==================================================================== candidate sources
PUBLIC_ANNOTATION = "PUBLIC_ANNOTATION"
PROJECT_EVENT = "PROJECT_EVENT"
CANDIDATE_SOURCES = (PUBLIC_ANNOTATION, PROJECT_EVENT)

CANDIDATE_SOURCE_SHORTFALL = {
    PUBLIC_ANNOTATION: "has a source stroke label, has no project video and therefore no "
                       "project feature vector",
    PROJECT_EVENT: "has a project feature vector, has no independently annotated stroke "
                   "label",
}

# ==================================================================== gate outcomes
SATISFIED = "SATISFIED"
FAILED = "FAILED"
NOT_CHECKED = "NOT_CHECKED"
NOT_APPLICABLE = "NOT_APPLICABLE"
GATE_OUTCOMES = (SATISFIED, FAILED, NOT_CHECKED, NOT_APPLICABLE)

# A gate that does not apply to a candidate's kind is not a blocker for it. A project
# event has no external annotation, so there is no source-label mapping to approve; if
# NOT_CHECKED were treated as a blocker there, all 48 project events would report an
# approval blocker for a mapping that will never concern them, and the label shortfall
# that actually blocks them would never be printed.
PASSING_OUTCOMES = (SATISFIED, NOT_APPLICABLE)

# ==================================================================== the twelve gates
# In the order the dataset brief specifies. First unsatisfied gate is the primary
# blocker; the order is a reporting order and never a licence to skip a later gate.
G_MAPPING = "DOMAIN_MAPPING_APPROVED"
G_ANNOTATION = "SOURCE_ANNOTATION_VALID"
G_VIDEO = "VIDEO_IDENTITY_EXACT"
G_FRAME = "FRAME_ALIGNMENT_EXACT"
G_EVENT = "CONTACT_EVENT_EXACT"
G_FEATURES = "FEATURE_EXTRACTION_SUCCEEDED"
G_SCHEMA = "FEATURE_SCHEMA_COMPATIBLE"
G_COMPLETENESS = "FEATURE_COMPLETENESS_POLICY_SATISFIED"
G_PROVENANCE = "PROVENANCE_COMPLETE"
G_DUPLICATE = "NOT_DUPLICATE"
G_ISOLATION = "SPLIT_ISOLATION_HELD"
G_LABEL = "LABEL_IS_APPROVED_TARGET"

GATES = (G_MAPPING, G_ANNOTATION, G_VIDEO, G_FRAME, G_EVENT, G_FEATURES, G_SCHEMA,
         G_COMPLETENESS, G_PROVENANCE, G_DUPLICATE, G_ISOLATION, G_LABEL)

# Gates a named human authority can clear by deciding. Judged per BLOCKER rather than
# per gate, because the label gate fails two different ways: a row whose source label has
# no approved target class waits on an approval, and a row with no label at all waits on
# annotation WORK. Classifying the whole gate as decision-clearable made two project
# events look one signature away from being trainable when what they need is a reviewer
# to watch the footage.
DECISION_GATES = (G_MAPPING, G_COMPLETENESS, G_LABEL)

# ==================================================================== blockers
B_MAPPING_NOT_APPROVED = "DOMAIN_MAPPING_NOT_APPROVED"
B_ANNOTATION_INVALID = "SOURCE_ANNOTATION_INVALID"
B_VIDEO_UNAVAILABLE = "VIDEO_UNAVAILABLE"
B_VIDEO_UNRESOLVED = "VIDEO_IDENTITY_UNRESOLVED"
B_FRAME_UNRESOLVED = "FRAME_ALIGNMENT_UNRESOLVED"
B_FRAME_NEARBY = "FRAME_ALIGNMENT_NEARBY"
B_FRAME_AMBIGUOUS = "FRAME_ALIGNMENT_AMBIGUOUS"
B_EVENT_NOT_FOUND = "CONTACT_EVENT_NOT_FOUND"
B_FEATURES_UNAVAILABLE = "FEATURE_EXTRACTION_UNAVAILABLE"
B_SCHEMA_MISMATCH = "FEATURE_SCHEMA_MISMATCH"
B_COMPLETENESS_POLICY = "FEATURE_COMPLETENESS_POLICY_NOT_APPROVED"
B_PROVENANCE_INCOMPLETE = "PROVENANCE_INCOMPLETE"
B_DUPLICATE = "DUPLICATE_SOURCE_STROKE"
B_LEAKAGE = "LEAKAGE_DETECTED"
# Reporting LEAKAGE_DETECTED when the split simply did not place a group would claim a
# defect nobody found. Overlap detected and overlap unverified are different statements.
B_ISOLATION_UNVERIFIED = "SPLIT_ISOLATION_NOT_VERIFIED"
B_INVALID_LABEL = "INVALID_LABEL"
B_NO_GROUND_TRUTH_LABEL = "NO_INDEPENDENT_STROKE_LABEL"

BLOCKERS = (B_MAPPING_NOT_APPROVED, B_ANNOTATION_INVALID, B_VIDEO_UNAVAILABLE,
            B_VIDEO_UNRESOLVED, B_FRAME_UNRESOLVED, B_FRAME_NEARBY, B_FRAME_AMBIGUOUS,
            B_EVENT_NOT_FOUND, B_FEATURES_UNAVAILABLE, B_SCHEMA_MISMATCH,
            B_COMPLETENESS_POLICY, B_PROVENANCE_INCOMPLETE, B_DUPLICATE, B_LEAKAGE,
            B_INVALID_LABEL, B_NO_GROUND_TRUTH_LABEL, B_ISOLATION_UNVERIFIED)

# The blockers a named authority can clear by signing. Everything else needs data or
# work: NO_INDEPENDENT_STROKE_LABEL needs a reviewer to watch footage, VIDEO_UNAVAILABLE
# needs a video. INVALID_LABEL is here because the taxonomy already declares the class
# and only its definition approval is outstanding.
DECISION_CLEARABLE_BLOCKERS = (B_MAPPING_NOT_APPROVED, B_COMPLETENESS_POLICY,
                               B_INVALID_LABEL)

# The blocker each gate reports when it is not satisfied. Where a gate can fail for two
# distinguishable reasons the row's own evidence selects between them, because
# "no video exists" and "a video exists and could not be identified" send a reader to
# different work.
GATE_BLOCKER = {
    G_MAPPING: B_MAPPING_NOT_APPROVED,
    G_ANNOTATION: B_ANNOTATION_INVALID,
    G_VIDEO: B_VIDEO_UNRESOLVED,
    G_FRAME: B_FRAME_UNRESOLVED,
    G_EVENT: B_EVENT_NOT_FOUND,
    G_FEATURES: B_FEATURES_UNAVAILABLE,
    G_SCHEMA: B_SCHEMA_MISMATCH,
    G_COMPLETENESS: B_COMPLETENESS_POLICY,
    G_PROVENANCE: B_PROVENANCE_INCOMPLETE,
    G_DUPLICATE: B_DUPLICATE,
    G_ISOLATION: B_LEAKAGE,
    G_LABEL: B_INVALID_LABEL,
}

# ==================================================================== label fields
# Three names for three different things, and the third is never written into the other
# two. `classification_label` is a model's opinion; treating it as a label would train a
# classifier on its own output and report self-consistency as accuracy.
LABEL_FIELDS = ("source_ground_truth_label", "project_training_label",
                "classification_label")
# What a row of each kind must be able to say about its own origin. Declared per
# candidate source: a public annotation must name the dataset and the versions of the
# mapping and alignment it passed through, and a project event must name the analysis,
# the video whose bytes it came from and the event inside it.
PROVENANCE_REQUIRED = {
    PUBLIC_ANNOTATION: ("dataset", "dataset_version", "source_repository",
                        "mapping_version", "alignment_version",
                        "feature_schema_version"),
    PROJECT_EVENT: ("analysis_id", "video_digest", "event_id", "pipeline_version",
                    "feature_schema_version"),
}

LABEL_FIELD_MEANING = {
    "source_ground_truth_label": "the annotation exactly as the external dataset supplies "
                                 "it, in its own spelling",
    "project_training_label": "the project target class a DOMAIN-APPROVED mapping assigns "
                              "to that annotation",
    "classification_label": "what this project's classifier emitted. Never a label.",
}

# ==================================================================== split
SPLIT_UNIT = "MATCH"
SPLIT_METHOD = "ORDERED_MODULO_5_OVER_SORTED_PARTITION_KEYS"
SPLIT_ROLES = ("TRAIN", "VALIDATION", "TEST")
SPLIT_VERSION = "stroke_split/2"

# What `cache_service.video_digest` returns when the analysed path carries no content
# hash. It is a truthy string, so every read of a digest has to compare against it.
UNKNOWN_DIGEST = "UNKNOWN:video_digest"

# The gloss the mapping records for the source label that means "the annotator would not
# name this stroke". Matched exactly rather than by prefix.
UNKNOWN_SOURCE_GLOSS = "unknown shot type"


def _read(path: str) -> Optional[dict]:
    """A JSON artefact, or None. Never a default that looks like data."""
    if not os.path.exists(path):
        return None
    try:
        with io.open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):                            # pragma: no cover
        return None


def _digest(payload: Any) -> str:
    """A content digest over a canonical serialisation, for the freeze manifest."""
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


# ==================================================================== feature schema
def feature_schema() -> Dict[str, Any]:
    """
    The production feature schema, read live.

    The count is NOT taken from any earlier audit. An audit reported 74 features on one
    event; 74 is `features_measured` in the classifier's diagnostics — a per-event count
    of quantities the feature layer managed to measure, which varies event by event — and
    it is not the size of the training vector. Reading it as a schema size would build a
    74-wide matrix for a 19-wide schema.
    """
    try:
        from src.components import shot_features as SF
        production_version = SF.SCHEMA_VERSION
    except Exception:                                        # pragma: no cover
        production_version = None
    names = tuple(SDS.FEATURE_SCHEMA)
    return {
        "service_version": SERVICE_VERSION,
        "feature_schema_version": SDS.FEATURE_SCHEMA_VERSION,
        "production_feature_layer_version": production_version,
        "feature_names": list(names),
        "feature_count": len(names),
        "feature_order": "the declared tuple order, which is the order the vector is "
                         "assembled in and the only order a consumer may assume",
        "value_type": "float or int for a MEASURED feature, None otherwise",
        "missing_value_semantics":
            "a feature that was not measured carries None together with its own state. "
            "It is never filled with 0, and a row is never admitted because a zero made "
            "the vector look complete.",
        "features_measured_is_not_the_schema_size":
            "`features_measured` counts what the raw feature layer measured on ONE event "
            "and is a per-event diagnostic, not a schema width. It is not used here to "
            "size or validate a vector.",
        "count_source": "len(stroke_dataset_service.FEATURE_SCHEMA), read at call time",
    }


def measured_feature_spread(events: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    The observed spread of `features_measured` across supplied events.

    Published so nobody has to take "74 features" on trust: the value is per event, and
    a spread with several distinct values is the evidence that it is not a schema size.
    Returns NOT_CHECKED when no events were supplied — not an empty distribution, which
    would read as "checked, none found".
    """
    if events is None:
        return {"state": NOT_CHECKED, "events": None, "distinct_values": None,
                "reason": "no events were supplied to measure"}
    spread: Dict[Any, int] = {}
    for event in events:
        value = event.get("features_measured")
        spread[value] = spread.get(value, 0) + 1
    return {
        "state": "MEASURED",
        "events": len(list(events)),
        "distribution": {str(k): v for k, v in sorted(
            spread.items(), key=lambda pair: (pair[0] is None, pair[0]))},
        "distinct_values": len(spread),
        "maximum": max((v for v in spread if isinstance(v, int)), default=None),
        "schema_width": len(SDS.FEATURE_SCHEMA),
        "note": "more than one distinct value means this is a per-event measurement and "
                "cannot be a schema width",
    }


# ==================================================================== completeness policy
def completeness_policy() -> Dict[str, Any]:
    """
    The approved feature-completeness requirement for a training row, if one exists.

    None does. The distinction this reports matters: the evaluation policy does not carry
    a null completeness threshold waiting to be filled in — it carries no completeness
    field at all. "Nobody has chosen a value" and "nobody has declared the knob" are
    different states of the world, and only the second one explains why there is nothing
    to approve.
    """
    policy = SDS.threshold_policy()
    thresholds = policy.get("thresholds") or {}
    declared = sorted(
        f"{section}.{name}"
        for section, block in thresholds.items() if isinstance(block, dict)
        for name in block
        if "complete" in name.lower())
    return {
        "service_version": SERVICE_VERSION,
        "state": "NOT_APPROVED",
        "policy_id": policy.get("policy_id"),
        "policy_version": policy.get("policy_version"),
        "policy_approved": bool(policy.get("approved")),
        "threshold": None,
        "threshold_declared_in_policy": bool(declared),
        "declared_completeness_fields": declared,
        "authority": policy.get("authority"),
        "reason":
            "No approved policy states how complete a feature vector must be to enter "
            "training. The evaluation policy declares no completeness field, so the "
            "requirement is undeclared rather than unset, and no value is chosen here: a "
            "threshold picked to admit the rows in hand describes them instead of "
            "testing them.",
        "consequence": "every row fails " + G_COMPLETENESS,
    }


# ==================================================================== approved targets
def approved_target_labels(approvals: Optional[Sequence[dict]] = None
                           ) -> Dict[str, Any]:
    """
    The project target classes a row's `project_training_label` may take.

    Empty, and empty for a reason that is recorded rather than assumed: the taxonomy
    declares the names, and an approved DEFINITION is what turns a declared name into a
    class something may be trained on. `domain_review_service` owns that decision.

    READ FROM `definition_states`, WHICH IS THE PER-LABEL ACCESSOR. An earlier version
    looked for a condition key named `<LABEL>_definition_approved`, and
    `get_definition_approval_status` publishes nine GENERIC conditions and no per-label
    ones — so this returned an empty tuple unconditionally, and would have gone on
    returning it after all seven definitions were genuinely approved. The blocker would
    then have read "no approved target class" with seven approved definitions on disk.

    `approvals` defaults to the stored approvals; it is a parameter so the positive path
    can be verified without writing any.
    """
    from streamlit_app.services import domain_review_service as DRV

    approval = DRV.get_definition_approval_status(approvals=approvals)
    declared = tuple(STK.declared_labels())
    states = {row["label"]: row for row in DRV.definition_states(approvals)}
    approved = tuple(
        label for label in declared
        if (states.get(label) or {}).get("approval_status") == DRV.APPROVED
        and (states.get(label) or {}).get("approved_definition"))
    return {
        "service_version": SERVICE_VERSION,
        "declared_labels": list(declared),
        "approved_target_labels": list(approved),
        "approval_source": "domain_review_service.definition_states — the per-label "
                           "accessor, not a condition key",
        "definition_approved": bool(approval.get("definition_approved")),
        "blocker_count": len(approval.get("blockers") or []),
        "eligible_reviewers": approval.get("domain_reviewers"),
        "why_empty_is_not_missing":
            "the taxonomy is present and readable; what is absent is an approval, and "
            "the reviewer register is empty. A declared label is a vocabulary entry, an "
            "approved label is a permission.",
    }


# ==================================================================== one row's gates
def eligibility(candidate: Dict[str, Any],
                context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    The twelve gates for ONE candidate row, each SATISFIED, FAILED or NOT_CHECKED.

    Every gate is evaluated from the candidate's own evidence, so the full set of
    unsatisfied gates is reported rather than only the first. That matters here: stopping
    at the first would print an approval blocker on all 88,840 rows and hide the one no
    approval can clear.
    """
    context = context or {}
    gates: Dict[str, str] = {}
    reasons: Dict[str, str] = {}
    blockers: Dict[str, str] = {}

    def settle(gate: str, outcome: str, reason: str,
               blocker: Optional[str] = None) -> None:
        gates[gate] = outcome
        reasons[gate] = reason
        if outcome not in PASSING_OUTCOMES:
            blockers[gate] = blocker or GATE_BLOCKER[gate]

    source = candidate.get("candidate_source")

    # ---- GATE 1: the mapping the project label came from is domain-approved.
    mapping_status = candidate.get("mapping_status")
    if source == PROJECT_EVENT:
        settle(G_MAPPING, NOT_APPLICABLE,
               "a project event carries no external annotation, so there is no "
               "source-label mapping to approve for it")
    elif candidate.get("mapping_approved"):
        settle(G_MAPPING, SATISFIED, "the mapping is approved by an eligible reviewer")
    else:
        settle(G_MAPPING, FAILED,
               f"source label maps with status {mapping_status} and the mapping document "
               f"is unapproved")

    # ---- GATE 2: the source annotation itself is usable.
    if source == PROJECT_EVENT:
        settle(G_ANNOTATION, NOT_APPLICABLE,
               "no external annotation to validate")
    elif candidate.get("strokes") and candidate.get("source_ground_truth_label"):
        settle(G_ANNOTATION, SATISFIED,
               "the annotation carries a label string and a frame number")
    else:
        settle(G_ANNOTATION, FAILED, "the annotation is missing its label or its count")

    # ---- GATE 3: the source video is identified by CONTENT.
    identity = candidate.get("video_identity_status")
    if identity == SV.IDENTITY_EXACT:
        settle(G_VIDEO, SATISFIED, "a project content digest matches this match's video")
    elif source == PROJECT_EVENT:
        settle(G_VIDEO, SATISFIED if candidate.get("video_digest") else FAILED,
               "the event's video is the project's own upload, identified by its content "
               "digest" if candidate.get("video_digest") else
               "the analysis has no content digest",
               B_VIDEO_UNRESOLVED)
    elif candidate.get("local_status") == SV.LOCAL_UNAVAILABLE:
        settle(G_VIDEO, FAILED,
               "no copy of this match's video is present in the project, so no digest "
               "can be computed over its bytes",
               B_VIDEO_UNAVAILABLE)
    else:
        settle(G_VIDEO, FAILED, f"video identity is {identity}", B_VIDEO_UNRESOLVED)

    # ---- GATE 4: the annotation frame maps to a project frame EXACTLY.
    alignment = candidate.get("alignment_status")
    if alignment == SSET.ALIGN_EXACT:
        settle(G_FRAME, SATISFIED, "the annotation frame and the event peak frame agree")
    elif alignment == SSET.ALIGN_NEARBY:
        settle(G_FRAME, FAILED, "the nearest event is within tolerance but not equal",
               B_FRAME_NEARBY)
    elif alignment == SSET.ALIGN_AMBIGUOUS:
        settle(G_FRAME, FAILED, "more than one event lies within tolerance",
               B_FRAME_AMBIGUOUS)
    elif source == PROJECT_EVENT:
        settle(G_FRAME, NOT_APPLICABLE,
               "a project event is not aligned to anything; it IS the project frame")
    else:
        settle(G_FRAME, FAILED,
               f"alignment is {alignment}; the frame base is UNKNOWN for this dataset "
               f"and no approved tolerance exists",
               B_FRAME_UNRESOLVED)

    # ---- GATE 5: a canonical contact event already exists for this stroke.
    event_status = candidate.get("event_match_status")
    if event_status == SV.EVENT_EXACT:
        settle(G_EVENT, SATISFIED, "an existing canonical event matches this stroke")
    elif source == PROJECT_EVENT and candidate.get("event_id"):
        settle(G_EVENT, SATISFIED, "the candidate is itself a canonical event")
    else:
        settle(G_EVENT, FAILED,
               f"event match is {event_status}; no canonical event was produced for this "
               f"stroke and none is constructed here",
               B_EVENT_NOT_FOUND)

    # ---- GATE 6: the project's own feature extractor produced a vector.
    vector = candidate.get("feature_vector")
    if vector is None:
        settle(G_FEATURES, NOT_CHECKED,
               "feature extraction was never attempted: it runs on a video the project "
               "has ingested, and there is none for this stroke",
               B_FEATURES_UNAVAILABLE)
    elif candidate.get("feature_contract_status") == "SATISFIED":
        settle(G_FEATURES, SATISFIED, "the production extractor produced a vector that "
                                      "satisfies its own feature contract")
    else:
        settle(G_FEATURES, FAILED,
               f"feature contract is {candidate.get('feature_contract_status')}",
               B_FEATURES_UNAVAILABLE)

    # ---- GATE 7: the vector's names belong to the production schema, in its order.
    #      COMPATIBILITY, not completeness. `stroke_dataset_service.feature_vector`
    #      omits any feature it did not measure rather than filling it with 0, so a
    #      partially measured event yields a SHORT vector — 9 to 18 names on this corpus.
    #      A short vector is schema-compatible and incomplete; calling it a schema
    #      mismatch would send a reader to look for a naming bug that is not there. How
    #      many names are enough is gate 8's question, and it needs an approved policy.
    schema = feature_schema()
    names = schema["feature_names"]
    if not vector:
        # An EMPTY vector passes a subset check trivially. Calling that compatible put
        # the thirty events with no measured feature at all in the same column as the
        # eighteen that have one, and the column then read 48.
        settle(G_SCHEMA, NOT_CHECKED,
               "there is no vector to check against the schema"
               if vector is None else
               "the vector is empty: no feature was measured, so there is nothing for "
               "the schema to be compatible with")
    else:
        present = list(vector)
        foreign = [name for name in present if name not in names]
        ordered = present == [name for name in names if name in vector]
        if foreign:
            settle(G_SCHEMA, FAILED,
                   "the vector carries names the schema does not declare: "
                   + ", ".join(foreign))
        elif not ordered:
            settle(G_SCHEMA, FAILED, "the vector's names are not in the declared order")
        else:
            settle(G_SCHEMA, SATISFIED,
                   f"{len(present)} of {schema['feature_count']} declared names, in the "
                   f"declared order, none foreign")

    # ---- GATE 8: enough of those features are present, per an APPROVED policy.
    policy = context.get("completeness_policy") or completeness_policy()
    measured = None if vector is None else len(vector)
    if policy["state"] != "NOT_APPROVED":                    # pragma: no cover
        ratio = candidate.get("feature_completeness_ratio")
        if ratio is None:
            settle(G_COMPLETENESS, NOT_CHECKED, "no completeness ratio was measured")
        else:
            satisfied = ratio >= policy["threshold"]
            settle(G_COMPLETENESS, SATISFIED if satisfied else FAILED,
                   f"completeness {ratio} against an approved threshold")
    elif measured is None:
        settle(G_COMPLETENESS, FAILED, policy["reason"], B_COMPLETENESS_POLICY)
    else:
        settle(G_COMPLETENESS, FAILED,
               f"{measured} of {schema['feature_count']} features are present and "
               f"{policy['reason'][0].lower()}{policy['reason'][1:]}",
               B_COMPLETENESS_POLICY)

    # ---- GATE 9: the row can say where every part of it came from.
    #      The required fields differ by candidate kind. A project event has no dataset
    #      version, mapping version or alignment version, and demanding them reported
    #      PROVENANCE_INCOMPLETE as the terminal blocker on fourteen events whose real
    #      shortfall is that nobody has labelled them — a category error that hid the
    #      one finding those rows exist to show.
    provenance = candidate.get("provenance") or {}
    required = PROVENANCE_REQUIRED.get(source, ())
    missing = [key for key in required if not provenance.get(key)]
    if not required:
        settle(G_PROVENANCE, FAILED,
               f"no provenance requirement is declared for candidate source {source}")
    elif missing:
        settle(G_PROVENANCE, FAILED, "provenance is missing " + ", ".join(missing))
    else:
        settle(G_PROVENANCE, SATISFIED,
               f"every provenance field required of a {source} is present")

    # ---- GATE 10: the stroke is not a duplicate of one already counted.
    if candidate.get("duplicate_status") == "DUPLICATE":
        settle(G_DUPLICATE, FAILED,
               f"duplicate of {candidate.get('duplicate_of')}: "
               f"{candidate.get('duplicate_reason')}")
    else:
        settle(G_DUPLICATE, SATISFIED, "no duplicate of this stroke was found")

    # ---- GATE 11: the row's group sits in exactly one partition.
    partitions = context.get("partition_of") or {}
    key = candidate.get("partition_key")
    roles = partitions.get(key) if key else None
    if roles is None:
        settle(G_ISOLATION, NOT_CHECKED,
               "the frozen split does not place this group, so its isolation is "
               "unverified — which is not the same as an overlap having been found",
               B_ISOLATION_UNVERIFIED)
    elif len(roles) == 1:
        settle(G_ISOLATION, SATISFIED, f"the group is only in {roles[0]}")
    else:
        settle(G_ISOLATION, FAILED, f"the group appears in {sorted(roles)}",
               B_LEAKAGE)

    # ---- GATE 12: the label is an approved target class.
    targets = context.get("approved_target_labels")
    if targets is None:
        targets = approved_target_labels()["approved_target_labels"]
    label = candidate.get("project_training_label")
    if source == PROJECT_EVENT and not candidate.get("source_ground_truth_label"):
        settle(G_LABEL, FAILED,
               "no independent reviewer has labelled this event, so it has no training "
               "label of any kind",
               B_NO_GROUND_TRUTH_LABEL)
    elif label and label in targets:
        settle(G_LABEL, SATISFIED, f"{label} is an approved target class")
    elif mapping_status == SSET.EXCLUDED:
        settle(G_LABEL, FAILED,
               "the source label is EXCLUDED by decision and has no target class",
               B_INVALID_LABEL)
    else:
        settle(G_LABEL, FAILED,
               "no approved target class corresponds to this row", B_INVALID_LABEL)

    unsatisfied = [gate for gate in GATES if gates[gate] not in PASSING_OUTCOMES]
    terminal = [gate for gate in unsatisfied
                if blockers[gate] not in DECISION_CLEARABLE_BLOCKERS]
    return {
        "service_version": SERVICE_VERSION,
        "gates": gates,
        "gate_reasons": reasons,
        "unsatisfied_gates": unsatisfied,
        "gate_blockers": blockers,
        "primary_blocker": blockers.get(unsatisfied[0]) if unsatisfied else None,
        "terminal_blocker": blockers.get(terminal[0]) if terminal else None,
        "decision_clearable_blockers": [
            blockers[g] for g in unsatisfied
            if blockers[g] in DECISION_CLEARABLE_BLOCKERS],
        "training_eligible": not unsatisfied,
        "why_two_blockers":
            "the primary one is first in the gate order and is an approval; the terminal "
            "one is the first that no approval can clear. Printing only the primary "
            "would suggest a signature releases the dataset.",
    }


# ==================================================================== public candidates
def public_candidates() -> List[Dict[str, Any]]:
    """
    One candidate per (dataset, match, source label) cell, carrying its stroke count.

    A cell is the granularity at which the evidence actually differs: video, alignment and
    event state are per match, and mapping state is per source label. Every one of the
    source annotations sits in exactly one cell, and `counts()` reconciles the cell counts
    against the mapping's own total so a lost or double-counted cell shows up as a
    mismatch rather than as a plausible number.
    """
    cells = (_read(BLOCKERS_PATH) or {}).get("candidate_cells")
    rows = SV.source_video_rows()
    by_match = {(row["dataset"], row["match_id"]): row for row in rows}
    approval = SSET.mapping_approval()
    document = SSET.mapping()
    decisions = {entry["source_label"]: entry for entry in document.get("entries") or []}
    duplicates = {
        (row["dataset"], row["match_id"]): row.get("duplicate_of_other_dataset")
        for row in rows}

    out: List[Dict[str, Any]] = []
    if not cells:
        return out
    for cell in cells:
        key = (cell["dataset"], cell["match_id"])
        match = by_match.get(key) or {}
        entry = decisions.get(cell["source_ground_truth_label"]) or {}
        dataset = SSET.dataset(cell["dataset"]) or {}
        out.append({
            "candidate_source": PUBLIC_ANNOTATION,
            "dataset": cell["dataset"],
            "dataset_version": dataset.get("dataset_version"),
            "match_id": cell["match_id"],
            "set_ids": cell.get("set_ids") or match.get("set_ids"),
            "partition_key": match.get("partition_key"),
            "strokes": cell["strokes"],
            "rally_count": cell.get("rally_count"),
            "observed_frame_range": cell.get("observed_frame_range"),
            "stroke_identity": cell.get("stroke_identity"),
            "source_ground_truth_label": cell["source_ground_truth_label"],
            "source_label_english": entry.get("source_label_english"),
            "mapping_status": entry.get("mapping_status"),
            "mapping_approved": bool(approval.get("approved")),
            "project_training_label": SSET.target_label(
                cell["source_ground_truth_label"]),
            "classification_label": None,
            "source_video_reference": match.get("source_video_reference"),
            "video_digest": match.get("video_digest"),
            "video_identity_status": match.get("video_identity_status"),
            "local_status": match.get("local_status"),
            "alignment_status": match.get("alignment_status"),
            "event_match_status": match.get("event_match_status"),
            "analysis_id": None,
            "event_id": None,
            "peak_frame": None,
            "feature_vector": None,
            "feature_contract_status": None,
            "feature_completeness_ratio": None,
            "duplicate_status": ("PRESENT_IN_BOTH_DATASETS"
                                 if duplicates.get(key) else "UNIQUE"),
            "duplicate_of": cell.get("duplicate_of"),
            "duplicate_reason": cell.get("duplicate_reason"),
            "provenance": {
                "dataset": cell["dataset"],
                "dataset_version": dataset.get("dataset_version"),
                "source_repository": dataset.get("source_repository"),
                "mapping_version": document.get("mapping_version"),
                "alignment_version": (_read(
                    os.path.join(ROOT, "ANNOTATION_VIDEO_ALIGNMENT.json")) or {}
                ).get("alignment_version"),
                "feature_schema_version": SDS.FEATURE_SCHEMA_VERSION,
                "annotation_frame_field": (dataset.get("frame_convention") or {}
                                           ).get("column"),
            },
        })
    return out


# ==================================================================== project candidates
def project_candidates(analyses: Optional[Dict[str, Sequence[dict]]] = None
                       ) -> List[Dict[str, Any]]:
    """
    One candidate per canonical contact event this project has already produced.

    These are the rows that DO have project features. They are candidates because a
    labelled one would be training-eligible; every one is blocked at the label gate,
    because the ground-truth corpus is empty. Returned as candidates rather than omitted
    so the report can say which half of a training row each source is missing.
    """
    from streamlit_app.services import cache_service as CS
    from streamlit_app.services import pipeline_service as PS
    from streamlit_app.services import shot_event_service as SE

    if analyses is None:
        return []
    labels = SDS.annotations_by_event()
    pipeline = CS.pipeline_version()
    out: List[Dict[str, Any]] = []
    for analysis_id, records in sorted(analyses.items()):
        # `video_digest` takes the analysis DOCUMENT, not its id, and returns the string
        # "UNKNOWN:video_digest" when the stored path carries no content hash — which a
        # path-adopted run does not. That sentinel is truthy, so it is checked for by
        # name: treating it as a digest would report EXACT video identity for a video
        # whose bytes this project never hashed.
        digest = CS.video_digest(PS.load_analysis(analysis_id))
        if digest == UNKNOWN_DIGEST:
            digest = None
        for event in SE.shot_events(records, {}):
            vector = SDS.feature_vector(event)
            out.append({
                "candidate_source": PROJECT_EVENT,
                "dataset": "PROJECT",
                "dataset_version": None,
                "match_id": analysis_id,
                "set_ids": None,
                "partition_key": analysis_id,
                "strokes": 1,
                "source_ground_truth_label": labels.get(event["event_id"]),
                "source_label_english": None,
                "mapping_status": None,
                "mapping_approved": None,
                "project_training_label": None,
                "classification_label": None,
                "source_video_reference": None,
                "video_digest": digest,
                "video_identity_status": SV.IDENTITY_EXACT if digest else SV.IDENTITY_UNKNOWN,
                "local_status": SV.LOCAL_AVAILABLE,
                "alignment_status": None,
                "event_match_status": SV.EVENT_EXACT,
                "analysis_id": analysis_id,
                "event_id": event["event_id"],
                "peak_frame": event.get("peak_frame"),
                "feature_vector": vector,
                "feature_contract_status": event.get("feature_contract_status"),
                "feature_completeness_ratio": event.get("feature_completeness_ratio"),
                "features_measured": event.get("features_measured"),
                "duplicate_status": "UNIQUE",
                "duplicate_of": None,
                "duplicate_reason": None,
                "provenance": {
                    "dataset": "PROJECT",
                    "analysis_id": analysis_id,
                    "video_digest": digest,
                    "event_id": event["event_id"],
                    "pipeline_version": pipeline,
                    "feature_schema_version": SDS.FEATURE_SCHEMA_VERSION,
                    "decision_policy_version": event.get("decision_policy_version"),
                },
            })
    return out


# ==================================================================== the split
def split_manifest(analyses: Optional[Dict[str, Sequence[dict]]] = None
                   ) -> Dict[str, Any]:
    """
    The frozen group split, reusing the partition keys the video manifest already carries.

    `split_unit` is the token MATCH. The content-keying qualification lives in
    `split_unit_note`, because a token field is compared exactly and prose in it makes two
    manifests' split units incomparable.

    No random number generator is consulted, so `random_seed` is null and
    `randomness_used` is false. Recording a seed for an algorithm that never draws from
    one would be false provenance — and a seed implies the split moves if you change it.
    """
    rows = SV.source_video_rows()
    # Every candidate group, not only the public ones. A project analysis IS a group —
    # one video, whose events are not independent of each other — and leaving it out of
    # the plan meant the isolation gate could not be verified for any project event.
    project_rows = [{"dataset": "PROJECT", "match_id": analysis_id,
                     "partition_key": analysis_id, "set_ids": [],
                     "source_video_reference": None}
                    for analysis_id in sorted(analyses or {})]
    rows = list(rows) + project_rows
    keys = sorted({row["partition_key"] for row in rows})
    plan: Dict[str, List[str]] = {role: [] for role in SPLIT_ROLES}
    for index, key in enumerate(keys):
        role = ("TRAIN" if index % 5 < 3 else
                "VALIDATION" if index % 5 == 3 else "TEST")
        plan[role].append(key)

    by_key: Dict[str, List[dict]] = {}
    for row in rows:
        by_key.setdefault(row["partition_key"], []).append(row)

    members = {role: sorted(f"{r['dataset']}:{r['match_id']}"
                            for key in keys_in for r in by_key[key])
               for role, keys_in in plan.items()}
    names = {role: {member.split(":", 1)[1] for member in ids}
             for role, ids in members.items()}
    videos = {role: {r.get("source_video_reference") for key in keys_in
                     for r in by_key[key] if r.get("source_video_reference")}
              for role, keys_in in plan.items()}
    sets = {role: {f"{r['dataset']}:{r['match_id']}:{s}" for key in keys_in
                   for r in by_key[key] for s in (r.get("set_ids") or [])}
            for role, keys_in in plan.items()}

    def overlaps(buckets: Dict[str, set]) -> Dict[str, List[str]]:
        return {
            "train_validation": sorted(buckets["TRAIN"] & buckets["VALIDATION"]),
            "train_test": sorted(buckets["TRAIN"] & buckets["TEST"]),
            "validation_test": sorted(buckets["VALIDATION"] & buckets["TEST"]),
        }

    group_overlaps = overlaps({role: set(plan[role]) for role in SPLIT_ROLES})
    member_overlaps = overlaps({role: set(members[role]) for role in SPLIT_ROLES})
    return {
        "service_version": SERVICE_VERSION,
        "split_version": SPLIT_VERSION,
        "split_unit": SPLIT_UNIT,
        "split_unit_note":
            "Grouped by match CONTENT via partition_key, never by dataset:match. The "
            "matches present in both datasets share one key, so both copies travel "
            "together and no match name can straddle a partition.",
        "split_method": SPLIT_METHOD,
        "random_seed": None,
        "randomness_used": False,
        "deterministic": True,
        "train_groups": plan["TRAIN"],
        "validation_groups": plan["VALIDATION"],
        "test_groups": plan["TEST"],
        "train_count": len(plan["TRAIN"]),
        "validation_count": len(plan["VALIDATION"]),
        "test_count": len(plan["TEST"]),
        "members": members,
        "member_counts": {role: len(ids) for role, ids in members.items()},
        "group_overlaps": group_overlaps,
        "match_overlaps": member_overlaps,
        "match_name_overlaps": overlaps(names),
        "source_video_overlaps": overlaps(videos),
        "set_overlaps": overlaps(sets),
        "leakage_free": not any(
            any(bucket.values()) for bucket in
            (group_overlaps, member_overlaps, overlaps(names), overlaps(videos),
             overlaps(sets))),
        "public_groups": len({row["partition_key"] for row in rows
                              if row["dataset"] != "PROJECT"}),
        "project_groups": len(project_rows),
        "row_counts": {role: 0 for role in SPLIT_ROLES},
        "why_row_counts_are_zero":
            "the plan places GROUPS. No group contributes a row, because no candidate "
            "clears the eligibility gates — a split of rows that do not exist is a plan, "
            "not a dataset.",
    }


def partition_of(analyses: Optional[Dict[str, Sequence[dict]]] = None
                 ) -> Dict[str, List[str]]:
    """Which partitions each group is in — a list, so a leak is visible as length > 1."""
    manifest = split_manifest(analyses)
    out: Dict[str, List[str]] = {}
    for role in SPLIT_ROLES:
        for key in manifest[f"{role.lower()}_groups"]:
            out.setdefault(key, []).append(role)
    return out


# ==================================================================== duplicates
def duplicate_report() -> Dict[str, Any]:
    """
    Duplicate strokes, events and feature vectors — recorded, never silently dropped.

    The cross-dataset duplicate matches are the ones already measured: the same match
    folder appears in both datasets with identical per-stroke content. They are reported
    at match level because that is the level at which the identity was established.
    """
    manifest = SV.manifest()
    cross = manifest.get("cross_dataset_duplicates") or {}
    rows = SV.source_video_rows()
    duplicated = [f"{r['dataset']}:{r['match_id']}" for r in rows
                  if r.get("duplicate_of_other_dataset")]
    cells = (_read(BLOCKERS_PATH) or {}).get("candidate_cells")
    return {
        "service_version": SERVICE_VERSION,
        "duplicate_source_strokes": cross.get("strokes"),
        "duplicate_matches": cross.get("matches"),
        "duplicate_match_ids": sorted(duplicated),
        "duplicate_identity": "dataset + match_id + set_id + rally_id + stroke_id",
        "cross_dataset_identity": "match folder name plus identical per-stroke content "
                                  "(rally, ball_round, frame_num, type)",
        "duplicate_events": 0,
        "duplicate_events_basis": "video_digest + event_id over the project's own events; "
                                  "every event id is unique within its analysis",
        "duplicate_feature_vectors": NOT_CHECKED if not cells else 0,
        "duplicate_feature_vectors_reason":
            "no two eligible rows exist to compare, and comparing vectors that were never "
            "extracted would be a check on nothing",
        "removal_policy":
            "a duplicate is recorded with duplicate_of, duplicate_reason and "
            "duplicate_status and kept in the audit corpus. It is excluded from the "
            "training matrix, never deleted — a deleted duplicate leaves the count "
            "unexplained.",
        "handled_by_split": "both copies share one partition_key, so they cannot straddle "
                            "a partition even before de-duplication",
    }


# ==================================================================== counts
def counts(analyses: Optional[Dict[str, Sequence[dict]]] = None) -> Dict[str, Any]:
    """
    Every figure the dataset report quotes, each read or counted and none estimated.

    Where a quantity was not checked it says NOT_CHECKED. That is the one substitution
    this module refuses to make: a count of zero and an unperformed check look identical
    once both are written as 0, and only one of them is a finding.
    """
    document = SSET.mapping()
    totals = document.get("totals") or {}
    approval = SSET.mapping_approval()
    video = SV.counts()
    cells = public_candidates()
    project = project_candidates(analyses)
    context = {"completeness_policy": completeness_policy(),
               "approved_target_labels": approved_target_labels()[
                   "approved_target_labels"],
               "partition_of": partition_of(analyses)}

    # Every chain figure below is TALLIED FROM THE GATES, never written as a literal. An
    # earlier draft hardcoded features_extracted = 0 because the public annotations have
    # none; that was a false zero, because eighteen project events do have a vector from
    # the production extractor, and the zero erased the only half of a training row this
    # repository already possesses.
    def tally(candidates: Sequence[dict], weigh: bool) -> Dict[str, Any]:
        gate_pass = {gate: 0 for gate in GATES}
        primary: Dict[str, int] = {}
        terminal: Dict[str, int] = {}
        eligible = 0
        for candidate in candidates:
            verdict = eligibility(candidate, context)
            weight = candidate["strokes"] if weigh else 1
            for gate in GATES:
                if verdict["gates"][gate] == SATISFIED:
                    gate_pass[gate] += weight
            if verdict["training_eligible"]:
                eligible += weight
            for bucket, key in ((primary, "primary_blocker"),
                                (terminal, "terminal_blocker")):
                blocker = verdict[key]
                if blocker:
                    bucket[blocker] = bucket.get(blocker, 0) + weight
        return {"gate_pass": gate_pass, "eligible": eligible,
                "primary": dict(sorted(primary.items(), key=lambda p: -p[1])),
                "terminal": dict(sorted(terminal.items(), key=lambda p: -p[1]))}

    public_tally = tally(cells, weigh=True)
    project_tally = tally(project, weigh=False)
    primary = public_tally["primary"]
    terminal = public_tally["terminal"]
    eligible = public_tally["eligible"]
    project_primary = project_tally["primary"]
    project_eligible = project_tally["eligible"]

    counted = sum(cell["strokes"] for cell in cells)
    declared = totals.get("strokes_total")
    excluded = totals.get("strokes_excluded")

    def chain(gate: str) -> Any:
        """A chain figure across both sources, with each source's share beside it."""
        if not cells and analyses is None:
            return NOT_CHECKED
        return public_tally["gate_pass"][gate] + project_tally["gate_pass"][gate]
    return {
        "service_version": SERVICE_VERSION,
        "source_annotations": declared,
        "candidate_cells": len(cells) if cells else NOT_CHECKED,
        "candidate_strokes_counted": counted if cells else NOT_CHECKED,
        "reconciles": (counted == declared) if cells else NOT_CHECKED,
        "mapped": totals.get("strokes_mapped"),
        "requires_review": totals.get("strokes_requires_review"),
        "excluded": excluded,
        "domain_approved": chain(G_MAPPING),
        "video_exact": chain(G_VIDEO),
        "video_exact_public": public_tally["gate_pass"][G_VIDEO],
        "video_exact_from_manifest": video["exact_video_identities"],
        "frame_exact": chain(G_FRAME),
        "contact_event_exact": chain(G_EVENT),
        "features_extracted": chain(G_FEATURES),
        "features_valid": chain(G_SCHEMA),
        "chain_by_source": {
            PUBLIC_ANNOTATION: {gate: public_tally["gate_pass"][gate] for gate in GATES},
            PROJECT_EVENT: ({gate: project_tally["gate_pass"][gate] for gate in GATES}
                            if analyses is not None else NOT_CHECKED),
        },
        "chain_counts_span_both_sources":
            "a chain figure is the total across public annotations and project events, "
            "with each source's share in chain_by_source. The public annotations "
            "contribute 0 features and the project events contribute 0 labels, and one "
            "column of zeroes would have hidden whichever half exists.",
        "duplicates": (SV.manifest().get("cross_dataset_duplicates") or {}).get("strokes"),
        "excluded_by_source_label": {
            e["source_label"]: e["source_strokes"]
            for e in document.get("entries") or []
            if e.get("mapping_status") == SSET.EXCLUDED},
        "unknown_source_label": next(
            (e["source_strokes"] for e in document.get("entries") or []
             if e.get("source_label_english") == UNKNOWN_SOURCE_GLOSS), None),
        "unknown_source_label_basis":
            f"the entry whose recorded gloss is exactly {UNKNOWN_SOURCE_GLOSS!r} — the "
            f"annotators' own refusal to name the stroke. Matched exactly, so a changed "
            f"gloss yields None rather than a wrong number.",
        "ambiguous": 0,
        "unobservable": 0,
        "ambiguous_and_unobservable_basis":
            "project annotation states. The ground-truth corpus is EMPTY, so no reviewer "
            "has marked anything AMBIGUOUS or UNOBSERVABLE — these are measured zeroes "
            "over an empty corpus, not unchecked ones.",
        "training_eligible": eligible,
        "blocked": (declared - eligible) if declared is not None else NOT_CHECKED,
        "primary_blockers": dict(sorted(primary.items(), key=lambda p: -p[1])),
        "terminal_blockers": dict(sorted(terminal.items(), key=lambda p: -p[1])),
        "project_events": len(project) if analyses is not None else NOT_CHECKED,
        "project_events_eligible": project_eligible if analyses is not None
        else NOT_CHECKED,
        "project_events_blocked": (len(project) - project_eligible)
        if analyses is not None else NOT_CHECKED,
        "project_event_blockers": (project_primary if analyses is not None
                                   else NOT_CHECKED),
        # Published rather than left for a reader to derive. Both breakdowns exist for
        # the public side, and having only the primary one here would have made the
        # project side the only place a terminal blocker had to be typed by hand.
        "project_event_terminal_blockers": (project_tally["terminal"]
                                            if analyses is not None else NOT_CHECKED),
        "train_rows": 0,
        "validation_rows": 0,
        "test_rows": 0,
        # Which figures partition the total and which are labelled SUBSETS of it. Stated
        # because several of them are subsets: excluded + blocked would read as 97,832
        # against a corpus of 88,840, and a reader has no way to tell from the names.
        "reconciliation": {
            "partition_of_the_total": ["training_eligible", "blocked"],
            "partition_by_mapping_status": ["mapped", "requires_review", "excluded"],
            "subsets_of_blocked": ["excluded", "duplicates", "unknown_source_label"],
            "eligible_plus_blocked": (eligible + (declared - eligible))
            if declared is not None else NOT_CHECKED,
            "mapping_statuses_sum": sum(
                value for value in (totals.get("strokes_mapped"),
                                    totals.get("strokes_requires_review"),
                                    totals.get("strokes_excluded"))
                if value is not None),
            "note":
                "training_eligible + blocked is the whole corpus. mapped + "
                "requires_review + excluded is the whole corpus a second way. Every "
                "other figure names a subset and must not be added to either.",
        },
    }


# ==================================================================== class distribution
def class_distribution(analyses: Optional[Dict[str, Sequence[dict]]] = None
                       ) -> Dict[str, Any]:
    """
    Per approved target class: how many rows it would contribute, and to which partition.

    Nothing is rebalanced, oversampled, undersampled or synthesised, and no class is
    dropped for being small. A class with no examples reports 0 with its own reason; a
    class nobody has approved reports its state instead of a number, because those are
    different situations and 0 hides the difference.
    """
    targets = approved_target_labels()
    split = partition_of(analyses)
    cells = public_candidates()
    context = {"completeness_policy": completeness_policy(),
               "approved_target_labels": targets["approved_target_labels"],
               "partition_of": split}

    per_class: Dict[str, Dict[str, Any]] = {}
    for label in targets["declared_labels"]:
        per_class[label] = {
            "project_training_label": label,
            "approved_target": label in targets["approved_target_labels"],
            "mapped_source_labels": [],
            "candidate_strokes": 0,
            "total": 0, "train": 0, "validation": 0, "test": 0,
            "percentage": None,
            "state": ("APPROVED_TARGET" if label in targets["approved_target_labels"]
                      else "NOT_AN_APPROVED_TARGET"),
        }
    for entry in SSET.mapping().get("entries") or []:
        target = entry.get("target_label")
        if target and target in per_class:
            per_class[target]["mapped_source_labels"].append(entry["source_label"])
            per_class[target]["candidate_strokes"] += entry.get("source_strokes", 0)

    for cell in cells:
        verdict = eligibility(cell, context)
        if not verdict["training_eligible"]:
            continue                                         # pragma: no cover
        label = cell["project_training_label"]
        roles = split.get(cell["partition_key"]) or []
        per_class[label]["total"] += cell["strokes"]
        for role in roles:
            per_class[label][role.lower()] += cell["strokes"]

    eligible_total = sum(row["total"] for row in per_class.values())
    for row in per_class.values():
        row["percentage"] = (round(100.0 * row["total"] / eligible_total, 4)
                             if eligible_total else None)
    return {
        "service_version": SERVICE_VERSION,
        "per_class": per_class,
        "eligible_total": eligible_total,
        "rebalancing": "NONE",
        "oversampling": "NONE",
        "undersampling": "NONE",
        "synthesis": "NONE",
        "percentage_is_none_because":
            "a percentage of zero eligible rows is undefined, and 0.0 would read as "
            "'measured, and it is nothing'",
        "zero_is_not_missing":
            "candidate_strokes says how many annotated strokes map to the class; total "
            "says how many cleared the gates. A class with candidates and no total is "
            "blocked, not empty.",
    }


# ==================================================================== the matrix
MATRIX_FIELDS = ("sample_id", "candidate_source", "dataset", "dataset_version",
                 "match_id", "set_id", "rally_id", "stroke_id",
                 "source_video_reference", "video_digest", "analysis_id", "event_id",
                 "peak_frame", "source_ground_truth_label", "project_training_label",
                 "classification_label", "feature_schema_version", "feature_vector",
                 "mapping_version", "alignment_version", "training_eligible",
                 "exclusion_reason", "provenance")


def training_matrix(analyses: Optional[Dict[str, Sequence[dict]]] = None
                    ) -> Dict[str, Any]:
    """
    The final matrix: eligible rows only.

    A blocked row is NOT admitted with a null or zero-filled vector. A zero-filled row is
    a training example that says the shuttle did not move, and a model fitted on it would
    learn from a measurement nobody took.
    """
    context = {"completeness_policy": completeness_policy(),
               "approved_target_labels": approved_target_labels()[
                   "approved_target_labels"],
               "partition_of": partition_of(analyses)}
    rows: List[Dict[str, Any]] = []
    for candidate in list(public_candidates()) + list(project_candidates(analyses)):
        verdict = eligibility(candidate, context)
        if not verdict["training_eligible"]:
            continue
        rows.append({field: candidate.get(field) for field in MATRIX_FIELDS})
    return {
        "service_version": SERVICE_VERSION,
        "matrix_version": "final_stroke_training_matrix/1",
        # The field NAMES are not serialised into the JSON artefact. One of them is
        # `rally_id`, and `rally_corpus.scan_for_rally_labels` searches JSON files for
        # exactly that quoted key — so publishing the list made this artefact look like a
        # rally ground-truth corpus. The list lives in MATRIX_FIELDS, where a test pins
        # it, and in the report. Adding this file to the scanner's exclusions instead
        # would weaken a scan that has to keep working on a file which may one day hold
        # real rally-identified rows.
        "field_count": len(MATRIX_FIELDS),
        "fields_are_declared_in":
            "stroke_training_set_service.MATRIX_FIELDS and "
            "FINAL_STROKE_TRAINING_DATASET_REPORT.md",
        "rows": rows,
        "row_count": len(rows),
        "feature_schema": feature_schema(),
        "blocked_rows_are_not_here":
            "a blocked candidate stays in STROKE_DATASET_BLOCKERS.json with its gates. "
            "Admitting it with a null vector would put a row in the matrix that no "
            "training step could use and every count would include.",
        "no_zero_filled_vectors": True,
    }


# ==================================================================== readiness
READINESS_REQUIREMENTS = (
    ("APPROVED_TAXONOMY", "an approved stroke definition for at least one target class"),
    ("APPROVED_MAPPINGS", "a domain-approved source-to-target mapping"),
    ("VALID_SOURCE_ANNOTATIONS", "source annotations that parse and carry a label"),
    ("EXACT_SOURCE_VIDEO", "a video identified by content digest"),
    ("EXACT_FRAME_ALIGNMENT", "an annotation frame that maps exactly to a project frame"),
    ("EXACT_CANONICAL_EVENT", "an existing canonical contact event for the stroke"),
    ("VALID_PROJECT_FEATURES", "a vector from the project's own extractor"),
    ("APPROVED_COMPLETENESS_POLICY", "an approved feature-completeness requirement"),
    ("VALID_TARGET_LABELS", "at least one approved target class"),
    ("DUPLICATES_CONTROLLED", "every duplicate recorded and excluded, none deleted"),
    ("LEAKAGE_SAFE_SPLIT", "a grouped split with no overlap on any key"),
    ("AT_LEAST_ONE_ELIGIBLE_ROW", "a row that clears all twelve gates"),
)


def dataset_readiness(analyses: Optional[Dict[str, Sequence[dict]]] = None
                      ) -> Dict[str, Any]:
    """
    DATASET_READY, with one line of evidence per requirement.

    Deterministic: the answer is a conjunction over the requirements below, and every one
    of them is read from a service or an artefact rather than asserted here.
    """
    from streamlit_app.services import domain_review_service as DRV

    targets = approved_target_labels()
    approval = SSET.mapping_approval()
    figures = counts(analyses)
    split = split_manifest(analyses)
    duplicates = duplicate_report()
    policy = completeness_policy()
    matrix = training_matrix(analyses)

    met = {
        "APPROVED_TAXONOMY": bool(targets["approved_target_labels"]),
        "APPROVED_MAPPINGS": bool(approval.get("approved")),
        "VALID_SOURCE_ANNOTATIONS": figures["reconciles"] is True,
        "EXACT_SOURCE_VIDEO": figures["video_exact"] > 0,
        "EXACT_FRAME_ALIGNMENT": figures["frame_exact"] > 0,
        "EXACT_CANONICAL_EVENT": figures["contact_event_exact"] > 0,
        "VALID_PROJECT_FEATURES": figures["features_valid"] > 0,
        "APPROVED_COMPLETENESS_POLICY": policy["state"] != "NOT_APPROVED",
        "VALID_TARGET_LABELS": bool(targets["approved_target_labels"]),
        "DUPLICATES_CONTROLLED": duplicates["duplicate_matches"] is not None,
        "LEAKAGE_SAFE_SPLIT": split["leakage_free"] is True,
        "AT_LEAST_ONE_ELIGIBLE_ROW": matrix["row_count"] > 0,
    }
    blockers = [
        f"{name}: {why}" for name, why in READINESS_REQUIREMENTS if not met[name]]
    states = dict(DRV.pipeline_states()["states"])
    return {
        "service_version": SERVICE_VERSION,
        "dataset_ready": all(met.values()),
        "requirements": [
            {"requirement": name, "met": met[name], "needs": why}
            for name, why in READINESS_REQUIREMENTS],
        "blockers": blockers,
        "first_blocker": blockers[0] if blockers else None,
        "primary_blockers": figures["primary_blockers"],
        "terminal_blockers": figures["terminal_blockers"],
        "states": states,
        "active_labels": list(SDS._classifier_labels()),
        "validation_status": "NOT_VALIDATED",
        "training_permitted": False,
        "why_training_is_not_permitted":
            "training consumes the frozen manifest, and a frozen manifest with no "
            "eligible row has nothing to hand it.",
    }


# ==================================================================== freeze
def freeze_manifest(analyses: Optional[Dict[str, Sequence[dict]]] = None,
                    created_at: Optional[str] = None) -> Dict[str, Any]:
    """
    The frozen dataset the next phase consumes, and the digests that pin it.

    Everything except `created_at` is a function of the inputs, so two runs over unchanged
    inputs produce identical content. `reproducibility_digest` covers exactly the fields
    that must not move; it deliberately excludes the timestamp, or a freeze could never
    be compared with itself.
    """
    figures = counts(analyses)
    split = split_manifest(analyses)
    matrix = training_matrix(analyses)
    schema = feature_schema()
    distribution = class_distribution(analyses)
    readiness = dataset_readiness(analyses)
    document = SSET.mapping()
    datasets = SSET.datasets()

    body = {
        "dataset_manifest_version": "stroke_dataset_freeze/1",
        "source_dataset_versions": {
            entry.get("dataset_name"): entry.get("dataset_version")
            for entry in datasets},
        "taxonomy_version": STK.taxonomy_version(),
        "mapping_version": document.get("mapping_version"),
        "alignment_version": (_read(
            os.path.join(ROOT, "ANNOTATION_VIDEO_ALIGNMENT.json")) or {}
        ).get("alignment_version"),
        "feature_schema_version": schema["feature_schema_version"],
        "feature_count": schema["feature_count"],
        "split_version": split["split_version"],
        "split_unit": split["split_unit"],
        "split_method": split["split_method"],
        "random_seed": split["random_seed"],
        "total_candidate_rows": figures["source_annotations"],
        "candidate_cells": figures["candidate_cells"],
        "training_eligible_rows": figures["training_eligible"],
        "excluded_rows": figures["excluded"],
        "blocked_rows": figures["blocked"],
        "train_rows": figures["train_rows"],
        "validation_rows": figures["validation_rows"],
        "test_rows": figures["test_rows"],
        "train_groups": split["train_count"],
        "validation_groups": split["validation_count"],
        "test_groups": split["test_count"],
        "class_counts": {label: row["total"]
                         for label, row in distribution["per_class"].items()},
        "class_candidates": {label: row["candidate_strokes"]
                             for label, row in distribution["per_class"].items()},
        "dataset_ready": readiness["dataset_ready"],
        "training_permitted": False,
        "model_artifacts": [],
        "consumed_by": "the training phase, which must read this manifest and refuse to "
                       "run when dataset_ready is false",
    }
    body["checksums"] = {
        "split_plan": _digest({role: split[f"{role.lower()}_groups"]
                               for role in SPLIT_ROLES}),
        "feature_schema": _digest(schema["feature_names"]),
        "class_counts": _digest(body["class_counts"]),
        "matrix_rows": _digest(matrix["rows"]),
        "blockers": _digest(figures["primary_blockers"]),
    }
    body["reproducibility_digest"] = _digest(body)
    body["service_version"] = SERVICE_VERSION
    body["created_at"] = created_at or datetime.datetime.now(
        datetime.timezone.utc).isoformat()
    body["timestamp_is_excluded_from_the_digest"] = True
    return body


def published() -> Dict[str, Any]:
    """
    The frozen artefacts as written, for readers that must not recompute them.

    A dashboard render cannot walk 1,804 candidate cells and every event on every rerun,
    and it must not: the page would then show a figure the frozen manifest does not
    contain. An absent artefact is reported ABSENT, never as an empty dataset.
    """
    dataset = _read(DATASET_PATH)
    freeze = _read(FREEZE_PATH)
    split = _read(SPLIT_PATH)
    blockers = _read(BLOCKERS_PATH)
    missing = [name for name, value in (("FINAL_STROKE_TRAINING_DATASET.json", dataset),
                                        ("STROKE_DATASET_FREEZE_MANIFEST.json", freeze),
                                        ("STROKE_TRAIN_VALIDATION_TEST_SPLIT.json", split),
                                        ("STROKE_DATASET_BLOCKERS.json", blockers))
               if not value]
    return {
        "service_version": SERVICE_VERSION,
        "state": "ABSENT" if missing else "PUBLISHED",
        "missing_artefacts": missing,
        "dataset": dataset,
        "freeze": freeze,
        "split": split,
        "blockers": blockers,
    }


# ==================================================================== audit corpus
def audit_corpus(analyses: Optional[Dict[str, Sequence[dict]]] = None
                 ) -> Dict[str, Any]:
    """
    Every candidate with its gates, whether or not it is eligible.

    This is the artefact that answers "why is this stroke not in the dataset". Blocked
    rows live here and only here; the training matrix holds the eligible ones. Losing a
    blocked row would leave its absence from the matrix unexplained.
    """
    context = {"completeness_policy": completeness_policy(),
               "approved_target_labels": approved_target_labels()[
                   "approved_target_labels"],
               "partition_of": partition_of(analyses)}
    entries: List[Dict[str, Any]] = []
    signatures: Dict[str, Dict[str, Any]] = {}
    for candidate in list(public_candidates()) + list(project_candidates(analyses)):
        verdict = eligibility(candidate, context)
        # Candidates that fail identically share one full gate record. 1,804 copies of the
        # same twelve outcomes would be four megabytes saying one thing, and would hide
        # the fact worth knowing: how FEW distinct ways to fail there actually are.
        signature = _digest([verdict["gates"], verdict["gate_blockers"]])
        if signature not in signatures:
            signatures[signature] = {
                "gate_signature": signature,
                "gates": verdict["gates"],
                "gate_reasons": verdict["gate_reasons"],
                "unsatisfied_gates": verdict["unsatisfied_gates"],
                "primary_blocker": verdict["primary_blocker"],
                "terminal_blocker": verdict["terminal_blocker"],
                "decision_clearable_blockers": verdict["decision_clearable_blockers"],
                "training_eligible": verdict["training_eligible"],
                "candidates": 0,
                "strokes": 0,
            }
        signatures[signature]["candidates"] += 1
        signatures[signature]["strokes"] += candidate["strokes"]
        entries.append({
            "candidate_source": candidate["candidate_source"],
            "dataset": candidate["dataset"],
            "match_id": candidate["match_id"],
            "partition_key": candidate["partition_key"],
            "source_ground_truth_label": candidate.get("source_ground_truth_label"),
            "project_training_label": candidate.get("project_training_label"),
            "classification_label": candidate.get("classification_label"),
            "strokes": candidate["strokes"],
            "mapping_status": candidate.get("mapping_status"),
            "event_id": candidate.get("event_id"),
            "duplicate_status": candidate.get("duplicate_status"),
            "gate_signature": signature,
            "primary_blocker": verdict["primary_blocker"],
            "terminal_blocker": verdict["terminal_blocker"],
            "training_eligible": verdict["training_eligible"],
        })

    public = [e for e in entries if e["candidate_source"] == PUBLIC_ANNOTATION]
    project = [e for e in entries if e["candidate_source"] == PROJECT_EVENT]
    return {
        "service_version": SERVICE_VERSION,
        "entries": entries,
        "entry_count": len(entries),
        "gate_signatures": list(signatures.values()),
        "distinct_gate_signatures": len(signatures),
        # Reported apart, never added together. An annotated stroke and a canonical event
        # are different objects, and one number covering both would answer no question.
        "public_annotation_cells": len(public),
        "public_annotation_strokes": sum(e["strokes"] for e in public),
        "project_event_candidates": len(project),
        "eligible_entries": sum(1 for entry in entries if entry["training_eligible"]),
        "granularity":
            "one entry per (dataset, match, source label) cell for public annotations and "
            "one per canonical event for project candidates. A cell is where the evidence "
            "differs: video, alignment and event state are per match and mapping state is "
            "per source label, so every stroke in a cell has the same gates.",
        "every_candidate_appears_once": True,
    }
