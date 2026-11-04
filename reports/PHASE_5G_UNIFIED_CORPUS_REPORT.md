# PHASE 5G - Unified multi-source corpus

Generated 2026-10-02T16:40:59.081490+00:00. NO TRAINING, NO SPLITS.

> **FINAL_STATUS: NOT_READY_FOR_TRAINING** (technical: NOT_TECHNICALLY_READY; rights: LICENSE_BLOCKED)

## Final table

| CLASS | SOURCE A | FINEBADMINTON | SOURCE C | COMBINED | VIDEOS | MATCHES | PLAYERS |
|---|---|---|---|---|---|---|---|
| Smash | 17 | 0 | 0 | 17 | 7 | 7 | 7 |
| Drop | 7 | 0 | 0 | 7 | 5 | 5 | 5 |
| Clear | 2 | 0 | 0 | 2 | 1 | 1 | 2 |
| Drive | 9 | 0 | 0 | 9 | 5 | 5 | 6 |
| Lift | 19 | 0 | 0 | 19 | 10 | 10 | 9 |
| Net Shot | 38 | 0 | 0 | 38 | 11 | 11 | 9 |
| High Serve | 3 | 0 | 0 | 3 | 3 | 3 | 6 |
| Flick Serve | 28 | 0 | 0 | 28 | 5 | 5 | 7 |
| Low Serve | 313 | 0 | 0 | 313 | 30 | 30 | 26 |

TOTAL FEATURE-READY: 436

## Baseline comparison (Phase 5E)

| Class | Phase 5E | Source A | FineBadminton | Source C | Combined |
|---|---|---|---|---|---|
| Smash | 426 | 17 | 0 | 0 | 17 |
| Drop | 213 | 7 | 0 | 0 | 7 |
| Clear | 249 | 2 | 0 | 0 | 2 |
| Drive | 256 | 9 | 0 | 0 | 9 |
| Lift | 756 | 19 | 0 | 0 | 19 |
| Net Shot | 942 | 38 | 0 | 0 | 38 |
| High Serve | 3 | 3 | 0 | 0 | 3 |
| Flick Serve | 28 | 28 | 0 | 0 | 28 |
| Low Serve | 313 | 313 | 0 | 0 | 313 |

## Decision summary

1. Before combining (Source A, the Phase 5F corpus without the ShuttleSet strokes): 436
2. From FineBadminton: 0 (its automatic contact rule failed the pre-registered gate and no human contacts exist)
3. From Source C (ShuttleSet strokes): 0 - PARTIAL, perception still running
4. Total feature-ready: 436
5. Smash 17; Drop 7; Clear 2; Drive 9; Lift 19; Net Shot 38; High Serve 3; Flick Serve 28; Low Serve 313
6. Clear (2)
7. No - 0 FineBadminton High Serves are feature-ready (228 explicit labels await human contact marks)
8. No - FineBadminton has 0 explicit flick serves
9. No - FineBadminton short serve -> Low Serve is an unverified mapping and no contact is validated
10. Cramer's V 1.0 against the pre-registered limit 0.5 (Phase 5E class-matched AUC 0.8024; pooled grouped source AUC now INSUFFICIENT). The gate FAIL
11. Video leakage 0
12. Match leakage 0
13. 42
14. 42
15. 33
16. 0 duplicates in the combined corpus; 2395 FineBadminton events on broadcast-twin videos (marked, not counted)
17. NOT_TECHNICALLY_READY - failing technical gates: source_leakage_gate_passes, class_coverage_acceptable, unseen_video_strategy_defined, phase5f_complete
18. No - every source is LICENSE_BLOCKED
19. No - splits are allowed only after every gate passes
20. No

## Output

```
PHASE 5G — UNIFIED CORPUS
==========================

SOURCE A FEATURE-READY: 436
FINEBADMINTON FEATURE-READY: 0
SOURCE C FEATURE-READY: 0 (partial: 2100 pending perception)
TOTAL FEATURE-READY: 436

CLASS COUNTS:
Smash: 17
Drop: 7
Clear: 2
Drive: 9
Lift: 19
Net Shot: 38
High Serve: 3
Flick Serve: 28
Low Serve: 313

UNIQUE VIDEOS: 42
UNIQUE MATCHES: 42
UNIQUE PLAYERS: 33

DUPLICATES: 0 in the combined corpus
BROADCAST TWINS: 9 FineBadminton videos (= ShuttleSet); 2395 of their events marked

VIDEO LEAKAGE: 0
MATCH LEAKAGE: 0
PLAYER OVERLAP: {'train_val': 2, 'train_test': 1, 'val_test': 2, 'unseen_vs_train': 2, 'serve_sources_vs_bfmd': 2}

SOURCE LEAKAGE AUC: INSUFFICIENT (pooled BFMD vs ShuttleSet over shared classes, grouped by video; reported - the pre-registered gate is G1 + Cramer's V)
CRAMER'S V: 1.0 (pre-registered limit 0.5) -> source gate FAIL

CONTACT VALIDATION: automatic rule AUTO_CONTACT_V1 FAIL (28.5% within +-3, gate >= 90%); counted windows with an evidence-validated contact: ALL
FEATURE QC: PASS

TECHNICAL STATUS: NOT_TECHNICALLY_READY
RIGHTS STATUS: LICENSE_BLOCKED

SPLITS CREATED: NO
TRAINING PERFORMED: NO

FINAL STATUS: NOT_READY_FOR_TRAINING

NEXT ACTION: STOP - failing gates: source_leakage_gate_passes, class_coverage_acceptable, unseen_video_strategy_defined, phase5f_complete. To move: (1) let Phase 5F finish and re-run this audit; (2) human work: High Serve contact marks (high_serve_contact_app.py, 249 incl. 228 FineBadminton), BFMD serve-subtype review for Low Serve (serve_review_app.py, 918), and a Flick Serve second source; (3) a rights decision - every source is LICENSE_BLOCKED
```
