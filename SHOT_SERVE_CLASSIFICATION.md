# Shot & Serve Classification Dashboard — Implementation Report

```
SHOT CLASSIFICATION:      REUSED (src/components/shot_classification.py)
SERVE CLASSIFICATION:     REUSED — one label declared, none active
PLAYER SHOT ANALYSIS:     IMPLEMENTED
PLAYER SERVE ANALYSIS:    IMPLEMENTED
MATCH SHOT ANALYSIS:      IMPLEMENTED (no totals — none published)
MATCH SERVE ANALYSIS:     IMPLEMENTED (no totals — none published)
SHOT CANDIDATE SUPPORT:   IMPLEMENTED
PLAYER ATTRIBUTION:       UNAVAILABLE — refusal path is the only reachable one
INPUT CAPABILITY:         IMPLEMENTED
AI COACH ROUTING:         IMPLEMENTED (SHOT / SERVE / SHOT_CANDIDATE)
CHART SUPPORT:            WITHHELD — no measured counts exist to chart

ANALYTICS MODIFIED:       0
EVIDENCE MODIFIED:        0
PIPELINE MODIFIED:        0
TRACKING MODIFIED:        0

TESTS:
existing: 3833
new:        42
total:    3875
failures:    1   (pre-existing, unrelated)

VALIDATION STATUS:        NOT_VALIDATED
```

Full suite: **3874 passed, 1 failed**, run with both dashboards stopped. The failure is
`test_interactive_dashboard.test_28` — a path-adopted analysis has no content digest
because `pipeline_service.adopt_local_path` does not hash the file. Pre-existing and
unrelated to this work.

---

## 1. §2 inspection

```
EXISTING CLASSIFICATION ENGINE:  src/components/shot_classification.py
                                 (+ shot_features, contact_detection,
                                    contact_event_segmentation, rally_segmentation)

ACTIVE SHOT LABELS:              SHOT_CANDIDATE          (exactly one)

INACTIVE SHOT LABELS:            CLEAR · DROP · SMASH · DRIVE · LIFT · NET_SHOT
                                 · DEFENCE               (level 3)
                                 DEFENSIVE · OFFENSIVE · OVERHEAD · UNDERHAND
                                 · NET_AREA              (level 2)
                                 FOREHAND · BACKHAND     (level 4, BLOCKED)

SERVE LABELS:                    SERVE — one label, INACTIVE.
                                 HIGH_SERVE, LOW_SERVE and FLICK_SERVE are
                                 NOT DECLARED ANYWHERE in the taxonomy.

CONTACT INPUT AVAILABILITY:      3 events (2 inferred, 1 ambiguous) in 300 frames
TRAJECTORY INPUT AVAILABILITY:   0 / 300 frames
```

No classification logic was duplicated. One new view was added; the taxonomy is now read
from the file rather than restated.

## 2. A defect in my own earlier work

**`stroke_service` was declaring three labels the taxonomy has never contained.**

An earlier phase hardcoded nine names — including `HIGH_SERVE`, `LOW_SERVE` and
`FLICK_SERVE` — and displayed all nine as `INACTIVE`. The taxonomy declares none of those
three. It also declares `SERVE` and `DEFENCE`, which the hardcoded list omitted.

That mattered beyond tidiness. **INACTIVE means "declared, awaiting activation"** — it
tells a reader the system is one approval away from counting flick serves. Those three
labels are not in the vocabulary at all, which is a weaker and different state.

The list now comes from `SHOT_LABEL_TAXONOMY.json`, and a label a brief asks about that
the file does not contain is reported as **`NOT_DECLARED`**:

```
SHOT CLASSIFICATION            SERVE ANALYSIS
  Clear      —  INACTIVE         Serve        —  INACTIVE
  Drop       —  INACTIVE         High Serve   —  NOT_DECLARED
  Smash      —  INACTIVE         Low Serve    —  NOT_DECLARED
  Drive      —  INACTIVE         Flick Serve  —  NOT_DECLARED
  Lift       —  INACTIVE
  Net Shot   —  INACTIVE
  Defence    —  INACTIVE
```

`test_01` asserts every name the service reports is in the file; `test_04` asserts the
three subtypes are absent from the file and reported as `NOT_DECLARED`.

## 3. Player attribution is unavailable, and that is the only reachable path

Measured across all 300 frames of the live analysis:

```
contact_event_attribution.status:   UNAVAILABLE ×298 · AMBIGUOUS ×2 · AVAILABLE ×0
```

So no shot event is assigned to a player, ever, on this footage. The page shows the
refusal instead:

> Shot event attribution is not available for this analysis, so no shot event is assigned
> to a player.
> A shot event is never attributed to the nearest player, the last player to move, or the
> player whose racket was closest.

`test_18` asserts the rendered page never contains "hit a smash", "played a smash",
"hit a drop" or "served a".

## 4. Shot candidates are counted and never categorised

Two candidates on the live analysis. They are reported as a count with what they are not:

> A shot candidate means an event record satisfied the feature contract. It is not a
> smash, a drop, a clear, a drive, a lift or a net shot, and it is never mapped into one.

`test_13` scans the service and the view for `SHOT_CANDIDATE:`, `candidate_to_`,
`as_smash`, `as_stroke` and `CANDIDATE_MAP` — a mapping that produces nothing today still
produces something the first time the data changes.

## 5. No match totals

No analytics layer publishes a per-category match total, so none is shown:

> Match total not available from current analytics. No analytics layer publishes a
> per-category match total, and adding two players' counts inside the dashboard would
> produce a figure no measurement layer stands behind.

Every per-player cell carries **the category's** state, not a zero (`test_21`) — a
per-player 0 would imply the classifier ran for that player and found none.

## 6. No charts

Every category is inactive, so there is nothing to chart. `test_27` asserts the view
contains no `bar_chart`, `Histogram`, `st.altair` or `plotly_chart`, and the page says:

> Shot classification counts are not available because the current stroke categories are
> not active.

`test_28` asserts the empty state blames the **policy**, not the footage: no "poor
detection", no "detection failed", no "low quality video".

## 7. AI Coach routing (§14)

```
Show Aarav's shots                       → STROKE
Show Aarav's serve analysis              → SERVE
What shots were classified?              → STROKE
Show match shot analysis                 → STROKE
Show serve distribution                  → SERVE
How many shot candidates were detected?  → SHOT_CANDIDATE
How many smashes did Aarav hit?          → STROKE
Who has the better smash?                → UNSUPPORTED_ABILITY (refused, no model)
Who is the best server?                  → UNSUPPORTED_ABILITY (refused, no model)
```

The smash question is answered *"Smash classification is currently inactive…"* and never
with a zero (`test_30`). The serve question distinguishes the declared label from the
three undeclared ones (`test_31`). The candidate question gives a real count and says what
a candidate is not (`test_32`).

## 8. Bugs found

1. **Three undeclared serve labels shown as INACTIVE** — my own, described in §2.
2. **Two omitted labels** — `SERVE` and `DEFENCE` were declared in the taxonomy and
   missing from the hardcoded list.
3. Two of my new tests failed on themselves and were corrected rather than relaxed: the
   `IS_NOT_A_STROKE` sentence names the stroke labels in order to refuse them, and
   `[2] * len(players)` is a Streamlit column-width list rather than arithmetic on a
   measurement.

## 9. Existing tests modified

**One.**

```
Test:                test_coach_dashboard.test_07_the_six_sections_the_brief_names_exist_in_order
Reason:              it enumerates every navigation section and asserts the total length.
                     Adding "Shots" to the registry made the list incomplete.
Guarantee preserved: the six original sections are still checked as an ordered
                     subsequence with their icons, the added list is still exhaustive,
                     and the length assertion still fails if a section appears without
                     being named — so a silent addition is still caught.
```

**Two more were superseded by the taxonomy correction itself:**

```
Test:                test_rally_story_stroke.test_14_all_nine_stroke_labels_appear
Reason:              it asserted exactly nine labels, matching the HARDCODED list. Three
                     of those nine are not in the taxonomy and two that are were missing,
                     so the count encoded the defect.
Guarantee preserved: it now asserts the reported labels equal the taxonomy file's own
                     level-3 set — a stronger check, against the file rather than against
                     a number.

Test:                test_coach_phase2.test_15_the_journey_infers_no_stroke_type
Reason:              a substring scan. With SERVE now correctly in the taxonomy, the
                     journey's legitimate "position observed" matched — "obSERVEd".
Guarantee preserved: the same labels are banned, matched on word boundaries. A label is
                     only a label when it stands as a word.
```

Nothing else was repointed. `test_40` asserts the earlier Overview sections all remain.

## 10. Features intentionally withheld

| Withheld | Why |
|---|---|
| Any stroke count | every level-3 label is INACTIVE |
| High / low / flick serve | not declared in the taxonomy at all |
| Per-player shot attribution | attribution status is never AVAILABLE |
| Match totals | no analytics layer publishes one |
| Any chart | no measured count exists to plot |
| "Who has the better smash?" | refused at INTENT, before any model |

## 11. What is required to activate stroke categories

From `SHOT_LABEL_TAXONOMY.json` and the classifier's own activation record — all five,
none of which is satisfied:

```
validated shuttle trajectory        MISSING on every frame
validated contact detection         accuracy NOT_MEASURED, DO_NOT_SHIP_ENABLED
validated player association        accuracy NOT_MEASURED, corpus contaminated
validated stroke classification     no independent ground truth at this granularity
an approved stroke label policy     no named authority has approved a label set
```

The fifth cannot be satisfied by data. For the three serve subtypes there is a step
before all of this: **they would first have to be added to the taxonomy**, since a label
cannot be activated while the vocabulary does not contain it.
