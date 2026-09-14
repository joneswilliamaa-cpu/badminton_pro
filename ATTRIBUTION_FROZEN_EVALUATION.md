# ATTRIBUTION FROZEN EVALUATION

**FROZEN_EVALUATION: REFUSED**

**Frozen access count: 0. The budget is unspent.**

## Preconditions

| precondition | state |
|---|---|
| split is valid | **FAIL** |
| policy is locked | **FAIL** |
| provenance audit passes | PASS |
| reviewer requirements pass | **FAIL** |
| leakage audit passes | PASS |
| config digest unchanged | **FAIL** |
| checkpoint hashes unchanged | **FAIL** |
| frozen clips free of selection history | PASS |
| frozen access budget unspent | PASS |

5 preconditions failed, so the evaluation was refused. a refused evaluation consumes nothing. The budget is spent only by an evaluation that actually scores the frozen split.

## Dual-log integrity

| field | value |
|---|---|
| `log_a_opened` | 0 |
| `log_b_opened` | 0 |
| `effective_access_count` | 0 |
| `logs_agree` | True |
| `FROZEN_INTEGRITY` | PASS |

effective count is max(log_A, log_B). If one log records a look, the look happened.

The effective count is **max(log_A, log_B)** — never an average and never the minimum. If one log records a look, the look happened, and the cleaner log is the suspicious half. Any disagreement is a `FROZEN_INTEGRITY_FAILURE` in its own right and `access_count()` raises rather than returning a number it cannot trust.

## There is no retry path

`open_once` raises on a second call. There is no flag, no force and no reset in the module. `--preflight` reports the same checks and **records a refusal without touching the budget**, so the state can be inspected as often as needed without ever spending the look.

## What the single look is being saved for

A frozen evaluation is worth one measurement of an unbiased quantity. Spending it now — on a split that does not validly exist, against a policy with no thresholds, with zero adjudicated labels — would consume the budget and produce nothing.
