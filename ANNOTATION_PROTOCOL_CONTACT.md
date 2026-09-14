# Contact annotation protocol

Version `annotation_protocol/1` - unit: **one physical shuttle-racket contact incident**

## The unit

ONE physical contact is ONE event, however many frames show it. A contact spanning ten
frames is not ten contacts, and a model emitting ten detections for it has found one event.

## Vocabulary

- `CONTACT`
- `NO_CONTACT`
- `AMBIGUOUS`
- `UNAVAILABLE`

## Inclusion

- Racket makes contact with the shuttle, by either player, anywhere on court.
- Includes mishits, frame shots and contacts that do not clear the net.

## Exclusion

- Shuttle striking the body, net, floor or post.
- A racket swing that misses. This is `NO_CONTACT`, not an exclusion.
- Warm-up and between-rally knock-ups, marked `UNAVAILABLE` for rally context.

## Boundaries

- `start_frame`: first frame in which racket and shuttle are visibly converging.
- `peak_frame`: the frame of apparent contact. This is the frame matching uses.
- `end_frame`: last frame before the shuttle's new trajectory is established.

## Ambiguity

Mark `AMBIGUOUS` when the contact frame cannot be resolved within the declared tolerance,
when motion blur hides the moment, or when two rackets are close enough that which one
touched the shuttle is unclear.

## Occlusion

If a player or the net hides the contact moment, mark `UNAVAILABLE`. Do not infer the
contact from the shuttle's subsequent trajectory: that inference is exactly what the
trajectory-based detector does, and using it here would make the label a prediction.

## Tolerance

`contact_boundary_tolerance_frames` - declared by the annotation authority, absent today.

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
