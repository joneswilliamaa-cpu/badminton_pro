# Dashboard wiring applied; court selection stopped (2026-11-01)

**Report version:** 1.

**Superseded in part (2026-11-02, `reports/COURTSIDE_PRODUCTION_INTEGRATION.md`):** the coach dashboard now checks the project's rights records before these layers or their frame decode can touch a video, and a panel shows them. The caveat in section 3 about relying on configuration alone, and "the coach view does not render them", no longer hold for the layers. The upload path itself is still ungated.

**Scope.** The owner approved two changes:
1. switch court selection to the consensus court and re-record the contact baseline;
2. wire the side-first attribution and landing layers into the coach dashboard.

**Outcome:**
- **Change 2 (dashboard wiring): APPLIED.** It is wired and inert: the dashboard route stays `legacy` and the layer switch file does not exist.
- **Change 1 (court selection): STOPPED, nothing changed.** Every way to make it needs something the approval excludes (section 2).
- Production flags are off; release state is `INTEGRATED_DISABLED`; training is blocked; nothing is committed.

## 1. Checked before editing

| check | result |
|---|---|
| `reports/HITTER_LANDING_STAGE2.md` | read; section 7 lists the three ways to change court selection |
| git | HEAD `530a38d`; the `git status` listing is identical to the end of the last round (126 entries); no source, test, config or script file changed since |
| patch | `git apply --check -p2 outputs/trajectory_layers/dashboard_wiring_proposal.patch` exits 0; the router equals its HEAD blob (`e7429379`), the patch's base |
| protected files | none of the three files the patch touches is pinned: they are absent from the stroke fingerprint (`src/stroke_multimodal/fingerprint.py`), the court-side freeze manifest, the frozen external-validation manifest, and both protected lists (`scripts/dashboard_wiring_protection.py`, `scripts/contact_stroke_baseline.py`). Last round's protected-state capture (`traj2_after`) still holds, since nothing changed after it |
| synthetic data | the wiring tests use generated records only: no footage, so nothing needs clearing. The one synthetic video is cleared by the project's rights gate for its own bytes, and an uncleared one is refused before anything runs (`courtside_viz` test 21, re-run this round, passes) |
| other sessions | `badmitnton-b1` and `badmitnton-f5` were idle, and were asked to hold off the shared records; b1 acknowledged |

## 2. Court selection: STOPPED

**What "switch to consensus" means in this code.** The policy is the production flag `court_policy` in `config/contact_production_flags.json` (`production_first_valid` today, `shot_consensus` to switch). The flag is read only by the flagged entry point (`src/contact_events/flagged_analysis.py`), which runs only when the dashboard route is `flagged_analysis`.

**Each route needs something this approval excludes:**

| route (section 7 of the stage-2 report) | what it needs | why it stops here |
|---|---|---|
| set `court_policy` to `shot_consensus` | **two production flags on.** The rollout gate requires `dashboard_route_flagged` for this feature (`DEPENDENCY_OFF:dashboard_route_flagged`). Rollout state becomes `EXPERIMENTAL_ON`, with a violation | the approval says production flags stay off and the release state stays `INTEGRATED_DISABLED` |
| | **an owner authorisation record:** an `APPLIED` entry in `outputs/contact_stroke/production_change_authorisations.json` (`NO_OWNER_AUTHORISATION`) | creating it is creating an approval record; the approval forbids it |
| | **a passing independent evaluation** on a rights-cleared held-out set (`NO_PASSING_INDEPENDENT_EVALUATION:court_policy_shot_consensus`) | no footage is cleared for `evaluation`, so it cannot be produced without restricted data |
| gate `court_frame_for` in code | an edit to `streamlit_app/services/contact_stroke_service.py` | that file is pinned twice: by the stroke fingerprint (`CODE["contact_local_court"]`), which the frozen external-validation manifest verifies, failing closed; and by the court-side validation freeze (`FROZEN_BEFORE_ANY_ELIGIBLE_EVALUATION`; `tests/test_court_side_validation.py` test 2). Both would have to be re-frozen: an unapproved governance exception |
| confirm a court per video | a person confirming each video's court | not a code change; no reviewer and no cleared footage |

The gate's answer was checked live (`rollout.gate`, read-only): for the consensus feature alone it returns BLOCK, with all three reasons above. The live evidence is empty: no passed evaluation, no authorised feature.

**Re-recording the contact baseline is blocked on its own.** `scripts/contact_stroke_baseline.py record` rewrites `outputs/contact_stroke/production_baseline.json`, which is a protected file. It digests `contact_stroke_service.analyse()` over three stored analyses of real uploads (`upload_af9cbeec82`, `upload_84103b506e`, `upload_0e46ae10d1`), and none of them is rights-cleared. A baseline on synthetic data instead would need the script changed, which changes what the baseline means. With court selection unchanged, production's contact output is unchanged, so no re-recording is needed now. The baseline still verifies.

**What would unblock it (owner decisions):**
- **Flag route:** approve turning on `dashboard_route_flagged` and `court_policy: shot_consensus`, and accept rollout state `EXPERIMENTAL_ON` with the gate's violation recorded. Alternatively, approve an authorisation record, while the evaluation evidence stays missing until footage is cleared for `evaluation`.
- **Code route:** approve re-freezing the external-validation manifest and the court-side freeze. Then edit `court_frame_for` to use the per-shot consensus court, and re-record the baseline on footage cleared for that use.

## 3. Dashboard wiring: APPLIED

**The prepared patch, unchanged** (`git apply -p2`). Straight after applying it, the three blobs equalled the patch's own index lines `33aa7f2`, `ae23ab4` and `e74982c`. Later edits this round changed all three files again: the `failure_reason` fix and a docstring section in the router, and the approval comments in the two tests (section 4).
- **`streamlit_app/services/contact_analysis_router.py`:**
  - on the **flagged route only**, after identity, the layers are attached when their switch (`config/contact_trajectory_layers.json`) enables one;
  - the frame size is decoded for them;
  - the switch and the layers' versions join the cache key.
- **The allow-list exception:** the same three module names are added to the two production-reachability lists:
  - `tests/test_contact_inference_hardening.py` test 19;
  - `tests/test_contact_stroke_increment.py` test 25.

  The names are `src.contact_events.trajectory_layers`, `hitter_attribution` and `landing_estimate`.

**The exception is exactly what the wiring needs.** Each name was removed in turn from a temporary copy of each test, with the repository root pinned and an unmodified copy as a control:
- the control passes;
- every removal fails, naming that module.

`synthetic_rally` (the test generator) is not reached and not listed. No other entry changed.

**A third caller list, not named in the stage-2 report.** Last round's `tests/test_trajectory_layers.py` test 11 allowed exactly one production caller of `attach`, the gated viewer path. It now allows exactly two, pinned structurally:
- the viewer path, with its gate-first order unchanged;
- the router's single call, which must sit directly under `if layers.any_enabled:`, after the legacy route's `return` and after both identity branches.

The test also asserts that the live configuration keeps the dashboard path off.

**One change beyond the patch, found by testing.** The router's contract (its docstring) says a result whose experimental part failed is never cached. The patch did not extend that to the two layers.
- **The defect:** with all five flags at their defaults, the flagged result carries no `contact_flags`, so `failure_reason` returned before looking at the layers. A `LAYER_FAILED` layer would have been cached for the session's 30 minutes.
- **The fix:** `failure_reason` now checks the two layers in both cases. Every existing reason, and its order, is unchanged.

**What the coach sees: nothing new yet.**
- **Default state:** the route is `legacy` and the switch file is absent, so the dashboard runs exactly as before.
- **Even if both were switched on:** the layers' keys would be in the result, but the coach view (`views/contact_stroke.py`, protected by the contact baseline) does not render them. The patch did not include a view change.

**A caveat for any future enablement.** The coach dashboard has no per-video rights gate; it never had one, for any of its analyses. On the viewer path, a rights gate guarantees the layers never run on uncleared footage. On the dashboard, that guarantee now rests on configuration:
- the route is legacy;
- the switch is absent;
- the rollout gate blocks both features.

Turning both on would run the layers, and the frame decode, on whatever the dashboard analyses.

## 4. Files changed

| file | change |
|---|---|
| `streamlit_app/services/contact_analysis_router.py` | the patch; `failure_reason` covers the layers; a docstring section |
| `tests/test_contact_inference_hardening.py` | the patch (3 names); the comment records the approval |
| `tests/test_contact_stroke_increment.py` | the patch (3 names); the comment records the approval |
| `tests/test_trajectory_layers.py` | test 11 (two callers, structural checks); new tests 12 (the router's behaviour) and 13 (a failed layer is never cached); 11 → 13 tests |
| `tests/trajectory_layers_mutation.py` | the harness can mutate the router; 45 → 53 mutants |
| `src/contact_events/rollout.py` | a comment only (the layers are now reachable on the flagged route); no feature, flag or evidence rule changed |
| `reports/HITTER_LANDING_STAGE2.md` | a "superseded in part" note only |
| new: `reports/DASHBOARD_WIRING_20261101.md` | this report |

**Not changed:**
- every protected, frozen or fingerprinted file;
- every config and flag file;
- every rights, consent, permission, approval or authorisation record;
- court selection;
- the contact baseline;
- the coach view.

## 5. Tests, mutation and regression

All were run under the restricted-video guard (deny mode).

**Full regression: `wiring_RUN_20261101T153602`, VALID_PASS.** It is now the current regression record.
- **Modules:** 77 of 77 ran, with none incomplete.
- **Tests:** 3323 passed and 4 failed.
- **Compared with last round's `trajlayers2_RUN_20261101T012123`:** 2 more tests pass (`tests/test_trajectory_layers.py`, 11 → 13). No new failures; nothing newly fixed. The 4 failures are the same known ones:
  - `src/tests/test_bfmd_contact_recall.py` test 24;
  - `src/tests/test_rally_segmentation.py` test 48;
  - `src/tests/test_stroke_inference.py`, `test_the_online_checkpoint_is_causal_safe`;
  - `src/tests/test_stroke_model_training.py` test 11.
- **Guard:** 118 guarded processes, 0 restricted-access attempts.
- **Record check:** its control (a record known to be incomplete) was correctly rejected as `INVALID_INCOMPLETE`. On this record, the release gate gives regression tests PASS and release state `INTEGRATED_DISABLED`.

**Focused suites.** They were run while editing, and each is covered again after the last edit:
- all but the last three are part of the full regression, which started after the last edit (15:32 → 15:36);
- the last three are outside the regression runner and were re-run after it, with the same results.

| suite | passed | failed |
|---|---|---|
| `tests/test_trajectory_layers.py` | 13 | 0 |
| `tests/test_contact_inference_hardening.py` | 22 | 0 |
| `tests/test_contact_stroke_increment.py` | 29 | 0 |
| `tests/test_production_readiness.py` | 8 | 0 |
| `tests/test_dashboard_flagged_integration.py` | 12 | 0 |
| court and identity alignment | 12 | 0 |
| contact production pipeline | 15 | 0 |
| stroke classification hardening | 14 | 0 |
| `src/tests/test_contact_stroke_dashboard.py` | 50 | 0 |
| hitter attribution | 15 | 0 |
| landing estimate | 15 | 0 |
| restricted-video guard | 8 | 0 |
| `courtside_viz` (test 21: the rights gate clears the synthetic video and refuses an uncleared one) | 21 | 0 |
| `four_player_annotation` | 51 | 1 |
| `hitter_ground_truth` | 19 | 1 |

The last two failures are outside the regression runner, known and unchanged:
- **`four_player_annotation` test 15** has failed since 2026-10-22.
- **`hitter_ground_truth` test 07** launches a subprocess naming the synthetic demo video. The guard refuses it, as in the last two rounds.

**Mutation: 53 of 53 mutants killed** (`python tests/trajectory_layers_mutation.py`). None failed to apply, none made a restricted-access attempt, and nothing was left behind. The 8 new router mutants, and the tests that kill them:

| mutant | killed by |
|---|---|
| the layers attached on the legacy route | 12 |
| the layers attached whatever the switch says | 12 |
| no frame size decoded for the layers | 12 |
| the frame size decoded with everything off | 12 |
| the decoded frame size not passed to the layers | 12 |
| the cache key ignores the layers | 12 |
| a failed layer cached (flags at defaults) | 13 |
| a failed layer cached (a flag on) | 13 |

The harness puts a mutated copy ahead of the real file on the import path. Test 11's structural checks read the real file from disk, so they cannot see these mutants; tests 12 and 13 kill them by behaviour.

## 6. Restricted data, training and production

**Restricted video: none accessed.** Nothing was opened, decoded, hashed or fingerprinted.
- The guard recorded 0 attempts in both the regression and the mutation run.
- The one refusal this round is the known `hitter_ground_truth` test 07 (section 5).
- **Derived records:** the regression and the protected-state capture's baseline check read the three stored analyses that the contact baseline is built on. These are derived JSON records, not video; this is the standing regime and nothing new.

**Rights, consent, permission and approval records: none created or modified.** Every repository file written since last round ended (02:50) was listed, outside `.git` and the virtual environments:
- this round's 7 edited files and its report;
- the regression run's folder, `INDEX.json`, `CURRENT_RUN` and `test_results.json`;
- the post-run captures;
- four files rewritten by the standing regression and capture scripts:
  - `outputs/contact_stroke/production_readiness/evaluation_dataset_check.json`;
  - `outputs/stroke_classification/training_readiness.json`;
  - `outputs/contact_stroke/production_verify.json`;
  - `outputs/player_names.json`, the display-name store. A test writes temporary names into it and removes them; it is `{}`.

None of these is a rights, consent, permission, approval or authorisation record.

**Training: none.** No model or checkpoint was written. `scripts/four_player_training_readiness.py --check` returns:
- `TRAINING_BLOCKED`;
- 0 of 8 gates;
- `training_started: false`;
- rights registry: 5 videos, 0 rights-cleared.

**Production: off.**

| check | result |
|---|---|
| rollout state | `LEGACY_ALL_OFF`: 9 settings, none on, no violations |
| release state on the regression record | `INTEGRATED_DISABLED` |
| `config/contact_production_flags.json` | unchanged: `court_policy` `production_first_valid`, the four booleans false |
| `config/contact_dashboard_integration.json` | unchanged (tracked, last written 2026-10-10): `route` `legacy` |
| `config/contact_trajectory_layers.json` | absent, so both layers are off |

**Protected state: unchanged.** `scripts/dashboard_wiring_protection.py compare traj2_after wiring_after` reports:
- 59 protected files compared, none changed;
- the live stroke fingerprint identical;
- both frozen manifests verify `OK`;
- the contact baseline verifies (exit 0);
- git HEAD unchanged;
- rollback materials preserved.

The readiness baseline (`outputs/stroke_classification/baselines/after_dashboard_wiring_20261101.json`) differs from last round's only in:
- the git entries;
- the current regression record and its pass count;
- this round's rollback folder;
- last round's rollback folder, which gained its `SNAPSHOT.json` and `ROLLBACK.md` after last round's capture.

## 7. Remaining blockers

1. **Court selection:** stopped (section 2). It needs an owner decision on flags and evidence, or on re-freezing two manifests.
2. **Contact baseline re-recording:** no rights-cleared stored analysis exists; the baseline stays on its three stored analyses and still verifies.
3. **Showing the layers to coaches:**
   - the view does not render them, and the view is protected;
   - turning them on needs the flagged route and the switch, each blocked by the rollout gate (authorisation, a passing independent evaluation, and for attribution a human-review workflow).
4. **Accuracy of both layers:** NOT_MEASURED. No ground truth is cleared for evaluation.
5. **Unchanged:** the BFMD licence, the draft taxonomy, and the blocked COURTSIDE classifier.

## 8. Git status and rollback

**Nothing is committed or staged.** HEAD is still `530a38d`.

**`git status`: 126 → 128 entries.** The two new lines are:
- ` M tests/test_contact_inference_hardening.py`
- ` M tests/test_contact_stroke_increment.py`

The other changed files were already listed before this round:
- **`streamlit_app/services/contact_analysis_router.py`:** git listed it as modified before this round too, from stale index metadata. Its content then was byte-identical to the commit (sha256 `AB4D2C79…`, blob `e7429379`).
- **`src/contact_events/rollout.py`:** carries last round's uncommitted changes.
- **`tests/test_trajectory_layers.py` and `tests/trajectory_layers_mutation.py`:** untracked since last round.

This report sits under the already-untracked `reports/`. The run records and the rollback folder are under `outputs/`, which is gitignored.

**Line endings.** `git apply` ran under the system setting `core.autocrlf=true`, so it rewrote the three patched files with CRLF line endings; they were LF before.
- Git normalises them back: `git diff` shows only the intended lines, and a commit would store LF.
- The CRLF files are the ones that were tested, so they were left as they are.

**Rollback:** `outputs/stroke_classification/rollback/dashboard_wiring_20261101/`.
- `before/` holds byte-exact copies of the 7 files this round could edit.
- `SNAPSHOT.json` holds each file's sha256 before and after.
- `ROLLBACK.md` gives the steps:
  1. **Restore** each modified file from `before/`. The router's copy is its committed version, so this undoes the patch and the follow-on edits together. Do not use `git apply -R` alone: it would leave the follow-on edits in place.
  2. **Delete** `reports/DASHBOARD_WIRING_20261101.md`.
  3. **Point `CURRENT_RUN` back** at `trajlayers2_RUN_20261101T012123`, and copy that run's `test_results.json` over `outputs/contact_stroke/test_results.json`.
  4. **Check** with `git hash-object streamlit_app/services/contact_analysis_router.py`, which must print `e742937983110bd2d9e8f3a7c261cb4d3a08f0a2`. Do not rely on `git status`, which may keep listing the router as modified, as it did before this round. Then compare the protected-state capture with `traj2_after`.

No configuration, flag or protected file changed, so none needs restoring.
