# Coach Intelligence Phase 2 — Implementation Report

```
MATCH SUMMARY:              IMPLEMENTED
PLAYER JOURNEY:             EXTENDED (movement + court-position events)
SMART RECOMMENDATIONS:      EXTENDED (title, why_visible, court_heatmap mapping)
METRIC-SPECIFIC SUGGESTIONS: IMPLEMENTED (five mappings)
INTENT SPECIFICITY:         EXTENDED (six action bands)
PLAYER RESOLUTION:          REUSED (unchanged)
FOLLOW-UP CONTEXT:          REUSED (unchanged)
QUALITY HANDLING:           REUSED (unchanged)
HEATMAP INTEGRATION:        REUSED (one renderer)
LLM GROUNDING:              REUSED (deterministic-first, unchanged)

ANALYTICS MODIFIED:         0
EVIDENCE MODIFIED:          0
PIPELINE MODIFIED:          0
TRACKING MODIFIED:          0

TESTS:
existing: 3785
new:        48
total:    3833
failures:    1   (pre-existing, unrelated)

VALIDATION STATUS:          NOT_VALIDATED
```

Full suite: **3832 passed, 1 failed**, run with both dashboards stopped. The failure is
`test_interactive_dashboard.test_28` — a path-adopted analysis has no content digest
because `pipeline_service.adopt_local_path` does not hash the file. Pre-existing and
unrelated to this work.

---

## 1. §2 inspection

```
EXISTING MODULE REUSED:   match_analytics_service (event_timeline, rally_durations)
                          match_story · player_journey · coach_intelligence
                          coach_suggestions · coach_question_router
                          coach_conversation_service · report_service
                          comparability · measurement_quality
                          player_reference_resolver · player_display_service
                          visual_descriptor · rally_service · stroke_service
                          analysis_capability · trajectory_quality_service
                          court_heatmap renderer · every dashboard component

NEW MODULE REQUIRED:      none

DUPLICATION AVOIDED:      match_story_service.py    → match_story.py exists
                          player_journey_service.py → player_journey.py exists
                          coach_recommendations.py  → already exists, extended
                          a second player resolver  → the central one is reused
                          a second court boundary   → visual_descriptor owns it
```

**Nothing new was created.** Five existing services were extended. `test_32` asserts none
of them resolves a player, and `test_44` walks their ASTs for arithmetic.

## 2. Smart Match Summary (§3)

```
Players tracked          6
Timeline events          12
Rallies detected         2
Movement observations    Available
Court observations       Available
```

Availability is stated as **Available / Not available**, never as a count (`test_02`): a
count invites comparison with something, and these are presence answers. `test_04` asserts
the function contains no `/`, `*`, `sum(`, `mean(` or `round(`; `test_05` asserts it
composes `event_timeline`, `rally_service.summary` and `match_overview` rather than
counting anything itself.

## 3. Player Journey timeline (§4)

Now carries all five event types. On the live analysis, for one player:

```
RALLY_START 2 · COURT_POSITION 2 · PLAYER_MOVEMENT 57 · RALLY_END 2
CONTACT_EVENT 3 · STROKE_EVENT 2                            → 68 events
```

**One row per measured sample, none between them.** `test_10` asserts every movement row's
timestamp is in the set of actual sample timestamps — an interpolated row would place the
player somewhere nothing observed them. `test_11` bans `interpolat`, `linspace`, `range(`
and `step` from that function.

**A court-position row exists only where `visual_descriptor` names a region** (`test_12`).
The region is decided per rally window, by the service that owns the centre band and the
dominance fraction; a per-sample boundary would be a second one, and a boundary is what a
coach acts on. Samples that support no region produce **no row** — moving about is not a
position.

## 4. Recommendations (§5, §6)

Five mappings, each with the four fields the brief specifies:

```
Review Court Movement               supported_by [movement_distance]
Review Court Positioning            supported_by [court_points]
Review Longer Rally Periods         supported_by [rally_duration]
Review Detected Contact Events      supported_by [contact_events]
Review Court Movement Distribution  supported_by [movement_distance, court_points]
```

Every title and every recommendation begins with **"Review"** (`test_18`). `test_19` bans
*improve, you need to, you are weak, poor, better, stronger, weak* from the title, the
recommendation and the `why_visible` line together. `test_21` asserts each named
measurement is actually available for that player, so `supported_by` cannot list something
absent.

## 5. Withheld concepts (§7)

Raised from the drill level to the **concept** level, which is the more useful statement:

```
Footwork Quality    NOT_MEASURED   The current analysis does not measure footwork
                                   quality. Movement distance measures how far a track
                                   moved, not how well it moved.
Technique Quality   NOT_MEASURED   …nothing in this pipeline observes stroke mechanics.
Stamina             NOT_MEASURED   …rally duration measures how long a rally lasted, not
                                   what it cost a player.
Tactical Quality    NOT_MEASURED
Playing Ability     NOT_MEASURED
```

`test_25` asserts every reason describes **the system**, never the player: "the current
analysis does not measure X" rather than "X could not be assessed", which would hint that
an assessment was attempted. `test_23` asserts none is reported as zero.

## 6. Intent-specific actions (§8)

Six bands, most specific first, matching every example in the brief:

```
Show Aarav's movement distance   → PLAYER_METRIC      Heatmap · Journey · Movement Measurements
Compare Aarav and Veer           → COMPARISON_METRIC  Movement Distance · Court Coverage · Both Heatmaps
What happened in the match?      → MATCH_ANALYSIS     Match Story · Rally Timeline · Match Summary
Show the rallies                 → RALLY_ANALYSIS     Rally Timeline · Longest Rally · Contact Events
```

Two resolved players is a comparison however the question was phrased (`test_28`). Every
action names a section that exists in `NAV.KEYS` (`test_29`) — an action pointing at a
missing view is a dead end wearing the styling of a working one. The band is derived from
the **already-decided** intent and level, never by re-reading the question (`test_31`); a
second read would eventually disagree with the first.

## 7. Dashboard (§11)

Fifteen sections, verified in order against the live analysis (`test_42`):

```
🧠 AI Badminton Coach → 🧠 Match summary → AI Coach insights → Player overview
→ Player comparison → 📖 Match story → 👤 Player journey → 🗺 Court heatmap
→ Movement insights → Stroke summary → Rally summary → 💡 Smart review suggestions
→ 📊 Available measurements → 💬 Ask your AI Coach → ⚠️ What this system does not measure
```

All eleven deep pages remain and render (`test_41`, `test_43`).

## 8. Bugs discovered

**A heading collision, caught by the order check.** The header's field label read
"📊 Available measurements" while listing which metric *types* this pipeline can produce —
not what is available for anyone. §11 then gave that exact phrase to a new per-player
section, and the order assertion matched the header first.

The header's label was the inaccurate one, so it became **"Measurable metrics"**. Two
different facts had been sharing one phrase.

## 9. Existing tests modified

```
Test:                test_coach_dashboard_unified.test_14 (header fields)
Reason:              the header field was renamed from "Available measurements" to
                     "Measurable metrics" — see §8 above.
Guarantee preserved: the header must still state players, metrics, model and status; the
                     assertion checks the same four fields under the corrected name.

Tests:               SECTIONS in test_coach_dashboard_unified and test_coach_intelligence;
                     the order tuple in test_coach_intelligence_phase.test_33
Reason:              §11 renames three sections (Match overview → Match summary, Coach
                     recommendations → Smart review suggestions, Data limitations → What
                     this system does not measure) and adds Available measurements.
Guarantee preserved: every section previously asserted is still asserted, in the new
                     order, plus the addition. All three remain full-order checks, so a
                     section going missing or moving still fails.
```

Five briefs have now specified five Overview layouts. Each change has been a reorder or a
rename, never a removal.

## 10. Known limitations

- **57 movement rows per player** is complete and unreadable, so the journey view caps the
  displayed rows and states how many were omitted. The service returns all of them.
- **Court-position events are per rally window**, not per transition. "Aarav enters the
  back court at 00:02" would need a per-sample boundary that only `visual_descriptor` may
  own and which it exposes only over a set of points.
- **Stroke names remain inactive**; the rally winner remains `NOT_IMPLEMENTED`.
- Nothing is validated against independent ground truth.

## 11. Features intentionally withheld

| Withheld | Why |
|---|---|
| Footwork, technique, stamina, tactical quality, playing ability | not measured; the measurements that exist do not measure them |
| Rally winner | no layer observes a point outcome |
| Named stroke counts | every stroke name INACTIVE, five activation conditions unmet |
| Average rally duration | no analytics layer publishes a mean |
| Any overall or composite score | every summary figure is a count of something written by a layer |
