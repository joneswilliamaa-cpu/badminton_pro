# Stroke Classifier Training Report

Phase 29 · **NO MODEL WAS TRAINED.**

---

## Outcome

```
TRAINING_OCCURRED = false
FIT_CALLS = 0
STROKE_CLASSIFIER_TRAINING_APPROVED = false
```

**12 of 16 training-readiness gates are BLOCKED.** Phase G was not entered. `train_all`, `_fit_estimator` and every equivalent fitting function were not called, and the training service's own gate reports `training_permitted = false`.

---

## There are no metrics, and that is the honest result

No accuracy, precision, recall, F1, confusion matrix, class support, calibration or failure-case analysis is reported, because no model exists to measure. Reporting any number here would be fabrication.

---

## What was prepared

| item | state |
|---|---|
| engineering-eligible candidates | 759 |
| rows with an approved label | **0** |
| approved label mappings | **0** |
| training rows | **0** |
| split (computed, unapproved) | TRAIN 457 / VALIDATION 150 / TEST 152 |
| dataset fingerprint | `40e22e01950a9e4f6dbeec15abbf07df...` |
| feature schema | 19 features, unchanged |

---

## The blocking chain

A training row needs an approved source-to-project label mapping. **There are zero.** So there are zero training rows — regardless of how sound the 759 candidates are as engineering artefacts.

## The split defect was corrected

Phase 28 produced TEST 300 > TRAIN 276. The new deterministic match-level split is **TRAIN 457 / VALIDATION 150 / TEST 152**, with TRAIN > TEST and no match in two partitions. It is computed, not approved.
