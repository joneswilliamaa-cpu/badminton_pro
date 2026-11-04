# Dashboard — Advanced Classification and Analyst Features

Status: **implemented and verified**. Nothing was retrained, promoted, or overwritten.

| | |
|---|---|
| New page | `stroke_analyst` — 🧪 Analyst (14 pages total; view and navigation registries agree) |
| New service | `streamlit_app/services/stroke_review_service.py` |
| New tests | `src/tests/test_stroke_analyst_dashboard.py` — **52 passed, 0 failed** |
| Mutation campaign | **12 injected defects, 12 killed, 0 survived**; source restored byte-identical |
| B-10 freeze | **23 files, 23 identical, 0 changed** |
| Model status | `RESEARCH_ONLY` / `DO_NOT_SHIP` / `production_ready: False` — unchanged |

---

## 1. Four deviations from the brief, and why

These are the places where following the brief literally would have broken something.
Each is a deliberate choice, not an oversight.

### 1.1 The rally identifier is `source_rally_key`, never `rally_id`

The brief's rally schema specifies `"rally_id"` as a JSON key. Emitting that key would
break two unrelated test modules.

`src/eval/rally_corpus.scan_for_rally_labels` walks this repository **recursively** and
treats a *quoted* rally key inside any `.json`, `.csv`, `.txt`, `.yaml`, `.yml`, `.srt`
or `.vtt` file as a candidate **project rally ground truth**. A dashboard export landing
anywhere under the repo would be read as an annotation corpus that nobody produced, and
`test_bfmd_bridge.test_28` and `test_rally_segmentation.test_48` would fail.

Fourteen keys are scanned. Derived references are therefore `source_rally_key` (the
corpus's own value — which is already the field name used in the run's `test.jsonl`) and
`rally_ref` (the display label, `R001`…). `test_35` writes every artefact the service
can produce and asserts none of the fourteen appears, **and** that the safe key does —
so the check cannot pass by emitting nothing.

The scanner still reports exactly the 12 pre-existing BFMD candidates it reported before
this work. **The artefact was fixed, never the scanner.**

### 1.2 Output filenames carry a session prefix

The brief asks for immutable originals at `outputs/predictions/original_predictions.json`
and corrections at `outputs/annotations/manual_corrections.json`. Those two requirements
conflict: with a fixed filename and genuine immutability, the **second** session could
never write at all, and the first session's file would be the only evidence the dashboard
ever produced.

The directories are exactly as specified. The filenames are
`<session>_original_predictions.json` / `<session>_manual_corrections.json`.
`write_predictions` refuses to overwrite (`ImmutableOutputError`); corrections append.

### 1.3 Rally boundaries are annotated or candidate — never assumed, never validated

The brief says not to assume a fixed frame gap without checking the pipeline. Checked:

- When records carry the corpus rally key, grouping is **exact** and marked
  `RALLY_ANNOTATED`.
- Otherwise strokes are grouped on the pipeline's **declared** `end_gap_seconds = 1.0`,
  read from `src.experimental_full_stack.DECLARED_PARAMETERS`, and marked
  `RALLY_CANDIDATE`.

That value is **declared, not calibrated** — `config/unified_pipeline.yaml` leaves it
`null` precisely because no rally ground truth exists to calibrate against. Every rally
carries `validation: NOT_VALIDATED` under **both** bases.

The difference is not cosmetic. On the same 400 held-out records:

| basis | rallies | avg strokes | avg duration |
|---|---|---|---|
| source annotation | **54** | 7.41 | 6.67 s |
| declared gap | 232 | 1.72 | 0.60 s |

The gap basis over-segments badly here because a held-out test partition is a *sample of
strokes*, not continuous video. The page says so when it falls back.

### 1.4 No attacking/defensive grouping is computed

The brief's analytics section invites tactical counts. This project has never approved a
mapping from stroke class to tactical intent — that is the open DEFENCE-axis question —
so inventing one would put an unapproved taxonomy into an analyst report.
`stroke_analytics` returns `tactical_grouping: None` with the reason attached, and
`test_28` pins it.

---

## 2. Phase 7 (video overlay): implemented, but nothing to draw on

`find data/ -iname "*.mp4"` returns **zero files**. ShuttleSet22 distributes annotations
only; this repository holds no footage for these records.

So the overlay is implemented and tested as code, and the page states plainly that no
video is rendered rather than showing an empty player:

- `overlay_plan(...)` — pure, no cv2, no I/O: what *would* be drawn on a frame.
- `draw_overlay(frame, ...)` — renders onto a **copy**; `test_51` proves the caller's
  frame is untouched and that a frame holding only a serve stays blank.

**An unsupported serve produces no overlay entry at all** — not even the word "serve".
There is no vector behind it, so any text would be a classification nothing computed.

---

## 3. Five defects found — two in my logic, three caught by the repo's own guards

**A contradiction in the audit record.** The first version counted a `LOW_CONFIDENCE`
prediction as *rejected* while also counting it as *successful* — 400 successful and 210
rejected out of 400 attempts. A low-confidence prediction **is** a prediction.
`summarise()` already drew the line correctly; the audit now agrees with it. (`test_37`)

**A rally key that restarts.** The corpus numbers rallies from 1 in *every set file*.
Grouping on `(match, rally key)` alone fused set1 rally 1 with set3 rally 1 into one
impossible rally spanning the match. Identity is now `(match, set file, rally key)`.
(`test_21`)

**A forbidden call.** `test_streamlit_dashboard.test_58` forbids any module under
`streamlit_app/` from calling `build_production_config(` — a dashboard that can *build* a
production config can enable things it is only supposed to report on. My first
`rally_end_gap_seconds()` did exactly that, taking that module from 110/0 to 109/1. It
now reads `DECLARED_PARAMETERS` instead. Back to **110 passed, 0 failed**.

**An import read as a module path.** `test_interactive_dashboard.test_67` walks every
dashboard file and resolves each `X.attr` against the module `X` was imported from. My
`from src.experimental_full_stack import DECLARED_PARAMETERS` followed by
`DECLARED_PARAMETERS.get(...)` made it try to import a *dict* as a submodule, taking that
module from 66/1 to **65/2**. Now imported as a module alias, the repo's existing
convention. Back to **66 passed, 1 failed**.

**A navigation exhaustiveness guard.** `test_coach_dashboard.test_07` asserts the section
list is exhaustive (`len(labels) == len(original) + len(added)`). Adding the Analyst page
made it 14 against an expected 12.

  Worth flagging: **this guard was already failing before this task.** The count was
  already 13 because the *previous* task added the Classifier page without naming it
  here, and that task's full-suite run never completed, so it went unreported. The guard
  is now extended to name both new sections — the way its own docstring documents it
  being extended twice before — and I verified it still refuses an unnamed extra section
  **and** a reordering, so it is not merely widened into uselessness.

I also walked into a **self-reference trap** of the kind this repo has hit four times:
`test_40` banned the substring `"combined"` in the comparison view and matched my own
sentence saying the two runs are *never combined*. It now asserts the structure — that
no scalar metric exists outside the per-run blocks — rather than hunting for a word.
(A second bite: `isinstance(True, int)` is `True` in Python, so `available: True`
counted as a scalar metric.)

## 4. B-10 and B-5 stay apart

The comparison tab **reads** `reports/step9_b5_vs_b10_comparison.json` and recomputes
nothing.

| | B-10 (official) | B-5 (comparison) |
|---|---|---|
| status | `APPROVED_OFFICIAL` | **`PROVISIONAL_COMPARISON`** |
| strategy | `OPTION_B_10_FEATURE` | `OPTION_B_5_FEATURE` |
| model | `random_forest` | `hist_gradient_boosting` |
| test samples | 17,838 | 19,988 (paired: 17,838) |
| macro-F1 | 0.4229 | 0.2039 (paired: 0.2037) |

`b5_promoted: false`, `official_strategy_unchanged: true`. No blended figure exists
anywhere in the view; `test_40` fails if one appears. The two runs used **different test
populations**, so a single combined number would describe nothing.

---

## 5. Measured behaviour on 400 held-out records

Confidence bands (thresholds 0.70 / 0.50 / 0.40):

| band | count | share |
|---|---|---|
| HIGH | 77 | 19.2% |
| MEDIUM | 113 | 28.2% |
| LOW | 82 | 20.5% |
| REVIEW_REQUIRED | 128 | 32.0% |
| NOT_APPLICABLE | 0 | 0.0% |

The 32% review rate is consistent with a macro-F1 of 0.4229. It is not flattered.

`NOT_APPLICABLE` is a record with **no confidence at all** — an unsupported serve — and
is deliberately not folded into `LOW`, which would make a serve look like an uncertain
stroke rather than an unclassifiable one (`test_03`).

The `MEDIUM` floor is **imported from** `stroke_classification_service.LOW_CONFIDENCE_BELOW`
rather than retyped, so a record can never sit in MEDIUM while carrying a low-confidence
warning from the same pipeline (`test_04`).

---

## 6. Constraint compliance

| # | Constraint | How it holds |
|---|---|---|
| 1 | Do not retrain | No training call exists in either new module |
| 2 | Do not modify B-10 or the strategy | Freeze verified: 23 files, 0 changed |
| 3 | Do not overwrite artifacts | Outputs go to `outputs/`; `test_50` forbids `artifacts/` |
| 4 | Preserve model/strategy metadata | Read-only via `model_status()` |
| 5 | Keep B-10 and B-5 separate | Separate blocks; `test_40` |
| 6 | B-5 stays `PROVISIONAL_COMPARISON` | `test_39` |
| 7 | Preserve safety status | `test_46`; banner on every tab |
| 8 | Never fabricate serve coordinates | No vector is ever constructed |
| 9 | Never use `landing_x/y` as serve contact | Neither name appears in either module |
| 10 | Serves are `UNREPRESENTABLE_SERVE` | `test_29`, `test_42` |
| 11 | No production-certified framing | Analytics tab labelled RESEARCH ANALYTICS |
| 12 | Reuse existing modules | Class map, thresholds, rally gap, release gate all read |

Plus: filtering never deletes (`test_09`, `test_34`), originals are immutable
(`test_14`), corrections append (`test_15`), the audit log is stored separately and
appends (`test_38`), and **there is no promotion control** — `test_36` is an AST
call-site check, not a substring ban, because these modules' own docstrings state that
promotion is impossible here.

---

## 7. Test results

Verified directly, after the final fix:

| module | result | baseline |
|---|---|---|
| `test_stroke_analyst_dashboard` | **52 passed, 0 failed** | new |
| `test_stroke_classification_dashboard` | 15 passed, 0 failed | unchanged |
| `test_streamlit_dashboard` | 110 passed, 0 failed | restored (I had broken it to 109/1) |
| `test_rally_segmentation` | 113 passed, 0 failed | unchanged |
| `test_domain_review_approval` | 75 passed, 0 failed | unchanged |
| `test_stroke_governance` | 33 passed, 0 failed | unchanged |
| `test_step9_comparison` | 26 passed, 0 failed | unchanged |
| `test_comparison_scope` | 15 passed, 0 failed | unchanged |
| `test_phase1_gate` | 23 passed, 0 failed | unchanged |
| `test_serve_data_audit` | 15 passed, 0 failed | unchanged |
| `test_shot_serve_dashboard` | 75 passed, 2 failed | **identical to baseline** |
| `test_stroke_rally_dashboard` | 57 passed, 1 failed | **identical to baseline** |
| `test_interactive_dashboard` | 66 passed, 1 failed | **identical to baseline** |

The four pre-existing failures are byte-identical to the recorded baseline and are
untouched by this work (`test_12`/`test_35` in shot-serve, `test_20` in stroke-rally,
`test_28` in interactive).

One further note: `test_ai_analysis_ui` reports 34 passed / 1 failed **inside the full
suite** but passes cleanly on its own. It reports exactly the same 34/1 in both baseline
suite logs recorded before this work began, and it imports nothing this task touched — a
pre-existing suite-order interaction in `narration_service`, not a regression, and out of
scope here.

**The whole-suite run is still in progress** on `test_bfmd_contact_recall`, which is slow
(video processing) and did not complete within the prior sessions either. The subset
above was run directly and is the evidence for this report; I have not claimed a
whole-suite pass.

---

## 8. What this page still cannot tell you

- **Rally boundary accuracy is `NOT_MEASURED`.** No rally ground truth exists anywhere
  in this repository, under either grouping basis.
- **No serve is ever classified.** `hit_x`, `hit_y` and `hit_area` are absent for all
  4,083 serves in the corpus. `hit_height` is present — the gap is the *coordinate*
  specifically.
- **These are held-out annotations, not live video.** The classifier is not fed this
  project's pipeline output: nine of its ten features have near-zero distributional
  overlap with the pipeline's same-named measurements, so the domain guard refuses
  rather than scores.
- **Promotion to production remains a human governance decision** recorded outside the
  dashboard.
