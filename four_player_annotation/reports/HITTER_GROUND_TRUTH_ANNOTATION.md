# Blind hitter-box annotation and adjudication — implementation report

Date: 2026-10-24 (finished 2026-10-25). Scope: the four-player annotation app (`four_player_annotation/`).

## Verdict

| | status |
|---|---|
| **Implementation** | **DONE.** Blind two-pass hitter-box annotation, separate adjudication, a versioned human-only record, and a document in the frozen protocol's ground-truth format. Works end to end in practice mode on the synthetic demo. |
| **Ground-truth collection** | **NOT STARTED, and not possible today.** No project video passes the rights gate for annotation plus evaluation (see Blockers). |
| **Ground-truth validation** | **NOT DONE.** No labels exist, so none was validated. |
| **Evaluation of the attribution rules** | **NOT RUN.** Every metric is **NOT_EVALUATED**. |

Implementation success is not ground-truth success. The page can record human hitter boxes correctly and blindly. Not one real label has been recorded, and none can be until the blockers below are cleared by the people who own them.

## 1. What was built

| file | change | purpose |
|---|---|---|
| `four_player_annotation/hitter_truth.py` | new | The data-access layer, holding every rule: the gate before any decode, roles from the ledger, the slot legend, pass annotations, corrections, submission, comparison, adjudication, readiness and the ground-truth document. Schema `four_player_hitter_ground_truth/1`. |
| `four_player_annotation/hitter_truth_app.py` | new | Its own Streamlit page (port 8536), separate from `app.py`. It displays and calls `hitter_truth.py` and nothing else. |
| `four_player_annotation/tests/test_hitter_ground_truth.py` | new | 20 tests: the 15 required areas plus import isolation, file-access isolation, two page runs and repository isolation. |
| `four_player_annotation/tests/mutation_check.py` | edited | Adds `--hitter`: 68 mutants run against the new tests. The default run (the app's 173 mutants) is unchanged. |
| `four_player_annotation/README.md` | edited | Section 4b, its tests, its limitations and its removal note. |
| `tests/test_court_side_validation.py` | edited (one condition) | Test 10's name scan skips a file ending in `tests/test_hitter_ground_truth.py`. That test file reads the frozen evaluator's `gt_problems` and `CONDITIONS` to check its own output; reading the evaluator in a test is not using it. The line names neither tool, so app test 15's rule against mentioning the app outside its folder is unaffected. |
| `four_player_annotation/reports/HITTER_GROUND_TRUTH_ANNOTATION.md` | new | This report. |

**No frozen file was edited**, and no file in the protected list was touched.

## 2. How the workflow behaves

**Purposes.**
- `GROUND_TRUTH` needs the project's own gate (`RightsGate`) to clear storage, annotation **and** evaluation for the exact bytes, and writes to a REAL store, `data/hitter_ground_truth.sqlite`.
- `PRACTICE_ONLY` uses the demo's existing authorization: `DemoGate`, scoped to the demo's own bytes, clearing storage and annotation only. It writes a SYNTHETIC store inside the demo world.
- Any other combination is refused: the demo gate for ground truth, a store of the wrong mode, any other store file, or synthetic footage as ground truth whatever the gate says.

**The video.** `open_video` fingerprints the bytes fresh, runs the gate, and only then constructs the reader. A refused video is never probed, decoded or previewed.
- Every call re-runs the gate, so a withdrawn consent or revoked grant refuses the next call.
- Every write re-reads the bytes, so a file changed in place with its size and modification time restored is caught.

**Roles**, all from the existing ledger and owner list:
- pass A is an assigned annotator holding only `STROKE_ANNOTATE_PASS_1`;
- pass B is an assigned annotator holding only `STROKE_ANNOTATE_PASS_2`;
- the adjudicator is the assigned adjudicator with `STROKE_ADJUDICATE`, never one of the video's annotators.

The first person to save owns a pass for that video. No permission, reviewer, rights, consent or approval record is created anywhere.

**The record.** One annotation holds:
- the frame index, and that frame's own presentation timestamp (a supplied timestamp must match within 1e-6 s);
- the hitter as PERSON_BOX, UNSURE or NOT_VISIBLE;
- the box in source pixels `[x1, y1, x2, y2]` (origin top-left, x right, y down), validated against the frame size, at least 4 px, whole pixels only, and confirmed by the person;
- its source: a drag or typed corners;
- the slot P1–P4 or UNKNOWN;
- contact certainty and hitter certainty, kept separate;
- reasons, using the frozen protocol's seven conditions word for word, and a note;
- the pass, the person, `identity_assurance: LEDGER_AUTHORIZED_TYPED_ID_NOT_AUTHENTICATED`, and the rights decision's entry hash, the declaration hash and the consent declaration's hash, read from the project's records;
- the session and match, `created_at` and `revised_at`, and `ai_suggestions_shown: false` / `reference_suggestions_shown: false`.

Every create, correction, withdrawal, submission and adjudication goes in the store's append-only, hash-chained audit history. A correction records each changed field's old and new values.

**Slots.** The adjudicator describes P1–P4 per match group by position and kit. The legend locks once any pass starts, so P1 means the same person for both passes and the whole match.

**Adjudication** is available only after both passes are submitted. Contacts are paired one to one within 5 frames at 30 fps, and the comparison names every disagreement:
- `CONTACT_TIMING` (any frame difference);
- `HITTER_OUTCOME`;
- `HITTER_BOX` (IoU below 0.5);
- `PLAYER_SLOT`;
- `UNCERTAINTY_REASONS`;
- `CERTAINTY`;
- `CONTACT_FOUND_BY_ONE_PASS_ONLY`.

Each decision needs a rationale:
- `CONFIRMED_AGREEMENT` requires no disagreement, and the adjudicator still picks whose reading stands;
- `RESOLVED` takes a chosen pass, or the adjudicator's own validated reading;
- `UNRESOLVED_DISAGREEMENT` asserts no hitter;
- `NOT_A_CONTACT` is left out of the document.

The decision keeps copies of both passes. Nothing is decided automatically; even an exact agreement waits for the adjudicator.

**The document** is built in memory in `court_side_attribution_ground_truth/1`, with:
- `partition: UNREGISTERED`, `protocol_sha256: null` and `evaluation_ready: false`;
- a final box without an identified slot exported as UNSURE.

On a fully cleared (test-double) round, the frozen `gt_problems` refuses it only with `NOT_LABELLED_UNDER_THE_FROZEN_PROTOCOL` and `NOT_HELDOUT`. In other words the format is right, and registration is the step that is missing.

## 3. Blindness evidence

Blindness is enforced in the data-access layer, not by hiding panels.

- **Nothing model-derived is loaded.** Test 7 runs the page in a fresh process through a pass and lists every loaded module. None of these appear: AI outputs, overlays, references, the stroke-annotation service, the blind-review module, navigation, export, `src.stroke*`, `src.stroke_doubles` (both rules), doubles_attribution, player_evidence, shuttle_trajectory, production_layers, the pipeline, `streamlit_app`, player_tracking, torch.
- **Nothing model-derived is read.** Test 7b records every file a full round opens: only the temp world's governance records, its video, three project config files and code. The demo world's AI outputs sit next door and are never opened, and nothing is written inside the repository.
- **No way in for a prediction.** The API has no parameter for a track id, prediction, score or reference: an unknown keyword is a `TypeError`, and an adjudicator's final reading with an extra field is refused. No stored record, comparison, document or history detail contains a prediction-like key.
- **Pass isolation.**
  - A pass reads only its own records, before and after submitting.
  - It cannot correct or withdraw the other's records.
  - Its history holds its own actions only.
  - Until both passes are submitted, the adjudicator's history redacts pass details and event ids.
  - Refusal messages carry no content of the other pass.
- **Reloads, errors, exports, session state** (test 14, plus the live browser check):
  - a new session as pass B shows nothing of pass A;
  - a pass-B error shows nothing of pass A;
  - pass B and the adjudicator get no export before both passes are submitted;
  - changing the reviewer id in one browser session *writes* every input back to empty and replaces the frame chart. This was verified in a real browser: pass A's unsaved dragged box did not reach pass B, even after pass B interacted.

## 4. Rights-blocked footage was never decoded

- **Test 11** traps all three decoder entry points: `timebase.probe`, `frame_table` and `exact_frame`. Each of these is refused with zero decoder calls:
  - videos whose rights decision is REJECTED, LICENSE_BLOCKED, NEEDS_MORE_EVIDENCE or absent;
  - a video whose consent is withdrawn, or which is missing from the owner list;
  - other bytes, even one byte different;
  - ground truth through the demo gate;
  - evaluation through a gate that clears annotation only (`NO_PARTITION_ASSIGNED`);
  - bytes the project's real records do not know.
- **Test 12** covers bytes changed after opening: appended, and changed in place with size and mtime restored. Every call refuses, and re-opening is refused before decoding.
- **Test 17 and the live check:** ground-truth mode refused the demo file with "REFUSED before decoding", drew no chart and created no store.
- **No real video was opened, fingerprinted or decoded in this round.** The real records were only read, to show they refuse a synthetic file they do not know.

## 5. Tests and mutation results

| suite | result |
|---|---|
| `four_player_annotation/tests/test_hitter_ground_truth.py` | **20 passed, 0 failed** |
| `mutation_check.py --hitter` | **68 / 68 mutants killed, nothing left behind** (final code) |
| `tests/test_court_side_validation.py` | **10 passed, 0 failed**, including test 10 with the new file present |
| `four_player_annotation/tests/test_four_player_annotation.py` | **50 passed, 1 failed — the failure predates this round** (see Blockers 6) |
| full regression `hitterbox17_RUN_20261025T015425` | **VALID_PASS**: 70/70 modules, 3,110 passed, 4 failed (the 4 known pre-existing baseline failures), 0 new; release gate INTEGRATED_DISABLED. Now the current record. |

**How the mutation result was reached.** Three runs, each on the code as it stood:

1. **64/64 killed — but not trusted.** Test 06 was credited with kills it could not make: its leak check searched history rows, which carry random chain hashes, for the digits "233" and "271". The check now looks only at content fields, and test 06 passed five repeats.
2. **66/67.** One survivor: *"a reset forgets instead of emptying"*. AppTest cannot tell writing an empty value from removing the key, because its simulated browser adopts the server's default. The tests now assert Streamlit's `set_value` flag, which is what pushes the empty value to a real browser.
3. **68/68**, on the final code. Every kill is credited to the test written for that safeguard (box rules to 01–03, adjudication to 08, roles to 10, page behaviour to 14, 16 and 17).

Test 18 later dropped a redundant check that spelled out protected module names (see below). No mutant was killed by test 18, so the result holds for the final test file.

**How the regression result was reached.** The first full run, `hitterbox17_RUN_20261025T002741`, was **VALID_FAIL**: 3,109 passed, 5 failed. The fifth failure was `tests/test_court_side_attribution.py` test 10. Its name scan flagged the new test file, because that file's own isolation check spelled out the protected module names. The check was redundant with test 07's module check, so it was removed rather than disguised.

That failing run also overwrote the live `outputs/contact_stroke/test_results.json`, which turned `release_gates` to IMPLEMENTATION_INCOMPLETE. The file was restored from the current record's copy (`validation16_RUN_20261023T215040`, sha256 `ced9fe5d…`, as the snapshot's rollback describes). States were back to INTEGRATED_DISABLED before the second run. The failing run is kept in the regression history, indexed as not the current record.

**The live check** ran on port 8546 with a temporary demo world, config and anchor folder; your app on 8535 was not touched. Playwright dragged boxes on the frame chart:
- a drag aimed at [230, 60, 270, 140] stored [229, 60, 269, 139] as `HUMAN_DRAG`, the difference being 0.87 screen px per frame px;
- the form emptied after saving;
- the identity switch carried nothing over.

The live check also found two page defects that AppTest could not show, both fixed before the final mutation run:
- removed widget values stayed in the browser and were sent back, which would have carried one person's unsaved input to the next person on the same browser;
- an abandoned drag came back when returning to its frame.

The final code was re-checked live: the form empties after a save, an identity switch carries nothing over, and an abandoned drag stays gone.

## 6. Protected state

| check | before | after |
|---|---|---|
| 15 frozen files, byte-identical | hashed, `verify_freeze() == []` | 15/15 identical, `verify_freeze() == []` |
| freeze manifest sha256 | `a1533a3a…e1e6` | unchanged, `a1533a3a…e1e6` |
| governance and rights records (27 hashed) | recorded | identical |
| video gate results (10 videos) | recorded | identical |
| release states | TRAINING_BLOCKED / INTEGRATED_DISABLED / LEGACY_ALL_OFF | unchanged |
| protected-file capture | `before_hitter_box_annotation_20261024` | 59 protected files compared: 0 changed, live fingerprint identical, git HEAD the same |

Also confirmed:
- no model was loaded or trained;
- no restricted video was decoded;
- no ground-truth, approval, rights, consent, permission or reviewer record was created;
- the project's ground-truth store `data/hitter_ground_truth.sqlite` does not exist.

## 7. Blockers (missing capabilities, reported rather than worked around)

1. **No authentication.** The existing identity mechanism is a typed id authorized by the permission ledger. Records say so, and readiness always lists `IDENTITY_NOT_AUTHENTICATED`. Authenticated identity is an owner decision; this round did not invent it.
2. **The four-player gate can never clear `evaluation`.** Its candidate has no partition, since the owner list's `partition` field is not copied, so every video gets `NO_PARTITION_ASSIGNED` for evaluation. Changing that would change gate results, which this round was not allowed to do. Assigning a HELDOUT partition is an owner and governance step with no path in the existing gate.
3. **No project video is cleared at all.** Rights decisions, consent declarations, reviewer grants and the contract approval do not exist for any real footage.
4. **Nobody can annotate or adjudicate real footage.** No project reviewer holds the pass or adjudication permissions for any real video.
5. **No held-out registration path.** This tool deliberately has none. Registration, the prior-use check against the development rallies and consumed test sets, and the perception-records freeze all belong to the frozen protocol's procedure. The 270 anchors and the 21 development rallies were not used.
6. **Pre-existing failure: app test 15** ("nothing outside the app mentions it") has been failing since 2026-10-22/23, before this round. Five files from earlier rounds name the app's folder:
   - `src/stroke_doubles/court_side_validation.py:774` (frozen) reads the app's `schema.py`;
   - `config/four_player_stroke_research.json` names the app's draft taxonomy;
   - `tests/test_four_player_stroke_research.py`, `tests/test_court_side_attribution.py` and `tests/test_court_side_validation.py` list the app folder among their scan folders.

   This round added no such mention; the before-round backup already contains one. The frozen file cannot change, and loosening app test 15 needs the owner's decision. Until then, the app's original 173-mutant set cannot run (its unmodified copy must pass every test). The app modules it covers were not changed in this round.

## 8. What was not done

- No evaluation ran.
- C1–C5 and D1–D4 were not set.
- The freeze command was not run, and no threshold changed.
- No model was trained.
- No production flag or route changed.
- No rule output was read while annotating.

## 9. Rollback

Directory: `outputs/stroke_classification/rollback/hitter_box_annotation_20261024/`. It holds the `before/` byte-exact backups, `SNAPSHOT.json` (hashes of every edited and created file), `diff_edited_files.patch` and `ROLLBACK.md`.

To roll back:
1. Copy the three backups over `mutation_check.py`, `README.md` and `tests/test_court_side_validation.py`.
2. Delete the four created files.
3. Move `CURRENT_RUN` back to `validation16_RUN_20261023T215040`.

No data store needs removing, because none was created in the project.


## Erratum (2026-10-25)

Section 4 of this report says that no real video was opened, fingerprinted or decoded in this round. **That is wrong.** No video was *decoded* for annotation, but bytes were read:

- **The gate-results capture.** It ran before and after the round (a scratchpad check carried over from earlier rounds) and computed sha256 fingerprints of the 10 videos the app offers, including the two rights-blocked uploads.
- **Both full regressions.** `hitterbox17_RUN_20261025T002741` and `hitterbox17_RUN_20261025T015425` ran two tests that hash every file in `outputs/uploads`: `tests/test_stroke_readiness_gates.py::test_05` and `tests/test_stroke_annotation_governance.py::test_10`. They also ran one test that probes the container timestamps of a FineBadminton video (`tests/test_contact_production_pipeline.py`).

Details: `reports/EVALUATION_REGISTRATION_AND_FREEZE_REVIEW.md` §5.
