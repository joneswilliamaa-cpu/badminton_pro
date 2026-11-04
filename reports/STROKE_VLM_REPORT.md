# Stroke VLM report

Generated 2026-10-03 08:02 UTC by `scripts/select_stroke_production_model.py` from `outputs/stroke_alternatives/experimental/`. Written for engineers and reviewers; an isolated EXPERIMENTAL track.

> **EXPERIMENTAL.** Every number here comes from the Phase 5E corpus and its EXPERIMENTAL grouped split, which have NOT passed the production dataset gates. No model below is production-ready.

**Isolated from production.** The VLM module (`src/stroke_alternatives/vlm.py`) is never imported by the inference path (a test enforces it). It may assist research, annotation and difficult-example review; it is not a classifier candidate. Production use would need its own gate (deterministic version, availability, privacy, latency, cost, reproducibility, calibration, exact-label compliance, offline fallback).

| field | value |
|---|---|
| model | qwen3-vl:8b (digest 901cae732162, 8.8B, Q4_K_M) |
| endpoint | http://localhost:11434 (local) - no external API was called |
| licence | Apache-2.0 (Ollama model card) |
| prompt versions | VLM_STRICT_ZERO_SHOT/1, VLM_STRICT_FEW_SHOT/1 |
| input representation | per track (below): a 3x2 grid of 6 frames at offsets -12, -6, -2, 0, +3, +9 |
| reasoning | thinking enabled (think=false is ignored by this model template); budget 2048 tokens; only the final answer is parsed |
| decoding | temperature 0, seed 1 |
| queries | stratified sample of test + unseen_video_test (Smash 2, Drop 2, Clear 2, Drive 2, Lift 2, Net Shot 2, Flick Serve 2, Low Serve 2) |
| few-shot support | one TRAIN window per class: Smash row 289, Drop row 1418, Clear row 426, Drive row 115, Lift row 224, Net Shot row 1137, High Serve row 3183, Flick Serve row 684, Low Serve row 3166 |
| cost | local inference: no per-call fee; GPU time only (latency recorded) |

## Zero-shot VLM - one 3x2 grid image of 6 broadcast frames at contact offsets [-12, -6, -2, 0, 3, 9] (30 fps), each tile 384x216 px, labelled with its offset, 38 queries, context server default

Parse status: VALID 28, REJECTED_UNKNOWN 10. Accuracy over all queries (a non-VALID answer counts as wrong) 0.184; accuracy among VALID answers 0.250; macro-F1 0.101. Latency median 49.0 s, p95 92.9 s per query (local GPU, shared). Answers that ran out of the 2048-token reasoning budget before stating a label: 10.

Predicted-label distribution: Smash 13, REJECTED_UNKNOWN 10, Clear 7, Drive 3, Drop 3, Net Shot 2

Per-class recall: Smash 1.00, Drop 0.00, Clear 0.20, Drive 0.00, Lift 0.00, Net Shot 0.20, Flick Serve 0.00, Low Serve 0.00

Every other model on these SAME 38 windows:

| model | macro-F1 | accuracy |
|---|---|---|
| k-NN [MULTIMODAL_SUMMARY/1] | 0.756 | 0.789 |
| k-NN [TEMPORAL_STATISTICS/1] | 0.799 | 0.816 |
| Linear SVM [MULTIMODAL_SUMMARY/1] | 0.828 | 0.842 |
| Linear SVM [TEMPORAL_STATISTICS/1] | 0.764 | 0.789 |
| Prototype [RAW_ENGINEERED/1] | 0.779 | 0.789 |
| Random Forest [MULTIMODAL_SUMMARY/1] | 0.873 | 0.868 |
| Random Forest [RAW_ENGINEERED/1] | 0.896 | 0.895 |
| RBF SVM [MULTIMODAL_SUMMARY/1] | 0.803 | 0.816 |
| RBF SVM [TEMPORAL_STATISTICS/1] | 0.780 | 0.789 |
| XGBoost [MULTIMODAL_SUMMARY/1] | 0.831 | 0.816 |
| XGBoost [RAW_ENGINEERED/1] | 0.761 | 0.763 |
| MLP [CANONICAL_MULTIMODAL/1] | 0.876 | 0.868 |
| GRU [CANONICAL_MULTIMODAL/1] | 0.830 | 0.842 |
| TCN [CANONICAL_MULTIMODAL/1] | 0.779 | 0.789 |
| Temporal Transformer [CANONICAL_MULTIMODAL/1] | 0.777 | 0.789 |
| Multimodal Transformer [CANONICAL_MULTIMODAL/1] | 0.759 | 0.789 |
| **Zero-shot VLM** | 0.101 | 0.184 |

## Few-shot VLM (9 separate example images) - one 3x2 grid image of 6 broadcast frames at contact offsets [-12, -6, -2, 0, 3, 9] (30 fps), each tile 384x216 px, labelled with its offset, 38 queries, context server default

**FAILED: every 10-image request returned HTTP 400 at the server's default context; the same request with small tiles was later shown to need 10,639 tokens (exceed_context_size_error), which explains it. A 16k-context probe of the standard-size request ran over 25 minutes without returning on the shared GPU and was stopped. Re-run as the support-sheet track.**

## Zero-shot VLM (small tiles) - one 3x2 grid image of 6 broadcast frames at contact offsets [-12, -6, -2, 0, 3, 9] (30 fps), each tile 192x108 px, labelled with its offset, 16 queries, context 8192

Parse status: REJECTED_UNKNOWN 3, VALID 13. Accuracy over all queries (a non-VALID answer counts as wrong) 0.062; accuracy among VALID answers 0.077; macro-F1 0.023. Latency median 52.3 s, p95 162.8 s per query (local GPU, shared). Answers that ran out of the 2048-token reasoning budget before stating a label: 3.

Predicted-label distribution: Smash 6, Clear 4, REJECTED_UNKNOWN 3, Drive 2, Drop 1

Per-class recall: Smash 0.50, Drop 0.00, Clear 0.00, Drive 0.00, Lift 0.00, Net Shot 0.00, Flick Serve 0.00, Low Serve 0.00

Every other model on these SAME 16 windows:

| model | macro-F1 | accuracy |
|---|---|---|
| k-NN [MULTIMODAL_SUMMARY/1] | 0.767 | 0.812 |
| k-NN [TEMPORAL_STATISTICS/1] | 0.833 | 0.875 |
| Linear SVM [MULTIMODAL_SUMMARY/1] | 0.933 | 0.938 |
| Linear SVM [TEMPORAL_STATISTICS/1] | 0.767 | 0.812 |
| Prototype [RAW_ENGINEERED/1] | 0.762 | 0.812 |
| Random Forest [MULTIMODAL_SUMMARY/1] | 0.780 | 0.812 |
| Random Forest [RAW_ENGINEERED/1] | 0.933 | 0.938 |
| RBF SVM [MULTIMODAL_SUMMARY/1] | 0.833 | 0.875 |
| RBF SVM [TEMPORAL_STATISTICS/1] | 0.767 | 0.812 |
| XGBoost [MULTIMODAL_SUMMARY/1] | 0.729 | 0.750 |
| XGBoost [RAW_ENGINEERED/1] | 0.729 | 0.750 |
| MLP [CANONICAL_MULTIMODAL/1] | 0.875 | 0.875 |
| GRU [CANONICAL_MULTIMODAL/1] | 0.767 | 0.812 |
| TCN [CANONICAL_MULTIMODAL/1] | 0.708 | 0.750 |
| Temporal Transformer [CANONICAL_MULTIMODAL/1] | 0.704 | 0.750 |
| Multimodal Transformer [CANONICAL_MULTIMODAL/1] | 0.767 | 0.812 |
| **Zero-shot VLM (small tiles)** | 0.023 | 0.062 |

## Few-shot VLM (9 separate images, small tiles) - one 3x2 grid image of 6 broadcast frames at contact offsets [-12, -6, -2, 0, 3, 9] (30 fps), each tile 192x108 px, labelled with its offset, 16 queries, context 8192

**FAILED: HTTP 400 exceed_context_size_error - 'request (10639 tokens) exceeds the available context size (8192 tokens)' (captured by a re-run of one request). Each image costs about 1,000 tokens whatever its tile size, so 10 images do not fit; re-run as the support-sheet track.**

## Few-shot VLM (one labelled support sheet) - one 3x2 grid image of 6 broadcast frames at contact offsets [-12, -6, -2, 0, 3, 9] (30 fps), each tile 384x216 px, labelled with its offset, 16 queries, context 8192

Parse status: VALID 7, REJECTED_UNKNOWN 9. Accuracy over all queries (a non-VALID answer counts as wrong) 0.062; accuracy among VALID answers 0.143; macro-F1 0.108. Latency median 93.1 s, p95 93.9 s per query (local GPU, shared). Answers that ran out of the 2048-token reasoning budget before stating a label: 9.

Predicted-label distribution: REJECTED_UNKNOWN 9, Drive 3, Net Shot 2, Drop 2

Per-class recall: Smash 1.00, Drop 0.00, Clear 0.00, Drive 0.00, Lift 0.00, Net Shot 0.50, Flick Serve 0.00, Low Serve 0.00

Every other model on these SAME 16 windows:

| model | macro-F1 | accuracy |
|---|---|---|
| k-NN [MULTIMODAL_SUMMARY/1] | 0.767 | 0.812 |
| k-NN [TEMPORAL_STATISTICS/1] | 0.833 | 0.875 |
| Linear SVM [MULTIMODAL_SUMMARY/1] | 0.933 | 0.938 |
| Linear SVM [TEMPORAL_STATISTICS/1] | 0.767 | 0.812 |
| Prototype [RAW_ENGINEERED/1] | 0.762 | 0.812 |
| Random Forest [MULTIMODAL_SUMMARY/1] | 0.780 | 0.812 |
| Random Forest [RAW_ENGINEERED/1] | 0.933 | 0.938 |
| RBF SVM [MULTIMODAL_SUMMARY/1] | 0.833 | 0.875 |
| RBF SVM [TEMPORAL_STATISTICS/1] | 0.767 | 0.812 |
| XGBoost [MULTIMODAL_SUMMARY/1] | 0.729 | 0.750 |
| XGBoost [RAW_ENGINEERED/1] | 0.729 | 0.750 |
| MLP [CANONICAL_MULTIMODAL/1] | 0.875 | 0.875 |
| GRU [CANONICAL_MULTIMODAL/1] | 0.767 | 0.812 |
| TCN [CANONICAL_MULTIMODAL/1] | 0.708 | 0.750 |
| Temporal Transformer [CANONICAL_MULTIMODAL/1] | 0.704 | 0.750 |
| Multimodal Transformer [CANONICAL_MULTIMODAL/1] | 0.767 | 0.812 |
| **Few-shot VLM (one labelled support sheet)** | 0.108 | 0.062 |

