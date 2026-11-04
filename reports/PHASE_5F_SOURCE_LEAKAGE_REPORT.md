# PHASE 5F - Source leakage

Generated 2026-10-01T05:12:42.462234+00:00. Target = SOURCE (BFMD vs ShuttleSet), never stroke class. Diagnostic logistic regression on window-mean features, out-of-fold, folds grouped by video (and separately by match).

> **NOT_READY_FOR_SPLIT.**
> - BLOCKER 1 (rally/event equivalence): **FAIL** - rebuild incomplete: 7597 pending, 0 failed of 7739
> - BLOCKER 2 (source independence, pre-registered G1+G2): **FAIL** - G1 coverage: ['smash', 'drop', 'clear', 'drive', 'lift', 'net_shot', 'high_serve', 'flick_serve', 'low_serve'] lack >= 2 domains with >= 30 windows from >= 3 matches; G2 association: Cramer's V 1.0000 >= 0.5

| Diagnostic | n (BFMD / ShuttleSet) | groups | AUC | balanced accuracy | confusion |
|---|---|---|---|---|---|
| pooled over shared classes, grouped by video | - | - | INSUFFICIENT | - | - |
| pooled over shared classes, grouped by match | - | - | INSUFFICIENT | - | - |
| player-matched (anders antonsen, chen chou tien) | - | - | INSUFFICIENT | - | - |
| frame-rate-matched (30 fps) | - | - | INSUFFICIENT | - | - |
| serves: BFMD generic vs ShuttleSet Low (Phase 5E test) | 129 / 313 | 12 / 30 | 0.8733 | 0.8011 | [[95, 34], [42, 271]] |

Video and match are the same grouping in this corpus: True.

Camera/source-matched subset: NOT_AVAILABLE - no tournament broadcast is shared between the domains (BFMD ['2025'], ShuttleSet ['2018', '2019', '2020', '2021']) and every video is 1280x720, so no camera/source-matched subset exists beyond resolution

**How to read this.** These AUCs measure whether the two DOMAINS (camera, era, broadcaster, players) can be told apart through the same pipeline - they are expected to stay high, because the footage really differs. Under the owner's pre-registered gate they are reported, not gating: what decides Blocker 2 is whether a class can be identified by its domain (G1 coverage + G2 association). Any explanation of WHY the domains separate (camera placement, player composition) remains an inference, not a measured cause.
