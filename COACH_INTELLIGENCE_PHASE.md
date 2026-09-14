# Intelligent AI Badminton Coach Dashboard — Implementation Report

```
MATCH STORY ENGINE:               REUSED + EXTENDED
PLAYER JOURNEY VIEW:              IMPLEMENTED (previous phase, unchanged)
SMART COACH RECOMMENDATIONS:      IMPLEMENTED
METRIC-SPECIFIC SUGGESTIONS:      IMPLEMENTED
INTENT SPECIFICITY ENGINE:        IMPLEMENTED (five levels added)

RALLY ANALYTICS:                  IMPLEMENTED
RALLY WINNER:                     NOT MEASURED
STROKE TAXONOMY:                  DISPLAYED
STROKE CLASSIFICATION:            INACTIVE / POLICY-GATED

HEATMAP INTEGRATION:              REUSED
PLAYER RESOLUTION:                REUSED
DETERMINISTIC GROUNDING:          PASS
LLM CLAIM VALIDATION:             PASS

ANALYTICS MODIFIED:               0
EVIDENCE MODIFIED:                0
PIPELINE MODIFIED:                0

VALIDATION STATUS:                NOT_VALIDATED
```

> The brief's closing line — "Important principle for the whole implementation:" — arrived
> with nothing after it. I implemented against the principle the rest of the document
> makes explicit: consume existing measurements, show unavailable rather than synthesise,
> and never let the dashboard become an analytics engine.

---

## 1. Existing services reused

`§1` required inspection first. Most of this brief was delivered in the two previous
phases; this one adds what was genuinely missing.

| Reused, not rebuilt | Where |
|---|---|
| Rally segmentation, contact detection, shot classification, shot features | `src/components/` |
| Event timeline, published rally durations | `match_analytics_service` |
| **Movement timeline** (57 samples/player, no interpolation, no smoothing) | `player_performance_service.movement_timeline` |
| **Court region rule** (centre band, dominance fraction, minimum samples) | `visual_descriptor.describe` |
| Heatmap renderer, player resolver, label map, report engine, quality, comparability | unchanged |

**No new service was created this phase.** Five existing ones were extended:
`match_story`, `intent_specificity`, `coach_recommendations`, `coach_suggestions`,
`coach_question_router`. The brief names `match_story_service.py`,
`player_journey_service.py` and `coach_recommendations.py`; the first two already exist as
`match_story.py` and `player_journey.py`, and creating the named files would have produced
two modules per job.

Per `§23`, every one is a **COMPOSER**, **ROUTER** or **FORMATTER**. `test_37` walks their
ASTs and fails on multiplication, division or exponentiation.

## 2. New dashboard services created

None. The work was five extensions and one Overview reorder.

## 3. Movement events in the match story (`§2`)

The story now carries `PLAYER_MOVEMENT` events, which it previously declared and never
emitted:

```
00:00.0  TRACKING_STARTED   Player tracking started.
00:00.2  RALLY_STARTED      Rally 1 was detected.
00:00.2  PLAYER_MOVEMENT    Aarav's tracked positions during rally 1 were mostly in the back-court area.
00:00.2  PLAYER_MOVEMENT    Player 3's tracked positions during rally 1 were mostly in the front-court area.
00:02.5  RALLY_ENDED        The rally ended.
00:03.2  RALLY_STARTED      Rally 2 was detected.
…                           19 events in total
```

Two decisions worth stating:

**The window comes from the rally, not from a chosen length.** A sliding window would need
a duration, and that duration would be an invented parameter deciding which movements
appear at all. `test_03` bans `window_size`, `WINDOW`, `step=` and `chunk` from that
function.

**The region comes from `visual_descriptor.describe`.** It owns the centre band, the
dominance fraction and the minimum sample count. `test_02` bans `COURT_LENGTH_M`,
`CENTER_BAND` and bare fractions from the function, because a second boundary is exactly
the thing a coach would act on. A window whose samples support no named region produces
**no event** — silence is the honest output when a player did not settle.

**A bug worth recording:** court points are timestamped and rallies carry both frames and
seconds. My first cut filtered points by `frame_index`, which points do not have, so the
story silently produced zero movement events. `test_05` pins the unit.

## 4. Five specificity levels (`§7`)

```
How did the match go?                      → MATCH              → match_summary
How did Aarav perform?                     → PLAYER             → player_summary, movement,
                                                                  court_coverage, rallies,
                                                                  available_measurements, limitations
Show Aarav's movement.                     → ANALYTICS_CATEGORY → category_report
Show Aarav's movement distance.            → METRIC             → metric_report
What was Aarav's maximum measured speed?   → METRIC             → metric_report
What happened in Rally 2?                  → SPECIFIC_EVENT     → event_report
```

Narrowest wins: a question naming a metric also mentions its category, and answering the
category would bury what was actually asked (`test_12`).

`has_player` comes from **the resolver**, not from a second guess at which words look like
names, and the level is decided after resolution so it can (`test_13`).

**One ordering bug my own test caught:** an explicit match cue lost to the player fallback,
so "How did the match go?" was classified `PLAYER` whenever a player happened to be
resolvable. It now beats the fallback — a match question answered about one player answers
a question nobody asked.

## 5. Recommendations with visible evidence (`§5`, `§6`)

Four measurement-keyed reviews, each carrying its basis:

```
Review the movement timeline and court heatmap…        supported_by: [movement_distance]
Review the court heatmap to see which court areas…     supported_by: [court_points]
Review the rally timeline to examine the duration…     supported_by: [rally_duration]
Review detected contact events within each rally.      supported_by: [contact_events]
```

Every one begins with **"Review"** (`test_22` asserts it) and none contains *improve,
weak, poor, better, should*. A recommendation with no supporting measurement is not
produced (`test_21`) rather than replaced by a generic drill.

`available_evidence` reads from the services that own each answer — the report formatter
for metrics, the rally and contact services for events — so this layer never decides what
"available" means (`test_26`).

**Withheld drills are named, with the measurement each would need:**

```
footwork drills      footwork quality is not measured; movement distance is not it
endurance training   endurance is not measured; rally duration is not it
smash drills         stroke classification is inactive, so no smash is identified
```

The UI shows "Why am I seeing this?" inline (`test_25`), because a recommendation whose
basis is hidden is indistinguishable from an opinion.

## 6. Suggestion gating (`§17`)

Measured on the live analysis:

```
offers a smash question?   False   (stroke classification inactive)
offers a winner question?  False   (never — no footage would make it answerable)
offers a rally question?   True    (2 rallies detected)
```

The winner question is not gated on thin data. It is never offered at all, because the
measurement does not exist in this pipeline and no video would supply it.

## 7. Specific-event answers (`§9`)

```
What happened in Rally 2?
  Rally 2 lasted 6.8 s.
  3 contact events were detected during this rally.
  No rally winner measurement is available.
  A contact candidate is never called a smash, drop, clear or drive.

What happened in Rally 1?
  Rally 1 lasted 2.3 s.
  0 contact events were detected during this rally.        ← a real measured zero

What happened in Rally 9?
  Rally 9 is not present in this analysis. 2 rallies were detected.
```

Rally 1's zero is a measurement: the rally has a bounded window and no contact fell inside
it. An *unbounded* rally reports no count at all.

## 8. Overview order (`§15`)

Verified rendering in order against the live analysis (`test_33`):

```
🧠 AI Badminton Coach → AI Coach insights → Player overview → Player comparison
→ Match story → Player journey → Court heatmap → Movement insights
→ Stroke summary → Rally summary → Coach recommendations → Ask your AI Coach
→ Data limitations → Measurement quality · About · Advanced Details
```

Previews are slices of the same service output, never a second rendering (`test_35`). All
ten deep pages remain (`test_34`).

## 9. Known limitations

- **Stroke names remain unavailable**, blocked twice: by policy (all nine INACTIVE, needing
  ground truth plus an authority) and by inputs (no trajectory support on any frame).
- **Rally winner is not a data gap.** Nothing observes point outcomes.
- **Movement events are per rally, not per transition.** "Aarav enters the back court at
  00:02" would need a per-sample region boundary, which only `visual_descriptor` may own
  and which it exposes only over a set of points. The rally-windowed form is what the
  existing rule supports.
- **Rally-specific court positions do not exist**, so no rally heatmap is offered.
- Nothing is validated against independent ground truth.

## 10. Features intentionally unavailable

| Feature | Why |
|---|---|
| Named stroke counts | every stroke name INACTIVE; five activation conditions unmet |
| Rally winner | no layer observes a point outcome |
| Average rally duration | no analytics layer publishes a mean |
| Footwork / endurance / stroke drills | the measurements do not measure those qualities |
| Ability, fitness, technique, tactics answers | refused at `INTENT`, before any model |

## 11. Tests

```
existing:       3745
new:              40
total:          3785
failures:          1
pre-existing:      1
```

Full suite: **3784 passed, 1 failed**, run with both dashboards stopped. The one failure
is `test_interactive_dashboard.test_28` — a path-adopted analysis has no content digest
because `pipeline_service.adopt_local_path` does not hash the file. Pre-existing,
unrelated to this work, and open by decision.

Covering `§22`'s groups: match story (8), specificity (7), event answers (4),
recommendations (7), suggestion gating (5), dashboard (5), architecture (4).

**Two existing assertions were superseded**, both by §15's reorder:

```
Tests:               test_coach_dashboard_unified.SECTIONS (test_09)
                     test_coach_intelligence.SECTIONS (test_46)
Reason:              §15 specifies a different Overview order — insights second, the event
                     summaries and recommendations after movement — and adds five
                     sections. An order these tests pinned before this brief existed.
Guarantee preserved: every section either previously asserted is still asserted, in the
                     new order, plus the five additions. Both remain full-order checks
                     over a longer list, so a section going missing or moving still fails.
```

Three briefs have now specified three Overview orders. Each change has been a reorder of
the requirement, never a relaxation: no section has been dropped from either list.

The other neighbouring modules were re-run and are unchanged: `rally_story_stroke` 48/48,
`stroke_rally_dashboard` 58/58, `coach_conversation` 63/63.
