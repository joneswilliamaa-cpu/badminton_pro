# Stroke alternative models - audit

Generated 2026-10-03 08:02 UTC by `scripts/select_stroke_production_model.py` from `outputs/stroke_alternatives/experimental/`. Written for engineers and the project owner (environment, dependencies, contracts).

> **EXPERIMENTAL.** Every number here comes from the Phase 5E corpus and its EXPERIMENTAL grouped split, which have NOT passed the production dataset gates. No model below is production-ready.

## Environment

Python 3.13.14, torch 2.13.0+cu126, scikit-learn 1.9.0, xgboost 3.4.1 (isolated copy, not in the venv), RTX 3060 12 GB, i7-13700K.

## Dependencies (brief section 32)

| package | version | licence | environment | purpose | required for production |
|---|---|---|---|---|---|
| scikit-learn | 1.9.0 | BSD-3-Clause | .venv313 (pre-existing) | random forest, SVMs, k-NN, stacking | yes if a scikit-learn model is selected |
| xgboost | 3.4.1 | Apache-2.0 | NOT in .venv313. Installed there once after a pip dry run showed no other package change, but it broke existing behaviour: `streamlit_app/services/stroke_model_training_service.py` treats XGBoost as optional and its never-exercised XGBoost branch failed on string labels (14 new failures in `src/tests/test_stroke_model_training.py`). Reverted - `pip freeze` identical to before. The benchmark imports an isolated copy from `outputs/stroke_alternatives/vendor/xgboost-3.4.1/` (git-ignored), lazily, only when an XGBoost model is built or loaded | gradient-boosted trees (benchmark only) | only if XGBoost is selected - and then the training service's XGBoost branch must be fixed before XGBoost can enter the production environment |
| lightgbm | None | MIT (upstream) | not installed | gradient-boosted trees | NOT_AVAILABLE: no explicit project approval |
| joblib | 1.5.3 | BSD-3-Clause | .venv313 (pre-existing) | scikit-learn model files | with any scikit-learn model |
| torch | 2.13.0+cu126 | BSD-3-Clause | .venv313 (pre-existing) | prototype + neural models | if a torch model is selected |
| Ollama + qwen3-vl:8b | server 0.34.4 / digest 901cae732162 | MIT / Apache-2.0 | local service (pre-existing) | isolated VLM experiment | no - never production |
| onnx / onnxruntime | None | - | not installed | - | not installed by this task (brief section 32) |

## Contracts kept

- Protected paths (`src/stroke`, `src/stroke_temporal`, `src/components/rally_segmentation.py`, `src/components/contact_detection.py`, `streamlit_app/services/stroke_annotation_service.py`, `configs/stroke_multimodal/class_mapping.json`, `src/stroke_multimodal/gates.py`):
    - git-tracked (src/components/contact_detection.py, src/components/rally_segmentation.py, streamlit_app/services/stroke_annotation_service.py): unmodified
    - not tracked by git, so git cannot attest them: src/stroke, src/stroke_temporal, configs/stroke_multimodal/class_mapping.json, src/stroke_multimodal/gates.py
    - modified since THIS alternative-model work began (2026-10-03 11:37): none
    - modified since the multimodal classifier work began (2026-10-03 00:15): src/stroke_multimodal/gates.py - written by that work itself (gates.py was created there and later given the computed feature-freshness gate)
    - builder files hashed into the pipeline fingerprint (feature_builder, court_frame, stroke_inference_adapters): 3 of 3 identical to the fingerprint recorded at training time
- Every model consumes the canonical corpus built by `src/stroke_multimodal/input_adapter.py` from the unchanged [31,104] builder; no pose/shuttle/court feature is recomputed.
- One split for every model (hash `edb8075e4e812b91`) - the same one the neural models were trained on (verified for every neural run).
- Class mapping: `configs/stroke_multimodal/class_mapping.json` (frozen order); every artifact stores its hash and loading refuses a different one.
- Production gates: `src/stroke_multimodal/gates.py`, not changed by this work; PRODUCTION mode calls `assert_production_ready()` before loading anything.

## Dataset and split

Corpus fingerprint `77c18e0540093c09`; split `EXPERIMENTAL/1` (hash `edb8075e4e812b91`, video: one canonical video id is in exactly one partition). Videos per partition: train 33, val 5, test 3, unseen_video_test 1. Video leakage 0, match leakage 0.

| class | train | val | test | unseen |
|---|---|---|---|---|
| Smash | 308 | 83 | 19 | 16 |
| Drop | 162 | 32 | 4 | 15 |
| Clear | 203 | 24 | 4 | 18 |
| Drive | 172 | 55 | 7 | 22 |
| Lift | 559 | 120 | 5 | 72 |
| Net Shot | 618 | 201 | 29 | 94 |
| High Serve | 3 | 0 | 0 | 0 |
| Flick Serve | 25 | 0 | 0 | 3 |
| Low Serve | 261 | 26 | 26 | 0 |

High Serve: 3 training windows and **0 held-out** - not evaluated by any model. Flick Serve: 25 training, 3 unseen. The unseen partition is **one video** (240 windows); test is 3 videos (94). Every class comes from one source dataset, so the frozen source-independence statistic is 1.000 (Cramér's V, corpus; gate V < 0.5).

## Files

`src/stroke_alternatives/` (dataset, representations, classical, rf, xgboost_model, lightgbm_model, svm, knn, prototype, fewshot, robustness, metrics, calibration, inference, registry, vlm), `scripts/` (train_stroke_alternatives, evaluate_stroke_alternatives, benchmark_stroke_models, run_fewshot_study, run_vlm_stroke_experiment, select_stroke_production_model), `configs/stroke_alternatives/*.yaml`, `tests/test_stroke_alternatives.py`.

