# CONTACT_EVENT_GROUPING_AUDIT

STEP 5 of CONTACT_EVENT_EVALUATION_CORPUS_REDESIGN.
Machine-readable artefact: `CONTACT_EVENT_GROUPS.json` (enriched additively).

## Verdict

```
GROUPING_VALIDATION : PASS
physical events     : 45
packets accounted   : 66 of 66
accounting balances : True
every packet in exactly one event : True
multi-packet events : 15
mixed-stratum events: 15
deterministic       : True
problems            : 0
source artefact sha256 : ef55586c72fe62cc
```

## The grouping is validated, not re-derived

the grouping was derived once from the segmentation layer's own max_event_duration_frames span. Re-deriving it in a second place would create a second definition of a physical event, which is the class of problem this task removes.

Determinism: the grouping rule is clip-scoped, span-bounded and transitively closed over a total order on centre frames, so it has no dependence on iteration order or randomness.

## Why packets are not evaluation examples

66 review packets correspond to 45 physical
incidents. 15 incidents were sampled by more than one packet, and
**15** of those hold the same incident as both a model hit and a model
miss — the consequence of packet thinning having been applied within each sampling stratum
separately. Scored per packet, one incident would count twice and sometimes count as both a hit
and a miss.

Every quantity in this corpus is therefore per physical event, and `physical_event_id` is the
canonical unit. It equals the pre-existing `event_group_id`, so enriching the artefact introduced
no second definition of an event.

## Physical events (first 50)

| physical_event_id | clip | packets | frame range | extent (frames) | extent (s) | strata | mixed | split |
|---|---|---|---|---|---|---|---|---|
| `eg_night_portrait_00000176` | `night_portrait` | 1 | [176, 176] | 0 | 0.0s | MODEL_POSITIVE | no | FROZEN_ELIGIBLE |
| `eg_video1_kff_00006025` | `video1_kff` | 2 | [6025, 6026] | 1 | 0.0333s | MODEL_NEGATIVE_NEAR_RACKET/MODEL_POSITIVE | YES | DEVELOPMENT |
| `eg_video1_kff_00006234` | `video1_kff` | 4 | [6234, 6255] | 21 | 0.7s | MODEL_NEGATIVE_NEAR_RACKET/MODEL_POSITIVE | YES | DEVELOPMENT |
| `eg_video1_kff_00006272` | `video1_kff` | 1 | [6272, 6272] | 0 | 0.0s | MODEL_POSITIVE | no | DEVELOPMENT |
| `eg_video1_kff_00006354` | `video1_kff` | 2 | [6354, 6355] | 1 | 0.0333s | MODEL_NEGATIVE_NEAR_RACKET/MODEL_POSITIVE | YES | DEVELOPMENT |
| `eg_video1_kff_00006415` | `video1_kff` | 2 | [6415, 6416] | 1 | 0.0333s | MODEL_NEGATIVE_NEAR_RACKET/MODEL_POSITIVE | YES | DEVELOPMENT |
| `eg_video1_kff_00006622` | `video1_kff` | 3 | [6622, 6634] | 12 | 0.4s | MODEL_NEGATIVE_NEAR_RACKET/MODEL_POSITIVE | YES | DEVELOPMENT |
| `eg_video1_kff_00006754` | `video1_kff` | 1 | [6754, 6754] | 0 | 0.0s | MODEL_NEGATIVE_NEAR_RACKET | no | DEVELOPMENT |
| `eg_video1_kff_00006863` | `video1_kff` | 1 | [6863, 6863] | 0 | 0.0s | MODEL_NEGATIVE_NEAR_RACKET | no | DEVELOPMENT |
| `eg_video2_edwin_00018006` | `video2_edwin` | 1 | [18006, 18006] | 0 | 0.0s | MODEL_POSITIVE | no | DEVELOPMENT |
| `eg_video2_edwin_00018136` | `video2_edwin` | 1 | [18136, 18136] | 0 | 0.0s | MODEL_POSITIVE | no | DEVELOPMENT |
| `eg_video2_edwin_00018157` | `video2_edwin` | 1 | [18157, 18157] | 0 | 0.0s | MODEL_POSITIVE | no | DEVELOPMENT |
| `eg_video2_edwin_00018262` | `video2_edwin` | 2 | [18262, 18263] | 1 | 0.0167s | MODEL_NEGATIVE_NEAR_RACKET/MODEL_POSITIVE | YES | DEVELOPMENT |
| `eg_video2_edwin_00018361` | `video2_edwin` | 1 | [18361, 18361] | 0 | 0.0s | MODEL_POSITIVE | no | DEVELOPMENT |
| `eg_video2_edwin_00018375` | `video2_edwin` | 2 | [18375, 18376] | 1 | 0.0167s | MODEL_NEGATIVE_NEAR_RACKET/MODEL_POSITIVE | YES | DEVELOPMENT |
| `eg_video2_edwin_00018400` | `video2_edwin` | 1 | [18400, 18400] | 0 | 0.0s | MODEL_NEGATIVE_NEAR_RACKET | no | DEVELOPMENT |
| `eg_video2_edwin_00018418` | `video2_edwin` | 3 | [18418, 18436] | 18 | 0.3s | MODEL_NEGATIVE_NEAR_RACKET/MODEL_POSITIVE | YES | DEVELOPMENT |
| `eg_video2_edwin_00018450` | `video2_edwin` | 1 | [18450, 18450] | 0 | 0.0s | MODEL_NEGATIVE_NEAR_RACKET | no | DEVELOPMENT |
| `eg_video2_edwin_00018856` | `video2_edwin` | 1 | [18856, 18856] | 0 | 0.0s | MODEL_NEGATIVE_NEAR_RACKET | no | DEVELOPMENT |
| `eg_video2_edwin_00019097` | `video2_edwin` | 1 | [19097, 19097] | 0 | 0.0s | MODEL_NEGATIVE_NEAR_RACKET | no | DEVELOPMENT |
| `eg_video2_edwin_00019258` | `video2_edwin` | 1 | [19258, 19258] | 0 | 0.0s | MODEL_NEGATIVE_NEAR_RACKET | no | DEVELOPMENT |
| `eg_video3_usopen_00006090` | `video3_usopen` | 1 | [6090, 6090] | 0 | 0.0s | MODEL_POSITIVE | no | VALIDATION |
| `eg_video4_allindia_00001314` | `video4_allindia` | 2 | [1314, 1317] | 3 | 0.1s | MODEL_NEGATIVE_NEAR_RACKET/MODEL_POSITIVE | YES | VALIDATION |
| `eg_video4_allindia_00001423` | `video4_allindia` | 3 | [1423, 1435] | 12 | 0.4s | MODEL_NEGATIVE_NEAR_RACKET/MODEL_POSITIVE | YES | VALIDATION |
| `eg_video4_allindia_00001466` | `video4_allindia` | 1 | [1466, 1466] | 0 | 0.0s | MODEL_POSITIVE | no | VALIDATION |
| `eg_video4_allindia_00001481` | `video4_allindia` | 3 | [1481, 1494] | 13 | 0.4333s | MODEL_NEGATIVE_NEAR_RACKET/MODEL_POSITIVE | YES | VALIDATION |
| `eg_video4_allindia_00001576` | `video4_allindia` | 2 | [1576, 1579] | 3 | 0.1s | MODEL_NEGATIVE_NEAR_RACKET/MODEL_POSITIVE | YES | VALIDATION |
| `eg_video4_allindia_00001824` | `video4_allindia` | 1 | [1824, 1824] | 0 | 0.0s | MODEL_POSITIVE | no | VALIDATION |
| `eg_video4_allindia_00001860` | `video4_allindia` | 1 | [1860, 1860] | 0 | 0.0s | MODEL_NEGATIVE_NEAR_RACKET | no | VALIDATION |
| `eg_video4_allindia_00001885` | `video4_allindia` | 1 | [1885, 1885] | 0 | 0.0s | MODEL_NEGATIVE_NEAR_RACKET | no | VALIDATION |
| `eg_video4_allindia_00001999` | `video4_allindia` | 1 | [1999, 1999] | 0 | 0.0s | MODEL_NEGATIVE_NEAR_RACKET | no | VALIDATION |
| `eg_video4_allindia_00002059` | `video4_allindia` | 1 | [2059, 2059] | 0 | 0.0s | MODEL_NEGATIVE_NEAR_RACKET | no | VALIDATION |
| `eg_video5_lindan_00000084` | `video5_lindan` | 2 | [84, 87] | 3 | 0.1s | MODEL_NEGATIVE_NEAR_RACKET/MODEL_POSITIVE | YES | FROZEN_ELIGIBLE |
| `eg_video5_lindan_00000132` | `video5_lindan` | 2 | [132, 135] | 3 | 0.1s | MODEL_NEGATIVE_NEAR_RACKET/MODEL_POSITIVE | YES | FROZEN_ELIGIBLE |
| `eg_video5_lindan_00000182` | `video5_lindan` | 1 | [182, 182] | 0 | 0.0s | MODEL_POSITIVE | no | FROZEN_ELIGIBLE |
| `eg_video5_lindan_00000212` | `video5_lindan` | 2 | [212, 213] | 1 | 0.0333s | MODEL_NEGATIVE_NEAR_RACKET/MODEL_POSITIVE | YES | FROZEN_ELIGIBLE |
| `eg_video5_lindan_00000227` | `video5_lindan` | 1 | [227, 227] | 0 | 0.0s | MODEL_POSITIVE | no | FROZEN_ELIGIBLE |
| `eg_video5_lindan_00000247` | `video5_lindan` | 1 | [247, 247] | 0 | 0.0s | MODEL_POSITIVE | no | FROZEN_ELIGIBLE |
| `eg_video5_lindan_00000282` | `video5_lindan` | 1 | [282, 282] | 0 | 0.0s | MODEL_NEGATIVE_NEAR_RACKET | no | FROZEN_ELIGIBLE |
| `eg_video5_lindan_00000299` | `video5_lindan` | 1 | [299, 299] | 0 | 0.0s | MODEL_POSITIVE | no | FROZEN_ELIGIBLE |
| `eg_video5_lindan_00000326` | `video5_lindan` | 1 | [326, 326] | 0 | 0.0s | MODEL_POSITIVE | no | FROZEN_ELIGIBLE |
| `eg_video5_lindan_00000353` | `video5_lindan` | 1 | [353, 353] | 0 | 0.0s | MODEL_NEGATIVE_NEAR_RACKET | no | FROZEN_ELIGIBLE |
| `eg_video5_lindan_00000454` | `video5_lindan` | 1 | [454, 454] | 0 | 0.0s | MODEL_NEGATIVE_NEAR_RACKET | no | FROZEN_ELIGIBLE |
| `eg_video5_lindan_00000526` | `video5_lindan` | 1 | [526, 526] | 0 | 0.0s | MODEL_NEGATIVE_NEAR_RACKET | no | FROZEN_ELIGIBLE |
| `eg_video5_lindan_00000712` | `video5_lindan` | 1 | [712, 712] | 0 | 0.0s | MODEL_NEGATIVE_NEAR_RACKET | no | FROZEN_ELIGIBLE |

## Problems

None.

A pass here means: the packet accounting balances, every packet belongs to exactly one event, no
event spans two clips, and no two distinct events sit within the single-incident span of each
other. It does **not** mean the events are labelled — none is.
