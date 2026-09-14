# BFMD → Project Candidate Dataset

Phase 20. Generated 2026-09-12T02:59:17.559697+00:00.

```
DECISION                    CORPUS_INCOMPLETE
DECISION ON COMPLETION      CORPUS_COMPLETE_GOVERNANCE_BLOCKED
DATASET_FINGERPRINT         a3177a91c98ab522908c33cae18ef51e…
TRAINING_ELIGIBLE           0
FIT_CALLS                   0
```

**This is the final MEASURED corpus, not final approved training data.** Those are
different things and the filename says so deliberately.

---

## Corpus state

```
rallies processed   41 / 1058   (3.88%)
matches             0 processed · 1 partial · 11 not started
measurement scope   SAMPLE_MEASUREMENT
```

| MATCH | STATUS | RALLIES | SHOTS | FEATURES |
|---|---|---|---|---|
| KAPAL-API-Indonesia-Open-2025-Anders-Antonse | NOT_STARTED |    0/77   |   978 |     0 |
| KAPAL-API-Indonesia-Open-2025-Chou-Tien-Chen | NOT_STARTED |    0/81   |  1001 |     0 |
| KAPAL-API-Indonesia-Open-2025-Shi-Yu-Qi-CHN- | NOT_STARTED |    0/109  |  1070 |     0 |
| PETRONAS-Malaysia-Open-2025-Kodai-Naraok-JPN | NOT_STARTED |    0/70   |  1158 |     0 |
| PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1- | NOT_STARTED |    0/65   |   718 |     0 |
| PETRONAS-Malaysia-Open-2025-Shi-Yu-Qi-CHN-1- | NOT_STARTED |    0/96   |  1137 |     0 |
| VICTOR-China-Open-2025-Chou-Tien-Chen-TPE-6- | PARTIAL     |   41/76   |   624 |   212 |
| VICTOR-China-Open-2025-Shi-Yu-Qi-CHN-3-vs.-W | NOT_STARTED |    0/106  |   928 |     0 |
| VICTOR-China-Open-2025-Wang-Zheng-Xing-CHN-v | NOT_STARTED |    0/75   |   680 |     0 |
| YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE | NOT_STARTED |    0/113  |   920 |     0 |
| YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1- | NOT_STARTED |    0/78   |   785 |     0 |
| YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1- | NOT_STARTED |    0/112  |  1302 |     0 |

Nothing is extrapolated from the processed rallies onto the rest. They were taken
cheapest-first, so they are deliberately not a random sample.

## Contact retention — measured

```
SOURCE_SHOTS                    357
PROJECT_CONTACT_EXACT           31
PROJECT_CONTACT_WITHIN_WINDOW   137
PROJECT_EVENT_AMBIGUOUS         32
TEMPORAL_MISMATCH               123
NO_NEARBY_PROJECT_EVENT         10
correspondence                  0.4706
SMALL_SAMPLE                    False
```

The production matching window stays at 15 frames. The
90-frame diagnostic span is audit-only and cannot create a
production match — a test enforces that rather than a comment asserting it.

## Feature retention — measured

```
FEATURE_RECORDS      212
FEATURE_COMPLETE     44   (all 19 production features)
FEATURE_PARTIAL      122
FEATURE_UNAVAILABLE  46
```

Every complete vector uses `stroke_feature_schema/1` unchanged:
**True**. Pose features keep their own
version and are not concatenated into the production vector.

A feature the layer did not measure is absent from the vector. It is never present holding 0, because a zero is a measurement and an absence is not.

## Class retention

| CLASS | COUNT | SHARE | COMPLETE FEATURES | CONTACT |
|---|---|---|---|---|
| clear    |   606 |   5.36% |        1 |       4 |
| drop     |   905 |   8.01% |        2 |       8 |
| smash    |  1354 |  11.98% |        8 |      17 |
| drive    |   868 |   7.68% |        6 |      10 |
| lift     |  2098 |  18.56% |        8 |      29 |
| net_shot |  2875 |  25.44% |        9 |      47 |

```
block    919   mapped_to_defence: False
DEFENCE  NOT_ESTABLISHED
```

## Integrity

```
duplicate event frames    0
colliding outputs         0
orphan records            0
project corpus leaks      0
DATASET_NONDETERMINISM    False
```

## Failure accounting

```
PIPELINE_FAILURE            0   {}
INFRASTRUCTURE_FAILURE      0
PURGED_NON_MEASUREMENT      491
RETRYABLE                   0
```

The 491 purged entries remain exactly 491 and remain outside every pipeline-failure count.

## The decision, and the one that follows it

```
today                CORPUS_INCOMPLETE
on completion        CORPUS_COMPLETE_GOVERNANCE_BLOCKED
```

Finishing the remaining 1017 rallies changes
`CORPUS_INCOMPLETE` to `CORPUS_COMPLETE_GOVERNANCE_BLOCKED`. It does not reach
`FREEZE_READY`, because 2 of the blockers are domain decisions
that no amount of processing touches: LABEL_MAPPING_APPROVED, GOVERNANCE_PERMITS_TRAINING.

See `BFMD_GOVERNANCE_HANDOFF.md` for what each requires.
