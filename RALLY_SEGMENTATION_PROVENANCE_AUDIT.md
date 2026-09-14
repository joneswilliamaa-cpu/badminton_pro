# Rally Segmentation Provenance Audit

**Audit version:** `rally_corpus_audit/1`

---

## 1. Every signal declares its source and whether that source is production-enabled

| Signal | Source layer | Source enabled | Supports rally start |
|---|---|---|---|
| `SHUTTLE_PRESENT` | `shuttle_detection` | True | True |
| `SHUTTLE_CONTINUOUS` | `shuttle_detection` | True | True |
| `SHUTTLE_MOTION_AVAILABLE` | `shuttle_detection` | True | True |
| `PLAYER_ACTIVITY_PRESENT` | `player_tracking` | True | True |
| `MULTIPLE_PLAYERS_PRESENT` | `player_tracking` | True | True |
| `COURT_VALID` | `court_detection` | True | False |
| `CAMERA_SHOT_CONTINUOUS` | `shot_boundary_detection` | True | False |
| `EXPERIMENTAL_CONTACT_CANDIDATE` | `contact_event_segmentation` | False | False |
| `VALIDATED_CONTACT_EVENT` | `validated_contact_event` | False | False |

**Seven of nine signals come from production-enabled layers.** That is what makes this layer
different from the shot layers above it: it produces real output rather than UNAVAILABLE on
every frame. The two contact signals resolve to `UNAVAILABLE`, never to a measured false —
a disabled layer is not evidence that nothing happened.

## 2. Evidence classes are kept apart

| Class | Meaning |
|---|---|
| `VALIDATED_EVIDENCE` | somebody checked. **Unreachable in this build.** |
| `MEASURED_EXPERIMENTAL_EVIDENCE` | a layer ran and produced a value; nobody has checked it |
| `MISSING` | the observation was never made |
| `UNAVAILABLE` | the input exists but its own status forbids using it |
| `AMBIGUOUS` | the evidence was weighed and did not settle |

## 3. Transitive parameter provenance

Resolution does not stop at the first configuration node.

| Parameter | Evidence class | Chain | Contaminating clips |
|---|---|---|---|
| `ambiguity_margin` | `NOT_CALIBRATED` | ambiguity_margin | 0 |
| `camera_shot_boundary_detector` | `INHERITED_UPSTREAM` | camera_shot_boundary_detector | 2 |
| `end_gap_seconds` | `NOT_CALIBRATED` | end_gap_seconds -> shuttle_threshold_0_55 | 5 |
| `end_on_camera_cut` | `MEASURED_STRUCTURAL` | end_on_camera_cut -> camera_shot_boundary_detector | 2 |
| `max_closed_rally_history` | `MEASURED_STRUCTURAL` | max_closed_rally_history | 0 |
| `max_retained_observations` | `MEASURED_STRUCTURAL` | max_retained_observations | 0 |
| `max_retained_transitions` | `MEASURED_STRUCTURAL` | max_retained_transitions | 0 |
| `max_tracked_rally_ids` | `MEASURED_STRUCTURAL` | max_tracked_rally_ids | 0 |
| `minimum_duration_seconds` | `NOT_CALIBRATED` | minimum_duration_seconds | 0 |
| `minimum_evidence_frames` | `NOT_CALIBRATED` | minimum_evidence_frames -> shuttle_threshold_0_55 | 5 |
| `shuttle_threshold_0_55` | `INHERITED_UPSTREAM` | shuttle_threshold_0_55 | 5 |
| `start_threshold` | `NOT_CALIBRATED` | start_threshold -> shuttle_threshold_0_55 | 5 |

Total contaminating clips: **5** —
`['video1_kff', 'video2_edwin', 'video3_usopen', 'video4_allindia', 'video5_lindan']`

a parameter inherited from another layer remains contaminated by every clip used to select that ancestor. Resolution does not stop at the first configuration node.

## 4. Evaluation lock

| Field | State |
|---|---|
| `model_version` | SET |
| `source_code_digest` | SET |
| `config_digest` | SET |
| `upstream_dependency_digests` | SET |
| `dataset_digest` | **MISSING** |
| `split_manifest` | **MISSING** |
| `metric_definitions` | SET |
| `matching_tolerance_seconds` | **MISSING** |
| `acceptance_criteria` | **MISSING** |
| `selection_provenance` | SET |
| `frozen_access_budget` | SET |

Lock state: **`INCOMPLETE`**. An incomplete lock cannot open the frozen set.

## 5. Frozen access

| | |
|---|---|
| Budget | 1 |
| Accesses spent | **0** |
| Lock state | `INCOMPLETE` |

The open was attempted and refused. A refused attempt is recorded and spends nothing, so a
broken lock cannot burn the single evaluation this lineage gets.
