# PHASE 5G - Contact validation

Rule AUTO_CONTACT_V1, gate pre-registered (sha256 `9a9d7fa9df83ed3833067a8761fe66b8b4c2167116d63c7349d1e06b39d72d85`) before evaluation: PASS iff at least 90% of reference contacts receive an estimate within +-3 frames (the project's CONTACT_TOL), counting a missing estimate as a miss. Reported per class; the gate is on all reference events.

> **FAIL** (interim: 7624 BFMD events still await per-event perception)

Reference: BFMD human-annotated contacts (independent of the estimator). The estimator searched a window CENTRED on the true contact - an optimistic condition; a FineBadminton span search is harder.

| Scope | n | with estimate | failure % | median err | MAE | P90 |err| | within 1 % | within 3 % | within 5 % |
|---|---|---|---|---|---|---|---|---|---|
| ALL | 1151 | 635 | 44.83 | 1 | 5.269 | 13 | 12.86 | 28.5 | 35.53 |
| clear | 26 | 15 | 42.31 | -4 | 4.933 | 6 | 0.0 | 11.54 | 46.15 |
| drive | 46 | 23 | 50.0 | -1 | 5.739 | 12 | 15.22 | 23.91 | 28.26 |
| drop | 39 | 24 | 38.46 | 3.0 | 5.333 | 11 | 10.26 | 23.08 | 43.59 |
| flick_serve | 58 | 44 | 24.14 | 3.0 | 2.705 | 5 | 25.86 | 60.34 | 68.97 |
| generic_serve_control | 540 | 283 | 47.59 | 2 | 5.269 | 14 | 14.63 | 29.63 | 34.07 |
| lift | 110 | 67 | 39.09 | -3 | 5.209 | 11 | 5.45 | 27.27 | 40.91 |
| net_shot | 279 | 144 | 48.39 | -1.0 | 6.271 | 13 | 10.39 | 20.79 | 25.45 |
| smash | 53 | 35 | 33.96 | 0 | 4.286 | 10 | 15.09 | 41.51 | 50.94 |

ShuttleSet 'verified' contacts, for information only: {'n': 313, 'with_estimate': 313, 'failure_rate_pct': 0.0, 'median_signed_error': 1, 'mean_absolute_error': 1.834, 'p90_absolute_error': 3, 'within_1_pct': 37.7, 'within_3_pct': 100.0, 'within_5_pct': 100.0, 'note': 'CIRCULAR - these contacts were accepted because this estimator agreed within +-3; agreement is guaranteed by construction and says nothing about accuracy'}

Consequence: no FineBadminton event receives an automatic contact; contacts can only come from human marks.

FineBadminton ladder: {'RAW_ANNOTATIONS': 20757, 'MAPPED_ANNOTATIONS': 10867, 'MAPPED_INDEPENDENT (not on twin videos)': 9584, 'CONTACT_VALIDATED': 0, 'PERCEPTION_PROCESSED (pilot, feasibility only)': 8, 'FEATURE_READY': 0}
