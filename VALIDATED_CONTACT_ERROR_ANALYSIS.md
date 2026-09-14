# VALIDATED_CONTACT_ERROR_ANALYSIS

STEP 8 of the VALIDATED_CONTACT_EVENT promotion workflow.
Machine-readable artefact: `VALIDATED_CONTACT_ERROR_TAXONOMY.json`.

## Verdict

```
TAXONOMY STATUS : NOT_MEASURED
classified errors : 0
UNKNOWN           : 0
frozen result available : False
```

there are no classified errors because there is no frozen result to classify. An empty taxonomy is not a clean bill of health.

An empty taxonomy is **not** a clean bill of health. It means no error could be classified,
because nothing is known to be an error. Zero classified false positives and zero measured
false positives are different statements, and only the second would be evidence.

## Why no error can be classified

Classifying an error requires knowing that a prediction is wrong. That requires a ground-truth
label. There are **0** settled labels, so:

- every `FALSE_CONTACT` count is **NOT_MEASURED** - not zero
- every `MISSED_CONTACT` count is **NOT_MEASURED** - not zero
- every `TEMPORAL_FAILURE` count is **NOT_MEASURED** - not zero

## The taxonomy the classifier implements

The classifier is implemented and tested against synthetic fixtures whose correct attribution
is known by construction. It has classified **zero real errors**.

`FALSE_CONTACT` causes, in the order the classifier tries them:

| cause | evidence required |
|---|---|
| `DUPLICATE_EVENT` | the prediction fell inside the tolerance of a ground truth already claimed by a closer prediction |
| `MERGED_EVENT` | one prediction covers two or more ground truths |
| `RACKET_HEAD_CONFOUNDER` | shuttle fully contained in a racket box with relative motion at or below the locked confounder bound |
| `STATIC_FALSE_SHUTTLE` | median shuttle displacement at or below a locked static bound - **unreachable, because no such bound is locked** |
| `PLAYER_BODY_CONFUSION` | the shuttle box lies inside a player box |
| `BACKGROUND_OBJECT` | detection outside the court with no racket present |
| `UNKNOWN` | none of the above is supported by the available evidence |

`MISSED_CONTACT` causes, tried **upstream first** so a miss is attributed to the stage that
actually lost it:

| cause | evidence required |
|---|---|
| `NO_SHUTTLE_DETECTION` | no shuttle in the event window - a detection failure, not a contact-logic failure |
| `NO_RACKET_DETECTION` | no racket in the event window |
| `CANDIDATE_GENERATION_FAILURE` | both present, no candidate window formed |
| `TEMPORAL_SEGMENTATION_FAILURE` | a candidate existed, no event was segmented |
| `AMBIGUITY` | an event was segmented but published AMBIGUOUS, which is not a contact claim |
| `TIMING_MISMATCH` | a definitive event exists but outside the locked tolerance |
| `UNKNOWN` | the losing stage cannot be identified |

`TEMPORAL_FAILURE`: `EARLY`, `LATE`, `SPLIT_EVENT`, `MERGED_EVENTS`, `DUPLICATE_EVENTS`.

### The diagnostic thresholds, and the one that is deliberately missing

```
{
 "confounder_containment_min": null,
 "confounder_max_relative_motion_norm": null,
 "static_displacement_max_norm": null,
 "provenance": "taken from CONTACT_DETECTION_MODEL.json. These attribute a CAUSE and never change a PASS/FAIL. static_displacement_max_norm is null because no such threshold is locked; that branch therefore yields UNKNOWN."
}
```

`confounder_containment_min` and `confounder_max_relative_motion_norm` are read from
`CONTACT_DETECTION_MODEL.json`, which locked them before this task. They attribute a **cause**
and never change a PASS/FAIL.

`static_displacement_max_norm` is **null on purpose**. No static-shuttle threshold is locked
anywhere in this repository, so rather than invent one, the `STATIC_FALSE_SHUTTLE` branch is
left unreachable and any error it would have explained falls to `UNKNOWN`. Inventing the
number would let the classifier manufacture a confident explanation from a threshold nobody
validated.

## Unverified mechanism hypotheses

These come from motion statistics that exist without labels. They are **hypotheses about
mechanism**, they are counted nowhere in the taxonomy, and each one names why it is not a
classified error.

| clip | hypothesis | evidence | status |
|---|---|---|---|
| `video4_allindia` | STATIC_FALSE_SHUTTLE | {"detection_rate": 0.7089, "median_displacement_px": 0.035, "p75_displacement_px": 0.2865} | UNVERIFIED_HYPOTHESIS |
| `video3_usopen` | TRACK_IDENTITY_LOSS | {"detection_rate": 0.1633, "p90_displacement_px": 1277.9798} | UNVERIFIED_HYPOTHESIS |

`STATIC_FALSE_SHUTTLE` on `video4_allindia` is the highest-value target for the first real
annotation round: a shuttle detected on 70.9% of frames with a median frame-to-frame
displacement of 0.035 px, on the clip that produces the corpus's largest candidate count.

## What would populate this taxonomy

1. Register at least two independent human reviewers.
2. Annotate the **45 event groups**, not the 66 packets.
3. Lock a promotion policy that declares all eight required dimensions.
4. Set `timing_tolerance_frames` from the measured distribution of annotated contact instants
   against predicted peaks.
5. Open the frozen evaluation once. The taxonomy is then computed from its errors.
