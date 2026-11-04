# PHASE 5D - Final 9-class dataset readiness

Generated 2026-09-29T09:51:17.363602+00:00 by `scripts/phase5d_readiness_audit.py audit`. Only accepted feature tensors are counted; every count reconciles with them (section 5). No model was trained, no split manifest was written, nothing was oversampled or augmented.

> **NOT_READY_FOR_SPLIT.** Blocking: feature-source confound (pose.y_rel, pose.visibility, player, opponent). Limitations: High Serve: events < 30.

## 1. Final counts

| Class | Feature-ready | % | Videos | Matches | Players | Feature source | Rejected windows |
|---|---|---|---|---|---|---|---|
| Smash | 1147 | 14.5% | 12 | 12 | 9 | {'BFMD_ANNOTATION': 1147} | 120 |
| Drop | 841 | 10.7% | 12 | 12 | 9 | {'BFMD_ANNOTATION': 841} | 25 |
| Clear | 568 | 7.2% | 12 | 12 | 9 | {'BFMD_ANNOTATION': 568} | 16 |
| Drive | 736 | 9.3% | 12 | 12 | 9 | {'BFMD_ANNOTATION': 736} | 50 |
| Lift | 1822 | 23.1% | 12 | 12 | 9 | {'BFMD_ANNOTATION': 1822} | 143 |
| Net Shot | 2417 | 30.6% | 12 | 12 | 9 | {'BFMD_ANNOTATION': 2417} | 271 |
| High Serve | 3 | 0.0% | 3 | 3 | 6 | {'PERCEPTION': 3} | 60 |
| Flick Serve | 48 | 0.6% | 10 | 10 | 9 | {'BFMD_ANNOTATION': 48} | 10 |
| Low Serve | 313 | 4.0% | 30 | 30 | 26 | {'PERCEPTION': 313} | 807 |

Raw counts; nothing balanced, oversampled or augmented. Rejected windows: BFMD windows failing the uniform QC; for Low Serve the Phase 5C rejections; for High Serve the Phase 5B seed rejections plus any reviewer/QC rejections in 5C.

## 2. One standard for every class

The BFMD windows behind Smash, Drop, Clear, Drive, Lift, Net Shot and Flick Serve were only ever required to build. This audit identified each of them exactly (the unchanged `build_dataset` replayed under a read-only observer reproduced all 10,167 cached windows bit-for-bit) and applied the Phase 5B/5C checks: both cut detectors (histogram correlation and the pipeline's own ShotBoundaryDetector), timestamp and decode continuity, court validity at the contact and orientation, player presence and continuity, post-contact shuttle, the mask contract, duplicates. 8214 windows checked, 7579 passed. Every failing check per window: {'MISSING_COURT': 265, 'PLAYER_SELECTION_UNCERTAIN': 344, 'CAMERA_CUT': 130, 'MISSING_PLAYER': 1, 'MISSING_SHUTTLE': 4, 'DUPLICATE_EVENT': 3}. The cached windows themselves are unchanged.

## 3. Feature-source confound

- Share of each class built by the perception pipeline (the rest from BFMD's own annotations): {'smash': 0.0, 'drop': 0.0, 'clear': 0.0, 'drive': 0.0, 'lift': 0.0, 'net_shot': 0.0, 'high_serve': 1.0, 'flick_serve': 0.0, 'low_serve': 1.0}
- perception-only classes: ['high_serve', 'low_serve']; annotation-only classes: ['smash', 'drop', 'clear', 'drive', 'lift', 'net_shot', 'flick_serve']; source aligned with class: **True**
- the SAME 14 BFMD events built both ways (of 30 tried): effect = mean paired difference of the window-mean / corpus SD. Groups with |effect| >= 0.8: **['pose.y_rel', 'pose.visibility', 'player', 'opponent']**

| Feature group | Max |effect| | Feature | Median |effect| |
|---|---|---|---|
| pose.x_rel | 0.705 | pose.left_hip.x_rel | 0.386 |
| pose.y_rel | 2.86 | pose.left_hip.y_rel | 1.433 |
| pose.visibility | 4.506 | pose.left_shoulder.visibility | 3.054 |
| player | 8.256 | player.present | 0.704 |
| joint | 0.439 | joint.right_elbow.court_x | 0.097 |
| shuttle | 0.516 | shuttle.vx | 0.205 |
| interaction | 0.302 | interaction.shuttle_above_player_head | 0.174 |
| opponent | 1.239 | opponent.present | 1.037 |
| context | 0.519 | context.court_valid | 0.0 |

Presence on the same events - perception vs annotation: {'player_perception': 1.0, 'player_annotation': 0.818, 'shuttle_perception': 0.562, 'shuttle_annotation': 0.546}

**One pipeline artifact separates the classes on its own.** window-mean pose visibility - a confidence scale set by the pose model, with no stroke meaning - has median {'drive': 0.725, 'drop': 0.685, 'flick_serve': 0.585, 'low_serve': 0.851, 'lift': 0.686, 'high_serve': 0.897, 'smash': 0.671, 'net_shot': 0.689, 'clear': 0.691} by class, and separates each perception-only class from each annotation-only class with rank AUC: {'high_serve vs smash': 0.9983, 'high_serve vs drop': 0.9988, 'high_serve vs clear': 0.9982, 'high_serve vs drive': 0.9914, 'high_serve vs lift': 0.9993, 'high_serve vs net_shot': 0.9989, 'high_serve vs flick_serve': 1.0, 'low_serve vs smash': 0.9994, 'low_serve vs drop': 0.9993, 'low_serve vs clear': 0.9994, 'low_serve vs drive': 0.9958, 'low_serve vs lift': 0.9997, 'low_serve vs net_shot': 0.9995, 'low_serve vs flick_serve': 1.0}.

**Why this blocks a split.** When a class's windows all come from one pipeline and the others from another, and the same event looks measurably different through the two, a model can separate the classes by pipeline. A leakage-safe split does not remove that; it carries the confound into every partition.

## 4. High Serve

| Measure | Value |
|---|---|
| candidates | 249 |
| human reviewed | 0 |
| contact confirmed | 0 |
| contact uncertain | 0 |
| rejected by reviewer | 0 |
| deferred awaiting human review | 249 |
| accepted 5c | 0 |

No reviewer has marked a High Serve contact yet, so the 249 candidates are **deferred, awaiting human review** - never confirmed by default. The only feature-ready High Serves are the 3 cross-annotated Phase 5B samples. The contact tool is ready: `.venv313/Scripts/streamlit run streamlit_app/high_serve_contact_app.py --server.port 8531`; afterwards run `scripts/phase5d_readiness_audit.py high` then `audit`.

**Blind check** (13 serves ShuttleSet also annotated; reference hidden until save): distribution {'not yet annotated': 13}; cumulative {'exact': 0, 'within_1': 0, 'within_3': 0, 'within_5': 0}; > +-5: 0. Validation only - no human frame is ever changed to match.

| Event | Human frame | Source frame | Abs difference | Status |
|---|---|---|---|---|
| fb20k_0033_10410 | None | 10418 | None | NOT_YET_ANNOTATED |
| fb20k_0033_11653 | None | 11662 | None | NOT_YET_ANNOTATED |
| fb20k_0033_19334 | None | 19343 | None | NOT_YET_ANNOTATED |
| fb20k_0033_27141 | None | 27149 | None | NOT_YET_ANNOTATED |
| fb20k_0033_28560 | None | 28570 | None | NOT_YET_ANNOTATED |
| fb20k_0033_33959 | None | 33970 | None | NOT_YET_ANNOTATED |
| fb20k_0033_40900 | None | 40911 | None | NOT_YET_ANNOTATED |
| fb20k_0033_42368 | None | 42381 | None | NOT_YET_ANNOTATED |
| fb20k_0034_53793 | None | 53801 | None | NOT_YET_ANNOTATED |
| fb20k_0034_96901 | None | 96909 | None | NOT_YET_ANNOTATED |
| fb20k_0036_16951 | None | 16959 | None | NOT_YET_ANNOTATED |
| fb20k_0038_15924 | None | 15932 | None | NOT_YET_ANNOTATED |
| fb20k_0039_27393 | None | 27401 | None | NOT_YET_ANNOTATED |

## 5. Reconciliation

| Class | Reported | Tensors | Unique feature keys |
|---|---|---|---|
| Smash | 1147 | 1147 | 1147 |
| Drop | 841 | 841 | 841 |
| Clear | 568 | 568 | 568 |
| Drive | 736 | 736 | 736 |
| Lift | 1822 | 1822 | 1822 |
| Net Shot | 2417 | 2417 | 2417 |
| High Serve | 3 | 3 | 3 |
| Flick Serve | 48 | 48 | 48 |
| Low Serve | 313 | 313 | 313 |

## 6. Feature artifacts

| Artifact | SHA-256 |
|---|---|
| outputs/phase5d/bfmd_windows.npz | 8b91d57ea2bf68e5ec091ba70528201cb287c250c13442dfafff8f667df1e016 |
| outputs/phase5c/low_serve_features.npz | 374559eb2724896dc7cf751244f4339936b08eafb818bbe59a69be0a9ebbf3a2 |
| outputs/phase5b/serve_seed_features.npz | 2e675fdca867c48e77719fe7c09872520c0f9e2fd58b47d6a078481e91ef92e2 |
| outputs/phase5c/high_serve_features.npz | 4a440beab42350f32fc6f7a93596c6b73e3f9b522cdc9d4c81bbb41e2335c7c7 |
| outputs/stroke_windows/BFMD_offline.npz | acbeb44020f07f1436ed92ef2af48b15c486bcc07a354141526b963b85b026b7 |

Freshness: every report is newer than every feature artifact

## 7. Rights

every source is LICENSE_BLOCKED for production (reports/serve_dataset_audit.json); split readiness is a data question and grants no licence.

## 8. Status

```
PHASE_5D_STATUS
TOTAL_FEATURE_READY_EVENTS: 7895
SMASH: 1147
DROP: 841
CLEAR: 568
DRIVE: 736
LIFT: 1822
NET_SHOT: 2417
HIGH_SERVE: 3
FLICK_SERVE: 48
LOW_SERVE: 313
UNIQUE_VIDEOS: 42
UNIQUE_MATCHES: 42
UNIQUE_PLAYERS: 33
HIGH_SERVE_CONTACT_CONFIRMED: 0
HIGH_SERVE_CONTACT_UNCERTAIN: 0
LOW_SERVE_FEATURE_READY: 313
FLICK_SERVE_FEATURE_READY: 48
VIDEO_LEAKAGE: 0
MATCH_LEAKAGE: 0
PLAYER_OVERLAP: train/val 2, train/test 1, val/test 2 players
UNSEEN_VIDEO_LEAKAGE: 0
FEATURE_SHAPE: [31,104]
FEATURE_ARTIFACT_FRESH: YES
PROVENANCE_COMPLETE: YES
ALL_NINE_CLASSES_PRESENT: YES
TRAINING: NOT_PERFORMED
FINAL_STATUS: NOT_READY_FOR_SPLIT
```
