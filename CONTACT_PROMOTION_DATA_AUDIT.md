# CONTACT_PROMOTION_DATA_AUDIT

STEP 1 of CONTACT_EVENT_PROMOTION_POLICY_COMPLETION.
Machine-readable artefact: `CONTACT_PROMOTION_DATA_AUDIT.json`.

## Verdict

```
LABEL_EVIDENCE : INSUFFICIENT
POLICY_STATE   : REFUSED_INSUFFICIENT_EVIDENCE
policy derivation permitted : False
```

when the available evidence cannot support a valid policy the correct result is REFUSED_INSUFFICIENT_EVIDENCE. Inventing thresholds to continue would produce a policy whose only property is that it can be written down.

## The unit of evaluation

```
evaluation unit          : PHYSICAL_EVENT_GROUP
physical event groups    : 45
review packets           : 66
packets per group        : 1->30 2->10 3->4 4->1
groups with >1 packet    : 15
mixed-stratum groups     : 15
```

66 review packets correspond to 45 physical incidents. A packet-level count over-states the evidence by 46.7% and a packet-level interval is several times too narrow, so every quantity here is per event group.

a mixed-stratum group holds the SAME physical incident as both a model hit and a model miss. Scored per packet it would count as both, which is why scoring is per event group.

## Labelled corpus, at event level

```
CONTACT                      : 0
NO_CONTACT                   : 0
UNCERTAIN                    : 0
UNRESOLVED_CONFLICTING       : 0
labelled event groups        : 0
unlabelled event groups      : 45
```

| clip | event groups | CONTACT | NO_CONTACT | UNCERTAIN | unlabelled |
|---|---|---|---|---|---|
| `night_portrait` | 1 | 0 | 0 | 0 | 1 |
| `video1_kff` | 8 | 0 | 0 | 0 | 8 |
| `video2_edwin` | 12 | 0 | 0 | 0 | 12 |
| `video3_usopen` | 1 | 0 | 0 | 0 | 1 |
| `video4_allindia` | 10 | 0 | 0 | 0 | 10 |
| `video5_lindan` | 13 | 0 | 0 | 0 | 13 |

```
max fraction of positives from one clip : None
clips containing NO_CONTACT events      : none
```

## Reviewers, agreement, adjudication, provenance

```
registered reviewers                     : 0
independent reviewers with annotations   : 0
at least two independent reviewers       : False
MULTI_REVIEWER_AGREEMENT                 : NOT_MEASURED
ADJUDICATION                             : NOT_APPLICABLE
labels invented by this workflow          : 0
agreement fabricated by this workflow     : False
```

Label provenance rule: a settled label is an adjudicated label, else a label BOTH independent reviewers gave. Never a single reviewer's opinion and never a default.

## Event-level structure and leakage

```
cross-split event leakage : 0
cross-split clip leakage  : 0
clip disjoint             : True
adjacent group pairs within the grouping span : 0 (span 13 frames)
```

## The split provenance cross-check

A frozen split can be flawlessly clip-disjoint and still be worthless. What matters is not only
that its clips are absent from the other half of *this* split, but that they were never used to
**choose** any parameter of the thing being measured. That history lives in the layers' own
decision artefacts, so it is read from there.

```
frozen test clips                        : ['video1_kff', 'video2_edwin']
clips used to SELECT the operating point : ['video1_kff', 'video2_edwin']
clips used for validation                : ['video3_usopen', 'video4_allindia']
clips the upstream layer called frozen   : ['night_portrait', 'video21_amateur', 'video5_lindan']
contaminated frozen clips                : ['video1_kff', 'video2_edwin']
frozen split free of selection history   : False
```

THE FROZEN TEST IS CONTAMINATED BY SELECTION HISTORY. The frozen clips ['video1_kff', 'video2_edwin'] are exactly the clips on which the contact-detection operating point was SELECTED (['video1_kff', 'video2_edwin']). Every calibrated threshold in that layer - ['confounder_guard.containment_min', 'confounder_guard.max_relative_motion_norm', 'dedup.max_group_frames', 'dedup.window_frames', 'max_gap_frames', 'pre_frames/post_frames', 'proximity.threshold', 'trajectory.direction_change_threshold', 'trajectory.speed_change_threshold'] - was fitted on them, and the segmentation layer's spans ['max_event_duration_frames', 'max_gap_frames', 'reset_gap_frames'] are derived from those same numbers. Opening this frozen test would measure the operating point on its own fitting data, so the result would be optimistically biased and would not be a held-out measurement.

Upstream parameters fitted on those clips: `['confounder_guard.containment_min', 'confounder_guard.max_relative_motion_norm', 'dedup.max_group_frames', 'dedup.window_frames', 'max_gap_frames', 'pre_frames/post_frames', 'proximity.threshold', 'trajectory.direction_change_threshold', 'trajectory.speed_change_threshold']`

Segmentation parameters derived from those numbers:
`['max_event_duration_frames', 'max_gap_frames', 'reset_gap_frames']`

### A second split definition exists on disk

```
artefact  : outputs/contact_detection/keys/packet_key.json
clip map  : {"video5_lindan": ["frozen_test"], "video2_edwin": ["development"], "video1_kff": ["development"], "video4_allindia": ["validation"], "video3_usopen": ["validation"], "night_portrait": ["frozen_test"]}
packets where the two definitions disagree : 66 of 66
```

two split definitions for one corpus are two different held-out sets. Exactly one may be pinned by the lock, and the pinned one must be the one free of selection history.

### Which clips could serve in a frozen test

```
eligibility rule : a clip may serve in the frozen test only if it was used neither to select nor to validate any calibrated parameter of the layers under evaluation.
eligible clips   : ['night_portrait', 'video5_lindan']
eligible count   : 2
```

## Prerequisites for deriving a promotion policy

These say what must **exist**, not how good it must be, so listing them here authors no
acceptance bar.

| prerequisite | satisfied | measured |
|---|---|---|
| `settled_labels_present` | **NO** | 0 |
| `independent_reviewers` | **NO** | 0 |
| `annotation_protocol_declares_its_own_precision` | **NO** | {"artefact": "outputs/contact_ground_truth/annotation_protocol.json", "exists": false, "temporal_precision_frames": null} |
| `frozen_split_free_of_selection_history` | **NO** | {"frozen_test_clips": ["video1_kff", "video2_edwin"], "clips_used_to_select_parameters": ["video1_kff", "video2_edwin"], "contaminated_frozen_clips":  |

Unsatisfied: `['settled_labels_present', 'independent_reviewers', 'annotation_protocol_declares_its_own_precision', 'frozen_split_free_of_selection_history']`

## Consequence

`LABEL_EVIDENCE = INSUFFICIENT` and therefore
`POLICY_STATE = REFUSED_INSUFFICIENT_EVIDENCE`.

The workflow continues only to build the policy STRUCTURE and to prove the gates hold. No
threshold is invented, the policy is not locked, and the frozen budget is not spent.
