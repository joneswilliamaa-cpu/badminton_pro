# Interactive Player Performance + Match Analytics UI

Conversion of the evidence-first output into a reading dashboard. The analytics,
evidence generation, validators and statuses are unchanged; everything below is
presentation, plus three validator additions that are strictly stronger.

- Suite: **2613 passed, 0 failed, 44 modules** (was 2558 before this work)
- New tests: `src/tests/test_interactive_dashboard.py` (55)
- Pages verified by driving every selector with `AppTest`, not by reading them

---

## 1. What changed, and what did not

| Layer | Change |
|---|---|
| CV, analytics, evidence generation | **none** |
| Validators | three **additions**, no relaxations |
| Evidence statuses | **none** |
| Presentation | rewritten |

New: `display_service`, `cache_service`, `ui/interactive_charts`, `ui/player_view`,
page `10_Raw_Evidence`. Rebuilt: pages `02_Player_Performance`, `05_Match_Analytics`.

## 2. Reading form vs auditable form

`evidence_service.render_value()` is untouched and still prints full measured precision
(`17.3087 meters`). `display_service.display_value()` is the new reading form
(`17.31 m`). Both ask the same gate whether a value may be shown at all, so rounding can
never turn an `UNAVAILABLE` into a number.

A fraction is the one unit that changes magnitude on the way to the screen: `0.0556` is
shown as `5.56%`. They are the same measurement and only one of them reads correctly.

The exact value is not lost, only relocated — it is the first row of every evidence
drawer and the whole of the Raw Evidence page.

**This required no validator change.** `_printed_forms` already enumerated 0–6 decimal
roundings and percentage forms, so `"17.31 m"` grounds against `17.3087` while
`"17.4 m"` is still rejected. Verified before relying on it.

## 3. Evidence one click away

Cards show four figures, a status glyph and the status word — and **no evidence ids**
(asserted by a test that reads the card function's source). Every metric row carries a
`🔎 Evidence` drawer with the id, exact value, unit, status, track, source frames,
component and `validated: false`.

The reasoning: a wall of `ev_dda0dd7edfdc` teaches a reader to skip the panel, and a
skipped panel audits nothing — the ids were load-bearing in appearance only.

## 4. Unavailable is never zero

Cards, charts and tables all route through the status gate. A player whose metric is not
value-bearing is **excluded from the chart and named underneath with their status**,
never drawn as a zero bar. Three absences read as three different sentences:

| Status | Message |
|---|---|
| `UNAVAILABLE` / `NOT_MEASURED` | Not available from the current pipeline. |
| `NOT_VALIDATED` / `CANDIDATE` | Available as experimental evidence but not validated. |
| `AMBIGUOUS` | The footage does not settle this. |

A defect of this class was fixed: `rl.get('emitted_count', 0)` printed **"0 emitted"**
when the count was absent, which reads as *zero rallies happened*.

## 5. Superlatives describe measurements, not players

The summary card says **HIGHEST MEASURED**, never *best player*. A track can top a
distance metric because the tracker fragmented and re-acquired the same person, which is
a fact about tracking. `compare()` still returns `verdict: NOT_PRODUCED` and there is no
field a verdict could be written into.

## 6. Three defects found by *driving* the UI

Rendering a page proves it loads. It does not prove the views work.

1. **Two duplicate Streamlit chart keys.** `st.plotly_chart(key="statusbar")` and a
   fixed bar key crash the page the second time the same chart is drawn. Invisible on
   the default view; both surfaced only when the Evidence view was opened with All
   Players selected.
2. **`identity_records` returned `[]` silently.** I wrote `io.open` in a module where
   `io` is not imported, inside my own `except Exception`. The `NameError` was swallowed
   and the empty result looked exactly like "this run had no identity records". The
   catch is now `(OSError, ValueError)`.
3. **Cross-video identity contamination.** The identity artefacts on disk belong to a
   *different* match. Matching on the bare track suffix would have put one match's
   jersey number and shirt colour on another match's player — the number is real, it was
   measured, and it belongs to someone else. `identity_records(analysis)` now requires
   the record's clip scope to appear in this analysis's own identifiers: **0 records for
   this video, 4 when loaded unscoped.**

## 7. A worse bug the UI work exposed, and the gate added for it

Demoting evidence ids to provenance (§13) made the model quote display values. It then
wrote:

> *"Player 2's average speed was measured at **20.12 m/s**."*

20.12 m/s is Player 2's **maximum** speed. The average is 2.206. Both are `m/s`, so
**unit-aware grounding cannot see this** — the number is real, present in the evidence,
and attached to the wrong metric.

Added `_metric_attribution`: a numeral following a metric **name** must come from that
metric's cell. Verified on six cases — it catches the live bug and its mirror
(*"maximum speed was 2.21 m/s"*) and passes all four correct forms. The live rejection
is visible in the acceptance run below.

Grounding is now three checks: the value exists, it carries the stated **unit**, and it
belongs to the named **metric**.

## 8. And one over-rejection the new gate caused

Requiring every numeral to be a measurement rejected **"Track 3 recorded…"** — the `3`
is a *name*. That would make every sentence naming a track unshowable, which is every
useful sentence about a player. Numerals in identifier position (`track`, `player`, `#`)
are now exempt, restricted to whole numbers so `"track 17.31"` is still checked as a
value.

## 9. Cache identity

Keyed on all four required components, measured on this analysis:

```
video_digest      3df0dca45e088917c14eee13c5647239   (content digest, not filename)
pipeline_version  components:10
config_digest     0d761e1a7b34d431                   (configs/ hashed, name + bytes)
model_digest      65ec06548149b04c096a120e4a6da9d4
key               28c72af18c342cd3dc0680db           complete: True
```

`invalidates()` returns **False** for every UI interaction — player, chart metric, tab,
evidence panel, view, time range, highlight — and **True** only for the four key
components. An undeterminable component is recorded as `UNKNOWN:<name>` rather than
dropped, because a key missing an input that can change the answer serves a stale result
indistinguishable from a fresh one.

`config_digest` reads the config files rather than calling `build_production_config()`:
an existing test forbids the dashboard from calling the builder, and it is right to —
building a config is an action, and a read-only view should not be able to take one even
incidentally.

## 10. Acceptance run, as executed

| # | Question | Result |
|---|---|---|
| 1 | What is the performance of the players? | rejected — *impressive/excellent/outstanding/struggled*, *consistent* |
| 2 | How did Player 1 perform? | rejected — same two patterns |
| 3 | Compare Player 1 and Player 2. | rejected — *consistent*, plus misattributed `20.12` |
| 4 | Which player moved the most? | **shown** — *"…moved 30.36 meters."* |
| 5 | What is Player 2's average speed? | rejected — `20.12` attributed to average speed |
| 6 | What colour shirt is jersey #18 wearing? | refused before the model — no jersey number was read on any track |
| 7 | Give me a match analysis. | rejected — ungrounded numerals |

Evidence-layer determinism: **PASS** (evidence ids, bundle digests, chart series
byte-identical). Charts share the bundle: **True**. No unavailable value plotted:
**True**.

### One shown of six. That is the honest number.

Qwen2.5-1.5B-Instruct writes in an evaluative register by default, and an honest gate
over a pipeline that measures distance, speed and visibility will refuse most of it. The
right response is a prompt that constrains register harder or a larger model — both
change what is *generated*. Loosening a pattern would only change what is *permitted*,
putting the same unsupported sentences in front of the reader with the validators'
endorsement attached.

### A determinism caveat I should state precisely

The model's output is **reproducible for an identical request in isolation** — three
consecutive runs of the match-summary call produced byte-identical text. But the same
question produced a *different* result inside the seven-question acceptance sequence than
it did alone. So per-request output is not independent of the requests preceding it, and
a rejection can depend on what was asked before. The "determinism: PASS" line above
covers the **evidence layer only**; I have not established per-request model determinism
and am not claiming it.

## 11. Limits

- **Nothing is `VALIDATED`.** No metric on any page carries it, and none can until
  independent human ground truth exists.
- Peak speeds of **14.87, 20.12 and 52.64 m/s** are flagged as impossible-speed
  artefacts and **shown rather than filtered** — a filter chosen to remove a known bad
  case is fitted to it.
- Ordinals resolve **positionally**; a track with no jersey read is `Track track_2`,
  never `Player 2`.
- Identity and appearance are `UNAVAILABLE` for this video, because the only identity
  artefacts on disk belong to different footage (§6.3).
- Metric attribution covers the eight metric families in `_METRIC_PHRASES`. A metric the
  model names by some other phrase falls back to unit checking only.
