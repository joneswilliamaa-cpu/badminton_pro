# PHASE 5E - Unified perception rebuild

Generated 2026-09-30T17:43:56.662927+00:00 by `scripts/phase5e_unified_rebuild.py audit`. No production model was trained, no split manifest was written, nothing was normalised, augmented, reweighted or oversampled.

> **NOT_READY_FOR_SPLIT.**
> - BLOCKING: RALLY_EVENT_EQUIVALENCE_FAIL: {'FIRST_EVENT': '19/19 equivalent', 'MID_RALLY': '1/17 equivalent'}
> - BLOCKING: PIPELINE_SOURCE_LEAKAGE_SUBSTANTIAL: BFMD serves vs ShuttleSet Low Serves through the SAME pipeline separate at grouped-CV AUC 0.8024 (>= 0.714). Classes from one dataset only: {'smash': 'BFMD', 'drop': 'BFMD', 'clear': 'BFMD', 'drive': 'BFMD', 'lift': 'BFMD', 'net_shot': 'BFMD', 'high_serve': 'FineBadminton-20K x ShuttleSet', 'flick_serve': 'BFMD', 'low_serve': 'ShuttleSet'}
> - REVIEW: ENGINEERING_REVIEW_REQUIRED: substantial residual source separability
> - Limitations: High Serve: events < 30, absent from the unseen-video test; Flick Serve: events < 30; Low Serve: absent from the unseen-video test

## 1. What was rebuilt

Every BFMD event behind Smash, Drop, Clear, Drive, Lift, Net Shot and Flick Serve (8214 production events, plus 549 BFMD generic serves kept only as a dataset-source control) was located by its bit-verified 5D identity and rebuilt **from the source video** through the path that produced the Low Serves:

`unified perception (config/unified_pipeline.yaml via run_unified_pipeline.load_configs) -> perception_to_evidence -> contact-local court (court_frame_for) -> WindowBuilder(MODE_OFFLINE) -> phase5b_serve_seed.qc_one`

No old BFMD feature array was copied, relabelled or transformed. An event the unified path cannot validate is a rejected window, never an old window substituted.

## 2. Counts - old corpus vs unified corpus

| Class | 5D (old paths) | 5E unified | Change | Source events | Rejected |
|---|---|---|---|---|---|
| Smash | 1147 | 426 | -721 | 1267 | 841 |
| Drop | 841 | 213 | -628 | 866 | 653 |
| Clear | 568 | 249 | -319 | 584 | 335 |
| Drive | 736 | 256 | -480 | 786 | 530 |
| Lift | 1822 | 756 | -1066 | 1965 | 1209 |
| Net Shot | 2417 | 942 | -1475 | 2688 | 1746 |
| High Serve | 3 | 3 | +0 | - | 60 |
| Flick Serve | 48 | 28 | -20 | 58 | 30 |
| Low Serve | 313 | 313 | +0 | - | 807 |
| **Total** | 7895 | 3186 | -4709 | 8214 | 6211 |

Counts come from `outputs/phase5e/unified_features.npz` (reconciled with its class array). Low Serve and High Serve are the reference windows, recomputed bit-for-bit by today's code (section 5). Rejected: BFMD events the unified path rejected; for Low Serve the Phase 5C rejections; for High Serve the 5B seed rejections.

Rebuild outcomes: production {'PASS': 2870, 'REJECTED': 5344}; controls {'REJECTED': 418, 'CONTROL_PASS': 131}.

### Coverage of the 1,024-span universe

| Unit | Total | Processed | Valid | Rejected | Failed | Deferred |
|---|---|---|---|---|---|---|
| spans | 1024 | 1024 | 763 | 261 | 0 | 0 |
| events | 8763 | 8763 | 3001 | 5762 | 0 | 0 |

Definitions: {'VALID_SPAN': '>= 1 feature-ready production window', 'REJECTED_SPAN': 'processed, every event rejected by QC', 'FAILED_SPAN': 'cache unreadable or not the planned bounds', 'DEFERRED_SPAN': 'not yet processed', 'VALID_EVENT': 'PASS (production) or CONTROL_PASS (generic-serve control)'}. Frames missing inside processed spans: 30 of 357325 planned.

### Contact corroboration by class (the unchanged +-3 frame rule)

| Class | Reached the contact check | CONTACT_UNCERTAIN | Rate | No departure detected | Departure outside +-3 |
|---|---|---|---|---|---|
| Smash | 1266 | 774 | 0.6114 | 441 | 333 |
| Drop | 865 | 642 | 0.7422 | 340 | 302 |
| Clear | 584 | 298 | 0.5103 | 189 | 109 |
| Drive | 777 | 507 | 0.6525 | 222 | 285 |
| Lift | 1958 | 1148 | 0.5863 | 461 | 687 |
| Net Shot | 2685 | 1678 | 0.625 | 728 | 950 |
| Flick Serve | 58 | 23 | 0.3966 | 14 | 9 |
| generic_serve_control | 543 | 381 | 0.7017 | 258 | 123 |

The rule was not changed after seeing these rates. Distribution of (detected departure - annotated contact) per class is in the JSON (`contact_by_class`).

## 3. The reference implementation (Low Serve)

| Component | Value |
|---|---|
| perception config | config/unified_pipeline.yaml sha 26c3bd09a88c1bf1 |
| person / racket / shuttle detectors | 3da646f94f979b8d / 94ce5838f36a5d5a / f26ba4eb87d5a1f4 |
| pose model | {'id': 'usyd-community/vitpose-base-simple', 'revision': 'a93ac0c67e0b7e2c55287d21d4c460c8f3c54d45'} |
| court model | 13b1db3f245423f2 |
| tracking config | 5248c1a9bb886aa7 |
| geometry | contact-local court (contact_stroke_service.court_frame_for, records ordered by distance to the contact), FAR_END_AT_TOP orientation gate, convex non-degenerate quad |
| feature builder | src/stroke/feature_builder.py sha 40d74cc7dcc88ea7 (unchanged), MODE_OFFLINE |
| QC | phase5b_serve_seed.qc_one sha 8dde6660257155bd; thresholds {'SHUTTLESET_LOW': 30, 'BFMD_GENERIC': 10, 'VB_SHORT': 10, 'FLICK_CONTROL': 20, 'XHIGH_MATCH_FRAMES': 30, 'PRE': 15, 'POST': 15, 'WINDOW': 31, 'SPAN_MARGIN': 40, 'ANNOT_SEARCH': 15, 'CONTACT_TOL': 3, 'EST_MIN_AGREE': 0.75, 'EST_MIN_COVER': 0.6, 'ONSET_NEXT': 4, 'ONSET_MIN_SEEN': 3, 'ONSET_REACH_H': 0.6, 'ONSET_MOVE_H': 0.15, 'ONSET_MOVE_MIN_PX': 6.0, 'HIST_CUT_CORR': 0.5, 'TS_TOL': 0.5, 'MIN_PLAYER_FRAMES': 16, 'MAX_PLAYER_JUMP': 0.1, 'MIN_POST_SHUTTLE': 5} |
| git / python / torch | bb4363a174 (src dirty: True) / 3.13.14 / 2.13.0+cu126 |

The one difference is the perception SPAN: the reference ran per event over [contact-55, contact+55]; the rebuild runs merged rally spans that keep at least that context. Section 5 measures whether that changes anything.

## 4. Pipeline-source leakage (summary; full detail in PHASE_5E_PIPELINE_LEAKAGE_REPORT.md)

| Measurement | Statistic | AUC |
|---|---|---|
| Phase 5D baseline | pose-visibility proxy, serve vs other classes (max pair) | 1.0 |
| Phase 5D baseline | diagnostic classifier OLD_BFMD_PATH vs PERCEPTION | 1.0 |
| Phase 5E partial (14 spans, 2026-09-29T10:28) | pose-visibility proxy (the class-matched test was INSUFFICIENT: n=[1, 313]) | 0.6741 |
| Phase 5E final | pose-visibility proxy (like-for-like with the baseline) | 0.7976 |
| **Phase 5E final - the gate** | class-matched BFMD serves vs ShuttleSet Low Serves, same pipeline, grouped-CV logistic | **0.8024** |

Gate: FAIL at threshold 0.7142 (fixed before any final result).

| Measure | Baseline (5D) | Unified (5E) |
|---|---|---|
| window-mean pose visibility, serve vs other classes (max pair AUC) | 1.0 | 0.7976 |
| same statistic, median pair AUC | 0.9993 | 0.599 |
| diagnostic classifier OLD_BFMD_PATH vs PERCEPTION (grouped CV AUC) | 1.0 | not applicable - one path |
| old vs unified on the SAME events (grouped CV AUC) | - | 1.0 |
| class-matched serves, BFMD vs ShuttleSet, same pipeline (grouped CV AUC) | - | 0.8024 |

The residual rule (fixed before any 5E result): AUC >= 0.7142 (5D's 0.8 SD large-effect convention as an AUC) is substantial.

## 5. Reproducibility and rally/event equivalence

Rally/event equivalence: **FAIL** (details: PHASE_5E_RALLY_EVENT_EQUIVALENCE.md).

| Check | Result |
|---|---|
| low_serve | 313 of 313 identical |
| high_serve_seed | 3 of 3 identical |
| bfmd_rebuild_sample | 80 of 80 identical |
| rally/event equivalence (FIRST_EVENT) | 19/19 equivalent; tensors 6/6 identical |
| rally/event equivalence (MID_RALLY) | 1/17 equivalent; tensors 1/6 identical |

## 6. High Serve

| Measure | Value |
|---|---|
| candidates | 249 |
| human reviewed | 0 |
| contact confirmed | 0 |
| contact uncertain | 0 |
| rejected | 0 |
| deferred awaiting human review | 249 |
| store | data/annotations/high_serve_contact/annotations.jsonl |
| store exists | False |

High Serve stays a human-annotation task: 249 candidates deferred, 0 confirmed. Nothing was marked automatically; the 3 feature-ready samples are the Phase 5B cross-annotated serves. Tool: `.venv313/Scripts/streamlit run streamlit_app/high_serve_contact_app.py --server.port 8531`, then `scripts/phase5d_readiness_audit.py high`, then rerun this audit.

## 7. Rights

every source remains LICENSE_BLOCKED for production (reports/serve_dataset_audit.json; participant consent NO, rights-cleared 0). Technical readiness grants no licence.

## 8. Regression

```
tests/test_footage_rights_gate.py :: passed 93, failed 0, skipped 0
tests/test_video_acquisition.py :: 137 passed, 0 failed
tests/test_phase4_dataset_fusion.py :: 135 passed, 0 failed
tests/test_phase5_readiness.py :: 32 passed, 0 failed
tests/test_roboflow_annotation_batch.py :: 24 passed, 0 failed
tests/test_manual_annotation.py :: 26 passed, 0 failed
tests/test_production_dataset.py :: 20 passed, 0 failed
tests/test_temporal_stroke_classifier.py :: 35 passed, 0 failed
tests/test_serve_annotation_gate.py :: 20 passed, 0 failed
tests/test_serve_dataset_audit.py :: 163 passed, 0 failed
tests/test_phase5b_serve_seed.py :: 482 passed, 0 failed
tests/test_phase5c_serve_scale.py :: 409 passed, 0 failed
tests/test_phase5d_readiness.py :: 60 passed, 0 failed
tests/test_phase5e_unified_rebuild.py :: 165 passed, 0 failed

14 modules   532 passed   2 failed   2 module(s) not clean
not clean: test_stroke_inference.py, test_stroke_model_training.py
```

The two stroke-suite failures (`test_stroke_inference.py`, `test_stroke_model_training.py`) are PRE-EXISTING (identical before Phase 5E); they were not modified.

## 9. Status

```
PHASE_5E_FINAL_STATUS
---------------------
TOTAL_SPANS: 1024
PROCESSED_SPANS: 1024
VALID_SPANS: 763
REJECTED_SPANS: 261
FAILED_SPANS: 0
TOTAL_FEATURE_READY_EVENTS: 3186
SMASH: 426
DROP: 213
CLEAR: 249
DRIVE: 256
LIFT: 756
NET_SHOT: 942
HIGH_SERVE: 3
FLICK_SERVE: 28
LOW_SERVE: 313
UNIQUE_VIDEOS: 42
UNIQUE_MATCHES: 42
UNIQUE_PLAYERS: 33
RALLY_EVENT_EQUIVALENCE: FAIL
PHASE_5D_PIPELINE_LEAKAGE_AUC: 1.0 (pose-visibility proxy, serve vs other classes; OLD_BFMD_PATH vs PERCEPTION classifier 1.0)
PHASE_5E_PARTIAL_PIPELINE_LEAKAGE_AUC: 0.6741 (pose-visibility proxy at 14 spans; the class-matched test was INSUFFICIENT)
PHASE_5E_FINAL_PIPELINE_LEAKAGE_AUC: 0.8024 (class-matched: BFMD generic serves vs ShuttleSet Low Serves, same pipeline, grouped-CV logistic; pose-visibility proxy 0.7976)
PIPELINE_LEAKAGE_THRESHOLD: 0.7142
PIPELINE_LEAKAGE_STATUS: FAIL
VIDEO_LEAKAGE: 0
MATCH_LEAKAGE: 0
UNSEEN_VIDEO_LEAKAGE: 0
PLAYER_OVERLAP: train/val 2, train/test 1, val/test 2, unseen/train 2, serve sources vs BFMD 2 players
FEATURE_SHAPE: [31,104]
FEATURE_ARTIFACT_FRESH: YES
PROVENANCE_COMPLETE: YES
DUPLICATES: 0 removed, 0 remaining
BROADCAST_TWINS: 0 BFMD-vs-serve twins found; 9 known FineBadminton/ShuttleSet pairs resolved to one identity
HIGH_SERVE_CONTACT_CONFIRMED: 0
HIGH_SERVE_CONTACT_DEFERRED: 249
TRAINING: NOT_PERFORMED
SPLIT_MANIFESTS: NOT_CREATED
FINAL_STATUS: NOT_READY_FOR_SPLIT
```
