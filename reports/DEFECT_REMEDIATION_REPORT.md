# Defect remediation report

For engineers and the project owner. Date: 2026-11-12.

**Rules followed:**

- Only confirmed defects were fixed. Each fix has a regression test that failed before it and
  passes after it.
- No model, checkpoint, threshold, production flag, rights record or hash-pinned file was changed.
- Files holding the owner's uncommitted changes were not edited; defects in them are tracked
  below.

**Severity scale:**

| Grade | Meaning |
| --- | --- |
| P0 | data integrity, security or incorrect output |
| P1 | broken feature or unreliable analysis |
| P2 | accuracy or performance |
| P3 | UI or maintainability |
| P4 | documentation |

## 1. Fixed

### D1 (P1): a frame marked valid could publish a court homography outside its own bound

**Where:** `player_tracking/court_mapper.py:CourtMapper.infer_batch`, plus a new helper
`court_dataset_full.court_fit`. `court_fit_residual` behaves exactly as before for its other
callers.

**Reproduce:**

- `tests/test_court_published_homography.py`;
- `evaluation/benchmarks/court_keypoints.py` part A: 24 keypoints, 3 px noise, 10–12 shifted by
  20 px.

**Expected:** a frame marked valid publishes a homography that meets the validation bound
(`max_fit_residual_m` = 0.5 m).

**Actual:**

- Validity came from an image→court RANSAC fit (0.25 m threshold, median residual).
- The published homography was a second, independent court→image fit (3 px), inverted, that
  nothing checked.
- 3 of 840 trials were valid at about 0.16 m while the published court was misplaced by
  **0.52–0.89 m**.

**Root cause:** two estimators, one validated and one published.

**Fix:** publish the validated fit.

- `fit_residual_m` is now the published homography's own residual.
- Alternatives were measured over the same 840 trials:

| Option | Misses | Extra rejections | Mean error on clean inputs |
| --- | --- | --- | --- |
| Publish the validated fit (chosen) | 0 | 0 | 0.0130 m (was 0.0134) |
| Consistency check on both fits | 0 | 8 | — |

**Before / after:** see §3.

**Regression test:** 5 tests. Tests 01 and 02 failed before the fix; all 5 pass after it. The
existing `tests/test_court_mapping.py` (11) still passes.

### D2 (P1): the scoreboard reader confidently misread a board a few pixels off its calibration

**Where:** `src/scoreboard/ocr.py:glyphs`.

**Reproduce:**

- `tests/test_scoreboard_edge_glyph.py`;
- `evaluation/benchmarks/scoreboard_ocr.py`, condition `camera_shift` (graphic moved ±6 / ±4 px).

**Expected:** a score the reader cannot see cleanly is UNCERTAIN or UNREADABLE, never a wrong READ.

**Actual:**

- The left edge of the row crop caught a sliver of the light name plate.
- It was classified as "1" (score 0.70–0.75, above the 0.70 bar), so "3" was READ as "1 3".
- **49** confidently wrong reads per template set. Downstream they invented games `[1, 1]` and
  produced a wrong match result.

**Root cause:** a digit-height component touching the crop edge was treated as a glyph.

**Fix:** such a component is noted `GLYPH_AT_CROP_EDGE`, which makes the reading UNCERTAIN.

**Before / after:** see §3.

**Regression test:** 3 tests. Tests 01 and 03 failed before the fix. The existing
`tests/test_scoreboard_ocr.py` (15) still passes.

### D3 (P2, security): user and model text rendered as HTML in the coach chat

**Where:**

- `streamlit_app/dashboard/views/ai_coach.py:_render_turn`;
- `streamlit_app/dashboard/pillars/coach_dashboard.py:_chat_history`.

**Reproduce:** `tests/test_chat_html_escaping.py` asks a question containing `<img onerror>` and
`<iframe>`.

**Expected:** the text is shown as text.

**Actual:** the markup reached `st.markdown(unsafe_allow_html=True)` verbatim. Streamlit 1.62
renders that path with `rehype-raw` and no DOMPurify.

**Fix:** `html.escape` on the question and on every sentence.

**Regression test:** 2 tests, failing before and passing after.

### D4 (P4): the runtime model registry named the wrong loader for the person detector

**Where:**

- `config/runtime_model_registry.json` (`rt.person-detector.loader`);
- `reports/RUNTIME_MODEL_INVENTORY.md` (one row).

**Actual:** both said `src/components/rfdetr_backend.py`. The code path is
`src/components/detectors.py:PersonComponent` → `player_tracking/person_detector.py:PersonDetector`.

**Fix:** the text was corrected. No status changed, and `check_release_readiness.py
model-registry` passes.

## 2. Open: confirmed but not fixed, with the reason

| # | Severity | Defect | Where | Why it is not fixed |
| --- | --- | --- | --- | --- |
| O1 | P1 | Contact side attribution: the alternation prior drops side accuracy from 0.95 to 0.61 after a missed contact, below the geometric cue alone (0.87) | `src/contact/detect.py`, `src/contact/association.py:associate_sides` | a decoder change must be validated on real contacts: data requirement |
| O2 | P2 | Doubles partners swap slots after a depth occlusion (slot IDF1 0.74) | `src/doubles_slots`, tracker | needs appearance re-ID (BLOCKED, no approved model) |
| O3 | P2 | Player filter keeps a seated umpire 1.2 m outside the sideline as `is_player=true` | `configs/tracking.yaml player_filter.court_margin_m` | threshold decision needing real evidence; slots already exclude it |
| O4 | P2 | Position jitter integrated into distance and speed (+56% to +303%) | `src/components/player_performance.py` | smoother parameters need real reference paths |
| O5 | P2 | Court validity does not bound extrapolation (half court hidden → valid, 0.42 m error) | `court_mapper.py` | needs a coverage rule validated on real venues |
| O6 | P2 | Only offline (non-causal) contact/stroke inference; online checkpoint incompatible | `src/stroke/stroke_inference.py` | retraining or owner decision |
| O7 | P3 | Pipeline `Stopwatch` and failure counter accumulate across `run()` calls on one instance (reported warm stage times 593 / 889 ms against a true ~295 ms) | `src/unified_pipeline.py` | **hash-pinned file** |
| O8 | P3 | No try/finally around `reader.release()` in `run()` | `src/unified_pipeline.py` | hash-pinned (measured: released once the error is handled) |
| O9 | P2 | Concurrent uploads share one staging file | `streamlit_app/services/pipeline_service.py` | file holds uncommitted user changes |
| O10 | P2 (security) | The other `unsafe_allow_html` renders across 54 dashboard files interpolate unescaped values, including display names the owner types | dashboard components and views | label sources hold uncommitted user changes |
| O11 | P3 | `load_analysis` defined twice | `pipeline_service.py` | uncommitted user changes |
| O12 | P3 | Silent CPU fallback; runtime estimate assumes 3.1 fps | `unified_pipeline.py`, `pipeline_service.estimate_runtime` | pinned / user changes |
| O13 | P3 | Stroke model labels mid-rally contacts as serves (synthetic evidence) | stroke model | model behaviour; retraining |
| O14 | P3 | Coach does not answer "which player covered more distance" directly, and does not recognise zone, pattern, improvement or evidence questions | `services/ai_coach/coaching_modes.py` | product scope; the refusal is honest |
| O15 | P3 | The coach uses two numberings in one conversation: "Player 1" (near slot S1) and "PLAYER_01" (far court half), without saying they differ | coach event facts | design decision recorded in earlier rounds; needs owner wording |
| O16 | P2 | Scoreboard localisation is manual | `src/scoreboard` | feature gap |
| O18 | P1 | Three pages give three rally answers for one analysis (Contact & Stroke and Performance 8; Rallies and Overview "none produced"; Shots "0"): three rally sources, and an unmeasured count shown as 0 | `rally_service.summary`, `video_analysis_service.match_analytics`, `contact_stroke_service._rally_block`, `views/shots.py` | choosing the canonical rally source is a product decision; three pages and their pinned tests depend on it |
| O19 | P3 | The pipeline's own stage timing and failure count are wrong on a reused instance (see O7); the benchmark records per-run deltas instead | `src/unified_pipeline.py` | hash-pinned |
| O17 | — | RF-DETR loader warns "falling back to flat slice" with `group_detr=13` | rfdetr 1.9.1 | not confirmed as a defect: detection quality on licensed data is plausible (recall 0.914, mean IoU 0.795) |

## 3. Before / after metrics

| Defect | Metric | Before | After | Records (before → after) |
| --- | --- | --- | --- | --- |
| D1 | valid frames whose published court is off by more than 0.5 m (840 trials) | 3 | **0** | `court_geometry_invariant-20261112T035338Z-1c9cf5` → `-T052652Z-3cb57a` |
| D1 | worst published error on a valid frame | 0.891 m | 0.408 m | same |
| D1 | mean error, clean keypoint sets | 0.0134 m | 0.0130 m | scratch comparison over the same 840 trials (§1) |
| D1 | rendered courts, median reprojection error (static 720p / half hidden) | 0.038 / 0.422 m | 0.042 / 0.243 m | `court_keypoints-20261112T035409Z-b67ff2` → `-T052723Z-18962b` |
| D2 | confidently wrong reads, all conditions, both template sets | 98 | **0** | `scoreboard_ocr-20261112T042024Z-536e24` → `-T053216Z-38592a` |
| D2 | camera shift: rally winners recovered / match result | 102 of 111 / wrong | 109 of 111 / correct | same |
| D2 | camera shift: READ share | 0.73 | 0.60 (the rest abstains) | same |
| D3 | hostile markup reaching the page | `<img onerror>`, `<iframe>` verbatim | escaped | `tests/test_chat_html_escaping.py` |
| D4 | registry loader for `rt.person-detector` | `src/components/rfdetr_backend.py` | `player_tracking/person_detector.py` | `config/runtime_model_registry.json` |

**Regression tests added to the runner:**

- `tests/test_court_published_homography.py` (5);
- `tests/test_scoreboard_edge_glyph.py` (3);
- `tests/test_chat_html_escaping.py` (2);
- `tests/test_evaluation_framework.py` (14);
- `tests/test_full_validation_pipeline.py` (8).

**Also run:**

- existing suites touched by the fixes: `tests/test_court_mapping.py` (11) and
  `tests/test_scoreboard_ocr.py` (15), both pass;
- the coach dashboard rule suite: see `FULL_REGRESSION_REPORT.md`.
