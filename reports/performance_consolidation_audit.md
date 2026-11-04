# Performance consolidation — audit of the four retired pages

Phase 1. Nothing is deleted; this records what each page holds and what should move.

---

## The finding that shapes the whole task

**The Analyst page does not describe the uploaded video.** It reads
`artifacts/shuttleset22/20260916T045933Z/dataset/test.jsonl` — the held-out ShuttleSet22
research corpus — and its own loader says so: *"Held-out records from the official run.
Not live video."*

Its stroke tendencies, confidence bands, correction workflow and comparison tables are
therefore statements about a **different dataset**. Moving them onto Performance would
put research-corpus numbers under a heading about the user's match, which is the exact
failure the brief forbids in Phase 10.

So Phase 4 is satisfied by rebuilding the *kinds* of observation it offered — stroke
tendencies, contact statistics, rally patterns — **from this video's own analysis**, and
by not transplanting a single one of its numbers.

---

## Page by page

### Analytics (`views/analytics.py`, 41 lines)

A thin view over `pillars/match_analytics`: a player picker, an optional comparison
picker, and the pillar. The pillar draws the court heatmap, measured zones, the movement
timeline and the coach's observations.

### Performance, as it stands (`views/performance.py`, 38 lines)

A thin view over `pillars/movement_analysis`: a player multiselect and the pillar (court
activity, movement path, speed over time).

### Journey (`views/journey.py`, 108 lines)

`player_journey.build()` per player: titled entries with metric cards, a timeline of
landmarks plus a capped number of movement observations, and the shared court renderer
filtered to one player. Carries an explicit `no_invented_events` caption.

### Match Story (`views/story.py`, 61 lines)

`match_story.build()`: a `chronology` of `(clock, sentence, component)` entries and a set
of narrative `sections`. Carries `every_sentence_has_a_source` and `describes_not_judges`.

### Analyst (`views/stroke_analyst.py`, 472 lines)

Ten tabs over ShuttleSet22 held-out records: predictions, corrections, rallies,
analytics, timeline, comparison, data quality, export, audit, governance. Research
workspace, research data.

---

## Decision table

| Old Page | Section | Keep | Merge Into | Reason |
|---|---|---|---|---|
| Analytics | Court heatmap + measured zones | Yes | Performance → Player Journey | The court view is the one place movement becomes legible. |
| Analytics | Movement timeline | Yes | Performance → Player Journey | Complements the heatmap; same pillar. |
| Analytics | Coach observations | No | — | `pillars/coach_dashboard` already surfaces these on Overview, and AI Coach owns interpretation. |
| Analytics | Player / comparison pickers | Partly | Performance → Player Journey | One player selector for the whole journey section; the comparison picker duplicates the Compare page. |
| Performance | `movement_analysis` pillar | Yes | stays | Court activity, path and speed. The existing content of the page. |
| Journey | Per-player entry cards | Yes | Performance → Player Journey | Real measured cards with availability status. |
| Journey | Event timeline | Merge | Performance → Match Timeline | Overlaps Match Story's chronology; one timeline, not two. |
| Journey | Court positions renderer | Yes | Performance → Player Journey | The same shared renderer, filtered to the selected player. |
| Journey | Advanced-details drawer | No | — | Internal identifiers; Phase 16 of the cleanup brief excludes debug surfaces. |
| Match Story | Chronology | Yes | Performance → Match Timeline | This is the timeline the brief asks for, already sourced per sentence. |
| Match Story | Narrative sections | No | — | Prose restating numbers shown elsewhere; AI Coach is the narrative layer. |
| Match Story | `describes_not_judges` caption | Yes | Performance → Insights | The rule the Insights section must obey. |
| Analyst | Predictions / corrections / audit / governance | No | — | Research workflow over a research corpus, not this video. |
| Analyst | Stroke distribution, confidence bands | Rebuild | Performance → Stroke Analysis | The *shape* is useful; the numbers must come from this video. |
| Analyst | Rally grouping | No | — | The Rallies page and the rally segmenter already own this. |
| Analyst | Model comparison (B-10 vs B-5) | No | — | Model validation, not video analysis. Phase 10 forbids showing it as this video's. |

---

## What Performance must NOT duplicate

| Lives on | Performance shows |
|---|---|
| Contact & Stroke — full event table, per-event inspection | counts and distribution only |
| Rallies — rally detail, sequences, jump-to-video | durations, strokes-per-rally, compact sequences |
| Players — per-player deep dive | side-by-side comparison |
| Reports — exports | nothing; Performance exports nothing |

---

## Dependencies and test coverage

| Page | Services it needs | Tests that touch it |
|---|---|---|
| Analytics | `pillars/match_analytics` | `test_dashboard_pillars` 38, 39, 40 |
| Performance | `pillars/movement_analysis` | `test_dashboard_pillars` 38, 40, 41; `test_production_dashboard` |
| Journey | `player_journey`, court renderer | `test_rally_story_stroke` |
| Match Story | `match_story` | `test_rally_story_stroke` |
| Analyst | `stroke_review_service` | `test_stroke_analyst_dashboard` (52) |

All five routes stay registered and hidden. Their tests must keep passing untouched.

---

## Unavailable metrics, recorded rather than filled

- **Shuttle interaction per player** — the contact/stroke result carries contacts and
  strokes per side, not per-player shuttle statistics. Shown only where present.
- **Player identity** — the pipeline resolves a court side or a local track id. Neither
  is a person. Performance uses whatever the context's label resolver supplies and makes
  no identity claim beyond it.
- **Rally winner** — no layer in this pipeline observes a point outcome.
