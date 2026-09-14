# Shot annotation protocol

Version `annotation_protocol/1` - unit: **one physical shot event plus a human label**

## Taxonomy

- `CLEAR`
- `DROP`
- `SMASH`
- `DRIVE`
- `LIFT`
- `NET_SHOT`
- `SERVE`
- `AMBIGUOUS`
- `UNAVAILABLE`

This taxonomy is FROZEN with the protocol version. Changing it after seeing model
predictions would let the label set be fitted to the classifier.

## Directory names are not labels

An existing dataset in this repository files clips under names such as `Forehand_Smash` and
`Backhand_Clear`. Those record what somebody filed a clip under - a whole-clip category,
possibly assigned for retrieval rather than analysis. They are **not** reviewed labels for a
specific contact event, and the audit of that dataset established defects that make them
unusable as-is:

1. **Granularity** - a clip label is not an event label, and a clip may contain several
   contacts.
2. **Side** - `Forehand`/`Backhand` asserts a physical handedness relation this pipeline has
   separately established it cannot determine; roughly 13% of the pose corpus is
   side-mirrored and pose confidence does not separate the two.
3. **Session** - the whole set resolves to one source, so it cannot supply a session-disjoint
   split.

A directory name may be used as a hint to a reviewer only AFTER that reviewer has labelled
the event blind, and never as the label itself.

## Eligibility

A shot label is only meaningful where a contact has already been annotated `CONTACT` under
the contact protocol. Do not label a shot for an event whose contact status is `AMBIGUOUS`,
`NO_CONTACT` or `UNAVAILABLE`.

## Ambiguity

Mark `AMBIGUOUS` where two categories are genuinely defensible - a flat clear and a drive
differ by intent as much as by trajectory. Mark `UNAVAILABLE` where the shuttle's flight
after contact is not visible.

## Minimum support

A class with fewer than the authority's `minimum_support_per_class` annotated examples is
reported `NOT_MEASURED`, never scored. A per-class F1 computed from two examples invites
being quoted.

## Blind annotation

Annotators MUST NOT see model output before labelling. Not the candidate list, not a
detection overlay, not a confidence, not a rendered video with boxes on it. A reviewer who
has seen a prediction is measuring their agreement with it, and the resulting label cannot
test the thing that produced it.

## Confidence and abstention

Abstaining is a valid, expected outcome. `AMBIGUOUS` means the footage genuinely does not
settle the question; `UNAVAILABLE` means the evidence needed is absent (occluded, off-frame,
cut). Neither is a failure to do the job, and forcing a decision to avoid them is the single
most damaging thing a reviewer can do here.

## Adjudication

Where two independent reviewers disagree, a third adjudicator decides, records a reason and
cites the protocol clause relied on. **The two original labels are never overwritten.**

## Tolerances

Every matching tolerance in this protocol is set by the annotation authority BEFORE
evaluation and is recorded in `EVALUATION_POLICY.json`. A tolerance derived from how the
model performs is not a tolerance, it is a result.
