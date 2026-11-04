# Stroke Classification — Final Status and Governance Report

2026-09-15 · **The module is built. It is not trained, and it is not approved.**

---

## 1. Status

```
STROKE_CLASSIFIER_TRAINING_APPROVED = false
TRAINING_ELIGIBLE                   = 0
FIT_CALLS                           = 0
LEAKAGE_CHECKS_PASSED               = false
TRAINING_OCCURRED                   = false
EVALUATION_STATUS                   = BLOCKED
```

| fabricated | count |
|---|---|
| approvals | **0** |
| reviewers | **0** |
| labels | **0** |
| metrics | **0** |
| training rows | **0** |

---

## 2. What was built — the module is functionally complete

| # | deliverable | state |
|---|---|---|
| 1 | Domain-reviewer approval report | `DOMAIN_REVIEWER_APPROVAL_REPORT.md` |
| 2 | Taxonomy and annotation guidelines | `STROKE_ANNOTATION_GUIDELINES.md` |
| 3 | Label-review workflow | `stroke_classification/label_review.py` |
| 4 | Approved-label manifest | `APPROVED_LABEL_MANIFEST.json` — **0 approved** |
| 5 | Dataset-generation script | `stroke_classification/build_dataset.py` |
| 6 | Split verification report | `MATCH_LEVEL_SPLIT_VERIFICATION.md` |
| 7 | Class-distribution report | in #6 |
| 8 | Training script | `stroke_classification/train.py` |
| 9 | Training configuration | `stroke_classification/config.json` |
| 10 | Model checkpoint | **none — training refused** |
| 11 | Evaluation script | `stroke_classification/evaluate.py` |
| 12 | Evaluation metrics report | `STROKE_CLASSIFIER_EVALUATION.json` — BLOCKED, all null |
| 13 | Confusion matrix | `STROKE_CLASSIFIER_CONFUSION_MATRIX.json` — BLOCKED, null |
| 14 | Leakage and data-quality report | `STROKE_LEAKAGE_AND_DATA_QUALITY.md` |
| 15 | Final status and governance report | this file + `STROKE_CLASSIFICATION_STATUS.json` |

The pipeline is real code, not a stub: it reads the live registry, builds a dataset from
approved labels, trains a class-weighted CPU baseline with a fixed seed, and evaluates on
TEST only. It runs end to end today and **refuses at every stage**, which is the correct
behaviour while the gate is shut.

### Verified by running it

```
label_review --status      registered_domain_reviewers: 0, can_approve: false
label_review --approve ... REFUSED: reviewer not registered with a domain-decision role
build_dataset              row_count 0 · "No rows were fabricated to fill the dataset"
train --dry-run            all_pass false · estimator_constructed false · fit_calls 0
train                      TRAINING REFUSED · FIT_CALLS remains 0
evaluate                   status BLOCKED · every metric null
```

The gate is re-checked **immediately before fitting**, not at import — a gate consulted
early and trusted later is one that can go stale inside the run that matters.

---

## 3. The blocker

> **No person with role `BADMINTON_DOMAIN_REVIEWER` or `APPROVING_AUTHORITY` is registered
> in `TAXONOMY_DOMAIN_REVIEW.json`.**

The registration path exists and works (`domain_review_service.register_reviewer`). It
requires a mandatory, caller-supplied `qualification_basis`, and it refuses to let this
process register itself: *"This process cannot be the authority whose absence it reports."*

Everything follows from that one fact: 0 approved mappings → 0 approved labels → 0 training
rows → no model → no metrics.

---

## 4. Two things I verified rather than accepted

**The brief's split figures.** It states "TRAIN: 457 matches / VALIDATION: 150 / TEST: 152".
Those are **row** counts. The corpus has **12 matches** (6 / 3 / 3). The row numbers are
right; the unit was wrong.

**Player isolation.** The split is match-level, and matches, rallies, events and feature
vectors are all cleanly isolated. **Players are not** — Anders Antonsen spans TRAIN and
TEST, Shi Yu Qi spans VALIDATION and TEST, Li Shi Feng spans TRAIN and VALIDATION. For a
stroke classifier this is the leakage channel that matters: individual technique is stable
across matches, and the 19-feature schema is motion and geometry. It is probably unfixable
in a 12-match corpus where elite players recur by design. **Reported, not reshuffled away.**

---

## 5. Unresolved blockers

| # | blocker |
|---|---|
| 1 | **No registered domain reviewer** — the root blocker |
| 2 | 0 of 12 source-to-project label mappings approved |
| 3 | 0 of 7 stroke definitions approved; `Q1`–`Q12` all OPEN |
| 4 | `DEFENCE = NOT_ESTABLISHED` |
| 5 | `SERVE` / `FLICK_SERVE` have no counterpart; taxonomy not expanded |
| 6 | Split policy unapproved |
| 7 | Evaluation protocol unapproved (20 thresholds unset) |
| 8 | Training configuration unapproved |
| 9 | **Player isolation fails** across splits |
| 10 | Corpus-level contradictory ownership — 662 events |
| 11 | `ENG-001` duplicate-contact ownership UNRESOLVED |
| 12 | `ENG-002` detector-recall remediation UNRESOLVED |
| 13 | `ENG-003` matching window EXPERIMENTAL_ONLY |

---

## 6. Production left untouched

| item | state |
|---|---|
| detector behaviour | unchanged |
| shuttle–racket matching thresholds | unchanged (proximity 0.08) |
| matching window | **15 frames**, unchanged |
| tie-breaking logic | unchanged; `TIE_BREAKS_APPLIED = 0` |
| `ENG-002` status | unchanged |
| existing production data | unchanged |
| regression suite | **336 passed, 0 failed** across 8 modules |

The only additions are the new `stroke_classification/` package and its reports. No
existing production module was modified.

---

## 7. What would unblock this

1. Register a qualified badminton domain reviewer.
2. Approve the seven stroke definitions; resolve `Q1`–`Q12`.
3. Rule on each of the six proposed mappings **individually**.
4. Decide the `DEFENCE` boundary; decide whether to expand the taxonomy for `SERVE`.
5. Review samples through `label_review.py`.
6. Approve the split policy — and rule on the player-isolation failure.
7. Approve the evaluation protocol and training configuration.
8. Re-run `build_dataset` → `train` → `evaluate`. The pipeline will proceed on its own once
   every gate passes.

Steps 1–4 and 6–7 cannot be done by engineering. Step 5 cannot start until step 1 is done.

---

```
STROKE_CLASSIFICATION_MODULE = IMPLEMENTED
STROKE_CLASSIFIER_TRAINING_APPROVED = false
TRAINING_ELIGIBLE = 0
FIT_CALLS = 0
LEAKAGE_CHECKS_PASSED = false
GOVERNANCE_REVIEW_REQUIRED = true
```
