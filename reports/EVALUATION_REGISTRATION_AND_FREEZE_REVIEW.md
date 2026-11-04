# Authoritative evaluation registration and freeze review

Date: 2026-10-25. Scope:
- a safe, auditable path toward future four-player hitter-attribution evaluation;
- the coupling behind the annotation app's failing test 15.

Nothing was evaluated, nothing was registered, and no frozen file changed.

## Summary

| | status |
|---|---|
| **Registration design** | **READY, as code and tests.** `src/stroke_temporal/evaluation_registration.py` and `scripts/evaluation_registration.py`, with 17 synthetic tests (17 passed) and 49 mutants (49 killed). |
| **Actual evaluation eligibility** | **NONE.** No video can be registered today. The project has no authentication provider and no rights, consent or reviewer records for any footage. Every real request is refused, and the command cannot write. |
| **Ledger** | Not created (`config/evaluation_registrations.jsonl` does not exist). No footage authorized. |
| **App test 15** | **Still failing, visibly**, on the same seven references. The root cause is inventoried in §4, together with the smallest decoupling that keeps the test's condition intact. Nothing was relaxed, skipped or exception-listed. |
| **Frozen evaluator** | Its one runtime dependency on the app is unnecessary. Removing it needs a **re-freeze**, proposed separately in `reports/COURT_SIDE_REFREEZE_PROPOSAL.md` and **not implemented**. |
| **Metrics** | **NOT_EVALUATED.** C1–C5 and D1–D4 are unset. Release states unchanged. |

## 1. The registration design

### 1.1 What it is for

Only one kind of record may say "these exact bytes are a HELD-OUT evaluation match for this frozen protocol": an entry in an append-only, hash-chained ledger, anchored outside the working copy like every other governance log.

- **Partition sources it rejects:** a partition copied from the unsigned owner list, or self-declared in a ground-truth document, is never accepted.
- **What it binds:** evidence that lives in the records owning it. The request only names the video, the match, the purpose and the people.

### 1.2 The request (`evaluation_registration_request/1`, canonical JSON, sha256 = the request id)

| field | meaning |
|---|---|
| `video_sha256`, `video_bytes` | the exact bytes; re-read and compared at registration |
| `source`, `dataset` | claimed source family. The project gate's licence rule applies, and known footage is caught by both prior-use registries. |
| `session_id`, `match_group` | the consent session and the match it records |
| `purpose`, `protocol_sha256` | an authorised purpose (`court_side_attribution_validation`) and its frozen protocol hash |
| `partition` | always `HELDOUT`; anything else is refused |
| `reviewers` | `pass_1`, `pass_2`, `adjudicator` |
| `near_duplicate_check` | method, result, `checked_by`, `checked_at` |
| `annotation_contract_version`, `registrant` | |

**A request may contain nothing else.** Unknown fields, such as a typed rights reference or a "partition evidence" note, are refused (`REQUEST_INVALID:UNKNOWN_FIELDS`).

### 1.3 Where each bound fact is proved

| fact | independent evidence |
|---|---|
| byte identity | sha256 and size of the file, re-read at REGISTER and on every `status()` given the file |
| source and match | the project gate's identity and licence-scope checks; the consent declaration names the session; one session ↔ one match group across the ledger and in the owner list |
| purpose | `PURPOSES` (only the court-side validation); the frozen manifest's protocol sha256 must equal the request's; the manifest's sidecar hash must match; no final read may have happened |
| rights | the rights-review ledger's **current** decision for these bytes and their single declaration: RIGHTS_CLEARED, permitting storage, annotation and evaluation, by a `DATASET_RIGHTS_REVIEW` holder who is none of the named people |
| consent | the session's consent declaration, complete, covering the uses, not withdrawn |
| people | effective ledger grants (`STROKE_ANNOTATE_PASS_1/_2`, `STROKE_ADJUDICATE`); all roles distinct; registrant, approver and near-duplicate checker ACTIVE in the registry; an **authenticated attestation** from every person named, over this request and this act |
| match holdout | no use in **either** prior-use registry (§1.4); no prior use for any other video of the same session (owner list, used only to refuse); near-duplicate check by someone other than the registrant and the approver; a separate approval |
| approval | a `STROKE_REQUIREMENTS_APPROVE` holder (owner-granted, role APPROVING_AUTHORITY) who is none of the other people, with an authorisation reference |
| every project rule | `data_readiness.validate_candidate` for the purpose's uses must pass every check. It is the project's own gate, called unchanged. |

### 1.4 The two prior-use registries, and their conflicts

| registry | what it is |
|---|---|
| usage registry, `outputs/contact_stroke/data_usage_registry.jsonl` | authoritative, chained; units keyed by a dataset's match name or by sha256 |
| content index, `outputs/contact_stroke/production_readiness/registered_video_hashes.json` | derived from it by `scripts/build_registered_video_hashes.py`, which hashes the dataset files so that a match-name unit can be found by content |

Registration is **refused pending an authorised resolution** when:
- either registry reports a use of these bytes (`PRIOR_USE:CONTENT_INDEX:…`, `PRIOR_USE:USAGE_REGISTRY:…`);
- the two disagree (`REGISTRIES_DISAGREE`);
- the index was built from a different number of registry entries (`REGISTRIES_OUT_OF_SYNC`);
- the index could not hash some units (`CONTENT_INDEX_INCOMPLETE`);
- either chain is broken;
- either file is unreadable.

Match-name units are joined to the bytes through the index's key references. The registration never hashes dataset videos itself; resolving a conflict means an authorised index rebuild or registry correction, which this module does not perform. Today the two registries agree: the index was built from all 6 registry entries and has no missing files.

### 1.5 The workflow

1. **Prepare** a request (`python scripts/evaluation_registration.py template`).
2. **`check`** (read-only) lists every reason it cannot be registered. Records are checked **before** bytes: the file is opened only when the records clear its bytes for the purpose, so a rights-blocked file is never read, not even to hash it.
3. **APPROVE.** The approver's authenticated decision. The ledger entry holds the request, its hash, the approver, the reference and a snapshot of the evidence. Every named person must attest.
4. **REGISTER** (a different person, the registrant). It re-runs every check, re-reads the file, and cites the approval. **An approval is single-use**: it is spent by the registration that cites it, even if that registration is later withdrawn.
5. **`status`** — what consumers would read. `partition: HELDOUT` only for a valid, unwithdrawn registration whose evidence still holds *now*. A withdrawn consent, an invalidated rights decision, a new prior use or changed bytes make it INVALIDATED with no ledger entry needed. A broken ledger chain makes it LEDGER_BROKEN.
6. **WITHDRAW.** An authorised, authenticated approver ends a registration (or an unused approval) with a reason and an evidence reference. Always possible, whatever else changed.

**Authentication.** Each act needs attestations verified by a pluggable verifier: (identity, statement sha256, attestation) → ok. A statement binds one person, one role, one act and one subject, so attestations cannot be replayed across requests or acts.
- The default verifier refuses everything (`NO_AUTHENTICATION_PROVIDER`).
- The command's `approve`, `register` and `withdraw` refuse outright (exit 2). **No record can be created until the owner supplies an authentication provider.**

**The approval permission.** Approvals use the existing `STROKE_REQUIREMENTS_APPROVE` (owner-granted). A dedicated permission would need a change to `governance.py`, which is an owner decision.

**Registration is not eligibility.** `status()` always returns `evaluation_eligible: false` and says why. Evaluation still needs adjudicated ground truth, approved criteria, frozen perception records and the frozen protocol's own checks.

**Not wired into anything.** The four-player gate, the hitter page and the frozen evaluator do not consult it yet; each is a separate owner decision (§4.3, re-freeze proposal Tier 2).

## 2. Tests

`tests/test_evaluation_registration.py` (17 tests, all synthetic). Every world is built in a temp folder with the project's own governance APIs. The "video" is random bytes, and authentication is an HMAC test double.

| scenario | tests |
|---|---|
| valid | 1: check, approve, register, status REGISTERED_HELDOUT, chain verifies, anchored, approval spent, no second approval |
| invalid | 2: bad sha, upper-case sha, bytes, purpose, partition TRAIN, DEV or none, schema, reviewers, session, near-duplicate time, unknown fields (a typed rights reference, a partition note) |
| missing | 3: no rights decision; rights without `evaluation`; no consent; a missing grant; no contract approval; a failed duplicate check; no attestations; no provider; no file at registration |
| conflicting | 4: a use in the registry only (stale index), in the index only, in both, via a match-name unit, a broken registry chain, an incomplete index, an index built from a broken registry, an unreadable index |
| altered bytes | 5: one byte flipped, one byte appended, and bytes changed after registration (status INVALIDATED) |
| withdrawn consent | 6: before approval (refused) and after registration (INVALIDATED) |
| unauthorised reviewer | 7: annotator without or with the wrong grant, adjudicator without one, approver without permission or not registered or missing, one person in two roles, the rights reviewer named, a self-checked duplicate, forged and replayed attestations, an approval attestation used for registration, the approver revoked before registration |
| previously used match | 8: the bytes used, a sibling video of the session used, owner-list group conflict, one session under two match groups, one match group under two sessions |
| also | 9: records before bytes (audit hook: a blocked file is never opened); 10: the partition comes only from the ledger; 11: tamper evidence; 12: withdrawal rules; 13: protocol binding; 14: only the ledger and its anchor are written, and refusals write nothing; 15: the command; 16: isolation; 17: the project today registers nothing |

**Mutation.** `tests/evaluation_registration_mutation.py` runs 49 mutants in memory (the file on disk never changes): **49 / 49 killed, nothing left behind.** Each is killed by the test covering it. Two die by a crash rather than a refusal (an unknown purpose, a missing approval), which still counts as a changed behaviour. Tests 15 and 16 run the module from disk, so they are skipped there.

## 3. Test and state verification

| suite | result |
|---|---|
| `tests/test_evaluation_registration.py` | 17 passed, 0 failed |
| `tests/evaluation_registration_mutation.py` | 49 / 49 killed |
| `tests/test_stroke_readiness_gates.py` | 15 passed, 0 failed, **1 deselected**: `test_05` hashes the stored uploads |
| `tests/test_stroke_annotation_governance.py` | 27 passed, 0 failed, **1 deselected**: `test_10` hashes the stored uploads |
| `src/tests/test_stroke_governance.py` | 33 passed, 0 failed |
| `tests/test_court_side_validation.py`, `tests/test_court_side_attribution.py`, `tests/test_four_player_stroke_research.py`, `tests/test_four_player_training_readiness.py` | 10/10, 10/10, 18/18, 15/15 |
| four-player app suite | **50 passed, 1 failed: test 15, the known coupling. The annotation suite is not fully passing.** |
| hitter suite | 20 passed, 0 failed |
| app `mutation_check.py --test15` | 5 / 5 killed |

**Test 15 during this round.** My first full app-suite run showed test 15 listing an **eighth** reference: the new registration test's isolation regex spelled out the app folder's name. I removed that word (the app's own test 15 already covers that check). Test 15 then lists exactly the original seven again.

**Why the full regression was not run.** The brief forbids reading or fingerprinting rights-blocked video bytes, and two modules of the regression runner do exactly that:
- `tests/test_stroke_readiness_gates.py::test_05` and `tests/test_stroke_annotation_governance.py::test_10` call `scripts/stroke_data_readiness.py inventory()`, which sha256-hashes every file in `outputs/uploads`, including the two rights-blocked broadcast videos;
- `tests/test_contact_production_pipeline.py` probes the container timestamps of a real FineBadminton video (a research-only source).

So the relevant modules were run individually instead, with exactly those two tests deselected. The current regression record stays `govready18_RUN_20261025T102141`.

The new registration tests were **not** added to the regression runner. That waits for the owner's decision on those three tests, after which a full run could include them.

**State.**

| check | result |
|---|---|
| frozen files | 15/15 identical; `verify_freeze() == []`; manifest sha256 `a1533a3a…e1e6`; byte-identical before and after the round |
| governance and rights records (27 hashed) | identical before and after |
| protected files | 59 compared, 0 changed; live fingerprint identical; manifests verify; git HEAD the same; `git status` differs only by the six new files |
| release states | INTEGRATED_DISABLED (release gates), LEGACY_ALL_OFF (rollout), TRAINING_BLOCKED (the stored decision; its inputs are covered by the record comparison) |
| project ledger | `config/evaluation_registrations.jsonl` does not exist |

## 4. App test 15: the seven references

### 4.1 Inventory

| # | reference | class | what it does |
|---|---|---|---|
| 1 | `src/stroke_doubles/court_side_validation.py:774` (**frozen**) | **runtime dependency** | `status()` reads the app's `schema.py` for `PERSON_BOX`, to decide its "no blind hitter-box tool" blocker |
| 2 | `tests/test_court_side_attribution.py:400` | test-only reference | the app folder named as a scan root of an isolation scan |
| 3 | `tests/test_court_side_validation.py:478` | test-only reference | the app folder named as a scan root of an isolation scan |
| 4 | `tests/test_four_player_stroke_research.py:838` | test-only reference | the app's draft taxonomy hashed as protected state |
| 5 | `tests/test_four_player_stroke_research.py:916` | test-only reference | the app folder named as a scan root of an isolation scan |
| 6 | `tests/test_four_player_stroke_research.py:953` | test-only reference | reads the app's draft taxonomy to check the research rules use exactly its labels |
| 7 | `config/four_player_stroke_research.json:7` | configuration / provenance string | `taxonomy_source` names the draft taxonomy's path. The research module only requires the key to exist (`DOC_KEYS`); no code opens it. |

None imports the app, reads AI outputs, or touches the rights gate.

### 4.2 Is the evaluator's runtime dependency necessary?

**No.** It feeds only a status message, never `eligibility()` or `evaluate()`.

- **It is stale:** the tool exists in `hitter_truth.py`, not `schema.py`.
- **It fails the wrong way:** deleting the app removes the blocker.
- **It is redundant:** the ground-truth document is validated directly by `gt_problems`, and `NO_ELIGIBLE_GROUND_TRUTH` reports its absence.

Details and the exact diff are in the re-freeze proposal.

### 4.3 The smallest architecture change that removes the coupling without weakening the test

All three parts are needed for test 15 to pass with its condition unchanged, and none is an exception list:

1. **Frozen evaluator (re-freeze; Tier 1 of the proposal).** Delete `status()`'s app-file check. Update `tests/test_court_side_validation.py` test 8, which expects that blocker. Removes reference 1.
2. **Make the draft taxonomy a shared artifact, owned by neither component.** Move `taxonomy.draft.json` from the app's config to a neutral project location. Point the app's `draft_taxonomy_path`, the research config's `taxonomy_source` and the two research-test reads at it. Removes references 4, 6 and 7.
   - The research rules would then depend on a project taxonomy, not on the annotation app. That is the coupling the test exists to prevent.
   - It relocates a taxonomy record, so it needs the owner's approval.
3. **Let the three isolation scans enumerate the repository's top-level code folders** (every top-level folder except a fixed list of data, output and environment folders) instead of naming the app. Removes references 2, 3 and 5.
   - Coverage only grows: a future top-level folder is scanned automatically.
   - The exact exclusion list must be settled by running the scans, since a wider scan may find new hits.

**Not done now, deliberately.** Part 1 needs the re-freeze. Part 2 relocates a taxonomy record. Doing part 3 alone would leave the test failing while changing three regression-runner tests that cannot be fully regressed this round. They should be applied together, after approval.

## 5. Corrections to earlier reports

This round's checks found that my earlier reports understated how much restricted video was read.

- **The full regressions read rights-blocked bytes.** `hitterbox17_RUN_20261025T002741`, `hitterbox17_RUN_20261025T015425` and `govready18_RUN_20261025T102141` ran the two tests that hash the two rights-blocked uploads, and the test that probes FineBadminton 0025's timestamps. So did every earlier full regression that included those modules. No frames were decoded for annotation or inference.
- **My scratchpad gate-results capture fingerprinted** the 10 videos the app offers:
  - before and after the hitter-box round;
  - at the start of the governance round, as that report already disclosed.
- **The training-readiness check is cleared.** My `states.py` runs it, and I suspected it of reading video too. On inspection it would hash **0** video files (no classified video exists in the inventoried folders).

Errata were added to `four_player_annotation/reports/HITTER_GROUND_TRUTH_ANNOTATION.md` (whose "no real video was opened, fingerprinted or decoded" was wrong) and to `four_player_annotation/reports/GOVERNANCE_READINESS_REPORT.md`.

**In this round, no rights-blocked or real video was read or fingerprinted:**
- no full regression and no gate-results capture ran;
- the two upload-hashing tests were deselected;
- the app suites use only synthetic footage;
- the registration tests hash only random-byte files.

## 6. Remaining human prerequisites

In rough dependency order:

1. **An authenticated-identity provider.** Without it nothing can be approved, registered or withdrawn. Owner decision on the mechanism; the verifier interface is ready.
2. **First-party match footage** of four consenting players. Everything the project holds is research-only or already used.
3. **Rights:** a declaration for the exact bytes, and a RIGHTS_CLEARED decision naming storage, annotation and evaluation by a `DATASET_RIGHTS_REVIEW` holder.
4. **Consent:** a complete session declaration.
   - **Policy question:** evaluation is currently treated like training (it needs `commercial_ml_training` consent and `commercial_training_permitted`). Changing that is a change to the project gate.
5. **People:** distinct, registered people for rights reviewer, approver (APPROVING_AUTHORITY), registrant, near-duplicate checker, two annotators and an adjudicator, with PROJECT_OWNER ledger grants. A decision whether `STROKE_REQUIREMENTS_APPROVE` or a new permission authorises registration.
6. **Contract:** approval of the annotation contract, or a doubles contract.
7. **Near-duplicate check:** the method to use.
8. **Re-freeze decision** (Tier 1, optionally Tier 2) and the §4.3 decoupling package.
9. **Acceptance criteria:** owner values for C1–C5 / D1–D4, approval, and a re-freeze before any final read; frozen perception records per session.
10. **Wiring decisions:** whether and how the four-player gate, the hitter page and the evaluator consult the registration.
11. **Regression policy:** rewrite the three real-footage tests on synthetic inputs (or approve their reads), then add the registration tests to the runner and run a full regression.

## 7. Files and rollback

| file | change |
|---|---|
| `src/stroke_temporal/evaluation_registration.py` | new: the registration checks, ledger and status |
| `scripts/evaluation_registration.py` | new: the command (read-only acts; write acts refuse without a provider) |
| `tests/test_evaluation_registration.py` | new: 17 synthetic tests |
| `tests/evaluation_registration_mutation.py` | new: 49-mutant in-memory check |
| `reports/EVALUATION_REGISTRATION_AND_FREEZE_REVIEW.md` | new: this report |
| `reports/COURT_SIDE_REFREEZE_PROPOSAL.md` | new: the separate re-freeze proposal |
| `four_player_annotation/reports/HITTER_GROUND_TRUTH_ANNOTATION.md`, `four_player_annotation/reports/GOVERNANCE_READINESS_REPORT.md` | erratum appended |

**Rollback folder:** `outputs/stroke_classification/rollback/evaluation_registration_20261025/` holds `before/`, `SNAPSHOT.json`, `ROLLBACK.md` and `diff_edited_files.patch`. Undo: delete the six new files and restore the two reports from `before/`. No record, ledger or regression pointer needs restoring.

## 8. Confirmations

- No evaluation ran; C1–C5 and D1–D4 are unset; every metric is NOT_EVALUATED.
- No frozen file changed and the freeze command was not run.
- No rights, consent, reviewer, permission, partition, approval or registration record was created or changed.
- No footage was authorized.
- No model was loaded or trained.
- No video was decoded, and no rights-blocked bytes were read or fingerprinted this round.
- TRAINING_BLOCKED, INTEGRATED_DISABLED and LEGACY_ALL_OFF hold.


## Erratum (2026-10-25, Tier 1 preparation round)

This report understated what full regressions read. Evidence is in `reports/TIER1_REFREEZE_PREPARATION.md` §1–2.

- `scripts/stroke_data_readiness.py inventory()` hashed **all seven** files in `outputs/uploads`, not "the two rights-blocked broadcast videos". Two have a rights record (one LICENSE_BLOCKED, one NEEDS_HUMAN_RIGHTS_REVIEW); five have none.
- Every full regression also did three more things:
  - read container timestamps and decoded first frames of the three videos named by the stored baseline analyses, two of them outside the repository;
  - hashed about 64 source videos of the phase 5B serve seed;
  - decoded frames of a dataset video through the High Serve marking app.
- Section 5's account of earlier rounds is incomplete for the same reasons.
