# Stroke classification: production-readiness implementation report

**Round:** 2026-10-12. **Final status: `INTEGRATED_DISABLED`** (unchanged).

Nothing was trained, calibrated, approved, frozen, granted, decided or activated. Every number below comes from a command, test or record named next to it.

**State legend:**

- **IMPLEMENTED**: code exists and runs.
- **TESTED**: a test proves it.
- **PROPOSED**: written, awaiting the owner.
- **BLOCKED**: a prerequisite is missing.
- **APPROVED**: an approval record exists. None exists.

## 1. Baseline and rollback locations

| item | location |
|---|---|
| baseline before any edit | `outputs/stroke_classification/baselines/before_production_readiness_20261012.json` (`scripts/stroke_readiness_baseline.py`, which refuses to overwrite) |
| baseline after | `outputs/stroke_classification/baselines/after_production_readiness_20261012.json` |
| byte-exact backups | `outputs/stroke_classification/rollback/production_readiness_20261012/files/`: 15 files, each with sha256, size, reason and time in `SNAPSHOT.json`. Earlier rollback folders were not touched |
| files the change created | `SNAPSHOT.json` → `created_by_the_change`: 11 entries; to roll back, delete them |
| protected-state captures | `outputs/contact_stroke/dashboard_wiring/protected_prodready_before.json`, `…_after.json` |
| regression record | `outputs/contact_stroke/regression_history/prodready_RUN_20261012T100159/` |

**Change-control exception:**

- `tests/test_stroke_readiness_gates.py` was backed up after its one-line edit.
- The stored copy is the pre-edit text, reconstructed by removing that line, with a note in the folder.

## 2. Files changed and why

**New:**

| file | why |
|---|---|
| `src/stroke_temporal/acceptance_criteria.py` | the criteria had no validator; now `PROPOSED / VALID / FROZEN` with strict checks (§8) |
| `scripts/stroke_readiness_baseline.py`, `scripts/stroke_rollback_snapshot.py` | baseline and backup tooling (§1, §13) |
| `scripts/stroke_readiness_diagnostic.py` | read-only evidence for §4, §7 and §9 → `outputs/stroke_classification/readiness_diagnostic.json` |
| `scripts/stroke_governance_mutation_check.py` | §5 → `outputs/stroke_classification/mutation_check.json` |
| `tests/test_stroke_production_readiness.py` | 12 tests |

**Modified (all backed up first):**

| file | why |
|---|---|
| `tests/test_serve_collection.py` | the contamination fix (§3) |
| `streamlit_app/services/stroke_model_training_service.py` | `differing_fields` and two pure helpers (§4). Verdicts unchanged |
| `src/stroke_temporal/heldout_freeze.py` | the freeze now refuses criteria that fail validation |
| `scripts/stroke_evaluation_harness.py` | it reports `ACCEPTANCE_CRITERIA_INVALID:…` |
| `scripts/stroke_annotation_governance.py` | new commands `criteria-check` and `set-acceptance-values` (owner only, `--confirm`) |
| `config/stroke_acceptance_criteria.proposed.json` | rewritten as v2, `49422434…`; owner values null |
| `tests/stroke_governance_fixtures.py`, `tests/test_stroke_annotation_governance.py`, `tests/test_stroke_readiness_gates.py` | fixtures aligned to the strict criteria |
| `scripts/contact_stroke_tests.py` | the new suite in the regression list |
| four stroke reports | integration §12, data §C, contract §13, evaluation plan §3.3 |

## 3. Manifest-contamination fix and hash verification

**Defect:** `tests/test_serve_collection.py` test_20 wrote two synthetic rows into the real `data/production/manifest/train.jsonl`. Those files sit quarantined in the earlier rollback folder.

**Fix:**

- `integrate_with` sends the integrator to a temporary folder.
- It asserts the real folder is unchanged, before and after.
- Tests 21–23 prove three things:
  - the success path;
  - the failure path;
  - that the guard notices a change.

**Verified:**

| check | result |
|---|---|
| `tests/test_serve_collection.py` | **23 / 23** |
| `data/production/manifest/` after the full regression | only `production_manifest.jsonl`, `5adea1b1…`, unchanged |
| mutation "production-manifest isolation removed" | killed by test_21 |
| quarantined files | `QUARANTINE_DISPOSITION.json`. Rows 2 / 0 / 0, all synthetic fixtures. **KEEP QUARANTINED**; deleting them is the owner's call |

## 4. Root cause and disposition of the freeze test

**Four tests fail because the real legacy freeze no longer matches a live recomputation:**

- `governance_readiness`;
- `stroke_model_training` test_11;
- `final_freeze_gate` test_19;
- `governance_persistence`.

The freeze is `STROKE_DATASET_FREEZE_MANIFEST.json`: stored digest `8ce05034…`, live `b107ea84…`.

**Root cause** (`readiness_diagnostic.json` → `legacy_dataset_freeze`):

- **The differing fields** are `checksums.split_plan`, `train_groups` and `test_groups`.
- **Three sessions were added:** `upload_84103b506e`, `upload_85833c4c32` and `upload_fbc41c248c`.
- **Four sessions moved partition.** One moved TRAIN → TEST: `upload_b44dd2375c`.
- **The cause** is the split method `ORDERED_MODULO_5_OVER_SORTED_PARTITION_KEYS`. It reshuffles existing sessions whenever one is added.

**Disposition:**

- The freeze check is correct. Training stays blocked with `FREEZE_MANIFEST_STALE`.
- No leakage occurred: 0 eligible rows, nothing trained.
- The four tests encode the expectation that no session is added after 2026-09-10. They were **left failing, not weakened**.
- **Re-freeze, a stable split method, or retiring the legacy freeze is an owner decision** (§13).

## 5. Governance and authorisation test results

| evidence | result |
|---|---|
| role × action matrix (production-readiness test 07): 5 actions × 11 actors, including unregistered, inactive and `PROJECT_OWNER` | exactly the permitted **7 of 55** succeed |
| `tests/test_stroke_annotation_governance.py` | 28 / 28 |
| `tests/test_stroke_readiness_gates.py` | 15 / 15 |
| `tests/test_stroke_production_readiness.py` | 12 / 12 |
| mutation check (rerun on the final code) | **15 / 15 killed**, 0 survived |

The governance report's §10 lists each control with its test.

## 6. Audit-anchor verification results and limitations

**`scripts/stroke_annotation_governance.py verify-anchors`, run after the regression:** status `OK`.

- The journal chain is `OK`, with **0 entries**.
- All eight logs are `ABSENT`, each with chain `OK`: the permission ledger, five approval logs, the rights-review log and the two-pass label store. **No real governance record exists.**

**Limitations** (governance report §7):

- The anchor sits on the same machine, under the same account. It makes accidents visible; it is not proof.
- There are no signatures, so `PROJECT_OWNER` is unauthenticated.
- Clocks are local.
- There is no file lock.

**Stronger assurance:** set `BADMINTON_AUDIT_ANCHOR_DIR` to storage the repository's users cannot write.

## 7. Dataset identity, provenance and readiness

**Status: BLOCKED.** Source: `readiness_diagnostic.json`.

**The live training config** points at `data/stroke_production/manifests/split_assignment.json`:

- **What it is:** BFMD singles hit annotations, 8 / 2 / 2 matches.
- **Licence:** BWF broadcast, research-only, `LICENSE_BLOCKED` for production.
- **Coverage:** `high_serve` and `low_serve` have **0** examples.
- **Labelling:** no two-pass labelling.
- **Verdict:** `usable_for_nine_class_production_training: false`.

**The proposed config** is `outputs/stroke_classification/proposals/stroke_training.production.proposed.yaml`, **not applied**.

- It points at a manifest that does not exist yet.
- Applied to a temporary copy, its `training_config` check passes, but the gate stays BLOCKED on 11 conditions.

**The per-video data gate** has 65 candidates: 58 FAIL and 7 BLOCKED.

## 8. Contract and acceptance-policy status

| document | sha256 | state |
|---|---|---|
| annotation contract `nine_class_annotation_contract/1` | `2df5f6e1…` | PROPOSED, NOT_APPROVED |
| data-minimums policy | `d77fc42b…` | PROPOSED, NOT_APPROVED (500 / 60 / 150 per class, 10 sessions, 80 % agreement) |
| acceptance criteria `stroke_acceptance_criteria/2` | `49422434…` | **PROPOSED** |

**The acceptance criteria** (`criteria-check`):

- Two owner values are missing: `per_class_recall.floor` and `abstention_rate.ceiling`.
- Both are hard gates.
- The validator refuses:
  - a floor outside (0, 1);
  - a ceiling outside [0, 1);
  - minimums that contradict the policy;
  - any write by anyone but `PROJECT_OWNER`.

**No value was invented.**

## 9. Training and evaluation status

**BLOCKED; neither was attempted.**

**Guarded training:**

- It refused before any data was loaded.
- `train_fn_called: false`, `weights_written: false`.
- Eight conditions failed:
  - rights and consent;
  - contract;
  - reviewers;
  - requirements;
  - dataset manifest;
  - labels;
  - label quality;
  - class coverage.

**The held-out evaluation harness** exited 2, BLOCKED:

- no nine-class checkpoint;
- no frozen evaluation manifest;
- no authorised data;
- no ground truth;
- invalid criteria;
- no held-out freeze;
- no authorisation to consume the held-out set.

## 10. Regression comparison against the latest valid baseline

| item | value |
|---|---|
| record | `prodready_RUN_20261012T100159`: 10:01:59 → 11:26:47, exit 0, launched once, not interrupted |
| modules | **59 / 59** executed |
| tests | **2,922 passed / 4 failed** (previous valid record `policy_RUN_20261012T074500`: 2,907 / 4; +15 new tests) |
| failures | the same pre-existing four (`bfmd_contact_recall` test_24, `rally_segmentation` test_48, `stroke_inference` online check, `stroke_model_training` test_11) |
| new failures | **0** (47 modules compared) |
| record check | `VALID_PASS`; the control `r4_INVALID_20261011T0417` → `INVALID_INCOMPLETE`, as it must |

**One regression this round caused itself, and fixed before the full run:**

- The diagnostic first called `split_manifest(` inside the training service.
- That broke `test_09`, which forbids the service from regenerating a split.
- The call was moved into the diagnostic script.

## 11. Protected-file and fingerprint verification

| check | result |
|---|---|
| `dashboard_wiring_protection.py compare prodready_before prodready_after` | 59 protected files, **0 changed**; authorised files unchanged; git HEAD the same |
| live stroke fingerprint | `870a3bc8…`, identical to the frozen manifest; manifest verify `OK` |
| configs | `config/stroke_classification.json` `89a33923…`, `config/stroke_training.production.yaml` `4e8d99c5…`, `config/unified_pipeline.yaml` `26c3bd09…`, `src/stroke/stroke_inference.py` `2ae233b7…`: unchanged |

## 12. Dashboard flags and active route

| flag | value |
|---|---|
| rollout live state | **`LEGACY_ALL_OFF`**, 0 violations (`scripts/contact_rollout_gate.py`) |
| `dashboard_route_flagged` and the six contact flags | all `false` |
| `stroke_classification` `enabled` | `false` |
| release state | `INTEGRATED_DISABLED` (`scripts/contact_release_gates.py`) |

## 13. Remaining owner decisions

1. **Register people.** An approving authority, a `DATASET_RIGHTS_REVIEW` holder, two annotators and a separate adjudicator. Grant their roles in the ledger.
2. **Approve or amend:**
   - the annotation contract (`2df5f6e1…`);
   - the data-minimums policy (`d77fc42b…`).
3. **Record the two acceptance values:**

   ```
   scripts/stroke_annotation_governance.py set-acceptance-values --recall-floor <f> --abstention-ceiling <c> --criteria-version <v> --authorised-by PROJECT_OWNER --reference <ref> --confirm
   ```
4. **Freeze the held-out criteria and minimums before any held-out labelling** (`freeze-heldout`).
5. **Provide first-party footage** with:
   - a rights declaration;
   - participant consent;
   - a `RIGHTS_CLEARED` decision per video.

   There are 0 such videos today.
6. **Decide the legacy freeze:** re-freeze, adopt a split method that is stable under addition, or retire it.
7. **Decide the quarantined synthetic rows:** keep them, or delete them.

## 14. Exact next safe action

**Step 1 (§13.1): register the approving authority and the rights reviewer.** Each must be registered by the owner, as people, in the reviewer registry. Then grant their roles in the permission ledger.

Everything else waits on that, and no tool here performs it for you. `scripts/stroke_annotation_governance.py status` shows the result. It should then report the first two governance blockers as cleared, and nothing else as changed.

---

## Correction (2026-10-12, later): the §3 folder guard

**§3 overstated the guard.**

- `integrate_with` compared the real `data/production/manifest/` folder by **size and modification time**.
- Test 23 asserted that this "fast" state catches any write. **It does not.** A same-size rewrite inside one filesystem timestamp tick keeps both values: 343 of 500 times in a measured loop on this machine.
- The test had passed earlier runs by timing luck. It failed in the doubles round-2 regression (`doubles2_RUN_20261012T143701`, recorded as `VALID_FAIL`).

**Fixed:**

- `integrate_with` now compares **sha256** before and after, as tests 21 and 22 already did. The manifest is 101 MB, about 0.2 s per hash.
- Test 23 proves the guard end to end: a stand-in folder is edited to the **same size and the same mtime**, and `integrate_with` must refuse.
  - Unmutated: 20 / 20 pass.
  - With the guard reverted to the fast state: 0 / 20.
- The backup is in `outputs/stroke_classification/rollback/doubles_stroke_round2_20261012/`.

**No real file was affected at any point:** `production_manifest.jsonl` is still `5adea1b1…`, the only file in the folder.
