# ATTRIBUTION CORPUS AUDIT

## Exact corpus size

| quantity | value |
|---|---|
| candidate rows | 11,984 |
| physical events (incidents) | 605 |
| packets | 48 |
| clips | 7 |
| reviewers | 1 |
| independent HUMAN reviewers | 0 |
| annotations | 48 |
| settled labels | 21 |

## The four assertions, checked rather than assumed

| assertion | result |
|---|---|
| every packet belongs to exactly one event | PASS |
| every event belongs to exactly one clip | PASS |
| no event crosses splits | PASS — a single DEVELOPMENT split exists; cross-split findings: 0 |
| no duplicate event counted twice | PASS — 0 duplicates dropped by the metric layer |

`assert_one_incident_one_group` reported **0** problems over 605 events.

## Packets per clip

| clip | content class | packets | incidents |
|---|---|---|---|
| `night_portrait` | BADMINTON | 2 | 25 |
| `video1_kff` | BADMINTON | 9 | 100 |
| `video21_amateur` | NEGATIVE_CONTROL | 0 | 46 |
| `video2_edwin` | BADMINTON | 13 | 228 |
| `video3_usopen` | BADMINTON | 4 | 52 |
| `video4_allindia` | BADMINTON | 12 | 93 |
| `video5_lindan` | BADMINTON | 8 | 61 |

## A harness defect found and fixed BEFORE any label was written

The packet renderer originally seeked with `POS_MSEC = (start_sec + frame_index / fps)`. The capture's `frame_index` is **already absolute in the source video** - `video2_edwin` starts at 300 s / 60 fps and its first row is frame 18000 - so the offset was added twice and every packet for the five clips with a non-zero start was drawn **300 seconds late**, over whatever was on screen at that later moment.

The first labelling pass on those images produced a confident and completely false finding: that the racket detector fires on advertising boards and players' legs. It does not. Those labels were discarded, the renderer now seeks by absolute frame with a read-back check, and a range assertion refuses to draw a frame outside the captured window. **Both guards are in the code path, not in a comment**, because the failure was silent and produced plausible-looking output.

## Leakage checks run

| check | findings | worst severity |
|---|---|---|
| `BYTE_IDENTICAL_FILE` | 0 | — |
| `PIXEL_DUPLICATE` | 0 | — |
| `PERCEPTUAL_NEAR_DUPLICATE` | 0 | — |
| `FILENAME_VARIANT` | 1 | INFO |
| `SAME_SOURCE_FRAME_DIFFERENT_EXPORT` | 0 | — |
| `OVERLAPPING_TEMPORAL_WINDOW` | 1 | INFO |
| `PHYSICAL_EVENT_CROSSES_SPLITS` | 0 | — |
| `SAME_INCIDENT_IN_MULTIPLE_STRATA` | 0 | — |
| `CLIP_PRESENT_IN_TWO_SPLITS` | 0 | — |
| `SELECTION_HISTORY_CONTAMINATION` | 7 | CRITICAL |

Detail in `ATTRIBUTION_LEAKAGE_AUDIT.md`.
