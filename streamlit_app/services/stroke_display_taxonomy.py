"""
The display taxonomy: the nine stroke names the product asks for, against the twelve the
trained classifier actually emits.

WHY THIS MODULE EXISTS AT ALL
    The product brief names exactly nine stroke classes:

        Smash, Drop, Clear, Drive, Lift, Net Shot, High Serve, Flick Serve, Low Serve

    The trained checkpoint (`outputs/stroke_models/BFMD_offline_tcn.pt`) emits twelve:

        block, clear, drive, drop, flick_serve, lift, net_kill, net_shot, press,
        push, serve, smash

    Seven of the nine map one-to-one. TWO DO NOT EXIST:

        HIGH SERVE and LOW SERVE are not separable by this model.

    BFMD annotates a single undifferentiated `serve` (833 instances) plus `flick_serve`
    (85). There is no high/low distinction anywhere in the corpus, so the classifier was
    never shown the difference and cannot express it. Four further source labels - block,
    net_kill, press, push - are real, trained classes that fall OUTSIDE the nine.

WHAT THIS MODULE REFUSES TO DO
    It will not split `serve` into High Serve and Low Serve on a heuristic. Shuttle height
    or trajectory angle at the serve contact would produce a confident label for a
    distinction the model was never trained on and the corpus never recorded, and it would
    be indistinguishable on screen from a real prediction. `serve` is displayed as
    "Serve (undifferentiated)" and the two unavailable names are shown with the reason.

    It will not hide the four out-of-brief classes either. A `block` that the model
    predicted is a prediction that happened; dropping it from the display would make the
    counts on screen disagree with the counts in the export.

    It maps names only. No probability is redistributed, merged or renormalised.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

SERVICE_VERSION = "stroke_display_taxonomy/1"

# ---------------------------------------------------------------- the requested nine
# In the order the brief lists them, because a reader comparing the screen to the brief
# should not have to search.
REQUESTED_ORDER: Tuple[str, ...] = (
    "Smash", "Drop", "Clear", "Drive", "Lift", "Net Shot",
    "High Serve", "Flick Serve", "Low Serve",
)

# Availability states for a display name. Three, not two: "the model can say this",
# "the model cannot say this", and "the model can say this but it is not one of the nine".
EMITTABLE = "EMITTABLE"
NOT_SEPARABLE = "NOT_SEPARABLE_BY_THIS_MODEL"
OUTSIDE_REQUESTED_SET = "OUTSIDE_REQUESTED_SET"
DISPLAY_STATES = (EMITTABLE, NOT_SEPARABLE, OUTSIDE_REQUESTED_SET)

UNKNOWN_DISPLAY = "Unknown"

# ------------------------------------------------------- the classification contract
TAXONOMY_VERSION = "stroke_display_taxonomy/1:requested_nine"

# Why a label is or is not shown. FIVE inference statuses used to collapse into the one
# word "Unknown", so a contact the classifier ranked at 0.43 and a contact it could not
# associate with a hitter at all - no ranking, no window, nothing - read identically on
# screen. They are different failures with different fixes, and only one of them has
# anything to do with the threshold.
R_ACCEPTED = "ACCEPTED"
R_BELOW_THRESHOLD = "BELOW_CONFIDENCE_THRESHOLD"
R_UNSUPPORTED_CLASS = "UNSUPPORTED_CLASS"
R_UNKNOWN = "UNKNOWN"
REASONS = (R_ACCEPTED, R_BELOW_THRESHOLD, R_UNSUPPORTED_CLASS, R_UNKNOWN)

# inference status -> (reason, sentence for the reader). The sentence says what happened,
# not what to do about it.
STATUS_REASON: Dict[str, Tuple[str, str]] = {
    "CLASSIFIED": (R_ACCEPTED, "The classifier's top class was at or above its threshold."),
    "UNKNOWN_LOW_CONFIDENCE": (
        R_BELOW_THRESHOLD,
        "The classifier ranked a class first but below its confidence threshold, so the "
        "label was withheld."),
    "NO_HITTER_ASSOCIATION": (
        R_UNKNOWN,
        "No player could be associated with this contact, so no pose window was built "
        "and the classifier was never run. This is not a confidence problem."),
    "WINDOW_UNAVAILABLE": (
        R_UNKNOWN,
        "The 31-frame window around this contact could not be assembled, so the "
        "classifier was never run. This is not a confidence problem."),
    "NO_POSE_EVIDENCE": (
        R_UNKNOWN,
        "No pose row exists inside the window for this contact, so the classifier was "
        "never run. This is not a confidence problem."),
}

# Short label for a table cell. The long sentence goes in the detail panel.
REASON_SHORT: Dict[str, str] = {
    R_ACCEPTED: "Accepted",
    R_BELOW_THRESHOLD: "Below threshold",
    R_UNSUPPORTED_CLASS: "Outside taxonomy",
    R_UNKNOWN: "Not classified",
}

# source label -> display name. One entry per class the checkpoint can emit.
SOURCE_TO_DISPLAY: Dict[str, str] = {
    "smash": "Smash",
    "drop": "Drop",
    "clear": "Clear",
    "drive": "Drive",
    "lift": "Lift",
    "net_shot": "Net Shot",
    "flick_serve": "Flick Serve",
    # DELIBERATELY NOT "High Serve" or "Low Serve". The corpus does not distinguish them.
    "serve": "Serve (undifferentiated)",
    # Trained classes outside the requested nine. Shown, not hidden.
    "block": "Block",
    "net_kill": "Net Kill",
    "press": "Press",
    "push": "Push",
}

# display name -> the state it is in, plus why when it is not simply available.
_WHY_NOT_SEPARABLE = (
    "BFMD annotates one undifferentiated `serve` (833 instances) with no high/low "
    "distinction anywhere in the corpus, so the classifier was never shown this "
    "difference and cannot express it. A serve is reported as "
    "\u201cServe (undifferentiated)\u201d rather than guessed into one of these two."
)
_WHY_OUTSIDE = (
    "A real trained class that the product brief's nine-name list does not include. It is "
    "shown because the model can predict it, and hiding it would make the counts on "
    "screen disagree with the counts in the export."
)


def display_for(source_label: Optional[str]) -> str:
    """
    The display name for a source label. An absent or unmapped label is `Unknown`.

    Unknown is a real answer, not an error: the classifier declines below its confidence
    threshold and the record carries no label at all. It is never replaced with a guess.
    """
    if not source_label:
        return UNKNOWN_DISPLAY
    return SOURCE_TO_DISPLAY.get(str(source_label), str(source_label))


def is_requested(source_label: Optional[str]) -> bool:
    """True when this source label is one of the product's nine approved names."""
    if not source_label:
        return False
    return display_for(source_label) in REQUESTED_ORDER


def classification(row: Dict[str, Any], threshold: Optional[float],
                   checkpoint: Optional[str]) -> Dict[str, Any]:
    """
    The classification contract for one stroke row.

    Carries `accepted` and `reason` separately from the label, so a consumer never has to
    infer why a label is absent by testing whether the string happens to read "Unknown".
    The ranked class is reported even when it was withheld: the classifier keeps the
    ranking, and hiding it would make a declined contact indistinguishable from one the
    model never saw.

    `accepted` describes the CLASSIFIER's decision at its own threshold. A class outside
    the approved nine is still accepted - `block` is a real trained class the model really
    predicted - and is flagged through `in_approved_taxonomy` rather than by being
    suppressed or renamed.
    """
    status = str(row.get("status") or "")
    reason, detail = STATUS_REASON.get(
        status, (R_UNKNOWN, "The classifier returned no label for this contact."))
    top = list(row.get("top_k") or [])
    ranked = (top[0].get("stroke_label") if top else None)
    label = row.get("stroke_label")
    return {
        "predicted_label": display_for(label) if label else UNKNOWN_DISPLAY,
        "confidence": row.get("confidence"),
        "accepted": status == "CLASSIFIED",
        "reason": reason,
        "reason_detail": detail,
        "reason_short": REASON_SHORT.get(reason, reason),
        "status": status,
        # What the model ranked first, shown even when the label was withheld. It is NOT
        # a label and must never be displayed as one.
        "ranked_label": display_for(ranked) if ranked else None,
        "ranked_source_label": ranked,
        "in_approved_taxonomy": is_requested(label),
        "threshold": threshold,
        "checkpoint": checkpoint,
        "taxonomy_version": TAXONOMY_VERSION,
    }


def source_for(display_name: str) -> Optional[str]:
    """Reverse lookup, for a filter control that offers display names."""
    for source, shown in SOURCE_TO_DISPLAY.items():
        if shown == display_name:
            return source
    return None


def rows(model_labels: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """
    Every display row: the requested nine first, then the trained extras.

    `model_labels` is the checkpoint's own label list when one is loaded. Passing it lets
    the table state what THIS checkpoint can emit rather than what this module believes;
    with it absent the module's mapping is used and the row says so.
    """
    known = set(model_labels) if model_labels else set(SOURCE_TO_DISPLAY)
    out: List[Dict[str, Any]] = []

    for shown in REQUESTED_ORDER:
        source = source_for(shown)
        if source is not None and source in known:
            out.append({"display": shown, "source_label": source,
                        "state": EMITTABLE, "in_requested_nine": True, "why": None})
        else:
            out.append({"display": shown, "source_label": None,
                        "state": NOT_SEPARABLE, "in_requested_nine": True,
                        "why": _WHY_NOT_SEPARABLE})

    # the trained classes the nine-name list does not cover, in the checkpoint's order
    for source in sorted(known):
        shown = SOURCE_TO_DISPLAY.get(source, source)
        if shown in REQUESTED_ORDER:
            continue
        out.append({"display": shown, "source_label": source,
                    "state": OUTSIDE_REQUESTED_SET, "in_requested_nine": False,
                    "why": _WHY_OUTSIDE})
    return out


TAXONOMY_MATCH = "TAXONOMY_MATCH"
TAXONOMY_MISMATCH = "CHECKPOINT_TAXONOMY_MISMATCH"


def _mismatch_detail(missing: List[Dict[str, Any]],
                     extra: List[Dict[str, Any]]) -> Optional[str]:
    """
    The mismatch stated in both directions, with the remedy that is NOT available.

    Named explicitly because the obvious-looking fix is the wrong one: `block` is not a
    mislabelled `drive`, it is a class with its own training support that the approved
    list does not contain. Mapping it onto an approved name would put a label on screen
    that the model never predicted.
    """
    if not missing and not extra:
        return None
    parts = []
    if missing:
        parts.append(
            "%s cannot be produced by this checkpoint at all"
            % " and ".join(r["display"] for r in missing))
    if extra:
        parts.append(
            "%s %s trained classes that the approved list does not contain"
            % (", ".join(r["display"] for r in extra),
               "is a" if len(extra) == 1 else "are"))
    return ("%s. These are not renaming errors: each extra class has its own training "
            "support, so mapping one onto an approved name would display a label the "
            "model never predicted. Resolving this needs a checkpoint trained on the "
            "approved taxonomy, not a mapping."
            % "; ".join(parts))


def coverage(model_labels: Optional[List[str]] = None) -> Dict[str, Any]:
    """
    How much of the requested nine this checkpoint can actually express.

    Reported as counts rather than a single percentage, because "78% of the taxonomy" is
    not a useful sentence when the missing 22% is a specific, nameable pair.
    """
    table = rows(model_labels)
    requested = [r for r in table if r["in_requested_nine"]]
    emittable = [r for r in requested if r["state"] == EMITTABLE]
    missing = [r for r in requested if r["state"] != EMITTABLE]
    extra = [r for r in table if not r["in_requested_nine"]]
    return {
        "requested_total": len(requested),
        "requested_emittable": len(emittable),
        "requested_missing": [r["display"] for r in missing],
        "outside_requested_set": [r["display"] for r in extra],
        "model_class_count": len(set(model_labels)) if model_labels
        else len(SOURCE_TO_DISPLAY),
        # A NAMED verdict, not something a reader has to infer from two list lengths.
        # The checkpoint's vocabulary is not the approved vocabulary in either direction:
        # it cannot say two of the nine, and it can say five things that are not among
        # them. Neither half is fixable by renaming, and renaming is forbidden.
        "verdict": (TAXONOMY_MATCH if not missing and not extra
                    else TAXONOMY_MISMATCH),
        "mismatch_detail": _mismatch_detail(missing, extra),
        "headline": (
            "%d of the %d requested stroke names are emittable by this checkpoint. "
            "%s cannot be produced: %s"
            % (len(emittable), len(requested),
               " and ".join(r["display"] for r in missing) or "None",
               _WHY_NOT_SEPARABLE)) if missing else
        "All %d requested stroke names are emittable by this checkpoint."
        % len(requested),
        "service_version": SERVICE_VERSION,
    }


def display_order(model_labels: Optional[List[str]] = None) -> List[str]:
    """Display names in table order: the requested nine, then the trained extras."""
    return [r["display"] for r in rows(model_labels)]


def emittable_display_names(model_labels: Optional[List[str]] = None) -> List[str]:
    """Only the names a prediction can actually carry. Used to build filter controls."""
    return [r["display"] for r in rows(model_labels) if r["state"] != NOT_SEPARABLE]
