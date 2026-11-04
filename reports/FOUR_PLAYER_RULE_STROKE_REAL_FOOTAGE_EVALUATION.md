# Four-player doubles: real-footage evaluation of the rule-based stroke classifier (2026-11-02)

**Status: `EVALUATION_BLOCKED`.** Seven required gates are missing. No video, stored analysis,
annotation or prediction was opened, decoded or processed, and no metric was measured. The
evaluation path is now built and tested, so that once the records exist the first evaluation
can run as frozen.

- **Not changed:** every production flag (all off), the release state (`INTEGRATED_DISABLED`),
  the rules and their thresholds, the TCN, and the taxonomy (proposed, not approved).
- **The rule-based classifier is not validated** and is not production-ready.

Readiness record: `outputs/stroke_classification/four_player/footage_evaluation/readiness_20261103/evaluation_status.json`
(from the final code; `readiness_20261102/` was written before the fix in section 11 and is kept as history).
Current regression record: `footeval22_RUN_20261103T031033` (VALID_PASS).
Rollback: `outputs/stroke_classification/rollback/four_player_footage_evaluation_20261102/`.
Builds on `reports/FOUR_PLAYER_RULE_STROKE_CLASSIFIER.md`.

---

## 1. Authorization and readiness gates

From the project's records alone (`python -X utf8 scripts/doubles_footage_evaluation.py`, exit 3):

| # | Gate | State | Evidence today | What opens it | Who |
|---|---|---|---|---|---|
| 1 | Footage rights and consent for `evaluation` | **MISSING** | 0 videos cleared (`NO_VIDEO_IS_CLEARED_FOR_THIS_USE`); 0 rights declarations; 0 consent declarations; no rights review ledger; nobody holds `DATASET_RIGHTS_REVIEW`; no per-video owner list | per video: a rights declaration for its exact bytes, all four players' consent, a `RIGHTS_CLEARED` decision naming `evaluation` by a registered rights reviewer, and the owner's per-video facts | owner; a rights reviewer |
| 2 | Annotators and adjudicator registered | **MISSING** | 0 holders of `STROKE_ANNOTATE_PASS_1`, `STROKE_ANNOTATE_PASS_2` and `STROKE_ADJUDICATE`. The registry has one `BADMINTON_DOMAIN_REVIEWER` and the permission ledger is absent. | two annotators and a different adjudicator, granted in `config/stroke_permission_ledger.jsonl` by an approving authority | owner |
| 3 | Annotation contract and labelling policy | **MISSING** | contract `PROPOSED_NOT_APPROVED`; 0 approvals; the doubles labelling policy is undecided (annotation app owner decision B2) | an approved doubles contract, and a decision on whether one pass plus review or two blind passes plus adjudication makes a label independent | owner |
| 4 | Stroke taxonomy approved | **MISSING** | `config/doubles_stroke_taxonomy.json` absent; the rules name the proposed classes | the owner's approved taxonomy (labels in order, approval reference, id and version) | owner |
| 5 | Independent hitter and stroke labels | **MISSING** | no export named (no freeze record); 0 adjudicated records. The annotation app's export folder holds no export at all, only its `.gitignore` | labels on the cleared videos made without AI suggestions, reviewed by a second person, exported, and that export named in the freeze record | annotators, adjudicator |
| 6 | Evaluation manifest and split | **MISSING** | `config/doubles_stroke_evaluation_manifest.json` absent (only the template exists) | the held-out sessions: video sha256, match group, partition, rights references, three different people, the adjudicated label file's sha256 | owner |
| 7 | Protocol frozen and approved | **MISSING** | `config/doubles_stroke_footage_evaluation_freeze.json` absent | the freeze record (section 4), written before scoring, with the owner's approval of the protocol and split | owner; operator |
| 8 | Acceptance criteria (does not block measuring) | MISSING | `PROPOSED_NOT_APPROVED`, every threshold null | owner-set values before results are seen. Needed before any result is called a pass or a fail | owner |

No record was created to make any gate pass.

**What can run without footage, and has:**
- this readiness check, and `--export <folder>`, which checks gate 5 against an export before a freeze names one (refused with `--run`);
- `--freeze-preview`, which prints the hashes a freeze would pin and writes nothing;
- the evaluation code's tests, on in-memory rows;
- a plumbing check that the rule layer's own records reach the evaluation intact (generated rally; not an accuracy).

**What cannot run:** annotation, producing predictions on a real video, and scoring.

## 2. Dataset identifiers

| Item | Identifier |
|---|---|
| Video manifest | none (`config/doubles_stroke_evaluation_manifest.json` absent) |
| Annotation export | none (no freeze record names one; the app's export folder holds none) |
| Adjudicated label file sha256 | none |
| Held-out sessions | 0 |

## 3. Classifier and configuration

| Item | Value |
|---|---|
| Candidate | `RULE_BASED`, `is_trained_model: false`, state `AVAILABLE_NOT_VALIDATED` |
| Classifier version | `doubles_stroke_rules/1+doubles_stroke_rule_features/1+settings:553d58e03c79` |
| Rule settings | `DEFAULTS` (`config/doubles_stroke_rules.json` absent): the declared thresholds of `reports/FOUR_PLAYER_RULE_STROKE_CLASSIFIER.md` section 5, unchanged |
| Taxonomy | `PROPOSED_NOT_APPROVED` (smash, clear, drop, drive, net_shot, lift, serve) |
| Code a freeze would pin | 12 files, hashed by `--freeze-preview`: the rules, their features, the TCN feature and inference modules, attribution, landing, the layer switch, the frozen production layers, and every scoring file |

## 4. Evaluation protocol and split (fixed before any data exists)

`src/doubles_stroke/footage_evaluation.py` (`doubles_stroke_footage_evaluation/1`) runs in this
order. Each step reads only after every step before it passed:

1. **Readiness**, from the records. Any blocking gate missing gives `EVALUATION_BLOCKED`, and nothing else is read.
2. **The freeze.** The owner-approved freeze record pins:
   - the classifier version and rule-settings fingerprint;
   - the taxonomy file's hash and labels;
   - the 12 code files, the manifest hash, the export, and each held-out video's stored result (by sha256);
   - the pairing tolerance;
   - the owner's approval reference.

   Everything is recomputed against the files. Any difference gives `EVALUATION_INVALID`. In a
   first evaluation the thresholds must be the declared defaults (`THRESHOLDS_ARE_NOT_THE_DECLARED_DEFAULTS`).
3. **The videos.** Every held-out video is asked about again, from the records. One refusal gives `EVALUATION_BLOCKED` before any label or result is read.
4. **The labels**: the export the freeze names, read as files the way `src/doubles_stroke/dataset.py` reads it. The annotation app's isolation test forbids any code outside the app from importing or naming it. Checked here:
   - the export schema;
   - the sha256 of `records.jsonl`, `records.csv` and `adjudicated.jsonl` against the export's manifest;
   - that `adjudicated.jsonl` holds exactly the VERIFIED records.

   The export must be the frozen one, and its adjudicated file must match the evaluation manifest. The app's own per-record validation is run in the app before the freeze (limitation 7).
5. **The predictions**: each video's stored result of the gated analysis route. It must be:
   - pinned by sha256;
   - stamped `CLEARED` for `evaluation`, for this video;
   - from the frozen classifier version, on the approved taxonomy.

**Split.** Only `HELDOUT` sessions are scored; a development session is never read. A match
group, video or declared player in two partitions is a leak and invalidates the run. No
threshold is tuned on the held-out set. Any later tuning needs a separate development set and a
new untouched evaluation set, with every change recorded.

**Eligible event.** It is decided from the label alone, before any prediction is read. The
record must be:
- adjudicated (verified, review approved, reviewer not the annotator);
- not synthetic;
- not labelled with AI suggestions visible;
- not from a reference dataset;
- not a near duplicate, and not in a manifest exclusion;
- labelled under the approved taxonomy version;
- a hitter slot with the tracker id seen at the contact;
- a stroke that is labelled, or judged by a person to be outside the taxonomy.

Every other record is excluded with its reasons, counted, and listed. The classifier's output on
excluded events is shown as context only.

**Pairing.** True and detected contacts of the same video are paired one-to-one, nearest frame
first, within the frozen tolerance. A missed contact stays in the denominator as an abstention
(`CONTACT_NOT_DETECTED`). An extra detection is reported separately.

**The classifier never sees a label.** The rules read only the pipeline's result. A test checks
that no classifier module names the evaluation, the annotation app or the scorer. The classifier
is offline: it reads up to 15 frames after the contact and the next contact (at most 3 s later),
which are pipeline outputs, never labels.

## 5. Metrics (definitions fixed now; no value exists)

N = eligible events whose label is in the taxonomy. Every abstention and every missed contact stays in N.

| Figure | Definition | Value |
|---|---|---|
| eligible events | in and outside the taxonomy | NOT MEASURED |
| named / abstained | a class named (any hitter) / no class named | NOT MEASURED |
| **accuracy** | right stroke on the right hitter ÷ N | NOT MEASURED |
| **coverage-adjusted accuracy** | right ÷ named, so accuracy = coverage × this | NOT MEASURED |
| stroke accuracy given the right hitter | right ÷ (right + wrong on the right hitter) | NOT MEASURED |
| **wrong-hitter rate** | wrong hitter ÷ attributed, over all eligible events: reported apart from stroke errors | NOT MEASURED |
| per class P / R / F1 | strict: a class named on a wrong or missing hitter, or on a stroke outside the taxonomy, is a false positive | NOT MEASURED |
| confusion matrix | true class × (classes, ABSTAINED, NOT_ON_THE_RIGHT_HITTER), with an OUTSIDE_TAXONOMY row; plus the given-right-hitter matrix | NOT MEASURED |
| intervals | 95 % percentile bootstrap resampling whole matches; none with fewer than two matches | NOT MEASURED |
| rule coverage by class; abstention reasons; by player (match:slot), match, camera, condition and label origin; out-of-taxonomy events; examples with rule id and evidence | | NOT MEASURED |

A rule score is evidence strength, never a calibrated probability.

## 6. Coverage and abstention

Not measured. The report's coverage section will give:
- coverage and abstention rate over N;
- every abstention reason with its count, including `CONTACT_NOT_DETECTED` and `HITTER_UNKNOWN`;
- per true class, which rules fired and why the rest abstained.

## 7. Error analysis (method fixed; no data)

Every event not credited gets:
- **a cause**: the first stage that failed;
- **a kind**:

| Kind | Causes |
|---|---|
| MISSING_UPSTREAM_EVIDENCE | contact not detected, hitter not attributed, court geometry, identity, tracking, pose, shuttle, missing signals |
| UPSTREAM_ERROR | wrong hitter attributed |
| RULE_LIMITATION_OR_TAXONOMY_AMBIGUITY | rule conflict, no rule matched |
| RULE_LIMITATION | evidence below the minimum |
| NEEDS_EVENT_REVIEW | a wrong stroke on the right hitter: a rule limit, a wrong measurement and a wrong label look alike in the records, so a person must review the evidence |
| TAXONOMY_SCOPE | a class named on a stroke outside the taxonomy |
| IMPLEMENTATION_OR_CONFIGURATION | the rule layer failed, or no taxonomy was available |

Each event also lists every contributing factor (for example `SHUTTLE_OR_POSE_AT_CONTACT` when
the contact height was missing), and the missing signals are counted by reason.

## 8. The evaluation script, inspected

`scripts/doubles_evaluation.py` **could not safely run this evaluation as it was.** Probed with
in-memory rows, it:

1. scored the annotation's slots (A–D) against the pipeline's track numbers. Every hitter read wrong, yet its `stroke.accuracy_overall` read 1.0;
2. joined events only by id, but the annotation's and the detector's ids are never shared. Every event read `NO_PREDICTION`; nothing paired contacts by frame;
3. counted a truth hitter the annotator marked UNKNOWN as a wrong attribution;
4. double-counted a repeated truth row, and silently kept the last of two predictions for one event;
5. crashed with `KeyError` on a missing label field;
6. took the class list from the command line. Leaving `serve` out silently moved serve events out of the denominator;
7. credited, in `stroke.accuracy_overall`, a label read from the wrong player (by its own definition: "whoever it was read from");
8. left out-of-taxonomy events from the abstention reasons;
9. merged slot A of different matches into one "player".

**Fixed in that script** (results for valid rows unchanged; its 42 + 22 dependent tests still pass):
- it refuses 1, 2, 4 and 5 with a named `ValueError`;
- for 3, an unannotated truth hitter is never counted wrong, and is counted apart;
- for 9, a `player_key` (match:slot) groups players;
- for 6, its command line now requires the approved taxonomy, with the classes in its order.

**Handled in the new evaluation module:**
- 2: pairing by frame;
- 7: strict crediting;
- 8: abstention reasons over every eligible event;
- the slot-to-track problem: the truth's hitter is the tracker id at the contact, compared on the same stored result.

The generic scorer keeps its documented `stroke` view for its other callers.

## 9. Candidate comparison

| Candidate | State | Why |
|---|---|---|
| RULE_BASED | not evaluated | gates 1–7 |
| TCN | **NOT_EVALUABLE** | no trained, authorised checkpoint (`NOT_TRAINED`); the taxonomy is not approved; four-player training is `TRAINING_BLOCKED` |

`compare()` scores candidates only on identical eligible events and truth, and refuses otherwise.
The freeze must name each compared candidate's version. No generated-rally result is used in
place of real footage.

## 10. Limitations and confidence of conclusions

There are no results, so there is no conclusion about accuracy. The rule-based classifier's
real-footage accuracy is **unknown**. Known limits of the evaluation design:

1. **The tracker ids must come from the same stored analysis.** The truth hitter is the tracker id the annotator saw. The annotation export does not record which stored analysis that was, so the operator must confirm the predictions were made on that same analysis. The freeze pins the result, not that link.
2. **Contact frames proposed by the detector bias contact recall upward.** Results are grouped by label origin so this is visible; stroke figures given the contact are unaffected.
3. **Few matches give wide intervals.** With fewer than two matches no interval is given at all.
4. **The known pipeline limits apply** (`reports/FOUR_PLAYER_RULE_STROKE_CLASSIFIER.md` section 10):
   - serves rarely attributed;
   - front-court exchanges often unattributed;
   - contact recall about 0.56;
   - shuttle often unseen at the contact.

   Expect high abstention. The evaluation keeps every such event in N, so this will show as low coverage, not hide.
5. **Out-of-taxonomy events are found only if annotators mark them** (`NOT_A_CANDIDATE_LABEL`, `POSSIBLE_PUSH_RUSH`).
6. **Player leakage across matches** can be checked only if the manifest records persistent pseudonymous player ids. It matters once a development set exists.
7. **The export's per-record validation is the app's.** This module re-checks the schema, the file hashes and the adjudicated partition, plus every field it uses for eligibility. It does not run the app's record-schema validation or its CSV-equals-JSONL check, because nothing outside the app may import it. The operator runs the app's own export check, in the app, before the freeze.

## 11. Tests, mutation and regression

`tests/test_doubles_footage_evaluation.py`: 22 tests, all on in-memory rows or temporary folders (fixtures, never project records):

| Brief's test | Test |
|---|---|
| no footage when the rights or eligibility gate fails | 03 (blocked readiness reads nothing; a refused video stops before any export or result; the command line exits 3 and saves a status record only), 20 (no decode, hash or file-identity call in the evaluation code) |
| abstention handling | 07 (abstentions and missed contacts stay in N), 13 |
| unknown hitter | 09 (an unattributed prediction abstains; an unknown truth is excluded, never counted wrong) |
| wrong hitter | 08 (the right label on the wrong hitter is never credited) |
| missing labels | 05, 10 |
| denominator calculation | 07 (accuracy = coverage × coverage-adjusted, exact values), 11, 12 |
| also | 01–02 gates, 04 freeze and split, 06 pairing, 14 examples, 15 result provenance, 16 comparison, 17 the generic scorer's refusals, 18 a full run and each later refusal, 19 the rule layer's own records, 21 runner, 22 the export read as files (each check refuses on its own; a run with no injected loader; an operator-named export only for readiness) |

**Found and fixed after the first full regression.** The first regression of this round
(`footeval22_RUN_20261103T002105`) passed: 85 modules, 3,496 passed, the same 4 failures.
The annotation app's own suite, which runs outside that runner, then showed a new problem. Its
test 15 already failed for one known reason (`court_side_validation.py:774`, since 2026-10-22).
It now also flagged:
- 5 lines of `src/doubles_stroke/footage_evaluation.py`;
- 2 lines of the new test module.

The cause: the evaluation module imported the app's export loader and named the app's export
folder. That app's isolation rule says nothing outside it may import or name it.

**Fixed without touching that test.** The export is now read as files, as
`src/doubles_stroke/dataset.py` already does. Its folder is named by the freeze record, or by
`--export` for the readiness check. Test 15's only finding is again `court_side_validation.py:774`.

That first run stays in the history as superseded. Mutation and the full regression were run
again on the final files (below).

Mutation: **347 / 347 mutants killed (0 could not be applied),** on the final files. There were 0 restricted-video attempts, and
the tree was unchanged afterwards.
- **New this round (99):** one per safeguard of the evaluation: every gate, the freeze checks, the
  split, the result provenance, each eligibility rule, pairing, every outcome, every
  denominator, strict false positives, the intervals, the run's order, the status record, the
  command line's exit codes, the generic scorer's refusals, and (11, added with the fix above)
  each check of the export read as files and which export is read.
- **Retargeted (1):** the existing mutant `no grouping by player`, because the line it targeted
  changed.

Each new mutant runs every module the harness lists (now 11). Before each full run, the new
mutants were pre-checked against the three doubles suites only, and all were caught. The first
pre-check (86 mutants) exposed five gaps in the tests, and each gap got its own test case:
- an annotator in both passes, with a different adjudicator;
- a synthetic export labelled as human annotation, and the reverse;
- a manifest whose only fault is being a template;
- the stroke outcome of an out-of-taxonomy event;
- a development session that must never be read.

The second pre-check covered the 14 export mutants (11 new, 2 retargeted, 1 unchanged).

The first full mutation run, before the fix, caught 336 of 336.

**Full regression: `footeval22_RUN_20261103T031033`, `VALID_PASS`.** It is now the current record.

| | previous (`rules22_RUN_20261102T205924`) | this round |
|---|---|---|
| modules | 84 | 85 (`tests/test_doubles_footage_evaluation.py` added) |
| passed | 3,475 | **3,497** |
| failed | 4 | **4, the same four** |
| new failures | | **0** |
| guard (deny mode) | | **0 restricted attempts**, 129 guarded processes |

**Known failures, unchanged, not caused by this round:**
- `src/tests/test_bfmd_contact_recall.py` 24 (`the_project_corpus_remains_isolated`)
- `src/tests/test_rally_segmentation.py` 48
- `test_stroke_inference` (online checkpoint)
- `test_stroke_model_training` 11

**No existing test module was changed.** Only the mutation harness changed (above).

**Suites outside the regression runner,** on the final files:

| Suite | Result | Note |
|---|---|---|
| `four_player_annotation/tests/test_four_player_annotation.py` | 51 / 1 | Test 15: only `court_side_validation.py:774 FILE_PATH`, known and failing since 2026-10-22. The two findings this round's first version added are gone (section 11). |
| `four_player_annotation/tests/test_hitter_ground_truth.py` | 20 / 0 | |
| `src/tests/test_coach_dashboard.py` | 75 / 1 | Test 16 (player detail charts): known, same result in the previous round |
| `src/tests/test_streamlit_dashboard.py` | 110 / 0 | |
| `tests/test_footage_rights_gate.py` | 93 / 0 | |
| `tests/test_court_side_validation.py`, `tests/test_court_side_attribution.py` | 10 / 0, 10 / 0 | |
| `src/tests/test_annotation_app_reliability.py` | 9 / 0 | |
| `courtside_viz/tests/test_courtside_viz.py` | 21 / 0 | |

Every result is the same as in the previous round.

| Check, on the final files | Result |
|---|---|
| Protected files (`dashboard_wiring_protection` compare `fp_before` to `fe_after2`) | **59 compared, 0 changed**; live fingerprint identical; manifest verification OK; rollback materials preserved; git HEAD unchanged |
| Court-side freeze (`verify_freeze`) | no difference |
| Rollout state | `LEGACY_ALL_OFF`, 10 flags, 0 on, 0 violations |
| Release state | `INTEGRATED_DISABLED`; its regression gate reads PASS from this round's record; the acceptance, rights-cleared dataset and critical-defect gates still FAIL |
| Four-player training readiness | `TRAINING_BLOCKED`, exit 3, `training_started: false` |
| Evaluation readiness (`scripts/doubles_footage_evaluation.py`) | `EVALUATION_BLOCKED`, exit 3; identical to the `readiness_20261103` status record apart from its time |
| Switch, approval and owner files | absent: `config/contact_trajectory_layers.json`, `config/doubles_stroke_rules.json`, `config/coach_video_candidates.json`, `config/doubles_stroke_model.json`, `config/doubles_stroke_taxonomy.json`, `config/doubles_stroke_footage_evaluation_freeze.json`, `config/doubles_stroke_evaluation_manifest.json` |
| Stroke readiness baseline (`after_four_player_footage_evaluation_20261103` vs `after_four_player_footage_evaluation_20261102`) | only the expected changes: the capture time, the current record and +1 passed test |
| Whole-tree listing | identical before the mutation run and after the regression, the checks and the outside suites (14,050 entries); this report is the only entry added afterwards |
| Footage | no real or restricted video opened, decoded, hashed or processed |
| Training | none; the rules need none |


## 12. Files

**Nothing is committed and nothing is staged.** HEAD is still `530a38d`.

**Created (4):**
- `src/doubles_stroke/footage_evaluation.py`: the gates, freeze, eligibility, the export read as files, pairing, outcomes, metrics, intervals, error analysis and the run.
- `scripts/doubles_footage_evaluation.py`: the command line (readiness, `--export`, `--write-status`, `--freeze-preview`, `--run`).
- `tests/test_doubles_footage_evaluation.py` (22 tests).
- this report.

None of them imports or names the annotation app.

**Modified (4):**
- `scripts/doubles_evaluation.py` (untracked since an earlier round): the refusals, the unannotated-hitter fix, `player_key`, and the approved-taxonomy check (section 8).
- `scripts/contact_stroke_tests.py` (tracked; it already had uncommitted changes): the new test module (85 modules).
- `tests/trajectory_layers_mutation.py` (untracked):
  - 99 mutants added;
  - one existing mutant (`no grouping by player`) retargeted to the changed line, with the same intent;
  - the new test module added to every mutant's run.
- `src/doubles_stroke/__init__.py` (untracked): docstring only.

**Backed up and left unchanged (3):** `tests/test_doubles_stroke_rules.py`,
`tests/test_doubles_stroke_model.py`, `src/eval/trajectory_scoring.py`.

**Not changed:**
- the rules, their features and thresholds;
- the TCN modules;
- the annotation app and its tests (test 15's isolation rule was met, not changed);
- every protected, fingerprinted and frozen file, every manifest and earlier baseline;
- every rights, consent, reviewer, permission, contract, taxonomy, acceptance, approval and freeze record;
- every production and dashboard flag.

No `config/` file was created.

**Records written under `outputs/` (git-ignored):**
- two readiness status records under `stroke_classification/four_player/footage_evaluation/`:
  - `readiness_20261102/` (before the fix, kept as history);
  - `readiness_20261103/` (the final code);
- two regression run folders (the first, now superseded, and the current one);
- two readiness baselines in `stroke_classification/baselines/`:
  - `after_four_player_footage_evaluation_20261102.json` (after the first run);
  - `after_four_player_footage_evaluation_20261103.json` (after the final run);
- this round's rollback folder;
- the protection captures `fe_after` and `fe_after2`.

## 13. Production flags now

| Flag or state | Value |
|---|---|
| `config/contact_production_flags.json` | court_policy `production_first_valid`; shuttle_trajectory, temporal_contact, doubles_attribution, contact_diagnostics `false` (unchanged) |
| `config/contact_trajectory_layers.json` | absent: side_first_attribution, landing_estimate, hitter_stroke_rules off |
| `config/doubles_stroke_rules.json` | absent: the declared defaults |
| TCN | not enabled; `NOT_TRAINED` |
| Rollout / release / training | `LEGACY_ALL_OFF` (10 features, 0 on) / `INTEGRATED_DISABLED` / `TRAINING_BLOCKED` |

## 14. Next steps, in order

1. **Owner records** (gates 1–4, 6): rights and consent per video; permissions for two annotators, an adjudicator and a rights reviewer; the doubles contract and labelling policy; the A–D slot convention; the approved taxonomy (with id and version); the evaluation manifest.
2. **Annotation**: label the cleared videos in the four-player annotation app with AI suggestions off, review, export.
3. **One engineering step**: a command that runs the gated analysis route on a cleared video with the attribution and rule layers on **in memory** (not by switching the dashboard flag), and saves the result for the freeze. It decodes footage, so it was not built or run in this round; it can only be checked on a video the records clear. The annotation export should also record which stored analysis its tracker ids come from (limitation 1).
4. **Freeze**:
   - run the annotation app's own export check on the export, in the app;
   - `--freeze-preview`;
   - the owner adds the export folder, the pairing tolerance and the approval;
   - the record is written before scoring.
5. **Run**: `python -X utf8 scripts/doubles_footage_evaluation.py --run --label <name>`. Then review every `NEEDS_EVENT_REVIEW` event by hand.
6. **Acceptance values, then a separate production decision.** Neither is implied by a result.

## 15. Rollback

See `outputs/stroke_classification/rollback/four_player_footage_evaluation_20261102/ROLLBACK.md`.

**Final status: `EVALUATION_BLOCKED`.** Nothing here makes the rule-based classifier production-ready.
