# Stroke model baseline report

Generated 2026-10-02 23:47 UTC by `scripts/evaluate_stroke_multimodal.py report` from `outputs/stroke_multimodal/` and `outputs/stroke_training/`. Written for engineers choosing between architectures.

> **EXPERIMENTAL.** Every model here was trained on the EXPERIMENTAL grouped split of the Phase 5E corpus, which has NOT passed the production dataset gates. None is a production model.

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

## Protocol (identical for every model)

- Same EXPERIMENTAL split, same seeds (1234, 2345, 3456), same TRAIN-fitted robust normalisation (median / IQR then asinh, measured entries only - the legacy MLP/GRU/TCN keep their architecture and their own normaliser pinned to identity), same class mapping, same class weighting (`sqrt_inverse` from TRAIN counts), same loss, optimiser and early stopping on validation macro-F1.
- Macro-F1 is over the classes PRESENT in that partition (absent classes listed). Selection uses VALIDATION only; test and unseen are read once per run.

## Results (mean ± sd over 3 seeds)

| model | params | val macro-F1 | test macro-F1 | unseen macro-F1 | test BFMD-only | unseen BFMD-only | unseen bal. acc | unseen top-2 | train s |
|---|---|---|---|---|---|---|---|---|---|
| A. MLP | 859,657 | 0.748 ± 0.007 | 0.631 ± 0.026 | 0.896 ± 0.004 | 0.571 ± 0.028 | 0.896 ± 0.004 | 0.890 ± 0.008 | 0.974 ± 0.005 | 7 |
| B. GRU | 510,858 | 0.748 ± 0.001 | 0.552 ± 0.033 | 0.852 ± 0.020 | 0.480 ± 0.036 | 0.852 ± 0.020 | 0.852 ± 0.017 | 0.960 ± 0.002 | 17 |
| C. TCN | 302,730 | 0.758 ± 0.005 | 0.561 ± 0.028 | 0.826 ± 0.037 | 0.492 ± 0.037 | 0.826 ± 0.037 | 0.821 ± 0.038 | 0.961 ± 0.006 | 28 |
| D. Temporal Transformer | 115,978 | 0.738 ± 0.008 | 0.567 ± 0.039 | 0.794 ± 0.041 | 0.495 ± 0.046 | 0.794 ± 0.041 | 0.795 ± 0.030 | 0.964 ± 0.009 | 16 |
| E. Multimodal ST-GCN + Temporal Fusion Transformer (= arm G) | 255,018 | 0.770 ± 0.002 | 0.570 ± 0.035 | 0.797 ± 0.059 | 0.499 ± 0.041 | 0.797 ± 0.059 | 0.805 ± 0.028 | 0.954 ± 0.011 | 69 |

## Selection

Highest mean validation macro-F1 over every trained configuration: **arm G (full multimodal)**, 0.770; runner-up arm H (full multimodal + hierarchical auxiliary head), 0.764. Same-seed validation differences (selected - runner-up): +0.005, +0.007, +0.007.

**The selected configuration is NOT distinguishable from the runner-up** (the same-seed differences do not agree in sign or are below 0.01). It is the EXPERIMENTAL candidate by rule, not a demonstrated winner, and no 'best model' claim is made.

Ranking by mean validation macro-F1:

| rank | configuration | label | val macro-F1 |
|---|---|---|---|
| 1 | arm G | full multimodal | 0.770 |
| 2 | arm H | full multimodal + hierarchical auxiliary head | 0.764 |
| 3 | baseline C | TCN | 0.758 |
| 4 | baseline B | GRU | 0.748 |
| 5 | baseline A | MLP | 0.748 |
| 6 | arm D | pose + engineered | 0.746 |
| 7 | arm F | pose + shuttle/racket | 0.744 |
| 8 | arm A | engineered only | 0.742 |
| 9 | baseline D | Temporal Transformer | 0.738 |
| 10 | arm E | shuttle/racket + engineered | 0.735 |
| 11 | arm C | shuttle/racket only | 0.714 |
| 12 | arm B | pose only | 0.588 |

## Held-out check (reported, never used for selection)

| partition | highest mean macro-F1 | its mean | selected's mean | same-seed verdict (leader vs selected) |
|---|---|---|---|---|
| test | arm F (pose + shuttle/racket) | 0.636 | 0.570 | HELPS |
| unseen | baseline A (MLP) | 0.896 | 0.797 | HELPS |
| test BFMD-only | arm F (pose + shuttle/racket) | 0.579 | 0.499 | HELPS |
| unseen BFMD-only | baseline A (MLP) | 0.896 | 0.797 | HELPS |

**The validation-selected configuration is not the strongest on held-out data**: on test arm F (pose + shuttle/racket) leads, 0.636 vs 0.570 (HELPS); on unseen baseline A (MLP) leads, 0.896 vs 0.797 (HELPS); on test BFMD-only arm F (pose + shuttle/racket) leads, 0.579 vs 0.499 (HELPS); on unseen BFMD-only baseline A (MLP) leads, 0.896 vs 0.797 (HELPS). Selecting on test/unseen would be test-set selection, so the rule stands; but the multimodal model's extra validation macro-F1 is not evidence that it generalises better than the simpler baselines. Equally, the held-out partitions are too narrow to show the opposite: test is 94 windows from 3 videos and unseen is 240 windows from 1 video(s).

