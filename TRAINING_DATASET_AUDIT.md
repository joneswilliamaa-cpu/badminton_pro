# Training Dataset Audit

Phase 28 · Phase F · **No model was trained. No approved training label exists.**

---

## 1. What was built, and under which policy

**759 candidate rows**, built under the **production matching policy (±15 frames,
unchanged)**.

> The experimental ±9 window yields **787** rows — 28 more. It was **not** used. Adopting
> an unapproved production matching change to increase dataset yield is exactly what the
> phase forbids, and ENG-003 remains UNRESOLVED. The larger number is recorded in
> `MATCHING_WINDOW_OFFLINE_COMPARISON.json` and not banked here.

| | |
|---|---|
| candidate rows | **759** |
| excluded correspondences | **6,709** |
| total correspondences | 7,468 ✅ reconciles |
| **rows carrying an approved training label** | **0** |
| dataset fingerprint | `40e22e01950a9e4f6dbeec15abbf07df0e11a93f03ada0b645bbdfd2f36f497c` |

---

## 2. Invariants — all hold

| requirement | result |
|---|---|
| one source annotation → one project event | ✅ 0 events carry more than one annotation |
| one project event → one accepted label | ✅ 0 duplicate feature vectors |
| complete 19-feature schema | ✅ every row; 0 partial or unavailable |
| valid provenance on every row | ✅ 0 incomplete |
| no cross-video joins | ✅ 0 |
| no duplicate vector across splits | ✅ 0 |
| source grouping kept separate from project identifiers | ✅ `source_rally_key`, never `rally_id` |
| `DEFENCE` excluded | ✅ **0 rows mapped to DEFENCE**, and 0 rows carry a defence-candidate source label |
| missing values never converted to zero | ✅ absent features stay absent; only complete vectors appear |

---

## 3. Class counts

| source label (UNAPPROVED) | rows |
|---|---|
| `net_shot` | 349 |
| `lift` | 161 |
| `drop` | 73 |
| `smash` | 68 |
| `clear` | 63 |
| `drive` | 45 |
| **total** | **759** |

Six classes, and the imbalance is severe: `net_shot` is **46%** of the set and 7.8× the
smallest class. Six of the twelve source labels appear at all — the other six
(`block`, `push`, `press`, `serve`, `flick_serve`, `net_kill`) have no proposed project
counterpart and contribute nothing.

**No class-coverage judgement is made**, because no per-class minimum exists in this
repository (`READINESS_THRESHOLD = NOT_DEFINED`). Reporting the imbalance is not the same
as declaring it acceptable or unacceptable — that is a decision nobody has made.

---

## 4. Split report — and a defect in the proposed split

Proposed match-level split (round-robin over 12 matches, 4 per partition):

| partition | rows |
|---|---|
| **TEST** | **300** |
| TRAIN | 276 |
| VALIDATION | 183 |

**The test partition is larger than the training partition.** The split is assigned by
match in round-robin order without regard to how many candidate rows each match carries,
so the row counts land where they land. That is a defect in the *proposed* split, not in
the data — and it is one more reason `T07 Split policy approved` is **BLOCKED**.

Split isolation itself holds: **0 feature vectors appear in more than one partition**, and
the split unit is the match, so no rally or video spans a boundary.

---

## 5. Leakage report

| check | result |
|---|---|
| duplicate feature vectors | **0** |
| cross-split duplicate vectors | **0** |
| cross-video joins | **0** |
| events with more than one annotation | **0** |
| source-label leakage into selection | **none** — selection keys on status, completeness and mapping availability, never on the label value |

**`LEAKAGE_CHECKS_PASSED` remains `false`** at the corpus level. Within the 759 candidates
every check passes; the corpus-level check
`no_feature_record_reused_across_conflicting_labels` still fails, because **662 events
carry contradictory labels under the production policy**. Those events are excluded from
this set rather than repaired, so the corpus defect stands.

Reporting "all leakage checks pass on the candidate set" without that sentence would be
true and misleading.

---

## 6. Label-mapping report

| source label | proposed target | mapping approved |
|---|---|---|
| `clear` | CLEAR | **no** |
| `drop` | DROP | **no** |
| `smash` | SMASH | **no** |
| `drive` | DRIVE | **no** |
| `lift` | LIFT | **no** |
| `net_shot` | NET_SHOT | **no** |

**0 of 12 source labels carry an approved mapping.** Every candidate row therefore has
`approved_training_label = null`. The `source_label` on each row is the BFMD author's word
— it is evidence for a reviewer, not a target.

---

## 7. Exclusions

6,709 correspondences excluded, each with a reason:

| reason | meaning |
|---|---|
| `INELIGIBLE_AMBIGUOUS` | the project graded the event AMBIGUOUS or not-a-candidate; promoting it would overrule the grading layer |
| `INELIGIBLE_PARTIAL_FEATURES` | the 19-feature vector is incomplete, and missing values are never imputed |
| `INELIGIBLE_DUPLICATE` | more than one annotation claims the event |
| `INELIGIBLE_UNAPPROVED_MAPPING` | the source label has no proposed counterpart |

**Annotations with no project event at all do not appear here** — they have no
correspondence to exclude. The 3,614 no-event and 219 no-coverage annotations are counted
in `CONTACT_RECALL_DIAGNOSTIC_SET.json` instead.

---

## 8. Reproducibility

| | |
|---|---|
| dataset fingerprint | `40e22e01…f497c` (unchanged from Phase 21) |
| determinism | every offline measurement run twice with identical results |
| matching policy | production ±15, unchanged |
| production files changed | **0** |

---

## 9. Conclusion

The engineering side of this dataset is sound: 759 rows, every invariant holding, every
exclusion reasoned, nothing imputed. **It is not a training set and cannot become one
today**, because zero rows carry an approved label and 14 of 15 readiness gates are
blocked.

```
TRAINING_ELIGIBLE = 0
FIT_CALLS = 0
STROKE_CLASSIFIER_TRAINING_APPROVED = false
LEAKAGE_CHECKS_PASSED = false
```


---

# Phase 29 update

## The split defect is corrected

Phase 28 produced **TEST 300 > TRAIN 276**, because matches were assigned round-robin
without regard to how many rows each carried. Replaced with a deterministic assignment
(largest match first into the partition furthest below its target share, ties by match id):

| partition | rows | share |
|---|---|---|
| **TRAIN** | **457** | 60.2% |
| VALIDATION | 150 | 19.8% |
| TEST | 152 | 20.0% |

`TRAIN > TEST` holds, the split unit is the match, no match appears in two partitions, and
no rally, event or frame can span a boundary. It is **computed and deterministic — not
approved.** `G11 Split policy approved` remains BLOCKED.

## There are still zero training rows

`TRAINING_DATASET.jsonl` contains **0 rows**. A training row requires an approved
source-to-project label mapping and there are **0 approved mappings** — so all 759
engineering-eligible candidates are excluded for a single reason,
`NO_APPROVED_LABEL_MAPPING`, recorded in `TRAINING_DATASET_EXCLUSIONS.jsonl`.

The 759 remain sound as engineering artefacts: one event ↔ one annotation ↔ one complete
19-feature vector, 0 duplicate vectors, 0 cross-split duplicates, 0 cross-video joins,
complete provenance, nothing imputed. They are a **review set**, and the distance between a
review set and a training set is exactly one approval that nobody has given.
