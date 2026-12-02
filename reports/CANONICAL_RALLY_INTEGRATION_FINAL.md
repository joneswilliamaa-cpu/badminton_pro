# Canonical rally records: one source for every reader

For engineers and the project owner. Date: 2026-11-15. Task BADMINTON-PRODUCTION-READINESS-003,
phase B1. Follows `CANONICAL_RALLY_DATA_REMEDIATION.md`. Evidence label: **SYNTHETIC_ONLY**
(the readers agree with each other on generated analyses; this says nothing about whether the
rallies are right on real play).

## 1. Outcome

| Question | Answer |
| --- | --- |
| Do all pages use the canonical rally service? | Yes (unchanged from the previous round) |
| Do both Coach services use it? | **Yes.** `coach_intelligence.match_summary` and `coach_recommendations.available_evidence` now read the canonical set |
| Does anything else still read the pipeline's rally layer on its own? | No. A test parses every file under `streamlit_app/` and fails on any such call outside the canonical service and the hash-pinned producer |
| Were the two pinned Coach tests edited? | No. Both pass unchanged (`COACH_RALLY_TEST_MIGRATION.md`) |
| Status | CANONICAL_RALLY_COMPLETE **YES**; COACH_RALLY_INTEGRATION_COMPLETE **YES** |

## 2. The contract (`canonical_rally/2`)

`streamlit_app/services/canonical_rally_service.py`. No new store was introduced: the existing
model was extended.

| Field | Meaning |
| --- | --- |
| `schema_version` | `canonical_rally/2` (new) |
| `rally_id` | stable: a hash of the analysis id, rally number, start and end frame, and source |
| `analysis_id` | the session id |
| `start_frame`, `end_frame`, `start_timestamp`, `end_timestamp` | `None` when not observed |
| `duration_seconds` | `None` when the end was not observed |
| `event_ids` | the contacts inside the rally's own window, in order |
| `event_count` | `None` for a rally with no measured window |
| `hitter_refs` (new) | one per contact: `event_id`, `frame`, `hitter_state`, and `player_id` **only** where the hitter evidence layer committed (CONFIRMED or INFERRED). `NOT_EVALUATED` when that layer did not run |
| `winner_player_id` | always `None`: no layer observes a point outcome, and it is never inferred |
| `confidence` | `None`: the segmenter publishes none. Not invented |
| `status` | `AVAILABLE`, or `UNCERTAIN` for a rally whose end was not observed |
| `provenance` | which source produced it |

Set states: `AVAILABLE`, `UNAVAILABLE`, `UNCERTAIN`, `INCOMPLETE`, `NOT_EVALUATED`. Missing
is `None`, never `0`; a measured zero stays `0`.

## 3. The service

| Responsibility | Function |
| --- | --- |
| Reading rally records | `for_frames`, `from_result`, `from_pipeline_only` |
| Counts and durations | `summary`, `table`, `count_text` |
| Rally windows (new) | `segments` |
| Event sequences | `details` |
| Which rallies a player was tracked during (new) | `participation` |
| The winner refusal (new) | `winner`: always the refusal, never a name |
| Missing values, confidence and availability | carried on every return value |

`rally_service.py` (the reader of the pipeline's own rally layer) is now used only by the
canonical service, as its fallback when no contact/stroke result was published for the frames,
and by the hash-pinned `contact_stroke_service.py`, which is the producer the canonical set is
built from.

## 4. Every rally reader, and what was done

| Reader | Before | Now |
| --- | --- | --- |
| Rallies, Overview, Shots, Contact & Stroke, Performance, Film Room, Points, Reports pages | canonical (previous round) | unchanged |
| `video_analysis_service.rally_rows`, `match_analytics` | canonical | unchanged |
| `coach_intelligence.match_summary` | pipeline layer | **canonical** |
| `coach_recommendations.available_evidence` | pipeline layer | **canonical** |
| `coach_question_router`: rally count | canonical | unchanged |
| `coach_question_router`: "what happened in rally N", longest rally | pipeline layer (`rally_details`) | **canonical** (`details`) |
| `coach_question_router`: winner refusal (two places) | pipeline layer | **canonical** (`winner`) |
| `match_story`: movement events per rally window | pipeline layer (`segments`) | **canonical** |
| `player_journey`: rally start and end rows, region per rally, participation | pipeline layer | **canonical** |
| Rallies page: winner card | pipeline layer | **canonical** |
| `contact_stroke_service.py` (hash-pinned) | the producer | not edited |

No duplicated calculation was removed without a caller check: `rally_service` keeps all its
functions, because the canonical service calls them for the pipeline-only source.

One addition to `rally_service.participation`: an optional `found` argument, so presence is
counted against the canonical rally windows instead of a second reading of the pipeline layer.

**Detail in the pipeline-only source.** When no contact/stroke result has been published for a
set of frames, the canonical set *is* the pipeline layer, and `details` returns that layer's
own per-rally contact count. Four existing tests (`test_coach_intelligence_phase` 03, 16, 18,
19) caught an earlier version of this change that lost that count; they pass unchanged now.

## 5. Tests

`tests/test_canonical_rally_contract.py`, 15 tests, passing. `tests/test_canonical_rallies.py`
(16, previous round) still passes; its test 12, which asserted that the two Coach services
did **not** use the canonical set, was updated to assert that they do (it was this project's
own test, written last round to record the open item).

| What is shown | Test |
| --- | --- |
| Every record carries the whole contract and its version | 01 |
| A hitter is named only where the evidence committed | 02, 03 |
| Missing is never zero; a measured zero stays zero | 04 |
| Segments and details come from the published set | 05 |
| The pipeline-only source keeps its own detail | 06 |
| The winner is always the refusal | 07 |
| `match_summary` counts the canonical rallies | 08 |
| `available_evidence` reads the canonical rallies | 09 |
| The two Coach services make the pinned call on the canonical owner | 10 |
| The router answers count, numbered rally, winner and missing rally from the canonical set | 11 |
| Story and journey take their windows from the canonical set | 12 |
| No reader outside the canonical service calls the pipeline layer (parsed, all of `streamlit_app/`) | 13 |
| Stable, unique rally ids | 14 |
| On the generated analysis every consumer reports the same 8 rallies | 15 |

Tests 05, 08, 09, 11 and 12 run with the pipeline-layer readers replaced by functions that
raise, so a consumer that consulted them behind the canonical set would fail the test.

## 6. Limits

- **Which rally source is right is still an owner decision.** The canonical set shows the
  pipeline's rally records when they exist and otherwise the segmenter over detected contacts,
  and says which. Neither is validated: rally accuracy on real play is
  NOT_EVALUATED_NO_ELIGIBLE_DATA.
- The Coach's match summary can now report a rally count where it used to say "not
  available". That is the intended effect; it follows the page.
- A Coach service that is handed frames for which no page has yet computed the contact/stroke
  result reads the pipeline-only source. The dashboard computes the result before the Coach
  runs (`views/ai_coach.py` asks for it), so this arises only for a caller outside the
  dashboard.
- The published set lives in process memory (the last 64 analyses) and is rebuilt on demand.
  Rally records are still not stored with the analysis.
- Reports built by `match_report_service.py` and `event_report_service.py` (your files) take
  their rallies from the result block they are handed, which is the block the canonical set
  is built from. They were not edited.
