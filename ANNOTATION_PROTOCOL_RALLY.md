# Rally annotation protocol

Version `annotation_protocol/1` - unit: **one human-annotated rally interval**

## Vocabulary

- `RALLY`
- `AMBIGUOUS`
- `UNAVAILABLE`

## Start

A rally starts at the frame of the **serve contact**. Not the server's preparation, not the
umpire's call, not the first shuttle motion.

## End

A rally ends at the earliest of:

- the shuttle touching the floor,
- the shuttle striking the net and failing to cross,
- a player catching or stopping the shuttle,
- an audible or visible umpire stoppage.

## Service, pauses and dead time

Between-rally periods are NOT rallies and are not annotated as intervals. Time spent
retrieving the shuttle, towelling or challenging is dead time.

## Replays and camera cuts

Replay footage is marked `UNAVAILABLE` and never annotated as a rally: it is the same rally
shown again, and annotating both would double-count one physical event. A rally interrupted
by a camera cut is annotated as one interval if the same rally demonstrably resumes; if that
cannot be established, mark `AMBIGUOUS`.

## Shuttle disappearance

The shuttle leaving frame or becoming invisible does NOT end a rally. Rallies end for the
reasons listed above and no others. Shuttle recall in this pipeline plateaus near 0.68, so a
rule that ended a rally on a missing detection would end roughly a third of them mid-flight.

## Tolerance

`rally_boundary_tolerance_frames` and `minimum_iou` - declared by the annotation authority,
absent today. Note the asymmetry: a start boundary is a discrete contact and is comparatively
easy to place; an end boundary can be genuinely gradual.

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
