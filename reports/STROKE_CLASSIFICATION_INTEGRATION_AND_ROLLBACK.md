# Stroke classification: integration, rollout and rollback (Phases C–E, H–J)

**For:** the project owner, and whoever operates the coach dashboard.

**Date:** 2026-10-11.

**Status: `INTEGRATED_DISABLED`.**

- **Built and tested:**
  - the hardened nine-class path, wired into the dashboard's flagged route behind its own switch;
  - the switch is **off**, and the flagged route itself is off.
- **What a coach sees:** nothing changed.
- **Not production-ready:** no nine-class model exists (every stroke abstains), no evaluation data exists, and contact detection is not validated.

## 1. What was built, and how it fits

```
contact events (existing interfaces; never re-detected)
  ├─ contact_event_detector/1 events (flagged route, temporal_contact on): CONFIRMED / CANDIDATE /
  │     REJECTED / UNVERIFIABLE, PTS time, uncertainty, shot, trajectory evidence
  └─ served contact rows (always): frame, side, index/fps time — no confirmation state
        │
        ▼  src/stroke_temporal/contact_adapter.py   stroke_contact_adapter/1
           one stroke per contact event (duplicates suppressed); REJECTED → no stroke;
           UNVERIFIABLE → ABSTAINED; every stroke PROVISIONAL; time = the contact's time or None;
           hitter identity from attribution or UNKNOWN; court = the contact's own shot court
        │
        ▼  src/stroke/feature_builder.py (UNCHANGED, fingerprinted)  → 31 × 104 tensor
        ▼  src/stroke_temporal/window_evidence.py   stroke_feature_validity/1 + stroke_window_evidence/1
           per-column "was this measured?" mask; cuts, frame gaps, timestamp gaps, frames outside the
           analysis, no reliable time, no pose at contact → not eligible; left/right swap flagged
        ▼  src/stroke_temporal/inference.py         stroke_inference_result/1
           input validation → evidence gate → UNTRAINED gate → src/stroke_temporal/classifier.py
           (reuses src/stroke/model.py) → nine probabilities in the authoritative order
        ▼  result["stroke_classification_v2"]  (labelled EXPERIMENTAL - NOT VALIDATED; never ground truth)
```

**Every stroke result carries:**

- the status: `CLASSIFIED`, `ABSTAINED`, `REJECTED_INPUT` or `ERROR`;
- the predicted class (id, name and display name), or `None`;
- the nine probabilities in the frozen order, or `None`;
- `confidence_kind: softmax_maximum` and `confidence_calibrated: false`;
- the abstention reasons;
- the model state and checkpoint hash prefix;
- the feature contract (`stroke_temporal_features/1`, 31 × 104, offline, plus the validity and window-evidence versions);
- the contact-event reference and its verification;
- the frame index and timestamp, each with its provenance;
- the hitter: the window's side, plus an identity that is attributed or UNKNOWN;
- the window-evidence summary and the provenance;
- `is_ground_truth: false`.

## 2. The switch and the dashboard

| item | state |
|---|---|
| switch | `config/stroke_classification.json`: `"enabled": false`, `checkpoint: null`, `abstain_below_confidence: null`, `contact_source: "auto"`. Environment override `STROKE_CLASSIFICATION_CONFIG` |
| fail-safe | a missing file, unreadable JSON, wrong schema, unknown key, non-boolean `enabled`, absolute or `..` checkpoint path, a threshold outside (0, 1), or an unknown contact source → **disabled** (`CONFIG_ERROR_FAIL_SAFE`). Read once per process |
| where it runs | only on the **flagged** route (`contact_analysis_router.run`), only when enabled. **The legacy route never runs it** (tested, including with the switch on) |
| what it changes | it adds the `stroke_classification_v2` key and nothing else. The contact, stroke, rally and events rows are byte-identical to legacy (digest tested), and a failure is contained as `LAYER_FAILED` |
| cache | the flagged cache key now includes the stroke switch (status, enabled, config fingerprint), the checkpoint sha256, and the classifier, result, adapter, feature-schema, validity, window-evidence and taxonomy versions. Enabling changes the key (tested). The legacy cache (`_analysis`, keyed on session id) is untouched and never sees the block |
| a model that cannot be served | a configured checkpoint that fails verification, such as the 12-class BFMD one, gives `model.state: LOAD_REFUSED`, and every stroke abstains with `MODEL_LOAD_REFUSED`. **The 12-class model is never served on this path** |
| display | **not rendered.** The protected view `views/contact_stroke.py` is unchanged. Showing the block needs your approval of a view change, which must keep the experimental and provisional labels |
| observability | `contact_monitoring.stroke_v2` (state, model state, contact source, counts, abstention share); `stroke_classification_v2` is included in `failed_layers` when it fails. No path, name or raw video id (tested) |

## 3. Verified on the real path

**`scripts/upload_path_verification.py`: 12 / 12 checks.**

- **The path:** a fresh upload through the dashboard's own `store_upload`, then the analysis subprocess, then the stored analysis, then the rendered coach page.
- **The sandbox:** only the storage roots were redirected; your folders were unchanged (41 files).

**The stroke checks:**

| check | result |
|---|---|
| switch off | no block, and output identical to legacy |
| switch on, legacy route | no block |
| switch on, flagged defaults (served contacts) and flagged all-on (detector events) | both `OK`; 5 strokes, **0 classified**, all provisional, never ground truth; the contact and stroke rows unchanged; no path in the block |
| abstention reasons seen | `MODEL_UNTRAINED_NO_NINE_CLASS_CHECKPOINT`; `HITTER_NOT_ASSOCIATED_UNKNOWN_SIDE` (trajectory-only contacts carry no side) |

**On stored analysis `upload_af9cbeec82`:**

- **flagged defaults:** 8 served contacts, all abstain. 7 are untrained-model abstentions; 1 is `WINDOW_ENDS_AFTER_ANALYSIS`, a window that v1 would silently have zero-filled.
- **all-on:** 3 rejected contacts are skipped, 1 unverifiable contact abstains, and 4 trajectory-only candidates have no side.

## 4. Files

**New** (all disabled or read-only):

| file | purpose |
|---|---|
| `src/stroke_temporal/window_evidence.py` | validity mask and window integrity (Phase C) |
| `src/stroke_temporal/inference.py` | typed, fail-closed inference and verified checkpoint loading (Phase D) |
| `src/stroke_temporal/contact_adapter.py` | contact events to strokes (Phase E) |
| `src/stroke_temporal/runtime_config.py` | the switch and its cache-key part (Phase H) |
| `src/stroke_temporal/evaluation.py` | the evaluation harness (Phase G) |
| `config/stroke_classification.json` | the switch, `enabled: false` |
| `scripts/stroke_training_readiness.py` | readiness, recounted from source files (Phase F) |
| `scripts/stroke_evaluation_harness.py` | `freeze` / `baseline` / `final` |
| `tests/test_stroke_classification_hardening.py` | 14 tests |
| `outputs/stroke_classification/` | `training_readiness.json`, `evaluation_protocol.json`, `baseline_recorded.json`, `rollback/` |
| `reports/STROKE_CLASSIFICATION_AUDIT.md`, `STROKE_DATA_AND_TRAINING_READINESS.md`, `STROKE_CLASSIFICATION_EVALUATION_PLAN.md`, this report | Phase J |

**Modified:**

| file | change |
|---|---|
| `streamlit_app/services/contact_analysis_router.py` | flagged path only: the stroke switch in the cache key (`_stroke_key`), the guarded layer (`_stroke_layer`), and its call. **The legacy branch is unchanged** |
| `src/contact_events/monitoring.py` | a `stroke_v2` summary when the block exists; `stroke_classification_v2` added to the failed-layer list |
| `scripts/upload_path_verification.py` | the stroke step and its 3 checks |
| `scripts/contact_stroke_tests.py` | the new test module added to the regression list |

**Unchanged and protected:**

- **Fingerprinted:** the five fingerprinted files (`feature_builder.py`, `court_frame.py`, `stroke_inference.py`, `contact_stroke_service.py`, `unified_pipeline.py`) and the multimodal input adapter.
- **Dashboard and identity:** the view, `contact_identity_service.py`, `stroke_service.py` (which carries your own uncommitted edits) and `stroke_display_taxonomy.py`.
- **Contracts:** both taxonomy files, `STROKE_LABEL_SPECIFICATION.json` and every contact configuration file.
- **Models and manifests:** both stroke checkpoints and the contact checkpoint; the frozen external-validation manifest.
- **The evidence:** `dashboard_wiring_protection.py compare r4_after stroke_after` → 59 protected files, **0 changed**; live fingerprint identical (`870a3bc8…`); manifest `OK` before and after; baseline verify exit 0; git HEAD the same.

## 5. Tests

**Focused suites, run directly with `.venv313`** (`PYTHONIOENCODING=utf-8`, the four contact overrides and the stroke override unset):

| suite | result |
|---|---|
| `tests/test_stroke_classification_hardening.py` (**new**) | **14 / 14** |
| `tests/test_temporal_stroke_classifier.py` | 35 / 35 |
| `tests/test_production_stroke_model.py` | 15 / 15 |
| `src/tests/test_stroke_checkpoint_integration.py` | 13 / 13 |
| `src/tests/test_contact_stroke_dashboard.py` | 50 / 50 |
| `tests/test_dashboard_flagged_integration.py` | 12 / 12 |
| `tests/test_contact_production_pipeline.py` | 15 / 15 |
| `tests/test_production_readiness.py` | 8 / 8 |
| `tests/test_court_identity_alignment.py` | 12 / 12 |
| `tests/test_doubles_contact_intelligence.py` | 21 / 21 |
| `tests/test_contact_inference_hardening.py` | 22 / 22 |
| `tests/test_contact_stroke_increment.py` | 29 / 29 |
| `scripts/runtime_verification.py` (fresh processes) | 10 / 10 |

**The full regression:** see §8.

**What the new tests cover:**

| area | tests |
|---|---|
| taxonomy | the nine class mappings, ids and spellings; schema and taxonomy versions |
| contract | feature order; refusal of every incompatible checkpoint (class order, taxonomy, schema, names, window, mode, pre-frames, missing or zero normaliser, pickled objects, the 12-class name, a missing file) |
| missing evidence | missing wrists, shuttle, pose and court validity, against the real builder |
| windows | short clips; frame gaps; camera cuts; timestamp gaps; unreliable time; left / right swap |
| inputs | NaN, infinity, bool and object tensors, and wrong shapes are rejected; the untrained model abstains |
| behaviour | determinism; the threshold path; recovery from errors |
| contacts | duplicate, rejected, unverifiable and prediction-only contacts; invalid timestamps; missing or attributed hitter identity; no contacts; detector requested but absent |
| configuration | fallback for every malformed case; the shipped switch is off; the cache key changes with the switch |
| dashboard | legacy unchanged; the block is isolated from the legacy route; containment of a layer failure; a refused model; monitoring |
| harness | each metric definition |
| readiness | the refusals |
| regression protection | fingerprint, manifest and protected files |
| real path | the recorded real-path check |

## 6. Rollback (tested paths)

1. **Switch off,** in seconds, with no code change:
   - `config/stroke_classification.json` → `"enabled": false` (the shipped state), or delete the file;
   - unset `STROKE_CLASSIFICATION_CONFIG`;
   - restart only the confirmed coach-dashboard process, with your approval.

   **Verify:**

   - `python -X utf8 tests/test_stroke_classification_hardening.py` test 09: the switch is off;
   - test 10: legacy is unchanged.

   With the switch off, no stroke-v2 key exists and the flagged result equals legacy. The cache key changes with the switch, so no stale experimental result can be served.
2. **Remove the wiring,** in minutes: copy `outputs/stroke_classification/rollback/contact_analysis_router.pre_stroke.py` over `streamlit_app/services/contact_analysis_router.py`.
   - The copy is **verified byte-identical** to the router as recorded by the 04:41 runtime verification (sha256 `101d0c2e4cd860d7…`).
   - The new `src/stroke_temporal` modules are then unreachable from the dashboard.
   - The `monitoring.py` addition is inert without the block.
3. **What a rollback never touches:** checkpoints, taxonomies, stored analyses, annotation stores, the data-usage registry, the frozen services, the fingerprint and the manifests.

## 7. Staged rollout (each stage needs your recorded authorisation)

| stage | entry criteria |
|---|---|
| 0 (today) | everything off |
| 1. data | the readiness checks pass: rights, consent, people, definitions, labels |
| 2. model | a nine-class checkpoint, trained on TRAIN only, that passes `verify_payload`. Any threshold is chosen on DEV with your approval |
| 3. independent evaluation | `scripts/stroke_evaluation_harness.py final` against the approved criteria |
| 4. shadow | the switch on, in a separate trial process, never the coach-facing one. Compare `stroke_v2` monitoring against legacy |
| 5. display | an approved view change that renders the block with its experimental and provisional labels, alongside or instead of the legacy names |
| 6. production | only once contact detection is also validated: until then every stroke stays provisional |

## 7a. Defects and blockers

| id | what | state |
|---|---|---|
| B1 | no rights-cleared, consented footage; no approved labels; 1 reviewer; 0 high / low serve labels | **blocks training and evaluation** (Phase F) |
| B2 | no nine-class model | follows from B1 |
| B3 | contact detection not validated; every stroke is provisional | `CONTACT_INDEPENDENT_EVALUATION.md` |
| D1 | the served model is 12-class, licence-restricted and REJECTED, but still served | unchanged: it is the legacy default, and replacing it needs B1 and B2 |
| D2 | the served loader uses `weights_only=False` | the served checkpoint **does load with `weights_only=True`** (verified), so the fix is one argument. The file is fingerprinted, so changing it needs your approval and a fingerprint re-freeze |
| D6 | the served verifier refuses the online checkpoint (pre-existing test failure) | unchanged; needs an approved change to a fingerprinted file |
| D3–D5, D7 | missing-evidence ambiguity, window integrity, left / right, inference hardening | **addressed in the new path** (sidecar modules) |

## 7b. Your decisions

1. **Footage, consent and reviewers** (Phase F §4).
2. **Approve the nine definitions,** including the serves.
3. **Acceptance criteria** for the stroke evaluation (evaluation plan §3).
4. **Whether to fix D2 and D6** in the fingerprinted served adapter. Doing so re-freezes the fingerprint and the external-validation manifest.
5. **Whether, and when, to render the experimental block** on the dashboard (stage 5).

## 8. Full regression

**`python -X utf8 scripts/contact_stroke_tests.py run`**:

- **Interpreter:** `.venv313`, Python 3.13.14. Bare `python` on this machine is the Microsoft Store stub.
- **The run:** launched once, not interrupted. It is preserved as `outputs/contact_stroke/regression_history/stroke_RUN_20261011T095100/`, with its runner log, every module's full output, `record_check.json` and `run_meta.json`.

| item | value |
|---|---|
| start → end | 2026-10-11 09:51:00 → 11:14:45 (+05:30); exit **0** |
| modules | **56 / 56 executed**: the 9 project suites, now including `test_stroke_classification_hardening` (14 / 14), plus 47 baseline modules. 0 startup crashes, 0 without a summary |
| tests | **2,864 passed, 4 failed** |
| the 4 failures | all **pre-existing**, the same tests as in the round-3 and round-4 records: `test_bfmd_contact_recall` test_24, `test_rally_segmentation` test_48, `test_stroke_inference` online-checkpoint causal-safety (audit D6), `test_stroke_model_training` test_11 |
| against the baseline | 47 modules compared, **0 new failures** |
| record check | `scripts/contact_regression_record_check.py` → **`VALID_PASS`** |
| release gate on this record | `regression_tests` PASS. The contact release state stays `INTEGRATED_DISABLED`, failing only on criteria, dataset, independent evaluation, critical defects and approval |

**Outside the regression, run directly:**

- `src/tests/test_coach_dashboard.py`: 75 / 76, test_16 **pre-existing**;
- `src/tests/test_interactive_dashboard.py`: 66 / 67, test_28 **pre-existing**.

Both are unchanged from earlier rounds.

**Configuration after the work:**

- Unchanged:
  - the route is `legacy`;
  - all five contact flags are off;
  - alignment is off;
  - hybrid identity is disabled;
  - identity mode is legacy.
- The rollout gate reads `LEGACY_ALL_OFF`, 0 violations.
- **New:** `config/stroke_classification.json`, `enabled: false`.

## 9. Readiness round (2026-10-11, later)

**Status: unchanged, `INTEGRATED_DISABLED`.**

- The experimental path is still integrated and switched off.
- **No compatible nine-class model exists.**
- **No training and no evaluation ran.**
- The data, contract, training and evaluation gates are all `BLOCKED`.

### 9.1 What changed

**New:**

| file | purpose |
|---|---|
| `src/stroke_temporal/data_readiness.py`, `scripts/stroke_data_readiness.py` | per-video data-rights gate (Phase B). Read-only by default |
| `config/stroke_annotation_contract.proposed.json`, `src/stroke_temporal/annotation_contract.py` | the **proposed** nine-class annotation contract, its validator, and the strict approval rule (Phase C) |
| `src/stroke_temporal/annotation_store.py` | two-pass, adjudicated, hash-chained label store: the back end the existing nine-class app lacks (Phase D) |
| `src/stroke_temporal/training_gate.py`, `scripts/stroke_pretraining_gate.py` | the pre-training gate. It can only refuse and creates no weights (Phase G) |
| `scripts/verify_stroke_inference_proposal.py`, `outputs/stroke_classification/proposals/` | the security-fix proposal: rollback copy, proposed file, patch, metadata, verification (Phase F). **Not applied** |
| `tests/test_stroke_readiness_gates.py` | 15 tests, added to the regression list |
| `reports/STROKE_NINE_CLASS_ANNOTATION_CONTRACT.md`, `STROKE_CLASSIFICATION_SECURITY_FIX_PROPOSAL.md` | new reports |

**Modified** (non-protected):

| file | change |
|---|---|
| `src/stroke_temporal/window_evidence.py` | Phase E. `court_frame_usable`; `COURT_SPACE_COLUMNS` (44 columns invalidated by an unusable court); blocking `COURT_GEOMETRY_INVALID`; flag `SHUTTLE_TO_WRIST_UNMEASURED_AT_CONTACT`; `unmeasured_at_contact` in every summary |
| `src/stroke_temporal/contact_adapter.py` | passes the court's usability to the window evidence |
| `scripts/stroke_evaluation_harness.py` | `final` lists every missing requirement (checkpoint, manifest, authorised data, ground truth, criteria, authorisation) with a provenance block. **The frozen protocol is unchanged** (`6a934c80…`) |
| `scripts/contact_stroke_tests.py` | the new suite added to the regression list |
| the four existing stroke reports | updated with this round |

**Unchanged and protected:**

- every fingerprint-locked file;
- `src/stroke/stroke_inference.py` (sha `2ae233b7…`; the fix is a proposal only);
- the view, the router's legacy branch, the contracts, the checkpoints and the manifests.

### 9.2 Dashboard safety (Phase J)

| check | evidence |
|---|---|
| route `legacy`, every flag off, alignment off, hybrid identity disabled | config hashes unchanged; the rollout gate reads `LEGACY_ALL_OFF` |
| experimental stroke switch off; any missing or malformed config means off | `tests/test_stroke_classification_hardening.py` test 09 (nine malformed cases); the shipped file `enabled: false` |
| legacy unchanged; no contamination of the legacy cache | hardening test 10 (digests, cache key, legacy route never carries the block); the real upload path check, 12 / 12 on a fresh upload |
| abstained strokes never shown to coaches | `tests/test_stroke_readiness_gates.py` test 15: the coach view and app never reference the experimental block. Rendering it needs a separately approved view change |

### 9.3 Tests (this round, run directly with `.venv313`)

| suite | result |
|---|---|
| `tests/test_stroke_readiness_gates.py` (**new**) | **15 / 15** |
| `tests/test_stroke_classification_hardening.py` | 14 / 14 |
| `tests/test_temporal_stroke_classifier.py` | 35 / 35 |
| `tests/test_production_stroke_model.py` | 15 / 15 |
| `tests/test_dashboard_flagged_integration.py` | 12 / 12 |
| `tests/test_contact_production_pipeline.py` | 15 / 15 |
| `tests/test_contact_inference_hardening.py` | 22 / 22 |
| `tests/test_contact_stroke_increment.py` | 29 / 29 |
| `src/tests/test_contact_stroke_dashboard.py` | 50 / 50 |
| `src/tests/test_stroke_checkpoint_integration.py` | 13 / 13 |
| `src/tests/test_stroke_inference.py` | 22 / 23, the **pre-existing** online-check failure. With the unapplied proposal loaded in memory: 23 / 23 |
| `scripts/upload_path_verification.py` (real upload → analysis → page, sandboxed) | 12 / 12 |
| `scripts/verify_stroke_inference_proposal.py` | all pass |

**The full regression:** see §9.4.

### 9.4 Full regression

**`python -X utf8 scripts/contact_stroke_tests.py run`**: launched once, not interrupted, with `python` = `.venv313` (3.13.14). It is preserved as `outputs/contact_stroke/regression_history/readiness_RUN_20261011T183904/`, with its runner log, per-module logs, `record_check.json` and `run_meta.json`.

| item | value |
|---|---|
| start → end | 2026-10-11 18:39:04 → 20:04:10 (+05:30); exit **0** |
| modules | **57 / 57 executed**: the 10 project suites, now including `test_stroke_readiness_gates` (15 / 15), plus 47 baseline modules. 0 startup crashes |
| tests | **2,879 passed, 4 failed** |
| the 4 failures | the same pre-existing tests as in every valid record since round 3: `bfmd_contact_recall` test_24, `rally_segmentation` test_48, `stroke_inference` online check, `stroke_model_training` test_11. Each is listed as failing in the 2026-10-09 baseline |
| against the baseline | 47 compared, **0 new failures** |
| verdict | `VALID_PASS`; release gate `regression_tests` PASS; contact release state `INTEGRATED_DISABLED` |

**Afterwards:**

- **Protected files:** `dashboard_wiring_protection.py compare readiness_before readiness_after` → 59 protected files, **0 changed**; fingerprint identical (`870a3bc8…`); manifest `OK` before and after; baseline verify exit 0 both times; git HEAD the same.
- **Rollout gate:** `LEGACY_ALL_OFF`, 0 violations.
- **Approvals:** none of the four approval or authorisation files exists. Nothing created one.

## 10. Annotation authorisation and data readiness round (2026-10-11 → 12)

**Status: unchanged, `INTEGRATED_DISABLED`.**

- **No one was registered, granted, or approved.**
- **No label, rights decision, consent or approval was created.**
- **Nothing was trained**, and no weights were written.
- **Every gate is `BLOCKED` on human acts:**
  - governance: `STROKE_ANNOTATION_GOVERNANCE.md`;
  - data and training: `STROKE_DATA_AND_TRAINING_READINESS.md` §A.

### 10.1 Files

**New:**

| file | purpose |
|---|---|
| `src/stroke_temporal/governance.py` | permission ledger (identity stays in the registry), effective permissions, separation of duties, chained approval logs |
| `src/stroke_temporal/rights_review.py` | human footage-rights decisions, bound to the declaration's sha256 |
| `src/stroke_temporal/annotation_readiness.py` | the ten per-video annotation steps, and `build_manifest` (refuses unless all pass) |
| `src/stroke_temporal/training_entry.py` | `guarded_training`: the gate runs first; `train_fn` is never called when blocked |
| `scripts/stroke_annotation_governance.py` | read-only `status`; the owner's recorded acts, each refused without `--confirm` |
| `config/stroke_training_requirements.proposed.json` | the minimum requirements as a machine-readable policy (`902471df…`, PROPOSED) |
| `outputs/stroke_classification/proposals/stroke_training.production.{current,proposed}.yaml`, `.patch`, `training_config_proposal_meta.json` | the training-config change: proposed, **not applied** |
| `tests/test_stroke_annotation_governance.py`, `tests/stroke_governance_fixtures.py` | 20 tests; shared synthetic fixtures |
| `reports/STROKE_ANNOTATION_GOVERNANCE.md` | new report |

**The command line is deliberately not named `stroke_governance.py`.** A top-level `stroke_governance/` package already exists, and `scripts/` sits ahead of the repository root on the test runners' `sys.path`, so that name would shadow the package. A test guards this.

**Modified** (non-protected):

| file | change |
|---|---|
| `src/stroke_temporal/annotation_contract.py` | approval via the governance log; an incomplete window must be `INSUFFICIENT_EVIDENCE` |
| `src/stroke_temporal/annotation_store.py` | ledger permissions instead of registry scopes; a broken chain refuses before any rule runs; `export_guide_schema` (with `annotation_timestamp`, and null reasons in the guide's vocabulary) |
| `src/stroke_temporal/data_readiness.py` | new `rights_review` check; reviewers checked against the ledger; documentary `NEEDS_HUMAN_RIGHTS_REVIEW` lifted only by a current `RIGHTS_CLEARED` decision, `LICENSE_BLOCKED` never |
| `src/stroke_temporal/training_gate.py` | version 2: approved policy enforced clause by clause (including HELDOUT minimums, independent sessions, agreement on the named partition, every listed contact labelled); manifest approved and not stale; provenance hashes; prior-use and near-duplicate findings FAIL |
| `config/stroke_annotation_contract.proposed.json` | `1f37f32f…` → `71296055…`, still PROPOSED. Four corrections (contract report §11); the nine classes are unchanged |
| `tests/test_stroke_readiness_gates.py` | moved onto the governance fixtures; one test for the incomplete-window rule |
| `scripts/contact_stroke_tests.py` | the new module added to the regression list |
| the stroke reports | the contract report (§9 guide comparison, §10 decision record, §11), data readiness (§A), the evaluation plan (§3.1), this section |

**Unchanged and protected:**

- every fingerprint-locked file;
- `src/stroke/stroke_inference.py` (`2ae233b7…`; the security fix stays a proposal);
- the frozen external-validation manifest;
- the checkpoints;
- `config/unified_pipeline.yaml`;
- `config/stroke_training.production.yaml` (`4e8d99c5…`, **not repointed**);
- `config/reviewer_registry.json`;
- `streamlit_app/services/stroke_service.py`.

### 10.2 Tests (run directly with `.venv313`)

| suite | result |
|---|---|
| `tests/test_stroke_annotation_governance.py` (**new**) | **20 / 20** |
| `tests/test_stroke_readiness_gates.py` | 15 / 15 |
| `tests/test_stroke_classification_hardening.py` | 14 / 14 |
| `src/tests/test_stroke_governance.py` (the older `stroke_governance` package) | 33 / 33 |
| `tests/test_temporal_stroke_classifier.py`, `test_production_stroke_model.py`, `test_dashboard_flagged_integration.py`, `test_contact_production_pipeline.py`, `test_contact_inference_hardening.py`, `test_contact_stroke_increment.py` | 35, 15, 12, 15, 22, 29: all pass |
| `src/tests/test_contact_stroke_dashboard.py`, `test_stroke_checkpoint_integration.py`, `test_stroke_annotation_spec.py`, `tests/test_manual_annotation.py` | 50, 13, 50, 26: all pass |
| `src/tests/test_stroke_inference.py` | 22 / 23, the **pre-existing** online-check failure |

### 10.3 Full regression

**`python -X utf8 scripts/contact_stroke_tests.py run`:** launched once, not interrupted, `python` = `.venv313` (3.13.14). It is preserved as `outputs/contact_stroke/regression_history/governance_RUN_20261011T233911/` (runner log, per-module logs, `record_check.json`, `run_meta.json`; `CURRENT_RUN` and `INDEX.json` updated).

| item | value |
|---|---|
| start → end | 2026-10-11 23:39:12 → 2026-10-12 01:00:40 (+05:30); exit **0** |
| modules | **58 / 58 executed**: the 11 project suites, now including `test_stroke_annotation_governance` (20 / 20), plus 47 baseline modules. 0 startup crashes |
| tests | **2,899 passed, 4 failed** (2,879 + 20 new) |
| the 4 failures | the same pre-existing tests as in every valid record since round 3: `bfmd_contact_recall` test_24, `rally_segmentation` test_48, `stroke_inference` online check, `stroke_model_training` test_11 |
| against the baseline | 47 compared, **0 new failures** |
| record check | `VALID_PASS`; release gate `regression_tests` PASS, release state `INTEGRATED_DISABLED`. The known-invalid control record `r4_INVALID_20261011T0417` FAILS, as it must |

**After the regression, three behaviour-neutral edits:**

- one missing space in `annotation_store.py`;
- an unused import removed from each of `annotation_readiness.py` and `data_readiness.py`;
- an unused `numpy` import removed from `tests/test_stroke_readiness_gates.py`.

The governance (20 / 20), readiness (15 / 15) and hardening (14 / 14) modules were re-run on the final bytes, as scripts and under pytest.

### 10.4 Production safety, measured afterwards

| check | result |
|---|---|
| protected files | `dashboard_wiring_protection.py compare governance_before governance_after` → 59 compared, **0 changed**; also `readiness_after` → `governance_before`: 0 changed, so nothing protected moved this round |
| fingerprint and manifest | `870a3bc8…` identical; frozen manifest `OK` before and after; baseline verify exit 0; git HEAD the same |
| rollout gate | `LEGACY_ALL_OFF`, 0 violations: route legacy, every contact flag off, court alignment off, hybrid identity disabled |
| experimental stroke switch | `config/stroke_classification.json` `enabled: false` (`89a33923…`, unchanged) |
| coach-visible output | none: the coach view never references the experimental block (readiness test 15) |
| release gates | `INTEGRATED_DISABLED`. Failing only on owner acts: criteria, rights-cleared data, independent evaluation, singles / doubles documentation, critical defects, human approval |
| governance records | none exists: no permission ledger, no contract / requirements / dataset approval, no rights decision, no manifest |

## 11. Owner policy decisions round (2026-10-12)

**Status: unchanged, `INTEGRATED_DISABLED`.**

- **No person, permission, consent, rights decision, label, approval or freeze was created.**
- **Nothing was trained or calibrated.**
- **No production flag changed,** and the experimental dashboard stays off.
- **No fingerprint-locked file was modified.**

What was implemented, and what still needs a person: `STROKE_ANNOTATION_GOVERNANCE.md` §9.

### 11.1 Files

**New:**

| file | purpose |
|---|---|
| `src/stroke_temporal/heldout_freeze.py` | the approval record that freezes acceptance criteria and minimums before held-out labelling; timestamp checks against it |
| `src/stroke_temporal/audit_anchor.py` | head hashes of every audit log, kept outside the working copy; read-only verification |
| `config/stroke_acceptance_criteria.proposed.json` | the acceptance criteria (`fcc01c52…`, PROPOSED), with the owner's two values left null |
| `outputs/stroke_classification/rollback/owner_policy_20261012/` | byte-exact copies of the 26 pre-existing files this round modified; `SNAPSHOT.json` lists their hashes, plus the files created and the files moved |

**Modified** (none protected):

- `governance.py`: reserved `PROJECT_OWNER`, grants validated when used, a non-recursive grantor check, anchoring.
- `rights_review.py`: `footage_rights_review/2`, adding invalidation and licence blocks that stand.
- `annotation_contract.py`: term mapping, blinding attestation, the canonical-id check.
- `annotation_store.py`: mapping at input, the held-out guard, anchoring, `resolved_via`.
- `annotation_readiness.py`: step 11.
- `training_gate.py`: the `heldout_freeze` check, the agreement-method check, provenance.
- `data_readiness.py`: freeze paths; invalidated decisions block.
- `dataset.py`: two-pass resolution required.
- `streamlit_app/services/manual_stroke_annotation_service.py`: the single-pass export refuses; the reserved id is never a reviewer.
- `scripts/stroke_evaluation_harness.py`: criteria via the freeze; authorisation as a governed approval.
- `scripts/stroke_annotation_governance.py`: `freeze-heldout`, `authorise-evaluation`, `invalidate-rights-decision`, `verify-anchors`.
- The configs:
  - the contract `71296055…` → `2df5f6e1…`;
  - the policy `902471df…` → `d77fc42b…`.

  Both stay PROPOSED.
- `docs/STROKE_ANNOTATION_GUIDE.md`, reconciled with the contract.
- The tests (§11.2) and the five stroke reports.

**Moved** (test pollution, not deleted): `data/production/manifest/{train,val,test}.jsonl` → the rollback folder's `quarantined_test_pollution/`. See `STROKE_DATA_AND_TRAINING_READINESS.md` §B.5.

**Rollback:**

1. Copy each file under `files/` back over its path.
2. Delete the four created files.
3. Move the quarantined files back only if you want the synthetic rows restored. They were test output, so that is not recommended.

The served path is unaffected either way: none of these files is on it.

### 11.2 Tests

**New and changed:**

| suite | result | what changed |
|---|---|---|
| `tests/test_stroke_annotation_governance.py` | **28 / 28** | tests 21–28 new (decisions 1–7); 13, 17, 19 extended |
| `tests/test_stroke_readiness_gates.py` | 15 / 15 | 13 freezes before labelling; 14 proves the old `approved_by` files count for nothing |
| `tests/test_manual_annotation.py` | 26 / 26 | 05, 10, 12, 22: a row passing the four checks is now refused **only** as `SINGLE_PASS_IS_NOT_FINAL`, and each test still tells the refusal reasons apart (owner decision 2) |
| `tests/test_temporal_stroke_classifier.py` | 35 / 35 | the fixture carries two-pass resolution; test 11 adds five single-pass variants that must be refused |
| `tests/test_serve_collection.py` | 20 / 20 | splits go to a temporary folder; asserts none in the real folder |
| `src/tests/test_stroke_governance.py` (older package) | 33 / 33 | unchanged |

**Mutation check:** seven of the new safeguards were disabled in memory, one at a time:

- blinding;
- term mapping;
- grant validation;
- the reserved name;
- licence-block persistence;
- freeze timestamps;
- rewrite detection.

**Each time, the matching test failed.**

**Other suites run directly** (`.venv313`): all pass except the known ones.

| suite | result |
|---|---|
| contact detector temporal, contact recall, detector instrumentation | 20, 20, 19: pass |
| identity GT regression, temporal resolution | 6, 21: pass |
| contact inference hardening, footage rights gate, serve annotation gate, Roboflow batch, video acquisition | 22, 93, 20, 24, 137: pass |
| production stroke model, dashboard flagged integration, contact production pipeline, contact-stroke increment | 15, 12, 15, 29: pass |
| contact-stroke dashboard, checkpoint integration, annotation spec, phase 5C serve scale | 50, 13, 50, 409: pass |
| `src/tests/test_stroke_inference.py` | 22 / 23, the pre-existing online-check failure |
| `src/tests/test_stroke_model_training.py` | 70 / 71, the pre-existing test_11 |
| `src/tests/test_governance_readiness.py` | 33 / 34. `test_the_dataset_freeze_is_not_advanced` fails because `STROKE_DATASET_FREEZE_MANIFEST.json` (digest frozen 2026-09-10) no longer matches its live recomputation. **Pre-existing:** it already failed in the full-suite records of 2026-10-07 and 2026-10-08, before this work. It is not in the contact/stroke regression list. Not caused or touched by this round |

### 11.3 Full regression

**`python -X utf8 scripts/contact_stroke_tests.py run`:** launched once, not interrupted, `python` = `.venv313`. Preserved as `outputs/contact_stroke/regression_history/policy_RUN_20261012T074500/`; `CURRENT_RUN` and `INDEX.json` were updated.

| item | value |
|---|---|
| start → end | 2026-10-12 07:45:00 → 09:07:56 (+05:30); exit **0** |
| modules | **58 / 58 executed**, 0 startup crashes |
| tests | **2,907 passed, 4 failed** (2,899 last run + 8 new governance tests) |
| the 4 failures | the same pre-existing four: `bfmd_contact_recall` test_24, `rally_segmentation` test_48, `stroke_inference` online check, `stroke_model_training` test_11 |
| against the latest valid baseline | 47 compared, **0 new failures** |
| record check | `VALID_PASS`; release gate `regression_tests` PASS, release state `INTEGRATED_DISABLED`; the control record `r4_INVALID_20261011T0417` FAILS, as it must |
| after the run | no split file in `data/production/manifest/` (only the real `production_manifest.jsonl`) |

### 11.4 Production safety, measured afterwards

| check | result |
|---|---|
| protected files | `compare governance_after policy_before`: 59 compared, 0 changed (nothing protected moved this round). `compare policy_before policy_after`: 0 changed (the regression changed nothing protected) |
| fingerprint and manifest | `870a3bc8…` identical; frozen external-validation manifest `OK` before and after; git HEAD the same |
| configs | `config/stroke_classification.json` `89a33923…` (`enabled: false`); `config/stroke_training.production.yaml` `4e8d99c5…` (not repointed); `config/unified_pipeline.yaml` `26c3bd09…`; `src/stroke/stroke_inference.py` `2ae233b7…`: all unchanged |
| rollout gate | `LEGACY_ALL_OFF`, 0 violations: route legacy, all contact flags off, court alignment off, hybrid identity disabled |
| release gates | `INTEGRATED_DISABLED`. Failing only on owner acts: criteria, rights-cleared data, independent evaluation, singles / doubles documentation, critical defects, human approval |
| governance records | none of the seven approval / ledger / decision logs exists; no manifest; no real label store; the real anchor folder was never created |

## 12. Production-readiness round (2026-10-12, later)

**Status: unchanged, `INTEGRATED_DISABLED`.**

- Nothing was trained, calibrated, approved, frozen, granted or decided.
- No flag or production config changed.
- No fingerprint-locked file was modified.

The full account: `STROKE_PRODUCTION_READINESS_IMPLEMENTATION.md`.

### 12.1 Files

**New:**

| file | purpose |
|---|---|
| `src/stroke_temporal/acceptance_criteria.py` | strict validation of `stroke_acceptance_criteria/2`: PROPOSED → VALID → FROZEN; the owner's two values recorded only by `PROJECT_OWNER` |
| `scripts/stroke_readiness_baseline.py` | the before/after baseline (git, flags, configs, fingerprints, protected hashes, regression record, rollback locations); refuses to overwrite |
| `scripts/stroke_rollback_snapshot.py` | byte-exact backup with sha256, reason and time into a NEW rollback folder; refuses duplicates |
| `scripts/stroke_readiness_diagnostic.py` | read-only: why the legacy freeze is stale, what the proposed training config would still fail |
| `scripts/stroke_governance_mutation_check.py` | 15 safeguards disabled in memory, one at a time |
| `tests/test_stroke_production_readiness.py` | 12 tests |
| `outputs/stroke_classification/rollback/production_readiness_20261012/` | 15 backups, `SNAPSHOT.json` (now also listing the 11 files the change created) and `QUARANTINE_DISPOSITION.json` |

**Modified** (each backed up first; none protected):

- `tests/test_serve_collection.py`: the real-manifest guard; tests 21–23.
- `streamlit_app/services/stroke_model_training_service.py`: `differing_fields`, and the pure helpers `freeze_field_differences` / `split_changes`.
- `src/stroke_temporal/heldout_freeze.py`: criteria via the validator.
- `scripts/stroke_evaluation_harness.py`: `ACCEPTANCE_CRITERIA_INVALID:…`.
- `scripts/stroke_annotation_governance.py`: `criteria-check`, `set-acceptance-values`.
- `tests/stroke_governance_fixtures.py`, `tests/test_stroke_annotation_governance.py`, `tests/test_stroke_readiness_gates.py`.
- `config/stroke_acceptance_criteria.proposed.json`: v2, `49422434…`, still PROPOSED.
- `scripts/contact_stroke_tests.py`: the NEW list.
- The four stroke reports.

**Change-control exception:**

- `tests/test_stroke_readiness_gates.py` was backed up after its one-line edit, not before.
- The stored copy is the pre-edit text reconstructed by removing that line. A note in the folder records this.

**A regression caused and fixed within the round:**

- A first version of the diagnostic called `split_manifest(` inside `stroke_model_training_service.py`.
- That broke the guard `test_09`. The call was moved into `scripts/stroke_readiness_diagnostic.py`.
- The service suite is back to 70 / 71, the pre-existing test_11.

### 12.2 Tests

| suite | result |
|---|---|
| `tests/test_stroke_production_readiness.py` | **12 / 12** (new) |
| `tests/test_serve_collection.py` | **23 / 23** (21–23 new) |
| `tests/test_stroke_annotation_governance.py` | 28 / 28 |
| `tests/test_stroke_readiness_gates.py` | 15 / 15 |
| `src/tests/test_stroke_model_training.py` | 70 / 71, the pre-existing test_11 (`FREEZE_MANIFEST_STALE`, §C of the data report) |
| mutation check | **15 / 15 killed** (`outputs/stroke_classification/mutation_check.json`, rerun after the final code) |

### 12.3 Full regression

**`python -X utf8 scripts/contact_stroke_tests.py run`:** launched once, not interrupted. Preserved as `outputs/contact_stroke/regression_history/prodready_RUN_20261012T100159/`; `CURRENT_RUN` and `INDEX.json` were updated.

| item | value |
|---|---|
| start → end | 2026-10-12 10:01:59 → 11:26:47 (+05:30); exit **0** |
| modules | **59 / 59 executed**, 0 startup crashes |
| tests | **2,922 passed, 4 failed** (2,907 last run + 15 new) |
| the 4 failures | the same pre-existing four: `bfmd_contact_recall` test_24, `rally_segmentation` test_48, `stroke_inference` online check, `stroke_model_training` test_11 |
| against the latest valid baseline | 47 compared, **0 new failures** |
| record check | `VALID_PASS`; release gate `regression_tests` PASS; the control `r4_INVALID_20261011T0417` FAILS, as it must |
| after the run | `data/production/manifest/` holds only `production_manifest.jsonl` (`5adea1b1…`, unchanged) |

### 12.4 Production safety, measured afterwards

| check | result |
|---|---|
| protected files | `compare prodready_before prodready_after`: 59 compared, **0 changed**; live fingerprint identical; manifest verify `OK`, `OK`; git HEAD the same |
| configs | `config/stroke_classification.json` `89a33923…`; `config/stroke_training.production.yaml` `4e8d99c5…`; `config/unified_pipeline.yaml` `26c3bd09…`; `src/stroke/stroke_inference.py` `2ae233b7…`: all unchanged |
| rollout gate | `LEGACY_ALL_OFF`, 0 violations |
| release gates | `INTEGRATED_DISABLED`; failing only on owner acts |
| baselines | `before_production_readiness_20261012` vs `after_…`: differences only in the criteria file (v2), the regression record, the new rollback folder and git counts |
| audit anchors | `verify-anchors` `OK`; all eight logs absent, 0 journal entries |
