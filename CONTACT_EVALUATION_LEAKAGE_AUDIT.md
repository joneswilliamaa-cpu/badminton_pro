# CONTACT_EVALUATION_LEAKAGE_AUDIT

STEP 6 of CONTACT_EVENT_EVALUATION_CORPUS_REDESIGN.
Machine-readable artefact: `CONTACT_EVALUATION_LEAKAGE_AUDIT.json`.

## Verdict

```
LEAKAGE_STATUS   : CLEAN
findings         : 0
critical         : 0
leak types audited : 7
```

## Leak types audited

| leak type | findings |
|---|---|
| `EXACT_PACKET_IDENTITY` | 0 |
| `EVENT_IDENTITY` | 0 |
| `FRAME_OVERLAP` | 0 |
| `TEMPORAL_OVERLAP` | 0 |
| `NEAR_DUPLICATE_IMAGE` | 0 |
| `SAME_CLIP` | 0 |
| `SELECTION_HISTORY_CONTAMINATION` | 0 |

## SHA-256 alone is not trusted

exact identity is one signal of seven. A re-export or a renamed file can carry the same frames, so frame ranges, temporal proximity and a pixel probe are audited too.

CORROBORATING ONLY. Same-clip sheets share a static court, so a low pixel difference is suggestive and a high one is not exculpatory. Temporal grouping is primary.

## What was audited

audited over the assignment IMPLIED BY THE REGISTRY, not over the superseded split manifest. Auditing the superseded assignment would report leakage that no future evaluation would ever use.

| clip | candidate assignment |
|---|---|
| `night_portrait` | FROZEN_ELIGIBLE |
| `video1_kff` | DEVELOPMENT |
| `video21_amateur` | FROZEN_ELIGIBLE |
| `video2_edwin` | DEVELOPMENT |
| `video3_usopen` | VALIDATION |
| `video4_allindia` | VALIDATION |
| `video5_lindan` | FROZEN_ELIGIBLE |

## Findings

| leak type | source | target | split assignments | severity | resolution |
|---|---|---|---|---|---|
| - | - | - | - | - | no findings |

## Reading a clean result honestly

`CLEAN` here means the candidate assignment implied by the eligibility registry
contains no leakage. It does **not** mean the previously designated split was clean: that split
placed both selection clips in the frozen test, which the seventh leak class
(`SELECTION_HISTORY_CONTAMINATION`) exists to catch. It is clean now because the registry no
longer proposes those clips as frozen.
