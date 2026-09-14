# Attribution annotation protocol

Version `annotation_protocol/1` - unit: **one physical event plus the responsible player**

## Vocabulary

- `PLAYER_A`
- `PLAYER_B`
- `AMBIGUOUS`
- `UNAVAILABLE`

## Player identity

`PLAYER_A` and `PLAYER_B` are assigned by **court position at the start of the clip**:
`PLAYER_A` is the player in the near half as framed at the first annotated event.

**Tracker ids are never ground truth.** A tracker id is a model output; using it as the
identity a reviewer assigns would make attribution self-referential. Mapping annotation
identity to model identity happens later, through a separately documented identity-matching
procedure, and is never performed by a model.

## Doubles

Where four players are present, `PLAYER_A` and `PLAYER_B` are insufficient and the event is
marked `UNAVAILABLE` until the authority extends the vocabulary. Do not silently reuse a
two-player vocabulary for a four-player situation.

## Racket presence

Record `racket_present` separately from the attribution. A visible contact whose racket is
occluded is still attributable if the player is identifiable; the two facts do not collapse.

## Ambiguity

Mark `AMBIGUOUS` when two players are close enough that responsibility cannot be assigned,
when the contact is off-frame, or when occlusion makes identity uncertain. **Never assign a
player because a downstream consumer needs one.**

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
