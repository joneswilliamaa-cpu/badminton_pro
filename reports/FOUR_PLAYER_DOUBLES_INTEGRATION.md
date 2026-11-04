# Four-player doubles: stroke classification and COURTSIDE integration (2026-11-02)

**Verdict: production acceptance is NOT met.** Everything that could be built and tested without
real, cleared, annotated doubles footage is built and tested, and all of it stays off. The rest
waits on records and people that do not exist yet (section 11). No model was trained, nothing
was evaluated on real footage, and no rights, consent, reviewer, annotation or approval record
was created.

**One operational change to know first.** Every route that can decode a video now asks the
project's rights records first. Those records are empty today (0 rights declarations, 0 consent
declarations). So **the dashboard can no longer start a new analysis of any real video, and the
annotation apps show no frame of a real video**, until the owner records rights and consent for
it. Stored analyses still open, and their tables and charts still show. The synthetic demo still
works through its existing registration.

Current regression record: `fourplayer22_RUN_20261102T140850` (VALID_PASS).
Rollback: `outputs/stroke_classification/rollback/four_player_doubles_20261102/`.

---

## 1. Summary of implementation

| Part of the brief | What exists now | State |
|---|---|---|
| Video eligibility before processing | One central check, `streamlit_app/services/video_eligibility_service.py`, on every dashboard, service and pipeline route (list in section 7). It answers from the records alone, and the bytes are hashed only after the records clear the file. | **On** (a safety check, not a feature) |
| Four players, hitter per contact | `src/contact_events/hitter_attribution.py` schema `/3`: trajectory turn plus side, the player's own position, wrist reach and track stability. Each record now carries `event_id`, `evidence_used`, `abstention_reason`, court orientation, rejected courts and a new **court placement** check. When the evidence is short it answers `UNKNOWN` with a reason. It is not a nearest-player rule. | Built, **off** |
| Landing and line call | `src/contact_events/landing_estimate.py` schema `/4`: court metres, uncertainty radius, IN / OUT / UNCERTAIN, or a refusal. Each record says it used **observed shuttle points only**, how many predicted or interpolated points it ignored, and `is_a_prediction: false`. A predicted landing is never reported. | Built, **off** |
| Wrong court geometry | Mirrored and rotated courts were already refused. New: `COURT_PLACEMENT_IMPLAUSIBLE`, a court whose players stand off it or all on one half. Tested with courts that pass every shape check. | Built, **off** |
| Court consensus | Not enabled. First-valid court behaviour is unchanged. Enablement requirements are in section 9. | **Off** |
| Stroke of the attributed hitter | `src/doubles_stroke/`: gate, dataset, split, window builder, training and inference. The window is built from **the attributed track's own rows**, never the rear partner's or the nearest player's. Without a model the owner has approved, every contact reads `UNKNOWN` with the reason `NOT_TRAINED`. | Built, **untrained** |
| Taxonomy validation | `src/eval/doubles_taxonomy_validation.py` checks class counts per match, imbalance, inter-annotator kappa, ambiguous pairs and mapping defects. Today it returns `NOT_VALIDATED_NO_DATA`. Proposed class definitions and annotation instructions are in `config/doubles_stroke_class_definitions.proposed.json`. | **Not validated** |
| Evaluation | `scripts/doubles_evaluation.py` and `src/eval/trajectory_scoring.py`: hitter, stroke and per-class P/R/F1 with confusion matrices, landing error in metres, uncertainty calibration, line calls, and grouping by match, camera and conditions. Today it returns `BLOCKED: NO_INDEPENDENTLY_ANNOTATED_DOUBLES_GROUND_TRUTH_SUPPLIED`. | **Not measured** |
| Dashboard | The "Trajectory evidence" panel now shows per contact: hitter and confidence, stroke and confidence, landing and uncertainty, abstention reasons, court validity, orientation and placement, observed-versus-predicted evidence, model status, and the processing eligibility of the video. | Shows only on the flagged route, which is **off** |
| COURTSIDE overlay in the dashboard | `streamlit_app/services/courtside_overlay_service.py` reuses `courtside_viz` (`adapter`, `render`), with no second pipeline. A consistency check compares the overlay with the panel and prints any difference as an error. The licence notice is kept. The served singles classifier's label is never drawn on doubles. | Built, behind the same route |

## 2. Files created and modified

**Created**
- `src/doubles_stroke/__init__.py`, `dataset.py`, `training.py`, `inference.py`
- `src/eval/doubles_taxonomy_validation.py`
- `streamlit_app/services/courtside_overlay_service.py`
- `scripts/doubles_stroke_train.py`, `scripts/doubles_evaluation.py`
- `config/doubles_stroke_model.proposed.json` (model selection record),
  `config/doubles_stroke_class_definitions.proposed.json` (proposed classes and instructions)
- `tests/test_video_eligibility_routes.py` (20), `tests/test_doubles_stroke_model.py` (30),
  `tests/test_four_player_court_and_evidence.py` (25)
- this report

**Modified** (byte-exact copies taken before editing are in the rollback folder's `before/`)
- Eligibility on every route: `streamlit_app/services/{video_eligibility_service, pipeline_service,
  event_overlay_service, hybrid_identity_service, identity_review_service, bfmd_audit_service,
  contact_analysis_router}.py`, `src/components/video_reader.py`, `scripts/analyse_video.py`,
  `player_tracking/{perception_pipeline, shot_boundary, evaluate_detection}.py`,
  `streamlit_app/dashboard/app.py`, `streamlit_app/dashboard/views/{overview, shots}.py`,
  `streamlit_app/pages/02_🎥_Video_Analysis.py`, `streamlit_app/ui/video_viewer.py`, and the four
  annotation apps (`serve_review_app`, `manual_stroke_annotation_app`, `high_serve_contact_app`,
  `external_validation_annotation_app`)
- Layers: `src/contact_events/{hitter_attribution, landing_estimate, trajectory_layers}.py`
- Dashboard: `streamlit_app/services/trajectory_evidence_service.py`,
  `streamlit_app/dashboard/views/trajectory_evidence.py`
- Evaluation: `src/eval/trajectory_scoring.py`
- COURTSIDE: `courtside_viz/{app, demo}.py`, `courtside_viz/tests/test_courtside_viz.py` (test 13
  narrowed to the owner's decision 7: only the overlay service may import the package, and only
  `adapter` and `render`)
- Test registry: `scripts/contact_stroke_tests.py` (+3 modules, 83 in all)
- Tests, each with its reason recorded in the rollback snapshot: schema pins (`/3`, `/4`), new
  record keys, the panel's one permitted warning, and synthetic-clip registration in
  `tests/test_contact_inference_hardening.py`, `tests/test_dashboard_flagged_integration.py`,
  `tests/test_phase5c_serve_scale.py`, `src/tests/test_frame_synchronization.py` and
  `src/tests/test_failure_isolation.py`. These tests generate their own clips. The gate now
  refuses any file that is not registered as generated, which is the intended behaviour. Each
  of these modules makes its clips in its own new temporary folder and registers only that
  folder (section 6, "Registration scope").
  `src/tests/test_streamlit_dashboard.py` test 22 now uses a generated clip instead of a real
  upload (section 6).
- `tests/test_video_eligibility.py` (+ test 13: the gate does open for a cleared video) and
  `tests/trajectory_layers_mutation.py` (171 mutants)

**Not modified:** any production flag, protected or fingerprinted file, frozen file (including
`src/contact_events/timeline.py` and `timebase.py`), manifest, baseline, rights, consent,
reviewer, approval or authorisation record.

## 3. Model and architecture selected, with evidence

**Selected: the project's own TCN** (`src/stroke/model.py`, arch `tcn`, 3 dilated blocks, 96
channels, attention pooling) with its existing training loop (`src/stroke/train.py train_one`:
class-weighted focal loss, AdamW, early stopping on DEV macro-F1). Full record:
`config/doubles_stroke_model.proposed.json`.

| | |
|---|---|
| Input | the 31 × 104 window from `src/stroke/feature_builder.py`, built from the **attributed hitter's** measured pose rows and **observed** shuttle points only |
| Output | one class of the owner-approved doubles taxonomy, or `UNKNOWN` below an owner-set threshold. The score is uncalibrated and labelled so. |
| Checkpoint | `torch.save` of tensors and plain values, loaded with `weights_only=True`. Its sha256 must match the one the owner approved, or it is not loaded. |
| Dependencies | torch and numpy, already installed. No new package. |
| Licence | the project's own code. Weights would come only from the project's own authorised footage. |

**Why this one, and the limits of that evidence.** It was chosen by compatibility, not by
measurement: it already reads the project's pose and contact data, and its behaviour on this
feature set is known from the served singles model (validation macro-F1 0.60, a singles figure).
A small model suits the small labelled set first-party data will start as. Once labelled doubles
data exists, it should be compared on DEV against the rule baseline and a GRU.

**Why no pretrained model.** No doubles checkpoint exists anywhere in the repository or in the
external sources audited. The served BFMD TCN has an unresolved licence and was trained with the
opponent visible on 96 % of frames. COURTSIDE ships no fitted weights. BST has no verifiable
weights. BFMD's doubles labels are generic hits with no stroke type.

## 4. Training status and checkpoint availability

**Not trained. No checkpoint exists.** `outputs/doubles_stroke/runs/` does not exist, and
neither does `config/doubles_stroke_model.json`.

The pipeline is complete end to end:

1. `training_gate`: every check is PASS or BLOCKED, and any BLOCKED stops the run before a feature,
   label or video is read. The checks: the project's readiness check, an approved taxonomy, the
   owner's authorisation naming this dataset's sha256, examples that survive screening, rights for
   each partition's use (TRAIN and DEV need `training`, HELDOUT needs `evaluation`), a split with
   at least three independent match groups and no leak, and stored perception for every video.
2. `build_arrays` (added this round): the annotated hitter's window per event, from stored
   perception records only, with the video withheld so nothing can open it. Events without a
   usable window are left out and counted by reason. The partner's window never stands in. A
   partition with no window, or a class with no TRAIN window, refuses the run.
3. `fit`, then HELDOUT is read once, after selection.
4. `save_run`: a new folder with the checkpoint, the config, the dataset manifest, the label
   mapping, the window-build counts and the metrics, marked `TRAINED_NOT_APPROVED`. A run never
   approves itself.

`python scripts/doubles_stroke_train.py --export <folder> --train` is refused today, with exit 3,
for these reasons: the project readiness check answers `TRAINING_BLOCKED`, there is no approved
taxonomy, no annotation export and no owner authorisation.

**Disclosure.** Two tests take gradient steps to prove the plumbing works: test 12 on random
tensors and test 29 on generated rally records. Both run in a temporary folder that is deleted
afterwards. Neither is a stroke model, and neither touches footage.

## 5. Evaluation results

### Real footage: none

| Measure | Result |
|---|---|
| Hitter accuracy, coverage, abstention | NOT MEASURED |
| Stroke accuracy, per-class P/R/F1, confusion | NOT MEASURED |
| Landing error (m), uncertainty calibration | NOT MEASURED |
| Line-call accuracy | NOT MEASURED |
| Taxonomy validation | `NOT_VALIDATED_NO_DATA` |
| Labelled events per class and per match | 0 |

The reason for all of these is the same: there is no independently annotated doubles footage
cleared for `evaluation`. `scripts/doubles_evaluation.py` answers `BLOCKED`.

### Synthetic: known-answer checks, not accuracy

`outputs/trajectory_layers/evaluation_synthetic.json`: 40 seeds and 16 scenarios × singles and
doubles. The contact frames are given, not detected.

| | Result |
|---|---|
| Hitter | 2,189 of 4,448 contacts attributed, **0 wrong**, 2,259 abstained (51 %) |
| Landing | 744 of 1,200 estimated. Median error 0.004 m, p90 0.072 m, max 6.058 m. 92 % within the stated uncertainty. |
| Line calls | 597 decided: 595 right, **2 wrong** |
| Mirrored or rotated court | everything refused (0 attributed, 0 landings) |
| **Court displaced, but plausible in shape** | doubles: 33 of 40 landings estimated, median error **1.56 m**, max 6.06 m, **0 % within the stated uncertainty**, and both wrong line calls. Singles: 25 of 40, median error 1.66 m. |

The displaced-court row is the main finding. A court that is wrong but plausible still produces
confident landings. The new placement check refuses some of these cases, but not all:

| Court displacement | Placement check |
|---|---|
| ≥ 120 px | all refused |
| ± 80 px | partly refused (10 refused in the test) |
| ± 40 px | not detected |
| clean synthetic courts | no false refusals |

Its false-refusal rate on real footage, where bystanders stand near the court and players stand
behind the lines, is unmeasured.

## 6. Test and regression results

| Check | Result |
|---|---|
| Mutation check (`tests/trajectory_layers_mutation.py`) | **171 of 171 mutants killed**, 0 restricted-video attempts, nothing left behind |
| Full guarded regression `fourplayer22_RUN_20261102T140850` | **VALID_PASS**: 83 of 83 modules, **3,441 passed, 4 failed, 0 new failures**, release gate `INTEGRATED_DISABLED`, 127 guarded processes, 0 restricted access attempts |
| Previous valid record `courtside22_RUN_20261102T043606` (before this round) | 80 modules, 3,364 passed, 4 failed. Change: +3 modules, +77 tests, the same 4 failures. |
| First full run this round, `fourplayer22_RUN_20261102T094232` | **VALID_FAIL**, kept as history, never current. 3 new failures in `tests/test_phase5c_serve_scale.py`: the gate refused that test's unregistered generated clip, and the app raised an exception instead of refusing in words. Fixed by registering the clip in the test and making the app refuse in words. The test also gained a check that an uncleared clip is refused. |
| Second full run, `fourplayer22_RUN_20261102T113933` | VALID_PASS (3,440 / 4), current for about two hours, then **superseded** by `140850` because of the registration-scope defect below. Kept as history, unchanged. |

**Registration scope (a defect found after the second run, now fixed).** A parallel session found
that four test modules (`test_contact_inference_hardening`, `test_dashboard_flagged_integration`,
`test_failure_isolation`, `test_frame_synchronization`) registered the **whole system temp folder**
as holding generated clips. In any process that imported one of them, the gate cleared every
video under `%TEMP%`, real ones included. Some tests also called `clear_synthetic()`, which wiped
other modules' registrations when pytest ran several modules in one process. The regression runner
runs each module in its own process, so it showed neither problem. Reproduction: running the
hardening module and the routes module together in one pytest process made a routes test fail.
The fix:
- `register_synthetic_dir` now accepts only a **new, empty folder directly inside the temp
  folder**, and raises otherwise. The temp folder itself is refused.
- Each of the four modules makes its own `mkdtemp` folder, registers only that folder, and
  generates its clips inside it.
- Tests that register a single clip use `register_synthetic_scoped(path)` or
  `unregister_synthetic(path)`, which remove only their own registration. No test clears every
  registration any more.
- New route test 20 checks the narrowed rule. Route test 09 now scans every top-level code folder
  for registration calls outside tests and the demo. Six new mutants cover the rule.

After the fix, the reproduction passes. The six affected modules pass together in one pytest
process, in both orders: 99 passed. A limit remains: `register_synthetic(path)` for a single file
still trusts its caller. Only route test 09, which scans non-test code, limits who calls it.

**The four known failures,** unchanged and recorded separately:
- `test_bfmd_contact_recall` 24
- `test_rally_segmentation` 48
- `test_stroke_inference` (online checkpoint)
- `test_stroke_model_training` 11

**Suites outside the regression runner,** run on the final files:

| Suite | Result | Note |
|---|---|---|
| `four_player_annotation/tests/test_four_player_annotation.py` | 51 / 1 | Test 15 (`court_side_validation.py:774 FILE_PATH`): known, failing since 2026-10-22 |
| `four_player_annotation/tests/test_hitter_ground_truth.py` | 20 / 0 | |
| `src/tests/test_coach_dashboard.py` | 75 / 1 | Test 16 (player charts): known; the previous round got the same result with the original `app.py` |
| `src/tests/test_streamlit_dashboard.py` | 110 / 0 | See below |
| `tests/test_footage_rights_gate.py` | 93 / 0 | Run without the guard |
| `tests/test_court_side_validation.py`, `tests/test_court_side_attribution.py` | 10 / 0, 10 / 0 | |
| `src/tests/test_annotation_app_reliability.py` | 9 / 0 | |
| `courtside_viz/tests/test_courtside_viz.py` | 21 / 0 | |
| `courtside_viz/tests/mutation_check.py` | 31 / 31 killed | |

`test_streamlit_dashboard` test 22 failed after the gate was added, because it decoded the first
real upload whatever its records said. It now reads metadata from a generated clip, and checks
that the real upload, which is not cleared, is refused as `VIDEO_NOT_ELIGIBLE` before the
decoder opens it.

## 7. Rights and eligibility status

**Records (unchanged by this round):**
- 0 rights declarations, 0 consent declarations
- 3 videos `NEEDS_HUMAN_RIGHTS_REVIEW`, 2 `LICENSE_BLOCKED`
- 1 registered reviewer
- annotation contract and held-out set `NOT_APPROVED`
- 53 prior-use entries
- `config/coach_video_candidates.json` absent

The owner's authorisation of their doubles footage is recorded in this report as a decision. It
is not a rights or consent record, because the brief forbids creating those. It does not clear a
video until the declarations exist.

**The gate.** `check_path(path, use)` answers CLEARED, BLOCKED or CHECK_FAILED with reasons,
before the file is decoded, hashed, fingerprinted or passed to a model. The uses are `product`,
`training`, `evaluation` and `annotation`. Any error refuses. Generated clips pass only when
registered in the same process; only tests and `courtside_viz/demo.py` may register them. A
folder can be registered only if it is new, empty and directly inside the temp folder, never the
temp folder itself.

**Routes covered,** each tested in `tests/test_video_eligibility_routes.py`:
- dashboard upload, local path and run start (`pipeline_service`), with the upload box disabled
  while nothing is cleared
- the shared pipeline reader `src/components/video_reader.py`, so every pipeline that reads
  through it
- `scripts/analyse_video.py` (exit 3 before any session is registered)
- `player_tracking` perception, shot boundary and detection evaluation
- the overview, shots and page-02 players
- the video viewer
- the event overlay, identity crops, hybrid identity, BFMD duration probe, and the router's frame
  geometry
- the COURTSIDE frame
- the four annotation apps (use `annotation`)

**Not covered: an unmet acceptance item.** About 55 research command-line scripts under
`scripts/` and some research packages (`src/identity*`, `src/external_validation`,
`src/identity_gt`, `src/stroke_alternatives`, `src/eval/attribution_footage`,
`src/stroke_doubles/doubles_datasets`) open videos with `cv2.VideoCapture` directly. Those that
read through `VideoReader` are covered; the rest are not. Several sit in frozen or protected
files. The four-player annotation app (port 8535) keeps its own, older gate, and its
`RightsGate.candidate` still does not copy `partition`.

## 8. Protected-file and manifest status

| Check | Result |
|---|---|
| `dashboard_wiring_protection compare fp_before fp_after2` (taken after the registration fix) | 59 protected files compared, **0 changed**. Live fingerprint identical, both manifests OK, baseline verify 0 and 0, rollback materials preserved, git HEAD unchanged (`530a38d`). |
| Court-side freeze (`verify_freeze`) | `[]`, all 15 files unchanged. A mid-round edit to the frozen `timeline.py` was caught by its test and restored byte-exact; so was a change to `timebase.py`. |
| `stroke_readiness_baseline after_four_player_doubles_20261102` vs `after_courtside_production_20261102` | only the expected changes: the git entries, the current regression record, the test count and the new rollback folder |
| `after_four_player_doubles_scoping_20261102` vs `after_four_player_doubles_20261102` | only the expected changes: `src/tests/test_streamlit_dashboard.py` now modified, the current record `140850`, +1 test, the rollback folder's snapshot |
| Commits | none. Nothing staged. |

## 9. Current production and rollout flags

| | |
|---|---|
| Rollout | `LEGACY_ALL_OFF`: 9 flags, none on, no violations |
| Release gate | `INTEGRATED_DISABLED` |
| Four-player training | `TRAINING_BLOCKED` (readiness `--check` exit 3, `training_started: false`) |
| `config/contact_production_flags.json` | `court_policy: production_first_valid`, all others false |
| Trajectory layers | `config/contact_trajectory_layers.json` absent, so off |
| Dashboard route | legacy |

**Requirements to enable court consensus later**, from `src/contact_events/rollout.py` and
`reports/DASHBOARD_WIRING_20261101.md`:
1. **Flag route:** `court_policy` set to `shot_consensus` in `config/contact_production_flags.json`,
   which the rollout gate only allows with `dashboard_route_flagged` also on. The gate also needs:
   - an `APPLIED` entry naming `court_policy_shot_consensus` in
     `outputs/contact_stroke/production_change_authorisations.json`;
   - a passing, `dataset_independent` arm `court_policy_shot_consensus` in
     `outputs/contact_stroke/next_eval/evaluation_results.json`, from a frozen-plan evaluation on
     untouched footage cleared for `evaluation`.
2. **Code route**, to make the consensus court the one `court_frame_for` uses: the owner's
   explicit approval to re-freeze the external-validation manifest and the court-side freeze
   (`contact_stroke_service.py` is pinned by both), then the contact baseline re-recorded on
   cleared footage.
3. The production activation itself is a separate approval after that evaluation.

## 10. Known failures and limitations

- **No new analysis of a real video can start**, and the annotation apps show no real frame, until
  rights and consent records exist (see the top of this report).
- The 4 known regression failures (section 6) and the known outside-runner failures (section 6).
- **A wrong but plausible court gives confident landings.** Shifts up to about 80 px are missed
  or only partly caught, and the stated uncertainty does not cover court error (0 % within it in
  the displaced scenario).
- Placement check: its false-refusal rate on real footage is unmeasured.
- Research command-line tools are not all gated (section 7).
- The stroke window's four opponent columns stay zero for doubles, by design, in both training and
  serving.
- Track IDs in an annotation export must refer to the stored analysis of the same bytes. An event
  whose track is missing at the contact is left out and counted, never re-assigned.
- The embedded overlay has been tested with Streamlit's AppTest and unit tests, not in a browser.
- The served singles classifier still reads the rear partner on doubles. Its label is suppressed
  in the overlay and in the doubles stroke column.

## 11. Exact outstanding human decisions and approvals

In order. Every one is a record that only a person can create; this round created none.

1. **Rights and consent per video:** a rights declaration and a consent declaration for each
   doubles video, plus a rights-review decision for it, through the project's footage rights
   process. Then a row in `config/coach_video_candidates.json` with its `partition` (TRAIN, DEV
   or HELDOUT).
2. **People:** register at least two annotators and an adjudicator in
   `config/reviewer_registry.json` (one reviewer is registered today), and approve the
   annotation contract.
3. **Annotations:** independent stroke annotation of the owner's doubles footage in the
   four-player annotation app, reviewed by a second person, and exported.
4. **Taxonomy:** review the proposed classes and mapping against those annotations
   (`src/eval/doubles_taxonomy_validation.py` reports the numbers), then write
   `config/doubles_stroke_taxonomy.json` with `status: APPROVED` and an approval reference.
5. **Training authorisation:** `config/doubles_stroke_training_authorisation.json`, naming the
   export's dataset sha256 and who authorised it.
6. **Serving a model:** after training and a HELDOUT evaluation, write
   `config/doubles_stroke_model.json` (checkpoint, checkpoint sha256, classes, threshold,
   approved_by).
7. **Court consensus:** the approvals in section 9.
8. **Decisions on scope:**
   - whether to gate the research command-line tools as well;
   - whether the four-player annotation app's gate should copy `partition`.
9. **Production activation:** a separate approval after a passing evaluation on real footage.

## 12. Rollback instructions

See `outputs/stroke_classification/rollback/four_player_doubles_20261102/ROLLBACK.md`. In short:
1. Restore each modified file from `before/`.
2. Delete the created files.
3. Remove test 13 from `tests/test_video_eligibility.py`. That file was created by the previous
   round, so it has no copy in this round's `before/`.
4. Put back `courtside22_RUN_20261102T043606` as the current record, and copy its
   `test_results.json` to the live location, before running any test. The copies in `before/`
   predate the whole round, so they undo the round as one piece. There is no copy for undoing
   only the registration-scope fix, and undoing it would bring the defect back.

No flag, protected file or record needs restoring.

## 13. Are the production acceptance criteria met?

**No.**

| Criterion | State |
|---|---|
| Pipeline integrated end to end | **Met in code, off.** |
| Hitter given with uncertainty, or abstained | **Met** on synthetic data; not measured on real footage |
| Stroke uses the attributed hitter | **Met** in code and tests. No model is trained. |
| Taxonomy validated against independent doubles annotations | **Not met**: no annotations exist |
| Landing and line calls evaluated on independent footage | **Not met**: no cleared footage |
| Dashboard shows the outputs | **Met**, on the flagged route, which is off |
| Overlay embedded | **Met**, same route |
| Every video-processing route passes the eligibility gate | **Partly met**: dashboard, service and pipeline routes yes; research command-line tools no |
| No restricted video processed | **Met**: 0 restricted access attempts in the mutation run and the regression |
| No unapproved training | **Met**: none |
| Existing behaviour preserved | **Met**, except new real-video analysis, now refused until records exist. That refusal is what the brief asked for. |
| Regression: no new failures | **Met** |
| Mutation check passes | **Met**: 171 of 171 killed |
| Protected files valid | **Met** |
| Production disabled | **Met** |
