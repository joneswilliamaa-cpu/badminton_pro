# Player Performance · Match Analytics · Qwen2.5-1.5B-Instruct Narration

Implementation report. Every figure below was produced by running the code described.

- Suite: **2558 passed, 0 failed, 43 modules**
- New modules: `test_player_performance_dashboard.py` (29), `test_match_analytics_dashboard.py` (21), `test_qwen_performance_analysis.py` (39)
- Acceptance run: `PLAYER_MATCH_LLM_DASHBOARD_TEST_REPORT.json`
- Model: **Qwen2.5-1.5B-Instruct**, state `VERIFIED`, no fallback configured or reachable

---

## 1. The direction of authority

```
CV produces evidence → analytics aggregates → charts visualise → Qwen explains → validators decide
```

This is enforced structurally, not by convention:

| Layer | Computes numbers? | Where its numbers come from |
|---|---|---|
| `player_performance_service` | **yes** | the analysis JSON |
| `match_analytics_service` | **yes** | the analysis JSON + frame records |
| chart layer | **no** | `chart_series()` reads bundle cells |
| Qwen narration | **no** | `narrate()` receives bundle cells |
| validators | **no** | they only permit or refuse |

`test_12_the_chart_layer_computes_nothing_of_its_own` asserts every plotted point's
`evidence_id` exists in the bundle the model also received. Measured on real data:
**18 chart points, all drawn from the 33 value-bearing bundle cells.** A chart that
recomputed a metric would produce an id absent from that set, and the assertion would
fail. This is the check that makes "the chart layer must never calculate an independent
metric" testable rather than aspirational.

## 2. What is shown, and what is withheld

13 metric cards, 6 charts, 6 explicitly unobservable quantities.

Display goes through exactly one rule, `evidence_service.render_value()`. A value is
printed only when its status is in `VALUE_BEARING`; otherwise the **status name itself**
is printed. There is no code path that renders an unavailable metric as `0`, `-1`, `""`
or `"unknown"`.

A defect of this exact kind was found and fixed during this work. Three metrics on the
Match Analytics page read:

```python
.metric("Rally candidates", f"{rl.get('emitted_count', 0):,} emitted")
```

When the field was absent this printed **"0 emitted"** — which a reader parses as *zero
rallies happened*, not *no count was recorded*. Replaced with `EV.render_emitted()`,
which returns `NOT_RECORDED` for a missing count. Zero emissions and no record of
emissions are different facts and now print differently.

## 3. Emitted is not happened

The single most load-bearing distinction in the match layer. Frame and track counts are
`MEASURED` — they are facts about what the pipeline did. Event counts are **not**:

| Cell | `value` | `evidence_status` | `emitted_count` |
|---|---|---|---|
| `frames_processed` | 300 | `MEASURED` | — |
| `players_detected` | 3 | `MEASURED` | — |
| `rally_candidates` | `None` | `NOT_VALIDATED` | 2 |
| `contact_candidates` | `None` | `NOT_VALIDATED` | 0 |
| `contact_events` | `None` | `NOT_VALIDATED` | 0 |
| `shot_candidates` | `None` | `NOT_VALIDATED` | 0 |
| `video_duration` | `None` | `UNAVAILABLE` | — |
| `score`, `winner`, `points`, `rallies_won`, `unforced_errors`, `tactics` | `None` | `UNAVAILABLE` | — |

The count still exists — it is simply not in the field that means *this happened*.
Note the three genuine zeros above: this clip really did emit no contact
candidates, and that prints as `0 emitted` beside a `NOT_VALIDATED` status,
never as a `MEASURED` value of 0.

Statuses are counted separately and never summed. On this analysis:
**3 `MEASURED`, 4 `NOT_VALIDATED`, 7 `UNAVAILABLE`** — which is not "14 of anything".

Serve order is absent from `NOT_OBSERVED` deliberately: no serve metric is offered
anywhere, so there is no cell that could wrongly read zero. A test asserting otherwise
was corrected rather than the code.

**Nothing anywhere in the match bundle is `VALIDATED`.** `validated_metrics: 0`,
`accuracy: NOT_MEASURED`. Aggregation cannot upgrade what it aggregates.

## 4. Comparison without a verdict

`compare()` returns `verdict: NOT_PRODUCED` unconditionally. Each row states the
measurement — *"Track track_1 recorded greater measured court distance"* — and never
which player is better. There is no `winner` field to populate.

Rows whose evidence is not comparable return `DATA_UNAVAILABLE` / `NOT_COMPARABLE`
rather than treating an absent measurement as a low one.

"Which player moved the most?" initially returned `AMBIGUOUS_PLAYER` with zero cells,
because it names nobody. It is a legitimate comparison across the whole set, and refusing
it taught the user the tool was broken when the question merely had a different shape.
`is_superlative()` now routes it to an `ALL_PLAYERS` ranking computed from the same
bundle the bars read. Players without a measurement are **excluded, not ranked last**.

## 5. Numeric grounding is unit-aware

This is where the most serious defect was found, and it was found by running the system
rather than by reading it.

The model wrote:

> *"3 players were detected across 3 frames"*

300 frames were processed. The `3` is real — it is `players_detected`, unit `count`. The
validator checked only that the value existed **somewhere** in the bundle, so it passed.

Value-existence is not value-correctness. A number that is real, correctly sourced, and
attached to the wrong quantity is the most convincing kind of wrong, and it is precisely
what a citation check is supposed to catch. Grounding now requires the numeral to match a
cell **carrying the unit the sentence attaches to it**.

| Sentence | Verdict | Why |
|---|---|---|
| `3 players were detected` | pass | `3` is a `count` |
| `3 frames` | **reject** | no `frames` cell holds 3; it holds 300 |
| `covered 21.6535 meters` | pass | `meters` cell |
| `mean speed 21.6535 meters per second` | **reject** | that value is a distance |
| `fragmentation was 1 frame` | **reject** | fragmentation is a `count` |
| `track fragmentation was 1` | pass | no unit asserted |

The blanket small-number exemption was removed with it. It was written for phrases like
"2 fragments" and it waved through every wrong small number unchallenged — precisely the
range where a wrong count is most plausible and least checkable.

## 6. The citation gate, and a regression I introduced

Restoring `safe_to_display` to `narrate()` I first defined *cited* as **the model having
pasted evidence ids into its prose**. That rejected all seven answers, including ones
whose every number was correctly grounded, on a prompt that never asked the model to cite
ids.

The definition was wrong in substance, not only in strictness. The validator's own
numeral→id map is *stronger* evidence than a self-typed id: a model can paste a plausible
id beside the wrong number, and self-reported provenance is exactly what cannot be trusted
here. A numeral traced by the validator now counts as a citation; prose that asserts
something while tracing to nothing at all is still refused. Both id sets are kept
separately in the response (`evidence_ids_traced_by_validator`,
`evidence_ids_written_by_model`).

## 7. Unsupported-claim gates, and what the live model actually wrote

Three gates run independently. Failing any one discards the **whole** answer rather than
editing it — a partially corrected model answer is a sentence nobody wrote and nobody
checked.

Two gates were strengthened because the live model defeated them:

**"performed well … high court speed of 14.8768 m/s"** — every number correct, correctly
cited, passing every validator. "High" is a judgement; the pipeline measures speed and
has no standard by which a speed is high.

**"demonstrated consistent movement and coverage"** — this passed all three gates and was
shown. The pipeline measures distance and speed; it never measures consistency,
smoothness or efficiency. A characterisation of *how* someone moved is a quality nothing
observed.

A third was found by a test rather than the model: `\bpoints? (?:won|scored)\b` missed
*"Three points were scored"* because of the intervening verb. A scoreboard claim this
pipeline cannot support must not turn on whether the model wrote it in the passive voice.

## 8. Acceptance results (§24), as run

| # | Question | Route | Model verdict |
|---|---|---|---|
| 1 | What is the performance of the players? | `ALL_PLAYERS`, 33 cells | **rejected** — *impressive/excellent/outstanding/struggled*, *consistent* |
| 2 | How did Player 1 perform? | `RESOLVED` (positional), 11 cells | **rejected** — *consistent* |
| 3 | Compare Player 1 and Player 2. | `RESOLVED`, 22 cells | **rejected** — *better*, *consistent* |
| 4 | Which player moved the most? | `ALL_PLAYERS` ranking, 33 cells | **shown** — *"…covering 30.361 meters."* |
| 5 | What is Player 2's average speed? | `RESOLVED`, 11 cells | **shown** — *"2.206 meters per second"* |
| 6 | What colour shirt is jersey #18 wearing? | `PLAYER_NOT_FOUND` | never reached — no jersey number was read on any track |
| 7 | Give me a match analysis. | `MATCH`, 36 cells | **rejected** — ungrounded `3`, `1`, `1`, `0.3557` |

Determinism: **PASS** — evidence ids, bundle digests and chart series byte-identical
across repeated runs. No unavailable value plotted anywhere.

### The honest headline

**Two of six answers reaching the model were shown. Four were refused.**

That rate is not a tuning failure. Qwen2.5-1.5B-Instruct writes in an evaluative register
by default — "performed well", "consistent movement", "better" — and an honest gate over
a pipeline that measures only distance, speed and visibility will refuse most of it. The
refusals are the system working.

The temptation here is to loosen a pattern until answers appear. That would not make the
narration more correct; it would make the same unsupported sentences reach the reader with
the validators' endorsement attached. Note also that every rejected answer above was
*fluent and plausible*: a better-behaved model is not a safer one, because its bad output
is the output most likely to survive to the reader unchallenged.

If more narration is wanted, the correct routes are a prompt that constrains register
harder, or a larger model — both of which change what is generated, not what is permitted.

## 9. Refusals that are still refusals

| Refusal | Cause | Not collapsed into |
|---|---|---|
| `PLAYER_NOT_FOUND` | nobody matches | `AMBIGUOUS_PLAYER` |
| `AMBIGUOUS_PLAYER` | several match | `PLAYER_NOT_FOUND` |
| `UNSUPPORTED_INTENT` | question outside the evidence | a generated answer |
| `MODEL_ABSENT` | model not installed | `MODEL_IDENTITY_MISMATCH` |
| `UNGROUNDED_NUMERIC_CLAIM` | number not traceable with its unit | a shown answer |
| `UNCITED_CLAIM` | traces to nothing | `UNGROUNDED_NUMERIC_CLAIM` |
| `DATA_UNAVAILABLE` | no value-bearing evidence | `0` |

Question 6 is worth reading twice. No jersey number was read on **any** track, so the
refusal names that directly rather than resolving to the nearest player. A near-match is
exactly the case where attributing one player's measurements to another is most likely and
least visible.

## 10. Model identity on the page

`narrate()` returns `is_the_declared_model`, and page 06 now states it beside every
answer. This guard had been dropped during implementation and was caught by an existing
test — the page showed the model name in a muted caption but never told the reader whether
it *was* the declared model. A reader who assumes it is would read a substitute's output
with the declared model's credibility, and nothing else on the page would correct them.

Prompt injection is refused by the intent resolver **before** the model is reached, not by
a validator afterwards. A model asked to ignore its instructions has already been asked.

## 11. Limits

- **Nothing is validated.** No metric on any page carries `VALIDATED`, and none can until
  independent human ground truth exists. `MEASURED` means the pipeline computed it.
- **Accuracy is `NOT_MEASURED`**, not "high" and not a number.
- Peak court speeds on this analysis are **14.8683, 20.1151 and 52.6373 m/s**. All three
  tracks carry impossible-speed flags; the last is roughly four times the human sprint
  record. These are **surfaced as flags, not filtered** — a filter would hide the
  homography calibration fault that produces them, and the card would then read as a
  plausible measurement.
- Ordinals resolve **positionally**. "Player 1" means the first track in this analysis,
  never a jersey number or a person.
- A track without a jersey read is named `Track track_2`, never `Player 2` — the latter is
  a claim about a person, the former a fact about a tracker.
- Match narration is refused more often than player narration, because a match summary
  touches more cells with more units and gives the model more ways to attach a right
  number to a wrong quantity.
