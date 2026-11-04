# Stroke production readiness report

Generated 2026-10-02 23:47 UTC by `scripts/evaluate_stroke_multimodal.py report` from `outputs/stroke_multimodal/` and `outputs/stroke_training/`. Written for the project owner deciding when official training may start.

> **EXPERIMENTAL.** Every model here was trained on the EXPERIMENTAL grouped split of the Phase 5E corpus, which has NOT passed the production dataset gates. None is a production model.

## Verdict

**NOT PRODUCTION READY. Official production training was NOT started and cannot be started**: `gates.assert_production_ready()` raises `ProductionDatasetNotReady` with 8 failing gate(s). The training system itself is production-capable (modes, gates, fingerprints, frozen-split loading, resume, export, inference API) and has been exercised in EXPERIMENTAL and TEST modes only.

## Production gate status (`src/stroke_multimodal/gates.py`)

Phase 5H final status: **NOT_READY_FOR_SPLIT** (`outputs/phase5h/phase5h_final_status.json`).

| gate | meaning | status |
|---|---|---|
| all_9_classes_meaningful_coverage | all 9 classes present with sufficient coverage | **FAIL** |
| contact_validated | contact quality validated | PASS |
| every_event_31x104 | [31,104] compatibility | PASS |
| same_pipeline_fingerprint | common pipeline fingerprint | PASS |
| provenance_complete | provenance complete | PASS |
| qc_passed | QC passed | PASS |
| duplicates_resolved | duplicate check passed | PASS |
| video_leakage_0 | no video leakage | PASS |
| match_leakage_0 | no match leakage | PASS |
| cramers_v_below_0_5_frozen_gate | source-independence gate (Cramer's V < 0.5) | **FAIL** |
| unseen_video_strategy_exists | unseen-video isolation | **FAIL** |
| rights_permit_production | rights permit production use | **FAIL** |
| phase5f_complete | consistent feature-generation path (Phase 5F complete) | **FAIL** |
| no_unresolved_integrity_incident | Phase 5 fingerprint incident resolved | **FAIL** |
| feature_artifact_fresh | feature artifact fresh | **FAIL** |

Failures as raised:

- all_9_classes_meaningful_coverage (all 9 classes present with sufficient coverage)
- cramers_v_below_0_5_frozen_gate (source-independence gate (Cramer's V < 0.5))
- unseen_video_strategy_exists (unseen-video isolation)
- rights_permit_production (rights permit production use)
- phase5f_complete (consistent feature-generation path (Phase 5F complete))
- no_unresolved_integrity_incident (Phase 5 fingerprint incident resolved)
- feature_artifact_fresh (feature artifact fresh): the Phase 5H status records no sha256 for outputs/phase5h/unified/unified_features.npz
- Phase 5H final_status is NOT_READY_FOR_SPLIT

## Success criteria

| criterion | status | evidence |
|---|---|---|
| Existing pipeline remains functional | MET | no file under src/ outside src/stroke_multimodal/ was changed; existing suites re-run |
| Rally segmentation remains unchanged | MET | not touched; rally context is UNAVAILABLE (disabled in config) |
| Existing 104-feature contract remains unchanged | MET | stroke_temporal_features/1 consumed read-only; test pins 104 names |
| 9-class mapping is frozen | MET | configs/stroke_multimodal/class_mapping.json + reorder test |
| Multimodal adapter works on real project data | MET | 3,186 Phase 5E windows -> corpus_phase5e.npz |
| Missing modality masks work | MET | masked-value invariance + all-missing tests |
| ST-GCN works with actual project pose schema | MET | 17 COCO joints, 19 edges from the pinned ViTPose config |
| Shuttle/racket encoder works with actual schemas | MET | 17 shuttle + 5 racket channels from perception records |
| Fusion Transformer trains | MET | arms G/H trained, 3 seeds each |
| MLP/GRU/TCN baselines remain available | MET | src/stroke/model.py, unchanged |
| Reproducible experiments work | MET | seeded; interrupt+resume reproduces a straight run exactly (test) |
| No train/val/test leakage | MET | 0 video / 0 match leakage; normaliser-leakage test |
| Unseen-video isolation is enforced | MET | by the training system: unseen = BFMD's own partition, never used for fitting, selection or temperature. The DATASET's unseen-video strategy gate still FAILS. |
| Pipeline fingerprints are enforced | MET | inference fails closed on mismatch (test) |
| Production gate blocks invalid datasets | MET | ProductionDatasetNotReady, no override flag (test) |
| Ablation study is generated | MET | STROKE_MULTIMODAL_ABLATION_REPORT.md |
| Calibration is evaluated | MET | ECE/Brier/reliability/class-wise; T decided on val |
| ONNX/TorchScript export works where supported | PARTIAL | TorchScript OK; ONNX NOT_AVAILABLE |
| RTX 3060 benchmark completed | MET | contended GPU - see evaluation report |
| End-to-end inference benchmark completed | MET | contended GPU |
| All existing tests pass | NOT MET - 35 failing assertions across the existing suites, none in or caused by src/stroke_multimodal (25 pre-existing since the 2026-09-24 baseline; 4 from dataset files now on disk; 3 stale High Serve counts after 5 new human confirmations; 3 from the open Phase 5E fingerprint incident) |  |
| New tests pass | MET - tests/test_stroke_multimodal.py 82 passed, 0 failed |  |
| Production model artifact is versioned | NOT MET (by design) | no production model may exist until the gates pass; the export path is immutable and versioned (stroke_multimodal_v1) and refuses non-PRODUCTION checkpoints |
| Model card is generated | MET (EXPERIMENTAL card) | export model_card.md |
| No production-ready claim is made until dataset gates pass | MET | this report |

## What the EXPERIMENTAL results do and do not show

- Selected EXPERIMENTAL candidate by mean validation macro-F1: arm G (full multimodal). It is NOT distinguishable from the runner-up (full multimodal + hierarchical auxiliary head); no 'best model' claim.
- **The validation-selected configuration is not the strongest on held-out data**: on test arm F (pose + shuttle/racket) leads, 0.636 vs 0.570 (HELPS); on unseen baseline A (MLP) leads, 0.896 vs 0.797 (HELPS); on test BFMD-only arm F (pose + shuttle/racket) leads, 0.579 vs 0.499 (HELPS); on unseen BFMD-only baseline A (MLP) leads, 0.896 vs 0.797 (HELPS). Selecting on test/unseen would be test-set selection, so the rule stands; but the multimodal model's extra validation macro-F1 is not evidence that it generalises better than the simpler baselines. Equally, the held-out partitions are too narrow to show the opposite: test is 94 windows from 3 videos and unseen is 240 windows from 1 video(s).
- Modality verdicts (validation, same-seed rule): pose added to engineered: NO MEASURABLE EFFECT; shuttle/racket added to engineered: NO MEASURABLE EFFECT; engineered added to pose: HELPS; engineered added to shuttle/racket: NO MEASURABLE EFFECT; shuttle/racket added to pose: HELPS; full model vs engineered only: HELPS; full model vs pose + engineered: HELPS; full model vs shuttle/racket + engineered: HELPS; hierarchical auxiliary head: NO MEASURABLE EFFECT; full multimodal vs TCN baseline: HELPS.
- High Serve: 3 training windows, 0 held-out - NOT EVALUATED. Flick Serve: 25 training, 3 unseen windows. Low Serve: single-source (ShuttleSet), so its score is source-confounded.
- The racket stream is detector output, consistent between training and serving (both read the same perception records) but NOT validated against racket ground truth; the racket association layer itself is not shipped.
- Heavy-tailed builder values (e.g. `joint.right_wrist.accel` max 1.4e7 vs 99th percentile 149; wrist `court_x` up to 2.6e4 when the homography projects an off-plane wrist) are measured, not missing. They overflowed float16 (NaN loss) until every stream was given a TRAIN-fitted robust centre/scale followed by asinh, which bounds them without replacing, reordering or discarding any value. The builder is unchanged; whether such values are physically valid is a perception question, recorded here.

## Remaining blockers before official training

- all_9_classes_meaningful_coverage (all 9 classes present with sufficient coverage)
- cramers_v_below_0_5_frozen_gate (source-independence gate (Cramer's V < 0.5))
- unseen_video_strategy_exists (unseen-video isolation)
- rights_permit_production (rights permit production use)
- phase5f_complete (consistent feature-generation path (Phase 5F complete))
- no_unresolved_integrity_incident (Phase 5 fingerprint incident resolved)
- feature_artifact_fresh (feature artifact fresh): the Phase 5H status records no sha256 for outputs/phase5h/unified/unified_features.npz
- Phase 5H final_status is NOT_READY_FOR_SPLIT
- Human contact marks for High Serve (`streamlit_app/high_serve_contact_app.py`, port 8531) and Low Serve subtype review (port 8532) - human work, not automatable.
- ONNX export needs `onnx` + `onnxruntime` installed in `.venv313` (an environment decision); TorchScript works now.
- Re-run the end-to-end benchmark on an idle GPU for the uncontended figure.

## Commands

Experimental training (runs now, never produces a production artifact):

```
.venv313/Scripts/python.exe scripts/train_stroke_multimodal.py --config configs/stroke_multimodal/multimodal.yaml --mode EXPERIMENTAL --corpus outputs/stroke_multimodal/corpus_phase5e.npz
```

Official production training (refuses with ProductionDatasetNotReady until every gate passes; then needs the multimodal corpus rebuilt from the Phase 5H production features and the frozen grouped split, which do not exist yet):

```
.venv313/Scripts/python.exe scripts/train_stroke_multimodal.py --config configs/stroke_multimodal/<selected>.yaml --mode PRODUCTION --corpus <multimodal corpus built from outputs/phase5h/unified/unified_features.npz> --split <frozen production split json>

.venv313/Scripts/python.exe scripts/export_stroke_model.py --checkpoint outputs/stroke_training/<production id>/model.pt --version stroke_multimodal_v1
```

## Test results

```
existing: NOT MET - 35 failing assertions across the existing suites, none in or caused by src/stroke_multimodal (25 pre-existing since the 2026-09-24 baseline; 4 from dataset files now on disk; 3 stale High Serve counts after 5 new human confirmations; 3 from the open Phase 5E fingerprint incident)
new: MET - tests/test_stroke_multimodal.py 82 passed, 0 failed

Run 2026-10-03 (.venv313, RTX 3060 shared with the Phase 5F perception rebuild).

NEW SUITE
  tests/test_stroke_multimodal.py                 82 passed, 0 failed

src/tests (scripts/run_tests.py): 122 modules, 5630 passed, 29 failed, 24 modules not clean
  2 "no summary" modules are pytest-style (no __main__ runner):
    test_contact_association.py + test_contact_detection_learned.py  72 passed under pytest
  20 modules fail exactly as in the 2026-09-24 baseline run (25 assertions): badminton_court,
    bfmd_bridge (1 of 2), bfmd_contact_recall, bfmd_dataset (3 of 4), bfmd_freeze_audit,
    coach_dashboard, coach_insights, coach_intelligence_phase (2), coach_phase2,
    dashboard_pillars, final_freeze_gate, final_training_dataset (3), governance_persistence,
    governance_readiness, interactive_dashboard, shot_serve_dashboard, stroke_inference,
    stroke_model_training, unseen_video_pipeline, visual_disambiguation
  4 assertions newer than the baseline, all about dataset files now on disk:
    test_bfmd_audit test_37 - local ShuttleSet / FineBadminton videos now match BFMD durations
    test_bfmd_bridge (+1), test_bfmd_dataset (+1), test_rally_segmentation test_48 - the
      repository scanners find the downloaded Fine-Badminton (Zenodo) annotation CSVs and the
      Phase 5 / FineBadminton outputs that carry rally keys

tests/ (each file run directly; 7 pytest-style files run under pytest: 80 passed)
  failing: test_phase5d_readiness 1, test_phase5e_unified_rebuild 3, test_phase5f 2
    3 x "confirmed == the service's strict HUMAN confirmations" (5D, 5E, 5F): the High Serve
      store now holds 5 genuine reviewer confirmations recorded on 2026-10-02, after those
      artifacts were frozen - re-running the 5D/5E/5F audits will absorb them
    3 x the open Phase 5E fingerprint-overwrite incident (5E X + 26, 5F incident check) - left
      failing deliberately until the owner decides
  all other tests/ suites pass (5B 482, 5C 409, 5G 45, 5H 37, FineBadminton 59, ...)
```

