"""
Evaluation and ground-truth protocol for identity and appearance.

NOTHING HERE CAN PRODUCE A LABEL
    Every function refuses to run without independent human annotation. The extractor's
    own output is explicitly rejected as ground truth, and so is the LLM's: a label
    written by the thing under test measures the test's agreement with itself.

WHAT AN EVALUATION WOULD NEED
    Two independent reviewers per attribute, blind to the extractor's output; an
    adjudication for disagreements; a locked policy with authority-approved thresholds;
    and footage those reviewers did not choose by looking at results. None of that exists
    in this repository, so every metric below reports NOT_MEASURED and says why.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List, Optional, Sequence, Tuple

PROTOCOL_VERSION = "player_identity_ground_truth/1"

DOMAINS: Tuple[str, ...] = ("jersey_number", "shirt_color", "shorts_color",
                            "shoe_color", "identity_mapping")

NOT_MEASURED = "NOT_MEASURED"
REFUSED = "REFUSED_INSUFFICIENT_EVIDENCE"

# Fields every annotation must carry. An annotation without a reviewer and a timestamp
# cannot be audited, and one without a protocol version cannot be compared to another.
REQUIRED_ANNOTATION_FIELDS: Tuple[str, ...] = (
    "video_id", "track_id", "frame_range", "attribute", "label", "reviewer_id",
    "protocol_version", "annotated_at", "confidence")

# Anything naming one of these as a source is a model artefact, not a label.
MODEL_DERIVED_MARKERS: Tuple[str, ...] = (
    "extractor", "prediction", "predicted", "ocr", "easyocr", "histogram",
    "llm", "qwen", "model_output", "player_identity.json", "inferred")


def digest(obj: Any, n: int = 16) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:n]


def protocol() -> Dict[str, Any]:
    """
    The annotation protocol. Written BEFORE any annotation, as protocols must be.

    A protocol written after seeing the extractor's output would encode its habits as the
    definition of correct.
    """
    return {
        "protocol_version": PROTOCOL_VERSION,
        "domains": list(DOMAINS),
        "blind_annotation": {
            "required": True,
            "rule": ("annotators must not see any extractor output before labelling: not "
                     "the read number, not the colour, not a confidence, not a crop with "
                     "an overlay. A reviewer who has seen a prediction is measuring their "
                     "agreement with it."),
        },
        "jersey_number": {
            "unit": "one track over one continuous visible span",
            "label_space": "an integer 0-99, or NO_NUMBER_VISIBLE, or ILLEGIBLE",
            "no_number_rule": ("badminton kit is typically unnumbered. NO_NUMBER_VISIBLE "
                               "is the expected label on most tracks and is a real "
                               "answer, not a failure to annotate."),
            "illegible_rule": ("ILLEGIBLE means a number is present but cannot be read. "
                               "It is distinct from NO_NUMBER_VISIBLE, and collapsing the "
                               "two would make an unnumbered sport look like a hard one."),
        },
        "colors": {
            "unit": "one track over one continuous visible span",
            "label_space": ("the controlled vocabulary, plus MULTICOLOR, AMBIGUOUS and "
                            "NOT_VISIBLE"),
            "lighting_rule": ("label the garment as it appears under the match lighting, "
                              "not as the annotator believes it would look in daylight. "
                              "The extractor sees the same pixels the annotator does."),
            "multicolor_rule": ("MULTICOLOR when no single colour covers a clear majority "
                                "of the garment. Choosing the larger half is a coin toss."),
            "shoe_rule": ("shoes are small and frequently occluded. NOT_VISIBLE is "
                          "expected and must not be resolved by inference from the other "
                          "foot or from a later frame."),
        },
        "identity_mapping": {
            "unit": "one track",
            "label_space": "a stable annotator-assigned player id, or CANNOT_DETERMINE",
            "tracker_ids_are_not_labels": ("a tracker id is model output. Annotators "
                                           "assign their own ids by watching the footage, "
                                           "and the mapping between the two is recorded "
                                           "separately."),
        },
        "reviewers": {
            "minimum_independent": 2,
            "adjudicator_required_on_disagreement": True,
            "one_person_one_reviewer": ("a single person may not register twice. "
                                        "Agreement between two passes by one annotator "
                                        "measures their consistency, not agreement."),
            "no_model_adjudication": ("a model may not adjudicate labels used to test a "
                                      "model."),
        },
        "written_before_annotation": True,
    }


def check_annotation(ann: Dict[str, Any]) -> List[str]:
    """Every way one annotation is unusable. Empty means well-formed."""
    bad = [f"missing {f}" for f in REQUIRED_ANNOTATION_FIELDS if not ann.get(f)]
    if ann.get("protocol_version") and ann["protocol_version"] != PROTOCOL_VERSION:
        bad.append(f"protocol {ann['protocol_version']!r} != {PROTOCOL_VERSION!r}")
    if ann.get("attribute") and ann["attribute"] not in DOMAINS:
        bad.append(f"unknown attribute {ann['attribute']!r}")
    blob = json.dumps(ann, default=str).lower()
    for marker in MODEL_DERIVED_MARKERS:
        if marker in blob:
            bad.append(f"names a model artefact ({marker!r}): a label derived from the "
                       f"extractor cannot test the extractor")
            break
    if ":" not in str(ann.get("track_id", "")):
        bad.append("track_id is not scoped '<video_id>:<track_id>'")
    return bad


def corpus_state(annotations: Sequence[Dict[str, Any]],
                 reviewers: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """What the corpus actually contains. Empty is a legitimate, reported state."""
    valid, malformed = [], []
    for a in annotations:
        bad = check_annotation(a)
        (malformed if bad else valid).append({"annotation": a, "problems": bad})
    independent = [r for r in reviewers
                   if r.get("kind") == "INDEPENDENT_HUMAN" and r.get("identity_key")]
    keys = {r["identity_key"] for r in independent}
    per_domain = {d: sum(1 for v in valid if v["annotation"].get("attribute") == d)
                  for d in DOMAINS}
    return {
        "protocol_version": PROTOCOL_VERSION,
        "annotations_total": len(annotations),
        "annotations_valid": len(valid),
        "annotations_malformed": len(malformed),
        "malformed_detail": [m["problems"] for m in malformed[:5]],
        "per_domain": per_domain,
        "reviewers_registered": len(reviewers),
        "independent_human_reviewers": len(keys),
        "distinct_identity_keys": len(keys),
        "meets_minimum_reviewers": len(keys) >= 2,
        "state": "EMPTY" if not valid else "POPULATED",
        "why_this_cannot_be_synthesised":
            "a label produced by the extractor, or by a language model, is a prediction. "
            "Using it as ground truth measures the system's agreement with itself, which "
            "is high by construction and means nothing.",
    }


def evaluate(records: Sequence[Dict[str, Any]],
             annotations: Sequence[Dict[str, Any]],
             reviewers: Sequence[Dict[str, Any]],
             policy_locked: bool = False) -> Dict[str, Any]:
    """
    Score the extractor, or refuse and say exactly what is missing.

    A refusal is not a failure of the extractor. It means the evaluation could not legally
    run, and the two must never be reported as the same thing.
    """
    corpus = corpus_state(annotations, reviewers)
    blockers: List[str] = []
    if corpus["annotations_valid"] == 0:
        blockers.append("no valid human annotations exist")
    if not corpus["meets_minimum_reviewers"]:
        blockers.append(f"{corpus['independent_human_reviewers']} independent reviewers, "
                        f"2 required")
    if not policy_locked:
        blockers.append("no locked evaluation policy with authority-approved thresholds")

    per_domain = {d: {"status": NOT_MEASURED,
                      "precision": None, "recall": None, "accuracy": None,
                      "ambiguity_rate": None, "unavailable_rate": None,
                      "annotations": corpus["per_domain"].get(d, 0)}
                  for d in DOMAINS}

    # Distribution of what the extractor emitted. This is measurable without labels and
    # is reported as such: it says what the extractor did, never whether it was right.
    emitted: Dict[str, Dict[str, int]] = {d: {} for d in DOMAINS}
    for rec in records:
        for name, a in (rec.get("attributes") or {}).items():
            if name in emitted:
                st = str((a or {}).get("status"))
                emitted[name][st] = emitted[name].get(st, 0) + 1
        st = str(rec.get("identity_status"))
        emitted["identity_mapping"][st] = emitted["identity_mapping"].get(st, 0) + 1

    return {
        "evaluation_version": "player_identity_evaluation/1",
        "state": REFUSED if blockers else "EVALUATED",
        "blockers": blockers,
        "corpus": corpus,
        "per_domain": per_domain,
        "extractor_output_distribution": emitted,
        "distribution_note": ("counts of what the extractor EMITTED, by status. Measurable "
                              "without labels, and it says nothing about correctness."),
        "accuracy": NOT_MEASURED,
        "validated_attributes": 0,
        "promotion_state": "READY_FOR_MEASUREMENT" if not blockers else "IMPLEMENTED",
        "not_measured_is_not_failure":
            "NOT_MEASURED means the evaluation could not legally run. It is not a score of "
            "zero and it is not a finding about the extractor.",
    }
