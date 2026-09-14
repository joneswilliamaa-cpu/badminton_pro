# BFMD → Project Training Candidates

Phase 18. Generated 2026-09-11T15:24:31.772026+00:00.

```
RUN_STATUS            IN_PROGRESS — this is a SAMPLE MEASUREMENT
MATCHES_TOTAL         12
MATCHES_PROCESSED     0
MATCHES_PARTIAL       2
MATCHES_NOT_STARTED   10
VIDEOS_ACQUIRED       12 / 12
VIDEOS_VERIFIED       12 / 12
TRAINING_ELIGIBLE     0
FIT_CALLS             0
```

**Every number here counts rallies that actually completed.** Nothing is projected from
the matches still to run, and a partial match is never reported as processed.

---

## The retention funnel, measured

```
RAW_BFMD_SHOTS                   11301
TYPED_BFMD_SHOTS                  8706
VIDEO_AVAILABLE                  11301
VIDEO_IDENTITY_VERIFIED          11301
FRAME_ALIGNED (in processed windows)     108

PROJECT_CONTACT_EXACT                1
PROJECT_CONTACT_WITHIN_WINDOW        2
PROJECT_CONTACT_AMBIGUOUS            1
PROJECT_CONTACT_UNMATCHED          104
PROJECT_CONTACT_UNAVAILABLE       1234   (not yet processed)

FEATURE_RECORDS                     49
FEATURE_COMPLETE (19/19)            14
FEATURE_PARTIAL                     14
FEATURE_UNAVAILABLE                 21

TRAINING_CANDIDATES                  0
REQUIRES_REVIEW                   2595
BLOCKED                             79
TRAINING_ELIGIBLE                    0
DEFENCE                         NOT_ESTABLISHED
```

### Where examples actually disappear

The loss is **at the contact layer, not at the feature layer**, and that is the opposite
of what Phase 16 predicted.

In the rally windows processed so far the project's own detector found
**46 contact events** — 33 of them graded CANDIDATE — where BFMD annotates
**104 hits**. Only **4** of those 104 sat within 15 frames of a
project candidate.

Two things follow, and they point in opposite directions:

- **Good news the probe did not predict.** Running the real pipeline yields
  **14 events with all 19 production features**. Phase 16's
  capability probe, fed BFMD's own annotations as observations, could reach only 9 of 19 —
  because BFMD has no racket layer and no homography. The project's own detectors supply
  both, so `court_geometry` and `shuttle_geometry` become measurable.
- **Bad news.** A complete feature vector is worth nothing without a label, and a label
  only attaches when a BFMD hit and a project contact event are the same event. Today
  that is 4 of 104.

## Per-class retention

| CLASS | SOURCE | VIDEO | ALIGNED | CONTACT | ATTRIBUTED | FEATURES | COMPLETE | BLOCKED | REVIEW | ELIGIBLE |
|---|---|---|---|---|---|---|---|---|---|---|
| clear    |   606 |   606 |       7 |       0 |          0 |        0 |        0 |       7 |      0 | 0 |
| drop     |   905 |   905 |       7 |       0 |          0 |        0 |        0 |       7 |      0 | 0 |
| smash    |  1354 |  1354 |      10 |       0 |          0 |        0 |        0 |      10 |      0 | 0 |
| drive    |   868 |   868 |       2 |       0 |          0 |        0 |        0 |       2 |      0 | 0 |
| lift     |  2098 |  2098 |      21 |       0 |          0 |        0 |        0 |      21 |      0 | 0 |
| net_shot |  2875 |  2875 |      32 |       3 |          3 |        3 |        2 |      32 |      0 | 0 |

`block` is reported separately at 919 shots and is
**not** mapped to DEFENCE. `DEFENCE_SOURCE_COVERAGE = NOT_ESTABLISHED`.

## Per-match retention

| MATCH | IDENTITY | RALLIES | DONE | FAIL | SHOTS | CONTACT | FEATURES | STATUS |
|---|---|---|---|---|---|---|---|---|
| KAPAL-API-Indonesia-Open-2025-Anders-Antonse | VERIFIED |   77 |    0 |   0 |   978 |    0 |    0 | NOT_STARTED |
| KAPAL-API-Indonesia-Open-2025-Chou-Tien-Chen | VERIFIED |   81 |    0 |   0 |  1001 |    0 |    0 | NOT_STARTED |
| KAPAL-API-Indonesia-Open-2025-Shi-Yu-Qi-CHN- | VERIFIED |  109 |    0 |   0 |  1070 |    0 |    0 | NOT_STARTED |
| PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN | VERIFIED |   70 |    0 |   0 |  1158 |    0 |    0 | NOT_STARTED |
| PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1- | VERIFIED |   65 |    7 |   0 |   718 |    2 |   28 | PARTIAL |
| PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1- | VERIFIED |   96 |    0 |   0 |  1137 |    0 |    0 | NOT_STARTED |
| VICTOR-China-Open-2025-Chou-Tien-Chen-TPE-6- | VERIFIED |   76 |    7 |   0 |   624 |    1 |   21 | PARTIAL |
| VICTOR-China-Open-2025-Shi-Yu-Qi-CHN-3-vs.-W | VERIFIED |  106 |    0 |   0 |   928 |    0 |    0 | NOT_STARTED |
| VICTOR-China-Open-2025-Wang-Zheng-Xing-CHN-v | VERIFIED |   75 |    0 |   0 |   680 |    0 |    0 | NOT_STARTED |
| YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE | VERIFIED |  113 |    0 |   0 |   920 |    0 |    0 | NOT_STARTED |
| YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1- | VERIFIED |   78 |    0 |   0 |   785 |    0 |    0 | NOT_STARTED |
| YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1- | VERIFIED |  112 |    0 |   0 |  1302 |    0 |    0 | NOT_STARTED |

## Failures, split by cause

```
PIPELINE failures          0   {}
INFRASTRUCTURE failures    0   {}
PURGED non-measurement     491
```

The purged entries were process-creation failures from an orphaned duplicate process. They are recorded in the checkpoint audit and are excluded from every pipeline failure count here.

### The known pipeline defect, documented and not fixed

```
reason   COURT_VALIDITY_INVARIANT
status   DOCUMENTED_NOT_FIXED
```

The fix would change a schema invariant, and changing one to make an external corpus process is the wrong justification. It is pre-existing: project clips flip court validity too.

## Checkpoint audit

```
VALID_PROCESSING_CHECKPOINT        14
RETRYABLE_CHECKPOINT               0
PURGED_NON_MEASUREMENT_CHECKPOINT  491
no bare rally_index anywhere       True
```

## Isolation

```
project corpus files    21 (baseline 20)
in-flight               ['upload_e8d9028460.jsonl']
leaked sessions         []
isolated                True
```

A rally currently being processed writes its records into the project corpus directory and is relocated when the subprocess exits. It is reported here rather than counted as a leak, and it is gone by the time the harness finishes that rally - which the harness verifies on EVERY rally.

## Determinism and immutability

```
records compared   11301
deterministic      True
DETERMINISM_FAILURE False
fingerprint mismatches 0
```

## Governance — read, not modified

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

BFMD is an external corpus annotated by its authors for their own task. It is not a registered reviewer of this project's footage, and attaching its annotation to a project event does not answer HUMAN_ANNOTATED.

```
TRAINING_EXECUTED = NO
FIT_CALLS = 0
ACTIVE_LABELS = ('SHOT_CANDIDATE',)
```
