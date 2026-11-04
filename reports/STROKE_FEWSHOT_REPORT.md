# Stroke few-shot report

Generated 2026-10-03 08:02 UTC by `scripts/select_stroke_production_model.py` from `outputs/stroke_alternatives/experimental/`. Written for engineers deciding whether few-shot learning can help rare classes.

> **EXPERIMENTAL.** Every number here comes from the Phase 5E corpus and its EXPERIMENTAL grouped split, which have NOT passed the production dataset gates. No model below is production-ready.

**This study does not bypass the production gates and does not show that few-shot learning solves insufficient production coverage.** High Serve has 3 TRAIN windows and 0 held-out windows: no method can be evaluated on it.

Encoder: the prototype model ({"metric": "cosine", "supcon_weight": 0.0, "embedding_dim": 32}; benchmark search (val)). Support sets: N TRAIN windows per class, 5 seeded draws per N, without replacement (a class with fewer than N TRAIN windows contributes all it has). Queries: validation, test, unseen - never support.

Held-out windows per class: val: Smash 83, Drop 32, Clear 24, Drive 55, Lift 120, Net Shot 201, Low Serve 26; test: Smash 19, Drop 4, Clear 4, Drive 7, Lift 5, Net Shot 29, Low Serve 26; unseen: Smash 16, Drop 15, Clear 18, Drive 22, Lift 72, Net Shot 94, Flick Serve 3

## ALL_CLASS encoder (3 seeds)

Encoder trained on every TRAIN class; only the prototypes are rebuilt.

| N-shot | val macro-F1 | test macro-F1 | unseen macro-F1 | unseen mean confidence | Flick Serve recall (3 unseen windows) |
|---|---|---|---|---|---|
| 1 | 0.633 ± 0.008 (draw sd 0.066) | 0.488 ± 0.031 (draw sd 0.051) | 0.717 ± 0.051 (draw sd 0.086) | 0.831 | 0.956 ± 0.038 |
| 3 | 0.695 ± 0.023 (draw sd 0.021) | 0.524 ± 0.049 (draw sd 0.029) | 0.796 ± 0.022 (draw sd 0.023) | 0.855 | 1.000 ± 0.000 |
| 5 | 0.706 ± 0.025 (draw sd 0.018) | 0.523 ± 0.036 (draw sd 0.035) | 0.802 ± 0.037 (draw sd 0.023) | 0.863 | 1.000 ± 0.000 |
| 10 | 0.712 ± 0.028 (draw sd 0.010) | 0.518 ± 0.050 (draw sd 0.026) | 0.819 ± 0.041 (draw sd 0.021) | 0.871 | 1.000 ± 0.000 |
| 20 | 0.712 ± 0.026 (draw sd 0.007) | 0.525 ± 0.044 (draw sd 0.018) | 0.822 ± 0.037 (draw sd 0.013) | 0.876 | 1.000 ± 0.000 |
| all TRAIN windows (reference) | 0.722 ± 0.034 | 0.536 ± 0.050 | 0.831 ± 0.037 | - | 1.000 ± 0.000 |

## NOVEL_CLASS encoder (3 seeds)

High Serve and Flick Serve were EXCLUDED from encoder training; their prototypes come only from the N-shot support.

| N-shot | val macro-F1 | test macro-F1 | unseen macro-F1 | unseen mean confidence | Flick Serve recall (3 unseen windows) |
|---|---|---|---|---|---|
| 1 | 0.633 ± 0.018 (draw sd 0.075) | 0.470 ± 0.040 (draw sd 0.057) | 0.683 ± 0.021 (draw sd 0.095) | 0.751 | 0.933 ± 0.115 |
| 3 | 0.709 ± 0.022 (draw sd 0.011) | 0.492 ± 0.048 (draw sd 0.038) | 0.777 ± 0.030 (draw sd 0.048) | 0.809 | 0.889 ± 0.102 |
| 5 | 0.716 ± 0.025 (draw sd 0.013) | 0.508 ± 0.028 (draw sd 0.029) | 0.815 ± 0.027 (draw sd 0.026) | 0.820 | 0.889 ± 0.192 |
| 10 | 0.718 ± 0.016 (draw sd 0.006) | 0.506 ± 0.029 (draw sd 0.019) | 0.818 ± 0.046 (draw sd 0.027) | 0.823 | 0.956 ± 0.077 |
| 20 | 0.721 ± 0.015 (draw sd 0.005) | 0.499 ± 0.031 (draw sd 0.024) | 0.829 ± 0.041 (draw sd 0.021) | 0.823 | 0.956 ± 0.077 |
| encoder's TRAIN prototypes - High/Flick Serve have NO prototype | 0.724 ± 0.009 | 0.523 ± 0.039 | 0.695 ± 0.032 | - | 0.000 ± 0.000 |

Reading: macro-F1 is mean ± sd over encoder seeds; 'draw sd' is the support-set sensitivity (sd over draws, averaged over seeds). Flick Serve recall rests on 3 windows from one video and is not a stable estimate.

