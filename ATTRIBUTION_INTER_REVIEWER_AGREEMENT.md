# ATTRIBUTION INTER-REVIEWER AGREEMENT

**INTER_REVIEWER_AGREEMENT: NOT_MEASURED**

Independent human reviewers: **0**  ·  labels on file: **0**  ·  MODEL_ASSISTED labels excluded from agreement: **0**

## Unit of analysis

agreement is computed once per event. Packets and frames from one incident are one opinion, not several.

## Structural reason

0 independent human reviewer(s) submitted labels. Agreement between fewer than two independent reviewers is not a quantity, and a second pass by one reviewer is self-consistency under another name.

No figure is reported and none is inferred. The workflow refuses promotion evaluation on this basis alone, independently of how good the footage is.

## What is already in place for when two reviewers exist

Event-level agreement per label dimension, the full confusion matrix, per-class Jaccard, the ambiguous/unavailable rate, and a chance-corrected statistic **only where it is valid** — `_agreement_block` withholds kappa when expected agreement by chance exceeds 0.9, because kappa is unstable at that prevalence and quoting it would misrepresent the evidence.

## Reviewer types

| type | labels |
|---|---|

Only `INDEPENDENT_HUMAN` counts toward agreement. `MODEL_ASSISTED` labels are kept — they are useful for corpus construction and error analysis — and are never silently promoted into independent human evidence.
