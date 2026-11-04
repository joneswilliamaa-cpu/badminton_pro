# Training Readiness Decision

Phase 29 · **Training is BLOCKED. No fitting function was called.**

---

## 1. The decision

```
TRAINING_ELIGIBLE = 0
FIT_CALLS = 0
STROKE_CLASSIFIER_TRAINING_APPROVED = false
LEAKAGE_CHECKS_PASSED = false
```

**4 of 16 gates pass.** Phase G was not entered: `train_all`, `_fit_estimator` and every
equivalent were not called, and the training service's own gate reports
`training_permitted = false`. There are no metrics because there is no model.

---

## 2. Gates

| # | gate | status | owner |
|---|---|---|---|
| **G01** | **Detector-recall decision recorded** | **PASS** | — |
| G02 | Matching-window decision recorded | BLOCKED | UNASSIGNED |
| G03 | Approved label mappings | BLOCKED | domain reviewer (none registered) |
| G04 | Approved taxonomy | BLOCKED | domain reviewer |
| G05 | Approved ground-truth policy | BLOCKED | domain reviewer |
| G06 | Authorized reviewer registry | BLOCKED | domain reviewer |
| G07 | Annotation / adjudication requirements | BLOCKED | domain reviewer |
| **G08** | **Complete feature schema** | **PASS** | — |
| G09 | Class coverage | BLOCKED | domain reviewer |
| **G10** | **Valid split** | **PASS** | — |
| G11 | Split policy approved | BLOCKED | UNASSIGNED |
| G12 | Leakage checks passed | BLOCKED | UNASSIGNED |
| **G13** | **Reproducible dataset fingerprint** | **PASS** | — |
| G14 | Evaluation protocol approved | BLOCKED | domain reviewer |
| G15 | Training configuration approved | BLOCKED | UNASSIGNED |
| G16 | Training permission explicitly granted | BLOCKED | domain reviewer |

**Nothing was invented to open a gate** — no reviewer, approval, threshold, mapping or
label.

---

## 3. What advanced this phase

**G01 now passes.** ENG-002's root cause is measured, not merely suspected: at a missed
contact the shuttle never comes within the proximity criterion of any detected racket —
median gap **0.4969 racket diagonals** against **0.0** for matched, with **0 of 300** missed
contacts having any detector observation within ±15 frames. H2 (threshold) is **refuted**;
H8 is **supported with a correction** — the shuttle is detected, its *position relative to a
racket* is what fails.

**G10 now passes.** The Phase 28 split defect (TEST 300 > TRAIN 276) is corrected: a
deterministic match-level split of **TRAIN 457 / VALIDATION 150 / TEST 152**, TRAIN > TEST,
no match in two partitions.

Both are engineering advances. Neither unblocks training.

---

## 4. Why training is still blocked

**A training row requires an approved source-to-project label mapping. There are zero.**
So there are zero training rows, regardless of how sound the 759 candidates are.

Eight gates (G03–G07, G09, G14, G16) need a registered badminton domain reviewer, and
**zero are registered**. That is the root blocker, and it cannot be cleared by engineering.

Three are engineering and could move without a reviewer: G02 (matching window, measured and
unapproved), G11 (split policy, computed and unapproved), G12 (corpus leakage — 662 events
still carry contradictory labels).

**G09 cannot be judged at all**: no per-class minimum exists in this repository, so "class
coverage acceptable" has no criterion. The candidate set is severely imbalanced —
`net_shot` is 46% of it, 7.8× the smallest class — and whether that is acceptable is a
decision nobody has made.

---

## 5. Three things that would have moved the numbers, and were refused

| refused | would have gained | why refused |
|---|---|---|
| Adopt the ±9 matching window | +28 rows, 371 contested events resolved | an unapproved production matching change made to increase yield |
| Retain ungraded events | +3,310 annotations | promotes events the project graded not-a-candidate |
| Lower the proximity threshold | up to +171 recovered contacts | at 25× looser it still recovers only 68%, and the false-positive cost is **unmeasurable** — no contact ground truth exists |

Each was measured, recorded, and left unapplied.

---

## 6. Unresolved engineering decisions

| id | title | status |
|---|---|---|
| `ENG-001` | Duplicate-contact ownership | UNRESOLVED |
| `ENG-002` | Detector recall | **root cause IDENTIFIED; remediation UNRESOLVED** |
| `ENG-003` | Matching-window width | EXPERIMENTAL_ONLY |

ENG-002's next step is **not** a threshold change — it is better racket or shuttle
localisation at contact, which is a production detector change requiring its own design,
approval and validation.

---

```
PHASE_29_STATUS=COMPLETE
ENG_002_DETECTOR_RECALL=UNRESOLVED
ENG_003_MATCHING_WINDOW=EXPERIMENTAL_ONLY
PRODUCTION_MATCHING_CHANGED=false
TIE_BREAKS_APPLIED=0
TRAINING_ELIGIBLE=0
FIT_CALLS=0
STROKE_CLASSIFIER_TRAINING_APPROVED=false
LEAKAGE_CHECKS_PASSED=false
ENGINEERING_DECISION_REQUIRED=true
GOVERNANCE_REVIEW_REQUIRED=true
```
