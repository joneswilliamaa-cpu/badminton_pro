# CONTACT_FROZEN_EVALUATION

STEPS 7-8 of CONTACT_EVENT_PROMOTION_POLICY_COMPLETION.
Machine-readable artefacts: `CONTACT_FROZEN_EVALUATION.json`, `CONTACT_FROZEN_ACCESS_LOG.json`.

## State

```
FROZEN_EVALUATION      : REFUSED_NOT_OPENED
evaluation id          : 983c783119e70da8
evaluator version      : contact_frozen_evaluator/1
evaluation unit        : PHYSICAL_EVENT_GROUP
access count before    : 0
access count after     : 0
budget unspent         : True
frozen integrity       : FAILED
locked matching tolerance (frames) : None
```

The frozen test was **not opened**. Its single-look budget is intact, so a future evaluation
with real labels and a locked policy is still a genuine first look.

## Failed integrity checks

- a decision lock exists
- the policy state is LOCKED
- policy completeness passes
- no required dimension has a null threshold
- the frozen split is free of selection history
- settled ground-truth labels exist to evaluate against

## Required metrics

```
PRECISION           : NOT_MEASURED
RECALL              : NOT_MEASURED
F1                  : NOT_MEASURED
DECISION_COVERAGE   : NOT_MEASURED
AMBIGUITY_RATE      : NOT_MEASURED
TIMING_ACCURACY     : NOT_MEASURED
CLIP_GENERALIZATION : NOT_MEASURED
GENERALIZATION_STATUS : NOT_MEASURED
SAMPLE_ADEQUACY     : NOT_MEASURED
FROZEN_INTEGRITY    : FAILED
TP / FP / FN        : NOT_MEASURED / NOT_MEASURED / NOT_MEASURED
```

Every value is `NOT_MEASURED`. None of them is zero. A precision of 0.0 against an empty ground
truth would claim that every prediction was wrong when no prediction was checked.

## The access log is append-only and shared

There is **one** frozen test, so there is one budget. Two logs exist on disk for historical
reasons, and the effective count is the **maximum** of both: if either records an access the
budget is spent. A disagreement between them is an integrity failure, not something to average.

```
{
 "CONTACT_FROZEN_ACCESS_LOG.json": 0,
 "outputs/contact_ground_truth/frozen_evaluation_access_log.json": 0
}
opened      : 0
history     : 0 entry(ies)
refusals    : 5 entry(ies)
append only : True
```

A refusal is recorded as permanently as an access would be. An unrecorded refusal is
indistinguishable from a step nobody ran.

## Why this is a refusal and not a failure

The integrity audit ran **before** the frozen data was touched, which is the entire point of
its position in the pipeline: a refusal costs nothing. FROZEN_EVALUATION = REFUSED_NOT_OPENED. The access budget remains unspent, so a future first look is still a first look.

## One-time enforcement

`open_frozen_evaluation_once` raises `FrozenAccessViolation` when the effective access count is
already at least 1. There is no parameter that permits a second look, and there is no CLI flag
that reaches one. The function's signature is the enforcement.
