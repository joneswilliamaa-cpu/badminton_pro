# Finding O20: resolved

For the project owner and the engineers who maintain the AI Coach. Date: 2026-11-18.
Task BADMINTON-PRODUCTION-READINESS-004, E2.

## 1. The finding

On the court-zones question the Coach said "Court position measurements are not available for
Player 2" next to Player 2's measured court coverage (first recorded in round 002, still open in
round 003).

## 2. Cause, traced

| Item | Source |
| --- | --- |
| Coverage figure | the player's metric bundle, `cells.court_coverage` (read by `insight_rules.player_facts`) |
| Court-position breakdown | `dashboard.state.position_for(ctx, track)` (the position heat map), passed to `insight_rules.court_facts` |
| Player identity | the page's `label_for(ctx, track)`; positions are keyed by that label |
| Time interval | the whole tracked period of each player, for both measurements |

`views/ai_coach._answer` looked up a position for the **first** player of an answer only. A
two-player court question therefore always reached `court_facts` with no position for the
second player, and the rule's only response to "no position" was "not available".

## 3. Fix

| Where | Change |
| --- | --- |
| `streamlit_app/dashboard/views/ai_coach.py` | one position per player in the answer (the cause) |
| `streamlit_app/services/ai_coach/insight_rules.py` | `court_availability()` defines AVAILABLE / PARTIAL / UNAVAILABLE, reliability EXPERIMENTAL; `court_facts` says "not available" only when coverage is unmeasured too |
| `streamlit_app/services/ai_coach/insight_templates.py` | the PARTIAL sentence: "The breakdown of where {player}'s movement occurred is not available; the court coverage figure below is a separate measurement of the area covered." |
| `streamlit_app/services/ai_coach/insight_engine.py` | the court rule receives each player's own bundle |

| State | Meaning |
| --- | --- |
| AVAILABLE | coverage and breakdown both measured |
| PARTIAL | exactly one measured; the answer says which |
| UNAVAILABLE | neither measured |
| EXPERIMENTAL | both measurements come from tracked positions on a fitted court and are not validated |

No validator, the fallback or the recommendation guard was edited (those files are pinned by
`test_coach_contract` 21 and `test_coach_capabilities` 09).

## 4. Reproduction (the closing evidence)

The benchmark's own question ("Which court zones had the most activity?") through the page's
own `_answer`, synthetic analysis, model stubbed:

| Code | Player 1 | Player 2 |
| --- | --- | --- |
| before (the four files swapped back from the round's backups) | COURT: "recorded activity across multiple court areas" | **COURT_UNAVAILABLE: "Court position measurements are not available for Player 2."** although a position existed |
| after | COURT | COURT |

The swapped files were restored and verified by SHA-256 afterwards.

Tests: `tests/test_coach_o20.py` (6):
- 01 is the reproduction;
- 03 keeps the old call shape (position for one player only) and shows the guard now says PARTIAL;
- 05 shows genuinely missing data is still UNAVAILABLE.

The Coach benchmark's `missing_court_position` condition gives the PARTIAL sentence on the
court question and never "not available" beside coverage (`tests/test_coach_contract_004.py`
09).

**O20: CLOSED**, with a reproducible test.
