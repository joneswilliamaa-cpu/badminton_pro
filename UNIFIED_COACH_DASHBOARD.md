# Unified AI Coach Dashboard — Acceptance

```
UNIFIED AI COACH DASHBOARD:      IMPLEMENTED
PLAYER OVERVIEW CARDS:           IMPLEMENTED
AI COACH INSIGHTS:               IMPLEMENTED
INTERACTIVE AI CHAT:             IMPLEMENTED
COURT HEATMAP INTEGRATION:       IMPLEMENTED
PLAYER COMPARISON UI:            IMPLEMENTED
QUALITY-AWARE METRICS:           IMPLEMENTED
PLAYER DISPLAY LABELS:           IMPLEMENTED
QWEN2.5-1.5B-INSTRUCT ONLY:      VERIFIED

ANALYTICS MODIFIED:              0
EVIDENCE MODIFIED:               0
TRACKING PIPELINE MODIFIED:      0

CROSS-VIDEO ISOLATION:           PASS
NUMERIC GROUNDING:               PASS
METRIC ATTRIBUTION:              PASS

VALIDATION STATUS:               NOT_VALIDATED
```

---

## What was added

One module — `streamlit_app/dashboard/pillars/coach_dashboard.py` (352 lines) — and the
existing 🏠 Overview section now renders it. Nothing was replaced: Performance, Players,
Compare, Analytics and AI Coach are untouched and still work, so the unified page can
summarise them without ever contradicting one.

The nine sections, in the brief's order:

```
🧠 AI Badminton Coach   players · available measurements · model · status
🏸 Match Overview       video · players tracked · measurements available · court positions
👥 Player Overview      one card per track, with View Player →
🧠 AI Coach Insights    movement · speed · court coverage · data availability
🗺 Court Movement       the real badminton court, with a player filter
⚖️ Player Comparison    measured bars + the engine's own sentences
💬 Ask Your AI Coach    suggestions + a question, through the existing coach chain
📊 Measurement quality  DIAGNOSTIC ONLY, stated rather than graded
ℹ️ About / 🔬 Advanced   both collapsed
```

Verified rendering in the browser and through `AppTest`: all nine present, in that order.

## The design constraint

**This module may arrange and nothing else.** A summary page is the easiest place in a
product for a second implementation to grow — it needs "just the headline number", so
somebody computes one; it needs "a short version of the comparison", so somebody phrases
one. Then two screens disagree and neither is obviously wrong.

So the tests are mostly about what the page must *not* contain:

- **No arithmetic on a measured value** (`test_01`): no `round(`, no `:.2f`, no `* 100`,
  no `/ len(`. The one `sum(...)` counts cells that carry a value — checked on the parsed
  expression, so it must sum the literal `1`, never a measurement (`test_02`).
- **No name resolution** (`test_03`) — it reads `ctx["labels"]` and `ctx["player_labels"]`.
- **No comparison sentence of its own** (`test_04`) — `CI.comparison_lines` only, and the
  words "better", "worse", "stronger" appear nowhere in that block.
- **No second player card** (`test_05`) — it calls `PA.player_block`, the same component
  the Players screen uses. A second card would eventually round a number differently.
- **No second heatmap** (`test_06`) — it calls `CT.render`; no `Histogram2d`, no
  `add_shape`, no `court_points(`.
- **No pipeline import** (`test_07`).

And one about what it must *not* become: `test_11` asserts all six sections still render
and all five deep view modules still exist. A page that quietly replaced the Players
screen would pass every "does it render" test and still be wrong.

## The insight cards use the engine's ranking language

> "Among the compared tracks, Player 4 recorded the largest measured movement distance at
> 65.68 m." · "This ranking includes only tracks with available measurements and does not
> represent overall player performance." · "Excluded: Player 5, Player 6."

That is `report_service.quality_ranking(..., among_available_only=True)` verbatim, with
only the player name relabelled. It is the phrasing sanctioned to say who recorded the
most of something without saying who is better, and the exclusions and the caveat travel
with it (`test_23`, `test_26`).

## Missing is still not zero

The brief asks for card-sized wording, and the distinction survives the shortening:

| Status | On a card | Why it matters |
|---|---|---|
| `MISSING` | **Not measured** | it was not produced for this video |
| `UNAVAILABLE` | **Not available in this analysis** | the pipeline does not measure it at all |

`test_19` asserts the two stay different strings; `test_20` asserts no short form contains
a `0` or is a raw status code; `test_21`/`test_22` assert a missing metric never renders as
zero while a *measured* zero still shows.

## The heatmap selector

Shows display labels — `All players`, `👤 Player 1`, … — and resolves each back through
`ctx["tracks"]` to a track id before filtering. The label is never the key (`test_28`),
and the legend gets the display names through `PLR.court_names` (`test_29`).

## The chat

Goes through `ai_coach.coach` and renders `response["sentences"]` whichever path produced
them. The section contains no reference to `validation`, `rejected_text`,
`safe_to_display` or `model_used` (`test_37`), so there is no branch that *could* print a
verification error. Only Qwen2.5-1.5B-Instruct is named (`test_38`), and an absent model
leaves every measurement and report working (`test_39`).

The model receives the display name **with** its track id (`test_40`).

## Quality

`DIAGNOSTIC_ONLY`, reported as-is. No LOW/MEDIUM/HIGH — `test_41` asserts those bands
appear nowhere, because no threshold has been approved by a named authority and inventing
one is the most misleading thing this page could do.

## Header

Players, available measurements, model, status. **No digest, no quantization, no path** —
`test_15` asserts the header block contains none of them. A hash does not help a reader
decide whether to trust a sentence; it stays in Advanced Details.

## One drift I introduced and corrected

I wrote the four headline cards in sentence case ("Players tracked"), which broke
`test_coach_dashboard.test_69` — the app uses Title Case for card labels everywhere else.
I restored the casing rather than repointing the test: the test was right and the drift
was mine.

## Tests

```
Existing                                            3421
New in src/tests/test_coach_dashboard_unified.py      52
Total                                               3473
Failures                                               1   (pre-existing, unrelated)
```

The remaining failure is `test_interactive_dashboard.test_28` — a path-adopted analysis on
disk has no content digest. Unchanged, diagnosed in `BADMINTON_COURT_HEATMAP.md`, and the
fix belongs in `pipeline_service.adopt_local_path`.

## Nothing else changed

`test_50` renders the whole page and compares every bundle's cells before and after.
`test_51` asserts the bundles are `player_performance_service.all_bundles` output.
`test_52` asserts evidence ids, track ids and statuses are exactly as before — and that
nothing claims `VALIDATED`, because nothing is.
