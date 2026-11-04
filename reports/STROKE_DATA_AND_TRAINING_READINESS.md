# Stroke data and training readiness (Phase F)

**For:** the project owner, who alone can clear the blockers below.

**Date:** 2026-10-11.

**Verdict: `BLOCKED`.** Training and calibration are **not permitted**. No dataset was built, no label was made, and nothing was trained.

**Four gates, all blocked:**

- the aggregate readiness check below;
- the per-video data-rights gate (§A.4, §0.1): 65 videos, 0 pass;
- two-pass annotation readiness (§A.5): no video reaches step 1;
- the pre-training gate, now `stroke_training_gate/2` (§A.8): **15 checks** (the held-out freeze was added on 2026-10-12), 11 BLOCKED and 1 FAIL.

**What would unblock it is listed in §A.9 and §C.4.** Every item is a human act. The owner's policy decisions of 2026-10-12 are in §B; the production-readiness round is in §C.

**Evidence:** `python -X utf8 scripts/stroke_training_readiness.py` (exit 1) → `outputs/stroke_classification/training_readiness.json`.

- **Method:** each run re-reads every number from its source file.
- **Privacy:** the output holds no names, paths or reviewer ids.
- **Results:** 6 checks, 6 fail.

| check | result | evidence (recounted this round) |
|---|---|---|
| rights-cleared footage | **FAIL** | 0 footage declarations (`config/footage_rights_declaration.json`); 0 of 5 videos rights-cleared in the rights registry (2 `LICENSE_BLOCKED`, 3 `NEEDS_HUMAN_RIGHTS_REVIEW`) |
| participant consent | **FAIL** | 0 declarations in `config/first_party_recording_consent.json`. A licence cannot convey consent, because CC licences exclude personality rights |
| all nine classes on rights-cleared media | **FAIL** | no rights-cleared media exists. Even on research-only BFMD, `high_serve` and `low_serve` have 0 labels |
| labels approved by a human | **FAIL** | 0 approved stroke labels; 0 of 12 source-label mappings approved |
| two annotators and an adjudicator | **FAIL** | 1 ACTIVE reviewer, with scopes `serve_subtype_annotation` and `external_validation_annotation`. No stroke-annotation scope, no second annotator, no adjudicator |
| a training source with both licence and media | **FAIL** | BFMD has media but is `RESTRICTED` / `LICENSE_BLOCKED`; ShuttleSet22's licence is approved but it ships no video |

## C. Production readiness round (2026-10-12, latest)

**Nothing was trained or evaluated.** No dataset, configuration, freeze, approval or decision was created or changed.

**The evidence is reproducible:**

- `outputs/stroke_classification/readiness_diagnostic.json` (`scripts/stroke_readiness_diagnostic.py --write`, read-only);
- the baseline `outputs/stroke_classification/baselines/before_production_readiness_20261012.json`.

### C.1 The production manifest is protected (the test contamination fix, verified)

**The defect (found last round):** `tests/test_serve_collection.py` test 20 wrote two synthetic serves into the real `data/production/manifest/train.jsonl`.

**This round added guards and tests:**

- **The guard:** the test helper `integrate_with` records the real folder's state before each call and asserts it is unchanged after.
- **Test 21 (success path):** the integrator really writes `train`, `val` and `test` splits, but only into the test's own temporary folder.
  - That folder is removed afterwards.
  - A sentinel file the test did not create survives.
  - The real folder is **sha256-identical** before and after.
- **Test 22 (failure path):** a write followed by an exception.
  - The error propagates.
  - The patched paths are restored and the temporary folder is removed.
  - The real folder is unchanged.
- **Test 23:** the guard itself detects a same-size byte change.

**Result:** `tests/test_serve_collection.py` 23 / 23.

**The manifest, checked:** `data/production/manifest/production_manifest.jsonl` sha256 `5adea1b1...` was the same before the round, before and after the targeted test, and before and after the mutation check. It is the only file in that folder.

**The quarantined files** (`rollback/owner_policy_20261012/quarantined_test_pollution/`): there are **three** files, not two.

| file | content |
|---|---|
| `train.jsonl` (`4e34d634...`) | 2 rows |
| `val.jsonl` | empty |
| `test.jsonl` | empty |

- **Origin, from evidence:** both rows are exactly the test's `an_approved_serve()` fixture:
  - ids `sv_synthetic_<label>_<frame>`;
  - a video hash of 64 `a` characters;
  - `SYN_*` match, session and player ids;
  - reviewer `a-real-reviewer`.
- **When:** written at 00:59:24 on 2026-10-12 by that regression run, and identically by every earlier run.
- **Disposition (`rollback/production_readiness_20261012/QUARANTINE_DISPOSITION.json`): keep quarantined.** Never restore them; deleting them is the owner's call. They are inert test output, not data.

### C.2 The dataset-freeze failures: root cause

**Four pre-existing failing tests assert that the REAL legacy freeze (`STROKE_DATASET_FREEZE_MANIFEST.json`, digest `8ce05034...`, frozen 2026-09-10) still matches a live recomputation:**

- `src/tests/test_governance_readiness.py::test_the_dataset_freeze_is_not_advanced`;
- `src/tests/test_stroke_model_training.py::test_11_a_stale_manifest_would_block_training`;
- `src/tests/test_final_freeze_gate.py::test_19_a_blocked_attempt_does_not_move_the_freeze_digest`;
- `src/tests/test_governance_persistence.py::test_no_gate_moved_and_nothing_was_activated`.

The first two were already failing in the records of 2026-10-07 and 2026-10-08, before the stroke work. Only `test_stroke_model_training` is in the contact/stroke regression list, where it is a known pre-existing failure.

**Root cause (measured):** every row count still matches (0 eligible). What moved is the **split plan**:

| | frozen | live |
|---|---|---|
| train groups | 63 | 65 |
| test groups | 20 | 21 |
| `checksums.split_plan` | `018a0b4e...` | `34a2e5e9...` |

- **The published split file reproduces the frozen checksum,** so the freeze and its split agree with each other.
- **Three sessions were analysed after the freeze** and joined the split.
- **Four existing sessions changed partition,** one of them **TRAIN -> TEST**.

**Why existing sessions move:** the split method is `ORDERED_MODULO_5_OVER_SORTED_PARTITION_KEYS`. A session's partition depends on its position in a sorted list, so adding any session shifts the ones after it.

**Classification:** not a defect in the freeze check, which does its job.

- **The legacy training gate's first blocker is `FREEZE_MANIFEST_STALE`,** and `training_permitted` is false.
- **The four assertions encode an environmental expectation:** that no new session is analysed after 2026-09-10.
- **Behind it is a genuine design hazard:** the split is unstable under addition. No model was ever trained on it (0 eligible rows), so no leakage occurred.

**Applied (the smallest safe change, diagnostic only):**

- **`manifest_consistency()`** now also returns `differing_fields`: which freeze fields moved. It compares the frozen body with the live body the service already computes.
- **Which sessions moved** (added, removed, moved, `moved_into_test_from_train`) is reported by the read-only `scripts/stroke_readiness_diagnostic.py` through the pure helper `split_changes`, **outside** the training service.
- **The verdict and the blocking are unchanged.** The freeze file was not touched (production-readiness tests 01-02).
- **A correction made during this round:** a first version computed the live split *inside* the training service. That broke the service's own guard `test_stroke_model_training::test_09_training_consumes_the_frozen_manifest`, which forbids the service from regenerating a split. The focused run caught it, and it was moved out before the full regression.

**Not applied, because they need your decision:**

1. **Re-freeze or not.** Re-freezing is a freeze change; the service itself says it must never be done to make the check pass.
2. **Replace the split method** with one stable under addition: a fixed assignment recorded per session, or a hash of the session key. This redefines partitions, which is policy.
3. **Retire the legacy freeze as a training input.** The nine-class path uses its own governed manifest with explicitly assigned partitions.

**Proposed updated expectation** (not applied):

- Replace `consistent is True` with *"if the freeze is inconsistent, the training gate's first blocker is `FREEZE_MANIFEST_STALE`, `training_permitted` is false, and `differing_fields` names what moved"*. Production-readiness test 02 already asserts exactly this.
- Keep a separate, clearly named check that the environment has not drifted.

### C.3 The dataset configuration, checked against the files

**The live config** (`config/stroke_training.production.yaml`, `4e8d99c5...`) points at `data/stroke_production/manifests/split_assignment.json`:

- **What it is:** 12 BFMD singles matches from 2025 BWF broadcasts, split 8 / 2 / 2 by match.
- **Not usable for nine-class production training, for three independent reasons:**
  - BFMD is research-only and licence-blocked for production; the per-video gate FAILs every BFMD video;
  - **`high_serve` and `low_serve` have 0 examples in every split**;
  - its labels did not come from the governed two-pass workflow.
- **Class counts** (train / val / test):

  | class | train | val | test |
  |---|---|---|---|
  | smash | 944 | 204 | 206 |
  | drop | 581 | 132 | 192 |
  | clear | 298 | 84 | 224 |
  | drive | 600 | 162 | 106 |
  | lift | 1,386 | 344 | 368 |
  | net_shot | 1,940 | 606 | 329 |
  | flick_serve | 55 | 9 | 21 |
  | high_serve | 0 | 0 | 0 |
  | low_serve | 0 | 0 | 0 |

**The proposed replacement** (`proposals/stroke_training.production.proposed.yaml`, `c29eeb7b...`) points at `outputs/stroke_classification/training_dataset_manifest.json`, **which does not exist**.

- **Evaluated on a temporary copy** (the live config untouched), the gate passes `training_config` and stays **BLOCKED** on 11 checks: rights and consent, contract, reviewers, requirements, manifest, labels, label quality, class coverage, held-out freeze, partitions, duplicates and leakage.
- **The proposal fixes only the pointer.** Applying it would not make training possible, so it stays unapplied.

**No validation defect was found that wrongly rejects authorised data.** No authorised data exists: 65 videos, 58 FAIL, 7 BLOCKED, 0 PASS.

### C.4 Training and evaluation: stopped before starting

| step | result |
|---|---|
| guarded training | refused; `train_fn` never called; 12 failing checks; no file appeared under `outputs/stroke_models/` |
| held-out evaluation | `final` exit 2, `BLOCKED`: no candidate checkpoint, no evaluation manifest, no authorised data, no ground truth, acceptance criteria invalid (the owner's two decisions missing), no approved criteria, no held-out freeze, no authorisation to consume the held-out set |

**The exact missing evidence, in order:**

1. an approving authority and permission grants;
2. a rights reviewer;
3. two annotators and an adjudicator;
4. the contract approval;
5. rights-cleared first-party footage with consent and a decision per video;
6. the minimums approval;
7. the owner's two acceptance values;
8. the held-out freeze;
9. two-pass labels meeting 500 / 60 / 150 per class and 10 held-out sessions;
10. a built and approved manifest;
11. the config repointed;
12. a trained checkpoint, then an evaluation manifest and an authorisation.

## B. Owner policy decisions implemented (2026-10-12)

**Nothing here created a person, permission, consent, rights decision, label, approval or freeze.**

### B.1 Rights decisions after a reviewer's revocation, and reconsideration

| rule | behaviour | test |
|---|---|---|
| revocation blocks the future | a revoked reviewer can record nothing new | governance 26 |
| revocation never silently invalidates the past | a decision made while authorised stays `DECIDED`; the data-gate row shows `rights_reviewer_authorised_now: false` | governance 26 |
| reconsideration is explicit | `invalidate-rights-decision`: a rights reviewer or the owner appends an `INVALIDATE` with a reason and the new evidence. The bytes are BLOCKED (`DECISION_INVALIDATED_PENDING_RECONSIDERATION`) until a **new** decision; nothing falls back to an older one; the original stays in the log | governance 26 |
| licence blocks never lapse through routine review | a `LICENSE_BLOCKED` decision stands against every later decision, even one appended around the tools. Only the owner, citing documentary evidence, can invalidate it. A documentary `LICENSE_BLOCKED` finding is never lifted by the review log at all | governance 26 |

**Checked against the real repository:** the command line refuses `RIGHTS_CLEARED` for `c3b748e38dc3` (documentary `LICENSE_BLOCKED`) before anything is written. No rights-review log exists.

### B.2 The single-pass route to training is closed

**Until this round there was a second, older route to training data:**

1. The nine-class app (port 8530) records **one** reviewer's label per sample.
2. Its `export_production` wrote such labels to `data/production/manifest/annotated_production_manifest.jsonl` with `training_eligible: true`.
3. `src/stroke_temporal/dataset.py` accepted any row whose `annotation_status` was `APPROVED`.

**That treated a single pass as final, so both ends are now closed:**

- **`export_production`** still runs its four checks (rights, window, label, licence), then refuses every row that passed them as `SINGLE_PASS_IS_NOT_FINAL`. It exports nothing, and the row builder that set `training_eligible: true` was removed.
- **`dataset.check_sample`** requires `resolved_via` `AGREED` or `ADJUDICATED`, two different annotators, and for `ADJUDICATED` a third person.

No real label existed on either route: the queue gates to 0 on rights. The app makes no model call.

### B.3 The held-out freeze

**The rule:** the acceptance criteria and data minimums must be frozen **before** any held-out label exists. This is procedural, so it rests on an **approval record** (`config/stroke_heldout_freeze.approvals.jsonl`), and the timestamps are checked against that record. It is not inferred from counts.

**Where it is enforced:**

| point | what happens without a valid freeze |
|---|---|
| the annotation store, when given the HELDOUT video list | refuses the label: "held-out labelling has not been frozen" |
| per-video readiness, step 11 (HELDOUT videos only) | BLOCKED `NO_HELDOUT_FREEZE_APPROVAL`; FAIL `HELDOUT_LABELLED_BEFORE_FREEZE` if any record predates the freeze |
| `build_manifest` | refuses; not every video is ready |
| the pre-training gate, check `heldout_freeze` | BLOCKED without a freeze; FAIL if stale, invalid, or labels predate it |
| the evaluation runner | `NO_APPROVED_ACCEPTANCE_CRITERIA` / `NO_HELDOUT_FREEZE`; `HELDOUT_LABELLED_BEFORE_FREEZE` |

**Today:** no freeze exists, the minimums are not approved, and the criteria still have the owner's two values unset. The gate reports `heldout_freeze: BLOCKED (NO_HELDOUT_FREEZE_APPROVAL)`.

### B.4 Results today (re-measured)

**65 videos: 58 FAIL, 7 BLOCKED, 0 PASS**, unchanged.

**The pre-training gate: `BLOCKED`.** 15 checks: 11 BLOCKED, 1 FAIL (`training_config`, the old BFMD split), 2 PASS, 1 NOT_APPLICABLE; `creates_weights: false`.

**Provenance:**

- contract `2df5f6e1…`;
- requirements `d77fc42b…`;
- acceptance criteria `fcc01c52…`;
- freeze: none;
- training config `4e8d99c5…`, not repointed.

### B.5 A test was writing synthetic labels into a real dataset path (found and fixed)

**What happened:** `tests/test_serve_collection.py` test 20 ran the serve integrator against two synthetic, "approved" serves. That integrator writes split files to the **real** `data/production/manifest/`.

- **Every regression run** therefore left two synthetic serve samples in `data/production/manifest/train.jsonl`, plus empty `val.jsonl` and `test.jsonl`. The last run did so at 00:59 on 2026-10-12.
- **Why it matters:** a `train.jsonl` in that folder reads as a shipped dataset, and other scripts read split files from there.

**Fixed:**

- **The test** now points the integrator at a temporary folder.
- **It also asserts** that no split file exists in the real folder while nothing is eligible.
- **The three files were moved, not deleted,** to `outputs/stroke_classification/rollback/owner_policy_20261012/quarantined_test_pollution/`. `train.jsonl` was `4e34d634…`, 2 synthetic rows.

The real 101 MB `production_manifest.jsonl` beside them was not touched.

## A. Annotation authorisation and rights-cleared onboarding (2026-10-11)

**The governance model** (who may approve, annotate, adjudicate and review rights; the hash-chained ledger and approval logs) is in `STROKE_ANNOTATION_GOVERNANCE.md`. This section covers the data side.

### A.1 What every video needs before it can be annotated or trained on

**No field can be satisfied by a filename, an upload record, a candidate's own label, a model inference or technical access to the file.**

| evidence | where it must come from | enforced by |
|---|---|---|
| provenance | the content sha256 of the exact bytes, plus a source family and a dataset | `source_identity` |
| licence scope | the source family. Research-only and broadcast families FAIL for training and evaluation | `license_scope` |
| documentary finding | the rights registry's finding for **these bytes**, whatever the candidate calls itself | `documentary_finding` |
| rights declaration | `config/footage_rights_declaration.json`: well formed, an accepted basis, each intended use permitted | `rights_declaration` |
| participant consent | `config/first_party_recording_consent.json`: COMPLETE, every participant with a signed-document reference, each use covered | `player_consent`, `collection_context` |
| a human rights-review decision, with reviewer identity | `config/footage_rights_review_ledger.jsonl`: `RIGHTS_CLEARED` by a `DATASET_RIGHTS_REVIEW` holder, current against the declaration's sha256, covering every intended use | `rights_review` (**new**) |
| annotators and adjudicator | ledger permissions (§A.5) | `reviewer_authorization` |
| contract | approved, at the candidate's version | `annotation_contract` |
| no prior final-test use, a near-duplicate check | the content-hash usage index; a recorded check | `prior_use`, `near_duplicate` |
| manifest membership and partition | the training dataset manifest (§A.6): TRAIN, DEV or HELDOUT, groups disjoint | `partition`, set-level checks, the pre-training gate |

### A.2 The rights review workflow

**How a decision gets recorded:**

```text
python -X utf8 scripts/stroke_annotation_governance.py rights-decision --sha256 HEX \
    --decision RIGHTS_CLEARED|NEEDS_MORE_EVIDENCE|REJECTED|LICENSE_BLOCKED --reviewer ID \
    --evidence REF [--uses storage,annotation,training,evaluation --declaration-sha256 HEX] --confirm
```

**The decision is a person's.** The tool records it; it does not make it.

**What the tool refuses:**

- a missing `--confirm`;
- a reviewer without `DATASET_RIGHTS_REVIEW`;
- a missing evidence reference;
- a `RIGHTS_CLEARED` without permitted uses or the declaration it rests on.

**Traceability:**

- **Every decision is appended to a hash-chained log.** A later decision supersedes an earlier one, and both stay.
- **Declaration changes are traceable without erasing decisions.** A `RIGHTS_CLEARED` decision is bound to the sha256 of the declaration it rests on. Edit that declaration and the decision becomes `STALE`: the video is blocked again until someone reviews the new declaration. The old decision stays in the log.

**Outcomes at the gate:**

| decision | effect |
|---|---|
| none, or `STALE` | BLOCKED |
| `NEEDS_MORE_EVIDENCE` | BLOCKED |
| `REJECTED`, `LICENSE_BLOCKED` | FAIL |
| `RIGHTS_CLEARED`, a use not listed | FAIL |
| `RIGHTS_CLEARED`, current, covering every use | PASS |

**`LICENSE_BLOCKED` cannot be lifted.** A documentary `LICENSE_BLOCKED` finding stays FAIL whatever any review says. A `NEEDS_HUMAN_RIGHTS_REVIEW` finding passes **only** with a current `RIGHTS_CLEARED` decision, and the registry's own finding is never rewritten: the decision sits beside it.

### A.3 The two duplicate uploads keep their findings

**What the gate sees:** two operator uploads are byte-identical to external-validation videos, so the same bytes appear twice under different names.

**Content-hash findings rule.**

| content sha256 (prefix) | listed as | documentary finding | verdict |
|---|---|---|---|
| `c3b748e38dc3` | a BWF broadcast (external validation) **and** an operator upload | `LICENSE_BLOCKED` | **FAIL for both**, whatever the upload's name or source label. No review can change this |
| `f274affa4d4f` | an external-validation video **and** an operator upload | `NEEDS_HUMAN_RIGHTS_REVIEW` | the finding is **BLOCKED for both**; the rows also FAIL as the same bytes listed twice. It stays blocked until a documented `RIGHTS_CLEARED` decision exists. **None exists** |

**Tested on the real repository:** `tests/test_stroke_annotation_governance.py` test 10. The synthetic equivalent is test 09.

### A.4 The 65 videos today

**Evidence:** `scripts/stroke_data_readiness.py --write` → `outputs/stroke_classification/data_readiness.json`.

**Result: 58 FAIL, 7 BLOCKED, 0 PASS.**

| source family | verdicts |
|---|---|
| FineBadminton High Serve | 34 FAIL |
| BFMD singles / doubles | 12 / 7 FAIL |
| BWF broadcast | 2 FAIL |
| other external-validation videos | 1 FAIL, 2 BLOCKED |
| operator uploads | 2 FAIL, 5 BLOCKED |

**Blocking reasons, counted across the 65:**

| reason | videos |
|---|---|
| `NO_RIGHTS_REVIEW_DECISION` (**new check**) | 65 |
| `NO_RIGHTS_DECLARATION`, `STORAGE_NEEDS_A_VALID_RIGHTS_DECLARATION` | 65 each |
| `NO_SESSION_ID_FOR_CONSENT` | 65 (counted twice, for consent and collection context) |
| `NEEDS_TWO_ANNOTATORS_AND_AN_ADJUDICATOR` | 65 |
| `ANNOTATION_CONTRACT_NOT_APPROVED` | 65 |
| `NEAR_DUPLICATE_CHECK_NOT_RECORDED`, `NO_PARTITION_ASSIGNED` | 65 each |
| `RESEARCH_ONLY_SOURCE_NOT_PERMITTED_FOR:training,evaluation` | 55 |
| `PREVIOUSLY_USED:CONSUMED_FINAL_TEST` (+ `DEVELOPMENT`) | 37 |
| documentary `NEEDS_HUMAN_RIGHTS_REVIEW` / `LICENSE_BLOCKED` | 4 / 3 |

### A.5 Two-pass annotation readiness per video (`stroke_annotation_readiness/1`)

**Code:** `src/stroke_temporal/annotation_readiness.py`.

**How it runs:** per video, it checks ten steps in order, and an eleventh for HELDOUT videos (since 2026-10-12). It checks; it never labels.

| step | requires |
|---|---|
| 1 rights and consent | the per-video gate passes for annotation and the intended uses |
| 2 contract | the approved contract version is the one the labels carry |
| 3 reviewers | the candidate's annotators hold `STROKE_ANNOTATE_PASS_1` / `_PASS_2` (two different people) and its adjudicator holds `STROKE_ADJUDICATE` |
| 4 pass 1 | every listed contact has a pass-1 label |
| 5 pass 2 | every listed contact has an independent pass-2 label |
| 6 comparison | both passes present, so agreement is computed |
| 7 adjudication | every disagreement adjudicated by a third person |
| 8 history | the chain is intact, and adjudicated events keep both original labels |
| 9 schema | every record validates against the contract |
| 10 hashes | video, store and contract sha256 recorded |
| 11 held-out freeze (added 2026-10-12; HELDOUT videos only) | a freeze approval of the criteria and minimums precedes every record of the video (§B.3) |

**Today no video passes step 1,** so steps 4 to 10 have nothing to check. **No label exists**, and none was generated.

**Synthetic fixtures** (temporary folders, `sandbox: true`) exercise every step in governance tests 13 to 17 and 25. A sandbox store is refused under `data/` and `outputs/`.

### A.6 The training dataset manifest

**`build_manifest` writes `stroke_training_dataset_manifest/1`** only when every video passes every step and the set checks pass:

- no bytes twice;
- no group across partitions.

**Otherwise it refuses and writes nothing**, not even a partial manifest.

**What it records:**

- the manifest version;
- the contract version and sha256;
- the **approved requirements policy's sha256**;
- the annotation store's path and sha256;
- the sandbox flag;
- the candidates with partitions;
- the sorted video hashes.

**A manifest still needs its own approval:** `approve-dataset` by a `STROKE_REQUIREMENTS_APPROVE` holder, on its exact bytes.

**None exists today:** `outputs/stroke_classification/training_dataset_manifest.json` is absent.

### A.7 The training configuration: references found, change proposed, not applied

**Every BFMD split reference:** exactly one, `config/stroke_training.production.yaml` line 34, `data.split_manifest: data/stroke_production/manifests/split_assignment.json`.

- **No training code reads this config today.** `src/stroke/train.py` trains the 12-class BFMD model from its own files.

**The proposal** in `outputs/stroke_classification/proposals/`:

| file | sha256 | role |
|---|---|---|
| `stroke_training.production.current.yaml` | `4e8d99c5…` | byte-identical rollback copy of the live config |
| `stroke_training.production.proposed.yaml` | `c29eeb7b…` | `split_manifest` → `outputs/stroke_classification/training_dataset_manifest.json`, with `manifest_approvals`, `require_approved_manifest: true`, `fallback_dataset: none`, `entry_point: src/stroke_temporal/training_entry.py` and the forbidden BFMD sources listed |
| `stroke_training.production.patch`, `training_config_proposal_meta.json` | — | the diff; `applied: false` |

**Why it is not applied:** no approved manifest exists. Pointing the live config at a nonexistent, unapproved manifest would not make training possible, and the brief forbids doing it to make a gate pass.

**The live config is unchanged** (`4e8d99c5…`, test 20), and **training stays blocked**.

**The guarded entry,** `src/stroke_temporal/training_entry.guarded_training(train_fn)`:

- **Order:** it runs the pre-training gate **first**. Unless the verdict is `READY_FOR_TRAINING`, `train_fn` is never called. So no video, label or manifest content is loaded, and **no weights can be written**.
- **When ready:** it passes `train_fn` the hashes it must store with any checkpoint:
  - the dataset manifest;
  - the requirements policy;
  - the contract;
  - the feature contract (`stroke_temporal_features/1`);
  - the class mapping (`d1e90ea4…`);
  - the training config.
- **Tested** (test 17): with the real repository it refuses, `train_fn` is not called, and no weight file appears. In a synthetic world one missing approval is enough to refuse; with every approval it calls `train_fn` once, with the hashes.

### A.8 The pre-training gate, version 2 (`stroke_training_gate/2`)

**Code:** `src/stroke_temporal/training_gate.py`.

**Every approval it relies on** is an entry in a hash-chained approval log, made by a ledger permission holder.

**What it enforces** (new or changed this round):

- **The approved requirements policy, clause by clause** (`STROKE_CLASSIFICATION_EVALUATION_PLAN.md` §3.1). Without an approved policy every check that needs a minimum is BLOCKED; no minimum is invented.
- **The manifest:**
  - approved, on its exact bytes;
  - complete;
  - not stale: one built under another contract or another policy FAILs.
- **The labels:**
  - the store's sha256 equals the manifest's;
  - the chain is intact;
  - every event double-annotated and resolved;
  - **every contact the manifest lists has a resolved label.**
- **A near-duplicate found, or bytes consumed by an earlier final test, are a FAIL**, not just missing evidence.

**Result today** (`scripts/stroke_pretraining_gate.py --write` → `outputs/stroke_classification/pretraining_gate.json`): **`BLOCKED`.**

| check | result | reason |
|---|---|---|
| rights and consent | BLOCKED | no training dataset manifest |
| annotation contract | BLOCKED | `NOT_APPROVED:NO_APPROVAL_RECORD` |
| reviewers | BLOCKED | no pass-1 or pass-2 annotator, no adjudicator |
| requirements policy | BLOCKED | `NOT_APPROVED:NO_APPROVAL_RECORD` |
| dataset manifest | BLOCKED | none exists |
| labels | BLOCKED | no annotation store |
| label quality | BLOCKED | no approved requirements |
| class coverage | BLOCKED | no approved requirements |
| feature contract | PASS | 31 × 104, offline, 9 classes |
| training config | **FAIL** | `CONFIG_POINTS_AT_A_DIFFERENT_DATASET`: the old BFMD split (§A.7) |
| partitions | BLOCKED | no manifest |
| duplicates and leakage | BLOCKED | no manifest |
| baseline reference | PASS | the served 12-class model, by name only |
| nine-class baseline | NOT_APPLICABLE | none exists |

`creates_weights: false`.

**Recorded provenance:**

- contract `71296055…`;
- requirements policy `902471df…`;
- training config `4e8d99c5…`;
- class mapping `d1e90ea4…`;
- manifest: none.

**The gate is not vacuous.** With a complete synthetic world it returns `READY_FOR_TRAINING`. It refuses again on each perturbation in tests 14 to 16 (governance module) and test 13 (readiness module).

### A.9 Blocked conditions, and who can clear them

| blocked | cleared by |
|---|---|
| no approving authority; no permissions | you: registry identity, then `grant` (`STROKE_ANNOTATION_GOVERNANCE.md` §5) |
| contract not approved | the approving authority: `approve-contract` |
| no rights-cleared footage: 0 declarations, 0 consents, 0 rights decisions | the person who obtained the footage (declaration), the participants (consent), the rights reviewer (decision) |
| `f274affa4d4f` awaiting review | a rights reviewer's documented decision |
| `c3b748e38dc3` licence-blocked | **nobody.** It stays ineligible |
| requirements policy not approved | the approving authority: `approve-requirements`, after reviewing `STROKE_CLASSIFICATION_EVALUATION_PLAN.md` §3.1 |
| no labels, no manifest | annotators, the adjudicator, then `build_manifest` and `approve-dataset` |
| the training config points at BFMD | you: apply the proposal (§A.7) **after** a manifest is approved |

## 0. The per-video data gate and the pre-training gate (readiness round, 2026-10-11)

> **Superseded in part by §A.** The reviewer check now uses ledger permissions, a `rights_review` check was added, and the pre-training gate is version 2 (§A.8). The text below is the earlier round's record.

### 0.1 Per-video data-rights gate (`stroke_data_readiness/1`)

**Files:**

- `src/stroke_temporal/data_readiness.py`
- `scripts/stroke_data_readiness.py`

**How it runs:** read-only by default. It writes a report only with `--write`, to `outputs/stroke_classification/data_readiness.json`.

**What it reads:** the records only a person may write.

- rights declarations, keyed by content sha256;
- per-session consent;
- the documentary rights registry;
- the reviewer registry;
- the annotation-contract approval;
- the project's content-hash index of prior use.

**It creates or approves none of them.** Each check returns `PASS`, `BLOCKED` (a record is missing), `FAIL` (a record is malformed, contradictory, or forbids the use) or `NOT_APPLICABLE`, always with its reason.

| check | what it requires |
|---|---|
| `source_identity` | a 64-hex content sha256, a source family, a dataset, and known intended uses |
| `license_scope` | research-only and broadcast families (BFMD, BWF, FineBadminton High Serve, ShuttleSet, VideoBadminton) **FAIL** for training, evaluation or product use |
| `documentary_finding` | the rights registry's finding **follows the bytes**: `LICENSE_BLOCKED` → FAIL and `NEEDS_HUMAN_RIGHTS_REVIEW` → BLOCKED, whatever the candidate calls its source |
| `rights_declaration` | a well-formed declaration for these bytes, with an accepted basis, permitting each intended use. A missing one BLOCKS; malformed, conflicting, refused-basis or contradicted-by-registry declarations FAIL; `UNKNOWN` permission BLOCKS |
| `player_consent` | a COMPLETE session declaration naming every participant with a signed-document reference (a guardian for minors), covering each intended use, and not contradicted by the rights declaration. **A filename, an upload record, a model inference or a candidate field saying "consent: true" never counts** |
| `collection_context` | recording owner, location and date |
| `storage_permitted` | a valid rights declaration |
| `reviewer_authorization` | two ACTIVE annotators with scope `stroke_annotation` and a separate adjudicator with `stroke_adjudication` |
| `annotation_contract` | the contract approved by the strict rule (§ in `STROKE_NINE_CLASS_ANNOTATION_CONTRACT.md`), at the candidate's version |
| `match_grouping` | a match or session group |
| `prior_use` | no consumed-final-test use; no prior use at all for HELDOUT |
| `near_duplicate` | a **recorded** near-duplicate check that found none. None is ever assumed |
| `partition` | TRAIN / DEV / HELDOUT for training or evaluation use |
| set-level | no bytes listed twice; no group spanning partitions |

**Result on every video the repository knows about:**

- 53 registered project videos;
- 5 external-validation videos;
- 7 operator uploads, hashed read-only;
- **65 candidates in total: 58 FAIL, 7 BLOCKED, 0 PASS → `BLOCKED`.**

| source family | verdicts | main reasons |
|---|---|---|
| FineBadminton High Serve (34) | 34 FAIL | research-only; 37 registered videos in total were consumed in the contact final test (`PREVIOUSLY_USED`) |
| BFMD singles (12) / doubles (7) | 19 FAIL | research-only; detector training (singles) or consumed final test (doubles) |
| BWF broadcast (2) | 2 FAIL | research-only / broadcast; `LICENSE_BLOCKED` finding |
| other external-validation videos (3) | 1 FAIL, 2 BLOCKED | `NEEDS_HUMAN_RIGHTS_REVIEW`; no declaration |
| operator uploads (7) | 2 FAIL, 5 BLOCKED | no declaration, no consent |

**Every candidate also lacks:**

- a rights declaration;
- a consent session;
- reviewers;
- an approved contract;
- a near-duplicate record;
- a partition.

**A finding from this gate.** Two operator uploads are **byte-identical** to external-validation videos:

- one is a BWF broadcast recorded as `LICENSE_BLOCKED`;
- the other is recorded as `NEEDS_HUMAN_RIGHTS_REVIEW`.

An upload record does not change a video's rights, and the gate now applies the finding to the bytes.

### 0.2 Pre-training gate (`stroke_training_gate/1`)

**Files:**

- `src/stroke_temporal/training_gate.py`
- `scripts/stroke_pretraining_gate.py`

**What it does:** it can only refuse. It does not import a model library (verified in a fresh process), reads no footage, and **creates no weights**.

**Result today: `BLOCKED`.** 13 checks: 9 BLOCKED, 1 FAIL, 2 PASS, 1 NOT_APPLICABLE.

| check | result | reason |
|---|---|---|
| rights and consent | BLOCKED | no training dataset manifest. The per-video gate is blocked anyway (§0.1) |
| annotation contract | BLOCKED | no approval record |
| reviewers | BLOCKED | 0 annotators and 0 adjudicators with stroke scopes |
| labels | BLOCKED | no annotation store |
| label quality | BLOCKED | **no owner-approved agreement minimum**. None is invented |
| class coverage | BLOCKED | **no owner-approved per-class minimums**. None is invented; proposals are in the evaluation plan |
| feature contract | PASS | `config/stroke_training.production.yaml` declares `stroke_temporal_features/1`, 31 × 104, offline, 9 classes |
| training config | **FAIL** | the config is reproducible (seed, deterministic algorithms, match split, never selects on test), but **it points at `data/stroke_production/manifests/split_assignment.json`, the old BFMD split**, not an approved dataset manifest. Running it as-is would train on licence-blocked footage |
| partitions / duplicates and leakage / provenance | BLOCKED | no dataset manifest |
| baseline reference | PASS | the served 12-class model's recorded numbers, **a reference scored by name only** |
| nine-class baseline | NOT_APPLICABLE | none exists. The 12-class model is **not** presented as one |

**The gate is not vacuous** (`tests/test_stroke_readiness_gates.py` test 13). With a complete synthetic record set (declarations, consent, an approved contract, three authorised people, a sandbox store with resolved labels for all nine classes, approved minimums, and a config pointing at the manifest), it returns `READY_FOR_TRAINING`.

**It refuses again** when any one of these is perturbed:

- a class falls below its minimum;
- agreement falls below the minimum;
- the store no longer matches the manifest.

## 1. Sources

| source | what it holds | licence / rights | usable for |
|---|---|---|---|
| **BFMD singles** (12 matches) | 11,301 annotated hits (`annotations/hit_inferred/`) | research only, non-commercial, no redistribution; the video belongs to BWF TV → **LICENSE_BLOCKED for production** (`reports/bfmd_rights_assessment.md`) | development diagnostics only. It trained the served stroke and contact models (registry: `DETECTOR_TRAINING`) |
| BFMD doubles (7 videos) | contact `hit` timelines, **no stroke types** | as above | none for strokes. 30 contact units were consumed as a final test and 31 are development |
| ShuttleSet22 | 52,356 shot annotations, including long and short serves | annotations MIT; **no video in the repo** (the extracted folder is 0 bytes) | nothing: a label without media cannot build a 31-frame window |
| FineBadminton-20K High Serve | 235 human-marked **contact frames** on High Serve clips (`data/annotations/high_serve_contact/`). The stroke class comes from the source label | research broadcast footage, not rights-cleared | contact work: 181 units were **consumed** as the contact final test and 8 are development. Not a stroke-label corpus |
| external-validation videos (5) | **4** human labels: 1 UNCERTAIN, 1 Flick Serve, 2 Smash | 2 `LICENSE_BLOCKED`, 3 `NEEDS_HUMAN_RIGHTS_REVIEW` | nothing yet |
| serve-subtype review (BFMD serves) | 918 candidates, **all PENDING** | BFMD | would separate high from low serve, but only within BFMD's research scope |

**Cited from earlier audits, not re-verified this round:**

- VideoBadminton's "Short" serve is Low Serve by definition, but its clips have no frames before the contact.
- The drill corpus (Mendeley, CC BY 4.0) is 87 % YouTube-derived, and only 103 clips survive.
- The Roboflow keypoint export holds single-frame, candidate-only labels.

**BFMD class balance, nine-class names** (recounted):

| class | smash | drop | clear | drive | lift | net_shot | high_serve | flick_serve | low_serve |
|---|---|---|---|---|---|---|---|---|---|
| labels | 1,354 | 905 | 606 | 868 | 2,098 | 2,875 | **0** | 85 | **0** |

**Outside the nine,** never mapped in:

- block 919;
- serve (undifferentiated) 833;
- push 510;
- press 155;
- net_kill 93.

**Imbalance** among the non-zero classes: 2,875 / 85, about 34:1.

## 2. Grouping, leakage and separation

**Unit of independence: the match.**

- Frames of one match are near-duplicates, so splits are by match or session, never by clip. An earlier dataset audit (cited, not re-run) established an 8 / 2 / 2 match split with no video, match or event leakage.
- **A player-independent split is impossible on BFMD:** its 9 singles players form one connected component (`production-stroke-dataset` audit).

**Known duplicates:**

- `upload_84103b506e` and `upload_0e46ae10d1` are the same video.
- A content-hash index of 53 registered videos (`outputs/contact_stroke/production_readiness/registered_video_hashes.json`) catches renamed copies of used footage.

**Consumed data** (data-usage registry, chain verified):

- BFMD doubles: 30 units `CONSUMED_FINAL_TEST`;
- High Serve: 181 units `CONSUMED_FINAL_TEST`;
- BFMD singles: 12 matches `DETECTOR_TRAINING`;
- development: 31 BFMD doubles units and 8 High Serve units (39 in total, across four registry entries).

**None of these may be a stroke final test**, and none may tune a threshold that will be judged on them.

## 3. Checkpoint provenance

| checkpoint | trained on | status |
|---|---|---|
| `BFMD_offline_tcn.pt` (`cb4b12b2…`) | BFMD singles, 12-class, seed 20260918 | **served, REJECTED** (taxonomy and licence) |
| `BFMD_online_tcn.pt` (`8893f233…`) | the same | not served; refused by the served verifier (audit D6) |
| frozen external-validation Random Forest | BFMD-derived features | `EXPERIMENTAL_EXTERNAL_VALIDATION`, not production |
| multimodal / alternative models | BFMD | experimental only (`models/stroke_classifier/experimental/`) |
| **any nine-class checkpoint** | — | **does not exist** |

## 4. What would make training possible: the annotation plan

**Owner actions, in order:**

1. **Footage and consent.** Record or obtain first-party footage, singles and doubles, at several venues and camera positions.
   - A rights declaration must be entered by the person who obtained the footage.
   - Written consent from every player depicted.
   - The agent can write neither.
2. **People.** Register two annotators and one adjudicator: three different people, ACTIVE (`config/reviewer_registry.json`).
   - Then grant them `STROKE_ANNOTATE_PASS_1` / `_PASS_2` and `STROKE_ADJUDICATE` in the permission ledger (`STROKE_ANNOTATION_GOVERNANCE.md`).
   - A registry scope grants nothing for stroke work.
3. **Definitions.** Approve the nine definitions. `STROKE_LABEL_SPECIFICATION.json` is still `DEFINITION_PENDING_DOMAIN_APPROVAL` and does not yet cover serves.
4. **Annotation unit: one label per contact event.**
   - Each label is anchored to the event's id and presentation time, never to a free frame.
   - The label is one of the nine, or a review state: `UNCERTAIN`, `NOT_A_STROKE` or `INSUFFICIENT_EVIDENCE`. An earlier version of this line said `AMBIGUOUS`, which is a measurement state and not a review state (contract §4, §10).
   - Two blind passes, then adjudication.
   - **Serve subtype** (high, flick, low) is labelled only when the event opens a rally.
5. **Tooling.** Reuse the existing tools:
   - the nine-class manual annotation UI (port 8530), whose queue gates to 0 until rights exist;
   - the serve-subtype review app;
   - the blind external-validation app (port 8533).
   They need the contact-event anchor added, not a rebuild.
6. **Freeze and split by session:** TRAIN / DEV / HELDOUT. Record every use in the data-usage registry.
7. **Then, and only then:**
   - train on TRAIN, reusing `src/stroke/model.py` through `src/stroke_temporal/classifier.py`;
   - choose any abstention threshold on DEV, with your approval;
   - run the single HELDOUT evaluation (`STROKE_CLASSIFICATION_EVALUATION_PLAN.md`).

**How much:** these planning estimates are now the proposed, machine-readable policy `config/stroke_training_requirements.proposed.json` (`STROKE_CLASSIFICATION_EVALUATION_PLAN.md` §3.1). They bind only once approved.

| what | estimate | why |
|---|---|---|
| for evaluation | at least ~150 labelled contacts **per class** across at least 10 independent sessions | a per-class recall interval narrower than about ±0.1 under match clustering |
| for training | at least ~500 per class | the served model learned from about 600–2,900 per class |
| the binding constraint | the three serve classes | there is at most one serve per rally, so they need the most footage |
