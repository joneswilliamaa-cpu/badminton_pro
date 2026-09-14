# ATTRIBUTION SELECTION PROVENANCE AUDIT

38 parameters resolved to their **root** source clips.

## The finding

**Every one of the seven clips in this repository is selection-contaminated for the attribution lineage. Zero clips are frozen-eligible.**

The existing contact provenance graph does not contain a single `racket_association` node, and that omission is the whole difference. `night_portrait` and `video5_lindan` are `FROZEN_ELIGIBLE` in the *contact* lineage and are **not** eligible here, because the contact layer does not inherit racket-association geometry and the attribution layer does.

## The chain the contact graph does not have

```
player_racket_attribution.tau_player_heights = 0.6   INHERITED_CALIBRATION
  <- racket_association.tau_player_heights   = 0.6   DATA_CALIBRATED
       grid search {0.15, 0.25, 0.4, 0.6}
       objective scored on VALIDATION   video1_kff, video21_amateur
       ablation run on DEVELOPMENT      video2_edwin, video5_lindan, video4_allindia
  <- racket_association.decision = NEEDS_IMPROVEMENT
       confirmed on FROZEN TEST         video3_usopen, night_portrait
```

The configuration calls `tau_player_heights` *structural, inherited from the audited association geometry*. Structural describes how it got there; it does not erase where the number came from. The same chain carries `containment_weight` and the measurement harness's `max_gap_player_heights`.

**Retaining an operating point after scoring it on a clip is a use of that look.** That is why `video3_usopen` and `night_portrait` are contaminated here even though no value was fitted on them: the decision to keep the value rather than re-tune it was taken after seeing their result.

## Clip states

| clip | content | states | contaminating parameters |
|---|---|---|---|
| `night_portrait` | BADMINTON | CONTAMINATED_BY_SELECTION, PREVIOUSLY_OBSERVED, VALIDATION_EXPOSED | 6 |
| `video1_kff` | BADMINTON | CONTAMINATED_BY_SELECTION, PREVIOUSLY_OBSERVED, VALIDATION_EXPOSED | 24 |
| `video21_amateur` | NEGATIVE_CONTROL | CONTAMINATED_BY_SELECTION, PREVIOUSLY_OBSERVED, VALIDATION_EXPOSED | 13 |
| `video2_edwin` | BADMINTON | CONTAMINATED_BY_SELECTION, PREVIOUSLY_OBSERVED, VALIDATION_EXPOSED | 24 |
| `video3_usopen` | BADMINTON | CONTAMINATED_BY_SELECTION, PREVIOUSLY_OBSERVED, VALIDATION_EXPOSED | 7 |
| `video4_allindia` | BADMINTON | CONTAMINATED_BY_SELECTION, PREVIOUSLY_OBSERVED, VALIDATION_EXPOSED | 14 |
| `video5_lindan` | BADMINTON | CONTAMINATED_BY_SELECTION, PREVIOUSLY_OBSERVED, VALIDATION_EXPOSED | 13 |

`CLIP_DISJOINT` appears in no row. It is a property of a **split**, not of a clip, and recording it against a clip is exactly how clip-disjointness gets mistaken for independence.

## Parameters by provenance class

| class | parameters |
|---|---|
| `FIXED_EXTERNAL` | 5 |
| `MANUALLY_CONFIGURED` | 3 |
| `DATA_CALIBRATED` | 14 |
| `INHERITED_CALIBRATION` | 5 |
| `NOT_CALIBRATED` | 5 |
| `MEASUREMENT_HARNESS` | 4 |
| `NOT_IN_USE` | 2 |

### Deliberate exclusions, with reasons

- `player_racket_attribution.use_pose_evidence` is `false` and `pose_weight` is `0.0`, so pose reaches **no** attribution decision and the pose quality gate's own selection clips do not contaminate this lineage. Turning it on would import them, and that is recorded here so the import is visible when it happens.
- `shuttle.threshold = 0.55` was selected on the rfdetr shuttle VALIDATION tier, a different corpus from the seven evaluation clips. Whether any evaluation frame also appears in the detector corpus is **UNVERIFIED** and is recorded as unverified rather than assumed either way.
- The four production attribution parameters are `NOT_CALIBRATED` (null). A parameter with no value contaminates nothing.

## The measurement harness is treated as exposing every clip

`{"enabled": true, "attribution_threshold": 0.8, "ambiguity_margin": 0.1, "max_gap_player_heights": 0.25, "min_consecutive_support": 2, "use_temporal_evidence": true, "temporal_weight": 0.5, "temporal_expiry_frames": 5, "max_retained_profiles": 16, "max_retained_intervals": 64}`

these values are a MEASUREMENT HARNESS policy, not a calibration and not a promotion. They are the smallest values that let the mechanism run so its behaviour can be observed; they were not selected against any label, they are not written to the production configuration, and PLAYER_RACKET_ATTRIBUTION_MODEL.json ships every one of them as null.

Those values were not selected against any label. They were nonetheless fixed while this layer's per-clip behaviour was being read off all seven clips, and those per-clip rates are published in `outputs/player_racket_attribution/population.json`. This audit therefore treats the harness as exposing **every** clip rather than none, because the alternative is to certify independence on the strength of an intention.
