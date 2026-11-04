# Hitter attribution and landing estimation: stage 2

**Report version:** 1 (2026-11-01).

**Superseded in part (later on 2026-11-01, `reports/DASHBOARD_WIRING_20261101.md`):**
- **The dashboard wiring was approved by the owner and applied:** the patch, the three-name allow-list exception, and one caching fix. Sections 7.2 and 8 no longer describe the router.
- **Court selection was approved, but stopped:** every route needs production flags on, an approval record, re-frozen manifests or restricted data. Section 7.1 still holds.

**What this round did:** it verified the layers built on 2026-10-28 (`reports/HITTER_LANDING_INTEGRATION.md`) against this brief's expected behaviour, and closed the gaps it found.

**What it did not do:**
- Both owner decisions stay **BLOCKED** and unapplied: the court-selection change and the coach-dashboard wiring.
- Everything stays off.
- Nothing is committed.

**Inputs used:** synthetic data only. That means generated records, and the one video the project's rights gate clears, which is the synthetic demo. No real video, stored analysis or dataset was opened, decoded or hashed. No model was trained, fine-tuned or downloaded.

## 1. What was inspected

**Code:**
- the layers: `src/contact_events/hitter_attribution.py`, `landing_estimate.py`, `trajectory_layers.py`, `synthetic_rally.py`;
- the analysis result they attach to (`contact_stroke_service.analyse` → `contact_identity_service.apply`);
- court selection and validation: `court_frame_for` (first-valid) and `court_policy` (the per-shot plan, `check_quad`);
- the `courtside_viz` path (adapter, render, orchestrator);
- the router (`contact_analysis_router.py`);
- the rollout gate, the flags, and the production-reachability tests.

**State:**
- git status;
- the protected-file list;
- both rollback folders and their snapshots;
- the last two reports.

**Previous reports were not trusted until checked.** Every claim used here was verified:
- all 27 files in the last rollback snapshot match their recorded sha256;
- nothing changed in `src`, `streamlit_app`, `config`, `tests`, `scripts` or `courtside_viz` after 2026-10-29 01:00;
- `CURRENT_RUN` is `trajlayers_RUN_20261028T232653`;
- the router is byte-identical to HEAD (`git hash-object` = blob `e7429379`);
- the layer switch file does not exist;
- `LEGACY_ALL_OFF` holds, with 9 flags, none on.

## 2. What was already implemented

| component | state found |
|---|---|
| side-first hitter attribution | implemented, tested, OFF; attached on the gated `courtside_viz` path only |
| landing estimation | implemented, tested, OFF; same path |
| switch and `attach()` | implemented; the switch file is absent (off); rollout lists both layers as BLOCKED |
| `courtside_viz` view | draws a landing cross and a side-first line |
| coach dashboard wiring | **tested, then reverted, not integrated**; the patch `outputs/trajectory_layers/dashboard_wiring_proposal.patch` still applies cleanly (`git apply --check -p2`, exit 0) |
| court selection | production still uses the first-valid court; `shot_consensus` is behind the off rollout flag |
| pending work | everything since commit `530a38d` is uncommitted (126 `git status` entries at the start of this round) |

**Dashboard integration is blocked by existing guardrails.** Wiring the layers into the coach dashboard makes three new modules reachable from production entry points. Two tests forbid that unless their allow-lists are extended:
- `tests/test_contact_inference_hardening.py` test 19;
- `tests/test_contact_stroke_increment.py` test 25.

Both lists hold 21 entries, and neither names the new modules. Extending them is an allow-list exception, which this brief forbids.

## 3. What changed (each change closes a verified gap)

| # | gap found | change |
|---|---|---|
| A | The attribution rule decided the side from the detector ALONE when the shuttle's path could not (`DETECTOR_ONLY`), and from the path alone when the detector gave no side. The brief requires the side from the shuttle path, with the detector agreeing, and no fallback that skips validation. | **`side_first_hitter_attribution/2`:** the side is decided only when the path resolves it AND the detector's side agrees. Otherwise the result is UNKNOWN, with SIDE_UNRESOLVED, the new DETECTOR_SIDE_UNAVAILABLE, or SIDE_EVIDENCE_CONFLICT. **Consequence:** a serve, where no shuttle is seen before the contact, is now UNKNOWN. Coverage falls, and no guess is made. |
| B | No test of the layer under a **collapsed** first-valid court, the problem video's shape. Only a rotated one was tested. | Test: the existing hitter rule refuses every contact on that court, while the layer, using the shot's validated court, binds the true hitters. |
| C | Landing positions were reported to the **millimetre** next to an uncertainty of about 0.1 m: false precision. | **`shuttle_landing_estimate/2`:** metres are reported to 0.01 m, and the uncertainty is **rounded up** to 0.01 m, so it is never shown smaller than it is. The near-origin coordinate is the reflection of the rounded value. |
| D | Four refusal conditions had no test, or no test that pinned the reason: a camera cut, an implausible jump, a contact outside the records, and no frame size. | One synthetic scenario per refusal reason. A completeness test checks that **all 14** landing refusal reasons are reached. |
| E | Nothing tested that the layers never run when the gate refuses, the stage order, or that no other production code calls `attach()`. | Tests: an uncleared video is refused before any layer runs, even with the layers switched on. A cleared one runs gate → byte check → perception → analysis → layers → diagnostics → view → render, once each. A static scan of every top-level package finds exactly one production caller, the gated orchestrator, after its gate. |
| F | The view did not label a **refused** landing at all. Estimates were not marked as unverified, and showed no uncertainty. | The view now reads `landing (est.) IN +/-0.10 m, unverified` and `landing refused: <reason>`. The side-first line reads `side-first (unverified): T2 bottom` or `side-first: UNKNOWN <reason>`. The mini-court carries the legend `landing = estimate, unverified`. With the layers absent, the view is exactly what it was. |

**Schema and downstream compatibility:**
- **No key was added, removed or renamed in either layer's records.** Only values changed:
  - `side_evidence.decided_by` can no longer be `DETECTOR_ONLY` or `TRAJECTORY`;
  - one new reason string is possible;
  - landing numbers are rounded to the centimetre.
- **Readers are unaffected.** The only consumers are this round's tests and the `courtside_viz` adapter, and the adapter reads only `attribution`, `track_id`, `side`, `confidence`, `reasons` and the landing values. A repository search found no other reader of `decided_by`.
- **The version strings changed,** so a /1 result cannot be mistaken for a /2 one: both schema strings, and therefore the cache-key part.

**Not changed:** production court selection and the dashboard router (section 7), every protected or fingerprinted file, every flag, and every rights or governance record.

## 4. Files changed

| file | change |
|---|---|
| `src/contact_events/hitter_attribution.py` | gap A (the side rule /2, the new reason, docstring) |
| `src/contact_events/landing_estimate.py` | gap C (centimetre precision, uncertainty rounded up, /2) |
| `tests/test_hitter_attribution.py` | gaps A and B; 13 → 15 tests |
| `tests/test_landing_estimate.py` | gaps C and D; 13 → 15 tests |
| `tests/test_trajectory_layers.py` | gap E (the single-caller and order scan); 10 → 11 tests |
| `tests/trajectory_layers_mutation.py` | 42 → 45 mutants (two fallback mutants replace the one that no longer applies; precision mutants) |
| `courtside_viz/render.py` | gap F (labels, legend, refusal notices, `layer_labels` returned only when a layer ran) |
| `courtside_viz/tests/test_courtside_viz.py` | gaps E and F; 20 → 21 tests |
| `courtside_viz/tests/mutation_check.py` | 27 → 31 mutants |
| `courtside_viz/README.md` | the labels and the side rule |
| `reports/HITTER_LANDING_INTEGRATION.md` | a "superseded in part" note only |
| new: `reports/HITTER_LANDING_STAGE2.md`; `outputs/trajectory_layers/smoke_synthetic_v2.{json,py}`, `court_consensus_comparison_synthetic_v2.json` | this round's records (last round's are kept) |

## 5. Tests and regression

All were run under the restricted-video guard (deny mode).

| module | result | note |
|---|---|---|
| `tests/test_hitter_attribution.py` | 15 / 0 | |
| `tests/test_landing_estimate.py` | 15 / 0 | |
| `tests/test_trajectory_layers.py` | 11 / 0 | |
| `courtside_viz/tests/test_courtside_viz.py` | 21 / 0 | outside the runner by design (its isolation test forbids naming it under `scripts/`) |
| `tests/test_restricted_video_guard.py` | 8 / 0 | the guard |
| `four_player_annotation/tests/test_four_player_annotation.py` (the rights gate) | 51 / 1 | **pre-existing:** test 15, `src\stroke_doubles\court_side_validation.py:774 FILE_PATH`, failing since 2026-10-22. While writing this round's new scan test, its draft named that package and added a second item. That was fixed: the scan discovers the packages instead of naming them, and test 15 is back to its single pre-existing item. |
| `four_player_annotation/tests/test_hitter_ground_truth.py` | 19 / 1 | **pre-existing:** test 07, the guard refuses a subprocess call naming `synthetic_demo.mp4`; identical in the last two rounds |

**Mutation checks:**

| check | result | survivors |
|---|---|---|
| `tests/trajectory_layers_mutation.py` | **45 / 45** killed, final files | none; 0 restricted attempts; nothing left behind |
| `courtside_viz/tests/mutation_check.py` | **31 / 31** killed | none; 0 restricted attempts; nothing left behind |

**Guarded regression:** run `trajlayers2_RUN_20261101T012123`, through `scripts/guarded_regression.py` in deny mode. It is now `CURRENT_RUN`.

| | baseline `trajlayers_RUN_20261028T232653` (the code before this round) | this round |
|---|---|---|
| record check (`scripts/contact_regression_record_check.py`) | VALID_PASS | **VALID_PASS** |
| modules executed | 77 / 77 | **77 / 77**; none added or removed; none incomplete |
| tests | 3316 passed / 4 failed | **3321 passed / 4 failed** |
| new failures | – | **0** |
| restricted-video guard | 0 attempts | **0 attempts** over 118 guarded processes |
| release gate on the record | INTEGRATED_DISABLED | **INTEGRATED_DISABLED** |

**The record check is not vacuous.** It was run with the known-invalid control record `r4_INVALID_20261011T0417`, and it rejected that record (INVALID_INCOMPLETE, 46 modules without a summary).

**Changes in the counts are only this round's tests:**
- attribution 13 → 15;
- landing 13 → 15;
- trajectory layers 10 → 11.

That is +5 in total. In the attribution file, test 01 was renamed, so it shows as 1 removed and 3 added. The `courtside_viz` suite runs outside the runner, so its +1 is not counted here.

**The 4 failures are the baseline's, by name:**
- `src/tests/test_bfmd_contact_recall.py` test 24;
- `src/tests/test_rally_segmentation.py` test 48;
- `src/tests/test_stroke_inference.py` `test_the_online_checkpoint_is_causal_safe`;
- `src/tests/test_stroke_model_training.py` test 11.

None touches a file this round changed.

**Records:**
- `outputs/contact_stroke/regression_history/trajlayers2_RUN_20261101T012123/` holds `run_meta.json`, `record_check.json` and `baseline_compare.json` (the per-module comparison);
- the run has an INDEX entry.

**Skipped:** nothing in the runner. The `courtside_viz` and `four_player_annotation` suites are outside it by design, and were run on their own (above).

## 6. Synthetic diagnostics

**Smoke run** (`outputs/trajectory_layers/smoke_synthetic_v2.json`). It ran on the gate-cleared synthetic video, offline, with weights-only loading forced: 53 s, 0 restricted attempts.

| part | contacts | attribution | landing and view | stages |
|---|---|---|---|---|
| A: real models on the cleared video | 0 (none detected on the drawn frames) | none to attribute | none | every stage once |
| B: known contacts, served stroke model | 4 | 3 correct (T1, T2, T1); the serve UNKNOWN (SIDE_UNRESOLVED) | ESTIMATED (4.6, 11.6) m ±0.10, IN, against a true (4.6, 11.6); marker on the 14 rendered frames after the landing; labels as in section 3 F | classifier ×4; no second perception or model load |
| C: served contact detector | 1 | correct | **refused** (SHARP_REVERSAL_BEFORE_LANDING: the detector missed the last hit); the view reads `landing refused: SHARP_REVERSAL_BEFORE_LANDING` | — |

**Court comparison** (`outputs/trajectory_layers/court_consensus_comparison_synthetic_v2.json`, same script as before):
- **The layer never names a wrong track.** In both broken-court scenarios (collapsed, rotated), with both detectors (known contacts, served), every side-first attribution is either the true track or UNKNOWN.
- **The served detector's spurious contact** at the end of the rotated rally (frame 123) is now refused. /1 attributed it.
- **Production's own hitter rule is unchanged,** because changing it is the owner's decision. On the rotated first court it still binds the wrong player to all 4 known contacts; on the collapsed one it refuses all 4.

## 7. Blockers and owner decisions

1. **Court selection: BLOCKED (no owner approval in this brief).** The current behaviour is unchanged. There was no switch to consensus, no court-selection test change, and no contact-baseline re-recording. The risks stand, measured on synthetic data:
   - a collapsed first-valid court refuses valid contacts;
   - a rotated (upside-down and mirrored) one **silently binds the wrong player** and still runs the stroke model.

   The consensus court removes both, on synthetic data. Enabling it changes contact outputs, so the contact baseline would have to be re-recorded on authorised data. The options are unchanged:
   - enable `shot_consensus`, which turns on a rollout flag;
   - gate `court_frame_for`, which needs a re-freeze of two manifests;
   - confirm a court per video.
2. **Coach dashboard wiring: BLOCKED.** It is held by the two reachability allow-lists (section 2) and by the brief's ban on allow-list exceptions. The patch stays unapplied; it still applies cleanly.
3. **No accuracy on real footage.** No video is cleared for `evaluation`, so attribution and landing accuracy remain NOT_MEASURED.
4. **Coverage.** /2 refuses every serve whose shuttle is not seen before the contact. That is a deliberate consequence of requiring the shuttle's path; recovering serves would need new evidence, not a fallback.
5. **Unchanged from earlier rounds:** the BFMD licence is unresolved; the taxonomy is draft; the COURTSIDE classifier is blocked.

## 8. Is dashboard integration still disabled?

**Yes.**
- The router is unchanged, and byte-identical to HEAD.
- The dashboard route is `legacy`, and the layer switch file does not exist.
- Both layers are BLOCKED features in the rollout gate.

The only path that can run them is the gated `courtside_viz` path, and only with the switch on in memory, as in the tests and the smoke run.

## 9. Restricted data, training and production

**Restricted data.** This round accessed none.
- **No restricted access was attempted by this round's code.** The guard recorded 0 restricted attempts in the regression, in both mutation checks and in the smoke run.
- **The guard's one refusal is pre-existing.** It refuses `test_hitter_ground_truth` test 07's subprocess, which names the synthetic demo video. That test is not this round's, and was refused the same way last round.
- **The court comparison** used generated records only.

**Training.** None. No model was trained, retrained, fine-tuned or downloaded.
- `scripts/four_player_training_readiness.py --check` reports **TRAINING_BLOCKED**: 6 blockers, `training_started: false`.

**Production.** Nothing is enabled.
- `rollout` state is **LEGACY_ALL_OFF**: 9 flags, none on, no violations.
- The release gate on the regression record is **INTEGRATED_DISABLED**.
- The layer switch `config/contact_trajectory_layers.json` **does not exist**.

**Protected files** (`scripts/dashboard_wiring_protection.py`, `compare traj_after traj2_after`, exit 0):
- **0 of 59** protected files changed;
- the live stroke-pipeline fingerprint is identical (`870a3bc8…`);
- the frozen external-validation manifest verifies (OK, OK);
- the earlier rollback materials are preserved;
- git HEAD is unchanged.

**The readiness baseline** (`outputs/stroke_classification/baselines/after_trajectory_layers_r2_20261101.json`), compared with last round's, differs only in:
- the capture time;
- the current regression record and its passed count (3316 → 3321);
- last round's rollback folder, which shows 13 → 15 files and gains a snapshot hash. That is its `SNAPSHOT.json` and `ROLLBACK.md`, written at the end of last round after that capture.
- this round's rollback folder, which was added.

No flag, configuration, contract, policy, approval state, fingerprint, manifest, audit anchor or protected hash changed.

**Rights, consent, permission and approval records.** None was created or modified.

## 10. Git status and rollback

**Nothing is committed.** HEAD is still `530a38d`.

**The `git status` listing is identical** before and after this round: 126 entries, with no line added or removed. Every file this round touched was already listed, either as modified or inside an untracked folder.

**Rollback:** `outputs/stroke_classification/rollback/trajectory_layers_r2_20261101/`.
- `before/` holds byte-exact copies of the 14 files this round could edit, taken before the first edit.
- `SNAPSHOT.json` holds each file's sha256 before and after, and lists every created file.
- `ROLLBACK.md` gives the steps:
  1. restore the modified files from `before/`;
  2. delete this round's created files (this report, the v2 smoke files, the v2 comparison);
  3. set `CURRENT_RUN` back to `trajlayers_RUN_20261028T232653` and restore that run's `test_results.json`;
  4. verify with the protected-state capture.

**Undoing the layers themselves** (the 2026-10-28 round) is in `outputs/stroke_classification/rollback/trajectory_layers_20261028/ROLLBACK.md`.
