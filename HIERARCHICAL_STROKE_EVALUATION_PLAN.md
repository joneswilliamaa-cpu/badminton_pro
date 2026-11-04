# Hierarchical stroke — evaluation plan

**Not executed. No model exists to evaluate.**

## Four evaluations, reported separately

**A. Stroke family** — accuracy, precision, recall, macro F1, confusion matrix, support.
Report the SERVE recall specifically: a family miss sends the event down the wrong branch
and no downstream model can recover it.

**B. Serve subtype** — per-class precision/recall/F1 for High, Flick, Low; confusion
matrix; uncertain rate. High↔Low confusion is the metric that matters, since it is the
distinction the whole annotation effort exists to create.

**C. Non-serve stroke** — per-class metrics for all six; the known confusion pairs to watch
are smash↔drop, clear↔lift, drive↔net shot.

**D. End-to-end canonical 9-class** — the only number that describes what a user sees.

## Error propagation between stages

Report separately from stage accuracy:

- events misrouted by the family stage, and what the subtype stage then said
- how much of end-to-end error is family error versus subtype error
- the ceiling the family classifier imposes on the 9-class result

A hierarchy can look good stage-by-stage and poor end-to-end. That gap is a finding, not an
inconvenience.

## Confidence and uncertainty

Report the confidence distribution and uncertain rate per stage. The uncertainty threshold
is `PROJECT_POLICY_REQUIRED` and **must never be tuned on the test set**.

## Unseen-match validation

At least one match excluded from train, validation **and** test. Evaluate all four levels
and report failures separately. Unseen-match results must not inform training or threshold
selection.

Given player overlap, an unseen *match* is not an unseen *player*. Say so.

## Runtime benchmark

On RTX 3060 12GB / i7-13700K / 64GB: preprocessing, detection, tracking, pose, feature
extraction, family, serve, non-serve, and total latency; FPS; VRAM; RAM; model sizes.

**Do not claim real-time performance without measured evidence.** The current pipeline runs
at 0.078× real time, so any such claim would need to explain what changed.
