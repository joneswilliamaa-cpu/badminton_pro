# Two-player stroke classification: why the report showed 0 named strokes

**Report version:** 1 (2026-10-28).

**Analysis traced:** `upload_0fa84e5a3b`, the two-player video analysed on 2026-10-27, read from its stored per-frame records only.

**Video access:** the trace ran under the restricted-video guard (deny mode). It made **0** video access attempts.

## 0. Answer in brief

**The existing stroke classifier was loaded and was called for every contact.** All 27 contacts were refused before the model's forward pass, with `NO_HITTER_ASSOCIATION`. **The court geometry, not the classifier, is the cause.**

- **The service took a broken court.** `contact_stroke_service.court_frame_for` uses the first frame flagged court-valid, which here is frame 988. That frame's homography fails the project's own court check (`court_policy.check_quad`: **FLIPPED, MIRRORED**). Its image corners collapse: two of them lie 2 px apart, and one lies above the top of the frame.
- **Every player then lands on one line.** 90% of player feet map to court-y ≈ 1.00. Every frame shows both players on the same half: 2,115 frames with two "bottom" players, and 748 with one.
- **So no hitter can be bound.** A top-side contact finds no player on the top half (`NO_CANDIDATE_ON_SIDE`, 16 contacts). A bottom-side contact finds two (`AMBIGUOUS_SAME_SIDE`, 11 contacts). The stroke layer correctly refuses rather than guessing, so the classifier never runs.
- **The report hid all of this.** It printed "Unknown" 27 times. It also left the "Stroke model" field blank, because it looked for the model version under a key the analysis does not use. That blank field was a separate, purely presentational defect.

**The court is the cause; the evidence:**
- From frame 1199 onward this video's homographies are sound, and players separate onto opposite halves.
- **Counterfactual, in memory only:** the 128 frames whose own court fails the check were not allowed to supply the court. The video is then recognised as singles. The contact detector finds 34 contacts, and the classifier runs on all of them: 27 named, 7 below threshold. This shows the existing classifier works on this footage. **It is not an accuracy figure:** there is no ground truth for this video. Also, 5 of those 27 named strokes are `block`, a class outside the requested taxonomy.
- **The same pattern holds across all 14 stored analyses.**
  - Every analysis whose chosen court passes the check gets its discipline resolved, and its classifier runs: for example 169 of 171, 3+4 of 7, and 8+1 of 9 contacts (named + below threshold).
  - All three analyses whose chosen court fails the check report discipline unknown: `0fa84e5a3b`, `996d06fb8b` and `d77844af3d`.

**What was fixed now:** the reporting. The report now states the stroke model and its status for every video, and for every contact it gives the outcome and the stage that stopped it.

**What was not fixed, and why:** the court selection itself. The function that chooses the court sits in a file pinned by two frozen manifests. The project's existing remedy, the `shot_consensus` court policy, is behind a rollout flag that must stay off. Both changes need the owner (section 6).

## 1. What was inspected

| stage | where | finding |
|---|---|---|
| entry point | Reports page → `contact_stroke.result_for` → legacy route | `contact_identity_service.apply(contact_stroke_service.analyse(...))`; the flagged route is off |
| contact detection | `src/contact/detect.py` via `ModelBundle.contact` | 27 contacts: 23 associated, 4 without a shuttle on the contact frame |
| side attribution | `src/contact/association.sides_by_rank` | ranks players by court-y RELATIVE to each other: 16 top / 11 bottom. Ranking still "works" on a collapsed court, so these sides are unreliable on this video |
| hitter association | `src/stroke/court_frame.associate_hitter` inside `feature_builder.WindowBuilder.build` | uses an ABSOLUTE half-court test (court-y against net-y = 0.5): 0 of 27 associated |
| feature extraction | `src/stroke/feature_builder.py` | never reached on this video. On a sound court it builds a (31, 104) window, which matches the checkpoint (test 02) |
| checkpoint and loader | `outputs/stroke_models/BFMD_offline_tcn.pt` via `StrokeClassifier.load`, weights-only forced by the launcher | loads, no error; `stroke_temporal_model/1:tcn:BFMD:offline`, 12 classes |
| prediction / abstention | `stroke_inference.classify_contact` | CLASSIFIED / UNKNOWN_LOW_CONFIDENCE (threshold 0.5, set by the dashboard service; the checkpoint declares none) / NO_HITTER_ASSOCIATION / WINDOW_UNAVAILABLE / NO_POSE_EVIDENCE |
| serialisation | `contact_stroke_service._unified` | the status is kept (`stroke_status`), but the association sub-reason is dropped |
| identity | `contact_identity_service.apply` | re-keys contacts to persistent players; 6 contacts stay unattributed (their tracklet is not a confirmed participant), which is correct abstention |
| report | `match_report_service.build` | read `model.model_version` (top-level); the version is at `models.stroke_model.model_version`, so the field was blank |

**Protected and frozen files on this path, which were not edited:**

| file | protected by |
|---|---|
| `contact_stroke_service.py` | pipeline fingerprint, court-side freeze, protected list |
| `contact_identity_service.py` | protected list |
| `stroke_inference.py`, `feature_builder.py`, `court_frame.py` | pipeline fingerprint |
| `court_policy.py` | court-side freeze |
| `views/contact_stroke.py` | authorised-change list |

## 2. Stage table for the traced video

| stage | in | out | stopped by |
|---|---|---|---|
| stored perception records | — | 2,966 frames | — |
| court geometry | 2,966 | 1 court (from frame 988) | **fails `check_quad`: FLIPPED, MIRRORED** (area test skipped: no frame size declared) |
| contact detection | 2,966 | 27 | 4 with no shuttle on the contact frame |
| court side per contact | 27 | 16 top / 11 bottom | sides ranked on the collapsed court |
| hitter association (stroke layer) | 27 | **0** | NO_CANDIDATE_ON_SIDE 16, AMBIGUOUS_SAME_SIDE 11 |
| feature window | 0 | 0 | — |
| stroke classifier | 0 | 0 | never invoked |
| player identity | 27 | 21 attributed | 6 on non-participant tracklets |
| report | 27 | 0 named | the 27 "Unknown" are all ATTRIBUTION_UNRESOLVED |

The Reports page now produces this table for any loaded analysis (section 3).

## 3. What was implemented (no protected, pinned or frozen file was touched)

| file | change |
|---|---|
| `streamlit_app/services/stroke_report_diagnostics.py` (new) | Reads results that already exist. Per-contact outcome: `PREDICTED`, `ABSTAINED`, `ATTRIBUTION_UNRESOLVED`, `INVALID_FEATURES`, `MODEL_UNAVAILABLE` or `NOT_INVOKED`. Also: model provenance and score meaning; the court check using `court_policy.check_quad`; a hitter-association cross-check that recomputes the verdicts with the same functions and shows them only when they agree with the recorded statuses; and the stage table. Runs no model, chooses no court, assigns no player, changes no result |
| `streamlit_app/services/match_report_service.py` | the "Stroke model" and "Contact detector" fields now find the nested versions. Adds `stroke_model_status` (never blank), `events_trace` (one record per contact), `pipeline_stages` and `court_check`. The PDF gains the status, outcome counts and the stage table. The CSV gains `stroke_outcome` and `stroke_outcome_reason`, **appended**, so existing columns keep their positions. The score is labelled an uncalibrated ranking score |
| `streamlit_app/dashboard/views/reports.py` | computes the diagnostics from the stored frames (cached, no model), passes them to the report and the CSV, and shows the stroke model status above the downloads |
| `tests/test_stroke_report_diagnostics.py` (new) | 14 tests (section 4) |
| `tests/stroke_report_diagnostics_mutation.py` (new) | 22 mutants |
| `scripts/contact_stroke_tests.py` | the new test module appended to the runner's NEW list |

**For the traced video, the report now says:**

> Stroke model status: ATTRIBUTION_UNRESOLVED. Of 27 contact(s), the stroke model named 0 and withheld 0 below its threshold. 27 contact(s) were not classified because no hitter could be bound to them, so the model never ran on those. The court geometry used for this video failed the court check (far and near baselines swapped, left and right swapped). With that geometry every player maps onto one half of the court, which is why no hitter could be bound. Strokes cannot be named for this video until its court geometry is corrected.

**The brief's four improvement areas:**

- **A. Contact refinement: not implemented.** No timestamp defect was demonstrated: the shortfall is upstream, in the court. No eligible contact ground truth exists to validate a refinement. The frozen contact detector would also have to change.
- **B. Hitter attribution: issue demonstrated; the fix is blocked.** The attribution rule itself behaves correctly: it refuses rather than guesses. Its input, the court, is wrong. See section 6.
- **C. Track identity: not changed.** The 6 unattributed contacts are correct abstention (non-participant tracklets). A third persistent player appears on a two-player video, but the sides used to look up tracklets were ranked on the collapsed court. Identity should be re-examined after the court is fixed, not before.
- **D. Existing classifier: verified.** The input schema and window (31 × 104, offline, 15 pre / 15 post) match the checkpoint. Indices 0–11 map to the 12 source labels, and all 12 have a display name. Every inference status has exactly one outcome, and only `CLASSIFIED` is a prediction. The score is an uncalibrated softmax maximum, and the threshold of 0.5 comes from the service, not the checkpoint.

## 4. Tests and results

Every run below was made under the restricted-video guard (deny mode). The guard refuses, and logs, any attempt to open, decode or hash a restricted video.

**New tests: `tests/test_stroke_report_diagnostics.py`, 14 tests, all passing.** The module is in the regression runner.

| test | what it pins |
|---|---|
| 01 | the served classifier runs on every eligible two-player contact |
| 02 | the feature window has the shape the checkpoint expects, (31, 104) |
| 03 | class indices, statuses and outcomes map without a gap |
| 04 | a prediction reaches every report format: summary, events, CSV and PDF |
| 05 | missing or invalid features are an explicit abstention |
| 06 | an unattributed contact is never given to a player |
| 07 | a model that did not load is reported as `MODEL_UNAVAILABLE` |
| 08 | a court that fails the check is named, and no label is forced |
| 09 | the same rally on a sound court passes and classifies |
| 10 | the live report never leaves the model field blank |
| 11 | the diagnostics change nothing and load no model |
| 12 | the new code is isolated from models and frozen files |
| 13 | the regression runner lists this module |
| 14 | an inconsistent cross-check shows no per-contact verdict |

**Mutation check: `tests/stroke_report_diagnostics_mutation.py`, 22 of 22 mutants killed.**
- Each mutant plants one defect in a copy of a service, then runs the test module against that copy. 17 mutants target the diagnostics and 5 target the report.
- Examples of planted defects:
  - a below-threshold contact counted as a prediction;
  - a label shown without a prediction;
  - an unsound court passing the check;
  - an unattributed contact given to its side;
  - the cross-check always reporting "consistent";
  - the CSV outcome replaced by the raw status.
- The check also confirms that no mutant made a restricted-video attempt, and that nothing was left in the repository or the temp folder.

**Existing suites that exercise the changed files, run on their own:**

| module | passed | failed | note |
|---|---|---|---|
| `src/tests/test_production_dashboard.py` | 18 | 0 | |
| `src/tests/test_match_format.py` | 20 | 0 | One open under `outputs/annotated` was refused by the guard. The original code produces the same refusal (checked by running the module against the pre-change files). |
| `src/tests/test_end_to_end_consistency.py` | 29 | 0 | |
| `tests/test_production_stroke_model.py` | 15 | 0 | |

**Final guarded regression: `stroke2pcourt_RUN_20261028T192024`.**
- Command, from the repository root: `.venv313\Scripts\python.exe -X utf8 scripts/guarded_regression.py --log <run>/guard.jsonl run`. The guard wraps the project runner (`scripts/contact_stroke_tests.py run`) in deny mode.
- It is compared with the unchanged-code baseline `stroke2pbase_RUN_20261028T174319`, run the same way before any change was applied.

| | baseline (unchanged code) | final (this round) |
|---|---|---|
| modules executed / expected | 73 / 73 | 74 / 74 |
| tests passed | 3,266 | 3,280 |
| tests failed | 4 | 4 |
| new failures compared with the baseline | — | 0 |
| restricted-video access attempts | 0 (114 guarded processes) | 0 (115 guarded processes) |
| record check | `VALID_PASS` | `VALID_PASS` |

**The only difference from the baseline is the added module,** `tests/test_stroke_report_diagnostics.py` (14 passed). Every other module has the same pass and fail counts.

**The 4 failures are the baseline's own:**
- `test_bfmd_contact_recall` test 24;
- `test_rally_segmentation` test 48;
- `test_stroke_inference`, the online-checkpoint causality test;
- `test_stroke_model_training` test 11.

**Release gate:** it passes on this record (`INTEGRATED_DISABLED`), and it fails on the known-invalid control, as it must.

**Records:** the per-module comparison is saved as `baseline_compare.json` in the run folder, and the run is now `CURRENT_RUN`.

## 5. Safety and state

- **No model was trained, fine-tuned or downloaded.** The diagnostics load no model and change no result (test 11).
- **Restricted videos: 0 access attempts.** This covers the trace, the targeted runs, the mutation check and the final regression. The traced video was read from its stored records only.
- **Protected, pinned and frozen files: unchanged.** 59 protected files were compared before and after the change (`scripts/dashboard_wiring_protection.py`), and none changed. The live stroke-pipeline fingerprint is identical, both frozen manifests verify, and the authorised-change file `views/contact_stroke.py` is unchanged.
- **Flags and states: unchanged.** Three states hold:
  - `LEGACY_ALL_OFF`: 7 rollout flags, none on;
  - `INTEGRATED_DISABLED`: the release gate on the final record;
  - `TRAINING_BLOCKED`: the four-player training check.

  The readiness snapshots taken before and after (`scripts/stroke_readiness_baseline.py`) show no change in flags, configuration, contracts, acceptance criteria or fingerprints.
- **Rights and governance: unchanged.** No rights, consent, approval or governance record changed (readiness snapshot), and no authorization record was created. The audit-anchor folder outside the repository does not exist.
- **The near-gate change belongs to the visualization round.** `four_player_annotation/demo.build` gains one keyword, `deployment_consented` (default `False`). It lets the synthetic demo world clear the `product` use for its own synthetic video only. With the default, the demo builds the same records as before.
- **No accuracy is claimed.** The counterfactual in section 0 has no ground truth.

## 6. Decisions only the owner can make (the actual fix)

1. **Court selection on the default route.** Two options:
   - **(a)** Enable the existing `shot_consensus` court policy. It already rejects courts that fail `check_quad`, and on this video it would choose a court that passes (shot 9, a consensus of 125 frames). This changes the rollout flags (`court_policy_shot_consensus`, plus the flagged route), so `LEGACY_ALL_OFF` would no longer hold.
   - **(b)** Approve adding a `check_quad` gate to `contact_stroke_service.court_frame_for`, skipping courts that fail it. This file is pinned by the frozen external-validation manifest and by the court-side freeze, so it needs a deliberate re-freeze of both.

   Either way, **contact detection also changes**: on this video, 27 contacts become 34. The contact baseline must be re-recorded with the owner's approval.
2. **Taxonomy.** The checkpoint emits 12 classes, including `block`, `press`, `push` and `net_kill`, which are outside the requested list. It cannot distinguish high, low or flick serves. On the counterfactual, `block` was 5 of 27 named strokes.
3. **Licence.** The served checkpoint was trained on BFMD, whose licence is unresolved (`LICENSE_BLOCKED` in the project's records). Its outputs on the dashboard are not evaluation evidence.

## 7. Recommendation for four-player doubles (not started)

- **Fix the court first.** Every doubles layer depends on the same court geometry: the side per contact, the four-player windows and the hitter. The same defect would surface there as attribution failure.
- **Keep the stages separate and abstaining.** Use contact detection, then hitter attribution among four (with explicit abstention), then stroke. The two-player diagnostics module is the reporting pattern to reuse: one outcome per contact, the stage that stopped it, and the court check.
- **Do not reuse the BFMD two-player checkpoint for doubles.** It was trained on singles and its licence is unresolved. The disabled four-player adapter stays disabled.
- **The bottleneck is supervision, not the classifier.** There are no rights-cleared doubles contacts with confirmed hitters and strokes (see the four-player audit and owner-decision reports). The blind annotation workflow exists; the footage, people and approvals do not.

## 8. Rollback

The rollback folder is `outputs/stroke_classification/rollback/stroke2p_courtside_20261028/`. It is shared with the COURTSIDE visualization round, which was applied together with this one.
- **`before/`** holds byte-exact copies of the four edited files:
  - three belong to this round: `match_report_service.py`, `views/reports.py` and `scripts/contact_stroke_tests.py`;
  - the fourth, `four_player_annotation/demo.py`, belongs to the visualization round.
- **`SNAPSHOT.json`** lists every edited file's hashes before and after, and every created file's sha256.
- **`ROLLBACK.md`** gives the steps.

**`courtside_viz/` imports the diagnostics service.** To undo only this round, first undo the visualization round, or undo both together.

To undo this round:
1. Restore the three files from `before/`.
2. Delete the four new files: the diagnostics service, the test module, the mutation check and this report.
3. If this round's regression became current, move `CURRENT_RUN` back to `contract24_RUN_20261026T222209`.
