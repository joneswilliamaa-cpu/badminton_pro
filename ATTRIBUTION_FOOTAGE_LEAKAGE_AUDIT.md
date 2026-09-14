# ATTRIBUTION FOOTAGE LEAKAGE AUDIT

848 new clips audited against 7 existing pipeline clips.

## Checks

- `byte_identity`
- `filename_similarity_reported_only`
- `pixel_duplicate_sampled_frames`
- `perceptual_similarity`
- `temporal_subsequence_overlap`
- `selection_history_graph`

Filename similarity is computed and reported but **never decides a status**: a renamed re-export and an unrelated clip with a similar name are indistinguishable by name, and only content separates them.

## Findings

| type | count |
|---|---|
| `none` | 0 |

**Frozen-eligible after audit: 848 of 848.**

| disqualifying status | clips |
|---|---|
| — | 0 |

## The two axes

CLIP_DISJOINT and SELECTION_HISTORY_INDEPENDENT are reported separately because they are different properties. A clip can be disjoint from every other clip and still have decided a threshold.

| axis | clips |
|---|---|
| `CLIP_DISJOINT` | 848 |
| `SELECTION_HISTORY_INDEPENDENT` | 848 |

## PREVIOUSLY_OBSERVED is disclosed, not assumed to be contamination

0 clip(s) carry `PREVIOUSLY_OBSERVED`. It is reported as its own status and does **not** by itself disqualify a clip; only policy may raise it to a bar.

## Existing clips are unchanged

| clip | selection contaminated |
|---|---|
| `night_portrait` | True |
| `video1_kff` | True |
| `video21_amateur` | True |
| `video2_edwin` | True |
| `video3_usopen` | True |
| `video4_allindia` | True |
| `video5_lindan` | True |

No existing clip was reclassified. Repartitioning contaminated clips does not create evidence, and this audit does not attempt it.
