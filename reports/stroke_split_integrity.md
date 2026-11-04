# Stroke split integrity

Generated 2026-09-22T06:56:05 by `scripts/create_stroke_splits.py`.

**Split unit: MATCH.** frames from one match are near-duplicates; a frame-level split measures memorisation of a match, not recognition of a stroke

Source identity: AVAILABLE - BFMD hit_inferred files are one file per match, each carrying match_name


## Per split

| Split | Matches | Annotations | Extracted frames | Distinct labels |
| --- | --- | --- | --- | --- |
| train | 8 | 7521 | 6601 | 12 |
| val | 2 | 1998 | 1998 | 12 |
| test | 2 | 1782 | 1782 | 12 |

## Source overlap

| Pair | Shared matches |
| --- | --- |
| train_and_val | 0 |
| test_and_train | 0 |
| test_and_val | 0 |

**SPLIT_INTEGRITY = ESTABLISHED**


## Class coverage

| Class | Train | Val | Test | Matches | In all splits | Test is zero |
| --- | --- | --- | --- | --- | --- | --- |
| `smash` | 944 | 204 | 206 | 12 | yes | no |
| `drop` | 581 | 132 | 192 | 12 | yes | no |
| `clear` | 298 | 84 | 224 | 12 | yes | no |
| `drive` | 600 | 162 | 106 | 12 | yes | no |
| `lift` | 1386 | 344 | 368 | 12 | yes | no |
| `net_shot` | 1940 | 606 | 329 | 12 | yes | no |
| `high_serve` | 0 | 0 | 0 | 0 | **no** | **yes** |
| `flick_serve` | 55 | 9 | 21 | 12 | yes | no |
| `low_serve` | 0 | 0 | 0 | 0 | **no** | **yes** |

**CLASS_COVERAGE_STATUS = EVALUATION_LIMITED**

high_serve and low_serve have zero instances in every corpus, so no split can contain them. This is not a split defect; it is the section 4 gate failure appearing again downstream.


## Excluded matches

None.

