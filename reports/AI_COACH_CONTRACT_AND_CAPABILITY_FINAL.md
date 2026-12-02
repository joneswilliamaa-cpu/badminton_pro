# AI Coach: data contract, question families and grounding

For engineers and the project owner. Date: 2026-11-16. Task BADMINTON-PRODUCTION-READINESS-003,
phases C1, C3 and C4 (C2 is `COACH_RALLY_TEST_MIGRATION.md`). Follows `AI_COACH_REMEDIATION.md`.
Evidence label: **SYNTHETIC_ONLY** (generated analysis, real coach, real local model).

## 1. Outcome

| Status | Value | Basis |
| --- | --- | --- |
| COACH_13_FAMILIES_DOCUMENTED | **YES** | `config/coach_capability_registry.json`: every field the brief lists, for all 13 |
| COACH_6_UNSUPPORTED_FAMILIES_RESOLVED | **YES** | each has an explicit resolution and a stated answer; none is answered with unrelated numbers any more |
| COACH_GROUNDING_VERIFIED | **YES, on synthetic data** | 0 unsupported numbers in 24 answers; validators unchanged |
| COACH_RALLY_INTEGRATION_COMPLETE | **YES** | `COACH_RALLY_TEST_MIGRATION.md` |
| PLAYER_IDENTITY_NORMALIZED | **PARTIAL** | the Coach context resolves every form of a reference to one canonical player; the pages' labels are unchanged |

## 2. The 13 families (the existing list, not a new one)

The 13 families are the ones defined last round in `ai_coach/capabilities.py`, now moved into a
JSON file that the module loads, so there is one definition. The JSON adds what the brief asks
for per family: user intent, required source fields, availability conditions, calculation,
units, evidence requirements, unsupported conditions and the fallback response.

| Family | State | Answered by |
| --- | --- | --- |
| player_movement | EXPERIMENTAL | movement mode; distance and speed are labelled experimental |
| player_comparison | EXPERIMENTAL | comparison mode; states the measured difference, never ranks |
| court_zones | SUPPORTED_WITH_LIMITATIONS | court-position mode |
| rally_statistics | SUPPORTED_WITH_LIMITATIONS | event mode, from the canonical rally set |
| stroke_distribution | SUPPORTED_WITH_LIMITATIONS | event mode; counts by court half; labels unvalidated |
| reliability | SUPPORTED | limitations mode |
| missing_data | SUPPORTED | data-explanation mode |
| movement_patterns | NOT_IMPLEMENTED | stated answer |
| improvement_recommendation | UNAVAILABLE_DATA | stated answer |
| evidence_for_recommendation | NOT_IMPLEMENTED | stated answer |
| match_outcome | UNAVAILABLE_DATA | refusal |
| scoreboard | NOT_IMPLEMENTED | refusal |
| playing_ability | UNAVAILABLE_DATA | refusal |

## 3. The six unsupported families

| Family | Decision (brief's options) | Why | What the coach now says |
| --- | --- | --- | --- |
| movement_patterns | 3, future feature | patterns need validated stroke labels and hitters; deriving them from unvalidated events would invent analytics | "No pattern analysis is available: no layer of this system derives patterns from the match, and the stroke labels and hitters it would need have not been validated. The Patterns page shows the measured sequences as they are." |
| improvement_recommendation | 2, data unavailable | nothing measures playing quality; general suggestions are kept apart and labelled as not evidence | "No improvement recommendation can be made from this analysis: it measures tracking and movement, not playing quality ..." and points to the Training page's review prompts as prompts, not findings |
| evidence_for_recommendation | 3, future feature | the coach stores no recommendation to cite | "The coach has not made a recommendation, so there is none to give evidence for ..." |
| match_outcome | 2, data unavailable | `winner_player_id` is always null; a winner is never inferred | unchanged refusal |
| scoreboard | 3, future feature | readings exist only for calibrated videos and are unvalidated | unchanged refusal |
| playing_ability | 2, data unavailable | not measured; not planned | unchanged refusal |

**Before this round**, the first three matched no rule and fell to the default: the coach said
it did not recognise the question and then listed every movement measurement (on the benchmark, 18
numbers per answer, after an 11-second model call whose text the validator rejected).
**Now** each gets its stated answer at once, with no number and no model call.

How: `capabilities.apply_registry(question, classification)` runs after
`coaching_modes.classify`, and only when no rule matched. A matched mode or a refusal is never
changed. The router, the coach service and the suggestion engine all apply this same step, so
there is one definition of "unsupported" (an existing test, `test_coach_conversation` 44,
caught an earlier version where the router and the suggestion engine had drifted apart; fixed
in the code, test unchanged).

## 4. The canonical Coach context (C1)

`streamlit_app/services/ai_coach/canonical_context.py` builds one structured view of an analysis
from the records the pages read: analysis id, match id, canonical players (with display names,
slots, teams, raw tracker ids), canonical rallies, contact and stroke events with their hitter
states, movement metrics, scoreboard state, court calibration state, doubles identity state, and
source references.

Every number carries value, unit, availability, source field and provenance; confidence is
`None` where no layer publishes one; movement values carry `reliability: EXPERIMENTAL` and
`established_fact: false`. Missing data is `None` and `UNAVAILABLE`, never zero. No dashboard
text is a source.

**What it is not yet:** the coach's answer engine still builds its own context
(`coach_context.py`, `insight_engine`). The canonical context is available to it and tested, but
the answer path was not switched over: the answer sentences are pinned by many existing tests,
and switching sources is a change to every answer. That is the main reason C1 is a contract and
a tested builder, not a completed migration.

### Player references

`canonical_context.resolve_player` maps what a person types or a record stores to one canonical
player:

| Reference | Singles | Doubles |
| --- | --- | --- |
| "Player 1", "player 01", "PLAYER 1", "S1" | S1 | D1 for "Player 1" |
| a custom display name ("Aarav") | that player | that player |
| the stored court-half id "PLAYER_01" | **S2** (PLAYER_01 is the far half, which Player 2 holds) | ambiguous between D3 and D4: a half is not a person |
| a name two players share, or a custom name equal to another's default label | ambiguous, never a pick | same |

Formatting never creates a player (`tests/test_coach_contract.py` 16 to 20). The pages still
show "Player 1" and "PLAYER_01" side by side in places; the wording is your decision
(`PLAYER_IDENTITY_NAMING.md`), which is why PLAYER_IDENTITY_NORMALIZED stays PARTIAL.

## 5. Grounding (C4)

Benchmark `evaluation/benchmarks/ai_coach.py`, the real coach as the AI Coach page calls it, the
local model `qwen2.5:1.5b` (verified by digest), 8 questions, 3 repeats each. Record:
`evaluation/results/history/ai_coach-20261116T134714Z-3a8ccd.json`. Previous:
`ai_coach-20261112T182338Z-e180fd.json`.

| Measure | 2026-11-12 | 2026-11-16 |
| --- | --- | --- |
| Answers | 24 | 24 |
| Numerical claims in answers | 252 | 90 |
| Unsupported numerical claims | **0** | **0** |
| Model rewrites rejected by the validator | 12 | 3 |
| Answers using the deterministic fallback (model text not shown) | 24 of 24 | 24 of 24 |
| Factual accuracy on the 4 answerable questions | 1.0 | 1.0 |
| Same answer across repeats | 1.0 | 1.0 |
| Questions answered or stated, not defaulted | 5 of 8 | 8 of 8 |
| Median latency | 7.7 s | 4.1 s |
| Slowest | 12.3 s | 13.0 s |

The drop from 252 to 90 numbers and from 12 to 3 rejections is the three unsupported families
no longer receiving a list of unrelated measurements. The remaining 3 rejections are the court
zones question, where the model's rewrite made a prohibited claim and the deterministic text was
shown instead.

**One figure is an artefact.** The run reports 0 numbers "derived as a difference of two stored
values", against 3 last time. The distance answer still says "The measured difference was
1.89 m" (correct: 153.17 minus 151.27). The benchmark accepts any number within 0.011 of a value
in the analysis record, and the record now also holds the hitter layer's inferred-gap durations,
two of which are 1.9 s. So 1.89 was matched to an unrelated number. It would have passed as a
derived difference anyway; the safety result does not change, but the tracer is looser than it
looks and should match by field, not by value.

Required checks, with where they are shown:

| Check | Evidence |
| --- | --- |
| Correct numbers and units | benchmark: both distances, the rally count (8, equal to the generator) and the longest rally (6.43 s) correct |
| Correct player | benchmark distance answer names both players with their own values; context tests 16 to 20 |
| Correct rally count | benchmark; `tests/test_canonical_rally_contract.py` 08, 11, 15 |
| Correct event ordering | `canonical_rally_service` records keep contact order (`test_canonical_rally_contract` 01) |
| Missing data | `test_coach_contract` 15; refusals carry no numbers (05) |
| Conflicting data | the court-zones answer: "Court position measurements are not available for Player 2" while coverage is shown for Player 2. **Unchanged from last round (finding O20); not fixed** |
| Unsupported question | `test_coach_contract` 05, 06; benchmark: 3 families, 9 answers, 0 numbers |
| Uncertain hitter | the context names a hitter only where committed (`test_coach_contract` 14) |
| Unavailable movement statistics | `test_coach_contract` 10, 13, 23 |
| Deterministic fallback preserved | 24 of 24 answers fell back; the validators, fallback and recommendation guard are byte-unchanged (`test_coach_contract` 21; `test_coach_capabilities` 09) |

The distance answer still does not say which player covered more (`names_who_covered_more:
false`), by design: the coach states the measured difference and does not rank.

The benchmark ran after every Coach change except one: the experimental-movement notice was
added to the two Coach pages' limitation lists afterwards. That change adds a line on the page
and does not touch answer text.

## 6. Tests

| Module | Tests | Result |
| --- | --- | --- |
| `tests/test_coach_contract.py` (new) | 23 | pass |
| `tests/test_coach_capabilities.py` (previous round) | 9 | pass |
| `tests/test_canonical_rally_contract.py` (new) | 15 | pass |
| `src/tests/test_coach_conversation.py` (outside the runner) | 63 | pass |
| `src/tests/test_coach_phase2.py`, `test_coach_intelligence_phase.py` | 48, 40 | pass |

## 7. Limits

- All evidence is from one generated singles analysis.
- The model's text was never shown in this benchmark: every answer is the deterministic text.
  The model's quality as a writer is therefore not what is being measured.
- The answer engine does not yet read the canonical context (section 4).
- Finding O20 (court position "not available" next to a coverage figure) is open.
