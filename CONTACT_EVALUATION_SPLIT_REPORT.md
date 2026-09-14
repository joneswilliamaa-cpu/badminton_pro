# CONTACT_EVALUATION_SPLIT_REPORT

STEPS 7-10 of INDEPENDENT_CLIP_DISJOINT_SPLIT_BUILDER.

# EVALUATION CORPUS DECISION

```
REFUSED_INSUFFICIENT_CLIP_DIVERSITY
```

```
FROZEN_SPLIT_STATUS : REFUSED_INSUFFICIENT_CLIP_DIVERSITY
SPLIT_STATE         : REFUSED_INSUFFICIENT_EVIDENCE
frozen split assigned : False
frozen access count before : 0
frozen access count after  : 0
```

## The corpus

```
clips discovered      : 7
physical events       : 45
review packets        : 66
labelled events       : 0
split definitions     : 5 declaring a clip split, of 8 searched
split conflicts       : 4 (0 unresolved)
contaminated clips    : ['video1_kff', 'video2_edwin', 'video3_usopen', 'video4_allindia']
frozen eligible clips : ['night_portrait', 'video21_amateur', 'video5_lindan']
```

## Splits

```
DEVELOPMENT : ['video1_kff', 'video2_edwin']
VALIDATION  : ['video3_usopen', 'video4_allindia']
FROZEN      : [] (none assigned)
```

Events per clip: `{"night_portrait": 1, "video1_kff": 8, "video2_edwin": 12, "video3_usopen": 1, "video4_allindia": 10, "video5_lindan": 13}`

Development and validation both exist and are clip-disjoint. They come from the model's own
record of what it selected on, not from a fresh partition, because re-partitioning them would
discard the history that makes them meaningful.

## Structural requirements

| requirement | required | measured | result |
|---|---|---|---|
| `development_validation_clip_disjoint` | `true` | `{"development": ["video1_kff", "video2_edwin"], "validation": ["video3_usopen", "video4_al` | PASS |
| `minimum_frozen_clips_with_events` | `2` | `{"eligible_with_events": ["night_portrait", "video5_lindan"], "count": 2}` | PASS |
| `minimum_events_per_meaningful_frozen_clip` | `2` | `{"events_per_eligible_clip": {"night_portrait": 1, "video5_lindan": 13}, "meaningful_clips` | **FAIL** |
| `frozen_absent_from_selection_provenance` | `true` | `{"eligible": ["night_portrait", "video21_amateur", "video5_lindan"], "any_contaminated": [` | PASS |
| `no_physical_event_crosses_splits` | `true` | `{"critical_leakage_findings": 0}` | PASS |
| `no_unresolved_split_conflict` | `true` | `{"unresolved": []}` | PASS |
| `every_frozen_clip_has_known_provenance` | `true` | `{"unknown_provenance_parameters": []}` | PASS |
| `frozen_access_count` | `0` | `0` | PASS |
| `event_grouping_validation_passes` | `"PASS"` | `"PASS"` | PASS |

## Why the frozen split is refused

### `minimum_events_per_meaningful_frozen_clip` — FAIL

required `2`, measured `{"events_per_eligible_clip": {"night_portrait": 1, "video5_lindan": 13}, "meaningful_clips": ["video5_lindan"], "near_empty_clips": ["night_portrait"]}`

a clip contributing a single physical event is near-empty: it adds a clip to the count without adding a second independent observation of behaviour. Counting it toward clip diversity would satisfy the clip minimum without satisfying its purpose.

1 clip(s) carry at least 2 physical events. A frozen result from one meaningful clip plus a near-empty one cannot separate the system's behaviour from that clip's conditions, so no cross-clip generalization claim is available from it at any accuracy level.

## Why each ineligible clip was rejected

### `video1_kff`

```
status      : DEVELOPMENT/DISQUALIFIED/SELECTION_USED
contaminated: True
events      : 8
```

- contact_detection.confounder_guard.containment_min (DATA_CALIBRATED) was selected on the development split, which includes this clip. Chain: contact_detection.confounder_guard.containment_min <- shuttle.threshold
- contact_detection.confounder_guard.max_relative_motion_norm (DATA_CALIBRATED) was selected on the development split, which includes this clip. Chain: contact_detection.confounder_guard.max_relative_motion_norm <- shuttle.threshold
- contact_detection.dedup.max_group_frames (DATA_CALIBRATED) was selected on the development split, which includes this clip. Chain: contact_detection.dedup.max_group_frames <- shuttle.threshold
- contact_detection.dedup.window_frames (DATA_CALIBRATED) was selected on the development (verification) split, which includes this clip. Chain: contact_detection.dedup.window_frames <- shuttle.threshold
- contact_detection.max_gap_frames (DATA_CALIBRATED) was selected on the development split, which includes this clip. Chain: contact_detection.max_gap_frames <- shuttle.threshold
- contact_detection.pre_frames/post_frames (DATA_CALIBRATED) was selected on the development split, which includes this clip. Chain: contact_detection.pre_frames/post_frames <- shuttle.threshold
- contact_detection.proximity.threshold (DATA_CALIBRATED) was selected on the development split, which includes this clip. Chain: contact_detection.proximity.threshold <- shuttle.threshold
- contact_detection.trajectory.direction_change_threshold (DATA_CALIBRATED) was selected on the development split, which includes this clip. Chain: contact_detection.trajectory.direction_change_threshold <- shuttle.threshold
- contact_detection.trajectory.speed_change_threshold (DATA_CALIBRATED) was selected on the development split, which includes this clip. Chain: contact_detection.trajectory.speed_change_threshold <- shuttle.threshold
- contact_event_segmentation.max_event_duration_frames (INHERITED_CALIBRATION) was selected on the none directly - see parent parameters split, which includes this clip. Chain: contact_event_segmentation.max_event_duration_frames <- contact_event_segmentation.max_gap_frames <- contact_detection.pre_frames/post_frames <- shuttle.threshold
- contact_event_segmentation.max_gap_frames (INHERITED_CALIBRATION) was selected on the none directly - see parent parameters split, which includes this clip. Chain: contact_event_segmentation.max_gap_frames <- contact_detection.pre_frames/post_frames <- shuttle.threshold
- contact_event_segmentation.reset_gap_frames (INHERITED_CALIBRATION) was selected on the none directly - see parent parameters split, which includes this clip. Chain: contact_event_segmentation.reset_gap_frames <- contact_detection.max_gap_frames <- shuttle.threshold
### `video2_edwin`

```
status      : DEVELOPMENT/DISQUALIFIED/SELECTION_USED
contaminated: True
events      : 12
```

- contact_detection.confounder_guard.containment_min (DATA_CALIBRATED) was selected on the development split, which includes this clip. Chain: contact_detection.confounder_guard.containment_min <- shuttle.threshold
- contact_detection.confounder_guard.max_relative_motion_norm (DATA_CALIBRATED) was selected on the development split, which includes this clip. Chain: contact_detection.confounder_guard.max_relative_motion_norm <- shuttle.threshold
- contact_detection.dedup.max_group_frames (DATA_CALIBRATED) was selected on the development split, which includes this clip. Chain: contact_detection.dedup.max_group_frames <- shuttle.threshold
- contact_detection.dedup.window_frames (DATA_CALIBRATED) was selected on the development (verification) split, which includes this clip. Chain: contact_detection.dedup.window_frames <- shuttle.threshold
- contact_detection.max_gap_frames (DATA_CALIBRATED) was selected on the development split, which includes this clip. Chain: contact_detection.max_gap_frames <- shuttle.threshold
- contact_detection.pre_frames/post_frames (DATA_CALIBRATED) was selected on the development split, which includes this clip. Chain: contact_detection.pre_frames/post_frames <- shuttle.threshold
- contact_detection.proximity.threshold (DATA_CALIBRATED) was selected on the development split, which includes this clip. Chain: contact_detection.proximity.threshold <- shuttle.threshold
- contact_detection.trajectory.direction_change_threshold (DATA_CALIBRATED) was selected on the development split, which includes this clip. Chain: contact_detection.trajectory.direction_change_threshold <- shuttle.threshold
- contact_detection.trajectory.speed_change_threshold (DATA_CALIBRATED) was selected on the development split, which includes this clip. Chain: contact_detection.trajectory.speed_change_threshold <- shuttle.threshold
- contact_event_segmentation.max_event_duration_frames (INHERITED_CALIBRATION) was selected on the none directly - see parent parameters split, which includes this clip. Chain: contact_event_segmentation.max_event_duration_frames <- contact_event_segmentation.max_gap_frames <- contact_detection.pre_frames/post_frames <- shuttle.threshold
- contact_event_segmentation.max_gap_frames (INHERITED_CALIBRATION) was selected on the none directly - see parent parameters split, which includes this clip. Chain: contact_event_segmentation.max_gap_frames <- contact_detection.pre_frames/post_frames <- shuttle.threshold
- contact_event_segmentation.reset_gap_frames (INHERITED_CALIBRATION) was selected on the none directly - see parent parameters split, which includes this clip. Chain: contact_event_segmentation.reset_gap_frames <- contact_detection.max_gap_frames <- shuttle.threshold
### `video3_usopen`

```
status      : DISQUALIFIED/VALIDATION
contaminated: True
events      : 1
```

- used as the VALIDATION split for the contact operating point. A frozen clip must be disjoint from development AND validation.
### `video4_allindia`

```
status      : DISQUALIFIED/VALIDATION
contaminated: True
events      : 10
```

- used as the VALIDATION split for the contact operating point. A frozen clip must be disjoint from development AND validation.

## Lineage

```
lineage_id     : v1_current
lineage digest : 07759f9e9cbfc8cf54454d24840bfbbf8a5cb20db990b3e5d8a25d94567e7dd1
shuttle threshold : 0.55
configuration digest : 0c4727f1db72ddfb
```

any change to a calibrated contact parameter, to the selection provenance, or to the detector checkpoints produces a DIFFERENT lineage digest and therefore requires a NEW lineage id. Eligibility is then evaluated independently for that lineage, and the v1_current records are never overwritten.

a clip contaminated for this lineage may be independently eligible for a future lineage, but only if it was not used in selecting that future lineage. Contamination does not transfer; neither does cleanliness.

## Frozen budget

eligibility is decided from model artefacts, configuration, decision locks and split definitions. Frozen evaluation OUTPUTS are never consulted, because reading a result to choose a split is the inversion this workflow exists to prevent.

```
{
 "CONTACT_FROZEN_ACCESS_LOG.json": 0,
 "outputs/contact_ground_truth/frozen_evaluation_access_log.json": 0
}
```

`clip metadata (resolution, fps, frame count, packet and event counts) for the frozen-eligible clips IS read. That is structural provenance, not a result, and it spends no budget.`

## Exact next action

**Collect more badminton clips that have never been used to select anything, and register them
before they are looked at.**

The corpus contains exactly one selection-history-independent clip with more than a single
physical event. That is not a shortage of labels; it is a shortage of independent footage, and no
amount of annotation fixes it.

In order:

1. **Capture at least two new clips** from sources absent from every existing split definition.
   Register them in `CONTACT_CLIP_ELIGIBILITY_REGISTRY.json` **before** any measurement, so their
   first recorded status is `FROZEN_CANDIDATE` rather than `PREVIOUSLY_OBSERVED`.
2. **Settle the detector-corpus overlap question** in
   `CONTACT_SELECTION_PROVENANCE.json -> upstream_corpus_overlap` by comparing evaluation frames
   against the detector TRAIN and VALIDATION images. Until then no frozen clip can be called
   unseen end to end.
3. **Resolve `video21_amateur`'s content class** by watching it. Two artefacts disagree on whether
   it is badminton, which is why it is disqualified rather than counted as a negative control.
4. **Fix `thin()`** in `scripts/make_contact_packets.py` to enforce minimum spacing across strata,
   so new clips do not repeat the 15-incident mixed-stratum defect.
5. **Re-run this workflow.** It refuses until the structural requirements pass, and it assigns
   nothing on refusal.

The frozen budget is untouched: `access_count` is 0 before and after.
