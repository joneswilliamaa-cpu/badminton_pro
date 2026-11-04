# Stroke model bake-off report

Generated 2026-10-03 08:02 UTC by `scripts/select_stroke_production_model.py` from `outputs/stroke_alternatives/experimental/`. Written for the project owner and the engineers who will run the official benchmark.

> **EXPERIMENTAL.** Every number here comes from the Phase 5E corpus and its EXPERIMENTAL grouped split, which have NOT passed the production dataset gates. No model below is production-ready.

## Decision

**Model selection is deferred.** The production dataset gates have not passed (8 failures, below), so no model is selected and none is production-ready. The hierarchy of brief section 25 is applied to the EXPERIMENTAL results only to show what it would currently indicate; on the final corpus and frozen split it must be re-run from scratch.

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

## 4. Every model evaluated (section 24 table)

Mean ± sd over the three seeds (1234, 2345, 3456) where the model is stochastic; k-NN and RBF SVM are deterministic (one run). Macro-F1 is over classes present in the partition. Latency is one `predict(sample)` call through the common interface (input validation + representation + model), median of 50; RAM is the resident-memory increase after loading the model in its own process. ECE is on unseen windows after the validation-only temperature decision.

| Model | Representation | Parameters / size | Train time | Latency CPU / GPU (1 sample, full API) | RAM / VRAM | Val macro-F1 | Test macro-F1 | Unseen macro-F1 | Unseen bal. acc | Unseen ECE | Model size | Production eligible |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Linear SVM | MULTIMODAL_SUMMARY | 11,979 coefficients | 1.7 s | 1.64 ms / - | +92 MB / - | 0.726 ± 0.000 | 0.612 ± 0.000 | 0.822 ± 0.000 | 0.799 ± 0.000 | 0.250 | 0.10 MB | NO (gates fail) |
| Linear SVM | RAW_ENGINEERED | 30,303 coefficients | 3.3 s | 1.13 ms / - | +95 MB / - | 0.714 ± 0.000 | 0.553 ± 0.000 | 0.891 ± 0.000 | 0.869 ± 0.000 | 0.286 | 0.26 MB | NO (gates fail) |
| Linear SVM | TEMPORAL_STATISTICS | 11,313 coefficients | 1.6 s | 1.40 ms / - | +93 MB / - | 0.731 ± 0.000 | 0.526 ± 0.000 | 0.817 ± 0.000 | 0.799 ± 0.000 | 0.258 | 0.10 MB | NO (gates fail) |
| k-NN | MULTIMODAL_SUMMARY | 2,311 stored rows x 1330 dims | 0.2 s | 37.55 ms / - | +131 MB / - | 0.659 (1 run) | 0.656 (1 run) | 0.817 (1 run) | 0.781 (1 run) | 0.072 | 11.76 MB | NO (gates fail) |
| k-NN | RAW_ENGINEERED | 2,311 stored rows x 3366 dims | 0.6 s | 70.26 ms / - | +152 MB / - | 0.589 (1 run) | 0.553 (1 run) | 0.813 (1 run) | 0.767 (1 run) | 0.084 | 29.72 MB | NO (gates fail) |
| k-NN | TEMPORAL_STATISTICS | 2,311 stored rows x 1256 dims | 0.3 s | 34.95 ms / - | +128 MB / - | 0.645 (1 run) | 0.693 (1 run) | 0.845 (1 run) | 0.835 (1 run) | 0.082 | 11.10 MB | NO (gates fail) |
| Random Forest | MULTIMODAL_SUMMARY | 186,458 tree nodes (500 trees) | 1.0 s | 42.30 ms / - | +138 MB / - | 0.756 ± 0.007 | 0.588 ± 0.005 | 0.912 ± 0.009 | 0.908 ± 0.009 | 0.184 | 24.42 MB | NO (gates fail) |
| Random Forest | RAW_ENGINEERED | 337,994 tree nodes (800 trees) | 3.4 s | 64.66 ms / - | +168 MB / - | 0.757 ± 0.005 | 0.734 ± 0.038 | 0.932 ± 0.004 | 0.924 ± 0.005 | 0.185 | 44.19 MB | NO (gates fail) |
| Random Forest | TEMPORAL_STATISTICS | 186,796 tree nodes (500 trees) | 1.0 s | 41.74 ms / - | +144 MB / - | 0.756 ± 0.003 | 0.597 ± 0.027 | 0.910 ± 0.008 | 0.907 ± 0.008 | 0.183 | 24.46 MB | NO (gates fail) |
| RBF SVM | MULTIMODAL_SUMMARY | 1,561 support vectors x 1330 dims | 1.0 s | 3.59 ms / - | +106 MB / - | 0.775 (1 run) | 0.715 (1 run) | 0.862 (1 run) | 0.843 (1 run) | 0.149 | 16.05 MB | NO (gates fail) |
| RBF SVM | RAW_ENGINEERED | 1,751 support vectors x 3366 dims | 4.4 s | 4.47 ms / - | +140 MB / - | 0.756 (1 run) | 0.666 (1 run) | 0.899 (1 run) | 0.877 (1 run) | 0.303 | 45.22 MB | NO (gates fail) |
| RBF SVM | TEMPORAL_STATISTICS | 1,567 support vectors x 1256 dims | 0.9 s | 2.18 ms / - | +106 MB / - | 0.766 (1 run) | 0.684 (1 run) | 0.854 (1 run) | 0.837 (1 run) | 0.142 | 15.23 MB | NO (gates fail) |
| XGBoost | MULTIMODAL_SUMMARY | 2,925 trees (325 rounds x 9) | 35.5 s | 3.02 ms / 52.92 ms | +220 MB / n/a | 0.769 ± 0.008 | 0.645 ± 0.027 | 0.902 ± 0.007 | 0.896 ± 0.004 | 0.035 | 3.84 MB | NO (gates fail) |
| XGBoost | RAW_ENGINEERED | 2,835 trees (315 rounds x 9) | 194.5 s | 2.06 ms / 155.48 ms | +222 MB / n/a | 0.779 ± 0.003 | 0.687 ± 0.021 | 0.894 ± 0.004 | 0.868 ± 0.005 | 0.039 | 5.30 MB | NO (gates fail) |
| XGBoost | TEMPORAL_STATISTICS | 1,395 trees (155 rounds x 9) | 13.6 s | 2.45 ms / 24.54 ms | +217 MB / n/a | 0.778 ± 0.004 | 0.661 ± 0.007 | 0.891 ± 0.012 | 0.887 ± 0.011 | 0.033 | 1.65 MB | NO (gates fail) |
| MLP | CANONICAL_MULTIMODAL | 859,657 params | 6.7 s | 1.99 ms / 30.48 ms | +28 MB / 28 MB | 0.748 ± 0.007 | 0.631 ± 0.026 | 0.896 ± 0.004 | 0.890 ± 0.008 | 0.039 | 3.30 MB | NO (gates fail) |
| Prototype | RAW_ENGINEERED | 44,642 params + 9 prototypes | 25.4 s | 1.43 ms / 15.40 ms | +161 MB / 28 MB | 0.726 ± 0.039 | 0.552 ± 0.054 | 0.838 ± 0.032 | 0.860 ± 0.031 | 0.055 | 0.18 MB | NO (gates fail) |
| TCN | CANONICAL_MULTIMODAL | 302,730 params | 28.3 s | 2.51 ms / 34.26 ms | +56 MB / 45 MB | 0.758 ± 0.005 | 0.561 ± 0.028 | 0.826 ± 0.037 | 0.821 ± 0.038 | 0.072 | 1.19 MB | NO (gates fail) |
| GRU | CANONICAL_MULTIMODAL | 510,858 params | 17.0 s | 9.66 ms / 9.51 ms | +101 MB / 174 MB | 0.748 ± 0.001 | 0.552 ± 0.033 | 0.852 ± 0.020 | 0.852 ± 0.017 | 0.049 | 1.97 MB | NO (gates fail) |
| Temporal Transformer | CANONICAL_MULTIMODAL | 115,978 params | 16.1 s | 1.71 ms / 29.09 ms | +49 MB / 36 MB | 0.738 ± 0.008 | 0.567 ± 0.039 | 0.794 ± 0.041 | 0.795 ± 0.030 | 0.040 | 0.47 MB | NO (gates fail) |
| Multimodal Transformer | CANONICAL_MULTIMODAL | 255,018 params | 68.6 s | 3.96 ms / 83.50 ms | +456 MB / 253 MB | 0.770 ± 0.002 | 0.570 ± 0.035 | 0.797 ± 0.059 | 0.805 ± 0.028 | 0.058 | 1.04 MB | NO (gates fail) |
| LightGBM | - | - | - | - | - | - | - | - | - | - | - | NOT_AVAILABLE: package not installed in .venv313 (not installed by this work: adding it needs explicit project approval); no explicit project approval to add the dependency (lightgbm_dependency_approved is false) |
| Few-shot Prototype (5-shot, ALL_CLASS) | RAW_ENGINEERED | as Prototype | - | as Prototype | as Prototype | 0.706 ± 0.025 | 0.523 ± 0.036 | 0.802 ± 0.037 | - | - | as Prototype | NO (experimental study) |
| Few-shot Prototype (5-shot, NOVEL_CLASS) | RAW_ENGINEERED | as Prototype | - | as Prototype | as Prototype | 0.716 ± 0.025 | 0.508 ± 0.028 | 0.815 ± 0.027 | - | - | as Prototype | NO (experimental study) |
| Zero-shot VLM | 6-frame grid, 384x216 tiles | 8.8B (qwen3-vl:8b Q4_K_M) | none | 49.0 s / query (GPU, local) | ~6-8 GB (Ollama) | - | - | 0.101 on 38 test+unseen windows (28 VALID answers) | - | - | 6.1 GB | NO (isolated experiment) |
| Few-shot VLM (9 separate example images) | 6-frame grid, 384x216 tiles | 8.8B (qwen3-vl:8b Q4_K_M) | none | - | - | - | - | FAILED: every 10-image request returned HTTP 400 at the server's default context; the same request with small tiles was later shown to need 10,639 tokens (exceed_context_size_error), which explains it. A 16k-context probe of the standard-size request ran over 25 minutes without returning on the shared GPU and was stopped. Re-run as the support-sheet track. | - | - | 6.1 GB | NO (isolated experiment) |
| Zero-shot VLM (small tiles) | 6-frame grid, 192x108 tiles | 8.8B (qwen3-vl:8b Q4_K_M) | none | 52.3 s / query (GPU, local) | ~6-8 GB (Ollama) | - | - | 0.023 on 16 test+unseen windows (13 VALID answers) | - | - | 6.1 GB | NO (isolated experiment) |
| Few-shot VLM (9 separate images, small tiles) | 6-frame grid, 192x108 tiles | 8.8B (qwen3-vl:8b Q4_K_M) | none | - | - | - | - | FAILED: HTTP 400 exceed_context_size_error - 'request (10639 tokens) exceeds the available context size (8192 tokens)' (captured by a re-run of one request). Each image costs about 1,000 tokens whatever its tile size, so 10 images do not fit; re-run as the support-sheet track. | - | - | 6.1 GB | NO (isolated experiment) |
| Few-shot VLM (one labelled support sheet) | 6-frame grid, 384x216 tiles | 8.8B (qwen3-vl:8b Q4_K_M) | none | 93.1 s / query (GPU, local) | ~6-8 GB (Ollama) | - | - | 0.108 on 16 test+unseen windows (7 VALID answers) | - | - | 6.1 GB | NO (isolated experiment) |

## 5. Hyperparameters

Every candidate tried, with its validation score, is in STROKE_CLASSICAL_MODEL_REPORT.md.

| model | representation | selected configuration | how chosen |
|---|---|---|---|
| k-NN | MULTIMODAL_SUMMARY/1 | {"n_neighbors": 11} | candidate #4 of 5 (val-best) |
| k-NN | RAW_ENGINEERED/1 | {"n_neighbors": 7} | candidate #3 of 5 (val-best) |
| k-NN | TEMPORAL_STATISTICS/1 | {"n_neighbors": 11} | candidate #4 of 5 (val-best) |
| Linear SVM | MULTIMODAL_SUMMARY/1 | {"C": 0.01} | candidate #0 of 3 (val-best) |
| Linear SVM | RAW_ENGINEERED/1 | {"C": 0.01} | candidate #0 of 3 (val-best) |
| Linear SVM | TEMPORAL_STATISTICS/1 | {"C": 0.01} | candidate #0 of 3 (val-best) |
| Prototype | RAW_ENGINEERED/1 | {"embedding_dim": 32, "metric": "cosine", "supcon_weight": 0.0} | candidate #3 of 4 (val-best) |
| Random Forest | MULTIMODAL_SUMMARY/1 | {"class_weight": "balanced", "max_depth": 20, "max_features": "sqrt", "min_samples_leaf": 1, "n_estimators": 500} | candidate #2 of 6 (val-best) |
| Random Forest | RAW_ENGINEERED/1 | {"class_weight": "balanced_subsample", "max_depth": null, "max_features": "sqrt", "min_samples_leaf": 1, "n_estimators": 800} | candidate #5 of 6 (val-best) |
| Random Forest | TEMPORAL_STATISTICS/1 | {"class_weight": "balanced", "max_depth": 20, "max_features": "sqrt", "min_samples_leaf": 1, "n_estimators": 500} | candidate #2 of 6 (val-best) |
| RBF SVM | MULTIMODAL_SUMMARY/1 | {"C": 3.0} | candidate #1 of 4 (val-best) |
| RBF SVM | RAW_ENGINEERED/1 | {"C": 3.0} | candidate #1 of 4 (val-best) |
| RBF SVM | TEMPORAL_STATISTICS/1 | {"C": 10.0} | candidate #2 of 4 (val-best) |
| XGBoost | MULTIMODAL_SUMMARY/1 | {"colsample_bytree": 0.7, "learning_rate": 0.03, "max_depth": 4, "n_estimators": 1000, "subsample": 0.8} | candidate #4 of 6 (val-best) |
| XGBoost | RAW_ENGINEERED/1 | {"colsample_bytree": 0.7, "learning_rate": 0.03, "max_depth": 8, "n_estimators": 1000, "subsample": 1.0} | candidate #5 of 6 (val-best) |
| XGBoost | TEMPORAL_STATISTICS/1 | {"colsample_bytree": 0.7, "learning_rate": 0.1, "max_depth": 4, "n_estimators": 300, "subsample": 0.8} | candidate #0 of 6 (val-best) |
| MLP | CANONICAL_MULTIMODAL/1 | configs/stroke_multimodal (existing run) | trained by src/stroke_multimodal on the same split |
| GRU | CANONICAL_MULTIMODAL/1 | configs/stroke_multimodal (existing run) | trained by src/stroke_multimodal on the same split |
| TCN | CANONICAL_MULTIMODAL/1 | configs/stroke_multimodal (existing run) | trained by src/stroke_multimodal on the same split |
| Temporal Transformer | CANONICAL_MULTIMODAL/1 | configs/stroke_multimodal (existing run) | trained by src/stroke_multimodal on the same split |
| Multimodal Transformer | CANONICAL_MULTIMODAL/1 | configs/stroke_multimodal (existing run) | trained by src/stroke_multimodal on the same split |

## 6-8. Validation, test and unseen-video results (never averaged together)

| model [representation] | val macro-F1 | test macro-F1 | unseen macro-F1 | test bal. acc | unseen bal. acc | test macro-F1 (BFMD rows only) |
|---|---|---|---|---|---|---|
| k-NN [MULTIMODAL_SUMMARY/1] | 0.659 (1 run) | 0.656 (1 run) | 0.817 (1 run) | 0.703 (1 run) | 0.781 (1 run) | 0.599 (1 run) |
| k-NN [TEMPORAL_STATISTICS/1] | 0.645 (1 run) | 0.693 (1 run) | 0.845 (1 run) | 0.744 (1 run) | 0.835 (1 run) | 0.641 (1 run) |
| Linear SVM [MULTIMODAL_SUMMARY/1] | 0.726 ± 0.000 | 0.612 ± 0.000 | 0.822 ± 0.000 | 0.599 ± 0.000 | 0.799 ± 0.000 | 0.547 ± 0.000 |
| Linear SVM [TEMPORAL_STATISTICS/1] | 0.731 ± 0.000 | 0.526 ± 0.000 | 0.817 ± 0.000 | 0.509 ± 0.000 | 0.799 ± 0.000 | 0.447 ± 0.000 |
| Prototype [RAW_ENGINEERED/1] | 0.726 ± 0.039 | 0.552 ± 0.054 | 0.838 ± 0.032 | 0.594 ± 0.046 | 0.860 ± 0.031 | 0.483 ± 0.059 |
| Random Forest [MULTIMODAL_SUMMARY/1] | 0.756 ± 0.007 | 0.588 ± 0.005 | 0.912 ± 0.009 | 0.613 ± 0.003 | 0.908 ± 0.009 | 0.519 ± 0.006 |
| Random Forest [RAW_ENGINEERED/1] | 0.757 ± 0.005 | 0.734 ± 0.038 | 0.932 ± 0.004 | 0.717 ± 0.018 | 0.924 ± 0.005 | 0.690 ± 0.044 |
| RBF SVM [MULTIMODAL_SUMMARY/1] | 0.775 (1 run) | 0.715 (1 run) | 0.862 (1 run) | 0.696 (1 run) | 0.843 (1 run) | 0.667 (1 run) |
| RBF SVM [TEMPORAL_STATISTICS/1] | 0.766 (1 run) | 0.684 (1 run) | 0.854 (1 run) | 0.660 (1 run) | 0.837 (1 run) | 0.632 (1 run) |
| XGBoost [MULTIMODAL_SUMMARY/1] | 0.769 ± 0.008 | 0.645 ± 0.027 | 0.902 ± 0.007 | 0.655 ± 0.035 | 0.896 ± 0.004 | 0.586 ± 0.032 |
| XGBoost [RAW_ENGINEERED/1] | 0.779 ± 0.003 | 0.687 ± 0.021 | 0.894 ± 0.004 | 0.706 ± 0.014 | 0.868 ± 0.005 | 0.635 ± 0.025 |
| MLP [CANONICAL_MULTIMODAL/1] | 0.748 ± 0.007 | 0.631 ± 0.026 | 0.896 ± 0.004 | 0.651 ± 0.031 | 0.890 ± 0.008 | 0.571 ± 0.028 |
| GRU [CANONICAL_MULTIMODAL/1] | 0.748 ± 0.001 | 0.552 ± 0.033 | 0.852 ± 0.020 | 0.579 ± 0.032 | 0.852 ± 0.017 | 0.480 ± 0.036 |
| TCN [CANONICAL_MULTIMODAL/1] | 0.758 ± 0.005 | 0.561 ± 0.028 | 0.826 ± 0.037 | 0.571 ± 0.023 | 0.821 ± 0.038 | 0.492 ± 0.037 |
| Temporal Transformer [CANONICAL_MULTIMODAL/1] | 0.738 ± 0.008 | 0.567 ± 0.039 | 0.794 ± 0.041 | 0.584 ± 0.034 | 0.795 ± 0.030 | 0.495 ± 0.046 |
| Multimodal Transformer [CANONICAL_MULTIMODAL/1] | 0.770 ± 0.002 | 0.570 ± 0.035 | 0.797 ± 0.059 | 0.582 ± 0.027 | 0.805 ± 0.028 | 0.499 ± 0.041 |

One row per model family and modality condition: the validation-best representation. All representations are in the classical report.

## 9-10. Per-class metrics and confusion matrices

Per-class recall on unseen (mean over seeds). High Serve has no held-out window; Low Serve is absent from unseen and ShuttleSet-only in test.

| model | Smash | Drop | Clear | Drive | Lift | Net Shot | Flick Serve |
|---|---|---|---|---|---|---|---|
| k-NN [MULTIMODAL_SUMMARY/1] | 1.000 | 0.667 | 0.833 | 0.682 | 0.972 | 0.979 | 0.333 |
| k-NN [TEMPORAL_STATISTICS/1] | 1.000 | 0.667 | 0.889 | 0.682 | 0.972 | 0.968 | 0.667 |
| Linear SVM [MULTIMODAL_SUMMARY/1] | 0.938 | 0.667 | 0.778 | 0.591 | 0.972 | 0.979 | 0.667 |
| Linear SVM [TEMPORAL_STATISTICS/1] | 0.938 | 0.600 | 0.833 | 0.591 | 0.972 | 0.989 | 0.667 |
| Prototype [RAW_ENGINEERED/1] | 0.792 | 0.644 | 0.889 | 0.803 | 0.972 | 0.922 | 1.000 |
| Random Forest [MULTIMODAL_SUMMARY/1] | 1.000 | 0.689 | 0.870 | 0.818 | 0.986 | 0.993 | 1.000 |
| Random Forest [RAW_ENGINEERED/1] | 1.000 | 0.778 | 0.907 | 0.803 | 0.986 | 0.993 | 1.000 |
| RBF SVM [MULTIMODAL_SUMMARY/1] | 1.000 | 0.667 | 0.833 | 0.773 | 0.986 | 0.979 | 0.667 |
| RBF SVM [TEMPORAL_STATISTICS/1] | 1.000 | 0.667 | 0.833 | 0.727 | 0.986 | 0.979 | 0.667 |
| XGBoost [MULTIMODAL_SUMMARY/1] | 0.938 | 0.733 | 0.833 | 0.788 | 0.981 | 1.000 | 1.000 |
| XGBoost [RAW_ENGINEERED/1] | 0.958 | 0.733 | 0.889 | 0.864 | 0.977 | 0.989 | 0.667 |
| MLP [CANONICAL_MULTIMODAL/1] | 0.979 | 0.711 | 0.907 | 0.788 | 0.981 | 0.972 | 0.889 |
| GRU [CANONICAL_MULTIMODAL/1] | 0.896 | 0.578 | 0.870 | 0.667 | 0.977 | 0.975 | 1.000 |
| TCN [CANONICAL_MULTIMODAL/1] | 0.875 | 0.467 | 0.778 | 0.773 | 0.981 | 0.982 | 0.889 |
| Temporal Transformer [CANONICAL_MULTIMODAL/1] | 0.896 | 0.533 | 0.833 | 0.682 | 0.977 | 0.975 | 0.667 |
| Multimodal Transformer [CANONICAL_MULTIMODAL/1] | 0.917 | 0.467 | 0.852 | 0.667 | 0.963 | 0.989 | 0.778 |

Confusion matrix, Random Forest [RAW_ENGINEERED/1], test (median-validation seed; rows true):

| true \ pred | Sma | Dro | Cle | Dri | Lif | Net | HiS | FlS | LoS |
|---|---|---|---|---|---|---|---|---|---|
| Smash | 15 | 1 | 2 | 0 | 0 | 1 | 0 | 0 | 0 |
| Drop | 2 | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| Clear | 2 | 0 | 2 | 0 | 0 | 0 | 0 | 0 | 0 |
| Drive | 0 | 1 | 0 | 4 | 2 | 0 | 0 | 0 | 0 |
| Lift | 0 | 0 | 0 | 0 | 4 | 1 | 0 | 0 | 0 |
| Net Shot | 0 | 0 | 0 | 0 | 1 | 28 | 0 | 0 | 0 |
| High Serve | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Flick Serve | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Low Serve | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 26 |

Confusion matrix, Random Forest [RAW_ENGINEERED/1], unseen (median-validation seed; rows true):

| true \ pred | Sma | Dro | Cle | Dri | Lif | Net | HiS | FlS | LoS |
|---|---|---|---|---|---|---|---|---|---|
| Smash | 16 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Drop | 1 | 12 | 0 | 2 | 0 | 0 | 0 | 0 | 0 |
| Clear | 2 | 0 | 16 | 0 | 0 | 0 | 0 | 0 | 0 |
| Drive | 0 | 0 | 0 | 18 | 2 | 2 | 0 | 0 | 0 |
| Lift | 0 | 0 | 0 | 1 | 71 | 0 | 0 | 0 | 0 |
| Net Shot | 0 | 0 | 0 | 0 | 0 | 94 | 0 | 0 | 0 |
| High Serve | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Flick Serve | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3 | 0 |
| Low Serve | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

Confusion matrices for every run are in `outputs/stroke_alternatives/experimental/runs/*/evaluation.json` and `.../neural/*/evaluation.json`.

## 11. Calibration

Temperature fitted on VALIDATION and adopted only if it improves held-out calibration on both video-hash halves of validation (the multimodal protocol). Test and unseen never choose it. Probabilities of decision-value models (SVM) and log-probability models (forest, XGBoost, k-NN) go through the same step.

| model | T adopted (seeds) | fitted T | unseen ECE (T=1) | unseen ECE (applied T) | unseen Brier (applied T) |
|---|---|---|---|---|---|
| k-NN [MULTIMODAL_SUMMARY/1] | 0/1 | 2.787 (1 run) | 0.072 (1 run) | 0.072 (1 run) | 0.151 (1 run) |
| k-NN [TEMPORAL_STATISTICS/1] | 0/1 | 2.770 (1 run) | 0.082 (1 run) | 0.082 (1 run) | 0.152 (1 run) |
| Linear SVM [MULTIMODAL_SUMMARY/1] | 0/3 | 0.546 ± 0.000 | 0.250 ± 0.000 | 0.250 ± 0.000 | 0.238 ± 0.000 |
| Linear SVM [TEMPORAL_STATISTICS/1] | 0/3 | 0.521 ± 0.000 | 0.258 ± 0.000 | 0.258 ± 0.000 | 0.239 ± 0.000 |
| Prototype [RAW_ENGINEERED/1] | 0/3 | 1.655 ± 0.201 | 0.055 ± 0.005 | 0.055 ± 0.005 | 0.158 ± 0.013 |
| Random Forest [MULTIMODAL_SUMMARY/1] | 0/3 | 0.600 ± 0.003 | 0.184 ± 0.004 | 0.184 ± 0.004 | 0.142 ± 0.000 |
| Random Forest [RAW_ENGINEERED/1] | 0/3 | 0.637 ± 0.016 | 0.185 ± 0.006 | 0.185 ± 0.006 | 0.141 ± 0.000 |
| RBF SVM [MULTIMODAL_SUMMARY/1] | 1/1 | 0.654 (1 run) | 0.294 (1 run) | 0.149 (1 run) | 0.159 (1 run) |
| RBF SVM [TEMPORAL_STATISTICS/1] | 1/1 | 0.662 (1 run) | 0.284 (1 run) | 0.142 (1 run) | 0.168 (1 run) |
| XGBoost [MULTIMODAL_SUMMARY/1] | 0/3 | 1.072 ± 0.013 | 0.035 ± 0.002 | 0.035 ± 0.002 | 0.092 ± 0.003 |
| XGBoost [RAW_ENGINEERED/1] | 0/3 | 1.107 ± 0.007 | 0.039 ± 0.007 | 0.039 ± 0.007 | 0.084 ± 0.001 |
| MLP [CANONICAL_MULTIMODAL/1] | 0/3 | 2.239 ± 0.790 | 0.039 ± 0.008 | 0.039 ± 0.008 | 0.099 ± 0.016 |
| GRU [CANONICAL_MULTIMODAL/1] | 0/3 | 1.715 ± 0.398 | 0.049 ± 0.014 | 0.049 ± 0.014 | 0.137 ± 0.009 |
| TCN [CANONICAL_MULTIMODAL/1] | 0/3 | 2.171 ± 0.063 | 0.072 ± 0.015 | 0.072 ± 0.015 | 0.160 ± 0.020 |
| Temporal Transformer [CANONICAL_MULTIMODAL/1] | 0/3 | 1.657 ± 0.160 | 0.040 ± 0.011 | 0.040 ± 0.011 | 0.147 ± 0.025 |
| Multimodal Transformer [CANONICAL_MULTIMODAL/1] | 0/3 | 1.443 ± 0.311 | 0.058 ± 0.010 | 0.058 ± 0.010 | 0.142 ± 0.020 |

## 12-14. Latency, RAM/VRAM, model size

Each model in its own process; CPU Intel i7-13700K (as declared). GPU state at start: 84 %, 10450 MiB; other compute workloads: 5948, C:\Users\Welcome\AppData\Roaming\uv\python\cpython-3.13.14-windows-x86_64-none\python.exe; 27764, C:\Users\Welcome\AppData\Local\Programs\Ollama\lib\ollama\llama-server.exe - GPU figures are CONTENDED upper bounds.

| model | representation | device | predict() ms median / p95 | model-only ms (1 window) | windows/s (batch 256) | RAM MB | VRAM MB | size MB |
|---|---|---|---|---|---|---|---|---|
| GRU | CANONICAL_MULTIMODAL | cpu | 9.66 / 11.25 | - | 792 | +101 | - | 1.97 |
| GRU | CANONICAL_MULTIMODAL | cuda | 9.51 / 10.29 | - | 964 | +354 | 174 | 1.97 |
| k-NN | MULTIMODAL_SUMMARY | cpu | 37.55 / 40.49 | 34.36 | 758 | +131 | - | 11.76 |
| k-NN | RAW_ENGINEERED | cpu | 70.26 / 78.14 | 73.60 | 694 | +152 | - | 29.72 |
| k-NN | TEMPORAL_STATISTICS | cpu | 34.95 / 37.18 | 34.01 | 861 | +128 | - | 11.10 |
| Linear SVM | MULTIMODAL_SUMMARY | cpu | 1.64 / 2.88 | 0.08 | 889 | +92 | - | 0.10 |
| Linear SVM | RAW_ENGINEERED | cpu | 1.13 / 1.16 | 0.24 | 1052 | +95 | - | 0.26 |
| Linear SVM | TEMPORAL_STATISTICS | cpu | 1.40 / 2.34 | 0.10 | 862 | +93 | - | 0.10 |
| MLP | CANONICAL_MULTIMODAL | cpu | 1.99 / 2.13 | - | 972 | +28 | - | 3.30 |
| MLP | CANONICAL_MULTIMODAL | cuda | 30.48 / 31.39 | - | 1648 | +430 | 28 | 3.30 |
| Multimodal Transformer | CANONICAL_MULTIMODAL | cpu | 3.96 / 6.26 | - | 653 | +456 | - | 1.04 |
| Multimodal Transformer | CANONICAL_MULTIMODAL | cuda | 83.50 / 85.49 | - | 159 | +1085 | 253 | 1.04 |
| Prototype | RAW_ENGINEERED | cpu | 1.43 / 1.70 | 0.60 | 1098 | +161 | - | 0.18 |
| Prototype | RAW_ENGINEERED | cuda | 15.40 / 15.98 | 13.53 | 1541 | +620 | 28 | 0.18 |
| Random Forest | MULTIMODAL_SUMMARY | cpu | 42.30 / 71.74 | 41.43 | 1010 | +138 | - | 24.42 |
| Random Forest | RAW_ENGINEERED | cpu | 64.66 / 101.53 | 63.74 | 1084 | +168 | - | 44.19 |
| Random Forest | TEMPORAL_STATISTICS | cpu | 41.74 / 72.12 | 41.23 | 1035 | +144 | - | 24.46 |
| RBF SVM | MULTIMODAL_SUMMARY | cpu | 3.59 / 5.53 | 1.10 | 760 | +106 | - | 16.05 |
| RBF SVM | RAW_ENGINEERED | cpu | 4.47 / 4.88 | 3.53 | 272 | +140 | - | 45.22 |
| RBF SVM | TEMPORAL_STATISTICS | cpu | 2.18 / 2.50 | 1.20 | 748 | +106 | - | 15.23 |
| TCN | CANONICAL_MULTIMODAL | cpu | 2.51 / 4.14 | - | 1174 | +56 | - | 1.19 |
| TCN | CANONICAL_MULTIMODAL | cuda | 34.26 / 35.17 | - | 1460 | +374 | 45 | 1.19 |
| Temporal Transformer | CANONICAL_MULTIMODAL | cpu | 1.71 / 2.41 | - | 1048 | +49 | - | 0.47 |
| Temporal Transformer | CANONICAL_MULTIMODAL | cuda | 29.09 / 30.36 | - | 1562 | +422 | 36 | 0.47 |
| XGBoost | MULTIMODAL_SUMMARY | cpu | 3.02 / 3.26 | 0.55 | 1051 | +220 | - | 3.84 |
| XGBoost | MULTIMODAL_SUMMARY | cuda | 52.92 / 116.75 | 47.11 | 713 | +225 | n/a (XGBoost allocates outside torch) | 3.84 |
| XGBoost | RAW_ENGINEERED | cpu | 2.06 / 2.23 | 0.57 | 1216 | +222 | - | 5.30 |
| XGBoost | RAW_ENGINEERED | cuda | 155.48 / 177.15 | 57.86 | 454 | +224 | n/a (XGBoost allocates outside torch) | 5.30 |
| XGBoost | TEMPORAL_STATISTICS | cpu | 2.45 / 2.66 | 0.35 | 1095 | +217 | - | 1.65 |
| XGBoost | TEMPORAL_STATISTICS | cuda | 24.54 / 50.62 | 22.35 | 929 | +217 | n/a (XGBoost allocates outside torch) | 1.65 |

Random-forest and k-NN single-window latency is dominated by fixed overhead (the forest's trained `n_jobs=-1` thread pool dispatches 300-800 trees per call; k-NN computes distances to every stored row) - their model-only and batch columns show the per-window cost. GPU single-window figures exceed CPU ones for these small models: kernel launch and transfer dominate, on a GPU shared with other work.

End-to-end latency is dominated by perception (about 115 s per 3.7 s event on the shared GPU, STROKE_MULTIMODAL_EVALUATION_REPORT.md): every classifier here is orders of magnitude below that, so deployment cost is decided by memory, dependencies and maintainability rather than classifier latency.

## 15. Seed variance (sd of macro-F1 over seeds)

| model | runs | val sd | test sd | unseen sd |
|---|---|---|---|---|
| k-NN [MULTIMODAL_SUMMARY/1] | 1 | deterministic | - | - |
| k-NN [RAW_ENGINEERED/1] | 1 | deterministic | - | - |
| k-NN [TEMPORAL_STATISTICS/1] | 1 | deterministic | - | - |
| Linear SVM [MULTIMODAL_SUMMARY/1] | 3 | 0.000 | 0.000 | 0.000 |
| Linear SVM [RAW_ENGINEERED/1] | 3 | 0.000 | 0.000 | 0.000 |
| Linear SVM [TEMPORAL_STATISTICS/1] | 3 | 0.000 | 0.000 | 0.000 |
| Prototype [RAW_ENGINEERED/1] | 3 | 0.039 | 0.054 | 0.032 |
| Random Forest [MULTIMODAL_SUMMARY/1] | 3 | 0.007 | 0.005 | 0.009 |
| Random Forest [RAW_ENGINEERED/1] | 3 | 0.005 | 0.038 | 0.004 |
| Random Forest [TEMPORAL_STATISTICS/1] | 3 | 0.003 | 0.027 | 0.008 |
| RBF SVM [MULTIMODAL_SUMMARY/1] | 1 | deterministic | - | - |
| RBF SVM [RAW_ENGINEERED/1] | 1 | deterministic | - | - |
| RBF SVM [TEMPORAL_STATISTICS/1] | 1 | deterministic | - | - |
| XGBoost [MULTIMODAL_SUMMARY/1] | 3 | 0.008 | 0.027 | 0.007 |
| XGBoost [RAW_ENGINEERED/1] | 3 | 0.003 | 0.021 | 0.004 |
| XGBoost [TEMPORAL_STATISTICS/1] | 3 | 0.004 | 0.007 | 0.012 |
| MLP [CANONICAL_MULTIMODAL/1] | 3 | 0.007 | 0.026 | 0.004 |
| GRU [CANONICAL_MULTIMODAL/1] | 3 | 0.001 | 0.033 | 0.020 |
| TCN [CANONICAL_MULTIMODAL/1] | 3 | 0.005 | 0.028 | 0.037 |
| Temporal Transformer [CANONICAL_MULTIMODAL/1] | 3 | 0.008 | 0.039 | 0.041 |
| Multimodal Transformer [CANONICAL_MULTIMODAL/1] | 3 | 0.002 | 0.035 | 0.059 |

## 16. Source-wise analysis

Cramér's V of class x source dataset, computed with the frozen gate implementation (`scripts/phase5f_audit.cramers_v (frozen gate)`; gate V < 0.5). **Source-independent generalisation is NOT claimed**: the gate fails.

| population | Cramér's V | n | note |
|---|---|---|---|
| corpus | 1.000 | 3186 |  |
| train | 1.000 | 2311 |  |
| val | 1.000 | 541 |  |
| test | 1.000 | 94 |  |
| unseen_video_test | - | 240 | UNDEFINED (fewer than 2 classes or 2 domains) |

Registered (median-seed) models on test + unseen, by source and by whether the hitter appears in TRAIN:

| model | BFMD | ShuttleSet | hitter seen in train | hitter not in train |
|---|---|---|---|---|
| k-NN [MULTIMODAL_SUMMARY/1] | 0.768 | 1.000 | 0.800 (n 271) | 0.632 (n 63) |
| k-NN [TEMPORAL_STATISTICS/1] | 0.802 | 1.000 | 0.834 (n 271) | 0.664 (n 63) |
| Linear SVM [MULTIMODAL_SUMMARY/1] | 0.754 | 1.000 | 0.806 (n 271) | 0.541 (n 63) |
| Linear SVM [TEMPORAL_STATISTICS/1] | 0.738 | 1.000 | 0.794 (n 271) | 0.501 (n 63) |
| Prototype [RAW_ENGINEERED/1] | 0.761 | 1.000 | 0.812 (n 271) | 0.458 (n 63) |
| Random Forest [MULTIMODAL_SUMMARY/1] | 0.834 | 1.000 | 0.869 (n 271) | 0.612 (n 63) |
| Random Forest [RAW_ENGINEERED/1] | 0.886 | 1.000 | 0.917 (n 271) | 0.710 (n 63) |
| RBF SVM [MULTIMODAL_SUMMARY/1] | 0.826 | 1.000 | 0.845 (n 271) | 0.753 (n 63) |
| RBF SVM [TEMPORAL_STATISTICS/1] | 0.819 | 1.000 | 0.835 (n 271) | 0.763 (n 63) |
| XGBoost [MULTIMODAL_SUMMARY/1] | 0.850 | 1.000 | 0.876 (n 271) | 0.702 (n 63) |
| XGBoost [RAW_ENGINEERED/1] | 0.830 | 1.000 | 0.869 (n 271) | 0.642 (n 63) |
| MLP [CANONICAL_MULTIMODAL/1] | 0.843 | 0.980 | 0.875 (n 271) | 0.553 (n 63) |
| GRU [CANONICAL_MULTIMODAL/1] | 0.785 | 1.000 | 0.826 (n 271) | 0.436 (n 63) |
| TCN [CANONICAL_MULTIMODAL/1] | 0.766 | 1.000 | 0.801 (n 271) | 0.428 (n 63) |
| Temporal Transformer [CANONICAL_MULTIMODAL/1] | 0.719 | 0.980 | 0.758 (n 271) | 0.450 (n 63) |
| Multimodal Transformer [CANONICAL_MULTIMODAL/1] | 0.725 | 1.000 | 0.756 (n 271) | 0.489 (n 63) |

ShuttleSet rows are all Low Serve, so a ShuttleSet score measures one class that is separable by source; it is not evidence of cross-source skill. Per-video, per-match and per-player tables are in `evaluation.json`.

## 17. Failure analysis

Most frequent confusions summed over the registered (median-seed) model of every family, test + unseen:

| true | predicted as | windows |
|---|---|---|
| Drop | Smash | 89 |
| Net Shot | Drive | 58 |
| Drive | Net Shot | 57 |
| Clear | Smash | 47 |
| Drop | Drive | 42 |
| Smash | Drop | 35 |
| Net Shot | Lift | 31 |
| Drive | Lift | 28 |
| Smash | Clear | 27 |
| Net Shot | Smash | 27 |

Robustness (test + unseen; Δ macro-F1 vs clean; missing evidence is masked the way the builder encodes it, never imputed):

| model | clean | missing_pose | missing_shuttle | missing_racket | partial_player_visibility | occlusion | noisy_features | court_degraded_half_frames | court_unavailable |
|---|---|---|---|---|---|---|---|---|---|
| k-NN [MULTIMODAL_SUMMARY/1] | 0.792 | -0.470 | -0.268 | +0.028 | +0.004 | -0.186 | +0.039 | +0.004 | -0.337 |
| k-NN [TEMPORAL_STATISTICS/1] | 0.825 | -0.511 | -0.297 | +0.000 | -0.055 | -0.307 | +0.008 | -0.046 | -0.417 |
| Linear SVM [MULTIMODAL_SUMMARY/1] | 0.785 | -0.420 | -0.195 | -0.028 | -0.271 | -0.093 | -0.010 | -0.064 | -0.463 |
| Linear SVM [TEMPORAL_STATISTICS/1] | 0.771 | -0.391 | -0.269 | +0.000 | -0.303 | -0.131 | -0.003 | -0.058 | -0.479 |
| Prototype [RAW_ENGINEERED/1] | 0.790 | -0.558 | -0.367 | +0.000 | -0.213 | -0.100 | -0.002 | -0.111 | -0.564 |
| Random Forest [MULTIMODAL_SUMMARY/1] | 0.855 | +0.009 | -0.442 | +0.003 | +0.000 | -0.010 | +0.000 | -0.002 | -0.660 |
| Random Forest [RAW_ENGINEERED/1] | 0.900 | -0.134 | -0.438 | +0.000 | -0.039 | -0.031 | -0.008 | -0.263 | -0.679 |
| RBF SVM [MULTIMODAL_SUMMARY/1] | 0.848 | -0.781 | -0.304 | -0.014 | -0.194 | -0.566 | -0.018 | -0.423 | -0.740 |
| RBF SVM [TEMPORAL_STATISTICS/1] | 0.841 | -0.774 | -0.306 | +0.000 | -0.206 | -0.563 | -0.016 | -0.440 | -0.774 |
| XGBoost [MULTIMODAL_SUMMARY/1] | 0.868 | -0.163 | -0.427 | -0.009 | -0.018 | -0.005 | +0.012 | -0.006 | -0.774 |
| XGBoost [RAW_ENGINEERED/1] | 0.851 | -0.246 | -0.385 | +0.000 | +0.014 | +0.006 | -0.030 | -0.180 | -0.744 |
| MLP [CANONICAL_MULTIMODAL/1] | 0.843 | -0.353 | -0.300 | +0.000 | -0.093 | -0.011 | +0.002 | +0.014 | -0.308 |
| GRU [CANONICAL_MULTIMODAL/1] | 0.810 | -0.299 | -0.327 | +0.000 | -0.096 | +0.023 | -0.009 | -0.127 | -0.435 |
| TCN [CANONICAL_MULTIMODAL/1] | 0.793 | -0.375 | -0.388 | +0.000 | -0.194 | -0.043 | +0.002 | -0.133 | -0.535 |
| Temporal Transformer [CANONICAL_MULTIMODAL/1] | 0.740 | -0.361 | -0.237 | +0.000 | -0.097 | -0.019 | +0.007 | +0.014 | -0.463 |
| Multimodal Transformer [CANONICAL_MULTIMODAL/1] | 0.760 | -0.260 | -0.256 | +0.017 | -0.027 | +0.016 | +0.000 | -0.083 | -0.634 |

## Ensemble experiment (weights and stacking chosen on VALIDATION only)

Members: mlp (CANONICAL_MULTIMODAL/1), tcn (CANONICAL_MULTIMODAL/1), xgboost (TEMPORAL_STATISTICS/1), prototype (RAW_ENGINEERED/1).

| strategy | val macro-F1 | test macro-F1 | unseen macro-F1 |
|---|---|---|---|
| probability_average | 0.783 | 0.687 | 0.881 |
| weighted_average_val_selected | 0.815 | 0.683 | 0.906 |
| majority_vote | 0.788 | 0.642 | 0.889 |
| stacking_logreg_on_val | 0.917 | 0.703 | 0.631 |
| member: mlp | 0.748 | 0.601 | 0.900 |
| member: tcn | 0.758 | 0.544 | 0.809 |
| member: xgboost | 0.779 | 0.659 | 0.905 |
| member: prototype | 0.733 | 0.589 | 0.812 |

Verdict: no ensemble beats the best single member on unseen by more than 0.01 - it has .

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

## 22. Remaining risks

- The held-out evidence is tiny (1 unseen video, 3 test videos); rankings inside the unseen band can change with one more video.
- Every class is single-source (Cramér's V 1.000): models may learn source cues; the BFMD-only columns are the only within-source evidence.
- High Serve (3 train, 0 held-out) and Flick Serve (3 unseen) cannot be assessed.
- Heavy-tailed measured builder values (wrist accel up to 1.4e7) are bounded by asinh in dense / neural models and are irrelevant to trees; their physical validity is a perception question.
- The racket stream (MULTIMODAL_SUMMARY, multimodal Transformer) is unvalidated detector output.
- joblib model files are pickles: integrity is checked by sha256, but artifacts must only ever come from this project.
- Timing figures were taken while the Phase 5F rebuild and a local VLM shared the GPU.

