# PHASE 5H - Multi-source production corpus

Generated 2026-10-02T17:15:38.103136+00:00. NO SPLITS, NO TRAINING.

> **FINAL STATUS: NOT_READY_FOR_SPLIT** (technical: NOT_TECHNICALLY_READY; rights: LICENSE_BLOCKED)

## Class distribution

| CLASS | SOURCE A | SOURCE B | SOURCE C | FINEBADMINTON | TOTAL | VIDEOS | MATCHES | PLAYERS |
|---|---|---|---|---|---|---|---|---|
| Smash | 17 | 0 | 0 | 0 | 17 | 7 | 7 | 7 |
| Drop | 7 | 0 | 0 | 0 | 7 | 5 | 5 | 5 |
| Clear | 2 | 0 | 0 | 0 | 2 | 1 | 1 | 2 |
| Drive | 9 | 0 | 0 | 0 | 9 | 5 | 5 | 6 |
| Lift | 19 | 0 | 0 | 0 | 19 | 10 | 10 | 9 |
| Net Shot | 38 | 0 | 0 | 0 | 38 | 11 | 11 | 9 |
| High Serve | 3 | 0 | 0 | 0 | 3 | 3 | 3 | 6 |
| Flick Serve | 28 | 0 | 0 | 0 | 28 | 5 | 5 | 7 |
| Low Serve | 313 | 0 | 0 | 0 | 313 | 30 | 30 | 26 |

## Baseline (Phase 5E/5F as last audited) vs now

Baseline quoted by the brief: Smash 426, Drop 213, Clear 249, Drive 256, Lift 756, Net Shot 942, High 3, Flick 28, Low 313. The numbers above come from the CURRENT Phase 5F artifacts; while Phase 5F is incomplete they are partial.

## Output

```
PHASE 5H — MULTI-SOURCE PRODUCTION CORPUS
===========================================

SOURCE A FEATURE-READY: 436
SOURCE B FEATURE-READY: 0 (partial: 2100 pending perception)
SOURCE C FEATURE-READY: 0 (no source admitted)
FINEBADMINTON FEATURE-READY: 0 (REFERENCE_ONLY)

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

SOURCE COVERAGE: Smash: A, Drop: A, Clear: A, Drive: A, Lift: A, Net Shot: A, High Serve: A, Flick Serve: A, Low Serve: A

Cramér's V: 1.0 (frozen gate: class x source domain < 0.5 -> FAIL); class x Source A/B: None
Source leakage AUC: INSUFFICIENT (diagnostic only)

VIDEO LEAKAGE: 0
MATCH LEAKAGE: 0
PLAYER OVERLAP: {'train_val': 2, 'train_test': 1, 'val_test': 2, 'unseen_vs_train': 2, 'serve_sources_vs_bfmd': 2}

UNIQUE VIDEOS: 42
UNIQUE MATCHES: 42
UNIQUE PLAYERS: 33

DUPLICATES: 0 in the unified corpus
BROADCAST TWINS: 9 FineBadminton videos = ShuttleSet (2395 FineBadminton events marked, none counted)

CONTACT VALIDATION: every counted window evidence-validated: True; automatic FineBadminton rule FAIL (28.5% within +-3, gate >= 90%)
FEATURE QC: PASS

TECHNICAL STATUS: NOT_TECHNICALLY_READY
RIGHTS STATUS: LICENSE_BLOCKED

SPLITS CREATED: NO
TRAINING PERFORMED: NO

FINAL STATUS: NOT_READY_FOR_SPLIT

NEXT ACTION: STOP. (1) let the Phase 5F GPU work finish (rebuild 3554/7739, then the ShuttleSet acquisition) and re-run this audit; (2) owner decision on the open incident(s): outputs/phase5f/INCIDENT_phase5e_fingerprint_overwrite.json; (3) human annotation for the serve classes: High Serve contacts (high_serve_contact_app.py, 249 queued) and BFMD serve-subtype review for Low Serve (serve_review_app.py, 918 queued); Flick Serve has no admissible second source; (4) held-out video for the classes with NO_UNSEEN_VIDEO_EVALUATION (needs new source video; nothing may be moved into the unseen set); (5) a project rights decision - every source is LICENSE_BLOCKED
```
