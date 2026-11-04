# Phase 10 — data requirements per model

Where a number is a project decision rather than an evidence-based finding, it is marked
**`PROJECT_POLICY_REQUIRED`** and left unset. No threshold is invented.

## 1. Stroke family classifier

| Requirement | Value |
| --- | --- |
| Minimum classes | 2 — SERVE, NON_SERVE |
| Minimum examples per class | **PROJECT_POLICY_REQUIRED** (have 918 / 10,383) |
| Minimum matches per class | **PROJECT_POLICY_REQUIRED** (have 12 / 12) |
| Temporal media | 31-frame window per example — **satisfied**, 918/918 and 10,383/10,383 |
| Provenance | source dataset, match, event, source label, mapping status per example — **satisfied** |
| Licence | APPROVED required — **NOT satisfied**, BFMD RESTRICTED |
| Validation | match-level split, all classes in train/val/test — **satisfied** |

**Blocking: licence only.**

## 2. Non-serve stroke classifier

| Requirement | Value |
| --- | --- |
| Minimum classes | 6 |
| Minimum examples per class | **PROJECT_POLICY_REQUIRED** (lowest is Clear at 606) |
| Minimum matches per class | **PROJECT_POLICY_REQUIRED** (all six in all 12) |
| Temporal media | **satisfied** — 8,706/8,706 |
| Provenance | **satisfied** |
| Licence | **NOT satisfied** — BFMD RESTRICTED |
| Validation | **satisfied** — every class reaches every split |

**Blocking: licence only.**

## 3. Serve subtype classifier

| Requirement | Value |
| --- | --- |
| Minimum classes | 3 |
| Minimum examples per class | **PROJECT_POLICY_REQUIRED** — 0 approved in all three |
| Minimum matches per class | **PROJECT_POLICY_REQUIRED** — 0 |
| Temporal media | available for the 918-event review pool |
| Provenance | requires registered reviewer, timestamp, policy version per example |
| Licence | **NOT satisfied** |
| Validation | not assessable until labels exist |

**Blocking: annotation AND licence.**

## A note on the missing thresholds

Four numbers are genuinely project decisions and are deliberately unset: minimum examples
per class, minimum matches per class, the uncertainty threshold, and the independent-review
percentage.

Inventing them would be the most consequential kind of fabrication available here — a
plausible "minimum 500 per class" would silently decide which classes ship, and would carry
the authority of a written requirement while resting on nothing.
