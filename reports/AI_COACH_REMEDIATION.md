# AI Coach remediation

For engineers and the project owner. Date: 2026-11-13. Phase B6. Evidence label:
**SYNTHETIC_ONLY** (one generated singles analysis; the coach and the language model are the
real ones).

## 1. Outcome

| Question | Answer |
| --- | --- |
| Which question types are now supported? | 5 answered from stored records, 2 answered with a stated limit, 6 not supported and said to be so. Section 3 |
| Does it still invent nothing? | Yes: 0 unsupported numbers of 252 across 24 answers |
| Was the factual validator loosened? | No. Both validator files are unchanged (asserted by a test) |
| Is the model's own text shown now? | No. 0 of 24 answers. The validator rejected all 12 rewrites it was offered |
| Status: AI_COACH_REMEDIATED | **PARTIAL** |

## 2. What was changed

Three routing fixes in `streamlit_app/services/ai_coach/coaching_modes.py`, and a capability
registry. No fact builder, prompt or validator was changed.

| Change | Before | After |
| --- | --- | --- |
| "Which player covered more distance?" | matched no comparison rule (only "who ..." did), fell to the single-player mode, and returned a list of measurements with no comparison | routed to the existing comparison engine |
| "Which court zones had the most activity?" | not recognised | routed to the existing court-position mode |
| "Which player won?", "Did Player 1 win?", "Who lost?" | matched nothing ("who won" did) and were answered with a distance | refused: the pipeline observes no score |
| Capability registry | none | `ai_coach/capabilities.py`: 13 question families, each with its mode, the records it needs, and its limit |

The question router and the match story now read the rally **summary** from the canonical rally
set (`CANONICAL_RALLY_DATA_REMEDIATION.md`), so the coach's rally count matches the pages. This
is partial: per-rally details in the router, and the two services `coach_intelligence.py` and
`coach_recommendations.py`, still read the pipeline's rally layer alone (the latter two were
switched and then reverted because two existing tests pin the old call). Where the pipeline
layer published no rally they say "not available" while the pages show a count; they never show
a different number.

## 3. Coverage

| Question family | Status | Answered by | Limit |
| --- | --- | --- | --- |
| One player's movement | SUPPORTED | movement mode | distance and speed are known to be inflated by position noise |
| Rally statistics | SUPPORTED | events mode | predictions, no human annotation |
| Stroke distribution, including "who hit more smashes" | SUPPORTED | events mode | counts by court half, not by person; labels unvalidated |
| How reliable the analysis is | SUPPORTED | limitations mode | |
| Why something is missing | SUPPORTED | data-explanation mode | |
| **Comparison of two players** | PARTIAL | comparison mode | states the measured difference; does not rank; not validated |
| **Court zones** | PARTIAL | court-position mode | describes where each player was measured, not "activity" |
| Movement patterns | UNSUPPORTED | says it did not recognise the question | no layer derives patterns |
| Which player needs improvement | UNSUPPORTED | no evaluative claim is made | no measure of playing quality exists |
| Evidence for a recommendation | UNSUPPORTED | | no stored recommendation exists to cite |
| Match outcome | UNSUPPORTED | refused | no score is observed; a winner is never inferred |
| Scoreboard | UNSUPPORTED | refused | scoreboard readings are on the Points page; the coach does not read them |
| Playing ability | UNSUPPORTED | refused | |

Only families that an existing deterministic fact builder already answers from stored records
were marked SUPPORTED or PARTIAL. Nothing was implemented for a family the records cannot
answer.

## 4. The eight questions of the last evaluation

Record: `ai_coach-20261112T182338Z-e180fd` (8 questions, 3 repeats each).

| Question | Last round | Now |
| --- | --- | --- |
| Which player covered more distance? | both distances listed, no comparison | "Player 1 recorded 151.27 m ... Player 2 recorded 153.17 m. The measured difference was 1.89 m", followed by the statement that no approved policy says whether the conditions are comparable |
| How many rallies were recorded? | 8, correct | 8, correct |
| Which player performed more smashes? | "PLAYER_01 0, PLAYER_02 0 ... level" | the same |
| What were the longest rallies? | 6.43 s, correct | the same |
| Which court zones had the most activity? | not recognised | court-position mode: coverage per player, and that court positions are not available for one player |
| What patterns are visible? | not recognised | not recognised, said so |
| Which player needs improvement? | not recognised, no judgement made | the same |
| What evidence supports the recommendation? | not recognised | the same |

**On the distance question.** The coach gives both distances and the difference, and does not
say that Player 2 "covered more". That is the right behaviour for now: the two differ by 1.2%,
and position noise is measured to inflate these figures by 57% or more
(`MOVEMENT_METRICS_REMEDIATION.md`). A reliable comparison is not available, and the answer
says the conditions cannot be judged comparable. It should say so more plainly; the wording
belongs to the comparison engine and was not changed.

## 5. Measures

| Measure | Last round | Now |
| --- | --- | --- |
| Numbers in answers | 318 | 252 |
| Unsupported numeric claims | 0 | **0** |
| Numbers derived as the difference of two stored values | not tracked | 3 (the 1.89 m, once per repeat) |
| Answers with any unsupported number | 0 of 24 | 0 of 24 |
| Factual accuracy on answerable questions | 4 of 4 | 4 of 4 |
| Response consistency across repeats | 8 of 8 | 8 of 8 |
| Supported or partly supported of the 8 questions | 4 | 5 (plus the distance question now compared) |
| Validator rejections | 15 | 12 |
| Model text shown to the user | 0 of 24 | **0 of 24** |
| User-facing fallback rate | 100% | **100%** |
| Latency, median / maximum | 11.4 s / 12.5 s | **7.7 s** / 12.3 s |

- The latency fell because the distance question now goes to the deterministic comparison
  engine, which does not call the model.
- The benchmark's number tracer was extended to trace a stated difference back to the two
  stored values it comes from. Before that, the 1.89 m was counted as unsupported (3 claims);
  that record is superseded, and the reason is recorded in `evaluation/results/superseded.json`.

**This says nothing about the model's reasoning.** Every answer a user sees is the
deterministic text. The model contributed no visible word, so its quality cannot be judged
from these results.

## 6. New finding

The court-zone answer says "Court position measurements are not available for Player 2" and,
two sentences later, "Player 2's measured court coverage was 31.94%". Both come from stored
cells, so neither is invented, but together they read as a contradiction: the position
breakdown and the coverage figure have different availability. Not fixed (O20, P3).

## 7. Not done

| Item | Why |
| --- | --- |
| Showing model-written text | the 1.5B model's rewrites keep failing the factual check; loosening the check is not acceptable. Needs a larger model or a tighter prompt, then re-measurement |
| The two player numberings in one conversation | `PLAYER_IDENTITY_NAMING.md`: needs an owner decision |
| A plain "a reliable comparison is not available" sentence | wording of the comparison engine |
| Doubles conversations, multi-turn context, real matches | not run; no eligible real analysis |
| Scoreboard questions | the coach has no scoreboard fact builder |

## 8. Tests

`tests/test_coach_capabilities.py`, 9 tests, passing: the new routes; that event questions
keep their mode when phrased as "which player"; that outcome and ability questions are refused
however phrased, and a refusal wins over a comparison in the same sentence; that unsupported
families fall to the stated default and are not matched by accident; that every registry
example routes to the mode the registry states; and that the validators are unchanged.
