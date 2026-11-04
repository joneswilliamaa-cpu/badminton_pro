# Four-player classifier reuse: checkpoint-loading safety and the opponent-feature ablation

**Date:** 2026-10-26.

**Outcome:**

- Checkpoint loading in the four-player path is now hash-first, safe and structurally validated.
- The real checkpoint was **not run**: its usage is unresolved, and the adapter's gate refuses it.
- The ablation **did not run**: no eligible labelled singles data exists, and the checkpoint may not be run.
- No threshold was invented and no result is reported.

This continues `reports/FOUR_PLAYER_CLASSIFIER_REUSE_REVIEW.md`.

## 1. State verified before editing

| item | state |
|---|---|
| checkpoint | `outputs/stroke_models/BFMD_offline_tcn.pt`, 1,248,203 bytes, sha256 `cb4b12b2…5317d9`; matches `production_model_manifest.json`, checked by hashing the bytes only |
| adapter | `config/four_player_stroke_adapter.json`: `enabled: false`, `opponent_masking_validation: null`; no production importer |
| frozen and protected files | the 15 court-side frozen files; `src/stroke/stroke_inference.py`, which is protected and inside the live pipeline fingerprint checked by the frozen external-validation manifest; the served contact service (frozen). None was changed. |
| release states | TRAINING_BLOCKED, INTEGRATED_DISABLED, LEGACY_ALL_OFF (unchanged) |

## 2. Checkpoint-loader safety audit

**Every loader of this checkpoint:**

| loader | call | used by | status |
|---|---|---|---|
| `src/stroke/stroke_inference.py:268` `StrokeClassifier.load` | `torch.load(..., weights_only=False)` | the served dashboard route, through the frozen contact service | **unsafe**; protected and fingerprinted, so **proposed, not changed** (§2.3) |
| `src/stroke/evaluate.py:84` | `weights_only=False` | offline evaluation | **unsafe**; proposed with the above |
| `src/tests/test_stroke_inference.py:316` | `weights_only=False` | a test | proposed with the above |
| `scripts/validate_stroke_checkpoint.py`, `scripts/stroke_evaluation_harness.py`, `src/tests/test_stroke_checkpoint_integration.py` | `weights_only=True` | gates, harness and tests | safe |
| four-player adapter `load_served_classifier` | delegated to the unsafe loader | nothing (refused by the gate) | **fixed** (§2.2) |

The contact detector's loader (`src/contact/detect.py:381`) also uses `weights_only=False` for a different checkpoint, and is listed for the same decision.

### 2.1 The checkpoint's structure

Deserialised with `weights_only=True`, the file is a plain dict:

- 51 tensors: normaliser, TCN blocks and head;
- basic metadata: architecture `tcn`, model version, feature names and schema, taxonomy, validation metrics, hyperparameters, seed, timestamps.

It contains **no serialised Python objects**, so safe loading needs no compatibility change. All six contact checkpoints in `outputs/contact_models/` safe-load as well.

### 2.2 What changed (four-player path only)

**New `src/stroke_doubles/safe_checkpoint.py`:**

- **Hash first, on the same bytes.** The file is read once, and its sha256 is compared with the **trusted** manifest value **before** anything is deserialised. The bytes that were hashed are the bytes that get deserialised.
- **Safe deserialisation.** It uses `torch.load(BytesIO(bytes), weights_only=True)`, with **no fallback** to unrestricted loading.
- **Validation before use.** It checks the required keys, the architecture (`tcn`), the model version, the source (`BFMD`), the offline window, the feature names and order, the schema version, the input shape (31 × 104), class-count consistency and the hyperparameters. It then compares **every tensor name and shape** against the architecture the metadata names, reporting missing, unexpected and wrong-shaped tensors.
- The classifier's own feature-domain check, and a strict `load_state_dict`, run as defence in depth.

**Adapter:** `load_served_classifier()` still checks **permission first**, before reading a byte. Only after permission and identity checks does it use the safe module. Today it always refuses with `CHECKPOINT_LICENCE_UNRESOLVED`.

**Why a separate module.** The adapter's test 14 forbids `state_dict` in the adapter's source, to keep weight handling out of it. Rather than weaken that test, loading lives in its own module, and test 17 scans that module for training, saving, network, process and `weights_only=False` code.

### 2.3 Proposed for owner review: fix the served loader (not applied)

```diff
--- a/src/stroke/stroke_inference.py
+++ b/src/stroke/stroke_inference.py
@@ -268 +268 @@
-        payload = torch.load(checkpoint, map_location=dev, weights_only=False)
+        payload = torch.load(checkpoint, map_location=dev, weights_only=True)
--- a/src/stroke/evaluate.py
+++ b/src/stroke/evaluate.py
@@ -84 +84 @@
-    payload = torch.load(path, map_location=device, weights_only=False)
+    payload = torch.load(path, map_location=device, weights_only=True)
```

The same one-word change applies at `src/tests/test_stroke_inference.py:316` and `src/contact/detect.py:381`.

- **Compatibility:** shown above. Every checkpoint these loaders read today safe-loads.
- **Impact:** `stroke_inference.py` is part of the pipeline fingerprint (`src/stroke_multimodal/fingerprint.py`). Changing it makes the frozen external-validation manifest fail closed, so the manifest has to be re-recorded under its own procedure. The file is also hashed as protected state by several tests (in-run comparisons; they pass).
- **Rollback:** revert the line or lines.

## 3. Checkpoint usage terms

| question | what the records establish |
|---|---|
| source | BFMD: BWF TV broadcast footage; the package has no licence file (`reports/bfmd_rights_assessment.md`, verbatim from the dataset page and README) |
| documented terms | "solely for non-commercial academic research and must not be redistributed"; "The authors do not own the rights to the videos… All video content belongs to BWF TV" |
| model manifest | `license_status: UNRESOLVED`; `redistribution_status: NOT_PERMITTED_PENDING_DETERMINATION`; `production_status: BLOCKED` |
| commercial use and deployment | excluded (ESTABLISHED) |
| non-commercial research training or evaluation | **NEEDS_HUMAN_RIGHTS_REVIEW**: the web page grants research use, but the artefact carries no licence instrument |
| contradiction | an older internal record said `videos_acquired: false`, yet the local videos exist (noted in the assessment) |
| enforcing gates | `checkpoint_permission()` (no value is recognised as permitting) → `load_served_classifier()` and `compatibility_experiment_status()` refuse |

A matching hash, local possession and a successful safe load **do not** establish permission. I made only the metadata read with `weights_only=True`, and ran no inference.

## 4. Opponent-feature ablation: eligibility

**Implementation (reused, not duplicated):** `compare_opponent_masking()` (protocol `opponent_masking_compatibility/1`). It runs the same windows with weights, preprocessing, classes and events identical, changing only columns 97–100, which are masked to the builder's missing-value form.

**Status today** (`compatibility_experiment_status()`): **BLOCKED**, for two reasons:

- `CHECKPOINT_LICENCE_UNRESOLVED`;
- `NO_LABELLED_SINGLES_DATA_AUTHORISED_FOR_THIS_EXPERIMENT`.

**Candidate singles data:**

| source | why it is not eligible |
|---|---|
| BFMD singles | it is the checkpoint's own training and model-selection corpus; also LICENSE_BLOCKED |
| FineBadminton-20K | no rights decision for this use. Its labels are spans, not contact frames, and its classes are defined differently (its `drive` agrees with ShuttleSet about 40 % of the time). Some of its serve units are already consumed as final test. |
| External validation set (`validation_external/`) | evaluation scope exists, but **0 human labels**; not authorised for this experiment |
| ShuttleSet | labels without video |
| uploads | no labels and no rights records |

The experiment was therefore **not run**. No BFMD training samples or synthetic labels were substituted.

### 4.1 Pre-registration (proposed; the threshold is the owner's)

- **Primary metric:** the paired difference in macro-F1 (masked minus unmodified) on identical events, over classes present in the evaluation set and mapped to the checkpoint's classes. It gets a 95 % interval from a bootstrap over **matches** (resampling whole matches).
- **Secondary:**
  - per-class precision, recall and F1, with their paired differences;
  - both confusion matrices;
  - the share of events whose predicted class changes;
  - accuracy.
- **Minimum sample (proposed):** at least 3 independent matches, and at least 30 events in every class that is reported. Classes below that are listed but not scored.
- **Acceptable drop:** **owner to set. Not invented here.** The experiment code reports and decides nothing; acceptance is a separate owner record (`opponent_masking_validation`).
- **Recorded with the result:**
  - the dataset manifest and its hash;
  - the checkpoint sha256;
  - the code revision;
  - the configuration;
  - the result file hashes.

## 5. What is known, kept apart

| question | status |
|---|---|
| checkpoint loading compatibility | **established**: safe load works; schema, shapes and names validated |
| checkpoint usage eligibility | **not established**: licence unresolved; research use needs human rights review |
| opponent-feature sensitivity | **not measured**. Context: training had the opponent group absent in only 3.8 % of frames. |
| label-semantic compatibility | **not established** (below) |
| doubles-domain generalisation | **not measured**; an ablation on singles cannot show it |
| four-player hitter attribution | **not measured**: 0 verified events |
| end-to-end correct hitter and stroke | **not measured** |

**Label semantics.** Matching names are not matching meanings.

- `serve`: BFMD's label also covers the **return of serve**. In the one labelled BFMD doubles match, 88 of 102 rallies have `serve` on both the first and second hits. The model's `serve` is therefore not the draft four-player `serve`.
- `flick_serve`: a serve subtype, with 85 training samples and 1 validation sample. It has no draft label, and its relation to `serve` needs an owner mapping.
- `block`, `push`, `net_kill`, `press`: no draft label. Push/rush is an open taxonomy question. `net_kill` and `press` overlap with smash- and drive-like actions in some definitions.
- The definitions of the shared names (smash, clear, drop, drive, net_shot, lift) were never compared with an approved four-player definition, because none exists.

## 6. Tests and guard results

| check | result |
|---|---|
| adapter suite | **17/17**, including new test 17: a valid synthetic checkpoint loads; hash mismatch is refused **before** deserialisation; malformed bytes, missing, unexpected or wrong-shaped tensors, non-tensor weights, wrong architecture, names, window or class count, and a missing taxonomy are refused; a pickled object is refused **and its code never runs**; the served checkpoint is refused by the permission gate **without being opened** |
| mutants (in memory, against tests 13 and 17) | **11/11 killed**: hash check, safe flag, an unsafe fallback, tensor checks, names, architecture, class count, trusted-sha form, permission gate |
| related suites | research 18, doubles 35, BST 36, court-side 10 + 10, temporal classifier 35, stroke checkpoint integration 13: all pass |
| restricted-video guard | every run in deny mode: **0 access attempts** |

What did not happen:

- the real checkpoint was not run;
- no training or fine-tuning ran;
- no rights, consent, permission, prior-use or acceptance record was created or changed;
- no frozen file changed, and no re-freeze ran.

## 7. Files changed and rollback

| file | sha256 after | before |
|---|---|---|
| `src/stroke_doubles/four_player_stroke_adapter.py` | `5aa4ff09…` | `f4abab59…` |
| `src/stroke_doubles/safe_checkpoint.py` (new) | `a5ad6d69…` | absent |
| `tests/test_four_player_stroke_adapter.py` | `f1ede084…` | `187ece0f…` |
| `reports/FOUR_PLAYER_CHECKPOINT_SAFETY_AND_ABLATION.md` (new) | this file | absent |

To roll back:

1. Copy the two backups from `outputs/stroke_classification/rollback/four_player_classifier_reuse_20261026/before/` over their files.
2. Delete `src/stroke_doubles/safe_checkpoint.py` and this report.

The previous adapter delegated loading to the unsafe loader, so rolling back restores that weakness.

## 8. Recommendation

**Neither reuse nor rejection can be justified yet. Investigate in this order:**

1. **Owner: the checkpoint's research-use terms** (human rights review of BFMD for non-commercial training and evaluation). Commercial deployment is already excluded. If research use is refused, the checkpoint is rejected for this purpose.
2. **Owner: an authorised, labelled singles evaluation set** independent of BFMD. The external-validation set is the natural candidate once it has labels. The acceptable-drop threshold must be set **before** running.
3. **Run the ablation.** A small drop supports reuse with the single-hitter view. A large drop rules out unchanged reuse and points to calibration, or to fine-tuning once eligible doubles labels exist.
4. **Consider fine-tuning** only after rights-cleared, independently annotated four-player doubles labels exist and the measurements show it is needed.

**Separately, and independent of the four-player question:** apply the §2.3 one-line fix to the served loader under the external-validation re-recording procedure.


## Erratum (2026-10-26, later the same day)

"The real checkpoint was **not run**" holds for the four-player path only.

- The served two-player route loads this checkpoint through the frozen contact service with the unsafe loader.
- So do 13 existing regression modules (dashboard, checkpoint integration and doubles-intelligence tests).
- Every full regression therefore loads and runs it, including the three runs of 2026-10-25.
- The licence gate binds only the four-player adapter.

See `reports/FOUR_PLAYER_LOADER_HARDENING_AND_ABLATION_READINESS.md` §1.
