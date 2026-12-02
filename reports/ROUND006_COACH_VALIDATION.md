# Round 006: AI Coach validation

For the project owner and the engineers who maintain the AI Coach. Date: 2026-11-20. Task
BADMINTON-PRODUCTION-READINESS-006, J3.

**Status: PARTIAL.**
- Deterministic answers are grounded on synthetic data.
- **The real language-model path is NOT_VALIDATED.** Its wording was rejected or not used in
  every case, again.
- Real-match validation: NOT_EVALUATED_NO_ELIGIBLE_DATA.

## 1. Benchmark (rerun this round with the real model)

Record: `reports/ROUND006_COACH_BENCHMARK.json`, measured 2026-11-20T22:49, after every
owner-approved patch was applied.

| Check | Result |
| --- | --- |
| Answers (13 families × 7 conditions, the 6 unsupported again, 13 with the real model) | 110 |
| Errors | **0** |
| Unsupported numerical claims (judged by declaration) | **0** |
| False availability claims | **0** |
| Coach rally count vs canonical rally count | **8 vs 8** |
| Unknown player ("Player 7") | UNRESOLVED, not answered |
| Suspected swap | NOT_EVALUATED_AT_ANSWER_LEVEL: the analysis is singles, and the answer engine does not read the swap context |

## 2. The four kinds of result, kept apart

| Kind | Answers | What they show |
| --- | --- | --- |
| Deterministic fallback (both model calls stubbed) | 97: OK 26, REFUSED 48, GENERATION_FAILED 21 (stub returns nothing), NO_EVENTS 2 | grounding of the deterministic text |
| Real language-model output | 13: OK 4, REFUSED 6, VALIDATION_FAILED 3 | **0 of 13 shown as model text**: 3 rejected by the validators, 4 served from the deterministic report, 6 refused as unsupported families |
| Synthetic benchmark | all 110 | synthetic singles analysis only |
| Real-match validation | none | NOT_EVALUATED_NO_ELIGIBLE_DATA (0 real videos cleared) |

## 3. Effect of this round's decisions on the Coach

- **P03 (blank legacy `player_id`).** The Coach's attribution facts already read the hitter
  states, so its answers did not change. `test_contact_attribution` 15 still passes.
- **P09.** Removed the report section and page warnings, not Coach behaviour.
- **No change to the validators, fallback or recommendation guard.** Grounding was not weakened.
