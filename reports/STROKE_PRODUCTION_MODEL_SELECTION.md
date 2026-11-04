# Stroke production model selection

Generated 2026-10-03 08:02 UTC by `scripts/select_stroke_production_model.py` from `outputs/stroke_alternatives/experimental/`. Written for the project owner.

> **EXPERIMENTAL.** Every number here comes from the Phase 5E corpus and its EXPERIMENTAL grouped split, which have NOT passed the production dataset gates. No model below is production-ready.

## Result

**Model selection is deferred.**

The production dataset gates have not passed, so no model is selected, registered under `models/stroke_classifier/production/`, or described as production-ready.

## 18. Production gate status

Phase 5H final status **NOT_READY_FOR_SPLIT**. `gates.assert_production_ready()` raises `ProductionDatasetNotReady`; `train_stroke_alternatives.py --mode PRODUCTION` exits 2 before loading data. There is no override flag.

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

## 19-21. Recommended model, reasons, rejected alternatives

**Model selection is deferred** - the production gates have not passed.

EXPERIMENTAL indication from the section 25 hierarchy: **Random Forest [RAW_ENGINEERED/1]**.

1. Production dataset gates: **FAIL** -> selection deferred (below is an indication).
2. Leakage: every model used the same split (hash `edb8075e4e81`): 0 videos, 0 matches across partitions -> all pass.
3. Unseen-video macro-F1: leader Random Forest [RAW_ENGINEERED/1], 0.932. Models within 0.020 (the larger of 0.02 and twice the leader's seed sd) are treated as tied: Random Forest [MULTIMODAL_SUMMARY/1], Random Forest [RAW_ENGINEERED/1].
4. Per-class recall (worst present class on unseen, mean over seeds): kept within 0.05 of the best: Random Forest [RAW_ENGINEERED/1] (0.778).
5-10. Remaining order (seed sd, ECE, CPU latency, RAM, deployment, simplicity): Random Forest [RAW_ENGINEERED/1].

Robustness of the models inside the unseen band (the brief's final rule names robustness; it is not one of the ten hierarchy steps, so it is reported beside the ranking rather than folded into it):

| model | unseen | test | worst-class recall | mean Δ (8 conditions) | worst condition | Δ court unavailable |
|---|---|---|---|---|---|---|
| Random Forest [MULTIMODAL_SUMMARY/1] | 0.912 | 0.588 | 0.689 | -0.138 | court_unavailable -0.660 | -0.660 |
| Random Forest [RAW_ENGINEERED/1] | 0.932 | 0.734 | 0.778 | -0.199 | court_unavailable -0.679 | -0.679 |

**Caveat (an inference the data cannot settle):** the indicated model is the one in the band that depends most on court-space features (Δ -0.679 when they are removed), and the unseen video `YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-6-SF` is from the same tournament as the training video `YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Lee-Chia-Hao-TPE-F` - the same venue and, very likely, the same broadcast camera set-up. Part of its unseen lead may be venue familiarity rather than generalisation; only unseen venues in the final split can separate the two.

Validation alone would have chosen XGBoost [RAW_ENGINEERED/1] (0.779): the hierarchy does not use it, and on unseen that model scores 0.894.

Why every other model is not indicated: it falls outside the unseen band, or loses a later criterion within it - the ordered list above is the complete reason. LightGBM was not evaluated (NOT_AVAILABLE). The VLM tracks are isolated experiments and are never eligible.

**This indication is weak by construction**: unseen is ONE video (240 windows), test is three; High Serve is never evaluated; Low Serve is single-source. The official choice must be re-made on the final corpus and frozen split.

## What happens when the gates pass

1. Rebuild the canonical corpus from the final Phase 5 features; freeze the grouped split (`split.json` with version, fingerprint, video/match ids, rule).
2. `train_stroke_alternatives.py --mode PRODUCTION --corpus <final> --split <frozen>` (retrains every family from scratch) and the neural models via `train_stroke_multimodal.py --mode PRODUCTION`.
3. `evaluate_stroke_alternatives.py`, `benchmark_stroke_models.py`, `run_fewshot_study.py`, then this script: the same hierarchy, now binding.
4. Register the selected artifact under `models/stroke_classifier/production/` (immutable).

