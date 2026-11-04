# Four-player stroke classification: implementation

**Date:** 2026-10-12 (evening).

**Overall status: `BLOCKED`.**

- **What is in place:** the four-player integration layer and its gates. Implemented, tested and disabled.
- **Blocked:** stroke classification for any of the four players.
  - No eligible model exists (`FOUR_PLAYER_STROKE_MODEL_AUDIT.md`).
  - No authorised labelled doubles data exists (`FOUR_PLAYER_STROKE_EVALUATION.md`).
- **Four tracked player ids are not four-player stroke classification,** and nothing here claims they are.

## 1. What was present before this work

| layer | where | state |
|---|---|---|
| detection | RF-DETR Medium: person, racket, shuttle (`src/components/rfdetr_backend.py`) | production |
| tracking | ByteTrack (`player_tracking/tracker.ByteTrackCourt`) | production |
| pose | **ViTPose-base** (`src/components/pose_estimator.py`), COCO-17 | production, behind the pose gate |
| shuttle trajectory | observed / interpolated / missing (`src/contact_events/shuttle_trajectory.py`) | flag-gated |
| court | homography per frame; validated court per camera shot (`court_policy.py`) | flag-gated |
| hit events | contact detector + `contact_adapter` | production, not validated |
| four-player evidence | `player_evidence.window` (≤ 4 players, masks, overlap flags) | flag-gated |
| hitter attribution | `doubles_attribution.attribute`: TRACK or UNKNOWN; no nearest-only rule | flag-gated |
| rally ids | `rally_segmentation` (`rally/1` per frame record), observed, not validated | production record |
| singles stroke adapter | `src/stroke_bst/` (BST, disabled, no checkpoint) | `BLOCKED` |
| doubles layer, rounds 1–2 | `src/stroke_doubles/` (pipeline, contract v2, metrics, evaluation manifest) | disabled |

**Baseline before round 3:**

- git `main` @ `bb4363a`, owner's uncommitted work untouched;
- `after_doubles_round2_20261012.json`; protected capture `doubles2_after`;
- the last **passing** regression record: `doubles_RUN_20261012T130904` (61 / 61, 2,984 passed, the 4 known failures);
- the two later runs: §8.

## 2. Architecture

```
Video → RF-DETR → ByteTrack → ViTPose → shuttle / court ──► stored frame records
existing contact events ─► detect_candidate_hit (anchors, dedupe, 5/30 s near-duplicates)
                              │
             production_layers.Context (court per shot, runs, timeline, observed trajectory)
                              │
       attribute_hitter = player_evidence.window (≤ 4) + doubles_attribution (unchanged)
                              │
       player_sequence / FourPlayerBuffers (one track's own rows, bounded)
                              │
       classify_stroke: DOUBLES / UNKNOWN_FORMAT → unsupported
                        SINGLES → backend (BST, singles-only, itself disabled) or no_classifier
                              │
       predict_event → doubles_stroke_event/3
```

**Unchanged:**

- detector thresholds;
- tracker parameters;
- coordinate conventions;
- the attribution rule (its fingerprint is pinned by test 23);
- every existing event schema;
- the identity layer.

**The classifier side is independent of detection and tracking.** It reads only the stored records and the contact events.

## 3. The classifier interface (`src/stroke_doubles/pipeline.py`)

| brief requirement | implementation |
|---|---|
| initialisation and version reporting | `DoublesStrokePipeline(config, backend=...)` (the backend is injected); `health_check()`; `VERSION`; every event's `versions` |
| input validation | `load_config` fails closed; `validate_video` (fps, frame size, match format); anchor-only hits with integer frames |
| per-player temporal features | `player_sequence(by_frame, track_id, start, end)`, and `FourPlayerBuffers.sequence()` for live use |
| batched inference | through the backend (`BSTStrokeClassifier.classify_events` batches); there is no doubles model |
| class scores and confidence | `class_scores` (top-k, `uncalibrated`), `confidence` + `confidence_type: uncalibrated` + `score_calibrated: false` |
| explicit abstention | `hitter_attribution_status: unknown_hitter`; `classification_status` ∈ `unsupported`, `no_classifier`, `model_unavailable`, `not_attempted`, `insufficient_input`, `invalid_geometry`, `unknown_stroke`, `error` |
| model and preprocessing versions | `model_version`, `preprocessing_version`, `versions.attribution_config`, `checkpoint_sha256` (null without a verified checkpoint) |
| determinism | the same input gives byte-identical events (test 18) |
| missing pose / shuttle / hit evidence | `unknown_hitter` with reasons; refused frames; non-anchor contacts skipped and reported; invalid court per shot (tests 9, 10, 12, 32) |

**Brief names → this layer:**

- `classify_stroke_event()` is `classify_stroke()`.
- `prepare_player_sequence()` delegates to `player_sequence()`.

## 4. Four-player temporal architecture

**Batch** (`player_sequence`, `player_evidence.window`):

- one series per tracker id; never merged by proximity or crossing;
- a renumbered id simply ends;
- a duplicated id in one frame is refused;
- predicted boxes carry no pose.

**Live** (`src/stroke_doubles/buffers.py`, `four_player_buffers/1`):

- **slots A–D** are bound to tracker ids in first-seen order;
- every buffer is bounded (`max_frames`): heap 1.6 MB after 900 and after 9,000 frames;
- a **fifth** simultaneous track is refused, never evicting an active one;
- a track unseen for `stale_frames` is **retired**: its buffer is emptied and its slot freed, so a new id starts empty (no stale-id contamination);
- out-of-order frames are refused and counted.

**Slots are buffer positions, not people.** A person is the identity layer's `event_identity(track_id, frame)`, which is unchanged.

**Events** (`doubles_stroke_event/3`, `contract.py`):

| field | what it holds |
|---|---|
| `event_id` | stable: video ref + frame |
| `match_ref` | a pseudonymous video reference |
| `rally_id` + `rally_id_status` | the rally segmenter's **observed** id at the hit frame |
| `frame_index`, `timestamp_ms`, `frame_range` | when, and the evidence window |
| `track_id` + `player_side` (FAR / NEAR) | or null with `unknown_hitter` |
| `attribution_score` | `UNCALIBRATED_RULE_SCORE` |
| `stroke_label`, `class_id`, `class_scores`, `confidence` | only from a backend |
| `classification_status` + `classification_reason` | the reason code whenever no class is given |
| `input_quality` | pose / shuttle / court validity, players in window, capacity, overlaps, tracker state |
| `model_id`, `model_version`, `preprocessing_version`, `checkpoint_sha256`, `versions` | provenance |
| `validated_stroke_event` | always `false` |

**Never invented:** a hitter, a class, a score or a hash. The hitter comes from the existing attribution rule, not the nearest player.

**Duplicates:**

- the same frame or source id is one hit;
- a hit within 5/30 s of the previous kept hit is the same hit;
- every suppression is reported.

## 5. Gates that fail closed

| gate | where | today |
|---|---|---|
| production switch | `config/doubles_stroke_classification.json` `enabled: false`, `classifier_backend: null` | off |
| backend eligibility | BST singles-only, with its own disabled config and verified-checkpoint rule | no checkpoint |
| evaluation manifest | `doubles_stroke_evaluation_manifest/1`: templates, leakage, a singles-only held-out set, a missing hitter label, name fields, a missing declaration hash all refused | no manifest |
| **rights and provenance** | `evaluation_manifest.rights_check`: each session needs a **current `RIGHTS_CLEARED` decision in the footage rights review log** permitting `evaluation`, for these bytes and this declaration, and the manifest must cite it. The manifest's own words prove nothing | no decisions |
| acceptance | `config/doubles_stroke_acceptance_criteria.json` (`doubles_stroke_acceptance_criteria/1`): 12 required metrics per format; **every value null** and no owner approval, so state `PROPOSED`. `acceptance.check_report` gives `INCOMPLETE` when a metric is missing (fail closed), `FAIL` / `PASS` only against owner values | `PROPOSED` (25 owner values missing) |

## 6. Files changed in round 3

**Backed up first:** `rollback/doubles_stroke_round3_20261012/` (9 files, each hash-verified).

| file | change |
|---|---|
| `src/stroke_doubles/contract.py` | v3 fields |
| `src/stroke_doubles/pipeline.py` | module-level `player_sequence` (shared with the buffers); rally / match / frame-range / scores / versions; BST backend reports top-3 and its versions |
| `src/stroke_doubles/evaluation_manifest.py` | `declaration_sha256` required; `rights_check`; match / camera on reference events |
| `scripts/doubles_stroke_offline_evaluation.py` | acceptance-criteria states; rights gate; `by_match`, `by_camera` strata; a `versions` block (code versions, config hashes, git HEAD) |
| `scripts/doubles_stroke_mutation_check.py` | mutants 29–38 |
| `scripts/doubles_stroke_benchmark.py` | the live buffers' cost and memory |
| `tests/test_doubles_stroke_classification.py` | tests 30–35; tests 17, 26 and 27 extended |
| `config/doubles_stroke_evaluation_manifest.template.json` | declaration hash, camera |
| `reports/DOUBLES_STROKE_CLASSIFICATION.md` | §16 pointer |

**Created:**

- `src/stroke_doubles/buffers.py`, `src/stroke_doubles/acceptance.py`
- `config/doubles_stroke_acceptance_criteria.json`
- `reports/FOUR_PLAYER_STROKE_MODEL_AUDIT.md`, `…_IMPLEMENTATION.md`, `…_EVALUATION.md`, `…_TRAINING_PLAN.md`

**Not touched:**

- protected and fingerprint-locked files;
- production manifests;
- flags;
- the BST config;
- detectors, tracker, pose and court;
- rights, consent, approval and freeze records.

**No checkpoint / provenance manifest was created:** no eligible checkpoint exists.

## 7. Tests

| suite | result |
|---|---|
| `tests/test_doubles_stroke_classification.py` | **35 / 35** |
| `tests/test_bst_stroke_classifier.py` | 36 / 36 |
| `tests/test_serve_collection.py` | 23 / 23 |
| `tests/test_dashboard_flagged_integration.py` | 12 / 12 (standalone) |
| `scripts/doubles_stroke_mutation_check.py --write` | **38 / 38 killed** (two by an error inside the test rather than its assertion: a shared slot made `snapshot()` raise, and an accepted out-of-order frame lacked its reason key) |
| `scripts/bst_mutation_check.py` | 21 / 21 |
| `scripts/stroke_governance_mutation_check.py` (no write) | 15 / 15 |

**Round-3 tests:**

| test | covers |
|---|---|
| 30 | four separate, bounded buffers; slot binding; over-capacity; retirement; no inheritance; out-of-order; duplicate id |
| 31 | match / rally / window / scores / versions |
| 32 | out-of-order contacts; malformed pose and shuttle |
| 33 | the rights gate, on a synthetic governance world in a temporary folder: cleared; never reviewed; declaration changed; wrong reference; storage-only clearance; and the real log holds nothing for synthetic content |
| 34 | acceptance states and fail-closed verdicts |
| 35 | **write-attempt audit** (below) |

**On integrity proofs:**

- SHA-256 equality shows protected **content** is unchanged. It cannot show that no write was attempted.
- **Test 35 installs a Python audit hook** (`sys.addaudithook`). It records every open-for-write, rename, removal or directory change under the repository during doubles inference (both formats, with the BST backend) and the evaluation-gate check. It asserts none.
- A mutant that adds a write attempt is caught: its path cannot exist, so no file was ever created.
- **This covers the doubles path only.** The rest of the regression suite is not audited this way.

## 8. Regression

**Full regression** (`scripts/contact_stroke_tests.py run`): run ID `doubles3_RUN_20261012T173233`, launched once, not interrupted. `CURRENT_RUN` and `INDEX.json` were updated.

| item | value |
|---|---|
| start → end | 2026-10-12 17:32:33 → 18:55:36 (+05:30); exit **0** |
| modules | **61 / 61 executed**, 0 startup crashes |
| tests | **2,993 passed, 4 failed** |
| the 4 failures | the pre-existing four only: `bfmd_contact_recall` test_24, `rally_segmentation` test_48, `stroke_inference` online check, `stroke_model_training` test_11 |
| new failures | **0** (47 compared) |
| record check | `VALID_PASS`; release gate `regression_tests` PASS, release state `INTEGRATED_DISABLED`; the control `r4_INVALID_20261011T0417` → `INVALID_INCOMPLETE`, as it must |

**This run covers rounds 2 and 3 together.** The two round-2 runs before it are preserved as `VALID_FAIL`, with root causes (`DOUBLES_STROKE_CLASSIFICATION.md` §15.7):

- `doubles2_RUN_20261012T143701`: the manifest-folder guard defect, since fixed;
- `doubles2b_RUN_20261012T160254`: a cascade from the previous record.

**Here:** serve-collection passes 23 / 23, and dashboard integration 12 / 12.

**Protected-file integrity:**

- `dashboard_wiring_protection.py compare doubles2_after doubles3_after`: 59 protected files, **0 changed**; live fingerprint identical; git HEAD the same.
- Production manifest `5adea1b1…` unchanged.
- Rollout `LEGACY_ALL_OFF`, 0 violations. Release state `INTEGRATED_DISABLED`.

**Baselines:** `after_doubles_round2_20261012` → `after_doubles_round3_20261012`.

## 9. Reproduce

```
.venv313/Scripts/python.exe -X utf8 tests/test_doubles_stroke_classification.py
.venv313/Scripts/python.exe -X utf8 scripts/doubles_stroke_mutation_check.py
.venv313/Scripts/python.exe -X utf8 scripts/doubles_stroke_offline_evaluation.py --check   # exit 3 = BLOCKED
.venv313/Scripts/python.exe -X utf8 scripts/doubles_stroke_benchmark.py
.venv313/Scripts/python.exe -X utf8 scripts/contact_stroke_tests.py run                    # ~85 min
.venv313/Scripts/python.exe -X utf8 scripts/contact_regression_record_check.py outputs/contact_stroke/test_results.json
.venv313/Scripts/python.exe -X utf8 scripts/dashboard_wiring_protection.py compare doubles2_after <capture>
.venv313/Scripts/python.exe -X utf8 scripts/contact_rollout_gate.py
```

## 10. Production remains disabled

- **Doubles layer:** `enabled: false`, no backend.
- **BST:** disabled, no checkpoint.
- **Rollout:** `LEGACY_ALL_OFF`.
- **Consumers:** no pipeline, router, service or dashboard imports `src.stroke_doubles` (tests 22 and BST 32).
- **Never declared here:** `VALIDATED_DISABLED` or `PRODUCTION_APPROVED`.
