# External validation leakage report

Generated 2026-10-03T13:48 from `outputs/external_validation/`, `validation_external/` and `models/frozen_external_validation/`. Label: **EXPERIMENTAL_EXTERNAL_VALIDATION** - not production validation; production readiness stays with the production gates.

## Summary

| check | result |
|---|---|
| project videos compared | 105 (training-corpus videos among them: 42); 1870 short clips hash-checked |
| exact duplicates (sha256) | 0 |
| content duplicates (perceptual) | 0 |
| suspected partial overlaps | 0 |
| known broadcast twins | 0 |
| match-identity overlap | 0 |
| player overlap (reported, not rejected) | 3 |
| duplicates between candidates | 4 |
| partial footage overlap between kept candidates | 0 (600 ordered pairs checked; too short to judge as a reference: EV-C02) |
| accepted videos | 25 |
| rejected videos | 4 |

Perceptual method: reference keyframes vs candidate frames at 2 fps, 256-bit dHash, coherent segments >= 15s; duplicate at >= 50% coverage. Limits: VideoBadminton clips (seconds long) are checked by exact hash only; a re-edit that mirrors/crops the picture is not detected.

Calibration of the perceptual check before use: three known sub-clip pairs were detected as DUPLICATE_CONTENT (coverage 0.73-0.94); two same-venue different-match BFMD controls and an unrelated pair came out CLEAN.

## Accepted

- **EV-A01** (group A) - previously referenced in outputs/ (2 files) - not in any training artifact
- **EV-A02** (group A) - previously referenced in outputs/ (2 files) - not in any training artifact
- **EV-A03** (group A) - previously referenced in outputs/ (2 files) - not in any training artifact
- **EV-A04** (group A) - player overlap with the training corpus: chen chou tien; previously referenced in outputs/ (2 files) - not in any training artifact
- **EV-A05** (group A) - player overlap with the training corpus: axelsen viktor; previously referenced in outputs/ (2 files) - not in any training artifact
- **EV-A06** (group A) - player overlap with the training corpus: kento momota; previously referenced in outputs/ (2 files) - not in any training artifact
- **EV-A07** (group A) - previously referenced in outputs/ (2 files) - not in any training artifact
- **EV-A08** (group A)
- **EV-A09** (group A) - previously referenced in outputs/ (2 files) - not in any training artifact
- **EV-A10** (group A) - previously referenced in outputs/ (2 files) - not in any training artifact
- **EV-A11** (group A) - previously referenced in outputs/ (12 files) - not in any training artifact
- **EV-A12** (group A) - previously referenced in outputs/ (3 files) - not in any training artifact
- **EV-B01** (group B) - previously referenced in outputs/ (20 files) - not in any training artifact
- **EV-B02** (group B)
- **EV-B03** (group B) - previously referenced in outputs/ (2 files) - not in any training artifact
- **EV-B06-1** (group B)
- **EV-B06-2** (group B)
- **EV-B06-3** (group B)
- **EV-B06-4** (group B)
- **EV-B06-5** (group B)
- **EV-B06-6** (group B)
- **EV-B06-7** (group B)
- **EV-C01** (group C) - previously referenced in outputs/ (20 files) - not in any training artifact
- **EV-C02** (group C) - previously referenced in outputs/ (20 files) - not in any training artifact
- **EV-C03** (group C) - previously referenced in outputs/ (4 files) - not in any training artifact

## Rejected (never silently removed)

- **EV-B04**: DUPLICATE_OF_CANDIDATE EV-B01 (identical bytes)
- **EV-B05**: DUPLICATE_OF_CANDIDATE EV-A11 (identical bytes)
- **EV-C04**: DUPLICATE_OF_CANDIDATE EV-C01 (content of EV-C01 (coverage 0.94))
- **EV-C05**: DUPLICATE_OF_CANDIDATE EV-A11 (content of EV-A11 (coverage 0.73))

## Per-video findings

### EV-A01 - ACCEPTED

| check | finding |
|---|---|
| 1 exact duplicate | none |
| 2 content overlap | none |
| 3 filename duplicate | none |
| 4 match identity | none |
| 5 player overlap | none |
| 6 known broadcast twin | no |
| 7 previously processed | outputs/phase5c/high_serve/rejected.jsonl; outputs/phase5e/video_identity.json |
| 8 feature artifacts | no |
| 9 event ids | none |
| 10 model-selection data | no |
| excluded time ranges (s) | none |

### EV-A02 - ACCEPTED

| check | finding |
|---|---|
| 1 exact duplicate | none |
| 2 content overlap | none |
| 3 filename duplicate | none |
| 4 match identity | none |
| 5 player overlap | none |
| 6 known broadcast twin | no |
| 7 previously processed | outputs/phase5c/high_serve/rejected.jsonl; outputs/phase5e/video_identity.json |
| 8 feature artifacts | no |
| 9 event ids | none |
| 10 model-selection data | no |
| excluded time ranges (s) | none |

### EV-A03 - ACCEPTED

| check | finding |
|---|---|
| 1 exact duplicate | none |
| 2 content overlap | none |
| 3 filename duplicate | none |
| 4 match identity | none |
| 5 player overlap | none |
| 6 known broadcast twin | no |
| 7 previously processed | outputs/phase5c/high_serve/rejected.jsonl; outputs/phase5e/video_identity.json |
| 8 feature artifacts | no |
| 9 event ids | none |
| 10 model-selection data | no |
| excluded time ranges (s) | none |

### EV-A04 - ACCEPTED

| check | finding |
|---|---|
| 1 exact duplicate | none |
| 2 content overlap | none |
| 3 filename duplicate | none |
| 4 match identity | none |
| 5 player overlap | chen chou tien |
| 6 known broadcast twin | no |
| 7 previously processed | outputs/phase5c/high_serve/rejected.jsonl; outputs/phase5e/video_identity.json |
| 8 feature artifacts | no |
| 9 event ids | none |
| 10 model-selection data | no |
| excluded time ranges (s) | none |

### EV-A05 - ACCEPTED

| check | finding |
|---|---|
| 1 exact duplicate | none |
| 2 content overlap | none |
| 3 filename duplicate | none |
| 4 match identity | none |
| 5 player overlap | axelsen viktor |
| 6 known broadcast twin | no |
| 7 previously processed | outputs/phase5c/high_serve/rejected.jsonl; outputs/phase5e/video_identity.json |
| 8 feature artifacts | no |
| 9 event ids | none |
| 10 model-selection data | no |
| excluded time ranges (s) | none |

### EV-A06 - ACCEPTED

| check | finding |
|---|---|
| 1 exact duplicate | none |
| 2 content overlap | none |
| 3 filename duplicate | none |
| 4 match identity | none |
| 5 player overlap | kento momota |
| 6 known broadcast twin | no |
| 7 previously processed | outputs/phase5c/high_serve/rejected.jsonl; outputs/phase5e/video_identity.json |
| 8 feature artifacts | no |
| 9 event ids | none |
| 10 model-selection data | no |
| excluded time ranges (s) | none |

### EV-A07 - ACCEPTED

| check | finding |
|---|---|
| 1 exact duplicate | none |
| 2 content overlap | none |
| 3 filename duplicate | none |
| 4 match identity | none |
| 5 player overlap | none |
| 6 known broadcast twin | no |
| 7 previously processed | outputs/phase5c/high_serve/rejected.jsonl; outputs/phase5e/video_identity.json |
| 8 feature artifacts | no |
| 9 event ids | none |
| 10 model-selection data | no |
| excluded time ranges (s) | none |

### EV-A08 - ACCEPTED

| check | finding |
|---|---|
| 1 exact duplicate | none |
| 2 content overlap | none |
| 3 filename duplicate | none |
| 4 match identity | none |
| 5 player overlap | none |
| 6 known broadcast twin | no |
| 7 previously processed | no |
| 8 feature artifacts | no |
| 9 event ids | none |
| 10 model-selection data | no |
| excluded time ranges (s) | none |

### EV-A09 - ACCEPTED

| check | finding |
|---|---|
| 1 exact duplicate | none |
| 2 content overlap | none |
| 3 filename duplicate | none |
| 4 match identity | none |
| 5 player overlap | none |
| 6 known broadcast twin | no |
| 7 previously processed | outputs/phase5c/high_serve/rejected.jsonl; outputs/phase5e/video_identity.json |
| 8 feature artifacts | no |
| 9 event ids | none |
| 10 model-selection data | no |
| excluded time ranges (s) | none |

### EV-A10 - ACCEPTED

| check | finding |
|---|---|
| 1 exact duplicate | none |
| 2 content overlap | none |
| 3 filename duplicate | none |
| 4 match identity | none |
| 5 player overlap | none |
| 6 known broadcast twin | no |
| 7 previously processed | outputs/phase5c/high_serve/rejected.jsonl; outputs/phase5e/video_identity.json |
| 8 feature artifacts | no |
| 9 event ids | none |
| 10 model-selection data | no |
| excluded time ranges (s) | none |

### EV-A11 - ACCEPTED

| check | finding |
|---|---|
| 1 exact duplicate | none |
| 2 content overlap | none |
| 3 filename duplicate | none |
| 4 match identity | none |
| 5 player overlap | none |
| 6 known broadcast twin | no |
| 7 previously processed | outputs/lindan_det.json; outputs/court_production_validation/video_tests/leakage_check.json; outputs/court_production_validation/video_tests/Lin_Dan_Vs._Lee_Chong_Wei_-_best_rallies_and_highlights_from/video_results.json; outputs/full_stack_validation/state.json; outputs/identity_ground_truth/candidates/all_candidate_pairs.json |
| 8 feature artifacts | no |
| 9 event ids | none |
| 10 model-selection data | no |
| excluded time ranges (s) | none |

### EV-A12 - ACCEPTED

| check | finding |
|---|---|
| 1 exact duplicate | none |
| 2 content overlap | none |
| 3 filename duplicate | none |
| 4 match identity | none |
| 5 player overlap | none |
| 6 known broadcast twin | no |
| 7 previously processed | outputs/analysis/upload_0e46ae10d1.json; outputs/analysis/upload_84103b506e.json; outputs/analysis/upload_84103b506e.jsonl |
| 8 feature artifacts | no |
| 9 event ids | none |
| 10 model-selection data | no |
| excluded time ranges (s) | none |

### EV-B01 - ACCEPTED

| check | finding |
|---|---|
| 1 exact duplicate | none |
| 2 content overlap | none |
| 3 filename duplicate | none |
| 4 match identity | none |
| 5 player overlap | none |
| 6 known broadcast twin | no |
| 7 previously processed | outputs/benchmark/unified_pipeline.json; outputs/cross_shot/cross_shot_ab.json; outputs/detection_recovery/analysis/confidence_analysis.json; outputs/detection_recovery/analysis/miss_analysis.json; outputs/detection_recovery/metrics/comparison.json |
| 8 feature artifacts | no |
| 9 event ids | none |
| 10 model-selection data | no |
| excluded time ranges (s) | none |

### EV-B02 - ACCEPTED

| check | finding |
|---|---|
| 1 exact duplicate | none |
| 2 content overlap | none |
| 3 filename duplicate | none |
| 4 match identity | none |
| 5 player overlap | none |
| 6 known broadcast twin | no |
| 7 previously processed | no |
| 8 feature artifacts | no |
| 9 event ids | none |
| 10 model-selection data | no |
| excluded time ranges (s) | none |

### EV-B03 - ACCEPTED

| check | finding |
|---|---|
| 1 exact duplicate | none |
| 2 content overlap | none |
| 3 filename duplicate | none |
| 4 match identity | none |
| 5 player overlap | none |
| 6 known broadcast twin | no |
| 7 previously processed | outputs/phase5c/high_serve/rejected.jsonl; outputs/phase5e/video_identity.json |
| 8 feature artifacts | no |
| 9 event ids | none |
| 10 model-selection data | no |
| excluded time ranges (s) | none |

### EV-B04 - REJECTED

| check | finding |
|---|---|
| 1 exact duplicate | none |
| 2 content overlap | none |
| 3 filename duplicate | none |
| 4 match identity | none |
| 5 player overlap | none |
| 6 known broadcast twin | no |
| 7 previously processed | outputs/analysis/upload_5f3b8c2ce1.json; outputs/analysis/upload_5f3b8c2ce1.jsonl; outputs/full_stack_validation/state.json |
| 8 feature artifacts | no |
| 9 event ids | none |
| 10 model-selection data | no |
| excluded time ranges (s) | none |

### EV-B05 - REJECTED

| check | finding |
|---|---|
| 1 exact duplicate | none |
| 2 content overlap | none |
| 3 filename duplicate | none |
| 4 match identity | none |
| 5 player overlap | none |
| 6 known broadcast twin | no |
| 7 previously processed | outputs/analysis/upload_996d06fb8b.json; outputs/analysis/upload_996d06fb8b.jsonl |
| 8 feature artifacts | no |
| 9 event ids | none |
| 10 model-selection data | no |
| excluded time ranges (s) | none |

### EV-B06-1 - ACCEPTED

| check | finding |
|---|---|
| 1 exact duplicate | none |
| 2 content overlap | none |
| 3 filename duplicate | none |
| 4 match identity | none |
| 5 player overlap | none |
| 6 known broadcast twin | no |
| 7 previously processed | no |
| 8 feature artifacts | no |
| 9 event ids | none |
| 10 model-selection data | no |
| excluded time ranges (s) | none |

### EV-B06-2 - ACCEPTED

| check | finding |
|---|---|
| 1 exact duplicate | none |
| 2 content overlap | none |
| 3 filename duplicate | none |
| 4 match identity | none |
| 5 player overlap | none |
| 6 known broadcast twin | no |
| 7 previously processed | no |
| 8 feature artifacts | no |
| 9 event ids | none |
| 10 model-selection data | no |
| excluded time ranges (s) | none |

### EV-B06-3 - ACCEPTED

| check | finding |
|---|---|
| 1 exact duplicate | none |
| 2 content overlap | none |
| 3 filename duplicate | none |
| 4 match identity | none |
| 5 player overlap | none |
| 6 known broadcast twin | no |
| 7 previously processed | no |
| 8 feature artifacts | no |
| 9 event ids | none |
| 10 model-selection data | no |
| excluded time ranges (s) | none |

### EV-B06-4 - ACCEPTED

| check | finding |
|---|---|
| 1 exact duplicate | none |
| 2 content overlap | none |
| 3 filename duplicate | none |
| 4 match identity | none |
| 5 player overlap | none |
| 6 known broadcast twin | no |
| 7 previously processed | no |
| 8 feature artifacts | no |
| 9 event ids | none |
| 10 model-selection data | no |
| excluded time ranges (s) | none |

### EV-B06-5 - ACCEPTED

| check | finding |
|---|---|
| 1 exact duplicate | none |
| 2 content overlap | none |
| 3 filename duplicate | none |
| 4 match identity | none |
| 5 player overlap | none |
| 6 known broadcast twin | no |
| 7 previously processed | no |
| 8 feature artifacts | no |
| 9 event ids | none |
| 10 model-selection data | no |
| excluded time ranges (s) | none |

### EV-B06-6 - ACCEPTED

| check | finding |
|---|---|
| 1 exact duplicate | none |
| 2 content overlap | none |
| 3 filename duplicate | none |
| 4 match identity | none |
| 5 player overlap | none |
| 6 known broadcast twin | no |
| 7 previously processed | no |
| 8 feature artifacts | no |
| 9 event ids | none |
| 10 model-selection data | no |
| excluded time ranges (s) | none |

### EV-B06-7 - ACCEPTED

| check | finding |
|---|---|
| 1 exact duplicate | none |
| 2 content overlap | none |
| 3 filename duplicate | none |
| 4 match identity | none |
| 5 player overlap | none |
| 6 known broadcast twin | no |
| 7 previously processed | no |
| 8 feature artifacts | no |
| 9 event ids | none |
| 10 model-selection data | no |
| excluded time ranges (s) | none |

### EV-C01 - ACCEPTED

| check | finding |
|---|---|
| 1 exact duplicate | none |
| 2 content overlap | none |
| 3 filename duplicate | none |
| 4 match identity | none |
| 5 player overlap | none |
| 6 known broadcast twin | no |
| 7 previously processed | outputs/analysis/upload_5fc664c081.json; outputs/analysis/upload_5fc664c081.jsonl; outputs/court_production_validation/video_tests/leakage_check.json; outputs/court_production_validation/video_tests/s_Ashith_&_Amrutha_-_ALL_INDIA_SENIOR_RANKING_TOURNAMENT_-_T/video_results.json; outputs/experimental_full_stack/ab/video4_allindia/A_absent/A_absent.jsonl |
| 8 feature artifacts | no |
| 9 event ids | none |
| 10 model-selection data | no |
| excluded time ranges (s) | none |

### EV-C02 - ACCEPTED

| check | finding |
|---|---|
| 1 exact duplicate | none |
| 2 content overlap | none |
| 3 filename duplicate | none |
| 4 match identity | none |
| 5 player overlap | none |
| 6 known broadcast twin | no |
| 7 previously processed | outputs/court_production_validation/video_tests/leakage_check.json; outputs/court_production_validation/video_tests/Pixel_6_Night_video_test_Badminton_Gameplay/video_results.json; outputs/full_stack_validation/state.json; outputs/identity/enablement_ab.json; outputs/perception/Pixel_6_Night_video_test_Badminton_Gameplay.jsonl |
| 8 feature artifacts | no |
| 9 event ids | none |
| 10 model-selection data | no |
| excluded time ranges (s) | none |

### EV-C03 - ACCEPTED

| check | finding |
|---|---|
| 1 exact duplicate | none |
| 2 content overlap | none |
| 3 filename duplicate | none |
| 4 match identity | none |
| 5 player overlap | none |
| 6 known broadcast twin | no |
| 7 previously processed | outputs/analysis/upload_acde4ff912.json; outputs/analysis/upload_acde4ff912.jsonl; outputs/analysis/upload_af9cbeec82.json; outputs/analysis/upload_fbc41c248c.json |
| 8 feature artifacts | no |
| 9 event ids | none |
| 10 model-selection data | no |
| excluded time ranges (s) | none |

### EV-C04 - REJECTED

| check | finding |
|---|---|
| 1 exact duplicate | none |
| 2 content overlap | none |
| 3 filename duplicate | none |
| 4 match identity | none |
| 5 player overlap | none |
| 6 known broadcast twin | no |
| 7 previously processed | outputs/analysis/upload_7e2d2e46f0.json; outputs/analysis/upload_7e2d2e46f0.jsonl |
| 8 feature artifacts | no |
| 9 event ids | none |
| 10 model-selection data | no |
| excluded time ranges (s) | none |

### EV-C05 - REJECTED

| check | finding |
|---|---|
| 1 exact duplicate | none |
| 2 content overlap | none |
| 3 filename duplicate | none |
| 4 match identity | none |
| 5 player overlap | none |
| 6 known broadcast twin | no |
| 7 previously processed | outputs/analysis/upload_1855839a44.json; outputs/analysis/upload_1855839a44.jsonl; outputs/full_stack_validation/state.json |
| 8 feature artifacts | no |
| 9 event ids | none |
| 10 model-selection data | no |
| excluded time ranges (s) | none |

