# Four-player classifier reuse: loader hardening, rights review and ablation readiness

**Date:** 2026-10-26 (second round of the day; follows `FOUR_PLAYER_CHECKPOINT_SAFETY_AND_ABLATION.md`).

**Outcome:**

- Two loader fixes are prepared and tested on synthetic checkpoints; **neither is applied**.
- The research-use review package is ready for a human decision.
- **No eligible singles evaluation set exists.**
- The ablation configuration is prepared, with the acceptable drop left for the owner.
- The real checkpoint was **not run** in any of this work, and the ablation did **not** run.

## 1. Starting state (recorded before any change)

| item | sha256 (first 16) / state |
|---|---|
| `src/stroke_doubles/safe_checkpoint.py` | `a5ad6d69afce65ca` |
| `src/stroke_doubles/four_player_stroke_adapter.py` | `5aa4ff0943f6a33d` |
| `src/stroke/stroke_inference.py` (protected, fingerprinted) | `2ae233b7d6f59e36` |
| `src/stroke/evaluate.py` | `a10326b57f7aad35` |
| `src/contact/detect.py` | `061e4645ebdff50b` |
| `production_model_manifest.json` | `5c071fc17d50522f` (licence `UNRESOLVED`) |
| checkpoint | `cb4b12b225660c1c`, matching the manifest (bytes hashed, not loaded) |
| adapter | refuses with `CHECKPOINT_LICENCE_UNRESOLVED`; the checkpoint file is **not opened** (audit hook) |
| freeze, release states | `verify_freeze() == []`; INTEGRATED_DISABLED, LEGACY_ALL_OFF, TRAINING_BLOCKED |
| restricted-video guard | 0 attempts in every run of this round |

**Correction to the previous report.** It said the real checkpoint "was not run". That holds for the **four-player path only**. The served two-player route loads this checkpoint through the frozen contact service, using the unsafe loader. So do 13 existing regression modules, among them the dashboard tests, the checkpoint integration tests and `tests/test_doubles_contact_intelligence.py`. Every full regression, including the three this project ran on 2026-10-25, loaded and ran it. The licence gate binds only the four-player adapter.

## 2. Loader safety: two options (neither applied)

**Proven compatibility**, by safe deserialisation only, with no inference:

- the stroke checkpoint (previous round);
- all six contact checkpoints;
- the person, racket, shuttle and court weights.

All of them load with `weights_only=True`. None contains serialised Python objects.

### Option A: force safe loading by environment (`loader_option_a.patch`)

Set `TORCH_FORCE_WEIGHTS_ONLY_LOAD=1` for:

- the dashboard launchers (`run_dashboard.py`, `run_coach_dashboard.py`);
- the regression runner (`scripts/contact_stroke_tests.py`).

PyTorch 2.13 honours it even where code passes `weights_only=False`, as tested.

- **No fingerprinted or frozen file is edited**, so the external-validation fingerprint stays `870a3bc8…`.
- It covers only processes started through those entry points. A direct `streamlit run` is not covered.
- It adds no trusted-hash check.
- Applying it changes how the production dashboard loads models, so it needs your approval.

### Option B: patch the loaders (`loader_option_b.patch`)

- `src/stroke/stroke_inference.py`:
  - read the file once;
  - check an optional `expected_sha256` on those bytes **before** deserialising;
  - load with `weights_only=True`, with no fallback;
  - refuse a payload without a tensor `state_dict`.
- `src/stroke/evaluate.py`, `src/contact/detect.py`, `src/tests/test_stroke_inference.py`: `weights_only=True`.
- Interfaces stay the same (the new parameter is optional). Preprocessing and prediction code are untouched.
- **Fingerprint impact:** the pipeline fingerprint becomes `a0ac130c…`. `external_validation.manifest.build()` then raises `FrozenModelError`. The live fingerprint would differ from the one recorded in the designated candidate's artifact (`experimental_random_forest_418b8a2bff_s2345`), and `write()` refuses to overwrite the frozen manifest. **This cannot be fixed by regenerating a manifest.** It needs your decision either to supersede the external-validation contract (new manifest path, candidate artifact re-registered) or to defer Option B until that validation is finished.

### Scratch-copy results (synthetic checkpoints only; `loader_harness_results.json`)

| case | A (live, forced) | B (patched scratch copy) | current code, no variable |
|---|---|---|---|
| valid stroke and contact checkpoints | loaded | loaded | loaded |
| malicious pickle (writes a marker file when unpickled) | refused; **code not executed** | refused; **code not executed** | not run (it would execute) |
| garbage bytes | refused | refused | not run |
| unexpected tensor | refused (strict state load) | refused | not run |
| shape mismatch | refused | refused | not run |
| trusted sha256 given | n/a | loaded | n/a |
| wrong sha256 given | n/a | **refused before deserialisation** | n/a |

**Recommendation:** apply **Option A now**. It is safe, minimal and leaves the frozen contract intact. Take Option B with the next planned external-validation re-recording. The four-player path already has hash-first loading (`safe_checkpoint.py`).

**Owner decision (2026-10-26): Option A approved and APPLIED.**

- **Backups:** `outputs/stroke_classification/rollback/loader_option_a_20261026/before/`.
- **Diff:** each of the three files changed by 1 removed and 4 added lines; original line endings kept.
- **Not yet in effect for running dashboards:** they must be restarted through `run_dashboard.py` or `run_coach_dashboard.py`. This was not done here; the running instances belong to the user.
- **Rollback:** `git apply -R loader_option_a.patch`, or copy the backups back, then restart the dashboards.
- **Option B:** stays a proposal.
- **Verified** by the guarded full regression `loaderA20_RUN_20261026T015944`, with every module loading models under forced safe mode:
  - **VALID_PASS**, 72 of 72 modules;
  - 3,236 passed, 4 failed (the same pre-existing four), 0 new;
  - 113 guarded processes and 0 restricted-video access attempts.

  It is now CURRENT_RUN. Rollback records are in `outputs/stroke_classification/rollback/loader_option_a_20261026/`.

Neither option has had a full regression yet. That run loads the real checkpoint in the existing two-player tests, as every regression does, so it belongs to the approval step.

## 3. BFMD research-use review

The package is `reports/BFMD_CHECKPOINT_RESEARCH_USE_REVIEW.md`.

- **The terms:** research only, no redistribution, and the video belongs to BWF TV.
- **Not addressed:** training or evaluating a model on the data.
- **Missing:** no licence instrument ships with the package, there is no grant from BWF, and the project's academic status is unclear.
- **Who decides:** the owner, advised legally. Any rights in the video can only come from BWF.
- **No existing record type** covers a model-licence decision.
- **Status: pending.** The checkpoint stays unused in the four-player path.

## 4. (no change to the adapter)

The adapter, `safe_checkpoint.py` and their tests are unchanged in this round (17/17; see §7).

## 5. Independent singles evaluation set: none eligible

| candidate | permission for this evaluation | independent of the checkpoint | label semantics | verdict |
|---|---|---|---|---|
| External-validation set (`validation_external/`, 29 videos) | **no**: every video is BWF or other broadcast footage with no rights grant, an unknown download or upload, or BFMD (LICENSE_BLOCKED). Only the annotations of 10 are CC BY-NC 4.0. | 7 of its videos are BFMD doubles; it is also the frozen external test set of a different, experimental model | production 9-class vocabulary (Smash, Drop, …), not the checkpoint's 12 BFMD labels; **4** ground-truth labels in total | **ineligible** |
| FineBadminton-20K | no rights decision; BWF broadcast video | not BFMD | spans, not contact frames; different class definitions; some serve units already consumed as final test | **ineligible** |
| BFMD singles | LICENSE_BLOCKED | **no**: the checkpoint's training and selection data | — | **ineligible** |
| ShuttleSet | labels only, no video | — | — | **ineligible** |

**What is missing, exactly:** a singles set that has all of the following:

1. a recorded rights decision permitting this evaluation;
2. at least 3 independent matches outside BFMD and outside the checkpoint's training or selection data;
3. person-verified contact frames;
4. labels mapped to the checkpoint's 12 classes under an owner-approved mapping, with at least 30 events in every class that is reported.

## 6. Ablation configuration (prepared; nothing run)

`ablation_config.proposed.json` records:

- **implementation:** the existing `compare_opponent_masking()`, reused;
- **conditions:** A as built; B with only columns 97–100 blanked;
- **held fixed:** weights, preprocessing, class mapping, windows, events and deterministic CPU inference;
- **checkpoint:** its sha256, loaded through the hash-first loader;
- **code revision:** git HEAD plus file hashes;
- **eligibility:** inclusion and exclusion criteria;
- **metrics:** primary, the paired macro-F1 difference; secondary, per-class precision, recall and F1, confusion matrices, the share of predictions that change, and accuracy;
- **uncertainty:** a 2,000-resample bootstrap over **matches**, seed fixed, 95 % percentile interval;
- **counts:** excluded events by reason, missing labels;
- **minimum sample:** 3 matches and 30 events per class, `PROPOSED_NOT_APPROVED`;
- **acceptance:** `max_acceptable_macro_f1_drop: null`, `AWAITING_OWNER_DECISION`.

The dataset manifest fields are `null`, because no eligible set exists.

### Owner decision requested: the maximum acceptable macro-F1 drop

It must be set before any result is seen. Proposed form of the rule: *reuse is acceptable under the tested condition only if the **upper end** of the 95 % interval of (A − B) macro-F1 is at most X.*

| option | X | meaning |
|---|---|---|
| strict | 0.02 | masking must be practically harmless; likely needs many events to show |
| moderate | 0.05 | tolerates a small loss; checkable with the proposed minimum sample |
| lenient | 0.10 | tolerates a noticeable loss; risky, given the in-distribution macro-F1 is only 0.60 |

My suggestion is **moderate (0.05)**, applied to the interval's upper end, with no class allowed to lose more than 0.10 F1. The choice is yours, and it is recorded in the configuration only when you make it.

**Owner decision (2026-10-26): 0.05.** Recorded in `ablation_config.proposed.json` before any result existed:

- the upper end of the 95 % match-bootstrap interval of macro-F1(A) − macro-F1(B) must be at most 0.05;
- no reported class may lose more than 0.10 F1.

It must not be changed after results are seen.

**Still open before the experiment can run:**

- the research-use decision;
- an eligible singles set;
- approval of the minimum sample (3 matches, 30 events per class).

## 7. Tests and safety (actual)

| check | result |
|---|---|
| loader harness, both options | all cases as expected; malicious code never executed |
| adapter suite (unchanged code) | 17/17 at the start of this round |
| restricted-video guard | 0 attempts |
| real BFMD checkpoint | **not opened** in this round (its metadata was read safely in the previous round) |
| training, fine-tuning, production integration | none |
| rights, consent, prior-use, acceptance records, licence status | unchanged |
| protected, frozen and fingerprinted files | unchanged |

**Files written this round:** this report, `reports/BFMD_CHECKPOINT_RESEARCH_USE_REVIEW.md`, the package folder `outputs/stroke_classification/proposals/loader_hardening_20261026/` (two patches, harness results, fingerprint impact, ablation configuration, README), and an erratum appended to `reports/FOUR_PLAYER_CHECKPOINT_SAFETY_AND_ABLATION.md`. Until your decision, no code file was changed. After it, Option A edited `run_dashboard.py`, `run_coach_dashboard.py` and `scripts/contact_stroke_tests.py` (§2).

## 8. What the ablation cannot show, even when it runs

- four-player hitter attribution;
- four-player label semantics (BFMD `serve` includes the return; block, push, net_kill, press and flick_serve have no draft label);
- generalisation to the doubles domain;
- end-to-end correct hitter and stroke;
- production readiness.

These need an eligible doubles set with verified contact, hitter and stroke labels.

## 9. Recommendation

| decision | recommendation |
|---|---|
| loader | apply **Option A** (your approval); schedule Option B with the next external-validation re-recording |
| checkpoint for four-player reuse | **undecided; keep unused.** Get the research-use decision first. If it is refused, **reject the checkpoint** for this use. If it is granted, run the pre-registered ablation on an eligible singles set. |
| calibration or fine-tuning | consider only after the ablation, and only with rights-cleared, independently annotated doubles labels |
