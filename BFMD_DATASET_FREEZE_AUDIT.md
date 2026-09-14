# BFMD Project Dataset — Freeze Readiness Audit

Phase 19. Generated 2026-09-12T01:49:26.609316+00:00.

```
DECISION              CORPUS_INCOMPLETE
FIRST BLOCKING GATE   CORPUS_COMPLETE
DATASET_FINGERPRINT   0197d6e77e4869a7a65612dd155cca27…  (stable: True)
FIT_CALLS             0
```

**The corpus is sound and unfinished.** Those are separate findings and this report keeps
them apart: eight of the ten integrity gates pass, and the corpus is
11 of 1058 rallies processed.

---

## The gates

| | GATE | REASON |
|---|---|---|
| BLOCKED  | `CORPUS_COMPLETE` | 11 of 1058 rallies processed; 11 matches not started |
| PASS     | `CHECKPOINT_INTEGRITY` | 11 valid, 433 purged non-measurement entries excluded from statistics |
| PASS     | `NO_DUPLICATE_RECORDS` | 0 duplicate event frames, 0 colliding outputs |
| PASS     | `PROVENANCE_COMPLETE` | 0 orphan records |
| PASS     | `PRODUCTION_SCHEMA_UNCHANGED` | stroke_feature_schema/1, 19 features |
| PASS     | `FEATURE_RECORDS_VALID` | 11 complete of 42 records |
| PASS     | `LABEL_SEPARATION_HELD` | 0 label-separation violations |
| PASS     | `PROJECT_CORPUS_ISOLATED` | 0 leaked sessions |
| PASS     | `DATASET_DETERMINISTIC` | fingerprint bd32b0b5b659c5df |
| BLOCKED  | `LABEL_MAPPING_APPROVED` | no approved mapping from any BFMD label to a target class |
| BLOCKED  | `GOVERNANCE_PERMITS_TRAINING` | the project's human-ground-truth gates refuse |

The integrity gates below can pass while the corpus is unfinished, and they do. A sound corpus that is 1% processed is still not freezable, and an unfinished corpus with clean checks is still worth reporting as clean.

Every gate that could be evaluated was evaluated. None was dropped, and no blocker was relaxed to reach a better decision.

## 1. Corpus completeness — the blocking gate

```
rallies processed    11 / 1058   (1.04%)
matches PROCESSED    0
matches PARTIAL      1
matches NOT_STARTED  11
measurement scope    SAMPLE_MEASUREMENT
```

| MATCH | STATUS | RALLIES | SHOTS | FEATURES |
|---|---|---|---|---|
| KAPAL-API-Indonesia-Open-2025-Anders-Antonse | NOT_STARTED |    0/77   |   978 |     0 |
| KAPAL-API-Indonesia-Open-2025-Chou-Tien-Chen | NOT_STARTED |    0/81   |  1001 |     0 |
| KAPAL-API-Indonesia-Open-2025-Shi-Yu-Qi-CHN- | NOT_STARTED |    0/109  |  1070 |     0 |
| PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN | NOT_STARTED |    0/70   |  1158 |     0 |
| PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1- | NOT_STARTED |    0/65   |   718 |     0 |
| PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1- | NOT_STARTED |    0/96   |  1137 |     0 |
| VICTOR-China-Open-2025-Chou-Tien-Chen-TPE-6- | PARTIAL     |   11/76   |   624 |    42 |
| VICTOR-China-Open-2025-Shi-Yu-Qi-CHN-3-vs.-W | NOT_STARTED |    0/106  |   928 |     0 |
| VICTOR-China-Open-2025-Wang-Zheng-Xing-CHN-v | NOT_STARTED |    0/75   |   680 |     0 |
| YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE | NOT_STARTED |    0/113  |   920 |     0 |
| YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1- | NOT_STARTED |    0/78   |   785 |     0 |
| YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1- | NOT_STARTED |    0/112  |  1302 |     0 |

A match with unprocessed rallies has shots nobody has looked at. Counting it as complete would report the absence of a measurement as a measurement of absence.

## 2. Checkpoint integrity — PASS

```
VALID_PROCESSING_CHECKPOINT        11
RETRYABLE_CHECKPOINT               0
PURGED_NON_MEASUREMENT_CHECKPOINT  433
pipeline failures                  0
```

The 491 `STATUS_DLL_INIT_FAILED` entries remain classified as non-measurements and are
excluded from every pipeline statistic.

One bookkeeping defect was found and fixed while auditing this: the incident count was
stored inside the per-match checkpoints, which the harness rewrites on every rally, so the
total had decayed from 491 to 433 as processing resumed. An incident record must not live
in a file that routine work overwrites; it is now written once to
`_purge_incident.json` and read from there.

## 3. Duplication — PASS

```
duplicate event frames          0
colliding output files          0
per-rally output files          11
duplicate shot ids              0
duplicate source fingerprints   0
session collision fixed         True
```

Both the symptom (duplicate event frames) and the cause (colliding output filenames) are
checked. A fix that removed only the symptom would leave the corpus quietly wrong on the
next run.

`reused_project_event_ids` = 9 —
A project event may legitimately be the nearest to two BFMD hits a few frames apart. It is reported, not treated as corruption.

## 5. Contact retention — SAMPLE_MEASUREMENT

```
SOURCE_SHOTS                    71
PROJECT_CONTACT_EXACT           7
PROJECT_CONTACT_WITHIN_WINDOW   29
PROJECT_CONTACT_AMBIGUOUS       6
TEMPORAL_MISMATCH               23
NO_NEARBY_PROJECT_EVENT         3
correspondence                  0.507
```

```
SMALL_SAMPLE   True   (threshold 100 shots)
```

The wider span only decides what is reported as nearby. Nothing beyond the production window is counted as a correspondence.

## 6 & 7. Feature retention — PASS

```
FEATURE_RECORD       42
FEATURE_COMPLETE     11   (all 19 production features)
FEATURE_PARTIAL      20
FEATURE_UNAVAILABLE  11
```

Every complete vector uses the production schema
(`stroke_feature_schema/1`, 19 features):
**True**.

A feature the layer did not measure is absent from the vector. It is never present holding 0, because a zero is a measurement and an absence is not.

### Pose stays separate

```
pose schema      pose_feature_schema/1
combined         experimental_stroke_pose_representation/1
concatenated?    False
```

The production vector is a versioned artefact cited by name. Pose features carry their own version, and silently widening the production one would make every prior citation ambiguous.

## 4 & 12. Source inventory and class distribution

| CLASS | COUNT | SHARE | COMPLETE | PARTIAL | CONTACT |
|---|---|---|---|---|---|
| clear    |   606 |   5.36% |        0 |       2 |       2 |
| drop     |   905 |   8.01% |        0 |       1 |       1 |
| smash    |  1354 |  11.98% |        0 |       2 |       2 |
| drive    |   868 |   7.68% |        0 |       1 |       1 |
| lift     |  2098 |  18.56% |        4 |       1 |       5 |
| net_shot |  2875 |  25.44% |        3 |       6 |       9 |

```
block    919   mapped_to_defence: False
DEFENCE  NOT_ESTABLISHED
```

No SMOTE, oversampling, undersampling, duplication or synthetic generation was applied. The natural distribution is a property of the corpus and the first thing a balancing step destroys.

Forbidden merges, all unapplied:
- `block` → DEFENCE — applied: False
- `push` → DRIVE — applied: False
- `press` → DEFENCE — applied: False
- `net_kill` → NET_SHOT — applied: False

## 15. Provenance — PASS

```
records                          11301
orphan records                   0
events without source provenance 0
```

Chain: BFMD → match → video → rally → source shot → source frame → project contact event → project feature extraction → feature fingerprint

## 9. Label separation — PASS

```
violations       0
mapping_status   NOT_AUTHORISED
```

## 18. Determinism

```
dataset_fingerprint      0197d6e77e4869a7a65612dd155cca2711f3980c1634c067f331bb0f97d4e8fc
recomputed               True
DATASET_NONDETERMINISM   False
records                  11301
```

SHA-256 over the sorted per-record 'shot|source|event|feature' fingerprint lines

## 10. Governance — read, not modified

- `HUMAN_ANNOTATED` — BLOCKED
- `DEFINITIONS_APPROVED` — BLOCKED
- `DOMAIN_QUESTIONS_RESOLVED` — BLOCKED
- `INTER_RATER_POLICY_APPROVED` — BLOCKED
- `GROUND_TRUTH_APPROVED` — BLOCKED
- `FEATURE_SCHEMA_COMPATIBLE` — PASS
- `FEATURE_VECTOR_IMMUTABLE` — NOT_CHECKED
- `PROVENANCE_COMPLETE` — NOT_CHECKED
- `SPLIT_ISOLATION_VERIFIED` — PASS
- `EVALUATION_POLICY_APPROVED` — BLOCKED

## 17. The freeze candidate

```
freeze_permitted     False
refusal_recorded     True
refusal_reason       CORPUS_INCOMPLETE: CORPUS_COMPLETE
```

A refusal is written rather than nothing, so the attempt is on the record with its reason.
Even a permitted freeze would produce a reproducible SNAPSHOT CANDIDATE, not an approved training dataset. Approval is a governance act.

---

## The decision

```
CORPUS_INCOMPLETE
first blocking gate: CORPUS_COMPLETE
```

Three gates block, and they are of two different kinds:

- **`CORPUS_COMPLETE`** — 1047 rallies remain. This is
  time, not a defect, and the harness is resumable.
- **`LABEL_MAPPING_APPROVED`** and **`GOVERNANCE_PERMITS_TRAINING`** — these would still
  block a *complete* corpus. Finishing the run does not touch either; both need a domain
  reviewer, which has been the binding constraint since Phase 9.

So even when processing finishes, the decision moves from `CORPUS_INCOMPLETE` to
`FREEZE_BLOCKED`, not to `FREEZE_READY`. That is worth stating plainly now rather than
discovering after 28 more GPU-hours.
