# Stroke classical model report

Generated 2026-10-03 08:02 UTC by `scripts/select_stroke_production_model.py` from `outputs/stroke_alternatives/experimental/`. Written for engineers.

> **EXPERIMENTAL.** Every number here comes from the Phase 5E corpus and its EXPERIMENTAL grouped split, which have NOT passed the production dataset gates. No model below is production-ready.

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

## Representations

| id | columns | modality condition | definition |
|---|---|---|---|
| RAW_ENGINEERED/1 | 3224 | ENGINEERED_104 | [31,104] flattened, t-15..t+15 x feature; NaN = masked |
| TEMPORAL_STATISTICS/1 | 1248 | ENGINEERED_104 | per feature over measured frames: mean, std, min, max, first, last, pre-contact mean, contact, post-contact mean, slope, range + measured fraction |
| MULTIMODAL_SUMMARY/1 | 1320 | ENGINEERED_104+RACKET+SHUTTLE_DETECTOR_CONFIDENCE | TEMPORAL_STATISTICS + the same statistics of racket box x5 and shuttle detector confidence |

Missing evidence: NaN in the representation; trees route it natively; dense models use 0 in normalised space plus a missingness indicator - the neural [x*m, m] encoding.

## Search (seed 1234, validation macro-F1)

**Random Forest, RAW_ENGINEERED/1**

| # | configuration | val macro-F1 | fit s | notes |
|---|---|---|---|---|
| 0 | {"class_weight": "balanced", "max_depth": null, "max_features": "sqrt", "min_samples_leaf": 1, "n_estimators": 300} | 0.758 | 1.9 | {} |
| 1 | {"class_weight": "balanced_subsample", "max_depth": null, "max_features": "sqrt", "min_samples_leaf": 2, "n_estimators": 500} | 0.758 | 2.2 | {} |
| 2 | {"class_weight": "balanced", "max_depth": 20, "max_features": "sqrt", "min_samples_leaf": 1, "n_estimators": 500} | 0.754 | 1.6 | {} |
| 3 | {"class_weight": "balanced_subsample", "max_depth": 12, "max_features": "log2", "min_samples_leaf": 4, "n_estimators": 500} | 0.735 | 1.3 | {} |
| 4 | {"class_weight": "balanced", "max_depth": 32, "max_features": "log2", "min_samples_leaf": 2, "n_estimators": 800} | 0.747 | 1.4 | {} |
| 5 | {"class_weight": "balanced_subsample", "max_depth": null, "max_features": "sqrt", "min_samples_leaf": 1, "n_estimators": 800} | **0.762** | 3.5 | {} |

**Random Forest, TEMPORAL_STATISTICS/1**

| # | configuration | val macro-F1 | fit s | notes |
|---|---|---|---|---|
| 0 | {"class_weight": "balanced", "max_depth": null, "max_features": "sqrt", "min_samples_leaf": 1, "n_estimators": 300} | 0.752 | 0.7 | {} |
| 1 | {"class_weight": "balanced_subsample", "max_depth": null, "max_features": "sqrt", "min_samples_leaf": 2, "n_estimators": 500} | 0.741 | 1.4 | {} |
| 2 | {"class_weight": "balanced", "max_depth": 20, "max_features": "sqrt", "min_samples_leaf": 1, "n_estimators": 500} | **0.757** | 1.1 | {} |
| 3 | {"class_weight": "balanced_subsample", "max_depth": 12, "max_features": "log2", "min_samples_leaf": 4, "n_estimators": 500} | 0.728 | 1.2 | {} |
| 4 | {"class_weight": "balanced", "max_depth": 32, "max_features": "log2", "min_samples_leaf": 2, "n_estimators": 800} | 0.736 | 1.3 | {} |
| 5 | {"class_weight": "balanced_subsample", "max_depth": null, "max_features": "sqrt", "min_samples_leaf": 1, "n_estimators": 800} | 0.729 | 2.2 | {} |

**Random Forest, MULTIMODAL_SUMMARY/1**

| # | configuration | val macro-F1 | fit s | notes |
|---|---|---|---|---|
| 0 | {"class_weight": "balanced", "max_depth": null, "max_features": "sqrt", "min_samples_leaf": 1, "n_estimators": 300} | 0.750 | 0.7 | {} |
| 1 | {"class_weight": "balanced_subsample", "max_depth": null, "max_features": "sqrt", "min_samples_leaf": 2, "n_estimators": 500} | 0.735 | 1.4 | {} |
| 2 | {"class_weight": "balanced", "max_depth": 20, "max_features": "sqrt", "min_samples_leaf": 1, "n_estimators": 500} | **0.762** | 1.1 | {} |
| 3 | {"class_weight": "balanced_subsample", "max_depth": 12, "max_features": "log2", "min_samples_leaf": 4, "n_estimators": 500} | 0.733 | 1.2 | {} |
| 4 | {"class_weight": "balanced", "max_depth": 32, "max_features": "log2", "min_samples_leaf": 2, "n_estimators": 800} | 0.744 | 1.3 | {} |
| 5 | {"class_weight": "balanced_subsample", "max_depth": null, "max_features": "sqrt", "min_samples_leaf": 1, "n_estimators": 800} | 0.727 | 2.2 | {} |

**XGBoost, RAW_ENGINEERED/1**

| # | configuration | val macro-F1 | fit s | notes |
|---|---|---|---|---|
| 0 | {"colsample_bytree": 0.7, "learning_rate": 0.1, "max_depth": 4, "n_estimators": 300, "subsample": 0.8} | 0.779 | 57.1 | {"best_iteration": 76, "n_trees_bound": 300} |
| 1 | {"colsample_bytree": 0.7, "learning_rate": 0.05, "max_depth": 6, "n_estimators": 600, "subsample": 0.8} | 0.766 | 120.5 | {"best_iteration": 165, "n_trees_bound": 600} |
| 2 | {"colsample_bytree": 1.0, "learning_rate": 0.1, "max_depth": 6, "n_estimators": 300, "subsample": 1.0} | 0.779 | 76.3 | {"best_iteration": 77, "n_trees_bound": 300} |
| 3 | {"colsample_bytree": 0.7, "learning_rate": 0.05, "max_depth": 8, "n_estimators": 600, "subsample": 0.8} | 0.767 | 132.0 | {"best_iteration": 157, "n_trees_bound": 600} |
| 4 | {"colsample_bytree": 0.7, "learning_rate": 0.03, "max_depth": 4, "n_estimators": 1000, "subsample": 0.8} | 0.775 | 155.1 | {"best_iteration": 275, "n_trees_bound": 1000} |
| 5 | {"colsample_bytree": 0.7, "learning_rate": 0.03, "max_depth": 8, "n_estimators": 1000, "subsample": 1.0} | **0.782** | 195.4 | {"best_iteration": 259, "n_trees_bound": 1000} |

**XGBoost, TEMPORAL_STATISTICS/1**

| # | configuration | val macro-F1 | fit s | notes |
|---|---|---|---|---|
| 0 | {"colsample_bytree": 0.7, "learning_rate": 0.1, "max_depth": 4, "n_estimators": 300, "subsample": 0.8} | **0.781** | 13.8 | {"best_iteration": 89, "n_trees_bound": 300} |
| 1 | {"colsample_bytree": 0.7, "learning_rate": 0.05, "max_depth": 6, "n_estimators": 600, "subsample": 0.8} | 0.774 | 35.5 | {"best_iteration": 160, "n_trees_bound": 600} |
| 2 | {"colsample_bytree": 1.0, "learning_rate": 0.1, "max_depth": 6, "n_estimators": 300, "subsample": 1.0} | 0.756 | 19.8 | {"best_iteration": 59, "n_trees_bound": 300} |
| 3 | {"colsample_bytree": 0.7, "learning_rate": 0.05, "max_depth": 8, "n_estimators": 600, "subsample": 0.8} | 0.766 | 40.6 | {"best_iteration": 142, "n_trees_bound": 600} |
| 4 | {"colsample_bytree": 0.7, "learning_rate": 0.03, "max_depth": 4, "n_estimators": 1000, "subsample": 0.8} | 0.776 | 39.4 | {"best_iteration": 280, "n_trees_bound": 1000} |
| 5 | {"colsample_bytree": 0.7, "learning_rate": 0.03, "max_depth": 8, "n_estimators": 1000, "subsample": 1.0} | 0.764 | 43.4 | {"best_iteration": 219, "n_trees_bound": 1000} |

**XGBoost, MULTIMODAL_SUMMARY/1**

| # | configuration | val macro-F1 | fit s | notes |
|---|---|---|---|---|
| 0 | {"colsample_bytree": 0.7, "learning_rate": 0.1, "max_depth": 4, "n_estimators": 300, "subsample": 0.8} | 0.761 | 13.2 | {"best_iteration": 78, "n_trees_bound": 300} |
| 1 | {"colsample_bytree": 0.7, "learning_rate": 0.05, "max_depth": 6, "n_estimators": 600, "subsample": 0.8} | 0.759 | 27.6 | {"best_iteration": 145, "n_trees_bound": 600} |
| 2 | {"colsample_bytree": 1.0, "learning_rate": 0.1, "max_depth": 6, "n_estimators": 300, "subsample": 1.0} | 0.740 | 17.0 | {"best_iteration": 71, "n_trees_bound": 300} |
| 3 | {"colsample_bytree": 0.7, "learning_rate": 0.05, "max_depth": 8, "n_estimators": 600, "subsample": 0.8} | 0.758 | 31.7 | {"best_iteration": 151, "n_trees_bound": 600} |
| 4 | {"colsample_bytree": 0.7, "learning_rate": 0.03, "max_depth": 4, "n_estimators": 1000, "subsample": 0.8} | **0.762** | 34.9 | {"best_iteration": 285, "n_trees_bound": 1000} |
| 5 | {"colsample_bytree": 0.7, "learning_rate": 0.03, "max_depth": 8, "n_estimators": 1000, "subsample": 1.0} | 0.761 | 45.2 | {"best_iteration": 217, "n_trees_bound": 1000} |

**Linear SVM, RAW_ENGINEERED/1**

| # | configuration | val macro-F1 | fit s | notes |
|---|---|---|---|---|
| 0 | {"C": 0.01} | **0.714** | 2.8 | {} |
| 1 | {"C": 0.1} | 0.710 | 3.4 | {} |
| 2 | {"C": 1.0} | 0.710 | 3.9 | {} |

**Linear SVM, TEMPORAL_STATISTICS/1**

| # | configuration | val macro-F1 | fit s | notes |
|---|---|---|---|---|
| 0 | {"C": 0.01} | **0.731** | 1.6 | {} |
| 1 | {"C": 0.1} | 0.698 | 4.5 | {} |
| 2 | {"C": 1.0} | 0.694 | 25.4 | {} |

**Linear SVM, MULTIMODAL_SUMMARY/1**

| # | configuration | val macro-F1 | fit s | notes |
|---|---|---|---|---|
| 0 | {"C": 0.01} | **0.726** | 1.6 | {} |
| 1 | {"C": 0.1} | 0.706 | 4.6 | {} |
| 2 | {"C": 1.0} | 0.693 | 31.1 | {} |

**RBF SVM, RAW_ENGINEERED/1**

| # | configuration | val macro-F1 | fit s | notes |
|---|---|---|---|---|
| 0 | {"C": 1.0} | 0.736 | 3.9 | {} |
| 1 | {"C": 3.0} | **0.756** | 4.2 | {} |
| 2 | {"C": 10.0} | 0.755 | 4.1 | {} |
| 3 | {"C": 3.0, "pca_components": 128} | 0.745 | 24.4 | {} |

**RBF SVM, TEMPORAL_STATISTICS/1**

| # | configuration | val macro-F1 | fit s | notes |
|---|---|---|---|---|
| 0 | {"C": 1.0} | 0.748 | 0.8 | {} |
| 1 | {"C": 3.0} | 0.763 | 0.8 | {} |
| 2 | {"C": 10.0} | **0.766** | 0.9 | {} |
| 3 | {"C": 3.0, "pca_components": 128} | 0.742 | 16.0 | {} |

**RBF SVM, MULTIMODAL_SUMMARY/1**

| # | configuration | val macro-F1 | fit s | notes |
|---|---|---|---|---|
| 0 | {"C": 1.0} | 0.760 | 1.0 | {} |
| 1 | {"C": 3.0} | **0.775** | 1.0 | {} |
| 2 | {"C": 10.0} | 0.760 | 1.0 | {} |
| 3 | {"C": 3.0, "pca_components": 128} | 0.771 | 10.4 | {} |

**k-NN, RAW_ENGINEERED/1**

| # | configuration | val macro-F1 | fit s | notes |
|---|---|---|---|---|
| 0 | {"n_neighbors": 1} | 0.570 | 0.6 | {"stored_rows": 2311, "dims": 3366, "stored_bytes": 31115304, "query_cost": "O(N |
| 1 | {"n_neighbors": 3} | 0.573 | 0.7 | {"stored_rows": 2311, "dims": 3366, "stored_bytes": 31115304, "query_cost": "O(N |
| 2 | {"n_neighbors": 5} | 0.588 | 0.7 | {"stored_rows": 2311, "dims": 3366, "stored_bytes": 31115304, "query_cost": "O(N |
| 3 | {"n_neighbors": 7} | **0.589** | 0.7 | {"stored_rows": 2311, "dims": 3366, "stored_bytes": 31115304, "query_cost": "O(N |
| 4 | {"n_neighbors": 11} | 0.565 | 0.7 | {"stored_rows": 2311, "dims": 3366, "stored_bytes": 31115304, "query_cost": "O(N |

**k-NN, TEMPORAL_STATISTICS/1**

| # | configuration | val macro-F1 | fit s | notes |
|---|---|---|---|---|
| 0 | {"n_neighbors": 1} | 0.634 | 0.3 | {"stored_rows": 2311, "dims": 1256, "stored_bytes": 11610464, "query_cost": "O(N |
| 1 | {"n_neighbors": 3} | 0.636 | 0.3 | {"stored_rows": 2311, "dims": 1256, "stored_bytes": 11610464, "query_cost": "O(N |
| 2 | {"n_neighbors": 5} | 0.613 | 0.2 | {"stored_rows": 2311, "dims": 1256, "stored_bytes": 11610464, "query_cost": "O(N |
| 3 | {"n_neighbors": 7} | 0.635 | 0.3 | {"stored_rows": 2311, "dims": 1256, "stored_bytes": 11610464, "query_cost": "O(N |
| 4 | {"n_neighbors": 11} | **0.645** | 0.3 | {"stored_rows": 2311, "dims": 1256, "stored_bytes": 11610464, "query_cost": "O(N |

**k-NN, MULTIMODAL_SUMMARY/1**

| # | configuration | val macro-F1 | fit s | notes |
|---|---|---|---|---|
| 0 | {"n_neighbors": 1} | 0.659 | 0.3 | {"stored_rows": 2311, "dims": 1330, "stored_bytes": 12294520, "query_cost": "O(N |
| 1 | {"n_neighbors": 3} | 0.652 | 0.3 | {"stored_rows": 2311, "dims": 1330, "stored_bytes": 12294520, "query_cost": "O(N |
| 2 | {"n_neighbors": 5} | 0.628 | 0.3 | {"stored_rows": 2311, "dims": 1330, "stored_bytes": 12294520, "query_cost": "O(N |
| 3 | {"n_neighbors": 7} | 0.651 | 0.3 | {"stored_rows": 2311, "dims": 1330, "stored_bytes": 12294520, "query_cost": "O(N |
| 4 | {"n_neighbors": 11} | **0.659** | 0.3 | {"stored_rows": 2311, "dims": 1330, "stored_bytes": 12294520, "query_cost": "O(N |

**Prototype, RAW_ENGINEERED/1**

| # | configuration | val macro-F1 | fit s | notes |
|---|---|---|---|---|
| 0 | {"embedding_dim": 64, "metric": "cosine", "supcon_weight": 0.0} | 0.744 | 20.9 | {"epochs_run": 23, "best_val_macro_f1": 0.7440849291949807, "episodes_per_epoch" |
| 1 | {"embedding_dim": 64, "metric": "euclidean", "supcon_weight": 0.0} | 0.755 | 21.4 | {"epochs_run": 25, "best_val_macro_f1": 0.7545062972392705, "episodes_per_epoch" |
| 2 | {"embedding_dim": 64, "metric": "cosine", "supcon_weight": 0.5} | 0.726 | 25.6 | {"epochs_run": 23, "best_val_macro_f1": 0.7257399184517712, "episodes_per_epoch" |
| 3 | {"embedding_dim": 32, "metric": "cosine", "supcon_weight": 0.0} | **0.761** | 32.5 | {"epochs_run": 41, "best_val_macro_f1": 0.7610298684571742, "episodes_per_epoch" |

LightGBM: **NOT_AVAILABLE** - package not installed in .venv313 (not installed by this work: adding it needs explicit project approval); no explicit project approval to add the dependency (lightgbm_dependency_approved is false).

## Selected configurations, all seeds

| model | representation | runs | val | test | unseen | unseen (BFMD) |
|---|---|---|---|---|---|---|
| k-NN | MULTIMODAL_SUMMARY/1 | 1 | 0.659 (1 run) | 0.656 (1 run) | 0.817 (1 run) | 0.817 (1 run) |
| k-NN | RAW_ENGINEERED/1 | 1 | 0.589 (1 run) | 0.553 (1 run) | 0.813 (1 run) | 0.813 (1 run) |
| k-NN | TEMPORAL_STATISTICS/1 | 1 | 0.645 (1 run) | 0.693 (1 run) | 0.845 (1 run) | 0.845 (1 run) |
| Linear SVM | MULTIMODAL_SUMMARY/1 | 3 | 0.726 ± 0.000 | 0.612 ± 0.000 | 0.822 ± 0.000 | 0.822 ± 0.000 |
| Linear SVM | RAW_ENGINEERED/1 | 3 | 0.714 ± 0.000 | 0.553 ± 0.000 | 0.891 ± 0.000 | 0.891 ± 0.000 |
| Linear SVM | TEMPORAL_STATISTICS/1 | 3 | 0.731 ± 0.000 | 0.526 ± 0.000 | 0.817 ± 0.000 | 0.817 ± 0.000 |
| Prototype | RAW_ENGINEERED/1 | 3 | 0.726 ± 0.039 | 0.552 ± 0.054 | 0.838 ± 0.032 | 0.838 ± 0.032 |
| Random Forest | MULTIMODAL_SUMMARY/1 | 3 | 0.756 ± 0.007 | 0.588 ± 0.005 | 0.912 ± 0.009 | 0.912 ± 0.009 |
| Random Forest | RAW_ENGINEERED/1 | 3 | 0.757 ± 0.005 | 0.734 ± 0.038 | 0.932 ± 0.004 | 0.932 ± 0.004 |
| Random Forest | TEMPORAL_STATISTICS/1 | 3 | 0.756 ± 0.003 | 0.597 ± 0.027 | 0.910 ± 0.008 | 0.910 ± 0.008 |
| RBF SVM | MULTIMODAL_SUMMARY/1 | 1 | 0.775 (1 run) | 0.715 (1 run) | 0.862 (1 run) | 0.862 (1 run) |
| RBF SVM | RAW_ENGINEERED/1 | 1 | 0.756 (1 run) | 0.666 (1 run) | 0.899 (1 run) | 0.899 (1 run) |
| RBF SVM | TEMPORAL_STATISTICS/1 | 1 | 0.766 (1 run) | 0.684 (1 run) | 0.854 (1 run) | 0.854 (1 run) |
| XGBoost | MULTIMODAL_SUMMARY/1 | 3 | 0.769 ± 0.008 | 0.645 ± 0.027 | 0.902 ± 0.007 | 0.902 ± 0.007 |
| XGBoost | RAW_ENGINEERED/1 | 3 | 0.779 ± 0.003 | 0.687 ± 0.021 | 0.894 ± 0.004 | 0.894 ± 0.004 |
| XGBoost | TEMPORAL_STATISTICS/1 | 3 | 0.778 ± 0.004 | 0.661 ± 0.007 | 0.891 ± 0.012 | 0.891 ± 0.012 |

## Explainability (VALIDATION population)

**k-NN, MULTIMODAL_SUMMARY/1** (val macro-F1 0.659)

| feature group (permuted) | macro-F1 drop | largest per-class recall drops |
|---|---|---|
| pose | 0.241 ± 0.023 | Smash 0.33, Drive 0.28, Drop 0.26 |
| shuttle | 0.087 ± 0.009 | Drop 0.18, Clear 0.14, Lift 0.13 |
| interaction | 0.061 ± 0.005 | Lift 0.14, Clear 0.12, Net Shot 0.07 |
| joints | 0.015 ± 0.005 | Clear 0.06, Drop 0.03, Drive 0.03 |
| player | 0.015 ± 0.006 | Drive 0.12, Drop 0.03, Clear 0.01 |
| opponent | 0.011 ± 0.004 | Net Shot 0.03, Lift 0.02, Drive 0.01 |
| context | 0.000 ± 0.000 | Smash 0.00, Drop 0.00, Clear 0.00 |

Temporal / modality ablation Δ macro-F1: temporal_pre_contact -0.112, temporal_contact_window -0.079, temporal_post_contact -0.197, missing_pose -0.388, missing_shuttle -0.140, missing_racket -0.001, court_unavailable -0.186

**k-NN, RAW_ENGINEERED/1** (val macro-F1 0.589)

| feature group (permuted) | macro-F1 drop | largest per-class recall drops |
|---|---|---|
| pose | 0.300 ± 0.027 | Smash 0.53, Lift 0.36, Drive 0.33 |
| shuttle | 0.069 ± 0.011 | Lift 0.14, Drop 0.11, Clear 0.11 |
| joints | 0.053 ± 0.011 | Clear 0.17, Drop 0.09, Drive 0.05 |
| interaction | 0.052 ± 0.014 | Lift 0.15, Clear 0.10, Low Serve 0.03 |
| player | 0.031 ± 0.005 | Clear 0.11, Drive 0.09, Lift 0.04 |
| opponent | 0.009 ± 0.003 | Lift 0.04, Drive 0.04, Clear 0.00 |
| context | 0.000 ± 0.000 | Smash 0.00, Drop 0.00, Clear 0.00 |

Temporal / modality ablation Δ macro-F1: temporal_pre_contact -0.133, temporal_contact_window -0.019, temporal_post_contact -0.137, missing_pose -0.442, missing_shuttle -0.124, missing_racket +0.000, court_unavailable -0.238

**k-NN, TEMPORAL_STATISTICS/1** (val macro-F1 0.645)

| feature group (permuted) | macro-F1 drop | largest per-class recall drops |
|---|---|---|
| pose | 0.272 ± 0.018 | Smash 0.38, Lift 0.33, Drive 0.30 |
| shuttle | 0.085 ± 0.013 | Drop 0.20, Lift 0.16, Clear 0.11 |
| interaction | 0.059 ± 0.010 | Lift 0.16, Clear 0.10, Drop 0.05 |
| player | 0.016 ± 0.010 | Drive 0.10, Clear 0.03, Lift 0.01 |
| opponent | 0.009 ± 0.008 | Drive 0.05, Drop 0.03, Smash 0.00 |
| joints | 0.005 ± 0.012 | Drop 0.11, Clear 0.03, Low Serve 0.01 |
| context | 0.000 ± 0.000 | Smash 0.00, Drop 0.00, Clear 0.00 |

Temporal / modality ablation Δ macro-F1: temporal_pre_contact -0.114, temporal_contact_window -0.058, temporal_post_contact -0.194, missing_pose -0.382, missing_shuttle -0.129, missing_racket +0.000, court_unavailable -0.173

**Linear SVM, MULTIMODAL_SUMMARY/1** (val macro-F1 0.726)

| feature group (permuted) | macro-F1 drop | largest per-class recall drops |
|---|---|---|
| pose | 0.197 ± 0.016 | Low Serve 0.38, Drive 0.25, Smash 0.22 |
| interaction | 0.141 ± 0.006 | Lift 0.32, Clear 0.15, Smash 0.14 |
| joints | 0.051 ± 0.005 | Smash 0.11, Low Serve 0.10, Drive 0.05 |
| shuttle | 0.043 ± 0.005 | Drop 0.08, Lift 0.08, Clear 0.07 |
| player | 0.038 ± 0.022 | Low Serve 0.15, Smash 0.08, Drive 0.08 |
| opponent | 0.032 ± 0.004 | Net Shot 0.09, Drop 0.06, Drive 0.05 |
| context | -0.001 ± 0.002 | Smash 0.00, Drop 0.00, Clear 0.00 |

Temporal / modality ablation Δ macro-F1: temporal_pre_contact -0.290, temporal_contact_window -0.144, temporal_post_contact -0.373, missing_pose -0.378, missing_shuttle -0.203, missing_racket -0.013, court_unavailable -0.397

**Linear SVM, RAW_ENGINEERED/1** (val macro-F1 0.714)

| feature group (permuted) | macro-F1 drop | largest per-class recall drops |
|---|---|---|
| pose | 0.268 ± 0.007 | Smash 0.41, Drop 0.36, Drive 0.33 |
| interaction | 0.130 ± 0.009 | Lift 0.27, Net Shot 0.15, Drop 0.12 |
| player | 0.115 ± 0.012 | Low Serve 0.29, Drive 0.15, Lift 0.14 |
| shuttle | 0.093 ± 0.003 | Lift 0.22, Net Shot 0.11, Drive 0.10 |
| opponent | 0.062 ± 0.007 | Drop 0.15, Net Shot 0.12, Drive 0.07 |
| joints | 0.056 ± 0.013 | Low Serve 0.12, Drive 0.08, Drop 0.07 |
| context | 0.000 ± 0.000 | Smash 0.00, Drop 0.00, Clear 0.00 |

Temporal / modality ablation Δ macro-F1: temporal_pre_contact -0.131, temporal_contact_window -0.072, temporal_post_contact -0.212, missing_pose -0.384, missing_shuttle -0.249, missing_racket +0.000, court_unavailable -0.338

**Linear SVM, TEMPORAL_STATISTICS/1** (val macro-F1 0.731)

| feature group (permuted) | macro-F1 drop | largest per-class recall drops |
|---|---|---|
| pose | 0.213 ± 0.007 | Low Serve 0.38, Drive 0.27, Smash 0.24 |
| interaction | 0.150 ± 0.029 | Lift 0.38, Clear 0.24, Drive 0.12 |
| player | 0.065 ± 0.004 | Low Serve 0.13, Drive 0.13, Smash 0.09 |
| shuttle | 0.063 ± 0.012 | Clear 0.24, Drop 0.10, Lift 0.09 |
| joints | 0.050 ± 0.024 | Smash 0.09, Clear 0.06, Drop 0.05 |
| opponent | 0.043 ± 0.007 | Net Shot 0.09, Drop 0.08, Drive 0.07 |
| context | 0.003 ± 0.006 | Clear 0.01, Drive 0.01, Smash 0.01 |

Temporal / modality ablation Δ macro-F1: temporal_pre_contact -0.337, temporal_contact_window -0.188, temporal_post_contact -0.402, missing_pose -0.414, missing_shuttle -0.203, missing_racket +0.000, court_unavailable -0.451

**Prototype, RAW_ENGINEERED/1** (val macro-F1 0.733)

| feature group (permuted) | macro-F1 drop | largest per-class recall drops |
|---|---|---|
| player | 0.221 ± 0.014 | Low Serve 0.68, Drive 0.35, Smash 0.25 |
| pose | 0.188 ± 0.007 | Drive 0.38, Lift 0.22, Drop 0.22 |
| shuttle | 0.132 ± 0.008 | Lift 0.33, Clear 0.31, Drop 0.11 |
| interaction | 0.125 ± 0.011 | Clear 0.31, Lift 0.19, Drive 0.15 |
| opponent | 0.097 ± 0.011 | Drop 0.19, Smash 0.13, Clear 0.12 |
| joints | 0.094 ± 0.009 | Low Serve 0.26, Smash 0.20, Drive 0.15 |
| context | 0.002 ± 0.001 | Smash 0.01, Lift 0.00, Drop 0.00 |

Temporal / modality ablation Δ macro-F1: temporal_pre_contact -0.029, temporal_contact_window -0.017, temporal_post_contact -0.222, missing_pose -0.575, missing_shuttle -0.251, missing_racket +0.000, court_unavailable -0.483

**Random Forest, MULTIMODAL_SUMMARY/1** (val macro-F1 0.757)

| feature group (permuted) | macro-F1 drop | largest per-class recall drops |
|---|---|---|
| interaction | 0.187 ± 0.004 | Lift 0.48, Clear 0.26, Net Shot 0.14 |
| player | 0.110 ± 0.009 | Low Serve 0.67, Drive 0.10, Lift 0.04 |
| pose | 0.071 ± 0.009 | Drive 0.18, Smash 0.15, Lift 0.07 |
| shuttle | 0.029 ± 0.006 | Drop 0.06, Clear 0.04, Net Shot 0.03 |
| joints | 0.022 ± 0.003 | Drive 0.10, Clear 0.01, Drop 0.01 |
| opponent | 0.012 ± 0.003 | Drop 0.05, Drive 0.03, Net Shot 0.02 |
| context | 0.000 ± 0.000 | Smash 0.00, Drop 0.00, Clear 0.00 |

Top impurity/gain features: `shuttle.court_y:last` 0.0113, `interaction.shuttle_signed_net_distance:post_mean` 0.0106, `interaction.shuttle_signed_net_distance:last` 0.0100, `interaction.shuttle_minus_player_y:post_mean` 0.0097, `opponent.distance_to_player:post_mean` 0.0083, `interaction.shuttle_minus_player_y:slope` 0.0078, `shuttle.court_y:slope` 0.0075, `interaction.shuttle_to_player_torso:last` 0.0073, `shuttle.court_y:post_mean` 0.0072, `opponent.distance_to_player:last` 0.0070

Temporal / modality ablation Δ macro-F1: temporal_pre_contact -0.161, temporal_contact_window -0.019, temporal_post_contact -0.235, missing_pose -0.096, missing_shuttle -0.259, missing_racket +0.001, court_unavailable -0.539

**Random Forest, RAW_ENGINEERED/1** (val macro-F1 0.757)

| feature group (permuted) | macro-F1 drop | largest per-class recall drops |
|---|---|---|
| interaction | 0.198 ± 0.012 | Lift 0.37, Clear 0.31, Drive 0.27 |
| player | 0.170 ± 0.014 | Low Serve 0.91, Drive 0.24, Lift 0.09 |
| opponent | 0.096 ± 0.011 | Drop 0.33, Smash 0.15, Drive 0.10 |
| pose | 0.079 ± 0.004 | Drive 0.30, Smash 0.17, Lift 0.04 |
| shuttle | 0.047 ± 0.002 | Drop 0.14, Lift 0.10, Clear 0.07 |
| joints | 0.035 ± 0.004 | Drive 0.19, Drop 0.06, Lift 0.01 |
| context | 0.000 ± 0.000 | Smash 0.00, Drop 0.00, Clear 0.00 |

Top impurity/gain features: `t+11:interaction.shuttle_signed_net_distance` 0.0057, `t+05:shuttle.court_y` 0.0053, `t+09:shuttle.court_y` 0.0053, `t+11:shuttle.court_y` 0.0053, `t+10:opponent.distance_to_player` 0.0051, `t+04:shuttle.court_y` 0.0049, `t+12:interaction.shuttle_signed_net_distance` 0.0048, `t+04:interaction.shuttle_signed_net_distance` 0.0048, `t+03:interaction.shuttle_signed_net_distance` 0.0047, `t+15:opponent.distance_to_player` 0.0046

Temporal / modality ablation Δ macro-F1: temporal_pre_contact -0.119, temporal_contact_window -0.007, temporal_post_contact -0.318, missing_pose -0.155, missing_shuttle -0.171, missing_racket +0.000, court_unavailable -0.511

**Random Forest, TEMPORAL_STATISTICS/1** (val macro-F1 0.757)

| feature group (permuted) | macro-F1 drop | largest per-class recall drops |
|---|---|---|
| interaction | 0.187 ± 0.013 | Lift 0.46, Clear 0.28, Drop 0.15 |
| player | 0.108 ± 0.019 | Low Serve 0.65, Drive 0.11, Drop 0.08 |
| pose | 0.074 ± 0.009 | Drive 0.25, Smash 0.14, Drop 0.08 |
| shuttle | 0.035 ± 0.009 | Drop 0.12, Drive 0.07, Clear 0.04 |
| joints | 0.018 ± 0.003 | Drive 0.10, Drop 0.07, Lift 0.01 |
| opponent | 0.012 ± 0.002 | Drop 0.08, Net Shot 0.01, Lift 0.01 |
| context | 0.000 ± 0.000 | Smash 0.00, Drop 0.00, Clear 0.00 |

Top impurity/gain features: `interaction.shuttle_signed_net_distance:last` 0.0124, `shuttle.court_y:last` 0.0120, `interaction.shuttle_signed_net_distance:post_mean` 0.0112, `shuttle.court_y:post_mean` 0.0111, `opponent.distance_to_player:post_mean` 0.0099, `interaction.shuttle_signed_net_distance:slope` 0.0093, `opponent.distance_to_player:last` 0.0093, `interaction.shuttle_minus_player_y:slope` 0.0084, `shuttle.court_y:slope` 0.0073, `interaction.shuttle_to_player_feet:last` 0.0072

Temporal / modality ablation Δ macro-F1: temporal_pre_contact -0.153, temporal_contact_window -0.008, temporal_post_contact -0.220, missing_pose -0.085, missing_shuttle -0.242, missing_racket +0.000, court_unavailable -0.523

**RBF SVM, MULTIMODAL_SUMMARY/1** (val macro-F1 0.775)

| feature group (permuted) | macro-F1 drop | largest per-class recall drops |
|---|---|---|
| pose | 0.270 ± 0.019 | Low Serve 0.60, Smash 0.35, Drive 0.33 |
| interaction | 0.111 ± 0.020 | Lift 0.28, Clear 0.17, Net Shot 0.11 |
| player | 0.050 ± 0.006 | Low Serve 0.29, Drive 0.11, Smash 0.06 |
| shuttle | 0.049 ± 0.016 | Clear 0.12, Lift 0.09, Drive 0.07 |
| opponent | 0.021 ± 0.006 | Drive 0.04, Clear 0.04, Smash 0.02 |
| joints | 0.012 ± 0.014 | Smash 0.07, Drop 0.03, Low Serve 0.03 |
| context | -0.000 ± 0.001 | Smash 0.00, Drop 0.00, Clear 0.00 |

Temporal / modality ablation Δ macro-F1: temporal_pre_contact -0.592, temporal_contact_window -0.511, temporal_post_contact -0.571, missing_pose -0.698, missing_shuttle -0.192, missing_racket -0.025, court_unavailable -0.636

**RBF SVM, RAW_ENGINEERED/1** (val macro-F1 0.756)

| feature group (permuted) | macro-F1 drop | largest per-class recall drops |
|---|---|---|
| pose | 0.267 ± 0.027 | Low Serve 0.45, Smash 0.37, Drive 0.32 |
| interaction | 0.105 ± 0.006 | Lift 0.21, Clear 0.21, Net Shot 0.10 |
| shuttle | 0.059 ± 0.007 | Lift 0.18, Clear 0.12, Net Shot 0.06 |
| player | 0.056 ± 0.004 | Low Serve 0.23, Drive 0.07, Clear 0.07 |
| joints | 0.037 ± 0.011 | Drive 0.07, Clear 0.07, Smash 0.06 |
| opponent | 0.010 ± 0.007 | Drive 0.02, Net Shot 0.02, Drop 0.01 |
| context | 0.000 ± 0.000 | Smash 0.00, Drop 0.00, Clear 0.00 |

Temporal / modality ablation Δ macro-F1: temporal_pre_contact -0.106, temporal_contact_window -0.025, temporal_post_contact -0.235, missing_pose -0.532, missing_shuttle -0.181, missing_racket +0.000, court_unavailable -0.276

**RBF SVM, TEMPORAL_STATISTICS/1** (val macro-F1 0.766)

| feature group (permuted) | macro-F1 drop | largest per-class recall drops |
|---|---|---|
| pose | 0.300 ± 0.014 | Low Serve 0.68, Smash 0.36, Drive 0.35 |
| interaction | 0.116 ± 0.011 | Lift 0.30, Clear 0.17, Net Shot 0.13 |
| shuttle | 0.082 ± 0.012 | Drop 0.17, Clear 0.14, Drive 0.13 |
| player | 0.077 ± 0.009 | Low Serve 0.38, Drive 0.10, Drop 0.08 |
| joints | 0.039 ± 0.015 | Clear 0.07, Drive 0.07, Low Serve 0.06 |
| opponent | 0.022 ± 0.010 | Drive 0.07, Clear 0.03, Lift 0.02 |
| context | 0.001 ± 0.001 | Drive 0.01, Smash 0.00, Drop 0.00 |

Temporal / modality ablation Δ macro-F1: temporal_pre_contact -0.581, temporal_contact_window -0.492, temporal_post_contact -0.562, missing_pose -0.688, missing_shuttle -0.188, missing_racket +0.000, court_unavailable -0.665

**XGBoost, MULTIMODAL_SUMMARY/1** (val macro-F1 0.768)

| feature group (permuted) | macro-F1 drop | largest per-class recall drops |
|---|---|---|
| player | 0.133 ± 0.004 | Low Serve 0.82, Drive 0.13, Smash 0.04 |
| interaction | 0.113 ± 0.023 | Lift 0.57, Clear 0.10, Net Shot 0.06 |
| opponent | 0.073 ± 0.008 | Drop 0.20, Clear 0.15, Drive 0.09 |
| pose | 0.067 ± 0.011 | Smash 0.21, Drive 0.17, Clear 0.06 |
| shuttle | 0.054 ± 0.007 | Lift 0.14, Drop 0.10, Clear 0.10 |
| joints | 0.013 ± 0.007 | Smash 0.09, Low Serve 0.01, Lift 0.01 |
| context | 0.000 ± 0.000 | Smash 0.00, Drop 0.00, Clear 0.00 |

Top impurity/gain features: `pose.right_ankle.y_rel:range` 0.0285, `joint.left_shoulder.court_y:std` 0.0228, `pose.right_eye.visibility:last` 0.0150, `pose.left_ear.y_rel:range` 0.0146, `pose.left_knee.x_rel:pre_mean` 0.0141, `interaction.shuttle_minus_player_y:mean` 0.0136, `shuttle.vy:range` 0.0124, `joint.left_wrist.speed:min` 0.0105, `player.accel:min` 0.0095, `interaction.shuttle_to_player_feet:mean` 0.0095

Temporal / modality ablation Δ macro-F1: temporal_pre_contact -0.073, temporal_contact_window -0.009, temporal_post_contact -0.196, missing_pose -0.088, missing_shuttle -0.240, missing_racket -0.004, court_unavailable -0.676

**XGBoost, RAW_ENGINEERED/1** (val macro-F1 0.778)

| feature group (permuted) | macro-F1 drop | largest per-class recall drops |
|---|---|---|
| player | 0.187 ± 0.017 | Low Serve 0.90, Drive 0.24, Net Shot 0.05 |
| shuttle | 0.126 ± 0.007 | Lift 0.35, Clear 0.17, Drop 0.12 |
| opponent | 0.118 ± 0.008 | Drop 0.34, Clear 0.17, Net Shot 0.11 |
| interaction | 0.075 ± 0.020 | Clear 0.24, Lift 0.07, Drop 0.06 |
| pose | 0.073 ± 0.013 | Drive 0.25, Smash 0.13, Clear 0.04 |
| joints | 0.033 ± 0.005 | Drive 0.12, Smash 0.05, Drop 0.04 |
| context | 0.000 ± 0.000 | Smash 0.00, Drop 0.00, Clear 0.00 |

Top impurity/gain features: `t+10:interaction.shuttle_minus_player_y` 0.0248, `t+03:player.court_y` 0.0166, `t+02:joint.left_elbow.court_y` 0.0141, `t-07:pose.left_ankle.x_rel` 0.0106, `t-02:interaction.shuttle_to_nearest_wrist` 0.0101, `t-01:pose.left_shoulder.y_rel` 0.0097, `t+13:pose.left_elbow.x_rel` 0.0095, `t-02:shuttle.speed` 0.0094, `t-01:pose.left_elbow.y_rel` 0.0084, `t+04:opponent.distance_to_player` 0.0083

Temporal / modality ablation Δ macro-F1: temporal_pre_contact -0.226, temporal_contact_window -0.037, temporal_post_contact -0.290, missing_pose -0.147, missing_shuttle -0.215, missing_racket +0.000, court_unavailable -0.591

**XGBoost, TEMPORAL_STATISTICS/1** (val macro-F1 0.779)

| feature group (permuted) | macro-F1 drop | largest per-class recall drops |
|---|---|---|
| player | 0.131 ± 0.020 | Low Serve 0.79, Drive 0.15, Smash 0.06 |
| interaction | 0.115 ± 0.004 | Lift 0.45, Clear 0.15, Drop 0.09 |
| opponent | 0.095 ± 0.014 | Drop 0.32, Drive 0.19, Clear 0.10 |
| pose | 0.090 ± 0.004 | Smash 0.22, Drive 0.21, Clear 0.10 |
| shuttle | 0.080 ± 0.012 | Clear 0.19, Drop 0.16, Lift 0.13 |
| joints | 0.035 ± 0.002 | Smash 0.12, Drive 0.10, Low Serve 0.03 |
| context | 0.000 ± 0.000 | Smash 0.00, Drop 0.00, Clear 0.00 |

Top impurity/gain features: `joint.left_shoulder.court_y:std` 0.0244, `pose.right_ankle.y_rel:range` 0.0233, `interaction.player_signed_net_distance:max` 0.0231, `player.vx:post_mean` 0.0205, `interaction.shuttle_to_player_feet:mean` 0.0183, `pose.left_knee.x_rel:pre_mean` 0.0171, `joint.left_wrist.speed:min` 0.0166, `shuttle.vy:range` 0.0158, `pose.left_ear.y_rel:range` 0.0154, `interaction.shuttle_minus_player_y:mean` 0.0151

Temporal / modality ablation Δ macro-F1: temporal_pre_contact -0.082, temporal_contact_window -0.038, temporal_post_contact -0.200, missing_pose -0.107, missing_shuttle -0.276, missing_racket +0.000, court_unavailable -0.682

## k-NN cost

Brute-force k-NN stores every training row: O(N_train x D) = 2311 x 3366 distance terms per query. Query cost and memory grow linearly with the corpus; it is a diagnostic baseline.

