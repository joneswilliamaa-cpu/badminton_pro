# Movement distance and speed: final status

For the project owner and engineers. Date: 2026-11-15. Task
BADMINTON-PRODUCTION-READINESS-003, phase B4 (defect O4). Follows
`MOVEMENT_METRICS_REMEDIATION.md`.

## 1. Outcome

| Question | Answer |
| --- | --- |
| Are movement distance and speed reliable physical measurements? | **No.** Nothing changed in how they are computed |
| Was a new estimator wired in? | **No.** None met the four criteria; a test now fails if the estimator module is imported by product code |
| Are they labelled as experimental? | **In some places.** The player stat block on the player screens, and the limitations shown on both Coach pages. Not on the other cards and charts (section 4) |
| Can the Coach state them as established facts? | The Coach still quotes them in its answers ("Player 1 recorded 151.27 m"). Both Coach pages now show the experimental notice above or beside every answer, and the Coach context marks each value `established_fact: false`. The answer sentence itself carries no warning (section 4) |
| Status: MOVEMENT_METRICS_SAFE | **PARTIAL** |

## 2. Why they are not reliable

From the benchmark of 2026-11-13 on generated paths with known truth
(`evaluation/results/movement_smoothing.json`), unchanged:

| Estimator | Distance error at 5 cm / 15 cm of position noise | Standing still, 10 s | Criteria met (a, b, c, d) |
| --- | --- | --- | --- |
| Raw sum (**what the product computes**) | +57% / +267% | 80 m | b, c |
| Kalman smoother | 1.4% / 3.2% | 3.2 m | a, b, c. Fails d (at most 0.5 m) |
| Kalman smoother + 0.08 m hold | 2.3% / 2.6% | 0.20 m | a, c, d. Fails b (shortens a clean path by 6.1%, limit 5%) |

The criteria were fixed before scoring: (a) moving-path error at most 10% at every noise level;
(b) a clean path shortened by no more than 5%; (c) peak speed at least 80% of the truth;
(d) a still player reports at most 0.5 m per 10 s.

No real reference path exists, so nothing is known about the error on real footage beyond
"the same mechanism applies": noise only ever adds length, and the far player's positions are
noisier.

## 3. What was done this round

| Change | File |
| --- | --- |
| One declaration that `movement_distance`, `average_speed` and `maximum_speed` are EXPERIMENTAL, with the label and the limitation text | `streamlit_app/services/movement_reliability.py` (new) |
| `measurement()` carries `reliability` and a note for those three | `streamlit_app/dashboard/pillars/plain_language.py` |
| The player stat block prints "⚠ Experimental: tracking noise is known to inflate this value." under distance and average speed | `streamlit_app/dashboard/pillars/player_analytics.py` |
| The AI Coach page's standard limitations start with the notice | `streamlit_app/dashboard/components/insight_card.py` |
| The coach dashboard's "What this system does not measure" section starts with the notice | `streamlit_app/dashboard/pillars/coach_dashboard.py` |
| The Coach service's limitations start with the notice whenever the answer's players have a distance or speed value. This list is used for refused questions; the dashboard's normal answers are built by the insight engine and do not use it, which is why the two lines above were needed | `streamlit_app/services/ai_coach/limitations.py` |
| The Coach context marks each of the three `reliability: EXPERIMENTAL`, `established_fact: false` | `streamlit_app/services/ai_coach/canonical_context.py` |
| The capability registry lists movement and comparison as `EXPERIMENTAL` | `config/coach_capability_registry.json` |

No stored measurement, no analytics computation and no existing wording of a value was
changed. The values are still shown: hiding them would also hide that a player was tracked.

The notice the Coach attaches:

> Movement distance and speed are experimental estimates. Tracking noise is known to inflate
> them, and no estimator has met the accuracy criteria, so they are not reliable physical
> distances or speeds and small differences between players mean nothing.

## 4. Where the label is not shown yet

| Surface | Why not |
| --- | --- |
| Coach dashboard headline cards and comparison cards (`pillars/coach_dashboard.py`, `player_comparison.py`) | not done this round |
| Comparison chart, Performance page charts | not done this round |
| Overview and Players pages | your files |
| PDF and Markdown reports | built by `match_report_service.py` and `performance_summary_service.py`, your files |
| The sentence templates ("Player 1 recorded 151.27 m of measured movement.") | pinned by existing Coach tests; the notice is shown on the page beside the answer, not in the sentence |
| The older dashboard (port 8501) | not touched |

A reader of those surfaces still sees a distance in metres with no warning. That is why the
status is PARTIAL.

## 5. Tests

`tests/test_coach_contract.py`:

| Test | What it shows |
| --- | --- |
| 08 | the three metrics are declared experimental, and no other metric is |
| 09 | no product file imports `movement_smoothing` (the estimators that failed their criteria) |
| 10 | the Coach service limitations begin with the notice when a distance exists, and omit it when none does |
| 23 | both Coach pages, rendered from the real dashboard, show the notice |
| 11 | the player stat block labels distance and average speed, and leaves coverage and duration alone |
| 13 | in the Coach context, every movement value has `established_fact: false` |

`tests/test_movement_smoothing.py` (15, previous round) still passes.

## 6. Replacement specification

What a replacement estimator must do before it may be switched on:

1. **Meet all four criteria** above, on held-out generated paths, with parameters fixed before
   the held-out run. The two near-misses fail in opposite directions (standing still versus a
   clean path), so the likely route is a motion-state gate: decide "stationary" from the
   smoothed velocity with hysteresis, then hold only in that state.
2. **Be checked against a real reference path** on first-party footage: a player walking a
   measured line and a measured court pattern, filmed with the recording checklist. Criterion:
   distance within 10% on each, and a still player within 0.5 m per 10 s. No such footage
   exists yet.
3. **Keep the rules already tested:** only observed samples count; nothing is integrated
   across a gap, a cut or an invalid court; missing stays missing.
4. **Publish its own uncertainty** with each value, so a page can show a range, not a number.
5. **Be recorded as a change to the analytics**, with before and after values on the same
   analyses, and an owner decision, because every stored distance will change.

Until then: the current computation stays, labelled experimental.

## 7. Limits

- All evidence is synthetic.
- Court coverage and tracking duration were not assessed for noise sensitivity and are not
  labelled.
- A user who reads only the cards listed in section 4 gets no warning.

## 8. A correction made during this round

The first version of this report said every Coach answer carried the notice. A check of the
real AI Coach page showed it did not: the dashboard's answers are built by the insight engine,
which never calls the limitations function that was changed. The notice was then added to the
lists the two Coach pages render, and test 23 checks it on the rendered pages.
