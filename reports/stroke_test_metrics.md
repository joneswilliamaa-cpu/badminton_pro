# Stroke test metrics

**Status: NOT_ESTABLISHED.**

No 9-class model was trained, so there are no test metrics. The release gate stopped at its
hard requirement: `high_serve` and `low_serve` have zero instances in every corpus in this
repository.

## What exists

A test split **does** exist and is disjoint by match — see `stroke_split_integrity.json`:

| | |
| --- | --- |
| Split unit | MATCH |
| Test matches | 2 (of 12 usable) |
| Test annotations | 1,782 |
| Test frames | 1,782 |
| Source overlap with train/val | 0 |
| Test set evaluated against | **never** |

The test split has not been opened. That is deliberate and worth stating plainly: it stays
untouched until a trained candidate is frozen, and it is evaluated exactly once.

## What is missing, per class

| Class | Precision | Recall | F1 | Support | Status |
| --- | --- | --- | --- | --- | --- |
| `smash` | — | — | — | — | NOT_ESTABLISHED |
| `drop` | — | — | — | — | NOT_ESTABLISHED |
| `clear` | — | — | — | — | NOT_ESTABLISHED |
| `drive` | — | — | — | — | NOT_ESTABLISHED |
| `lift` | — | — | — | — | NOT_ESTABLISHED |
| `net_shot` | — | — | — | — | NOT_ESTABLISHED |
| `high_serve` | — | — | — | **0 instances exist** | NOT_ESTABLISHED |
| `flick_serve` | — | — | — | — | NOT_ESTABLISHED |
| `low_serve` | — | — | — | **0 instances exist** | NOT_ESTABLISHED |

Macro F1, weighted F1, the confusion matrix and the total sample count are all
NOT_ESTABLISHED for the same reason.

## Why no number is offered here

Seven of the nine classes are trainable today. Training on those and reporting the result as
the production model's test metrics would produce a real, respectable-looking table for a
model that cannot express two of the nine classes it claims. Section 25 requires
NOT_ESTABLISHED rather than an estimate, and this is precisely the case it was written for.
