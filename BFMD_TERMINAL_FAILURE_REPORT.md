# BFMD Terminal Failures

Phase 21. Generated 2026-09-13T18:43:00.951726+00:00.

```
COUNT            12
CLASSIFICATION   COURT_VALIDITY_INVARIANT_FAILURE
SHOTS INSIDE     219
PROCESSING SPENT 1602.4s before refusal
```

| MATCH | RALLY | FAIL FRAME | RAN FOR |
|---|---|---|---|
| KAPAL-API-Indonesia-Open-2025-Anders-Ant | game2_r023_106576_107334   | 107340 | 251.7s |
| KAPAL-API-Indonesia-Open-2025-Chou-Tien- | game1_r028_40837_41161     | 40832 | 21.2s |
| VICTOR-China-Open-2025-Chou-Tien-Chen-TP | game2_r036_84531_84594     | 84579 | 44.6s |
| VICTOR-China-Open-2025-Shi-Yu-Qi-CHN-3-v | game1_r029_42408_42532     | 42439 | 31.3s |
| VICTOR-China-Open-2025-Shi-Yu-Qi-CHN-3-v | game2_r015_65440_65944     | 65868 | 162.5s |
| VICTOR-China-Open-2025-Shi-Yu-Qi-CHN-3-v | game3_r018_110830_111022   | 110841 | 27.6s |
| VICTOR-China-Open-2025-Shi-Yu-Qi-CHN-3-v | game3_r027_120370_120896   | 120771 | 154.6s |
| VICTOR-China-Open-2025-Wang-Zheng-Xing-C | game2_r009_75438_75801     | 75479 | 41.4s |
| YONEX-All-England-Open-2025-Lee-Chia-Hao | game2_r016_69186_69825     | 69725 | 189.9s |
| YONEX-All-England-Open-2025-Shi-Yu-Qi-CH | game2_r010_66030_66720     | 66092 | 50.1s |
| YONEX-All-England-Open-2025-Shi-Yu-Qi-CH | game2_r025_87934_88282     | 88111 | 83.5s |
| YONEX-All-England-Open-2025-Shi-Yu-Qi-CH | game2_r025_71369_73184     | 73012 | 544.0s |

## What it is

shot_features measures court geometry at the EVENT's frame; perception_schema validates it against the EMITTING frame. When an event is still carried on a later frame whose court has gone invalid, the record is refused. Pre-existing and not BFMD-specific - project clips flip court validity too.

## What it is NOT

- infrastructure_failure: **False**
- retryable_failure: **False**
- unattempted_rally: **False**
- missing_video: **False**
- a_reason_to_alter_the_pipeline: **False**

Each rally consumed real processing time before failing, and each was re-attempted across separate runs and refused identically. A transient fault does not reproduce that way.

## Not fixed here

Fixing it would change a schema invariant, and changing one to make an external corpus process is the wrong justification.

## Yield impact is undemonstrated

These rallies produced no records, so their contact correspondence and feature yield are UNKNOWN. Whether repairing the invariant would add usable training candidates has not been measured and is not claimed.
