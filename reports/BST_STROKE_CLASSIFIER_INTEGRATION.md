# BST stroke classifier: integration, checkpoint and licence report

**Date:** 2026-10-12. **Component:** `src/stroke_bst/` (`bst_stroke_classifier/1`).

**Final status: `BLOCKED`.**

- **What is in place:** the adapter, preprocessing, segmentation, vendored model, disabled config, tests, evaluation gate and benchmark. All are implemented, tested and disabled.
- **What does not work:** BST as a stroke classifier. Two blockers:
  1. **No checkpoint can be verified, and the weights' terms are unclear** (§3).
  2. **No authorised, labelled evaluation set exists** (§7).
- **Project state:** unchanged, `INTEGRATED_DISABLED`. Nothing was trained, downloaded, activated, approved or mapped onto the production taxonomy.

**State legend:**

- **IMPLEMENTED**: the code exists.
- **TESTED**: a test proves it.
- **BLOCKED**: a prerequisite is missing.
- **NOT DONE**: deliberately not done.

## 1. Audit

### 1.1 Upstream (BST)

| item | finding |
|---|---|
| repository | `https://github.com/Va6lue/BST-Badminton-Stroke-type-Transformer`, commit `fb9b310bf4c8a8e3d89c75e61bc06a7ac3de62df` (2026-06-05), cloned to a scratch folder (not into this repository) |
| code licence | MIT, © 2025 Jing-Yuan Chang (copied verbatim to `src/stroke_bst/LICENSE_BST.txt`) |
| TemPose blocks | `model/tempose.py` adapts TemPose (Ibh et al., 2023), distributed in BST's repository under BST's MIT licence. **The original TemPose repository's own licence was not verified** |
| architecture used by the published example | `BST_CG_AP`, `depth_tem=2`, `depth_inter=1` (`main_on_shuttleset/bst_infer.py`) |
| upstream environment | Python 3.11, PyTorch 2.3.1 / 2.4.0 + CUDA 12.1, NumPy 1.26.4, MMPose / MMDet / MMCV, `positional_encodings`, `torchinfo` |
| pose source upstream | `MMPoseInferencer('human')`: COCO-17, 2-D |
| shuttle source upstream | TrackNet coordinates; an undetected shuttle is `(0, 0)` |
| weights | Google Drive **folders** only (ShuttleSet `1D4172WZDJWPvpJdpaHDhy_cA-s8F-zR5`, BadmintonDB `1RJgh6q_6M4OgpYU6VNuMaJ9YR8U8Y-li`). No checksum, no licence and no terms are stated for them |
| training data | ShuttleSet and BadmintonDB: broadcast matches (§3.2) |

### 1.2 This project

| item | finding |
|---|---|
| git | branch `main`, HEAD `bb4363a`. A large set of the owner's uncommitted changes exists; none was touched |
| entry points | `pipeline.py`, `player_tracking/perception_pipeline.py`, `src/unified_pipeline.py` (protected), `scripts/analyse_video.py` |
| what BST needs, and where it is | **every input exists in the stored per-frame records** (`outputs/analysis/<session>.jsonl`, read with `pipeline_service.frame_records`). See the inputs table below |
| hit events | `src/stroke_temporal/contact_adapter.contacts_from`. Statuses `CONTACT_CONFIRMED / CONTACT_CANDIDATE / CANDIDATE_REJECTED / CONTACT_UNVERIFIABLE / SERVED_UNVERIFIED`; always provisional |
| pose model | **ViTPose-base** (`usyd-community/vitpose-base-simple`), not MMPose. COCO-17 order **identical** to BST's (asserted by test 03 against `src/components/pose_estimator.COCO17_KEYPOINT_NAMES`) |
| court frame | ShuttleSet's homography corners span 300 × 660 units: ratio 0.4545, the **doubles** court 6.10 × 13.40 m, far baseline up. The same frame as this project's `homography_image_to_court` (metres, x 0..6.10, y 0..13.40 far→near). Verified numerically, so position = (x / 6.10, y / 13.40) |
| flags | `config/stroke_classification.json` `enabled: false`; rollout `LEGACY_ALL_OFF`; court alignment off; hybrid identity disabled; identity mode legacy |
| fingerprint-locked files | `src/stroke/{feature_builder,court_frame,stroke_inference}.py`, `streamlit_app/services/contact_stroke_service.py`, `src/unified_pipeline.py`, `src/stroke_multimodal/{input_adapter,fingerprint}.py`, the frozen external-validation manifest. **None touched** |
| rights gates | `config/stroke_video_rights_registry.json`: 0 videos rights-cleared. The 9 local BadmintonDB broadcast videos are `LICENSE_BLOCKED`. `SHUTTLESET_SOURCE_METADATA.json`: ShuttleSet licence `NOT_DECLARED_IN_THE_FETCHED_FILES`, and no ShuttleSet video is held |
| model registries | `config/reid_models.json` (re-identification only); stroke checkpoints live in `outputs/stroke_models/` (BFMD TCNs). There was no place for a BST checkpoint, so its record lives in `config/bst_stroke_classifier.json` → `checkpoint` |
| environment | `.venv313`: Python 3.13.14, torch 2.13.0+cu126, numpy 2.4.4, CUDA (RTX 3060). `positional_encodings` and `torchinfo` are **not** installed, and nothing was installed |

**Inputs BST needs, and where each lives in a frame record:**

| BST input | record field |
|---|---|
| tracker id | `local_track_id` |
| bounding box | `bbox` |
| pose | 17 keypoints with confidence, plus `pose.status` HIGH / MEDIUM / LOW from the pose quality gate |
| court | `court.valid`, `court.homography_image_to_court` |
| shuttle | `shuttle.bbox`, `provenance`, `temporal_status` |
| time | `timestamp_seconds`, `frame_index` |

### 1.3 Real stored sessions, seen through BST's frame rule

BST needs a valid court and exactly two in-court players with a pose, in every frame. Measured with `preprocessing.frame_inputs`, read-only:

| session | frames | usable | main refusal |
|---|---|---|---|
| `upload_0e46ae10d1` | 300 | 3 | court invalid (297) |
| `upload_acde4ff912` | 300 | 1 | court invalid (243) |
| `upload_5fc664c081` | 300 | 76 (longest run 18) | not exactly two players (224) |
| `upload_85833c4c32` | 3,600 | 238 (longest run 39) | not exactly two players (2,934): **doubles** footage |

**On today's footage, BST would refuse almost every event, correctly.** The stored analyses carry no contact events, so the hit anchors in tests are synthetic.

## 2. Design

```
contact events (existing detector, never re-detected)
  -> segmentation.plan     upstream clip windows around each anchor hit
  -> stored frame records  (pose, bbox, court homography, shuttle, track id)
  -> preprocessing         exact upstream ports + this project's record adapter
  -> input checks          video context, window, quality, player isolation
  -> BST_CG_AP             vendored, eval mode, loaded once per (checkpoint, device)
  -> one result per event  bst_stroke_result/1
```

**Isolation:**

- No module of the pipeline, router, services or dashboards imports `src.stroke_bst` or reads its config (test 32).
- Disabled, the component reads nothing (test 11).
- Broken, it returns results with a status; it never raises (tests 13–15).

### 2.1 `BSTStrokeClassifier` (`src/stroke_bst/classifier.py`)

| method | behaviour |
|---|---|
| `validate_checkpoint()` | every reason a registered checkpoint may not be used (§3.4) |
| `load_model()` | once per process per (sha256, device), eval mode. `cpu` / `cuda` / `auto`. Never raises; the reason is kept |
| `prepare_sequence(records_by_frame, window, video)` | video context → window → per-frame inputs → quality and identity checks → tensors, or a refusal with reasons |
| `classify_sequence(tensors)` | one batched forward under `torch.inference_mode()` |
| `predict_with_confidence(logits)` | refuses non-finite logits. Returns class, BST label, softmax maximum (`softmax_maximum_uncalibrated`), top-2 margin, top-3 |
| `health_check()` | `OPERATIONAL` only when a verified checkpoint is loaded; today `NOT_OPERATIONAL` / `DISABLED` |
| `classify_event`, `classify_events`, `stream(records, contacts, video)` | one result per anchor contact. `stream` reads the records once, keeps only the frames a pending window needs, and holds at most `batch_size` events awaiting the model |

### 2.2 Video context

**Format:** `{fps > 0, width > 0, height > 0, match_format}`, validated before anything else.

**Only `SINGLES` is accepted.**

- BST was trained on singles only.
- Its frame rule needs exactly two players.
- `DOUBLES` and `UNKNOWN_FORMAT` are refused. This follows `match_format_service`'s fail-closed rule.

### 2.3 Result statuses (`bst_stroke_result/1`)

| status | when | class / confidence |
|---|---|---|
| `DISABLED` | switch off (default) | None |
| `INSUFFICIENT_INPUT` | the video context, the window or an input check fails | None |
| `MODEL_UNAVAILABLE` | inputs pass but no verified checkpoint loads | None; input quality still reported |
| `UNKNOWN` | valid inference, arg-max is BST's own "unknown" class | set |
| `AMBIGUOUS` | valid inference, top-2 margin below an **owner-set** margin (unset, so never today) | set |
| `CANDIDATE_CLASSIFICATION` | valid inference | set; reasons `CONTACT_DETECTION_NOT_VALIDATED`, `MODEL_NOT_VALIDATED_ON_PROJECT_DATA` |
| `ERROR` | an exception or non-finite output, contained | None |

**There is no CONFIRMED status:** it would need a validation that does not exist.

**Each result carries:**

- event id, frame and timestamp;
- window frames and timestamps;
- the contact status (`validated: false`);
- slot track ids;
- hitter side and hitter track id (from BST's Top / Bottom class);
- the BST label and its source string;
- the checkpoint sha256;
- input quality and reasons.

`production_taxonomy_label` is always `None` and `production_mapping` is `NOT_MAPPED`.

### 2.4 Player isolation and missing data

**Slot rule:**

- Slot 0 is TOP (smaller court y), slot 1 is BOTTOM, whatever order the records list them in.
- Each slot must hold one tracker id across every valid frame, and the two must differ.

**Refusals:**

- `TRACK_CHANGED_IN_WINDOW`
- `TRACK_IDENTITY_UNKNOWN`
- `SAME_TRACK_IN_BOTH_SLOTS`
- a third in-court person fails the frame

**Who counts as a player:**

- only `detected` / `recovered` boxes count;
- a `predicted` box carries no measured pose;
- `is_player: false` and off-court people are ignored.

**Missing data:**

- **A missing frame or a refused frame** is all zeros, as upstream does, and is counted. It is never interpolated (`interpolated_frames: 0`).
- **A missing shuttle** is `(0, 0)`, upstream's own no-detection encoding, with `shuttle_present: false` and counted.
- **A rejected shuttle** (temporal or validity) and any non-`DETECTOR` provenance count as missing.

**Quality thresholds** (config, **engineering defaults, not validated**; they gate input, they never decide a class):

- valid-frame fraction ≥ 0.8;
- longest failed run ≤ 0.25 s;
- shuttle-detected fraction ≥ 0.5;
- pose status ≥ MEDIUM.

### 2.5 Segmentation (`src/stroke_bst/segmentation.py`)

**Exact ports of upstream's two clip rules** (`ShuttleSet/gen_my_dataset.py`):

- **`middle_in_a_sec`:** `[hit − t, hit + t)` with `t = fps // 2`. Gives seq_len 30.
- **`between_2_hits_with_max_limits`:** from the previous hit to the next hit + `t//2`, clamped to `[hit − 1.5 s, hit + 1.5 s + t//2)`. Gives seq_len 100.

**Anchors:**

- `CONTACT_CONFIRMED`, `CONTACT_CANDIDATE` and `SERVED_UNVERIFIED` anchor a window.
- `CANDIDATE_REJECTED` gives no stroke.
- `CONTACT_UNVERIFIABLE` gives no window.

**No sliding windows.**

**Neighbouring hits:** upstream uses the same *rally*. Contact events carry no rally id, so a neighbour counts only within the same camera shot (`shot_id`). The 1.5 s clamp bounds the effect.

## 3. Checkpoint and licence report

### 3.1 What could be verified

| requirement | evidence | result |
|---|---|---|
| provenance of the code | commit `fb9b310…`, MIT licence | **verified** |
| architecture | vendored `BST_CG_AP`: same state_dict names / order / shapes; strict load. Forward pass matches upstream's to ≤ 5e-8 on three configurations (input-sensitive deterministic weights, `tests/fixtures/bst_upstream_golden.json` → `model_forward`) | **verified** |
| sequence length, input width, class count | derived from a checkpoint's own tensors (`embedding_tem`, `tcn_pose.net.0.weight`, `mlp_head.mlp.mlp.3.weight`) and compared with the config | **implemented** |
| pose style, joints, channels | COCO-17, 2 channels; `J_only` = 34, `JnB_bone` = 72 (19 upstream bones); joint-major flattening as upstream | **verified** (tests 03, 16) |
| normalisation | `normalize_joints` (bbox origin / diagonal, centre-aligned), `normalize_shuttlecock`, `normalize_position`, `create_bones`, `make_seq_len_same`: equal to values produced by the upstream functions themselves (golden fixture; source hashes recorded) | **verified** (tests 04–07) |
| class order | ShuttleSet merged 25 (unknown first), ShuttleSet 35 (unknown last), BadmintonDB 18 (no unknown, from `merged_strokes.csv`) | **verified** (test 01) |
| **checkpoint file, checksum, size** | Google Drive folders, no checksum published | **cannot be verified** |
| **checkpoint licence / terms** | none stated for the weights | **unclear** |

### 3.2 Why no weights were downloaded

1. **No integrity anchor.** Without a published checksum, a downloaded file proves nothing about what the authors trained. The brief forbids "arbitrary weights".
2. **Unclear terms.** The MIT licence covers the code. Nothing states the terms of the weights.
3. **The training footage is not cleared here.**
   - ShuttleSet and BadmintonDB are BWF broadcast matches.
   - This project already classifies BWF broadcast footage as `LICENSE_BLOCKED` for production (`reports/bfmd_rights_assessment.md`; the 9 local BadmintonDB videos are `LICENSE_BLOCKED` in the registry).
   - ShuttleSet's licence is `NOT_DECLARED`.
   - Whether weights derived from that footage may be used in this product is a rights decision for the owner, not an engineering default.

**Decision:** pretrained inference is **NOT operational**. The adapter is complete and refuses with `NO_CHECKPOINT_REGISTERED` / `MODEL_UNAVAILABLE`.

### 3.3 Candidates named upstream (recorded, not fetched)

| file | taxonomy | seq_len | pose | segmentation |
|---|---|---|---|---|
| `bst_CG_AP_JnB_bone_between_2_hits_with_max_limits_seq_100_merged_2.pt` (the upstream inference example) | `bst_shuttleset_merged_25` | 100 | `JnB_bone` | `between_2_hits_with_max_limits` |

**Size:** upstream files are about 7 MB. The architecture has 1.87 M fp32 parameters, 7.1 MB.

**Not fetched,** so there is no sha256.

### 3.4 What `validate_checkpoint()` requires before anything loads

**The record** (`config/bst_stroke_classifier.json` → `checkpoint`) must have these fields:

- `path`
- `sha256`
- `size_bytes`
- `source_url`
- `upstream_commit`
- `licence_evidence`
- `owner_approval_reference`

**Then, in order:**

1. `upstream_commit` = the vendored commit.
2. The file exists, its size matches, and its sha256 matches.
3. `torch.load(weights_only=True)` succeeds (no pickle code runs).
4. The file is a non-empty dict of tensors.
5. seq_len, in_dim and n_class from the tensors equal the config.
6. Keys and shapes match the vendored model exactly.
7. Every weight is finite.

**Each failure has its own reason** (tests 12–13).

## 4. Preprocessing: deviations from upstream, stated

| deviation | why | effect |
|---|---|---|
| pose model ViTPose-base instead of MMPose's default | this project's pose stage; nothing replaced | **domain shift**. Upstream accuracy does not transfer without evaluation. The stored pose records report `left_right_reliable: false` for far players, and BST's joints keep left and right distinct |
| shuttle from this project's detector instead of TrackNet | same reason | domain shift; the detector's recall is about 0.68 on its own frozen test split (earlier measurement) |
| pose quality gate (≥ MEDIUM) | this project's rule | a low-graded pose fails the frame instead of reaching the model |
| neighbour hits by camera shot, not by rally | no rally id on contact events | bounded by the 1.5 s clamp |
| frames before 0 or after the video end | upstream cuts by time | counted as missing, never invented |
| `foot_image_xy` not used | upstream's position is the ankle mean | none: exact port |
| keypoint confidences not used to zero joints | upstream fed all MMPose keypoints | none: exact port |

## 5. Configuration

**File:** `config/bst_stroke_classifier.json` (`bst_stroke_classifier_config/1`), status `INTEGRATED_DISABLED`.

| field | value |
|---|---|
| `enabled` | `false` |
| `checkpoint` | `null` |
| `variant` fields | null |
| `device` | `cpu` |
| `batch_size` | 16 |

**It fails closed.** Each of these means disabled, with the reasons in `config_problems`:

- a missing or malformed file;
- a non-boolean `enabled`;
- an unsupported architecture, taxonomy, pose style or segmentation;
- a `seq_len` that does not match the segmentation;
- a bad device, batch size or threshold.

**Reversal:** delete `src/stroke_bst/`, the config, the three scripts, the test and its fixture, and restore `scripts/contact_stroke_tests.py` from the rollback folder (§9). Nothing else references them.

## 6. Tests

**`tests/test_bst_stroke_classifier.py`: 36 / 36.** Every checkpoint in it is synthetic: deterministic, untrained, in a temporary folder.

| area | tests |
|---|---|
| upstream equivalence (labels, joints / bones, normalisation, sequence length, logits) | 01, 03–08 |
| no production mapping | 02, 24 |
| config ships disabled; fails closed; disabled is inert | 09–11 |
| checkpoint / config compatibility, unsafe and corrupt files | 12–13 |
| load-failure fallback; exceptions → `ERROR` | 14–15 |
| tensor shapes and normalisation; temporal order; slot order | 16–18 |
| player isolation | 19 |
| missing frames / shuttle; invalid court; low pose; video context | 20–23 |
| result contract: candidate, unknown, ambiguous, confidence never invented | 24–26 |
| reproducibility, batching, load-once; CPU / GPU agreement (RTX 3060) | 27–28 |
| segmentation rules | 29 |
| long video: 20,000 frames, peak buffer ≤ 4 × 30 + 2 records | 30 |
| real stored perception records, read-only | 31 |
| isolation from the production path; no network / training code; licence present; no weight file | 32–33 |
| *(later the same day, doubles round)* test 32 made **transitive**: `src/stroke_doubles` may import BST, as its singles-only backend, only while nothing outside the doubles tooling imports `src.stroke_doubles`. See `DOUBLES_STROKE_CLASSIFICATION.md` §7 | 32 |
| evaluation gate refuses; metric arithmetic; run loop | 34–36 |

**Mutation check** (`scripts/bst_mutation_check.py --write` → `outputs/stroke_classification/bst/mutation_check.json`):

- **21 / 21 safeguards killed.** Each was disabled in memory, one at a time, and the matching test failed on its own assertion.
- The safeguards covered:
  - player isolation;
  - predicted boxes;
  - slot order;
  - the missing or rejected shuttle;
  - shuttle coverage;
  - failed runs;
  - court validity;
  - the pose gate;
  - the singles-only rule;
  - checksum;
  - `weights_only` (with it off, the test's opaque pickled object actually loaded);
  - config fail-closed;
  - non-finite logits;
  - the stream buffer;
  - centring;
  - the sequence stride;
  - label order;
  - the unknown class;
  - shot-bounded neighbours;
  - model arithmetic.
- The unmutated suite passes before and after.

## 7. Offline evaluation

**`scripts/bst_offline_evaluation.py --check --write`:** exit **3**, status **BLOCKED** → `outputs/stroke_classification/bst/evaluation_status.json`.

| blocker | meaning |
|---|---|
| `NO_VERIFIED_CHECKPOINT` | §3 |
| `NO_AUTHORISED_EVALUATION_SET` | no held-out set authorised by the owner exists |
| `NO_GROUND_TRUTH_IN_BST_TAXONOMY` | BST's labels are its own: 25 / 35 / 18 classes, with hitter side, block, push, net kill, short / long serve. The project's labelled data is in other taxonomies, and mapping is forbidden |

**What the script contains:**

- per-class precision / recall / F1;
- macro-F1;
- coverage, where abstentions count as misses;
- a confusion matrix with an `ABSTAINED` column;
- localisation error.

These are tested on synthetic values (tests 35–36).

**No metric was computed on real data and no ground truth was manufactured.** The local ShuttleSet / BadmintonDB material is BST's own training source and not cleared, so it is never an evaluation set.

## 8. Performance and memory

**Source:** `scripts/bst_benchmark.py --write` → `outputs/stroke_classification/bst/benchmark.json`.

**Setup:**

- weights are deterministic and untrained, so this is cost only;
- RTX 3060, shared with the running dashboards;
- 16 CPU threads.

| device | seq_len | batch | median ms | per event ms | peak CUDA MB (this process) |
|---|---|---|---|---|---|
| CPU | 30 | 1 | 3.60 | 3.60 | |
| CPU | 30 | 16 | 12.16 | 0.76 | |
| CPU | 100 | 1 | 6.42 | 6.42 | |
| CPU | 100 | 16 | 41.43 | 2.59 | |
| CUDA | 30 | 1 | 3.19 | 3.19 | 16.9 |
| CUDA | 30 | 16 | 3.69 | 0.23 | 43.6 |
| CUDA | 100 | 1 | 3.85 | 3.85 | 21.8 |
| CUDA | 100 | 16 | 7.53 | 0.47 | 120.6 |

**Model:** 1,845,447 parameters (seq 30) and 1,866,447 (seq 100), 7.0–7.1 MB fp32.

**Input preparation:** 2.9 ms per 30-frame window and 6.4 ms per 67-frame window.

**Streaming 30,000 synthetic frames with 100 events** (input path only):

- 3.2 s, about 9,500 frames/s;
- Python heap peak 5.0 MB.

**Cost against the pipeline:** on CPU, at batch 1 and seq 100, one event costs about 13 ms (6.4 ms preparation + 6.4 ms model). Assuming 20 contacts per minute of play, that is about 0.26 s per minute of video. The perception pipeline itself takes about 13 minutes per minute of video (0.078× real time, production audit). **BST would add about 0.03 %.**

## 9. Changed files, backups and hashes

**Rollback folder:** `outputs/stroke_classification/rollback/bst_integration_20261012/`.

**Modified (one file, backed up first):**

| file | change | backup sha256 (before) |
|---|---|---|
| `scripts/contact_stroke_tests.py` | `tests/test_bst_stroke_classifier.py` added to `NEW` | `e4357243c8dd2dd360f0f8de0c78e6827ebde6aba93d4ff2daca046303576a17` |

**Created** (the sha256 of each is in `SNAPSHOT.json` → `created_by_the_change`; to roll back, delete them):

- `src/stroke_bst/`: `__init__.py`, `model.py`, `labels.py`, `preprocessing.py`, `segmentation.py`, `classifier.py`, `LICENSE_BST.txt`
- `config/bst_stroke_classifier.json`
- `tests/test_bst_stroke_classifier.py`, `tests/fixtures/bst_upstream_golden.json`
- `scripts/bst_offline_evaluation.py`, `scripts/bst_benchmark.py`, `scripts/bst_mutation_check.py`
- `outputs/stroke_classification/bst/`: `evaluation_status.json`, `benchmark.json`, `mutation_check.json`
- this report

**Not touched:**

- every protected or fingerprinted file;
- `config/stroke_classification.json`;
- the taxonomy contracts;
- `streamlit_app/services/stroke_service.py`;
- `config/unified_pipeline.yaml`;
- every detector, tracker and pose model.

## 10. Test commands and results

```
.venv313/Scripts/python.exe -X utf8 tests/test_bst_stroke_classifier.py      36 passed, 0 failed
.venv313/Scripts/python.exe -X utf8 scripts/bst_mutation_check.py --write    21 / 21 killed
.venv313/Scripts/python.exe -X utf8 scripts/bst_offline_evaluation.py --check --write   exit 3, BLOCKED
.venv313/Scripts/python.exe -X utf8 scripts/bst_benchmark.py --write         §8
```

**Full regression** (`scripts/contact_stroke_tests.py run`): launched once, not interrupted. Preserved as `outputs/contact_stroke/regression_history/bst_RUN_20261012T113722/`; `CURRENT_RUN` and `INDEX.json` were updated.

| item | value |
|---|---|
| start → end | 2026-10-12 11:37:22 → 13:02:05 (+05:30); exit **0** |
| modules | **60 / 60 executed** (the 59 of the previous record + this suite), 0 startup crashes |
| tests | **2,958 passed, 4 failed** (2,922 last run + 36 new) |
| the 4 failures | the same pre-existing four: `bfmd_contact_recall` test_24, `rally_segmentation` test_48, `stroke_inference` online check, `stroke_model_training` test_11 |
| against the latest valid baseline | 47 compared, **0 new failures** |
| record check | `VALID_PASS`; release gate `regression_tests` PASS, release state `INTEGRATED_DISABLED`; the control `r4_INVALID_20261011T0417` → `INVALID_INCOMPLETE`, as it must |

**Production safety, measured afterwards:**

- **Protected files:** `dashboard_wiring_protection.py compare prodready_after bst_after` (`prodready_after` was captured before the first BST file existed). 59 protected files, **0 changed**; live fingerprint identical; manifest `OK`; git HEAD the same.
- **Rollout:** `LEGACY_ALL_OFF`, 0 violations. **Release state:** `INTEGRATED_DISABLED`.
- **Baseline:** `after_bst_integration_20261012` vs `after_production_readiness_20261012` differ only in the regression record, the new rollback folder, git counts, and the readiness snapshot (its `created_by_the_change` list was filled in). There is no flag, config, fingerprint or protected-hash difference.

## 11. Risks and blockers

| # | item | kind |
|---|---|---|
| 1 | weights: no checksum, no stated terms; trained on broadcast footage this project treats as `LICENSE_BLOCKED` | **blocker** (owner / rights) |
| 2 | no authorised held-out set labelled in a BST taxonomy | **blocker** (owner / data) |
| 3 | BST's labels cannot feed the production nine-class taxonomy (mapping forbidden; serve subtypes absent) | structural limit |
| 4 | singles only; the stored sessions are mostly refused (§1.3), and doubles always is | scope limit |
| 5 | pose (ViTPose) and shuttle (own detector) differ from BST's training inputs (MMPose, TrackNet) | domain shift: accuracy unknown until evaluated |
| 6 | contact events are not validated; every result is a candidate | inherited |
| 7 | quality thresholds are unvalidated engineering defaults | gating only |
| 8 | TemPose's original licence not verified | licence diligence |

## 12. Owner checklist (only if you choose to pursue BST)

1. **Decide the rights question:** may weights trained on ShuttleSet / BadmintonDB broadcast footage be used in this product? Record the decision and its reference.
2. **Obtain a specific checkpoint file from its authors** with terms in writing. Compute its sha256 and size.
   - Register it in `config/bst_stroke_classifier.json` → `checkpoint`, with all seven fields.
   - Set `variant` to match it. For the upstream example: `bst_shuttleset_merged_25`, 100, `JnB_bone`, `between_2_hits_with_max_limits`.
   - Keep `enabled: false`.
   - Then run `BSTStrokeClassifier(config).validate_checkpoint()`. Every check must pass.
3. **Authorise a held-out set** of first-party singles footage:
   - rights-cleared;
   - with consent;
   - labelled blind in the checkpoint's taxonomy.

   Declare it under `evaluation_set`, then run `scripts/bst_offline_evaluation.py`.
4. **Set acceptance thresholds before looking at results.** Optionally set `ambiguous_if_top2_margin_below`.
5. **Only then** consider `enabled: true`, and wiring a consumer. That is a separate change, with its own review.

## 13. Final status

**`BLOCKED`.** The adapter and its safeguards are implemented, tested (36 / 36, mutation 21 / 21) and disabled. Pretrained inference is not operational:

- no checkpoint can be verified, and its terms are unclear;
- no authorised labelled evaluation set exists.

The project remains `INTEGRATED_DISABLED`.
