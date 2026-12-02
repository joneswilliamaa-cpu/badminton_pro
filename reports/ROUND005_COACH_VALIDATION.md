# Round 005: AI Coach validation

For the project owner and the engineers who maintain the AI Coach. Date: 2026-11-18. Task
BADMINTON-PRODUCTION-READINESS-005, H3.

**Status: PARTIAL.** The deterministic answer path is grounded on synthetic data. **The real
language-model path is NOT_VALIDATED.** With the real local model running, 0 of 13 model-pass
answers reached the screen as model text. Every shown answer, in both passes, was the
deterministic analytics text.

## 1. The benchmark

| Item | Value |
| --- | --- |
| Run | `evaluation/benchmarks/coach_contract_004.py`, rerun this round with the real model (`run(with_model=True)`); record `reports/ROUND005_COACH_BENCHMARK.json` (measured 2026-11-18T17:37) |
| Data | the synthetic singles analysis (`evaluation/benchmarks/ai_coach._setup`); 13 question families × 7 data conditions, the 6 unsupported families again, then 13 answers with the real model: **110 answers** |
| Conditions | complete, partial, missing, conflicting, uncertain_hitter, invalid_rally, missing_court_position (plus unknown_player, suspected_swap, unsupported) |
| Grounding rule | a shown number must be **declared** by a deterministic fact, or written in the question. Player labels and clock times are tokenised, not counted. Not weakened |
| Model | Qwen2.5-1.5B-Instruct (Q4_K_M) through the local Ollama server; state READY, checked once per run |

## 2. Results

| Check | Result |
| --- | --- |
| Answers with an error | **0** |
| Unsupported numerical claims | **0** |
| False claims that unavailable data is available | **0** |
| Canonical rally source: Coach rally count vs canonical | **8 vs 8** |
| Unknown player ("Player 7") | UNRESOLVED, not answered: **no false identity** |
| Court position missing (O20 condition) | the PARTIAL sentence, never "not available" beside measured coverage (`tests/test_coach_o20.py`, `test_coach_contract_004` 09) |
| Uncertain hitters | every contact UNCERTAIN gives 0 unsupported numbers. The attribution facts state confirmed and inferred counts separately (`tests/test_contact_attribution.py` 15) |
| Suspected identity swap | NOT_EVALUATED_AT_ANSWER_LEVEL: the analysis is singles. The warning reaches the Coach context (`test_identity_warnings` 14), but the answer engine does not read that context yet |
| Unsupported families (6) | all REFUSED with the stated refusal, in every condition |

### Deterministic fallback vs real model

| Pass | Answers | Statuses | Shown source |
| --- | --- | --- | --- |
| Deterministic (both model calls stubbed) | 97 | OK 26, REFUSED 48, GENERATION_FAILED 21 (the stub returns nothing by design), NO_EVENTS 2 | DETERMINISTIC_ANALYTICS_REPORT for all |
| Real model | 13 | OK 4, REFUSED 6, VALIDATION_FAILED 3 (model text rejected by the validators) | DETERMINISTIC_ANALYTICS_REPORT for all |

The 3 VALIDATION_FAILED families (player movement, court zones, missing data) show the
deterministic fallback text. No model rewrite passed validation. The 4 OK answers were also
served from the deterministic report. This matches round 004.

## 3. By family

| Family | Answers | Statuses | Unsupported numbers | False availability |
| --- | --- | --- | --- | --- |
| player_movement | 8 | GENERATION_FAILED, VALIDATION_FAILED | 0 | 0 |
| player_comparison | 8 | OK | 0 | 0 |
| court_zones | 8 | GENERATION_FAILED, VALIDATION_FAILED | 0 | 0 |
| rally_statistics | 8 | NO_EVENTS, OK | 0 | 0 |
| stroke_distribution | 8 | NO_EVENTS, OK | 0 | 0 |
| reliability | 8 | OK | 0 | 0 |
| missing_data | 8 | GENERATION_FAILED, VALIDATION_FAILED | 0 | 0 |
| movement_patterns, improvement_recommendation, evidence_for_recommendation, match_outcome, scoreboard, playing_ability | 9 each | REFUSED | 0 | 0 |

The 13-family contract (data, source service, calculation, fallback, refusal conditions) is
unchanged since `ROUND004_COACH_CONTRACT_AUDIT.md`. No validator, fallback or recommendation
guard was edited.

## 4. What remains

- **Real-model path:**
  - The validators reject what the 1.5B model writes, so users see deterministic text only.
  - Validating the model path needs a model whose rewrites pass the unchanged validators, and a
    benchmark with those answers shown.
  - The model's own approval is pending (decision 14).
  - In the production image the runtime model guard refuses the model port anyway (R20).
- **Answer-level identity:** the answer engine should read the canonical context, so that a
  doubles answer can mention a suspected swap.
- **Real-world accuracy:** NOT_EVALUATED_NO_ELIGIBLE_DATA.
- **Latency:** R14, the per-answer model-state query, is unchanged.
