# Contact evaluation scope: hitter attribution, landing, court consensus and the coach dashboard (2026-11-03)

**Production stays off.** Four of the five items are now **enabled for evaluation**:
- hitter attribution;
- landing estimation;
- the coach dashboard's outputs;
- its overlay.

They are enabled through a new evaluation-only activation, the *evaluation scope*. **Court consensus stays BLOCKED** by its own gate.

**Nothing has been evaluated on real footage.** The records clear **no** video for `evaluation` use. So on every real video the scope refuses before anything of that video is opened. Today the features run only on clips the tests generate.

| Feature | Implemented | Enabled for evaluation | Evaluated on real footage | Production enabled |
|---|---|---|---|---|
| Hitter attribution | yes (`side_first_hitter_attribution/3`) | **ENABLED** (scope) | no | no (rollout gate BLOCK) |
| Landing estimation | yes (`shuttle_landing_estimate/4`) | **ENABLED** (scope) | no | no (rollout gate BLOCK) |
| Court consensus (the contact detector's court) | yes (`court_policy/1`, `shot_consensus`) | **BLOCKED** | no | no (rollout gate BLOCK) |
| Coach dashboard outputs | yes (the evidence panel) | **ENABLED** (evaluation dashboard) | no | no |
| Coach overlay | yes (the embedded overlay) | **ENABLED** (evaluation dashboard) | no | no |

"Enabled for evaluation" means a process started for evaluation runs the feature on a video only if the records clear that video for `evaluation` use. Today they clear none (`VE.processing_status("evaluation")`: `BLOCKED`, 0 cleared, `NO_VIDEO_IS_CLEARED_FOR_THIS_USE`).

Status of the round: **IMPLEMENTED_AND_ENABLED_FOR_EVALUATION_ONLY — NOT EVALUATED, NOT PRODUCTION.**

Current regression record: `evalscope_RUN_20261103T150600` (VALID_PASS).
Rollback: `outputs/stroke_classification/rollback/contact_evaluation_scope_20261103/`.

---

## 1. What was there before this round

Everything the brief names already existed and was wired. It was kept off by configuration:

| Piece | Where | State before |
|---|---|---|
| Hitter attribution | `src/contact_events/hitter_attribution.py`, attached by `trajectory_layers.attach` | switch file `config/contact_trajectory_layers.json` absent = off |
| Landing estimation | `src/contact_events/landing_estimate.py`, same switch | off |
| Court consensus | `src/contact_events/court_policy.py` (`shot_consensus`, `shot_plan`) | `court_policy: production_first_valid` in `config/contact_production_flags.json` |
| Dashboard route | `streamlit_app/services/contact_analysis_router.py` | `config/contact_dashboard_integration.json`: `route: legacy` |
| Evidence panel | `streamlit_app/services/trajectory_evidence_service.py`, `streamlit_app/dashboard/views/trajectory_evidence.py` | shown only on the flagged route |
| Overlay | `streamlit_app/services/courtside_overlay_service.py` | inside the panel |
| Rights check | `streamlit_app/services/video_eligibility_service.py` | before every decode; clears 0 videos for any use |
| Rollout gate | `src/contact_events/rollout.py` | every feature BLOCK (no owner authorisation, no independent evaluation) |

**The flags could not tell evaluation from production.** The coach dashboard itself reads the switch file and the route file. Writing either one would have switched the features on for coaches, which the rollout gate blocks. So, as the brief says for that case, I built a separate evaluation-scoped activation and changed no production flag.

## 2. The evaluation scope (new)

`streamlit_app/services/contact_evaluation_scope.py` (`contact_evaluation_scope/1`).

**Where it can be active.** Only in a process started for it:
- **the evaluation dashboard:** `python -X utf8 scripts/evaluation_scope.py dashboard --label NAME`. This writes a scope record to `outputs/contact_stroke/evaluation_scope/NAME/scope.json` and starts `streamlit_app/dashboard/evaluation_app.py` on 127.0.0.1:8538. That entry activates the scope, puts a banner at the top of every page, then runs the coach dashboard unchanged. With no valid record it shows why and stops. It never runs the dashboard unscoped.
- **evaluation records:** `python -X utf8 scripts/evaluation_scope.py run --label NAME --session ID`. For each stored analysis, the rights check runs first, from its metadata. A refused analysis is recorded with its reasons, and nothing else of it is read: no frames, no model, no route. A cleared one is analysed on the dashboard's own flagged route. Its layers, panel content and overlay check go to `outputs/contact_stroke/evaluation_scope/NAME/results/ID.json`, which is never overwritten.
- **status:** `python -X utf8 scripts/evaluation_scope.py` prints each feature's decision, production's decision and how many videos are cleared. It reads records only.

The coach dashboard's own entry points (`run_coach_dashboard.py`, `app.py`) never activate a scope. An import walk from them never reaches the scope module (test 19), and nothing in `config/` names it.

**What activation does, all in memory:**
- **Rights.** Every question this process asks without naming a use is about `evaluation`, not `product` (`VE.set_process_use`). The records must clear that use, and the scope clears no video. Only the scope may call it (test 07 scans every code folder). An explicit `use` still wins. Without a scope, `check()` asks `product` exactly as before and never reads the environment.
- **The layer switch.** `side_first_attribution` and `landing_estimate` turn on as the scope enables them, with status `EVALUATION_SCOPE` and the scope's record (`trajectory_layers.install_scope`). `hitter_stroke_rules` stays off.
- **The dashboard route.** It is set to flagged, reason `ROUTED_BY_EVALUATION_SCOPE` (`contact_analysis_router.install_scope`). The flags file is still read and validated, and every flag keeps its production value.

No configuration file is read for the switch or the route, and none is written. So the rollout gate still describes production: `LEGACY_ALL_OFF`, 0 violations, in the scoped process too (test 06).

**Every result made in the scope says so.** `trajectory_layers.scope` carries:
- the label, the fingerprint and the rights use;
- each feature's decision and reasons, and production's decision for it;
- `production_enabled: false`, `evaluated_on_real_footage: false`, `confidence_calibrated: false`.

**The decisions.** They are recomputed from the gates' own records on every activation, never taken from the scope record (test 03 forges one).

| Feature | Decision in the scope | Production (rollout gate, live) |
|---|---|---|
| `hitter_attribution` | ENABLED_FOR_EVALUATION | BLOCK: NO_OWNER_AUTHORISATION, NO_PASSING_INDEPENDENT_EVALUATION:side_first_attribution, NO_HUMAN_REVIEW_WORKFLOW_FOR_UNKNOWN_HITTERS |
| `landing_estimate` | ENABLED_FOR_EVALUATION | BLOCK: NO_OWNER_AUTHORISATION, NO_PASSING_INDEPENDENT_EVALUATION:landing_estimate |
| `court_consensus` | **BLOCKED**: NO_OWNER_AUTHORISATION, NO_PASSING_INDEPENDENT_EVALUATION:court_policy_shot_consensus, SWITCHED_ONLY_BY_ITS_OWN_GATE_NEVER_BY_THIS_SCOPE | BLOCK: the first two |
| `dashboard_outputs` | ENABLED_FOR_EVALUATION (needs a layer) | BLOCK (`dashboard_route_flagged`): NO_OWNER_AUTHORISATION |
| `dashboard_overlay` | ENABLED_FOR_EVALUATION (needs outputs and hitter attribution) | BLOCK, as above |

**Refusals.** The scope refuses, with nothing switched, when:
- the label is malformed;
- a feature is unknown or not a boolean;
- no layer is enabled;
- a required feature is not enabled (the dashboard needs `dashboard_outputs`);
- the record lies outside its folder, is unreadable or has another schema;
- a label was recorded with other features;
- a second, different scope is already active in the process.

## 3. Each feature

### Hitter attribution: ENABLED for evaluation

The existing layer, unchanged (`side_first_hitter_attribution/3`).
- **Side.** It is decided only when the shuttle's observed trajectory and the detector agree.
- **Halves.** These come from the validated per-shot court.
- **Doubles partners.** They are separated by wrist reach and margin.

Checked in the scope (tests 09, 10):
- A contact goes only to the attributed track. Every attributed record names the generated world's true hitter.
- An undecidable contact is `UNKNOWN`, with its reason and no confidence. Examples: a partner whose wrist is hidden (`PARTNER_WRIST_EVIDENCE_MISSING`) and a hitter missing at the contact (`CANDIDATE_TRACK_MISSING_AT_CONTACT`).
- The partner on the same side is never named in the missing hitter's place. Neither is the nearest player.
- Stable player ids come from the identity layer, only when it resolves one. A track with no resolution stays "Track N".
- The confidence is shown as uncalibrated evidence strength.

### Landing estimation: ENABLED for evaluation

The existing layer, unchanged (`shuttle_landing_estimate/4`). Only a rally's final flight lands, where a descending track settles or bounces.

Checked in the scope (test 11):
- **Valid court:** `ESTIMATED`, with court metres, an uncertainty above zero, a line call and the observed-point evidence.
- **Invalid court** (a flipped homography): no shot has a court, so nothing is estimated or attributed. The plan says `ALL_CANDIDATES_REJECTED` with `FLIPPED`.
- **Uncertain** (the last flight is never seen to land): `ABSTAINED` with its reason, and no point.
- **No frame size** (the file is absent): no court anywhere, so no confident estimate.

The panel and the overlay label every estimate "unverified". Neither shows a refused landing as a point.

### Court consensus: BLOCKED

Exact blockers, from its own gate (live):
1. `NO_OWNER_AUTHORISATION`. There is no APPLIED entry naming `court_policy_shot_consensus` in `outputs/contact_stroke/production_change_authorisations.json`.
2. `NO_PASSING_INDEPENDENT_EVALUATION:court_policy_shot_consensus`. `outputs/contact_stroke/next_eval/evaluation_results.json` does not exist. The frozen plan (`contact_evaluation_plan.v1`) needs a rights-cleared held-out set, and its readiness is BLOCKED: `NO_FROZEN_EVALUATION_MANIFEST`, footage, people, dataset, exclusion, separation, authorization.
3. It also depends on `dashboard_route_flagged` in production, which is itself BLOCK (no owner authorisation).

The scope never switches it, even when its own gate would allow it (test 05, with injected passing evidence). Its only switch stays `court_policy` in `config/contact_production_flags.json`, after the authorisation and the evaluation. Changing the legacy court in `contact_stroke_service.court_frame_for` is a separate route. That file is pinned by the stroke pipeline fingerprint and by the court-side validation freeze, and the protected production baseline would also have to be re-recorded.

**What does run today: the per-shot plan of the two layers.** Hitter attribution and landing have always used each camera shot's validated consensus court (`court_shot_plan/1`) for their own geometry. That is the same algorithm: candidate checks, a median and revalidation. That plan is now kept in each result for inspection:
- `trajectory_layers.court_plan.shots`: status, why there is no court, court-valid candidates, accepted, rejected by reason, support share, flags and the consensus quad.

The evaluation panel shows it beside the contact detector's court.

The contacts themselves are still found with production's first-valid court, which is **not replaced** (test 12). A flipped candidate is rejected and counted (`FLIPPED: 1`). Attribution names the true hitter. The contact and event records are byte-identical to the legacy result.

### Coach dashboard outputs: ENABLED for evaluation

The existing evidence panel. In the scope it adds:
- the banner: label, what is enabled, production's state, the rights use, and "not evaluated on real footage";
- a per-shot court table;
- the line: "The hitter and landing layers use each camera shot's validated consensus court above. The contacts were found with the production first-valid court; that court is not replaced. Court consensus for contact detection is BLOCKED: …".

**Unchanged:**
- **Unknown is never a value:** an undecided hitter or stroke reads Unknown, with its reason.
- **The TCN and the rules stay separate.** The doubles TCN column reads Unknown (`MODEL_UNAVAILABLE`, no approved model). The rule-based classifier stays off and has its own table when on.
- **Outside the scope, the panel renders exactly as before.** Its existing tests are unchanged, and test 13 checks two tables, no banner.
- **Only the panel's keys are added.** With the layers on, the result differs from the legacy result only by the layers' own keys (test 09).

### Coach overlay: ENABLED for evaluation

Two gaps were found and closed, both in `courtside_overlay_service.py`:
1. **The overlay checked each frame's court without the frame size,** so the quad check's TOO_SMALL test never ran there. A court too small for the frame (an inset or a replay picture) was drawn as sound, and its landings plotted. It now uses the size the layers decoded. With no size, the overlay is not drawn (`FRAME_SIZE_UNKNOWN`).
2. **A frame was drawn without checking it was the frame asked for.** Now a frame is drawn only when all three hold:
   - a record exists for it (`NO_RECORD_FOR_THIS_FRAME`, checked before the video is opened);
   - the decoder stands on the next frame after reading it (`DECODED_FRAME_IS_NOT_THE_FRAME_ASKED_FOR`);
   - its size is the recorded size (`DECODED_SIZE_DIFFERS_FROM_THE_RECORDED_SIZE`).

The rights check still comes first, and an uncleared video is never opened (test 08). In the scope, the overlay is drawn only when the scope enables it. Otherwise the panel says so.

## 4. Which workflows can use each feature now

| Feature | Evaluation dashboard (`evaluation_scope.py dashboard`) | Evaluation records (`evaluation_scope.py run`) | Coach dashboard (8502, production) | Synthetic tests |
|---|---|---|---|---|
| Hitter attribution | yes, on evaluation-cleared videos (none today) | yes, same | no (legacy route, switch absent) | yes |
| Landing estimation | yes, same | yes, same | no | yes |
| Court consensus | no | no | no | the layers' per-shot plan only |
| Dashboard outputs | yes | written as `dashboard_outputs` | no | yes |
| Overlay | yes | its consistency check, as `overlay` | no | yes |

**On a stored analysis of an uncleared video, the evaluation dashboard does this:**
- It shows the legacy contact analysis, exactly as the production dashboard does. That analysis reads records only.
- Each layer says "did not run on this video. The rights records do not clear it", with the reasons.

## 5. Production flags now (none changed)

| Flag or state | Value |
|---|---|
| `config/contact_production_flags.json` | court_policy `production_first_valid`; shuttle_trajectory, temporal_contact, doubles_attribution, contact_diagnostics `false` (bytes unchanged) |
| `config/contact_dashboard_integration.json` | `route: legacy` (bytes unchanged) |
| `config/contact_trajectory_layers.json` | absent |
| `config/court_identity_alignment.json` | unchanged |
| TCN | not enabled; `NOT_TRAINED` |
| Rollout / release / training | `LEGACY_ALL_OFF` (10 features, 0 on) / `INTEGRATED_DISABLED` / `TRAINING_BLOCKED` |

No rights, consent, reviewer, permission, authorisation or approval record was created. No evaluation scope record was written by this round outside temporary test folders.

## 6. Remaining blockers

| To get to | What is missing | Who |
|---|---|---|
| Any real video in the evaluation scope | For each video: a rights declaration for its exact bytes, all players' consent, and a `RIGHTS_CLEARED` decision naming `evaluation` by a registered rights reviewer. Today: 0 cleared, 0 declarations, no reviewer. | owner; a rights reviewer |
| Measured hitter accuracy | Independent hitter labels on cleared videos. The blind hitter-box page exists; nobody is registered to label or adjudicate. | owner; annotators |
| Measured landing error | Landing ground truth on cleared videos (none exists, and no workflow for it). | owner |
| Court consensus, even for evaluation of contacts | The owner's authorisation and the frozen contact evaluation plan's held-out set (readiness BLOCKED, above). | owner |
| Production, any of the five | An APPLIED owner authorisation per feature and a passing independent evaluation; for attribution, a human-review workflow for unknown hitters. Then the production switch files, changed through their own process. | owner |

## 7. Known accuracy limitations

- **Nothing is measured.** Hitter accuracy, landing error and court-consensus recall are NOT_MEASURED on real footage. Everything here is synthetic or in-sample.
- **Confidence values are uncalibrated.** Hitter strength is evidence strength, and the rule score is evidence strength, not a probability.
- **A plausible but displaced court** (wrong by under about 80 px) still gives confident wrong landings: 1.3 to 5.1 m on synthetic data, and 0 % within the stated uncertainty. The uncertainty does not cover a consistently misplaced court. The hitter stayed correct in that case.
- **The contacts still use production's first-valid court.** In an earlier measurement it was flipped or degenerate on 24 % of held-out windows and lost contacts. The layers cannot recover a contact the detector missed. And a missed last contact can make the previous one look final; two abstentions cover the known case.
- **Doubles strokes are always Unknown** (no approved model). On doubles, the served classifier's label is never shown beside a hitter.
- **Serves with no prior shuttle are UNKNOWN** for the side.
- **Frame alignment relies on the decoder's reported position and the frame size.** A decoder that reports the right position but returns another frame would not be caught; the records carry no per-frame image hash.
- **The court-consensus diagnostic numbers** (singles recall 0.876 vs 0.584) are in-sample for its design, not a performance claim.

## 8. Tests, mutation and regression

`tests/test_contact_evaluation_scope.py`: 20 tests, synthetic only.

| Brief's test | Test |
|---|---|
| hitter attribution and unknown-hitter behaviour | 09, 10 |
| landing with valid, invalid and uncertain court geometry | 11 |
| court consensus with conflicting and invalid inputs | 05 (blocked, never applied), 11 (invalid), 12 (a conflicting candidate rejected and counted; production's court not replaced) |
| dashboard output correctness | 13, 14 |
| overlay consistency and frame alignment | 15 |
| feature-flag dependencies | 04, 02 (a required feature) |
| rights and eligibility gate enforcement | 07, 08, 18 (a refused analysis is never read past its metadata) |
| unknown values and abstention propagation | 10, 11, 13, 16 |
| production flags remain off | 01, 06 (configuration bytes, the rollout state, the rollout gate's own reads) |
| also | 03 the scope record, 17 the evaluation dashboard entry, 18 the command line, 19 isolation (production never reaches the scope), 20 runner |

Changed existing behaviour, and the tests that still pass with it:
- `trajectory_layers.attach` now adds `court_plan.shots` (`ATTACH_VERSION` /2, so earlier cached results miss).
- `VE.check(use=None)` is the same answer with no scope.
- The overlay refuses an unknown frame size.
- The existing suites for these files pass unchanged: `test_trajectory_layers` 16, `test_trajectory_evidence_panel` 12, `test_four_player_court_and_evidence` 25, `test_video_eligibility` 13, `test_video_eligibility_routes` 20, `test_hitter_attribution` 17, `test_landing_estimate` 18, the hardening 22 and increment 29 reachability tests, `test_dashboard_flagged_integration` 12, `test_doubles_stroke_rules` 22, `test_doubles_stroke_model` 42, `test_production_readiness` 8, `test_doubles_footage_evaluation` 22 and `test_contact_stroke_dashboard` 50.
- **No existing test was changed, and no allow-list was extended.** The scope lives outside `src.contact_events`, and production never reaches it.

**Verification found two defects in this round's own files. Both are fixed:**
1. **A command-line test relied on a refusal without a stub launcher.**
   - Under the mutant that accepts a malformed label, the refusal disappeared and the test started a real evaluation dashboard. It ran on 127.0.0.1:8538 with a test record from a temporary folder.
   - That server held the test's output open, so the first pre-check of the new mutants hung for about five hours.
   - I stopped the server by its PID and start time. Nothing reached the real scope-record folder.
   - Every `dashboard()` call in the tests now passes a launcher that fails the test if it is called. The two mutants that reach the launcher are now killed in 13 s.
2. **`evaluation_app.py` configured the page in its refusal path.** The coach dashboard's test 19 allows that only in its entry script. I removed the call, and the suite is back to its known result (1 known failure, test 16).

Mutation: **405 / 405 mutants killed (0 could not be applied),** on the final files. There were 0 restricted-video attempts, and the tree
was unchanged afterwards.
- **New this round (58):** one per safeguard of the scope:
  - every refusal and dependency;
  - court consensus never switched;
  - the record's fixed claims (production off, not evaluated, uncalibrated);
  - the record folder and schema;
  - activation and deactivation;
  - the rights use;
  - the layer switch and the route installed in memory only;
  - the per-shot court plan, kept and shown;
  - the overlay's frame-size and frame-alignment checks;
  - the command line's refusals, its exit codes and the 127.0.0.1 binding.
- **Every mutant now also runs the new module.** The harness lists 12 modules.

Before the full run, the 58 new mutants were pre-checked against the five suites they concern. All were caught, after the launcher fix in the tests above.

**Full regression: `evalscope_RUN_20261103T150600`, `VALID_PASS`.** It is now the current record.

| | previous (`footeval22_RUN_20261103T031033`) | this round |
|---|---|---|
| modules | 85 | 86 (`tests/test_contact_evaluation_scope.py` added) |
| passed | 3,497 | **3,517** |
| failed | 4 | **4, the same four** |
| new failures | | **0** |
| guard (deny mode) | | **0 restricted attempts**, 130 guarded processes |

**Known failures, unchanged, not caused by this round:**
- `src/tests/test_bfmd_contact_recall.py` 24 (`the_project_corpus_remains_isolated`)
- `src/tests/test_rally_segmentation.py` 48
- `test_stroke_inference` (online checkpoint)
- `test_stroke_model_training` 11

**No existing test module was changed.** Only the mutation harness changed (above), plus the runner's module list.

**Suites outside the regression runner,** on the final files:

| Suite | Passed / failed | Note |
|---|---|---|
| `four_player_annotation/tests/test_four_player_annotation.py` | 51 / 1 | Test 15: only `court_side_validation.py:774 FILE_PATH`, known and failing since 2026-10-22 |
| `four_player_annotation/tests/test_hitter_ground_truth.py` | 20 / 0 | |
| `src/tests/test_coach_dashboard.py` | 75 / 1 | Test 16 (player detail charts): known, the same as in the previous round. Its test 19 failed on this round's first `evaluation_app.py` and passes after the fix (section 8). |
| `src/tests/test_streamlit_dashboard.py` | 110 / 0 | |
| `tests/test_footage_rights_gate.py` | 93 / 0 | |
| `tests/test_court_side_validation.py` | 10 / 0 | |
| `tests/test_court_side_attribution.py` | 10 / 0 | |
| `src/tests/test_annotation_app_reliability.py` | 9 / 0 | |
| `courtside_viz/tests/test_courtside_viz.py` | 21 / 0 | |

Every result is the same as in the previous round.

The five suites the scope touches also pass when run together, in both orders, 81 / 0 each time. Those suites are the scope module, rights, rights routes, layers and panel.

**State after the run:**

| Check | Result |
|---|---|
| Protected files (`fp_before` vs `es_after`) | 59 compared, 0 changed |
| Court-side validation freeze | clean |
| Rollout | `LEGACY_ALL_OFF`, 0 violations, 0 on |
| Release state | `INTEGRATED_DISABLED`; its regression gate reads PASS from this round's record |
| Four-player training readiness | `TRAINING_BLOCKED`, exit 3, `training_started: false` |
| Production config bytes | unchanged (`contact_production_flags.json`, `contact_dashboard_integration.json`) |
| Layer switch file | still absent |
| `scripts/evaluation_scope.py status` | 0 videos cleared for `evaluation` (`NO_VIDEO_IS_CLEARED_FOR_THIS_USE`); court consensus BLOCKED; production `LEGACY_ALL_OFF` |
| Stroke readiness baseline (`after_contact_evaluation_scope_20261103` vs `after_four_player_footage_evaluation_20261103`) | only the expected changes, see below |

The baseline changes are:
- the capture time;
- the 4 code and test files created;
- the current record;
- 20 more tests passed;
- this round's rollback folder.

The previous round's rollback folder also gained its `SNAPSHOT.json` and `ROLLBACK.md`. That folder wrote both after its own baseline was captured.


## 9. Files

**Nothing is committed and nothing is staged.** HEAD is still `530a38d`.

**Created (5):**
- `streamlit_app/services/contact_evaluation_scope.py`: the scope, covering its gate, validation, record, activation and deactivation, banner and status.
- `streamlit_app/dashboard/evaluation_app.py`: the evaluation dashboard entry. It activates the scope, then runs `app.py` unchanged.
- `scripts/evaluation_scope.py`: the command line (`status`, `dashboard`, `run`).
- `tests/test_contact_evaluation_scope.py` (20 tests).
- this report.

**Modified (8), each backed up first:**
- `streamlit_app/services/video_eligibility_service.py` (untracked): the process's rights use (`set_process_use`, `process_use`). `check()` and `check_path()` use it when no use is named.
- `src/contact_events/trajectory_layers.py` (untracked):
  - `install_scope`;
  - the scope in `describe()` and in the cache key;
  - `court_plan.shots`, `court_plan.policy` and `court_plan.quad_rules` kept in each result (`ATTACH_VERSION` /2).
- `streamlit_app/services/contact_analysis_router.py` (tracked; it already had uncommitted changes): `install_scope` and the reason `ROUTED_BY_EVALUATION_SCOPE`. `run()` and its pinned order are unchanged.
- `streamlit_app/services/trajectory_evidence_service.py` (untracked): `court_shots`, `court_plan_version`, `contact_court_policy` and `scope` in the panel content. `court` keeps its exact original keys.
- `streamlit_app/dashboard/views/trajectory_evidence.py` (untracked): the scope banner, the per-shot court table, and the not-enabled notes. These appear only in a scope.
- `streamlit_app/services/courtside_overlay_service.py` (untracked): the frame size in the court check, and the record, position and size checks of the drawn frame.
- `scripts/contact_stroke_tests.py` (tracked; it already had uncommitted changes): the new test module (86 modules).
- `tests/trajectory_layers_mutation.py` (untracked): 58 mutants, the new module in every run, and the two new file entries.

**Not changed:**
- the hitter attribution, landing and court-policy algorithms, and their thresholds;
- the stroke rules and the TCN;
- the taxonomy;
- every protected, fingerprinted and frozen file (59 protected files compared, 0 changed; the court-side freeze check is clean);
- every manifest and earlier baseline;
- every rights, consent, reviewer, permission, authorisation and approval record;
- every production and dashboard flag (`config/contact_production_flags.json` and `config/contact_dashboard_integration.json` have the same bytes; `config/contact_trajectory_layers.json` is still absent).

No `config/` file was created, and no existing test module was changed.

**Records written under `outputs/` (git-ignored):**
- the regression run folder `contact_stroke/regression_history/evalscope_RUN_20261103T150600/`, now the current record (`CURRENT_RUN`, `INDEX.json` and the live `test_results.json`);
- the readiness baseline `stroke_classification/baselines/after_contact_evaluation_scope_20261103.json`;
- the protection capture `contact_stroke/dashboard_wiring/protected_es_after.json`, with its git listing and its comparison against `fp_before`;
- the rollback folder `stroke_classification/rollback/contact_evaluation_scope_20261103/`.

No evaluation scope record exists under `outputs/contact_stroke/evaluation_scope/`. The tests wrote theirs into temporary folders.

## 10. Rollback

See `outputs/stroke_classification/rollback/contact_evaluation_scope_20261103/ROLLBACK.md`. In short:
1. Stop any evaluation dashboard.
2. Restore the 8 modified files from `before/` (byte-exact, CRLF).
3. Delete the 5 created files.
4. Move the current regression record back to `footeval22_RUN_20261103T031033`.

Nothing in production changes either way.

**Final status: implemented; enabled for evaluation (gate-limited, 0 videos eligible); not evaluated on real footage; production not enabled.**
