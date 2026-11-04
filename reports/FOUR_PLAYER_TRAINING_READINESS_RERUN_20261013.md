# Four-player training readiness: re-run of 2026-10-13

**Report version:** 1 (round 7). It does not replace `FOUR_PLAYER_TRAINING_READINESS.md` (round 6), which stays as written.

**Decision: `TRAINING_BLOCKED`. No training was run.**

- **0 of 8 gates pass.**
- No newly acquired doubles footage exists, and no footage of any kind is rights-cleared.
- No baseline experiment was run, no experiment folder was created, and no metric exists.
- The release state stays `INTEGRATED_DISABLED` and the rollout state stays `LEGACY_ALL_OFF`.
- No label was manufactured and nothing was computed from unlabelled data.

**Saved evidence:** `outputs/stroke_classification/four_player/runs/rerun_20261013/` (`inventory.json`, `eligibility.json`, `training_readiness.json`). The round-6 output files were not touched.

**Evidence legend:**

- **V**: verified here, from files and records on this machine;
- **D**: documentation;
- **R**: a recommendation.

## 1. Is there newly acquired, rights-cleared doubles footage? (V)

**No.** Every place where new footage or a clearance would appear was checked:

| checked | finding |
|---|---|
| video files in the project's data folders | none newer than 2026-10-10; the newest video anywhere is dated 2026-09-28 |
| video files in the user's Downloads, Desktop, Documents and Videos folders | none newer than 2026-10-10 |
| the external-dataset folder | 0 videos |
| the dataset inventory | content hash `daf0c856…`, **identical to round 6**: 41,411 files walked, 0 from Drone_BD_ControlArea or Badminton hit detection |
| the footage-rights registry | 5 videos: 2 `LICENSE_BLOCKED`, 3 `NEEDS_HUMAN_RIGHTS_REVIEW`, **0 `RIGHTS_CLEARED`** |
| the footage-rights review log | does not exist: **0 decisions** |
| first-party recording consent declarations | **0** |
| footage-rights declarations | **0** |
| registered rights reviewers | **0** (one reviewer is registered, with a domain role only) |
| the project's labelled-data manifest (`config/doubles_stroke_evaluation_manifest.json`) | **absent**; only the template exists |
| label, annotation and ledger files | none newer than 2026-10-10 |
| config files | none changed since before round 5 |

**One record needs reading with care.** The rights-declaration file records that the operator authorised the *use* of three files on 2026-09-26. The same record states that this cleared no video ("0 videos cleared"), because an instruction to use a file is not a grant of rights in it. The registry agrees: those three files are `LICENSE_BLOCKED` or `NEEDS_HUMAN_RIGHTS_REVIEW`. That authorisation was not treated as a clearance.

## 2. The eight gates (V)

| # | gate | result | evidence |
|---|---|---|---|
| 1 | rights-cleared doubles footage | **FAIL** | no labelled-data manifest; 0 rights decisions; 0 cleared videos in the registry |
| 2 | contact timestamps | **FAIL** | no manifest, so no validated contact frame on cleared footage |
| 3 | individual hitter identities | **FAIL** | no manifest, so no drawn hitter box |
| 4 | ground-truth stroke labels | **FAIL** | no manifest, so no stroke label on cleared footage |
| 5 | annotations valid | **FAIL** | nothing to validate; 0 examples accepted |
| 6 | match-disjoint train / validation / test split | **FAIL** | nothing to split |
| 7 | owner's taxonomy | **FAIL** | no four-player stroke taxonomy exists |
| 8 | owner's acceptance criteria | **FAIL** | state `PROPOSED`; 25 owner values missing |

**Gates 1 to 6 fail together for one reason:** there is no labelled-data manifest. They are not six separate defects.

**What the only labelled doubles events on disk give** (S², re-screened live): 1,907 candidates, **0 accepted**. Each is refused because:

- no target taxonomy exists;
- its hitter letter is not mapped to a tracked player (no video);
- its frame is a shot's start, not a validated contact.

S² also has only 2 independent player groups, where a three-way split needs 3. **No split was created.**

## 3. The owner's taxonomy and acceptance criteria (V)

**Taxonomy: none to review.** No four-player stroke taxonomy has been recorded, and none was chosen here. Label sets that exist in the project, none of them approved for this purpose: production singles (9 classes), S² (15), BFMD (12, singles), FineBadminton-20K (11, singles).

**Acceptance criteria: structure only.** `config/doubles_stroke_acceptance_criteria.json` is well-formed (0 structural problems) and in state `PROPOSED`:

- all 24 thresholds are empty: 12 metrics for singles and the same 12 for doubles;
- the owner approval reference is empty.

**The 12 metrics, each awaiting an owner value:**

- hit detection: precision, recall, missed rate, duplicate rate;
- timing: median absolute error in frames;
- hitter attribution: accuracy with unknowns counted wrong, known-hitter coverage;
- stroke given the hitter: accuracy;
- end to end: rate;
- abstention: no-stroke-class rate;
- classification: macro-F1, minimum per-class recall.

None was set here.

## 4. The decision's six blockers (V)

1. No source is eligible for stroke training.
2. No usable target taxonomy.
3. No supervised examples (0).
4. No valid match-level split.
5. Acceptance criteria not set.
6. No rights decision permitting training.

These are unchanged from round 6. The readiness document produced by the round-6 pipeline on today's data is identical to round 6's apart from its timestamp.

## 5. What was changed in the pipeline, and why

**The round-6 pipeline had a gap (V).** It never looked for the project's own labelled-data manifest. Its label gates could therefore not have passed even if cleared, labelled footage had arrived. Today's answer was right, but a later re-run could have blocked wrongly. That is now fixed.

| file | change |
|---|---|
| `src/stroke_doubles/training_readiness.py` | reads the project's manifest when one exists: each session's rights for the use its partition implies, events with a contact frame, a drawn hitter box and a stroke label, the screened examples, and the manifest's own partitions checked for leakage; reports the eight gates |
| `scripts/four_player_training_readiness.py` | reads the rights registry, the review log, the consent and rights declarations, the manifest and the owner's taxonomy; prints the gates; `--run-label NAME` saves to a new folder; an existing output is never overwritten |
| `tests/test_four_player_training_readiness.py` | two new tests (15 in all); the live checks now follow today's records instead of assuming "blocked" |

**Details that matter:**

- **Rights per use.** A training session needs a decision permitting `training`; a held-out session needs `evaluation`; a validation session needs both. The existing manifest check covers `evaluation` only.
- **Frame rate.** The manifest has no frame-rate field. The rate is taken from what a session's own events state (frame ÷ time) and only when they agree to within one frame. Otherwise the session's events are refused; 30 is never assumed.
- **Fail closed.** If the gates and the decision ever disagreed, the result would be `TRAINING_BLOCKED`.
- **Still no trainer.** With every gate passed, the script answers "prerequisites met, owner approval required" and trains nothing. No baseline trainer was written, because nothing on disk could exercise or validate one.

**One location is a proposal made in this round, not an existing convention (R).** The script looks for the owner's taxonomy at `config/doubles_stroke_taxonomy.json` (`id`, `labels`, `owner_approval_reference`, optional verified `mappings`). No such file exists and none was created. The owner may prefer another place.

**A behaviour change to note.** The round-6 report says to regenerate its outputs with `--write`. That command now refuses, because those files exist. Use `--run-label NAME` instead.

## 6. Tests

**Run:** `.venv313/Scripts/python.exe -X utf8 tests/test_four_player_training_readiness.py`

| new test | what it proves |
|---|---|
| 14 | on a synthetic record set with four cleared videos, all eight gates pass; then one fault at a time fails the right gate: an unreviewed video, a training session cleared for evaluation only, a wrong decision reference, no hitter boxes, no stroke labels, one video on two sides, an empty partition, a missing / unapproved / mismatched taxonomy, unset criteria, no manifest, the template as a manifest, disagreeing timestamps |
| 15 | the script's gates and decision agree; with every gate passed nothing is trained; an unreadable manifest is invalid, not absent; a labelled run never reuses a folder and no existing file is overwritten; the real records give an answer that follows from them |

**Focused results** (after the files were applied):

```
tests/test_four_player_training_readiness.py     15 passed, 0 failed   (also 15 passed under pytest)
tests/test_four_player_event_adapter.py          17 passed, 0 failed
tests/test_doubles_stroke_classification.py      35 passed, 0 failed
tests/test_bst_stroke_classifier.py              36 passed, 0 failed
tests/test_s2_doubles_dataset.py                 12 passed, 0 failed
tests/test_doubles_dataset_inspection.py         7 passed, 0 failed
scripts/four_player_training_readiness.py --check          exit 3 (TRAINING_BLOCKED)
scripts/four_player_training_readiness.py --write          exit 2 (refuses to overwrite)
```

**Mutation check** (a session-local script, not in the repository): 28 deliberate faults in the new code. Examples: a partition's use not required; uncleared sessions still supplying examples; a gate that always passes; an existing output overwritten; the baseline reported as run. **28 of 28 caught.** Two were missed on the first pass, and each led to a new assertion.

## 7. Full regression, gates and protected files

**No regression was running when this round started.** Exactly one full run was made, after the three files were applied, the focused suites passed and the re-run was saved.

**Run `fourplayer7_RUN_20261013T011330`:** `scripts/contact_stroke_tests.py run` (`.venv313`, Python 3.13.14), 01:13-02:36 IST.

| | result |
|---|---|
| verdict (`scripts/contact_regression_record_check.py`) | **`VALID_PASS`**; the known-invalid control record still fails (`INVALID_INCOMPLETE`) |
| modules | 65 / 65 executed (the same module list as round 6); 0 incomplete; 0 startup crashes |
| tests | 3,044 passed, 4 failed. The 4 are the pre-existing baseline failures: `bfmd_contact_recall` test_24, `rally_segmentation` test_48, `stroke_inference` online-checkpoint check, `stroke_model_training` test_11 |
| new failures | **0** (47 existing modules compared) |
| the two four-player suites inside the run | training readiness 15 passed, 0 failed; event adapter 17 passed, 0 failed |
| release gates (`scripts/contact_release_gates.py`) | `regression_tests` PASS; release state **`INTEGRATED_DISABLED`** (unchanged). Still FAIL: `acceptance_criteria_authorised`, `rights_cleared_independent_dataset`, `no_unresolved_critical_defects`, `human_approval_before_activation`. Still NOT_RUN: `independent_evaluation_passed`, `singles_and_doubles_documented` |
| rollout gate (`scripts/contact_rollout_gate.py`) | live state **`LEGACY_ALL_OFF`**, no violations |
| protected files | `dashboard_wiring_protection.py compare fourplayer6_after fourplayer7_after`: 59 compared, **0 changed**; live fingerprint identical; manifests OK; rollback materials preserved; git HEAD unchanged. The same comparison before any edit (`fourplayer6_after` against `fourplayer7_before`) also showed 0 changed |
| readiness baseline | before / after (`outputs/stroke_classification/baselines/{before,after}_four_player_round7_20261013.json`): the only differences are the capture time, the current regression record, tests passed (3,042 to 3,044) and the new rollback folder. No flag, config, fingerprint or governance field changed |
| Git | HEAD unchanged; 42 modified, 546 untracked and 217 ignored entries, the same counts as before the round. Nothing was committed or pushed |

**Record:** `outputs/contact_stroke/regression_history/fourplayer7_RUN_20261013T011330/`. It is now `CURRENT_RUN`, superseding `fourplayer6_RUN_20261012T224135`, which stays valid for the round-6 code.

**What the run covers.** The three replaced files were last written before the run started and were not touched during it. The saved re-run was written before it too. This report and the Git-status record were added after it finished; no test enumerates those folders.

## 8. Rollback and state before the change

**Rollback folder:** `outputs/stroke_classification/rollback/four_player_round7_20261013/`: three byte-exact backups with their hashes, and the list of files this round created. To roll back: restore the three backups and delete the listed files.

**Before any edit (V):** regression `fourplayer6_RUN_20261012T224135` was the current record (`VALID_PASS`, 65 / 65 modules, 3,042 passed, the same 4 pre-existing failures); the 59 protected files matched the round-6 capture; `INTEGRATED_DISABLED`; `LEGACY_ALL_OFF`; no regression or training process was running; Git HEAD `bb4363a`, 42 tracked files modified (none by this round), 546 untracked entries, 217 ignored entries.

## 9. What each gate needs in order to pass (R)

| gate | what must exist |
|---|---|
| 1 | first-party doubles footage; a consent declaration per session; a rights declaration per video; a `RIGHTS_CLEARED` decision per video, by a registered rights reviewer, permitting the use its partition implies; all cited from a manifest saved as `config/doubles_stroke_evaluation_manifest.json` |
| 2, 3, 4 | on that footage, per event: a contact frame, the hitter as a drawn box, and a stroke label, from two blind passes and an adjudication |
| 5 | a manifest that validates, with at least one event that survives screening |
| 6 | sessions from at least 3 independent groups, with four-player examples in each of train, validation and test, and no video or group on two sides |
| 7 | an owner-approved four-player stroke taxonomy that the manifest's labels are made in |
| 8 | the owner's 24 threshold values and an approval reference |

**The single most important next action:** the project owner decides on, and records, a source of first-party consented doubles footage. Every data gate depends on it.
