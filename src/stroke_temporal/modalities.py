"""
Modality grouping over the existing 104-feature window, and the ablation arms.

WHY THIS EXISTS
    `src/stroke/feature_builder.py` produces one flat 31 x 104 array. To ablate a stream you
    have to know which columns belong to it, and nothing in the repository recorded that. This
    module derives the grouping from the feature names themselves, so a feature added upstream
    lands in a group automatically rather than silently falling outside every group.

THE RACKET GROUP IS EMPTY, AND THAT MATTERS FOR THE ABLATION
    `feature_builder.RACKET_STATUS` records `racket_features_present: False` because BFMD
    ships no racket annotation family, and training on detector output while serving detector
    output at inference would be a train/inference distribution mismatch. Wrist speed and
    acceleration stand in for the racket head.

    The consequence for section 27's seven arms is concrete: "pose + racket" contains exactly
    the same columns as "pose only", and "pose + racket + shuttle" the same as
    "pose + shuttle". Two of the seven arms are DEGENERATE. `ablation_arms()` marks them so a
    results table cannot show seven rows and imply seven measurements.

MASKS, NOT ZEROS
    Three features are presence flags: player.present, shuttle.present, opponent.present.
    Masking a modality sets its presence flag to 0 and its values to NaN - never to 0.0,
    because 0.0 is a legitimate court coordinate and a legitimate speed.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke import feature_builder as FB                            # noqa: E402

MODALITIES_VERSION = "stroke_temporal_modalities/1"

# Namespace prefixes -> modality. Derived from the feature names, not hand-listed columns.
NAMESPACE_TO_MODALITY = {
    "pose": "pose",
    "joint": "joint_kinematics",
    "shuttle": "shuttle",
    "player": "player",
    "interaction": "court",
    "opponent": "court",
    "context": "court",
}

MODALITIES = ("pose", "joint_kinematics", "shuttle", "player", "court", "racket")

# Presence flags already in the feature set. Masking a modality clears the ones it owns.
PRESENCE_FLAGS = {
    "player": ("player.present",),
    "shuttle": ("shuttle.present",),
    "court": ("opponent.present", "context.court_valid"),
    "pose": (),
    "joint_kinematics": (),
    "racket": (),
}

RACKET_ABSENT_REASON = FB.RACKET_STATUS["reason"]


class ModalityError(ValueError):
    """An unknown modality or an unmappable feature. Never silently ignored."""


def _names() -> List[str]:
    return list(FB.FEATURE_NAMES)


def modality_of(feature_name: str) -> str:
    ns = feature_name.split(".", 1)[0]
    if ns not in NAMESPACE_TO_MODALITY:
        raise ModalityError(
            "feature %r has namespace %r which maps to no modality. A feature outside every "
            "group would be silently excluded from every ablation arm, so this is refused."
            % (feature_name, ns))
    return NAMESPACE_TO_MODALITY[ns]


def groups() -> Dict[str, List[int]]:
    """modality -> the column indices it owns. Every column belongs to exactly one."""
    out: Dict[str, List[int]] = {m: [] for m in MODALITIES}
    for i, name in enumerate(_names()):
        out[modality_of(name)].append(i)
    return out


def group_names() -> Dict[str, List[str]]:
    out: Dict[str, List[str]] = {m: [] for m in MODALITIES}
    for name in _names():
        out[modality_of(name)].append(name)
    return out


def describe() -> Dict[str, Any]:
    g = groups()
    covered = sum(len(v) for v in g.values())
    return {
        "modalities_version": MODALITIES_VERSION,
        "feature_count": len(_names()),
        "window": FB.DEFAULT_PRE + FB.DEFAULT_POST + 1,
        "pre_frames": FB.DEFAULT_PRE,
        "post_frames": FB.DEFAULT_POST,
        "columns_per_modality": {m: len(v) for m, v in g.items()},
        "every_column_is_grouped": covered == len(_names()),
        "presence_flags": {m: list(f) for m, f in PRESENCE_FLAGS.items()},
        "racket_features_present": False,
        "racket_absent_reason": RACKET_ABSENT_REASON,
        "racket_proxy": FB.RACKET_STATUS["proxy_used"],
        "pose_representation": (
            "body-relative x_rel / y_rel plus per-keypoint visibility. Not raw pixels, which "
            "satisfies the requirement for a stable body reference."),
    }


# ------------------------------------------------------------------ masking
def mask_modalities(window, drop: Sequence[str], *, fill=None):
    """
    Return a copy of a [window, n_features] array with the named modalities masked out.

    Masked values become NaN, and the modality's presence flags become 0.0. They do NOT
    become 0.0 values: 0.0 is a legitimate normalised court coordinate and a legitimate
    speed, so zero-filling would present absence as a measurement - the exact error the
    feature builder's own docstring forbids.
    """
    import numpy as np

    arr = np.array(window, dtype="float64", copy=True)
    if arr.ndim != 2 or arr.shape[1] != len(_names()):
        raise ModalityError("expected a [window, %d] array, got shape %r"
                            % (len(_names()), getattr(arr, "shape", None)))
    unknown = sorted(set(drop) - set(MODALITIES))
    if unknown:
        raise ModalityError("unknown modality/modalities: %s" % unknown)

    g = groups()
    names = _names()
    index = {n: i for i, n in enumerate(names)}
    for modality in drop:
        for col in g[modality]:
            arr[:, col] = float("nan") if fill is None else fill
        for flag in PRESENCE_FLAGS.get(modality, ()):
            if flag in index:
                arr[:, index[flag]] = 0.0
    return arr


def select_modalities(window, keep: Sequence[str]):
    """Mask everything except `keep`. The complement of mask_modalities."""
    drop = [m for m in MODALITIES if m not in set(keep)]
    return mask_modalities(window, drop)


# ------------------------------------------------------------------ ablation
# Section 27's seven arms, expressed over the modalities that actually exist.
_ARMS = (
    ("A_pose_only", ("pose",)),
    ("B_pose_racket", ("pose", "racket")),
    ("C_pose_shuttle", ("pose", "shuttle")),
    ("D_pose_racket_shuttle", ("pose", "racket", "shuttle")),
    ("E_pose_racket_shuttle_court", ("pose", "racket", "shuttle", "court")),
    ("F_all_modalities", ("pose", "joint_kinematics", "shuttle", "player", "court",
                          "racket")),
    ("G_all_plus_rule_validation", ("pose", "joint_kinematics", "shuttle", "player",
                                    "court", "racket")),
)


def ablation_arms() -> Dict[str, Any]:
    """
    The seven arms, each with the columns it actually uses and whether it is distinguishable
    from an earlier arm.

    A degenerate arm is reported, not hidden. Seven rows in a results table where two pairs
    are byte-identical would read as seven measurements.
    """
    g = groups()
    arms: Dict[str, Any] = {}
    signatures: Dict[Tuple[int, ...], str] = {}
    for name, keep in _ARMS:
        cols = tuple(sorted(i for m in keep for i in g[m]))
        rule_validation = name.endswith("rule_validation")
        # G differs from F only by the rule validator, which is not a column change.
        signature = cols + (("+rules",) if rule_validation else ())
        duplicate_of = signatures.get(signature)
        if duplicate_of is None:
            signatures[signature] = name
        arms[name] = {
            "modalities": list(keep),
            "modalities_with_columns": [m for m in keep if g[m]],
            "modalities_that_are_empty": [m for m in keep if not g[m]],
            "column_count": len(cols),
            "uses_rule_validation": rule_validation,
            "degenerate": duplicate_of is not None,
            "identical_to": duplicate_of,
            "why_degenerate": (
                "this arm requests %s, which contributes 0 columns, so it uses exactly the "
                "same features as %s"
                % (", ".join(m for m in keep if not g[m]) or "nothing extra", duplicate_of)
                if duplicate_of else None),
        }
    degenerate = [k for k, v in arms.items() if v["degenerate"]]
    return {
        "modalities_version": MODALITIES_VERSION,
        "ablation_method": "MASK_NOT_SLICE",
        "ablation_method_note": (
            "An arm masks the columns it excludes; it does not narrow the input layer. So "
            "every arm has the SAME parameter count, and a reader expecting an ablation to "
            "shrink the model should know that. The choice keeps one architecture and one "
            "checkpoint format across arms, which makes arms comparable without retraining "
            "a differently-shaped network - but it means an excluded modality is present-and-"
            "masked rather than absent, and a model could in principle learn from the mask "
            "pattern itself. Slicing instead would need one architecture per arm."),
        "arms": arms,
        "arm_count": len(arms),
        "degenerate_arms": degenerate,
        "distinguishable_arm_count": len(arms) - len(degenerate),
        "why_arms_are_degenerate": (
            "The racket modality contributes 0 columns (see racket_absent_reason), so every "
            "arm that adds only racket is identical to the arm before it. %d of %d arms are "
            "therefore not independently measurable."
            % (len(degenerate), len(arms)) if degenerate else None),
        "racket_absent_reason": RACKET_ABSENT_REASON,
    }
