"""
Phases 3 and 4 - SERVE and DEFENCE taxonomy.

WHAT A DRAFT IS AND IS NOT
    The class definitions below are a DRAFT for a badminton reviewer to accept, amend or
    reject. Drafting them is engineering work; approving them is not, and every record
    here carries `reviewer_approval: null` and `approved: false` until a registered
    reviewer decides otherwise.

    `validate()` refuses a partially approved taxonomy as firmly as an unapproved one. A
    taxonomy where three classes of five are approved does not classify anything: the two
    undecided classes are exactly where the disagreement lives, so training on the other
    three silently relabels every stroke that belonged to them.

WHY THE DEFENCE AXIS MUST BE CHOSEN AND NOT MERGED
    "Defensive lift" and "defensive block" are the same stroke on the SITUATION axis and
    different strokes on the STROKE_SHAPE axis. A taxonomy that mixes axes produces
    classes that are not mutually exclusive, and a classifier trained on it is being
    asked to predict two different questions with one output.
"""
from __future__ import annotations

from typing import Any, Dict, List, Sequence

SERVE_TAXONOMY_VERSION = "serve_taxonomy/1"
DEFENCE_TAXONOMY_VERSION = "defence_taxonomy/1"
DEFENCE_MAPPING_VERSION = "defence_label_mapping/1"

DEFENCE_AXES = ("STROKE_SITUATION", "STROKE_SHAPE", "RESPONSE_TO_ATTACK",
                "SHUTTLE_TRAJECTORY", "TACTICAL_INTENTION")

CLASS_FIELDS = ("class_name", "class_id", "definition", "inclusion_criteria",
                "exclusion_criteria", "evidence", "examples", "confusing_classes",
                "annotation_rules", "reviewer_approval")


def _serve_classes() -> List[Dict[str, Any]]:
    return [
        {"class_name": "SERVE_HIGH", "class_id": "SRV-01",
         "definition": "A serve struck upward so the shuttle travels high and deep, "
                       "landing near the receiver's rear service line.",
         "inclusion_criteria": ["contact below the server's waist",
                                "shuttle apex above the receiver's reach",
                                "intended landing in the rear third of the service court"],
         "exclusion_criteria": ["any flat trajectory that stays below the receiver's "
                                "reach (see SERVE_LOW / SERVE_DRIVE)",
                                "a rally stroke played from the rear court, which is a "
                                "clear and not a serve"],
         "evidence": "temporal: first contact of the rally; geometric: contact height "
                     "below waist and shuttle apex above receiver reach",
         "examples": ["singles first serve to the rear court"],
         "confusing_classes": ["SERVE_FLICK - same start, lower apex and faster arrival"],
         "annotation_rules": "Label from the contact frame, not from where the shuttle "
                             "lands. A high serve that lands short is still a high serve.",
         "reviewer_approval": None},
        {"class_name": "SERVE_LOW", "class_id": "SRV-02",
         "definition": "A serve struck so the shuttle crosses the net at minimum height "
                       "and falls just beyond the front service line.",
         "inclusion_criteria": ["contact below the waist",
                                "shuttle crosses the net within roughly a racket length "
                                "of the tape",
                                "intended landing in the front third of the service court"],
         "exclusion_criteria": ["a net shot played during a rally",
                                "a serve whose apex exceeds the receiver's reach"],
         "evidence": "temporal: first contact of the rally; geometric: low net "
                     "clearance and shallow landing area",
         "examples": ["doubles low serve to the T"],
         "confusing_classes": ["SERVE_DRIVE - flat but travelling fast and deep"],
         "annotation_rules": "A low serve that is pushed long remains a low serve if the "
                             "contact and trajectory match; record the discrepancy in "
                             "the notes field.",
         "reviewer_approval": None},
        {"class_name": "SERVE_FLICK", "class_id": "SRV-03",
         "definition": "A serve begun with the motion of a low serve and finished with a "
                       "wrist extension that sends the shuttle over the receiver.",
         "inclusion_criteria": ["contact below the waist",
                                "late wrist acceleration at contact",
                                "shuttle passes above the receiver's reach but well "
                                "below a high serve's apex"],
         "exclusion_criteria": ["SERVE_HIGH, whose apex is far higher and slower",
                                "a mis-hit low serve that happens to travel long"],
         "evidence": "motion: a sharp direction and speed change within a few frames of "
                     "contact, with a low pre-contact speed",
         "examples": ["doubles flick to the rear court against a crowding receiver"],
         "confusing_classes": ["SERVE_HIGH", "SERVE_LOW"],
         "annotation_rules": "The distinguishing evidence is the late acceleration, not "
                             "the landing point. If the pre-contact motion is not "
                             "measurable, mark NEEDS_REVIEW rather than guessing.",
         "reviewer_approval": None},
        {"class_name": "SERVE_DRIVE", "class_id": "SRV-04",
         "definition": "A flat, fast serve driven at or past the receiver's body.",
         "inclusion_criteria": ["contact below the waist",
                                "flat trajectory with high post-contact speed",
                                "little or no apex before the receiver's position"],
         "exclusion_criteria": ["SERVE_LOW, which is slow and falls short",
                                "a rally drive, which is not the rally's first contact"],
         "evidence": "motion: high post-contact speed with near-zero curvature",
         "examples": ["attacking drive serve in men's doubles"],
         "confusing_classes": ["SERVE_LOW", "SERVE_FLICK"],
         "annotation_rules": "Requires a measured post-contact speed. Do not infer a "
                             "drive serve from the receiver's reaction.",
         "reviewer_approval": None},
    ]


def _defence_classes() -> List[Dict[str, Any]]:
    """
    Draft classes on the RESPONSE_TO_ATTACK axis, which is the axis this draft
    RECOMMENDS - it is not the axis that has been chosen, because none has.
    """
    return [
        {"class_name": "DEFENCE_LIFT", "class_id": "DEF-01",
         "definition": "A defensive reply to an attacking stroke that sends the shuttle "
                       "high and deep to reset the rally.",
         "inclusion_criteria": ["the previous stroke was an attacking stroke",
                                "the reply travels upward and deep",
                                "contact at or below shoulder height"],
         "exclusion_criteria": ["a lift played from a neutral rally, which is not a "
                                "response to attack",
                                "a clear played from above the shoulder"],
         "evidence": "requires the PRECEDING stroke's class, so this axis cannot be "
                     "annotated from a single stroke in isolation",
         "examples": ["lift from a smash to the rear court"],
         "confusing_classes": ["DEFENCE_BLOCK - same situation, much shorter reply"],
         "annotation_rules": "If the preceding stroke is unknown or unlabelled, mark "
                             "NEEDS_REVIEW. The axis is defined by the situation.",
         "reviewer_approval": None},
        {"class_name": "DEFENCE_BLOCK", "class_id": "DEF-02",
         "definition": "A defensive reply that absorbs an attacking stroke and drops the "
                       "shuttle just over the net.",
         "inclusion_criteria": ["the previous stroke was an attacking stroke",
                                "minimal racket acceleration at contact",
                                "the reply lands in the forecourt"],
         "exclusion_criteria": ["a net shot played from a neutral rally",
                                "a drive, which travels flat and fast"],
         "evidence": "motion: low post-contact speed relative to pre-contact shuttle "
                     "speed",
         "examples": ["block from a smash to the forecourt"],
         "confusing_classes": ["DEFENCE_LIFT", "DEFENCE_DRIVE"],
         "annotation_rules": "As DEFENCE_LIFT: the preceding stroke decides membership.",
         "reviewer_approval": None},
        {"class_name": "DEFENCE_DRIVE", "class_id": "DEF-03",
         "definition": "A flat counter-attacking reply to an attacking stroke.",
         "inclusion_criteria": ["the previous stroke was an attacking stroke",
                                "the reply is flat and fast",
                                "contact at or below shoulder height"],
         "exclusion_criteria": ["a neutral-rally drive",
                                "a block, which is slow and short"],
         "evidence": "motion: high post-contact speed, low curvature, attacking "
                     "predecessor",
         "examples": ["flat counter from a half-smash"],
         "confusing_classes": ["DEFENCE_BLOCK"],
         "annotation_rules": "As above; the predecessor decides the axis membership.",
         "reviewer_approval": None},
    ]


def scaffold_serve() -> Dict[str, Any]:
    return {
        "taxonomy_version": SERVE_TAXONOMY_VERSION,
        "status": "PROPOSED",
        "approved": False,
        "reviewer_id": None,
        "review_timestamp": None,
        "classes": _serve_classes(),
        "class_count": len(_serve_classes()),
        "approved_class_count": 0,
        "why_not_approved": ("No badminton domain reviewer is registered, so no class "
                            "here has been accepted, amended or rejected. These are "
                            "engineering drafts for a reviewer to work from."),
    }


def scaffold_defence() -> Dict[str, Any]:
    return {
        "taxonomy_version": DEFENCE_TAXONOMY_VERSION,
        "status": "PROPOSED",
        "approved": False,
        "reviewer_id": None,
        "review_timestamp": None,
        "axis_options": list(DEFENCE_AXES),
        "axis_selected": None,
        "axis_recommended_by_draft": "RESPONSE_TO_ATTACK",
        "axis_recommendation_rationale": (
            "The two BFMD/ShuttleSet labels that force this decision - 防守回挑 and "
            "防守回抽 - both begin with 防守 (defence), which names a SITUATION rather "
            "than a stroke shape. Their second halves (回挑 lift-return, 回抽 drive-return) "
            "name the shape. So the source vocabulary is already situation-first, and "
            "RESPONSE_TO_ATTACK is the axis that preserves the source distinction "
            "instead of overriding it. This is a recommendation, not a decision."),
        "axis_hierarchy_note": (
            "If a reviewer chooses to combine axes, the hierarchy must be explicit: "
            "which axis is primary, and how a stroke that is defensive by situation but "
            "attacking by shape is resolved. Unstated, the classes stop being mutually "
            "exclusive."),
        "classes": _defence_classes(),
        "class_count": len(_defence_classes()),
        "approved_class_count": 0,
        "single_stroke_limitation": (
            "Every class on this axis needs the PRECEDING stroke's class. The 19-feature "
            "vector describes one stroke in isolation, so a classifier using it alone "
            "cannot decide this axis. A reviewer choosing RESPONSE_TO_ATTACK is also "
            "choosing to require sequence features that do not yet exist."),
        "why_not_approved": "No axis has been selected by a registered reviewer.",
    }


def scaffold_defence_mapping(observed_counts: Dict[str, int]) -> Dict[str, Any]:
    """
    The 防守回挑 / 防守回抽 mapping record. Original labels are preserved verbatim.

    `proposed_english_gloss` is a translation aid for the reviewer and is NOT a mapping
    into a project class. The `approved_project_class` field is the mapping, and it is
    null.
    """
    entries = []
    for source, gloss, note in (
        ("防守回挑", "defensive lift return",
         "回挑 is a lifted return; the 防守 prefix states it answers an attack"),
        ("防守回抽", "defensive drive return",
         "回抽 is a driven return; the same 防守 prefix applies"),
    ):
        entries.append({
            "source_label": source,
            "source_label_preserved_verbatim": True,
            "occurrences_in_external_corpus": observed_counts.get(source, 0),
            "proposed_english_gloss": gloss,
            "gloss_is_not_a_mapping": ("A gloss translates the words. A mapping asserts "
                                       "that this source label and a project class pick "
                                       "out the same strokes, which is a domain claim."),
            "linguistic_note": note,
            "proposed_project_class": None,
            "approved_project_class": None,
            "reviewer_decision": None,
            "reviewer_id": None,
            "mapping_status": "NOT_AUTHORISED",
        })
    return {
        "mapping_version": DEFENCE_MAPPING_VERSION,
        "approved": False,
        "entries": entries,
        "rule": ("No source label is mapped automatically. The original label is never "
                 "overwritten; an approved mapping is recorded beside it."),
    }


def validate(serve: Dict[str, Any], defence: Dict[str, Any],
             mapping: Dict[str, Any]) -> Dict[str, Any]:
    """
    Whether the taxonomy may be used for training. Partial approval is a refusal.
    """
    problems: List[str] = []

    def check_classes(taxonomy, label):
        classes = taxonomy.get("classes") or []
        if not classes:
            problems.append(f"{label}: no classes are defined")
        approved = [c for c in classes if c.get("reviewer_approval") is True]
        if not taxonomy.get("approved"):
            problems.append(f"{label}: taxonomy approved=false")
        if approved and len(approved) != len(classes):
            problems.append(
                f"{label}: PARTIALLY approved - {len(approved)} of {len(classes)} "
                f"classes. The undecided classes are where the disagreement lives, so "
                f"training on the rest silently relabels every stroke that belonged to "
                f"them.")
        if not approved:
            problems.append(f"{label}: 0 of {len(classes)} classes approved")
        for cls in classes:
            missing = [f for f in CLASS_FIELDS if f not in cls]
            if missing:
                problems.append(
                    f"{label}: class {cls.get('class_id')} is missing {missing}")

    check_classes(serve, "SERVE")
    check_classes(defence, "DEFENCE")

    axis = defence.get("axis_selected")
    if axis not in DEFENCE_AXES:
        problems.append(
            f"DEFENCE: axis_selected is {axis!r}, which is not one of {DEFENCE_AXES}. "
            f"An unchosen axis and 'any of them' are the same answer.")

    for entry in mapping.get("entries") or []:
        if entry.get("approved_project_class") is None:
            problems.append(
                f"MAPPING: {entry.get('source_label')} has no approved project class")
    if not mapping.get("approved"):
        problems.append("MAPPING: approved=false")

    return {
        "serve_taxonomy_approved": bool(serve.get("approved")) and not any(
            p.startswith("SERVE") for p in problems),
        "defence_definition_approved": bool(defence.get("approved"))
        and axis in DEFENCE_AXES and not any(
            p.startswith("DEFENCE") for p in problems),
        "defensive_label_mappings_approved": bool(mapping.get("approved"))
        and not any(p.startswith("MAPPING") for p in problems),
        "problems": problems,
        "problem_count": len(problems),
        "usable_for_training": not problems,
    }
