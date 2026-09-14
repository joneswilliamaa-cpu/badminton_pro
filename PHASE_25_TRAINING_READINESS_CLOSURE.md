# Phase 25 — Training Readiness Closure

**Closure of the Phase 24 findings, formal record of the resolution mismatch, and the
approval gates that must pass before any stroke-classifier training.**

No model was trained. No fitting routine was called. No production matching behaviour was
changed. No tie-break was applied. No label was approved.

---

## 1. Phase 24 verification (Step 1)

### 1a. All seven deliverables exist

| # | file | bytes |
|---|---|---|
| 1 | `DUPLICATE_CONTACT_COLLISION_INVESTIGATION.md` | 13,025 |
| 2 | `DUPLICATE_CONTACT_COLLISION_GROUPS.json` | 12,272,690 |
| 3 | `DUPLICATE_CONTACT_COLLISION_GROUPS.csv` | 171,350 |
| 4 | `DUPLICATE_LABEL_PAIR_COUNTS.json` | 25,677 |
| 5 | `DUPLICATE_CONTACT_ENGINEERING_DECISION.md` | 14,573 |
| 6 | `PENDING_ENGINEERING_DECISIONS.json` | 4,095 |
| 7 | `PHASE_24_MANIFEST.json` | (updated with final test results) |

### 1b. The ten verification items

| # | item | result |
|---|---|---|
| 1 | All seven files exist | ✅ |
| 2 | Collision-group counts reconcile | ✅ 711 |
| 3 | Contradictory-group counts reconcile | ✅ 662 (+49 same-label = 711) |
| 4 | All 1,433 involved rows `INELIGIBLE_DUPLICATE` | ✅ 1,433 / 1,433 |
| 5 | No tie-break applied | ✅ 0 |
| 6 | No production matcher changed | ✅ window still 15 frames |
| 7 | No training call occurred | ✅ `FIT_CALLS = 0` |
| 8 | `leakage_checks_passed` remains false | ✅ false |
| 9 | Phase 23 artefacts unchanged | ✅ 5 / 5 sha256 match |
| 10 | Phase 24 manifest contains final test results | ✅ recorded |

### 1c. Test run — completed before any claim of success

```
.venv313/Scripts/python.exe -u scripts/run_tests.py \
  test_duplicate_contact_collisions test_bfmd_bridge test_bfmd_dataset \
  test_bfmd_freeze_audit test_rally_segmentation test_stroke_model_training \
  test_final_training_dataset
```

Started 02:25:15, finished 03:30:09 — **1 h 04 m 54 s**.

| module | passed | failed | skipped |
|---|---|---|---|
| `test_bfmd_bridge.py` | 47 | 0 | 0 |
| `test_bfmd_dataset.py` | 38 | 0 | 0 |
| `test_bfmd_freeze_audit.py` | 37 | 0 | 0 |
| `test_duplicate_contact_collisions.py` | 25 | 0 | 0 |
| `test_final_training_dataset.py` | 77 | 0 | 0 |
| `test_rally_segmentation.py` | 113 | 0 | 0 |
| `test_stroke_model_training.py` | 71 | 0 | 0 |
| **7 modules** | **408** | **0** | **0** |

**Failure details:** none. **Failures introduced by Phase 24:** 0. **Pre-existing failures
in these modules:** 0.

*Skipped is 0 by construction, not by measurement* — the project runner reports only
pass/fail and has no skip state. Saying "0 skipped" would otherwise imply a check that does
not exist.

### 1d. Phase 25 test run

```
.venv313/Scripts/python.exe -u scripts/run_tests.py \
  test_duplicate_contact_collisions test_bfmd_bridge test_rally_segmentation
```

129 s — `test_bfmd_bridge` 47, `test_duplicate_contact_collisions` 25,
`test_rally_segmentation` 113 → **185 passed, 0 failed**.

Scope: Phase 25 added artefacts and no code, so the modules re-run are the ones its new
root-level files could affect — the rally-corpus scanner and the Phase 24 preservation
tests. The full seven-module set is recorded above.

---

## 2. Resolution mismatch — CONFIRMED (Step 2)

`RESOLUTION_MISMATCH_ENGINEERING_RECORD.json` / `.csv`, 711 rows, reconciled.

| layer | resolution |
|---|---|
| **Project contact event** | ONE event per detected contact — one peak frame, one 19-feature vector |
| **BFMD annotation** | EVERY stroke annotated individually |
| **Project emission timing** | emitted only on *close* (frame gap / duration cap / observation cap), so the emitting frame trails the peak by +5…+10 frames, mode +7 |
| **BFMD stroke timing** | the annotated contact frame of one stroke; successive strokes here are 1–29 frames apart, median 14 |
| **Matching window** | declared ±15 frames; each annotation independently takes its nearest event, so two can select the same one |

**Consequence: N annotations, 1 event, 1 feature vector.** When the N labels differ the
vector has no single correct target.

| measure | value |
|---|---|
| collision groups | 711 |
| contradictory | 662 (1,334 annotations) |
| same-label | 49 (99 annotations) |
| contradictory groups that are consecutive strokes in one rally | **662 / 662** |
| same-label groups that are consecutive strokes | 48 / 49 |
| all annotations in one rally / one source file | 662 / 662 |
| manual `shot_type` timeline carries both labels over the span | 662 / 662 |
| every event carries exactly one feature vector | ✅ all 711 |
| rows eligible for review inside a collision | **0** |
| groups fully held at `INELIGIBLE_DUPLICATE` | **711 / 711** |

**`owning_annotation` is `null` on every row.** The record documents that N annotations
claim one event. It does not decide which owns it, and no proximity, ordering or tie-break
rule was applied.

---

## 3. Policy options (Step 3)

Full analysis in `MATCHING_POLICY_OPTIONS_ANALYSIS.md`. **None selected.**

| option | rows excluded | changes matching | leakage risk | one vector/one label | domain review |
|---|---|---|---|---|---|
| **A** reject all one-to-many | 1,433 (805 matched) | no | lowest | **yes** | no |
| **B** reject only contradictory | 1,334 (763 matched) | no | **yes — same-label duplicates remain** | only with an ownership rule | maybe |
| **C** narrow window | 410–1,975 | **yes** | no | only at ±1 | no |
| **D** sequencing matcher | unknown | **yes (replaces)** | yes if label-fitted | yes | before labels |
| **E** human adjudication | 0 until decided | no | no if blind | yes | **mandatory** |
| **F** multi-label targets | 0 | no | **yes** | **no** | **mandatory** |

Two findings worth carrying forward:

- **Option B is not the surgical choice it appears to be.** Dropping only the contradictory
  groups leaves 49 groups where two annotations still claim one event and one vector — 48
  of them consecutive strokes. The contradiction is gone; the duplication is not, and it
  can still leak by class inflation or by putting the identical vector on both sides of a
  split. Option B without an ownership rule is Option A with 99 unexplained rows.
- **Option C cannot be tuned into a solution.** ±1 is the only window that removes every
  collision and it costs **1,975 of 4,158 matched correspondences (47.5%)**. The production
  window remains **15** and was not changed.

Option D is the only one that addresses the cause rather than the symptom, and the only one
whose benefit is entirely unmeasured. That is stated as a gap, not as a recommendation.

---

## 4. Minimum approval gates (Step 4)

`TRAINING_APPROVAL_GATES.json` — **17 gates, 2 PASS, 15 BLOCKED.**

| gate | category | status |
|---|---|---|
| G01 Duplicate-contact ownership policy approved | ENGINEERING | BLOCKED |
| G02 Temporal-resolution policy approved | ENGINEERING | BLOCKED |
| G03 BFMD source-label policy approved | DOMAIN | BLOCKED |
| G04 Project taxonomy mappings approved | DOMAIN | BLOCKED |
| G05 `SERVE` reviewed | DOMAIN | BLOCKED |
| G06 `DEFENCE` reviewed and established or explicitly excluded | DOMAIN | BLOCKED |
| G07 Contradictory collision handling approved | ENGINEERING | BLOCKED |
| G08 Source disagreement reviewed | DOMAIN | BLOCKED |
| G09 Leakage checks pass | VERIFICATION | BLOCKED |
| G10 One-vector / one-label invariant passes | VERIFICATION | BLOCKED |
| **G11 Cross-video isolation passes** | VERIFICATION | **PASS** |
| G12 Duplicate and collision checks pass | VERIFICATION | BLOCKED |
| **G13 Complete 19-feature schema verified** | VERIFICATION | **PASS** |
| G14 Human / domain review completed | DOMAIN | BLOCKED |
| G15 Training split policy approved | ENGINEERING | BLOCKED |
| G16 Evaluation protocol approved | DOMAIN | BLOCKED |
| G17 Training authorization explicitly recorded | DOMAIN | BLOCKED |

By category: 4 engineering, 8 domain, 5 verification. Blockers: 4 engineering, 8 domain, 3
verification.

**The rule, restated:** if any gate is not PASS, `TRAINING_ELIGIBLE` stays 0,
`STROKE_CLASSIFIER_TRAINING_APPROVED` stays false and `FIT_CALLS` stays 0. Gates are not
waived by quantity of data, and a BLOCKED gate is a true statement about the world rather
than a defect to work around.

**No reviewer was invented.** Every domain gate names the registered badminton domain
reviewer role; **none is registered**, so those eight gates stay blocked.

### Unresolved decisions

- **Engineering:** `ENG-001-DUPLICATE-CONTACT-OWNERSHIP` — UNRESOLVED, owner **UNASSIGNED**.
- **Governance:** `HUMAN_ANNOTATED`, `DEFINITIONS_APPROVED`, `DOMAIN_QUESTIONS_RESOLVED`,
  `INTER_RATER_POLICY_APPROVED`, `GROUND_TRUTH_APPROVED`, `EVALUATION_POLICY_APPROVED`
  (BLOCKED), plus `FEATURE_VECTOR_IMMUTABLE` and `PROVENANCE_COMPLETE` (`NOT_CHECKED` —
  nothing to check yet, which is not the same as passing).

These two sets are **independent**. Clearing every engineering blocker would not unblock
training, and clearing governance would not clear the engineering blockers.

---

## 5. Non-training preparation and the dry-run (Step 5)

Prepared this phase: the resolution-mismatch record (JSON + CSV), the options analysis, the
approval-gate checklist, the blocker register, manifest validation, and 25 read-only
regression tests added in Phase 24.

**Not done, and verified not done:** no weights fitted, no training entry point invoked, no
approved training labels exported, no classifier activated, no production matching changed,
no tie-break applied, no collision dropped from audit totals, no review candidate marked
training-ready.

### Dry-run proof

| | |
|---|---|
| what was called | `stroke_model_training_service.training_gate()` — a **reporting** function |
| what was **not** called | `train_all`, `_fit_estimator`, `model.fit`, `select`, `evaluate_test` |
| `training_permitted` | **False** |
| `fit_calls` before → after | **0 → 0** |
| test-partition reads before → after | **0 → 0** |

`_fit_estimator` is the only site in the codebase that fits an estimator; it increments the
counter and refuses unless `gate["training_permitted"]` is true. The counter is 0 on both
sides of this phase.

---

## 6. Preservation — 18 / 18 checks pass

| check | result |
|---|---|
| production matching unchanged | ✅ |
| matching window still 15 frames | ✅ |
| tie-breaks zero | ✅ |
| `TRAINING_ELIGIBLE` zero | ✅ |
| `FIT_CALLS` zero | ✅ |
| training not approved | ✅ |
| leakage checks still failing | ✅ (correctly false) |
| governance review required | ✅ |
| dataset fingerprint unchanged | ✅ `40e22e01…f497c` |
| immutable purge count 491 | ✅ |
| feature schema 19 unchanged | ✅ `stroke_feature_schema/1` |
| `LABEL_MAPPING_APPROVED` blocked | ✅ |
| Phase 23 artefacts unchanged | ✅ 5 / 5 |
| collision counts reconcile | ✅ |
| mismatch record reconciles | ✅ |
| no collision row is eligible | ✅ 0 |
| all 711 groups rejected as duplicate | ✅ |
| dry-run left `FIT_CALLS` at 0 | ✅ |

**Every count, test result and preservation check reconciled. No discrepancy to report.**

---

## 7. Deliverables

| # | file |
|---|---|
| 1 | `PHASE_25_TRAINING_READINESS_CLOSURE.md` |
| 2 | `RESOLUTION_MISMATCH_ENGINEERING_RECORD.json` |
| 3 | `RESOLUTION_MISMATCH_ENGINEERING_RECORD.csv` |
| 4 | `MATCHING_POLICY_OPTIONS_ANALYSIS.md` |
| 5 | `TRAINING_APPROVAL_GATES.json` |
| 6 | `TRAINING_READINESS_BLOCKERS.json` |
| 7 | `PHASE_25_MANIFEST.json` |

---

```
PHASE_25_STATUS = COMPLETE
TRAINING_READINESS_CLOSURE = COMPLETE
RESOLUTION_MISMATCH = CONFIRMED
PRODUCTION_MATCHING_CHANGED = false
TIE_BREAKS_APPLIED = 0
TRAINING_LABEL_EXPORT_APPROVED = false
TRAINING_ELIGIBLE = 0
FIT_CALLS = 0
STROKE_CLASSIFIER_TRAINING_APPROVED = false
LEAKAGE_CHECKS_PASSED = false
ENGINEERING_DECISION_REQUIRED = true
GOVERNANCE_REVIEW_REQUIRED = true
```
