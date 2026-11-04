# Stroke classification: repository and model audit (Phase A)

**For:** the project owner, and engineers working on stroke classification.

**Date:** 2026-10-11. Every fact below was read from the repository on this date, not carried over from earlier reports. Where a reader may want to re-check a claim, it names the file or command.

**Starting state:** project status `INTEGRATED_DISABLED`, following the valid full regression `r4_RERUN_20261011T053502` (55 / 55 modules, 0 new failures). Contact detection is not validated for production.

## 1. Verdict

- **The coach dashboard serves a 12-class stroke model that cannot produce the approved nine.**
  - The model is `outputs/stroke_models/BFMD_offline_tcn.pt`. It was trained on BFMD, which is licensed for research only.
  - It cannot emit High Serve or Low Serve.
  - It emits five classes that are not approved: `block`, `net_kill`, `press`, `push` and an undifferentiated `serve`.
  - The project already records it as `REJECTED` (`artifacts/legacy_stroke_checkpoint_manifest.json`). It is still served, because there is no replacement.
- **No 9-class checkpoint exists.**
  - `src/stroke_temporal/classifier.py` binds the existing architecture to the frozen nine-class order. It stays **UNTRAINED by design**.
  - Training needs approved labels on rights-cleared footage. **The project has 0 of these** (`STROKE_DATA_AND_TRAINING_READINESS.md`).
- **Preserved:** the 104-feature × 31-frame contract (`stroke_temporal_features/1`). It is real, and it is pinned by the stroke pipeline fingerprint.
- **Defects** (§9) are fixed by new, separately versioned modules. No protected file or frozen contract is changed.

## 2. Files inspected

| area | files |
|---|---|
| architecture | `src/stroke/model.py` (`stroke_temporal_model/1`) |
| features | `src/stroke/feature_builder.py` (`stroke_temporal_features/1`), `src/stroke/court_frame.py`, `src/components/shot_features.py` |
| served inference | `src/stroke/stroke_inference.py` (`stroke_inference/1`), `streamlit_app/services/contact_stroke_service.py` (frozen), `streamlit_app/services/stroke_display_taxonomy.py` |
| nine-class binding | `src/stroke_temporal/` (labels, modalities, classifier, dataset, validation) |
| other stroke work | `src/stroke_decision/` (rules engine, no learned model), `src/stroke_multimodal/` (experimental, plus the pipeline fingerprint), `src/stroke_alternatives/` (experimental), `src/contact_events/stroke_gate.py` |
| contracts | `config/stroke_taxonomy.production.json`, `config/stroke_taxonomy.dataset.json`, `config/stroke_taxonomy_mapping.json`, `STROKE_LABEL_SPECIFICATION.json` |
| manifests | `artifacts/legacy_stroke_checkpoint_manifest.json`, `models/frozen_external_validation/model_manifest.json` |
| dashboard | `streamlit_app/dashboard/views/contact_stroke.py`, `streamlit_app/services/contact_analysis_router.py`, and 11 other views that mention strokes |
| tests | 32 stroke-related modules in the regression (§8) |

## 3. Model architecture, inputs and outputs

| item | finding |
|---|---|
| architectures | MLP, GRU and TCN backbones. All three share `FeatureNormaliser` (per-feature standardisation stored as buffers in the checkpoint), learned `AttentionPool` and `FocalLoss`. `build_model(arch, n_classes, window, n_features, …)` sets both the class count and the feature count |
| served checkpoint | `BFMD_offline_tcn.pt`, sha256 `cb4b12b225660c1c…`. TCN, offline, 12 classes, input 31 × 104, seed 20260918, saved 2026-09-18. Selected on validation macro-F1; `test_read_during_training: false`. The state dict has 304,868 elements, including normaliser buffers |
| online twin | `BFMD_online_tcn.pt`, `8893f233964a710b…`. Causal: 30 frames before the contact plus the contact frame, still 31 frames. Not served |
| input | float32 tensor (N, 31, 104), normalised inside the model |
| output | logits over the checkpoint's own class list, then softmax. The index order is the checkpoint's `taxonomy[*].class_index` |
| recorded validation (BFMD, 12-class space, development) | accuracy 0.679, macro-F1 0.600 on 1,758 windows. The online twin: 0.547 / 0.507 |
| confidence | softmax maximum, **not calibrated** (`confidence_calibrated: false` on every record). The checkpoint declares **no threshold**: the 0.50 is `contact_stroke_service.DEFAULT_STROKE_THRESHOLD` |
| normaliser | `mean` and `scale` are finite. The smallest `scale` is 0.026, which amplifies that feature about 39×. The statistics were fitted on BFMD windows built from annotations, and are applied to live-perception windows. The earlier Phase 5D finding (perception-built and annotation-built windows separate at AUC about 1.0) shows the domains differ |

## 4. The feature contract (104 per frame, 31 frames)

**Order** (`FEATURE_NAMES`). It is asserted on every write: the builder raises if it writes a count that differs from the schema.

| group | columns | content | unit / space |
|---|---|---|---|
| pose shape | 34 | 17 COCO keypoints, `x_rel` / `y_rel` | relative to the player's own bounding box; not clamped |
| pose visibility | 17 | per-keypoint visibility | as published by the pose model; 0 when absent |
| player | 12 | `present`, court x / y, bounding-box width / height / aspect, vx / vy / speed / ax / ay / accel | court unit rectangle (0–1); kinematics in court units per second, with dt = 1 / fps |
| joints | 16 | court x / y of both wrists, elbows and shoulders; wrist speed and acceleration | court units; units per second |
| shuttle | 11 | `present`, court x / y, velocity, speed, acceleration, direction sin / cos | court units |
| interaction | 7 | shuttle to nearest wrist / feet / torso; signed net distance (shuttle, player); shuttle − player y; shuttle above head | court units; the last is 0 / 1 |
| opponent | 4 | `present`, court x / y, distance to the player | court units |
| context | 3 | `court_valid`, `is_contact_frame`, `relative_position` = (f − anchor) / 15 | flags; position in [−1, 1] |

**Racket features: 0, deliberately.** BFMD has no racket annotations, so a racket feature would be a pseudo-label at training time and a measurement at inference time. The wrists stand in for the racket.

**Window.**

- **Offline:** frames [t − 15, t + 15], with t the contact frame (the anchor). It reads 15 future frames.
- **Online:** frames [t − 30, t].

The checkpoint stores the window mode, and the served adapter refuses a mismatch. `_verify_feature_domain` also checks:

- the schema version;
- the names, and their order;
- the pre / post frame counts;
- the per-frame feature count.

**Missing evidence.** The builder's stated rule is "masked with a `*_present` flag, never imputed". Measured against the code, **that holds for some groups, not all of them** (§9, D3):

| columns | marked when missing? |
|---|---|
| player court position, shuttle, opponent | yes: `player.present`, `shuttle.present`, `opponent.present` |
| pose shape | yes, through per-keypoint visibility |
| joint court positions (12) | **no flag**. 0.0 is also a real court coordinate (the far-left corner) |
| player, wrist and shuttle velocity / acceleration | **no flag**. 0.0 is written when the neighbours are missing, and acceleration differences against a (0, 0) velocity |
| `interaction.shuttle_to_nearest_wrist` | **written as 0.0 when no wrist is visible**. That reads as "shuttle exactly at the wrist", the strongest contact signature there is |
| `context.court_valid` | **defaults to 1 (valid)** when the caller supplies no per-frame validity |

**Non-finite values:** set to 0 (`nan_to_num`) at the end of a build and counted in `nonfinite_replaced`. They are not flagged per column.

**Boundaries.**

- The served adapter refuses a window that **starts** before frame 0 (`WINDOW_UNAVAILABLE`).
- A window that **runs past the end** of the analysis is built from empty frames: all zeros, with presence flags 0, and **no window-level flag**.
- There is **no** handling of camera cuts, frame gaps or timestamps. The window is frame indices with a constant dt. One `CourtFrame` serves the whole window, even across a cut.

**Left / right.**

- Keypoints are used exactly as the pose model labels them, with no orientation normalisation.
- The project's pose audit found about 13 % mirrored sides in its corpus.
- `src/stroke_decision` refuses seven left / right features by name for that reason (`NOT_RELIABLE_LEFT_RIGHT`). The v1 builder has no equivalent.

## 5. Classes and probability order

| taxonomy | file | classes, in id order | status |
|---|---|---|---|
| **production nine** (display spelling) | `config/stroke_taxonomy.production.json`, `stroke-9-class-v1` | 0 Smash, 1 Drop, 2 Clear, 3 Drive, 4 Lift, 5 Net Shot, 6 High Serve, 7 Flick Serve, 8 Low Serve | `DECLARED_NOT_YET_SATISFIED_BY_ANY_CHECKPOINT` |
| production nine (dataset spelling) | `config/stroke_taxonomy.dataset.json`, `production_9_class_v1`, `frozen: true` | smash, drop, clear, drive, lift, net_shot, high_serve, flick_serve, low_serve | the same nine; the mapping between spellings is one-to-one |
| annotation specification | `STROKE_LABEL_SPECIFICATION.json`, `shot_taxonomy/1` | SMASH, CLEAR, DROP, DRIVE, LIFT, NET_SHOT, DEFENCE (no serves) | `DEFINITION_PENDING_DOMAIN_APPROVAL`; frozen external-validation contract; forehand / backhand is a `BLOCKED` axis |
| served checkpoint | inside `BFMD_offline_tcn.pt` | 0 block, 1 clear, 2 drive, 3 drop, 4 flick_serve, 5 lift, 6 net_kill, 7 net_shot, 8 press, 9 push, 10 serve, 11 smash | `CHECKPOINT_TAXONOMY_MISMATCH` in both directions |

**What the contracts forbid:**

- `block`, `net_kill`, `press`, `push` and `serve` may never be mapped into a production class.
- `serve` may never become `high_serve` or `low_serve`.
- High and low serve may never be derived from a heuristic, such as shuttle height or trajectory.

**How the display layer maps the served classes:** names only, never probabilities.

- **One-to-one:** seven classes (smash, drop, clear, drive, lift, net_shot, flick_serve).
- **Shown as "Serve (undifferentiated)":** `serve`.
- **Shown as outside the nine, not hidden:** the other four.

**A separate experiment:** `src/contact_events/stroke_gate.py` defines a proposed **six-class experiment** (smash, drop, clear, drive, net_kill, serve). It is an experiment's definition, gated `BLOCKED`, and does not replace the nine anywhere.

## 6. Checkpoints, fingerprints and protected files

| item | value | protected by |
|---|---|---|
| served stroke checkpoint | `cb4b12b225660c1c…` | legacy manifest; the router's cache key |
| served contact checkpoint | `568aca8c8398b281…` | contact baseline |
| live stroke pipeline fingerprint | `870a3bc8db682a00…` | `src/stroke_multimodal/fingerprint.py`. It byte-pins `src/unified_pipeline.py`, `src/stroke/feature_builder.py`, `src/stroke/court_frame.py`, `src/stroke/stroke_inference.py`, `streamlit_app/services/contact_stroke_service.py`, the multimodal input adapter, the perception config, the checkpoints, the feature schema and the class mapping |
| frozen external-validation manifest | `models/frozen_external_validation/model_manifest.json`, `3124dc34…` | it pins an **experimental Random Forest** (`EXPERIMENTAL_EXTERNAL_VALIDATION`, `not_production_validation: true`), not a production model |

**Consequence:** none of the five fingerprinted code files may change, and none does in this work.

## 7. Dashboard call path and cache

```
views/contact_stroke._result(ctx)
  ├─ route legacy (production): _analysis(_cache_key, session_id, _labels_key)   st.cache_data
  │     → contact_identity_service.apply(contact_stroke_service.analyse(bundle, frames, analysis))
  │         analyse(): contact TCN → per contact: StrokeClassifier.classify_contact (12-class TCN,
  │         threshold 0.50) → stroke_display_taxonomy names → result["stroke"]
  └─ route flagged (off): _flagged_analysis(config_key, …) → contact_analysis_router.run
        → flagged_analysis.analyse → production_layers (stroke_gate: every stroke UNVERIFIED or BLOCKED)
```

**The legacy cache key.** It is the **session id alone**: the other two parameters start with `_`, so Streamlit does not hash them. A model change takes effect only on a process restart, and the models load once per process (`st.cache_resource`), so this is consistent but not version-keyed.

**The flagged cache key.** It hashes route, flags, court policy, every layer version and both checkpoints' sha256.

**Other views:**

- 11 more views mention strokes (`shots`, `strokes`, `stroke_analyst`, `stroke_classification`, `overview`, `players`, `rallies`, `reports`, `journey`, `performance`, `ai_coach`).
- They read taxonomy, activation and evidence state through `stroke_service` and related services.
- None of them runs a stroke model.
- `stroke_service.py` carries the owner's uncommitted edits and is not touched here.

## 8. Tests: existing state (the baseline)

**From the valid full regression of 2026-10-11** (`regression_history/r4_RERUN_20261011T053502`):

- **32 stroke-related modules: 1,916 passed, 2 failed.** Both failures are pre-existing and unchanged since round 3:
  - **`src/tests/test_stroke_inference.py::test_the_online_checkpoint_is_causal_safe`.** `_verify_feature_domain` compares `pre_frames` with the **offline** default (15) whatever the window mode, so the online checkpoint (`pre_frames = 30`) is always refused. It is a defect in a fingerprinted file (§9, D6), and is recorded, not fixed.
  - **`src/tests/test_stroke_model_training.py::test_11_a_stale_manifest_would_block_training`.** A stale-manifest fixture.
- **The two other pre-existing failures in the regression** are not stroke modules: `test_bfmd_contact_recall` test_24 and `test_rally_segmentation` test_48.

## 9. Defects and gaps found

| id | severity | where | finding | handled in this work |
|---|---|---|---|---|
| D1 | CRITICAL (product) | served model | 12-class BFMD taxonomy; cannot emit High or Low Serve; emits 5 unapproved classes; licence-restricted training data | not fixable without data (Phase F). The new path never serves it |
| D2 | HIGH (security) | `stroke_inference.StrokeClassifier.load` (fingerprinted) | `torch.load(..., weights_only=False)` runs arbitrary pickled code from the checkpoint. The served checkpoint **does load with `weights_only=True`** (verified), so the fix is one argument | recorded: the file is fingerprinted, so the fix needs your approval and a fingerprint re-freeze. The new path loads only with `weights_only=True` |
| D3 | HIGH | `feature_builder` (fingerprinted) | missing evidence is indistinguishable from a real 0 for joint positions, all kinematics and the shuttle-to-wrist distance; court validity defaults to valid | `stroke_feature_validity/1`: a per-column validity mask beside the unchanged tensor |
| D4 | HIGH | `feature_builder` (fingerprinted) | no camera-cut, frame-gap, timestamp or end-of-analysis handling; one court for the whole window | `stroke_window_evidence/1`: window integrity checks and reasons |
| D5 | MEDIUM | `feature_builder` | left / right used raw; no swap detection | the same module flags a suspected left / right swap. Nothing is corrected, because that would change the contract |
| D6 | MEDIUM | `stroke_inference._verify_feature_domain` (fingerprinted) | the window check ignores the window mode, so the online checkpoint is always refused (a pre-existing test failure) | recorded only |
| D7 | MEDIUM | `stroke_temporal/classifier.py` | a 9-class checkpoint's feature schema, window and names are not verified on load; `inf` is silently turned into 0; no abstention once trained; no typed provenance | `stroke_inference_result/1` (Phase D) |
| D8 | MEDIUM | dashboard | confidence is uncalibrated; the 0.50 threshold is a dashboard constant | the new path reports `confidence_calibrated: false` and uses no threshold by default |
| D9 | LOW | legacy cache | keyed on session id only | recorded; the legacy route is unchanged. The new layer is version-keyed |
| D10 | INFO | served path on doubles | stroke classification is unmeasured on doubles (the service says so) | carried into the evaluation plan |

## 10. Decisions taken from this audit

1. **Keep the 104 × 31 contract** (`stroke_temporal_features/1`). Defects D3–D5 are handled by **new, versioned sidecar modules** that read the unchanged tensor and its inputs. Changing the tensor would invalidate the fingerprint and every checkpoint, and is not needed.
2. **Build on the existing nine-class classifier.** It is not replaced.
3. **No new model:** none is trained, calibrated or selected. No data qualifies (Phase F).
4. **Never wire the 12-class BFMD checkpoint into the new path.** The existing classifier already refuses it by name.

## 11. Readiness round (2026-10-11, later): starting state re-verified

**Read-only checks before any change:**

| item | verified value |
|---|---|
| git | HEAD `bb4363a`; nothing committed or pushed; no foreign edits to the stroke files since the previous round (modification times checked) |
| configuration | route `legacy`; the five contact flags off; court alignment off; hybrid identity disabled; identity mode legacy; `config/stroke_classification.json` `enabled: false`. All six config hashes unchanged |
| nine-class mapping | ids 0–8 = smash, drop, clear, drive, lift, net_shot, high_serve, flick_serve, low_serve (both taxonomy files). Unchanged |
| feature contract | `stroke_temporal_features/1`, 104 features, 31 frames (15 / contact / 15), offline. Unchanged |
| checkpoints | no nine-class checkpoint exists. The served model is still the 12-class `BFMD_offline_tcn.pt` (`cb4b12b2…`) |
| baseline regression | the latest **valid** record is `stroke_RUN_20261011T095100`: 56 / 56 modules executed, 2,864 passed, 4 failed. The live `test_results.json` is byte-identical to it. **The 4 are pre-existing on evidence**: each is listed as failing in the 2026-10-09 baseline itself (`bfmd_contact_recall` test_24, `rally_segmentation` test_48, `stroke_inference` online check, `stroke_model_training` test_11) |
| protected files | snapshot `readiness_before`: 59 files; live fingerprint `870a3bc8…`; external-validation manifest verifies |

## 12. The missing-feature zero-value defect (Phase E)

**The brief's four questions, answered from the code:**

1. **Where the value is created.**
   - The line: `src/stroke/feature_builder.py`, `WindowBuilder.build`, the interaction block: `row[c] = _safe(near_wrist) if near_wrist is not None else 0.0`.
   - `near_wrist` is `None` when the shuttle is absent in that frame, or when neither wrist's court projection exists (keypoint not visible, or not finite).
   - In both cases the column receives **0.0**, the same number a shuttle exactly at the wrist produces.
   - The same pattern affects the joint court positions, every velocity and acceleration (differenced against a stand-in (0, 0)), and `context.court_valid` (defaults to 1).
2. **Does the validity mask distinguish missing from a measured zero? Yes, in the experimental layer.** `stroke_feature_validity/1` marks the column measured only when the shuttle is present and a wrist is visible. Tested against the real builder:

   | case | value | mask |
   |---|---|---|
   | shuttle exactly at the wrist | 0.0 | **measured** |
   | wrist hidden | 0.0 | unmeasured |
   | shuttle absent | 0.0 | unmeasured |
   | invalid court geometry | — | all 44 court-space columns unmeasured, and the window `COURT_GEOMETRY_INVALID` (blocking) |
   | NaN keypoints | — | pose columns unmeasured |
   | short keypoint list | — | pose columns unmeasured |

   (`tests/test_stroke_readiness_gates.py` test 09.)
3. **Does the model consume the value without the mask? Yes, both models.**
   - The served 12-class model and the nine-class classifier take only the 31 × 104 tensor; the mask is not a model input.
   - **On the served path nothing reads the mask.** The path is frozen, and this is defect D3, unchanged.
   - **On the experimental path the mask now drives:**
     - the non-blocking flag `SHUTTLE_TO_WRIST_UNMEASURED_AT_CONTACT`;
     - an `unmeasured_at_contact` list of feature names in every stroke result;
     - the blocking `COURT_GEOMETRY_INVALID` when the court itself is unusable (`court_frame_usable`).
4. **Would fixing it in the builder affect the frozen contract or fingerprint? Yes, both.**
   - `feature_builder.py` is byte-pinned by the stroke pipeline fingerprint.
   - Changing what a column means needs a new schema version (`stroke_temporal_features/2`), which every existing checkpoint and the frozen external-validation manifest would refuse.
   - **So the builder is not changed.**
   - The proper model-side fix is a versioned v2 contract that feeds the mask to the model as extra input channels. That needs a model trained on it, which needs the data (Phase F). It is a proposal, not a patch, and needs no protected-file change today.

**Residual, documented:** a keypoint that is visible but whose individual court projection fails, while the court itself is valid (a point on the vanishing line), cannot be told apart from the v1 tensor. It is rare, and it is listed here rather than guessed.

## 13. The security fix and the online check (Phase F)

**Prepared, verified in memory, NOT applied:** `reports/STROKE_CLASSIFICATION_SECURITY_FIX_PROPOSAL.md`.

**In brief:**

- The served checkpoints **do** load with `weights_only=True`.
- The online-check failure is a **runtime defect**: a mode-unaware window comparison.
- With the patch, `test_stroke_inference` passes 23 / 23, and the served path's baseline digests are identical.
- **Applying it changes the pipeline fingerprint** (`870a3bc8…` → `9d6112b1…`) and invalidates the frozen external-validation manifest and model. That is the reason it waits for you.
