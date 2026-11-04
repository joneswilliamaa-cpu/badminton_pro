# PHASE 5D - Split feasibility

Generated 2026-09-29T09:51:17.363602+00:00. **No split was created.** This measures what the existing split and the accepted windows allow.

The only existing split is badminton_dataset/unified/splits (video-level, BFMD only). Serve windows from ShuttleSet / FineBadminton have no partition yet.

| Partition | Smash | Drop | Clear | Drive | Lift | Net Shot | High Serve | Flick Serve | Low Serve |
|---|---|---|---|---|---|---|---|---|---|
| UNASSIGNED (serve sources) | 0 | 0 | 0 | 0 | 0 | 0 | 3 | 0 | 313 |
| test | 58 | 37 | 11 | 45 | 84 | 151 | 0 | 1 | 0 |
| train | 797 | 587 | 437 | 492 | 1247 | 1527 | 0 | 44 | 0 |
| unseen_video_test | 119 | 99 | 49 | 64 | 204 | 263 | 0 | 3 | 0 |
| val | 173 | 118 | 71 | 135 | 287 | 476 | 0 | 0 | 0 |

## Leakage

| Check | Result |
|---|---|
| video in two partitions (canonical sha) | none |
| match in two partitions | none |
| a serve video that is also a BFMD video | none |
| unseen-video test video anywhere else | none |

## Player overlap (reported, not rejected)

| Pair | Players shared | Names |
|---|---|---|
| train_val | 2 | anders antonsen, qi shi yu |
| train_test | 1 | anders antonsen |
| val_test | 2 | anders antonsen, wang xing zheng |
| unseen_vs_train | 2 | feng li shi, qi shi yu |
| serve_sources_vs_train | 2 | anders antonsen, chen chou tien |
| serve_sources_vs_test | 1 | anders antonsen |

New-match generalisation is testable; new-PLAYER generalisation is not supported wherever the same players appear on both sides.

## Can every class reach train, validation and test?

| Class | Independent matches |
|---|---|
| Smash | 12 |
| Drop | 12 |
| Clear | 12 |
| Drive | 12 |
| Lift | 12 |
| Net Shot | 12 |
| High Serve | 3 |
| Flick Serve | 10 |
| Low Serve | 30 |

Classes with fewer than 3 matches cannot have one match in each of train, validation and test: none. Classes present in the unseen-video test: {'lift': 204, 'drop': 99, 'net_shot': 263, 'clear': 49, 'smash': 119, 'drive': 64, 'flick_serve': 3} - any class absent there cannot be evaluated on unseen video.
