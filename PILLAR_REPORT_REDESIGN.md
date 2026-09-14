# Pillar-based Coach Report — Redesign Acceptance

```
FOUR-PILLAR REPORT STRUCTURE:   IMPLEMENTED
TWO-COLUMN LAYOUT:              IMPLEMENTED
PLAIN-LANGUAGE LAYER:           IMPLEMENTED
ADVANCED ANALYSIS DETAILS:      COLLAPSED BY DEFAULT
INTERACTIVE PLOTLY CHARTS:      IMPLEMENTED
MEASURED COURT ZONES:           IMPLEMENTED
MISSING → ZERO:                 UNREACHABLE
PERFORMANCE RANKING:            REFUSED
VERIFICATION ERROR TO USER:     UNREACHABLE

RF-DETR / TRACKING:             UNCHANGED
ANALYTICS CALCULATIONS:         UNCHANGED
EVIDENCE GENERATION:            UNCHANGED
MEASUREMENT VALUES:             UNCHANGED
QUALITY ENGINE:                 UNCHANGED
COMPARABILITY ENGINE:           UNCHANGED
IDENTITY MAPPING:               UNCHANGED
QWEN MODEL RESTRICTIONS:        UNCHANGED

VALIDATION STATUS:              NOT_VALIDATED
```

---

## What was built

`streamlit_app/dashboard/pillars/` — seven modules, composing the components and charts
that already existed:

| Module | What it is |
|---|---|
| `pillar_layout.py` | The shell: title, 7/5 column split, the collapsed **Advanced Analysis Details** drawer, the limitations block |
| `plain_language.py` | Technical wording → sentences. Renames and rephrases; never restates a value |
| `coach_insights.py` | The right-hand column: the five insight cards, and the optional model rewrite |
| `match_analytics.py` | **Pillar 1** — heatmap · measured court zones · movement timeline ‖ five insight cards |
| `player_comparison.py` | **Pillar 2** — measured bars and chart ‖ the comparison in sentences |
| `player_analytics.py` | **Pillar 3** — player cards with value, unit and status ‖ per-player observations |
| `movement_analysis.py` | **Pillar 4** — court activity, movement path, speed ‖ what the charts show |

The six navigation sections now render pillars: Analytics → Pillar 1, Compare → Pillar 2,
Players → Pillar 3 (with Pillars 3 + 4 on a player's own screen), Performance → Pillar 4.

## The finding worth reporting

**The Qwen rewrite runs on every coach answer and, on this footage, has not once reached
the reader.** Measured directly rather than assumed:

| Question | Outcome |
|---|---|
| How far did Track 1 move? | rewrite refused — `ADDED_NUMBER`, `DROPPED_NUMBER`, `PROHIBITED_CLAIM` |
| Average measured speed? | refused — same three |
| How much of the court? | refused — same three |
| How long was Track 1 tracked? | refused — same three |
| Where was Track 1 measured? | refused — `PROHIBITED_CLAIM` |
| Compare Track 1 and Track 2 | model never invoked — `MODE_IS_DETERMINISTIC` |

**0 of 6 model rewrites were displayed.** Two distinct reasons, and they are not the same
kind of thing:

- **Comparison mode never calls the model at all**, by design (`generation: None`). That is
  the correct rule: a comparison is the highest-risk place for a rewrite to introduce a
  ranking.
- **Every other mode calls it and the guard refuses the result.** The refusals are mostly
  earned — the model reaches for "reliability", "fitness" and "tactics" unprompted. But
  part of each refusal is not: the model wrote `100%` where the fact said `100.00%`, and
  the numeric check counts that as one number added and one dropped. `100` and `100.00`
  are the same measurement.

So this report does **not** claim the dashboard shows Qwen-written prose. It shows
deterministic sentences, which is what the brief asks for when validation fails — and on
this footage that is every time. The rewrite is offered as a button rather than run
automatically, so a reader is never waiting on a model whose output will be discarded.

I did not loosen the numeric check. Doing so is weakening a validator, which is outside a
presentation redesign, and the same rule that produces the false positive is the one
catching the genuine claim violations.

## Plain language, and its limits

The layer may rename and rephrase. It may not restate a value: every number comes from
`display_service.display_value`, and `test_11` asserts the module contains no `round(`,
no `:.2f` and no `format(`.

| Was | Is |
|---|---|
| `Track track_1 has visibility 1 fraction` | "Track 1 was visible for the whole of the tracked period (100.00%)." |
| `Average Court Speed: 2.1029 meters_per_second` | "Track 1 moved at an average measured speed of 2.10 m/s." |
| `MISSING` | "This measurement is not available for the current video." |
| `UNAVAILABLE` | "This metric is not produced by the current analysis pipeline." |

`MISSING` and `UNAVAILABLE` stay **different sentences** (`test_06`) — they are different
absences and collapsing them would lose the distinction the pipeline drew. No absence
sentence contains a zero or the word "zero" (`test_08`). Every rename must name a metric
`player_performance_service` already publishes (`test_09`), so the table can only relabel,
never introduce.

## Measured court zones

The zone bars are `visual_descriptor.describe_position`'s own fractions, rendered as two
**separate** splits — side and depth. A 3×3 grid would imply a joint distribution nothing
computed and would look more authoritative than the marginal one it came from. When the
descriptor calls a split `AMBIGUOUS`, the reason is shown ("the measured position moved
between sides: LEFT 3%, RIGHT 40%, CENTER 56%") and no side is named — `test_17` asserts
the words "left" and "right" do not appear in that sentence.

## Advanced Analysis Details

One drawer, per pillar, shut. It holds evidence with identifiers and provenance, the
quality policy, the comparability of each compared row, and the validation statement.

`pillar_layout.advanced_details` is the **only** function in the pillar layer that renders
an identifier — `test_35` asserts the string `evidence_id` appears in no other pillar
module and nowhere in `pillar_layout` before that function.

One thing worth knowing: `AppTest` renders the contents of a collapsed expander, so a
rendered-text search cannot tell drawer content from page content. That is why the
guarantee is asserted three ways instead — the drawer is `expanded=False` (`test_33`), no
other pillar module renders an id (`test_35`), and identifiers appear only after the
drawer's opening caption in element order (`test_40b`).

## Three presentation defects fixed during the build

1. **The section title printed twice** — once by the page header, once by the pillar.
   Sections whose view owns a pillar heading now get a one-line breadcrumb instead.
2. **The court sample count was stated twice**, by `interactive_charts` and again by the
   pillar caption, reading as two counts that happened to agree.
3. **Streamlit's selection red** (`#ff4b4b`) on radios, sliders and multiselect tags,
   against a green-accented report. Retinted via the structural selector
   `[data-testid="stRadioOption"][data-selected="true"] > div:first-of-type`, verified in
   the browser rather than guessed.

## Tests

```
Existing                                     3258
New in src/tests/test_dashboard_pillars.py     51
Total                                        3309
Failures                                        0
```

Two assertions in `test_coach_dashboard.py` were repointed, not weakened: the comparison
relabelling and the limitations block moved into the pillar layer, and the tests now
assert the same guarantees where the code now lives.

## What this redesign does not change

- No measurement value, evidence status, quality band or comparability verdict differs
  by a single digit from before the redesign. `test_45` asserts the bundles the pillars
  render are `player_performance_service.all_bundles` output, unmodified.
- No pillar imports a pipeline component, torch or a detector (`test_46`).
- No pillar computes an analytic value (`test_05`). The single arithmetic in the layer is
  the zone bar's width, in the function that says so.
- **Nothing here is validated.** Zero components have been compared against human ground
  truth, and every pillar's drawer says so.
