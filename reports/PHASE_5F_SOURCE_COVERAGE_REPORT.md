# PHASE 5F - Source / class coverage

Generated 2026-10-01T05:12:42.462234+00:00.

> **NOT_READY_FOR_SPLIT.**
> - BLOCKER 1 (rally/event equivalence): **FAIL** - rebuild incomplete: 7597 pending, 0 failed of 7739
> - BLOCKER 2 (source independence, pre-registered G1+G2): **FAIL** - G1 coverage: ['smash', 'drop', 'clear', 'drive', 'lift', 'net_shot', 'high_serve', 'flick_serve', 'low_serve'] lack >= 2 domains with >= 30 windows from >= 3 matches; G2 association: Cramer's V 1.0000 >= 0.5

Gate (pre-registered by the repository owner, sha256 `dd58dc1237f381d1dd8a71e5b6f427a13473ea30aeeac1b489ecae35a2c9816c`): G1 every class has >= 2 source domains with >= 30 windows from >= 3 matches each; G2 Cramer's V (class x domain) < 0.5.

| Class | BFMD | ShuttleSet | BadmintonDB | Other | G1 |
|---|---|---|---|---|---|
| Smash | VERIFIED 17 | CANDIDATE  | CANDIDATE  | NOT_AVAILABLE  | FAIL |
| Drop | VERIFIED 7 | CANDIDATE  | CANDIDATE  | NOT_AVAILABLE  | FAIL |
| Clear | VERIFIED 2 | CANDIDATE  | CANDIDATE  | NOT_AVAILABLE  | FAIL |
| Drive | VERIFIED 9 | CANDIDATE  | CANDIDATE  | NOT_AVAILABLE  | FAIL |
| Lift | VERIFIED 19 | CANDIDATE  | CANDIDATE  | NOT_AVAILABLE  | FAIL |
| Net Shot | VERIFIED 38 | CANDIDATE  | CANDIDATE  | NOT_AVAILABLE  | FAIL |
| High Serve | NOT_AVAILABLE  | VERIFIED 3 | NOT_AVAILABLE  | CANDIDATE  | FAIL |
| Flick Serve | VERIFIED 28 | NOT_AVAILABLE  | CANDIDATE  | NOT_AVAILABLE  | FAIL |
| Low Serve | CANDIDATE  | VERIFIED 313 | NOT_AVAILABLE  | NOT_AVAILABLE  | FAIL |

Cell notes:

- Smash / ShuttleSet: CANDIDATE - sampled (350/class, 36 aligned matches); per-event perception queued after the rebuild
- Smash / BadmintonDB: CANDIDATE - CLASSIFIED labels on 9 local videos, but ONE player pair, alignment REVIEW 9/9 and no contact frame
- Smash / Other: NOT_AVAILABLE - no approved label mapping for its non-serve vocabulary in config/stroke_attribute_schema.json; no approved label mapping for its non-serve vocabulary
- Drop / ShuttleSet: CANDIDATE - sampled (350/class, 36 aligned matches); per-event perception queued after the rebuild
- Drop / BadmintonDB: CANDIDATE - CLASSIFIED labels on 9 local videos, but ONE player pair, alignment REVIEW 9/9 and no contact frame
- Drop / Other: NOT_AVAILABLE - no approved label mapping for its non-serve vocabulary in config/stroke_attribute_schema.json; no approved label mapping for its non-serve vocabulary
- Clear / ShuttleSet: CANDIDATE - sampled (350/class, 36 aligned matches); per-event perception queued after the rebuild
- Clear / BadmintonDB: CANDIDATE - CLASSIFIED labels on 9 local videos, but ONE player pair, alignment REVIEW 9/9 and no contact frame
- Clear / Other: NOT_AVAILABLE - no approved label mapping for its non-serve vocabulary in config/stroke_attribute_schema.json; no approved label mapping for its non-serve vocabulary
- Drive / ShuttleSet: CANDIDATE - sampled (350/class, 36 aligned matches); per-event perception queued after the rebuild
- Drive / BadmintonDB: CANDIDATE - CLASSIFIED labels on 9 local videos, but ONE player pair, alignment REVIEW 9/9 and no contact frame
- Drive / Other: NOT_AVAILABLE - no approved label mapping for its non-serve vocabulary in config/stroke_attribute_schema.json; no approved label mapping for its non-serve vocabulary
- Lift / ShuttleSet: CANDIDATE - sampled (350/class, 36 aligned matches); per-event perception queued after the rebuild
- Lift / BadmintonDB: CANDIDATE - CLASSIFIED labels on 9 local videos, but ONE player pair, alignment REVIEW 9/9 and no contact frame
- Lift / Other: NOT_AVAILABLE - no approved label mapping for its non-serve vocabulary in config/stroke_attribute_schema.json; no approved label mapping for its non-serve vocabulary
- Net Shot / ShuttleSet: CANDIDATE - sampled (350/class, 36 aligned matches); per-event perception queued after the rebuild
- Net Shot / BadmintonDB: CANDIDATE - CLASSIFIED labels on 9 local videos, but ONE player pair, alignment REVIEW 9/9 and no contact frame
- Net Shot / Other: NOT_AVAILABLE - no approved label mapping for its non-serve vocabulary in config/stroke_attribute_schema.json; no approved label mapping for its non-serve vocabulary
- High Serve / BFMD: NOT_AVAILABLE - no subtype label, and 0 of 833 generic serves propose high (Phase 5A)
- High Serve / BadmintonDB: NOT_AVAILABLE - generic Serve only
- High Serve / Other: CANDIDATE - 228 explicit high serves (249 with the Zenodo 21) await human contact marks (high_serve_contact_app.py); 0 confirmed; 21 explicit High Serve, human contact required; < 30 even if all pass
- Flick Serve / ShuttleSet: NOT_AVAILABLE - ShuttleSet's long serve covers high AND flick (REVIEW_REQUIRED); no flick label exists
- Flick Serve / BadmintonDB: CANDIDATE - 45 explicit Flick-Serve on 9 videos of ONE player pair (Ginting-Momota); alignment REVIEW 9/9 and no contact frame (StrokeBegin/End only) -> needs alignment resolution + human contact
- Flick Serve / Other: NOT_AVAILABLE - flick appears only as the contradictory 'high+flick' label
- Low Serve / BFMD: CANDIDATE - 918 BFMD serves (833 generic + 85 flick-labelled hits) await the serve-subtype human review (serve_review_app.py); 0 reviewed. Phase 5A measured the generic ones as short serves, which is evidence for review, never a label
- Low Serve / BadmintonDB: NOT_AVAILABLE - generic Serve only
- Low Serve / Other: NOT_AVAILABLE - 'short serve' is undocumented (REVIEW_REQUIRED)

## G2 - class x domain association

Cramer's V = **1.0** (chi2 436.0, n 436, 9 classes x 2 domains). Table: {'clear': {'BFMD': 2}, 'drive': {'BFMD': 9}, 'drop': {'BFMD': 7}, 'flick_serve': {'BFMD': 28}, 'high_serve': {'ShuttleSet': 3}, 'lift': {'BFMD': 19}, 'low_serve': {'ShuttleSet': 313}, 'net_shot': {'BFMD': 38}, 'smash': {'BFMD': 17}}

## Windows per class and domain

| Class | BFMD | ShuttleSet | BadmintonDB | FineBadminton-20K | Fine-Badminton | other |
|---|---|---|---|---|---|---|
| Smash | 17 / 7m | 0 / 0m | 0 / 0m | 0 / 0m | 0 / 0m | 0 / 0m |
| Drop | 7 / 5m | 0 / 0m | 0 / 0m | 0 / 0m | 0 / 0m | 0 / 0m |
| Clear | 2 / 1m | 0 / 0m | 0 / 0m | 0 / 0m | 0 / 0m | 0 / 0m |
| Drive | 9 / 5m | 0 / 0m | 0 / 0m | 0 / 0m | 0 / 0m | 0 / 0m |
| Lift | 19 / 10m | 0 / 0m | 0 / 0m | 0 / 0m | 0 / 0m | 0 / 0m |
| Net Shot | 38 / 11m | 0 / 0m | 0 / 0m | 0 / 0m | 0 / 0m | 0 / 0m |
| High Serve | 0 / 0m | 3 / 3m | 0 / 0m | 0 / 0m | 0 / 0m | 0 / 0m |
| Flick Serve | 28 / 5m | 0 / 0m | 0 / 0m | 0 / 0m | 0 / 0m | 0 / 0m |
| Low Serve | 0 / 0m | 313 / 30m | 0 / 0m | 0 / 0m | 0 / 0m | 0 / 0m |
