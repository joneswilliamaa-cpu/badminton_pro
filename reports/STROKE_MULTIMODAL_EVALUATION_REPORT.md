# Stroke multimodal evaluation report

Generated 2026-10-02 23:47 UTC by `scripts/evaluate_stroke_multimodal.py report` from `outputs/stroke_multimodal/` and `outputs/stroke_training/`. Written for engineers and reviewers assessing the selected EXPERIMENTAL candidate.

> **EXPERIMENTAL.** Every model here was trained on the EXPERIMENTAL grouped split of the Phase 5E corpus, which has NOT passed the production dataset gates. None is a production model.

Candidate: **arm G (full multimodal)**, seed 3456 (the median-validation seed of three), experiment `experimental_armG_s3456_a7f1e52037`. Parameters 255,018.

## Dataset and split

Corpus `outputs/stroke_multimodal/corpus_phase5e.npz` (sha256 `77c18e0540093c09`), built by the multimodal adapter from `outputs/phase5e/unified_features.npz` (sha256 `2ca3e73d6383b214`). Split: **EXPERIMENTAL** (`is_production_split: false`); BFMD videos keep their existing partition, other videos are hashed by video id. Video leakage 0, match leakage 0.

| class | train | val | test | unseen_video_test |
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
| **total** | 2311 | 541 | 94 | 240 |

Videos per partition: train 33, val 5, test 3, unseen_video_test 1. Players shared between partitions (reported, not removed): train|val: 5, train|test: 4, train|unseen_video_test: 2, val|test: 2, val|unseen_video_test: 1, test|unseen_video_test: 0. Shared between train and unseen_video_test: feng li shi, qi shi yu.

Duration-twin check (possible same broadcast under two video ids, |duration difference| <= 1.5 s): 2 pair(s) among 42 videos; 1 in different partitions. BFMD YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Lee-Chia-Hao-TPE-F (train) / ShuttleSet NG_Ka_Long_Angus_Jonatan_CHRISTIE_Malaysia_Masters_2020_QuarterFinals (train), Δ 0.92 s: no player name in common - a coincidental duration match; ShuttleSet Carolina_Marin_Pornpawee_Chochuwong_HSBC_BWF_WORLD_TOUR_FINALS_2020_SemiFinals (train) / ShuttleSet Viktor_AXELSEN_NG_Ka_Long_Angus_Malaysia_Masters_2020_SemiFinals (test), Δ 1.00 s: no player name in common - a coincidental duration match

**Severe imbalance and source confounding, stated plainly:**

- **High Serve has 3 training windows and 0 validation, test or unseen windows.** No High Serve result below is a measurement; the class is NOT EVALUATED.
- **Flick Serve has 25 training windows, 0 validation, 0 test and 3 unseen.**
- Every class has exactly one source: the six rally strokes and Flick Serve are BFMD only, Low Serve is ShuttleSet only, High Serve is FineBadminton x ShuttleSet only. A Low Serve score therefore cannot separate stroke from source (the Phase 5D/5E confound: AUC 0.80 for source from features). The `BFMD only` columns evaluate the BFMD windows alone - a single-source population - and are the unconfounded comparison for the rally strokes.

## val (541 windows, 5 videos)

accuracy 0.832 · macro-F1 (present classes) 0.769 · macro-F1 (all 9, absent = 0) 0.598 · weighted F1 0.828 · balanced accuracy 0.752 · top-2 0.922 · top-3 0.969. Absent classes: High Serve, Flick Serve. BFMD-only: n 515, macro-F1 0.751, balanced accuracy 0.730.

| class | support | precision | recall | F1 | note |
|---|---|---|---|---|---|
| Smash | 83 | 0.710 | 0.916 | 0.800 |  |
| Drop | 32 | 0.593 | 0.500 | 0.542 |  |
| Clear | 24 | 0.882 | 0.625 | 0.732 |  |
| Drive | 55 | 0.778 | 0.509 | 0.615 |  |
| Lift | 120 | 0.903 | 0.933 | 0.918 |  |
| Net Shot | 201 | 0.891 | 0.896 | 0.893 |  |
| High Serve | 0 | - | - | - | NOT EVALUATED (0 windows) |
| Flick Serve | 0 | - | - | - | NOT EVALUATED (0 windows) |
| Low Serve | 26 | 0.885 | 0.885 | 0.885 | source-confounded (ShuttleSet only) |

Confusion matrix (rows true, columns predicted):

| true \ pred | Sma | Dro | Cle | Dri | Lif | Net | HiS | FlS | LoS |
|---|---|---|---|---|---|---|---|---|---|
| Smash | 76 | 6 | 0 | 1 | 0 | 0 | 0 | 0 | 0 |
| Drop | 13 | 16 | 0 | 1 | 0 | 2 | 0 | 0 | 0 |
| Clear | 1 | 3 | 15 | 0 | 3 | 1 | 0 | 1 | 0 |
| Drive | 9 | 2 | 1 | 28 | 2 | 13 | 0 | 0 | 0 |
| Lift | 2 | 0 | 1 | 1 | 112 | 3 | 0 | 1 | 0 |
| Net Shot | 6 | 0 | 0 | 5 | 7 | 180 | 0 | 0 | 3 |
| High Serve | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Flick Serve | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Low Serve | 0 | 0 | 0 | 0 | 0 | 3 | 0 | 0 | 23 |

## test (94 windows, 3 videos)

accuracy 0.787 · macro-F1 (present classes) 0.597 · macro-F1 (all 9, absent = 0) 0.464 · weighted F1 0.783 · balanced accuracy 0.601 · top-2 0.883 · top-3 0.947. Absent classes: High Serve, Flick Serve. BFMD-only: n 68, macro-F1 0.530, balanced accuracy 0.535.

| class | support | precision | recall | F1 | note |
|---|---|---|---|---|---|
| Smash | 19 | 0.708 | 0.895 | 0.791 |  |
| Drop | 4 | 0.250 | 0.250 | 0.250 | 4 windows - not a stable estimate |
| Clear | 4 | 0.333 | 0.500 | 0.400 | 4 windows - not a stable estimate |
| Drive | 7 | 0.667 | 0.571 | 0.615 | 7 windows - not a stable estimate |
| Lift | 5 | 0.500 | 0.200 | 0.286 | 5 windows - not a stable estimate |
| Net Shot | 29 | 0.885 | 0.793 | 0.836 |  |
| High Serve | 0 | - | - | - | NOT EVALUATED (0 windows) |
| Flick Serve | 0 | - | - | - | NOT EVALUATED (0 windows) |
| Low Serve | 26 | 1.000 | 1.000 | 1.000 | source-confounded (ShuttleSet only) |

Confusion matrix (rows true, columns predicted):

| true \ pred | Sma | Dro | Cle | Dri | Lif | Net | HiS | FlS | LoS |
|---|---|---|---|---|---|---|---|---|---|
| Smash | 17 | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Drop | 3 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Clear | 2 | 0 | 2 | 0 | 0 | 0 | 0 | 0 | 0 |
| Drive | 0 | 0 | 1 | 4 | 0 | 2 | 0 | 0 | 0 |
| Lift | 0 | 0 | 3 | 0 | 1 | 1 | 0 | 0 | 0 |
| Net Shot | 2 | 1 | 0 | 2 | 1 | 23 | 0 | 0 | 0 |
| High Serve | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Flick Serve | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Low Serve | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 26 |

## unseen_video_test (240 windows, 1 videos)

accuracy 0.871 · macro-F1 (present classes) 0.744 · macro-F1 (all 9, absent = 0) 0.579 · weighted F1 0.864 · balanced accuracy 0.781 · top-2 0.942 · top-3 0.983. Absent classes: High Serve, Low Serve. BFMD-only: n 240, macro-F1 0.744, balanced accuracy 0.781.

| class | support | precision | recall | F1 | note |
|---|---|---|---|---|---|
| Smash | 16 | 0.467 | 0.875 | 0.609 |  |
| Drop | 15 | 0.800 | 0.267 | 0.400 |  |
| Clear | 18 | 0.889 | 0.889 | 0.889 |  |
| Drive | 22 | 0.917 | 0.500 | 0.647 |  |
| Lift | 72 | 0.920 | 0.958 | 0.939 |  |
| Net Shot | 94 | 0.968 | 0.979 | 0.974 |  |
| High Serve | 0 | - | - | - | NOT EVALUATED (0 windows) |
| Flick Serve | 3 | 0.600 | 1.000 | 0.750 | 3 windows - not a stable estimate |
| Low Serve | 0 | - | - | - | NOT EVALUATED (0 windows) |

Confusion matrix (rows true, columns predicted):

| true \ pred | Sma | Dro | Cle | Dri | Lif | Net | HiS | FlS | LoS |
|---|---|---|---|---|---|---|---|---|---|
| Smash | 14 | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| Drop | 11 | 4 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Clear | 2 | 0 | 16 | 0 | 0 | 0 | 0 | 0 | 0 |
| Drive | 3 | 0 | 1 | 11 | 4 | 3 | 0 | 0 | 0 |
| Lift | 0 | 0 | 0 | 1 | 69 | 0 | 0 | 2 | 0 |
| Net Shot | 0 | 0 | 0 | 0 | 2 | 92 | 0 | 0 | 0 |
| High Serve | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Flick Serve | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3 | 0 |
| Low Serve | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

## Calibration

Temperature fitted on VALIDATION: T = 1.091. Adoption decided on validation only (fit on one video-hash half, judge on the other, both ways): **NOT ADOPTED** - does not improve held-out validation calibration on every fold. Applied temperature: 1.000.

| partition | ECE (T=1) | Brier (T=1) | ECE (applied T) | Brier (applied T) | mean confidence |
|---|---|---|---|---|---|
| val | 0.033 | 0.250 | 0.033 | 0.250 | 0.849 |
| test | 0.107 | 0.321 | 0.107 | 0.321 | 0.822 |
| unseen_video_test | 0.067 | 0.148 | 0.067 | 0.148 | 0.876 |

![reliability val](../outputs/stroke_multimodal/evaluation/figures/reliability_val.png)
![reliability test](../outputs/stroke_multimodal/evaluation/figures/reliability_test.png)
![reliability unseen](../outputs/stroke_multimodal/evaluation/figures/reliability_unseen.png)

Class-wise ECE (unseen): Smash 0.036, Drop 0.038, Clear 0.033, Drive 0.037, Lift 0.028, Net Shot 0.031, High Serve 0.002, Flick Serve 0.011, Low Serve 0.001

## Stress conditions (population: test + unseen, thresholds from TRAIN quantiles)

Difficult shuttle visibility = shuttle measured in fewer than 0.74 of frames; difficult pose visibility = mean keypoint visibility below 0.837; partial occlusion = more than 0.00 of joint-frames masked; racket missing = no racket box in any frame. Camera movement: NOT_MEASURABLE: the windows carry no camera-motion signal (windows spanning a camera cut are already removed by QC). Camera position: no camera-position label exists; grouping by source dataset is a proxy that conflates camera with source.

| condition | n | macro-F1 | balanced acc | accuracy | note |
|---|---|---|---|---|---|
| normal | 197 | 0.827 | 0.829 | 0.888 |  |
| difficult shuttle visibility | 85 | 0.643 | 0.695 | 0.812 |  |
| difficult pose visibility | 70 | 0.645 | 0.670 | 0.771 |  |
| racket missing | 0 | NOT TESTED (0 windows) |  |  |  |
| partial occlusion | 12 | 0.382 | 0.400 | 0.750 | 12 windows - not a stable estimate |
| unseen videos | 240 | 0.744 | 0.781 | 0.871 |  |
| camera movement | - | NOT MEASURABLE |  |  |  |
| source BFMD (camera-position proxy) | 308 | 0.725 | 0.761 | 0.834 |  |
| source ShuttleSet (camera-position proxy) | 26 | 1.000 | 1.000 | 1.000 | one class only - not a robustness result |

By match: 4 matches; among those with ≥ 10 windows (4) macro-F1 ranges 0.530 - 1.000. By player (hitter): 4 players; among those with ≥ 10 windows (4) macro-F1 ranges 0.387 - 0.811. Full tables in the run's experiment.json.

## Efficiency (RTX 3060 12 GB)

Classifier only (`multimodal`, 255,018 parameters, checkpoint 1.04 MB). Median of 50 iterations. GPU: NVIDIA GeForce RTX 3060, 90 %, 3334 MiB, 12288 MiB. **CONTENDED** - other compute workloads were running: 5948, C:\Users\Welcome\AppData\Roaming\uv\python\cpython-3.13.14-windows-x86_64-none\python.exe, [N/A].

| precision | batch | model ms | ms / window | windows / s | peak VRAM MB | stage ms |
|---|---|---|---|---|---|---|
| fp32 | 1 | 10.864 | 10.864 | 92.0 | 9.16 | engineered 1.81, pose 4.30, trajectory 1.86, context 1.86, fusion_and_head 2.55 |
| fp32 | 8 | 8.304 | 1.038 | 963.4 | 7.64 | engineered 1.83, pose 2.91, trajectory 1.88, context 1.87, fusion_and_head 1.58 |
| fp32 | 64 | 16.938 | 0.2647 | 3778.4 | 60.55 | engineered 1.34, pose 8.02, trajectory 1.34, context 1.32, fusion_and_head 5.16 |
| fp32 | 256 | 51.807 | 0.2024 | 4941.4 | 242.67 | engineered 1.72, pose 28.86, trajectory 1.57, context 0.96, fusion_and_head 19.37 |
| AMP | 1 | 14.585 | 14.585 | 68.6 | 0.03 | engineered 1.83, pose 5.97, trajectory 1.30, context 1.43, fusion_and_head 4.33 |
| AMP | 8 | 15.533 | 1.9416 | 515.0 | 5.61 | engineered 2.46, pose 5.25, trajectory 2.48, context 2.48, fusion_and_head 4.45 |
| AMP | 64 | 15.159 | 0.2369 | 4221.9 | 43.64 | engineered 1.89, pose 7.16, trajectory 1.93, context 1.89, fusion_and_head 4.05 |
| AMP | 256 | 35.106 | 0.1371 | 7292.2 | 173.17 | engineered 1.61, pose 22.14, trajectory 1.45, context 1.45, fusion_and_head 9.98 |

`model ms` is a plain forward pass. Stage timings come from a separate pass that synchronises the GPU between stages, so they sum to more than the total.

End-to-end, 5 real unseen-partition events (video -> unified perception -> features -> adapter -> classifier). The 5B/5F reference span contact +-55 (111 frames) is perceived from fresh state; the classifier window itself is 31 frames. Median seconds per event: perception 114.98, features 0.065, adapter 0.0019, classifier 0.0339; total 115.07 for a 3.7 s span (realtime factor 0.0322). One-off load: perception models 10.0 s, classifier 0.6 s. **CONTENDED**: GPU state at start NVIDIA GeForce RTX 3060, 100 %, 6969 MiB, 12288 MiB; other compute workloads: 5948, C:\Users\Welcome\AppData\Roaming\uv\python\cpython-3.13.14-windows-x86_64-none\python.exe, [N/A]; 13700, C:\Users\Welcome\AppData\Roaming\uv\python\cpython-3.13.14-windows-x86_64-none\python.exe, [N/A]; 25900, C:\Users\Welcome\AppData\Local\Programs\Ollama\lib\ollama\llama-server.exe, [N/A]. The perception time is therefore an upper bound, not the uncontended figure.

The classifier is 0.03% of end-to-end time; perception dominates.

## Export

| form | status | max abs logit diff | note |
|---|---|---|---|
| pytorch | OK | - |  |
| torchscript | OK | 0.0e+00 |  |
| onnx | NOT_AVAILABLE | - | the onnx package is not installed in this environment (.venv313); torch.onnx.export needs it |

Verified on 88 windows including masked-modality copies (pose 8, trajectory 8, context 8); tolerance 1e-04. Exported to `outputs/stroke_multimodal/export/experimental_armG_s3456_a7f1e52037` (EXPERIMENTAL - not `models/stroke_classifier/`).

