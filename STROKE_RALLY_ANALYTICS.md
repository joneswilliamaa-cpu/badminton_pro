# Stroke + Rally Analytics — Implementation Report

```
STROKE CLASSIFICATION ENGINE:    IMPLEMENTED (pre-existing, consumed)
CONTACT FRAME DETECTION:         IMPLEMENTED (pre-existing, consumed)
STROKE DASHBOARD:                IMPLEMENTED

RALLY ENGINE:                    IMPLEMENTED (pre-existing, consumed)
RALLY TIMELINE:                  IMPLEMENTED
RALLY WINNER:                    UNAVAILABLE

MATCH STORY ENGINE:              IMPLEMENTED
MATCH STORY DASHBOARD:           IMPLEMENTED

PLAYER JOURNEY:                  IMPLEMENTED
PLAYER JOURNEY TIMELINE:         IMPLEMENTED

SMART RECOMMENDATIONS:           LIMITED
METRIC-SPECIFIC DRILLS:          LIMITED

INTENT SPECIFICITY:              IMPLEMENTED

CENTRAL PLAYER RESOLUTION:       REUSED
PLAYER DISPLAY LABELS:           REUSED
HEATMAP RENDERER:                REUSED
DETERMINISTIC REPORT ENGINE:     REUSED

ANALYTICS MODIFIED: 0
EVIDENCE MODIFIED:  0
PIPELINE MODIFIED:  0
TRACKING MODIFIED:  0

VALIDATION STATUS:  NOT_VALIDATED
```

---

## 1. §1 inspection — what already existed

The brief asked for engines that are already here. Building `stroke_classification/` and
`rally_engine/` packages would have been the duplication §1 and §42 forbid.

| Brief asked to create | Already exists | Decision |
|---|---|---|
| Stroke Classification Engine | `src/components/shot_classification.py` | consumed |
| Contact Frame Detection | `src/components/contact_detection.py`, `contact_event_segmentation.py` | consumed |
| Rally Engine | `src/components/rally_segmentation.py` | consumed |
| Stroke features | `src/components/shot_features.py` | consumed |
| Frame-record readers | `analytics_service.rallies / contact_events / shot_predictions` | consumed |

What was genuinely missing was the **dashboard-facing layer**. Seven services were added,
none of which computes anything:

```
analysis_capability   stroke_service   rally_service   match_story
player_journey        coach_recommendations            intent_specificity
```

Registry: `dashboard/components/navigation.py` (extended, not duplicated).
`test_47` asserts `NAV.KEYS == app.VIEWS` — one registry, so a section cannot exist in the
sidebar and not the router.

## 2. §6 capability inspection, measured on the live analysis

`upload_af9cbeec82`, 300 frames:

```
Pose Data                🟢 AVAILABLE      298 / 300
Racket Data              🟢 AVAILABLE      296 / 300
Shuttle Data             ◐ LIMITED         115 / 300
Shuttle Trajectory       ⚪ MISSING           — / 300
Contact Frame            ◐ LIMITED           3 / 300
Stroke Classification    ◐ LIMITED           2 / 300
Rally Detection          🟢 AVAILABLE        2 / 300
```

Nothing is inferred from a config flag. `test_03` asserts the service reads `records` and
performs no `enabled` lookup.

## 3. The requirement that conflicts with the existing architecture

**§5 asks for SMASH, DROP, CLEAR, DRIVE, LIFT, NET_SHOT, HIGH_SERVE, FLICK_SERVE,
LOW_SERVE. This build refuses to emit any of them, deliberately.**

`SHOT_LABEL_TAXONOMY.json` declares those names at level 3 with status **INACTIVE**. The
classifier's active label set holds exactly one label, `SHOT_CANDIDATE`, whose truth
condition is a statement about the *record* ("the feature contract was satisfied") rather
than about the world ("a smash happened"). The engine lists them in
`FORBIDDEN_SHOT_LABELS` and a test scans its source. Activation requires independent
ground truth at the classifier's own granularity plus a named authority's approval;
neither exists.

The reason is documented in the engine and is not squeamishness: this repository has a
recorded failure where the shuttle detector fires on a **racket head** and produces an
association score of exactly 1.0, indistinguishable from a true strike. Player attribution
for those events is `DO_NOT_SHIP_ENABLED` with accuracy `NOT_MEASURED`.

**Resolution.** The taxonomy is *declared* — a coach can see all nine names on the Stroke
Analysis page — and every one is shown as `INACTIVE` with the requirement it is waiting on.
No count is ever attached to one. This satisfies §5's own rule, *"Never force an event into
a stroke category"*, completely; it does not satisfy the implied promise that counts per
stroke type would appear. **Rendering "Smash 8" would have meant emitting a label three
layers below the dashboard refuse to emit.**

`test_11` asserts no forbidden label is emitted, with the declaration list excised first —
naming a label in order to declare it inactive is the opposite of emitting it.

## 4. What works on current real data

| Feature | State on `upload_af9cbeec82` |
|---|---|
| **Rally detection** | 2 rallies, both with measured durations — longest 6.8 s, average 4.6 s |
| **Contact frames** | 3 events: 2 inferred, 1 ambiguous |
| **Stroke events** | 2 events, both `INFERRED`, label `SHOT_CANDIDATE_NOT_VALIDATED` |
| **Match story** | all six sections render from templates |
| **Player journey** | movement + court + rally tracks populate; stroke track reports absence |
| **Training suggestions** | eligible for players with a named court region; refused otherwise |
| **Capability panel** | on every new page |

## 5. What is implemented but not available on the current video

- **Named stroke types** — engine implemented, all nine names INACTIVE (§3 above).
- **Shuttle trajectory** — `MISSING`; no frame carries temporal shuttle support, which is
  why `shot_features` reports `UNAVAILABLE` on 298 of 300 frames.
- **Rally winner** — `NOT_IMPLEMENTED` / `UNAVAILABLE`, and this is not a data gap.
  Nothing in this pipeline observes a point outcome. `test_21` asserts the card names the
  four signals it will never infer from: last player to move, last to hit, a player who
  stopped moving, court position. `test_22` asserts no module contains `winner =`.

## 6. What only works with synthetic test data

- The **eligible** training-suggestion path with an explicit `BACK`/`FRONT` court region
  (`test_34`, `test_36`, `test_37`). On the live analysis the real positions do produce
  eligible suggestions, but the four-part shape and the grading ban are asserted against
  constructed positions so they hold for regions this footage does not contain.
- **Stroke absence** in the journey (`test_29`) is driven with empty frames, so the
  "movement survives an absent stroke track" guarantee is tested rather than assumed.

## 7. Current pipeline input limitations

- Shuttle detected on **115 of 300** frames; no temporal trajectory support on any.
- `shot_features.feature_status` is `UNAVAILABLE` on 298 frames, `PARTIAL` on 2 — with
  `feature_provenance` reporting pose, racket, shuttle, court, contact and attribution all
  `MISSING` for feature purposes.
- Contact candidates: 2 `CANDIDATE`, 1 `AMBIGUOUS` across the whole clip.

## 8. POLICY_NOT_LOCKED states

`measurement_quality` remains `DIAGNOSTIC_ONLY` / `POLICY_NOT_LOCKED` with 19 unset
thresholds and no named authority. Training suggestions therefore claim **no quality
level** — `eligibility()` records the policy mode and the suggestion text states that no
quality level is claimed, rather than gating on a band that does not exist.

## 9. Inferred events

Every one is labelled, and none is called measured:

- 2 stroke events → `INFERRED` (engine status `CANDIDATE`)
- 2 contact events → `INFERRED`, 1 → `AMBIGUOUS`
- `test_14` asserts no contact event is ever reported as `MEASURED`.

## 10. Features that correctly refuse to produce an answer

| Feature | Refusal |
|---|---|
| Named stroke types | every name INACTIVE, with its activation requirement shown |
| Rally winner | "The current analysis does not measure point outcomes or rally winners." |
| Training suggestion, ineligible | "Not available from the current measurements." — no generic drill |
| Stroke question on a video without strokes | router stops at `AVAILABILITY`, `reaches_model: False` (`test_46`) |
| "Who is the better player?" | stops at `INTENT`, never reaches a model |

## 11. §43 regression — existing tests

**Existing tests modified: 1.**

```
Test:                test_coach_dashboard.test_07_the_six_sections_the_brief_names_exist_in_order
Reason:              it asserted NAV.SECTIONS equals exactly the original six labels and
                     icons. §3 of this brief requires five more sections, so an equality
                     check on the whole list now fails on a requirement it predates.
Guarantee preserved: none of the six is removed, renamed, re-iconed or reordered relative
                     to the others — now asserted as a SUBSEQUENCE, which is what the
                     equality check was standing in for. The five additions are asserted
                     separately, and the total length is pinned, so a sixth silent
                     addition would still fail.
```

Nothing else was repointed. `test_55` asserts the six existing views still exist and
`test_48` renders all eleven sections without exception.

## 12. Tests

```
existing: 3639
new:        58
total:    3697
failures:    1   (pre-existing, unrelated)
```

Full suite: **3696 passed, 1 failed**, run with both dashboards stopped so nothing
competed for the names file. The failure is `test_interactive_dashboard.test_28` — a
path-adopted analysis has no content digest because `pipeline_service.adopt_local_path`
does not hash the file. Unchanged by this work and open by decision.

Covering §41's groups: stroke dashboard (13), rally (6), match story (5), player journey
(4), training (7), intent (6), plus §42's AST safety tests — no arithmetic in the new
views (`test_52`), no second player or label resolver (`test_53`), no pipeline import
(`test_54`), no model deciding intent (`test_44`), no winner derivation (`test_22`), and
no fake stroke or rally events (`test_10`, `test_18`).

Five of my own new tests failed on themselves and were corrected rather than relaxed —
each banned a token that the module names *in order to forbid it* (the taxonomy list, the
no-interpolation rule, the "good or bad" limitation, and two denial sentences about
validation). Every one now excises the declaration before scanning and separately asserts
the declaration is still present.
