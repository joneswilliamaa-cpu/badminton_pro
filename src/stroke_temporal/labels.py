"""
The frozen 9-class production label space for the temporal classifier.

WHY THIS IS NOT `src/stroke/labels.py`
    That module is deliberately per-SOURCE. It builds a separate taxonomy for BFMD,
    ShuttleSet22 and S2, and `assert_no_unification()` exists specifically to stop anyone
    merging them - because merging them is a badminton-domain judgement nobody has made.

    This module is the PRODUCTION label space: the nine classes a trained model may emit.
    It reads them from config rather than restating them, and it has no mapping from any
    source vocabulary. A source label reaches this space only by a human annotating the
    sample, never by translation.

THE MAPPING THAT DOES NOT EXIST HERE
    push -> drive, block -> net_shot, kill -> smash, serve -> any subtype. None of these is
    implemented, and a test greps this module to prove it. They are the four conversions the
    brief names, and each would assert an equivalence no reviewer approved.
"""
from __future__ import annotations

import io
import json
import os
from typing import Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

LABELS_VERSION = "temporal_stroke_labels/1"
TAXONOMY_VERSION = "production_9_class_v1"

TAXONOMY_PATH = os.path.join(ROOT, "config", "stroke_taxonomy.dataset.json")

# Model/review states. These are NOT classes and never occupy a logit.
UNCERTAIN = "UNCERTAIN"
NOT_A_STROKE = "NOT_A_STROKE"
INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
AMBIGUOUS = "AMBIGUOUS"
REVIEW_STATES = (UNCERTAIN, NOT_A_STROKE, INSUFFICIENT_EVIDENCE, AMBIGUOUS)

CONFIDENT = "CONFIDENT"
DECISION_STATES = (CONFIDENT,) + REVIEW_STATES

# Everything that must never become a production class, in every spelling seen in this repo.
FORBIDDEN = frozenset({
    "serve", "generic_serve", "Serve", "Generic Serve", "long_serve", "short_serve",
    "push", "push_shot", "block", "block_shot", "net_kill", "kill", "press",
    "forehand", "backhand", "defence", "other", "unknown", "Service",
})

# The confusion pairs the brief asks to be evaluated explicitly. Kept here so the
# evaluation code and the documentation cannot disagree about which pairs matter.
CONFUSION_PAIRS = (
    ("smash", "clear"), ("smash", "drop"), ("clear", "drop"),
    ("drive", "net_shot"), ("lift", "high_serve"),
    ("high_serve", "flick_serve"), ("high_serve", "low_serve"),
    ("flick_serve", "low_serve"),
)


class LabelError(ValueError):
    """A label outside the frozen nine. Never coerced to a neighbour."""


def _load() -> Dict:
    with io.open(TAXONOMY_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def classes() -> List[str]:
    """The nine canonical labels, in the frozen production order."""
    doc = _load()
    names = list(doc["classes"])
    if len(names) != 9 or len(set(names)) != 9:
        raise LabelError("the taxonomy file declares %d classes (%d distinct); production "
                         "requires exactly 9" % (len(names), len(set(names))))
    leaked = sorted(set(names) & FORBIDDEN)
    if leaked:
        raise LabelError("the taxonomy contains forbidden label(s): %s" % leaked)
    return names


def display_names() -> Dict[str, str]:
    return dict(_load()["relationship_to_display_taxonomy"]["map"])


def serve_classes() -> List[str]:
    return list(_load()["serve_classes"])


def non_serve_classes() -> List[str]:
    return list(_load()["non_serve_classes"])


def label_to_index() -> Dict[str, int]:
    """
    The class index a trained model uses. Order comes from the frozen taxonomy, so a
    checkpoint's logit order is reproducible from config alone - a checkpoint that disagrees
    is detectably wrong rather than silently mislabelled.
    """
    return {name: i for i, name in enumerate(classes())}


def index_to_label() -> Dict[int, str]:
    return {i: name for name, i in label_to_index().items()}


def validate(label: Optional[str], *, allow_none: bool = False) -> str:
    """Raise unless `label` is one of the nine. Never maps, never nearest-matches."""
    if label is None:
        if allow_none:
            return None
        raise LabelError("a label is required; None is only valid with a review state")
    if label in FORBIDDEN:
        raise LabelError(
            "label=%r may never be a production class. It is not converted to a "
            "neighbouring class; the call is refused." % label)
    names = classes()
    if label not in names:
        raise LabelError("label=%r is not one of the nine canonical classes: %s"
                         % (label, names))
    return label


def validate_state(state: str) -> str:
    if state not in DECISION_STATES:
        raise LabelError("state=%r must be one of %s" % (state, list(DECISION_STATES)))
    return state


def describe() -> Dict:
    """Everything a report needs about the label space, computed not restated."""
    names = classes()
    return {
        "labels_version": LABELS_VERSION,
        "taxonomy_version": TAXONOMY_VERSION,
        "classes": names,
        "class_count": len(names),
        "display_names": [display_names()[c] for c in names],
        "serve_classes": serve_classes(),
        "non_serve_classes": non_serve_classes(),
        "label_to_index": label_to_index(),
        "review_states": list(REVIEW_STATES),
        "review_states_are_not_classes": (
            "UNCERTAIN, NOT_A_STROKE, INSUFFICIENT_EVIDENCE and AMBIGUOUS never occupy a "
            "model logit. A 9-logit head plus an abstention policy is not a 13-class model."),
        "forbidden_labels": sorted(FORBIDDEN),
        "no_source_mapping_exists": (
            "there is no push->drive, block->net_shot, kill->smash or serve->subtype "
            "mapping in this module. A source label reaches the production space only "
            "through a human annotation."),
        "confusion_pairs": [list(p) for p in CONFUSION_PAIRS],
    }
