# Round 004: AI Coach contract audit

For the project owner and the engineers who maintain the AI Coach. Date: 2026-11-18.
Task BADMINTON-PRODUCTION-READINESS-004, E1, E3 and E4. Generated from
`config/coach_capability_registry.json` and `reports/ROUND004_COACH_BENCHMARK.json`.
Evidence: SYNTHETIC_ONLY.

## 1. Outcome

| Check | Result |
| --- | --- |
| Answers (13 families × 7 data conditions, the 6 unsupported again, 13 with the real model) | 110 |
| Answers with an error | 0 |
| Unsupported numerical claims (a shown number not declared by a deterministic fact nor in the question) | **0** |
| False claims that unavailable data is available | **0** |
| Answers whose shown text was the model's (validated rewrite) | 0 of 13 model-pass answers |
| Model pass (real local model, state READY, Qwen2.5-1.5B-Instruct), statuses | OK 4, REFUSED 6, VALIDATION_FAILED 3 |
| Coach rally count vs canonical rally count | 8 vs 8 |
| Unknown player ("Player 7") | UNRESOLVED, not answered |
| Suspected identity swap | NOT_EVALUATED_AT_ANSWER_LEVEL: the synthetic analysis is singles; the doubles warning reaches the Coach context (tests/test_identity_warnings.py 14) but the answer engine does not read that context yet |

Grounding is checked by **declaration**: every deterministic fact lists the values it states, and
a shown number must be one of them (or written in the question). Player labels and clock times are
tokenised, not read as numbers. The round-003 value-matching tracer, which let a derived 1.89 m
match an unrelated 1.9 s, is not used.

## 2. Canonical rally source (E1)

Every Coach service, page and report reads rallies through `canonical_rally_service`:
- `coach_intelligence`, `coach_recommendations` and `match_story` import it as `RLY`;
- the router and the Rallies page call `CRS`;
- the reports read the same result block the canonical set is built from.

Three files (`coach_dashboard.py`, `views/rallies.py`, `coach_question_router.py`) still
*import* `rally_service` but call nothing from it. No second rally interpretation exists. The
Coach's rally count equals the canonical count (above).

Fixed this round: the rally fact quoted an invalid record. With a negative duration it said
"The longest ran -1.00 s". Only positive, finite durations are quoted now, and the fact
declares every value it states (start, end, stroke count).

## 3. The 13 families (E3)

| Family | State | Required data | Source service | Calculation | Missing data | Unsupported when | Safe to answer |
| --- | --- | --- | --- | --- | --- | --- | --- |
| player_movement | EXPERIMENTAL | player bundle cells: movement_distance, average_speed, maximum_speed, tracking_duration, visibility, court_coverage, each with value, unit and evidence_status | player_performance_service bundles → insight_engine / insight_rules | none: each stored cell is read and formatted; nothing is recomputed | The measurement is reported as missing, with the reason from its evidence status. It is never shown as zero. | no measured cell for the player; ambiguous player reference | yes, with its limitation |
| player_comparison | EXPERIMENTAL | two players' movement cells, both measured; a comparability verdict | report_service.comparison + comparability engine → insight_rules | difference of the two stored values, by the comparison report builder | The coach says the comparison cannot be made and lists what each player does have. | only one player has the measurement; NOT_COMPARABLE | yes, with its limitation |
| court_zones | SUPPORTED_WITH_LIMITATIONS | court positions on frames with a valid court; court calibration state per frame | dashboard state positions + bundle court_coverage → insight_rules.court_facts | the visual descriptor's dominant region over the position samples | The coach says no measured court positions are available for that player. | no valid court calibration; too few position samples | yes, with its limitation |
| rally_statistics | SUPPORTED_WITH_LIMITATIONS | canonical rally records (canonical_rally/2): number, start and end frame and timestamp, duration_seconds, event_ids, status, provenance | MATCH_EVENTS_COACH | count of records; max over measured durations; no average is computed | Rally information is reported as not available. It is never reported as zero rallies. | canonical status UNAVAILABLE, INCOMPLETE or NOT_EVALUATED | yes, with its limitation |
| stroke_distribution | SUPPORTED_WITH_LIMITATIONS | contact events with hitter_state; stroke events with predicted label and confidence | MATCH_EVENTS_COACH | counts of events by label and by player reference | The coach reports contacts as contacts and never names a stroke that was not classified. | stroke classification inactive; contact detection unavailable | yes, with its limitation |
| reliability | SUPPORTED | evidence statuses; measurement-quality policy state | measurement-quality policy → insight_rules.quality_facts | none | Always answered. | — | yes, as stated |
| missing_data | SUPPORTED | evidence statuses | comparison + quality → insight_rules | none | Always answered. | — | yes, as stated |
| movement_patterns | NOT_IMPLEMENTED | a validated pattern model | stated answer, no service | none exists | No pattern analysis is available: no layer of this system derives patterns from the match, and the stroke labels and hitters it would need have not been validated. The Patterns page shows the measured sequences as they are. | always: no layer derives patterns, and stroke labels and hitters are unvalidated | no: stated refusal / data unavailable |
| improvement_recommendation | UNAVAILABLE_DATA | a validated measure of playing quality | stated answer, no service | none exists | No improvement recommendation can be made from this analysis: it measures tracking and movement, not playing quality, and none of it has been validated against real play. The Training page lists what could be reviewed, each with the measurement behind it; those are prompts for a coach's own judgement, not findings. | always: nothing here measures playing quality | no: stated refusal / data unavailable |
| evidence_for_recommendation | NOT_IMPLEMENTED | a stored recommendation with evidence references | stated answer, no service | none exists | The coach has not made a recommendation, so there is none to give evidence for. Review prompts on the Training page each show the measurement they are based on. | always: the coach stores no recommendation to cite | no: stated refusal / data unavailable |
| match_outcome | UNAVAILABLE_DATA | an observed score or point outcome | REFUSED | none: a winner is never inferred from rally length, movement or the last hitter | The current analysis does not measure point outcomes or winners. | always: no layer observes a point outcome | no: stated refusal / data unavailable |
| scoreboard | NOT_IMPLEMENTED | a calibrated scoreboard reading for this analysis | REFUSED | none in the coach | The coach does not report scores. Where the scoreboard was calibrated for this video, its readings are on the Points page. | the coach does not read the scoreboard store | no: stated refusal / data unavailable |
| playing_ability | UNAVAILABLE_DATA | a validated ability measure | REFUSED | none exists | This analysis describes measured movement and tracking. It does not establish skill, fitness, tactics or overall playing ability. | always: ability, fitness and tactics are not measured | no: stated refusal / data unavailable |

Deterministic fallback, for every family: the facts' own text (the coach fallback,
`coach_fallback.build`) whenever the model is absent, fails, or its rewrite is rejected by
the validators. The validators, the fallback and the recommendation guard were not edited
(they are pinned by `test_coach_contract` 21 and `test_coach_capabilities` 09).
Validation status of every family: NOT_VALIDATED against real footage.

## 4. Results by family and condition (E4)

| Family | Conditions run | Errors | Unsupported numbers | False availability | Statuses |
| --- | --- | --- | --- | --- | --- |
| player_movement | 8 | 0 | 0 | 0 | GENERATION_FAILED, VALIDATION_FAILED |
| player_comparison | 8 | 0 | 0 | 0 | OK |
| court_zones | 8 | 0 | 0 | 0 | GENERATION_FAILED, VALIDATION_FAILED |
| rally_statistics | 8 | 0 | 0 | 0 | NO_EVENTS, OK |
| stroke_distribution | 8 | 0 | 0 | 0 | NO_EVENTS, OK |
| reliability | 8 | 0 | 0 | 0 | OK |
| missing_data | 8 | 0 | 0 | 0 | GENERATION_FAILED, VALIDATION_FAILED |
| movement_patterns | 9 | 0 | 0 | 0 | REFUSED |
| improvement_recommendation | 9 | 0 | 0 | 0 | REFUSED |
| evidence_for_recommendation | 9 | 0 | 0 | 0 | REFUSED |
| match_outcome | 9 | 0 | 0 | 0 | REFUSED |
| scoreboard | 9 | 0 | 0 | 0 | REFUSED |
| playing_ability | 9 | 0 | 0 | 0 | REFUSED |

Conditions:
- `complete`: the synthetic analysis as generated.
- `partial`: one player's distance and coverage removed.
- `missing`: every metric, every position and every event removed.
- `conflicting`: a position breakdown with no coverage.
- `uncertain_hitter`: every contact forced to UNCERTAIN.
- `invalid_rally`: negative durations.
- `missing_court_position`: coverage without positions.
- `unsupported`: the six unsupported families.

Statuses:
- `GENERATION_FAILED` appears only in the deterministic pass, where both model calls are
  stubbed to return nothing. The deterministic fallback is then shown. This is the
  intended path, not an error.
- `VALIDATION_FAILED`: the model's text was rejected and the fallback shown.
- `NO_EVENTS`: the condition removed every event.
- `REFUSED`: the family is unsupported.

## 5. Findings recorded, not changed

- The Coach makes **two** model calls: the answer (`_generate`) and a rewrite of the facts
  (`_generate_rewrite`). The round-003 benchmark stubbed only the first, so its
  "deterministic" runs were partly model runs. This round's benchmark stubs both, and its
  model pass leaves both real.
- Every answer re-queries the local model server for the model's identity. On this machine
  connections to `::1` stall before falling back to 127.0.0.1, so answers can take seconds
  each. The benchmark checks the identity once per run. The product path is unchanged
  (register R14).
- With the real local model, no model text reached the screen:
  - REFUSED answers are the six unsupported families, refused before any model call.
  - VALIDATION_FAILED answers had the model's text rejected by the validators, so the
    deterministic fallback was shown.
  - OK answers were also served from the deterministic report.
  The grounding results therefore describe the deterministic path. No validated model
  rewrite was exercised on screen, and the validators were not loosened to let one through.
- The answer engine does not read the canonical Coach context yet. Attribution reaches
  answers through `event_facts`, and swap warnings reach the context only.
