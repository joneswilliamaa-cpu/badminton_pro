# Contact detection: production readiness audit (round 4)

**For:** the project owner.

**Date:** 2026-10-11.

**Release state: `INTEGRATED_DISABLED`** (`scripts/contact_release_gates.py`, re-evaluated 2026-10-11 after the owner-approved regression re-run).

- **All five software gates pass,** including `regression_tests`. The evidence is a complete, valid full regression of this round's code: 55 / 55 modules executed, 0 startup crashes, 0 new failures (§7).
- **The next gate that fails is the missing independent dataset.** The other open gates are listed in §8.
- **History of this state:**
  - Before the re-run it read `IMPLEMENTATION_INCOMPLETE`, because the only post-change record was invalid.
  - That invalid record is preserved, not counted.

- **Not production-ready.** Nothing was enabled, deployed, committed, pushed, trained or calibrated, and no production process was restarted.
- **The independent evaluation that production requires cannot run.** There is no rights-cleared, consented footage, no second annotator or adjudicator, and no authorisation.
- **On development data, no configuration meets the proposed false-contact rate.**

**Companion reports:**

- `COURT_GEOMETRY_AND_IDENTITY_ALIGNMENT.md`
- `CONTACT_GROUND_TRUTH_AND_DATA_GOVERNANCE.md`
- `CONTACT_INDEPENDENT_EVALUATION.md`
- `CONTACT_PRODUCTION_ROLLOUT_AND_ROLLBACK.md`

## 1. Baseline (§1)

| item | finding |
|---|---|
| git | HEAD `bb4363a`, unchanged. The working tree carries the owner's earlier uncommitted changes plus this project's untracked files. Nothing was committed or pushed |
| entry point | `run_coach_dashboard.py` → `streamlit_app/dashboard/app.py` → `views/contact_stroke._result` → `contact_analysis_router.decide()`. Legacy: `contact_identity_service.apply(contact_stroke_service.analyse(...))` |
| configuration | `config/contact_dashboard_integration.json` (route `legacy`, sha `cc0592d2…`); `config/contact_production_flags.json` (`production_first_valid`, four flags false, `dafb06ae…`); `config/court_identity_alignment.json` (`enabled: false`, `9c4054ec…`). **All three unchanged this round** |
| served models | contact TCN `contact_offline_h15_tcn_E_full.pt` (`568aca8c8398b281`); stroke `BFMD_offline_tcn.pt` (`cb4b12b225660c1c`). Perception (RF-DETR, ViTPose, court model, tracker) runs in the analysis subprocess, unchanged |
| baseline reproduced | `CSS.analyse` on the fixture equals the recorded digest (runtime verification check 10); `contact_stroke_baseline.py verify` → **exit 0**: the only changed file is the owner-authorised view (10 Oct), 0 unauthorised, `analyse()` identical on all three stored analyses, candidate-layer parity 3 / 3 |
| the frozen final evaluation | **not re-run**: `final_runs.jsonl` sha `fd7900c2…`, unchanged. The project forbids re-using it |

**Data: consumed or fresh.**

| data | status |
|---|---|
| BFMD doubles, 30 units | consumed final test |
| High Serve, 181 units | consumed final test |
| BFMD singles, 12 matches | detector training |
| BFMD doubles, 31 units; the 4 held-out singles videos | development (the harness's `dev` mode) |
| fresh, rights-cleared footage | **none exists** |

**The dependency map** (flagged path; legacy unchanged):

```
view._result ── decide() ──▶ legacy: CSS.analyse ─▶ CID.apply                       (default)
                        └──▶ flagged: CAR.run
                               ├─ frame geometry: first decoded frame (court_policy.resolve_frame_size)
                               ├─ court: court_shot_plan/1  |  court_alignment/1 (if enabled)
                               ├─ FA.analyse ─▶ CSS.analyse per run (frozen service, unchanged)
                               ├─ production_layers.attach
                               │    timeline (frame_timeline/1, PyAV pts)
                               │    shuttle_trajectory/1 ─▶ candidates ─▶ contact_event_detector/1
                               │    player_evidence ─▶ doubles_attribution        diagnostics
                               ├─ CID.apply  |  identity_alignment (if enabled)
                               └─ monitoring (contact_monitoring/1)
```

## 2. What this round built (all behind switches that are off)

| brief § | module | what it does | tests |
|---|---|---|---|
| 2 court | `court_alignment.py` (extended) | keypoint validation (`MALFORMED_KEYPOINTS`); per-shot `valid_from_s` / `valid_to_s`, `source`, `geometry_confidence`, rejected counts | production pipeline test 14; alignment suite (12) |
| 3 timestamps | `timeline.py` (**new**, `frame_timeline/1`) | one frame → PTS → time mapping per video. Reliability `VERIFIED` / `UNVERIFIED` / `UNRELIABLE`; gaps, duplicates, VFR, seeks and count mismatch detected; nothing interpolated across a gap | tests 01–03, including the real VFR file |
| 4 trajectory | `shuttle_trajectory.py` (extended) | links on elapsed time; `PREDICTED` points capped (0 by default, 2 on the flagged path) with growing uncertainty; segments split at timestamp gaps; `OUTSIDE_COURT_REGION` is a flag only; provenance per point | test 04 |
| 5 events | `event_detector.py` (**new**, `contact_event_detector/1`) | CONFIRMED / CANDIDATE / REJECTED / UNVERIFIABLE, each with time, uncertainty interval, court, trajectory and player evidence, and a reason. **A prediction alone never confirms.** Fast exchanges are not merged | tests 05–07 |
| 6 attribution | `doubles_attribution.py` (extended) | adds wrist-motion agreement (rule 7). Motion never picks a player on its own; `NO_WRIST_MOTION_EVIDENCE` / `MOTION_EVIDENCE_CONFLICT` → UNKNOWN. Persistent ids reach the attribution record only | tests 08–09 |
| 7 ground truth | `annotation_workflow.py` (**new**) | label schema, agreement, adjudication queue, independent adjudicator, freeze hashes | test 12 |
| 8 evaluation | `evaluation_harness.py` + script (**new**) | arms A–H, frozen protocol, clustered intervals; `final` refuses | tests 10–11 |
| 9 gates | `release_gates.py` + script (**new**) | the state machine from recorded evidence | test 13 |
| 10 dashboard | `scripts/upload_path_verification.py` (**new**) | the real upload-to-output path, sandboxed | §4 |
| 11 observability | `monitoring.py` (extended), router | cuts, decode reasons, timeline, shuttle, events and abstention share, UNKNOWN share, latency | test 15 |

**Development observations** (not validation):

- **CFR uploads:** the timeline's PTS agree with `frame / fps` to 33 µs.
- **The VFR FineBadminton file (0025):** the gap before frame 440 is detected, and index/fps drifts 0.197 s within 600 frames.
- **One stored upload:** the event detector gave 6 CONFIRMED, 4 CANDIDATE, 3 REJECTED (for example, no observed shuttle near the served event) and 1 UNVERIFIABLE (its window truncated at the analysis end).

## 3. Development evaluation (summary of `CONTACT_INDEPENDENT_EVALUATION.md`)

**What the evaluation covered:**

- `DEVELOPMENT_DIAGNOSTIC` only: 395 units, 11 groups, 3,305 reference contacts;
- research-only, single-annotator labels;
- **not independent.**

| arm | precision | recall | false / min |
|---|---|---|---|
| A legacy | 0.761 | 0.586 | 11.49 |
| B per-shot court | 0.877 | **0.872** | 7.67 |
| G full | **0.913** | 0.807 | **4.82** |

**What the numbers show:**

- **The per-shot court** is the only component that raises recall in both disciplines. Its paired intervals exclude 0.
- **No arm reaches ≤ 2 false contacts per minute.**
- **In doubles,** every arm's recall lower bound is below 0.70.
- **Attribution** names a track for 8.8 % of G's doubles events. Its accuracy cannot be measured (no hitter labels).

## 4. The real dashboard path (§10)

| check | how | result |
|---|---|---|
| **upload to output** | `scripts/upload_path_verification.py 3`: the dashboard's `store_upload`, the exact `AnalysisRun` command (RF-DETR, ViTPose, court, tracker on 3 s of an earlier upload, 41 s), `load_analysis` / `frame_records`, the coach app rendered with AppTest at Contact & Stroke, then the view on three routes. **Only the storage roots point at a temporary folder** | **9 / 9** |
| — the details | legacy equals `CID.apply(CSS.analyse)`; flagged-off equals legacy; all six flagged layers `OK` on the fresh upload; PTS timeline; frame size 720 × 1280 from the decoded frame; the operator's uploads / analysis / annotated folders unchanged (41 files); no path in any output | |
| configuration scenarios and failure probes | `scripts/runtime_verification.py`, fresh processes, real app script | **10 / 10** |
| rollback drill | production readiness test 06 | pass |
| **the live 8502 process** | **not verified, not visited, not restarted.** Since 9 Oct it has run the hybrid-identity **trial** configuration, and it predates the view wiring. With the route `legacy`, old and new code give identical output, but whether it has re-imported the current modules cannot be established without touching it (defect D5) | **NOT VERIFIED** |

## 5. Protected files

| file | sha256 (prefix) | state |
|---|---|---|
| `streamlit_app/services/contact_stroke_service.py` (frozen) | `6aa2a68c0745b745` | byte-identical |
| live stroke pipeline fingerprint | `870a3bc8db682a00` | identical; the frozen external-validation manifest (`3124dc34…`) verifies |
| `streamlit_app/services/contact_identity_service.py` | `04a96aa20a3f5392` | unchanged |
| `streamlit_app/dashboard/views/contact_stroke.py` | `5c7bc1c70ae82166` | unchanged this round |
| `streamlit_app/services/shot_event_service.py` | `77ab3298ffa5b375` | unchanged |
| `config/unified_pipeline.yaml` | `26c3bd09a88c1bf1` | unchanged |
| `config/player_identity.yaml` (mode legacy) / `config/hybrid_identity.yaml` (disabled) | `6109858e…` / `071f282c…` | unchanged |
| contact / stroke checkpoints | `568aca8c…` / `cb4b12b2…` | unchanged |
| consumed final test `final_runs.jsonl` | `fd7900c2…` | unchanged, not re-run |
| plan v1 | `0c6b1098…` | unchanged |
| data-usage registry | `30edea41…` | unchanged (6 entries, chain OK) |
| all 59 protected files, before vs after this round | `dashboard_wiring_protection.py compare r4_before r4_after` | **exit 0: 0 changed**; live fingerprint identical; manifest `OK` before and after; rollback materials preserved; baseline verify exit 0 both times; git HEAD the same |

## 6. Files changed this round

| file | change |
|---|---|
| `src/contact_events/timeline.py`, `event_detector.py`, `evaluation_harness.py`, `annotation_workflow.py`, `release_gates.py` | **new** |
| `src/contact_events/shuttle_trajectory.py`, `player_evidence.py`, `doubles_attribution.py`, `production_layers.py`, `court_alignment.py`, `monitoring.py` | extended (§2) |
| `streamlit_app/services/contact_analysis_router.py` | flagged path only: the alignment provider takes timeline times; persistent ids on attribution records; latency under `monitoring.timing`. **Legacy route unchanged** |
| `scripts/contact_evaluation_harness.py`, `contact_release_gates.py`, `upload_path_verification.py` | **new** |
| `scripts/contact_stroke_tests.py` | the new suite added to the regression list. Opt-in `CONTACT_REGRESSION_LOG_DIR` keeps each module's full output, and `script_exit` keeps the script attempt's exit code beside a pytest fallback. **Logging only: nothing it judges changed** |
| `scripts/contact_regression_record_check.py` | **new**, read-only: is a record a real measurement (every expected module executed, no startup crash)? Did it pass? What does the release gate say on it, and on a known-invalid control? |
| `outputs/contact_stroke/regression_history/` | **new**: every full run preserved separately, with `INDEX.json` |
| `scripts/dashboard_wiring_protection.py` | `capture` / `compare` take labels |
| `tests/test_contact_production_pipeline.py` | **new**, 15 tests |
| `tests/test_contact_inference_hardening.py` test 19, `tests/test_contact_stroke_increment.py` test 25 | the allow-list of modules reachable from production extended by exactly `timeline`, `timebase` and `event_detector`, which the flagged path now imports. Trial modules stay forbidden |
| `tests/test_dashboard_flagged_integration.py` test 11 | `timebase` removed from the banned list, for the same reason, with a comment. **No assertion was weakened otherwise** |
| `outputs/contact_stroke/production_readiness/known_defects.json` | D1–D6 |
| `outputs/contact_stroke/production_readiness/regression_record_invalid.json` | **new**: why the recorded regression run is invalid |
| `reports/` | the five reports above |

**Three defects found and fixed this round:**

- **Wall-clock latency inside the compared result:** flagged integration test 08 caught it. It now sits under `timing`.
- **A regression gate blind to non-baseline suites:** it ignored failures in the project's own suites.
- **A regression gate blind to modules that never ran:** it ignored baseline modules that produced no summary.

**Both gate defects are tightened and tested** (production pipeline test 13).

## 7. Tests and regression

**Run directly, after the last code change** (`.venv313`, `PYTHONIOENCODING=utf-8`):

| suite | result |
|---|---|
| `tests/test_contact_production_pipeline.py` (**new**) | **15 / 15** |
| `tests/test_dashboard_flagged_integration.py` | 12 / 12 (after the latency fix; 11 / 12 before it, test 08) |
| `tests/test_court_identity_alignment.py` | 12 / 12 |
| `tests/test_production_readiness.py` | 8 / 8 |
| `tests/test_doubles_contact_intelligence.py` | 21 / 21 |
| `tests/test_contact_stroke_increment.py` | 29 / 29 |
| `tests/test_contact_evidence_diagnostics.py` | 20 / 20 |
| `tests/test_contact_inference_hardening.py` | 22 / 22 |
| `src/tests/test_contact_stroke_dashboard.py` | 50 / 50 |
| `src/tests/test_production_dashboard.py` | 18 / 18 |
| `src/tests/test_coach_dashboard.py` | 75 / 76: test_16, **pre-existing** (fails identically with the byte-exact pre-wiring view; recorded in round 3) |
| `src/tests/test_interactive_dashboard.py` | 66 / 67: test_28, **pre-existing** (a fragile August–September fixture; recorded in round 3) |
| `src/tests/test_player_display_names.py` | 62 / 62 |
| `src/tests/test_central_player_resolution.py` | 55 / 55 |
| `src/tests/test_match_format.py` | 20 / 20 |
| `src/tests/test_end_to_end_consistency.py` | 29 / 29 |
| `src/tests/test_player_identity_layer.py` | 31 / 31 |
| `src/tests/test_video_analysis_workflow.py` | 34 / 34 |
| `src/tests/test_performance_consolidation.py` | 16 / 16 |
| `src/tests/test_stroke_checkpoint_integration.py` | 13 / 13 |
| `tests/test_production_stroke_model.py` | 15 / 15 |

The log is `outputs/contact_stroke/production_readiness/suites_r4.log`.

**The full regression** (`scripts/contact_stroke_tests.py run`): **VALID, PASS.** The run is `r4_RERUN_20261011T053502`, in `outputs/contact_stroke/regression_history/`.

| item | value |
|---|---|
| approval | the project owner approved one controlled re-run. It was launched once, not interrupted, and nothing was stopped |
| command | `python -X utf8 scripts/contact_stroke_tests.py run`, with `python` = `.venv313` (3.13.14, the baseline's version; bare `python` here is the Microsoft Store stub). The four override environment variables were unset, and the rollout gate read `LEGACY_ALL_OFF` before the start |
| start → end | 2026-10-11 05:35:02 → 06:58:20 (+05:30); runner exit **0** |
| modules | **55 / 55 executed** (8 contact suites + 47 baseline); 0 startup crashes; 0 skipped; 0 without a summary. The 2 pytest-style modules ran via the fallback, with script exit 0 |
| tests | **2,850 passed, 4 failed** |
| the 4 failures | all pre-existing and the same tests as round 3: `test_bfmd_contact_recall` test_24, `test_rally_segmentation` test_48, `test_stroke_inference` online-checkpoint causal-safety, `test_stroke_model_training` test_11 |
| against the baseline | 47 modules compared, **0 new failures**; the 8 contact suites have 0 failures, including `test_dashboard_flagged_integration` at 12 / 12 |
| record check | `scripts/contact_regression_record_check.py` → **`VALID_PASS`** (`record_check.json`) |
| release gate on this record | `regression_tests` **PASS** → `INTEGRATED_DISABLED` |
| control: the gate on the preserved invalid record | `regression_tests` **FAIL** → `IMPLEMENTATION_INCOMPLETE`. It shows both detection paths on real evidence: a project-suite failure (`test_dashboard_flagged_integration`), and 46 modules that never ran |
| logs | the runner log, plus every module's full output (`modules/`, kept through the new opt-in `CONTACT_REGRESSION_LOG_DIR`) and `run_meta.json` |

**The earlier invalid run, preserved:** `regression_history/r4_INVALID_20261011T0417.*`, status `INVALID_NOT_A_MEASUREMENT`, superseded. What happened in it:

1. **Started:** the run began at 04:17 and recorded the 8 contact suites. This was **before** the latency fix, so it shows `test_dashboard_flagged_integration` at 11 / 12. The same suite passes 12 / 12 after the fix, run directly.
2. **Stopped:** I then stopped its shell to restart it on the fixed code.
3. **Left running:** the session's permission policy declined both stopping the left-over Python runner and starting a second run beside it. The runner continued alone.
4. **What it recorded afterwards:**
   - `test_bfmd_contact_recall`: 27 / 28, where test_24 is the known pre-existing failure.
   - **every one of the remaining 46 modules exited `3221225794` = `0xC0000142` (`STATUS_DLL_INIT_FAILED`) before running a test.** A runner orphaned from its console cannot start child processes.

**How the gate treats such a run:**

- **The gate counts those as failures.** It previously ignored a module that printed no summary, which would have let a run that never executed pass. That is fixed and tested.
- **The run overwrote the round-3 known-good record** (02:32: 47 baseline modules compared, **0 new failures**). Only its runner log survived, and it is preserved separately as `regression_history/r3_KNOWN_GOOD_20261011T0232.runner.log`.

**Never stop a running regression.** An orphaned runner cannot start child processes and overwrites `test_results.json` with a record that measures nothing. Every run is now preserved in `regression_history/` (`INDEX.json`).

## 8. Release gates (§9)

`python -X utf8 scripts/contact_release_gates.py` → `outputs/contact_stroke/production_readiness/release_gates.json`.

**Are the brief's criteria authorised?** I checked before applying them: **they are not.** Plan v1 records them as `PROPOSED`, and no authorisation file exists. So they were used only to describe development numbers, never to pass or fail anything.

| gate | status | evidence |
|---|---|---|
| acceptance criteria authorised | **FAIL** | plan v1: "PROPOSED …"; no `config/contact_acceptance_criteria_authorisation.json` |
| rights-cleared independent dataset | **FAIL** | dataset check `BLOCKED`: no frozen manifest; footage, people, dataset, exclusion, separation, authorisation unmet |
| independent evaluation passed (P LB ≥ 0.80, R LB ≥ 0.70, ≤ 2 FP/min) | NOT_RUN | `final` refuses; development figures fail ≤ 2 FP/min in every arm |
| singles and doubles documented | NOT_RUN | development diagnostics exist for both; independent results do not |
| no unresolved critical defects | **FAIL** | D1, D2 (fixes implemented, disabled), D4 (open) |
| regression tests | PASS | `r4_RERUN_20261011T053502`: 55 / 55 modules executed, 0 new failures, 0 project-suite failures, 0 modules without a summary (§7) |
| no contact from a prediction alone | PASS | production pipeline tests 05–06 |
| safe UNKNOWN / abstention path | PASS | doubles suite; production pipeline tests 06–09 |
| rollback tested | PASS | production readiness test 06; the upload check |
| configuration and cache isolation | PASS | runtime verification 10 / 10 (04:41) |
| human approval before activation | **FAIL** | none recorded |

## 9. Defects and blockers

| id | severity | status | what |
|---|---|---|---|
| D1 | CRITICAL | fix implemented, disabled | legacy first-valid court is unvalidated: flipped courts still yield contacts |
| D2 | CRITICAL | fix implemented, disabled | legacy timestamps are `frame / fps`, drifting up to 0.70 s on VFR files |
| D3 | MAJOR | fix implemented, disabled | the identity bridge uses the legacy court while flagged contacts use per-shot courts |
| D4 | CRITICAL | **open** | false contacts 4.7–11.6 per minute on development data against the proposed 2 |
| D5 | MAJOR | open | the live 8502 runtime is unverified (trial configuration; predates the wiring) |
| D6 | MAJOR | open | the best-evaluated arm (G, CONFIRMED events) is not what the dashboard would display |

**What blocks production:**

- **No independent evaluation** is possible: footage, people, tool, manifest, authorisations.
- **D4 needs new rights-cleared training data.** The plan is in the governance report, §6.
- **The acceptance criteria are not authorised,** and how "per minute" is read is undecided.

## 10. Configuration

**Unchanged:**

- the route is `legacy`;
- `court_policy` is `production_first_valid`;
- `shuttle_trajectory`, `temporal_contact`, `doubles_attribution` and `contact_diagnostics` are false;
- alignment is off;
- hybrid identity is disabled in production;
- identity mode is legacy.

**Gate:** `contact_rollout_gate.py` → `LEGACY_ALL_OFF`, 0 violations.
