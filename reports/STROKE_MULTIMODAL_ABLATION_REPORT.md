# Stroke multimodal ablation report

Generated 2026-10-02 23:47 UTC by `scripts/evaluate_stroke_multimodal.py report` from `outputs/stroke_multimodal/` and `outputs/stroke_training/`. Written for engineers deciding which modalities to keep.

> **EXPERIMENTAL.** Every model here was trained on the EXPERIMENTAL grouped split of the Phase 5E corpus, which has NOT passed the production dataset gates. None is a production model.

## Arms (mean ± sd over 3 seeds)

Each arm is the multimodal architecture with only the listed encoders; same split, normalisation, seeds and training protocol. Single-modality arms have modality dropout off (dropping their only modality would train on empty input). `context` (player/opponent court geometry) is part of the full model only; the brief's arm list does not ablate it separately.

| arm | params | val | val BFMD-only | test | test BFMD-only | unseen | unseen BFMD-only |
|---|---|---|---|---|---|---|---|
| A. engineered only | 141,386 | 0.742 ± 0.013 | 0.717 ± 0.014 | 0.595 ± 0.035 | 0.534 ± 0.044 | 0.816 ± 0.020 | 0.816 ± 0.020 |
| B. pose only | 162,794 | 0.588 ± 0.028 | 0.557 ± 0.015 | 0.493 ± 0.057 | 0.421 ± 0.055 | 0.572 ± 0.006 | 0.572 ± 0.006 |
| C. shuttle/racket only | 130,890 | 0.714 ± 0.016 | 0.686 ± 0.013 | 0.573 ± 0.017 | 0.521 ± 0.015 | 0.737 ± 0.034 | 0.737 ± 0.034 |
| D. pose + engineered | 201,130 | 0.746 ± 0.014 | 0.724 ± 0.018 | 0.538 ± 0.063 | 0.478 ± 0.088 | 0.821 ± 0.053 | 0.821 ± 0.053 |
| E. shuttle/racket + engineered | 169,226 | 0.735 ± 0.005 | 0.726 ± 0.013 | 0.512 ± 0.043 | 0.432 ± 0.051 | 0.774 ± 0.011 | 0.774 ± 0.011 |
| F. pose + shuttle/racket | 190,634 | 0.744 ± 0.011 | 0.723 ± 0.018 | 0.636 ± 0.018 | 0.579 ± 0.017 | 0.825 ± 0.052 | 0.825 ± 0.052 |
| G. full multimodal | 255,018 | 0.770 ± 0.002 | 0.753 ± 0.003 | 0.570 ± 0.035 | 0.499 ± 0.041 | 0.797 ± 0.059 | 0.797 ± 0.059 |
| H. full multimodal + hierarchical auxiliary head | 255,148 | 0.764 ± 0.002 | 0.747 ± 0.013 | 0.541 ± 0.033 | 0.465 ± 0.038 | 0.804 ± 0.010 | 0.804 ± 0.010 |

## Does each modality contribute?

Rule (fixed before reading the comparisons): a change **HELPS / HURTS** only if the same-seed difference has the same sign on every seed AND its mean is at least 0.01 macro-F1; otherwise **NO MEASURABLE EFFECT**. Validation decides; test/unseen are shown for consistency.

| change | arms | Δ val | val verdict | Δ val BFMD | BFMD verdict | Δ test | Δ unseen | unseen verdict |
|---|---|---|---|---|---|---|---|---|
| pose added to engineered | arm A -> arm D | +0.005 | NO MEASURABLE EFFECT | +0.008 | NO MEASURABLE EFFECT | -0.056 | +0.005 | NO MEASURABLE EFFECT |
| shuttle/racket added to engineered | arm A -> arm E | -0.006 | NO MEASURABLE EFFECT | +0.009 | NO MEASURABLE EFFECT | -0.083 | -0.042 | HURTS |
| engineered added to pose | arm B -> arm D | +0.159 | HELPS | +0.167 | HELPS | +0.046 | +0.248 | HELPS |
| engineered added to shuttle/racket | arm C -> arm E | +0.021 | NO MEASURABLE EFFECT | +0.040 | HELPS | -0.061 | +0.037 | NO MEASURABLE EFFECT |
| shuttle/racket added to pose | arm B -> arm F | +0.157 | HELPS | +0.165 | HELPS | +0.143 | +0.252 | HELPS |
| full model vs engineered only | arm A -> arm G | +0.029 | HELPS | +0.037 | HELPS | -0.024 | -0.018 | NO MEASURABLE EFFECT |
| full model vs pose + engineered | arm D -> arm G | +0.024 | HELPS | +0.029 | HELPS | +0.032 | -0.023 | NO MEASURABLE EFFECT |
| full model vs shuttle/racket + engineered | arm E -> arm G | +0.035 | HELPS | +0.028 | HELPS | +0.058 | +0.023 | NO MEASURABLE EFFECT |
| hierarchical auxiliary head | arm G -> arm H | -0.006 | NO MEASURABLE EFFECT | -0.006 | NO MEASURABLE EFFECT | -0.029 | +0.007 | NO MEASURABLE EFFECT |
| full multimodal vs TCN baseline | baseline C -> arm G | +0.012 | HELPS | +0.011 | HELPS | +0.010 | -0.029 | NO MEASURABLE EFFECT |

The unseen partition is entirely BFMD, so its BFMD-only figures equal its overall figures.

## Reading

- HELPS on validation: engineered added to pose; shuttle/racket added to pose; full model vs engineered only; full model vs pose + engineered; full model vs shuttle/racket + engineered; full multimodal vs TCN baseline.
- HURTS on validation: none.
- No measurable effect: pose added to engineered; shuttle/racket added to engineered; engineered added to shuttle/racket; hierarchical auxiliary head.
- **Validation gains that do NOT carry to unseen videos** (same rule applied to the unseen partition): full model vs engineered only; full model vs pose + engineered; full model vs shuttle/racket + engineered; full multimodal vs TCN baseline.
- Per the brief, a modality whose addition shows no measurable effect is not kept for its own sake: the production architecture decision is deferred to the official run, re-made on the frozen production split with the same rule.
- These are EXPERIMENTAL measurements on one split with three seeds. The held-out partitions are narrow - test 94 windows from 3 videos, unseen 240 windows from 1 video(s) - so an unseen verdict is a statement about that footage, not about unseen videos in general.

