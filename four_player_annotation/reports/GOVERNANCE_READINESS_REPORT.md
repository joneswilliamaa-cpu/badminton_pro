# Governance readiness and the annotation-app test 15 — investigation report

Date: 2026-10-25. Scope:
- why evaluation data cannot be registered today;
- the one failing test of the four-player annotation app.

## Summary

| question | answer |
|---|---|
| Why does the four-player gate return `NO_PARTITION_ASSIGNED` for evaluation? | Its candidate never carries a partition. `RightsGate.candidate` copies five owner-list fields, and partition is not one of them. No project record assigns one either. Reproduced on a synthetic world. |
| Is that a bug to patch? | **No.** Copying the field from the plain, unsigned owner list would let anyone declare footage held-out. What is missing is an authoritative, auditable registration record. Section 3 proposes one; nothing was built. |
| Could evaluation data be registered today if that existed? | **No.** No rights decision, consent, permission grant, contract approval or qualified reviewer exists for any real video (section 2.3). |
| Why does app test 15 fail? | Its last check finds seven references to the app in five files written by later rounds (since 2026-10-22). It is a correct detection of cross-component coupling, not leakage, a rights bypass or test-discovery interference. |
| Disposition of test 15 | **Still failing, intentionally.** Making it pass needs an owner decision: an exception list, or a re-freeze of the evaluator. Done now, without weakening anything: the check runs last, so the three checks it was hiding are enforced again; it names each reference's kind; and its model-import check now tests the code under test. |
| Evaluation | **NOT run.** Every metric is **NOT_EVALUATED**. Release states remain blocked. |

## 1. Root cause of `NO_PARTITION_ASSIGNED`

### 1.1 The code path

1. `four_player_annotation/rights.py:145` — `RightsGate.check(sha, path, uses)` builds the candidate (`candidate()`, line 125) and passes it to the project gate (line 155).
2. `rights.py:132` — `candidate()` copies **only** `session_id`, `reviewers`, `near_duplicate_check`, `annotation_contract_version` and `group` from the owner's candidate list. The module's docstring lists these as "the facts no record can know". The gate was written for storage and annotation (plus training eligibility); evaluation came later, with the hitter page.
3. `src/stroke_temporal/data_readiness.py:424-430`, check 13: when the intended uses include `training` or `evaluation` and the candidate's `partition` is not TRAIN, DEV or HELDOUT, the result is **BLOCKED `NO_PARTITION_ASSIGNED`**.

### 1.2 Reproduction

Script: `outputs/stroke_classification/rollback/governance_readiness_20261025/repro_no_partition.py`. It runs on a synthetic world in a temporary folder: no real video, nothing written in the project.

| step | result |
|---|---|
| every other record present, uses storage + annotation + evaluation | BLOCKED, reasons `['NO_PARTITION_ASSIGNED']` only; the candidate has no `partition` key |
| owner list edited to say `"partition": "HELDOUT"` | still BLOCKED `NO_PARTITION_ASSIGNED`; the field is dropped |
| the same candidate plus `partition: HELDOUT`, given straight to `data_readiness.validate_candidate` | partition check PASS, prior-use check PASS |
| annotation-only use | partition check NOT_APPLICABLE; verdict PASS |

The behaviour is now pinned by the hitter suite (test 11): an owner-list partition is dropped. Any future change to it will therefore have to be a deliberate one.

### 1.3 The frozen evaluator never asks this gate

The court-side evaluator (`src/stroke_doubles/court_side_validation.py`, frozen) and its CLI (`scripts/court_side_validation.py`) check evaluation data on their own:

| requirement | where | what it actually checks |
|---|---|---|
| held-out partition | `court_side_validation.py:349` (`gt_problems`) | that the ground-truth **document** says `partition: HELDOUT`. The value is self-declared; nothing verifies it. |
| rights for evaluation | `scripts/court_side_validation.py:57` (`rights_check_from_log`) | the rights-review ledger's current decision is RIGHTS_CLEARED, permits `evaluation`, and is cited by the session |
| no prior use | `court_side_validation.py:410` (`usage_problems`) | the data-usage registry (`outputs/contact_stroke/data_usage_registry.jsonl`) |
| people (status only) | `court_side_validation.py:762` | ACTIVE registry reviewers whose inline `scope` lists `contact_annotation` (2 needed) and `contact_adjudication` (1) |
| tool exists (status only) | `court_side_validation.py:774` | the text `PERSON_BOX` in the app's `schema.py` |

Four problems follow. Each would need a frozen-file change, which means a **re-freeze decision** for the owner:

- **R1.** A self-declared partition is accepted. A registration log should be the authority for HELDOUT.
- **R2.** The people check reads inline registry scopes. The governance module states that a hand-typed scope "grants nothing" and honours only the hash-chained permission ledger. Also, `eligibility()` accepts any three distinct strings as annotators.
- **R3.** The tool check is stale. The blind hitter-box tool exists (`hitter_truth.py`), but the check looks in `schema.py`, so `status` still lists `NO_TOOL_RECORDS_A_BLIND_HITTER_BOX_FOR_DOUBLES`. Deleting the app would silently remove that blocker.
- **R4.** There are two prior-use registries. The project gate reads the content-hash index's `usages`; the evaluator reads the data-usage registry. Registration must check both.

## 2. Evidence required for evaluation data, and what is missing

### 2.1 What each component requires for one video and session

| evidence | four-player gate (`data_readiness`, uses incl. evaluation) | frozen evaluator |
|---|---|---|
| exact-byte fingerprint | sha256 of the file (re-read before decoding) | `video_sha256` per session |
| rights declaration | 1 valid declaration for these bytes, incl. `commercial_training_permitted` (the current rule maps evaluation like training) | `declaration_sha256` cited |
| rights decision | RIGHTS_CLEARED, permitting storage + annotation + evaluation, by a `DATASET_RIGHTS_REVIEW` holder | the same, current, cited by entry hash |
| participant consent | complete declaration for the session, `temporal_annotation` + `commercial_ml_training`, none withdrawn | `consent_ref` present |
| reviewers | 2 annotators (`STROKE_ANNOTATE_PASS_1`/`_2`) + 1 adjudicator (`STROKE_ADJUDICATE`), from the ledger, all distinct, none the rights reviewer | 3 distinct ids; status wants registry scopes |
| annotation contract | approved via `STROKE_CONTRACT_APPROVE` (the borrowed singles contract) | — |
| match grouping | `group` | `match_group` |
| near-duplicate check | recorded, `NONE_FOUND` | — |
| prior use | content-hash index: none consumed; HELDOUT with any prior use FAILs | data-usage registry: none |
| partition | TRAIN, DEV or HELDOUT (no source exists) | HELDOUT in the document |
| criteria | — | acceptance criteria APPROVED, owner values set, re-frozen before the read |
| perception records | — | frozen path + sha256 per session |

### 2.2 Which component checks what

- **Rights, consent, people, contract, duplicates, prior use (hash index), partition:** `data_readiness.validate_candidate`, called by the four-player gate.
- **Separation of rights reviewer from annotators:** the four-player gate's added check.
- **Rights for evaluation, document format, partition as declared, prior use (data-usage registry), freeze, single final read:** the frozen evaluator and its CLI.
- **Held-out registration:** nothing today.

### 2.3 The project's records today (counted read-only; no ids or names printed)

| record | state |
|---|---|
| rights declarations (`config/footage_rights_declaration.json`) | 0 |
| consent declarations (`config/first_party_recording_consent.json`) | 0 |
| rights-review ledger (`config/footage_rights_review_ledger.jsonl`) | absent: 0 decisions, 0 permitting evaluation |
| reviewer registry | 1 ACTIVE reviewer; 0 with `contact_annotation` / `contact_adjudication` |
| permission ledger (`config/stroke_permission_ledger.jsonl`) | absent: 0 holders of PASS_1, PASS_2 or ADJUDICATE |
| contract approvals | absent |
| held-out freeze approvals | absent |
| four-player owner candidate list | absent |
| content-hash index | 53 videos, all 53 with prior project use (research-only sources) |
| data-usage registry | 6 entries, chain intact |

### 2.4 Decisions and evidence only authorized people can supply

1. **Footage.** First-party match footage of four consenting players. Every video the project holds is research-only or already used.
2. **Rights.** A rights declaration for the exact bytes, and a RIGHTS_CLEARED decision naming storage, annotation and evaluation, by a `DATASET_RIGHTS_REVIEW` holder (granted only by PROJECT_OWNER).
3. **Consent.** A complete session consent covering annotation and evaluation.
   - **Policy question:** the current rule treats evaluation like training (it requires `commercial_ml_training` consent and `commercial_training_permitted`). Whether evaluation-only consent should be separate is the owner's call, and changing it would change the project gate.
4. **People.** At least three distinct registered reviewers (two annotators, one adjudicator) with ledger grants by PROJECT_OWNER. If the evaluator is not re-frozen, the matching registry scopes too (R2).
5. **Contract.** Approval of the annotation contract, or a doubles contract.
6. **Owner candidate list** for the four-player app: session, reviewers, near-duplicate check.
7. **Held-out registration** (section 3) and the authority to make it.
8. **Acceptance criteria.** Owner values for C1–C5 and D1–D4, criteria APPROVED, then a re-freeze before any final read.
9. **Re-freeze decisions** R1–R4.
10. **Authentication.** Today identities are typed ids authorized by the ledger.

## 3. Proposal: held-out evaluation registration (not built)

An owner-run, auditable step that turns "this match is held out for this frozen protocol" into a record. It holds **no rights, consent or permission of its own**: it only *checks* that those records exist, then binds them.

**Record.** `config/heldout_evaluation_registrations.jsonl`: append-only, hash-chained, anchored outside the working copy like the other governance logs. Each entry has `schema: heldout_evaluation_registration/1` and an `action` of REGISTER or WITHDRAW, and holds:

| field | content |
|---|---|
| `video_sha256`, `bytes` | fresh fingerprint of the exact file, computed by the tool |
| `match_group`, `session_id` | the whole match is registered together; every video of the group must be registered |
| `purpose`, `protocol_sha256` | `court_side_attribution_validation`, bound to the frozen protocol's hash |
| `rights_decision_ref`, `declaration_sha256` | the current RIGHTS_CLEARED decision permitting storage, annotation and evaluation |
| `consent_declaration_sha256` | the session's complete, unwithdrawn consent |
| `reviewers` | pass 1, pass 2 and adjudicator ids, each with its effective ledger grant entry hash |
| `holdout_evidence` | the match group absent from the 21 development rallies' videos, the 270 anchors' videos, the experiment, and any training split; near-duplicate check method and result |
| `prior_use` | data-usage registry: empty for these bytes, chain verified; content-hash index: no usages |
| `registered_by`, `authorisation_reference`, `registered_at` | the registrant and where the authority is written down |

**Who may register.** A holder of an owner-granted approval permission: the existing `STROKE_REQUIREMENTS_APPROVE`, or a new `EVALUATION_HOLDOUT_REGISTER` (owner decision). The registrant must not be the rights reviewer or any of the session's annotators or adjudicator.

**What the tool refuses.** Any missing or failing check above, and any label already recorded for these bytes before the registration (the same rule as `heldout_freeze.labels_before_freeze`). It never creates or edits a rights, consent, permission or reviewer record.

**Consumers. Each is a deliberate, versioned change with its own tests, made only after owner approval:**
1. **The four-player gate (not frozen).** Its candidate gets `partition: HELDOUT` only from a valid, unwithdrawn REGISTER entry for these bytes, never from the owner list. That changes the gate's result only for registered videos, by design.
2. **The hitter page (not frozen).** The document's `partition` comes from the registration instead of `UNREGISTERED`, and readiness checks it.
3. **The frozen evaluator.** Verifying the document's partition against the registration (R1), and the R2–R4 corrections, require a **re-freeze**: an owner decision, made before any final read.

**Withdrawal.** A WITHDRAW entry (for example after a consent withdrawal or rights invalidation) ends HELDOUT for those bytes. Labels already made stay in their store, ineligible.

## 4. Annotation-app test 15

### 4.1 The assertion and its failure

`four_player_annotation/tests/test_four_player_annotation.py`, `test_15_production_flags_protected_files_and_isolation`. Its external-reference check fails: `\bfour_player_annotation\b` may appear in no `.py/.json/.yaml/.yml` file under `src`, `streamlit_app`, `scripts`, `player_tracking`, `tests` or `config` (nor the three root launchers). Before this round that was line 827 (`assert hits == [], hits`).

Reproduced independently (the test alone, then the whole suite). The hits:

| reference | kind | what it does |
|---|---|---|
| `src/stroke_doubles/court_side_validation.py:774` (**frozen**) | file path | the status check reads the app's `schema.py` for `PERSON_BOX` (R3) |
| `config/four_player_stroke_research.json:7` | file path | `taxonomy_source`, a provenance string in the disabled research config; no code opens it |
| `tests/test_four_player_stroke_research.py:838, 953` | file path | hashes the app's draft taxonomy as protected state; checks the rule labels equal its labels |
| `tests/test_four_player_stroke_research.py:916` | name | the app folder as a scan root of an isolation scan |
| `tests/test_court_side_attribution.py:400`, `tests/test_court_side_validation.py:478` | name | the app folder as a scan root of an isolation scan |

**Since when.** The app's test file was last changed at 00:59 on 2026-10-22, and the earliest referencing file (the research config) dates from 13:58 that day, so the failure most likely began then. It went unnoticed because the app's tests are not in the regression runner.

### 4.2 What it is, and what it is not

- **Not prediction leakage.** No reference reads AI outputs, tracker data or predictions.
- **Not a rights bypass.** None touches the rights gate or its records.
- **Not test-discovery interference.** No reference imports the app; a search for `import`, `from …`, `import_module` and `__import__` of the app outside it found none, and the app's tests run as a script, not via the runner.
- **What it is.** A correct detection of coupling added after the test was written:
  - one runtime read inside a frozen file (stale, R3);
  - one provenance string;
  - three protective test references.
- **Partly a stale expectation.** The test predates the isolation scans that now name the app as a root, and its word regex cannot tell those apart from dependencies.

**A second finding: the failing assertion was hiding three checks.** It ran first, so from 2026-10-22 the rally-label audit, the "no pages folder" check and the demo-world-inside-the-repository guard never ran. All three pass when run past the failure.

### 4.3 The smallest safe correction

**Implemented (nothing weakened, skipped or disabled):**
1. The external-reference check runs **last**. Its condition is unchanged: same regex, same folders, same `hits == []`. A failure can no longer hide the other checks.
2. The failure message lists each hit as `file:line KIND` (IMPORT, FILE_PATH or NAME). The kind is computed generically, so the test file names no scanned module.
3. **The fresh-process model-import check now imports the app under test.** It put the repository first on `sys.path`, so a mutation copy's modules were never imported: a mutant that loads stroke code at run time survived. Now the app's own parent folder comes first (identical in normal runs).
4. The test runner accepts optional test-name filters, which the new mutation set needs.

**Not implemented, because each needs an owner decision:**
- **(a) Exception list.** Each of the seven references pinned by `file:line` and exact text, with its reason. Any new or changed reference would still fail. This makes the test pass, but it is an exception list, so I treated it as weakening and left it to you.
- **(b) Re-freeze.** Make R3 not read the app's files, then decide on the four non-frozen references.
- **(c) Keep the known failure.** The test keeps failing until (a) or (b) is approved. **This is the current state.**

## 5. Files changed (this round)

| file | change |
|---|---|
| `four_player_annotation/tests/test_four_player_annotation.py` | test 15: external-reference check moved last (condition unchanged), classified message, fresh-process check imports the app under test; runner name filter |
| `four_player_annotation/tests/mutation_check.py` | new `--test15` set: 5 mutants against test 15's guards, compared with the known failure. The default and `--hitter` runs are unchanged. |
| `four_player_annotation/tests/test_hitter_ground_truth.py` | test 11 pins the root cause: an owner-list partition is dropped |
| `four_player_annotation/README.md` | test 15's status, the `--test15` set, a corrected removal note |
| `four_player_annotation/reports/GOVERNANCE_READINESS_REPORT.md` | this report (new) |

**No frozen file, protected file, gate, rule, threshold, flag or route changed.**

**Rollback.** `outputs/stroke_classification/rollback/governance_readiness_20261025/` holds `before/`, `SNAPSHOT.json`, `diff_edited_files.patch`, `ROLLBACK.md` and the reproduction script. To undo: restore the four backups, delete this report, and move `CURRENT_RUN` back to `hitterbox17_RUN_20261025T015425` if this round's run became current.

## 6. Test and mutation results

| suite | result |
|---|---|
| app suite (`test_four_player_annotation.py`) | 50 passed, 1 failed — test 15, at its last assertion only (the known references) |
| test 15's other checks (run past the failure) | all pass |
| hitter suite (`test_hitter_ground_truth.py`) | 20 passed, 0 failed |
| `mutation_check.py --test15` | 5/5 killed, nothing left behind; each kill confirmed at its intended check |
| `mutation_check.py --hitter` | 68/68 killed last round; the hitter tests have only gained assertions since |
| `mutation_check.py` (the app's 173) | not runnable while test 15 fails (its unmodified copy must pass) |
| `tests/test_court_side_attribution.py`, `tests/test_court_side_validation.py`, `tests/test_four_player_stroke_research.py` | 10/10, 10/10, 18/18 |
| full regression `govready18_RUN_20261025T102141` | **VALID_PASS**: 70/70 modules, 3,110 passed, 4 failed (the 4 known pre-existing baseline failures), 0 new; release gate INTEGRATED_DISABLED. Now the current record. |

The first `--test15` run killed 4 of 5. The survivor, *stroke code loaded at run time*, exposed correction 3 above. After the fix: 5/5, killed respectively by the demo-world guard, the guard's own assertion, the rally-label audit, the banned-import scan and the fresh-process module check.

## 7. Frozen files and protected state

- **Freeze:** `verify_freeze()` returns `[]`; manifest sha256 `a1533a3a9cfb046527a23c86dbf98f7693d176e9b528a1682a8612aeb5cfe1e6` (unchanged).
- **The 15 frozen files are byte-identical to the start of the round:**

| file | sha256 (first 16) |
|---|---|
| src/stroke_doubles/research_court_side_attribution.py | 22ee5a98fe2c3546 |
| src/stroke_doubles/research_features.py | 643585be2852aea4 |
| src/contact_events/data_usage.py | 7974abaf9cfdc2f0 |
| src/contact_events/eval_plan.py | 0414476c11d3ddcb |
| src/contact_events/evaluation_manifest.py | 4c3fc67ac5648eac |
| src/stroke_doubles/court_side_validation.py | 100cb2825b1ad81b |
| src/contact_events/court_policy.py | bb3e7f840f67d824 |
| src/contact_events/doubles_attribution.py | cead2b09f195f43a |
| src/contact_events/player_evidence.py | ba998c98c1b51b91 |
| src/contact_events/production_layers.py | 8e4e009e4443d263 |
| src/contact_events/shuttle_trajectory.py | 616f539b2e7ac749 |
| src/contact_events/timeline.py | 5b38c2ad7b30dcc2 |
| src/stroke/court_frame.py | 832bc83b542142a7 |
| src/stroke_doubles/pipeline.py | fc980d3b25a962e3 |
| streamlit_app/services/contact_stroke_service.py | 6aa2a68c0745b745 |

- **Governance and rights records:** identical before and after (27 hashed).
- **Gate results (10 videos):** not fingerprinted again (see section 8). They are unchanged by construction: the gate's code (`four_player_annotation/rights.py`, `demo.py`, `src/stroke_temporal/data_readiness.py`, `governance.py`, `rights_review.py`) was last modified before this round, and every record it reads is identical.
- **Protected files:** 59 compared, 0 changed; live fingerprint identical; manifests verify; git HEAD the same; `git status` unchanged from the start of the round.
- **Release states:** INTEGRATED_DISABLED, LEGACY_ALL_OFF, TRAINING_BLOCKED (unchanged).

## 8. Confirmations

- **No restricted video was decoded.** The reproduction and every test I ran used synthetic footage in temporary folders.
- **One exception to "not opened".** At the start of the round, the before-state gate-results capture (a check carried over from earlier rounds) computed sha256 fingerprints of the 10 videos the app would offer, rights-blocked ones included. Hashing reads a file's bytes; it does not decode it. That still conflicts with this brief's "do not open". So the after-state did **not** repeat it. Unchanged gate results were shown instead from inputs alone: no gate code or governance record changed (section 7).
- **No governance record was created or changed.** That covers rights decisions, consents, approvals, reviewer identities, permission grants, partitions and held-out registrations. The registration workflow is a proposal only.
- **The frozen evaluation was not run.** C1–C5 and D1–D4 were not set, nothing was trained, and no flag or route changed.
- **Metrics:** NOT_EVALUATED. **Release states:** TRAINING_BLOCKED, INTEGRATED_DISABLED, LEGACY_ALL_OFF.
- **No real labels were collected.** None should be until the prerequisites in section 2.4 exist.


## Erratum (2026-10-25)

Section 8 of this report names the start-of-round gate-results capture as the only exception to "no restricted video was opened". **There was one more.** The full regression `govready18_RUN_20261025T102141`:

- ran two tests that hash every file in `outputs/uploads`, including the two rights-blocked broadcast videos: `tests/test_stroke_readiness_gates.py::test_05` and `tests/test_stroke_annotation_governance.py::test_10`;
- ran one test that probes the container timestamps of a FineBadminton video (`tests/test_contact_production_pipeline.py`).

No video was decoded for annotation or inference. The training-readiness check that `states.py` runs was also examined: it hashes no video file.

Details: `reports/EVALUATION_REGISTRATION_AND_FREEZE_REVIEW.md` §5.
