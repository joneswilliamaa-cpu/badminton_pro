# CONTACT_SELECTION_PROVENANCE_GRAPH

STEP 3 of SELECTION_PROVENANCE_AUDIT.
Machine-readable artefact: `CONTACT_SELECTION_PROVENANCE.json`.

## Summary

```
parameters traced          : 22
clips used for selection   : ['video1_kff', 'video2_edwin']
clips used for validation  : ['video3_usopen', 'video4_allindia']
contaminated clips         : ['video1_kff', 'video2_edwin']
unknown-provenance params  : none
UNKNOWN_SELECTION_PROVENANCE : False
```

Parameters by class:

- **DATA_CALIBRATED**: 9 — `['contact_detection.confounder_guard.containment_min', 'contact_detection.confounder_guard.max_relative_motion_norm', 'contact_detection.dedup.max_group_frames', 'contact_detection.dedup.window_frames', 'contact_detection.max_gap_frames', 'contact_detection.pre_frames/post_frames', 'contact_detection.proximity.threshold', 'contact_detection.trajectory.direction_change_threshold', 'contact_detection.trajectory.speed_change_threshold']`
- **FIXED_EXTERNAL**: 5 — `['detector_checkpoint.court', 'detector_checkpoint.person', 'detector_checkpoint.racket', 'detector_checkpoint.shuttle', 'shuttle.threshold']`
- **INHERITED_CALIBRATION**: 3 — `['contact_event_segmentation.max_event_duration_frames', 'contact_event_segmentation.max_gap_frames', 'contact_event_segmentation.reset_gap_frames']`
- **MANUALLY_CONFIGURED**: 5 — `['contact_event_segmentation.max_active_events', 'contact_event_segmentation.max_gap_seconds', 'contact_event_segmentation.max_retained_observations', 'contact_event_segmentation.min_support_count', 'contact_event_segmentation.separate_on_racket_change']`

## Every parameter

| parameter | value | class | source split | resolved source clips | parents |
|---|---|---|---|---|---|
| `contact_detection.confounder_guard.containment_min` | `1.0` | DATA_CALIBRATED | development | `['video1_kff', 'video2_edwin']` | `['shuttle.threshold']` |
| `contact_detection.confounder_guard.max_relative_motion_norm` | `0.025` | DATA_CALIBRATED | development | `['video1_kff', 'video2_edwin']` | `['shuttle.threshold']` |
| `contact_detection.dedup.max_group_frames` | `29` | DATA_CALIBRATED | development | `['video1_kff', 'video2_edwin']` | `['shuttle.threshold']` |
| `contact_detection.dedup.window_frames` | `6` | DATA_CALIBRATED | development (verification) | `['video1_kff', 'video2_edwin']` | `['shuttle.threshold']` |
| `contact_detection.max_gap_frames` | `3` | DATA_CALIBRATED | development | `['video1_kff', 'video2_edwin']` | `['shuttle.threshold']` |
| `contact_detection.pre_frames/post_frames` | `[3, 3]` | DATA_CALIBRATED | development | `['video1_kff', 'video2_edwin']` | `['shuttle.threshold']` |
| `contact_detection.proximity.threshold` | `0.586` | DATA_CALIBRATED | development | `['video1_kff', 'video2_edwin']` | `['shuttle.threshold']` |
| `contact_detection.trajectory.direction_change_threshold` | `140.1` | DATA_CALIBRATED | development | `['video1_kff', 'video2_edwin']` | `['shuttle.threshold']` |
| `contact_detection.trajectory.speed_change_threshold` | `0.989` | DATA_CALIBRATED | development | `['video1_kff', 'video2_edwin']` | `['shuttle.threshold']` |
| `contact_event_segmentation.max_active_events` | `1` | MANUALLY_CONFIGURED | NOT_APPLICABLE | `[]` | `-` |
| `contact_event_segmentation.max_event_duration_frames` | `13` | INHERITED_CALIBRATION | none directly - see parent parameters | `['video1_kff', 'video2_edwin']` | `['contact_event_segmentation.max_gap_frames']` |
| `contact_event_segmentation.max_gap_frames` | `6` | INHERITED_CALIBRATION | none directly - see parent parameters | `['video1_kff', 'video2_edwin']` | `['contact_detection.pre_frames/post_frames']` |
| `contact_event_segmentation.max_gap_seconds` | `null` | MANUALLY_CONFIGURED | NOT_APPLICABLE | `[]` | `-` |
| `contact_event_segmentation.max_retained_observations` | `64` | MANUALLY_CONFIGURED | NOT_APPLICABLE | `[]` | `-` |
| `contact_event_segmentation.min_support_count` | `2` | MANUALLY_CONFIGURED | NOT_APPLICABLE | `[]` | `-` |
| `contact_event_segmentation.reset_gap_frames` | `30` | INHERITED_CALIBRATION | none directly - see parent parameters | `['video1_kff', 'video2_edwin']` | `['contact_detection.max_gap_frames']` |
| `contact_event_segmentation.separate_on_racket_change` | `true` | MANUALLY_CONFIGURED | NOT_APPLICABLE | `[]` | `-` |
| `detector_checkpoint.court` | `null` | FIXED_EXTERNAL | detector TRAIN tier | `[]` | `-` |
| `detector_checkpoint.person` | `null` | FIXED_EXTERNAL | detector TRAIN tier | `[]` | `-` |
| `detector_checkpoint.racket` | `null` | FIXED_EXTERNAL | detector TRAIN tier | `[]` | `-` |
| `detector_checkpoint.shuttle` | `null` | FIXED_EXTERNAL | detector TRAIN tier | `[]` | `-` |
| `shuttle.threshold` | `0.55` | FIXED_EXTERNAL | shuttle detector VALIDATION tier (a DIFFERENT corpus from the contact evaluation clips) | `[]` | `-` |

## Transitive resolution

every node's resolved_source_clips is the union of its own source clips and those of every ancestor. contact_event_segmentation.max_event_duration_frames names no clip directly and resolves to the development clips through max_gap_frames and the upstream contact window. Stopping at the first node would report the segmentation layer as clip-free.

The inherited chains in full:

```
contact_event_segmentation.max_event_duration_frames
    <- contact_event_segmentation.max_gap_frames
    <- contact_detection.pre_frames/post_frames
    <- shuttle.threshold
    => resolved source clips: ['video1_kff', 'video2_edwin']
```

```
contact_event_segmentation.max_gap_frames
    <- contact_detection.pre_frames/post_frames
    <- shuttle.threshold
    => resolved source clips: ['video1_kff', 'video2_edwin']
```

```
contact_event_segmentation.reset_gap_frames
    <- contact_detection.max_gap_frames
    <- shuttle.threshold
    => resolved source clips: ['video1_kff', 'video2_edwin']
```

This is the finding that matters. `contact_event_segmentation.max_event_duration_frames` names
**no clip of its own**. An audit that stopped at the first node would report the segmentation
layer as clip-free and therefore uncontaminated. Resolved recursively, it depends on
`video1_kff` and `video2_edwin`.

## Contamination, per clip

### `video1_kff`

- `contact_detection.confounder_guard.containment_min` (DATA_CALIBRATED), selected on `development`  
  chain: `contact_detection.confounder_guard.containment_min <- shuttle.threshold`
- `contact_detection.confounder_guard.max_relative_motion_norm` (DATA_CALIBRATED), selected on `development`  
  chain: `contact_detection.confounder_guard.max_relative_motion_norm <- shuttle.threshold`
- `contact_detection.dedup.max_group_frames` (DATA_CALIBRATED), selected on `development`  
  chain: `contact_detection.dedup.max_group_frames <- shuttle.threshold`
- `contact_detection.dedup.window_frames` (DATA_CALIBRATED), selected on `development (verification)`  
  chain: `contact_detection.dedup.window_frames <- shuttle.threshold`
- `contact_detection.max_gap_frames` (DATA_CALIBRATED), selected on `development`  
  chain: `contact_detection.max_gap_frames <- shuttle.threshold`
- `contact_detection.pre_frames/post_frames` (DATA_CALIBRATED), selected on `development`  
  chain: `contact_detection.pre_frames/post_frames <- shuttle.threshold`
- `contact_detection.proximity.threshold` (DATA_CALIBRATED), selected on `development`  
  chain: `contact_detection.proximity.threshold <- shuttle.threshold`
- `contact_detection.trajectory.direction_change_threshold` (DATA_CALIBRATED), selected on `development`  
  chain: `contact_detection.trajectory.direction_change_threshold <- shuttle.threshold`
- `contact_detection.trajectory.speed_change_threshold` (DATA_CALIBRATED), selected on `development`  
  chain: `contact_detection.trajectory.speed_change_threshold <- shuttle.threshold`
- `contact_event_segmentation.max_event_duration_frames` (INHERITED_CALIBRATION), selected on `none directly - see parent parameters`  
  chain: `contact_event_segmentation.max_event_duration_frames <- contact_event_segmentation.max_gap_frames <- contact_detection.pre_frames/post_frames <- shuttle.threshold`
- `contact_event_segmentation.max_gap_frames` (INHERITED_CALIBRATION), selected on `none directly - see parent parameters`  
  chain: `contact_event_segmentation.max_gap_frames <- contact_detection.pre_frames/post_frames <- shuttle.threshold`
- `contact_event_segmentation.reset_gap_frames` (INHERITED_CALIBRATION), selected on `none directly - see parent parameters`  
  chain: `contact_event_segmentation.reset_gap_frames <- contact_detection.max_gap_frames <- shuttle.threshold`
### `video2_edwin`

- `contact_detection.confounder_guard.containment_min` (DATA_CALIBRATED), selected on `development`  
  chain: `contact_detection.confounder_guard.containment_min <- shuttle.threshold`
- `contact_detection.confounder_guard.max_relative_motion_norm` (DATA_CALIBRATED), selected on `development`  
  chain: `contact_detection.confounder_guard.max_relative_motion_norm <- shuttle.threshold`
- `contact_detection.dedup.max_group_frames` (DATA_CALIBRATED), selected on `development`  
  chain: `contact_detection.dedup.max_group_frames <- shuttle.threshold`
- `contact_detection.dedup.window_frames` (DATA_CALIBRATED), selected on `development (verification)`  
  chain: `contact_detection.dedup.window_frames <- shuttle.threshold`
- `contact_detection.max_gap_frames` (DATA_CALIBRATED), selected on `development`  
  chain: `contact_detection.max_gap_frames <- shuttle.threshold`
- `contact_detection.pre_frames/post_frames` (DATA_CALIBRATED), selected on `development`  
  chain: `contact_detection.pre_frames/post_frames <- shuttle.threshold`
- `contact_detection.proximity.threshold` (DATA_CALIBRATED), selected on `development`  
  chain: `contact_detection.proximity.threshold <- shuttle.threshold`
- `contact_detection.trajectory.direction_change_threshold` (DATA_CALIBRATED), selected on `development`  
  chain: `contact_detection.trajectory.direction_change_threshold <- shuttle.threshold`
- `contact_detection.trajectory.speed_change_threshold` (DATA_CALIBRATED), selected on `development`  
  chain: `contact_detection.trajectory.speed_change_threshold <- shuttle.threshold`
- `contact_event_segmentation.max_event_duration_frames` (INHERITED_CALIBRATION), selected on `none directly - see parent parameters`  
  chain: `contact_event_segmentation.max_event_duration_frames <- contact_event_segmentation.max_gap_frames <- contact_detection.pre_frames/post_frames <- shuttle.threshold`
- `contact_event_segmentation.max_gap_frames` (INHERITED_CALIBRATION), selected on `none directly - see parent parameters`  
  chain: `contact_event_segmentation.max_gap_frames <- contact_detection.pre_frames/post_frames <- shuttle.threshold`
- `contact_event_segmentation.reset_gap_frames` (INHERITED_CALIBRATION), selected on `none directly - see parent parameters`  
  chain: `contact_event_segmentation.reset_gap_frames <- contact_detection.max_gap_frames <- shuttle.threshold`

## The upstream detector corpus

The detectors and the shuttle threshold are `FIXED_EXTERNAL` to the contact pipeline: the contact
layer consumes their output and selected none of it. The shuttle threshold **is** in this graph,
because it decides which shuttle detections exist and therefore influences contact detection. Its
selection clips are Roboflow source clips in a different corpus, not the seven evaluation clips.

Detector tier roles:

- **FROZEN_TEST**: confirmation only, one pass per decision
- **TRAIN**: model fitting only
- **UNSEEN_PRODUCTION**: stability observation on footage with NO ground truth. No recall, precision or false-negative rate may be computed here.
- **VALIDATION**: model selection, threshold selection, architecture decisions

### One thing that cannot be verified here

```
question : does any of the seven contact evaluation clips appear in the detector training or validation corpus?
status   : UNVERIFIED
```

the detector corpus identifies its frames as '000NN_mp4-<frame>_jpg.rf.<hash>.jpg' Roboflow exports with independent numbering, and the evaluation clips are named source videos. The two corpora share no identifier, so overlap cannot be decided by name, and the detector manifest already records that id-disjointness is not content-disjointness for its own tiers (8 pixel duplicates in valid, 36 in test).

**How to settle it.** decode the evaluation clips and compare frame signatures against the 8945 TRAIN and 1936 VALIDATION images. That is a bounded, mechanical check and it is the only way to settle this.

**What it would mean.** the detectors would have been fitted on footage the contact layer is evaluated on. That would contaminate the DETECTOR lineage rather than the contact parameter selection, and it would weaken any claim that a frozen clip is unseen END TO END.

### Clips the detector corpus records as observed but never selective

- `runs/night.mp4` — training False, validation False, threshold selection False, architecture selection False, previously observed **True**  \n  measured in the temporal-filter A/B, the STEP 14A candidate audit and STEP 15A. Never used to choose anything; counts have been looked at repeatedly.
- `runs/smoke.mp4` — training False, validation False, threshold selection False, architecture selection False, previously observed **True**  \n  short smoke clip; used for pipeline smoke tests only

`runs/night.mp4` is the source of `night_portrait`. The detector corpus records it as never used
to choose anything and repeatedly looked at. That distinction is carried into the registry as
`PREVIOUSLY_OBSERVED`, which is disclosed but not disqualifying: collapsing it into
"contaminated" would disqualify every clip in the repository, and collapsing it into "clean"
would claim a first look that has already happened.
