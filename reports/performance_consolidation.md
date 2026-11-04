# Performance consolidation

Four retired screens' useful content now lives in one Performance workspace. Their routes
stay registered and hidden, the sidebar is unchanged, and no ML component was touched.

---

## 1. Old pages audited

| Page | What it was | Data it describes |
|---|---|---|
| Analytics | thin view over `pillars/match_analytics` — heatmap, zones, movement timeline | this video |
| Performance (old) | thin view over `pillars/movement_analysis` — court activity, path, speed | this video |
| Journey | `player_journey.build()` — entry cards, event timeline, court positions | this video |
| Match Story | `match_story.build()` — sourced chronology plus narrative sections | this video |
| Analyst | ten-tab research workspace | **ShuttleSet22 held-out corpus** |

Full audit with the keep/merge table: `reports/performance_consolidation_audit.md`.

### The finding that shaped the work

**The Analyst page does not describe the uploaded video.** It loads
`artifacts/shuttleset22/20260916T045933Z/dataset/test.jsonl`, and its own loader says
*"Held-out records from the official run. Not live video."*

Transplanting its stroke tendencies or confidence bands would have put a research
dataset's numbers under a heading about the user's match — the exact failure Phase 10
forbids. So **none of its numbers moved.** The Insights section offers the same *kind* of
observation, computed from this analysis.

---

## 2. Content retained

| From | Now in |
|---|---|
| Analytics heatmap, zones, movement timeline | Player Journey (via the existing `movement_analysis` pillar) |
| Old Performance court activity, path, speed | Player Journey — same pillar, one section instead of two |
| Journey per-player cards and court positions | Player Journey |
| Match Story chronology | Match Timeline |
| Match Story `describes_not_judges` rule | Insights |
| Analyst's *shape* of analysis | Insights, recomputed from this video |

## 3. Content removed as redundant

| Dropped | Why |
|---|---|
| Analytics coach observations | `pillars/coach_dashboard` already shows these on Overview; AI Coach owns interpretation |
| Analytics comparison picker | duplicates the Compare page |
| Journey / Story advanced-details drawers | internal identifiers; excluded from production surfaces |
| Match Story narrative sections | prose restating numbers shown elsewhere |
| Analyst predictions, corrections, audit, governance, model comparison | research workflow over a research corpus |
| Journey's own event timeline | merged with Match Story's chronology — one timeline, not two |

---

## 4. New Performance structure

```
Match summary      contacts · strokes · rallies · duration · players · span
Player performance side-by-side, per player: contacts, strokes, rallies, mix
Stroke analysis    distribution + per-player comparison, with display filters
Rally performance  durations, strokes/rally, compact sequences
Player journey     court activity, movement path, speed  (movement_analysis pillar)
Match timeline     rally boundaries and strokes, in time order
Insights           measurements, and derived observations labelled as such
```

All computation lives in `streamlit_app/services/performance_summary_service.py`; the
view renders. Three rules are enforced there:

- **Absence is not zero.** Each section returns `available: False` with a reason when its
  data does not exist. "Stroke data unavailable" and "0 strokes" are different claims.
- **Identity is not claimed.** Whatever label the pipeline resolved is passed through
  unchanged, and `identity_basis` records that it is a court side or local track id,
  *not a person*.
- **A derived reading is labelled.** Counting smashes is a measurement; characterising a
  player is not. Anything that is not a direct count carries
  `kind: DERIVED_OBSERVATION` plus its derivation.

Every figure carries a provenance: `DETECTED`, `PREDICTED`, `DERIVED` or `GROUND_TRUTH`.

### Duplication avoided

Performance points at the page that owns each kind of detail, and a test now checks
**both** pointers — checking only one let the Rallies pointer be deleted with nothing
noticing, which is how a summary page drifts into a duplicate.

---

## 5. Tests

**New: `src/tests/test_performance_consolidation.py` — 16 passed, 0 failed.**

Covers the nine areas Phase 12 names, plus provenance, consolidation and
no-model-in-the-view.

| module | result |
|---|---|
| `test_performance_consolidation` | **16 / 0** |
| `test_production_dashboard` | 18 / 0 |
| `test_contact_stroke_dashboard` | 50 / 0 |
| `test_stroke_rally_dashboard` | 58 / 0 |
| `test_streamlit_dashboard` | 110 / 0 |
| `test_video_analysis_workflow` | 34 / 0 |
| `test_dashboard_pillars` | 50 / 1 |

**Pre-existing failures, none caused by this work:**

- `test_dashboard_pillars.test_44` — renders the (hidden, still routable) Analytics page
  and expects "measured position samples". The analysis last on disk is a WhatsApp clip
  whose court positions are `DATA_UNAVAILABLE`, so the phrase never appears.
  `analytics.py` and the pillars are unmodified.
- `test_coach_dashboard.test_16` — same root cause on the Players page.

---

## 6. Mutation results

**10 injected regressions, 10 killed, 0 survived**, all sources restored byte-identical.

| # | Mutation | Caught by |
|---|---|---|
| 1 | Performance removed from navigation | `test_14` |
| 2 | a hidden route deleted | `test_15` |
| 3 | old Analytics back in navigation | `test_14` |
| 4 | old Journey back in navigation | `test_14` |
| 5 | fake player identity displayed | `test_09` |
| 6 | validation accuracy shown as this video's | `test_10` |
| 7 | missing stroke data no longer reports absence | `test_08` |
| 8 | missing rally data reports zeros | `test_07` |
| 9 | per-event table duplicated onto Performance | `test_13` |
| 10 | rally detail pointer removed | `test_13` |

Mutation 10 survived the first run and exposed a real weakness in `test_13`, which is now
stricter.

---

## 7. Render verification

| state | result |
|---|---|
| empty | renders, shows the empty state, no section headers |
| loaded | renders, 7 sections, no duplicates |
| no players | renders, 7 sections, movement reports its own absence |

No traceback, no `NaN`, no research banner, no obsolete classifier warning, no taxonomy
language, no evidence identifiers in any state.

Notably, the analysis currently on disk produces **no contacts, strokes or rallies**, so
every event section reports its own absence rather than zeros. That is the partial-data
path working on real data rather than on a fixture.

---

## 8. Remaining limitations

- **No live analysis with events was available to render against.** The service was
  exercised against representative data and the page against a real analysis that
  happens to contain no events. The populated event path is covered by tests, not by a
  screenshot.
- **Shuttle interaction per player is not shown.** The contact/stroke result carries
  contacts and strokes per side, not per-player shuttle statistics. It is absent rather
  than estimated.
- **The movement pillar keeps its "Developer and research view" drawer.** It is
  collapsed and shared with the Players page; removing it would change a working
  component beyond this brief's scope.
- **Rally winner is still absent.** No layer in this pipeline observes a point outcome.
- **Player identity remains a court side or local track id.** Performance displays
  whatever the resolver supplies and never upgrades it into a name.
