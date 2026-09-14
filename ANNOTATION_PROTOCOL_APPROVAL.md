# Annotation Protocol Approval

```
PROTOCOL VERSION      shot_annotation/1
TAXONOMY VERSION      shot_taxonomy/1
SPECIFICATION         stroke_label_specification/1
APPROVAL STATUS       PENDING
FINALISED             NO
```

**The protocol is PENDING and cannot be finalised.** §11 requires that a
protocol with an unresolved boundary stays pending, and the DEFENCE boundary
is unresolved.

---

## Valid labels

The seven stroke classes, plus the three states a reviewer may use to decline.
The decline states are annotation vocabulary and are never taxonomy labels.

```
SMASH        DEFINITION_PENDING_DOMAIN_APPROVAL
CLEAR        DEFINITION_PENDING_DOMAIN_APPROVAL
DROP         DEFINITION_PENDING_DOMAIN_APPROVAL
DRIVE        DEFINITION_PENDING_DOMAIN_APPROVAL
LIFT         DEFINITION_PENDING_DOMAIN_APPROVAL
NET_SHOT     DEFINITION_PENDING_DOMAIN_APPROVAL
DEFENCE      DEFINITION_PENDING_DOMAIN_APPROVAL
OTHER        annotation state
UNCLEAR      annotation state
NOT_A_SHOT   annotation state
```

## Label boundaries and distinguishing tests

**Not reproduced here as approved wording.** `SHOT_ANNOTATION_PROTOCOL.md` §2
carries a definition and a distinguishing test per label; both are provenance
until a reviewer adopts them. `STROKE_DEFINITION_APPROVAL.json` holds each
string with its source and an empty approval slot.

## AMBIGUOUS and UNOBSERVABLE

Preserved as two states, never merged:

```
AMBIGUOUS      remedy: a domain ruling or a specification clarification
UNOBSERVABLE   remedy: better footage or better evidence
```

Whether an event is AMBIGUOUS or UNOBSERVABLE is a reviewer's judgement about the evidence. No model score decides it.

## Reviewer requirements

```
REPOSITORY_AUTHOR            may not decide
SOFTWARE_DEVELOPER           may not decide
ANNOTATION_REVIEWER          may not decide
BADMINTON_DOMAIN_REVIEWER    may decide
APPROVING_AUTHORITY          may decide
```

Registered reviewers: **0**. Reviewers permitted to decide: **0**.

## Conflict-resolution procedure

Unchanged from `SHOT_ANNOTATION_PROTOCOL.md` §9: a disagreement is resolved by
a third independent person, the adjudicated label is an additional record, and
both original annotations are preserved. No majority is taken.

## Why this protocol is not final

```
- Q1 remains OPEN
- Q2 remains OPEN
- Q3 remains OPEN
- Q4 remains OPEN
- Q5 remains OPEN
- Q6 remains OPEN
- Q7 remains OPEN
- Q8 remains OPEN
- Q9 remains OPEN
- Q10 remains OPEN
- Q11 remains OPEN
- Q12 remains OPEN
- SMASH definition has no approved domain decision
- CLEAR definition has no approved domain decision
- DROP definition has no approved domain decision
- DRIVE definition has no approved domain decision
- LIFT definition has no approved domain decision
- NET_SHOT definition has no approved domain decision
- DEFENCE definition has no approved domain decision
- DEFENCE boundary remains unresolved
- no reviewer with role BADMINTON_DOMAIN_REVIEWER or APPROVING_AUTHORITY is registered
```

**DEFENCE ruling:** NONE. Acceptable rulings: DROP_DEFENCE_ANNOTATE_TRAJECTORY_ONLY, DEFENCE_AS_INDEPENDENT_SECOND_AXIS.

> SMASH describes a trajectory and DEFENCE describes a posture and a tactical situation. Leaving them as siblings and letting reviewers decide case by case manufactures disagreement that looks like reviewer noise and is a specification defect. — SHOT_ANNOTATION_PROTOCOL.md §3

No feature name, model prediction, ShuttleSet mapping, heuristic or language model may supply this ruling.
