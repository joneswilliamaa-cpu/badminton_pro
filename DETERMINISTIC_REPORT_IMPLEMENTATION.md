# Deterministic Report Service — Implementation Report

**LLM EXPLAINS EVIDENCE. DETERMINISTIC LOGIC COMPARES EVIDENCE.**

---

## 1. Files created

| Path | Role |
|---|---|
| `streamlit_app/services/report_service/__init__.py` | public API; re-exports the whole package |
| `streamlit_app/services/report_service/report_service.py` | orchestrator, routing, intent→metric |
| `streamlit_app/services/report_service/formatters.py` | `PUBLIC_METRICS`, raw/display split |
| `streamlit_app/services/report_service/missing_data.py` | status→sentence, never→zero |
| `streamlit_app/services/report_service/comparison_report.py` | the five-case engine |
| `streamlit_app/services/report_service/movement_report.py` | deterministic ranking |
| `streamlit_app/services/report_service/availability_report.py` | availability, reported separately |
| `streamlit_app/services/report_service/player_report.py` | `MEASURED_PLAYER_METRICS` |
| `streamlit_app/services/report_service/legacy.py` | cards, insights, limitations, court, match — carried over |
| `src/tests/test_deterministic_reports.py` | 43 tests |

`streamlit_app/services/report_service.py` (flat module) became the package. Every
existing import and attribute still resolves — the API is unchanged, the comparison
underneath is rebuilt.

## 2. Files modified

- `streamlit_app/services/narration_service.py` — deterministic routing for comparison,
  ranking and metric-across.
- `src/tests/test_report_format.py` — three expectations updated (§7 below).

Not touched: analytics services, evidence generation, `llm_service` validators,
`evidence_service`, detectors, segmentation.

## 3. Architecture

```
evidence bundle ─► report_service ─► deterministic text ─► UI
                        │
                        └── formatters (naming, raw/display)
                            missing_data (absence, never zero)
```

The service reads permitted cells and their metadata. It does not open pipeline
internals, recompute an analytic, or write anything back. Differences are computed from
`raw_value`; a model is never asked for arithmetic, because a model asked for a
difference produces a plausible number cited exactly as confidently as a correct one.

## 4. Routing behaviour

`DETERMINISTIC_INTENTS` = `PLAYER_COMPARISON`, `MOVEMENT_COMPARISON`,
`METRIC_COMPARISON`, `MOVEMENT_RANKING`, `METRIC_RANKING`.

| Question | Route | `model_used` |
|---|---|---|
| Compare Track 1 and Track 2 | `report_service.comparison` | **False** |
| Compare player 1 and player 2 | `report_service.comparison` | **False** |
| Who moved the most? | `report_service.rank` | **False** |
| Which track has the highest measured speed? | `report_service.rank` | **False** |
| Compare movement distance | `report_service.metric_across` | **False** |
| Compare average speed | `report_service.metric_across` | **False** |
| Compare court coverage | `report_service.metric_across` | **False** |

All seven return `source: DETERMINISTIC_REPORT`, and `validation.narration` is absent —
the model is not called at all. Qwen2.5-1.5B-Instruct identity validation is untouched;
there is no fallback model.

Two routing details worth recording:

- **Ranking is routed on question shape, not intent.** "Which track has the highest
  measured speed?" classifies as `MOVEMENT_ANALYSIS`; answering it through entity
  resolution refused it for naming no player, when it names every player on purpose.
- **"Compare movement distance"** names a metric and no players. It is a request to see
  the column, not to pick a winner, so it routes to `metric_across`.

## 5. Example outputs

**§20 acceptance scenario**, produced verbatim by the engine:

> Track 2 recorded 7.24 m of measured movement distance. The movement distance
> measurement is unavailable for Track 1, so a complete comparison cannot be made.
>
> Track 2 recorded 19.73 m/s of measured average speed. The average speed measurement is
> unavailable for Track 1, so a complete comparison cannot be made.
>
> Both tracks recorded the same measured court coverage of 1.39% in this video.
>
> Track 2 has more available movement measurements in this video. This describes
> measurement availability, not player performance.
>
> These measurements describe what the system detected and measured in this video. They
> do not establish player skill, fitness, tactics, or overall playing ability.

**Ranking, refused because the set is incomplete** (real data, 5 tracks):

> Movement Distance is not available for every selected track (Track 1, Track 4), so the
> system cannot determine which track recorded the most.

**Metric across all tracks:**

> Movement Distance was measured for Track 2 (7.24 m), Track 5 (16.94 m), Track 6
> (19.43 m). It is not available for Track 1, Track 4, so those tracks cannot be included
> in this comparison. Among the tracks that were measured, Track 6 recorded the largest
> measured movement distance at 19.43 m. **Tracks without a measurement are not ranked,
> so this is not a ranking of every track.**

## 6. Missing-data behaviour

| Status | User sentence |
|---|---|
| `MISSING` | Not measured in the available video data. |
| `UNAVAILABLE` | Not available from the current pipeline. |
| `NOT_VALIDATED` | Computed by the pipeline but not validated against independent ground truth. |
| `NOT_MEASURED` | This metric has not been measured. |
| `AMBIGUOUS` | The available evidence cannot resolve this measurement reliably. |
| `CONFLICTED` | Conflicting evidence was found, so no value is reported. |

Only `MEASURED` and `VALIDATED` permit a value. `display_or_absence()` deliberately has
**no `default=` parameter** — a default is how a zero gets in, and the caller supplying
one is always the caller who has not thought about what the zero will mean.

A **measured 0 is a real value**: available, formatted `0.00 m`, plotted, and compared
like any other. Treating it as missing would be the mirror of the bug this module
prevents — a player who genuinely did not move is a finding, not a gap.

## 7. Tests before / after

| | Modules | Passed | Failed |
|---|---|---|---|
| Before | 46 | **2702** | 0 |
| After | 47 | **2745** | 0 |

**43 new tests** in `test_deterministic_reports.py`. No test deleted. No validator
weakened, no bypass added, no model substituted.

**Three existing expectations updated** in `test_report_format.py`, each because this
brief specifies different wording and the old expectation is genuinely obsolete:

1. §6 disclaimer is now *"This describes measurement availability, not player
   performance"* (was "data availability, not performance") — the new wording names both
   measurement and player explicitly, so it is stronger.
2. §5 Case C is *"…not available for either Track 1 or Track 2 in this video"*. The old
   expectation described the one-sided case; when neither side has the metric there is
   nothing to half-compare.
3. The claim-gate cross-check now scans the claim sentences, for the reason in §9.

## 8. Regression results

Full suite green at 2745. All four pages and the landing app render under `AppTest`.
Server restarted, HTTP 200.

## 9. A real interaction, pinned rather than papered over

The limitation sentence this brief requires — *"…do not establish player skill, fitness,
**tactics**, or overall playing ability"* — contains a word the LLM claim gate bans. The
gate matches words, not intent, so a sentence **denying** a claim looks like one making
it. The same is true of `verdict_reason`: it explains that we do not say "performed
better" by containing the phrase.

This is harmless today only because deterministic reports never pass through that gate.
It would matter if the two were ever wired together, so it is pinned by
`test_27b_the_mandated_disclaimer_would_trip_the_word_gate` rather than left to be
rediscovered.

It is also why the word blacklist is used here **only as a cross-check**. The real safety
property is structural: `test_26` asserts that no f-string template in
`comparison_report.py` contains a judgement word. A blacklist catches the phrasings
somebody thought to ban; the templates have no others to catch.

## 10. Limitations and blockers

- **Nothing is `VALIDATED`.** No metric carries it, and none can until independent human
  ground truth exists. `MEASURED` means the pipeline computed it. **No validation against
  declared criteria has been run, so nothing here is claimed as validated.**
- **`CONFLICTED` is supported but never produced** by the current pipeline. The handling
  is implemented and tested against synthetic input only.
- **Case E is implemented as availability, not measurement quality.** A metric present on
  both sides but tracked far better on one is still compared. Distinguishing that needs a
  per-metric confidence the pipeline does not emit — so the honest state is that Case E
  currently covers the absent-on-one-side form, which is the form that occurs.
- **`metric_across` ranks the measured subset** when some tracks are unmeasured. It says
  so in the sentence, but a reader skimming could still take it for a full ranking. Strict
  `rank()` refuses instead, and that is what "who moved the most" uses.
