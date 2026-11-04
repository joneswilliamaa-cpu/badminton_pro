# Player identity V5 - benchmark

**Benchmark.** `v5-benchmark/1` (`scripts/player_identity_v5_benchmark.py`). V5 was frozen in
`V5_PREREGISTRATION.json` (2026-10-06 19:46) after development + regression checks, and before
the consumed or new clips were scored by it.

**Arms.**

| arm | what it is |
|---|---|
| legacy | production |
| V4 | candidate |
| V5 | without ReID: the shipped V5 configuration |
| V5 + ReID | **NOT_RUN**: no approved person-ReID model exists (PLAYER_IDENTITY_V5_REID.md) |
| ReID-only | not runnable, for the same reason |

**Label status.**

- Every label is model-made.
- The consumed clips were V3's validation and test clips. They were scored once, after the
  freeze, and are supporting evidence only.
- The new final test has NOT been scored. The benchmark refuses to score it: the reviewer gate
  is BLOCKED (one registered reviewer, no `player_identity_annotation` scope).
- **No number below is an independent held-out result.**

## 1. Every clip, every arm

| clip | role | arm | IDF1 | IDP | IDR | coverage | switches | frag. | false merges | false splits | cross-team | participants (expected) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| upload_85833c4c32 | development | legacy | 0.312 | 0.491 | 0.228 | 0.465 | 11 | 9 | 6 | 4 | 0 | 8 (4) |
| | | V4 | 0.357 | 0.542 | 0.266 | 0.491 | 9 | 7 | 4 | 3 | 0 | 8 |
| | | **V5** | **0.407** | **0.612** | **0.305** | 0.500 | **8** | **6** | 4 | 3 | 0 | 7 |
| video5_s0 | regression, singles | legacy | 0.805 | 0.857 | 0.760 | 0.887 | 2 | 1 | 0 | 1 | 0 | 3 (2) |
| | | V4 | 0.805 | 0.857 | 0.760 | 0.887 | 2 | 1 | 0 | 1 | 0 | 3 |
| | | **V5** | **0.862** | **0.917** | **0.813** | 0.886 | **1** | 1 | 0 | 1 | 0 | 3 |
| upload_acde4ff912 | regression, doubles | all three | 1.000 | 1.000 | 1.000 | 1.000 | 0 | 0 | 0 | 0 | 0 | 4 (4) |
| upload_0e46ae10d1 | regression, singles | all three | 0.995 | 1.000 | 0.990 | 0.990 | 0 | 0 | 0 | 0 | 0 | 2 (2) |
| heldout_compilation_560 (full) | consumed | legacy | 0.118 | 0.517 | 0.066 | 0.128 | 5 | 5 | 1 | 3 | 0 | 8 (4) |
| | | V4 | 0.118 | 0.517 | 0.066 | 0.128 | 5 | 5 | 1 | 3 | 0 | 8 |
| | | **V5** | **0.550** | **0.763** | **0.430** | **0.563** | **14** | 4 | **4** | 4 | 0 | **4** |
| heldout_ashith_1000 | consumed | legacy | 0.810 | 1.000 | 0.680 | 0.680 | 0 | 0 | 0 | 0 | 0 | 4 (4) |
| | | V4 | 0.810 | 1.000 | 0.680 | 0.680 | 0 | 0 | 0 | 0 | 0 | 4 |
| | | **V5** | **0.997** | 1.000 | **0.993** | **0.993** | 0 | 0 | 0 | 0 | 0 | 4 |

- **Background people.** 0 background observations with a participant id and 0 false player
  identities, on every clip, in every arm.
- **Player count.**

| clip | legacy | V4 | V5 |
|---|---|---|---|
| development | ANOMALY (8) | ANOMALY (8) | ANOMALY (7) |
| video5 | ANOMALY (3) | ANOMALY (3) | ANOMALY (3) |
| junior | CONSISTENT | CONSISTENT | CONSISTENT |
| Tokyo | CONSISTENT | CONSISTENT | CONSISTENT |
| consumed validation | ANOMALY (8) | ANOMALY (8) | **CONSISTENT (4)** |
| consumed test | UNCERTAIN (no format inferred) | UNCERTAIN | UNCERTAIN |

- **Frozen continuity episodes.** Identical for all three arms:
  - dev split: SAME recall 0.50, precision 1.0, 0 false merges;
  - test split: SAME recall 0.40, precision 1.0, 0 false merges.

## 2. Same-kit teammates

| clip | team (one kit) | V4 IDF1 / coverage / merges | V5 IDF1 / coverage / merges |
|---|---|---|---|
| development | SHETTY team | 0.392 / 0.385 / 1 | 0.414 / 0.312 / 1 |
| development | NAVY team | 0.319 / 0.623 / 3 | 0.401 / 0.733 / 3 |
| video5 | A | 0.582 / 0.771 / 0 | 0.704 / 0.771 / 0 |
| consumed validation | NAVY | 0.113 / 0.114 / 0 | 0.519 / 0.642 / **2** |
| consumed validation | LIGHTBLUE | 0.122 / 0.144 / 1 | 0.587 / 0.478 / **2** |
| consumed test | YELLOW | 0.810 / 0.680 / 0 | 0.997 / 0.993 / 0 |

- On the consumed validation clip, V5's four persistent players are the right TEAMS but mix the
  NAVY teammates: P1 is VISHWANATHAN 1,536 + NAVEEN 1,000; P2 is NAVEEN 1,794 + VISHWANATHAN 688.
- The LIGHTBLUE pair is about 90% pure.
- See FAILURE_ANALYSIS F-V5-1.

## 3. Cross-cut metrics

See PLAYER_IDENTITY_V5_CAMERA_CUTS.md section 3 for every clip. Summary (returning events
re-identified / judged):

| clip | V4 | V5 | V5 cross-cut false merges |
|---|---|---|---|
| development | 2 / 10 | 2 / 10 | 0 |
| video5 | 3 / 6 | 4 / 6 | 0 |
| Tokyo | 2 / 2 | 2 / 2 | 0 |
| consumed validation | 0 / 68 | 22 / 68 | **11** |
| consumed test | 3 / 6 | **6 / 6** | 0 |

## 4. New footage (label-free; no human label exists)

| clip | cuts | arm | any-id coverage | confirmed coverage | unconfirmed | confirmed after first cut | participants |
|---|---|---|---|---|---|---|---|
| v4_dev_compilation_120 | 12 | legacy | 0.070 | 0.070 | 93% | 0.030 | 6 (anomaly) |
| | | V4 | 0.103 | 0.081 | 92% | 0.052 | 6 (anomaly) |
| | | **V5** | **0.370** | **0.162** | **84%** | 0.136 | **4 (consistent)** |
| v4_val_ashith_140 | 13 | legacy | 0.149 | 0.149 | 85% | 0.102 | 5 (uncertain) |
| | | V4 | 0.149 | 0.114 | 89% | 0.087 | 5 |
| | | **V5** | **0.799** | **0.426** | **57%** | 0.423 | 5 |

V5 decisions on the new development segment (observations):

| decision | observations |
|---|---|
| ambiguous (same-kit) | 10,260 |
| confirmed | 4,160 |
| recovered later | 1,575 |
| other | 1,529 |

**Accuracy on new footage is unknown until it is labelled.** The consumed compilation clip shows
that part of this coverage can be same-kit merges.

## 5. Performance

See PLAYER_IDENTITY_V5_PERFORMANCE.md.
