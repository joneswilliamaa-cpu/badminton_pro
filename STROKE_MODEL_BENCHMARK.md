# Stroke Model Benchmark

> **Superseded in detail by `STROKE_MODEL_TRAINING_REPORT.md`.** That report is written
> against the FROZEN dataset manifest and carries the per-requirement training gate, the
> per-estimator availability, and the CASE A verification. This document records the
> earlier, coarser statement of the same refusal and is kept because it is the record of
> what was known then. Where the two differ, the training report is current — notably the
> blocked-row count below, which counts the MAPPED rows (37,672) rather than the whole
> corpus (88,840); Phase 6 established that all 88,840 are blocked, of which 37,672 are
> the mapped ones.


```
BENCHMARK RUN:        NO
MODELS TRAINED:        0
MODELS EVALUATED:      0
TRAINING ROWS:         0
TEST SET:              untouched — it was never built

Logistic Regression   NOT TRAINED
Random Forest         NOT TRAINED
XGBoost               NOT TRAINED
```

**No model was trained, so there are no metrics.** This document exists to record why,
and what would have to be true before it could hold numbers.

---

## Why no benchmark ran

§17 of the brief permits training only when `DATASET_READY = YES`. It is NO, with these
blockers in order:

```
1. 37,672 annotation rows are blocked by missing source video
2. no reviewer with role BADMINTON_DOMAIN_REVIEWER or APPROVING_AUTHORITY is registered
3. MAPPING_NOT_APPROVED
4. ALIGNMENT_TOLERANCE_NOT_CONFIGURED
5. 0 training-eligible rows
```

**The first cannot be cleared by any decision.** ShuttleSet ships YouTube URLs,
ShuttleSet22 ships no video reference at all, BadmintonDB ships YouTube links — and none
of the 111 matches corresponds to a video this project has analysed. Without the video the
existing feature pipeline has nothing to run on, so no annotated stroke can be given a
project feature vector, and a label with no features is not a training row.

## What was deliberately not done

**No estimator was fitted on zero rows.** `sklearn` would happily fit a
`LogisticRegression` on an empty matrix and raise, or on a one-row matrix and succeed; a
persisted `MODEL.json` with a `NOT_TRAINED` flag inside would still be a model artefact
sitting in the tree, and artefacts get read as results.

**The dataset's own coordinates were not used as features.** ShuttleSet carries
`hit_x`, `hit_y`, `landing_x`, `landing_y` and player locations, and a model could be
trained on those today. It would not be *this project's* classifier: production inference
runs `shot_features` over detected shuttle, racket and pose, and a model trained on
annotation coordinates would be a different model on different inputs, benchmarked into a
report that says "stroke classifier". `test_22` asserts those column names appear nowhere
in the service.

**No metric was reported.** Not accuracy, not macro-F1, not a confusion matrix. There is
nothing to compute them over, and a table of zeros reads as a result.

## The feature schema a benchmark would use

The production one, unchanged — `stroke_feature_schema/1`, nineteen features named by the
block that publishes them:

```
motion.pre_contact_speed / pre_contact_direction / pre_observation_count
motion.post_contact_speed / post_contact_direction / post_observation_count
motion.direction_change / curvature_pre / curvature_post
court_geometry.shuttle_court_x / shuttle_court_y / player_court_x / player_court_y
court_geometry.distance_to_net
player_geometry.pose_body_extent_x / pose_body_extent_y / pose_coverage
shuttle_geometry.approach_direction / departure_direction
```

`test_23` asserts the matrix manifest carries exactly this list, so a benchmark cannot
quietly train on a different feature space than production infers on.

## The split a benchmark would use

Already built and leakage-free over the 102 source matches:

```
TRAIN       63 matches      TRAIN ∩ VALIDATION = 0
VALIDATION  20 matches      TRAIN ∩ TEST       = 0
TEST        19 matches      VALIDATION ∩ TEST  = 0
```

Split by match, so no source video can appear in two partitions and no rally can be split
across them. The **test set has never been read**, because it was never populated.

## What has to be true before this document holds numbers

1. **Source video for at least some matches**, or annotation of this project's own
   footage instead. Nothing else produces feature vectors.
2. **A registered badminton domain reviewer**, then an approved label mapping — the 11
   REQUIRES_REVIEW decisions and the two "defensive return" labels in particular.
3. **An approved alignment tolerance**, which needs an annotation protocol first.
4. **Enough rows per class.** All seven targets are `INSUFFICIENT_DATA` today, and LIFT
   and DEFENCE have no unambiguous source label at all.

Only then: train the three models on the same matrix, select on **validation macro-F1 and
per-class behaviour** — never accuracy alone, and never on the test set — and report every
per-class figure alongside the macro ones.

And even then, `ACTIVATION_APPROVED` stays NO until the activation policy is independently
satisfied, and `PRODUCTION_VALIDATED` stays NO until performance is established on this
project's own footage rather than on broadcast singles.
